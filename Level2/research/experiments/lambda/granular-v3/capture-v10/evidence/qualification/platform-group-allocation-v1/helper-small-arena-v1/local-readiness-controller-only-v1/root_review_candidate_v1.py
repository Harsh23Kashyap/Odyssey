"""Independent root review of the controller-only qualification candidate."""
import hashlib
import json
from pathlib import Path

ROOT = Path.cwd().resolve()
HERE = Path(__file__).resolve().parent
CANDIDATE = HERE / 'candidate-controller-only-8e9c080bdedb.json'
EXPECTED = '85b57466c14e80beb116f90c424342a8d3ea2b43c0af403fe4ca6c594c697d52'


def digest(path):
    h = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


assert digest(CANDIDATE) == EXPECTED
value = json.loads(CANDIDATE.read_text())
assert value['main_campaign_admitted'] is False
assert value['local_only'] is True and value['physical_rss_hard_cap'] is False
assert value['source_freeze_sha256'] == digest(ROOT / 'evidence/source/freeze.json')
assert value['build_manifest_sha256'] == digest(ROOT / 'evidence/build/manifest.json')
seen = set()


def check(item):
    if isinstance(item, dict):
        if isinstance(item.get('path'), str) and isinstance(item.get('sha256'), str):
            path = (ROOT / item['path']).resolve()
            assert path.is_relative_to(ROOT), path
            key = (str(path), item['sha256'])
            if key not in seen:
                assert path.is_file() and digest(path) == item['sha256'], path
                if type(item.get('bytes')) is int:
                    assert path.stat().st_size == item['bytes'], path
                seen.add(key)
        for child in item.values():
            check(child)
    elif isinstance(item, list):
        for child in item:
            check(child)


check(value)
delta = value['local_readiness_source_delta']
parity = json.loads((ROOT / delta['worker_input_parity']['path']).read_text())
assert parity['worker_input_paths_equal'] is True
assert parity['worker_input_bytes_equal'] is True
assert parity['worker_input_count'] == 24413
assert len(delta['changed_frozen_paths']) == 12
assert not any(Path(p).parts[0] not in ('python', 'tests') for p in delta['changed_frozen_paths'])
assert parity['deployment_or_runtime_invoked'] is False
receipt = {
    'status': 'ROOT_REVIEWED_LOCAL_READINESS_PROMOTION_AUTHORIZED',
    'candidate_sha256': EXPECTED,
    'source_freeze_sha256': value['source_freeze_sha256'],
    'build_manifest_sha256': value['build_manifest_sha256'],
    'canonical_precondition_sha256': 'c8c3a4c3044fe8c630f1af180c25f64dd600fed9db988547df4593bd86143e91',
    'promotion_authorized': True, 'main_campaign_admitted': False,
    'checked_unique_evidence_references': len(seen),
    'worker_input_count': parity['worker_input_count'],
    'reviewer': 'root', 'new_runtime_runs_claimed': 0,
    'review_script_sha256': digest(Path(__file__)),
    'scope': 'Exact worker binary reuse; prior f3 runtime evidence remains historical execution provenance.'
}
output = HERE / 'root-review-8e9-v1.json'
with output.open('x') as stream:
    json.dump(receipt, stream, indent=2)
    stream.write('\n')
print(json.dumps(receipt, indent=2))
