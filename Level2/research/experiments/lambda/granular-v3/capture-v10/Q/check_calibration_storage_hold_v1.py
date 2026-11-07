"""Read settled calibration evidence without dispatching or retrying queries."""
import collections
import json
import os
from pathlib import Path

root = Path(__file__).resolve().parents[1]
rows = [json.loads(line) for line in (root / 'evidence/raw/calibration.jsonl').open() if line.strip()]
counts = collections.Counter(row.get('record_type') for row in rows)
outcomes = [r for r in rows if r.get('record_type') == 'OUTCOME']
latest = []
for row in outcomes[-3:]:
    observation = row['observation']
    latest.append({'attempt_id': row['attempt_id'], 'cell_id': row['cell_id'],
                   **{key: observation.get(key) for key in ('correctness_success', 'archive_complete', 'benchmark_eligible', 'trace_complete')}})
terminal = json.loads((root / 'evidence/actions/602d8e934bcb4b838f032a96e43369e4/terminal.json').read_text())
assert terminal['result']['state'] == 'PAUSED_LOCAL_ARCHIVE_CACHE'
assert terminal['result']['new_attempts'] == 2
assert all(all(r[k] is True for k in ('correctness_success', 'archive_complete', 'benchmark_eligible', 'trace_complete')) for r in latest)
space = os.statvfs(root)
print(json.dumps({'status': 'SETTLED_OUTCOMES_VERIFIED_STORAGE_HOLD_REMAINS', 'ledger_counts': dict(counts),
                  'latest_outcomes': latest, 'controller_result': terminal['result'],
                  'available_bytes': space.f_bavail * space.f_frsize, 'floor_bytes': 51539607552,
                  'dispatch_performed': False, 'reserve_access': False}, indent=2))
