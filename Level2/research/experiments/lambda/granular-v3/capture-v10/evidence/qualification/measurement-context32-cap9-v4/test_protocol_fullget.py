"""Synthetic protocol objects pass through real audit_plan and pinned fullGET parser."""
from pathlib import Path
import importlib.util,io,json,shutil,tempfile,unittest,copy,sys
from unittest.mock import patch
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[2]
spec=importlib.util.spec_from_file_location('protocol_measurement_audit',HERE/'audit_measurement_sessions.py');a=importlib.util.module_from_spec(spec);spec.loader.exec_module(a)
def put(path,value):path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(a.canonical(value)+b'\n')
def rows(path,values):path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(b''.join(a.canonical(v)+b'\n' for v in values))
class FakeS3:
 def __init__(self):self.items={};self.calls=[]
 def add(self,key,value):
  raw=a.canonical(value)+b'\n';self.items[key]=raw;return {'sha256':a.sha_bytes(raw),'bytes':len(raw),'etag':'"fixture"','version_id':'version1'}
 def get_object(self,*,Bucket,Key):
  self.calls.append((Bucket,Key));raw=self.items[Key];return {'Body':io.BytesIO(raw),'ContentLength':len(raw),'ETag':'"fixture"','VersionId':'version1'}
class ResultValidator:
 def validate_audit_result(self,result,*_):return result['audit']
class ProtocolFullGet(unittest.TestCase):
 def fixture(self,root,block):
  import cap_policy
  put_policy=root/cap_policy.POLICY_PATH;put_policy.parent.mkdir(parents=True,exist_ok=True);put_policy.write_bytes((ROOT/cap_policy.POLICY_PATH).read_bytes())
  for rel in cap_policy.RECOVERY_REFS:
   target=root/rel;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes((ROOT/rel).read_bytes())
  a.configure_phase(block);sid='synthetic-session';binding={'bucket':'bucket','session_prefix':'sessions','region':'us-west-1','code_sha256':'c'*64,'source_sha256':'s'*64,'session_runtime_source_sha256':'r'*64,'version':'1','function_arn':'fixture-arn'}
  for rel in (a.RECONCILER_REL,):
   p=root/rel;p.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(ROOT/rel,p)
  s3=FakeS3();base='sessions/'+sid;reqid='auditor-request'
  start={'schema_version':1,'session_id':sid,'auditor_code_sha256':binding['code_sha256'],'auditor_source_sha256':binding['source_sha256'],'session_source_sha256':binding['session_runtime_source_sha256'],'max_jobs':64,'audit_request_id':reqid};startproof=s3.add(base+'/START.json',start)
  dispatch={'record_type':'DISPATCH','schema_version':1,'campaign_id':a.CAMPAIGN_ID,'block':'analysis','dispatch_kind':'ARCHIVE_AUDITOR_SESSION','charge':'CONSUMED_NO_REFUND','attempt_id':sid,'package_sha256':binding['code_sha256'],'source_manifest_sha256':binding['source_sha256'],'published_function_version':'1','function_arn':binding['function_arn']}
  qrows=[];jobs=[];queryids=[]
  for number in range(32):
   aid='query-'+str(number);queryids.append(aid);cell='cell'+str(number)+'-on';prefix='inputs/'+aid
   request={'schema_version':3,'campaign_id':a.CAMPAIGN_ID,'block':block,'cell_id':cell,'attempt_id':aid,'trace_enabled':True,'mode':'fetch_only' if block=='calibration' else 'capture_only','artifact_prefix':prefix,'artifact_bucket':'bucket'}
   requestrel='evidence/attempts/'+block+'/'+cell+'/'+aid+'/request.json';put(root/requestrel,request)
   qdispatch={'record_type':'DISPATCH','block':block,'cell_id':cell,'attempt_id':aid,'request_path':requestrel,'request_sha256':a.sha_file(root/requestrel)}
   obs={'request_id':'worker-'+aid,'identities':{'build':'f'*64}}
   qoutcome={'record_type':'OUTCOME','block':block,'cell_id':cell,'attempt_id':aid,'observation':obs}
   manifest={'campaign_id':a.CAMPAIGN_ID,'block':block,'cell_id':cell,'attempt_id':aid,'audit_mode':'ANALYSIS','artifact_prefix':prefix,'bucket':'bucket','expected_request_id':obs['request_id'],'expected_source_identities':obs['identities']};manifestsha=a.sha_bytes(a.canonical(manifest))
   job={'schema_version':1,'session_id':sid,'job_number':number,'mode':'ANALYSIS','manifest':manifest};jobproof=s3.add(base+f'/jobs/job-{number:08d}.json',job)
   validated={'byte_verification_complete':True,'trace_integrity_status':'COMPLETE','trace_audit':{'complete':True,'identity_coverage':{'complete':True}},'objects':[]}
   result={'schema_version':1,'session_id':sid,'job_number':number,'mode':'ANALYSIS','status':'VERIFIED','audit_request_id':reqid,'original_query_request_id':obs['request_id'],'audit':validated};resultproof=s3.add(base+f'/results/job-{number:08d}.json',result)
   receipt={'session_id':sid,'job_number':number,'manifest_sha256':manifestsha,'audit_request_id':reqid,**validated,'result_full_get':resultproof,'session_start_full_get':startproof,'session_job_full_get':jobproof}
   put(root/f'evidence/attempts/{block}/{cell}/{aid}/trace-auditor-receipt.json',receipt)
   jobs.append({'charge':'CONSUMED_NO_REFUND','session_id':sid,'attempt_id':aid,'job_number':number,'manifest_sha256':manifestsha});qrows.extend([qdispatch,qoutcome])
  end={'schema_version':1,'session_id':sid,'status':'CLOSED','next_job_number':32,'jobs_succeeded':32,'jobs_failed':0,'auditor_code_sha256':binding['code_sha256'],'session_source_sha256':binding['session_runtime_source_sha256'],'audit_request_id':reqid};endproof=s3.add(base+'/END.json',end);closeproof=s3.add(base+'/CLOSE.json',{'schema_version':1,'session_id':sid,'next_job_number':32})
  evidence={'schema_version':1,'session_id':sid,'terminal_status':'COMPLETED','session_end_status':'CLOSED','session_end_counts_consistent':True,'session_end_closed':True,'session_end_next_job_number':32,'session_verified_job_count':32,'session_partial_job_count':0,'start_full_get':startproof,'end_full_get':endproof,'close_full_get':closeproof,'end_document_sha256':endproof['sha256'],'lambda_status_code':200,'lambda_executed_version':'1','lambda_payload_sha256':'a'*64,'sealed_integrity_only':False,'reserve_human_readable':False}
  ep='evidence/synthetic-terminal.json';put(root/ep,evidence)
  terminal={'record_type':'OUTCOME','schema_version':1,'campaign_id':a.CAMPAIGN_ID,'block':'analysis','attempt_id':sid,'session_id':sid,'terminal_status':'COMPLETED','dispatch_sha256':a.sha_bytes(a.canonical(dispatch)+b'\n'),'package_sha256':binding['code_sha256'],'published_function_version':'1','evidence_path':ep,'evidence_sha256':a.sha_file(root/ep)}
  qrows += [{'record_type':'DISPATCH','cell_id':cap_policy.CELL,'attempt_id':cap_policy.ATTEMPT,'request_sha256':cap_policy.REQUEST_SHA},json.loads((HERE/'resolution-row.expected.json').read_bytes())] if block=='calibration' else []
  rows(root/a.STRESS_LEDGER_REL,qrows);rows(root/a.SESSION_LEDGER_REL,[dispatch,terminal]);rows(root/a.JOB_REGISTRY_REL,jobs);rows(root/a.JOB_BUDGET_REL,jobs)
  return sid,queryids,binding,s3
 def test_off_attempt_requires_no_session_or_network(self):
  spec=importlib.util.spec_from_file_location('protocol_supervisor',HERE/'measurement_supervisor.py');m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
  sys.path.insert(0,str(ROOT/'python'));import controller
  with tempfile.TemporaryDirectory() as temp:
   root=Path(temp);p=root/a.JOB_REGISTRY_REL;rows(p,[]);a.configure_phase('overhead')
   obj=object.__new__(m.MeasurementSupervisor);obj.root=root;obj.audit=a;obj.controller=controller
   with patch.object(controller,'session_clients',side_effect=AssertionError('off must not network')):
    report=obj.audit_sessions(root/'batch',set(),{'off-query'},{'off-query':{'trace_enabled':False}},{'off-query':'ELIGIBLE_OFF'})
   self.assertEqual(report['status'],'NO_SESSION_REQUIRED_OFF_OR_RESOURCE')
 def test_full_audit_plan_fake_s3_valid_phases_missing_tampered_wrong_treatment(self):
  for block in ('calibration','overhead'):
   for variant in ('valid','missing','tampered','wrong-phase'):
    with self.subTest(block=block,variant=variant),tempfile.TemporaryDirectory() as temp:
     root=Path(temp).resolve();sid,ids,binding,s3=self.fixture(root,block);plan=a.build_plan(root,[sid],ids,binding);before={p:p.read_bytes() for p in (root/a.STRESS_LEDGER_REL,root/a.SESSION_LEDGER_REL,root/a.JOB_REGISTRY_REL,root/a.JOB_BUDGET_REL)}
     key='sessions/'+sid+'/results/job-00000000.json'
     if variant=='missing':del s3.items[key]
     if variant=='tampered':s3.items[key]=s3.items[key].replace(b'VERIFIED',b'TAMPERED')
     if variant=='wrong-phase':
      key='sessions/'+sid+'/jobs/job-00000000.json';doc=json.loads(s3.items[key]);doc['manifest']['block']='reserve';s3.items[key]=a.canonical(doc)
     if variant=='valid':
      result=a.audit_plan(root,plan,ResultValidator(),binding,s3,root/'proof');self.assertEqual(result['query_ids'],sorted(ids));self.assertEqual(result['worker_invocations'],0);self.assertEqual(result['ledger_writes_performed'],0);self.assertEqual(len(s3.calls),67)
     else:
      with self.assertRaises(Exception):a.audit_plan(root,plan,ResultValidator(),binding,s3,root/'proof')
     self.assertEqual({p:p.read_bytes() for p in before},before)
if __name__=='__main__':unittest.main()
