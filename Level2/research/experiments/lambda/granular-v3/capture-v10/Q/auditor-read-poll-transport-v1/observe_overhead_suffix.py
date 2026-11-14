"""Observe only new overhead ledger rows after the reviewed, settled prefix."""
import datetime
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CASE = Path(__file__).resolve().parent
BASE_BYTES = 621_518_767
BASE_SHA256 = 'febda2ed246740bae4f8ccf6885fa5e4db507427421df215620948230b141440'
rows = []
partial = 0
with (ROOT / 'evidence/raw/overhead.jsonl').open('rb') as stream:
    stream.seek(BASE_BYTES - 1)
    assert stream.read(1) == b'\n', 'SETTLED_PREFIX_BOUNDARY_CHANGED'
    for line in stream:
        if not line.endswith(b'\n'):
            partial = len(line)
            break
        record = json.loads(line)
        assert record['record_type'] in ('DISPATCH', 'OUTCOME')
        q = record.get('qualification', {})
        rows.append({
            'record_type': record['record_type'],
            'attempt_id': record['attempt_id'], 'cell_id': record['cell_id'],
            'cohort': record.get('cohort'),
            'benchmark_eligible': q.get('benchmark_eligible'),
            'trace_complete': q.get('trace_complete'),
            'raw_record_sha256_excluding_newline': hashlib.sha256(line[:-1]).hexdigest(),
        })
        assert len(rows) <= 4096, 'SUFFIX_ROW_LIMIT'
    read_through = stream.tell()
dispatches = {r['attempt_id'] for r in rows if r['record_type'] == 'DISPATCH'}
outcomes = {r['attempt_id'] for r in rows if r['record_type'] == 'OUTCOME'}
result = {
    'status': 'READ_ONLY_OVERHEAD_SUFFIX_OBSERVATION',
    'observed_utc': datetime.datetime.now(datetime.timezone.utc).isoformat(),
    'baseline_bytes': BASE_BYTES, 'baseline_sha256': BASE_SHA256,
    'baseline_verified_by_action': '691025a7c9024180b2bed9ae0b9c8af2',
    'read_through_offset': read_through, 'partial_tail_bytes': partial,
    'new_dispatches': len(dispatches), 'new_outcomes': len(outcomes),
    'pending_attempt_ids': sorted(dispatches - outcomes), 'rows': rows,
    'query_invoked_by_observer': False, 'reserve_accessed': False,
}
target = CASE / 'post-transport-repair-live-checkpoint.json'
temporary = target.with_suffix('.tmp')
temporary.write_text(json.dumps(result, indent=2, sort_keys=True) + '\n')
temporary.replace(target)
print(json.dumps({key: value for key, value in result.items() if key != 'rows'}, sort_keys=True))
for row in rows[-6:]:
    print(json.dumps(row, sort_keys=True))
