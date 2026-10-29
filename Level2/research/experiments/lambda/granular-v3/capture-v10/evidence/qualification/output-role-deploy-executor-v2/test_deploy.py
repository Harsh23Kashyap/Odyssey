import sys
sys.dont_write_bytecode=True
import contextlib,json,tempfile,unittest
from pathlib import Path
import deploy as d
class Client:
 def __init__(self,lost=False):self.lost=lost;self.creates=[];self.obj=None;self.tags=None
 def create_function(self,**kw):
  self.creates.append(kw);self.tags=kw['Tags'];self.obj={'State':'Active','Version':'1','Description':kw['Description'],'FunctionArn':'arn:aws:lambda:r:a:function:name:1'}
  if self.lost:raise ConnectionError('lost response')
  return self.obj
 def list_versions_by_function(self,**kw):return {'Versions':[{'Version':'$LATEST'},{'Version':'1'}] if self.obj else []}
 def get_function_configuration(self,**kw):return self.obj
 def list_tags(self,**kw):return {'Tags':self.tags}
class Test(unittest.TestCase):
 def spec(self):return {'memory_mb':1769,'function_name':'name','create_function_configuration':{'FunctionName':'name'},'tags':{'worker_role':'output'},'s3_code':{'bucket':'b','key':'k','version_id':None}}
 def test_create_once_lost_response_reconcile_and_resume_no_duplicate(self):
  with tempfile.TemporaryDirectory() as td:
   p=Path(td);c=Client(True);a=d.create_one(c,self.spec(),p,'approval',sleep=lambda _:None);b=d.create_one(c,self.spec(),p,'approval',sleep=lambda _:None)
   self.assertEqual(a,b);self.assertEqual(len(c.creates),1);self.assertTrue(c.creates[0]['Publish']);self.assertIn('Code',c.creates[0]);self.assertEqual(a['version'],'1');self.assertTrue((p/'1769-intent.json').exists())
 def test_intent_mismatch_and_ambiguous_no_recreate(self):
  with tempfile.TemporaryDirectory() as td:
   p=Path(td);c=Client();d.create_one(c,self.spec(),p,'approval',sleep=lambda _:None)
   with self.assertRaisesRegex(ValueError,'INTENT_CHANGED'):d.create_one(c,self.spec(),p,'other',sleep=lambda _:None)
   c.obj=None
   with self.assertRaisesRegex(ValueError,'NO_RECREATE'):d.create_one(c,self.spec(),p,'approval',sleep=lambda _:None)
   self.assertEqual(len(c.creates),1)
 def test_s3_layer_or_invoke_mutation_not_in_executor_calls(self):
  import ast
  tree=ast.parse(Path(d.__file__).read_text());calls={n.func.attr for n in ast.walk(tree) if isinstance(n,ast.Call) and isinstance(n.func,ast.Attribute)}
  self.assertFalse(calls & {'invoke','publish_layer_version','update_function_code','delete_function','publish_version'})
if __name__=='__main__':unittest.main()

class FullExecutor(unittest.TestCase):
 def test_two_function_workflow_sdk1_archives_before_create_and_resume(self):
  from unittest.mock import patch
  import types,base64
  from botocore.exceptions import ClientError
  with tempfile.TemporaryDirectory() as td:
   root=Path(td).resolve();here=root/'evidence/qualification/executor';here.mkdir(parents=True);package=root/'package.zip';package.write_bytes(b'zip');bundle=root/'source.tar.gz';bundle.write_bytes(b'source');freeze=root/'freeze.json';freeze.write_text(json.dumps({'source_bundle':{'path':'source.tar.gz','sha256':d.sha(bundle),'bytes':6}}));events=[];configs=[]
   pin={'layer_arn':'arn:aws:lambda:us-west-1:356764711652:layer:shared:1','layer':'b'*64,'package':d.sha(package)};plan={'profile':'edinburgh-shyam','account':'356764711652','region':'us-west-1','iam_role_arn':'arn:aws:iam::356764711652:role/approved','shared_telemetry_layer_arn':pin['layer_arn'],'functions':[]}
   for memory in (1769,10240):plan['functions'].append({'memory_mb':memory,'function_name':'output-'+str(memory),'create_function_configuration':{'FunctionName':'output-'+str(memory)},'tags':{'worker_role':'output'}})
   objects={};tags={}
   class Lambda:
    def get_function_configuration(self,**kw):
     if kw['FunctionName'] not in objects:raise ClientError({'Error':{'Code':'ResourceNotFoundException'}},'GetFunctionConfiguration')
     return objects[kw['FunctionName']]
    def get_layer_version_by_arn(self,**kw):return {'LayerVersionArn':pin['layer_arn'],'Version':1,'Content':{'CodeSha256':base64.b64encode(bytes.fromhex(pin['layer'])).decode()},'CompatibleArchitectures':['x86_64'],'CompatibleRuntimes':['provided.al2023']}
    def create_function(self,**kw):
     events.append('create');name=kw['FunctionName'];objects[name]={'FunctionName':name,'Version':'1','State':'Active','Description':kw['Description'],'FunctionArn':'arn:aws:lambda:us-west-1:356764711652:function:'+name+':1'};tags[name]=kw['Tags'];return objects[name]
    def list_versions_by_function(self,**kw):return {'Versions':[objects[kw['FunctionName']]]}
    def list_tags(self,**kw):return {'Tags':tags[kw['Resource'].split(':')[-1]]}
   client=Lambda()
   class Session:
    def client(self,name,config):
     configs.append(config.retries['total_max_attempts'])
     if name=='lambda':return client
     if name=='s3':return object()
     if name=='sts':return types.SimpleNamespace(get_caller_identity=lambda:{'Account':plan['account'],'Arn':'arn:aws:iam::356764711652:user/harsh'})
     return types.SimpleNamespace(get_role=lambda **kw:{'Role':{'Arn':plan['iam_role_arn']}})
   def archive(s3,cfg,path,digest,size):events.append('archive');return {'bucket':'bucket','key':'content/'+digest,'sha256':digest,'bytes':size,'version_id':None,'verification':'DOWNLOADED_FULL_OBJECT_SHA256'}
   def validate(root,data,metadata):self.assertEqual(len(metadata['functions']),2);self.assertEqual(metadata['function_invocation_count'],0)
   issuer=types.SimpleNamespace(PIN=pin,validate_metadata=validate);data={'config':{'aws':{'role_name':'approved'}},'source_freeze_path':freeze,'package_path':package};prepared=({},'approval',issuer,plan,data);remote=types.SimpleNamespace(_upload_representation=archive)
   with patch.object(d,'ROOT',root),patch.object(d,'HERE',here),patch.object(d,'prepare',return_value=prepared),patch.object(d,'isolated_remote',return_value=contextlib.nullcontext(remote)),patch.dict(sys.modules,{'boto3':types.SimpleNamespace(Session=lambda **kw:Session())}):
    result=d.execute(root/'approval',here/'run');self.assertEqual(events,['archive','archive','create','create']);self.assertEqual(result['function_invocation_count'],0);d.execute(root/'approval',here/'run');self.assertEqual(events.count('create'),2)
   self.assertTrue(all(c==1 for c in configs))
