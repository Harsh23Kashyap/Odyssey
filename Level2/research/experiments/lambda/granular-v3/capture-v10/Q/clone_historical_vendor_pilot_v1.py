"""Share blocks for one exact inactive duplicate; retain both paths and all bytes."""
import hashlib
import importlib.util
import json
from pathlib import Path

root = Path(__file__).resolve().parents[1]
helper = root / 'Q/apfs-cow-clone-plan-v1/clone_plan.py'
spec = importlib.util.spec_from_file_location('reviewed_clone', helper)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
base = 'evidence/qualification/output-only-deployment-v2/source-candidates/'
suffix = 'vendor/registry-vendored/windows_i686_gnu-0.52.6/lib/libwindows.0.52.0.a'
source_rel = base + 'archived-r3/' + suffix
target_rel = base + 'output-digest-windowed-r1/' + suffix
expected = '5a94ca1fca8c0f897380a2c857f246c0a34a0796218f2700d70cd724b5fe127c'
protected_hashes, protected_paths = module.protected_current_native(root)
assert expected not in protected_hashes and source_rel not in protected_paths and target_rel not in protected_paths
rows = []
for relative in (source_rel, target_rel):
    path = module.ensure_lexical_regular(root, relative)
    row = module.stat_row(root, path)
    assert row['nlink'] == 1 and row['bytes'] == 13204988
    assert module.sha256_file(path) == expected
    rows.append(dict(row, sha256=expected))
for key in ('bytes', 'mode', 'uid', 'gid', 'xattrs'):
    assert rows[0][key] == rows[1][key]
out = root / 'Q/historical-vendor-cow-pilot-v1'
out.mkdir(exist_ok=False)
plan = {'schema': 'apfs-cow-clone-plan-v1', 'status': 'READ_ONLY_PLAN_ONLY_NOT_APPLIED',
        'apply_performed': False, 'scope': 'One inactive exact vendor duplicate; both paths, data and file metadata retained. No current source/native/toolchain, CAS, trace or catalog target is replaced.',
        'groups': [{'sha256': expected, 'bytes_each': 13204988, 'source': rows[0], 'targets': [rows[1]]}]}
module.write_receipt(out / 'plan.json', plan)
module.write_receipt(out / 'root-review.json', {
    'schema': 'apfs-cow-clone-root-review-v1', 'status': 'ROOT_REVIEWED_APFS_COW_CLONE_PLAN',
    'plan_sha256': module.sha256_file(out / 'plan.json'), 'source_rel': source_rel,
    'target_rel': target_rel, 'target_sha256': expected,
    'review_basis': 'Exact inactive archived vendor copies; root independently verified SHA and size. Existing clone helper preserves both path contents and metadata and refuses open handles. Routine reversible storage recovery under owner authorization; not a claim of new owner approval.',
    'helper_sha256': module.sha256_file(helper)})
print(json.dumps(module.apply_one(root, out / 'plan.json', out / 'root-review.json', target_rel, out / 'run')))
