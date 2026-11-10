"""Publish separately reviewed existing-owner cap authority; never dispatch."""
from pathlib import Path
import copy, datetime, json, sys
Q=Path(__file__).resolve().parent
CAP=Q.parents[1]
sys.path.insert(0,str(CAP/'python'))
import actions, campaign
import readiness_cell_cap_extension as cap
import runtime99_controller_bridge as bridge
import current_native_qualification_transition as gate
if sys.flags.optimize: raise RuntimeError('OPTIMIZED_ASSERTIONS_FORBIDDEN')
now=lambda:datetime.datetime.now(datetime.timezone.utc).isoformat()
def ref(p,rel=None):return {'path':rel or str(p.relative_to(CAP)),'bytes':p.stat().st_size,'sha256':actions.digest(p)}
def check(r):
 p=CAP/r['path']
 assert p.is_file() and not p.is_symlink() and p.resolve().is_relative_to(CAP)
 assert ref(p)==r
# The review hash is supplied only after its actual independent result is inspected.
if len(sys.argv)!=2:raise RuntimeError('EXACT_REVIEW_HASH_REQUIRED')
with actions.campaign_lock(CAP):
 independent=Q/'independent-review-result.json'
 assert actions.digest(independent)==sys.argv[1]
 opinion=json.loads(independent.read_bytes())
 assert opinion.get('status')=='INDEPENDENT_CAP_REVIEW_PASS_PENDING_ROOT_REVIEW_AND_ACTIVATION'
 assert opinion.get('checks') and all(opinion['checks'].values())
 for item in opinion['inputs'].values():check(item)
 candidate=Q/'candidate-v12.json'
 proposal=json.loads(candidate.read_bytes())
 assert proposal['scope']==cap.TRI_EXPECTED_SCOPE
 assert proposal['source_pins']==cap.TRI_EXPECTED_SOURCE_PINS
 for key in ('source_package_closure_ref','source_package_closure_review_ref'):check(proposal[key])
 for item in proposal['runtime99_bridge_refs'].values():check(item)
 review=json.loads((Q/'root-review-v12.template.json').read_bytes())
 review.update(status='ROOT_REVIEWED_READINESS_THREE_CELL_CAP_EXTENSION_V6',reviewed_by='root',reviewed_utc=now())
 review_path=Q/'root-review-v12.json';actions.atomic_create_json(review_path,review)
 activation=json.loads((Q/'activation-v12.template.json').read_bytes())
 activation.update(status='ACTIVE_FOR_THREE_CELL_CAP_EXTENSION_V6',root_review_ref=ref(review_path,cap.TRI_REVIEW_REL),issued_by='root',issued_utc=now())
 activation_path=Q/'activation-v12.json';actions.atomic_create_json(activation_path,activation)
 targets=[(CAP/cap.TRI_CANDIDATE_REL,candidate),(CAP/cap.TRI_REVIEW_REL,review_path),(CAP/cap.TRI_ACTIVATION_REL,activation_path)]
 assert all(not p.exists() for p,_ in targets)
 def body(directory):
  allocation=json.loads((CAP/'config/telemetry-allocation-contract-v2.json').read_bytes())
  gate.verify(CAP,allocation);bridge.validate_active_bridge_authority(CAP)
  for target,payload in targets:actions.atomic_create(target,payload.read_bytes())
  config=campaign.configuration(CAP)
  actual=config['blocks']['readiness']['approved_cell_caps']
  assert actual==proposal['proposed_absolute_cell_caps']
  consent_raw=(CAP/cap.TRI_OWNER_REL).read_bytes();consent=cap._tri_validate_consent(proposal,consent_raw)
  review_raw,validated=cap._tri_validate_review(CAP,candidate.read_bytes(),proposal,consent_raw,consent)
  cap._tri_validate_activation(CAP,candidate.read_bytes(),consent_raw,review_raw,validated,consent)
  result={'status':'CAP_ROOT_REVIEW_AND_SEPARATE_ACTIVATION_STRICT_CONFIGURATION_PASSED_NOT_ADMITTED','completed_utc':now(),'published_refs':[ref(p) for p,_ in targets],'independent_review_ref':ref(independent),'readiness_caps':actual,'campaign_admission':False,'deployment_authorized':False,'query_invoked':False,'dispatch_refunds':False}
  output=Q/'publication-result.json';actions.atomic_create_json(output,result)
  return {**result,'artifact_paths':[output,*[p for p,_ in targets]]}
 receipt=actions.run_action(CAP,'publish-reviewed-v12-existing-owner-cap-authority',[sys.executable,str(Path(__file__).resolve()),sys.argv[1]],body,inputs=[Path(__file__).resolve(),independent,candidate,review_path,activation_path],why='Rebind only the exact previously approved three-cell authority to reviewed source successor; no cap increase beyond owner scope and no campaign admission')
 print(json.dumps({'action_id':receipt['action_id'],'status':receipt['status'],'result':receipt['result']}))
