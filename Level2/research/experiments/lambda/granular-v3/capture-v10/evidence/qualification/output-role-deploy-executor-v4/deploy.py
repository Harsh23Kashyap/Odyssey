"""Proposal: exact two create-only auxiliary functions; no Invoke/PublishLayer/index/gate writes."""
import sys
sys.dont_write_bytecode=True
import contextlib,types
import argparse,base64,hashlib,importlib.util,json,os,time,uuid
from pathlib import Path
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
ISSUER=ROOT/'evidence/qualification/output-only-deployment-v2/deployment-plan-windowed-v5/output_role_deployment.py'
ISSUER_SHA='2901e74e3e3ae4d6955e882fade70e5652bfa69de192433fb8240b17c77f041d'
REMOTE=ROOT/'python/remote_archive.py'
REMOTE_SHA='b16659fa8def2faccf58c8a4fc039b7cca24f96de4921e66a7aed92494c3a66a'
DEPENDENCIES={'actions':('python/actions.py','256d959947b9c82ca0d4e314879b98b7b452cfff6a61b8bf72060fe3733e084b'),'archive':('python/archive.py','9aba9ab42299ff3bcdf19af7ee779e461caba8fc9666fc9a6bbe43234394a02f'),'remote_archive':('python/remote_archive.py',REMOTE_SHA)}
LEGACY_PINS={'evidence/qualification/output-role-deploy-executor-v2/apply-r1/1769-intent.json': '60579bff5aa609fbab8d79095bea18a755034ca6fb1e2f5c291e930d025e4f28', 'evidence/qualification/output-role-deploy-executor-v2/apply-r1/1769-create-response.json': '842723faffa331cfe109b7fc6b6a1ea57b6f198a0294d4abd9d3e58d4a33c66e', 'evidence/qualification/output-role-deploy-executor-v2/apply-r1/both-fresh-before-create.json': 'bd786f2799361c21a47447d49354acaf39e183b66fc3becb3d27198b6c45cb03', 'evidence/qualification/output-role-deploy-executor-v2/root-approval-r1.json': '4147a8a409033b498d9f1cb5ffb94453d71a59fea460a29523cae9d0cf23971f', 'evidence/qualification/output-role-deploy-executor-v2/apply-r1/source-bundle-fullget-c65f47a5061f4035b4dd9b7d1da39106.json': '73a82c3739f51b90ae0ee5d1e7df6bf75546b29bbfeee55d3ab77f53d65537ab', 'evidence/qualification/output-role-deploy-executor-v2/apply-r1/worker-package-fullget-efdf800c642f4cf0a6150161f19ae41e.json': 'a9c887537bf3f6465c9448898e2a8c100a61c211a5a3eb419468dd3e63e2f65e'}
def need(ok,code):
 if not ok:raise ValueError(code)
def sha(p):
 h=hashlib.sha256()
 with Path(p).open('rb') as f:
  for b in iter(lambda:f.read(1048576),b''):h.update(b)
 return h.hexdigest()
def safe(p):
 p=Path(p);p=p if p.is_absolute() else ROOT/p;need(not any('reserve' in part.lower() or 'confirmation' in part.lower() for part in p.parts),'PROTECTED_SCOPE');need('..' not in p.parts and p.is_relative_to(ROOT/'evidence/qualification'),'PATH_SCOPE');q=Path(p.anchor)
 for part in p.parts[1:]:q/=part;need(not q.is_symlink(),'PATH_SYMLINK')
 return p
def bound(ref):
 p=safe(ref['path']);need(sha(p)==ref['sha256'],'INPUT_CHANGED');return p
def save(p,v):
 need(not p.exists() and not p.is_symlink(),'RECEIPT_EXISTS')
 with p.open('x') as f:json.dump(v,f,sort_keys=True,indent=2,default=str);f.flush();os.fsync(f.fileno())
def load(p,pin,name):
 need(sha(p)==pin,'MODULE_CHANGED');spec=importlib.util.spec_from_file_location(name,p);m=importlib.util.module_from_spec(spec);exec(compile(p.read_bytes(),str(p),'exec'),m.__dict__);need(Path(m.__file__).resolve()==p.resolve(),'MODULE_ORIGIN');return m
@contextlib.contextmanager
def isolated_remote():
    names=tuple(DEPENDENCIES)
    previous={name:sys.modules.get(name) for name in names}
    present={name:name in sys.modules for name in names}
    old_path=list(sys.path)
    loaded={}
    try:
        for name,(rel,pin) in DEPENDENCIES.items():
            path=ROOT/rel
            cursor=Path(path.anchor)
            for part in path.parts[1:]:
                cursor/=part;need(not cursor.is_symlink(),'REMOTE_DEPENDENCY_PATH_SYMLINK:'+name)
            need(not path.is_symlink() and path.is_file() and sha(path)==pin,'REMOTE_DEPENDENCY_CHANGED:'+name)
            module=types.ModuleType(name);module.__file__=str(path);module.__package__=''
            sys.modules[name]=module
            exec(compile(path.read_bytes(),str(path),'exec'),module.__dict__)
            need(Path(module.__file__).resolve()==path.resolve() and sha(path)==pin,'REMOTE_DEPENDENCY_ORIGIN_CHANGED:'+name)
            loaded[name]=module
        yield loaded['remote_archive']
        for name,(rel,pin) in DEPENDENCIES.items():
            need(sys.modules.get(name) is loaded[name] and sha(ROOT/rel)==pin,'REMOTE_DEPENDENCY_CHANGED_DURING_USE:'+name)
    finally:
        sys.path[:]=old_path
        for name in names:
            if present[name]:sys.modules[name]=previous[name]
            else:sys.modules.pop(name,None)

def error_code(error):
 r=getattr(error,'response',None);return str(r.get('Error',{}).get('Code')) if isinstance(r,dict) else None
def absent(client,name):
 try:client.get_function_configuration(FunctionName=name)
 except Exception as e:
  if error_code(e)=='ResourceNotFoundException':return True
  raise
 return False
def exact_published_configuration(actual,spec,intent,version,*,create_response=False):
 need(isinstance(version,str) and version.isascii() and version.isdigit() and int(version)>0,'EXACT_PUBLISHED_VERSION_REQUIRED')
 need(isinstance(actual,dict),'PUBLISHED_CONFIGURATION_INVALID')
 expected_arn='arn:aws:lambda:us-west-1:356764711652:function:'+spec['function_name']
 if not create_response:expected_arn+=':'+version
 need(actual.get('FunctionName')==spec['function_name'] and actual.get('Version')==version and actual.get('FunctionArn')==expected_arn,'PUBLISHED_IDENTITY_MISMATCH')
 need(actual.get('Description')=='root-reviewed-output-intent-'+intent['intent_id'],'INTENT_DESCRIPTION_MISMATCH')
 need(actual.get('CodeSha256')==base64.b64encode(bytes.fromhex(spec['s3_code']['sha256'])).decode(),'PUBLISHED_PACKAGE_MISMATCH')
 for key,value in spec['create_function_configuration'].items():
  observed=actual.get(key)
  if key=='Layers':
   need(isinstance(observed,list) and len(observed)==1 and isinstance(observed[0],dict),'PUBLISHED_LAYER_SHAPE')
   observed=[r.get('Arn') for r in observed]
  need(observed==value,'PUBLISHED_CONFIGURATION_MISMATCH:'+key)
 return actual

def wait_published(client,spec,intent,response,sleep=time.sleep):
 version=response.get('Version') if isinstance(response,dict) else None
 exact_published_configuration(response,spec,intent,version,create_response=True)
 for ordinal in range(12):
  try:
   actual=client.get_function_configuration(FunctionName=spec['function_name'],Qualifier=version)
   exact_published_configuration(actual,spec,intent,version)
   arn=actual['FunctionArn'].rsplit(':',1)[0]
   tags=client.list_tags(Resource=arn)['Tags']
   need(all(tags.get(k)==v for k,v in {**spec['tags'],'deployment_intent':intent['intent_id']}.items()),'PUBLISHED_INTENT_TAGS_MISMATCH')
   if actual.get('State')=='Active' and actual.get('LastUpdateStatus') in (None,'Successful'):return actual,tags
  except Exception as e:
   if error_code(e)!='ResourceNotFoundException':raise
  sleep(2)
 raise ValueError('EXACT_PUBLISHED_VERSION_NOT_READY_NO_RECREATE')
def copy_metadata(row):
 # Request IDs/HTTP headers change on each live read; preserve saved raw metadata.
 value=json.loads(json.dumps(row));value.get('configuration',{}).pop('ResponseMetadata',None);return value

def create_one(client,spec,out,approval_sha,sleep=time.sleep):
 ip=out/(str(spec['memory_mb'])+'-intent.json');terminal=out/(str(spec['memory_mb'])+'-metadata.json')
 need(not ip.is_symlink() and not terminal.is_symlink(),'INTENT_SYMLINK')
 if ip.exists():intent=json.loads(ip.read_bytes());need(intent['approval_sha256']==approval_sha and intent['spec']==spec,'INTENT_CHANGED')
 else:
  intent={'status':'CREATE_INTENT','intent_id':uuid.uuid4().hex,'approval_sha256':approval_sha,'spec':spec};save(ip,intent)
  args=dict(spec['create_function_configuration']);tags={**spec['tags'],'deployment_intent':intent['intent_id']};args.update(Publish=True,Tags=tags,Description='root-reviewed-output-intent-'+intent['intent_id'],Code={'S3Bucket':spec['s3_code']['bucket'],'S3Key':spec['s3_code']['key']})
  if spec['s3_code'].get('version_id') is not None:args['Code']['S3ObjectVersion']=spec['s3_code']['version_id']
  try:response=client.create_function(**args);save(out/(str(spec['memory_mb'])+'-create-response.json'),response)
  except Exception as error:
   save(out/(str(spec['memory_mb'])+'-create-error.json'),{'error_class':type(error).__name__,'error_code':error_code(error),'recovery':'Metadata reconciliation only; never repeat CreateFunction for this intent.'})
   # A definite or ambiguous failure never authorizes another CreateFunction.
   # Matching published metadata is the sole recovery evidence.
 response_path=out/(str(spec['memory_mb'])+'-create-response.json')
 need(response_path.is_file() and not response_path.is_symlink(),'DURABLE_CREATE_RESPONSE_REQUIRED_NO_RECREATE')
 response=json.loads(response_path.read_bytes())
 actual,tags=wait_published(client,spec,intent,response,sleep);need(actual.get('Description')=='root-reviewed-output-intent-'+intent['intent_id'],'INTENT_DESCRIPTION_MISMATCH')
 row={'memory_mb':spec['memory_mb'],'function_name':spec['function_name'],'role':'output','version':str(actual['Version']),'configuration':actual,'tags':tags}
 if terminal.exists():
  prior=json.loads(terminal.read_bytes());prior_compare=copy_metadata(prior);current_compare=copy_metadata(row)
  need(prior_compare==current_compare,'EXISTING_METADATA_CHANGED');return prior
 else:save(terminal,row)
 return row

def prepare(approval_path):
 approval_path=safe(approval_path);approval=json.loads(approval_path.read_bytes());need(approval.get('status')=='ROOT_REVIEWED_OUTPUT_DEPLOYMENT_APPLY' and approval.get('issuer_sha256')==ISSUER_SHA,'REVIEWED_APPROVAL_REQUIRED')
 issuer=load(ISSUER,ISSUER_SHA,'pinned_output_deploy_issuer');plan=json.loads(bound(approval['plan']).read_bytes());need(plan==issuer.make_plan(ROOT),'PLAN_CHANGED');data=issuer.load_output_inputs(ROOT);linux=issuer._linux_proof(ROOT,bound(approval['linux_evidence_marker']).parent,bound(approval['linux_review']),data);need(linux['summary_sha256']==approval['linux_evidence_marker']['sha256'],'LINUX_APPROVAL_CHANGED')
 need(plan['execution']['invoke_count']==0 and len(plan['functions'])==2,'EXACT_TWO_NO_INVOKE_REQUIRED')
 return approval,sha(approval_path),issuer,plan,data

def execute(approval_path,out):
 approval,approval_sha,issuer,plan,data=prepare(approval_path);out=safe(out);
 if out==ROOT/'evidence/qualification/output-role-deploy-executor-v2/apply-r1':
  for rel,pin in LEGACY_PINS.items():
   p=ROOT/rel;need(p.is_file() and not p.is_symlink() and sha(p)==pin,'LEGACY_RECOVERY_EVIDENCE_CHANGED')
 need(out.parent==HERE or out==ROOT/'evidence/qualification/output-role-deploy-executor-v2/apply-r1','OUTPUT_SCOPE');out.mkdir(exist_ok=True)
 import boto3
 from botocore.config import Config
 session=boto3.Session(profile_name=plan['profile'],region_name=plan['region']);cfg=Config(connect_timeout=10,read_timeout=120,retries={'total_max_attempts':1});identity=session.client('sts',config=cfg).get_caller_identity();need(identity['Account']==plan['account'] and identity['Arn'].endswith(':user/harsh'),'AWS_ACCOUNT_IDENTITY');client=session.client('lambda',config=cfg);s3=session.client('s3',config=cfg);role=session.client('iam',config=cfg).get_role(RoleName=data['config']['aws']['role_name'])['Role'];need(role['Arn']==plan['iam_role_arn'],'APPROVED_ROLE_CHANGED')
 layer=client.get_layer_version_by_arn(Arn=plan['shared_telemetry_layer_arn']);shared={'arn':layer['LayerVersionArn'],'version':layer['Version'],'CodeSha256':layer['Content']['CodeSha256'],'CompatibleArchitectures':layer['CompatibleArchitectures'],'CompatibleRuntimes':layer['CompatibleRuntimes']};need(shared=={'arn':issuer.PIN['layer_arn'],'version':1,'CodeSha256':base64.b64encode(bytes.fromhex(issuer.PIN['layer'])).decode(),'CompatibleArchitectures':['x86_64'],'CompatibleRuntimes':['provided.al2023']},'SHARED_LAYER_CHANGED')
 # Full archive prerequisites are acquired only under explicit apply, using the
 # existing conditional content-addressed uploader and complete GET verifier.
 freeze=json.loads(data['source_freeze_path'].read_bytes());bundle=freeze['source_bundle'];artifacts=[('source-bundle',ROOT/bundle['path'],bundle['sha256'],bundle['bytes']),('worker-package',data['package_path'],issuer.PIN['package'],data['package_path'].stat().st_size)]
 proofs={}
 for label,path,digest,size in artifacts:
  need(sha(path)==digest and path.stat().st_size==size,'ARCHIVE_INPUT_CHANGED');
  with isolated_remote() as remote:proof=remote._upload_representation(s3,data['config'],path,digest,size)
  need(proof['verification']=='DOWNLOADED_FULL_OBJECT_SHA256','FULL_ARCHIVE_BYTES_REQUIRED');proofs[label]=proof
  receipt=out/(label+'-fullget-'+uuid.uuid4().hex+'.json');save(receipt,proof)
 fresh=out/'both-fresh-before-create.json'
 if fresh.exists():
  prior=json.loads(fresh.read_bytes());need(prior['approval_sha256']==approval_sha and prior.get('both_absent') is True and prior.get('names')==[s['function_name'] for s in plan['functions']],'FRESH_CHECK_APPROVAL_CHANGED')
 else:
  need(all(absent(client,s['function_name']) for s in plan['functions']),'BOTH_NAMES_MUST_BE_ABSENT');save(fresh,{'approval_sha256':approval_sha,'names':[s['function_name'] for s in plan['functions']],'both_absent':True})
 functions=[]
 for spec in plan['functions']:
  spec=dict(spec,s3_code=proofs['worker-package']);functions.append(create_one(client,spec,out,approval_sha))
 metadata={'status':'OUTPUT_ROLE_LIVE_METADATA_CAPTURED','profile':plan['profile'],'account':plan['account'],'region':plan['region'],'function_invocation_count':0,'shared_layer':shared,'functions':functions};issuer.validate_metadata(ROOT,data,metadata);prepare(approval_path);final=out/'validated-lambda-metadata.json'
 if final.exists():need(json.loads(final.read_bytes())==metadata,'VALIDATED_METADATA_CHANGED')
 else:save(final,metadata)
 return {'status':'TWO_OUTPUT_FUNCTIONS_CREATED_METADATA_VALIDATED','function_invocation_count':0,'layer_published':False,'main_admission':False,'metadata_path':str(out/'validated-lambda-metadata.json')}

def main():
 p=argparse.ArgumentParser();p.add_argument('--approval',type=Path,required=True);p.add_argument('--output',type=Path);p.add_argument('--apply',action='store_true');a=p.parse_args()
 if not a.apply:_,h,_,plan,_=prepare(a.approval);print(json.dumps({'status':'OFFLINE_PREFLIGHT_NO_AWS','approval_sha256':h,'functions':[s['function_name'] for s in plan['functions']],'aws_calls':0}));return
 need(a.output is not None,'OUTPUT_REQUIRED');print(json.dumps(execute(a.approval,a.output),sort_keys=True))
if __name__=='__main__':main()
