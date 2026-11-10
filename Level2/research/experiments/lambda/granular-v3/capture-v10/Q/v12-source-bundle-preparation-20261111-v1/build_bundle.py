#!/usr/bin/env python3
"""Build a local deterministic bundle from one frozen source and build manifest.

This script reads only evidence/source/freeze.json, evidence/build/manifest.json,
and the content-addressed source objects named by that freeze. It never follows
the mutable original-path fields in the freeze.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import tarfile
import time
import uuid


ROOT = Path(__file__).resolve().parents[2]
FREEZE_PATH = Path("evidence/source/freeze.json")
BUILD_PATH = Path("evidence/build/manifest.json")
EXPECTED_FREEZE_SHA256 = "31016dbed7d5a8ae51f3a384861271a55f3be97cbf3d26b5b7946f8a51adc38b"
EXPECTED_BUILD_SHA256 = "5b5f180df38ce2dc1b493bedf9462dcdb608a8dac088b13dfe4d822096f81472"
MIN_FREE_BYTES = 51_539_607_552
CHUNK = 1024 * 1024


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def atomic_json(path: Path, value: object) -> None:
    temp = path.with_name(path.name + "." + uuid.uuid4().hex + ".tmp")
    try:
        with temp.open("x", encoding="utf-8") as f:
            json.dump(value, f, sort_keys=True, separators=(",", ":"))
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())
        os.link(temp, path)  # Atomic create: preserve any existing receipt.
    finally:
        temp.unlink(missing_ok=True)


def ensure_space(path: Path) -> int:
    free = shutil.disk_usage(path).free
    if free < MIN_FREE_BYTES:
        raise RuntimeError(f"FREE_SPACE_BELOW_GUARD:{free}<{MIN_FREE_BYTES}")
    return free


class VerifiedReader:
    def __init__(self, fileobj, expected_size: int, expected_sha: str):
        self.fileobj = fileobj
        self.expected_size = expected_size
        self.expected_sha = expected_sha
        self.count = 0
        self.digest = hashlib.sha256()

    def read(self, size: int = -1) -> bytes:
        data = self.fileobj.read(CHUNK if size is None or size < 0 else min(size, CHUNK))
        if data:
            self.count += len(data)
            self.digest.update(data)
            if self.count > self.expected_size:
                raise RuntimeError(f"OBJECT_SIZE_EXCEEDED:{self.expected_sha}")
        elif self.count != self.expected_size or self.digest.hexdigest() != self.expected_sha:
            raise RuntimeError(f"OBJECT_IDENTITY_MISMATCH:{self.expected_sha}")
        return data


def regular_file(path: Path) -> os.stat_result:
    st = path.lstat()
    if not stat.S_ISREG(st.st_mode):
        raise RuntimeError(f"NOT_REGULAR_FILE:{path}")
    return st


def open_regular_nofollow(path: Path):
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(path, flags)
    st = os.fstat(fd)
    if not stat.S_ISREG(st.st_mode):
        os.close(fd)
        raise RuntimeError(f"NOT_REGULAR_FILE:{path}")
    return os.fdopen(fd, "rb"), st


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-dir", type=Path, default=Path(__file__).resolve().parent)
    args = parser.parse_args()
    outdir = args.output_dir.resolve()
    outdir.mkdir(parents=True, exist_ok=True)
    started = {
        "status": "STARTED",
        "started_unix": int(time.time()),
        "freeze_sha256_expected": EXPECTED_FREEZE_SHA256,
        "build_sha256_expected": EXPECTED_BUILD_SHA256,
        "minimum_free_bytes": MIN_FREE_BYTES,
    }
    atomic_json(outdir / "bundle.started.json", started)
    archive_tmp = outdir / "source-evidence.tar.gz.tmp"
    try:
        free_before = ensure_space(outdir)
        freeze_file = ROOT / FREEZE_PATH
        build_file = ROOT / BUILD_PATH
        regular_file(freeze_file)
        regular_file(build_file)
        with open_regular_nofollow(freeze_file)[0] as f:
            freeze_bytes = f.read()
        with open_regular_nofollow(build_file)[0] as f:
            build_bytes = f.read()
        freeze_sha = sha256_bytes(freeze_bytes)
        build_sha = sha256_bytes(build_bytes)
        if freeze_sha != EXPECTED_FREEZE_SHA256:
            raise RuntimeError(f"FREEZE_HASH_MISMATCH:{freeze_sha}")
        if build_sha != EXPECTED_BUILD_SHA256:
            raise RuntimeError(f"BUILD_HASH_MISMATCH:{build_sha}")
        freeze = json.loads(freeze_bytes)
        build = json.loads(build_bytes)
        if build.get("source_freeze_sha256") != freeze_sha:
            raise RuntimeError("BUILD_SOURCE_FREEZE_BINDING_MISMATCH")
        artifacts = freeze.get("artifacts")
        if not isinstance(artifacts, list):
            raise RuntimeError("FREEZE_ARTIFACTS_INVALID")

        objects: dict[str, int] = {}
        for item in artifacts:
            sha = item.get("sha256")
            size = item.get("bytes")
            archived = item.get("archived_path")
            if (not isinstance(sha, str) or len(sha) != 64
                    or any(c not in "0123456789abcdef" for c in sha)
                    or archived != f"evidence/source/objects/{sha}"
                    or type(size) is not int or size < 0):
                raise RuntimeError("FREEZE_ARCHIVED_OBJECT_REFERENCE_INVALID")
            if sha in objects and objects[sha] != size:
                raise RuntimeError(f"DUPLICATE_OBJECT_SIZE_CONFLICT:{sha}")
            objects[sha] = size

        object_root = ROOT / "evidence/source/objects"
        if object_root.is_symlink() or not object_root.is_dir():
            raise RuntimeError("OBJECT_ROOT_NOT_ORDINARY_DIRECTORY")
        for sha, size in objects.items():
            source = object_root / sha
            st = regular_file(source)
            if st.st_size != size:
                raise RuntimeError(f"OBJECT_STAT_SIZE_MISMATCH:{sha}")

        members = [
            ("freeze.json", freeze_bytes, len(freeze_bytes), freeze_sha),
            ("build.json", build_bytes, len(build_bytes), build_sha),
        ]
        if archive_tmp.exists() or archive_tmp.is_symlink():
            raise RuntimeError("TEMP_ARCHIVE_ALREADY_EXISTS")
        output_entries = []
        with archive_tmp.open("xb") as raw:
            with gzip.GzipFile(filename="", mode="wb", fileobj=raw, compresslevel=1, mtime=0) as gz:
                with tarfile.open(fileobj=gz, mode="w|") as tar:
                    for name, data, size, sha in members:
                        info = tarfile.TarInfo(name)
                        info.size = size
                        info.mode = 0o644
                        info.uid = info.gid = 0
                        info.uname = info.gname = ""
                        info.mtime = 0
                        import io
                        tar.addfile(info, io.BytesIO(data))
                        output_entries.append({"archive_path": name, "bytes": size, "sha256": sha})
                    for index, (sha, size) in enumerate(sorted(objects.items()), 1):
                        ensure_space(outdir)
                        source = object_root / sha
                        regular_file(source)
                        info = tarfile.TarInfo(f"objects/{sha}")
                        info.size = size
                        info.mode = 0o644
                        info.uid = info.gid = 0
                        info.uname = info.gname = ""
                        info.mtime = 0
                        src, src_st = open_regular_nofollow(source)
                        if src_st.st_size != size:
                            src.close()
                            raise RuntimeError(f"OBJECT_STAT_SIZE_MISMATCH:{sha}")
                        with src:
                            reader = VerifiedReader(src, size, sha)
                            tar.addfile(info, reader)
                            if reader.count != size or reader.digest.hexdigest() != sha:
                                raise RuntimeError(f"OBJECT_IDENTITY_MISMATCH:{sha}")
                        output_entries.append({"archive_path": f"objects/{sha}", "bytes": size, "sha256": sha})
                        if index % 100 == 0:
                            ensure_space(outdir)
                gz.flush()
            raw.flush()
            os.fsync(raw.fileno())

        archive_size = archive_tmp.stat().st_size
        archive_hash = hashlib.sha256()
        with archive_tmp.open("rb") as f:
            while True:
                chunk = f.read(CHUNK)
                if not chunk:
                    break
                archive_hash.update(chunk)
        archive_sha = archive_hash.hexdigest()
        manifest = {
            "status": "BUILT_SOURCE_BYTES_VERIFIED_READBACK_PENDING",
            "archive": "source-evidence.tar.gz",
            "archive_bytes": archive_size,
            "archive_sha256": archive_sha,
            "freeze_sha256": freeze_sha,
            "build_sha256": build_sha,
            "artifact_rows": len(artifacts),
            "unique_objects": len(objects),
            "unique_object_bytes": sum(objects.values()),
            "members": output_entries,
        }
        os.link(archive_tmp, outdir / "source-evidence.tar.gz")
        archive_tmp.unlink()
        atomic_json(outdir / "bundle.manifest.json", manifest)
        atomic_json(outdir / "bundle.result.json", {
            "status": "BUILT_SOURCE_BYTES_VERIFIED_READBACK_PENDING",
            "archive": "source-evidence.tar.gz",
            "archive_bytes": archive_size,
            "archive_sha256": archive_sha,
            "manifest": "bundle.manifest.json",
            "free_bytes_before": free_before,
            "free_bytes_after": shutil.disk_usage(outdir).free,
        })
        return 0
    except Exception as exc:
        atomic_json(outdir / "bundle.failure.json", {
            "status": "FAILED",
            "error": f"{type(exc).__name__}:{exc}",
            "temporary_archive": archive_tmp.name if archive_tmp.exists() else None,
            "temporary_archive_bytes": archive_tmp.stat().st_size if archive_tmp.exists() else None,
        })
        raise


if __name__ == "__main__":
    raise SystemExit(main())
