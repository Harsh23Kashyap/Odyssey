"""Remove only untracked, reproducible compiler caches in this phase's target."""
from pathlib import Path
import datetime
import hashlib
import json
import os
import shutil
import stat
import subprocess
import sys

OUT = Path(__file__).resolve().parent
CAP = OUT.parents[1]
MODE = sys.argv[1:]
if MODE not in (['plan'], ['apply']):
    raise SystemExit('Use plan or apply')


def sha(path):
    hasher = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            hasher.update(chunk)
    return hasher.hexdigest()


def no_compiler():
    process = subprocess.run(['ps', '-A', '-o', 'pid=,comm='], check=True,
                             capture_output=True, text=True)
    active = []
    for line in process.stdout.splitlines():
        fields = line.strip().split(None, 1)
        if len(fields) == 2 and Path(fields[1]).name in (
                'cargo', 'cargo-lambda', 'rustc', 'rust-analyzer', 'clippy-driver'):
            active.append({'pid': int(fields[0]), 'executable': Path(fields[1]).name})
    if active:
        raise RuntimeError('COMPILER_ACTIVE:' + json.dumps(active))


def guarded_source():
    freeze_path = CAP / 'evidence/source/freeze.json'
    build_path = CAP / 'evidence/build/manifest.json'
    if sha(freeze_path) != 'b53adbfc06d7b44fa97d4477780b3cd346eaddecca44ec6c8fd9ed843ab6bbd5':
        raise RuntimeError('FROZEN_SOURCE_CHANGED')
    if sha(build_path) != 'ac9375302948882f61b84f4f32bfc9639458b0b9bf626f2a8a56d4f605e0228c':
        raise RuntimeError('BUILD_MANIFEST_CHANGED')
    frozen = json.loads(freeze_path.read_bytes())
    if any(row['path'].startswith('target/') for row in frozen['artifacts']):
        raise RuntimeError('TARGET_IS_A_DECLARED_FROZEN_INPUT')
    build = json.loads(build_path.read_bytes())
    for field in ('worker_package_path', 'telemetry_layer_path', 'lambda_dir'):
        if build[field].startswith('target/'):
            raise RuntimeError('QUALIFIED_OUTPUT_USES_TARGET_CACHE')
    if sha(CAP / build['worker_package_path']) != build['package_sha256']:
        raise RuntimeError('QUALIFIED_WORKER_CHANGED')
    if sha(CAP / build['telemetry_layer_path']) != build['telemetry_layer_sha256']:
        raise RuntimeError('QUALIFIED_LAYER_CHANGED')
    ledger = CAP / 'evidence/raw/overhead.jsonl'
    if sha(ledger) != '20488490791287a5e3e4b542d4797800f3cb18c0e2c5fe7239fb5a519ae11efd':
        raise RuntimeError('CLOSED_LEDGER_CHANGED')


def cache_paths():
    incremental = CAP / 'target/debug/incremental'
    deps = CAP / 'target/debug/deps'
    for base in (incremental, deps):
        if base.is_symlink() or base.resolve(strict=True) != base or not base.is_dir():
            raise RuntimeError('CACHE_ROOT_SCOPE')
    tracked = subprocess.run(['git', '-C', str(CAP), 'ls-files', '-z', '--',
                              'target/debug/incremental', 'target/debug/deps'],
                             check=True, capture_output=True)
    if tracked.stdout:
        raise RuntimeError('TRACKED_TARGET_FILES_REQUIRE_SEPARATE_REVIEW')
    paths = []
    for path in incremental.rglob('*'):
        if path.is_symlink():
            raise RuntimeError('INCREMENTAL_CACHE_SYMLINK')
        if path.is_file():
            paths.append(path)
    for path in deps.iterdir():
        if path.suffix not in ('.rlib', '.rmeta'):
            continue
        if path.is_symlink() or not path.is_file():
            raise RuntimeError('DEPENDENCY_CACHE_TYPE')
        paths.append(path)
    return sorted(paths)


def identity(path):
    info = path.stat()
    if not stat.S_ISREG(info.st_mode):
        raise RuntimeError('CACHE_FILE_TYPE')
    return {'path': path.relative_to(CAP).as_posix(), 'bytes': info.st_size,
            'sha256': sha(path), 'inode': info.st_ino, 'mtime_ns': info.st_mtime_ns}


now = lambda: datetime.datetime.now(datetime.timezone.utc).isoformat()
if MODE == ['plan']:
    with (OUT / 'compiler-cache-plan-STARTED.json').open('x') as stream:
        json.dump({'schema_version': 1, 'status': 'STARTED', 'started_utc': now(),
                   'purpose': 'Identify phase-owned untracked compiler cache, without deletion'}, stream, indent=2)
        stream.write('\n')
    no_compiler()
    guarded_source()
    rows = [identity(path) for path in cache_paths()]
    plan = {'schema_version': 1, 'campaign_id': 'lambda-granular-v3-capture-r10',
            'status': 'OWNED_REPRODUCIBLE_COMPILER_CACHE_IDENTIFIED_NOT_REMOVED',
            'completed_utc': now(), 'files': rows, 'file_count': len(rows),
            'logical_bytes': sum(row['bytes'] for row in rows),
            'scope': 'target/debug/incremental files and target/debug/deps *.rlib/*.rmeta only',
            'classification': 'Untracked generated Rust compiler cache, not source, captures, references, or qualified worker/extension artifacts',
            'free_bytes': shutil.disk_usage(CAP).free}
    with (OUT / 'compiler-cache-plan.json').open('x') as stream:
        json.dump(plan, stream, indent=2)
        stream.write('\n')
    print(json.dumps({key: plan[key] for key in ('status', 'file_count', 'logical_bytes', 'free_bytes')}))
else:
    with (OUT / 'compiler-cache-cleanup-STARTED.json').open('x') as stream:
        json.dump({'schema_version': 1, 'status': 'STARTED', 'started_utc': now(),
                   'purpose': 'Clear only previously identified generated compiler cache for capture headroom'}, stream, indent=2)
        stream.write('\n')
    no_compiler()
    guarded_source()
    plan = json.loads((OUT / 'compiler-cache-plan.json').read_bytes())
    actual = [identity(path) for path in cache_paths()]
    if actual != plan['files']:
        raise RuntimeError('CACHE_CHANGED_SINCE_REVIEW')
    no_compiler()
    free_before = shutil.disk_usage(CAP).free
    for row in actual:
        (CAP / row['path']).unlink()
    # Retain directory structure and every other target file. Cargo can rebuild
    # the removed compiler intermediates from the preserved source/toolchain.
    guarded_source()
    result = {'schema_version': 1, 'campaign_id': 'lambda-granular-v3-capture-r10',
              'status': 'OWNED_COMPILER_CACHE_CLEARED', 'finished_utc': now(),
              'removed_files': len(actual), 'removed_logical_bytes': plan['logical_bytes'],
              'free_bytes_before': free_before, 'free_bytes_after': shutil.disk_usage(CAP).free,
              'plan_sha256': sha(OUT / 'compiler-cache-plan.json'),
              'frozen_source_and_qualified_packages_and_closed_ledger_unchanged': True,
              'query_invoked': False}
    with (OUT / 'compiler-cache-cleanup-result.json').open('x') as stream:
        json.dump(result, stream, indent=2)
        stream.write('\n')
    print(json.dumps(result))
