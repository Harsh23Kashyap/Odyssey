"""Bind genuine future finite64 review/pointer/parser to current3+1 source plan."""
import argparse,hashlib,json,os
from pathlib import Path
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[2]
REVIEW_STATUS='BOUNDED_GO_FOR_CALIBRATION_EPOCH_AUDITOR_SOURCE_COMPATIBILITY_NOT_CLOUD_ADMISSION'
def need(ok,code):
 if not ok:raise ValueError(code)
def sha(raw):return hashlib.sha256(raw).hexdigest()
def canonical(v):return (json.dumps(v,sort_keys=True,indent=2)+'\n').encode()
def path(root,name):
 p=Path(name);need(not p.is_absolute()and'..'not in p.parts,'FINITE_CONTEXT_PATH');q=root
 for part in p.parts:q/=part;need(not q.is_symlink(),'FINITE_CONTEXT_SYMLINK')
 return q
def ref(root,name):
 p=path(root,name);r=p.read_bytes();return {'path':name,'bytes':len(r),'sha256':sha(r)}
def checked(root,r):
 need(ref(root,r['path'])==r,'FINITE_CONTEXT_CHANGED');return path(root,r['path']).read_bytes()
def validate_review(root,composition,review_ref,pointer_ref,parser_ref,inventory_ref):
 review=json.loads(checked(root,review_ref));pointer=json.loads(checked(root,pointer_ref));parser=json.loads(checked(root,parser_ref))
 contract=next(r['candidate_ref']for r in composition['source_files']if r['active_path']=='python/calibration_epoch_auditor_contract.json')
 need(review.get('status')==REVIEW_STATUS and review.get('source_contract_ref')==dict(contract,path='python/calibration_epoch_auditor_contract.json'),'GENUINE_NEW_FINITE64_REVIEW_REQUIRED')
 contract_doc=json.loads(checked(root,contract));need(review.get('managed_source_hashes')==contract_doc['managed_source_hashes']and review.get('controller_only_dependency_refs')==composition['controller_only_dependency_refs']and review.get('source_inventory_ref')==inventory_ref,'REVIEW_FULL_FINITE_SUBJECTS_REQUIRED')
 need(pointer=={'review_ref':review_ref},'GENUINE_CANONICAL_POINTER_REQUIRED')
 need(parser.get('schema')=='FINITE_SOURCE_PARSER_REVIEW_V1'and parser.get('status')=='GO_SOURCE_ONLY'and parser.get('findings')==[]and parser.get('test_result',{}).get('exit_code')==0,'GENUINE_PARSER_REVIEW_REQUIRED')
 need(parser.get('candidate_inventory_sha256')==inventory_ref['sha256']and parser.get('contract_sha256')==contract['sha256']and parser.get('review_ref')==review_ref and parser.get('pointer_ref')==pointer_ref,'PARSER_ACTUAL_CONTEXT_JOIN')
 return True
def bind(root,review_ref,pointer_ref,parser_ref,output):
 root=Path(root).resolve();relative=Path(output);need(relative.is_relative_to('evidence/qualification/worker-role-timing-platform-bound-contexts')and relative.name=='bound-plan.json','BOUND_OUTPUT_NAMESPACE');out=path(root,output);need(not out.parent.exists(),'EXCLUSIVE_NEW_CONTEXT_DIRECTORY')
 composition=json.loads((HERE/'composition.json').read_bytes());inventory_ref=ref(root,str((HERE/'inventory.json').relative_to(root)))
 validate_review(root,composition,review_ref,pointer_ref,parser_ref,inventory_ref)
 for name in ('baseline_source_freeze_ref','baseline_build_ref','historical_review_ref','transition_inventory_ref'):checked(root,composition[name])
 rows=[];changed=[]
 for row in composition['source_files']:
  checked(root,row['before_ref']);checked(root,row['candidate_ref']);rows.append({'expected_active_path':row['active_path'],'candidate_ref':row['candidate_ref']})
  if row['candidate_ref']['sha256']!=row['before_ref']['sha256']:changed.append({'target':row['active_path'],'before_ref':row['before_ref'],'after_ref':row['candidate_ref']})
 need(len(rows)==78 and len(changed)==6 and {r['target']for r in changed}=={'python/worker_roles.py','python/calibration_epoch_admission.py','python/calibration_epoch_auditor_contract.json','python/controller.py','python/model_production_adapter/runtime/adapter-pins.json','python/platform_logs.py'},'EXACT_MINIMAL_SIX_SOURCE_CHANGES')
 contract=json.loads(checked(root,next(r['candidate_ref']for r in composition['source_files']if r['active_path']=='python/calibration_epoch_auditor_contract.json')));need(len(contract['managed_source_hashes'])==64,'EXACT_64_MANAGED')
 by_name={r['expected_active_path']:r['candidate_ref']for r in rows}
 for name,h in contract['managed_source_hashes'].items():need(by_name[name]['sha256']==h,'MANAGED_CANDIDATE_CHANGED')
 value={'schema_version':1,'status':'GENUINE_REVIEW_BOUND_SOURCE_PROOF_INPUTS_NOT_ACTUAL_PROOF','bundle_inventory_ref':inventory_ref,'candidate_source_rows':rows,'changed_source_rows':changed,'genuine_source_review_ref':review_ref,'genuine_pointer_ref':pointer_ref,'independent_parser_ref':parser_ref,'historical_review_ref':composition['historical_review_ref'],'controller_only_dependency_refs':composition['controller_only_dependency_refs'],'baseline_source_freeze_ref':composition['baseline_source_freeze_ref'],'baseline_build_ref':composition['baseline_build_ref'],'baseline_pointer_ref':composition['baseline_pointer_ref'],'output_directory':str(relative.parent/'proof'),'tool_refs':{n:ref(root,str((HERE/n).relative_to(root)))for n in ('validate.py','subjects.py','guard.py','projection.py','bind.py','run_proof.py','check_parser.py','install_context.py','review_subject.py')},'runtime_identity':json.loads(checked(root,by_name['python/calibration_epoch_runtime_binding.json']))['runtime_identity'],'future_native_proof_claimed':False}
 from subjects import resolve_composition
 resolve_composition(root,value)
 out.parent.mkdir(parents=True);(out.parent/'proof').mkdir()
 with out.open('xb')as f:f.write(canonical(value));f.flush();os.fsync(f.fileno())
 return ref(root,output)
if __name__=='__main__':
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--root',required=True,type=Path);p.add_argument('--review-ref',required=True,type=Path);p.add_argument('--pointer-ref',required=True,type=Path);p.add_argument('--parser-ref',required=True,type=Path);p.add_argument('--output',required=True);a=p.parse_args();root=a.root.resolve()
 def get(name):return json.loads(path(root,str(name)).read_bytes())
 print(json.dumps(bind(root,get(a.review_ref),get(a.pointer_ref),get(a.parser_ref),a.output),sort_keys=True,indent=2))
