"""Exact reviewed incremental-cache transaction; dry-run is the default."""
import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import time

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
INVENTORY_SHA = '269ca4c5ead216e31fcd3d07be8456e08d64ca35d1a78c1acc18ddb3ab0c040d'
TARGET = (ROOT.parent / 'cloudwatch-only-v1/target/debug/incremental')
NAMES = {'query-cache.bin', 'dep-graph.bin', 'work-products.bin'}
COMPILERS = {'cargo', 'cargo-lambda', 'rustc', 'zig', 'cc', 'clang', 'clang++', 'rust-lld', 'ld', 'ld64', 'lld', 'cc1', 'cc1plus'}


def need(ok, code):
    if not ok:
        raise ValueError(code)


def encoded(value): return (json.dumps(value, sort_keys=True, indent=2) + '\n').encode()
def sha(raw): return hashlib.sha256(raw).hexdigest()
def row_sha(row): return sha(encoded(row))


def no_links(path):
    path = Path(path)
    need(path.is_absolute() and '..' not in path.parts, 'ABSOLUTE_NORMAL_PATH_REQUIRED')
    current = Path(path.anchor)
    for part in path.parts[1:]:
        current /= part
        need(not current.is_symlink(), 'ANCESTOR_OR_FILE_SYMLINK')
    return path


def read_ref(ref):
    path = no_links(ref['path']); raw = path.read_bytes()
    need(len(raw) == ref['bytes'] and sha(raw) == ref['sha256'], 'REFERENCE_CHANGED')
    return raw


def reference(path):
    path = no_links(Path(path).absolute()); raw = path.read_bytes()
    return {'path': str(path), 'bytes': len(raw), 'sha256': sha(raw)}


def sync_dir(path):
    fd = os.open(no_links(Path(path).absolute()), os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try: os.fsync(fd)
    finally: os.close(fd)


def durable_mkdir(path):
    path = no_links(Path(path).absolute())
    missing = []; current = path
    while not current.exists(): missing.append(current); current = current.parent
    for item in reversed(missing):
        item.mkdir(); sync_dir(item.parent)


def atomic_new(path, value):
    path = Path(path); no_links(path)
    durable_mkdir(path.parent); no_links(path.parent)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o444)
    try:
        raw = encoded(value); view = memoryview(raw)
        while view:
            written = os.write(fd, view); need(written > 0, 'SHORT_WRITE'); view = view[written:]
        os.fsync(fd)
    finally: os.close(fd)
    sync_dir(path.parent)


def no_compilers():
    raw = subprocess.check_output(['ps', '-axo', 'pid=,comm='], text=True)
    live = [line for line in raw.splitlines() if line.split() and Path(line.split()[-1]).name in COMPILERS]
    need(not live, 'LIVE_COMPILER_OR_LINKER')


def validate_plan(plan, expected_target=TARGET, expected_count=339):
    target = no_links(Path(plan['target']))
    need(target == Path(expected_target) and target.resolve(strict=True) == target, 'EXACT_TARGET_REQUIRED')
    rows = plan['rows']; need(len(rows) == expected_count and plan['selected_files'] == expected_count, 'EXACT_SELECTION_COUNT')
    paths = set(); inodes = set()
    for row in rows:
        path = no_links(row['path'])
        need(path.is_relative_to(target) and path.name in NAMES and path.suffix == '.bin', 'CACHE_PATH_SCOPE')
        need(path not in paths and (row['device'], row['inode']) not in inodes and row['nlink'] == 1, 'DUPLICATE_OR_HARDLINK')
        paths.add(path); inodes.add((row['device'], row['inode']))
    freeze = json.loads(read_ref(plan['source_freeze_ref']))
    base = target.parents[2]  # project target/debug/incremental -> project root
    for item in freeze.get('artifacts', []):
        p = Path(item['path']); resolved = p if p.is_absolute() else base / p
        need(not resolved.is_relative_to(target), 'SOURCE_FREEZE_REFERENCES_CACHE')
    return target


def fingerprint(st):
    return {'device': st.st_dev, 'inode': st.st_ino, 'bytes': st.st_size,
            'mtime_ns': st.st_mtime_ns, 'ctime_ns': st.st_ctime_ns, 'nlink': st.st_nlink}


def check_stat(st, row):
    need(stat.S_ISREG(st.st_mode) and all(fingerprint(st)[k] == row[k] for k in fingerprint(st)), 'CACHE_FILE_IDENTITY_CHANGED')


def open_parent(path):
    """Walk ancestor directory descriptors without following a single symlink."""
    path = Path(path); no_links(path)
    fd = os.open(path.anchor, os.O_RDONLY | os.O_DIRECTORY)
    try:
        for part in path.parts[1:-1]:
            nextfd = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            os.close(fd); fd = nextfd
        return fd
    except BaseException:
        os.close(fd); raise


def verify_file(row):
    parent = open_parent(row['path']); fd = None
    try:
        fd = os.open(Path(row['path']).name, os.O_RDONLY | os.O_NOFOLLOW, dir_fd=parent)
        check_stat(os.fstat(fd), row); h = hashlib.sha256()
        while True:
            chunk = os.read(fd, 1024 * 1024)
            if not chunk: break
            h.update(chunk)
        check_stat(os.fstat(fd), row); need(h.hexdigest() == row['sha256'], 'CACHE_FILE_HASH_CHANGED')
        return parent, fd
    except BaseException:
        if fd is not None: os.close(fd)
        os.close(parent); raise


def review_authority(review_ref, inventory_ref, tool_ref):
    value = json.loads(read_ref(review_ref))
    need(value.get('status') == 'BOUNDED_GO_FOR_EXACT_COMPILER_INCREMENTAL_CACHE_RECLAMATION'
         and value.get('inventory_ref') == inventory_ref and value.get('tool_ref') == tool_ref
         and value.get('apply_authorized') is True and value.get('cloud_admission') is False,
         'EXACT_BOUNDED_REVIEW_REQUIRED')
    return value


def cache_exists(path):
    return no_links(path).exists()


def transaction(plan, inventory_ref, tool_ref, review_ref, directory, *, apply=False,
                process_check=no_compilers, after_unlink=None):
    """Only CLI validates production selection; tests use isolated exact fixture plans."""
    directory = Path(directory); no_links(directory)
    fixed = {'operation': 'REMOVE_EXACT_REBUILDABLE_INCREMENTAL_BIN_CACHE',
        'inventory_ref': inventory_ref, 'tool_ref': tool_ref, 'review_ref': review_ref,
        'rows': plan['rows'], 'target': plan['target'], 'research_evidence_deleted': False}
    intent_path = no_links(directory / 'intent.json'); existing = intent_path.exists()
    if existing:
        intent = json.loads(intent_path.read_bytes())
        need(all(intent.get(k) == v for k, v in fixed.items()), 'TRANSACTION_INTENT_BINDING_CHANGED')
    elif not apply:
        intent = None
    else:
        intent = None
    def started_ref(i, row):
        return {'ordinal': i, 'row_sha256': row_sha(row), 'inventory_sha256': inventory_ref['sha256'],
                'tool_sha256': tool_ref['sha256'], 'review_sha256': review_ref['sha256'], 'path': row['path']}
    def progress(i, row):
        started = no_links(directory / f'{i:04d}-started.json'); done = no_links(directory / f'{i:04d}-done.json')
        if started.exists(): need(json.loads(started.read_bytes()) == started_ref(i, row), 'PER_FILE_INTENT_CHANGED')
        if done.exists():
            need(started.exists(), 'DONE_WITHOUT_PER_FILE_INTENT')
            d = json.loads(done.read_bytes()); need(d['binding'] == started_ref(i, row), 'PER_FILE_PROGRESS_CHANGED')
        return started, done
    process_check(); read_ref(plan['source_freeze_ref'])
    # Full remaining-selection verification before the first unlink, including resume.
    for i, row in enumerate(plan['rows']):
        started, done = progress(i, row)
        if cache_exists(row['path']):
            need(not done.exists(), 'PREVIOUSLY_REMOVED_PATH_REAPPEARED')
            parent, fd = verify_file(row); os.close(fd); os.close(parent)
        else:
            need(existing and started.exists(), 'MISSING_WITHOUT_EXACT_PER_FILE_INTENT')
    if not apply:
        return {'status': 'DRY_RUN_EXACT_CACHE_VERIFIED', 'selected_files': len(plan['rows']), 'unlink_count': 0,
                'free_bytes': shutil.disk_usage(plan['target']).free, 'resume_intent_present': existing}
    read_ref(inventory_ref); read_ref(tool_ref)
    review_authority(review_ref, inventory_ref, tool_ref)
    if not existing:
        durable_mkdir(directory)
        intent = dict(fixed, free_bytes_before=shutil.disk_usage(plan['target']).free,
                      started_utc_ns=time.time_ns(), status='INTENT_DURABLE_BEFORE_UNLINK')
        atomic_new(intent_path, intent); existing = True
    removed = 0; absent_after_intent = 0
    try:
        for i, row in enumerate(plan['rows']):
            process_check(); read_ref(plan['source_freeze_ref'])
            read_ref(inventory_ref); read_ref(tool_ref); read_ref(review_ref)
            started, done = progress(i, row)
            if done.exists():
                need(not cache_exists(row['path']), 'PREVIOUSLY_REMOVED_PATH_REAPPEARED'); continue
            if not cache_exists(row['path']):
                need(started.exists(), 'MISSING_WITHOUT_EXACT_PER_FILE_INTENT'); absent_after_intent += 1
                atomic_new(done, {'binding': started_ref(i, row), 'status': 'ABSENT_AFTER_DURABLE_INTENT_REMOVAL_NOT_INDEPENDENTLY_OBSERVED'})
                continue
            parent, fd = verify_file(row)
            try:
                if not started.exists(): atomic_new(started, started_ref(i, row))
                process_check(); check_stat(os.fstat(fd), row)
                check_stat(os.stat(Path(row['path']).name, dir_fd=parent, follow_symlinks=False), row)
                os.unlink(Path(row['path']).name, dir_fd=parent); os.fsync(parent); removed += 1
                if after_unlink: after_unlink(i)
            finally: os.close(fd); os.close(parent)
            atomic_new(done, {'binding': started_ref(i, row), 'status': 'UNLINK_OBSERVED_AND_PARENT_FSYNCED'})
        for row in plan['rows']: need(not cache_exists(row['path']), 'SELECTED_PATH_STILL_PRESENT')
        result = {'status': 'EXACT_COMPILER_CACHE_TRANSACTION_COMPLETE', 'selected_files': len(plan['rows']),
            'removed_this_run': removed, 'absent_after_intent_this_run': absent_after_intent,
            'free_bytes_before': intent['free_bytes_before'], 'free_bytes_after': shutil.disk_usage(plan['target']).free,
            'required_build_guard_bytes': plan['required_future_build_guard_bytes'],
            'build_guard_pass': shutil.disk_usage(plan['target']).free >= plan['required_future_build_guard_bytes'],
            'all_research_evidence_and_binaries_retained': True}
        terminal = no_links(directory / 'terminal.json')
        if terminal.exists():
            previous = json.loads(terminal.read_bytes()); need(previous['status'] == result['status'], 'TERMINAL_CONFLICT')
            free_now = shutil.disk_usage(plan['target']).free
            return dict(previous, already_complete=True, observed_free_bytes_now=free_now,
                        build_guard_pass_now=free_now >= plan['required_future_build_guard_bytes'])
        atomic_new(terminal, result); return result
    except BaseException as exc:
        atomic_new(directory / ('failed-' + str(time.time_ns()) + '.json'),
            {'status': 'FAILED_OR_INTERRUPTED', 'error_type': type(exc).__name__, 'error': str(exc),
             'removed_this_run': removed, 'remaining_paths_preserved': True, 'resume_same_intent_only': True})
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__); parser.add_argument('--apply', action='store_true')
    parser.add_argument('--review', type=Path); parser.add_argument('--review-sha256')
    args = parser.parse_args(); inventory = HERE / 'inventory.json'; raw = inventory.read_bytes()
    need(sha(raw) == INVENTORY_SHA, 'IMMUTABLE_INVENTORY_CHANGED'); plan = json.loads(raw)
    validate_plan(plan); no_compilers()
    inventory_ref = reference(inventory); tool_ref = reference(Path(__file__).absolute())
    review_ref = reference(args.review) if args.review else None
    if args.apply:
        need(review_ref is not None and review_ref['sha256'] == args.review_sha256, 'REVIEW_HASH_REQUIRED')
        review_authority(review_ref, inventory_ref, tool_ref)
    directory = HERE / 'transactions' / INVENTORY_SHA
    # A dry-run against an existing transaction must use its original review identity.
    if not args.apply and (directory / 'intent.json').exists():
        review_ref = json.loads((directory / 'intent.json').read_bytes())['review_ref']
    if args.apply:
        durable_mkdir(directory); no_links(directory)
        lock = no_links(directory / 'transaction.lock')
        lock_fd = os.open(lock, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
        with os.fdopen(lock_fd, 'a+b') as handle:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            result = transaction(plan, inventory_ref, tool_ref, review_ref, directory, apply=True)
    else:
        result = transaction(plan, inventory_ref, tool_ref, review_ref, directory)
    print(json.dumps(result, sort_keys=True))


if __name__ == '__main__': main()
