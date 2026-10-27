import io,json,pathlib,sys,tempfile,types,unittest,uuid
from unittest.mock import Mock,patch
HERE=pathlib.Path(__file__).resolve().parent;sys.path.insert(0,str(HERE));sys.path.insert(0,str(HERE.parents[2]/'python'))
import archive_auditor_session as core
from session_s3_proxy import SessionS3Proxy
from botocore.exceptions import ReadTimeoutError,SSLError,ClientError

def error(code,status):return ClientError({'Error':{'Code':code},'ResponseMetadata':{'HTTPStatusCode':status}},'operation')
class Body:
 def __init__(self,data,partial=False):self.raw=io.BytesIO(data);self.partial=partial;self.reads=0;self.closed=False
 def read(self,n):
  self.reads+=1
  if self.partial and self.reads==2:raise ReadTimeoutError(endpoint_url='s3')
  return self.raw.read(4 if self.partial else n)
 def close(self):self.closed=True
class Backend:
 def __init__(self):
  self.store={};self.puts=[];self.gets=[];self.put_errors=[];self.get_errors=[];self.bodies=[];self.overrides={}
  self.meta=types.SimpleNamespace(config=types.SimpleNamespace(connect_timeout=5,read_timeout=30,retries={'total_max_attempts':1,'mode':'standard'}))
 def put_object(self,**kwargs):
  self.puts.append(kwargs);key=kwargs['Key'];outcome=self.put_errors.pop(0)if self.put_errors else None
  if outcome=='commit-timeout':self.store[key]=kwargs['Body'];raise ReadTimeoutError(endpoint_url='s3')
  if outcome:raise outcome
  if key in self.store:raise error('PreconditionFailed',412)
  self.store[key]=kwargs['Body'];return {'ResponseMetadata':{'HTTPStatusCode':200}}
 def get_object(self,**kwargs):
  self.gets.append(kwargs);key=kwargs['Key'];outcome=self.get_errors.pop(0)if self.get_errors else None
  if isinstance(outcome,BaseException):raise outcome
  if key not in self.store:raise error('NoSuchKey',404)
  data=self.store[key];body=Body(data,outcome=='partial');self.bodies.append(body)
  return {'Body':body,'ContentLength':len(data),'ETag':'"actual-etag"','VersionId':'actual-version','ResponseMetadata':{'HTTPStatusCode':200},**self.overrides}
class SessionProxyTests(unittest.TestCase):
 def setUp(self):
  self.t=tempfile.TemporaryDirectory();self.addCleanup(self.t.cleanup);self.root=pathlib.Path(self.t.name).resolve();self.events=[]
  self.owner=object.__new__(core.SessionClient);self.owner.root=self.root;self.owner.s3=Backend();self.backend=self.owner.s3
  self.owner.binding={'bucket':'b','session_prefix':'campaigns/c/auditor-sessions','campaign_id':'c','function_arn':'arn:aws:lambda:r:123:function:f:1','version':'1','code_sha256':'a'*64,'source_sha256':'b'*64}
  self.owner.budget_path=self.root/'analysis-ledger.jsonl';self.owner.sealed_mode=False;self.owner._session_id=None;self.owner.dispatch_admission=lambda row,append:append();self.owner.lambda_client=Mock()
  self.proxy=SessionS3Proxy(self.owner,self.events.append,core.canonical_bytes,core.MAX_JOB_BYTES,sleep=lambda _:None);self.owner.s3=self.proxy
  self.sid=str(uuid.uuid4());self.owner._record_budget(self.sid);self.owner._session_id=self.sid;self.key=self.owner._keys(self.sid)+'/CLOSE.json';self.value={'schema_version':1,'session_id':self.sid,'next_job_number':1}
 def test_original_core_commit_lost_ack_412_exact_get_success_no_invoke(self):
  self.backend.put_errors=['commit-timeout'];proof=self.owner._put_json_immutable(self.key,self.value)
  self.assertEqual(len(self.backend.puts),2);self.assertEqual(len(self.backend.gets),1);self.assertEqual(proof['etag'],'"actual-etag"');self.assertEqual(proof['version_id'],'actual-version');self.assertEqual(proof['bytes'],len(core.canonical_bytes(self.value)));self.owner.lambda_client.invoke.assert_not_called()
  rows=[json.loads(x)for x in self.owner.budget_path.read_bytes().splitlines()];self.assertEqual(len(rows),1)
 def test_pure_transport_miss_then_retry_publish(self):
  self.backend.put_errors=[ReadTimeoutError(endpoint_url='s3')];self.owner._put_json_immutable(self.key,self.value);self.assertEqual(len(self.backend.puts),2);self.assertEqual(len(self.backend.gets),1)
 def test_conflicting_immutable_object_keeps_original_core_rejection(self):
  self.backend.store[self.key]=core.canonical_bytes({'conflict':True})
  with self.assertRaisesRegex(core.SessionAuditError,'IMMUTABLE_PUT_NOT_RECONCILED'):self.owner._put_json_immutable(self.key,self.value)
  self.assertEqual(len(self.backend.puts),1);self.assertEqual(len(self.backend.gets),1)
 def test_partial_get_restarts_complete_body_closes_and_preserves_headers(self):
  self.backend.store[self.key]=core.canonical_bytes(self.value);self.backend.get_errors=['partial'];result=self.owner._get_json(self.key)
  self.assertEqual(len(self.backend.gets),2);self.assertTrue(all(b.closed for b in self.backend.bodies));self.assertEqual(result['_raw_bytes'],core.canonical_bytes(self.value));self.assertEqual(result['_full_get']['version_id'],'actual-version')
 def test_three_transport_attempts_and_no_permission_tls_or_named_fake_retry(self):
  self.backend.put_errors=[ReadTimeoutError(endpoint_url='s3')for _ in range(4)]
  with self.assertRaises(core.SessionAuditError):self.owner._put_json_immutable(self.key,self.value)
  self.assertEqual(len(self.backend.puts),3)
  for exc in (error('AccessDenied',403),SSLError(endpoint_url='s3',error='tls'),type('ReadTimeoutError',(Exception,),{})('fake')):
   self.backend.puts=[];self.backend.put_errors=[exc]
   with self.assertRaises(type(exc)):self.proxy.put_object(Bucket='b',Key=self.key,Body=core.canonical_bytes(self.value),ContentType='application/json',IfNoneMatch='*')
   self.assertEqual(len(self.backend.puts),1)
 def test_get_failures_three_only_and_invalid_http_range_size_never_retry(self):
  self.backend.store[self.key]=core.canonical_bytes(self.value);self.backend.get_errors=[ReadTimeoutError(endpoint_url='s3')for _ in range(4)]
  with self.assertRaises(core.SessionAuditError):self.owner._get_json(self.key)
  self.assertEqual(len(self.backend.gets),3);self.backend.get_errors=[]
  for override in ({'ResponseMetadata':{'HTTPStatusCode':206}},{'ContentRange':'bytes 0-1/3'},{'ContentLength':core.MAX_JOB_BYTES+1},{'ContentLength':1}):
   self.backend.gets=[];self.backend.overrides=override
   with self.assertRaises(RuntimeError):self.proxy.get_object(Bucket='b',Key=self.key)
   self.assertEqual(len(self.backend.gets),1);self.assertTrue(self.backend.bodies[-1].closed)
 def test_scope_unowned_uncharged_protected_and_canonical_only(self):
  for key in (self.key.replace(self.sid,str(uuid.uuid4())),'campaigns/c/reserve/a','other/'+self.sid+'/CLOSE.json'):
   with self.assertRaises(RuntimeError):self.proxy.get_object(Bucket='b',Key=key)
  self.assertFalse(self.backend.gets)
  for changed in ({'IfNoneMatch':None},{'Body':json.dumps(self.value,indent=2).encode()},{'Key':self.key.replace('CLOSE','START')}):
   kwargs={'Bucket':'b','Key':self.key,'Body':core.canonical_bytes(self.value),'ContentType':'application/json','IfNoneMatch':'*',**changed}
   with self.assertRaises(RuntimeError):self.proxy.put_object(**kwargs)
  self.assertFalse(self.backend.puts)
  self.owner.budget_path.write_bytes(b'')
  with self.assertRaisesRegex(RuntimeError,'CHARGE_NOT_UNIQUE'):self.proxy.get_object(Bucket='b',Key=self.key)
 def test_preexisting_or_changed_charged_session_refused(self):
  newer=SessionS3Proxy(self.owner,self.events.append,core.canonical_bytes,core.MAX_JOB_BYTES,sleep=lambda _:None)
  with self.assertRaisesRegex(RuntimeError,'NOT_CURRENT_OWNED'):newer.get_object(Bucket='b',Key=self.key)
  rows=[json.loads(x)for x in self.owner.budget_path.read_bytes().splitlines()];rows[0]['package_sha256']='c'*64;self.owner.budget_path.write_text(json.dumps(rows[0])+'\n')
  with self.assertRaisesRegex(RuntimeError,'CHARGE_BINDING'):self.proxy.get_object(Bucket='b',Key=self.key)
 def test_native_lower_get_cap_still_applies(self):
  self.backend.store[self.key]=core.canonical_bytes({'blob':'x'*(65*1024)})
  with self.assertRaisesRegex(core.SessionAuditError,'OBJECT_SIZE_CAP'):self.owner._get_json(self.key,max_bytes=64*1024)
if __name__=='__main__':unittest.main()

class FactorySeamTests(unittest.TestCase):
 def test_only_returned_s3_is_wrapped_and_all_references_restored(self):
  import postresponse_scope as scope
  import controller,remote_archive
  with tempfile.TemporaryDirectory()as tmp:
   root=pathlib.Path(tmp).resolve();(root/'config').mkdir();cfg={'campaign_id':'c','aws':{'profile':'p','region':'r','account':'123','bucket':'b','artifact_prefix':'campaigns/c'}};(root/'config/campaign.json').write_text(json.dumps(cfg))
   backend=Backend();binding={'bucket':'b','session_prefix':'campaigns/c/auditor-sessions','campaign_id':'c','function_arn':'arn:f:1','version':'1','code_sha256':'a'*64,'source_sha256':'b'*64}
   invoke=Mock();owner=types.SimpleNamespace(s3=backend,binding=binding,budget_path=root/'budget.jsonl',sealed_mode=False,_session_id=None,lambda_client=invoke)
   factory=Mock(return_value=owner);old_verifier=remote_archive.verify_remote_reference
   with patch.object(controller,'create_archive_auditor_client',factory):
    with self.assertRaisesRegex(ValueError,'interrupt'):
     with patch('campaign.configuration',return_value=cfg),scope.installed(root,['--root',str(root),'stress','--limit','1'],root/'log.jsonl'):
      actual=controller.create_archive_auditor_client(root,cfg,object(),'stress');self.assertIs(actual,owner);self.assertIsInstance(owner.s3,SessionS3Proxy);self.assertIs(owner.lambda_client,invoke)
      with self.assertRaisesRegex(RuntimeError,'FACTORY_SCOPE'):controller.create_archive_auditor_client(root,cfg,object(),'overhead')
      self.assertEqual(factory.call_count,1);invoke.invoke.assert_not_called();raise ValueError('interrupt')
    self.assertIs(controller.create_archive_auditor_client,factory);self.assertIs(owner.s3,backend);self.assertIs(remote_archive.verify_remote_reference,old_verifier)
