"""Preserve resolved Rust crate archives and the actual Python analysis package bytes."""
from pathlib import Path
import hashlib
import importlib.metadata
import json
import platform
import sys
import time
import tomllib
import urllib.request
from actions import atomic_create, atomic_create_json, digest


def capture(root):
    root = Path(root).resolve()
    destination = root / 'evidence/dependencies'
    lock = tomllib.loads((root / 'Cargo.lock').read_text())
    cache = Path.home() / '.cargo/registry/cache/index.crates.io-1949cf8c6b5b557f'
    crates = []
    for package in lock['package']:
        if not package.get('source', '').startswith('registry+'):
            continue
        name = package['name'] + '-' + package['version'] + '.crate'
        expected = package['checksum']
        stored = destination / 'objects' / expected
        source = cache / name
        url = 'https://static.crates.io/crates/' + package['name'] + '/' + name
        if stored.exists():
            if digest(stored) != expected:
                raise ValueError('ARCHIVED_CRATE_CORRUPT:' + name)
        else:
            data = source.read_bytes() if source.exists() else urllib.request.urlopen(url, timeout=60).read()
            if hashlib.sha256(data).hexdigest() != expected:
                raise ValueError('LOCK_CHECKSUM_MISMATCH:' + name)
            atomic_create(stored, data)
        crates.append({'name': package['name'], 'version': package['version'], 'sha256': expected,
                       'bytes': stored.stat().st_size, 'path': str(stored.relative_to(root)),
                       'registry_source': package['source'], 'archive_url': url})
    distributions = []
    for distribution in sorted(importlib.metadata.distributions(), key=lambda d: d.metadata['Name'].lower()):
        files = []
        base = Path(distribution.locate_file('')).resolve()
        for entry in sorted(distribution.files or [], key=str):
            if '__pycache__' in entry.parts or str(entry).endswith('.pyc'):
                continue
            source = Path(distribution.locate_file(entry)).resolve()
            # Include only this distribution's package bytes, not arbitrary parent paths from RECORD.
            if not source.is_relative_to(base) or not source.is_file():
                continue
            sha = digest(source)
            stored = destination / 'objects' / sha
            atomic_create(stored, source.read_bytes())
            files.append({'relative_path': str(source.relative_to(base)), 'path': str(stored.relative_to(root)),
                          'sha256': sha, 'bytes': source.stat().st_size})
        distributions.append({'name': distribution.metadata['Name'], 'version': distribution.version, 'files': files})
    record = {'schema_version': 3, 'created_utc_ns': time.time_ns(), 'cargo_lock_sha256': digest(root / 'Cargo.lock'),
              'rust_registry_archives': crates, 'python': {'executable': sys.executable, 'version': sys.version,
              'platform': platform.platform(), 'distributions': distributions},
              'portability': 'Python package bytes capture the actual analysis environment; native extension binaries are platform-specific. Toolchain installation remains separately versioned.'}
    output = destination / 'index.json'
    atomic_create_json(output, record)
    return {'registry_archives': len(crates), 'python_distributions': len(distributions),
            'python_files': sum(len(d['files']) for d in distributions), 'artifact_paths': [output]}

if __name__ == '__main__':
    from actions import run_action, render_journal
    root = Path(__file__).resolve().parents[1]
    receipt = run_action(root, 'dependency-closure', sys.argv, lambda _: capture(root),
                         inputs=[root / 'Cargo.lock'], why='Archive actual resolved dependency bytes so the source closure does not depend only on mutable package caches.')
    render_journal(root)
    print(json.dumps({'action_id': receipt['action_id'], **receipt['result']}))
