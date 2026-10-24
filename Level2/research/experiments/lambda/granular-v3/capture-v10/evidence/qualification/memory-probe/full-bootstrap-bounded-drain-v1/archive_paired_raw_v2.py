#!/usr/bin/env python3
"""Prepare immutable S3 preservation for the current bounded-drain Q3/Q9 runs.

The selected closure contains both raw archives and receipts, their paired audit,
the current source freeze/build recipe and binaries, and bounded fixture/host-run
evidence. Dataset inputs, image payload, seed ISO, and consumed overlays are
excluded. Running this script performs conditional S3 writes and full GET checks;
importing or preparing it does not call AWS.
"""
from __future__ import annotations

import gzip
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path, PurePosixPath
import sys
import tarfile
import tempfile
from datetime import datetime, timezone

ROOT = Path('/Users/harshkashyap/Projects/Research/University of Edinburgh/Level2/research/experiments/lambda/granular-v3/capture-v10')
HERE = Path(__file__).resolve().parent
STAGE = Path('/tmp/edinburgh-qual/bounded-drain-v1')
OUT = HERE / 'archive-paired-raw-v2'
FREEZE = 'a1e6b5b1be3556b473d8ab41e8d658ef2fc79d39b7fc33c7b9719c7b38f5fac1'
BUILD = 'b994bc8910adb65464bffa6423f941521fa26aafcc7bfd4cdccff79761b928da'
BUILD_ACTION = 'a3c01e2645a64422910a93c0a5e0fba6'
REVIEW_ACTION = '41db78fdb0cb4a6b8ac163c5953a09b1'
AUDIT_ACTION = 'f195b01281124c7685035d74eaac07ac'
BUCKET = 'harsh-lambda-full-v1-356764711652'
REGION = 'us-west-1'
OWNER = '356764711652'
PROFILE = 'edinburgh-shyam'
PREFIX = (f'campaigns/lambda-granular-v3-capture-r10/qualification-host/'
          f'full-bootstrap-bounded-drain-v1/{FREEZE}/{BUILD}/archive-paired-raw-v2')
MAX_FILES = 2048
MAX_MEMBER_BYTES = 256 * 1024 * 1024
MAX_ARCHIVE_BYTES = 256 * 1024 * 1024
BLOCK = 1024 * 1024
PUT_GET_SOURCE = ROOT / 'evidence/qualification/memory-probe/full-bootstrap-sf1-q9-v2b/archive-v1/archive-q9-v2b-success.py'
PUT_GET_SHA256 = '8efa3d88f4e608eeb7e8b147ffc9e7ffda11778e5eece713baf6b0f7ff4ba578'
AUDIT_REPORT = HERE / 'paired-run-archive-audit-v2.json'

RUNS = {
    'q3': {
        'raw': HERE / 'q3-run001-output/full-bootstrap-7204fb5d-4698-4bcc-be09-1f7e9848c494.tar.gz',
        'receipt': HERE / 'q3-run001-output/full-bootstrap-7204fb5d-4698-4bcc-be09-1f7e9848c494.receipt.json',
        'sha256': '6e9d7e806b4e0c48cc8bf9bc3305cd379d7e0c45b42b4282c9a6eca5d5a182e9',
        'receipt_sha256': '4bc19e8f6d18650fc8cf3306a3c2b4ab887e149acab8d94bf90aa414b5c74a1a',
        'status': 'RESULTS_ARCHIVED', 'guest_exit_code': 0,
    },
    'q9': {
        'raw': HERE / 'q9-run001-output/full-bootstrap-2ab31c66-cfab-415a-973f-ebc10e684b72.tar.gz',
        'receipt': HERE / 'q9-run001-output/full-bootstrap-2ab31c66-cfab-415a-973f-ebc10e684b72.receipt.json',
        'sha256': '049a41ad5326872d740464a95e8a4ff3dfd430d1327637d877c9fdac1571f035',
        'receipt_sha256': '2c78a232637c5c86063fb608b16346cbd85f59c7c6908663b7c83e4c912f3c9e',
        'status': 'RESULTS_ARCHIVED', 'guest_exit_code': 0,
    },
}


def ident(path: Path) -> tuple[str, int]:
    digest, size = hashlib.sha256(), 0
    with Path(path).open('rb') as stream:
        while block := stream.read(BLOCK):
            digest.update(block)
            size += len(block)
    return digest.hexdigest(), size


def regular(path: Path) -> Path:
    path = Path(path)
    if path.is_symlink() or not path.is_file():
        raise ValueError(f'EXPECTED_REGULAR_NON_SYMLINK_FILE:{path}')
    if path.stat().st_size > MAX_MEMBER_BYTES:
        raise ValueError(f'SINGLE_MEMBER_SIZE_LIMIT:{path}')
    resolved = path.resolve(strict=True)
    if not (resolved.is_relative_to(ROOT.resolve()) or resolved.is_relative_to(STAGE.resolve())):
        raise ValueError(f'SOURCE_OUTSIDE_ALLOWED_ROOTS:{path}')
    return path


def json_file(path: Path) -> dict:
    path = regular(path)
    if path.stat().st_size > 32 * 1024 * 1024:
        raise ValueError(f'CONTROL_FILE_SIZE_LIMIT:{path}')
    value = json.loads(path.read_text(encoding='utf-8'))
    if not isinstance(value, dict):
        raise ValueError(f'EXPECTED_JSON_OBJECT:{path}')
    return value


def add(rows: dict[str, dict], name: str, source: Path, expected_sha: str | None = None,
        expected_size: int | None = None) -> None:
    pure = PurePosixPath(name)
    if pure.is_absolute() or '..' in pure.parts or '\\' in name or name in rows:
        raise ValueError(f'UNSAFE_OR_DUPLICATE_MEMBER:{name}')
    source = regular(source)
    digest, size = ident(source)
    if expected_sha is not None and digest != expected_sha:
        raise ValueError(f'SHA256_MISMATCH:{name}')
    if expected_size is not None and size != expected_size:
        raise ValueError(f'SIZE_MISMATCH:{name}')
    if len(rows) >= MAX_FILES:
        raise ValueError('MEMBER_COUNT_LIMIT')
    rows[name] = {'path': name, 'source': source, 'sha256': digest, 'bytes': size}


def selected_source_paths(path: str) -> bool:
    return (path in {'.cargo/config.toml', 'Cargo.toml', 'Cargo.lock'}
            or path.startswith(('src/', 'crates/', 'python/'))
            or path in {'config/build-toolchain.json', 'config/campaign.json',
                        'config/dataset-manifest.json', 'config/measurement-contract.json',
                        'config/model-protocol.json', 'config/telemetry-allocation-contract-v2.json',
                        'config/telemetry-memory-pool-v1.json', 'config/worker-measurement-catalog.json'}
            or path in {'config/sql/Q3.sql', 'config/sql/Q9.sql'})


def add_source_snapshot(rows: dict[str, dict], freeze: dict) -> int:
    count = 0
    artifacts = freeze.get('artifacts')
    if not isinstance(artifacts, list):
        raise ValueError('SOURCE_FREEZE_ARTIFACT_LIST_INVALID')
    for row in artifacts:
        if not isinstance(row, dict) or not isinstance(row.get('path'), str):
            raise ValueError('SOURCE_FREEZE_ROW_INVALID')
        if not selected_source_paths(row['path']):
            continue
        rel = PurePosixPath(row['path'])
        archived = PurePosixPath(row.get('archived_path', ''))
        if rel.is_absolute() or '..' in rel.parts or archived.is_absolute() or '..' in archived.parts:
            raise ValueError('SOURCE_FREEZE_PATH_UNSAFE')
        if not isinstance(row.get('sha256'), str) or not isinstance(row.get('bytes'), int):
            raise ValueError('SOURCE_FREEZE_IDENTITY_INVALID')
        source = ROOT / Path(*archived.parts)
        add(rows, f'frozen-source/{rel.as_posix()}', source, row['sha256'], row['bytes'])
        count += 1
    if count < 40:
        raise ValueError('FROZEN_SOURCE_SELECTION_UNEXPECTEDLY_SMALL')
    return count


def add_action_terminal(rows: dict[str, dict], action_id: str, name: str, expected_status: str = 'SUCCEEDED') -> None:
    if len(action_id) != 32 or any(c not in '0123456789abcdef' for c in action_id):
        raise ValueError('ACTION_ID_INVALID')
    path = ROOT / 'evidence/actions' / action_id / 'terminal.json'
    terminal = json_file(path)
    if terminal.get('status') != expected_status:
        raise ValueError(f'ACTION_TERMINAL_STATUS_MISMATCH:{action_id}')
    add(rows, name, path)


def build_selection() -> tuple[dict[str, dict], dict]:
    freeze_path = ROOT / 'evidence/source/freeze.json'
    build_path = ROOT / 'evidence/build/manifest.json'
    freeze_sha, _ = ident(regular(freeze_path))
    build_sha, _ = ident(regular(build_path))
    if freeze_sha != FREEZE or build_sha != BUILD:
        raise ValueError('CURRENT_FREEZE_OR_BUILD_MANIFEST_IDENTITY_MISMATCH')
    freeze, build = json_file(freeze_path), json_file(build_path)
    if build.get('source_freeze_sha256') != FREEZE:
        raise ValueError('BUILD_MANIFEST_FREEZE_BINDING_MISMATCH')
    current_config_sha, _ = ident(regular(ROOT / 'config/campaign.json'))
    current_data_sha, _ = ident(regular(ROOT / 'config/dataset-manifest.json'))
    if not OUT.exists() and OUT.is_symlink():
        raise ValueError('PRESERVATION_OUTPUT_SYMLINK')
    if OUT.exists():
        raise ValueError('IMMUTABLE_OUTPUT_ALREADY_EXISTS')

    rows: dict[str, dict] = {}
    raw_identities = {}
    for query, spec in RUNS.items():
        raw, receipt_path = regular(spec['raw']), regular(spec['receipt'])
        raw_sha, raw_size = ident(raw)
        receipt_sha, _ = ident(receipt_path)
        receipt = json_file(receipt_path)
        if (raw_sha != spec['sha256'] or receipt_sha != spec['receipt_sha256']
                or receipt.get('archive_sha256') != raw_sha or receipt.get('archive_bytes') != raw_size
                or receipt.get('archive') != raw.name or receipt.get('status') != spec['status']
                or receipt.get('guest_exit_code') != spec['guest_exit_code']):
            raise ValueError(f'{query.upper()}_RAW_OR_RECEIPT_IDENTITY_MISMATCH')
        add(rows, f'raw/{query}/{raw.name}', raw, spec['sha256'], raw_size)
        add(rows, f'raw/{query}/{receipt_path.name}', receipt_path, spec['receipt_sha256'])
        raw_identities[query] = {'path': f'raw/{query}/{raw.name}', 'sha256': raw_sha,
            'bytes': raw_size, 'receipt_path': f'raw/{query}/{receipt_path.name}',
            'receipt_sha256': receipt_sha, 'receipt_status': receipt['status'],
            'guest_exit_code': receipt['guest_exit_code']}

    host_action_ids = {'q3': '1941279e6a134b2a938977d0691e8c59',
                       'q9': '07d915b47dcc41efbec050f509b0adf8'}
    for query, action_id in host_action_ids.items():
        add_action_terminal(rows, action_id, f'actions/{query}-host-run-terminal.json')
        action_dir = ROOT / 'evidence/actions' / action_id
        for filename in ('started.json', 'command-started.json', 'command-exit.json',
                         'command.stdout.log', 'command.stderr.log', 'input-snapshots.json'):
            add(rows, f'actions/{query}-host-run/{filename}', action_dir / filename)

    locks = {}
    identity_dir = HERE
    for query in ('q3', 'q9'):
        lock_path = identity_dir / f'{query}-identity-lock-v1.json'
        lock = json_file(lock_path)
        if (lock.get('source_freeze_manifest_sha256') != FREEZE or lock.get('build_manifest_sha256') != BUILD
                or lock.get('status') != 'ROOT_REVIEWED_BUILD_IDENTITIES'):
            raise ValueError(f'{query.upper()}_IDENTITY_LOCK_CURRENT_BUILD_BINDING_MISMATCH')
        if lock.get('worker_zip_sha256') != build.get('package_sha256'):
            raise ValueError(f'{query.upper()}_IDENTITY_LOCK_WORKER_SHA_MISMATCH')
        if (lock.get('canonical_config_sha256') != current_config_sha
                or lock.get('dataset_manifest_sha256') != current_data_sha):
            raise ValueError(f'{query.upper()}_IDENTITY_LOCK_CONFIG_OR_DATA_MISMATCH')
        locked_artifacts = lock.get('artifact_identities')
        artifact_fields = {
            'worker_zip': 'package_sha256', 'helper_layer_zip': 'telemetry_layer_sha256',
            'bootstrap': 'bootstrap_sha256', 'telemetry_extension': 'extension_sha256',
            'telemetry_limit_launcher': 'launcher_sha256',
        }
        if not isinstance(locked_artifacts, dict) or any(
                not isinstance(locked_artifacts.get(name), dict)
                or locked_artifacts[name].get('sha256') != build.get(field)
                for name, field in artifact_fields.items()):
            raise ValueError(f'{query.upper()}_IDENTITY_LOCK_ARTIFACT_BYTES_MISMATCH')
        reference = ROOT / f'evidence/references/{query.upper()}-SF1.json'
        reference_sha, _ = ident(regular(reference))
        if lock.get('reference_sha256_by_query', {}).get(query.upper()) != reference_sha:
            raise ValueError(f'{query.upper()}_IDENTITY_LOCK_REFERENCE_MISMATCH')
        locks[query] = lock
        add(rows, f'identity/{query}-identity-lock-v1.json', lock_path)
    for name in ('package-review-v1.json', 'derivation-provenance-v1.json',
                 'paired-run-archive-audit-v2.json', 'audit_paired_run_archives.py',
                 'audit_paired_run_archives.py.diff', 'archive_paired_raw_v2.py',
                 'archive_paired_raw_v2.py.diff'):
        add(rows, f'qualification/{name}', HERE / name)
    for name in ('ops_common.py', 'review_build.py', 'create_identity_lock.py', 'stage_q3.py', 'stage_q9.py',
                 'prepare_q3.py', 'prepare_q9.py', 'stage_q3.py.diff', 'stage_q9.py.diff',
                 'prepare_q3.py.diff', 'prepare_q9.py.diff', 'create_identity_lock.py.diff', 'review_build.py.diff'):
        add(rows, f'qualification/{name}', HERE / name)

    # Include an intentionally bounded, reproducible source snapshot, the exact
    # current binary packages/ELFs, and the build recipe identities.
    frozen_source_count = add_source_snapshot(rows, freeze)
    base = ROOT / 'evidence/build/artifacts' / FREEZE
    binaries = {
        'worker.zip': ('package_sha256', 'worker'),
        'telemetry-layer.zip': ('telemetry_layer_sha256', 'telemetry-layer'),
        'lambda/bootstrap/bootstrap': ('bootstrap_sha256', 'bootstrap'),
        'lambda/telemetry-extension/bootstrap': ('extension_sha256', 'telemetry-extension'),
        'telemetry-limit-launcher': ('launcher_sha256', 'telemetry-limit-launcher'),
    }
    for rel, (field, label) in binaries.items():
        if not isinstance(build.get(field), str):
            raise ValueError(f'BUILD_ARTIFACT_IDENTITY_MISSING:{field}')
        add(rows, f'build-artifacts/{label}', base / rel, build[field])
    for rel in ('evidence/source/freeze.json', 'evidence/build/manifest.json',
                'config/build-toolchain.json', 'config/dataset-manifest.json',
                'config/sql/Q3.sql', 'config/sql/Q9.sql', 'evidence/references/Q3-SF1.json',
                'evidence/references/Q9-SF1.json'):
        add(rows, f'build-recipe/{Path(rel).name}', ROOT / rel)
    add_action_terminal(rows, BUILD_ACTION, 'actions/build-terminal.json')
    add_action_terminal(rows, REVIEW_ACTION, 'actions/package-review-terminal.json')
    add_action_terminal(rows, AUDIT_ACTION, 'actions/paired-archive-audit-terminal.json')

    audit = json_file(AUDIT_REPORT)
    if (audit.get('status') != 'PAIRED_ARCHIVES_AUDITED'
            or audit.get('build', {}).get('source_freeze_sha256') != FREEZE
            or audit.get('build', {}).get('manifest_sha256') != BUILD):
        raise ValueError('PAIRED_ARCHIVE_AUDIT_CURRENT_BUILD_BINDING_MISMATCH')
    audit_summary = {}
    for upper, lower, expected_events, expected_chunks, host_id in (
        ('Q3', 'q3', 200504, 18, '1941279e6a134b2a938977d0691e8c59'),
        ('Q9', 'q9', 303426, 36, '07d915b47dcc41efbec050f509b0adf8'),
    ):
        run = audit['runs'].get(upper, {})
        observation = run.get('observation', {})
        trace = run.get('trace_audit', {})
        if (run.get('archive', {}).get('sha256') != RUNS[lower]['sha256']
                or observation.get('query_success') is not True
                or observation.get('correctness_success') is not True
                or observation.get('trace_complete') is not True
                or observation.get('archive_complete') is not True
                or trace.get('written_events') != expected_events
                or trace.get('chunk_count') != expected_chunks
                or trace.get('rejected_events') != 0
                or trace.get('decoded_open_spans') != 0):
            raise ValueError(f'{upper}_PAIRED_AUDIT_RESULTS_DO_NOT_MATCH_CURRENT_VERIFIED_RUN')
        base = STAGE / f'{lower}-001'
        guard = json_file(base / 'vm/host-guard-full-bootstrap-v9.json')
        if guard.get('process_exit_code') != 0 or guard.get('process_reaped') is not True:
            raise ValueError(f'{upper}_HOST_GUARD_DID_NOT_EXIT_CLEANLY')
        for rel, label in (
            ('fixture/fixture-plan.json', 'fixture-plan.json'),
            ('fixture/preparation-manifest.json', 'preparation-manifest.json'),
            ('fixture/identity-lock.json', 'identity-lock.json'),
            ('fixture/materialization-receipt.json', 'materialization-receipt.json'),
            ('fixture/runtime-contract-receipt.json', 'runtime-contract-receipt.json'),
            ('fixture/full_bootstrap_fixture.py', 'full_bootstrap_fixture.py'),
            ('fixture/full_bootstrap_container.py', 'full_bootstrap_container.py'),
            ('fixture/prepare_second_boot.py', 'prepare_second_boot.py'),
            ('fixture/guest_second_run.sh', 'guest_second_run.sh'),
            ('bundle/selected-files.sha256.json', 'bundle-selected-files.json'),
            ('bundle/build-identities/canonical-build-manifest.json', 'bundle-build-manifest.json'),
            ('vm/preparation-receipt.json', 'vm-preparation-receipt.json'),
            ('vm/run-fresh-no-nic.sh', 'run-fresh-no-nic.sh'),
            ('vm/launch-through-guard.sh', 'launch-through-guard.sh'),
            ('vm/host-guard-full-bootstrap-v9.json', 'host-guard.json'),
            ('vm/host-guard-full-bootstrap-v9.stdout.log', 'host-guard.stdout.log'),
            ('vm/host-guard-full-bootstrap-v9.stderr.log', 'host-guard.stderr.log'),
            ('vm/serial.log', 'serial.log'),
        ):
            add(rows, f'host-evidence/{lower}/{label}', base / rel)
        fixture_identity = json_file(base / 'fixture/identity-lock.json')
        bundle_manifest = json_file(base / 'bundle/selected-files.sha256.json')
        preparation = json_file(base / 'fixture/preparation-manifest.json')
        materialized = json_file(base / 'fixture/materialization-receipt.json')
        if (fixture_identity.get('source_freeze_manifest_sha256') != FREEZE
                or fixture_identity.get('build_manifest_sha256') != BUILD
                or bundle_manifest.get('canonical_build_manifest_sha256') != BUILD
                or preparation.get('query') != upper
                or preparation.get('qualification_state') != 'PREPARED_NOT_EXECUTED'
                or materialized.get('status') != 'PREPARED_NOT_LAUNCHED'):
            raise ValueError(f'{upper}_FIXTURE_OR_BUNDLE_BINDING_MISMATCH')
        audit_summary[lower] = {'host_run_id': host_id, 'attempt_id': observation.get('attempt_id'),
            'query_success': observation['query_success'], 'correctness_success': observation['correctness_success'],
            'trace_complete': observation['trace_complete'], 'archive_complete': observation['archive_complete'],
            'written_events': trace['written_events'], 'rejected_events': trace['rejected_events'],
            'chunk_count': trace['chunk_count'], 'decoded_open_spans': trace['decoded_open_spans']}

    total = sum(row['bytes'] for row in rows.values())
    if total > MAX_MEMBER_BYTES:
        raise ValueError('AGGREGATE_SELECTED_BYTES_LIMIT')
    index = {
        'schema_version': 1, 'status': 'BOUNDED_DRAIN_Q3_Q9_RAW_AND_RUNTIME_EVIDENCE_SELECTED',
        'source_freeze_sha256': FREEZE, 'build_manifest_sha256': BUILD,
        'build_action': BUILD_ACTION, 'paired_archive_audit_action': AUDIT_ACTION,
        'raw_outputs': raw_identities, 'paired_audit': audit_summary,
        'selected_frozen_source_files': frozen_source_count,
        'selected_file_count': len(rows), 'selected_member_bytes': total,
        'destination': {'account': OWNER, 'profile': PROFILE, 'region': REGION,
                        'bucket': BUCKET, 'prefix': PREFIX},
        'excluded_pending_full_closure': [
            'TPC-H Parquet input files and other dataset payloads',
            'pinned Python image archive and extracted image payload',
            'fresh-overlay.qcow2 consumed Q3/Q9 overlays', 'seed ISO and seed-user-data files',
            'Cargo/Zig build tool binaries and vendored dependency tree',
        ],
        'security_note': 'Raw tarballs include ephemeral self-signed mock-TLS fixture material. Files are preserved byte-for-byte; this script does not extract or print member contents. No user/AWS credentials are selected.',
        'qualification_scope': 'Local no-NIC guest functional and raw archive integrity evidence only; not AWS Lambda performance qualification and not campaign admission.',
        'files': [{'path': row['path'], 'sha256': row['sha256'], 'bytes': row['bytes']}
                  for row in sorted(rows.values(), key=lambda x: x['path'])],
    }
    return rows, index


def canonical(value: dict) -> bytes:
    return (json.dumps(value, sort_keys=True, indent=2, ensure_ascii=False, allow_nan=False) + '\n').encode()


def load_put_get():
    digest, _ = ident(regular(PUT_GET_SOURCE))
    if digest != PUT_GET_SHA256:
        raise ValueError('REVIEWED_CONDITIONAL_PUT_GET_UTILITY_HASH_MISMATCH')
    spec = importlib.util.spec_from_file_location('reviewed_conditional_s3_put_get', PUT_GET_SOURCE)
    if spec is None or spec.loader is None:
        raise ValueError('REVIEWED_PUT_GET_UTILITY_IMPORT_FAILED')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    if (getattr(module, 'BUCKET', None), getattr(module, 'OWNER', None), getattr(module, 'REGION', None),
            getattr(module, 'PROFILE', None)) != (BUCKET, OWNER, REGION, PROFILE):
        raise ValueError('REVIEWED_PUT_GET_DESTINATION_BINDING_MISMATCH')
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
    if destination.stat().st_size > MAX_ARCHIVE_BYTES:
        raise ValueError('COMPRESSED_ARCHIVE_SIZE_LIMIT')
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
            digest, size = hashlib.sha256(), 0
            with stream:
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
    index_bytes = canonical(index)
    index_path = OUT / 'selection-index.json'
    with index_path.open('xb') as stream:
        stream.write(index_bytes); stream.flush(); os.fsync(stream.fileno())
    archive = OUT / 'bounded-drain-paired-evidence.tar.gz'
    build_tar(rows, index_bytes, archive)
    archive_sha, archive_bytes = ident(archive)
    index_sha = hashlib.sha256(index_bytes).hexdigest()
    receipt = {
        'schema_version': 1, 'status': 'BOUNDED_DRAIN_PRESERVATION_FULL_GET_VERIFIED',
        'created_at_utc': datetime.now(timezone.utc).isoformat(), 'source_freeze_sha256': FREEZE,
        'build_manifest_sha256': BUILD, 'build_action': BUILD_ACTION,
        'archive': {'path': archive.name, 'sha256': archive_sha, 'bytes': archive_bytes},
        'index': {'path': index_path.name, 'sha256': index_sha, 'bytes': len(index_bytes)},
        'destination': {'account': OWNER, 'profile': PROFILE, 'region': REGION,
                        'bucket': BUCKET, 'prefix': PREFIX},
        'objects': [], 'no_qualification_upgrade': True, 'no_archive_completion_claim': True,
    }
    put_get = load_put_get()
    with tempfile.TemporaryDirectory(prefix='bounded-drain-s3-full-get-') as temp:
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
        receipt_upload = put_get(receipt_path, f'{PREFIX}/{receipt_sha}/{receipt_path.name}',
                                 receipt_sha, len(receipt_bytes), scratch)
        verification = {'schema_version': 1, 'status': 'PRESERVATION_RECEIPT_FULL_GET_VERIFIED',
            'receipt_sha256': receipt_sha, 'receipt_bytes': len(receipt_bytes), 'receipt_s3': receipt_upload}
        verification_path = OUT / 'preservation-verification.json'
        with verification_path.open('xb') as stream:
            stream.write(canonical(verification)); stream.flush(); os.fsync(stream.fileno())
    return {'artifact_paths': [archive, index_path, receipt_path, verification_path],
        's3_status': 'BOUNDED_DRAIN_OBJECTS_FULL_GET_VERIFIED', 'archive_sha256': archive_sha,
        'archive_bytes': archive_bytes, 'selection_index_sha256': index_sha, 'receipt_sha256': receipt_sha,
        'selected_file_count': len(rows), 'selected_member_bytes': index['selected_member_bytes'],
        'bucket': BUCKET, 'prefix': PREFIX, 'no_qualification_upgrade': True}


def main() -> None:
    sys.path.insert(0, str(ROOT / 'python'))
    from actions import run_action
    inputs = [Path(__file__).resolve(), PUT_GET_SOURCE, ROOT / 'evidence/source/freeze.json',
        ROOT / 'evidence/build/manifest.json', AUDIT_REPORT]
    for spec in RUNS.values():
        inputs.extend((spec['raw'], spec['receipt']))
    for name in ('q3-identity-lock-v1.json', 'q9-identity-lock-v1.json', 'package-review-v1.json',
                 'paired-run-archive-audit-v2.json', 'derivation-provenance-v1.json',
                 'audit_paired_run_archives.py', 'stage_q3.py', 'stage_q9.py', 'prepare_q3.py', 'prepare_q9.py'):
        inputs.append(HERE / name)
    for query in ('q3', 'q9'):
        base = STAGE / f'{query}-001'
        inputs.extend(base / rel for rel in (
            'fixture/fixture-plan.json', 'fixture/preparation-manifest.json', 'fixture/identity-lock.json',
            'fixture/materialization-receipt.json', 'fixture/runtime-contract-receipt.json',
            'fixture/full_bootstrap_fixture.py', 'fixture/full_bootstrap_container.py',
            'fixture/prepare_second_boot.py', 'fixture/guest_second_run.sh',
            'bundle/selected-files.sha256.json', 'bundle/build-identities/canonical-build-manifest.json',
            'vm/preparation-receipt.json', 'vm/run-fresh-no-nic.sh', 'vm/launch-through-guard.sh',
            'vm/host-guard-full-bootstrap-v9.json', 'vm/host-guard-full-bootstrap-v9.stdout.log',
            'vm/host-guard-full-bootstrap-v9.stderr.log', 'vm/serial.log'))
    inputs.extend(ROOT / rel for rel in ('config/build-toolchain.json', 'config/dataset-manifest.json',
        'config/sql/Q3.sql', 'config/sql/Q9.sql', 'evidence/references/Q3-SF1.json',
        'evidence/references/Q9-SF1.json'))
    inputs.append(ROOT / 'evidence/actions' / BUILD_ACTION / 'terminal.json')
    inputs.append(ROOT / 'evidence/actions' / REVIEW_ACTION / 'terminal.json')
    inputs.append(ROOT / 'evidence/actions' / AUDIT_ACTION / 'terminal.json')
    build_base = ROOT / 'evidence/build/artifacts' / FREEZE
    inputs.extend(build_base / rel for rel in ('worker.zip', 'telemetry-layer.zip',
        'lambda/bootstrap/bootstrap', 'lambda/telemetry-extension/bootstrap', 'telemetry-limit-launcher'))
    freeze = json_file(ROOT / 'evidence/source/freeze.json')
    for row in freeze['artifacts']:
        if selected_source_paths(row['path']):
            inputs.append(ROOT / row['archived_path'])
    result = run_action(ROOT, 'preserve-bounded-drain-q3-q9-local-raw-and-runtime-evidence',
        ['python3', str(Path(__file__).resolve())], execute, inputs=inputs,
        why='Preserve the exact paired bounded-drain Q3/Q9 raw archives, audit, bounded current source snapshot, binaries, build recipe and consumed run receipts. Uses conditional create-only S3 writes and full GET SHA/length verification; dataset/image/overlay payloads remain excluded. This is preservation only and does not admit cloud execution or upgrade qualification.')
    print(json.dumps({'action_id': result['action_id'], 'status': result['status'],
        'result': result.get('result', {})}, sort_keys=True))


if __name__ == '__main__':
    main()
