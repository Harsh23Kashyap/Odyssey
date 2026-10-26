#!/usr/bin/env python3
"""Review-only transactional apply recipe for the staged controller revision.

No action occurs without --apply. --prepare-only is read-only and may be used
while a controller or attempt is still active. This script has not been run.
"""
from __future__ import annotations
import argparse
import ast
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import uuid

MANIFEST_SHA256 = '980a2733b1ec966a933ce8225f8add14d0916ddf2ac9da745bfa4bd4a0d0871c'


def sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def file_sha_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def find_root() -> Path:
    for parent in Path(__file__).resolve().parents:
        if (parent / 'Cargo.toml').is_file() and (parent / 'config/campaign.json').is_file():
            return parent
    raise RuntimeError('CAPTURE_ROOT_NOT_FOUND')


def load_manifest(root: Path) -> tuple[dict, Path]:
    path = Path(__file__).resolve().with_name('apply-manifest.json')
    if sha(path) != MANIFEST_SHA256:
        raise RuntimeError('APPLY_MANIFEST_HASH_CHANGED')
    value = json.loads(path.read_text())
    if value.get('status') != 'REVIEWED_COMBINED_APPLY_PLAN_NOT_APPLIED':
        raise RuntimeError('APPLY_MANIFEST_STATUS_INVALID')
    return value, path


def check_consent(root: Path, manifest: dict) -> None:
    consent = manifest['cap_consent']
    path = root / consent['path']
    if not path.is_file() or path.is_symlink() or sha(path) != consent['sha256']:
        raise RuntimeError('CAP_CONSENT_RECEIPT_HASH_MISMATCH')
    old = root / consent['old_q3_approval_path']
    if not old.is_file() or old.is_symlink() or sha(old) != consent['old_q3_approval_sha256']:
        raise RuntimeError('EXISTING_Q3_CONSENT_HASH_MISMATCH')
    value = json.loads(path.read_text())
    expected = consent['required_cells']
    if (value.get('status') != 'OWNER_APPROVED'
            or value.get('approval_type') != 'READINESS_CELL_CAP_AMENDMENT_ONLY'
            or value.get('campaign_id') != 'lambda-granular-v3-capture-r10'
            or value.get('block') != 'readiness'
            or value.get('approval_quote') != consent['required_quote']
            or value.get('approval_source', {}).get('call_id') != consent['required_call_id']
            or value.get('cells') != expected
            or value.get('global_attempt_ceiling') != consent['required_global_attempt_ceiling']
            or value.get('shared_readiness_ceiling') != consent['required_shared_readiness_ceiling']
            or value.get('dispatch_refunds') is not False
            or value.get('all_previous_dispatches_remain_charged') is not True
            or value.get('other_cells_unchanged') is not True):
        raise RuntimeError('CAP_CONSENT_CONTENT_MISMATCH')


def assert_no_symlink_ancestors(root: Path, path: Path) -> None:
    root = root.resolve()
    path = path.absolute()
    try:
        relative = path.relative_to(root)
    except ValueError as error:
        raise RuntimeError('APPLY_PATH_ESCAPES_ROOT') from error
    current = root
    for part in relative.parts:
        current = current / part
        if current.is_symlink():
            raise RuntimeError('APPLY_PATH_CONTAINS_SYMLINK:' + str(current))


def set_sha(values: set[str]) -> str:
    return hashlib.sha256('\n'.join(sorted(values)).encode()).hexdigest()


def function_ast(path: Path, name: str) -> str:
    tree = ast.parse(path.read_text(), filename=str(path))
    matches = [node for node in tree.body if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
               and node.name == name]
    if len(matches) != 1:
        raise RuntimeError('WORKER_REBUILD_PREDICATE_NOT_UNIQUE:' + str(path))
    return ast.dump(matches[0], include_attributes=False)


def check_worker_input_set(root: Path, manifest: dict) -> dict:
    # Re-evaluate the live source closure before preparing a future worker reuse.
    # This is a read-only traversal of code/config inputs, not a campaign export.
    sys.path.insert(0, str(root / 'python'))
    try:
        import archive
        import campaign
        frozen = json.loads((root / 'evidence/source/freeze.json').read_text())
        frozen_paths = {row['path'] for row in frozen['artifacts']}
        current_paths = {str(path.relative_to(root)) for path in archive.source_paths(root)}
        if current_paths != frozen_paths:
            raise RuntimeError('CURRENT_SOURCE_PATH_SET_DIFFERS_FROM_FREEZE')
        archive.verify_sources(root)
        staged_campaign = next(root / item['staged_path'] for item in manifest['apply_targets']
                               if item['destination'] == 'python/campaign.py')
        if function_ast(root / 'python/campaign.py', 'requires_worker_rebuild') != function_ast(
                staged_campaign, 'requires_worker_rebuild'):
            raise RuntimeError('STAGED_WORKER_REBUILD_PREDICATE_CHANGED')
        predicate = campaign.requires_worker_rebuild
        old_worker = {rel for rel in frozen_paths if predicate(root, root / rel)}
        additions = set(manifest.get('source_closure_additions', []))
        removals = set(manifest.get('source_closure_removals', []))
        expected_additions = {item['destination'] for item in manifest['apply_targets']
                              if item['prior_must_be_absent']}
        if additions != expected_additions:
            raise RuntimeError('SOURCE_CLOSURE_ADDITIONS_DO_NOT_MATCH_NEW_TARGETS')
        if not removals.issubset(frozen_paths):
            raise RuntimeError('SOURCE_CLOSURE_REMOVAL_NOT_IN_FREEZE')
        next_paths = (frozen_paths - removals) | additions
        next_worker = {rel for rel in next_paths if predicate(root, root / rel)}
        expected = manifest['worker_input_preflight']
        if (old_worker != next_worker
                or len(old_worker) != expected['expected_old_worker_input_count']
                or set_sha(old_worker) != expected['expected_old_worker_input_set_sha256']):
            raise RuntimeError('NEXT_WORKER_INPUT_SET_DIFFERS_FROM_PRIOR_FROZEN_BUILD')
        for rel in additions:
            if not (Path(rel).is_relative_to('python') or Path(rel).is_relative_to('tests')):
                raise RuntimeError('NEW_SOURCE_INPUT_OUTSIDE_WORKER_EXCLUDED_PATHS:' + rel)
            if rel in next_worker:
                raise RuntimeError('PYTHON_OR_TEST_ADDITION_CLASSIFIED_AS_WORKER_INPUT:' + rel)
        return {'old_worker_input_count': len(old_worker), 'next_worker_input_count': len(next_worker),
                'worker_input_set_sha256': set_sha(old_worker), 'source_paths_equal_freeze': True,
                'source_bytes_equal_freeze': True, 'staged_predicate_matches_active': True}
    finally:
        try:
            sys.path.remove(str(root / 'python'))
        except ValueError:
            pass


def check_plan(root: Path, manifest: dict) -> list[dict]:
    freeze = root / 'evidence/source/freeze.json'
    if not freeze.is_file() or freeze.is_symlink() or sha(freeze) != manifest['source_freeze_sha256']:
        raise RuntimeError('SOURCE_FREEZE_PREIMAGE_CHANGED')
    check_worker_input_set(root, manifest)
    checked = []
    for item in manifest['apply_targets']:
        dest_rel = Path(item['destination'])
        staged_rel = Path(item['staged_path'])
        if (dest_rel.is_absolute() or '..' in dest_rel.parts
                or staged_rel.is_absolute() or '..' in staged_rel.parts):
            raise RuntimeError('APPLY_PATH_INVALID')
        destination, staged = root / dest_rel, root / staged_rel
        assert_no_symlink_ancestors(root, destination)
        assert_no_symlink_ancestors(root, staged)
        if staged.is_symlink() or not staged.is_file() or sha(staged) != item['staged_sha256']:
            raise RuntimeError('STAGED_FILE_HASH_MISMATCH:' + item['staged_path'])
        if item['destination'] == 'python/readiness_cell_cap_amendment.json' and sha(staged) != manifest['cap_consent']['sha256']:
            raise RuntimeError('PYTHON_CAP_SOURCE_COPY_DIFFERS_FROM_CANONICAL_RECEIPT')
        exists = destination.exists() or destination.is_symlink()
        if item['prior_must_be_absent']:
            if exists:
                raise RuntimeError('NEW_TEST_DESTINATION_ALREADY_EXISTS:' + item['destination'])
            prior = None
        else:
            if destination.is_symlink() or not destination.is_file():
                raise RuntimeError('ACTIVE_SOURCE_NOT_REGULAR_FILE:' + item['destination'])
            prior = sha(destination)
            if prior != item['prior_sha256']:
                raise RuntimeError('ACTIVE_PREIMAGE_HASH_MISMATCH:' + item['destination'])
        checked.append({'entry': item, 'destination': destination, 'staged': staged,
                        'prior_sha256': prior, 'mode': stat.S_IMODE(destination.stat().st_mode) if exists else 0o644})
    return checked


def check_settled(root: Path, manifest: dict) -> list[str]:
    guard = manifest['settlement_guard']
    ledger = root / guard['ledger_path']
    attempt = guard['attempt_id']
    terminal_types = set(guard['required_terminal_types'])
    dispatches, terminals = 0, []
    with ledger.open() as source:
        for line in source:
            row = json.loads(line)
            if row.get('attempt_id') != attempt:
                continue
            if row.get('record_type') == 'DISPATCH':
                dispatches += 1
            elif row.get('record_type') in terminal_types:
                terminals.append(row['record_type'])
    if dispatches != 1 or not terminals:
        raise RuntimeError('E760_NOT_SETTLED_BY_OUTCOME_OR_RESOLUTION')
    return terminals


def acquire_controller_lock(root: Path, manifest: dict):
    path = root / manifest['controller_lock']
    path.parent.mkdir(parents=True, exist_ok=True)
    lock = path.open('a+')
    try:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        lock.close()
        raise RuntimeError('LIVE_CONTROLLER_HOLDS_CAMPAIGN_LOCK')
    return lock


def check_no_live_controller_process(root: Path) -> None:
    result = subprocess.run(['/bin/ps', '-axo', 'pid=,command='], check=True,
                            text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    marker = str((root / 'python/campaign.py').resolve())
    for line in result.stdout.splitlines():
        fields = line.strip().split(None, 1)
        if len(fields) != 2:
            continue
        try:
            pid = int(fields[0])
        except ValueError:
            continue
        if pid == os.getpid():
            continue
        command = fields[1]
        if marker in command or ('python/campaign.py' in command and str(root) in command):
            raise RuntimeError('LIVE_CONTROLLER_PROCESS_PRESENT:' + str(pid))


def fsync_directory(path: Path) -> None:
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def write_file_sync(path: Path, data: bytes, mode: int = 0o644) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode)
    try:
        with os.fdopen(fd, 'wb', closefd=False) as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
    finally:
        os.close(fd)


def atomic_replace(path: Path, data: bytes, mode: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.parent / ('.' + path.name + '.apply-' + uuid.uuid4().hex)
    try:
        write_file_sync(temporary, data, mode)
        os.replace(temporary, path)
        fsync_directory(path.parent)
    finally:
        temporary.unlink(missing_ok=True)


def create_atomic_backup(root: Path, checked: list[dict]) -> tuple[Path, dict]:
    parent = root / 'evidence/operations/controller-throughput-revision-v1/backups'
    parent.mkdir(parents=True, exist_ok=True)
    temp = Path(tempfile.mkdtemp(prefix='.combined-apply-', dir=parent))
    rows = []
    try:
        for item in checked:
            entry = item['entry']
            destination = item['destination']
            if item['prior_sha256'] is None:
                rows.append({'destination': entry['destination'], 'prior_state': 'ABSENT', 'prior_sha256': None})
                continue
            data = destination.read_bytes()
            if file_sha_bytes(data) != item['prior_sha256']:
                raise RuntimeError('ACTIVE_SOURCE_CHANGED_DURING_BACKUP:' + entry['destination'])
            backup = temp / 'files' / entry['destination']
            write_file_sync(backup, data, item['mode'])
            rows.append({'destination': entry['destination'], 'prior_state': 'FILE',
                         'prior_sha256': item['prior_sha256'], 'backup_path': str(backup.relative_to(temp)),
                         'bytes': len(data)})
        record = {'schema_version': 1, 'status': 'COMPLETE_ALL_FILE_BACKUP',
                  'created_utc_ns': time.time_ns(), 'files': rows}
        record_path = temp / 'backup-manifest.json'
        write_file_sync(record_path, (json.dumps(record, indent=2) + '\n').encode())
        for directory, _dirs, _files in os.walk(temp, topdown=False):
            fsync_directory(Path(directory))
        final = parent / ('backup-' + time.strftime('%Y%m%dT%H%M%SZ', time.gmtime()) + '-' + uuid.uuid4().hex)
        os.replace(temp, final)
        fsync_directory(parent)
        return final, record
    except BaseException:
        shutil.rmtree(temp, ignore_errors=True)
        raise


def rollback(root: Path, checked: list[dict], backup_dir: Path) -> list[str]:
    errors = []
    rows = {row['destination']: row for row in json.loads((backup_dir / 'backup-manifest.json').read_text())['files']}
    for item in reversed(checked):
        entry = item['entry']
        destination = item['destination']
        if not (destination.exists() or destination.is_symlink()):
            if item['prior_sha256'] is not None:
                errors.append(entry['destination'] + ':missing-during-rollback')
            continue
        if destination.is_symlink() or not destination.is_file():
            errors.append(entry['destination'] + ':non-regular-during-rollback')
            continue
        current = sha(destination)
        if current not in (entry['staged_sha256'], item['prior_sha256']):
            errors.append(entry['destination'] + ':unexpected-bytes-during-rollback')
            continue
        if item['prior_sha256'] is None:
            if current == entry['staged_sha256']:
                destination.unlink()
                fsync_directory(destination.parent)
            continue
        row = rows[entry['destination']]
        data = (backup_dir / row['backup_path']).read_bytes()
        if file_sha_bytes(data) != item['prior_sha256']:
            errors.append(entry['destination'] + ':backup-hash-mismatch')
            continue
        atomic_replace(destination, data, item['mode'])
    return errors


def apply_files(root: Path, checked: list[dict], manifest: dict,
                settled_types: list[str], manifest_path: Path) -> Path:
    # All inputs and preimages are rechecked after guards, immediately before backup.
    check_consent(root, manifest)
    fresh = check_plan(root, manifest)
    if [(x['entry']['destination'], x['prior_sha256']) for x in fresh] != [
            (x['entry']['destination'], x['prior_sha256']) for x in checked]:
        raise RuntimeError('APPLY_PREFLIGHT_CHANGED')
    for item in fresh:
        item['mode'] = item['mode']
    backup_dir, backup_record = create_atomic_backup(root, fresh)
    applied = []
    try:
        # Recheck every preimage before replacing the first target.
        for item in fresh:
            path = item['destination']
            if item['prior_sha256'] is None:
                if path.exists() or path.is_symlink():
                    raise RuntimeError('NEW_DESTINATION_APPEARED:' + item['entry']['destination'])
            elif path.is_symlink() or not path.is_file() or sha(path) != item['prior_sha256']:
                raise RuntimeError('ACTIVE_PREIMAGE_CHANGED_BEFORE_REPLACE:' + item['entry']['destination'])
            if sha(item['staged']) != item['entry']['staged_sha256']:
                raise RuntimeError('STAGED_INPUT_CHANGED_BEFORE_REPLACE:' + item['entry']['staged_path'])
        for item in fresh:
            applied.append(item)
            atomic_replace(item['destination'], item['staged'].read_bytes(), item['mode'])
        for item in fresh:
            if sha(item['destination']) != item['entry']['staged_sha256']:
                raise RuntimeError('POST_APPLY_HASH_MISMATCH:' + item['entry']['destination'])
    except BaseException as error:
        rollback_errors = rollback(root, applied, backup_dir)
        if rollback_errors:
            raise RuntimeError('APPLY_FAILED_ROLLBACK_INCOMPLETE:' + ';'.join(rollback_errors)) from error
        raise
    receipt = {'schema_version': 1, 'status': 'APPLIED_STAGED_CONTROLLER_ONLY_REVISION',
               'completed_utc_ns': time.time_ns(), 'apply_manifest_sha256': sha(manifest_path),
               'cap_consent_sha256': manifest['cap_consent']['sha256'],
               'e760_terminal_record_types': settled_types,
               'backup_directory': str(backup_dir.relative_to(root)),
               'backup_manifest_sha256': sha(backup_dir / 'backup-manifest.json'),
               'files': [{'destination': item['entry']['destination'],
                          'prior_sha256': item['prior_sha256'],
                          'staged_sha256': item['entry']['staged_sha256']}
                         for item in fresh]}
    output_dir = root / 'evidence/operations/controller-throughput-revision-v1'
    output_dir.mkdir(parents=True, exist_ok=True)
    output = output_dir / ('apply-receipt-' + uuid.uuid4().hex + '.json')
    try:
        write_file_sync(output, (json.dumps(receipt, indent=2) + '\n').encode())
        fsync_directory(output_dir)
    except BaseException as error:
        if output.exists() and not output.is_symlink():
            output.unlink()
            fsync_directory(output_dir)
        rollback_errors = rollback(root, fresh, backup_dir)
        if rollback_errors:
            raise RuntimeError('APPLY_RECEIPT_FAILED_ROLLBACK_INCOMPLETE:' + ';'.join(rollback_errors)) from error
        raise
    return output


def main() -> int:
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--prepare-only', action='store_true')
    mode.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    root = find_root()
    manifest, manifest_path = load_manifest(root)
    check_consent(root, manifest)
    checked = check_plan(root, manifest)
    if args.prepare_only:
        print(json.dumps({'status': 'PREPARE_ONLY_VALIDATED_NO_MUTATION',
                          'manifest_sha256': sha(manifest_path),
                          'cap_consent_sha256': manifest['cap_consent']['sha256'],
                          'targets': len(checked), 'e760_guard_checked': False}, indent=2))
        return 0
    # A campaign-wide flock blocks a newly starting controller and refuses to
    # proceed if one already owns the lock. The process scan catches direct runs.
    lock = acquire_controller_lock(root, manifest)
    try:
        check_no_live_controller_process(root)
        settled_types = check_settled(root, manifest)
        checked = check_plan(root, manifest)
        backup_dir = root / 'evidence/operations/controller-throughput-revision-v1/backups'
        backup_dir.mkdir(parents=True, exist_ok=True)
        receipt = apply_files(root, checked, manifest, settled_types, manifest_path)
        print(json.dumps({'status': 'APPLIED', 'receipt_path': str(receipt.relative_to(root)),
                          'e760_terminal_record_types': settled_types}, indent=2))
        return 0
    finally:
        fcntl.flock(lock.fileno(), fcntl.LOCK_UN)
        lock.close()


if __name__ == '__main__':
    raise SystemExit(main())
