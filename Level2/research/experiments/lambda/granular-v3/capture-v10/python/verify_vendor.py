"""Verify Cargo's versioned vendored source tree against the exact lockfile."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import tomllib


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open('rb') as source:
        for block in iter(lambda: source.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def verify(root: Path) -> dict:
    root = Path(root).resolve()
    lock_paths = [root / 'Cargo.lock', root / 'crates/granular-trace/Cargo.lock']
    config_path = root / '.cargo/config.toml'
    packages_by_identity = {}
    for lock_path in lock_paths:
        lock = tomllib.loads(lock_path.read_text())
        for package in lock['package']:
            if package.get('source', '').startswith('registry+'):
                packages_by_identity[(package['name'], package['version'])] = package
    packages = list(packages_by_identity.values())
    vendor_root = root / 'vendor/registry-vendored'
    missing = []
    package_mismatches = []
    file_mismatches = []
    verified_files = 0
    for package in packages:
        directory = vendor_root / f"{package['name']}-{package['version']}"
        if not directory.is_dir():
            missing.append(f"{package['name']}@{package['version']}")
            continue
        checksum_path = directory / '.cargo-checksum.json'
        if not checksum_path.is_file():
            package_mismatches.append(f"{package['name']}@{package['version']}: missing checksum manifest")
            continue
        manifest = json.loads(checksum_path.read_text())
        if manifest.get('package') != package.get('checksum'):
            package_mismatches.append(f"{package['name']}@{package['version']}: lock package checksum mismatch")
        expected = manifest.get('files')
        if not isinstance(expected, dict):
            package_mismatches.append(f"{package['name']}@{package['version']}: invalid file checksum map")
            continue
        for relative, checksum in expected.items():
            path = directory / relative
            if not path.is_file() or sha256(path) != checksum:
                file_mismatches.append(f"{package['name']}@{package['version']}/{relative}")
            else:
                verified_files += 1
    extra_dirs = sorted(d.name for d in vendor_root.iterdir() if d.is_dir()
                        and d.name not in {f"{p['name']}-{p['version']}" for p in packages})
    config = config_path.read_text()
    config_valid = 'directory = "vendor/registry-vendored"' in config
    report = {
        'schema_version': 1,
        'cargo_lock_sha256': sha256(lock_paths[0]),
        'cargo_lock_sha256s': {str(path.relative_to(root)): sha256(path) for path in lock_paths},
        'cargo_config_sha256': sha256(config_path),
        'locked_registry_packages': len(packages),
        'verified_package_directories': len(packages) - len(missing),
        'verified_source_files': verified_files,
        'missing_packages': missing,
        'package_checksum_mismatches': package_mismatches,
        'source_file_mismatches': file_mismatches,
        'extra_vendor_directories': extra_dirs,
        'config_points_to_versioned_vendor': config_valid,
        'passed': not (missing or package_mismatches or file_mismatches or extra_dirs) and config_valid,
    }
    if not report['passed']:
        raise ValueError(json.dumps(report, sort_keys=True))
    return report


def main() -> None:
    from actions import atomic_create_json, run_action, render_journal
    import json
    root = Path(__file__).resolve().parents[1]
    report = verify(root)
    combined_lock_hash = hashlib.sha256(''.join(report['cargo_lock_sha256s'].values()).encode()).hexdigest()
    output = root / 'evidence/dependencies' / f"vendor-validation-{combined_lock_hash}.json"
    def record(_):
        atomic_create_json(output, report)
        return {'artifact_paths': [output], **report}
    receipt = run_action(root, 'verify-versioned-cargo-vendor-closure',
                         ['python3', 'python/verify_vendor.py'], record,
                         inputs=[root/'Cargo.lock', root/'crates/granular-trace/Cargo.lock',
                                 root/'.cargo/config.toml', Path(__file__)],
                         why='Verify each locked registry crate, package checksum, and vendored file byte before claiming an offline source closure.')
    render_journal(root)
    print(json.dumps({'action_id': receipt['action_id'], **receipt['result']}, sort_keys=True))


if __name__ == '__main__':
    main()
