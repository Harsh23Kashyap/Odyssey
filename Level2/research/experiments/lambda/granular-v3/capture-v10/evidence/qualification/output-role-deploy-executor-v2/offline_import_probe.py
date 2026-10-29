"""Fresh-process actual dependency/validator probe; all AWS imports are forbidden."""
import sys
sys.dont_write_bytecode=True
import base64,copy,hashlib,importlib.abc,importlib.util,io,json,tempfile,types
from pathlib import Path
class AWSForbidden(importlib.abc.MetaPathFinder):
 def find_spec(self,fullname,path=None,target=None):
  if fullname.split('.')[0] in ('boto3','botocore'):raise AssertionError('AWS_IMPORT_FORBIDDEN')
sys.meta_path.insert(0,AWSForbidden())
spec=importlib.util.spec_from_file_location('real_executor_probe',Path(__file__).with_name('deploy.py'));d=importlib.util.module_from_spec(spec);spec.loader.exec_module(d)
foreign={name:types.ModuleType(name) for name in d.DEPENDENCIES}
for name,module in foreign.items():module.__file__='/foreign/'+name+'.py';sys.modules[name]=module
before_path=list(sys.path)
with tempfile.TemporaryDirectory() as td:
 temp=Path(td);payload=b'exact complete bytes';p=temp/'object';p.write_bytes(payload)
 class S3:
  def head_object(self,**kw):return {'ContentLength':len(payload),'ETag':'"fixed"'}
  def get_object(self,**kw):return {'Body':io.BytesIO(payload),'ContentLength':len(payload),'ETag':'"fixed"'}
 with d.isolated_remote() as remote:
  assert remote is sys.modules['remote_archive'] and remote is not foreign['remote_archive']
  proof=remote._upload_representation(S3(),{'aws':{'bucket':'synthetic','artifact_prefix':'campaigns/synthetic'}},p,hashlib.sha256(payload).hexdigest(),len(payload))
  assert proof['verification']=='DOWNLOADED_FULL_OBJECT_SHA256'
 assert all(sys.modules[name] is module for name,module in foreign.items()) and sys.path==before_path
 # Exercise the real v5 issuer and pinned original worker validator on explicit
 # synthetic AWS-shaped metadata. This does not run make_plan/prepare or AWS.
 issuer=d.load(d.ISSUER,d.ISSUER_SHA,'actual_v5_metadata_probe');package=temp/'package';package.write_bytes(b'zip');catalog=temp/'catalog';catalog.write_text('{}');specs=[];rows=[]
 for memory in issuer.MEMORIES:
  name='synthetic-output-'+str(memory);cfg={'FunctionName':name,'Runtime':'provided.al2023','Role':'synthetic-role','Handler':'bootstrap','Timeout':900,'MemorySize':memory,'Architectures':['x86_64'],'EphemeralStorage':{'Size':10240},'Environment':{'Variables':{}},'Layers':[issuer.PIN['layer_arn']]};tags={'campaign':'synthetic','source_freeze':issuer.PIN['source_freeze'],'worker_role':'output','build_manifest':issuer.PIN['build_manifest']};specs.append({'memory_mb':memory,'function_name':name,'create_function_configuration':cfg,'tags':tags});actual=copy.deepcopy(cfg);actual.update(Layers=[{'Arn':issuer.PIN['layer_arn'],'CodeSize':123}],Version='1',State='Active',CodeSize=3,FunctionArn=f"arn:aws:lambda:{issuer.PIN['region']}:{issuer.PIN['account']}:function:{name}:1",CodeSha256=base64.b64encode(bytes.fromhex(issuer.PIN['package'])).decode());rows.append({'memory_mb':memory,'function_name':name,'role':'output','version':'1','tags':tags,'configuration':actual})
 metadata={'status':'OUTPUT_ROLE_LIVE_METADATA_CAPTURED','profile':issuer.PIN['profile'],'account':issuer.PIN['account'],'region':issuer.PIN['region'],'function_invocation_count':0,'functions':rows,'shared_layer':{'arn':issuer.PIN['layer_arn'],'version':1,'CodeSha256':base64.b64encode(bytes.fromhex(issuer.PIN['layer'])).decode(),'CompatibleArchitectures':['x86_64'],'CompatibleRuntimes':['provided.al2023']}};raw=copy.deepcopy(metadata);data={'config':{'campaign_id':'synthetic'},'function_specs':specs,'package_path':package,'function_prefix':'synthetic-output','fixture_catalog_path':catalog};result=issuer.validate_metadata(d.ROOT,data,metadata);assert result['status']=='OUTPUT_ROLE_LIVE_METADATA_CAPTURED' and metadata==raw
print(json.dumps({'status':'FRESH_ACTUAL_IMPORT_AND_METADATA_PASS','aws_imports':0,'foreign_modules_restored':True,'path_restored':True,'full_bytes_verification':proof['verification'],'synthetic_metadata_validated':True}))
