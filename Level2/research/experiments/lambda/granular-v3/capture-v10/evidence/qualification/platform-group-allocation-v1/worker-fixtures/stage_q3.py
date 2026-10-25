#!/usr/bin/env python3
"""Stage the current-build Q3 offline fixture; never starts a VM or cloud call."""
import argparse
import json
import subprocess
import sys
from pathlib import Path

from ops_common import HERE, ROOT, checked_build, json_object

TEMPLATE = ROOT / 'evidence/qualification/memory-probe/full-bootstrap-finalization-actor-v1/materialize_fixture.py'
IMAGE = ROOT / 'evidence/qualification/readiness-failure-9f80/image-recovery'
STAGE = HERE / 'q3-004'
SOURCE = HERE / 'current-source-snapshot-v2'


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--build-action', default='03ebeba75d084672aa2d8708528c9261')
    p.add_argument('--expected-manifest-sha256', default='058aa84b25035fde26c1d0fd7881160712b81d3eb84ea7f23eeabe03b3814976')
    p.add_argument('--root-review-action', required=True)
    p.add_argument('--root-review-report', type=Path, required=True)
    p.add_argument('--dataset-root', type=Path, default=Path('/Users/harshkashyap/data/tpch-sf1'))
    a = p.parse_args()
    freeze_path, manifest_path, manifest, terminal_path, _, freeze_id, manifest_id, _ = checked_build(
        a.build_action, a.expected_manifest_sha256)
    source_manifest = json_object(SOURCE / 'snapshot-manifest.json')
    if (source_manifest.get('source_freeze_sha256') != freeze_id['sha256']
            or source_manifest.get('build_manifest_sha256') != manifest_id['sha256']):
        raise ValueError('SOURCE_SNAPSHOT_BUILD_OR_FREEZE_MISMATCH')
    if STAGE.exists() or STAGE.is_symlink():
        raise ValueError('Q3_STAGE_OUTPUT_ALREADY_EXISTS')
    lock = HERE / 'q3-identity-lock-v3.json'
    subprocess.run([sys.executable, str(HERE / 'create_identity_lock.py'), '--query', 'Q3',
        '--attempt-id', 'fixture-platform-group-allocation-v1-q3-004', '--dataset-root', str(a.dataset_root),
        '--build-action', a.build_action, '--expected-manifest-sha256', a.expected_manifest_sha256,
        '--root-review-action', a.root_review_action, '--root-review-report', str(a.root_review_report)],
        cwd=ROOT, check=True)
    base = ROOT / 'evidence/build/artifacts' / freeze_id['sha256']
    argv = [sys.executable, str(TEMPLATE), '--query', 'Q3', '--fixture-label',
        'platform-group-allocation-v1-q3', '--attempt-id', 'fixture-platform-group-allocation-v1-q3-004',
        '--source-root', str(SOURCE), '--dataset-root', str(a.dataset_root), '--identity-lock', str(lock),
        '--source-freeze-manifest', str(freeze_path), '--build-manifest', str(manifest_path),
        '--build-receipt', str(terminal_path), '--worker-zip', str(base / 'worker.zip'),
        '--helper-layer-zip', str(base / 'telemetry-layer.zip'), '--bootstrap', str(base / 'lambda/bootstrap/bootstrap'),
        '--telemetry-extension', str(base / 'lambda/telemetry-extension/bootstrap'),
        '--telemetry-limit-launcher', str(base / 'telemetry-limit-launcher'),
        '--verified-image-archive', str(IMAGE / 'python-amd64-v1.tar'),
        '--image-verification-receipt', str(IMAGE / 'verified-v1.json'),
        '--docker-image-tar', str(STAGE / 'fixture/input/docker-image.tar'),
        '--fixture-root', str(STAGE / 'fixture'), '--bundle-root', str(STAGE / 'bundle')]
    print(json.dumps({'command': argv, 'working_directory': str(ROOT), 'source_freeze_sha256': freeze_id['sha256'],
        'build_manifest_sha256': manifest_id['sha256'], 'build_manifest_architecture': manifest.get('architecture'),
        'build_action': a.build_action}, sort_keys=True), flush=True)
    subprocess.run(argv, cwd=ROOT, check=True)


if __name__ == '__main__':
    main()
