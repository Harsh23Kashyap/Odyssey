import unittest,json,hashlib,copy,uuid,sys,pathlib
ROOT=pathlib.Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT/'python'))
import archive_auditor_session as audit
from fault_contract import validate_session_wire,canonical,FaultGuardError
class WireTests(unittest.TestCase):
 def fixture(self,partial=False):
  sid=str(uuid.uuid4());aid=str(uuid.uuid4());b={'code_sha256':'c','source_sha256':'s','session_runtime_source_sha256':'r','trace_reader_sha256':'t','bucket':'bucket','function_arn':'arn','version':'1'};req={'block':'faults','fault_case':'trace_cap'if partial else'checksum_mismatch','cell_id':'cell','campaign_id':'campaign','artifact_prefix':'prefix','artifact_bucket':'bucket'};obs={'request_id':'worker','identities':{'build':'x'}}
  obj={'bucket':'bucket','key':'prefix/observation.json','sha256':'h','bytes':1};m={'campaign_id':'campaign','block':'faults','cell_id':'cell','attempt_id':aid,'artifact_prefix':'prefix','bucket':'bucket','expected_request_id':'worker','expected_source_identities':obs['identities'],'audit_mode':'ANALYSIS','observation':obj,'chunks':[]};assignment={'session_id':sid,'attempt_id':aid,'job_number':0,'charge':'CONSUMED_NO_REFUND','manifest_sha256':hashlib.sha256(canonical(m)).hexdigest()}
  result={'schema_version':1,'session_id':sid,'job_number':0,'mode':'ANALYSIS','status':'VERIFIED_BYTES_TRACE_INCOMPLETE'if partial else'VERIFIED','original_query_request_id':'worker','audit_request_id':'auditor','audit':{'attempt':{k:m[k]for k in('campaign_id','block','cell_id','attempt_id')},'artifact_prefix':'prefix','manifest_sha256':assignment['manifest_sha256'],'auditor_code_sha256':'c','auditor_source_sha256':'s','trace_reader_sha256':'t','trace_integrity_status':'INCOMPLETE'if partial else'COMPLETE','trace_audit':{'complete':not partial},'byte_verification_complete':True,'objects':[{**obj,'verification':'DOWNLOADED_FULL_OBJECT_SHA256'}],'object_count':1,'expected_object_count':1,'expected_total_bytes':1,'total_bytes_full_get_verified':1}}
  start={'session_id':sid,'auditor_code_sha256':'c','auditor_source_sha256':'s','session_source_sha256':'r','audit_request_id':'auditor'};end={**start,'status':'CLOSED','next_job_number':1,'jobs_succeeded':0 if partial else 1,'jobs_failed':1 if partial else 0};docs={'START':start,'END':end,'CLOSE':{'session_id':sid,'next_job_number':1},'job0':{'session_id':sid,'job_number':0,'mode':'ANALYSIS','manifest':m},'result0':result};dispatch={'block':'analysis','source_manifest_sha256':'s','dispatch_kind':'ARCHIVE_AUDITOR_SESSION','charge':'CONSUMED_NO_REFUND','function_arn':'arn','published_function_version':'1','package_sha256':'c'};terminal={'block':'analysis','session_id':sid,'terminal_status':'PARTIAL'if partial else'COMPLETED'}
  return sid,dispatch,terminal,[assignment],docs,b,{aid:req},{aid:{'observation':obs}},audit
 def test_real_production_audit_validator_complete_and_expected_partial(self):
  for partial in(False,True):
   args=self.fixture(partial);self.assertEqual(validate_session_wire(*args),set(args[6]))
 def test_partial_byteproof_error_scope_counts_and_startbinding_fail(self):
  for bad in('bytes','error','reserve','counts','startrequest','source','terminal'):
   args=list(self.fixture(True));docs=args[4]
   if bad=='bytes':docs['result0']['audit']['byte_verification_complete']=False
   if bad=='error':docs['result0']['audit']['trace_integrity_status']='ERROR'
   if bad=='reserve':docs['job0']['manifest']['block']='reserve'
   if bad=='counts':docs['END']['jobs_failed']=0
   if bad=='startrequest':docs['START']['audit_request_id']='foreign'
   if bad=='source':docs['START']['auditor_source_sha256']='foreign'
   if bad=='terminal':args[2]['terminal_status']='COMPLETED'
   with self.subTest(bad=bad),self.assertRaises(Exception):validate_session_wire(*args)
if __name__=='__main__':unittest.main()
