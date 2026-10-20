"""Preserve the complete identity correction against the superseded frozen build."""
from pathlib import Path
import difflib
import hashlib
import json

root = Path(__file__).resolve().parents[1]
frozen_path = root / 'evidence/build/revisions/initial-page-identity-review/evidence/source/freeze.json'
frozen = {item['path']: item for item in json.loads(frozen_path.read_text())['artifacts']}
names = [
    'crates/granular-trace/src/lib.rs',
    'crates/granular-trace/src/tests.rs',
    'vendor/parquet-56.2.1/src/column/page.rs',
    'vendor/parquet-56.2.1/src/column/reader.rs',
    'vendor/parquet-56.2.1/src/file/serialized_reader.rs',
    'vendor/parquet-56.2.1/src/arrow/arrow_reader/mod.rs',
    'src/auxiliary.rs',
    'tests/rust_instrumentation_fixture.rs',
    'tests/rust_instrumentation_inventory.py',
    'tests/rust_parquet_identity_patch.py',
    'tests/rust_identity_provenance.py',
]
out = root / 'evidence/source/revisions/parquet-identity-v1'
out.mkdir(parents=True, exist_ok=False)
(out / 'objects').mkdir()
entries, patch = [], []
for name in names:
    previous = b''
    if name in frozen:
        item = frozen[name]
        previous = (root / item['archived_path']).read_bytes()
        assert hashlib.sha256(previous).hexdigest() == item['sha256']
    current = (root / name).read_bytes()
    before_hash = hashlib.sha256(previous).hexdigest() if name in frozen else None
    after_hash = hashlib.sha256(current).hexdigest()
    destination = out / 'objects' / after_hash
    if not destination.exists():
        destination.write_bytes(current)
    entries.append({'path': name, 'before_sha256': before_hash,
                    'before_object': frozen.get(name, {}).get('archived_path'),
                    'after_sha256': after_hash,
                    'after_object': str(destination.relative_to(root))})
    patch.extend(difflib.unified_diff(previous.decode().splitlines(True), current.decode().splitlines(True),
                                     fromfile='before/' + name, tofile='after/' + name))
delta = ''.join(patch).encode()
(out / 'identity-correction.patch').write_bytes(delta)
manifest = {'schema_version': 3, 'reason': 'Repair fixable page/column/batch identity gaps before any deployment',
            'baseline_freeze': str(frozen_path.relative_to(root)), 'files': entries,
            'patch_sha256': hashlib.sha256(delta).hexdigest(),
            'record_layout_changed': False,
            'bounded_state': 'Constant per-reader state; page mappings emitted as four fixed-size event records; no retained per-page map',
            'identity_contract': 'parquet-reader-page-batch-v1'}
(out / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
print(json.dumps({'manifest': str((out/'manifest.json').relative_to(root)),
                  'files': len(entries), 'patch_sha256': manifest['patch_sha256']}, indent=2))
