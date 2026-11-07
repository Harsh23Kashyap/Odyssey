#!/usr/bin/env python3
"""Create a deterministic, byte-audited closure for the active NumPy 2.4.4."""
from __future__ import annotations

import argparse
import gzip
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile

CAP = Path(__file__).resolve().parents[2]
HOME_BREW = Path('/opt/homebrew')
SITE = HOME_BREW / 'lib/python3.14/site-packages'
EXPECTED_VERSION = '2.4.4'
ALLOWED_NON_SYSTEM_DYLIBS = {
    'libopenblas.0.dylib', 'libgfortran.5.dylib', 'libomp.dylib',
    'libquadmath.0.dylib', 'libgcc_s.1.1.dylib',
}
MAX_MEMBERS = 4096
MAX_RAW_BYTES = 128 * 1024 * 1024
MAX_DESCRIPTOR_BYTES = 64 * 1024
FREE_FLOOR = 48 * 1024**3
FREE_MARGIN = 64 * 1024**2
OUTPUT_REL = Path('Q/controller-numpy-closure-v2/package-v2')


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def canonical(value) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False) + '\n').encode()


def required_headroom_bytes(compressed_archive_bytes: int, manifest_bytes: int) -> int:
    if compressed_archive_bytes < 0 or manifest_bytes < 0:
        raise ValueError('NEGATIVE_OUTPUT_SIZE')
    return FREE_FLOOR + FREE_MARGIN + compressed_archive_bytes + manifest_bytes + MAX_DESCRIPTOR_BYTES


def tool(*argv: str) -> str:
    result = subprocess.run(argv, check=True, capture_output=True, text=True)
    return result.stdout


def current_roots() -> tuple[Path, Path, Path | None]:
    import numpy
    dist = importlib.metadata.distribution('numpy')
    if numpy.__version__ != EXPECTED_VERSION or dist.version != EXPECTED_VERSION:
        raise ValueError('NUMPY_VERSION_DRIFT')
    # Preserve the active site-packages path itself so symlink entries at the
    # import root are recorded alongside the resolved Cellar payloads.
    package = Path(numpy.__file__).parent
    metadata = Path(dist._path)
    expected_package = (SITE / 'numpy').resolve()
    # Homebrew's import package resolves into Cellar, while pip/Homebrew's
    # active dist-info directory is a separate site-packages overlay.
    expected_metadata = (SITE / 'numpy-2.4.4.dist-info').resolve()
    if package.resolve() != expected_package or metadata.resolve() != expected_metadata:
        raise ValueError('NUMPY_ORIGIN_DRIFT')
    libs = SITE / 'numpy.libs'
    return SITE / 'numpy', SITE / 'numpy-2.4.4.dist-info', libs if libs.exists() else None


class Inventory:
    def __init__(self):
        self.members: dict[str, dict] = {}
        self.symlink_rows: dict[str, dict] = {}
        self.loader_rows: list[dict] = []
        self.system_deps: set[str] = set()
        self.binary_sources: set[Path] = set()
        self.dependency_sources: set[Path] = set()

    def archive_path(self, source: Path) -> str:
        resolved = source.resolve(strict=True)
        if not resolved.is_relative_to(HOME_BREW):
            raise ValueError('SOURCE_ESCAPES_HOMEBREW')
        return resolved.relative_to(Path('/')).as_posix()

    def add_directory(self, source: Path, arc: str | None = None) -> None:
        source = source.absolute()
        if source.is_symlink():
            self.add_symlink(source, arc)
            target = source.resolve(strict=True)
            self.add_tree(target, self.archive_path(target))
            return
        if not source.is_dir():
            raise ValueError('EXPECTED_DIRECTORY:' + str(source))
        arc = arc or self.archive_path(source)
        self._insert({'path': arc, 'type': 'directory', 'bytes': 0,
                      'mode': stat.S_IMODE(source.stat().st_mode), 'source_path': str(source.resolve())}, None)
        self.add_parent_directories(source)
        for child in sorted(source.iterdir(), key=lambda p: p.name):
            child_arc = f'{arc}/{child.name}'
            if child.is_symlink():
                self.add_symlink(child, child_arc)
                target = child.resolve(strict=True)
                if target.is_dir():
                    self.add_tree(target, self.archive_path(target))
                else:
                    self.add_file(target, self.archive_path(target))
            elif child.is_dir():
                self.add_directory(child, child_arc)
            elif child.is_file():
                self.add_file(child, child_arc)
            else:
                raise ValueError('UNSUPPORTED_PACKAGE_ENTRY:' + str(child))

    def add_tree(self, source: Path, arc: str) -> None:
        if source.is_symlink():
            self.add_symlink(source, arc)
            target = source.resolve(strict=True)
            if target.is_dir():
                self.add_tree(target, self.archive_path(target))
            else:
                self.add_file(target, self.archive_path(target))
        elif source.is_dir():
            self.add_directory(source, arc)
        elif source.is_file():
            self.add_file(source, arc)
        else:
            raise ValueError('MISSING_DEPENDENCY:' + str(source))

    def add_symlink(self, source: Path, arc: str | None = None) -> None:
        target_text = os.readlink(source)
        if Path(target_text).is_absolute():
            raise ValueError('ABSOLUTE_SYMLINK_TARGET:' + str(source))
        resolved = source.resolve(strict=True)
        if not resolved.is_relative_to(HOME_BREW):
            raise ValueError('SYMLINK_ESCAPES_HOMEBREW')
        arc = arc or source.absolute().relative_to(Path('/')).as_posix()
        row = {'path': arc, 'type': 'symlink', 'bytes': 0,
               'mode': stat.S_IMODE(source.lstat().st_mode), 'source_path': str(source),
               'link_target': target_text, 'resolved_source_path': str(resolved)}
        self._insert(row, None)
        self.symlink_rows[arc] = row

    def add_file(self, source: Path, arc: str | None = None) -> None:
        if source.is_symlink():
            self.add_symlink(source, arc)
            target = source.resolve(strict=True)
            if target.is_dir():
                self.add_tree(target, self.archive_path(target))
            else:
                self.add_file(target, self.archive_path(target))
            return
        resolved = source.resolve(strict=True)
        if not resolved.is_relative_to(HOME_BREW):
            raise ValueError('FILE_ESCAPES_HOMEBREW')
        arc = arc or self.archive_path(resolved)
        data = resolved.read_bytes()
        row = {'path': arc, 'type': 'file', 'bytes': len(data), 'sha256': sha(data),
               'mode': stat.S_IMODE(resolved.stat().st_mode), 'source_path': str(resolved)}
        self._insert(row, data)
        self.add_parent_directories(resolved)

    def add_parent_directories(self, source: Path) -> None:
        """Include physical parent directory entries beneath /opt/homebrew."""
        source = source.resolve(strict=True)
        parents = list(reversed(source.parents))
        for parent in parents:
            if parent == Path('/'):
                continue
            if parent != HOME_BREW and not parent.is_relative_to(HOME_BREW):
                continue
            arc = parent.relative_to(Path('/')).as_posix()
            if arc not in self.members:
                self._insert({'path': arc, 'type': 'directory', 'bytes': 0,
                              'mode': stat.S_IMODE(parent.stat().st_mode),
                              'source_path': str(parent)}, None)

    def _insert(self, row: dict, data: bytes | None) -> None:
        old = self.members.get(row['path'])
        if old is not None:
            old_public = {k: v for k, v in old.items() if k != '_data'}
            new_public = {k: v for k, v in row.items() if k != '_data'}
            if old_public != new_public:
                raise ValueError('ARCHIVE_PATH_COLLISION:' + row['path'])
            return
        self.members[row['path']] = row
        row['_data'] = data

    def _resolve_install_name(self, name: str, loader: Path, rpaths: list[str]) -> Path:
        candidates = []
        if name.startswith('/'):
            candidates.append(Path(name))
        elif name.startswith('@loader_path/'):
            candidates.append(loader.parent / name[len('@loader_path/'):])
        elif name.startswith('@rpath/'):
            suffix = name[len('@rpath/'):]
            for rpath in rpaths:
                expanded = rpath.replace('@loader_path', str(loader.parent))
                if expanded.startswith('@executable_path'):
                    continue
                candidates.append(Path(expanded) / suffix)
        elif name.startswith('@executable_path/'):
            return None
        else:
            raise ValueError('UNSUPPORTED_DYLIB_INSTALL_NAME:' + name)
        for candidate in candidates:
            if candidate.exists():
                resolved = candidate.resolve(strict=True)
                if not resolved.is_relative_to(HOME_BREW):
                    raise ValueError('DYLIB_DEPENDENCY_ESCAPES_HOMEBREW:' + name)
                return candidate
        raise ValueError('DYLIB_DEPENDENCY_UNRESOLVED:' + name + ':' + str(loader))

    def inspect_binary(self, binary: Path) -> None:
        binary = binary.resolve(strict=True)
        if binary in self.binary_sources:
            return
        self.binary_sources.add(binary)
        load = tool('otool', '-L', str(binary)).splitlines()[1:]
        names = [line.strip().split(' (compatibility version', 1)[0] for line in load if line.strip()]
        lc = tool('otool', '-l', str(binary)).splitlines()
        rpaths = []
        for i, line in enumerate(lc):
            if line.strip() == 'cmd LC_RPATH' and i + 2 < len(lc):
                match = re.search(r'path (.+?) \(offset', lc[i + 2].strip())
                if match:
                    rpaths.append(match.group(1))
        deps = []
        for name in names:
            if name.startswith(('/usr/lib/', '/System/Library/')):
                self.system_deps.add(name)
                deps.append({'install_name': name, 'status': 'EXTERNAL_MACOS_SYSTEM_LIBRARY'})
                continue
            path = self._resolve_install_name(name, binary, rpaths)
            basename = path.name
            if basename not in ALLOWED_NON_SYSTEM_DYLIBS:
                raise ValueError('UNREVIEWED_NON_SYSTEM_DYLIB:' + name)
            resolved = path.resolve(strict=True)
            self.dependency_sources.add(resolved)
            self.add_symlink_chain(path)
            self.add_file(resolved)
            deps.append({'install_name': name, 'source_path': str(path),
                         'resolved_source_path': str(resolved),
                         'archive_path': self.archive_path(resolved),
                         'sha256': sha(resolved.read_bytes()), 'bytes': resolved.stat().st_size})
            self.inspect_binary(resolved)
        self.loader_rows.append({'binary': str(binary), 'archive_path': self.archive_path(binary),
                                 'sha256': sha(binary.read_bytes()), 'load_commands': deps,
                                 'rpaths': rpaths})

    def add_symlink_chain(self, path: Path) -> None:
        cur = Path('/')
        for part in path.parts[1:]:
            cur = cur / part
            if cur.is_symlink():
                self.add_symlink(cur)

    def verify_sources_unchanged(self) -> None:
        for row in self.members.values():
            source = Path(row['source_path'])
            if row['type'] == 'symlink':
                if not source.is_symlink() or os.readlink(source) != row['link_target']:
                    raise ValueError('SOURCE_SYMLINK_CHANGED:' + str(source))
                if str(source.resolve(strict=True)) != row['resolved_source_path']:
                    raise ValueError('SOURCE_SYMLINK_RESOLUTION_CHANGED:' + str(source))
            elif row['type'] == 'file':
                data = source.read_bytes()
                if len(data) != row['bytes'] or sha(data) != row['sha256']:
                    raise ValueError('SOURCE_FILE_CHANGED:' + str(source))

    def build(self, output_dir: Path) -> dict:
        package, dist_info, libs = current_roots()
        runtime_ref_path = CAP / 'Q/controller-runtime-v1/result-v1.json'
        runtime_ref_raw = runtime_ref_path.read_bytes()
        runtime_result = json.loads(runtime_ref_raw)
        runtime_numpy = runtime_result.get('packages', {}).get('numpy', {})
        import numpy
        if runtime_numpy.get('version') != EXPECTED_VERSION or runtime_numpy.get('path') != numpy.__file__:
            raise ValueError('CONTROLLER_RUNTIME_NUMPY_BINDING')
        runtime_ref = {'path': str(runtime_ref_path.relative_to(CAP)),
                       'bytes': len(runtime_ref_raw), 'sha256': sha(runtime_ref_raw)}
        self.add_tree(package, 'opt/homebrew/lib/python3.14/site-packages/numpy')
        self.add_tree(dist_info, 'opt/homebrew/lib/python3.14/site-packages/numpy-2.4.4.dist-info')
        if libs is not None:
            self.add_tree(libs, 'opt/homebrew/lib/python3.14/site-packages/numpy.libs')
        binaries = sorted({Path(r['source_path']).resolve() for r in self.members.values()
                           if r['type'] == 'file' and r['path'].endswith(('.so', '.dylib'))})
        for binary in binaries:
            self.inspect_binary(binary)
        raw_bytes = sum(r['bytes'] for r in self.members.values() if r['type'] == 'file')
        if raw_bytes > MAX_RAW_BYTES or len(self.members) > MAX_MEMBERS:
            raise ValueError('NUMPY_CLOSURE_BOUNDS_EXCEEDED')
        manifest = {
            'schema': 'controller-numpy-byte-closure-manifest-v2',
            'status': 'NUMPY_2_4_4_EXACT_FILES_AND_IMPORT_SYMLINKS_AUDITED_NOT_REMOTE',
            'python_version': sys.version,
            'numpy_version': EXPECTED_VERSION,
            'distribution': 'Homebrew NumPy 2.4.4 for Python 3.14 / Darwin arm64',
            'controller_runtime_result_ref': runtime_ref,
            'roots': [str(package), str(dist_info)] + ([str(libs)] if libs else []),
            'numpy.libs_present': libs is not None,
            'member_count': len(self.members), 'raw_bytes': raw_bytes,
            'system_library_boundary': sorted(self.system_deps),
            'members': [{k: v for k, v in r.items() if k != '_data'}
                        for _, r in sorted(self.members.items())],
            'symlink_resolution': [self.symlink_rows[k] for k in sorted(self.symlink_rows)],
            'dynamic_loader_audit': sorted(self.loader_rows, key=lambda x: x['archive_path']),
        }
        manifest_raw = canonical(manifest)
        counted_archive_bytes, counted_archive_sha = count_deterministic_archive(
            list(self.members.values()), manifest_raw)
        required_free = required_headroom_bytes(counted_archive_bytes, len(manifest_raw))
        free = shutil.disk_usage(CAP).free
        if free < required_free:
            raise ValueError(f'NUMPY_CLOSURE_HEADROOM:{free}<{required_free}')
        if output_dir.exists():
            raise ValueError('OUTPUT_ALREADY_EXISTS')
        output_dir.mkdir(parents=True)
        manifest_path = output_dir / 'member-manifest-v2.json'
        manifest_path.write_bytes(manifest_raw)
        archive_path = output_dir / 'numpy-2.4.4-closure-v2.tar.gz'
        fd, tmp_name = tempfile.mkstemp(prefix='.numpy-closure-', suffix='.tmp', dir=output_dir)
        os.close(fd)
        tmp_path = Path(tmp_name)
        try:
            with tmp_path.open('wb') as raw:
                write_deterministic_archive(raw, list(self.members.values()), manifest_raw)
                raw.flush(); os.fsync(raw.fileno())
            written_archive = tmp_path.read_bytes()
            if len(written_archive) != counted_archive_bytes or sha(written_archive) != counted_archive_sha:
                raise ValueError('COUNTED_ARCHIVE_OUTPUT_MISMATCH')
            self.verify_sources_unchanged()
            verify_archive(tmp_path, self.members, manifest_raw)
            tmp_path.replace(archive_path)
        except BaseException:
            # Keep the started action and partial output for honest recovery; do not retry or remove it.
            raise
        archive_raw = archive_path.read_bytes()
        descriptor = {
            'schema': 'controller-numpy-byte-closure-descriptor-v2',
            'status': 'LOCAL_NUMPY_BYTES_AND_NON_SYSTEM_DYLIBS_VERIFIED_NOT_REMOTE',
            'archive': {'path': str(archive_path.relative_to(CAP)), 'bytes': len(archive_raw), 'sha256': sha(archive_raw)},
            'manifest': {'path': str(manifest_path.relative_to(CAP)), 'bytes': len(manifest_raw), 'sha256': sha(manifest_raw)},
            'builder': {'path': str(Path(__file__).relative_to(CAP)), 'bytes': Path(__file__).stat().st_size,
                        'sha256': sha(Path(__file__).read_bytes())},
            'controller_runtime_result_ref': runtime_ref,
            'member_count': len(self.members), 'raw_bytes': raw_bytes,
            'system_library_boundary': sorted(self.system_deps),
            'remote_preservation': False, 'campaign_admission': False,
            'deployment_authorized': False, 'lambda_invoked': False,
            'free_bytes_before': free, 'free_floor_bytes': FREE_FLOOR,
            'free_margin_bytes_required': FREE_MARGIN,
            'free_bytes_after': shutil.disk_usage(CAP).free,
        }
        descriptor_path = output_dir / 'package-descriptor-v2.json'
        descriptor_raw = canonical(descriptor)
        if len(descriptor_raw) > MAX_DESCRIPTOR_BYTES:
            raise ValueError('NUMPY_DESCRIPTOR_BOUND_EXCEEDED')
        descriptor_path.write_bytes(descriptor_raw)
        return descriptor


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--output-dir', default=str(CAP / OUTPUT_REL))
    args = parser.parse_args()
    out = Path(args.output_dir).resolve()
    if not out.is_relative_to(CAP):
        raise ValueError('OUTPUT_ESCAPES_CAPTURE_ROOT')
    descriptor = Inventory().build(out)
    print(json.dumps(descriptor, sort_keys=True))
    return 0


def write_deterministic_archive(raw, members: list[dict], manifest_raw: bytes) -> None:
    """Write normalized tar/gzip bytes; all file bodies come from audited rows."""
    import io
    with gzip.GzipFile(filename='', mode='wb', fileobj=raw, mtime=0, compresslevel=9) as gz:
        with tarfile.open(fileobj=gz, mode='w|', format=tarfile.PAX_FORMAT) as tar:
            for row in sorted(members, key=lambda r: r['path']):
                info = tarfile.TarInfo(row['path'])
                info.uid = info.gid = 0; info.uname = info.gname = ''; info.mtime = 0
                info.mode = row['mode']
                if row['type'] == 'directory':
                    info.type = tarfile.DIRTYPE; info.size = 0; tar.addfile(info)
                elif row['type'] == 'symlink':
                    info.type = tarfile.SYMTYPE; info.linkname = row['link_target']; info.size = 0; tar.addfile(info)
                else:
                    data = row['_data']
                    info.type = tarfile.REGTYPE; info.size = len(data); tar.addfile(info, io.BytesIO(data))
            info = tarfile.TarInfo('closure-member-manifest.json')
            info.uid = info.gid = 0; info.uname = info.gname = ''; info.mtime = 0
            info.mode = 0o644; info.size = len(manifest_raw)
            tar.addfile(info, io.BytesIO(manifest_raw))


class CountingHashSink:
    """Hash/count output bytes without retaining or writing the archive."""
    def __init__(self):
        self.count = 0
        self._hash = hashlib.sha256()

    def write(self, data: bytes) -> int:
        self.count += len(data)
        self._hash.update(data)
        return len(data)

    def flush(self) -> None:
        return None

    def tell(self) -> int:
        return self.count

    @property
    def hexdigest(self) -> str:
        return self._hash.hexdigest()


def count_deterministic_archive(members: list[dict], manifest_raw: bytes) -> tuple[int, str]:
    sink = CountingHashSink()
    write_deterministic_archive(sink, members, manifest_raw)
    return sink.count, sink.hexdigest


def verify_archive(path: Path, members: dict[str, dict], manifest_raw: bytes) -> None:
    expected = {**members, 'closure-member-manifest.json': {
        'type': 'file', 'bytes': len(manifest_raw), 'sha256': sha(manifest_raw)}}
    seen = set()
    with tarfile.open(path, mode='r:gz') as tar:
        for info in tar:
            if info.name in seen or info.name not in expected:
                raise ValueError('ARCHIVE_MEMBER_SET_DRIFT:' + info.name)
            seen.add(info.name)
            row = expected[info.name]
            if row['type'] == 'directory':
                if not info.isdir(): raise ValueError('ARCHIVE_TYPE_DRIFT:' + info.name)
            elif row['type'] == 'symlink':
                if not info.issym() or info.linkname != row['link_target']:
                    raise ValueError('ARCHIVE_LINK_DRIFT:' + info.name)
            else:
                if not info.isfile() or info.size != row['bytes']:
                    raise ValueError('ARCHIVE_FILE_SHAPE_DRIFT:' + info.name)
                stream = tar.extractfile(info)
                body = stream.read()
                if len(body) != row['bytes'] or sha(body) != row['sha256']:
                    raise ValueError('ARCHIVE_FILE_HASH_DRIFT:' + info.name)
    if seen != set(expected):
        raise ValueError('ARCHIVE_MEMBER_MISSING')


if __name__ == '__main__':
    raise SystemExit(main())


