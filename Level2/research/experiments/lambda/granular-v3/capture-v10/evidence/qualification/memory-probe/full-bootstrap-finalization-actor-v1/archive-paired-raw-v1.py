#!/usr/bin/env python3
"""Prepare immutable preservation of the paired finalization-actor Q3/Q9 raw outputs.

The script is intentionally fixed to these two raw tarballs and the small
identity/preparation/guard evidence closure. It excludes fixture data, image
payloads, seed ISO files, and consumed overlays; those remain pending a separately
reviewed full-closure archive. Importing or inspecting this file performs no I/O
beyond Python module loading. Running main performs the declared S3 writes.
"""
from __future__ import annotations

import base64
import gzip
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path, PurePosixPath
import tarfile
import tempfile
from datetime import datetime, timezone

ROOT = Path('/Users/harshkashyap/Projects/Research/University of Edinburgh/Level2/research/experiments/lambda/granular-v3/capture-v10')
HERE = Path(__file__).resolve().parent
STAGE = Path('/tmp/edinburgh-qual/finalization-actor-v1')
OUT = HERE / 'archive-paired-raw-v1'
FREEZE = '8221c6598ee0d0780fba7f21be557ce32300d5e3f35468c9f28cc2db2d337c79'
BUILD = 'd71d45716a81170a759c8b4c68784f2ff52fe62bae3117b3ab1d1131a374040d'
BUCKET = 'harsh-lambda-full-v1-356764711652'
REGION = 'us-west-1'
OWNER = '356764711652'
PROFILE = 'edinburgh-shyam'
PREFIX = f'campaigns/lambda-granular-v3-capture-r10/qualification-host/full-bootstrap-finalization-actor-v1/{FREEZE}/{BUILD}/archive-paired-raw-v1'
MAX_FILES = 2048
MAX_MEMBER_BYTES = 256 * 1024 * 1024
BLOCK = 1024 * 1024
PUT_GET_SOURCE = ROOT / 'evidence/qualification/memory-probe/full-bootstrap-sf1-q9-v2b/archive-v1/archive-q9-v2b-success.py'
PUT_GET_SHA256 = '8efa3d88f4e608eeb7e8b147ffc9e7ffda11778e5eece713baf6b0f7ff4ba578'

RUNS = {
    'q3': {
        'raw': HERE / 'q3-run001-output/full-bootstrap-f9d7cddc-d410-425b-9dba-295982bb0ac2.tar.gz',
        'receipt': HERE / 'q3-run001-output/full-bootstrap-f9d7cddc-d410-425b-9dba-295982bb0ac2.receipt.json',
        'sha256': '5949e7c20a737bda614eb5243382169798113f420d3f9b0971e9246205c4f5a5',
        'status': 'RESULTS_ARCHIVED',
        'guest_exit_code': 0,
    },
    'q9': {
        'raw': HERE / 'q9-run001-output/full-bootstrap-c6077081-3d09-4b5b-a007-6c3b847460c2.tar.gz',
        'receipt': HERE / 'q9-run001-output/full-bootstrap-c6077081-3d09-4b5b-a007-6c3b847460c2.receipt.json',
        'sha256': '98771b051d680b58a6305f91df9d35b0e8062e6a2c3f9e468de5b477f0b4e32d',
        'status': 'RESULTS_ARCHIVED_WITH_FAILURE',
        'guest_exit_code': 1,
    },
}


def ident(path: Path) -> tuple[str, int]:
    digest, size = hashlib.sha256(), 0
    with path.open('rb') as stream:
        while block := stream.read(BLOCK):
            digest.update(block)
            size += len(block)
    return digest.hexdigest(), size


def regular(path: Path) -> Path:
    if path.is_symlink() or not path.is_file():
        raise ValueError(f'EXPECTED_REGULAR_FILE:{path}')
    if path.stat().st_size > MAX_MEMBER_BYTES:
        raise ValueError(f'SINGLE_MEMBER_SIZE_LIMIT:{path}')
    resolved = path.resolve(strict=True)
    if not (resolved.is_relative_to(ROOT.resolve()) or resolved.is_relative_to(STAGE.resolve())):
        raise ValueError(f'SOURCE_OUTSIDE_ALLOWED_ROOTS:{path}')
    return path


def json_file(path: Path) -> dict:
    regular(path)
    if path.stat().st_size > 32 * 1024 * 1024:
        raise ValueError(f'CONTROL_FILE_TOO_LARGE:{path}')
    value = json.loads(path.read_text(encoding='utf-8'))
    if not isinstance(value, dict):
        raise ValueError(f'EXPECTED_JSON_OBJECT:{path}')
    return value


def add(rows: dict[str, dict], name: str, source: Path) -> None:
    pure = PurePosixPath(name)
    if pure.is_absolute() or '..' in pure.parts or '\\' in name or name in rows:
        raise ValueError(f'UNSAFE_OR_DUPLICATE_MEMBER:{name}')
    source = regular(source)
    digest, size = ident(source)
    if len(rows) >= MAX_FILES:
        raise ValueError('MEMBER_COUNT_LIMIT')
    rows[name] = {'path': name, 'source': source, 'sha256': digest, 'bytes': size}


def add_action(rows: dict[str, dict], action_id: str) -> None:
    directory = ROOT / 'evidence/actions' / action_id
    if directory.is_symlink() or not directory.is_dir():
        raise ValueError(f'ACTION_DIRECTORY_MISSING:{action_id}')
    terminal = json_file(directory / 'terminal.json')
    if terminal.get('status') != 'SUCCEEDED':
        raise ValueError(f'ACTION_NOT_SUCCEEDED:{action_id}')
    for path in sorted(directory.rglob('*')):
        if path.is_symlink():
            raise ValueError(f'ACTION_SYMLINK:{path}')
        if path.is_file():
            add(rows, f'actions/{action_id}/{path.relative_to(directory).as_posix()}', path)


def build_selection() -> tuple[dict[str, dict], dict]:
    freeze_path = ROOT / 'evidence/source/freeze.json'
    build_path = ROOT / 'evidence/build/manifest.json'
    if ident(regular(freeze_path))[0] != FREEZE:
        raise ValueError('CURRENT_SOURCE_FREEZE_SHA_MISMATCH')
    if ident(regular(build_path))[0] != BUILD:
        raise ValueError('CURRENT_BUILD_MANIFEST_SHA_MISMATCH')
    build = json_file(build_path)
    if build.get('source_freeze_sha256') != FREEZE:
        raise ValueError('BUILD_MANIFEST_SOURCE_FREEZE_MISMATCH')

    rows: dict[str, dict] = {}
    raw_identities = {}
    for query, spec in RUNS.items():
        raw = regular(spec['raw'])
        receipt_path = regular(spec['receipt'])
        receipt = json_file(receipt_path)
        digest, size = ident(raw)
        if digest != spec['sha256'] or receipt.get('archive_sha256') != digest:
            raise ValueError(f'{query.upper()}_RAW_SHA_MISMATCH')
        if receipt.get('archive') != raw.name or receipt.get('status') != spec['status']:
            raise ValueError(f'{query.upper()}_RAW_STATUS_OR_NAME_MISMATCH')
        if receipt.get('guest_exit_code') != spec['guest_exit_code'] or receipt.get('archive_bytes') != size:
            raise ValueError(f'{query.upper()}_RAW_RECEIPT_BINDING_MISMATCH')
        add(rows, f'raw/{query}/{raw.name}', raw)
        add(rows, f'raw/{query}/{receipt_path.name}', receipt_path)
        raw_identities[query] = {'path': f'raw/{query}/{raw.name}', 'sha256': digest,
                                 'bytes': size, 'receipt_status': spec['status'],
                                 'guest_exit_code': spec['guest_exit_code']}

    identity_dir = ROOT / 'evidence/qualification/memory-probe/full-bootstrap-finalization-actor-v1'
    for rel in (
        'q3-identity-lock-v1.json', 'q9-identity-lock-v1.json',
        'package-review-v1.json', 'derivation-provenance-v1.json',
        'create_identity_lock.py', 'stage_q3.py', 'stage_q9.py', 'prepare_q3.py',
        'prepare_q9.py', 'materialize_fixture.py', 'review_build.py',
    ):
        add(rows, f'fixture-identity/{rel}', identity_dir / rel)
    for rel in ('evidence/source/freeze.json', 'evidence/build/manifest.json',
                'config/dataset-manifest.json', 'config/sql/Q3.sql', 'config/sql/Q9.sql',
                'evidence/references/Q3-SF1.json', 'evidence/references/Q9-SF1.json'):
        path = ROOT / rel
        add(rows, f'canonical/{Path(rel).name}', path)
    add(rows, 'source-build/build-action-terminal.json', ROOT / 'evidence/actions/d2390ad946a440ceb9812583a66c8ce2/terminal.json')
    add(rows, 'source-build/package-review-terminal.json', ROOT / 'evidence/actions/fed871634bb34ca1a44efb126c48995c/terminal.json')

    for query in ('q3', 'q9'):
        base = STAGE / f'{query}-001'
        fixture = base / 'fixture'
        bundle = base / 'bundle'
        for rel in ('fixture-plan.json', 'preparation-manifest.json', 'identity-lock.json',
                    'materialization-receipt.json', 'runtime-contract-receipt.json',
                    'full_bootstrap_fixture.py', 'full_bootstrap_container.py',
                    'prepare_second_boot.py', 'guest_second_run.sh'):
            add(rows, f'fixture/{query}/{rel}', fixture / rel)
        add(rows, f'fixture/{query}/bundle/selected-files.sha256.json', bundle / 'selected-files.sha256.json')
        add(rows, f'fixture/{query}/bundle/build-identities/canonical-build-manifest.json',
            bundle / 'build-identities/canonical-build-manifest.json')
        fixture_identity = json_file(fixture / 'identity-lock.json')
        bundle_manifest = json_file(bundle / 'selected-files.sha256.json')
        bundle_build_path = bundle / 'build-identities/canonical-build-manifest.json'
        if (fixture_identity.get('source_freeze_manifest_sha256') != FREEZE
                or fixture_identity.get('build_manifest_sha256') != BUILD
                or fixture_identity.get('status') != 'ROOT_REVIEWED_BUILD_IDENTITIES'):
            raise ValueError(f'{query.upper()}_FIXTURE_IDENTITY_LOCK_MISMATCH')
        if (bundle_manifest.get('source_freeze_manifest_sha256') != FREEZE
                or bundle_manifest.get('canonical_build_manifest_sha256') != BUILD
                or ident(regular(bundle_build_path))[0] != BUILD):
            raise ValueError(f'{query.upper()}_BUNDLE_BUILD_BINDING_MISMATCH')
        bundle_build = json_file(bundle_build_path)
        if bundle_build.get('source_freeze_sha256') != FREEZE:
            raise ValueError(f'{query.upper()}_BUNDLE_FREEZE_BINDING_MISMATCH')
        prep_manifest = json_file(fixture / 'preparation-manifest.json')
        if prep_manifest.get('query') != query.upper() or prep_manifest.get('qualification_state') != 'PREPARED_NOT_EXECUTED':
            raise ValueError(f'{query.upper()}_FIXTURE_PREPARATION_MANIFEST_MISMATCH')
        materialization = json_file(fixture / 'materialization-receipt.json')
        if (materialization.get('status') != 'PREPARED_NOT_LAUNCHED'
                or materialization.get('qemu_started') is not False
                or materialization.get('docker_run_started') is not False
                or materialization.get('cloud_calls') is not False):
            raise ValueError(f'{query.upper()}_MATERIALIZATION_RECEIPT_MISMATCH')
        vm = base / 'vm'
        for name in ('preparation-receipt.json', 'run-fresh-no-nic.sh', 'launch-through-guard.sh',
                     'host-guard-full-bootstrap-v9.json',
                     'host-guard-full-bootstrap-v9.stdout.log', 'host-guard-full-bootstrap-v9.stderr.log',
                     'serial.log'):
            path = vm / name
            add(rows, f'host-run/{query}/{name}', path)

    # Preparation and consumed-run actions for both queries; retain their terminal
    # records and any recorded stdout/stderr/log files verbatim.
    for action_id in ('9b241d6812424a2abbfdcd373be9a9b6', '9dd3eb2d3d85448b94cfd42d53e0af09',
                      'e86bf19cbf8b4711ab9bde350df85056', 'b98cca0af44644ed81dc69c8a2221bff',
                      'f0cf058a014c45ffbc1a7170d4b283f0', 'bcb119d2861a4cc493413d2d158686b2',
                      '9c0e0e2ac8cd4e6bb48c67dbddbe01fb', '5342648070a440538a962f49c3bd7b19',
                      'd2390ad946a440ceb9812583a66c8ce2', 'fed871634bb34ca1a44efb126c48995c'):
        add_action(rows, action_id)

    total = sum(item['bytes'] for item in rows.values())
    if total > MAX_MEMBER_BYTES:
        raise ValueError('AGGREGATE_MEMBER_SIZE_LIMIT')
    index = {
        'schema_version': 1,
        'status': 'PAIRED_Q3_Q9_RAW_OUTPUTS_SELECTED',
        'source_freeze_sha256': FREEZE,
        'build_manifest_sha256': BUILD,
        'raw_outputs': raw_identities,
        'selected_file_count': len(rows),
        'selected_member_bytes': total,
        's3_destination': {'account': OWNER, 'profile': PROFILE, 'region': REGION,
                           'bucket': BUCKET, 'prefix': PREFIX},
        'exclusions_pending_full_closure': [
            'Q3/Q9 consumed fresh-overlay.qcow2 files', 'seed.iso and seed directories',
            'fixture Parquet inputs and pinned Docker image payload',
            'complete source bundle and all unrelated source files',
        ],
        'security_note': 'Raw archives are preserved byte-for-byte and contain ephemeral self-signed mock-TLS fixture material; do not print or extract private-key contents. No AWS/user credential material is intentionally selected.',
        'qualification_scope': 'Preservation only; Q3 successful raw output and Q9 failed raw output are retained distinctly. This archive does not upgrade Q9 to success and is not a full fixture closure.',
        'files': [{'path': value['path'], 'sha256': value['sha256'], 'bytes': value['bytes']}
                  for value in sorted(rows.values(), key=lambda item: item['path'])],
    }
    return rows, index


def canonical(value: dict) -> bytes:
    return (json.dumps(value, sort_keys=True, indent=2, ensure_ascii=False, allow_nan=False) + '\n').encode()


def load_put_get():
    digest, _ = ident(PUT_GET_SOURCE)
    if digest != PUT_GET_SHA256:
        raise ValueError('REVIEWED_PUT_GET_UTILITY_HASH_MISMATCH')
    spec = importlib.util.spec_from_file_location('reviewed_q9_archive_utility', PUT_GET_SOURCE)
    if spec is None or spec.loader is None:
        raise ValueError('CANNOT_LOAD_REVIEWED_PUT_GET_UTILITY')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.put_get


def build_tar(rows: dict[str, dict], index_bytes: bytes, destination: Path) -> None:
    expected = {name: (row['sha256'], row['bytes']) for name, row in rows.items()}
    expected['selection-index.json'] = (hashlib.sha256(index_bytes).hexdigest(), len(index_bytes))
    with destination.open('xb') as raw:
        with gzip.GzipFile(filename='', fileobj=raw, mode='wb', compresslevel=1, mtime=0) as gz:
            with tarfile.open(fileobj=gz, mode='w|', format=tarfile.PAX_FORMAT) as tf:
                for name in sorted(rows):
                    row = rows[name]
                    info = tarfile.TarInfo(name)
                    info.size = row['bytes']; info.mode = 0o600; info.uid = info.gid = 0
                    info.uname = info.gname = ''; info.mtime = 0
                    with row['source'].open('rb') as stream:
                        tf.addfile(info, stream)
                info = tarfile.TarInfo('selection-index.json')
                info.size = len(index_bytes); info.mode = 0o600; info.uid = info.gid = 0
                info.uname = info.gname = ''; info.mtime = 0
                tf.addfile(info, io.BytesIO(index_bytes))
        raw.flush(); os.fsync(raw.fileno())
    seen = set()
    with tarfile.open(destination, 'r:gz') as tf:
        for member in tf:
            pure = PurePosixPath(member.name)
            if not member.isreg() or member.name in seen or member.name not in expected or pure.is_absolute() or '..' in pure.parts:
                raise ValueError(f'UNSAFE_OR_DUPLICATE_TAR_MEMBER:{member.name}')
            seen.add(member.name)
            stream = tf.extractfile(member)
            if stream is None:
                raise ValueError(f'TAR_MEMBER_UNREADABLE:{member.name}')
            with stream:
                digest, size = hashlib.sha256(), 0
                while block := stream.read(BLOCK): digest.update(block); size += len(block)
            if (digest.hexdigest(), size) != expected[member.name]:
                raise ValueError(f'TAR_MEMBER_HASH_MISMATCH:{member.name}')
    if seen != set(expected):
        raise ValueError('TAR_MEMBER_SET_MISMATCH')


def execute(action_dir: Path) -> dict:
    if OUT.exists() or OUT.is_symlink():
        raise FileExistsError(f'IMMUTABLE_OUTPUT_EXISTS:{OUT}')
    rows, index = build_selection()
    OUT.mkdir(mode=0o700)
    try:
        index_bytes = canonical(index)
        index_path = OUT / 'selection-index.json'
        index_path.write_bytes(index_bytes)
        archive = OUT / 'paired-raw-evidence.tar.gz'
        build_tar(rows, index_bytes, archive)
        archive_sha, archive_bytes = ident(archive)
        index_sha = hashlib.sha256(index_bytes).hexdigest()
        receipt = {
            'schema_version': 1, 'status': 'PAIRED_RAW_ARCHIVE_FULL_GET_VERIFIED',
            'created_at_utc': datetime.now(timezone.utc).isoformat(),
            'source_freeze_sha256': FREEZE, 'build_manifest_sha256': BUILD,
            'archive': {'path': archive.name, 'sha256': archive_sha, 'bytes': archive_bytes},
            'index': {'path': index_path.name, 'sha256': index_sha, 'bytes': len(index_bytes)},
            'destination': {'account': OWNER, 'profile': PROFILE, 'region': REGION,
                            'bucket': BUCKET, 'prefix': PREFIX},
            'objects': [], 'no_archive_completion_claim': True,
        }
        put_get = load_put_get()
        with tempfile.TemporaryDirectory(prefix='paired-raw-s3-get-') as temp:
            scratch = Path(temp)
            for path, digest, size in ((archive, archive_sha, archive_bytes),
                                       (index_path, index_sha, len(index_bytes))):
                key = f'{PREFIX}/{digest}/{path.name}'
                receipt['objects'].append(put_get(path, key, digest, size, scratch))
            receipt_bytes = canonical(receipt)
            receipt_path = OUT / 'preservation-receipt.json'
            with receipt_path.open('xb') as stream:
                stream.write(receipt_bytes); stream.flush(); os.fsync(stream.fileno())
            receipt_sha = hashlib.sha256(receipt_bytes).hexdigest()
            receipt_put = put_get(receipt_path, f'{PREFIX}/{receipt_sha}/{receipt_path.name}',
                                  receipt_sha, len(receipt_bytes), scratch)
            verify = {'schema_version': 1, 'status': 'PRESERVATION_RECEIPT_FULL_GET_VERIFIED',
                      'receipt_sha256': receipt_sha, 'receipt_bytes': len(receipt_bytes),
                      'receipt_s3': receipt_put}
            verification_path = OUT / 'preservation-verification.json'
            with verification_path.open('xb') as stream:
                stream.write(canonical(verify)); stream.flush(); os.fsync(stream.fileno())
        return {
            'artifact_paths': [archive, index_path, receipt_path, verification_path],
            's3_status': 'PAIRED_RAW_OBJECTS_FULL_GET_VERIFIED',
            'archive_sha256': archive_sha, 'archive_bytes': archive_bytes,
            'selection_index_sha256': index_sha, 'receipt_sha256': receipt_sha,
            'selected_file_count': len(rows), 'selected_member_bytes': index['selected_member_bytes'],
            's3_bucket': BUCKET, 's3_prefix': PREFIX,
            'excluded_full_closure_pending': index['exclusions_pending_full_closure'],
        }
    except Exception:
        # Local evidence is retained for diagnosis; immutable destinations are never replaced.
        raise


def main() -> None:
    import sys
    sys.path.insert(0, str(ROOT / 'python'))
    from actions import run_action
    inputs = [Path(__file__).resolve(), PUT_GET_SOURCE,
              ROOT / 'evidence/source/freeze.json', ROOT / 'evidence/build/manifest.json']
    for spec in RUNS.values():
        inputs.extend((spec['raw'], spec['receipt']))
    identity_dir = ROOT / 'evidence/qualification/memory-probe/full-bootstrap-finalization-actor-v1'
    inputs.extend(identity_dir / name for name in (
        'q3-identity-lock-v1.json', 'q9-identity-lock-v1.json', 'package-review-v1.json',
        'derivation-provenance-v1.json', 'create_identity_lock.py', 'stage_q3.py',
        'stage_q9.py', 'prepare_q3.py', 'prepare_q9.py', 'materialize_fixture.py', 'review_build.py'))
    for query in ('q3', 'q9'):
        base = STAGE / f'{query}-001'
        inputs.extend(base / rel for rel in (
            'fixture/fixture-plan.json', 'fixture/preparation-manifest.json', 'fixture/identity-lock.json',
            'fixture/materialization-receipt.json', 'fixture/runtime-contract-receipt.json',
            'fixture/full_bootstrap_fixture.py', 'fixture/full_bootstrap_container.py',
            'fixture/prepare_second_boot.py', 'vm/tools/guest_second_run.sh',
            'bundle/selected-files.sha256.json', 'bundle/build-identities/canonical-build-manifest.json',
            'vm/preparation-receipt.json', 'vm/run-fresh-no-nic.sh', 'vm/launch-through-guard.sh',
            'vm/host-guard-full-bootstrap-v9.json', 'vm/host-guard-full-bootstrap-v9.stdout.log',
            'vm/host-guard-full-bootstrap-v9.stderr.log', 'vm/serial.log'))
    result = run_action(ROOT, 'preserve-paired-finalization-actor-q3-q9-raw',
                        ['python3', str(Path(__file__).resolve())], execute, inputs=inputs,
                        why='Preserve exact Q3 success and Q9 failed raw outputs with the bounded identity, preparation and consumed host-guard evidence subset. Conditional create-only S3 writes and full GET SHA/length verification; fixture inputs, image payload and overlays remain explicitly excluded pending full closure. No qualification status is upgraded.')
    print(json.dumps({'action_id': result['action_id'], 'status': result['status'],
                      'result': result.get('result', {})}, sort_keys=True))


if __name__ == '__main__':
    main()
