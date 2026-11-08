"""Record the actual calibration pause without promoting a passed gate."""
import hashlib
import json
import os
import shutil
from pathlib import Path

root = Path(__file__).resolve().parents[1]
receipt_path = root / 'evidence/actions/d9742833e8a847339b283bdcc2f9b9a0/terminal.json'
raw = receipt_path.read_bytes()
receipt = json.loads(raw)
assert receipt['status'] == 'SUCCEEDED'
assert receipt['result']['state'] == 'PAUSED_LOCAL_ARCHIVE_CACHE'
assert receipt['result']['new_attempts'] == 53
out = root / 'Q/calibration-53-attempt-storage-hold-v1'
out.mkdir(exist_ok=False)
result = {'status': 'SETTLED_CALIBRATION_RUN_PAUSED_NOT_COMPLETE',
          'receipt_path': str(receipt_path.relative_to(root)),
          'receipt_sha256': hashlib.sha256(raw).hexdigest(),
          'result': receipt['result'], 'free_bytes': shutil.disk_usage(root).free,
          'floor_bytes': 51539607552, 'dispatch_performed': False,
          'reserve_access': False}
(out / 'result.json').write_text(json.dumps(result, indent=2) + '\n')
with (root.parent / 'ENGINEERING-JOURNAL.md').open('a') as stream:
    stream.write('\n### Calibration storage hold after 53 new attempts\n\n'
                 'The normal calibration action `d9742833e8a847339b283bdcc2f9b9a0` terminated successfully as a controller action, '
                 'with result `PAUSED_LOCAL_ARCHIVE_CACHE` and 53 new attempts. This does not pass the calibration gate. '
                 'The settled observations remain charged and preserved. Recovery must restore local headroom under the unchanged '
                 '48 GiB floor before normal resumption; no blind retries or reserve access are authorized by this pause. '
                 '[Exact receipt and storage check](capture-v10/Q/calibration-53-attempt-storage-hold-v1/result.json).\n')
    stream.flush(); os.fsync(stream.fileno())
print(json.dumps(result))
