import sys
sys.dont_write_bytecode=True
import base64,copy,hashlib,json,tempfile,types,unittest
from pathlib import Path
from unittest.mock import patch
import deploy as d
DIGEST='a'*64
class Client:
 def __init__(self):self.objects={};self.tags={};self.creates=[];self.queries=[]
 def create_function(self,**kw):
  self.creates.append(kw);name=kw['FunctionName'];r={k:v for k,v in kw.items() if k not in ('Code','Publish','Tags')};r.update(Version='1',State='Active',LastUpdateStatus='Successful',FunctionArn='arn:aws:lambda:us-west-1:356764711652:function:'+name+':1',CodeSha256=base64.b64encode(bytes.fromhex(DIGEST)).decode());self.objects[name]=r;self.tags[name]=kw['Tags'];response=copy.deepcopy(r);response['FunctionArn']=response['FunctionArn'].rsplit(':',1)[0];return response
 def get_function_configuration(self,**kw):
  self.queries.append(kw);value=copy.deepcopy(self.objects[kw['FunctionName']]);value['ResponseMetadata']={'RequestId':str(len(self.queries))};return value
 def list_tags(self,**kw):return {'Tags':self.tags[kw['Resource'].split(':')[-1]]}
 def list_versions_by_function(self,**kw):raise AssertionError('ListVersions forbidden')
def spec(memory=1769):
 name='output-'+str(memory)
 return {'memory_mb':memory,'function_name':name,'create_function_configuration':{'FunctionName':name,'MemorySize':memory,'Runtime':'provided.al2023'},'tags':{'worker_role':'output'},'s3_code':{'bucket':'b','key':'k','version_id':None,'sha256':DIGEST}}
class Tests(unittest.TestCase):
 def test_actual_durable_response_against_actual_intent_spec(self):
  root=Path(__file__).resolve().parents[3];old=root/'evidence/qualification/output-role-deploy-executor-v2/apply-r1'
  response=json.loads((old/'1769-create-response.json').read_bytes());intent=json.loads((old/'1769-intent.json').read_bytes());specification=intent['spec'];version=response['Version']
  d.exact_published_configuration(response,specification,intent,version,create_response=True)
  live=copy.deepcopy(response);live['FunctionArn']+=':'+version;live['State']='Active';live['LastUpdateStatus']='Successful'
  d.exact_published_configuration(live,specification,intent,version)
  with self.assertRaisesRegex(ValueError,'IDENTITY_MISMATCH'):d.exact_published_configuration(response,specification,intent,version)
  with self.assertRaisesRegex(ValueError,'IDENTITY_MISMATCH'):d.exact_published_configuration(live,specification,intent,version,create_response=True)
 def test_single_create_exact_version_resume(self):
  with tempfile.TemporaryDirectory() as td:
   c=Client();p=Path(td);a=d.create_one(c,spec(),p,'approval',sleep=lambda _:None);b=d.create_one(c,spec(),p,'approval',sleep=lambda _:None);self.assertEqual(a,b);self.assertEqual(len(c.creates),1);self.assertEqual(c.queries,[{'FunctionName':'output-1769','Qualifier':'1'}]*2)
 def test_missing_or_ambiguous_response_never_recreates(self):
  for response in (None,{}, {'Version':'$LATEST'}, {'Version':'1,2'}):
   with self.subTest(response=response),tempfile.TemporaryDirectory() as td:
    p=Path(td);c=Client();d.save(p/'1769-intent.json',{'approval_sha256':'approval','spec':spec(),'intent_id':'fixed'})
    if response is not None:d.save(p/'1769-create-response.json',response)
    with self.assertRaises(ValueError):d.create_one(c,spec(),p,'approval',sleep=lambda _:None)
    self.assertEqual(c.creates,[]);self.assertEqual(c.queries,[])
 def test_wrong_response_and_live_identity_or_tags_fail_closed(self):
  for field,value in (('FunctionName','foreign'),('Version','2'),('FunctionArn','foreign'),('CodeSha256','foreign'),('MemorySize',1),('Description','foreign')):
   with self.subTest(field=field),tempfile.TemporaryDirectory() as td:
    c=Client();p=Path(td);d.create_one(c,spec(),p,'approval',sleep=lambda _:None);r=json.loads((p/'1769-create-response.json').read_bytes());r[field]=value;(p/'1769-create-response.json').write_text(json.dumps(r))
    with self.assertRaises(ValueError):d.create_one(c,spec(),p,'approval',sleep=lambda _:None)
    self.assertEqual(len(c.creates),1)
  with tempfile.TemporaryDirectory() as td:
   c=Client();p=Path(td);d.create_one(c,spec(),p,'approval',sleep=lambda _:None);c.tags['output-1769']['deployment_intent']='foreign'
   with self.assertRaisesRegex(ValueError,'TAGS_MISMATCH'):d.create_one(c,spec(),p,'approval',sleep=lambda _:None)
   self.assertEqual(len(c.creates),1)
 def test_ambiguous_create_response_absent_refuses(self):
  with tempfile.TemporaryDirectory() as td:
   c=Client()
   def lost(**kw):c.creates.append(kw);raise ConnectionError('lost')
   c.create_function=lost
   with self.assertRaisesRegex(ValueError,'DURABLE_CREATE_RESPONSE_REQUIRED'):d.create_one(c,spec(),Path(td),'approval',sleep=lambda _:None)
   with self.assertRaisesRegex(ValueError,'DURABLE_CREATE_RESPONSE_REQUIRED'):d.create_one(c,spec(),Path(td),'approval',sleep=lambda _:None)
   self.assertEqual(len(c.creates),1)
 def test_full_two_function_execute_and_resume(self):
  import contextlib
  from botocore.exceptions import ClientError
  with tempfile.TemporaryDirectory() as td:
   root=Path(td).resolve();here=root/'evidence/qualification/executor';here.mkdir(parents=True);package=root/'p';package.write_bytes(b'p');bundle=root/'b';bundle.write_bytes(b'b');freeze=root/'f';freeze.write_text(json.dumps({'source_bundle':{'path':'b','sha256':d.sha(bundle),'bytes':1}}));c=Client();events=[]
   plan={'profile':'edinburgh-shyam','account':'356764711652','region':'us-west-1','iam_role_arn':'arn:role','shared_telemetry_layer_arn':'arn:layer','functions':[{k:v for k,v in spec(m).items() if k!='s3_code'} for m in (1769,10240)]};pin={'package':DIGEST,'layer':'b'*64,'layer_arn':'arn:layer'}
   orig=c.get_function_configuration
   def get(**kw):
    if kw['FunctionName'] not in c.objects:raise ClientError({'Error':{'Code':'ResourceNotFoundException'}},'GetFunctionConfiguration')
    return orig(**kw)
   c.get_function_configuration=get;c.get_layer_version_by_arn=lambda **kw:{'LayerVersionArn':'arn:layer','Version':1,'Content':{'Location':'SECRET-DO-NOT-SAVE','CodeSha256':base64.b64encode(bytes.fromhex(pin['layer'])).decode()},'CompatibleArchitectures':['x86_64'],'CompatibleRuntimes':['provided.al2023']}
   class Session:
    def client(self,name,config):
     selftest.assertEqual(config.retries['total_max_attempts'],1)
     return {'lambda':c,'s3':object(),'sts':types.SimpleNamespace(get_caller_identity=lambda:{'Account':plan['account'],'Arn':'arn:aws:iam::356764711652:user/harsh'}),'iam':types.SimpleNamespace(get_role=lambda **kw:{'Role':{'Arn':'arn:role'}})}[name]
   selftest=self
   def archive(s3,cfg,p,h,n):events.append('archive');return {'bucket':'b','key':'k','sha256':DIGEST if p==package else h,'bytes':n,'version_id':None,'verification':'DOWNLOADED_FULL_OBJECT_SHA256'}
   issuer=types.SimpleNamespace(PIN=pin,validate_metadata=lambda root,data,metadata:self.assertEqual(len(metadata['functions']),2));data={'source_freeze_path':freeze,'package_path':package,'config':{'aws':{'role_name':'approved'}}}
   with patch.object(d,'ROOT',root),patch.object(d,'HERE',here),patch.object(d,'prepare',return_value=({},'approval',issuer,plan,data)),patch.object(d,'sha',side_effect=lambda p:DIGEST if Path(p)==package else hashlib.sha256(Path(p).read_bytes()).hexdigest()),patch.object(d,'isolated_remote',return_value=contextlib.nullcontext(types.SimpleNamespace(_upload_representation=archive))),patch.dict(sys.modules,{'boto3':types.SimpleNamespace(Session=lambda **kw:Session())}):
    d.execute(root/'approval',here/'run');d.execute(root/'approval',here/'run')
   self.assertEqual(len(c.creates),2);self.assertEqual(events,['archive']*4);self.assertNotIn('SECRET-DO-NOT-SAVE',(here/'run/validated-lambda-metadata.json').read_text())
if __name__=='__main__':unittest.main()
