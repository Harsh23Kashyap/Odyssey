"""Verify that the removed generated partial is retained in the complete archive."""
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
HERE = Path(__file__).resolve().parent
receipt_path = ROOT / 'evidence/qualification/vm-three-body-preservation/after-v5-archive-2/archive-receipt.json'
receipt = json.loads(receipt_path.read_bytes())
archive_ref = receipt['archive_ref']
assert archive_ref['bytes'] == 1481913275
assert archive_ref['sha256'] == '89e69e7f5ed623e13468c075d33aa056d15e68995f9de922817ae491e7aa37db'
length = 1073546935
remaining = length
checksum = hashlib.sha256()
with (ROOT / archive_ref['path']).open('rb') as source:
    while remaining:
        chunk = source.read(min(1024 * 1024, remaining))
        assert chunk
        checksum.update(chunk)
        remaining -= len(chunk)
assert checksum.hexdigest() == '7cacc5cde8a070d37792f4105d8cb7b928194b26903823839dc5f1c9b2475b5a'
proof = {
    'status': 'REMOVED_GENERATED_PARTIAL_RECOVERABLE_AS_EXACT_COMPLETE_ARCHIVE_PREFIX',
    'complete_archive_ref': archive_ref, 'offset': 0, 'prefix_bytes': length,
    'prefix_sha256': checksum.hexdigest(),
    'scope': 'Local byte-range verification; remote preservation requires the separate full-GET proof.',
    'query_dispatch_authorized': False,
}
with (HERE / 'prefix-proof.json').open('x') as output:
    json.dump(proof, output, sort_keys=True, indent=2)
    output.write('\n')
print(json.dumps(proof, sort_keys=True))
