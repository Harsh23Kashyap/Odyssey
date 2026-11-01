"""Remove only this phase's failed generated gzip spool; retain all originals."""
import argparse
import hashlib
import json
import os
import stat
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'python'))
from actions import campaign_lock, atomic_create_json

def digest(path):
    h = hashlib.sha256()
    with path.open('rb') as body:
        for chunk in iter(lambda: body.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()

def need(value, reason):
    if not value:
        raise ValueError(reason)

def identity(value):
    return tuple(getattr(value, key) for key in (
        'st_dev', 'st_ino', 'st_mode', 'st_nlink', 'st_uid', 'st_gid',
        'st_size', 'st_mtime_ns', 'st_ctime_ns'))

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--expected-sha256', required=True)
    args = parser.parse_args()
    base = ROOT / 'evidence/qualification/vm-three-body-preservation/after-v5-archive-1'
    spool = base / 'archive.partial.tar.gz'
    here = Path(__file__).resolve().parent
    with campaign_lock(ROOT):
        need(not (ROOT / 'evidence/control/stop-resumed.json').exists(), 'LIVE_ACK')
        need(not spool.is_symlink() and spool.resolve() == spool, 'SPOOL_PATH_CHANGED')
        before = spool.stat()
        need(stat.S_ISREG(before.st_mode) and before.st_nlink == 1
             and before.st_size == 1073546935, 'EXACT_FAILED_SPOOL_REQUIRED')
        failure = json.loads((base / 'failure.json').read_bytes())
        need(failure == {'message': 'BOUNDED_COMPRESSED_SPOOL_EXCEEDED',
                         'status': 'FAILED_NO_ORIGINAL_UNLINK', 'type': 'ValueError'},
             'WRONG_FAILURE')
        terminal = json.loads((ROOT / 'evidence/actions/02557bca5b9c47e28df960b03713cefc/terminal.json').read_bytes())
        need(terminal['status'] == 'FAILED', 'ARCHIVE_NOT_TERMINAL_FAILED')
        plan_path = ROOT / 'evidence/qualification/vm-three-body-subjects-v1/after-v5-cache-pause-1/plan.json'
        need(digest(plan_path) == 'bb0fd4bbee578b12bc6b223fb1ee75427f4da2a7cb9391b961869a88111c8578', 'PLAN_CHANGED')
        plan = json.loads(plan_path.read_bytes())
        originals = []
        for row in plan['files']:
            original = ROOT / row['path']
            current = original.stat()
            need(not original.is_symlink() and current.st_dev == row['stat']['dev']
                 and current.st_ino == row['stat']['ino'] and current.st_nlink == 1
                 and current.st_size == row['stat']['bytes']
                 and current.st_mtime_ns == row['stat']['mtime_ns']
                 and current.st_ctime_ns == row['stat']['ctime_ns'], 'ORIGINAL_METADATA_CHANGED')
            originals.append((original, current))
        need(digest(spool) == args.expected_sha256 and identity(spool.stat()) == identity(before), 'SPOOL_CHANGED')
        ledger = ROOT / 'evidence/raw/calibration.jsonl'
        need(digest(ledger) == 'e4b5691cf1c81552149d01bd76b5b6e0a665cd7b25e1cef2be6c495bf39d0aab', 'LEDGER_CHANGED')
        atomic_create_json(here / 'started.json', {
            'status': 'EXACT_GENERATED_FAILED_SPOOL_CLEANUP_STARTED',
            'path': str(spool.relative_to(ROOT)), 'bytes': before.st_size,
            'sha256': args.expected_sha256, 'original_count': len(originals),
            'original_metadata_unchanged': True, 'original_body_rehashed': False,
            'tool_sha256': digest(Path(__file__)), 'query_dispatch_authorized': False})
        need(identity(spool.stat()) == identity(before), 'SPOOL_CHANGED_BEFORE_UNLINK')
        spool.unlink()
        fd = os.open(base, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
        need(all(identity(path.stat()) == identity(previous) for path, previous in originals), 'ORIGINAL_CHANGED')
        need(digest(ledger) == 'e4b5691cf1c81552149d01bd76b5b6e0a665cd7b25e1cef2be6c495bf39d0aab', 'LEDGER_CHANGED_AFTER')
        atomic_create_json(here / 'terminal.json', {
            'status': 'GENERATED_FAILED_PARTIAL_REMOVED_ORIGINALS_PRESERVED',
            'removed_bytes': before.st_size, 'removed_sha256': args.expected_sha256,
            'original_metadata_unchanged': True, 'failure_metadata_retained': True,
            'ledger_unchanged': True, 'query_dispatch_authorized': False})
        print('GENERATED_FAILED_PARTIAL_REMOVED_ORIGINALS_PRESERVED')

if __name__ == '__main__':
    main()
