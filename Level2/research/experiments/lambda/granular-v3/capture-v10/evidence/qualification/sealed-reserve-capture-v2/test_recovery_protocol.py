from pathlib import Path
import copy,io,json,importlib.util,tempfile,types,unittest,uuid
import test_privacy_integration as base
s=base.s;client=base.client;privacy=base.privacy;CAPTURE=base.CAPTURE
spec=importlib.util.spec_from_file_location('tested_sealed_recovery',Path(__file__).with_name('sealed_recovery.py'));r=importlib.util.module_from_spec(spec);spec.loader.exec_module(r)
class S3:
 def __init__(self,objects):self.objects=objects;self.bodies=[];self.calls=[];self.status=200;self.range=False;self.truncate=False
 def get_object(self,**kw):
  self.calls.append(kw);raw=self.objects[kw['Key']];body=io.BytesIO(raw[:-1] if self.truncate else raw);self.bodies.append(body);value={'Body':body,'ContentLength':len(raw),'VersionId':'v1','ETag':'"mock"','ResponseMetadata':{'HTTPStatusCode':self.status,'HTTPHeaders':{}}}
  if self.range:value['ContentRange']='bytes 0-1/2'
  return value
class Recovery(unittest.TestCase):
 def fixture(self,root,count=1,partial=False):
  cfg={'campaign_id':'synthetic','aws':{'artifact_prefix':'prefix'},'related_campaign_roots':[],'attempt_ceiling':15584,'blocks':{'reserve':dict(s.POLICY)}};cp=root/'config/campaign.json';cp.parent.mkdir();cp.write_bytes(base.s.raw_json(cfg));private=root/'evidence/sealed-reserve/control';private.mkdir(parents=True)
  target=root/privacy.ADMISSION;target.parent.mkdir(parents=True);target.write_bytes((CAPTURE/privacy.ADMISSION).read_bytes())
  sid=str(uuid.uuid4());binding={'campaign_id':'synthetic','function_arn':'arn:fixture','version':'1','code_sha256':'a'*64,'source_sha256':'b'*64,'session_runtime_source_sha256':'c'*64,'trace_reader_sha256':'d'*64,'bucket':'bucket','session_prefix':'prefix/sessions'};target=root/'python/archive_auditor_binding.json';target.parent.mkdir();target.write_bytes(s.raw_json(binding))
  ctrl=types.SimpleNamespace(ARCHIVE_AUDITOR_SESSION_LEDGER='evidence/analysis.jsonl',ARCHIVE_AUDITOR_JOB_REGISTRY='evidence/jobs.jsonl',ARCHIVE_AUDITOR_JOB_LEDGER='evidence/job-budget.jsonl')
  # Actual native terminal admission derives its fixed ledger path.
  spec=importlib.util.spec_from_file_location('fixture_admission',root/privacy.ADMISSION);ad=importlib.util.module_from_spec(spec);spec.loader.exec_module(ad);ctrl.ARCHIVE_AUDITOR_SESSION_LEDGER=str(ad.LEDGER.relative_to(root))
  dispatch={'record_type':'DISPATCH','schema_version':1,'block':'analysis','campaign_id':'synthetic','attempt_id':sid,'dispatch_kind':'ARCHIVE_AUDITOR_SESSION','function_arn':binding['function_arn'],'published_function_version':'1','package_sha256':binding['code_sha256'],'source_manifest_sha256':binding['source_sha256'],'charge':'CONSUMED_NO_REFUND','global_attempt_ceiling':15584};s.append(root/ctrl.ARCHIVE_AUDITOR_SESSION_LEDGER,dispatch)
  guard='evidence/sealed-reserve/guard.jsonl';s.append(root/guard,{'session_id':sid,'mode':'INTEGRITY_ONLY','sealed_mode':True,'dispatch_row_sha256':r.sha(r.canonical(dispatch))})
  proof={'kind':'SEALED_SESSION_PROTOCOL_TERMINAL','session_id':sid,'dispatch_guard_path':guard,'dispatch_guard_sha256':s.sha(root/guard),'jobs':[]};prefix=binding['session_prefix']+'/'+sid;objects={}
  def obj(suffix,value):objects[prefix+suffix]=s.raw_json(value)
  obj('/START.json',{'schema_version':1,'session_id':sid,'auditor_code_sha256':binding['code_sha256'],'auditor_source_sha256':binding['source_sha256'],'session_source_sha256':binding['session_runtime_source_sha256'],'audit_request_id':'audit','max_jobs':64})
  for n in range(count):
   aid=str(uuid.uuid4());scope='prefix/sealed-reserve/cell/'+aid;request={'campaign_id':'synthetic','block':'reserve','cell_id':'cell','attempt_id':aid,'artifact_prefix':scope,'artifact_bucket':'bucket'};obs={'request_id':'req','identities':{'build':'e'*64}};reqpath=f'evidence/sealed-reserve/{aid}/request.json';obspath=f'evidence/sealed-reserve/{aid}/observation.json'
   for rel,value in ((reqpath,request),(obspath,obs)):
    p=root/rel;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(s.raw_json(value))
   ref={'bucket':'bucket','key':scope+'/observation.json','sha256':'f'*64,'bytes':7,'version_id':'v1','etag':'"mock"'};manifest=dict(request,audit_mode='INTEGRITY_ONLY',bucket='bucket',expected_request_id='req',expected_source_identities=obs['identities'],observation=ref,chunks=[])
   mh=client.sha256_bytes(client.canonical_bytes(manifest));assignment={'session_id':sid,'job_number':n,'attempt_id':aid,'manifest_sha256':mh}
   for rel in (ctrl.ARCHIVE_AUDITOR_JOB_REGISTRY,ctrl.ARCHIVE_AUDITOR_JOB_LEDGER):s.append(root/rel,assignment)
   s.append(root/s.LEDGER,{'record_type':'DISPATCH','attempt_id':aid,'request_path':reqpath,'request_sha256':s.sha(root/reqpath)})
   proof['jobs'].append({'attempt_id':aid,'manifest_sha256':mh,'request_sha256':s.sha(root/reqpath),'observation_path':obspath,'observation_sha256':s.sha(root/obspath)})
   obj(f'/jobs/job-{n:08d}.json',{'schema_version':1,'session_id':sid,'job_number':n,'mode':'INTEGRITY_ONLY','manifest':manifest})
   integ={'byte_verification_complete':True,'trace_complete':not partial,'identity_coverage_complete':not partial,'object_count':1,'full_get_bytes':7,'manifest_sha256':mh,'auditor_code_sha256':binding['code_sha256'],'auditor_source_sha256':binding['source_sha256'],'trace_reader_sha256':binding['trace_reader_sha256'],'objects':[{'key_sha256':client.sha256_bytes(ref['key'].encode()),'sha256':ref['sha256'],'bytes':7,'version_id':'v1','etag':'"mock"','verification_flag':True}],'supplemental_objects':[]}
   obj(f'/results/job-{n:08d}.json',{'schema_version':1,'session_id':sid,'job_number':n,'mode':'INTEGRITY_ONLY','status':'VERIFIED_BYTES_TRACE_INCOMPLETE' if partial else 'VERIFIED','audit_request_id':'audit','integrity':integ})
  for rel in (ctrl.ARCHIVE_AUDITOR_JOB_REGISTRY,ctrl.ARCHIVE_AUDITOR_JOB_LEDGER,s.LEDGER):
   p=root/rel;p.parent.mkdir(parents=True,exist_ok=True)
   if not p.exists():p.write_bytes(b'')
  obj('/CLOSE.json',{'schema_version':1,'session_id':sid,'next_job_number':count});obj('/END.json',{'schema_version':1,'session_id':sid,'status':'CLOSED','next_job_number':count,'jobs_succeeded':0 if partial else count,'jobs_failed':count if partial else 0,'auditor_code_sha256':binding['code_sha256'],'session_source_sha256':binding['session_runtime_source_sha256'],'audit_request_id':'audit'})
  return cfg,private,ctrl,proof,S3(objects)
 def run_protocol(self,root,parts):
  cfg,private,ctrl,proof,s3=parts;return r.reconcile_session(root,cfg,proof,private,client,ctrl,lambda rel:(root/rel).read_bytes(),lambda row:None,s3=s3,terminal_wrapper=lambda cb:privacy.wrap_terminal(cb,root,private))
 def test_actual_validator_complete_partial_and_zero_job_no_worker_change(self):
  for count,partial in ((1,False),(1,True),(0,False)):
   with self.subTest(count=count,partial=partial),tempfile.TemporaryDirectory() as d:
    root=Path(d).resolve();parts=self.fixture(root,count,partial);before=(root/s.LEDGER).read_bytes();result=self.run_protocol(root,parts);self.assertEqual(result['object_count'],3+2*count);self.assertEqual((root/s.LEDGER).read_bytes(),before);self.assertTrue(all(x.closed for x in parts[-1].bodies));terminal=json.loads((root/parts[2].ARCHIVE_AUDITOR_SESSION_LEDGER).read_bytes().splitlines()[-1]);self.assertEqual(terminal['terminal_status'],'PARTIAL' if partial else 'COMPLETED');self.assertNotIn('terminal_utc_ns',terminal)
 def test_foreign_dispatch_or_unsealed_guard_rejects_before_get(self):
  for field in ('package_sha256','guard'):
   with tempfile.TemporaryDirectory() as d:
    root=Path(d).resolve();p=self.fixture(root)
    if field=='guard':p[3]['dispatch_guard_sha256']='0'*64
    else:
     path=root/p[2].ARCHIVE_AUDITOR_SESSION_LEDGER;value=json.loads(path.read_bytes());value[field]='0'*64;path.write_bytes(s.raw_json(value))
    with self.assertRaises(ValueError):self.run_protocol(root,p)
    self.assertEqual(p[-1].calls,[])
 def test_body_closes_on_range_status_truncation_and_tampered_protocol(self):
  for mode in ('range','status','truncate','end'):
   with tempfile.TemporaryDirectory() as d:
    root=Path(d).resolve();p=self.fixture(root);s3=p[-1]
    if mode=='range':s3.range=True
    elif mode=='status':s3.status=206
    elif mode=='truncate':s3.truncate=True
    else:
     key=next(k for k in s3.objects if k.endswith('/END.json'));value=json.loads(s3.objects[key]);value['audit_request_id']='wrong';s3.objects[key]=s.raw_json(value)
    with self.assertRaises((ValueError,client.SessionAuditError)):self.run_protocol(root,p)
    self.assertTrue(all(x.closed for x in s3.bodies));self.assertEqual(len((root/p[2].ARCHIVE_AUDITOR_SESSION_LEDGER).read_bytes().splitlines()),1)
if __name__=='__main__':unittest.main()
