"""Issue a root decision for a validated Q-only six-document candidate pack."""
import datetime,hashlib,importlib.util,json,sys
from pathlib import Path
r=Path(__file__).resolve().parents[1];sys.path.insert(0,str(r/'python'))
from actions import atomic_create_json,campaign_lock
b=r/'Q/runtime99-cohort-observer-transition-v1/graph-issuer-v4'
p=b/'emit_graph_pack_v4.py';raw=p.read_bytes();assert hashlib.sha256(raw).hexdigest()=='9337352ac6da8404a4c9e7ee3110870dc24dc92a178f7c2dd75ba44d8c694c10'
s=importlib.util.spec_from_file_location('reviewed_graph_emitter_v4',p);m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
def ref(p):
 body=p.read_bytes();return {'path':str(p.relative_to(r)),'bytes':len(body),'sha256':hashlib.sha256(body).hexdigest()}
mr=ref(b/'actual-input-manifest-v1.json');cr=ref(r/m.CAP_BOOT)
assert cr['sha256']=='fd674865461a0c5ca73289bbc5f71d8411980ef520ee639746c6168ffe9ac889'
g=m.validate_inputs(r,mr,cr)
d={'campaign_id':'lambda-granular-v3-capture-r10','schema_version':1,'schema':m.DECISION_SCHEMA,'status':m.DECISION_STATUS,'mode':'Q_ONLY_CANDIDATE_PACK_EMISSION','reviewed_by':'root','reviewed_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'manifest_ref':mr,'preflight_ref':g['preflight_ref'],'emitter_ref':ref(p),'cap_bootstrap_candidate_ref':cr,'planned_target_paths':m.TARGETS,'candidate_pack_path':m.PACK,'authority':{'candidate_pack_emission':True,'canonical_writes':False,'activation_installed':False,'deployment_authorized':False,'campaign_admission':False,'cloud_calls':False,'query_invoked':False},'review_scope':'Exact six candidate documents and bootstrap beforeimage only; actual V9 closure and publication/source/native checks required by the pinned emitter. Separate reviewed installation and ordinary admission gates remain required.'}
with campaign_lock(r):
 m.validate_inputs(r,mr,cr)
 target=b/'root-candidate-pack-decision-v1.json';atomic_create_json(target,d)
 m.validate_decision(r,str(target.relative_to(r)),ref(target)['sha256'],g,cr)
print(json.dumps({'status':d['status'],'decision_ref':ref(target),'manifest_ref':mr,'cap_bootstrap_ref':cr,'canonical_writes':False,'cloud_calls':False}))
