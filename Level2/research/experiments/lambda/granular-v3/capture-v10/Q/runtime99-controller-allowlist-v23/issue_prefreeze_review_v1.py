"""Root review of the complete dispatch-call correction and exact raw preflight."""
import hashlib
import importlib.util
import json
import os
from datetime import datetime, timezone
from pathlib import Path
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]

def sha(raw):
    return hashlib.sha256(raw).hexdigest()

def ref(path):
    raw = (ROOT / path).read_bytes()
    return {'path': path, 'bytes': len(raw), 'sha256': sha(raw)}

relative = 'evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1/controller-runtime99-bridge-candidate-v1/prefreeze-source-root-review-v1.json'
path = ROOT / relative
before = path.read_bytes()
assert sha(before) == '47290140ec8c04d51c096e0a7e4c126a46c8525e1a2b0cd0a9fae86bdde3018f'
stage_ref = ref('Q/runtime99-controller-allowlist-v23/candidate-v1/staged-manifest-v23.json')
preflight_ref = ref('Q/runtime99-controller-allowlist-v23/candidate-v1/preflight-raw-v1.json')
assert stage_ref['sha256'] == 'f208078861e6670b033d8f2b97e8771069b4ba4b7aaab1e0a744066048aa01a3'
assert preflight_ref['sha256'] == '13a21ba8080570f902ce9f5d4e17b28c165150c5a3e2f64c9038c8c62f8a9c32'
gate_path = ROOT / 'python/current_native_qualification_transition.py'
spec = importlib.util.spec_from_file_location('root_v23_prefreeze_gate', gate_path)
gate = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gate)
preflight = json.loads((ROOT / preflight_ref['path']).read_bytes())
allocation = json.loads((ROOT / 'config/telemetry-allocation-contract-v2.json').read_bytes())
assert gate.preflight_runtime99_controller_successor(ROOT, allocation, stage_ref) == preflight
stage = json.loads((ROOT / stage_ref['path']).read_bytes())
for row in stage['files']:
    actual = (ROOT / row['path']).read_bytes()
    assert len(actual) == row['staged_bytes'] and sha(actual) == row['staged_sha256']
tests = json.loads((ROOT / 'evidence/actions/d3795dae910a4022aedf8552ab7428ff/terminal.json').read_bytes())
assert tests['status'] == 'SUCCEEDED' and tests['exit_code'] == 0
review = json.loads(before)
review.update(staged_manifest_ref=stage_ref, preflight_result_ref=preflight_ref,
              source_patch_map=preflight['source_patch_map'], allowed_source_paths=preflight['source_patch_paths'],
              native_parent_proof_refs=preflight['prior_native_proof_refs'], parent_runtime=preflight['runtime_parent'],
              focused_python_tests=809, focused_test_action_id='d3795dae910a4022aedf8552ab7428ff',
              materializer_ref=ref('Q/readiness-dispatch-native-reference-fix-v1/install_reviewed_fix_v1.py'),
              prior_materialization_action_ids=['9e89c98736794af2808f731a2af597ee'],
              staged_real_dispatch_admission_action_id='fc7a4ea8487541e2b932b4d48b045c7b',
              reviewed_utc=datetime.now(timezone.utc).isoformat(),
              review_scope='Same twelve-path cumulative runtime99 controller transition. Exactly three new after-rows from e6be: forward the sealed runtime manifest at final dispatch admission, matching source pin, and regression tests. All809 canonical Python tests passed; staged real-current-context admission passed without append/invoke. Native bytes, caps and prior charges unchanged. Local verification/freeze preparation only; publication/archive/bridge gates still required.')
assert review['campaign_admission'] is False and review['deployment_authorized'] is False
with (HERE / 'prefreeze-review-before-v23.json').open('xb') as stream:
    stream.write(before)
temporary = path.with_name(path.name + '.v23.tmp')
with temporary.open('xb') as stream:
    stream.write((json.dumps(review, sort_keys=True, indent=2) + '\n').encode())
    stream.flush(); os.fsync(stream.fileno())
os.replace(temporary, path)
print(json.dumps({'status': review['status'], 'review_ref': ref(relative), 'source_paths': len(review['allowed_source_paths'])}))
