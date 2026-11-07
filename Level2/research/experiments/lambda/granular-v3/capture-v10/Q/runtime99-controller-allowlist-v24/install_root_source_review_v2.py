"""Review exact prepared V24 packet and install two new source selectors only."""
from pathlib import Path
import datetime
import hashlib
import json
import os
import subprocess
import sys

cap=Path(__file__).resolve().parents[2]
here=Path(__file__).resolve().parent
sys.path.insert(0,str(cap/'python'))
import campaign
import current_native_qualification_transition as gate
def ref(path):
    raw=path.read_bytes()
    return {'path':path.relative_to(cap).as_posix(),'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()}
def read(path): return json.loads(path.read_bytes())
def write(path,raw):
    with path.open('xb') as f:
        f.write(raw);f.flush();os.fsync(f.fileno())
def encoded(value): return (json.dumps(value,sort_keys=True,indent=2)+'\n').encode()
proposal=here/'source-transition-candidate-v2-proposed-v1.json'
candidate=read(proposal)
build_path=here/'postfreeze-build-candidate-v1.json'
build=read(build_path)
manifest_path=here/'postfreeze-inputs-v2.json'
manifest=read(manifest_path)
contract_path=cap/candidate['source_contract_ref']['path']
contract=read(contract_path)
assert ref(contract_path)==candidate['source_contract_ref']==manifest['source_contract_ref']
assert ref(cap/'evidence/source/freeze.json')==candidate['successor_freeze_ref']==manifest['successor_freeze_ref']
assert ref(build_path)==candidate['successor_build_ref']
assert candidate['source_patch_map']==contract['source_patch_map']
assert candidate['source_patch_paths']==contract['source_patch_paths']==sorted(gate.RUNTIME99_PATCH_ALLOWLIST)
parent_path=cap/'evidence/build/history/manifest.json.2731cf75f942e937a06d874f624c940b7031f5c4836ddde087cdb0d80fa04b3b.json'
parent=read(parent_path)
expected=dict(parent)
expected['source_freeze_sha256']=candidate['successor_freeze_ref']['sha256']
expected['previous_build_manifest_sha256']='2731cf75f942e937a06d874f624c940b7031f5c4836ddde087cdb0d80fa04b3b'
expected['controller_transition']={'authority_sha256':gate.RUNTIME99_SOURCE_AUTHORITY_SHA256,'parent_build_sha256':'2731cf75f942e937a06d874f624c940b7031f5c4836ddde087cdb0d80fa04b3b'}
assert build==expected
destination=cap/'evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1/controller-runtime99-bridge-candidate-v2'
candidate_target=destination/'source-transition-candidate-v2.json'
review_target=destination/'source-transition-root-review-v2.json'
candidate_ref={**ref(proposal),'path':candidate_target.relative_to(cap).as_posix()}
review={'schema':'native-readiness-epoch-source-review-v2','status':'ROOT_REVIEWED_NATIVE_READINESS_SOURCE_TRANSITION_V2','reviewed_by':'root','reviewed_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'candidate_ref':candidate_ref,'authority_sha256':gate.RUNTIME99_SOURCE_AUTHORITY_SHA256,'runtime_parent':candidate['runtime_parent'],'controller_source_parent':candidate['controller_source_parent'],'successor_freeze_ref':candidate['successor_freeze_ref'],'successor_build_ref':candidate['successor_build_ref'],'source_contract_ref':candidate['source_contract_ref'],'immutable_controller_source_parent_snapshots':gate.CONTROLLER_SOURCE_PARENT_HISTORY,'source_patch_paths':candidate['source_patch_paths'],'source_patch_map':candidate['source_patch_map'],'native_parent_proof_refs':candidate['native_parent_proof_refs'],'scientific_qualification_reuse':False,'campaign_admission':False,'deployment_authorized':False,'dispatch_authorized':False,'query_invoked':False,'review_scope':'Exact25 controller/test delta, preserved C0/38aa source bytes, exact native2731 three-field build rekey; no native binary change or campaign admission.'}
out=here/'root-source-review-install-v2'
out.mkdir(exist_ok=False)
write(out/'STARTED.json',encoded({'utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'candidate_proposal_ref':ref(proposal),'build_candidate_ref':ref(build_path),'postfreeze_manifest_ref':ref(manifest_path),'canonical_candidate_path':candidate_ref['path'],'canonical_review_path':review_target.relative_to(cap).as_posix(),'campaign_admission':False}))
write(out/'root-review-v2.json',encoded(review))
with campaign.campaign_lock(cap):
    campaign.require_verified_sources(cap)
    assert not candidate_target.exists() and not review_target.exists()
    assert ref(cap/'evidence/source/freeze.json')==candidate['successor_freeze_ref']
    destination.mkdir(parents=True,exist_ok=True)
    write(candidate_target,proposal.read_bytes())
    write(review_target,encoded(review))
write(out/'result-v2.json',encoded({'status':'EXACT_V24_SOURCE_CANDIDATE_AND_ROOT_REVIEW_INSTALLED_PENDING_STRICT_VERIFICATION','candidate_ref':ref(candidate_target),'review_ref':ref(review_target),'campaign_admission':False,'deployment_authorized':False,'query_invoked':False}))
print(json.dumps({'status':'EXACT_V24_SOURCE_CANDIDATE_AND_ROOT_REVIEW_INSTALLED_PENDING_STRICT_VERIFICATION','review_ref':ref(review_target)}))
