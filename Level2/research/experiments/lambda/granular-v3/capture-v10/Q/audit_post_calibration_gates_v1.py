"""Read-only gate dependency audit; never read sealed evaluation or dispatch."""
import json
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / 'python'))
from campaign import require_gate

rows = []
for name in ('readiness', 'platform-readiness', 'stress', 'platform-stress',
             'calibration', 'platform-calibration', 'overhead', 'platform-overhead',
             'faults', 'platform-faults', 'operator-mapping', 'qualification'):
    try:
        gate = require_gate(root, name)
        rows.append({'gate': name, 'state': 'CURRENT', 'receipt_path': gate['receipt_path']})
    except (RuntimeError, ValueError, FileNotFoundError) as error:
        rows.append({'gate': name, 'state': 'NOT_CURRENT', 'reason': str(error)})
out = root / 'Q/post-calibration-gate-audit-v1.json'
with out.open('x') as stream:
    json.dump({'status': 'READ_ONLY_GATE_AUDIT', 'gates': rows,
               'dispatch_performed': False, 'reserve_access': False}, stream, indent=2)
print(json.dumps(rows, indent=2))
