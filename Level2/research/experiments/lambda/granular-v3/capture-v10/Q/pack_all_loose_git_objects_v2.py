"""Pack every remaining loose object, retaining unreachable history as well."""
import gzip
import hashlib
import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path

root = Path(__file__).resolve().parents[1]
repo = root.parents[5]
out = root / 'Q/git-all-loose-object-packing-v2'
out.mkdir(exist_ok=False)
def save(name, data):
    with (out / name).open('x') as stream:
        json.dump(data, stream, indent=2); stream.write('\n'); stream.flush(); os.fsync(stream.fileno())
    fd = os.open(out, os.O_RDONLY); os.fsync(fd); os.close(fd)
def git(*args, data=None):
    return subprocess.run(['git', *args], cwd=repo, input=data, check=True, capture_output=True).stdout
def objects(): return set(git('cat-file', '--batch-all-objects', '--batch-check=%(objectname)').splitlines())
def identity(raw): return {'sha256': hashlib.sha256(raw).hexdigest(), 'bytes': len(raw)}
assert git('branch', '--show-current').decode().strip() == 'codex/lambda-granular-v3-r10'
assert not git('diff', '--cached', '--name-only').strip()
common = Path(git('rev-parse', '--git-common-dir').decode().strip())
common = (repo / common).resolve() if not common.is_absolute() else common.resolve()
assert common == (repo / '.git').resolve()
fmt = git('rev-parse', '--show-object-format').decode().strip()
assert fmt in ('sha1', 'sha256')
length = 40 if fmt == 'sha1' else 64
loose, loose_bytes = [], 0
for directory in (common / 'objects').iterdir():
    if not re.fullmatch('[0-9a-f]{2}', directory.name) or not directory.is_dir() or directory.is_symlink(): continue
    for path in directory.iterdir():
        if re.fullmatch('[0-9a-f]{' + str(length - 2) + '}', path.name):
            assert path.is_file() and not path.is_symlink()
            loose.append((directory.name + path.name).encode()); loose_bytes += path.stat().st_size
assert loose and shutil.disk_usage(repo).free >= 2 * loose_bytes + 8 * 1024**3
ids_before = objects()
assert set(loose) <= ids_before
canonical = b'\n'.join(sorted(ids_before)) + b'\n'
prior = root / 'Q/git-object-packing-v1/all-object-ids-before.txt.gz'
if prior.is_file() and gzip.decompress(prior.read_bytes()) == canonical:
    baseline = {'path': str(prior.relative_to(root)), **identity(prior.read_bytes())}
else:
    target = out / 'all-object-ids-before.txt.gz'
    target.write_bytes(gzip.compress(canonical, compresslevel=1, mtime=0))
    baseline = {'path': str(target.relative_to(root)), **identity(target.read_bytes())}
payload = b'\n'.join(sorted(set(loose))) + b'\n'
(out / 'loose-object-ids.txt.gz').write_bytes(gzip.compress(payload, compresslevel=1, mtime=0))
refs = git('show-ref', '--head')
reflogs = git('reflog', 'show', '--all', '--format=%H %gD')
command = ['git', '-c', 'pack.threads=2', '-c', 'pack.windowMemory=256m',
           '-c', 'pack.deltaCacheSize=128m', 'pack-objects', '--non-empty', '--local',
           str(common / 'objects/pack/pack')]
before_free = shutil.disk_usage(repo).free
start = time.monotonic_ns()
save('started.json', {'schema_version': 1, 'status': 'STARTED', 'utc_ns': time.time_ns(),
    'argv': command, 'cwd': str(repo), 'stdin_object_ids': identity(payload),
    'loose_objects': len(set(loose)), 'loose_representation_bytes': loose_bytes,
    'all_existing_objects': len(ids_before), 'all_object_ids': identity(canonical), 'baseline': baseline,
    'refs': identity(refs), 'reflogs': identity(reflogs), 'free_bytes_before': before_free,
    'scope': 'Include unreachable loose objects explicitly. Verify the resulting pack before Git removes only loose representations already stored in a pack. No unique-object pruning, reflog expiry, reset, source edit, payload removal or cloud operation.'})
try:
    packed = git(*command[1:], data=payload).decode().strip()
    assert re.fullmatch('[0-9a-f]{' + str(length) + '}', packed)
    index = common / 'objects/pack' / ('pack-' + packed + '.idx')
    assert index.is_file()
    git('verify-pack', str(index))
    save('new-pack-verified.json', {'status': 'ALL_SELECTED_LOOSE_OBJECTS_PACKED_AND_PACK_VERIFIED',
         'pack': packed, 'selected_objects': len(set(loose)), 'utc_ns': time.time_ns()})
    assert set(loose) <= objects(), 'SELECTED_OBJECT_MISSING_BEFORE_REDUNDANT_COPY_REMOVAL'
    git('prune-packed')
    ids_after = objects()
    assert ids_before <= ids_after, 'PREEXISTING_OBJECT_MISSING'
    assert git('show-ref', '--head') == refs, 'REFS_CHANGED_DURING_OPERATION'
    assert git('reflog', 'show', '--all', '--format=%H %gD') == reflogs, 'REFLOGS_CHANGED_DURING_OPERATION'
    result = {'schema_version': 1, 'status': 'ALL_OBJECTS_INCLUDING_UNREACHABLE_RETAINED',
        'elapsed_ns': time.monotonic_ns() - start, 'objects_before': len(ids_before),
        'objects_after': len(ids_after), 'missing_objects': 0, 'refs_unchanged': True,
        'reflogs_unchanged': True, 'new_pack_verified': packed,
        'free_bytes_before': before_free, 'free_bytes_after': shutil.disk_usage(repo).free,
        'count_objects_after': git('count-objects', '-v').decode(),
        'unique_objects_pruned': False, 'research_payloads_removed': False,
        'source_files_changed': False, 'invocation_deployment_reserve_calls': 0}
    save('terminal.json', result); print(json.dumps(result))
except BaseException as error:
    save('terminal.json', {'status': 'FAILED_NO_AUTOMATIC_REPEAT', 'error_type': type(error).__name__,
        'error': str(error), 'elapsed_ns': time.monotonic_ns() - start})
    raise
