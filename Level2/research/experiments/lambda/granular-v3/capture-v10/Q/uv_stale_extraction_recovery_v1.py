"""Inventory or remove only old unused UV temporary package-extraction caches.

Installed environments, archive/build/source caches, credentials and research
artifacts are outside this fixed namespace and are never removed.
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE = Path('/Users/harshkashyap/.cache/uv')
OUT = ROOT / 'Q/uv-stale-extraction-recovery-v1'
CUTOFF = datetime(2026, 10, 18, tzinfo=timezone.utc).timestamp()

def canonical(value):
    return (json.dumps(value, sort_keys=True, indent=2) + '\n').encode()

def digest(raw):
    return hashlib.sha256(raw).hexdigest()

def durable(path, value):
    raw = canonical(value)
    with path.open('xb') as stream:
        stream.write(raw); stream.flush(); os.fsync(stream.fileno())
    descriptor = os.open(path.parent, os.O_RDONLY)
    os.fsync(descriptor); os.close(descriptor)

def validate_base():
    current = Path(BASE.anchor)
    for part in BASE.parts[1:]:
        current = current / part
        state = current.lstat()
        assert stat.S_ISDIR(state.st_mode) and not stat.S_ISLNK(state.st_mode), 'CACHE_ANCESTOR_CHANGED'
    assert BASE.resolve() == BASE and BASE.stat().st_uid == os.getuid()
    assert shutil.rmtree.avoids_symlink_attacks, 'FD_SAFE_REMOVAL_REQUIRED'

def tree_identity(path):
    assert path.parent == BASE and re.fullmatch(r'\.tmp[A-Za-z0-9]+', path.name)
    top = path.lstat()
    assert stat.S_ISDIR(top.st_mode) and top.st_uid == os.getuid() and top.st_mtime < CUTOFF
    rows = []
    total = 0
    names = set()
    for directory, dirs, files in os.walk(path, followlinks=False):
        dirs.sort(); files.sort()
        for name in [*dirs, *files]:
            candidate = Path(directory) / name
            state = candidate.lstat()
            assert state.st_uid == os.getuid() and state.st_dev == top.st_dev and state.st_mtime < CUTOFF
            assert stat.S_ISREG(state.st_mode) or stat.S_ISDIR(state.st_mode) or stat.S_ISLNK(state.st_mode)
            rel = str(candidate.relative_to(path))
            rows.append([rel, state.st_ino, state.st_size, state.st_mtime_ns, state.st_mode, state.st_nlink])
            if stat.S_ISREG(state.st_mode):
                total += state.st_size
            if '/' not in rel:
                names.add(rel)
    assert len(rows) <= 100000 and total <= 512 * 1024**2
    return {'name': path.name, 'device': top.st_dev, 'inode': top.st_ino,
            'mtime_ns': top.st_mtime_ns, 'node_count': len(rows), 'logical_bytes': total,
            'tree_metadata_sha256': digest(canonical(rows)), 'package_entries': sorted(names)[:30]}

def no_active_use(paths):
    # Inspect names in memory only; never persist unrelated process arguments or file paths.
    opened = subprocess.run(['lsof', '-n', '-u', str(os.getuid()), '-Fn'], capture_output=True, text=True)
    assert opened.returncode == 0, 'OPEN_FILE_INVENTORY_FAILED'
    assert not any(line.startswith('n') and any(line[1:] == str(p) or line[1:].startswith(str(p) + '/') for p in paths)
                   for line in opened.stdout.splitlines()), 'CANDIDATE_CACHE_IS_OPEN'
    processes = subprocess.run(['ps', '-axo', 'command'], capture_output=True, text=True, check=True).stdout
    assert not any(str(path) in processes for path in paths), 'CANDIDATE_CACHE_IN_PROCESS_COMMAND'
    assert not any(re.search(r'(^|/)uv\s+(pip|sync|cache|build|add|remove|venv|lock)\b', line)
                   for line in processes.splitlines()), 'PACKAGE_INSTALLER_ACTIVE'

def prepare():
    validate_base()
    rows = []
    for path in sorted(BASE.glob('.tmp*')):
        if path.is_symlink() or not path.is_dir():
            continue
        try:
            rows.append(tree_identity(path))
        except (AssertionError, OSError):
            continue
    assert 0 < len(rows) <= 160 and sum(row['logical_bytes'] for row in rows) <= 3 * 1024**3
    no_active_use([BASE / row['name'] for row in rows])
    OUT.mkdir(exist_ok=False)
    plan = {'schema': 'uv-stale-extraction-recovery-plan-v1', 'status': 'READ_ONLY_NOT_REMOVED',
            'base': str(BASE), 'cutoff_utc': '2026-10-18T00:00:00Z', 'items': rows,
            'logical_bytes': sum(row['logical_bytes'] for row in rows),
            'excluded': ['archive-v0', 'builds-v0', 'sdists-v9', 'all installed environments',
                         'AWS/GitHub credentials', 'all research source, toolchains and evidence'],
            'scope': 'Reproducible old temporary package unpacking caches, not research evidence or installed packages.'}
    durable(OUT / 'plan-v1.json', plan)
    print(json.dumps({'status': plan['status'], 'directories': len(rows), 'logical_bytes': plan['logical_bytes'],
                      'plan_sha256': digest(canonical(plan))}))

def execute(review_sha):
    validate_base()
    plan_raw = (OUT / 'plan-v1.json').read_bytes()
    plan = json.loads(plan_raw)
    review_raw = (OUT / 'root-review-v2.json').read_bytes()
    review = json.loads(review_raw)
    assert digest(review_raw) == review_sha and review['plan_sha256'] == digest(plan_raw)
    assert review['helper_sha256'] == digest(Path(__file__).read_bytes())
    assert review['status'] == 'ROOT_REVIEWED_UNUSED_TEMP_PACKAGE_EXTRACTION_CLEANUP'
    paths = [BASE / row['name'] for row in plan['items']]
    no_active_use(paths)
    run = OUT / 'run-v1'
    run.mkdir(exist_ok=False)
    durable(run / 'STARTED.json', {'status': 'STARTED', 'plan_sha256': digest(plan_raw),
                                  'root_review_sha256': review_sha, 'count': len(paths)})
    for index, row in enumerate(plan['items']):
        validate_base()
        path = BASE / row['name']
        assert tree_identity(path) == row, 'CACHE_CHANGED_SINCE_PLAN'
        no_active_use([path])
        durable(run / f'{index:03d}-intent.json', {'status': 'REMOVAL_INTENT', 'item': row})
        validate_base()
        base_descriptor = os.open(BASE, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            shutil.rmtree(path.name, dir_fd=base_descriptor)
        finally:
            os.close(base_descriptor)
        durable(run / f'{index:03d}-terminal.json', {'status': 'REMOVED_STALE_TEMP_EXTRACTION', 'name': row['name']})
    descriptor = os.open(BASE, os.O_RDONLY)
    os.fsync(descriptor); os.close(descriptor)
    space = os.statvfs(ROOT)
    terminal = {'status': 'STALE_TEMP_EXTRACTIONS_REMOVED', 'directories': len(paths),
                'logical_bytes': plan['logical_bytes'], 'available_bytes_after': space.f_bavail * space.f_frsize,
                'installed_environments_modified': False, 'research_evidence_removed': False,
                'query_invoked': False, 'reserve_access': False}
    durable(run / 'terminal.json', terminal)
    print(json.dumps(terminal))

if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--execute', action='store_true')
    parser.add_argument('--root-review-sha256')
    args = parser.parse_args()
    if args.execute:
        assert args.root_review_sha256
        execute(args.root_review_sha256)
    else:
        prepare()
