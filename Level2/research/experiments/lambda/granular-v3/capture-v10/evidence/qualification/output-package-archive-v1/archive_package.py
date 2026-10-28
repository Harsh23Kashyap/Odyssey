"""Fixed four-artifact offline plan; reuse the existing S3 archive verifier."""
from pathlib import Path
import argparse,hashlib,importlib,json,os,sys
ROOT_REL='evidence/qualification/output-package-archive-v1'
CODE={'python/remote_archive.py':'b16659fa8def2faccf58c8a4fc039b7cca24f96de4921e66a7aed92494c3a66a','python/actions.py':'256d959947b9c82ca0d4e314879b98b7b452cfff6a61b8bf72060fe3733e084b','python/archive.py':'9aba9ab42299ff3bcdf19af7ee779e461caba8fc9666fc9a6bbe43234394a02f'}
CONFIG_SHA='68d26e8c6a005fe9054bf40c4bb4b0dccb923c082979c867f2401735563e43da'
FILES={'worker.zip':(29851112,'7a5b1e96463151f47b032975232bf8503f33c65dbebd2bf63c6c4da621a32268'),'telemetry-layer.zip':(5840594,'613d82e995075e5712363269d3f56a577908a34fa0ee6edb7a8dbbe7faa29db7'),'build-manifest.json':(4934,'2136c0e1a2f83e2850027456039e833c3b48b34a48576b60ec8e19bc78b2f8fb'),'package-proof.json':(3141,'d81a3d5d47c66c65eebdb30afaa05d720ca90ebb5a7d7117c1da7bc1f86c40e9')}
BASE='evidence/build/output-role-package-r3/prepared-r1'
def need(v,c):
 if not v:raise ValueError(c)
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def plain(root,rel):
 rel=Path(rel);need(not rel.is_absolute() and '..' not in rel.parts and not any('reserve' in x.lower() for x in rel.parts),'PATH_SCOPE');p=root
 for x in rel.parts:p=p/x;need(not p.is_symlink(),'SYMLINK_REFUSED')
 return p
def save(p,v):
 with p.open('xb') as f:f.write((json.dumps(v,sort_keys=True,separators=(',',':'))+'\n').encode());f.flush();os.fsync(f.fileno())
def validate(root,plan):
 need(plan.get('status')=='ROOT_REVIEWABLE_FOUR_ARTIFACT_ARCHIVE' and plan.get('script_sha256')==sha(Path(__file__)),'PLAN_OR_SCRIPT_CHANGED');need(sha(plain(root,'config/campaign.json'))==CONFIG_SHA,'CONFIG_CHANGED');cfg=json.loads((root/'config/campaign.json').read_bytes());need({k:cfg['aws'][k] for k in ('profile','account','region','bucket','artifact_prefix')}==plan['aws'],'AWS_SCOPE_CHANGED');need(plan['code']==CODE and plan['artifacts']=={n:{'path':BASE+'/'+n,'bytes':v[0],'sha256':v[1]} for n,v in FILES.items()},'EXACT_ARTIFACT_SCOPE_CHANGED')
 for rel,h in CODE.items():need(sha(plain(root,rel))==h,'ARCHIVER_SOURCE_CHANGED')
 for row in plan['artifacts'].values():p=plain(root,row['path']);need(p.stat().st_size==row['bytes'] and sha(p)==row['sha256'],'ARTIFACT_CHANGED')
 need(Path(plan['receipt_path']).parent==Path(ROOT_REL) and Path(plan['receipt_path']).name=='actual-r3','RECEIPT_SCOPE_CHANGED');return cfg

def explicit_s3(cfg):
 import boto3
 from botocore.config import Config
 session=boto3.Session(profile_name=cfg['aws']['profile'],region_name=cfg['aws']['region']);sdk=Config(connect_timeout=5,read_timeout=10,retries={'total_max_attempts':1,'mode':'standard'});need(session.client('sts',config=sdk).get_caller_identity()['Account']==cfg['aws']['account'],'ACCOUNT_MISMATCH');return session.client('s3',config=sdk)
def load_remote(root):
 old=sys.path[:]
 try:
  sys.path.insert(0,str(root/'python'))
  for name in ('actions','archive','remote_archive'):
   existing=sys.modules.get(name);need(existing is None or Path(existing.__file__).resolve()==root/'python'/(name+'.py'),'FOREIGN_ARCHIVE_MODULE')
  module=importlib.import_module('remote_archive');need(Path(module.__file__).resolve()==root/'python/remote_archive.py','REMOTE_ORIGIN_CHANGED');return module
 finally:sys.path[:]=old

def apply(root,plan):
 cfg=validate(root,plan);output=plain(root,plan['receipt_path']);need(not output.exists(),'RECEIPTS_ALREADY_EXIST');output.mkdir(parents=True,exist_ok=False);remote=load_remote(root);s3=explicit_s3(cfg);proofs=[]
 try:
  for name,row in plan['artifacts'].items():
   # Existing method uses conditional content keys + HEAD/IfMatch complete GET.
   proof=remote._upload_representation(s3,cfg,plain(root,row['path']),row['sha256'],row['bytes'],sealed=False)
   need(proof.get('verification')=='DOWNLOADED_FULL_OBJECT_SHA256' and proof.get('bytes')==row['bytes'] and proof.get('sha256')==row['sha256'],'FULL_GET_NOT_VERIFIED');value={'schema_version':1,'artifact_name':name,'source':row,'remote_verification':proof,'aws_sdk_total_max_attempts':1};save(output/(name+'.receipt.json'),value);proofs.append(value)
  validate(root,plan);result={'schema_version':1,'status':'FOUR_ARTIFACTS_FULL_GET_VERIFIED_NOT_DEPLOYED','artifacts':proofs,'lambda_invocations':0,'active_files_changed':False,'gates_changed':False};save(output/'archive-proof.json',result);return result
 except BaseException as error:
  save(output/'failure.json',{'schema_version':1,'status':'FAILED_PARTIAL_RECEIPTS_RETAINED','error_class':type(error).__name__,'verified_artifact_count':len(proofs),'lambda_invocations':0});raise

def main():
 p=argparse.ArgumentParser();p.add_argument('--root',type=Path,required=True);p.add_argument('--plan',required=True);p.add_argument('--plan-sha',required=True);p.add_argument('--apply',action='store_true');a=p.parse_args();root=a.root.resolve();planfile=plain(root,a.plan);need(sha(planfile)==a.plan_sha,'PLAN_HASH_CHANGED');plan=json.loads(planfile.read_bytes());validate(root,plan);result=apply(root,plan) if a.apply else {'status':'PREFLIGHT_VALIDATED_NO_NETWORK','artifacts':4,'aws_calls':0};print(json.dumps(result,sort_keys=True))
if __name__=='__main__':main()
