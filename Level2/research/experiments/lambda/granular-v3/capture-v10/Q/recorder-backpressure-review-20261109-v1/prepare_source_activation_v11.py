"""Stage an exact controller-only source transition; does not activate or dispatch."""
import ast,hashlib,json,os,re,datetime
from pathlib import Path
OUT=Path(__file__).resolve().parent;CAP=OUT.parents[1];BASE=OUT/'activation-v11';stage=OUT/'staged';sha=lambda raw:hashlib.sha256(raw).hexdigest();now=lambda:datetime.datetime.now(datetime.timezone.utc).isoformat()
BASE.mkdir(exist_ok=False);(BASE/'STARTED.json').write_text(json.dumps({'started_utc':now(),'purpose':'Preserve exact preimage and stage reviewed recorder-loss source pins; no installed changes'},indent=2)+'\n')
def preserve(rel):
 src=CAP/rel;dest=BASE/'preimage'/rel;dest.parent.mkdir(parents=True,exist_ok=True);raw=src.read_bytes()
 with dest.open('xb') as f:f.write(raw)
 os.chmod(dest,src.stat().st_mode&0o777)
 return {'path':str(dest.relative_to(CAP)),'bytes':len(raw),'sha256':sha(raw)}
def put(rel,text):
 src=CAP/rel;dest=stage/rel;dest.parent.mkdir(parents=True,exist_ok=True);dest.write_text(text);os.chmod(dest,src.stat().st_mode&0o777 if src.exists() else 0o644);return sha(dest.read_bytes())
def replace_once(source,old,new):
 assert source.count(old)==1,(old,source.count(old));return source.replace(old,new)
def literals(source):
 result={}
 for node in ast.parse(source).body:
  if isinstance(node,ast.Assign):
   for target in node.targets:
    if isinstance(target,ast.Name):
     try:result[target.id]=ast.literal_eval(node.value)
     except (ValueError,TypeError):pass
 return result
pre={rel:preserve(rel) for rel in ['evidence/source/freeze.json','evidence/build/manifest.json','config/campaign.json','python/controller.py','python/campaign.py','python/expected_failure_accounting.py','python/expected_fault_accounting.py','python/current_native_qualification_transition.py','python/runtime99_controller_bridge.py','python/readiness_cell_cap_extension.py']}
parent_controller=pre['python/controller.py']['sha256'];new_controller=sha((stage/'python/controller.py').read_bytes());assert parent_controller=='356ca46ff782d32e1f210260ebb8fc71b2be3b3ff9fb16a1e7431921e0c3a1c3';assert new_controller=='02e766e2deb5d1146b5ebd9cc7bbfd1c8605a0e4f685e5da33f9d749aa1a920a'
stress=(CAP/'python/expected_failure_accounting.py').read_text();old_stress=sha(stress.encode());stress=replace_once(stress,parent_controller,new_controller);new_stress=put('python/expected_failure_accounting.py',stress)
fault=(CAP/'python/expected_fault_accounting.py').read_text();old_fault=sha(fault.encode());fault=replace_once(fault,parent_controller,new_controller);fault=replace_once(fault,old_stress,new_stress);new_fault=put('python/expected_fault_accounting.py',fault)
campaign=(CAP/'python/campaign.py').read_text();campaign=replace_once(campaign,old_stress,new_stress);campaign=replace_once(campaign,old_fault,new_fault);put('python/campaign.py',campaign)
new_base=str(BASE.relative_to(CAP));old_base='Q/application-timing-controlled-fault-quarantine-v2/runtime99-successor-stage-v10';old_review='evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1/controller-runtime99-bridge-candidate-v10/source-transition-root-review-v10.json';new_review=new_base+'/source-transition/source-transition-root-review-v11.json'
new_paths=['tests/test_recorder_capacity_review.py','tests/fixtures/recorder-capacity-loss-v1.json']
def add_set(source,name):
 node=next(n for n in ast.parse(source).body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id==name for t in n.targets));assert isinstance(node.value,ast.Call) and isinstance(node.value.args[0],ast.Set);before=set(ast.literal_eval(node.value.args[0]));assert not before.intersection(new_paths);lines=source.splitlines(keepends=True);end=node.end_lineno-1;assert lines[end].strip()=='})';lines[end]=''.join('    '+repr(p)+',\n' for p in new_paths)+lines[end];return ''.join(lines),before|set(new_paths)
gate=(CAP/'python/current_native_qualification_transition.py').read_text();gate=gate.replace(old_base+'/source-transition-v10/source-transition-candidate-v10.json',new_base+'/source-transition/source-transition-candidate-v11.json').replace(old_base+'/source-transition-v10/source-contract-candidate-v1.json',new_base+'/source-transition/source-contract-candidate-v11.json').replace(old_review,new_review)
gate,gate_test_paths=add_set(gate,'RUNTIME99_TEST_PATCH_PATHS');assert 'and len(paths) == 31' in gate and 'len(files) == 31' in gate;gate=gate.replace('and len(paths) == 31','and len(paths) == 33').replace('len(files) == 31','len(files) == 33')
current={'freeze':pre['evidence/source/freeze.json'],'build':pre['evidence/build/manifest.json']};line=next(l for l in gate.splitlines() if l.startswith('CONTROLLER_SOURCE_CURRENT ='));gate=replace_once(gate,line,'CONTROLLER_SOURCE_CURRENT = '+repr(current))
normalized,count=re.subn(r'(?m)^RUNTIME99_SOURCE_AUTHORITY_SHA256=(?:None|"[0-9a-f]{64}")$','RUNTIME99_SOURCE_AUTHORITY_SHA256=None',gate);assert count==1;authority=sha(normalized.encode());gate=re.sub(r'(?m)^RUNTIME99_SOURCE_AUTHORITY_SHA256=(?:None|"[0-9a-f]{64}")$','RUNTIME99_SOURCE_AUTHORITY_SHA256="'+authority+'"',gate);put('python/current_native_qualification_transition.py',gate)
bridge=(CAP/'python/runtime99_controller_bridge.py').read_text();bridge=bridge.replace(old_base+'/bridge-v10',new_base+'/bridge').replace(old_base+'/source-transition-v10/source-transition-candidate-v10.json',new_base+'/source-transition/source-transition-candidate-v11.json').replace(old_review,new_review);bridge=bridge.replace('/bridge-candidate-v10.json','/bridge-candidate-v11.json').replace('/bridge-root-review-v10.json','/bridge-root-review-v11.json').replace('/bridge-activation-v9.json','/bridge-activation-v11.json');bridge,bridge_paths=add_set(bridge,'ALLOWED_CONTROLLER_PATCHES');put('python/runtime99_controller_bridge.py',bridge)
cap=(CAP/'python/readiness_cell_cap_extension.py').read_text();cap=cap.replace(old_base+'/cap-v10',new_base+'/cap').replace(old_base+'/bridge-v10',new_base+'/bridge');cap=cap.replace('/bootstrap-candidate-v10.json','/bootstrap-candidate-v11.json').replace('/candidate-v10.json','/candidate-v11.json').replace('/root-review-v10.json','/root-review-v11.json').replace('/activation-v9.json','/activation-v11.json').replace('/bridge-candidate-v10.json','/bridge-candidate-v11.json').replace('/bridge-root-review-v10.json','/bridge-root-review-v11.json').replace('/bridge-activation-v9.json','/bridge-activation-v11.json');put('python/readiness_cell_cap_extension.py',cap)
# Prove classifier function/class bodies are untouched; only declared constant pins changed.
logic_checks={}
for rel,allowed in [('python/expected_failure_accounting.py',{'CONTROLLER_REF'}),('python/expected_fault_accounting.py',{'CONTROLLER_REF','V2_ACCOUNTING_REF'}),('python/campaign.py',{'EXPECTED_STRESS_ACCOUNTING_SHA256','EXPECTED_FAULT_ACCOUNTING_SHA256'})]:
 def body(raw):
  tree=ast.parse(raw);tree.body=[n for n in tree.body if not(isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id in allowed for t in n.targets))];return ast.dump(tree,include_attributes=False)
 assert body((CAP/rel).read_text())==body((stage/rel).read_text()),rel;logic_checks[rel]='ONLY_DECLARED_PINS_CHANGED'
# All cap policy values stay unchanged; only TRI locator constants move.
before=literals((CAP/'python/readiness_cell_cap_extension.py').read_text());after=literals(cap);changed_constants={k for k in before if before[k]!=after.get(k)};assert changed_constants<= {'TRI_CANDIDATE_REL','TRI_BOOTSTRAP_CANDIDATE_REL','TRI_REVIEW_REL','TRI_ACTIVATION_REL','TRI_BRIDGE_DIR','TRI_BRIDGE_CANDIDATE_REL','TRI_BRIDGE_REVIEW_REL','TRI_BRIDGE_ACTIVATION_REL'},changed_constants
files=[]
for p in sorted(stage.rglob('*')):
 if p.is_file() and '__pycache__' not in p.parts:files.append({'path':str(p.relative_to(stage)),'bytes':p.stat().st_size,'sha256':sha(p.read_bytes())})
result={'status':'SOURCE_ACTIVATION_V11_STAGED_NOT_INSTALLED','finished_utc':now(),'preimage_refs':pre,'staged_files':files,'classifier_logic_checks':logic_checks,'readiness_changed_locator_constants':sorted(changed_constants),'new_test_paths':new_paths,'source_allowlist_total':33,'native_gate_normalized_authority_sha256':authority,'new_controller_sha256':new_controller,'new_stress_evaluator_sha256':new_stress,'new_fault_evaluator_sha256':new_fault,'installed_source_changed':False,'query_invoked':False,'native_worker_changed':False,'remaining':'Generate complete source/bridge/cap contracts and rekey manifests from these exact bytes; independent review, archive, installed-source checks and normal admission still required.'};(BASE/'staging-result.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps({k:v for k,v in result.items() if k not in ['preimage_refs','staged_files']},indent=2))
