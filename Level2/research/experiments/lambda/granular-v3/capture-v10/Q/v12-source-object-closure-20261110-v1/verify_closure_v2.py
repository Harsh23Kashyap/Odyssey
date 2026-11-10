"""Verify actual frozen source and archived bytes; not campaign admission."""
from pathlib import Path
import datetime
import hashlib
import json
import stat
import sys

if sys.flags.optimize:
    raise RuntimeError("OPTIMIZED_ASSERTIONS_FORBIDDEN")

Q = Path(__file__).resolve().parent
CAP = Q.parents[1]
FROZEN = '31016dbed7d5a8ae51f3a384861271a55f3be97cbf3d26b5b7946f8a51adc38b'
BUILT = '5b5f180df38ce2dc1b493bedf9462dcdb608a8dac088b13dfe4d822096f81472'

def digest(path):
    h = hashlib.sha256()
    with path.open('rb') as stream:
        before = stream.fileno()
        while chunk := stream.read(1024 * 1024): h.update(chunk)
    return h.hexdigest()

def scoped(relative):
    name = Path(relative)
    assert not name.is_absolute() and '..' not in name.parts
    assert name.parts[:2] != ('evidence', 'sealed-reserve')
    assert not (name.parts[:2] == ('evidence', 'raw') and name.name == 'reserve.jsonl')
    path = CAP / name
    assert path.resolve().is_relative_to(CAP) and path.is_file() and not path.is_symlink()
    return path

def bound(relative, expected):
    path = scoped(relative); before = path.stat()
    assert stat.S_ISREG(before.st_mode) and before.st_size == expected['bytes']
    actual = digest(path); after = path.stat()
    assert (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns, before.st_ctime_ns) == (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns, after.st_ctime_ns)
    assert actual == expected['sha256'], relative

freeze = scoped('evidence/source/freeze.json'); build = scoped('evidence/build/manifest.json')
assert digest(freeze) == FROZEN and digest(build) == BUILT
rows = json.loads(freeze.read_bytes())['artifacts']
assert len(rows) == 46015 and len({r['path'] for r in rows}) == len(rows)
verified = {}; total = 0
for row in rows:
    bound(row['path'], row)
    assert row['archived_path'] == 'evidence/source/objects/' + row['sha256']
    if row['sha256'] not in verified:
        bound(row['archived_path'], row)
        verified[row['sha256']] = row['bytes']
    else:
        assert verified[row['sha256']] == row['bytes']
    total += row['bytes']
review_path = scoped('Q/recorder-backpressure-review-20261109-v1/activation-v12/source-transition/prefreeze-source-root-review-v1.json')
review = json.loads(review_path.read_bytes()); indexed = {r['path']: r for r in rows}
assert len(review['source_patch_map']) == 33
for name, change in review['source_patch_map'].items():
    assert {k: indexed[name][k] for k in ('bytes', 'sha256')} == change['after']
assert digest(freeze) == FROZEN and digest(build) == BUILT
result = {'schema_version': 1, 'campaign_id': 'lambda-granular-v3-capture-r10',
          'status': 'ALL_CURRENT_FROZEN_SOURCE_AND_ARCHIVED_OBJECT_BYTES_VERIFIED_LOCAL_ONLY',
          'completed_utc': datetime.datetime.now(datetime.timezone.utc).isoformat(),
          'source_freeze_ref': {'path': 'evidence/source/freeze.json', 'bytes': freeze.stat().st_size, 'sha256': FROZEN},
          'build_manifest_ref': {'path': 'evidence/build/manifest.json', 'bytes': build.stat().st_size, 'sha256': BUILT},
          'python_optimization_level': sys.flags.optimize, 'source_rows': len(rows), 'source_logical_bytes': total,
          'unique_source_objects': len(verified), 'unique_object_bytes': sum(verified.values()),
          'reviewed_patch_paths_verified': 33,
          'prefreeze_review_ref': {'path': str(review_path.relative_to(CAP)), 'bytes': review_path.stat().st_size, 'sha256': digest(review_path)},
          'manifest_identity_encodes_all_verified_source_rows': True,
          'remote_archive_closure_claimed': False, 'scientific_admission': False,
          'cloud_calls': 0, 'reserve_payload_accessed': False, 'query_invoked': False,
          'limitations': ['Local source bytes only; not full campaign input/trace/log/archive closure or network-disabled scientific replay.',
                          'Source code and synthetic test fixtures may contain reserve-related names; no reserve measurement payload, log, gate or outcome was opened.']}
(Q / 'result-v2.json').write_text(json.dumps(result, indent=2) + '\n')
print(json.dumps(result))
