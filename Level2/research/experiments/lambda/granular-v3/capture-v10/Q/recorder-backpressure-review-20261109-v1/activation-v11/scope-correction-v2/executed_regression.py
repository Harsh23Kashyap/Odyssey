import importlib.util,json,sys,copy,hashlib,datetime
from pathlib import Path
from unittest.mock import patch
cap=Path('/Users/harshkashyap/Projects/Research/University of Edinburgh/Level2/research/experiments/lambda/granular-v3/capture-v10');r=cap/'Q/recorder-backpressure-review-20261109-v1';sys.path.insert(0,str(cap/'python'))
spec=importlib.util.spec_from_file_location('scope_gate_v2',r/'staged/python/current_native_qualification_transition.py');g=importlib.util.module_from_spec(spec);sys.modules[spec.name]=g;spec.loader.exec_module(g)
paths=sorted(g.RUNTIME99_PATCH_ALLOWLIST);assert len(paths)==33
oldraw=(cap/g.CONTROLLER_SOURCE_PARENT_HISTORY['source_freeze_ref']['path']).read_bytes();old=g.source_rows(json.loads(oldraw));native=g.source_rows(json.loads((cap/'evidence/source/objects'/g.RUNTIME99_SOURCE_PARENT['source_freeze_sha256']).read_bytes()));after=dict(old)
files=[]
for p in paths:
 b=(r/'staged'/p).read_bytes();after[p]={'bytes':len(b),'sha256':hashlib.sha256(b).hexdigest()};files.append({'path':p,'parent_runtime_before':native.get(p),'current_controller_before':old.get(p),'after':{**after[p],'mode':420}})
patches=sorted(p for p in set(native)|set(after) if native.get(p)!=after.get(p));pmap={p:{'before':native.get(p),'after':after.get(p)} for p in patches};assert set(patches)<=set(paths)
contract={'schema':'runtime99-cohort-observer-source-contract-candidate-v1','status':'COHORT_OBSERVER_SOURCE_CONTRACT_CANDIDATE_NOT_INSTALLED','controller_source_parent':g.CONTROLLER_SOURCE_PARENT,'immutable_controller_source_parent_snapshots':g.CONTROLLER_SOURCE_PARENT_HISTORY,'parent_runtime':g.RUNTIME99_SOURCE_PARENT,'files':files,'allowed_source_paths':paths,'source_patch_paths':patches,'source_patch_map':pmap,'controller_preimage_delta_paths':sorted(p for p in paths if old.get(p)!=after.get(p)),'campaign_admission':False,'deployment_authorized':False,'native_requalification_claimed':False}
ref={'path':g.RUNTIME99_SOURCE_CONTRACT_PATH,'bytes':1,'sha256':'0'*64};candidate={'source_contract_ref':ref,'source_patch_map':pmap};review={'source_contract_ref':ref,'immutable_controller_source_parent_snapshots':g.CONTROLLER_SOURCE_PARENT_HISTORY}
with patch.object(g,'_ref_for',return_value=ref),patch.object(g,'read_json',return_value=contract):
 assert g._verify_runtime99_composite_source_contract(cap,candidate,review,native,after,patches)==ref
 bad=copy.deepcopy(contract);bad['allowed_source_paths'][-1]=bad['allowed_source_paths'][0]
 with patch.object(g,'read_json',return_value=bad):
  try:g._verify_runtime99_composite_source_contract(cap,candidate,review,native,after,patches)
  except ValueError as e:assert 'RUNTIME99_SOURCE_CONTRACT_SCOPE' in str(e)
  else:raise AssertionError('duplicate accepted')
out=r/'activation-v11/scope-correction-v2';(out/'regression-result.json').write_text(json.dumps({'status':'PASS','finished_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'valid_33_path_contract':'ACCEPTED','duplicate_path_contract':'REJECTED','scope':'Final composite contract validator with in-memory candidate metadata and actual source identities; not full source admission','aws_calls':0,'installed_changes':False},indent=2)+'\n');print((out/'regression-result.json').read_text())
