#!/usr/bin/env python3
"""Audit explicitly pinned current Q3/Q9 raw archives; no VM or cloud actions."""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
from pathlib import Path

from ops_common import HERE, ROOT, checked_build, ident, json_object

TEMPLATE = ROOT / 'evidence/qualification/memory-probe/full-bootstrap-finalization-actor-v1/audit_run_archives.py'
QUERIES = ('Q3', 'Q9')


def load_auditor():
    ident(TEMPLATE)
    spec = importlib.util.spec_from_file_location('reviewed_run_archive_auditor', TEMPLATE)
    if spec is None or spec.loader is None:
        raise ValueError('REVIEWED_ARCHIVE_AUDITOR_IMPORT_FAILED')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def add_run_args(parser: argparse.ArgumentParser, query: str) -> None:
    lower = query.lower()
    default_root = HERE / ('q3-run004-output' if query == 'Q3' else 'q9-run001-output')
    parser.add_argument(f'--{lower}-archive', type=Path, default=default_root / (
        'full-bootstrap-1233973f-c184-421e-845a-3b1b2fbe4778.tar.gz' if query == 'Q3'
        else 'full-bootstrap-1cf139cb-45e9-4b0f-832c-b9a233c77e43.tar.gz'))
    parser.add_argument(f'--{lower}-archive-sha256', default=(
        'aac9823dc0491dd85c05691dbf745979a68b68babf5b4951a8af1e9ed556e0db' if query == 'Q3'
        else 'dcfd0bd8898231f353305bafd91dd98e317e17a38bafcd613f17b7f690391742'))
    parser.add_argument(f'--{lower}-receipt-sha256', default=(
        '831ca7d68ae73e0339c801e25bf184c6fb8a5556ec325735a2425e4db8781cd8' if query == 'Q3'
        else '272adf02f51196b1b4f951db01a3296ead2c2ede995cc9c600fa3117499a7472'))
    parser.add_argument(f'--{lower}-identity-lock', type=Path,
        default=HERE / f'{lower}-identity-lock-v3.json')


def audit_one(args, query: str, auditor, manifest_sha: str, freeze_sha: str) -> dict:
    lower = query.lower()
    archive = getattr(args, f'{lower}_archive')
    archive_sha = getattr(args, f'{lower}_archive_sha256')
    receipt_path = Path(str(archive)[:-7] + '.receipt.json')
    receipt_id = ident(receipt_path)
    expected_receipt_sha = getattr(args, f'{lower}_receipt_sha256')
    if receipt_id['sha256'] != expected_receipt_sha:
        raise ValueError(f'{query}_RECEIPT_EXPECTED_SHA256_MISMATCH')
    lock_path = getattr(args, f'{lower}_identity_lock')
    lock_id = ident(lock_path)
    lock = json_object(lock_path)
    if (lock.get('source_freeze_manifest_sha256') != freeze_sha
            or lock.get('build_manifest_sha256') != manifest_sha
            or lock.get('status') != 'ROOT_REVIEWED_BUILD_IDENTITIES'):
        raise ValueError(f'{query}_IDENTITY_LOCK_DOES_NOT_BIND_REVIEWED_BUILD')
    attempt_id = lock.get('candidate_attempt_id')
    if not isinstance(attempt_id, str) or not attempt_id:
        raise ValueError(f'{query}_IDENTITY_LOCK_ATTEMPT_MISSING')

    reference = ROOT / f'evidence/references/{query}-SF1.json'
    result = auditor.audit_run(query, {'archive': archive, 'sha256': archive_sha, 'reference': reference})
    identity = result['identity']
    expected = {
        'build': lock.get('worker_zip_sha256'),
        'config': lock.get('canonical_config_sha256'),
        'data': lock.get('dataset_manifest_sha256'),
        'telemetry': lock.get('helper_layer_zip_sha256'),
    }
    if identity.get('attempt_id_observation') != attempt_id:
        raise ValueError(f'{query}_OBSERVATION_ATTEMPT_DIFFERS_FROM_IDENTITY_LOCK')
    for key, value in expected.items():
        if not isinstance(value, str) or identity.get(key) != value:
            raise ValueError(f'{query}_{key.upper()}_IDENTITY_DIFFERS_FROM_LOCK')
    if identity.get('reference_sha256') != lock.get('reference_sha256_by_query', {}).get(query):
        raise ValueError(f'{query}_REFERENCE_IDENTITY_DIFFERS_FROM_LOCK')
    receipt = json_object(receipt_path)
    if (receipt.get('status') != 'RESULTS_ARCHIVED' or receipt.get('guest_exit_code') != 0
            or receipt.get('archive_sha256') != result['archive']['sha256']
            or receipt.get('archive_bytes') != result['archive']['bytes']):
        raise ValueError(f'{query}_TERMINAL_ARCHIVE_RECEIPT_MISMATCH')
    result['archive']['receipt'].update({
        'path': str(receipt_path.resolve()), 'sha256': receipt_id['sha256'],
        'expected_sha256_matches': receipt_id['sha256'] == expected_receipt_sha,
        'guest_exit_code': receipt.get('guest_exit_code'), 'status': receipt.get('status'),
        'raw_results_bytes': receipt.get('raw_results_bytes'), 'scope': receipt.get('scope'),
    })
    result['identity'].update({
        'identity_lock_path': str(lock_path.resolve()), 'identity_lock_sha256': lock_id['sha256'],
        'candidate_attempt_id_from_lock': attempt_id,
        'lock_identity_matches_archive': True,
    })
    result['archive']['expected_sha256_matches'] = True
    result['archive']['expected_receipt_sha256'] = expected_receipt_sha
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--build-action', default='03ebeba75d084672aa2d8708528c9261')
    parser.add_argument('--expected-manifest-sha256', default='058aa84b25035fde26c1d0fd7881160712b81d3eb84ea7f23eeabe03b3814976')
    parser.add_argument('--output', type=Path, default=HERE / 'paired-run-archive-audit-v1.json')
    for query in QUERIES:
        add_run_args(parser, query)
    args = parser.parse_args()
    _, _, _, _, _, freeze_id, manifest_id, _ = checked_build(args.build_action, args.expected_manifest_sha256)
    auditor = load_auditor()
    runs = {query: audit_one(args, query, auditor, manifest_id['sha256'], freeze_id['sha256']) for query in QUERIES}
    output = args.output.resolve()
    if output.parent != HERE.resolve() or output.exists() or output.is_symlink():
        raise ValueError('AUDIT_OUTPUT_MUST_BE_NEW_FILE_IN_THIS_EVIDENCE_DIRECTORY')
    report = {
        'schema_version': 1,
        'purpose': 'current Q3/Q9 no-NIC fixture raw archive integrity, bounded completeness, and identity audit; not platform qualification',
        'status': 'PAIRED_ARCHIVES_AUDITED',
        'tool': str(Path(__file__).resolve()),
        'tool_template': {'path': str(TEMPLATE), 'sha256': ident(TEMPLATE)['sha256']},
        'build': {'action_id': args.build_action, 'manifest_sha256': manifest_id['sha256'],
            'source_freeze_sha256': freeze_id['sha256']},
        'runs': runs,
        'execution_claims': {'vm_started_by_auditor': False, 'vm_stopped_by_auditor': False,
            'cloud_calls_by_auditor': False, 'archive_extraction_performed': False},
        'interpretation': 'Archive and identity checks only. Query correctness, runtime qualification, and Lambda resource behavior remain separate claims.',
    }
    fd = os.open(output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, 'w', encoding='utf-8') as stream:
        stream.write(json.dumps(report, sort_keys=True, indent=2) + '\n')
        stream.flush()
        os.fsync(stream.fileno())
    print(json.dumps({'report': str(output), 'build_manifest_sha256': manifest_id['sha256'],
        'runs': {query: {'archive_sha256': runs[query]['archive']['sha256'],
            'attempt_id': runs[query]['identity']['attempt_id_observation'],
            'query_success': runs[query]['observation']['query_success'],
            'correctness_success': runs[query]['observation']['correctness_success'],
            'trace_complete': runs[query]['trace_audit']['complete'],
            'cleanup_success': runs[query]['observation']['cleanup_success']} for query in QUERIES},
        'scope': 'local archive integrity and identity audit only'}, sort_keys=True))


if __name__ == '__main__':
    main()
