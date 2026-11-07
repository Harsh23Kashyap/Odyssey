"""Prepare one identical historical trace clone using the retained clone helper."""
import hashlib
import importlib.util
import json
from pathlib import Path

root = Path(__file__).resolve().parents[1]
helper = root / 'Q/apfs-cow-clone-plan-v1/clone_plan.py'
spec = importlib.util.spec_from_file_location('retained_clone_helper', helper)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
source_rel = 'evidence/qualification/memory-probe/full-bootstrap-q3-v7-audit-v2/trace-events.ndjson'
target_rel = 'evidence/qualification/memory-probe/full-bootstrap-q3-v7-audit-v1/trace-events.ndjson'
source = module.ensure_lexical_regular(root, source_rel)
target = module.ensure_lexical_regular(root, target_rel)
digest = module.sha256_file(source)
assert target.stat().st_size == source.stat().st_size == 85764134
assert module.sha256_file(target) == digest
source_row, target_row = module.stat_row(root, source), module.stat_row(root, target)
assert source_row['nlink'] == target_row['nlink'] == 1 and source_row['inode'] != target_row['inode']
for key in ('bytes', 'mode', 'uid', 'gid', 'device', 'xattrs'):
    assert source_row[key] == target_row[key]
protected_hashes, protected_paths = module.protected_current_native(root)
assert digest not in protected_hashes and target_rel not in protected_paths
for prior in (root / 'Q').glob('**/terminal.json'):
    if any(part in ('reserve', 'sealed-reserve') for part in prior.parts):
        continue
    try:
        value = json.loads(prior.read_text())
    except (ValueError, OSError):
        continue
    assert not (value.get('apply_performed') is True and value.get('target') == target_rel), 'ALREADY_APPLIED'
plan = {'schema': module.SCHEMA, 'status': 'READ_ONLY_PLAN_ONLY_NOT_APPLIED', 'apply_performed': False,
        'groups': [{'sha256': digest, 'bytes_each': source_row['bytes'],
                    'source': {**source_row, 'sha256': digest},
                    'targets': [{**target_row, 'sha256': digest}]}],
        'scope': 'One old duplicate trace, all bytes and paths retained. Recovery-only physical sharing; no capture admission or source modification.'}
out = root / 'Q/historical-trace-cow-pilot-v1'
out.mkdir(exist_ok=False)
raw = (json.dumps(plan, sort_keys=True, indent=2) + '\n').encode()
module.write_receipt(out / 'plan-v1.json', plan)
review = {'schema': 'apfs-cow-clone-root-review-v1', 'status': 'ROOT_REVIEWED_APFS_COW_CLONE_PLAN',
          'plan_sha256': hashlib.sha256(raw).hexdigest(), 'source_rel': source_rel,
          'target_rel': target_rel, 'target_sha256': digest,
          'root_basis': 'Independent full local hashes, metadata equality, no prior applied target and no current native overlap. Existing clone implementation read to EOF; both complete trace copies remain present.'}
module.write_receipt(out / 'root-review-v1.json', review)
print(json.dumps({'status': 'EXACT_HISTORICAL_TRACE_COW_REVIEW_PREPARED', 'plan_sha256': review['plan_sha256'], 'bytes': source_row['bytes']}))
