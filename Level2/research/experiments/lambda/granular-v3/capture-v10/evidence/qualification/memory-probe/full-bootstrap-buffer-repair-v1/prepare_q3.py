#!/usr/bin/env python3
"""Prepare a new Q3 offline overlay; does not start QEMU."""
import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path

from ops_common import HERE, ROOT, checked_build, ident, json_object

STAGE = Path('/tmp/edinburgh-qual/buffer-repair-v1/q3-001')
PARENT = ROOT / 'evidence/qualification/memory-probe/full-system-x86-v1/run-003/offline-run.qcow2'
SEAL = ROOT / 'evidence/qualification/memory-probe/full-bootstrap-x86-v3/supplemental-derived-parent-seal-v1.json'
PARENT_SHA = '5a0a0321726472b76b64b16ec20838cf5d7410a1fbcf863e8719bbfbb831c5d7'


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--build-action', default='ad4680ad1d6d4178a51b59045710f3d0')
    p.add_argument('--expected-manifest-sha256', default='7705b0dde56eb805a37f8e07c9014cabbb58e10dce1ff9ea263bf2c59465f99a')
    a = p.parse_args()
    _, _, _, _, _, freeze_id, manifest_id, _ = checked_build(a.build_action, a.expected_manifest_sha256)
    lock = json_object(HERE / 'q3-identity-lock-v1.json')
    if lock.get('source_freeze_manifest_sha256') != freeze_id['sha256'] or lock.get('build_manifest_sha256') != manifest_id['sha256']:
        raise ValueError('Q3_IDENTITY_LOCK_DOES_NOT_BIND_EXPLICIT_CURRENT_BUILD')
    for path in (PARENT, SEAL):
        ident(path)
    if ident(PARENT)['sha256'] != PARENT_SHA:
        raise ValueError('SEALED_PARENT_DISK_SHA_MISMATCH')
    fixture_manifest = STAGE / 'fixture/preparation-manifest.json'
    bundle_manifest = STAGE / 'bundle/selected-files.sha256.json'
    fixture_id, bundle_id = ident(fixture_manifest), ident(bundle_manifest)
    fixture_data, bundle_data = json_object(fixture_manifest), json_object(bundle_manifest)
    # Both staged trees must carry the exact generation lock, preventing old fixture reuse.
    fixture_lock = STAGE / 'fixture/identity-lock.json'
    if not fixture_lock.is_file() or fixture_lock.is_symlink():
        raise ValueError('STAGED_Q3_IDENTITY_LOCK_MISSING')
    if ident(fixture_lock)['sha256'] != ident(HERE / 'q3-identity-lock-v1.json')['sha256']:
        raise ValueError('STAGED_Q3_IDENTITY_LOCK_MISMATCH')
    if not fixture_data.get('files') or not bundle_data.get('files'):
        raise ValueError('STAGED_FIXTURE_OR_BUNDLE_MANIFEST_EMPTY')
    preparer = STAGE / 'fixture/prepare_second_boot.py'
    ident(preparer)
    output = HERE / 'q3-run001-output'
    if output.exists() or output.is_symlink():
        raise ValueError('Q3_PREPARATION_OUTPUT_ALREADY_EXISTS')
    argv = [sys.executable, str(preparer), '--parent-disk', str(PARENT), '--parent-seal', str(SEAL),
        '--parent-sha256', PARENT_SHA, '--fixture-root', str(STAGE / 'fixture'),
        '--fixture-manifest-sha256', fixture_id['sha256'], '--bundle-root', str(STAGE / 'bundle'),
        '--bundle-manifest-sha256', bundle_id['sha256'], '--host-guard',
        str(ROOT / 'evidence/qualification/memory-probe/full-system-x86-v1/vm_guard.py'),
        '--work-dir', str(STAGE / 'vm'), '--output-share', str(output)]
    print(json.dumps({'command': argv, 'working_directory': str(ROOT), 'source_freeze_sha256': freeze_id['sha256'],
        'build_manifest_sha256': manifest_id['sha256'], 'parent_disk_sha256': PARENT_SHA,
        'fixture_manifest_sha256': fixture_id['sha256'], 'bundle_manifest_sha256': bundle_id['sha256']}, sort_keys=True), flush=True)
    subprocess.run(argv, cwd=ROOT, check=True)


if __name__ == '__main__':
    main()
