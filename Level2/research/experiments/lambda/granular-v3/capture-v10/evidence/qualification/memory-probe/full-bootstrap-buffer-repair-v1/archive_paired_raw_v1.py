#!/usr/bin/env python3
"""Preserve the exact buffer-repair Q3/Q9 local archive packet to S3.

This recipe is prepared but not executed. Running it performs conditional
create-only S3 writes followed by full GET SHA/size verification. The selected
packet excludes dataset inputs, seed media, consumed overlays and all reserve
evidence. It is a bounded component packet, not full source/data closure or a
runtime qualification claim.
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
HERE = ROOT / 'evidence/qualification/memory-probe/full-bootstrap-buffer-repair-v1'
STAGE = Path('/tmp/edinburgh-qual/buffer-repair-v1')
OUT = HERE / 'archive-paired-raw-v1'
FREEZE = '4b8ed54372a49ae885e5f874b388a488590bc465dba52b5cf0f8b6abb6b1c6f0'
BUILD = '7705b0dde56eb805a37f8e07c9014cabbb58e10dce1ff9ea263bf2c59465f99a'
BUILD_ACTION = 'ad4680ad1d6d4178a51b59045710f3d0'
PACKAGE_REVIEW_ACTION = 'f348b3e6e7d84965baa38f257472b8db'
AUDIT_ACTION = '9c5699f01ccd4523a75de93e63570cf9'
HOST_ACTIONS = {
    'q3': 'ab1c3c1592804c83952df8654e7929a7',
    'q9': 'cc1126ec941d45d2b89d4aa133c25dfe',
}
BUCKET = 'harsh-lambda-full-v1-356764711652'
REGION = 'us-west-1'
OWNER = '356764711652'
PROFILE = 'edinburgh-shyam'
PREFIX = (f'campaigns/lambda-granular-v3-capture-r10/qualification-host/'
          f'full-bootstrap-buffer-repair-v1/{FREEZE}/{BUILD}/archive-paired-raw-v1')
MAX_FILES = 2048
MAX_MEMBER_BYTES = 256 * 1024 * 1024
MAX_SELECTED_BYTES = 256 * 1024 * 1024
MAX_ARCHIVE_BYTES = 256 * 1024 * 1024
BLOCK = 1024 * 1024
PUT_GET_SOURCE = ROOT / 'evidence/qualification/memory-probe/full-bootstrap-sf1-q9-v2b/archive-v1/archive-q9-v2b-success.py'
PUT_GET_SHA256 = '8efa3d88f4e608eeb7e8b147ffc9e7ffda11778e5eece713baf6b0f7ff4ba578'
AUDIT_REPORT = HERE / 'paired-run-archive-audit-v1.json'
SOURCE_REVIEW = ROOT / 'evidence/qualification/memory-probe/buffer-repair-v1/source-review-receipt.json'

RUNS = {
    'q3': {
        'raw': HERE / 'q3-run001-output/full-bootstrap-9753cdce-15ea-4c63-99a7-fc866fd6f3df.tar.gz',
        'receipt': HERE / 'q3-run001-output/full-bootstrap-9753cdce-15ea-4c63-99a7-fc866fd6f3df.receipt.json',
        'sha256': '2fc873a5229b094ba7355130a512848d125bc28c2084145b1d6c28258a9d1066',
        'receipt_sha256': '56f6d875e3ade1721617be153103bb044156866c45f3da5aaa9e3fd97b27b881',
        'bytes': 3787043,
    },
    'q9': {
        'raw': HERE / 'q9-run001-output/full-bootstrap-43389a6d-a7d0-42d0-888a-b0a6fae30dbe.tar.gz',
        'receipt': HERE / 'q9-run001-output/full-bootstrap-43389a6d-a7d0-42d0-888a-b0a6fae30dbe.receipt.json',
        'sha256': 'bb9cb6f6d178c30d55b2c192cf17d54361724eb2b57469c750ede623718e91bd',
        'receipt_sha256': 'c905d90119a2960d13b03b309bda6dc4126721380ab56a928f846b49e1b3b989',
        'bytes': 5509756,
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


def add(rows: dict[str, dict], name: str, source: Path,
        expected_sha: str | None = None, expected_size: int | None = None) -> None:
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


def selected_source(path: str) -> bool:
    # Freeze-backed source only. Explicitly omit dataset manifests, references,
    # result data, generated payloads and all evidence/reserve trees.
    return (
        path in {'.cargo/config.toml', 'Cargo.toml', 'Cargo.lock', 'build.rs'}
        or path.startswith(('src/', 'crates/', 'python/'))
        or path in {
            'config/build-toolchain.json', 'config/measurement-contract.json',
            'config/model-protocol.json', 'config/telemetry-allocation-contract-v2.json',
            'config/telemetry-memory-pool-v1.json', 'config/worker-measurement-catalog.json',
            'config/sql/Q3.sql', 'config/sql/Q9.sql',
        }
    )


def add_source_snapshot(rows: dict[str, dict], freeze: dict) -> int:
    artifacts = freeze.get('artifacts')
    if not isinstance(artifacts, list):
        raise ValueError('SOURCE_FREEZE_ARTIFACT_LIST_INVALID')
    count = 0
    for row in artifacts:
        if not isinstance(row, dict) or not isinstance(row.get('path'), str):
            raise ValueError('SOURCE_FREEZE_ROW_INVALID')
        if not selected_source(row['path']):
            continue
        rel = PurePosixPath(row['path'])
        archived = PurePosixPath(row.get('archived_path', ''))
        if rel.is_absolute() or '..' in rel.parts or archived.is_absolute() or '..' in archived.parts:
            raise ValueError('SOURCE_FREEZE_PATH_UNSAFE')
        source = ROOT.joinpath(*archived.parts)
        add(rows, f'frozen-source/{rel.as_posix()}', source, row.get('sha256'), row.get('bytes'))
        count += 1
    if count < 40:
        raise ValueError('FROZEN_SOURCE_SELECTION_UNEXPECTEDLY_SMALL')
    return count


def add_action(rows: dict[str, dict], action_id: str, label: str,
               expected_status: str = 'SUCCEEDED', include_command_files: bool = False) -> None:
    if len(action_id) != 32 or any(c not in '0123456789abcdef' for c in action_id):
        raise ValueError('ACTION_ID_INVALID')
    directory = ROOT / 'evidence/actions' / action_id
    terminal = json_file(directory / 'terminal.json')
    if terminal.get('status') != expected_status:
        raise ValueError(f'ACTION_TERMINAL_STATUS_MISMATCH:{action_id}')
    for filename in ('started.json', 'terminal.json'):
        add(rows, f'actions/{label}/{filename}', directory / filename)
    if include_command_files:
        for filename in ('command-started.json', 'command-exit.json', 'command.stdout.log',
                         'command.stderr.log', 'input-snapshots.json'):
            add(rows, f'actions/{label}/{filename}', directory / filename)


def add_stage_controls(rows: dict[str, dict], query: str) -> None:
    base = STAGE / f'{query}-001'
    controls = (
        ('fixture/fixture-plan.json', 'fixture-plan.json'),
        ('fixture/preparation-manifest.json', 'preparation-manifest.json'),
        ('fixture/identity-lock.json', 'fixture-identity-lock.json'),
        ('fixture/materialization-receipt.json', 'materialization-receipt.json'),
        ('fixture/runtime-contract-receipt.json', 'runtime-contract-receipt.json'),
        ('fixture/full_bootstrap_fixture.py', 'full_bootstrap_fixture.py'),
        ('fixture/full_bootstrap_container.py', 'full_bootstrap_container.py'),
        ('fixture/prepare_second_boot.py', 'prepare_second_boot.py'),
        ('fixture/guest_second_run.sh', 'guest_second_run.sh'),
        ('bundle/selected-files.sha256.json', 'bundle-selected-files.json'),
        ('vm/preparation-receipt.json', 'vm-preparation-receipt.json'),
        ('vm/run-fresh-no-nic.sh', 'run-fresh-no-nic.sh'),
        ('vm/launch-through-guard.sh', 'launch-through-guard.sh'),
        ('vm/host-guard-full-bootstrap-v9.json', 'host-guard.json'),
        ('vm/host-guard-full-bootstrap-v9.stdout.log', 'host-guard.stdout.log'),
        ('vm/host-guard-full-bootstrap-v9.stderr.log', 'host-guard.stderr.log'),
        ('vm/serial.log', 'serial.log'),
    )
    for source, name in controls:
        add(rows, f'host-evidence/{query}/{name}', base / source)
    identity = json_file(base / 'fixture/identity-lock.json')
    preparation = json_file(base / 'fixture/preparation-manifest.json')
    materialization = json_file(base / 'fixture/materialization-receipt.json')
    bundle = json_file(base / 'bundle/selected-files.sha256.json')
    query_upper = query.upper()
    if (identity.get('source_freeze_manifest_sha256') != FREEZE
            or identity.get('build_manifest_sha256') != BUILD
            or bundle.get('canonical_build_manifest_sha256') != BUILD
            or preparation.get('query') != query_upper
            or preparation.get('qualification_state') != 'PREPARED_NOT_EXECUTED'
            or materialization.get('status') != 'PREPARED_NOT_LAUNCHED'
            or materialization.get('qemu_started') is not False):
        raise ValueError(f'{query_upper}_STAGE_CONTROL_BINDING_MISMATCH')


def build_selection() -> tuple[dict[str, dict], dict]:
    freeze_path = ROOT / 'evidence/source/freeze.json'
    build_path = ROOT / 'evidence/build/manifest.json'
    freeze_sha, _ = ident(regular(freeze_path))
    build_sha, _ = ident(regular(build_path))
    if (freeze_sha, build_sha) != (FREEZE, BUILD):
        raise ValueError('CURRENT_FREEZE_OR_BUILD_MANIFEST_IDENTITY_MISMATCH')
    freeze, build = json_file(freeze_path), json_file(build_path)
    if build.get('source_freeze_sha256') != FREEZE:
        raise ValueError('BUILD_MANIFEST_FREEZE_BINDING_MISMATCH')
    if OUT.exists() or OUT.is_symlink():
        raise ValueError('IMMUTABLE_OUTPUT_ALREADY_EXISTS')

    rows: dict[str, dict] = {}
    raw_summary = {}
    for query, spec in RUNS.items():
        raw, receipt_path = regular(spec['raw']), regular(spec['receipt'])
        raw_sha, raw_size = ident(raw)
        receipt_sha, _ = ident(receipt_path)
        receipt = json_file(receipt_path)
        if (raw_sha != spec['sha256'] or raw_size != spec['bytes']
                or receipt_sha != spec['receipt_sha256']
                or receipt.get('archive_sha256') != raw_sha
                or receipt.get('archive_bytes') != raw_size
                or receipt.get('archive') != raw.name
                or receipt.get('status') != 'RESULTS_ARCHIVED'
                or receipt.get('guest_exit_code') != 0):
            raise ValueError(f'{query.upper()}_ARCHIVE_OR_RECEIPT_IDENTITY_MISMATCH')
        add(rows, f'raw/{query}/{raw.name}', raw, spec['sha256'], spec['bytes'])
        add(rows, f'raw/{query}/{receipt_path.name}', receipt_path, spec['receipt_sha256'])
        raw_summary[query] = {
            'archive_sha256': raw_sha, 'archive_bytes': raw_size,
            'receipt_sha256': receipt_sha, 'receipt_status': receipt['status'],
            'guest_exit_code': receipt['guest_exit_code'],
        }

    for query, action_id in HOST_ACTIONS.items():
        add_action(rows, action_id, f'{query}-host-run', include_command_files=True)
        add_stage_controls(rows, query)

    for query in ('q3', 'q9'):
        lock_path = HERE / f'{query}-identity-lock-v1.json'
        lock = json_file(lock_path)
        if (lock.get('status') != 'ROOT_REVIEWED_BUILD_IDENTITIES'
                or lock.get('source_freeze_manifest_sha256') != FREEZE
                or lock.get('build_manifest_sha256') != BUILD
                or lock.get('worker_zip_sha256') != build.get('package_sha256')):
            raise ValueError(f'{query.upper()}_CURRENT_BUILD_LOCK_MISMATCH')
        for name, field in {
            'worker_zip': 'package_sha256', 'helper_layer_zip': 'telemetry_layer_sha256',
            'bootstrap': 'bootstrap_sha256', 'telemetry_extension': 'extension_sha256',
            'telemetry_limit_launcher': 'launcher_sha256',
        }.items():
            if lock.get('artifact_identities', {}).get(name, {}).get('sha256') != build.get(field):
                raise ValueError(f'{query.upper()}_ARTIFACT_IDENTITY_LOCK_MISMATCH:{name}')
        add(rows, f'identity/{query}-identity-lock-v1.json', lock_path)

    add(rows, 'qualification/package-review-v1.json', HERE / 'package-review-v1.json')
    add(rows, 'qualification/paired-run-archive-audit-v1.json', AUDIT_REPORT)
    add(rows, 'qualification/audit_paired_run_archives.py', HERE / 'audit_paired_run_archives.py')
    add(rows, 'qualification/review_build.py', HERE / 'review_build.py')
    add(rows, 'qualification/ops_common.py', HERE / 'ops_common.py')
    add(rows, 'qualification/create_identity_lock.py', HERE / 'create_identity_lock.py')
    for name in ('stage_q3.py', 'stage_q9.py', 'prepare_q3.py', 'prepare_q9.py'):
        add(rows, f'qualification/{name}', HERE / name)
    add(rows, 'source-review/source-review-receipt.json', SOURCE_REVIEW)
    source_review = json_file(SOURCE_REVIEW)
    if (source_review.get('status') != 'SOURCE_DELTA_REVIEW_ONLY_NOT_RUNTIME_QUALIFICATION'
            or source_review.get('identity', {}).get('source_freeze_sha256') != FREEZE
            or source_review.get('identity', {}).get('build_manifest_sha256') != BUILD):
        raise ValueError('SOURCE_REVIEW_CURRENT_BUILD_BINDING_MISMATCH')
    add(rows, 'preservation-recipe/archive_paired_raw_v1.py', Path(__file__))
    add(rows, 'preservation-recipe/archive_paired_raw_v1-preparation.json',
        HERE / 'archive_paired_raw_v1-preparation.json')
    add(rows, 'preservation-recipe/bounded-drain-archive-template.py',
        ROOT / 'evidence/qualification/memory-probe/full-bootstrap-bounded-drain-v1/archive_paired_raw_v2.py',
        '0251cf0803ae27ac290d6b69eca07c8f4218a3773b586a1376dfe10113da0ecd')

    audit = json_file(AUDIT_REPORT)
    if (audit.get('status') != 'PAIRED_ARCHIVES_AUDITED'
            or audit.get('build', {}).get('source_freeze_sha256') != FREEZE
            or audit.get('build', {}).get('manifest_sha256') != BUILD):
        raise ValueError('PAIRED_ARCHIVE_AUDIT_CURRENT_BUILD_BINDING_MISMATCH')
    audit_summary = {}
    for upper, lower, event_count, chunks in (
        ('Q3', 'q3', 200667, 19), ('Q9', 'q9', 294071, 23),
    ):
        run = audit.get('runs', {}).get(upper, {})
        observation = run.get('observation', {})
        trace = run.get('trace_audit', {})
        if (run.get('archive', {}).get('sha256') != RUNS[lower]['sha256']
                or observation.get('query_success') is not True
                or observation.get('correctness_success') is not True
                or observation.get('trace_complete') is not True
                or observation.get('archive_complete') is not True
                or observation.get('benchmark_eligible') is not False
                or trace.get('written_events') != event_count
                or trace.get('chunk_count') != chunks
                or trace.get('rejected_events') != 0
                or trace.get('decoded_open_spans') != 0):
            raise ValueError(f'{upper}_AUDIT_DOES_NOT_MATCH_EXPECTED_PACKET')
        audit_summary[lower] = {
            'attempt_id': observation.get('attempt_id'),
            'query_success': observation['query_success'],
            'correctness_success': observation['correctness_success'],
            'trace_complete': observation['trace_complete'],
            'archive_complete': observation['archive_complete'],
            'benchmark_eligible': observation['benchmark_eligible'],
            'written_events': trace['written_events'],
            'rejected_events': trace['rejected_events'],
            'chunk_count': trace['chunk_count'],
            'decoded_open_spans': trace['decoded_open_spans'],
        }

    package_review = json_file(HERE / 'package-review-v1.json')
    if (package_review.get('status') != 'ROOT_REVIEWED_PACKAGE_IDENTITIES_ONLY'
            or package_review.get('source_freeze_sha256') != FREEZE
            or package_review.get('manifest_sha256') != BUILD
            or package_review.get('runtime_qualification_claimed') is not False
            or package_review.get('launch_authorized') is not False):
        raise ValueError('PACKAGE_REVIEW_STATUS_OR_IDENTITY_INVALID')
    binary_dir = ROOT / 'evidence/build/artifacts' / FREEZE
    binaries = {
        'worker.zip': ('package_sha256', 'worker-package.zip'),
        'telemetry-layer.zip': ('telemetry_layer_sha256', 'telemetry-layer.zip'),
        'lambda/bootstrap/bootstrap': ('bootstrap_sha256', 'bootstrap-elf'),
        'lambda/telemetry-extension/bootstrap': ('extension_sha256', 'telemetry-extension-elf'),
        'telemetry-limit-launcher': ('launcher_sha256', 'telemetry-limit-launcher-elf'),
    }
    for rel, (field, label) in binaries.items():
        if not isinstance(build.get(field), str):
            raise ValueError(f'BUILD_ARTIFACT_IDENTITY_MISSING:{field}')
        add(rows, f'build-artifacts/{label}', binary_dir / rel, build[field])

    # Preserve reproducibility controls without any dataset, oracle, reserve,
    # downloaded image, seed ISO, or consumed overlay payload.
    for rel in (
        'evidence/source/freeze.json', 'evidence/build/manifest.json',
        'config/build-toolchain.json', 'Cargo.toml', 'Cargo.lock', '.cargo/config.toml',
        'config/measurement-contract.json', 'config/model-protocol.json',
        'config/telemetry-allocation-contract-v2.json', 'config/telemetry-memory-pool-v1.json',
        'config/worker-measurement-catalog.json', 'config/sql/Q3.sql', 'config/sql/Q9.sql',
    ):
        add(rows, f'build-recipe/{rel}', ROOT / rel)
    add_action(rows, BUILD_ACTION, 'build', include_command_files=False)
    add_action(rows, PACKAGE_REVIEW_ACTION, 'package-review', include_command_files=False)
    add_action(rows, AUDIT_ACTION, 'paired-audit', include_command_files=True)

    frozen_source_count = add_source_snapshot(rows, freeze)
    selected_total = sum(row['bytes'] for row in rows.values())
    if selected_total > MAX_SELECTED_BYTES:
        raise ValueError('SELECTED_PACKET_SIZE_LIMIT')
    index = {
        'schema_version': 1,
        'record_type': 'BUFFER_REPAIR_PAIRED_Q3_Q9_COMPONENT_EVIDENCE_SELECTION',
        'status': 'PREPARED_FOR_CONDITIONAL_S3_PRESERVATION',
        'source_freeze_sha256': FREEZE,
        'build_manifest_sha256': BUILD,
        'build_action_id': BUILD_ACTION,
        'package_review_action_id': PACKAGE_REVIEW_ACTION,
        'paired_archive_audit_action_id': AUDIT_ACTION,
        'raw_archives': raw_summary,
        'paired_audit': audit_summary,
        'source_review': {
            'path': 'source-review/source-review-receipt.json',
            'sha256': ident(SOURCE_REVIEW)[0],
            'status': source_review['status'],
        },
        'selected_frozen_source_file_count': frozen_source_count,
        'selected_file_count': len(rows),
        'selected_member_bytes': selected_total,
        'destination': {
            'account': OWNER, 'profile': PROFILE, 'region': REGION,
            'bucket': BUCKET, 'prefix': PREFIX,
        },
        'explicit_exclusions': [
            'Parquet/TPC-H dataset input files and all dataset payloads',
            'query reference/oracle result files',
            'fresh-overlay.qcow2 consumed Q3/Q9 overlays',
            'seed.iso and seed-user-data.yaml',
            'QMP path and VM scratch artifacts',
            'all reserve receipts, ledgers, and reserve action evidence',
            'toolchain binaries, downloaded container image and extracted image payload',
        ],
        'packet_scope': 'Selected paired local Q3/Q9 raw archives, run receipts, independent archive audit, current build/package identities, selected frozen source/config controls, stage/host receipts, and source ownership review. This is not full source, input-data, raw-S3, or archive closure.',
        'qualification_scope': 'The packet preserves local no-NIC archive evidence and the paired audit. It does not assert Lambda runtime qualification, AWS behavior, benchmark admission, or main-campaign admission.',
        'security_note': 'Raw archives are preserved byte-for-byte without extraction. They may contain ephemeral self-signed mock TLS test material; the selection excludes AWS/user credentials, dataset payloads, and seed-user-data.yaml.',
        'files': [
            {'path': row['path'], 'sha256': row['sha256'], 'bytes': row['bytes']}
            for row in sorted(rows.values(), key=lambda item: item['path'])
        ],
    }
    return rows, index


def canonical(value: dict) -> bytes:
    return (json.dumps(value, sort_keys=True, indent=2, ensure_ascii=False,
                       allow_nan=False) + '\n').encode('utf-8')


def load_put_get():
    if ident(regular(PUT_GET_SOURCE))[0] != PUT_GET_SHA256:
        raise ValueError('REVIEWED_CONDITIONAL_PUT_GET_UTILITY_HASH_MISMATCH')
    spec = importlib.util.spec_from_file_location('reviewed_buffer_repair_put_get', PUT_GET_SOURCE)
    if spec is None or spec.loader is None:
        raise ValueError('REVIEWED_PUT_GET_UTILITY_IMPORT_FAILED')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    if (getattr(module, 'BUCKET', None), getattr(module, 'OWNER', None),
            getattr(module, 'REGION', None), getattr(module, 'PROFILE', None)) != (
                BUCKET, OWNER, REGION, PROFILE):
        raise ValueError('REVIEWED_PUT_GET_DESTINATION_BINDING_MISMATCH')
    return module.put_get


def build_tar(rows: dict[str, dict], index_bytes: bytes, destination: Path) -> None:
    expected = {name: (row['sha256'], row['bytes']) for name, row in rows.items()}
    expected['selection-index.json'] = (hashlib.sha256(index_bytes).hexdigest(), len(index_bytes))
    with destination.open('xb') as raw:
        with gzip.GzipFile(filename='', fileobj=raw, mode='wb', compresslevel=1, mtime=0) as zipped:
            with tarfile.open(fileobj=zipped, mode='w|', format=tarfile.PAX_FORMAT) as tar:
                for name in sorted(rows):
                    row = rows[name]
                    info = tarfile.TarInfo(name)
                    info.size = row['bytes']
                    info.mode = 0o600
                    info.uid = info.gid = info.mtime = 0
                    info.uname = info.gname = ''
                    digest = hashlib.sha256()
                    count = 0
                    with row['source'].open('rb') as source:
                        class Reader:
                            def read(self, amount=-1):
                                nonlocal count
                                block = source.read(amount)
                                if block:
                                    digest.update(block)
                                    count += len(block)
                                return block
                        tar.addfile(info, Reader())
                    if (digest.hexdigest(), count) != (row['sha256'], row['bytes']):
                        raise ValueError(f'INPUT_CHANGED_DURING_ARCHIVE:{name}')
                info = tarfile.TarInfo('selection-index.json')
                info.size = len(index_bytes)
                info.mode = 0o600
                info.uid = info.gid = info.mtime = 0
                info.uname = info.gname = ''
                tar.addfile(info, io.BytesIO(index_bytes))
        raw.flush()
        os.fsync(raw.fileno())
    if destination.stat().st_size > MAX_ARCHIVE_BYTES:
        raise ValueError('COMPRESSED_ARCHIVE_SIZE_LIMIT')
    expected_count = len(expected)
    seen = set()
    with tarfile.open(destination, 'r:gz') as tar:
        for member in tar:
            pure = PurePosixPath(member.name)
            if (not member.isfile() or member.name in seen or member.name not in expected
                    or pure.is_absolute() or '..' in pure.parts):
                raise ValueError(f'UNSAFE_OR_DUPLICATE_TAR_MEMBER:{member.name}')
            seen.add(member.name)
            stream = tar.extractfile(member)
            if stream is None:
                raise ValueError(f'TAR_MEMBER_UNREADABLE:{member.name}')
            digest, size = hashlib.sha256(), 0
            with stream:
                while block := stream.read(BLOCK):
                    digest.update(block)
                    size += len(block)
            if (digest.hexdigest(), size) != expected[member.name]:
                raise ValueError(f'TAR_MEMBER_HASH_MISMATCH:{member.name}')
    if len(seen) != expected_count or seen != set(expected):
        raise ValueError('TAR_MEMBER_SET_MISMATCH')


def execute(action_dir: Path) -> dict:
    if OUT.exists() or OUT.is_symlink():
        raise FileExistsError(f'IMMUTABLE_OUTPUT_EXISTS:{OUT}')
    rows, index = build_selection()
    OUT.mkdir(mode=0o700)
    index_bytes = canonical(index)
    index_path = OUT / 'selection-index.json'
    with index_path.open('xb') as output:
        output.write(index_bytes)
        output.flush()
        os.fsync(output.fileno())
    archive = OUT / 'buffer-repair-paired-q3-q9-evidence.tar.gz'
    build_tar(rows, index_bytes, archive)
    archive_sha, archive_bytes = ident(archive)
    index_sha = hashlib.sha256(index_bytes).hexdigest()
    receipt = {
        'schema_version': 1,
        'record_type': 'BUFFER_REPAIR_PAIRED_Q3_Q9_PRESERVATION_RECEIPT',
        'status': 'BUFFER_REPAIR_COMPONENT_PACKET_FULL_GET_VERIFIED',
        'created_at_utc': datetime.now(timezone.utc).isoformat(),
        'source_freeze_sha256': FREEZE,
        'build_manifest_sha256': BUILD,
        'build_action_id': BUILD_ACTION,
        'archive': {'path': archive.name, 'sha256': archive_sha, 'bytes': archive_bytes},
        'index': {'path': index_path.name, 'sha256': index_sha, 'bytes': len(index_bytes)},
        'destination': {'account': OWNER, 'profile': PROFILE, 'region': REGION,
                        'bucket': BUCKET, 'prefix': PREFIX},
        'objects': [],
        'full_closure_claimed': False,
        'runtime_qualification_claimed': False,
        'benchmark_or_campaign_admission_claimed': False,
    }
    put_get = load_put_get()
    with tempfile.TemporaryDirectory(prefix='buffer-repair-s3-full-get-') as temporary:
        scratch = Path(temporary)
        for path, digest, size in ((archive, archive_sha, archive_bytes),
                                   (index_path, index_sha, len(index_bytes))):
            key = f'{PREFIX}/{digest}/{path.name}'
            receipt['objects'].append(put_get(path, key, digest, size, scratch))
        receipt_bytes = canonical(receipt)
        receipt_path = OUT / 'preservation-receipt.json'
        with receipt_path.open('xb') as output:
            output.write(receipt_bytes)
            output.flush()
            os.fsync(output.fileno())
        receipt_sha = hashlib.sha256(receipt_bytes).hexdigest()
        receipt_upload = put_get(receipt_path, f'{PREFIX}/{receipt_sha}/{receipt_path.name}',
                                 receipt_sha, len(receipt_bytes), scratch)
        verification = {
            'schema_version': 1,
            'status': 'PRESERVATION_RECEIPT_FULL_GET_VERIFIED',
            'receipt_sha256': receipt_sha,
            'receipt_bytes': len(receipt_bytes),
            'receipt_s3': receipt_upload,
            'full_closure_claimed': False,
            'runtime_qualification_claimed': False,
        }
        verification_path = OUT / 'preservation-verification.json'
        with verification_path.open('xb') as output:
            output.write(canonical(verification))
            output.flush()
            os.fsync(output.fileno())
    return {
        'artifact_paths': [archive, index_path, receipt_path, verification_path],
        's3_status': 'BUFFER_REPAIR_COMPONENT_PACKET_AND_RECEIPT_FULL_GET_VERIFIED',
        'archive_sha256': archive_sha,
        'archive_bytes': archive_bytes,
        'selection_index_sha256': index_sha,
        'receipt_sha256': receipt_sha,
        'selected_file_count': len(rows),
        'selected_member_bytes': index['selected_member_bytes'],
        'bucket': BUCKET,
        'prefix': PREFIX,
        'full_closure_claimed': False,
        'runtime_qualification_claimed': False,
    }


def main() -> None:
    sys.path.insert(0, str(ROOT / 'python'))
    from actions import run_action
    rows, _ = build_selection()
    inputs = [Path(__file__).resolve(), PUT_GET_SOURCE, AUDIT_REPORT, SOURCE_REVIEW,
              ROOT / 'evidence/source/freeze.json', ROOT / 'evidence/build/manifest.json']
    inputs.extend(row['source'] for row in rows.values())
    result = run_action(
        ROOT,
        'preserve-buffer-repair-q3-q9-selected-local-archive-packet',
        ['python3', str(Path(__file__).resolve())],
        execute,
        inputs=inputs,
        why=('Preserve exact current buffer-repair Q3/Q9 raw archives, receipts, paired archive audit, '
             'reviewed source/package identities and bounded host evidence with create-only conditional '
             'S3 writes and full GET SHA/size checks. Dataset inputs, seed/overlay media and reserve '
             'evidence are excluded. This selected packet does not claim full closure or runtime qualification.'),
    )
    print(json.dumps({'action_id': result['action_id'], 'status': result['status'],
                      'result': result.get('result', {})}, sort_keys=True))


if __name__ == '__main__':
    main()
