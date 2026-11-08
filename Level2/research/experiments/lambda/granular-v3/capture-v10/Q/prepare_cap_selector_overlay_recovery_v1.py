"""Prepare an exact three-document selector repair from a failed local install."""
from pathlib import Path
import datetime,hashlib,json,sys
r=Path(__file__).resolve().parents[1];sys.path.insert(0,str(r/'python'))
from actions import atomic_create,atomic_create_json,campaign_lock
b=r/'Q/runtime99-cohort-observer-transition-v1/cap-selector-overlay-recovery-v1'
tri='evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1'
boot='Q/runtime99-cohort-observer-transition-v1/cap-bootstrap-v1/candidate-v6.json'
failed='Q/runtime99-cohort-observer-transition-v1/graph-install-v1/install-runs-v1/443b1ec150924af880f9159d91ba6479/terminal.json'
def sha(x):return hashlib.sha256(x).hexdigest()
def canon(x):return (json.dumps(x,sort_keys=True,indent=2)+'\n').encode()
def ref(p,raw=None):
 raw=(r/p).read_bytes() if raw is None else raw
 return {'path':p,'bytes':len(raw),'sha256':sha(raw)}
with campaign_lock(r):
 assert not b.exists();b.mkdir()
 term=json.loads((r/failed).read_bytes());assert term['status']=='FAILED_PARTIAL_STATE_RETAINED_REVIEW_REQUIRED' and term['error']=='TRI_REVIEW_REFS'
 written=term['completed_write_refs'];assert len(written)==6
 for x in written:assert ref(x['path'])==x
 candidate_rel=tri+'/candidate-v6.json';candidate=(r/candidate_rel).read_bytes();oldboot=(r/boot).read_bytes();assert sha(oldboot)=='fd674865461a0c5ca73289bbc5f71d8411980ef520ee639746c6168ffe9ac889'
 c=json.loads(candidate);bc=json.loads(oldboot);assert set(c)==set(bc)
 changed={k for k in c if c[k]!=bc[k]};assert changed<={'runtime99_bridge_refs','issuer_input_manifest_ref','source_package_closure_ref','source_package_closure_review_ref'}
 assert c['scope']==bc['scope'] and c['source_pins']==bc['source_pins']
 assert c['campaign_admission'] is c['deployment_authorized'] is False
 review_rel=tri+'/root-review-v6.json';activation_rel=tri+'/activation-v6.json';review=json.loads((r/review_rel).read_bytes());activation=json.loads((r/activation_rel).read_bytes())
 assert review['candidate_ref']==activation['candidate_ref']==ref(candidate_rel)
 now=datetime.datetime.now(datetime.timezone.utc).isoformat()
 review['candidate_ref']=ref(boot,candidate);review['reviewed_utc']=now
 review_raw=canon(review)
 activation['candidate_ref']=ref(boot,candidate);activation['root_review_ref']=ref(review_rel,review_raw);activation['issued_utc']=now
 proposed={boot:candidate,review_rel:review_raw,activation_rel:canon(activation)}
 rows=[]
 for i,(path,body) in enumerate(proposed.items(),1):
  before=(r/path).read_bytes();before_path=str((b/f'before-{i}.json').relative_to(r));after_path=str((b/f'proposed-{i}.json').relative_to(r))
  atomic_create(r/before_path,before);atomic_create(r/after_path,body)
  rows.append({'target_path':path,'before_ref':ref(path,before),'preserved_before_ref':ref(before_path),'after_ref':ref(path,body),'proposed_ref':ref(after_path)})
 protected=[x for x in written if '/controller-runtime99-bridge-candidate-v3/' in x['path']];assert len(protected)==3
 proposal={'schema':'runtime99-cap-selector-overlay-recovery-proposal-v1','schema_version':1,'campaign_id':'lambda-granular-v3-capture-r10','status':'PREPARED_NOT_APPLIED','failed_install_terminal_ref':ref(failed),'expected_failure':'TRI_REVIEW_REFS','selected_candidate_path':boot,'source_freeze_sha256':sha((r/'evidence/source/freeze.json').read_bytes()),'build_manifest_sha256':sha((r/'evidence/build/manifest.json').read_bytes()),'unselected_failed_candidate_ref':ref(candidate_rel),'protected_bridge_refs':protected,'targets':rows,'native_source_changed':False,'owner_scope_changed':False,'attempt_limits_changed':False,'all_previous_dispatches_remain_charged':True,'campaign_admission':False,'deployment_authorized':False,'query_invoked':False,'reserve_access':False,'reviewed_utc':now}
 atomic_create_json(b/'proposal.json',proposal)
 print(json.dumps({'status':proposal['status'],'proposal_ref':ref(str((b/'proposal.json').relative_to(r))),'changes':rows,'protected_bridge_refs':protected}))
