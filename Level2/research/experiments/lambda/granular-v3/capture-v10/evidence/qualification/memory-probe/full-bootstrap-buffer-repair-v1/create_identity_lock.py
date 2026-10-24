#!/usr/bin/env python3
"""Bind a query fixture lock to a caller-named current build manifest and review."""
import argparse
import json
import subprocess
import sys
from pathlib import Path

from ops_common import HERE, ROOT, HEX32, checked_build, ident, json_object

TEMPLATE = ROOT / 'evidence/qualification/memory-probe/full-bootstrap-finalization-actor-v1/create_identity_lock.py'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--query', choices=('Q3', 'Q9'), required=True)
    parser.add_argument('--attempt-id', required=True)
    parser.add_argument('--dataset-root', type=Path, default=Path('/Users/harshkashyap/data/tpch-sf1'))
    parser.add_argument('--build-action', required=True)
    parser.add_argument('--expected-manifest-sha256', required=True)
    parser.add_argument('--root-review-action', required=True)
    parser.add_argument('--root-review-report', type=Path, required=True)
    args = parser.parse_args()
    _, _, _, _, _, freeze_id, manifest_id, terminal_id = checked_build(
        args.build_action, args.expected_manifest_sha256)
    if not HEX32.fullmatch(args.root_review_action or ''):
        raise ValueError('ROOT_REVIEW_ACTION_ID_INVALID')
    report_id = ident(args.root_review_report)
    report = json_object(args.root_review_report)
    review_terminal = ROOT / 'evidence/actions' / args.root_review_action / 'terminal.json'
    review_action = json_object(review_terminal)
    ident(review_terminal)
    if (review_action.get('status') != 'SUCCEEDED'
            or report.get('status') != 'ROOT_REVIEWED_PACKAGE_IDENTITIES_ONLY'
            or report.get('build_action') != args.build_action
            or report.get('build_terminal_sha256') != terminal_id['sha256']
            or report.get('manifest_sha256') != manifest_id['sha256']
            or report.get('source_freeze_sha256') != freeze_id['sha256']
            or report.get('launch_authorized') is not False):
        raise ValueError('ROOT_PACKAGE_REVIEW_DOES_NOT_BIND_EXPECTED_BUILD')
    if TEMPLATE.is_symlink() or not TEMPLATE.is_file():
        raise ValueError('REVIEWED_IDENTITY_LOCK_TEMPLATE_MISSING')
    output = HERE / f'{args.query.lower()}-identity-lock-v1.json'
    if output.exists() or output.is_symlink():
        raise ValueError('IDENTITY_LOCK_OUTPUT_ALREADY_EXISTS')
    subprocess.run([sys.executable, str(TEMPLATE), '--query', args.query, '--attempt-id', args.attempt_id,
        '--source-root', str(ROOT), '--dataset-root', str(args.dataset_root), '--build-action', args.build_action,
        '--root-review-action', args.root_review_action, '--root-review-report', str(args.root_review_report),
        '--output', str(output)], cwd=ROOT, check=True)
    lock = json_object(output)
    if lock.get('build_manifest_sha256') != manifest_id['sha256'] or lock.get('source_freeze_manifest_sha256') != freeze_id['sha256']:
        raise ValueError('IDENTITY_LOCK_OUTPUT_CURRENT_BUILD_BINDING_MISMATCH')
    print(json.dumps({'status': 'CURRENT_BUILD_IDENTITY_LOCK_WRITTEN', 'path': str(output),
        'lock_sha256': ident(output)['sha256'], 'root_review_report_sha256': report_id['sha256']}, sort_keys=True))


if __name__ == '__main__':
    main()
