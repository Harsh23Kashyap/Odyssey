#!/usr/bin/env python3
"""Prepare bounded immutable preservation of the current protocol-integration run.

The selection includes its exact raw archive and audit, the candidate source
closure and probe ELFs, host-run receipts/logs, and recipe identities. The three
canonical worker ELFs are referenced through the already full-GET-verified
bounded-drain paired preservation receipt, not copied into this second archive.
Running main performs conditional S3 writes followed by full GET verification.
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
TMPROOT = Path('/tmp/edinburgh-qual')
CANDIDATE = HERE / 'fixture-v10/candidate-q3-run001'
VM = TMPROOT / 'protocol-current-v10/q3-001/vm'
OUTPUT_SHARE = HERE / 'q3-run001-output'
OUT = HERE / 'protocol-preservation-v1'
FREEZE = 'a1e6b5b1be3556b473d8ab41e8d658ef2fc79d39b7fc33c7b9719c7b38f5fac1'
BUILD = 'b994bc8910adb65464bffa6423f941521fa26aafcc7bfd4cdccff79761b928da'
BUILD_ACTION = 'a3c01e2645a64422910a93c0a5e0fba6'
PROBE_BUILD_ACTION = '9faf2652c789455bb0c49b2848a5e032'
HOST_ACTION = '828ec36ff14341e6b7aa82359aeb9ef8'
AUDIT_ACTION = 'd88273df0c3c4fb6811f4051e9071e94'
BUCKET = 'harsh-lambda-full-v1-356764711652'
REGION = 'us-west-1'
OWNER = '356764711652'
PROFILE = 'edinburgh-shyam'
PREFIX = (f'campaigns/lambda-granular-v3-capture-r10/qualification-host/'
          f'protocol-current-v1/{FREEZE}/{BUILD}/preservation-v1')
MAX_FILES = 2048
MAX_SELECTED_BYTES = 256 * 1024 * 1024
MAX_ARCHIVE_BYTES = 256 * 1024 * 1024
MAX_FILE_BYTES = 256 * 1024 * 1024
BLOCK = 1024 * 1024
RAW = OUTPUT_SHARE / 'remote-protocol-v10-5fb3d59b-918b-4c11-a02e-3506fb80adb6.tar.gz'
RAW_RECEIPT = OUTPUT_SHARE / 'remote-protocol-v10-5fb3d59b-918b-4c11-a02e-3506fb80adb6.receipt.json'
RAW_SHA256 = '86cc68428d885f2eefbdd0336a4cad98b5b55389a54e8fa404c986f37c172e3f'
RAW_BYTES = 28235272
RAW_RECEIPT_SHA256 = 'c538a3304e1cd0d3de8cfd20fe17e128ca0c8926c8c84757edee2b30ad2397c4'
AUDIT_REPORT = HERE / 'audit-report.json'
AUDIT_SHA256 = '87ba2447b7bd3f747226228ca23fee9030ba14e0fbd27b7ec21849c596611c88'
CANDIDATE_MANIFEST = CANDIDATE / 'candidate-manifest.json'
CANDIDATE_SHA256 = 'f031cfa02fc4d0d5d83fda02b04c12fb42a64f17368e282d9882dc333f8d4b0e'
CANONICAL_PRESERVATION = ROOT / 'evidence/qualification/memory-probe/full-bootstrap-bounded-drain-v1/archive-paired-raw-v2'
CANONICAL_PRESERVATION_RECEIPT = CANONICAL_PRESERVATION / 'preservation-receipt.json'
CANONICAL_PRESERVATION_RECEIPT_SHA256 = '91b270558a7c7b68a8b5a86f5df38add623470421d38d800ecfa9f22e3b878b2'
CANONICAL_PRESERVATION_INDEX = CANONICAL_PRESERVATION / 'selection-index.json'
CANONICAL_PRESERVATION_INDEX_SHA256 = 'e6084bec6e11cb322da026b57e1b2c975ec4b2396c99dba5a47828712240b2bd'
CANONICAL_PRESERVATION_VERIFICATION = CANONICAL_PRESERVATION / 'preservation-verification.json'
CANONICAL_PRESERVATION_VERIFICATION_SHA256 = 'df6bbfda90b2a2e40d1a83a9b26217fa772acb6246e88fd12ee9aab7c1cfa851'
CANONICAL_ARCHIVE_SHA256 = '1f0602beb278c4b8ec1fd14a9f92e0633dd3f604ee26b73cafd658d5678a4cc7'
CANONICAL_ARCHIVE_BYTES = 86548451
CANONICAL_PREFIX = ('campaigns/lambda-granular-v3-capture-r10/qualification-host/'
    'full-bootstrap-bounded-drain-v1/a1e6b5b1be3556b473d8ab41e8d658ef2fc79d39b7fc33c7b9719c7b38f5fac1/'
    'b994bc8910adb65464bffa6423f941521fa26aafcc7bfd4cdccff79761b928da/archive-paired-raw-v2')
PREPARATION_RECEIPT = HERE / 'preserve_protocol_v1-preparation.json'
PUT_GET_SOURCE = ROOT / 'evidence/qualification/memory-probe/full-bootstrap-sf1-q9-v2b/archive-v1/archive-q9-v2b-success.py'
PUT_GET_SHA256 = '8efa3d88f4e608eeb7e8b147ffc9e7ffda11778e5eece713baf6b0f7ff4ba578'

OMITTED_CANONICAL_CANDIDATE_BINARIES = {
    'binaries/bootstrap': ('build-artifacts/bootstrap', '09627366ec21bf9b0b3dd0427ed9fd928d3afeb871c477dc68af5ea61588e14f'),
    'binaries/telemetry-extension': ('build-artifacts/telemetry-extension', '420612739ee0c0aa3234d5c0128a84f4ed59dee15ae0b42db2af6609849bf263'),
    'binaries/telemetry-limit-launcher': ('build-artifacts/telemetry-limit-launcher', '13b78ffc7cca4c437eca8d863d86effc230761a7c8f14d1d5296ddccbb9875bb'),
}
CANONICAL_ARTIFACTS = {
    'build-artifacts/bootstrap': '09627366ec21bf9b0b3dd0427ed9fd928d3afeb871c477dc68af5ea61588e14f',
    'build-artifacts/telemetry-extension': '420612739ee0c0aa3234d5c0128a84f4ed59dee15ae0b42db2af6609849bf263',
    'build-artifacts/telemetry-limit-launcher': '13b78ffc7cca4c437eca8d863d86effc230761a7c8f14d1d5296ddccbb9875bb',
    'build-artifacts/worker': '360f1aab8c5c88406e13edb7bd87c86c6355a971fa72f96fef401cfff9c2f687',
    'build-artifacts/telemetry-layer': '28ceb340f805bd893bb45d17f8e447d33bdafa2c9b1bce12e44a4f0532b17201',
}
EXPECTED_PROBES = {
    'binaries/remote_query_probe': '0c97d2a1b1606d24992b014ec3fd99fbde05038b824c47ad53c3d9abc4301880',
    'binaries/remote_trace_probe': '4c0693661dc9ffef4c9069aa148c9f3bb0505fbb2b3a7ac6e8df5bbf45ee00f9',
    'binaries/runtime_response_probe': '730f8792bb6777e20749ab12613e4b5cd3f24d0aa21117ab67d7711237f6ea91',
}
EXPECTED_CANONICAL_ELFS = {
    'bootstrap': '09627366ec21bf9b0b3dd0427ed9fd928d3afeb871c477dc68af5ea61588e14f',
    'telemetry-extension': '420612739ee0c0aa3234d5c0128a84f4ed59dee15ae0b42db2af6609849bf263',
    'telemetry-limit-launcher': '13b78ffc7cca4c437eca8d863d86effc230761a7c8f14d1d5296ddccbb9875bb',
}
PROBE_IDENTITY_SHA256 = '521ea131c049e80841f668fe61b4e321edd5c2d523d5fb622390298a7cb680fe'
PROBE_BUILD_TERMINAL_SHA256 = '8ae315f28e66a126a00fc0ba9c58fb01ea2cd3cabcb5b0cadcb5078268ec2e90'
BUILD_TERMINAL_SHA256 = '6a0dc45c2ab5d85b2757fe4089719f64bf789a613b95498d498a5ced3ee63de7'


def ident(path: Path) -> tuple[str, int]:
    digest, size = hashlib.sha256(), 0
    with Path(path).open('rb') as stream:
        while block := stream.read(BLOCK):
            digest.update(block); size += len(block)
    return digest.hexdigest(), size


def regular(path: Path) -> Path:
    path = Path(path)
    if path.is_symlink() or not path.is_file():
        raise ValueError(f'EXPECTED_REGULAR_NON_SYMLINK_FILE:{path}')
    if path.stat().st_size > MAX_FILE_BYTES:
        raise ValueError(f'SINGLE_FILE_SIZE_LIMIT:{path}')
    resolved = path.resolve(strict=True)
    if not (resolved.is_relative_to(ROOT.resolve()) or resolved.is_relative_to(TMPROOT.resolve())):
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
        expected_bytes: int | None = None) -> None:
    rel = PurePosixPath(name)
    if rel.is_absolute() or '..' in rel.parts or '\\' in name or name in rows:
        raise ValueError(f'UNSAFE_OR_DUPLICATE_MEMBER:{name}')
    source = regular(source)
    digest, size = ident(source)
    if expected_sha is not None and digest != expected_sha:
        raise ValueError(f'SHA256_MISMATCH:{name}')
    if expected_bytes is not None and size != expected_bytes:
        raise ValueError(f'BYTE_LENGTH_MISMATCH:{name}')
    if len(rows) >= MAX_FILES:
        raise ValueError('MEMBER_COUNT_LIMIT')
    rows[name] = {'path': name, 'source': source, 'sha256': digest, 'bytes': size}


def add_action_record(rows: dict[str, dict], action_id: str, label: str) -> dict:
    if len(action_id) != 32 or any(c not in '0123456789abcdef' for c in action_id):
        raise ValueError('ACTION_ID_INVALID')
    directory = ROOT / 'evidence/actions' / action_id
    terminal = json_file(directory / 'terminal.json')
    if terminal.get('status') != 'SUCCEEDED':
        raise ValueError(f'ACTION_NOT_SUCCESSFUL:{action_id}')
    required = ('started.json', 'terminal.json')
    optional = ('command-started.json', 'command-exit.json', 'command.stdout.log',
                'command.stderr.log', 'input-snapshots.json')
    for filename in required:
        add(rows, f'actions/{label}/{filename}', directory / filename)
    availability = {'action_id': action_id, 'label': label, 'required': list(required),
                    'optional_present': [], 'optional_missing': []}
    for filename in optional:
        path = directory / filename
        if path.exists() or path.is_symlink():
            add(rows, f'actions/{label}/{filename}', path)
            availability['optional_present'].append(filename)
        else:
            availability['optional_missing'].append(filename)
    return availability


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


def build_selection() -> tuple[dict[str, dict], dict]:
    if OUT.exists() or OUT.is_symlink():
        raise ValueError('IMMUTABLE_OUTPUT_ALREADY_EXISTS')
    raw, raw_size = ident(regular(RAW))
    receipt_sha, _ = ident(regular(RAW_RECEIPT))
    receipt = json_file(RAW_RECEIPT)
    if (raw != RAW_SHA256 or raw_size != RAW_BYTES or receipt_sha != RAW_RECEIPT_SHA256
            or receipt.get('status') != 'RESULTS_ARCHIVED' or receipt.get('guest_exit_code') != 0
            or receipt.get('archive_sha256') != RAW_SHA256 or receipt.get('archive_bytes') != RAW_BYTES
            or receipt.get('admission_eligible') is not False
            or receipt.get('classification') != 'LOCAL_PROTOCOL_INTEGRATION_ONLY_NOT_ADMISSION'):
        raise ValueError('PROTOCOL_RAW_OR_RECEIPT_IDENTITY_MISMATCH')
    audit_sha, _ = ident(regular(AUDIT_REPORT))
    if audit_sha != AUDIT_SHA256:
        raise ValueError('PROTOCOL_AUDIT_REPORT_HASH_MISMATCH')
    audit = json_file(AUDIT_REPORT)
    identities = audit.get('identities', {})
    if (audit.get('result') != 'PASS_COMPONENTS_ONLY'
            or audit.get('suite_summary', {}).get('admission_eligible') is not False
            or audit.get('suite_summary', {}).get('combined_64_mib_qualified') is not False
            or audit.get('archive', {}).get('identity', {}).get('sha256') != RAW_SHA256
            or audit.get('archive', {}).get('receipt', {}).get('admission_eligible') is not False
            or audit.get('archive', {}).get('receipt', {}).get('guest_exit_code') != 0
            or identities.get('source_freeze_sha256') != FREEZE
            or identities.get('canonical_build_manifest_sha256') != BUILD
            or identities.get('candidate_manifest_sha256') != CANDIDATE_SHA256
            or identities.get('canonical_artifact_sha256') != EXPECTED_CANONICAL_ELFS
            or identities.get('probe_artifact_sha256') != {key.removeprefix('binaries/'): value for key, value in EXPECTED_PROBES.items()}):
        raise ValueError('PROTOCOL_AUDIT_IDENTITY_OR_SCOPE_MISMATCH')

    binary_identity_path = HERE / 'build-output-001/protocol-current-binary-identity.json'
    binary_identity_sha, _ = ident(regular(binary_identity_path))
    if binary_identity_sha != PROBE_IDENTITY_SHA256:
        raise ValueError('PROTOCOL_PROBE_BUILD_IDENTITY_HASH_MISMATCH')
    binary_identity = json_file(binary_identity_path)
    if (binary_identity.get('source_freeze_sha256') != FREEZE
            or binary_identity.get('canonical_build_manifest_sha256') != BUILD
            or binary_identity.get('status') != 'BUILT_NOT_RUN_NOT_RUNTIME_QUALIFIED'):
        raise ValueError('PROTOCOL_PROBE_BUILD_REPORT_SCOPE_OR_BUILD_MISMATCH')
    action_hashes = {
        BUILD_ACTION: BUILD_TERMINAL_SHA256,
        PROBE_BUILD_ACTION: PROBE_BUILD_TERMINAL_SHA256,
    }
    for action_id, expected_hash in action_hashes.items():
        terminal_path = ROOT / 'evidence/actions' / action_id / 'terminal.json'
        if ident(regular(terminal_path))[0] != expected_hash:
            raise ValueError(f'PROTOCOL_BUILD_ACTION_TERMINAL_HASH_MISMATCH:{action_id}')

    canonical_receipt_sha, _ = ident(regular(CANONICAL_PRESERVATION_RECEIPT))
    canonical_index_sha, _ = ident(regular(CANONICAL_PRESERVATION_INDEX))
    canonical_verify_sha, _ = ident(regular(CANONICAL_PRESERVATION_VERIFICATION))
    if (canonical_receipt_sha != CANONICAL_PRESERVATION_RECEIPT_SHA256
            or canonical_index_sha != CANONICAL_PRESERVATION_INDEX_SHA256
            or canonical_verify_sha != CANONICAL_PRESERVATION_VERIFICATION_SHA256):
        raise ValueError('CANONICAL_PAIRED_PRESERVATION_RECEIPT_IDENTITIES_CHANGED')
    canonical_receipt = json_file(CANONICAL_PRESERVATION_RECEIPT)
    canonical_index = json_file(CANONICAL_PRESERVATION_INDEX)
    canonical_verify = json_file(CANONICAL_PRESERVATION_VERIFICATION)
    if (canonical_receipt.get('status') != 'BOUNDED_DRAIN_PRESERVATION_FULL_GET_VERIFIED'
            or canonical_receipt.get('archive', {}).get('sha256') != CANONICAL_ARCHIVE_SHA256
            or canonical_receipt.get('archive', {}).get('bytes') != CANONICAL_ARCHIVE_BYTES
            or canonical_receipt.get('destination', {}).get('prefix') != CANONICAL_PREFIX
            or canonical_receipt.get('destination', {}).get('bucket') != BUCKET
            or canonical_receipt.get('destination', {}).get('account') != OWNER
            or not all(item.get('full_get_sha256_verified') is True for item in canonical_receipt.get('objects', []))
            or canonical_verify.get('status') != 'PRESERVATION_RECEIPT_FULL_GET_VERIFIED'
            or canonical_verify.get('receipt_sha256') != CANONICAL_PRESERVATION_RECEIPT_SHA256
            or canonical_verify.get('receipt_s3', {}).get('full_get_sha256_verified') is not True
            or canonical_verify.get('receipt_s3', {}).get('sha256') != CANONICAL_PRESERVATION_RECEIPT_SHA256
            or canonical_receipt.get('index', {}).get('sha256') != CANONICAL_PRESERVATION_INDEX_SHA256
            or canonical_index.get('source_freeze_sha256') != FREEZE
            or canonical_index.get('build_manifest_sha256') != BUILD):
        raise ValueError('CANONICAL_PAIRED_PRESERVATION_NOT_FULL_GET_VERIFIED')
    canonical_files = {row.get('path'): row for row in canonical_index.get('files', []) if isinstance(row, dict)}
    for canonical_path, expected_sha in CANONICAL_ARTIFACTS.items():
        entry = canonical_files.get(canonical_path)
        if not isinstance(entry, dict) or entry.get('sha256') != expected_sha:
            raise ValueError(f'CANONICAL_WORKER_ARTIFACT_REFERENCE_MISMATCH:{canonical_path}')

    candidate_sha, _ = ident(regular(CANDIDATE_MANIFEST))
    if candidate_sha != CANDIDATE_SHA256:
        raise ValueError('PROTOCOL_CANDIDATE_MANIFEST_HASH_MISMATCH')
    candidate = json_file(CANDIDATE_MANIFEST)
    if (candidate.get('status') != 'PREPARED_NOT_EXECUTED'
            or candidate.get('source_freeze_sha256') != FREEZE
            or candidate.get('canonical_build_manifest_sha256') != BUILD
            or candidate.get('admission_eligible') is not False
            or candidate.get('qualification_status') != 'NOT_QUALIFIED'):
        raise ValueError('PROTOCOL_CANDIDATE_MANIFEST_BINDING_OR_SCOPE_MISMATCH')

    preparation = json_file(PREPARATION_RECEIPT)
    if (preparation.get('status') != 'PREPARED_NOT_EXECUTED'
            or preparation.get('cloud_calls_performed') is not False
            or preparation.get('script', {}).get('sha256') != ident(Path(__file__).resolve())[0]
            or preparation.get('raw_protocol_archive', {}).get('sha256') != RAW_SHA256
            or preparation.get('audit', {}).get('sha256') != AUDIT_SHA256
            or preparation.get('canonical_prior_preservation', {}).get('sha256') != CANONICAL_PRESERVATION_RECEIPT_SHA256):
        raise ValueError('PROTOCOL_PRESERVATION_PREPARATION_RECEIPT_STALE_OR_INVALID')

    rows: dict[str, dict] = {}
    add(rows, 'protocol/raw/remote-protocol-v10-5fb3d59b-918b-4c11-a02e-3506fb80adb6.tar.gz', RAW, RAW_SHA256, RAW_BYTES)
    add(rows, 'protocol/raw/remote-protocol-v10-5fb3d59b-918b-4c11-a02e-3506fb80adb6.receipt.json', RAW_RECEIPT, RAW_RECEIPT_SHA256)
    for name, path, expected in (
        ('protocol/audit-report.json', AUDIT_REPORT, AUDIT_SHA256),
        ('protocol/audit_protocol_v10.py', HERE / 'audit_protocol_v10.py', None),
        ('protocol/audit-protocol-derivation.json', HERE / 'audit-protocol-derivation.json', None),
        ('protocol/README.md', HERE / 'README.md', None),
        ('protocol/build_protocol_probes.py', HERE / 'build_protocol_probes.py', None),
        ('protocol/prepare_protocol_suite.py', HERE / 'fixture-v10/prepare_protocol_suite.py', None),
        ('protocol/fixture-README.md', HERE / 'fixture-v10/README.md', None),
        ('protocol/fixture-guest-suite.sh', HERE / 'fixture-v10/guest_remote_protocol_suite.sh', None),
        ('protocol/candidate-manifest.json', CANDIDATE_MANIFEST, CANDIDATE_SHA256),
        ('protocol/current-binary-identity.json', HERE / 'build-output-001/protocol-current-binary-identity.json', None),
        ('canonical-preservation/preservation-receipt.json', CANONICAL_PRESERVATION_RECEIPT, CANONICAL_PRESERVATION_RECEIPT_SHA256),
        ('canonical-preservation/selection-index.json', CANONICAL_PRESERVATION_INDEX, CANONICAL_PRESERVATION_INDEX_SHA256),
        ('canonical-preservation/preservation-verification.json', CANONICAL_PRESERVATION_VERIFICATION, CANONICAL_PRESERVATION_VERIFICATION_SHA256),
        ('preservation/preserve_protocol_v1.py', Path(__file__).resolve(), None),
        ('preservation/preserve_protocol_v1.py.diff', HERE / 'preserve_protocol_v1.py.diff', None),
        ('preservation/preserve_protocol_v1-preparation.json', PREPARATION_RECEIPT, None),
    ):
        add(rows, name, path, expected)

    candidate_files = candidate.get('files')
    if not isinstance(candidate_files, list) or len(candidate_files) != 988:
        raise ValueError('PROTOCOL_CANDIDATE_FILE_SET_UNEXPECTED')
    omitted = []
    seen_probes = set()
    for item in candidate_files:
        if not isinstance(item, dict) or not isinstance(item.get('path'), str):
            raise ValueError('PROTOCOL_CANDIDATE_ROW_INVALID')
        relative = PurePosixPath(item['path'])
        if relative.is_absolute() or '..' in relative.parts or '\\' in item['path']:
            raise ValueError('PROTOCOL_CANDIDATE_PATH_UNSAFE')
        expected_sha, expected_bytes = item.get('sha256'), item.get('bytes')
        if not isinstance(expected_sha, str) or not isinstance(expected_bytes, int):
            raise ValueError('PROTOCOL_CANDIDATE_IDENTITY_INVALID')
        if item['path'] == 'seed-user-data.yaml':
            omitted.append({'path': item['path'], 'reason': 'guest seed material excluded from preservation'})
            continue
        if item['path'] in OMITTED_CANONICAL_CANDIDATE_BINARIES:
            canonical_path, expected_canonical_sha = OMITTED_CANONICAL_CANDIDATE_BINARIES[item['path']]
            if expected_sha != expected_canonical_sha:
                raise ValueError('CANDIDATE_CANONICAL_BINARY_SHA_MISMATCH')
            omitted.append({'path': item['path'], 'sha256': expected_sha,
                'reason': 'exact artifact already included in canonical paired preservation index',
                'canonical_preservation_index_path': str(CANONICAL_PRESERVATION_INDEX),
                'canonical_preservation_member': canonical_path})
            continue
        src = CANDIDATE / Path(*relative.parts)
        add(rows, 'candidate/' + relative.as_posix(), src, expected_sha, expected_bytes)
        if item['path'] in EXPECTED_PROBES:
            seen_probes.add(item['path'])
    if seen_probes != set(EXPECTED_PROBES):
        raise ValueError('PROTOCOL_PROBE_BINARY_CLOSURE_INCOMPLETE')

    for rel, name in (
        ('preparation-receipt.json', 'preparation-receipt.json'),
        ('run-fresh-no-nic.sh', 'run-fresh-no-nic.sh'),
        ('launch-through-guard.sh', 'launch-through-guard.sh'),
        ('host-guard-protocol-x86-v10.json', 'host-guard.json'),
        ('host-guard-protocol-x86-v10.stdout.log', 'host-guard.stdout.log'),
        ('host-guard-protocol-x86-v10.stderr.log', 'host-guard.stderr.log'),
        ('serial.log', 'serial.log'),
        ('tools/preparation-receipt.json', 'tool-preparation-receipt.json'),
        ('tools/guest_remote_protocol_suite.sh', 'guest_remote_protocol_suite.sh'),
    ):
        add(rows, 'host-run/' + name, VM / rel)
    guard = json_file(VM / 'host-guard-protocol-x86-v10.json')
    if (guard.get('status') != 'PROCESS_EXITED'
            or guard.get('process_exit_code') != 0
            or guard.get('process_reaped') is not True):
        raise ValueError('PROTOCOL_HOST_GUARD_DID_NOT_EXIT_CLEANLY')
    preparation = json_file(VM / 'preparation-receipt.json')
    # This receipt describes preparation only. The separate host-guard terminal
    # and raw archive receipt establish that a run occurred and its guest result.
    if (preparation.get('status') != 'PREPARED_NOT_LAUNCHED'
            or preparation.get('scope') != 'LOCAL_X86_PROTOCOL_SUITE_PREPARATION_ONLY'
            or preparation.get('vm_launched') is not False
            or preparation.get('docker_started') is not False):
        raise ValueError('PROTOCOL_VM_PREPARATION_RECEIPT_SCOPE_MISMATCH')

    action_evidence = [
        add_action_record(rows, BUILD_ACTION, 'canonical-build'),
        add_action_record(rows, PROBE_BUILD_ACTION, 'probe-build'),
        add_action_record(rows, HOST_ACTION, 'protocol-host-run'),
        add_action_record(rows, AUDIT_ACTION, 'protocol-audit'),
    ]
    for rel in ('remote-query-probe.build.log', 'remote-trace-probe.build.log', 'runtime-response-probe.build.log'):
        add(rows, 'probe-build-logs/' + rel, HERE / 'build-output-001' / rel)

    total = sum(row['bytes'] for row in rows.values())
    if total > MAX_SELECTED_BYTES:
        raise ValueError(f'PROTOCOL_SELECTION_OVER_BYTE_BOUND:{total}')
    index = {
        'schema_version': 1,
        'status': 'PROTOCOL_CURRENT_COMPONENT_INTEGRATION_EVIDENCE_SELECTED',
        'source_freeze_sha256': FREEZE, 'canonical_build_manifest_sha256': BUILD,
        'canonical_build_action': BUILD_ACTION, 'probe_build_action': PROBE_BUILD_ACTION,
        'protocol_host_action': HOST_ACTION, 'protocol_audit_action': AUDIT_ACTION,
        'action_record_availability': action_evidence,
        'protocol_raw': {'path': 'protocol/raw/remote-protocol-v10-5fb3d59b-918b-4c11-a02e-3506fb80adb6.tar.gz',
            'sha256': RAW_SHA256, 'bytes': RAW_BYTES, 'receipt_sha256': RAW_RECEIPT_SHA256,
            'guest_exit_code': 0, 'admission_eligible': False},
        'protocol_audit': {'path': 'protocol/audit-report.json', 'sha256': AUDIT_SHA256,
            'result': 'PASS_COMPONENTS_ONLY', 'classification': 'LOCAL_PROTOCOL_INTEGRATION_ONLY_NOT_ADMISSION'},
        'candidate_manifest': {'sha256': CANDIDATE_SHA256, 'listed_files': 988,
            'selected_files': len(candidate_files) - len(omitted), 'omitted_files': omitted},
        'canonical_worker_artifacts_not_duplicated': {
            'preservation_receipt_path': str(CANONICAL_PRESERVATION_RECEIPT),
            'preservation_receipt_sha256': CANONICAL_PRESERVATION_RECEIPT_SHA256,
            'selection_index_path': str(CANONICAL_PRESERVATION_INDEX),
            'selection_index_sha256': CANONICAL_PRESERVATION_INDEX_SHA256,
            'archive_sha256': CANONICAL_ARCHIVE_SHA256, 'archive_bytes': CANONICAL_ARCHIVE_BYTES,
            's3_object_keys': [item.get('key') for item in canonical_receipt.get('objects', [])],
            'all_uploads_full_get_verified': True,
            'referenced_artifact_hashes': CANONICAL_ARTIFACTS},
        'destination': {'account': OWNER, 'profile': PROFILE, 'region': REGION,
            'bucket': BUCKET, 'prefix': PREFIX},
        'bounds': {'max_files': MAX_FILES, 'max_selected_member_bytes': MAX_SELECTED_BYTES,
            'max_archive_bytes': MAX_ARCHIVE_BYTES, 'stream_block_bytes': BLOCK},
        'exclusions': ['seed ISO and seed-user-data', 'consumed fresh-overlay.qcow2',
            'credentials and host environment', 'canonical worker binary artifacts already preserved under the referenced receipt'],
        'scope': 'Protocol component integration in a local no-NIC guest; not combined 64 MiB qualification, Lambda performance, deployment readiness, or campaign admission.',
        'security_note': 'Raw protocol archive contains preserved fixture/mock protocol data. No member contents are printed or extracted; seed-user-data, seed ISO, and credential/environment files are excluded.',
        'selected_file_count': len(rows), 'selected_member_bytes': total,
        'files': [{'path': row['path'], 'sha256': row['sha256'], 'bytes': row['bytes']}
            for row in sorted(rows.values(), key=lambda x: x['path'])],
    }
    return rows, index


def canonical(value: dict) -> bytes:
    return (json.dumps(value, sort_keys=True, indent=2, ensure_ascii=False, allow_nan=False) + '\n').encode()


def build_tar(rows: dict[str, dict], index_bytes: bytes, destination: Path) -> None:
    expected = {name: (row['sha256'], row['bytes']) for name, row in rows.items()}
    expected['selection-index.json'] = (hashlib.sha256(index_bytes).hexdigest(), len(index_bytes))
    with destination.open('xb') as raw:
        with gzip.GzipFile(filename='', fileobj=raw, mode='wb', compresslevel=1, mtime=0) as gz:
            with tarfile.open(fileobj=gz, mode='w|', format=tarfile.PAX_FORMAT) as tf:
                for name in sorted(rows):
                    row = rows[name]
                    info = tarfile.TarInfo(name); info.size = row['bytes']; info.mode = 0o600
                    info.uid = info.gid = 0; info.uname = info.gname = ''; info.mtime = 0
                    with row['source'].open('rb') as stream: tf.addfile(info, stream)
                info = tarfile.TarInfo('selection-index.json'); info.size = len(index_bytes); info.mode = 0o600
                info.uid = info.gid = 0; info.uname = info.gname = ''; info.mtime = 0
                tf.addfile(info, io.BytesIO(index_bytes))
        raw.flush(); os.fsync(raw.fileno())
    if destination.stat().st_size > MAX_ARCHIVE_BYTES:
        raise ValueError('PROTOCOL_ARCHIVE_BYTE_LIMIT')
    expected['selection-index.json'] = (hashlib.sha256(index_bytes).hexdigest(), len(index_bytes))
    seen = set()
    with tarfile.open(destination, 'r:gz') as tf:
        for member in tf:
            pure = PurePosixPath(member.name)
            if (not member.isreg() or member.name in seen or member.name not in expected
                    or pure.is_absolute() or '..' in pure.parts):
                raise ValueError(f'UNSAFE_OR_DUPLICATE_TAR_MEMBER:{member.name}')
            seen.add(member.name)
            stream = tf.extractfile(member)
            if stream is None: raise ValueError(f'TAR_MEMBER_UNREADABLE:{member.name}')
            digest, size = hashlib.sha256(), 0
            with stream:
                while block := stream.read(BLOCK): digest.update(block); size += len(block)
            if (digest.hexdigest(), size) != expected[member.name]:
                raise ValueError(f'TAR_MEMBER_HASH_MISMATCH:{member.name}')
    if seen != set(expected): raise ValueError('TAR_MEMBER_SET_MISMATCH')


def execute(action_dir: Path) -> dict:
    if OUT.exists() or OUT.is_symlink(): raise FileExistsError(f'IMMUTABLE_OUTPUT_EXISTS:{OUT}')
    rows, index = build_selection()
    OUT.mkdir(mode=0o700)
    index_bytes = canonical(index)
    index_path = OUT / 'selection-index.json'
    with index_path.open('xb') as stream: stream.write(index_bytes); stream.flush(); os.fsync(stream.fileno())
    archive = OUT / 'protocol-current-evidence.tar.gz'
    build_tar(rows, index_bytes, archive)
    archive_sha, archive_bytes = ident(archive); index_sha = hashlib.sha256(index_bytes).hexdigest()
    receipt = {'schema_version': 1, 'status': 'PROTOCOL_CURRENT_PRESERVATION_FULL_GET_VERIFIED',
        'created_at_utc': datetime.now(timezone.utc).isoformat(), 'source_freeze_sha256': FREEZE,
        'build_manifest_sha256': BUILD, 'archive': {'path': archive.name, 'sha256': archive_sha, 'bytes': archive_bytes},
        'index': {'path': index_path.name, 'sha256': index_sha, 'bytes': len(index_bytes)},
        'destination': {'account': OWNER, 'profile': PROFILE, 'region': REGION, 'bucket': BUCKET, 'prefix': PREFIX},
        'objects': [], 'no_qualification_upgrade': True, 'admission_eligible': False}
    put_get = load_put_get()
    with tempfile.TemporaryDirectory(prefix='protocol-preservation-full-get-') as temp:
        scratch = Path(temp)
        for path, digest, size in ((archive, archive_sha, archive_bytes), (index_path, index_sha, len(index_bytes))):
            key = f'{PREFIX}/{digest}/{path.name}'
            receipt['objects'].append(put_get(path, key, digest, size, scratch))
        receipt_bytes = canonical(receipt); receipt_path = OUT / 'preservation-receipt.json'
        with receipt_path.open('xb') as stream: stream.write(receipt_bytes); stream.flush(); os.fsync(stream.fileno())
        receipt_sha = hashlib.sha256(receipt_bytes).hexdigest()
        receipt_upload = put_get(receipt_path, f'{PREFIX}/{receipt_sha}/{receipt_path.name}', receipt_sha,
            len(receipt_bytes), scratch)
        verification = {'schema_version': 1, 'status': 'PRESERVATION_RECEIPT_FULL_GET_VERIFIED',
            'receipt_sha256': receipt_sha, 'receipt_bytes': len(receipt_bytes), 'receipt_s3': receipt_upload}
        verification_path = OUT / 'preservation-verification.json'
        with verification_path.open('xb') as stream: stream.write(canonical(verification)); stream.flush(); os.fsync(stream.fileno())
    return {'artifact_paths': [archive, index_path, receipt_path, verification_path],
        's3_status': 'PROTOCOL_CURRENT_OBJECTS_FULL_GET_VERIFIED', 'archive_sha256': archive_sha,
        'archive_bytes': archive_bytes, 'selection_index_sha256': index_sha, 'receipt_sha256': receipt_sha,
        'selected_file_count': len(rows), 'selected_member_bytes': index['selected_member_bytes'],
        'bucket': BUCKET, 'prefix': PREFIX, 'admission_eligible': False}


def main() -> None:
    sys.path.insert(0, str(ROOT / 'python'))
    from actions import run_action
    inputs = [Path(__file__).resolve(), PREPARATION_RECEIPT, PUT_GET_SOURCE, RAW, RAW_RECEIPT,
        AUDIT_REPORT, CANDIDATE_MANIFEST, ROOT / 'evidence/source/freeze.json',
        ROOT / 'evidence/build/manifest.json', CANONICAL_PRESERVATION_RECEIPT,
        CANONICAL_PRESERVATION_INDEX, CANONICAL_PRESERVATION_VERIFICATION]
    for item in json_file(CANDIDATE_MANIFEST)['files']:
        if item.get('path') != 'seed-user-data.yaml':
            inputs.append(CANDIDATE / item['path'])
    inputs.extend(HERE / rel for rel in (
        'README.md', 'audit_protocol_v10.py', 'audit-protocol-derivation.json', 'build_protocol_probes.py',
        'fixture-v10/README.md', 'fixture-v10/prepare_protocol_suite.py', 'fixture-v10/guest_remote_protocol_suite.sh',
        'build-output-001/protocol-current-binary-identity.json', 'build-output-001/remote-query-probe.build.log',
        'build-output-001/remote-trace-probe.build.log', 'build-output-001/runtime-response-probe.build.log'))
    inputs.extend(VM / rel for rel in (
        'preparation-receipt.json', 'run-fresh-no-nic.sh', 'launch-through-guard.sh',
        'host-guard-protocol-x86-v10.json', 'host-guard-protocol-x86-v10.stdout.log',
        'host-guard-protocol-x86-v10.stderr.log', 'serial.log', 'tools/preparation-receipt.json',
        'tools/guest_remote_protocol_suite.sh'))
    for action_id in (BUILD_ACTION, PROBE_BUILD_ACTION, HOST_ACTION, AUDIT_ACTION):
        directory = ROOT / 'evidence/actions' / action_id
        required = ('started.json', 'terminal.json')
        optional = ('command-started.json', 'command-exit.json', 'command.stdout.log',
                    'command.stderr.log', 'input-snapshots.json')
        inputs.extend(directory / name for name in required)
        inputs.extend(directory / name for name in optional
                      if (directory / name).exists() or (directory / name).is_symlink())
    result = run_action(ROOT, 'preserve-current-protocol-integration-q3-evidence',
        ['python3', str(Path(__file__).resolve())], execute, inputs=inputs,
        why='Preserve the current local protocol-integration archive, audit, candidate source closure, probe ELFs and no-NIC VM receipts with conditional S3 create-only writes and full GET verification. Canonical bootstrap, telemetry extension and launcher bytes are referenced from the prior paired preservation receipt and omitted to avoid duplicate storage. No qualification or admission upgrade is claimed.')
    print(json.dumps({'action_id': result['action_id'], 'status': result['status'],
        'result': result.get('result', {})}, sort_keys=True))


if __name__ == '__main__':
    main()
