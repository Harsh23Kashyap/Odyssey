"""Issue the exact non-admitting prefreeze review for the reviewed final controller stage."""
import hashlib,importlib.util,json,sys
from pathlib import Path
r=Path(__file__).resolve().parents[1];sys.path.insert(0,str(r/'python'));b=r/'Q/runtime99-cohort-observer-transition-v1';s=b/'source-contract-candidate-v8';review=s/'root-review-v1/review.json'
d=json.loads(review.read_bytes());assert d['status']=='ROOT_REVIEWED_STAGED_INTEGRATION_FOR_OFFLINE_QUALIFICATION_ONLY'
def ref(p):
 raw=p.read_bytes();return {'path':str(p.relative_to(r)),'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()}
assert d['contract_ref']==ref(s/'source-contract-candidate-v1.json')
p=s/'staged/python/current_native_qualification_transition.py';spec=importlib.util.spec_from_file_location('reviewed_final_prefreeze_gate',p);gate=importlib.util.module_from_spec(spec);sys.modules[spec.name]=gate;exec(compile(p.read_bytes(),str(p),'exec'),gate.__dict__)
allocation=json.loads((r/'config/telemetry-allocation-contract-v2.json').read_bytes());manifest_ref=ref(s/'staged-manifest-v1.json');actual=gate.preflight_runtime99_controller_successor(r,allocation,manifest_ref)
rawpath=s/'raw-hosted-prefreeze-result-v1.json';assert not rawpath.exists();rawpath.write_text(json.dumps(actual,sort_keys=True,indent=2)+'\n')
out=r/'evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1/controller-runtime99-cohort-observer-v1/prefreeze-source-root-review-v1.json';assert not out.exists();out.parent.mkdir(parents=True,exist_ok=True)
v={'schema':'runtime99-controller-prefreeze-source-plan-root-review-v1','status':'ROOT_REVIEWED_RUNTIME99_CONTROLLER_PREFREEZE_SOURCE_PLAN','reviewed_by':'root','parent_runtime':actual['runtime_parent'],'staged_manifest_ref':manifest_ref,'preflight_result_ref':ref(rawpath),'allowed_source_paths':actual['source_patch_paths'],'source_patch_map':actual['source_patch_map'],'native_parent_proof_refs':actual['prior_native_proof_refs'],'source_contract_ref':ref(s/'source-contract-candidate-v1.json'),'source_review_ref':ref(review),'campaign_admission':False,'deployment_authorized':False,'dispatch_authorized':False,'query_invoked':False}
out.write_text(json.dumps(v,sort_keys=True,indent=2)+'\n');print(json.dumps({'status':v['status'],'review_ref':ref(out),'raw_result_ref':ref(rawpath)}))
