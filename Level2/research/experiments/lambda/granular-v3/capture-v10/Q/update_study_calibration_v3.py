"""Refresh the W18 engineering-study checkpoint from the completed calibration receipt."""
import hashlib
import html
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path

cap = Path(__file__).resolve().parents[1]
guide = cap.parents[4] / 'reports/study-guide/edinburgh-study-guide.html'
action_rel = 'evidence/actions/a1db854ac9b245e09b3c1cdb0e927759/terminal.json'
action_path = cap / action_rel
action_raw = action_path.read_bytes()
action = json.loads(action_raw)
assert action.get('status') == 'SUCCEEDED' and action.get('exit_code') == 0
result = action.get('result', {})
assert result == {'archive_audit_closure': {'state': 'CLOSED'}, 'block': 'calibration',
                  'carried_complete_cells': 0, 'completed_cells': 47, 'exhausted_cells': 1,
                  'new_attempts': 40, 'state': 'CAPTURE_COMPLETE'}
ledger = cap / 'evidence/raw/calibration.jsonl'
records = [json.loads(line) for line in ledger.read_text().splitlines()]
cell = 'Q6-sf5-m6144-n1'
rows = [r for r in records if r.get('cell_id') == cell]
current_prefix = 'harsh-lambda-granular-v3-r10-g99a0fdc081f4-2731cf75'
rows = [r for r in rows if r.get('record_type') != 'DISPATCH' or r.get('deployment_identity', {}).get('function_name', '').startswith(current_prefix)]
current_ids = {r['attempt_id'] for r in rows if r.get('record_type') == 'DISPATCH'}
rows = [r for r in rows if r.get('record_type') != 'OUTCOME' or r.get('attempt_id') in current_ids]
dispatches = {r['attempt_id']: r for r in rows if r.get('record_type') == 'DISPATCH'}
outcomes = {r['attempt_id']: r for r in rows if r.get('record_type') == 'OUTCOME'}
assert len(dispatches) == 8 and set(dispatches) == set(outcomes)
assert all(r.get('qualification', {}).get('benchmark_eligible') is True for r in outcomes.values())
retained = [r for r in outcomes.values() if r.get('cohort') == 'retained']
conditioning = [r for r in outcomes.values() if r.get('cohort') == 'conditioning']
assert len(retained) == 1 and len(conditioning) == 7
processes = {r.get('observation', {}).get('process_uuid') for r in outcomes.values()}
assert len(processes) == 4
raw = guide.read_bytes()
text = raw.decode()
pattern = r'<p id="checkpoint-w18-20261107">.*?</p>'
matches = re.findall(pattern, text, flags=re.S)
assert len(matches) == 1
out = cap / 'Q/study-calibration-checkpoint-v3'
out.mkdir(exist_ok=False)
(out / 'prior-paragraph.html').write_text(matches[0])
assert guide.read_bytes() == raw
note = f'''<p id="checkpoint-w18-20261107"><b>Verified checkpoint, {html.escape(datetime.now(timezone.utc).isoformat())}:</b> Current-worker readiness is complete for all 40 cells. The completed calibration action <code>a1db854ac9b245e09b3c1cdb0e927759</code> reports <code>CAPTURE_COMPLETE</code>: 47 cells complete, one exhausted, 40 new attempts, and archive closure <code>CLOSED</code>. Cell <code>Q6-sf5-m6144-n1</code> reached its eight-dispatch cap with all eight outcomes capture-eligible; four process UUIDs caused seven outcomes to remain conditioning, leaving one retained outcome out of three required. This is a lifecycle-conditioning exhaustion, not a query-infeasibility finding. The journal retains independently verified transfer-only and SQL-readiness worked examples with their measured boundaries. The ordinary <code>run --until qualification</code> sequence is active at platform-readiness; qualification has not passed. Auxiliary measurements, discovery, model fitting and freezing, confirmation, reserve capture, offline replay and final reporting remain incomplete. The reserve remains unopened. No overall completion percentage or end-to-end ETA has been verified.</p>'''
updated = re.sub(pattern, lambda _: note, text, count=1, flags=re.S).encode()
with guide.open('wb') as stream:
    stream.write(updated)
    stream.flush()
    os.fsync(stream.fileno())
result_doc = {'status': 'STUDY_GUIDE_UPDATED', 'guide': str(guide),
              'prior_sha256': hashlib.sha256(raw).hexdigest(),
              'new_sha256': hashlib.sha256(updated).hexdigest(),
              'checkpoint_id_count': len(re.findall(r'<p id="checkpoint-w18-20261107">', updated.decode())),
              'calibration_action': {'path': action_rel, 'sha256': hashlib.sha256(action_raw).hexdigest(),
                                     'result': result},
              'calibration_cell': {'cell_id': cell, 'dispatches': len(dispatches),
                                   'capture_eligible': 8, 'conditioning': len(conditioning),
                                   'retained': len(retained), 'required_retained': 3,
                                   'process_uuid_count': len(processes)}}
(out / 'result.json').write_text(json.dumps(result_doc, indent=2) + '\n')
print(json.dumps(result_doc))
