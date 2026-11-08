"""Issue reviewed actual-byte source selectors and replay the strict local transition gate."""
import hashlib,json,sys
from pathlib import Path
r=Path(__file__).resolve().parents[1];sys.path.insert(0,str(r/'python'))
from actions import atomic_create,atomic_create_json,campaign_lock,json_bytes
import current_native_qualification_transition as gate
b=r/'Q/runtime99-cohort-observer-transition-v1';q=b/'source-transition-proposal-v2'
raw=(q/'source-transition-candidate-v3-proposal-v2.json').read_bytes();candidate=json.loads(raw);proposal=json.loads((q/'source-transition-root-review-v3-proposal-v2.json').read_bytes())
assert proposal['status']=='DRAFT_NOT_ROOT_REVIEWED' and proposal['proposed_review_status']=='ROOT_REVIEWED_NATIVE_READINESS_SOURCE_TRANSITION_V3'
assert candidate['successor_freeze_ref']['sha256']=='7f4e1ae2b2f8b6ebb4f97dbb5b17c6417248f411055da52c6b43cf66363c7dc1'
assert candidate['successor_build_ref']['sha256']=='20d07d1449d41ffc8207c448fe28552d67257c7de6603424cbdce6ed96bb1811'
source=r/gate.RUNTIME99_SOURCE_CANDIDATE_PATH;reviewpath=r/gate.RUNTIME99_SOURCE_REVIEW_PATH
assert proposal['candidate_ref']=={'path':str(source.relative_to(r)),'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()}
review={k:v for k,v in proposal.items() if k not in ('proposed_review_schema','proposed_review_status')};review['schema']='native-readiness-epoch-source-review-v3';review['status']='ROOT_REVIEWED_NATIVE_READINESS_SOURCE_TRANSITION_V3';review['reviewed_by']='root'
review['root_review_evidence']={'stage_review':'Q/runtime99-cohort-observer-transition-v1/source-contract-candidate-v8/root-review-v1/review.json','normal_verify_local_action':'8b99073ce22f4d24969f38fa0b49ed12','freeze_action':'89cbb7f337e94c41ab5f6e3f80b03967','proposal_action':'de949daf8fc941559c3d7ffc6048c7a7'}
with campaign_lock(r):
 assert not source.exists() and not reviewpath.exists()
 atomic_create(source,raw);atomic_create_json(reviewpath,review)
 result=gate.verify(r,json.loads((r/'config/telemetry-allocation-contract-v2.json').read_bytes()))
 assert result['status']=='QUALIFIED_NATIVE_RUNTIME99_CONTROLLER_SOURCE_TRANSITION' and result['campaign_admission'] is False
 assert result['binding']['source_patch_paths']==candidate['source_patch_paths']
 out=b/'strict-source-transition-result-v1.json';atomic_create_json(out,result)
 print(json.dumps({'status':result['status'],'source_ref':candidate['source_contract_ref'],'successor':result['binding']['successor'],'canonical_build_published':False,'campaign_admission':False}))
