"""Record terminal calibration evidence without hiding the exhausted cell."""
import hashlib
import json
import os
from pathlib import Path

root = Path(__file__).resolve().parents[1]
path = root / 'evidence/actions/a1db854ac9b245e09b3c1cdb0e927759/terminal.json'
raw = path.read_bytes()
receipt = json.loads(raw)
result = receipt['result']
assert receipt['status'] == 'SUCCEEDED' and result['state'] == 'CAPTURE_COMPLETE'
assert result['archive_audit_closure']['state'] == 'CLOSED'
assert (result['completed_cells'], result['exhausted_cells'], result['new_attempts']) == (47, 1, 40)
gate = json.loads((root / 'evidence/gates/calibration.json').read_bytes())
assert gate['receipt_path'] == str(path.relative_to(root))
assert gate['receipt_sha256'] == hashlib.sha256(raw).hexdigest()
out = root / 'Q/calibration-capture-complete-checkpoint-v1'
out.mkdir(exist_ok=False)
document = {'status': 'CALIBRATION_CAPTURE_TERMINAL_WITH_ONE_EXHAUSTED_CELL',
            'receipt': {'path': str(path.relative_to(root)), 'sha256': hashlib.sha256(raw).hexdigest()},
            'result': result, 'gate': gate, 'dispatch_performed': False,
            'reserve_access': False}
(out / 'result.json').write_text(json.dumps(document, indent=2) + '\n')
with (root.parent / 'ENGINEERING-JOURNAL.md').open('a') as stream:
    stream.write('\n### Calibration capture terminal; qualification continues\n\n'
                 'After storage recovered above the unchanged floor, the normal calibration entrypoint resumed. '
                 'Action `a1db854ac9b245e09b3c1cdb0e927759` returned `CAPTURE_COMPLETE`, with a `CLOSED` archive audit, '
                 '40 new attempts, 47 completed cells, zero carried-complete cells and one exhausted cell. '
                 'The ordinary calibration gate now binds this terminal receipt. Exhaustion remains a visible limitation; '
                 'this is not 48 successfully completed cells, overall qualification, model validation or phase completion. '
                 'Current-worker success counts do not replace the declared conditioning/retained epoch rules. '
                 'The normal `run --until qualification` sequence has been started and remains responsible for all admission checks. '
                 '[Exact terminal and gate binding](capture-v10/Q/calibration-capture-complete-checkpoint-v1/result.json).\n')
    stream.flush(); os.fsync(stream.fileno())
print(json.dumps(document))
