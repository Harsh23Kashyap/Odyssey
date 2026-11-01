"""Losslessly preserve the settled V5 ledger prefix, with no controller mutation."""
import gzip
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
HERE = Path(__file__).resolve().parent
EXPECTED = 'e4b5691cf1c81552149d01bd76b5b6e0a665cd7b25e1cef2be6c495bf39d0aab'
source = ROOT / 'evidence/raw/calibration.jsonl'
data = source.read_bytes()
assert hashlib.sha256(data).hexdigest() == EXPECTED
rows = [json.loads(line) for line in data.splitlines()]
counts = {kind: sum(row['record_type'] == kind for row in rows)
          for kind in ('DISPATCH', 'OUTCOME', 'RESOLUTION')}
assert counts == {'DISPATCH': 248, 'OUTCOME': 246, 'RESOLUTION': 2}
target = HERE / 'calibration-prefix.jsonl.gz'
with target.open('xb') as output:
    with gzip.GzipFile(fileobj=output, filename='', mode='wb', mtime=0) as encoded:
        encoded.write(data)
assert gzip.decompress(target.read_bytes()) == data
assert source.read_bytes() == data
receipt = {
    'status': 'LOSSLESS_SETTLED_CALIBRATION_PREFIX_VERIFIED_NOT_ADMISSION',
    'source_path': str(source.relative_to(ROOT)),
    'source_bytes': len(data), 'source_sha256': EXPECTED, 'counts': counts,
    'compressed_ref': {'path': str(target.relative_to(ROOT)),
                       'bytes': target.stat().st_size,
                       'sha256': hashlib.sha256(target.read_bytes()).hexdigest()},
    'source_unchanged': True, 'query_dispatch_authorized': False,
}
with (HERE / 'receipt.json').open('x') as output:
    json.dump(receipt, output, sort_keys=True, indent=2)
    output.write('\n')
print(json.dumps(receipt, sort_keys=True))
