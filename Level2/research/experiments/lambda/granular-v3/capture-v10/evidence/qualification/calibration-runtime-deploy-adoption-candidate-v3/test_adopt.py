import contextlib,hashlib,importlib.util,json,sys,tempfile,types,unittest
from pathlib import Path
from unittest.mock import patch
H=Path(__file__).resolve().parent;REAL=H.parents[2];sys.path.insert(0,str(REAL/'python'))
s=importlib.util.spec_from_file_location('adoption',H/'adopt.py');a=importlib.util.module_from_spec(s);s.loader.exec_module(a)
CFG={'aws':{'region':'us-west-1','account':'123'}}
INDEX={'functions':[{'function_name':'retained'+str(i),'version':'1'}for i in range(4)],'telemetry_layer':{'layer_name':'qualified-layer','version':2}}
class Client:
 def __init__(self,service):self.meta=types.SimpleNamespace(service_model=types.SimpleNamespace(service_name=service))
 def _make_api_call(self,op,params):return {'ResponseMetadata':{'HTTPStatusCode':200},'Account':'123'}
class API(unittest.TestCase):
 def test_exact_native_read_calls_evidence_and_no_retry(self):
  with tempfile.TemporaryDirectory()as t:
   d=Path(t)
   with a.read_api_guard(CFG,INDEX,d,Client)as proofs:
    for service,op,params in a.allowed_calls(CFG,INDEX):Client(service)._make_api_call(op,params)
    self.assertEqual(len(proofs),10)
    with self.assertRaisesRegex(ValueError,'OUTSIDE'):Client('sts')._make_api_call('GetCallerIdentity',{})
   self.assertEqual(len(list(d.glob('*.json'))),10)
 def test_layer_download_locator_redacted_before_disk_native_object_unchanged(self):
  response={'ResponseMetadata':{'HTTPStatusCode':200},'Content':{'Location':'https://temporary.invalid/?X-Amz-Signature=SECRET_SENTINEL','CodeSha256':'keepcode'},'LayerVersionArn':'keeparn'}
  class Layer(Client):
   def _make_api_call(self,op,params):return response if op=='GetLayerVersion'else{'ResponseMetadata':{'HTTPStatusCode':200},'Account':'123'}
  with tempfile.TemporaryDirectory()as t:
   directory=Path(t)
   with a.read_api_guard(CFG,INDEX,directory,Layer):
    for service,operation,params in a.allowed_calls(CFG,INDEX):
     actual=Layer(service)._make_api_call(operation,params)
     if operation=='GetLayerVersion':self.assertIs(actual,response)
   text=''.join(p.read_text()for p in directory.glob('*.json'));self.assertNotIn('SECRET_SENTINEL',text);self.assertNotIn('https://temporary.invalid',text);self.assertIn('REDACTED_PRESIGNED_DOWNLOAD_LOCATOR',text);self.assertIn('keepcode',text);self.assertIn('keeparn',text);self.assertIn('SECRET_SENTINEL',response['Content']['Location'])
 def test_mutation_query_s3_and_wrong_version_refuse(self):
  for service,op,params in [('lambda','Invoke',{}),('lambda','CreateFunction',{}),('lambda','UpdateFunctionConfiguration',{}),('s3','GetObject',{}),('lambda','GetFunctionConfiguration',{'FunctionName':'retained0','Qualifier':'$LATEST'})]:
   with self.subTest(op=op),tempfile.TemporaryDirectory()as t:
    with self.assertRaisesRegex(ValueError,'OUTSIDE'):
     with a.read_api_guard(CFG,INDEX,Path(t),Client):Client(service)._make_api_call(op,params)
 def test_missing_required_call_or_wrong_account_refuse(self):
  with tempfile.TemporaryDirectory()as t:
   with self.assertRaisesRegex(ValueError,'EVIDENCE_MISSING'):
    with a.read_api_guard(CFG,INDEX,Path(t),Client):pass
   class Wrong(Client):
    def _make_api_call(self,op,params):return {'ResponseMetadata':{'HTTPStatusCode':200},'Account':'foreign'}
   with self.assertRaisesRegex(ValueError,'ACCOUNT_CHANGED'):
    with a.read_api_guard(CFG,INDEX,Path(t),Wrong):Wrong('sts')._make_api_call('GetCallerIdentity',{})
class Auth(unittest.TestCase):
 def params(self):return {'tokenInput':{'clientId':'CLIENT_SENTINEL','refreshToken':'REFRESH_SECRET_SENTINEL','grantType':'refresh_token'}}
 def test_native_nested_refresh_before_sts_returns_original_and_redacts_all(self):
  response={'ResponseMetadata':{'HTTPStatusCode':200,'RequestId':'request-123','RetryAttempts':0},'tokenOutput':{'accessToken':'ACCESS_SECRET_SENTINEL','secretAccessKey':'KEY_SECRET_SENTINEL'}};params=self.params()
  class Refresh(Client):
   def _make_api_call(self,op,p):
    if op=='GetCallerIdentity':self.refresh=Refresh('signin')._make_api_call('CreateOAuth2Token',params);return {'ResponseMetadata':{'HTTPStatusCode':200},'Account':'123'}
    if op=='CreateOAuth2Token':return response
    return super()._make_api_call(op,p)
  with tempfile.TemporaryDirectory()as t:
   d=Path(t)
   with a.read_api_guard(CFG,INDEX,d,Refresh)as proofs:
    sts=Refresh('sts');sts._make_api_call('GetCallerIdentity',{});self.assertIs(sts.refresh,response)
    for svc,op,p in a.allowed_calls(CFG,INDEX)[1:]:Refresh(svc)._make_api_call(op,p)
    self.assertEqual(len(proofs),10)
    with self.assertRaisesRegex(ValueError,'ONCE'):Refresh('signin')._make_api_call('CreateOAuth2Token',params)
   saved=''.join(x.read_text()for x in d.glob('*.json'))
   for secret in('CLIENT_SENTINEL','REFRESH_SECRET_SENTINEL','ACCESS_SECRET_SENTINEL','KEY_SECRET_SENTINEL'):self.assertNotIn(secret,saved)
   auth=json.loads((d/'auth-refresh.json').read_bytes());self.assertEqual(auth['http_status'],200);self.assertEqual(auth['request_id'],'request-123')
 def test_wrong_auth_shapes_grants_and_late_refresh_refuse(self):
  for params in ({'tokenInput':{'clientId':'x','refreshToken':'y','grantType':'authorization_code'}},{'tokenInput':{'clientId':'x','refreshToken':'' ,'grantType':'refresh_token'}},{'tokenInput':{'clientId':'x','refreshToken':'y','grantType':'refresh_token','extra':'x'}},{'refreshToken':'x'}):
   with self.subTest(params=params),tempfile.TemporaryDirectory()as t:
    with self.assertRaisesRegex(ValueError,'AUTH_REFRESH'):
     with a.read_api_guard(CFG,INDEX,Path(t),Client):Client('signin')._make_api_call('CreateOAuth2Token',params)
  with tempfile.TemporaryDirectory()as t:
   with self.assertRaisesRegex(ValueError,'ONCE'):
    with a.read_api_guard(CFG,INDEX,Path(t),Client):Client('sts')._make_api_call('GetCallerIdentity',{});Client('signin')._make_api_call('CreateOAuth2Token',self.params())
class Transaction(unittest.TestCase):
 def fixture(self,root,mode):
  def put(name,v):return a.create(root,name,v)
  put('evidence/control/stop-request.json',{'original':'stop'});indexref=put('evidence/deployment/cal/index.json',INDEX);prior=put('evidence/actions/prior/terminal.json',{'status':'SUCCEEDED'});gi=put('evidence/deployment/generic/index.json',{'generic':True});bridge={'fixture':'currentcontroller-retainedruntime'}
  protected=a.snapshot(root,['evidence/raw/'+b+'.jsonl'for b in a.BLOCKS]+['evidence/audit/'+k for k in a.KEYS]+['evidence/control/stop-request.json',indexref['path'],gi['path']]);tool=put('packet/tool.json',{})
  actual={'tool_ref':tool,'index':INDEX,'protected':protected,'controller_bridge':bridge,'calibration_index_ref':indexref,'prior_generic_terminal_ref':prior,'prior_generic_index_ref':gi,'context_refs':[]}
  sr=put('packet/subject.json',actual);rr=put('packet/review.json',{'status':'ROOT_APPROVED_EXACT_READONLY_CALIBRATION_RUNTIME_DEPLOY_ADOPTION','subject_ref':sr,'tool_ref':tool})
  from actions import campaign_lock
  marked=[];campaign=types.SimpleNamespace(configuration=lambda root:CFG,campaign_lock=campaign_lock,mark_gate=lambda root,name,r:marked.append(r),require_gate=lambda *args:None)
  def deploy(root,cfg,purpose=None):
   self.assertEqual(purpose,'calibration')
   for svc,op,params in a.allowed_calls(CFG,INDEX):Client(svc)._make_api_call(op,params)
   if mode=='ledger':put('evidence/raw/calibration.jsonl',{'unexpected':'append'})
   if mode=='bridge':return {'controller_generation_bridge':{},'artifact_paths':[root/indexref['path']]}
   return {'functions':4,'telemetry_extension_status':'DEPLOYED','controller_generation_bridge':bridge,'artifact_paths':[root/indexref['path']]}
  return actual,sr,rr,campaign,types.SimpleNamespace(deploy=deploy),marked
 def test_real_native_action_only_marks_success_and_keeps_lineage(self):
  for mode in('okay','ledger','bridge'):
   with self.subTest(mode=mode),tempfile.TemporaryDirectory()as t:
    root=Path(t).resolve();actual,sr,rr,campaign,controller,marked=self.fixture(root,mode)
    bc=types.ModuleType('botocore.client');bc.BaseClient=Client
    with patch.object(a,'native',return_value=(campaign,controller,None,None)),patch.object(a,'subject',return_value=actual),patch.object(a,'guard',return_value=contextlib.nullcontext()),patch.dict(sys.modules,{'botocore.client':bc}):
     if mode=='okay':
      result=a.execute(root,sr,rr);self.assertEqual(len(marked),1);receipt=marked[0];self.assertEqual(receipt['status'],'SUCCEEDED');self.assertEqual(result['query_invocations'],0);self.assertIn(actual['prior_generic_index_ref']['path'],[x['path']for x in receipt['outputs']]);self.assertEqual(sum('read-api-'in x['path']for x in receipt['outputs']),10)
     else:
      with self.assertRaises(Exception):a.execute(root,sr,rr)
      self.assertEqual(marked,[])
     self.assertFalse((root/'evidence/control/stop-resumed.json').exists())
 def test_ack_and_symlink_refuse(self):
  with tempfile.TemporaryDirectory()as t:
   root=Path(t).resolve();a.create(root,'evidence/control/stop-resumed.json',{})
   with self.assertRaisesRegex(ValueError,'ACK'):a.snapshot(root,[])
if __name__=='__main__':unittest.main()
