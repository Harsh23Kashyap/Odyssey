"""Authorize only the exact independently reviewed local selector recovery."""
import datetime,hashlib,json,sys
from pathlib import Path
r=Path(__file__).resolve().parents[1];sys.path.insert(0,str(r/'python'))
from actions import atomic_create_json,campaign_lock
b=r/'Q/runtime99-cohort-observer-transition-v1/cap-selector-overlay-recovery-v1';p=b/'proposal.json';e=r/'Q/apply_cap_selector_overlay_recovery_v1.py';i=b/'independent-review.json'
def ref(p):
 x=p.read_bytes();return {'path':str(p.relative_to(r)),'bytes':len(x),'sha256':hashlib.sha256(x).hexdigest()}
proposal=json.loads(p.read_bytes());independent=json.loads(i.read_bytes())
assert independent['status']=='PASS_FOR_EXACT_LOCAL_RECOVERY_NOT_ADMISSION'
assert ref(p)==independent['proposal_ref'] and ref(e)==independent['executor_ref']
with campaign_lock(r):
 for row in proposal['targets']:
  assert ref(r/row['target_path'])==row['before_ref']
  assert ref(r/row['proposed_ref']['path'])==row['proposed_ref']
 for row in proposal['protected_bridge_refs']:assert ref(r/row['path'])==row
 review={'schema':'runtime99-cap-selector-overlay-recovery-root-review-v1','schema_version':1,'campaign_id':'lambda-granular-v3-capture-r10','status':'ROOT_REVIEWED_EXACT_THREE_DOCUMENT_SELECTOR_RECOVERY_NOT_ADMISSION','reviewed_by':'root','reviewed_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'proposal_ref':ref(p),'executor_ref':ref(e),'independent_review_ref':ref(i),'targets':proposal['targets'],'failed_install_terminal_ref':proposal['failed_install_terminal_ref'],'protected_bridge_refs':proposal['protected_bridge_refs'],'authority':{'local_selector_recovery':True,'source_mutation':False,'native_mutation':False,'attempt_limit_changes':False,'campaign_admission':False,'cloud_calls':False,'query_invoked':False,'reserve_access':False}}
 target=b/'root-review.json';atomic_create_json(target,review);print(json.dumps({'status':review['status'],'root_review_ref':ref(target)}))
