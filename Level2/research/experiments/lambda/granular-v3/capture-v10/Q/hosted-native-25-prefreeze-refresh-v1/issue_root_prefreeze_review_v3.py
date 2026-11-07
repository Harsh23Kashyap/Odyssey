"""Issue an exact metadata-only review of installed controller rows; no test waiver."""
from pathlib import Path
import datetime
import hashlib
import json
import os
import stat
import sys
import types

cap = Path(__file__).resolve().parents[2]
here = Path(__file__).resolve().parent
proposal_path = here / 'prefreeze-refresh-proposal-v2.json'
assert hashlib.sha256(proposal_path.read_bytes()).hexdigest() == '02dbbe84fff2782937166f45fbdfba8286b7c00251b20056f4d7463602caa8a1'
proposal = json.loads(proposal_path.read_bytes())
out = here / 'root-issuance-v3'
out.mkdir(exist_ok=False)
def write(path, data):
    with path.open('x') as f:
        json.dump(data, f, sort_keys=True, indent=2)
        f.write('\n')
def ref(path):
    raw = path.read_bytes()
    return {'path':path.relative_to(cap).as_posix(),'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()}
write(out / 'STARTED.json', {'utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'proposal_ref':ref(proposal_path),'campaign_admission':False,'query_invoked':False})
sys.path.insert(0, str(cap / 'python'))
def module(path, name):
    m = types.ModuleType(name)
    m.__file__ = str(path)
    sys.modules[name] = m
    exec(compile(path.read_bytes(),str(path),'exec'),m.__dict__)
    return m
gate = module(cap / 'python/current_native_qualification_transition.py','root_exact_runtime99_prefreeze_gate')
assert ref(cap / 'python/current_native_qualification_transition.py')['sha256'] == 'b3c3f465e63fd5a6e4bab0622726859e9ed3db46d88ba96f08cfef1036788095'
allocation = json.loads((cap / 'config/telemetry-allocation-contract-v2.json').read_bytes())
review = proposal['proposed_review_fields']
actual = gate.preflight_runtime99_controller_successor(cap, allocation, review['staged_manifest_ref'])
saved = json.loads((cap / review['preflight_result_ref']['path']).read_bytes())
assert actual == saved
assert review['source_patch_map'] == actual['source_patch_map']
assert review['allowed_source_paths'] == actual['source_patch_paths'] == sorted(gate.RUNTIME99_PATCH_ALLOWLIST)
assert review['native_parent_proof_refs'] == actual['prior_native_proof_refs']
for row in proposal['current_source_rows']:
    p = cap / row['path']
    assert p.is_file() and not p.is_symlink()
    assert ref(p)['bytes'] == row['bytes'] and ref(p)['sha256'] == row['sha256']
    assert stat.S_IMODE(p.stat().st_mode) == row['mode']
assert len(proposal['current_source_rows']) == 25
target = cap / proposal['review_target_path']
assert ref(target) == proposal['supersedes_review_ref']
before = target.read_bytes()
(out / 'previous-12-path-review.json').write_bytes(before)
review = {**review,'schema':proposal['target_review_schema'],'status':proposal['target_review_status'],'reviewed_by':'root','reviewed_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'review_basis':'Exact current25 source rows independently checked against staged bytes and unmodified production preflight replay; existing native proof unchanged, no new Rust execution claimed.','source_contract_ref':proposal['source_contract_ref'],'proposal_ref':ref(proposal_path),'superseded_review_ref':ref(out / 'previous-12-path-review.json')}
raw = (json.dumps(review,sort_keys=True,indent=2)+'\n').encode()
(out / 'new-25-path-review.json').write_bytes(raw)
assert target.read_bytes() == before
temporary = target.with_name(target.name + '.root-refresh-v3.tmp')
with temporary.open('xb') as f:
    f.write(raw)
    f.flush()
    os.fsync(f.fileno())
os.replace(temporary,target)
checker = module(cap / 'python/hosted_native_adoption/hosted_native_adoption_candidate.py','root_exact_hosted_checker')
result = checker.runtime99_controller_source_bridge(cap)
assert result['status'] == 'ROOT_REVIEWED_RUNTIME99_PREFREEZE_SOURCE_PLAN_VERIFIED_NOT_ADMISSION'
write(out / 'result-v3.json', {'status':'ACTUAL25_PREFREEZE_REVIEW_ISSUED_AND_UNPATCHED_HOSTED_BRIDGE_VERIFIED','review_ref':ref(target),'previous_review_ref':ref(out / 'previous-12-path-review.json'),'source_patch_paths':result['source_patch_paths'],'campaign_admission':False,'deployment_authorized':False,'dispatch_authorized':False,'query_invoked':False,'new_native_test_execution_claimed':False})
print(json.dumps({'status':'ACTUAL25_PREFREEZE_REVIEW_ISSUED_AND_UNPATCHED_HOSTED_BRIDGE_VERIFIED','review_ref':ref(target)}))
