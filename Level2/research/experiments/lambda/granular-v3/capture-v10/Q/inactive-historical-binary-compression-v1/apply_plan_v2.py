"""Transparent APFS re-encoding for the exact pinned inactive-binary inventory."""
from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import time
import uuid

CAP = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(CAP / "python"))
from actions import campaign_lock  # noqa: E402

PLAN_REL = Path("Q/inactive-historical-binary-compression-v1/plan-v2.json")
PLAN_SHA256 = "13628acc2f81885ba0c169c172b9fde1e47f099ba05646890fb3fcbbd496a8be"
BASIS_PLAN_SHA256 = "a1d178f595d8085f000ac2d971918c68f796c56ddafba784c49e7eb8a0e33afe"
OUT_REL = Path("Q/inactive-historical-binary-compression-v1/applied-v2")
RECOVERY_REL = OUT_REL / "private-compressed-recovery-copies"
TEMP_MARGIN_BYTES = 64 * 1024**2
UF_COMPRESSED = 32
MIN_ALLOCATED_BYTES = 8 * 1024**2
MAX_FILES = 32
MAX_LOGICAL_BYTES = 2 * 1024**3
CURRENT_WORKER_SHA = "52069d3bb97e1eaca3722fbbcf03eac34f348957a03b76ac2199fa6c20807ccf"
CURRENT_HELPER_SHA = "180feaee2d1a6281c99b9fc7b3c1fb70f69eba0ae54220e0c84d263548703430"
CURRENT_BUILD_ARTIFACT_DIR = "7b316c7d04ca2a7cc6ae1fe656ec9a4176aff6c481116c3e14ab06d883482e5d"
ZIG_REL = Path("tools/zig/0.14.1/ziglang/zig")
EXCLUDED_COMPONENTS = {"reserve", "sealedreserve", "source", "sources", "vendor", "crates", "livelinuxvm", "mappedprocess", "activeactions"}


def digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def write_all(fd: int, data: bytes) -> None:
    view = memoryview(data)
    while view:
        count = os.write(fd, view)
        if count <= 0:
            raise OSError("SHORT_WRITE")
        view = view[count:]


def fsync_dir(path: Path) -> None:
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def create_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() or path.is_symlink():
        raise RuntimeError(f"OUTPUT_ALREADY_EXISTS_NO_RESUME: {path}")
    raw = (json.dumps(value, sort_keys=True, indent=2, allow_nan=False) + "\n").encode()
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        write_all(fd, raw)
        os.fsync(fd)
    finally:
        os.close(fd)
    fsync_dir(path.parent)


def append_event(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        write_all(fd, (json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode())
        os.fsync(fd)
    finally:
        os.close(fd)


def file_info(path: Path) -> dict:
    st = path.stat(follow_symlinks=False)
    names = subprocess.run(["/usr/bin/xattr", str(path)], capture_output=True, text=True, timeout=20, check=True).stdout.splitlines()
    attrs = {
        name: hashlib.sha256(subprocess.run(["/usr/bin/xattr", "-p", name, str(path)], capture_output=True, timeout=20, check=True).stdout).hexdigest()
        for name in sorted(names)
    }
    return {
        "logical_bytes": st.st_size,
        "allocated_bytes": st.st_blocks * 512,
        "inode": st.st_ino,
        "device": st.st_dev,
        "nlink": st.st_nlink,
        "mode": st.st_mode & 0o7777,
        "uid": st.st_uid,
        "gid": st.st_gid,
        "mtime_ns": st.st_mtime_ns,
        "flags": getattr(st, "st_flags", None),
        "xattr_sha256": attrs,
    }


def safe_regular(path: Path) -> bool:
    try:
        rel = path.relative_to(CAP)
    except ValueError:
        return False
    if CURRENT_BUILD_ARTIFACT_DIR in rel.parts:
        return False
    if any("".join(c for c in part.lower() if c.isalnum()) in EXCLUDED_COMPONENTS for part in rel.parts):
        return False
    current = CAP
    for part in rel.parts:
        current = current / part
        current.lstat()
        if current.is_symlink():
            return False
    return stat.S_ISREG(path.lstat().st_mode)


def assert_unopened(path: Path) -> None:
    result = subprocess.run(["/usr/sbin/lsof", "-Fpn", "--", str(path.resolve())], capture_output=True, text=True, timeout=30, check=False)
    if result.returncode != 1 or result.stdout.strip() or result.stderr.strip():
        raise RuntimeError(f"OPEN_HANDLE_OR_LSOF_UNCERTAIN: {path}: rc={result.returncode}")


def check_running_processes(candidate_paths: list[Path]) -> None:
    ps = subprocess.run(["/bin/ps", "-axo", "pid=,comm="], capture_output=True, text=True, timeout=30, check=True).stdout
    vm_pids = []
    for line in ps.splitlines():
        fields = line.strip().split(None, 1)
        if len(fields) != 2:
            continue
        pid, command = fields
        base = Path(command).name.lower()
        if base in {"cargo", "rustc", "zig"}:
            raise RuntimeError(f"ACTIVE_COMPILER_PROCESS: pid={pid} basename={base}")
        if base.startswith("qemu-system") or base in {"virtualmachine", "virtualboxvm", "vmware-vmx", "utm"}:
            vm_pids.append(pid)
    for pid in vm_pids:
        mapped = subprocess.run(["/usr/sbin/lsof", "-a", "-p", pid, "-d", "mem", "-Fpn"], capture_output=True, text=True, timeout=30, check=False)
        if mapped.returncode not in (0, 1) or mapped.stderr.strip():
            raise RuntimeError(f"VM_MAPPED_HANDLE_CHECK_UNCERTAIN: pid={pid} rc={mapped.returncode}")
        names = [line[1:] for line in mapped.stdout.splitlines() if line.startswith("n")]
        for candidate in candidate_paths:
            if str(candidate.resolve()) in names:
                raise RuntimeError(f"VM_MAPPED_CANDIDATE: pid={pid} path={candidate}")


def exact_ref(path: Path) -> dict:
    return {"path": path.relative_to(CAP).as_posix(), "bytes": path.stat().st_size, "sha256": digest(path)}


def load_plan() -> tuple[dict, Path]:
    path = CAP / PLAN_REL
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != PLAN_SHA256:
        raise RuntimeError("PLAN_SHA256_MISMATCH")
    plan = json.loads(raw)
    rows = plan.get("selected_files", [])
    if (
        plan.get("schema") != "inactive-historical-binary-transparent-compression-plan-v2"
        or plan.get("status") != "READ_ONLY_CANDIDATE_PLAN_NOT_APPLIED"
        or len(rows) != 18
        or len(rows) > MAX_FILES
        or plan.get("candidate_count") != len(rows)
        or plan.get("scope", {}).get("current_worker_elf_sha256_excluded") != CURRENT_WORKER_SHA
        or plan.get("scope", {}).get("current_helper_elf_sha256_excluded") != CURRENT_HELPER_SHA
        or plan.get("scope", {}).get("current_build_artifact_directory_excluded") != CURRENT_BUILD_ARTIFACT_DIR
        or plan.get("authority", {}).get("compression_performed") is not False
        or plan.get("authority", {}).get("reserve_access") is not False
        or sum(row["logical_bytes"] for row in rows) > MAX_LOGICAL_BYTES
    ):
        raise RuntimeError("PLAN_SCHEMA_OR_SCOPE_MISMATCH")
    if any(row.get("observed_qualifying_copy_count_for_sha256") != 1 or row.get("singleton_basis_plan_sha256") != BASIS_PLAN_SHA256 for row in rows):
        raise RuntimeError("PLAN_NOT_RESTRICTED_TO_PINNED_SINGLETON_HASH_GROUPS")
    return plan, path


def check_candidate(row: dict) -> tuple[Path, dict]:
    rel = Path(row["path"])
    if row["kind"] == "historical_elf":
        if len(rel.parts) < 3 or rel.parts[:2] != ("evidence", "qualification"):
            raise RuntimeError(f"ELF_OUTSIDE_HISTORICAL_QUALIFICATION_SCOPE: {rel}")
    elif row["kind"] == "inactive_build_tool":
        if rel != ZIG_REL:
            raise RuntimeError(f"BUILD_TOOL_OUTSIDE_EXACT_ZIG_PATH: {rel}")
    else:
        raise RuntimeError(f"UNKNOWN_BINARY_KIND: {row['kind']}")
    if row["sha256"] in (CURRENT_WORKER_SHA, CURRENT_HELPER_SHA) or CURRENT_BUILD_ARTIFACT_DIR in rel.parts:
        raise RuntimeError(f"CURRENT_BINARY_EXCLUSION_MATCH: {rel}")
    path = CAP / rel
    if not safe_regular(path):
        raise RuntimeError(f"NONREGULAR_SYMLINK_OR_PROTECTED_PATH: {rel}")
    with path.open("rb") as stream:
        magic = stream.read(4)
    expected_magic = b"\x7fELF" if row["kind"] == "historical_elf" else b"\xcf\xfa\xed\xfe"
    if magic != expected_magic:
        raise RuntimeError(f"FORMAT_MAGIC_DRIFT: {rel}: {magic.hex()}")
    actual_format = subprocess.run(["/usr/bin/file", "-b", str(path)], capture_output=True, text=True, timeout=30, check=True).stdout.strip()
    if actual_format != row["format"] or row["kind"] == "inactive_build_tool" and "Mach-O" not in actual_format:
        raise RuntimeError(f"FILE_FORMAT_DRIFT: {rel}")
    if digest(path) != row["sha256"]:
        raise RuntimeError(f"CONTENT_SHA_DRIFT: {rel}")
    before = file_info(path)
    for key in ("logical_bytes", "allocated_bytes", "inode", "device", "nlink", "mode", "uid", "gid", "mtime_ns", "flags", "xattr_sha256"):
        if before[key] != row[key]:
            raise RuntimeError(f"STAT_OR_XATTR_DRIFT_{key}: {rel}")
    if before["allocated_bytes"] < MIN_ALLOCATED_BYTES or before["nlink"] != 1 or before["flags"] & UF_COMPRESSED:
        raise RuntimeError(f"SIZE_LINK_OR_COMPRESSION_STATE_UNEXPECTED: {rel}")
    if row.get("open_handle_check", {}).get("open_handles") != 0:
        raise RuntimeError(f"PLAN_OPEN_HANDLE_EVIDENCE_MISSING: {rel}")
    assert_unopened(path)
    return path, before


def restore_metadata(path: Path, before: dict) -> None:
    os.chown(path, before["uid"], before["gid"], follow_symlinks=False)
    os.chmod(path, before["mode"] & 0o7777, follow_symlinks=False)
    os.utime(path, ns=(path.stat().st_atime_ns, before["mtime_ns"]), follow_symlinks=False)


def run(*, execute: bool) -> dict:
    plan, plan_path = load_plan()
    out = CAP / OUT_REL
    if out.exists() or out.is_symlink():
        raise RuntimeError("APPLY_OUTPUT_ALREADY_EXISTS_NO_RESUME")
    rows = plan["selected_files"]
    candidate_paths = [CAP / row["path"] for row in rows]
    largest = max(row["logical_bytes"] for row in rows)
    required = TEMP_MARGIN_BYTES + 2 * largest
    if not execute:
        with campaign_lock(CAP):
            check_running_processes(candidate_paths)
            checked = [check_candidate(row) for row in rows]
            free = shutil.disk_usage(CAP).free
            if free < required:
                raise RuntimeError(f"TEMP_MARGIN_UNAVAILABLE: {free} < {required}")
            return {"status": "PREFLIGHT_ONLY_PASSED_NO_COMPRESSION", "count": len(checked), "free_bytes": free, "required_free_bytes": required, "mutations": 0, "theoretical_allocated_bytes": plan["selected_allocated_bytes"], "campaign_admission": False, "query_invoked": False, "reserve_access": False}

    out.mkdir(parents=True, exist_ok=False)
    events = out / "events.jsonl"
    create_json(out / "started.json", {"schema": "inactive-historical-binary-compression-run-v2", "status": "STARTED", "plan_ref": exact_ref(plan_path), "candidate_count": len(rows), "campaign_admission": False, "query_invoked": False, "reserve_access": False, "source_or_gate_changed": False, "started_utc_ns": time.time_ns()})
    append_event(events, {"state": "STARTED", "utc_ns": time.time_ns(), "plan_sha256": PLAN_SHA256})
    recovery = CAP / RECOVERY_REL
    recovery.mkdir(parents=True, exist_ok=False)
    results = []
    initial_free = shutil.disk_usage(CAP).free
    with campaign_lock(CAP):
        check_running_processes(candidate_paths)
        checked = [check_candidate(row) for row in rows]
        append_event(events, {"state": "LOCKED_FULL_PREFLIGHT_PASSED", "utc_ns": time.time_ns(), "free_bytes": initial_free})
        for index, (row, (source, before)) in enumerate(zip(rows, checked), start=1):
            source, before = check_candidate(row)
            free_before = shutil.disk_usage(CAP).free
            per_file_required = TEMP_MARGIN_BYTES + 2 * before["logical_bytes"]
            if free_before < per_file_required:
                raise RuntimeError(f"TEMP_MARGIN_UNAVAILABLE_BEFORE_FILE_{index}: {free_before} < {per_file_required}")
            token = f"{index:02d}-{row['sha256']}"
            log = out / "per-file" / f"{token}.jsonl"
            temp = source.with_name(f".{source.name}.compressed-{uuid.uuid4().hex}.tmp")
            backup = recovery / f"{token}.bin"
            append_event(log, {"state": "FILE_INTENT_DURABLE", "utc_ns": time.time_ns(), "source_ref": {"path": row["path"], "bytes": row["logical_bytes"], "sha256": row["sha256"]}, "source_stat_before": before, "format": row["format"], "temporary_path": str(temp.relative_to(CAP)), "private_recovery_copy_path": str(backup.relative_to(CAP)), "free_bytes_before": free_before, "required_free_bytes": per_file_required})
            append_event(events, {"state": "FILE_INTENT_DURABLE", "index": index, "sha256": row["sha256"], "utc_ns": time.time_ns()})

            ditto = subprocess.run(["/usr/bin/ditto", "--hfsCompression", str(source), str(temp)], capture_output=True, text=True, timeout=600, check=False)
            if ditto.returncode != 0 or digest(temp) != row["sha256"]:
                raise RuntimeError(f"DITTO_OR_TEMP_SHA_FAILED_FILE_{index}: {ditto.stderr[-1000:]}")
            temp_info = file_info(temp)
            if temp_info["logical_bytes"] != before["logical_bytes"] or temp_info["nlink"] != 1 or not (temp_info["flags"] & UF_COMPRESSED):
                raise RuntimeError(f"TEMP_NOT_PRIVATE_COMPRESSED_FILE_{index}")
            restore_metadata(temp, before)
            temp_info = file_info(temp)
            for key in ("logical_bytes", "mode", "uid", "gid", "mtime_ns", "xattr_sha256"):
                if temp_info[key] != before[key]:
                    raise RuntimeError(f"TEMP_METADATA_DRIFT_{key}_FILE_{index}")
            if (temp_info["flags"] & ~UF_COMPRESSED) != before["flags"] or not (temp_info["flags"] & UF_COMPRESSED):
                raise RuntimeError(f"TEMP_FLAG_DRIFT_FILE_{index}")
            with temp.open("rb") as stream:
                os.fsync(stream.fileno())
            fsync_dir(temp.parent)
            append_event(log, {"state": "COMPRESSED_TEMP_VERIFIED", "utc_ns": time.time_ns(), "stat": temp_info, "sha256": digest(temp)})

            cp = subprocess.run(["/bin/cp", "-c", "-p", str(temp), str(backup)], capture_output=True, text=True, timeout=600, check=False)
            if cp.returncode != 0 or digest(backup) != row["sha256"]:
                raise RuntimeError(f"RECOVERY_COPY_FAILED_FILE_{index}: {cp.stderr[-1000:]}")
            backup_info = file_info(backup)
            for key in ("logical_bytes", "mode", "uid", "gid", "mtime_ns", "xattr_sha256"):
                if backup_info[key] != before[key]:
                    raise RuntimeError(f"RECOVERY_METADATA_DRIFT_{key}_FILE_{index}")
            if backup_info["nlink"] != 1 or not (backup_info["flags"] & UF_COMPRESSED) or (backup_info["flags"] & ~UF_COMPRESSED) != before["flags"]:
                raise RuntimeError(f"RECOVERY_COPY_NOT_PRIVATE_COMPRESSED_OR_FLAG_DRIFT_FILE_{index}")
            with backup.open("rb") as stream:
                os.fsync(stream.fileno())
            fsync_dir(recovery)
            append_event(log, {"state": "PRIVATE_COMPRESSED_RECOVERY_COPY_VERIFIED", "utc_ns": time.time_ns(), "stat": backup_info, "sha256": digest(backup)})

            if digest(source) != row["sha256"] or file_info(source) != before:
                raise RuntimeError(f"SOURCE_CHANGED_BEFORE_REPLACE_FILE_{index}")
            check_running_processes(candidate_paths)
            assert_unopened(source)
            append_event(log, {"state": "REPLACEMENT_STARTED", "utc_ns": time.time_ns(), "sha256": row["sha256"]})
            os.replace(temp, source)
            fsync_dir(source.parent)
            after = file_info(source)
            if digest(source) != row["sha256"]:
                raise RuntimeError(f"REPLACED_SHA_MISMATCH_FILE_{index}")
            for key in ("logical_bytes", "mode", "uid", "gid", "mtime_ns", "xattr_sha256"):
                if after[key] != before[key]:
                    raise RuntimeError(f"REPLACED_METADATA_DRIFT_{key}_FILE_{index}")
            if after["nlink"] != 1 or not (after["flags"] & UF_COMPRESSED) or (after["flags"] & ~UF_COMPRESSED) != before["flags"]:
                raise RuntimeError(f"REPLACED_COMPRESSION_OR_FLAG_STATE_INVALID_FILE_{index}")
            result_row = {"index": index, "path": row["path"], "sha256": row["sha256"], "format": row["format"], "before": before, "after": after, "private_compressed_cow_recovery_copy": {"path": str(backup.relative_to(CAP)), "bytes": backup.stat().st_size, "sha256": digest(backup), "inode": backup.stat().st_ino, "allocated_bytes": backup.stat().st_blocks * 512}, "allocation_reduction_bytes": before["allocated_bytes"] - after["allocated_bytes"], "free_bytes_before": free_before, "free_bytes_after": shutil.disk_usage(CAP).free}
            append_event(log, {"state": "REPLACED_AND_REVERIFIED", "utc_ns": time.time_ns(), "result": result_row})
            append_event(events, {"state": "REPLACED_AND_REVERIFIED", "index": index, "sha256": row["sha256"], "utc_ns": time.time_ns()})
            results.append(result_row)

    result = {"schema": "inactive-historical-binary-compression-result-v2", "status": "ALL_SELECTED_INACTIVE_SINGLETON_BINARIES_REENCODED_LOGICAL_IDENTITY_VERIFIED", "plan_ref": exact_ref(plan_path), "count": len(results), "logical_bytes_preserved": sum(row["after"]["logical_bytes"] for row in results), "allocated_bytes_before": sum(row["before"]["allocated_bytes"] for row in results), "allocated_bytes_after": sum(row["after"]["allocated_bytes"] for row in results), "allocation_reduction_bytes": sum(row["allocation_reduction_bytes"] for row in results), "observed_free_bytes_before_first": initial_free, "observed_free_bytes_after_last": shutil.disk_usage(CAP).free, "private_compressed_cow_recovery_copies_retained": len(results), "files_deleted": 0, "binaries_executed": False, "campaign_admission": False, "query_invoked": False, "reserve_access": False, "source_or_gate_changed": False, "files": results}
    create_json(out / "result.json", result)
    append_event(events, {"state": result["status"], "utc_ns": time.time_ns(), "result_sha256": digest(out / "result.json")})
    create_json(out / "terminal-v1.json", {"schema": "inactive-historical-binary-compression-terminal-v2", "status": result["status"], "result_ref": exact_ref(out / "result.json"), "completed_utc_ns": time.time_ns(), "campaign_admission": False, "query_invoked": False, "reserve_access": False, "source_or_gate_changed": False})
    return result


def main() -> None:
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--preflight-only", action="store_true")
    group.add_argument("--execute", action="store_true")
    args = parser.parse_args()
    try:
        result = run(execute=args.execute)
        keys = ("status", "count", "free_bytes", "required_free_bytes", "theoretical_allocated_bytes", "logical_bytes_preserved", "allocated_bytes_before", "allocated_bytes_after", "allocation_reduction_bytes", "observed_free_bytes_before_first", "observed_free_bytes_after_last", "private_compressed_cow_recovery_copies_retained")
        print(json.dumps({key: result[key] for key in keys if key in result}, sort_keys=True))
    except Exception as error:
        out = CAP / OUT_REL
        if args.execute and out.exists() and not (out / "terminal-v1.json").exists():
            create_json(out / "terminal-v1.json", {"schema": "inactive-historical-binary-compression-terminal-v2", "status": "STOPPED_ON_DRIFT_OR_IO_ERROR_NO_AUTOMATIC_RETRY", "error_type": type(error).__name__, "error": str(error), "completed_utc_ns": time.time_ns(), "partial_state_requires_manual_review": True, "campaign_admission": False, "query_invoked": False, "reserve_access": False, "source_or_gate_changed": False})
        raise


if __name__ == "__main__":
    main()
