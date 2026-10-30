from pathlib import Path
import copy,hashlib,importlib.util,io,json,sys,tempfile,unittest
from unittest.mock import patch
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[2]
spec=importlib.util.spec_from_file_location('original19_reconcile',HERE/'reconcile_terminal_sessions.py');m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
spec=importlib.util.spec_from_file_location('actual_session_audit',ROOT/'python/archive_auditor_session.py');audit=importlib.util.module_from_spec(spec);spec.loader.exec_module(audit)
def save(p,v):p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(m.canonical(v)+b'\n')
class S3:
 def __init__(self):self.items={};self.calls=[]
 def put(self,key,v):
  raw=m.canonical(v)+b'\n';self.items[key]=raw;return {'bytes':len(raw),'sha256':m.sha_bytes(raw),'etag':'"fixture"','version_id':None}
 def get_object(self,*,Bucket,Key):
  self.calls.append(Key);raw=self.items[Key];return {'Body':io.BytesIO(raw),'ContentLength':len(raw),'ETag':'"fixture"','VersionId':None}
class Protocol(unittest.TestCase):
 def fixture(self,root):
  sid=m.TARGET_SESSION_ID;req=m.EXPECTED_AUDIT_REQUEST_ID;s3=S3();binding={'session_prefix':'sessions','bucket':'bucket','code_sha256':'c'*64,'source_sha256':'s'*64,'session_runtime_source_sha256':'r'*64,'trace_reader_sha256':'t'*64,'function_arn':'fixture','version':'1'};base='sessions/'+sid
  start={'schema_version':1,'session_id':sid,'auditor_code_sha256':binding['code_sha256'],'auditor_source_sha256':binding['source_sha256'],'session_source_sha256':binding['session_runtime_source_sha256'],'max_jobs':64,'audit_request_id':req};startproof=s3.put(base+'/START.json',start);jobs=[];dispatches={};outcomes={}
  for n in range(19):
   aid='synthetic-'+str(n);cell='synthetic-cell-'+str(n);prefix='attempts/'+aid;ref={'bucket':'bucket','key':prefix+'/observation.json','bytes':1,'sha256':'a'*64};request={'campaign_id':m.CAMPAIGN_ID,'block':'calibration','cell_id':cell,'attempt_id':aid,'artifact_prefix':prefix,'artifact_bucket':'bucket'};rel=f'evidence/attempts/calibration/{cell}/{aid}/request.json';save(root/rel,request);dispatches[aid]={'request_path':rel,'request_sha256':m.sha_file(root/rel)};obs={'request_id':'worker-'+aid,'identities':{'source':'z'*64}};outcomes[aid]={'record_type':'OUTCOME','observation':obs}
   manifest={**{k:request[k]for k in ('campaign_id','block','cell_id','attempt_id')},'artifact_prefix':prefix,'bucket':'bucket','audit_mode':'ANALYSIS','expected_request_id':obs['request_id'],'expected_source_identities':obs['identities'],'observation':ref,'chunks':[]};manifestsha=m.sha_bytes(m.canonical(manifest));job={'schema_version':1,'session_id':sid,'job_number':n,'mode':'ANALYSIS','manifest':manifest};jp=s3.put(base+f'/jobs/job-{n:08d}.json',job)
   proof={**ref,'verification':'DOWNLOADED_FULL_OBJECT_SHA256'};trace={'complete':True,'identity_coverage':{'complete':True}};body={'attempt':{k:request[k]for k in ('campaign_id','block','cell_id','attempt_id')},'artifact_prefix':prefix,'manifest_sha256':manifestsha,'auditor_code_sha256':binding['code_sha256'],'auditor_source_sha256':binding['source_sha256'],'trace_reader_sha256':binding['trace_reader_sha256'],'trace_audit':trace,'trace_integrity_status':'COMPLETE','byte_verification_complete':True,'objects':[proof],'object_count':1,'expected_object_count':1,'expected_total_bytes':1,'total_bytes_full_get_verified':1};result={'schema_version':1,'session_id':sid,'job_number':n,'mode':'ANALYSIS','status':'VERIFIED','audit_request_id':req,'original_query_request_id':obs['request_id'],'audit':body};rp=s3.put(base+f'/results/job-{n:08d}.json',result);validated=audit.validate_audit_result(result,sid,n,manifest,binding);receipt={**validated,'session_start_full_get':startproof,'session_job_full_get':jp,'result_full_get':rp};save(root/Path(rel).parent/'trace-auditor-receipt.json',receipt);jobs.append({'job_number':n,'attempt_id':aid,'manifest_sha256':manifestsha})
  end={'schema_version':1,'session_id':sid,'status':'CLOSED','next_job_number':19,'jobs_succeeded':19,'jobs_failed':0,'audit_request_id':req,'auditor_code_sha256':binding['code_sha256'],'session_source_sha256':binding['session_runtime_source_sha256']};ep=s3.put(base+'/END.json',end);return binding,s3,jobs,dispatches,outcomes,ep
 def test_real_validator_full_get19_positive_and_corruption_missing_foreign(self):
  for variant in ('valid','missing','corrupt','foreign'):
   with self.subTest(variant=variant),tempfile.TemporaryDirectory()as td:
    root=Path(td).resolve();binding,s3,jobs,ds,outs,ep=self.fixture(root);key='sessions/'+m.TARGET_SESSION_ID+'/results/job-00000018.json'
    if variant=='missing':del s3.items[key]
    if variant=='corrupt':s3.items[key]=s3.items[key].replace(b'COMPLETE',b'CORRUPT')
    if variant=='foreign':
     v=json.loads(s3.items[key]);v['audit']['attempt']['attempt_id']='foreign';s3.items[key]=m.canonical(v)
    with patch.object(m,'ROOT',root),patch.object(m,'OBSERVED_END_SHA',ep['sha256']):
     call=lambda:m._validate_successful_session(root,audit,binding,{'attempt_id':m.TARGET_SESSION_ID},jobs,s3,root/'proof',ds,outs,{'bytes':0})
     if variant=='valid':
      v=call();self.assertEqual(v['terminal_status'],'COMPLETED');self.assertEqual(v['lambda_transport_status'],'HTTP_NOT_CAPTURED');self.assertIsNone(v['lambda_status_code']);self.assertEqual(len(v['objects']),40);self.assertEqual(len(s3.calls),40)
     else:
      with self.assertRaises(Exception):call()
 def test_actual_exact_assignments_and_pending_exclusion(self):
  rows=m.read_jsonl(ROOT/'evidence/qualification/in-region-archive-auditor/job-registry.jsonl');jobs=[x for x in rows if x.get('session_id')==m.TARGET_SESSION_ID];m.validate_target_session_jobs([m.TARGET_SESSION_ID],{m.TARGET_SESSION_ID:jobs})
  for change in ('drop','duplicate','pending'):
   bad=copy.deepcopy(jobs)
   if change=='drop':bad.pop()
   elif change=='duplicate':bad[-1]=bad[0]
   else:bad[-1]['attempt_id']=m.ALLOWED_PENDING_ATTEMPT
   with self.assertRaises(m.ReconciliationError):m.validate_target_session_jobs([m.TARGET_SESSION_ID],{m.TARGET_SESSION_ID:bad})
 def test_actual_fixed_subjects_and_saved_worker_boundary(self):
  m.validate_fixed_subjects(ROOT);config=json.loads((ROOT/'config/campaign.json').read_bytes());v=m.validate_allowed_pending_worker(ROOT,config,['calibration:'+m.ALLOWED_PENDING_ATTEMPT]);self.assertEqual(v['saved_status_code'],200);self.assertFalse(v['outcome_created_for_pending_worker'])
  with self.assertRaises(m.ReconciliationError):m.validate_allowed_pending_worker(ROOT,config,[])
 def test_fresh_review_requires_exact_scope_subject_and_code_hashes(self):
  plan={k:'a'*64 for k in ('analysis_ledger_sha256','job_registry_sha256','job_budget_sha256','binding_sha256','calibration_ledger_sha256','fixed_subjects_sha256','reconciler_sha256')};plan.update(session_ids=[m.TARGET_SESSION_ID],pending_worker_dispatch_count=1,pending_worker_dispatch_ids=['calibration:'+m.ALLOWED_PENDING_ATTEMPT],allowed_pending_worker={'attempt_id':m.ALLOWED_PENDING_ATTEMPT})
  review={**plan,'schema_version':1,'status':'ROOT_REVIEWED_AUDITOR_SESSION_RECONCILIATION','main_campaign_admitted':False}
  with tempfile.TemporaryDirectory()as td,patch.object(m,'ROOT',Path(td).resolve()):
   path=m.ROOT/'review.json';save(path,review);m._validate_review(path,plan)
   for key,value in [('main_campaign_admitted',True),('session_ids',[m.TARGET_SESSION_ID,'foreign']),('reconciler_sha256','b'*64),('fixed_subjects_sha256','b'*64)]:
    bad=copy.deepcopy(review);bad[key]=value;save(path,bad)
    with self.assertRaises(m.ReconciliationError):m._validate_review(path,plan)
 def test_fixed_manifest_hash_tamper_refuses(self):
  with patch.object(m,'FIXED_SUBJECTS_SHA','0'*64):
   with self.assertRaisesRegex(m.ReconciliationError,'FIXED_SUBJECT_MANIFEST_CHANGED'):m.validate_fixed_subjects(ROOT)
 def test_download_cap_and_no_overwrite(self):
  with tempfile.TemporaryDirectory()as td:
   root=Path(td).resolve();s3=S3();s3.put('a',{'a':'x'*100})
   with patch.object(m,'ROOT',root):
    with self.assertRaises(m.ReconciliationError):m._download_json(s3,'bucket','a',root/'x',cap=1,budget={'bytes':0})
    m._download_json(s3,'bucket','a',root/'x',cap=1000,budget={'bytes':0})
    with self.assertRaises(FileExistsError):m._download_json(s3,'bucket','a',root/'x',cap=1000,budget={'bytes':0})
if __name__=='__main__':unittest.main()
