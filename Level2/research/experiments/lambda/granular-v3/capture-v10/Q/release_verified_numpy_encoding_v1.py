"""Release one generated archive encoding with exact full-GET restoration proof."""
import hashlib
import json
import os
import stat
import subprocess
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[1]
relative = 'Q/controller-numpy-closure-v2/package-v2/numpy-2.4.4-closure-v2.tar.gz'
path = root / relative
proof_rel = 'Q/controller-numpy-closure-v2/preservation-v2-final/runs/a2fd79d0-ee88-4707-9e48-0c8d31a91036/terminal.json'
proof_raw = (root / proof_rel).read_bytes()
assert hashlib.sha256(proof_raw).hexdigest() == '5eab081dcafc41bd2756bddc05aab14102193bb5fef3888b9a13665024a3499f'
proof = json.loads(proof_raw)
assert proof['status'] == 'NUMPY_CLOSURE_S3_FULL_GET_VERIFIED_NOT_ADMISSION'
row = proof['objects'][0]
expected = '9257eb0feb5379e948ee16d75e37deb234d8ee5815d8d378ab280e501d34573a'
assert row['sha256'] == row['get_sha256'] == expected and row['bytes'] == row['get_bytes'] == 15225440
assert row['full_get_sha256_verified'] is True and row['get_http_status'] == 200 and row['etag']
sys.path.insert(0, str(root / 'python'))
from actions import campaign_lock

def durable(target, value):
    raw = (json.dumps(value, sort_keys=True, indent=2) + '\n').encode()
    with target.open('xb') as stream:
        stream.write(raw); stream.flush(); os.fsync(stream.fileno())
    descriptor = os.open(target.parent, os.O_RDONLY)
    os.fsync(descriptor); os.close(descriptor)

def identity():
    current = root
    for part in Path(relative).parts:
        current = current / part
        assert not current.is_symlink()
    before = path.stat()
    assert stat.S_ISREG(before.st_mode) and before.st_nlink == 1 and before.st_size == row['bytes']
    with path.open('rb') as stream:
        assert hashlib.file_digest(stream, 'sha256').hexdigest() == expected
    after = path.stat()
    assert (before.st_ino, before.st_size, before.st_mtime_ns) == (after.st_ino, after.st_size, after.st_mtime_ns)
    return {'device': after.st_dev, 'inode': after.st_ino, 'bytes': after.st_size,
            'mode': stat.S_IMODE(after.st_mode), 'uid': after.st_uid, 'gid': after.st_gid,
            'mtime_ns': after.st_mtime_ns, 'sha256': expected}

with campaign_lock(root):
    before = identity()
    for source in (root / 'python').rglob('*.py'):
        assert relative not in source.read_text() and path.name not in source.read_text()
    opened = subprocess.run(['lsof', '--', str(path)], capture_output=True, text=True)
    assert opened.returncode == 1 and not opened.stdout.strip(), 'OPEN_HANDLE_OR_LSOF_FAILURE'
    out = root / 'Q/numpy-encoding-cache-release-v1'
    out.mkdir(exist_ok=False)
    durable(out / 'STARTED.json', {'status': 'ROOT_REVIEWED_EXACT_ONE_ENCODING_RELEASE', 'path': relative,
        'preimage': before, 'proof_path': proof_rel, 'proof_sha256': hashlib.sha256(proof_raw).hexdigest(),
        'scope': 'Generated archive copy only. No source/member body or manifest removal; exact remote restoration required before local package verification.'})
    durable(out / 'restore-locator.json', {'bucket': 'harsh-lambda-full-v1-356764711652', **row,
        'local_path': relative, 'restore_method': 'GET exact key with IfMatch etag; verify exact bytes/SHA; atomically restore original path and mode/mtime before local verification.'})
    durable(out / 'unlink-intent.json', {'path': relative, 'bytes': row['bytes'], 'sha256': expected})
    assert identity() == before
    path.unlink()
    descriptor = os.open(path.parent, os.O_RDONLY)
    os.fsync(descriptor); os.close(descriptor)
    space = os.statvfs(root)
    terminal = {'status': 'RELEASED_ONE_VERIFIED_NUMPY_ARCHIVE_ENCODING', 'bytes': row['bytes'],
        'available_bytes_after': space.f_bavail * space.f_frsize, 'floor_bytes': 51539607552,
        'query_invoked': False, 'reserve_access': False}
    durable(out / 'terminal.json', terminal)
    print(json.dumps(terminal))
