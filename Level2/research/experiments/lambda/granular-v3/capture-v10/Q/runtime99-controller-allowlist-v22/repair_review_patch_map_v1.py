"""Complete the review's exact patch-map binding and replay the strict gate."""
import hashlib
import json
import os
import sys
from pathlib import Path
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / 'python'))
import current_native_qualification_transition as gate

def raw_json(value):
    return (json.dumps(value, sort_keys=True, indent=2) + '\n').encode()

path = ROOT / gate.RUNTIME99_SOURCE_REVIEW_PATH
old = path.read_bytes()
with (HERE / 'source-review-incomplete-patch-map-v1.json').open('xb') as stream:
    stream.write(old)
review = json.loads(old)
candidate = json.loads((ROOT / gate.RUNTIME99_SOURCE_CANDIDATE_PATH).read_bytes())
assert candidate['successor_freeze_ref']['sha256'] == 'e6be8f2f3ce1e73fa1928bd407ef0ad751ac559b328a0a1da520f5f0b24fb7e1'
assert review['candidate_ref']['sha256'] == hashlib.sha256((ROOT / gate.RUNTIME99_SOURCE_CANDIDATE_PATH).read_bytes()).hexdigest()
review['source_patch_map'] = candidate['source_patch_map']
temporary = path.with_name(path.name + '.patch-map-v1.tmp')
with temporary.open('xb') as stream:
    stream.write(raw_json(review)); stream.flush(); os.fsync(stream.fileno())
os.replace(temporary, path)
allocation = json.loads((ROOT / 'config/telemetry-allocation-contract-v2.json').read_bytes())
result = gate.verify(ROOT, allocation)
assert result['status'] == 'QUALIFIED_NATIVE_RUNTIME99_CONTROLLER_SOURCE_TRANSITION'
with (HERE / 'strict-source-transition-result-v1.json').open('xb') as stream:
    stream.write(raw_json(result))
print(json.dumps({'status': result['status'], 'campaign_admission': result['campaign_admission'],
                  'review_sha256': hashlib.sha256(path.read_bytes()).hexdigest()}))
