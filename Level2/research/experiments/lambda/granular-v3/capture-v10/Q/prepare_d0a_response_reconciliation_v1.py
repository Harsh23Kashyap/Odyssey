"""Prepare original-response reconciliation proof; never dispatch a query."""
import hashlib
import json
import os
from pathlib import Path

root = Path(__file__).resolve().parents[1]
attempt = 'd0a9385c-af43-4606-833a-c42826fd3bf9'
base = root / 'evidence/attempts/calibration/Q6-sf5-m6144-n1' / attempt
request = json.loads((base / 'request.json').read_text())
assert request['attempt_id'] == attempt and request['block'] == 'calibration'
digest = lambda path: hashlib.sha256(path.read_bytes()).hexdigest()
proof = {'kind': 'FINAL_INVOKE_RESPONSE', 'attempt_id': attempt,
         'response_sha256': digest(base / 'invoke-response.bin'),
         'metadata_sha256': digest(base / 'invoke-metadata.json'),
         'scope': 'Reconcile the retained original response; no worker reinvocation and no refunded attempt.'}
path = base / 'original-response-reconciliation-proof-v1.json'
raw = (json.dumps(proof, sort_keys=True, indent=2) + '\n').encode()
with path.open('xb') as stream:
    stream.write(raw)
    stream.flush()
    os.fsync(stream.fileno())
print(json.dumps({'status': 'ORIGINAL_RESPONSE_PROOF_PREPARED_NOT_RECONCILED', 'proof_path': str(path.relative_to(root)), 'proof_sha256': hashlib.sha256(raw).hexdigest(), 'cloud_calls': False}))
