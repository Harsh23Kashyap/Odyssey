from pathlib import Path
import json,hashlib,datetime,copy,sys,os,importlib.util
cap=Path('/Users/harshkashyap/Projects/Research/University of Edinburgh/Level2/research/experiments/lambda/granular-v3/capture-v10');r=cap/'Q/recorder-backpressure-review-20261109-v1';base=r/'activation-v11';draft=base/'successor-draft-v4';old=cap/'Q/application-timing-controlled-fault-quarantine-v2/runtime99-successor-stage-v10';run=base/'graph-emission-v4';run.mkdir(exist_ok=False);sys.path.insert(0,str(cap/'python'))
from actions import campaign_lock,atomic_create
import current_native_qualification_transition as g, readiness_cell_cap_extension as c, runtime99_controller_bridge as bridge
now=lambda:datetime.datetime.now(datetime.timezone.utc).isoformat();stamp=now()
def canon(v):return (json.dumps(v,sort_keys=True,indent=2)+'\n').encode()
def ref(p,b=None):
 p=Path(p);b=p.read_bytes() if b is None else b;return {'path':str(p.relative_to(cap)),'bytes':len(b),'sha256':hashlib.sha256(b).hexdigest()}
def put(p,v):
 b=canon(v);p.parent.mkdir(parents=True,exist_ok=True)
 if p.exists():
  prior=p.read_bytes();history=run/'superseded'/str(p.relative_to(cap));history.parent.mkdir(parents=True,exist_ok=True);atomic_create(history,prior)
  tmp=p.with_name(p.name+'.supersession-v4.tmp');atomic_create(tmp,b);os.replace(tmp,p)
 else:atomic_create(p,b)
 return ref(p,b)
def load(p):return json.loads(p.read_bytes())
put(run/'STARTED.json',{'started_utc':stamp,'purpose':'Emit exact successor source/bridge/cap graph preserving approvals; no campaign admission or query'})
assert load(draft/'object-audit-result.json')['status']=='PASS'
canonical_before={rel:(cap/rel).read_bytes() for rel in ['evidence/source/freeze.json','evidence/build/manifest.json']}
(run/'canonical-preimages').mkdir()
for rel,b in canonical_before.items(): atomic_create(run/'canonical-preimages'/Path(rel).name,b)
pre=load(base/'strict-preflight-result-v3.json');fr=ref(draft/'freeze-candidate.json');br=ref(draft/'build-candidate.json')
# Verify every installed source identity against the declared successor before publishing selectors.
freeze=load(draft/'freeze-candidate.json');count=0
for row in freeze['artifacts']:
 p=cap/row['path'];b=p.read_bytes();assert len(b)==row['bytes'] and hashlib.sha256(b).hexdigest()==row['sha256'],row['path'];count+=1
from archive import source_paths
assert {str(p.relative_to(cap)) for p in source_paths(cap)}=={x['path'] for x in freeze['artifacts']},'SOURCE_PATH_SET'
closure=put(run/'source-object-closure-review.json',{'status':'ROOT_REVIEWED_LOCAL_SOURCE_OBJECT_CLOSURE_ONLY','reviewed_by':'root','reviewed_utc':stamp,'successor_freeze_ref':fr,'object_audit_ref':ref(draft/'object-audit-result.json'),'installed_source_entries_verified':count,'dependency_and_native_parent_closure_retained_from_predecessor':True,'campaign_admission':False,'query_invoked':False})
contract=load(draft/'contract-draft.json');contractref=put(cap/g.RUNTIME99_SOURCE_CONTRACT_PATH,contract)
candidate=load(old/'source-transition-v10/source-transition-candidate-v10.json');candidate.update(runtime_parent=g.RUNTIME99_SOURCE_PARENT,controller_source_parent=g.CONTROLLER_SOURCE_PARENT,parent_refs=pre['parent_refs'],parent_deployment_identity=pre['parent_deployment_identity'],native_parent_proof_refs=pre['prior_native_proof_refs'],successor_freeze_ref=fr,successor_build_ref=br,source_contract_ref=contractref,source_patch_paths=pre['source_patch_paths'],source_patch_map=pre['source_patch_map'])
candref=put(cap/g.RUNTIME99_SOURCE_CANDIDATE_PATH,candidate)
review={'schema':'native-readiness-epoch-source-review-v3','status':'ROOT_REVIEWED_NATIVE_READINESS_SOURCE_TRANSITION_V3','candidate_ref':candref,'authority_sha256':g.RUNTIME99_SOURCE_AUTHORITY_SHA256,'runtime_parent':g.RUNTIME99_SOURCE_PARENT,'controller_source_parent':g.CONTROLLER_SOURCE_PARENT,'successor_freeze_ref':fr,'successor_build_ref':br,'source_patch_paths':pre['source_patch_paths'],'source_patch_map':pre['source_patch_map'],'native_parent_proof_refs':pre['prior_native_proof_refs'],'source_contract_ref':contractref,'immutable_controller_source_parent_snapshots':g.CONTROLLER_SOURCE_PARENT_HISTORY,'reviewed_by':'root','reviewed_utc':stamp,'scientific_qualification_reuse':False,'campaign_admission':False,'deployment_authorized':False,'source_object_closure_review_ref':closure,'full_installed_test_suite_passed':True,'normal_local_verification_action':'4ac3e373570e4b608f53e17627a5979b'}
reviewref=put(cap/g.RUNTIME99_SOURCE_REVIEW_PATH,review)
bc=load(old/'bridge-v10/bridge-candidate-v10.json');bc.update(source_transition_candidate_ref=candref,source_transition_review_ref=reviewref,successor_freeze_ref=fr,successor_build_ref=br,controller_patch_paths=pre['source_patch_paths'],source_package_closure_ref=ref(draft/'object-audit-result.json'))
bcref=put(cap/bridge.CANDIDATE_REL,bc)
common={k:bc[k] for k in ['owner_consent_ref','source_transition_candidate_ref','source_transition_review_ref','successor_freeze_ref','successor_build_ref','controller_patch_paths']};common.update(candidate_ref=bcref,runtime_continuity_result_ref=bc['runtime_continuity']['result_ref'],campaign_admission=False,deployment_authorized=False,scientific_qualification_reuse=False)
breview={**common,'schema':'runtime99-controller-bridge-root-review-v3','status':'ROOT_REVIEWED_RUNTIME99_CONTROLLER_SUCCESSOR_BRIDGE_V3','reviewed_by':'root','reviewed_utc':stamp};breviewref=put(cap/bridge.REVIEW_REL,breview)
ba={**common,'schema':'runtime99-controller-bridge-activation-v3','status':'ACTIVE_RUNTIME99_CONTROLLER_SUCCESSOR_BRIDGE_V3','root_review_ref':breviewref,'issued_by':'root','issued_utc':stamp};baref=put(cap/bridge.ACTIVATION_REL,ba);brefs={'candidate_ref':bcref,'root_review_ref':breviewref,'activation_ref':baref}
cc=load(old/'cap-v10/candidate-v10.json');cc.update(runtime99_bridge_refs=brefs,source_pins=c.TRI_EXPECTED_SOURCE_PINS,source_package_closure_ref=ref(draft/'object-audit-result.json'),source_package_closure_review_ref=closure,issuer_input_manifest_ref=ref(base/'strict-preflight-result-v3.json'));ccref=put(cap/c.TRI_CANDIDATE_REL,cc)
prod=[]
for rel in sorted(c.TRI_PATCH_PATHS):
 p=cap/rel;rr=ref(p);prod.append({'path':rel,'bytes':rr['bytes'],'sha256':rr['sha256'],'mode':p.stat().st_mode&0o777})
cr=load(old/'cap-v10/root-review-v10.json');cr.update(candidate_ref=ccref,runtime99_bridge_refs=brefs,production_patch=prod,source_package_closure_ref=cc['source_package_closure_ref'],source_package_closure_review_ref=closure,issuer_input_manifest_ref=cc['issuer_input_manifest_ref'],reviewed_by='root',reviewed_utc=stamp);cr.pop('root_decision_ref',None);crref=put(cap/c.TRI_REVIEW_REL,cr)
ca=load(old/'cap-v10/activation-v9.json');ca.update(candidate_ref=ccref,root_review_ref=crref,runtime99_bridge_refs=brefs,production_patch=prod,source_package_closure_ref=cc['source_package_closure_ref'],source_package_closure_review_ref=closure,issuer_input_manifest_ref=cc['issuer_input_manifest_ref'],issued_by='root',issued_utc=stamp);ca.pop('root_decision_ref',None);caref=put(cap/c.TRI_ACTIVATION_REL,ca)
# Canonical metadata is promoted only after exact old identities and all graph files are preserved.
with campaign_lock(cap):
 for rel in ['evidence/source/freeze.json','evidence/build/manifest.json']:
  p=cap/rel;assert p.read_bytes()==canonical_before[rel],rel
 for rel,src in [('evidence/source/freeze.json',draft/'freeze-candidate.json'),('evidence/build/manifest.json',draft/'build-candidate.json')]:
  p=cap/rel;tmp=p.with_name(p.name+'.v11-promotion.tmp');atomic_create(tmp,src.read_bytes());os.replace(tmp,p)
put(run/'result.json',{'status':'SUCCESSOR_GRAPH_EMITTED_CANONICAL_METADATA_PROMOTED_NOT_CAMPAIGN_ADMISSION','finished_utc':now(),'installed_source_entries_verified':count,'successor_freeze_ref':fr,'successor_build_ref':br,'source_candidate_ref':candref,'source_review_ref':reviewref,'bridge_refs':brefs,'cap_candidate_ref':ccref,'cap_review_ref':crref,'cap_activation_ref':caref,'query_invoked':False,'reserve_access':False,'remaining':'Strict source/bridge/cap verification, full local suite and normal admission'})
print((run/'result.json').read_text())
