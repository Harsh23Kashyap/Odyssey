"""Resume exactly two unfinished archive artifacts; preserve original evidence."""
from pathlib import Path
import argparse, hashlib, importlib.util, json
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
OLD = 'evidence/qualification/output-package-archive-v1'
OLD_SOURCE_SHA = 'f7341323384c3d5d30d1465cea0ebbba6b61c332070fb7328f60bcc570ad40d0'
OLD_PLAN_SHA = 'dc8350b03fc0b5f6cd0b828d8a55b16bde7d9b9d2aba7176cc874f395907b81b'
PRIOR = {
 'failure.json':'27915a47085db013a102f33495de9a67cc0c2dd879d1e612ff1c5a7791828c81',
 'worker.zip.receipt.json':'c546ab427a7b134ee27950681d65ec9ee3d83fa55d1a10f71c970447d9e61dee',
 'telemetry-layer.zip.receipt.json':'4c7366f8a0ede4c8bb41986f77083243a6ca457cfcb47a4d67a345c2ccde56be',
}
DONE = ('worker.zip','telemetry-layer.zip')
REMAINING = ('build-manifest.json','package-proof.json')
OUT = 'evidence/qualification/output-package-archive-resume-v2/actual-r3'
def need(ok, code):
 if not ok: raise ValueError(code)
def sha(path): return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def load_original(root):
 path = root/OLD/'archive_package.py'
 need(sha(path)==OLD_SOURCE_SHA,'ORIGINAL_ARCHIVER_CHANGED')
 spec=importlib.util.spec_from_file_location('output_archive_resume_original',path)
 module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
 return module
def validate_proof(proof, row, cfg):
 need(isinstance(proof,dict),'PROOF_NOT_OBJECT')
 need(proof.get('verification')=='DOWNLOADED_FULL_OBJECT_SHA256' and proof.get('sha256')==row['sha256'] and proof.get('bytes')==row['bytes'],'FULL_GET_NOT_VERIFIED')
 need(proof.get('bucket')==cfg['aws']['bucket'] and proof.get('key')==cfg['aws']['artifact_prefix'].rstrip('/')+'/local-cache/objects/'+row['sha256'],'REMOTE_IDENTITY_SCOPE_CHANGED')
 need(isinstance(proof.get('etag'),str) and bool(proof['etag']),'REMOTE_ETAG_MISSING')
 state,version=proof.get('version_state'),proof.get('version_id')
 need((state=='VERSIONED' and isinstance(version,str) and version not in ('','null')) or (state=='UNVERSIONED' and version is None) or (state=='NULL_VERSION' and version=='null'),'REMOTE_VERSION_STATE_INVALID')
 if state!='VERSIONED':need(isinstance(proof.get('mutation_limit'),str) and bool(proof['mutation_limit']),'MUTABLE_OBJECT_LIMIT_MISSING')
def validate(root):
 old=load_original(root);planpath=old.plain(root,OLD+'/archive-plan.json')
 need(sha(planpath)==OLD_PLAN_SHA,'ORIGINAL_PLAN_CHANGED')
 plan=json.loads(planpath.read_bytes());cfg=old.validate(root,plan)
 prior=old.plain(root,OLD+'/actual-r3')
 need({p.name for p in prior.iterdir()}==set(PRIOR),'PRIOR_DIRECTORY_CONTENTS_CHANGED')
 refs=[];proofs=[]
 for name,h in PRIOR.items():need(sha(old.plain(root,OLD+'/actual-r3/'+name))==h,'PRIOR_RECEIPT_CHANGED:'+name)
 failure=json.loads((prior/'failure.json').read_bytes())
 need(failure=={'error_class':'AttributeError','lambda_invocations':0,'schema_version':1,'status':'FAILED_PARTIAL_RECEIPTS_RETAINED','verified_artifact_count':2},'PRIOR_FAILURE_CHANGED')
 for name in DONE:
  path=prior/(name+'.receipt.json');receipt=json.loads(path.read_bytes());row=plan['artifacts'][name]
  need(receipt.get('schema_version')==1 and receipt.get('artifact_name')==name and receipt.get('source')==row and receipt.get('aws_sdk_total_max_attempts')==1,'PRIOR_RECEIPT_SOURCE_CHANGED')
  validate_proof(receipt.get('remote_verification'),row,cfg)
  refs.append({'path':str(path.relative_to(root)),'sha256':sha(path),'verification_origin':'PRIOR_COMPLETED_FULL_GET_NOT_REREAD_BY_RESUME'})
  proofs.append(receipt)
 return old,plan,cfg,refs,proofs
def safe_error(error):
 chain=[];seen=set();current=error
 while current is not None and id(current)not in seen and len(chain)<8:
  seen.add(id(current));response=getattr(current,'response',None)
  chain.append({'class':type(current).__name__,'aws_error_code':(response.get('Error')or{}).get('Code') if isinstance(response,dict)else None})
  current=current.__cause__ if current.__cause__ is not None else current.__context__
 return chain
def apply(root):
 old,plan,cfg,prior_refs,proofs=validate(root);out=old.plain(root,OUT)
 need(not out.exists(),'RESUME_OUTPUT_EXISTS');out.mkdir(parents=True,exist_ok=False)
 try:
  remote=old.load_remote(root);s3=old.explicit_s3(cfg)
  for name in REMAINING:
   row=plan['artifacts'][name]
   proof=remote._upload_representation(s3,cfg,old.plain(root,row['path']),row['sha256'],row['bytes'],sealed=False)
   validate_proof(proof,row,cfg)
   receipt={'schema_version':1,'artifact_name':name,'source':row,'remote_verification':proof,'aws_sdk_total_max_attempts':1}
   old.save(out/(name+'.receipt.json'),receipt);proofs.append(receipt)
  validate(root)
  result={'schema_version':1,'status':'FOUR_ARTIFACTS_FULL_GET_VERIFIED_ACROSS_ORIGINAL_AND_RESUME_NOT_DEPLOYED','prior_receipt_references':prior_refs,'artifacts':proofs,'newly_verified_artifacts':list(REMAINING),'prior_artifacts_not_reread':list(DONE),'original_failure_path':OLD+'/actual-r3/failure.json','original_failure_sha256':PRIOR['failure.json'],'original_script_sha256':OLD_SOURCE_SHA,'original_plan_sha256':OLD_PLAN_SHA,'resume_script_sha256':sha(Path(__file__)),'lambda_invocations':0,'active_files_changed':False,'gates_changed':False}
  old.save(out/'archive-proof.json',result);return result
 except BaseException as error:
  try:old.save(out/'failure.json',{'schema_version':1,'status':'FAILED_RESUME_PARTIAL_RECEIPTS_RETAINED','error_chain':safe_error(error),'new_verified_artifact_count':len(proofs)-2,'prior_receipt_references':prior_refs,'lambda_invocations':0})
  except BaseException as receipt_error:
   if hasattr(error,'add_note'):error.add_note('Failure receipt could not be persisted: '+type(receipt_error).__name__)
  raise
def main():
 parser=argparse.ArgumentParser();parser.add_argument('--root',type=Path,required=True);parser.add_argument('--script-sha',required=True);parser.add_argument('--apply',action='store_true');a=parser.parse_args()
 need(sha(Path(__file__))==a.script_sha,'RESUME_SCRIPT_CHANGED');root=a.root.resolve()
 if a.apply:result=apply(root)
 else:
  old,plan,cfg,refs,proofs=validate(root);need(not old.plain(root,OUT).exists(),'RESUME_OUTPUT_EXISTS')
  result={'status':'RESUME_PREFLIGHT_VALIDATED_NO_NETWORK','completed_prior_artifacts':list(DONE),'remaining_artifacts':list(REMAINING),'prior_receipt_references':refs,'aws_calls':0,'lambda_invocations':0}
 print(json.dumps(result,sort_keys=True))
if __name__=='__main__':main()
