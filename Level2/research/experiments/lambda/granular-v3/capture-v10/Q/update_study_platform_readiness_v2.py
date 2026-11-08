"""Record current-cohort platform readiness and active stress milestone."""
import hashlib
import html
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path

cap = Path(__file__).resolve().parents[1]
guide = cap.parents[4] / 'reports/study-guide/edinburgh-study-guide.html'
action_rel = 'evidence/actions/41c6ca26a5274c67b0ee37693877a25d/terminal.json'
gate_rel = 'evidence/gates/platform-readiness.json'
stress_rel = 'evidence/actions/fa03444cc6f94e298a5df88763b06283/started.json'
refs = {rel: (cap / rel).read_bytes() for rel in (action_rel, gate_rel, stress_rel)}
action, gate, stress = (json.loads(refs[x]) for x in (action_rel, gate_rel, stress_rel))
assert action.get('status') == 'SUCCEEDED' and action.get('operation') == 'platform'
assert gate.get('receipt_path') == action_rel
assert gate.get('receipt_sha256') == hashlib.sha256(refs[action_rel]).hexdigest()
result = action['result']
assert result.get('platform_gate_eligible') is True
assert result.get('current_cohort_platform_complete') is True
assert result.get('current_cohort_runtime_done_complete') is True
assert len(result.get('current_cohort_attempt_ids', [])) == 40
assert result.get('all_recorded_platform_complete') is False
assert result.get('historical_missing_runtime_done_attempts') == [
    'c2209c6f-0a47-4469-9598-ca8463414e0d',
    'c961ce7f-29ad-4ea5-99bd-b308b49c4be3',
    'ce54c5eb-0333-4a2b-8f80-e58992de4b52']
assert stress.get('status') == 'STARTED' and stress.get('operation') == 'stress'
raw = guide.read_bytes(); text = raw.decode()
pattern = r'<p id="checkpoint-w18-20261107">.*?</p>'
matches = re.findall(pattern, text, flags=re.S)
assert len(matches) == 1
out = cap / 'Q/study-platform-readiness-checkpoint-v2'
out.mkdir(exist_ok=False)
(out / 'prior-paragraph.html').write_text(matches[0])
assert guide.read_bytes() == raw
stamp = html.escape(datetime.now(timezone.utc).isoformat())
note = f'''<p id="checkpoint-w18-20261107"><b>Verified checkpoint, {stamp}:</b> Current-worker readiness is complete for all 40 cells. Calibration capture completed with 47 cells complete and one cell, <code>Q6-sf5-m6144-n1</code>, exhausted at eight attempts after process changes left seven outcomes conditioning and only one retained out of three required; all eight were capture-eligible, so this is not a query-infeasibility finding. Platform-readiness now passes for the current 40-attempt deployment cohort, including runtime-done completeness. Three historical attempts still lack runtime-done records; the gate explicitly scopes eligibility to the current cohort and does not claim all recorded history is complete. The ordinary qualification run has advanced to stress validation, which is active and has not passed. Auxiliary measurements, discovery, model fitting and freezing, confirmation, reserve capture, offline replay and final reporting remain incomplete. The reserve remains unopened.</p>'''
updated = re.sub(pattern, lambda _: note, text, count=1, flags=re.S).encode()
with guide.open('wb') as stream:
    stream.write(updated); stream.flush(); os.fsync(stream.fileno())
journal = cap.parent / 'ENGINEERING-JOURNAL.md'
entry = ('\n\nPlatform-readiness milestone: current deployment cohort passed (40/40 current attempts have platform and runtime-done completeness); '
         'three historical attempts remain without runtime-done records and are not promoted into the current gate. '
         'Calibration remains 47 complete / 1 cap-exhausted after process-conditioning resets. The normal qualification run is now in active stress validation, not a stress pass. '
         'Reserve remains unopened. Evidence: [platform gate](capture-v10/evidence/gates/platform-readiness.json), '
         '[platform receipt](capture-v10/' + action_rel + '), [stress STARTED receipt](capture-v10/' + stress_rel + ').\n')
with journal.open('a') as stream:
    stream.write(entry); stream.flush(); os.fsync(stream.fileno())
result_doc = {'status': 'STUDY_GUIDE_AND_JOURNAL_UPDATED', 'guide': str(guide),
    'guide_prior_sha256': hashlib.sha256(raw).hexdigest(), 'guide_sha256': hashlib.sha256(updated).hexdigest(),
    'journal': str(journal), 'appended_entry_sha256': hashlib.sha256(entry.encode()).hexdigest(),
    'checkpoint_id_count': len(re.findall(r'<p id="checkpoint-w18-20261107">', updated.decode())),
    'platform_action_ref': {'path': action_rel, 'sha256': hashlib.sha256(refs[action_rel]).hexdigest()},
    'platform_gate_ref': {'path': gate_rel, 'sha256': hashlib.sha256(refs[gate_rel]).hexdigest()},
    'stress_started_ref': {'path': stress_rel, 'sha256': hashlib.sha256(refs[stress_rel]).hexdigest()},
    'scope': {'current_cohort': 40, 'platform_complete': True, 'runtime_done_complete': True,
              'all_recorded_platform_complete': False, 'historical_missing_runtime_done_count': 3,
              'stress_status': 'STARTED_NOT_PASSED'}}
(out / 'result.json').write_text(json.dumps(result_doc, indent=2) + '\n')
print(json.dumps(result_doc))
