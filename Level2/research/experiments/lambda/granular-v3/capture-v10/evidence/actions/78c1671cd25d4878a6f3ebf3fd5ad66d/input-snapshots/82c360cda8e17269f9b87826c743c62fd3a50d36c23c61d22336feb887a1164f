"""Shared exact thin-subject resolver; no native source scan, lock, SDK or writes."""
import hashlib,json
from pathlib import Path
HERE=Path(__file__).resolve().parent
COMPOSITION_SHA='4043e5f263fd1c437b74a7d021124605917f426ca0d318850464d32931854090'
TOOLS=('validate.py','subjects.py','guard.py','projection.py','bind.py','run_proof.py','check_parser.py','install_context.py','review_subject.py')
BOUND=None
BOUND_SHA=None
LOGICAL=('python/calibration_epoch_auditor_contract.json','python/output_fixture_contract.py','python/campaign.py','python/calibration_epoch_admission.py','python/presend_resolution.py')
def need(ok,code):
 if not ok:raise ValueError(code)
def checked(root,reference):
 name=Path(reference['path']);need(not name.is_absolute()and '..'not in name.parts,'SUBJECT_REF_CONTAINMENT');path=root/name
 for p in(path,*path.parents):need(not p.is_symlink(),'SUBJECT_REF_SYMLINK')
 need(type(reference['bytes'])is int and 0<=reference['bytes']<=32*1024*1024,'SUBJECT_METADATA_CAP')
 with path.open('rb')as stream:raw=stream.read(reference['bytes']+1)
 need(len(raw)==reference['bytes']and hashlib.sha256(raw).hexdigest()==reference['sha256'],'SUBJECT_BYTES_CHANGED');return raw

def configure_bound(name,expected):
 global BOUND,BOUND_SHA
 need(isinstance(expected,str)and len(expected)==64,'EXACT_BOUND_SHA_REQUIRED');p=Path(name);need(not p.is_absolute()and '..'not in p.parts and p.is_relative_to('evidence/qualification/worker-role-timing-platform-bound-contexts'),'EXACT_BOUND_NAMESPACE');BOUND=name;BOUND_SHA=expected

def load_bound(root):
 need(BOUND is not None,'EXACT_BOUND_REQUIRED')
 root=Path(root).resolve();path=root/BOUND
 for p in(path,*path.parents):need(not p.is_symlink(),'SUBJECT_REF_SYMLINK')
 with path.open('rb')as stream:raw=stream.read(1024*1024+1)
 need(len(raw)<=1024*1024 and hashlib.sha256(raw).hexdigest()==BOUND_SHA,'BOUND_PLAN_CHANGED');value=json.loads(raw)
 need(value['output_directory']==str(Path(BOUND).parent/'proof'),'EXACT_PROOF_OUTPUT_DIRECTORY')
 resolve_composition(root,value)
 value['bound_plan_sha256']=BOUND_SHA;return value
def actual_ref(root,file):
 relative=file.relative_to(root)
 for p in (file,*file.parents):need(not p.is_symlink(),'SUBJECT_REF_SYMLINK')
 raw=file.read_bytes();return {'path':str(relative),'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()}

def resolve_composition(root,plan):
 """One authority join: frozen composition determines proof AND install vectors."""
 root=Path(root).resolve();inventory_path=HERE/'inventory.json';inventory_ref=actual_ref(root,inventory_path)
 need(plan.get('bundle_inventory_ref')==inventory_ref,'EXACT_PIPELINE_INVENTORY_REQUIRED');inventory=json.loads(checked(root,inventory_ref))
 comp_name=str((HERE/'composition.json').relative_to(root));matches=[r for r in inventory['files']if r['path']==comp_name];need(len(matches)==1,'FROZEN_COMPOSITION_REF_REQUIRED')
 raw=checked(root,matches[0]);need(hashlib.sha256(raw).hexdigest()==COMPOSITION_SHA,'EXACT_FROZEN_COMPOSITION_REQUIRED');composition=json.loads(raw);rows=composition['source_files']
 need(len(rows)==78 and len({r['active_path']for r in rows})==78,'EXACT_78_FROZEN_ROWS')
 need(composition.get('source_operation_count')==6 and composition.get('with_pointer_operations')==7,'EXACT_OPERATION_METADATA_COUNTERS')
 candidates=[{'expected_active_path':r['active_path'],'candidate_ref':r['candidate_ref']}for r in rows]
 changed=[{'target':r['active_path'],'before_ref':r['before_ref'],'after_ref':r['candidate_ref']}for r in rows if (r['candidate_ref']['sha256'],r['candidate_ref']['bytes'])!=(r['before_ref']['sha256'],r['before_ref']['bytes'])]
 need(len(changed)==6 and {r['target']for r in changed}=={'python/worker_roles.py','python/calibration_epoch_admission.py','python/calibration_epoch_auditor_contract.json','python/controller.py','python/model_production_adapter/runtime/adapter-pins.json','python/platform_logs.py'},'EXACT_SIX_FROZEN_CHANGES')
 need(plan.get('candidate_source_rows')==candidates and plan.get('changed_source_rows')==changed,'PROOF_INSTALL_FULL_VECTOR_MISMATCH')
 for row in rows:checked(root,row['candidate_ref'])
 for key in ('baseline_source_freeze_ref','baseline_build_ref','baseline_pointer_ref','historical_review_ref','controller_only_dependency_refs'):
  need(plan.get(key)==composition[key],'FROZEN_CONTEXT_FIELD_CHANGED:'+key)
 expected_tools={}
 for name in TOOLS:
  expected=actual_ref(root,HERE/name);declared=[r for r in inventory['files']if r['path']==expected['path']];need(declared==[expected],'FROZEN_TOOL_BYTES_CHANGED:'+name);checked(root,expected);expected_tools[name]=expected
 need(plan.get('tool_refs')==expected_tools,'EXACT_FULL_TOOL_MAP_REQUIRED')
 contract_ref=next(r['candidate_ref']for r in rows if r['active_path']=='python/calibration_epoch_auditor_contract.json');contract=json.loads(checked(root,contract_ref));need(len(contract['managed_source_hashes'])==64,'EXACT_64_MANAGED')
 by_name={r['active_path']:r['candidate_ref']for r in rows}
 need(all(by_name[n]['sha256']==h for n,h in contract['managed_source_hashes'].items()),'MANAGED_SOURCE_VECTOR_CHANGED')
 review_ref=plan['genuine_source_review_ref'];pointer_ref=plan['genuine_pointer_ref'];parser_ref=plan['independent_parser_ref'];review=json.loads(checked(root,review_ref));pointer=json.loads(checked(root,pointer_ref));parser=json.loads(checked(root,parser_ref))
 need(review.get('status')=='BOUNDED_GO_FOR_CALIBRATION_EPOCH_AUDITOR_SOURCE_COMPATIBILITY_NOT_CLOUD_ADMISSION'and review.get('source_contract_ref')==dict(contract_ref,path='python/calibration_epoch_auditor_contract.json')and review.get('source_inventory_ref')==inventory_ref and review.get('managed_source_hashes')==contract['managed_source_hashes']and review.get('controller_only_dependency_refs')==composition['controller_only_dependency_refs'],'ACTUAL_REVIEW_FULL_COMPOSITION_JOIN')
 need(pointer=={'review_ref':review_ref},'EXACT_ACTUAL_POINTER_JOIN')
 need(parser.get('schema')=='FINITE_SOURCE_PARSER_REVIEW_V1'and parser.get('status')=='GO_SOURCE_ONLY'and parser.get('findings')==[]and parser.get('test_result',{}).get('exit_code')==0 and parser.get('candidate_inventory_sha256')==inventory_ref['sha256']and parser.get('contract_sha256')==contract_ref['sha256']and parser.get('review_ref')==review_ref and parser.get('pointer_ref')==pointer_ref,'ACTUAL_PARSER_FULL_COMPOSITION_JOIN')
 runtime=json.loads(checked(root,by_name['python/calibration_epoch_runtime_binding.json']))['runtime_identity'];need(plan.get('runtime_identity')==runtime,'EXACT_RETAINED_RUNTIME_BINDING')
 return composition

def resolve_candidate_subject(root,plan):
 root=Path(root).resolve();composition=resolve_composition(root,plan);by_name={r['active_path']:r['candidate_ref']for r in composition['source_files']}
 return {logical:root/by_name[logical]['path']for logical in LOGICAL}
