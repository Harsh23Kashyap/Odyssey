"""Pack loose Git objects while preserving all object IDs, refs and reflogs."""
import gzip
import hashlib
import json
import os
import shutil
import subprocess
import time
from pathlib import Path

root = Path(__file__).resolve().parents[1]
repo = root.parents[5]
out = root / 'Q/git-object-packing-v1'
out.mkdir(exist_ok=False)
def durable(name, value):
    with (out / name).open('x') as stream:
        json.dump(value, stream, indent=2); stream.write('\n'); stream.flush(); os.fsync(stream.fileno())
    fd = os.open(out, os.O_RDONLY); os.fsync(fd); os.close(fd)
def git(*args):
    return subprocess.run(['git', *args], cwd=repo, check=True, capture_output=True).stdout
def object_ids():
    rows = git('cat-file', '--batch-all-objects', '--batch-check=%(objectname)').splitlines()
    assert rows and all(len(row) in (40, 64) and all(c in b'0123456789abcdef' for c in row) for row in rows)
    return set(rows)
def fingerprint(raw): return {'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()}
assert git('branch', '--show-current').decode().strip() == 'codex/lambda-granular-v3-r10'
assert not git('diff', '--cached', '--name-only').strip()
common = Path(git('rev-parse', '--git-common-dir').decode().strip())
common = (repo / common).resolve() if not common.is_absolute() else common.resolve()
assert common == (repo / '.git').resolve()
count_before = git('count-objects', '-v').decode()
counts = dict(line.split(': ', 1) for line in count_before.splitlines())
loose_bytes = int(counts['size']) * 1024
assert shutil.disk_usage(repo).free >= 2 * loose_bytes + 10 * 1024**3
refs_before = git('show-ref', '--head')
reflogs_before = git('reflog', 'show', '--all', '--format=%H %gD')
ids_before = object_ids()
canonical_before = b'\n'.join(sorted(ids_before)) + b'\n'
with (out / 'all-object-ids-before.txt.gz').open('xb') as stream:
    stream.write(gzip.compress(canonical_before, compresslevel=1, mtime=0)); stream.flush(); os.fsync(stream.fileno())
packs_before = {p.name for p in (common / 'objects/pack').glob('*.idx')}
command = ['git', '-c', 'pack.threads=2', '-c', 'pack.windowMemory=256m',
           '-c', 'pack.deltaCacheSize=128m', 'repack', '-d', '-l']
before_free = shutil.disk_usage(repo).free
start = time.monotonic_ns()
durable('started.json', {'schema_version': 1, 'status': 'STARTED', 'utc_ns': time.time_ns(),
    'cwd': str(repo), 'argv': command, 'count_objects_before': count_before,
    'objects_before': len(ids_before), 'object_ids_before': fingerprint(canonical_before),
    'refs_before': fingerprint(refs_before), 'reflogs_before': fingerprint(reflogs_before),
    'free_bytes_before': before_free,
    'scope': 'Pack loose objects only. Delete only redundant stored representations via Git; no prune, expiration, reset, source edit, evidence removal, cloud call or reserve access.'})
try:
    with (out / 'repack.stdout.log').open('xb') as stdout, (out / 'repack.stderr.log').open('xb') as stderr:
        subprocess.run(command, cwd=repo, check=True, stdout=stdout, stderr=stderr)
    durable('repack-completed.json', {'status': 'REPACK_COMMAND_SUCCEEDED', 'utc_ns': time.time_ns()})
    new_packs = sorted(p for p in (common / 'objects/pack').glob('*.idx') if p.name not in packs_before)
    for index in new_packs:
        subprocess.run(['git', 'verify-pack', str(index)], cwd=repo, check=True, capture_output=True)
    ids_after = object_ids()
    missing = ids_before - ids_after
    assert not missing, 'PREEXISTING_OBJECT_ID_MISSING'
    refs_after = git('show-ref', '--head')
    reflogs_after = git('reflog', 'show', '--all', '--format=%H %gD')
    assert refs_after == refs_before, 'REFS_CHANGED_DURING_PACKING_NO_REFS_WRITTEN_BY_THIS_SCRIPT'
    assert reflogs_after == reflogs_before, 'REFLOGS_CHANGED_DURING_PACKING_NO_REFLOGS_WRITTEN_BY_THIS_SCRIPT'
    result = {'schema_version': 1, 'status': 'ALL_EXISTING_OBJECTS_REFS_AND_REFLOGS_PRESERVED',
        'utc_ns': time.time_ns(), 'elapsed_ns': time.monotonic_ns() - start,
        'objects_before': len(ids_before), 'objects_after': len(ids_after), 'missing_objects': 0,
        'new_object_ids': len(ids_after - ids_before), 'new_packs_verified': [p.name for p in new_packs],
        'refs_unchanged': True, 'reflogs_unchanged': True,
        'count_objects_after': git('count-objects', '-v').decode(),
        'free_bytes_before': before_free, 'free_bytes_after': shutil.disk_usage(repo).free,
        'research_payloads_removed': False, 'source_files_changed': False,
        'invocation_deployment_reserve_calls': 0}
    durable('terminal.json', result); print(json.dumps(result))
except BaseException as error:
    durable('terminal.json', {'schema_version': 1, 'status': 'FAILED_NEEDS_REVIEW_NO_AUTOMATIC_REPEAT',
        'error_type': type(error).__name__, 'error': str(error), 'elapsed_ns': time.monotonic_ns() - start})
    raise
