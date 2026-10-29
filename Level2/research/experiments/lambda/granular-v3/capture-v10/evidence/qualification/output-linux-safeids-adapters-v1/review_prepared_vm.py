"""Check actual generated local VM bytes and source/binary/resource identities."""
import sys
sys.dont_write_bytecode=True
import ast
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
WORK = ROOT / 'evidence/qualification/output-linux-renewal-safeids-v1/guest-run-r1'
EXPECTED_MANIFEST = '7fcede762eda84a2449bd3ac5cc2a113eca047140cb5d7083f4a3ab4163862f5'


def sha(p):
    h = hashlib.sha256()
    with p.open('rb') as f:
        for b in iter(lambda: f.read(1024 * 1024), b''):
            h.update(b)
    return h.hexdigest()


def main():
    manifest = WORK / 'preparation-manifest.json'
    assert not manifest.is_symlink() and sha(manifest) == EXPECTED_MANIFEST
    m = json.loads(manifest.read_bytes())
    assert m['status'] == 'PREPARED_NOT_LAUNCHED' and m['qemu_started'] is False
    assert m['aws_or_lambda_invocation'] is False
    assert m['host_disk_floor_bytes'] == 32 * 1024**3
    assert m['source_manifest_sha256'] == 'a796dff3405a03e1bb96571604716621f306135f97da89aa98d93b5a7c4b1482'
    assert m['output_build_manifest_sha256'] == '10f7ff0e40943c7f75251f1f7b6346f8276ac8f159cb836049b2d27005da97df'
    assert m['guest_limits']['nic'] == 'none' and m['guest_limits']['vcpus'] == 2
    assert m['guest_limits']['ram_bytes'] == 2 * 1024**3
    for rel, row in m['generated_files'].items():
        assert '..' not in Path(rel).parts and not Path(rel).is_absolute()
        p = WORK / rel
        assert not p.is_symlink() and p.stat().st_size == row['bytes'] and sha(p) == row['sha256']
        if p.suffix == '.sh':
            subprocess.run(['bash', '-n', str(p)], check=True)
        if p.suffix == '.py':
            ast.parse(p.read_bytes())
    for name, digest in {
        'bootstrap': '77c88b976c0a032bb0cc7386863eb18ac4a33b9ca18f08bb80f94b9791f65564',
        'telemetry-extension': '197369b9434606ae21c5221d56aa7a613d9122f45bd9ef048c6773e6e2702219',
        'telemetry-limit-launcher': '13b78ffc7cca4c437eca8d863d86effc230761a7c8f14d1d5296ddccbb9875bb',
    }.items():
        assert sha(WORK / 'bin' / name) == digest
    guard_path = ROOT / 'evidence/qualification/memory-probe/full-system-x86-v1/vm_guard.py'
    assert sha(guard_path) == 'f9e90f4c8cdfc035c4a10227dbd26f2a943fd71fe0757a6c403ef351c687d2f7'
    spec = importlib.util.spec_from_file_location('pinned_output_vm_guard_review', guard_path)
    guard = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(guard)
    guard.qmp_socket_path(WORK.resolve(), (WORK / 'qmp-path.txt').resolve())
    assert not Path(m['qmp_socket']).exists()
    config = ROOT / 'config/campaign.json'
    assert sha(config) == '68d26e8c6a005fe9054bf40c4bb4b0dccb923c082979c867f2401735563e43da'
    assert json.loads(config.read_bytes())['local_archive_cache']['min_free_bytes'] == 48 * 1024**3
    result = {'status': 'ACTUAL_LOCAL32_VM_PREPARATION_VERIFIED_NOT_LAUNCHED',
              'preparation_manifest_sha256': EXPECTED_MANIFEST,
              'generated_file_count': len(m['generated_files']), 'binary_count': 3,
              'actual_guard_socket_validation': 'PASS', 'qemu_started': False,
              'guest_local_results': True, 'minimum_free_bytes': 32 * 1024**3,
              'aws_pre_dispatch_floor_unchanged': 48 * 1024**3,
              'disk_free_bytes': shutil.disk_usage(WORK).free,
              'review_source_sha256': sha(Path(__file__))}
    assert result['disk_free_bytes'] >= 33 * 1024**3
    with (WORK / 'root-generated-review.json').open('x') as f:
        json.dump(result, f, sort_keys=True, indent=2)
        f.write('\n'); f.flush(); os.fsync(f.fileno())
    print(json.dumps(result, sort_keys=True))


if __name__ == '__main__':
    main()
