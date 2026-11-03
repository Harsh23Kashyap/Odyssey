"""Read-only bounded inventory for Linux qualification evidence.

This collector records evidence presence, file identities and source/build pins. It
never evaluates an admission gate, changes requirements, or creates a qualification
receipt. Missing or changing live outputs remain pending/unverified.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import stat
import time
import uuid

ROOT = Path(__file__).resolve().parents[4]
HERE = Path(__file__).resolve().parent
ADMISSION = ROOT / "evidence/qualification/repaired-instrument-linux-admission-v1"
WARM = ROOT / "evidence/qualification/repaired-instrument-warm-protocol-v2"
LINUX = ROOT / "evidence/qualification/repaired-instrument-linux-qualification-v1"
BUILD_MANIFEST = ROOT / "evidence/build/manifest.json"
CONTRACT = ROOT / "config/telemetry-allocation-contract-v2.json"
FLOOR_BYTES = 51539607552
MAX_JSON_BYTES = 4 * 1024 * 1024
MAX_HASH_BYTES = 2 * 1024 * 1024
MAX_BUILD_ARTIFACT_HASH_BYTES = 128 * 1024 * 1024
MAX_FILES_PER_TREE = 5000
MAX_TOTAL_FILES = 24000
MAX_DEPTH = 32

AUDIT_PATHS = (
    "evidence/qualification/repaired-instrument-linux-admission-v1/requirements.json",
    "evidence/qualification/repaired-instrument-linux-admission-v1/current-worker-telemetry-ownership-audit-v1.json",
    "evidence/qualification/repaired-instrument-linux-admission-v1/current-nonheap-telemetry-accounting-v1.json",
    "evidence/qualification/repaired-instrument-linux-admission-v1/current-producer-wait-memory-scope-audit-v1.json",
    "evidence/qualification/repaired-instrument-linux-admission-v1/os-scope-review.json",
    "evidence/qualification/repaired-instrument-linux-admission-v1/matrix-preliminary-review.json",
    "evidence/qualification/repaired-instrument-linux-admission-v1/next-gate-route-audit-v1.json",
)

SCENARIOS = (
    "on-fresh1", "on-fresh2", "off-fresh1", "off-fresh2",
    "failure-trace_cap", "failure-collector_sink_failure",
)


class InventoryError(RuntimeError):
    pass


def require(ok: bool, code: str) -> None:
    if not ok:
        raise InventoryError(code)


def _safe_rel(root: Path, rel: str) -> Path:
    root = Path(root).resolve(strict=True)
    relpath = Path(rel)
    require(not relpath.is_absolute() and ".." not in relpath.parts, "PATH_NOT_RELATIVE")
    path = root / relpath
    resolved = path.resolve(strict=False)
    require(resolved == root or root in resolved.parents, "PATH_ESCAPES_ROOT")
    require("reserve" not in [part.lower() for part in relpath.parts], "RESERVE_PATH_FORBIDDEN")
    cursor = root
    for part in relpath.parts:
        cursor = cursor / part
        if cursor.exists() or cursor.is_symlink():
            require(not cursor.is_symlink(), "SYMLINK_COMPONENT_FORBIDDEN")
    return path


def _identity(st: os.stat_result) -> tuple[int, int, int, int, int]:
    return (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, stat.S_IMODE(st.st_mode))


def hash_small_file(path: Path, max_bytes: int = MAX_HASH_BYTES) -> dict:
    before = path.lstat()
    if not stat.S_ISREG(before.st_mode) or path.is_symlink():
        return {"sha256": None, "content_state": "UNSAFE_FILE_TYPE"}
    if before.st_size > max_bytes:
        return {"sha256": None, "content_state": "SIZE_LIMIT_NOT_HASHED"}
    flags = os.O_RDONLY
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    try:
        fd = os.open(path, flags)
    except OSError:
        return {"sha256": None, "content_state": "OPEN_REFUSED"}
    try:
        opened = os.fstat(fd)
        if _identity(opened) != _identity(before):
            return {"sha256": None, "content_state": "CHANGED_BEFORE_READ"}
        digest = hashlib.sha256()
        total = 0
        while True:
            block = os.read(fd, 1024 * 1024)
            if not block:
                break
            total += len(block)
            if total > max_bytes:
                return {"sha256": None, "content_state": "SIZE_LIMIT_DURING_READ"}
            digest.update(block)
        after = os.fstat(fd)
        if total != before.st_size or _identity(after) != _identity(before):
            return {"sha256": None, "content_state": "CHANGED_DURING_READ"}
        return {"sha256": digest.hexdigest(), "content_state": "HASHED_STABLE_SNAPSHOT"}
    finally:
        os.close(fd)


def read_json_bounded(path: Path) -> dict:
    before = path.lstat()
    require(stat.S_ISREG(before.st_mode) and not path.is_symlink(), "JSON_NOT_REGULAR")
    require(0 < before.st_size <= MAX_JSON_BYTES, "JSON_SIZE_LIMIT")
    flags = os.O_RDONLY | (getattr(os, "O_NOFOLLOW", 0))
    fd = os.open(path, flags)
    try:
        opened = os.fstat(fd)
        require(_identity(opened) == _identity(before), "JSON_CHANGED_BEFORE_READ")
        chunks = []
        total = 0
        while total <= MAX_JSON_BYTES:
            block = os.read(fd, min(1024 * 1024, MAX_JSON_BYTES + 1 - total))
            if not block:
                break
            chunks.append(block)
            total += len(block)
        after = os.fstat(fd)
        require(total == before.st_size and _identity(after) == _identity(before),
                "JSON_CHANGED_DURING_READ")
        raw = b"".join(chunks)
    finally:
        os.close(fd)
    value = json.loads(raw)
    require(isinstance(value, dict), "JSON_ROOT_NOT_OBJECT")
    return value


def inventory_tree(root: Path, rel: str, *, hash_limit: int = MAX_HASH_BYTES) -> dict:
    root = Path(root).resolve(strict=True)
    base = _safe_rel(root, rel)
    if not base.exists():
        return {"path": rel, "state": "PENDING_NOT_PRESENT", "files": [], "file_count": 0}
    require(not base.is_symlink() and base.is_dir(), "EVIDENCE_ROOT_NOT_DIRECTORY")
    rows = []
    stack = [(base, 0)]
    unsafe_entries = []
    while stack:
        directory, depth = stack.pop()
        require(depth <= MAX_DEPTH, "TREE_DEPTH_LIMIT")
        try:
            entries = sorted(os.scandir(directory), key=lambda item: item.name)
        except OSError:
            unsafe_entries.append(directory.relative_to(root).as_posix())
            continue
        for entry in entries:
            full = Path(entry.path)
            relpath = full.relative_to(root).as_posix()
            require("reserve" not in [part.lower() for part in Path(relpath).parts],
                    "RESERVE_PATH_FORBIDDEN")
            if entry.is_symlink():
                unsafe_entries.append(relpath)
                continue
            if entry.is_dir(follow_symlinks=False):
                stack.append((full, depth + 1))
                continue
            try:
                st = entry.stat(follow_symlinks=False)
            except OSError:
                unsafe_entries.append(relpath)
                continue
            if not stat.S_ISREG(st.st_mode):
                unsafe_entries.append(relpath)
                continue
            row = {"path": relpath, "bytes": st.st_size, "dev": st.st_dev, "inode": st.st_ino,
                   "mtime_ns": st.st_mtime_ns, "mode": stat.S_IMODE(st.st_mode)}
            row.update(hash_small_file(full, hash_limit))
            rows.append(row)
            require(len(rows) <= MAX_FILES_PER_TREE, "TREE_FILE_LIMIT")
    return {"path": rel, "state": "PRESENT_SNAPSHOT_ONLY",
            "files": sorted(rows, key=lambda row: row["path"]),
            "file_count": len(rows), "unsafe_or_unreadable_entries": unsafe_entries}


def artifact_locations(root: Path, manifest: dict) -> dict[str, str]:
    """Resolve artifact paths from fields in the canonical build manifest."""
    lambda_dir = manifest.get("lambda_dir")
    require(isinstance(lambda_dir, str) and lambda_dir, "BUILD_LAMBDA_DIR_MISSING")
    lambda_path = _safe_rel(root, lambda_dir)
    launcher_command = manifest.get("launcher_command")
    require(isinstance(launcher_command, list) and len(launcher_command) >= 2
            and isinstance(launcher_command[-1], str), "BUILD_LAUNCHER_COMMAND_MISSING")
    launcher_declared = Path(launcher_command[-1])
    if launcher_declared.is_absolute():
        root_resolved = Path(root).resolve(strict=True)
        declared_resolved = launcher_declared.resolve(strict=False)
        require(root_resolved in declared_resolved.parents, "LAUNCHER_OUTPUT_OUTSIDE_ROOT")
        launcher_rel = declared_resolved.relative_to(root_resolved).as_posix()
    else:
        launcher_rel = launcher_declared.as_posix()
        _safe_rel(root, launcher_rel)
    return {
        "worker_package": manifest.get("worker_package_path"),
        "telemetry_layer": manifest.get("telemetry_layer_path"),
        "bootstrap": (Path(lambda_dir) / "bootstrap/bootstrap").as_posix(),
        "helper": (Path(lambda_dir) / "telemetry-extension/bootstrap").as_posix(),
        "launcher": launcher_rel,
    }


def build_identity(root: Path) -> dict:
    manifest_path = _safe_rel(root, "evidence/build/manifest.json")
    contract_path = _safe_rel(root, "config/telemetry-allocation-contract-v2.json")
    manifest = read_json_bounded(manifest_path)
    contract = read_json_bounded(contract_path)
    artifacts = artifact_locations(root, manifest)
    expected_hashes = {
        "worker_package": manifest.get("package_sha256"),
        "telemetry_layer": manifest.get("telemetry_layer_sha256"),
        "bootstrap": manifest.get("bootstrap_sha256"),
        "helper": manifest.get("extension_sha256"),
        "launcher": manifest.get("launcher_sha256"),
    }
    observed = {}
    for name, rel in artifacts.items():
        if not rel:
            observed[name] = {"path": None, "state": "PENDING_PATH"}
            continue
        path = _safe_rel(root, rel)
        if not path.exists():
            observed[name] = {"path": rel, "state": "PENDING_NOT_PRESENT"}
            continue
        hashed = hash_small_file(path, max_bytes=MAX_BUILD_ARTIFACT_HASH_BYTES)
        observed[name] = {"path": rel, "bytes": path.stat().st_size,
                          "expected_sha256": expected_hashes[name],
                          **hashed,
                          "identity_matches_manifest": (
                              hashed["sha256"] == expected_hashes[name]
                              if hashed["sha256"] is not None else None)}
    return {
        "manifest": {"path": manifest_path.relative_to(root).as_posix(),
                     "sha256": hash_small_file(manifest_path)["sha256"]},
        "contract": {"path": contract_path.relative_to(root).as_posix(),
                     "sha256": hash_small_file(contract_path)["sha256"]},
        "source_freeze_sha256": manifest.get("source_freeze_sha256"),
        "verified_source_identity_sha256": manifest.get("verified_source_identity_sha256"),
        "architecture": manifest.get("architecture"),
        "remote_trace_memory_identity": manifest.get("remote_trace_memory_identity"),
        "contract_id": contract.get("contract_id"),
        "configured_limits": {
            "combined_allocation_cap_bytes": contract.get("combined_allocation_cap_bytes"),
            "worker_arena_cap_bytes": contract.get("worker_arena_cap_bytes"),
            "worker_producer_arena_bytes": contract.get("worker_producer_arena_bytes"),
            "helper_process_rlimit_as_bytes": contract.get("helper_process_rlimit_as_bytes"),
            "external_extension_rust_heap_cap_bytes": contract.get("external_extension_rust_heap_cap_bytes"),
            "shared_ring_mapping_bytes": contract.get("shared_ring_mapping_bytes"),
            "producer_wait_ms": contract.get("producer_wait_ms"),
        },
        "artifacts": observed,
        "interpretation": "IDENTITY_INVENTORY_ONLY_NO_QUALIFICATION_DECISION",
    }


def collect(root: Path = ROOT) -> dict:
    root = Path(root).resolve(strict=True)
    targets = [
        ("actual_bootstrap_q6_work", "evidence/qualification/repaired-instrument-linux-qualification-v1/actual-bootstrap-al2023-run003-work"),
        ("actual_bootstrap_q6_output", "evidence/qualification/repaired-instrument-linux-qualification-v1/actual-bootstrap-al2023-run003-output"),
        ("warm_trace_on_20", "evidence/qualification/repaired-instrument-warm-protocol-v2/on-warm20-run007-output"),
        ("warm_trace_off_20", "evidence/qualification/repaired-instrument-warm-protocol-v2/off-warm20-run001-output"),
    ]
    for scenario in SCENARIOS:
        targets.append((scenario + "_work", f"evidence/qualification/repaired-instrument-warm-protocol-v2/{scenario}-run001-work"))
        targets.append((scenario + "_output", f"evidence/qualification/repaired-instrument-warm-protocol-v2/{scenario}-run001-output"))
    evidence = {}
    total_files = 0
    for name, rel in targets:
        item = inventory_tree(root, rel)
        total_files += item["file_count"]
        require(total_files <= MAX_TOTAL_FILES, "TOTAL_FILE_LIMIT")
        evidence[name] = item
    audits = {}
    for rel in AUDIT_PATHS:
        path = _safe_rel(root, rel)
        if path.exists():
            hashed = hash_small_file(path)
            audits[rel] = {"state": "PRESENT_UNASSESSED", "bytes": path.stat().st_size, **hashed}
        else:
            audits[rel] = {"state": "PENDING_NOT_PRESENT"}
    req_path = _safe_rel(root, "evidence/qualification/repaired-instrument-linux-admission-v1/requirements.json")
    requirements = read_json_bounded(req_path)
    checks = requirements.get("checks", [])
    return {
        "schema": "linux-admission-evidence-inventory-v1",
        "status": "OBSERVATION_INVENTORY_ONLY_NOT_ADMISSION",
        "created_utc_ns": time.time_ns(),
        "root": ".",
        "reserve_accessed": False,
        "cloud_or_vm_action": False,
        "source_build_identity": build_identity(root),
        "finite_memory_audits": audits,
        "requirements_snapshot": {
            "path": req_path.relative_to(root).as_posix(),
            "sha256": hash_small_file(req_path)["sha256"],
            "check_count": len(checks),
            "checks_with_referenced_evidence": sum(bool(row.get("evidence")) for row in checks if isinstance(row, dict)),
            "main_dispatch_authorized": requirements.get("main_dispatch_authorized"),
            "reserve_access_authorized": requirements.get("reserve_access_authorized"),
            "modified": False,
        },
        "evidence_groups": evidence,
        "inventory_file_count": total_files,
        "limits": {"max_json_bytes": MAX_JSON_BYTES, "max_hash_bytes": MAX_HASH_BYTES,
                   "max_files_per_tree": MAX_FILES_PER_TREE, "max_total_files": MAX_TOTAL_FILES,
                   "max_depth": MAX_DEPTH},
        "decision": "PENDING_REVIEW_ALL_ADMISSION_GATES_UNCHANGED",
    }


def write_inventory(root: Path = ROOT) -> Path:
    value = collect(root)
    outdir = HERE / "observations"
    outdir.mkdir(parents=True, exist_ok=True, mode=0o700)
    path = outdir / ("inventory-" + uuid.uuid4().hex + ".json")
    raw = (json.dumps(value, indent=2, sort_keys=True) + "\n").encode()
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        view = memoryview(raw)
        while view:
            n = os.write(fd, view)
            if n <= 0:
                raise OSError("INVENTORY_WRITE_NO_PROGRESS")
            view = view[n:]
        os.fsync(fd)
    finally:
        os.close(fd)
    dfd = os.open(outdir, os.O_RDONLY)
    try:
        os.fsync(dfd)
    finally:
        os.close(dfd)
    return path


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    if not args.write:
        print(json.dumps({"status": "DRY_INVENTORY_NOT_WRITTEN", "cloud_or_vm_action": False}))
        return 0
    print(json.dumps({"status": "OBSERVATION_INVENTORY_WRITTEN_NOT_ADMISSION",
                      "path": str(write_inventory()), "cloud_or_vm_action": False},
                     sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
