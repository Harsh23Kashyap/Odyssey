python3 -B - <<'PY'
from pathlib import Path
import sys,json,hashlib
C=Path('Level2/research/experiments/lambda/granular-v3/capture-v10').resolve();sys.path.insert(0,str(C/'python'));import actions
Q=C/'evidence/qualification/current-output-w-complete-qualification-v1';T=C/'evidence/qualification/current-output-t-successor-preparer-v1'
def ref(p):return {'path':str(p.relative_to(C)),'bytes':p.stat().st_size,'sha256':hashlib.sha256(p.read_bytes()).hexdigest()}
def f(r):
 files=[Q/n for n in ('qualify_complete_W_v1.py','bind_actual_complete_W_v1.py','qualification-only-candidate-v1.yml','qualification-inputs-UNBOUND-v1.json','test_complete_W_qualification_v1.py','test_bind_complete_W_v1.py')]+[T/n for n in ('bind_actual_full_W_v2.py','test_full_W_T_binding_v2.py')]
 doc={'schema':'complete-W-qualification-only-tested-preparation-v1','status':'TESTED_UNBOUND_NOT_APPROVED','files':[ref(p)for p in files],'tests':{'action_id':'b19d2174560a4e3090930b3052cef620','counts':{'complete_native_source_retirement':8,'qualification_preservation_resource_arguments':9,'new_binder_public_entrypoint':2},'synthetic_metadata_not_real_qualification':True},'root_retirement_proof':ref(C/'evidence/qualification/current-output-w-hosted-v4/96m-qualification-review-retirement-v1.json'),'actual_build_run_id':'42251752090','native_rebuilds':0,'cloud_calls':0,'future_artifact_assumed':False,'remaining':['actual successful native build artifact and selected metadata/logs','root exact bound review and workflow refs','fresh scoped preservation URLs if enabled','root activation only after actual sparse preflight']};(Q/'tested-preparation-v1.json').write_text(json.dumps(doc,indent=2,sort_keys=True)+'\n');return doc
print(actions.run_action(C,'record-tested-complete-W-qualification-only-closure',['record-tested-closure'],f,inputs=[],why='Freeze exact tested evidence candidate; no approval, launch, or qualification issuance.'))
PY