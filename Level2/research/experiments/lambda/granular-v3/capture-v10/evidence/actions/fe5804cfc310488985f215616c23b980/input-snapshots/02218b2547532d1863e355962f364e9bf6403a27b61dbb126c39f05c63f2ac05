"""Fail-closed transparent APFS compression for pinned historical ELF groups.

This tool preserves every original pathname as a distinct inode (nlink=1).
It stages one compressed seed per SHA group plus separate COW clones for every
member and recovery copy before replacing any member of that group.
"""
from __future__ import annotations

import argparse
import ctypes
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

PLAN_REL = Path("Q/historical-binary-cow-group-compression-v1/plan.json")
PLAN_SHA256 = "a58fa97998a695b5badbbb31d8af95c5795fca9676fe024fefe6bb8e364614e7"
OUT_REL = Path("Q/historical-binary-cow-group-compression-v1/applied-v2")
PREFLIGHT_REL = Path("Q/historical-binary-cow-group-compression-v1/preflight-v2")
RECOVERY_REL = OUT_REL / "private-compressed-recovery-copies"
STAGING_REL = OUT_REL / "staging"
TEMP_MARGIN_BYTES = 64 * 1024**2
UF_COMPRESSED = 32
MIN_ALLOCATED_BYTES = 8 * 1024**2
MAX_PATHS = 32
MAX_GROUPS = 9
MAX_LOGICAL_BYTES = 2 * 1024**3
CURRENT_WORKER_SHA = "52069d3bb97e1eaca3722fbbcf03eac34f348957a03b76ac2199fa6c20807ccf"
CURRENT_HELPER_SHA = "180feaee2d1a6281c99b9fc7b3c1fb70f69eba0ae54220e0c84d263548703430"
CURRENT_BUILD_ARTIFACT_DIR = "7b316c7d04ca2a7cc6ae1fe656ec9a4176aff6c481116c3e14ab06d883482e5d"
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



def clone_copy(source: Path, target: Path):
    """Use the kernel clone operation without a data-copy fallback."""
    if target.exists() or target.is_symlink():
        raise RuntimeError("CLONE_TARGET_ALREADY_EXISTS")
    library = ctypes.CDLL("/usr/lib/libSystem.B.dylib", use_errno=True)
    call = library.clonefile
    call.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_int]
    call.restype = ctypes.c_int
    ctypes.set_errno(0)
    result = call(os.fsencode(source), os.fsencode(target), 0)
    error = ctypes.get_errno() if result else 0
    append_event(CAP / OUT_REL / "clonefile-calls.jsonl", {"backend": "clonefile(2)", "fallback_allowed": False, "source": str(source.relative_to(CAP)), "target": str(target.relative_to(CAP)), "return_code": result, "errno": error, "utc_ns": time.time_ns()})
    if result != 0:
        raise OSError(error, os.strerror(error), str(target))
    return subprocess.CompletedProcess(["clonefile(2)", str(source), str(target), "flags=0"], 0, "", "")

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
    if rel.is_absolute() or ".." in rel.parts or len(rel.parts) < 3 or rel.parts[:2] != ("evidence", "qualification"):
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
    groups = plan.get("groups", [])
    members = [member for group in groups for member in group.get("members", [])]
    hashes = {member.get("sha256") for member in members}
    if (
        plan.get("schema") != "historical-binary-cow-group-compression-plan-v1"
        or plan.get("status") != "READ_ONLY_CANDIDATE_PLAN_NOT_APPLIED"
        or len(groups) != MAX_GROUPS
        or len(members) != MAX_PATHS
        or plan.get("hash_group_count") != MAX_GROUPS
        or plan.get("candidate_count") != MAX_PATHS
        or len(hashes) != MAX_GROUPS
        or sum(member["logical_bytes"] for member in members) != plan.get("selected_logical_bytes")
        or sum(member["allocated_bytes"] for member in members) != plan.get("selected_allocated_bytes")
        or plan.get("selected_logical_bytes", MAX_LOGICAL_BYTES + 1) > MAX_LOGICAL_BYTES
        or plan.get("scope", {}).get("current_worker_elf_sha256_excluded") != CURRENT_WORKER_SHA
        or plan.get("scope", {}).get("current_helper_elf_sha256_excluded") != CURRENT_HELPER_SHA
        or plan.get("scope", {}).get("current_build_artifact_directory_excluded") != CURRENT_BUILD_ARTIFACT_DIR
        or plan.get("scope", {}).get("no_source_or_native_paths") is not True
        or plan.get("scope", {}).get("no_reserve_or_sealed_reserve_access") is not True
        or plan.get("scope", {}).get("no_binaries_executed") is not True
        or plan.get("authority", {}).get("compression_authorized") is not False
        or plan.get("authority", {}).get("deletion_authorized") is not False
        or plan.get("authority", {}).get("gate_admission_authorized") is not False
        or plan.get("authority", {}).get("reserve_access_authorized") is not False
    ):
        raise RuntimeError("PLAN_SCHEMA_OR_SCOPE_MISMATCH")
    paths = [member.get("path") for member in members]
    if len(set(paths)) != MAX_PATHS:
        raise RuntimeError("PLAN_DUPLICATE_PATH")
    excluded = set(plan.get("scope", {}).get("excluded_sha256", []))
    if not {CURRENT_WORKER_SHA, CURRENT_HELPER_SHA}.issubset(excluded) or hashes & excluded:
        raise RuntimeError("PLAN_CURRENT_OR_PREVIOUSLY_COMPRESSED_HASH_EXCLUSION_MISMATCH")
    for group in groups:
        rows = group["members"]
        if not 2 <= len(rows) <= 8 or group.get("path_count") != len(rows) or group.get("sha256") not in hashes:
            raise RuntimeError("PLAN_GROUP_SHAPE_INVALID")
        if any(row.get("sha256") != group["sha256"] or row.get("format_magic") != "7f454c46" for row in rows):
            raise RuntimeError("PLAN_GROUP_HASH_OR_FORMAT_INVALID")
        if len({(row["mode"], row["uid"], row["gid"], json.dumps(row["xattr_sha256"], sort_keys=True)) for row in rows}) != 1:
            raise RuntimeError("PLAN_GROUP_METADATA_NOT_UNIFORM")
    return plan, path


def check_member(member: dict) -> tuple[Path, dict]:
    rel = Path(member["path"])
    if member.get("sha256") in (CURRENT_WORKER_SHA, CURRENT_HELPER_SHA) or CURRENT_BUILD_ARTIFACT_DIR in rel.parts:
        raise RuntimeError(f"CURRENT_BINARY_EXCLUSION_MATCH: {rel}")
    path = CAP / rel
    if not safe_regular(path):
        raise RuntimeError(f"NONREGULAR_SYMLINK_OR_PROTECTED_PATH: {rel}")
    with path.open("rb") as stream:
        magic = stream.read(4)
    if magic != b"\x7fELF":
        raise RuntimeError(f"ELF_MAGIC_DRIFT: {rel}: {magic.hex()}")
    if digest(path) != member["sha256"]:
        raise RuntimeError(f"CONTENT_SHA_DRIFT: {rel}")
    before = file_info(path)
    for key in ("logical_bytes", "allocated_bytes", "inode", "device", "nlink", "mode", "uid", "gid", "mtime_ns", "flags", "xattr_sha256"):
        if before[key] != member[key]:
            raise RuntimeError(f"STAT_OR_XATTR_DRIFT_{key}: {rel}")
    if before["allocated_bytes"] < MIN_ALLOCATED_BYTES or before["nlink"] != 1 or before["flags"] is None or before["flags"] & UF_COMPRESSED:
        raise RuntimeError(f"SIZE_LINK_OR_COMPRESSION_STATE_UNEXPECTED: {rel}")
    if member.get("open_handle_check", {}).get("open_handles") != 0:
        raise RuntimeError(f"PLAN_OPEN_HANDLE_EVIDENCE_MISSING: {rel}")
    assert_unopened(path)
    return path, before


def restore_metadata(path: Path, before: dict) -> None:
    os.chown(path, before["uid"], before["gid"], follow_symlinks=False)
    os.chmod(path, before["mode"] & 0o7777, follow_symlinks=False)
    os.utime(path, ns=(path.stat().st_atime_ns, before["mtime_ns"]), follow_symlinks=False)


def verify_compressed_copy(path: Path, expected_sha: str, before: dict, label: str, require_distinct_from: set[tuple[int, int]]) -> dict:
    if not path.is_file() or path.is_symlink() or digest(path) != expected_sha:
        raise RuntimeError(f"{label}_CONTENT_OR_PATH_INVALID: {path}")
    info = file_info(path)
    if info["device"] != before["device"]:
        raise RuntimeError(f"{label}_DEVICE_CHANGED: {path}")
    if info["logical_bytes"] != before["logical_bytes"] or info["nlink"] != 1:
        raise RuntimeError(f"{label}_SIZE_OR_NLINK_INVALID: {path}")
    if info["flags"] is None or not (info["flags"] & UF_COMPRESSED) or (info["flags"] & ~UF_COMPRESSED) != before["flags"]:
        raise RuntimeError(f"{label}_COMPRESSION_FLAGS_INVALID: {path}")
    for key in ("mode", "uid", "gid", "mtime_ns", "xattr_sha256"):
        if info[key] != before[key]:
            raise RuntimeError(f"{label}_METADATA_DRIFT_{key}: {path}")
    identity = (info["device"], info["inode"])
    if identity in require_distinct_from:
        raise RuntimeError(f"{label}_INODE_NOT_DISTINCT: {path}")
    return info


def fsync_file(path: Path) -> None:
    with path.open("rb") as stream:
        os.fsync(stream.fileno())


def write_error_receipts(out: Path, error: Exception, schema: str) -> None:
    try:
        append_event(out / "events.jsonl", {"state": "STOPPED_ON_ERROR_NO_AUTOMATIC_RETRY", "utc_ns": time.time_ns(), "error_type": type(error).__name__, "error": str(error)})
        if not (out / "error.json").exists():
            create_json(out / "error.json", {"schema": schema + "-error-v1", "status": "STOPPED_ON_DRIFT_OR_IO_ERROR_NO_AUTOMATIC_RETRY", "error_type": type(error).__name__, "error": str(error), "occurred_utc_ns": time.time_ns(), "partial_state_requires_manual_review": True, "campaign_admission": False, "query_invoked": False, "reserve_access": False, "source_or_gate_changed": False})
        if not (out / "terminal.json").exists():
            create_json(out / "terminal.json", {"schema": schema + "-terminal-v1", "status": "STOPPED_ON_DRIFT_OR_IO_ERROR_NO_AUTOMATIC_RETRY", "error_ref": exact_ref(out / "error.json"), "completed_utc_ns": time.time_ns(), "partial_state_requires_manual_review": True, "campaign_admission": False, "query_invoked": False, "reserve_access": False, "source_or_gate_changed": False})
    except Exception:
        # Preserve the original failure; any partially written bodies remain visible.
        pass


def run_preflight(plan: dict, plan_path: Path) -> dict:
    out = CAP / PREFLIGHT_REL
    if out.exists() or out.is_symlink():
        raise RuntimeError("PREFLIGHT_OUTPUT_ALREADY_EXISTS_NO_RESUME")
    groups = plan["groups"]
    candidate_paths = [CAP / member["path"] for group in groups for member in group["members"]]
    largest_group_logical = max(sum(member["logical_bytes"] for member in group["members"]) for group in groups)
    required = TEMP_MARGIN_BYTES + 2 * largest_group_logical
    out.mkdir(parents=True, exist_ok=False)
    events = out / "events.jsonl"
    create_json(out / "started.json", {"schema": "historical-binary-cow-group-compression-preflight-v2", "status": "STARTED", "plan_ref": exact_ref(plan_path), "group_count": len(groups), "candidate_count": plan["candidate_count"], "mutations": 0, "campaign_admission": False, "query_invoked": False, "reserve_access": False, "started_utc_ns": time.time_ns()})
    append_event(events, {"state": "PREFLIGHT_STARTED", "utc_ns": time.time_ns(), "plan_sha256": PLAN_SHA256})
    try:
        with campaign_lock(CAP):
            check_running_processes(candidate_paths)
            checked = [check_member(member) for group in groups for member in group["members"]]
            free = shutil.disk_usage(CAP).free
            if free < required:
                raise RuntimeError(f"TEMP_MARGIN_UNAVAILABLE: {free} < {required}")
            result = {"schema": "historical-binary-cow-group-compression-preflight-result-v1", "status": "PREFLIGHT_ONLY_PASSED_NO_COMPRESSION", "plan_ref": exact_ref(plan_path), "group_count": len(groups), "count": len(checked), "free_bytes": free, "required_free_bytes": required, "mutations": 0, "theoretical_allocated_bytes": plan["selected_allocated_bytes"], "campaign_admission": False, "query_invoked": False, "reserve_access": False}
            create_json(out / "result.json", result)
            append_event(events, {"state": result["status"], "utc_ns": time.time_ns(), "result_sha256": digest(out / "result.json")})
            create_json(out / "terminal.json", {"schema": "historical-binary-cow-group-compression-preflight-terminal-v1", "status": result["status"], "result_ref": exact_ref(out / "result.json"), "completed_utc_ns": time.time_ns(), "mutations": 0, "campaign_admission": False, "query_invoked": False, "reserve_access": False})
            return result
    except Exception as error:
        write_error_receipts(out, error, "historical-binary-cow-group-compression-preflight")
        raise


def run(*, execute: bool) -> dict:
    plan, plan_path = load_plan()
    if not execute:
        return run_preflight(plan, plan_path)
    out = CAP / OUT_REL
    if out.exists() or out.is_symlink():
        raise RuntimeError("APPLY_OUTPUT_ALREADY_EXISTS_NO_RESUME")
    groups = plan["groups"]
    candidate_paths = [CAP / member["path"] for group in groups for member in group["members"]]
    largest_group_logical = max(sum(member["logical_bytes"] for member in group["members"]) for group in groups)
    required = TEMP_MARGIN_BYTES + 2 * largest_group_logical

    out.mkdir(parents=True, exist_ok=False)
    events = out / "events.jsonl"
    create_json(out / "started.json", {"schema": "historical-binary-cow-group-compression-run-v1", "status": "STARTED", "plan_ref": exact_ref(plan_path), "group_count": len(groups), "candidate_count": plan["candidate_count"], "campaign_admission": False, "query_invoked": False, "reserve_access": False, "source_or_gate_changed": False, "started_utc_ns": time.time_ns()})
    append_event(events, {"state": "STARTED", "utc_ns": time.time_ns(), "plan_sha256": PLAN_SHA256})
    recovery_root = CAP / RECOVERY_REL
    staging_root = CAP / STAGING_REL
    recovery_root.mkdir(parents=True, exist_ok=False)
    staging_root.mkdir(parents=True, exist_ok=False)
    group_results = []
    initial_free = shutil.disk_usage(CAP).free

    with campaign_lock(CAP):
        check_running_processes(candidate_paths)
        checked = [[check_member(member) for member in group["members"]] for group in groups]
        free = shutil.disk_usage(CAP).free
        if free < required:
            raise RuntimeError(f"TEMP_MARGIN_UNAVAILABLE_AFTER_LOCK: {free} < {required}")
        append_event(events, {"state": "LOCKED_FULL_PREFLIGHT_PASSED", "utc_ns": time.time_ns(), "free_bytes": free, "required_free_bytes": required})

        for group_index, (group, checked_members) in enumerate(zip(groups, checked), start=1):
            group_token = f"group-{group_index:02d}-{group['sha256']}"
            group_stage = staging_root / group_token
            group_recovery = recovery_root / group_token
            group_stage.mkdir(parents=True, exist_ok=False)
            group_recovery.mkdir(parents=True, exist_ok=False)
            group_log = out / "groups" / f"{group_token}.jsonl"
            group_total = sum(before["logical_bytes"] for _, before in checked_members)
            group_required = TEMP_MARGIN_BYTES + 2 * group_total
            free_before_group = shutil.disk_usage(CAP).free
            if free_before_group < group_required:
                raise RuntimeError(f"TEMP_MARGIN_UNAVAILABLE_BEFORE_{group_token}: {free_before_group} < {group_required}")
            originals = [path for path, _ in checked_members]
            original_info = [before for _, before in checked_members]
            original_ids = {(info["device"], info["inode"]) for info in original_info}
            staged_ids: set[tuple[int, int]] = set()

            append_event(group_log, {"state": "GROUP_STAGING_STARTED", "utc_ns": time.time_ns(), "sha256": group["sha256"], "member_paths": [m["path"] for m in group["members"]], "free_bytes_before": free_before_group, "required_free_bytes": group_required})
            seed = group_stage / "compressed-seed.bin"
            seed_before = original_info[0]
            ditto = subprocess.run(["/usr/bin/ditto", "--hfsCompression", str(originals[0]), str(seed)], capture_output=True, text=True, timeout=600, check=False)
            if ditto.returncode != 0 or digest(seed) != group["sha256"]:
                raise RuntimeError(f"DITTO_OR_SEED_SHA_FAILED_{group_token}: {ditto.stderr[-1000:]}")
            restore_metadata(seed, seed_before)
            seed_info = verify_compressed_copy(seed, group["sha256"], seed_before, "SEED", original_ids)
            staged_ids.add((seed_info["device"], seed_info["inode"]))
            fsync_file(seed)
            fsync_dir(group_stage)
            append_event(group_log, {"state": "COMPRESSED_SEED_VERIFIED", "utc_ns": time.time_ns(), "path": str(seed.relative_to(CAP)), "stat": seed_info, "sha256": digest(seed)})

            staged_members = []
            for member_index, (member, source, before) in enumerate(zip(group["members"], originals, original_info), start=1):
                name = f"member-{member_index:02d}.bin"
                temp = group_stage / name
                backup = group_recovery / name
                clone = clone_copy(seed, temp)
                if clone.returncode != 0 or digest(temp) != group["sha256"]:
                    raise RuntimeError(f"MEMBER_COW_CLONE_FAILED_{group_token}_{member_index}: {clone.stderr[-1000:]}")
                restore_metadata(temp, before)
                temp_info = verify_compressed_copy(temp, group["sha256"], before, "MEMBER_TEMP", original_ids | staged_ids)
                temp_id = (temp_info["device"], temp_info["inode"])
                staged_ids.add(temp_id)

                recovery = clone_copy(temp, backup)
                if recovery.returncode != 0 or digest(backup) != group["sha256"]:
                    raise RuntimeError(f"PRIVATE_RECOVERY_COW_CLONE_FAILED_{group_token}_{member_index}: {recovery.stderr[-1000:]}")
                restore_metadata(backup, before)
                backup_info = verify_compressed_copy(backup, group["sha256"], before, "PRIVATE_RECOVERY", original_ids | staged_ids)
                backup_id = (backup_info["device"], backup_info["inode"])
                staged_ids.add(backup_id)
                fsync_file(temp)
                fsync_file(backup)
                fsync_dir(group_stage)
                fsync_dir(group_recovery)
                staged_members.append({"member": member, "source": source, "before": before, "temp": temp, "temp_info": temp_info, "backup": backup, "backup_info": backup_info})
                append_event(group_log, {"state": "MEMBER_TEMP_AND_RECOVERY_VERIFIED", "utc_ns": time.time_ns(), "index": member_index, "source_ref": {"path": member["path"], "bytes": before["logical_bytes"], "sha256": group["sha256"]}, "temp_path": str(temp.relative_to(CAP)), "temp_stat": temp_info, "recovery_path": str(backup.relative_to(CAP)), "recovery_stat": backup_info})

            # Before replacement, prove all staged identities are pairwise distinct and each
            # source still matches its original inode, full hash, metadata, and lsof state.
            if len(staged_ids) != 1 + 2 * len(staged_members):
                raise RuntimeError(f"STAGED_INODES_NOT_ALL_DISTINCT_{group_token}")
            check_running_processes(candidate_paths)
            if digest(seed) != group["sha256"] or file_info(seed) != seed_info:
                raise RuntimeError(f"COMPRESSED_SEED_CHANGED_BEFORE_GROUP_INTENT_{group_token}")
            for staged in staged_members:
                if digest(staged["temp"]) != group["sha256"] or file_info(staged["temp"]) != staged["temp_info"]:
                    raise RuntimeError(f"MEMBER_TEMP_CHANGED_BEFORE_GROUP_INTENT_{group_token}:{staged['member']['path']}")
                if digest(staged["backup"]) != group["sha256"] or file_info(staged["backup"]) != staged["backup_info"]:
                    raise RuntimeError(f"RECOVERY_COPY_CHANGED_BEFORE_GROUP_INTENT_{group_token}:{staged['member']['path']}")
            for member, source, before in zip(group["members"], originals, original_info):
                assert_unopened(source)
                if digest(source) != member["sha256"] or file_info(source) != before:
                    raise RuntimeError(f"SOURCE_CHANGED_BEFORE_GROUP_REPLACE_{group_token}:{member['path']}")

            # Durable group-level intent is written only after every seed, member temp,
            # and private recovery copy is complete and fsynced.
            append_event(group_log, {"state": "GROUP_REPLACEMENT_INTENT_DURABLE", "utc_ns": time.time_ns(), "sha256": group["sha256"], "member_count": len(staged_members), "seed_path": str(seed.relative_to(CAP)), "all_member_temps_and_recovery_copies_staged": True})
            append_event(events, {"state": "GROUP_REPLACEMENT_INTENT_DURABLE", "group": group_token, "utc_ns": time.time_ns()})

            replacements = []
            for member_index, staged in enumerate(staged_members, start=1):
                source = staged["source"]
                temp = staged["temp"]
                before = staged["before"]
                if digest(temp) != group["sha256"] or file_info(temp) != staged["temp_info"]:
                    raise RuntimeError(f"MEMBER_TEMP_CHANGED_DURING_GROUP_REPLACE_{group_token}_{member_index}")
                if digest(staged["backup"]) != group["sha256"] or file_info(staged["backup"]) != staged["backup_info"]:
                    raise RuntimeError(f"RECOVERY_COPY_CHANGED_DURING_GROUP_REPLACE_{group_token}_{member_index}")
                assert_unopened(source)
                if digest(source) != group["sha256"] or file_info(source) != before:
                    raise RuntimeError(f"SOURCE_CHANGED_DURING_GROUP_REPLACE_{group_token}:{staged['member']['path']}")
                append_event(group_log, {"state": "MEMBER_REPLACEMENT_STARTED", "utc_ns": time.time_ns(), "index": member_index, "path": staged["member"]["path"], "sha256": group["sha256"]})
                os.replace(temp, source)
                fsync_dir(source.parent)
                after = file_info(source)
                if digest(source) != group["sha256"]:
                    raise RuntimeError(f"REPLACED_SHA_MISMATCH_{group_token}_{member_index}")
                if after["logical_bytes"] != before["logical_bytes"] or after["nlink"] != 1 or not (after["flags"] & UF_COMPRESSED) or (after["flags"] & ~UF_COMPRESSED) != before["flags"]:
                    raise RuntimeError(f"REPLACED_SIZE_LINK_OR_FLAG_INVALID_{group_token}_{member_index}")
                for key in ("mode", "uid", "gid", "mtime_ns", "xattr_sha256"):
                    if after[key] != before[key]:
                        raise RuntimeError(f"REPLACED_METADATA_DRIFT_{key}_{group_token}_{member_index}")
                if (after["device"], after["inode"]) in original_ids:
                    raise RuntimeError(f"REPLACED_INODE_NOT_DISTINCT_{group_token}_{member_index}")
                replacement = {"index": member_index, "path": staged["member"]["path"], "sha256": group["sha256"], "before": before, "after": after, "private_recovery_copy": {"path": str(staged["backup"].relative_to(CAP)), "sha256": digest(staged["backup"]), "stat": staged["backup_info"]}}
                replacements.append(replacement)
                append_event(group_log, {"state": "MEMBER_REPLACED_AND_VERIFIED", "utc_ns": time.time_ns(), "result": replacement})

            final_ids = set()
            for member, source, before in zip(group["members"], originals, original_info):
                assert_unopened(source)
                after = file_info(source)
                if digest(source) != group["sha256"] or after["nlink"] != 1 or not (after["flags"] & UF_COMPRESSED):
                    raise RuntimeError(f"FINAL_MEMBER_VERIFICATION_FAILED_{group_token}:{member['path']}")
                for key in ("logical_bytes", "mode", "uid", "gid", "mtime_ns", "xattr_sha256"):
                    if after[key] != before[key]:
                        raise RuntimeError(f"FINAL_MEMBER_METADATA_DRIFT_{key}_{group_token}:{member['path']}")
                identity = (after["device"], after["inode"])
                if identity in final_ids:
                    raise RuntimeError(f"FINAL_GROUP_INODES_NOT_DISTINCT_{group_token}")
                final_ids.add(identity)
            if len(final_ids) != len(group["members"]):
                raise RuntimeError(f"FINAL_GROUP_INODE_COUNT_INVALID_{group_token}")

            group_result = {"sha256": group["sha256"], "member_count": len(group["members"]), "logical_bytes_preserved": group_total, "seed": {"path": str(seed.relative_to(CAP)), "sha256": digest(seed), "stat": seed_info}, "members": replacements, "private_recovery_copies_retained": len(staged_members), "final_distinct_inode_count": len(final_ids), "free_bytes_before": free_before_group, "free_bytes_after": shutil.disk_usage(CAP).free}
            group_results.append(group_result)
            append_event(group_log, {"state": "GROUP_REPLACED_AND_FULLY_VERIFIED", "utc_ns": time.time_ns(), "result": group_result})
            append_event(events, {"state": "GROUP_REPLACED_AND_FULLY_VERIFIED", "group": group_token, "utc_ns": time.time_ns()})

    result = {
        "schema": "historical-binary-cow-group-compression-result-v1",
        "status": "ALL_SELECTED_HISTORICAL_ELF_GROUPS_REENCODED_LOGICAL_IDENTITY_AND_DISTINCT_INODES_VERIFIED",
        "plan_ref": exact_ref(plan_path),
        "group_count": len(group_results),
        "count": sum(group["member_count"] for group in group_results),
        "logical_bytes_preserved": sum(group["logical_bytes_preserved"] for group in group_results),
        "allocated_bytes_before": plan["selected_allocated_bytes"],
        "allocated_bytes_after": sum(member["after"]["allocated_bytes"] for group in group_results for member in group["members"]),
        "allocation_reduction_bytes": plan["selected_allocated_bytes"] - sum(member["after"]["allocated_bytes"] for group in group_results for member in group["members"]),
        "observed_free_bytes_before_first": initial_free,
        "observed_free_bytes_after_last": shutil.disk_usage(CAP).free,
        "compressed_seeds_retained": len(group_results),
        "private_compressed_cow_recovery_copies_retained": sum(group["private_recovery_copies_retained"] for group in group_results),
        "files_deleted": 0,
        "hardlinks_created": 0,
        "clone_backend": "clonefile(2)",
        "clone_fallback_allowed": False,
        "binaries_executed": False,
        "campaign_admission": False,
        "query_invoked": False,
        "reserve_access": False,
        "source_or_gate_changed": False,
        "groups": group_results,
    }
    create_json(out / "result.json", result)
    append_event(events, {"state": result["status"], "utc_ns": time.time_ns(), "result_sha256": digest(out / "result.json")})
    create_json(out / "terminal.json", {"schema": "historical-binary-cow-group-compression-terminal-v1", "status": result["status"], "result_ref": exact_ref(out / "result.json"), "completed_utc_ns": time.time_ns(), "campaign_admission": False, "query_invoked": False, "reserve_access": False, "source_or_gate_changed": False})
    return result


def main() -> None:
    parser = argparse.ArgumentParser()
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--preflight-only", action="store_true")
    modes.add_argument("--execute", action="store_true")
    args = parser.parse_args()
    try:
        result = run(execute=args.execute)
        keys = ("status", "group_count", "count", "free_bytes", "required_free_bytes", "theoretical_allocated_bytes", "logical_bytes_preserved", "allocated_bytes_before", "allocated_bytes_after", "allocation_reduction_bytes", "observed_free_bytes_before_first", "observed_free_bytes_after_last", "compressed_seeds_retained", "private_compressed_cow_recovery_copies_retained")
        print(json.dumps({key: result[key] for key in keys if key in result}, sort_keys=True))
    except Exception as error:
        out = CAP / OUT_REL
        if args.execute and out.exists() and not (out / "terminal.json").exists():
            write_error_receipts(out, error, "historical-binary-cow-group-compression")
        raise


if __name__ == "__main__":
    main()
