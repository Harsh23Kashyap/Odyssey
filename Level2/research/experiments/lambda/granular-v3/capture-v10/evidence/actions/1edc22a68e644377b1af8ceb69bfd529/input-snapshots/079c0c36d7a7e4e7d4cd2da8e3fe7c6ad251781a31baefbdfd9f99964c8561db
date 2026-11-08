"""Re-encode only the pinned closed-action command logs, preserving all logical bytes."""
from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
import uuid

CAP = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(CAP / "python"))
from actions import campaign_lock  # noqa: E402

PLAN_REL = Path("Q/closed-action-log-compression-v1/plan.json")
PLAN_SHA256 = "3ff3ed6617ba12e77b72f3bd6bf38a5e9b950160a0915c83b3d2639847cf2c25"
OUT_REL = Path("Q/closed-action-log-compression-v1/applied-v1")
RECOVERY_REL = OUT_REL / "private-compressed-recovery-copies"
FLOOR_TEMP_MARGIN = 64 * 1024**2
COMPRESSION_FLAG = 32
MIN_ALLOCATED_BYTES = 4 * 1024**2
MAX_FILES = 16
MAX_LOGICAL_BYTES = 1024**3


def sha(path: Path) -> str:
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


def info(path: Path) -> dict:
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
        relative = path.relative_to(CAP)
    except ValueError:
        return False
    current = CAP
    for component in relative.parts:
        current = current / component
        current.lstat()
        if current.is_symlink():
            return False
    return path.is_file()


def assert_unopened(path: Path) -> None:
    result = subprocess.run(["/usr/sbin/lsof", "-Fpn", "--", str(path.resolve())], capture_output=True, text=True, timeout=30, check=False)
    if result.returncode != 1 or result.stdout.strip() or result.stderr.strip():
        raise RuntimeError(f"OPEN_HANDLE_OR_LSOF_UNCERTAIN: {path}: rc={result.returncode}")


def exact_ref(path: Path) -> dict:
    return {"path": path.relative_to(CAP).as_posix(), "bytes": path.stat().st_size, "sha256": sha(path)}


def contains_sensitive_argv(value: object) -> bool:
    if isinstance(value, dict):
        for key, nested in value.items():
            if key.lower() in {"args", "argv", "arguments"}:
                rendered = json.dumps(nested, sort_keys=True).lower()
                if any(token in rendered for token in ("reserve", "sealed", "sensitive")):
                    return True
            if contains_sensitive_argv(nested):
                return True
    elif isinstance(value, list):
        return any(contains_sensitive_argv(item) for item in value)
    return False


def load_plan() -> tuple[dict, Path]:
    path = CAP / PLAN_REL
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != PLAN_SHA256:
        raise RuntimeError("PLAN_SHA256_MISMATCH")
    plan = json.loads(raw)
    rows = plan.get("candidates", [])
    if (
        plan.get("schema") != "closed-action-command-log-compression-plan-v1"
        or plan.get("status") != "READ_ONLY_CANDIDATE_PLAN_NOT_APPLIED"
        or len(rows) != 10
        or len(rows) > MAX_FILES
        or plan.get("scope", {}).get("candidate_count") != len(rows)
        or plan.get("authority", {}).get("compression_performed") is not False
        or plan.get("authority", {}).get("reserve_access") is not False
        or sum(row["file"]["logical_bytes"] for row in rows) > MAX_LOGICAL_BYTES
    ):
        raise RuntimeError("PLAN_SCHEMA_OR_SCOPE_MISMATCH")
    return plan, path


def check_candidate(item: dict) -> tuple[Path, dict, dict, dict]:
    row = item["file"]
    rel = Path(row["path"])
    if len(rel.parts) != 4 or rel.parts[:2] != ("evidence", "actions") or rel.parts[3] not in ("command.stdout.log", "command.stderr.log"):
        raise RuntimeError(f"PATH_OUTSIDE_COMMAND_LOG_SCOPE: {rel}")
    action = item["action"]
    action_id = action.get("action_id")
    if rel.parts[2] != action_id:
        raise RuntimeError(f"ACTION_ID_PATH_MISMATCH: {rel}")
    path = CAP / rel
    if not safe_regular(path):
        raise RuntimeError(f"NONREGULAR_OR_SYMLINK: {rel}")
    if sha(path) != row["sha256"]:
        raise RuntimeError(f"LOG_SHA_DRIFT: {rel}")
    before = info(path)
    for key in ("logical_bytes", "allocated_bytes", "inode", "device", "nlink", "mode", "uid", "gid", "mtime_ns", "flags", "xattr_sha256"):
        if before[key] != row[key]:
            raise RuntimeError(f"STAT_DRIFT_{key}: {rel}")
    if before["allocated_bytes"] < MIN_ALLOCATED_BYTES or before["nlink"] != 1 or before["flags"] & COMPRESSION_FLAG:
        raise RuntimeError(f"SIZE_LINK_OR_COMPRESSION_STATE_UNEXPECTED: {rel}")

    terminal_ref = action["terminal_ref"]
    terminal_rel = Path("evidence/actions") / action_id / "terminal.json"
    if Path(terminal_ref["path"]) != terminal_rel:
        raise RuntimeError(f"TERMINAL_REF_OUTSIDE_ACTION: {rel}")
    terminal_path = CAP / terminal_rel
    if not safe_regular(terminal_path) or terminal_path.stat().st_size != terminal_ref["bytes"] or sha(terminal_path) != terminal_ref["sha256"]:
        raise RuntimeError(f"TERMINAL_REF_DRIFT: {terminal_path}")
    terminal = json.loads(terminal_path.read_text())
    if terminal.get("status") not in ("SUCCEEDED", "FAILED") or terminal.get("status") != action.get("terminal_status"):
        raise RuntimeError(f"ACTION_TERMINAL_NOT_CLOSED: {terminal_path}")
    operation = str(terminal.get("operation", action.get("operation", ""))).lower()
    if operation != str(action.get("operation", "")).lower() or any(token in operation for token in ("reserve", "sealed", "sensitive")) or contains_sensitive_argv(terminal):
        raise RuntimeError(f"ACTION_TERMINAL_SCOPE_REJECTED: {terminal_path}")

    started_ref = action.get("started_ref")
    started = {}
    if started_ref is not None:
        started_rel = Path("evidence/actions") / action_id / "started.json"
        if Path(started_ref["path"]) != started_rel:
            raise RuntimeError(f"STARTED_REF_OUTSIDE_ACTION: {rel}")
        started_path = CAP / started_rel
        if not safe_regular(started_path) or started_path.stat().st_size != started_ref["bytes"] or sha(started_path) != started_ref["sha256"]:
            raise RuntimeError(f"STARTED_REF_DRIFT: {started_path}")
        started = json.loads(started_path.read_text())
        if any(token in str(started.get("operation", "")).lower() for token in ("reserve", "sealed", "sensitive")) or contains_sensitive_argv(started):
            raise RuntimeError(f"ACTION_START_SCOPE_REJECTED: {started_path}")
    assert_unopened(path)
    return path, before, terminal, started


def restore_metadata(path: Path, before: dict) -> None:
    os.chown(path, before["uid"], before["gid"], follow_symlinks=False)
    os.chmod(path, before["mode"] & 0o7777, follow_symlinks=False)
    os.utime(path, ns=(path.stat().st_atime_ns, before["mtime_ns"]), follow_symlinks=False)


def run(*, execute: bool) -> dict:
    plan, plan_path = load_plan()
    out = CAP / OUT_REL
    if out.exists() or out.is_symlink():
        raise RuntimeError("APPLY_OUTPUT_ALREADY_EXISTS_NO_RESUME")
    rows = plan["candidates"]
    largest = max(row["file"]["logical_bytes"] for row in rows)
    required = FLOOR_TEMP_MARGIN + 2 * largest
    if not execute:
        with campaign_lock(CAP):
            checked = [check_candidate(item) for item in rows]
            free = shutil.disk_usage(CAP).free
            if free < required:
                raise RuntimeError(f"TEMP_MARGIN_UNAVAILABLE: {free} < {required}")
            return {"status": "PREFLIGHT_ONLY_PASSED_NO_COMPRESSION", "count": len(checked), "free_bytes": free, "required_free_bytes": required, "mutations": 0, "campaign_admission": False, "query_invoked": False, "reserve_access": False}

    out.mkdir(parents=True, exist_ok=False)
    events = out / "events.jsonl"
    create_json(out / "started.json", {"schema": "closed-action-log-compression-run-v1", "status": "STARTED", "plan_ref": exact_ref(plan_path), "candidate_count": len(rows), "campaign_admission": False, "query_invoked": False, "reserve_access": False, "source_or_gate_changed": False, "started_utc_ns": time.time_ns()})
    append_event(events, {"state": "STARTED", "utc_ns": time.time_ns(), "plan_sha256": PLAN_SHA256})
    recovery = CAP / RECOVERY_REL
    recovery.mkdir(parents=True, exist_ok=False)
    results = []
    initial_free = shutil.disk_usage(CAP).free
    with campaign_lock(CAP):
        checked = [check_candidate(item) for item in rows]
        append_event(events, {"state": "LOCKED_FULL_PREFLIGHT_PASSED", "utc_ns": time.time_ns(), "free_bytes": initial_free})
        for index, (item, (source, before, terminal, started_doc)) in enumerate(zip(rows, checked), start=1):
            source, before, terminal, started_doc = check_candidate(item)
            free_before = shutil.disk_usage(CAP).free
            per_file_required = FLOOR_TEMP_MARGIN + 2 * before["logical_bytes"]
            if free_before < per_file_required:
                raise RuntimeError(f"TEMP_MARGIN_UNAVAILABLE_BEFORE_FILE_{index}: {free_before} < {per_file_required}")
            row = item["file"]
            token = f"{index:02d}-{row['sha256']}"
            log = out / "per-file" / f"{token}.jsonl"
            temp = source.with_name(f".{source.name}.compressed-{uuid.uuid4().hex}.tmp")
            backup = recovery / f"{token}.log"
            append_event(log, {"state": "FILE_INTENT_DURABLE", "utc_ns": time.time_ns(), "log_ref": {"path": row["path"], "bytes": row["logical_bytes"], "sha256": row["sha256"]}, "action_terminal_ref": item["action"]["terminal_ref"], "action_started_ref": item["action"].get("started_ref"), "source_stat_before": before, "temporary_path": str(temp.relative_to(CAP)), "private_recovery_copy_path": str(backup.relative_to(CAP)), "free_bytes_before": free_before, "temporary_margin_required_bytes": per_file_required})
            append_event(events, {"state": "FILE_INTENT_DURABLE", "index": index, "sha256": row["sha256"], "utc_ns": time.time_ns()})

            ditto = subprocess.run(["/usr/bin/ditto", "--hfsCompression", str(source), str(temp)], capture_output=True, text=True, timeout=600, check=False)
            if ditto.returncode != 0 or sha(temp) != row["sha256"]:
                raise RuntimeError(f"DITTO_OR_TEMP_SHA_FAILED_FILE_{index}: {ditto.stderr[-1000:]}")
            temp_info = info(temp)
            if temp_info["logical_bytes"] != before["logical_bytes"] or temp_info["nlink"] != 1 or not (temp_info["flags"] & COMPRESSION_FLAG):
                raise RuntimeError(f"TEMP_NOT_PRIVATE_COMPRESSED_FILE_{index}")
            restore_metadata(temp, before)
            temp_info = info(temp)
            for key in ("logical_bytes", "mode", "uid", "gid", "mtime_ns", "xattr_sha256"):
                if temp_info[key] != before[key]:
                    raise RuntimeError(f"TEMP_METADATA_DRIFT_{key}_FILE_{index}")
            if not (temp_info["flags"] & COMPRESSION_FLAG):
                raise RuntimeError(f"TEMP_COMPRESSION_FLAG_LOST_FILE_{index}")
            with temp.open("rb") as stream:
                os.fsync(stream.fileno())
            fsync_dir(temp.parent)
            append_event(log, {"state": "COMPRESSED_TEMP_VERIFIED", "utc_ns": time.time_ns(), "sha256": sha(temp), "stat": temp_info})

            cp = subprocess.run(["/bin/cp", "-c", "-p", str(temp), str(backup)], capture_output=True, text=True, timeout=600, check=False)
            if cp.returncode != 0 or sha(backup) != row["sha256"]:
                raise RuntimeError(f"RECOVERY_COPY_FAILED_FILE_{index}: {cp.stderr[-1000:]}")
            backup_info = info(backup)
            for key in ("logical_bytes", "mode", "uid", "gid", "mtime_ns", "xattr_sha256"):
                if backup_info[key] != before[key]:
                    raise RuntimeError(f"RECOVERY_METADATA_DRIFT_{key}_FILE_{index}")
            if backup_info["nlink"] != 1 or not (backup_info["flags"] & COMPRESSION_FLAG):
                raise RuntimeError(f"RECOVERY_COPY_NOT_PRIVATE_COMPRESSED_FILE_{index}")
            with backup.open("rb") as stream:
                os.fsync(stream.fileno())
            fsync_dir(recovery)
            append_event(log, {"state": "PRIVATE_COMPRESSED_RECOVERY_COPY_VERIFIED", "utc_ns": time.time_ns(), "stat": backup_info, "sha256": sha(backup)})

            if sha(source) != row["sha256"] or info(source) != before:
                raise RuntimeError(f"SOURCE_CHANGED_BEFORE_REPLACE_FILE_{index}")
            assert_unopened(source)
            append_event(log, {"state": "REPLACEMENT_STARTED", "utc_ns": time.time_ns(), "sha256": row["sha256"]})
            os.replace(temp, source)
            fsync_dir(source.parent)
            after = info(source)
            if sha(source) != row["sha256"]:
                raise RuntimeError(f"REPLACED_SHA_MISMATCH_FILE_{index}")
            for key in ("logical_bytes", "mode", "uid", "gid", "mtime_ns", "xattr_sha256"):
                if after[key] != before[key]:
                    raise RuntimeError(f"REPLACED_METADATA_DRIFT_{key}_FILE_{index}")
            if after["nlink"] != 1 or not (after["flags"] & COMPRESSION_FLAG):
                raise RuntimeError(f"REPLACED_COMPRESSION_OR_LINK_STATE_INVALID_FILE_{index}")
            result_row = {"index": index, "log_ref": {"path": row["path"], "bytes": row["logical_bytes"], "sha256": row["sha256"]}, "action_terminal_ref": item["action"]["terminal_ref"], "before": before, "after": after, "private_compressed_recovery_copy": {"path": str(backup.relative_to(CAP)), "bytes": backup.stat().st_size, "sha256": sha(backup), "allocated_bytes": backup.stat().st_blocks * 512}, "allocation_reduction_bytes": before["allocated_bytes"] - after["allocated_bytes"], "free_bytes_before": free_before, "free_bytes_after": shutil.disk_usage(CAP).free}
            append_event(log, {"state": "REPLACED_AND_REVERIFIED", "utc_ns": time.time_ns(), "result": result_row})
            append_event(events, {"state": "REPLACED_AND_REVERIFIED", "index": index, "sha256": row["sha256"], "utc_ns": time.time_ns()})
            results.append(result_row)

    result = {"schema": "closed-action-log-compression-result-v1", "status": "ALL_CLOSED_ACTION_LOGS_REENCODED_LOGICAL_IDENTITY_VERIFIED", "plan_ref": exact_ref(plan_path), "count": len(results), "logical_bytes_preserved": sum(row["after"]["logical_bytes"] for row in results), "allocated_bytes_before": sum(row["before"]["allocated_bytes"] for row in results), "allocated_bytes_after": sum(row["after"]["allocated_bytes"] for row in results), "allocation_reduction_bytes": sum(row["allocation_reduction_bytes"] for row in results), "observed_free_bytes_before_first": initial_free, "observed_free_bytes_after_last": shutil.disk_usage(CAP).free, "private_compressed_recovery_copies_retained": len(results), "files_deleted": 0, "log_contents_printed_or_parsed": False, "campaign_admission": False, "query_invoked": False, "reserve_access": False, "source_or_gate_changed": False, "files": results}
    create_json(out / "result.json", result)
    append_event(events, {"state": result["status"], "utc_ns": time.time_ns(), "result_sha256": sha(out / "result.json")})
    create_json(out / "terminal-v1.json", {"schema": "closed-action-log-compression-terminal-v1", "status": result["status"], "result_ref": exact_ref(out / "result.json"), "completed_utc_ns": time.time_ns(), "campaign_admission": False, "query_invoked": False, "reserve_access": False, "source_or_gate_changed": False})
    return result


def main() -> None:
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--preflight-only", action="store_true")
    group.add_argument("--execute", action="store_true")
    args = parser.parse_args()
    try:
        result = run(execute=args.execute)
        keys = ("status", "count", "free_bytes", "required_free_bytes", "logical_bytes_preserved", "allocated_bytes_before", "allocated_bytes_after", "allocation_reduction_bytes", "observed_free_bytes_before_first", "observed_free_bytes_after_last", "private_compressed_recovery_copies_retained")
        print(json.dumps({key: result[key] for key in keys if key in result}, sort_keys=True))
    except Exception as error:
        out = CAP / OUT_REL
        if args.execute and out.exists() and not (out / "terminal-v1.json").exists():
            create_json(out / "terminal-v1.json", {"schema": "closed-action-log-compression-terminal-v1", "status": "STOPPED_ON_DRIFT_OR_IO_ERROR_NO_AUTOMATIC_RETRY", "error_type": type(error).__name__, "error": str(error), "completed_utc_ns": time.time_ns(), "partial_state_requires_review": True, "campaign_admission": False, "query_invoked": False, "reserve_access": False, "source_or_gate_changed": False})
        raise


if __name__ == "__main__":
    main()
