#!/usr/bin/env python3
"""Audit explicitly named buffer-repair-v1 current-build Q3/Q9 archives without extracting them."""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path

from ops_common import HERE, ROOT, checked_build, ident, json_object

TEMPLATE = ROOT / 'evidence/qualification/memory-probe/full-bootstrap-finalization-actor-v1/audit_run_archives.py'
QUERIES = ('Q3', 'Q9')
MAX_ARCHIVE_BYTES = 64 * 1024 * 1024


def load_auditor():
    ident(TEMPLATE)
    spec = importlib.util.spec_from_file_location('reviewed_run_archive_auditor', TEMPLATE)
    if spec is None or spec.loader is None:
        raise ValueError('REVIEWED_ARCHIVE_AUDITOR_IMPORT_FAILED')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def run_spec(parser: argparse.ArgumentParser, query: str) -> dict:
    lower = query.lower()
    parser.add_argument(f'--{lower}-archive', type=Path, required=True)
    parser.add_argument(f'--{lower}-archive-sha256', required=True)
    parser.add_argument(f'--{lower}-receipt', type=Path, required=True)
    parser.add_argument(f'--{lower}-receipt-sha256', required=True)
    parser.add_argument(f'--{lower}-identity-lock', type=Path, default=HERE / f'{lower}-identity-lock-v1.json')
    return {}


def verify_named_run(args, query: str, audit_module, build_sha: str, freeze_sha: str) -> dict:
    lower = query.lower()
    archive_path = getattr(args, f'{lower}_archive')
    receipt_path = getattr(args, f'{lower}_receipt')
    lock_path = getattr(args, f'{lower}_identity_lock')
    archive_expected = getattr(args, f'{lower}_archive_sha256')
    receipt_expected = getattr(args, f'{lower}_receipt_sha256')
    archive_id, receipt_id = ident(archive_path), ident(receipt_path)
    if archive_id['bytes'] > MAX_ARCHIVE_BYTES:
        raise ValueError(f'{query}_ARCHIVE_EXCEEDS_REVIEWED_SIZE_LIMIT')
    if archive_id['sha256'] != archive_expected or receipt_id['sha256'] != receipt_expected:
        raise ValueError(f'{query}_ARCHIVE_OR_RECEIPT_EXPECTED_HASH_MISMATCH')
    if Path(str(archive_path)[:-7] + '.receipt.json').resolve() != receipt_path.resolve():
        raise ValueError(f'{query}_RECEIPT_PATH_DOES_NOT_MATCH_ARCHIVE')
    receipt = json_object(receipt_path)
    if (receipt.get('status') != 'RESULTS_ARCHIVED' or receipt.get('archive_sha256') != archive_id['sha256']
            or receipt.get('archive_bytes') != archive_id['bytes']):
        raise ValueError(f'{query}_ARCHIVE_RECEIPT_CONTENT_MISMATCH')
    lock = json_object(lock_path)
    if (lock.get('source_freeze_manifest_sha256') != freeze_sha or lock.get('build_manifest_sha256') != build_sha
            or lock.get('status') != 'ROOT_REVIEWED_BUILD_IDENTITIES'):
        raise ValueError(f'{query}_IDENTITY_LOCK_DOES_NOT_BIND_CURRENT_BUILD')
    if lock.get('candidate_attempt_id') is None or not isinstance(lock.get('candidate_attempt_id'), str):
        raise ValueError(f'{query}_IDENTITY_LOCK_CANDIDATE_ATTEMPT_MISSING')
    reference = ROOT / f'evidence/references/{query}-SF1.json'
    archive_result = audit_module.audit_run(query, {
        'archive': archive_path, 'sha256': archive_expected, 'reference': reference,
    })
    identity = archive_result['identity']
    expected_ids = {
        'build': lock.get('worker_zip_sha256'),
        'config': lock.get('canonical_config_sha256'),
        'data': lock.get('dataset_manifest_sha256'),
        'telemetry': lock.get('helper_layer_zip_sha256'),
    }
    if identity.get('attempt_id_observation') != lock['candidate_attempt_id']:
        raise ValueError(f'{query}_ARCHIVE_OBSERVATION_ATTEMPT_DIFFERS_FROM_IDENTITY_LOCK')
    for name, expected in expected_ids.items():
        if not isinstance(expected, str) or identity.get(name) != expected:
            raise ValueError(f'{query}_ARCHIVE_{name.upper()}_IDENTITY_DIFFERS_FROM_LOCK')
    if identity.get('reference_sha256') != lock.get('reference_sha256_by_query', {}).get(query):
        raise ValueError(f'{query}_ARCHIVE_REFERENCE_DIFFERS_FROM_IDENTITY_LOCK')
    archive_result['archive']['receipt'] = {
        'path': str(receipt_path.resolve()), 'bytes': receipt_id['bytes'],
        'sha256': receipt_id['sha256'], 'expected_sha256_matches': True,
        'status': receipt.get('status'), 'guest_exit_code': receipt.get('guest_exit_code'),
    }
    archive_result['identity']['identity_lock_path'] = str(lock_path.resolve())
    archive_result['identity']['identity_lock_sha256'] = ident(lock_path)['sha256']
    return archive_result


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--build-action', required=True)
    p.add_argument('--expected-manifest-sha256', required=True)
    p.add_argument('--output', type=Path, default=HERE / 'paired-run-archive-audit-v1.json')
    for query in QUERIES:
        run_spec(p, query)
    args = p.parse_args()
    _, _, _, _, _, freeze_id, manifest_id, _ = checked_build(args.build_action, args.expected_manifest_sha256)
    auditor = load_auditor()
    runs = {q: verify_named_run(args, q, auditor, manifest_id['sha256'], freeze_id['sha256']) for q in QUERIES}
    output = args.output
    # Reports must remain in this fresh evidence directory; never overwrite prior audit results.
    if output.is_absolute():
        resolved_output = output.resolve()
    else:
        resolved_output = (ROOT / output).resolve()
    if resolved_output.parent != HERE.resolve() or resolved_output.exists() or resolved_output.is_symlink():
        raise ValueError('AUDIT_OUTPUT_MUST_BE_NEW_FILE_IN_THIS_EVIDENCE_DIRECTORY')
    report = {
        'schema_version': 1,
        'purpose': 'paired archived Q3/Q9 run audit for the explicitly selected current build; not Lambda resource qualification',
        'status': 'PAIRED_ARCHIVES_AUDITED',
        'tool': str(Path(__file__).resolve()),
        'tool_template': {'path': str(TEMPLATE), 'sha256': ident(TEMPLATE)['sha256']},
        'build': {'action_id': args.build_action, 'manifest_sha256': manifest_id['sha256'],
            'source_freeze_sha256': freeze_id['sha256']},
        'runs': runs,
        'execution_claims': {'vm_started_by_auditor': False, 'cloud_calls_by_auditor': False,
            'archive_extraction_performed': False},
    }
    fd = os.open(resolved_output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, 'w', encoding='utf-8') as stream:
        stream.write(json.dumps(report, sort_keys=True, indent=2) + '\n')
        stream.flush()
        os.fsync(stream.fileno())
    print(json.dumps({'report': str(resolved_output), 'build_manifest_sha256': manifest_id['sha256'],
        'runs': {q: {'archive_sha256': runs[q]['archive']['sha256'],
            'attempt_id': runs[q]['identity']['attempt_id_observation'],
            'query_success': runs[q]['observation']['query_success'],
            'correctness_success': runs[q]['observation']['correctness_success'],
            'trace_complete': runs[q]['trace_audit']['complete']} for q in QUERIES},
        'scope': 'archive integrity and identity consistency only'}, sort_keys=True))


if __name__ == '__main__':
    main()
