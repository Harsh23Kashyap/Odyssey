"""Bounded preservation of partial Phase B fixture scratch files."""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
import stat


def copy_failure_files(sources, output: Path, *, max_bytes: int = 96 * 1024 * 1024,
                       max_files: int = 4096) -> list[dict]:
    if type(max_bytes) is not int or max_bytes < 0 or type(max_files) is not int or max_files < 1:
        raise ValueError("PRESERVE_LIMIT_INVALID")
    output = Path(output)
    if output.exists() and (output.is_symlink() or not output.is_dir()):
        raise ValueError("PRESERVE_OUTPUT_INVALID")
    entries = []
    seen = set()
    total = 0
    for label, source in sources:
        source = Path(source)
        if not source.exists():
            continue
        if source.is_symlink() or not source.is_dir():
            raise ValueError("PRESERVE_SOURCE_NOT_DIRECTORY")
        for base, dirs, files in os.walk(source, topdown=True, followlinks=False):
            base_path = Path(base)
            for dirname in list(dirs):
                child = base_path / dirname
                if child.is_symlink():
                    raise ValueError("PRESERVE_SYMLINK_DIRECTORY")
            for filename in files:
                original = base_path / filename
                info = original.lstat()
                if stat.S_ISLNK(info.st_mode):
                    raise ValueError("PRESERVE_SYMLINK_FILE")
                if not stat.S_ISREG(info.st_mode):
                    raise ValueError("PRESERVE_NONREGULAR_FILE")
                relative = Path(label) / original.relative_to(source)
                if relative in seen:
                    raise ValueError("PRESERVE_DUPLICATE_RELATIVE_PATH")
                seen.add(relative)
                total += info.st_size
                if total > max_bytes or len(entries) >= max_files:
                    raise ValueError("PRESERVE_BOUNDED_CAP_EXCEEDED")
                entries.append((original, relative, info.st_size))
    output.mkdir(parents=True, exist_ok=True)
    result = []
    for original, relative, size in entries:
        destination = output / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        if destination.exists() or destination.is_symlink():
            raise ValueError("PRESERVE_DESTINATION_EXISTS")
        digest = hashlib.sha256()
        written = 0
        with original.open("rb") as src, destination.open("xb") as dst:
            while True:
                block = src.read(1024 * 1024)
                if not block:
                    break
                dst.write(block)
                digest.update(block)
                written += len(block)
            dst.flush()
            os.fsync(dst.fileno())
        if written != size:
            raise ValueError("PRESERVE_SOURCE_CHANGED_DURING_COPY")
        result.append({"path": str(relative), "bytes": written, "sha256": digest.hexdigest()})
    return result
