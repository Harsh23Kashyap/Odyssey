"""Read-only promotion preflight; intentionally has no apply operation."""
from pathlib import Path
import hashlib,json
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[3]
def sha(p):
    if p.is_symlink() or not p.is_file():raise ValueError('UNSAFE_OR_MISSING:'+str(p))
    return hashlib.sha256(p.read_bytes()).hexdigest()
plan=json.loads((HERE/'promotion-plan.json').read_bytes())
assert plan['status']=='PREPARED_NOT_APPLIED'
assert {r['active_path'] for r in plan['source_files']}=={'python/archive_auditor_session.py','tests/test_archive_auditor_session.py'}
for row in plan['source_files']:
    assert sha(ROOT/row['active_path'])==row['baseline_sha256']
    candidate=ROOT/row['candidate_path'];assert candidate.resolve().is_relative_to(HERE)
    assert sha(candidate)==row['candidate_sha256'] and candidate.stat().st_size==row['candidate_bytes']
for rel,expected in plan['protected_preconditions'].items():assert sha(ROOT/rel)==expected
assert not (ROOT/'evidence/control/stop-resumed.json').exists()
print(json.dumps({'status':'CANDIDATE_BYTES_MATCH_NO_PROMOTION_OR_ADMISSION','source_files':plan['source_files'],'active_writes':False,'aws_calls':0,'fresh_native_tests_claimed':False,'requires_settled_query_and_auditor_ledgers':True,'verify_local_carryforward_supported':False},sort_keys=True))
