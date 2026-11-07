#!/usr/bin/env python3
"""Inventory exact duplicate historical files and guard a one-target APFS COW pilot.

Default behavior writes a read-only plan. Applying requires a separate root review
that pins the exact plan hash and one exact target; this script never batch-applies.
"""
from __future__ import annotations

import argparse
import ctypes
import errno
import hashlib
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import time


SCHEMA = "apfs-cow-clone-plan-v1"
GROUPS = {
    "2594d40a7e61df6d1c670e66086ba75036fd72ddfc55631458879770360c37a5": 68_482_560,
    "06a74447090a4b0481ce0d33e2489041d75dfc190de1ce5b69f3badfe7cc677a": 68_487_136,
    "e0170232cbff75ccb5158f924b1d57e9e32aeb963925832e673f300fd9ed5492": 68_483_008,
}
SCAN_ROOTS = ("evidence/qualification", "evidence/build", "target")
FORBIDDEN_COMPONENTS = {"reserve", "sealed-reserve", "sealed"}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb", buffering=0) as f:
        while True:
            chunk = f.read(1024 * 1024)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def xattr_fingerprint(path: Path) -> list[dict[str, str]]:
    if sys.platform != "darwin":
        raise RuntimeError("xattr inspection is only implemented for the macOS host")
    libc = ctypes.CDLL(None, use_errno=True)
    listxattr = libc.listxattr
    listxattr.argtypes = [ctypes.c_char_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.c_int]
    listxattr.restype = ctypes.c_ssize_t
    getxattr = libc.getxattr
    getxattr.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.c_uint32, ctypes.c_int]
    getxattr.restype = ctypes.c_ssize_t
    path_b = os.fsencode(path)
    # XATTR_NOFOLLOW=0x0001 ensures this helper never dereferences a link.
    names_size = listxattr(path_b, None, 0, 0x0001)
    if names_size < 0:
        err = ctypes.get_errno()
        raise OSError(err, os.strerror(err), str(path))
    names_buf = ctypes.create_string_buffer(names_size)
    if names_size and listxattr(path_b, names_buf, names_size, 0x0001) != names_size:
        err = ctypes.get_errno()
        raise OSError(err or errno.EIO, os.strerror(err or errno.EIO), str(path))
    names = sorted(x.decode("utf-8", "surrogateescape") for x in names_buf.raw.split(b"\0") if x)
    out = []
    for name in names:
        name_b = name.encode("utf-8", "surrogateescape")
        value_size = getxattr(path_b, name_b, None, 0, 0, 0x0001)
        if value_size < 0:
            err = ctypes.get_errno()
            raise OSError(err, os.strerror(err), f"{path}:{name}")
        value_buf = ctypes.create_string_buffer(value_size)
        if value_size and getxattr(path_b, name_b, value_buf, value_size, 0, 0x0001) != value_size:
            err = ctypes.get_errno()
            raise OSError(err or errno.EIO, os.strerror(err or errno.EIO), f"{path}:{name}")
        value = value_buf.raw[:value_size]
        out.append({"name": name, "bytes": len(value), "sha256": hashlib.sha256(value).hexdigest()})
    return out


def stat_row(root: Path, path: Path) -> dict:
    st = path.lstat()
    if not stat.S_ISREG(st.st_mode):
        raise RuntimeError(f"not an ordinary regular file: {path}")
    return {
        "path": path.relative_to(root).as_posix(),
        "bytes": st.st_size,
        "mode": stat.S_IMODE(st.st_mode),
        "uid": st.st_uid,
        "gid": st.st_gid,
        "mtime_ns": st.st_mtime_ns,
        "nlink": st.st_nlink,
        "device": st.st_dev,
        "inode": st.st_ino,
        "xattrs": xattr_fingerprint(path),
    }


def ensure_lexical_regular(root: Path, rel: str) -> Path:
    parts = Path(rel).parts
    if not parts or Path(rel).is_absolute() or any(p in {"", ".", ".."} for p in parts):
        raise RuntimeError(f"unsafe relative path: {rel!r}")
    if any(p.casefold() in FORBIDDEN_COMPONENTS for p in parts):
        raise RuntimeError(f"reserved path component: {rel}")
    current = root
    for part in parts:
        current = current / part
        st = current.lstat()
        if stat.S_ISLNK(st.st_mode):
            raise RuntimeError(f"symlink path component: {current}")
    if not stat.S_ISREG(current.lstat().st_mode):
        raise RuntimeError(f"not an ordinary file: {rel}")
    resolved = current.resolve(strict=True)
    if root not in resolved.parents:
        raise RuntimeError(f"path escapes project root: {rel}")
    return current


def protected_current_native(root: Path) -> tuple[set[str], set[str]]:
    manifest_path = ensure_lexical_regular(root, "evidence/build/manifest.json")
    data = json.loads(manifest_path.read_text())
    hashes = set()
    for key in ("package_sha256", "bootstrap_sha256", "extension_sha256", "launcher_sha256", "telemetry_layer_sha256"):
        value = data.get(key)
        if not isinstance(value, str) or len(value) != 64:
            raise RuntimeError(f"current build manifest lacks a valid {key}")
        hashes.add(value)
    paths = set()
    for key in ("worker_package_path", "telemetry_layer_path"):
        value = data.get(key)
        if isinstance(value, str) and not Path(value).is_absolute():
            paths.add(Path(value).as_posix())
    lambda_dir = data.get("lambda_dir")
    if isinstance(lambda_dir, str) and not Path(lambda_dir).is_absolute():
        paths.add((Path(lambda_dir) / "bootstrap").as_posix())
    ext = data.get("extension_payload_install_path")
    if isinstance(ext, str) and not Path(ext).is_absolute():
        paths.add(Path(ext).as_posix())
    return hashes, paths


def collect_plan(root: Path) -> dict:
    protected_hashes, protected_paths = protected_current_native(root)
    candidates: dict[str, list[str]] = {digest: [] for digest in GROUPS}
    for scan_rel in SCAN_ROOTS:
        scan = root / scan_rel
        if not scan.exists():
            continue
        for dirpath, dirnames, filenames in os.walk(scan, followlinks=False):
            dirnames[:] = sorted(d for d in dirnames if d.casefold() not in FORBIDDEN_COMPONENTS)
            for filename in filenames:
                p = Path(dirpath) / filename
                try:
                    st = p.lstat()
                    if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1:
                        continue
                    if p.relative_to(root).as_posix() in protected_paths or st.st_size not in set(GROUPS.values()):
                        continue
                    digest = sha256_file(p)
                    if digest in GROUPS and st.st_size == GROUPS[digest] and digest not in protected_hashes:
                        candidates[digest].append(p.relative_to(root).as_posix())
                except (OSError, RuntimeError):
                    continue

    groups = []
    total = 0
    for digest, expected_bytes in GROUPS.items():
        rels = sorted(set(candidates[digest]))
        if len(rels) < 2:
            continue
        metadata_classes: dict[tuple, list[tuple[str, dict]]] = {}
        for rel in rels[1:]:
            path = ensure_lexical_regular(root, rel)
            row = stat_row(root, path)
            if row["nlink"] != 1:
                raise RuntimeError(f"hard-linked target is not eligible: {rel}")
            if sha256_file(path) != digest:
                raise RuntimeError(f"target changed during scan: {rel}")
            # mtime may differ and is restored per target. Keep other file
            # metadata in its own compatibility class so no xattrs are lost.
            key = (row["bytes"], row["mode"], row["uid"], row["gid"], json.dumps(row["xattrs"], sort_keys=True))
            metadata_classes.setdefault(key, []).append((rel, row))
        # Include the first sorted candidate in its class too.
        first_path = ensure_lexical_regular(root, rels[0])
        first_row = stat_row(root, first_path)
        first_key = (first_row["bytes"], first_row["mode"], first_row["uid"], first_row["gid"], json.dumps(first_row["xattrs"], sort_keys=True))
        metadata_classes.setdefault(first_key, []).append((rels[0], first_row))
        for class_key, members in sorted(metadata_classes.items(), key=lambda item: (-len(item[1]), item[1][0][0])):
            if len(members) < 2:
                continue
            members.sort(key=lambda item: item[0])
            source_rel, source_row = members[0]
            targets = [{**row, "sha256": digest} for _, row in members[1:]]
            group_bytes = expected_bytes
            total += group_bytes * len(targets)
            groups.append({
                "sha256": digest,
                "bytes_each": group_bytes,
                "source": {**source_row, "sha256": digest},
                "targets": targets,
                "logical_redundant_bytes": group_bytes * len(targets),
            })
    return {
        "schema": SCHEMA,
        "status": "READ_ONLY_PLAN_ONLY_NOT_APPLIED",
        "created_utc_epoch_seconds": int(time.time()),
        "project_root": str(root),
        "scan_roots": list(SCAN_ROOTS),
        "current_native_protection": {
            "build_manifest": "evidence/build/manifest.json",
            "protected_sha256_values": sorted(protected_hashes),
            "protected_paths": sorted(protected_paths),
        },
        "clonefile_available": hasattr(ctypes.CDLL(None), "clonefile"),
        "free_bytes_before": os.statvfs(root).f_bavail * os.statvfs(root).f_frsize,
        "groups": sorted(groups, key=lambda g: (g["sha256"], g["source"]["path"])),
        "potential_logical_redundant_bytes": total,
        "apply_performed": False,
    }


def lsof_open(path: Path) -> bool:
    result = subprocess.run(["lsof", "-t", str(path)], capture_output=True, text=True, check=False)
    if result.returncode not in (0, 1):
        raise RuntimeError(f"cannot establish no-open-writer state for {path}: {result.stderr.strip()}")
    return bool(result.stdout.strip())


def apply_one(root: Path, plan_path: Path, review_path: Path, target_rel: str, receipt_dir: Path) -> dict:
    if sys.platform != "darwin":
        raise RuntimeError("APFS clone pilot is available only on macOS")
    plan_bytes = plan_path.read_bytes()
    plan_sha = hashlib.sha256(plan_bytes).hexdigest()
    plan = json.loads(plan_bytes)
    review = json.loads(review_path.read_text())
    if review.get("schema") != "apfs-cow-clone-root-review-v1" or review.get("status") != "ROOT_REVIEWED_APFS_COW_CLONE_PLAN":
        raise RuntimeError("root review has wrong schema/status")
    if review.get("plan_sha256") != plan_sha or review.get("target_rel") != target_rel:
        raise RuntimeError("root review does not bind this plan and one exact target")
    if plan.get("status") != "READ_ONLY_PLAN_ONLY_NOT_APPLIED" or plan.get("apply_performed") is not False:
        raise RuntimeError("plan is not an unapplied read-only plan")
    match = None
    source = None
    for group in plan.get("groups", []):
        for target in group.get("targets", []):
            if target.get("path") == target_rel:
                match, source = (group, target), group["source"]
                break
        if match:
            break
    if match is None:
        raise RuntimeError("target is absent from reviewed plan")
    group, target = match
    if review.get("source_rel") != group["source"]["path"] or review.get("target_sha256") != group["sha256"]:
        raise RuntimeError("root review does not bind this exact source and payload hash")
    src = ensure_lexical_regular(root, source["path"])
    dst = ensure_lexical_regular(root, target["path"])
    expected = group["sha256"]
    for path, row in ((src, source), (dst, target)):
        now = stat_row(root, path)
        if now["nlink"] != 1 or sha256_file(path) != expected:
            raise RuntimeError(f"source/target changed since plan: {path}")
        for k in ("bytes", "mode", "uid", "gid", "mtime_ns", "xattrs", "device", "inode"):
            if now[k] != row[k]:
                raise RuntimeError(f"source/target stat drift at {path}: {k}")
        if lsof_open(path):
            raise RuntimeError(f"file is open; cannot prove no active writer: {path}")

    clonefile = ctypes.CDLL(None, use_errno=True).clonefile
    clonefile.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint32]
    clonefile.restype = ctypes.c_int
    temp = dst.with_name(f".{dst.name}.cow-{os.getpid()}.tmp")
    if temp.exists() or temp.is_symlink():
        raise RuntimeError("temporary clone path already exists")
    receipt_dir.mkdir(parents=True, exist_ok=False)
    before_free = os.statvfs(root).f_bavail * os.statvfs(root).f_frsize
    started = {
        "schema": "apfs-cow-clone-pilot-started-v1",
        "status": "STARTED",
        "plan_sha256": plan_sha,
        "review_sha256": sha256_file(review_path),
        "source_rel": source["path"],
        "target_rel": target_rel,
        "target_sha256": expected,
        "target_bytes": target["bytes"],
        "free_bytes_before": before_free,
        "started_utc_epoch_seconds": int(time.time()),
    }
    write_receipt(receipt_dir / "started.json", started)
    rc = clonefile(os.fsencode(src), os.fsencode(temp), 0)
    if rc != 0:
        err = ctypes.get_errno()
        failure = {**started, "status": "FAILED_CLONEFILE", "error_errno": err, "error": os.strerror(err)}
        write_receipt(receipt_dir / "terminal.json", failure)
        raise OSError(err, os.strerror(err), str(temp))
    try:
        shutil_chown_mode_time_xattrs(src, temp, target["mode"], target["uid"], target["gid"], target["mtime_ns"], target["xattrs"])
        if sha256_file(temp) != expected:
            raise RuntimeError("COW temporary SHA mismatch")
        temp_row = stat_row(root, temp)
        for k in ("bytes", "mode", "uid", "gid", "mtime_ns", "xattrs"):
            if temp_row[k] != target[k]:
                raise RuntimeError(f"COW temporary metadata mismatch: {k}")
        fd = os.open(temp, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
        os.replace(temp, dst)
        dfd = os.open(dst.parent, os.O_RDONLY)
        try:
            os.fsync(dfd)
        finally:
            os.close(dfd)
        final = stat_row(root, dst)
        if final["nlink"] != 1 or sha256_file(dst) != expected:
            raise RuntimeError("post-replace target verification failed")
        for k in ("bytes", "mode", "uid", "gid", "mtime_ns", "xattrs"):
            if final[k] != target[k]:
                raise RuntimeError(f"post-replace metadata mismatch: {k}")
        after_free = os.statvfs(root).f_bavail * os.statvfs(root).f_frsize
        result = {"schema": "apfs-cow-clone-pilot-terminal-v1", "status": "ONE_TARGET_REPLACED_IDENTICALLY", "target": target_rel, "source": source["path"], "sha256": expected, "bytes": final["bytes"], "mode": final["mode"], "uid": final["uid"], "gid": final["gid"], "mtime_ns": final["mtime_ns"], "nlink": final["nlink"], "free_bytes_before": before_free, "free_bytes_after": after_free, "free_bytes_delta": after_free - before_free, "apply_performed": True}
        write_receipt(receipt_dir / "terminal.json", result)
        return result
    except BaseException as exc:
        terminal_path = receipt_dir / "terminal.json"
        if not terminal_path.exists():
            write_receipt(terminal_path, {**started, "status": "FAILED_AFTER_START", "error_type": type(exc).__name__, "error": str(exc), "free_bytes_after": os.statvfs(root).f_bavail * os.statvfs(root).f_frsize})
        raise
    finally:
        if temp.exists():
            temp.unlink()


def shutil_chown_mode_time_xattrs(source: Path, target: Path, mode: int, uid: int, gid: int, mtime_ns: int, expected_xattrs: list[dict[str, str]]) -> None:
    st = source.stat(follow_symlinks=False)
    os.chown(target, uid, gid, follow_symlinks=False)
    os.chmod(target, mode, follow_symlinks=False)
    os.utime(target, ns=(st.st_atime_ns, mtime_ns), follow_symlinks=False)
    actual = xattr_fingerprint(target)
    if actual != expected_xattrs:
        raise RuntimeError("clonefile did not preserve exact xattrs")


def write_receipt(path: Path, value: dict) -> None:
    payload = json.dumps(value, sort_keys=True, indent=2).encode() + b"\n"
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(payload)
        f.flush()
        os.fsync(f.fileno())
    dfd = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(dfd)
    finally:
        os.close(dfd)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--write-plan", type=Path)
    parser.add_argument("--apply-reviewed", action="store_true")
    parser.add_argument("--plan", type=Path)
    parser.add_argument("--review", type=Path)
    parser.add_argument("--target")
    parser.add_argument("--receipt-dir", type=Path)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[2]
    if args.apply_reviewed:
        if not args.plan or not args.review or not args.target or not args.receipt_dir:
            parser.error("--apply-reviewed requires --plan, --review, one --target and --receipt-dir")
        print(json.dumps(apply_one(root, args.plan, args.review, args.target, args.receipt_dir), sort_keys=True))
        return 0
    plan = collect_plan(root)
    payload = json.dumps(plan, sort_keys=True, indent=2).encode() + b"\n"
    if args.write_plan:
        out = args.write_plan
        out.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(prefix=f".{out.name}.", suffix=".tmp", dir=out.parent)
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(payload)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp_name, out)
            dfd = os.open(out.parent, os.O_RDONLY)
            try:
                os.fsync(dfd)
            finally:
                os.close(dfd)
        finally:
            if os.path.exists(tmp_name):
                os.unlink(tmp_name)
    print(payload.decode(), end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
