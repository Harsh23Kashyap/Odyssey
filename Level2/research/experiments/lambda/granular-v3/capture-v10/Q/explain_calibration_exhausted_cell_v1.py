"""Bind the retained-sample shortfall to the eight actual current-worker attempts."""
import hashlib
import json
import os
from collections import Counter
from pathlib import Path

root = Path(__file__).resolve().parents[1]
dispatches, outcomes = {}, {}
ledger = root / 'evidence/raw/calibration.jsonl'
with ledger.open('rb') as stream:
    for line in stream:
        row = json.loads(line)
        if row.get('cell_id') != 'Q6-sf5-m6144-n1': continue
        if row['record_type'] == 'DISPATCH': dispatches[row['attempt_id']] = row
        if row['record_type'] == 'OUTCOME': outcomes[row['attempt_id']] = (row, hashlib.sha256(line).hexdigest())
selected = []
for aid, dispatch in dispatches.items():
    if dispatch['deployment_identity']['function_name'] != 'harsh-lambda-granular-v3-r10-g99a0fdc081f4-2731cf75-m6144': continue
    row, sha = outcomes[aid]
    assert row['qualification']['benchmark_eligible'] is True
    selected.append({'attempt_id': aid, 'cohort': row['cohort'],
                     'process_uuid': row['observation']['process_uuid'],
                     'outcome_line_sha256': sha})
assert len(selected) == 8
assert Counter(r['cohort'] for r in selected) == {'conditioning': 7, 'retained': 1}
assert len({r['process_uuid'] for r in selected}) == 4
out = root / 'Q/calibration-exhausted-cell-explanation-v1'
out.mkdir(exist_ok=False)
result = {'cell_id': 'Q6-sf5-m6144-n1', 'attempts': selected,
          'current_worker_attempts': 8, 'conditioning': 7, 'retained': 1,
          'required_retained': 3, 'process_count': 4,
          'source_refs': [{'path': 'python/controller.py', 'sha256': hashlib.sha256((root / 'python/controller.py').read_bytes()).hexdigest()}],
          'dispatch_performed': False, 'reserve_access': False}
(out / 'result.json').write_text(json.dumps(result, indent=2) + '\n')
with (root.parent / 'ENGINEERING-JOURNAL.md').open('a') as stream:
    stream.write('\n### Why one calibration cell exhausted its cap\n\n'
                 '`Q6-sf5-m6144-n1` has eight current-worker attempts, all capture-eligible. Four process UUIDs occurred; '
                 'the ordinary CellState conditioning rule reset when the process changed. Seven observations are conditioning '
                 'and only one is retained, short of three required retained observations at the eight-attempt cap. '
                 'This is a lifecycle/conditioning shortfall, not a query correctness failure or evidence of SQL infeasibility. '
                 'The r10 controller disables the special admitted calibration epoch; the ordinary generation and CellState rules apply. '
                 'Earlier generic references to epoch rules do not mean that special admission mode was active. '
                 'No attempt extension or replacement was performed. [Exact current-worker outcome bindings](capture-v10/Q/calibration-exhausted-cell-explanation-v1/result.json).\n')
    stream.flush(); os.fsync(stream.fileno())
print(json.dumps(result))
