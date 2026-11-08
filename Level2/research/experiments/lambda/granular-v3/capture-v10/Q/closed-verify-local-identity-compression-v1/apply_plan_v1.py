"""Apply one reviewed APFS transparent-reencoding plan to closed identity files.

This preserves every logical byte at the existing action output path. It does
not remove evidence or modify source, build, gate, trace, or reserve material.
"""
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

PLAN_REL = Path("Q/closed-verify-local-identity-compression-v1/plan-v1.json")
PLAN_SHA256 = "578e83c5d07d2c282f253f482dc80c6ea9c946aede92d7a9c06f5501d98bcfc9"
OUT_REL = Path("Q/closed-verify-local-identity-compression-v1/applied-v1")
PRIVATE_REL = OUT_REL / "private-compressed-recovery-copies"
FLOOR_BYTES = 48 * 1024**3
TEMP_MARGIN_BYTES = 64 * 1024**2
COMPRESSION_FLAG = 32


def digest(path: Path) -> str:
    value = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            value.update(block)
    return value.hexdigest()


def write_all(fd: int, data: bytes) -> None:
    view = memoryview(data)
    while view:
        written = os.write(fd, view)
        if written <= 0:
            raise OSError("SHORT_WRITE")
        view = view[written:]


def fsync_dir(path: Path) -> None:
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def create_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() or path.is_symlink():
        raise RuntimeError(f"OUTPUT_ALREADY_EXISTS: {path}")
    data = (json.dumps(value, sort_keys=True, indent=2, allow_nan=False) + "\n").encode()
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        write_all(fd, data)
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
    attrs = {}
    names = subprocess.run(["/usr/bin/xattr", str(path)], capture_output=True, text=True, timeout=20, check=True).stdout.splitlines()
    for name in sorted(names):
        value = subprocess.run(["/usr/bin/xattr", "-p", name, str(path)], capture_output=True, timeout=20, check=True).stdout
        attrs[name] = hashlib.sha256(value).hexdigest()
    return {
        "logical_bytes": st.st_size,
        "allocated_bytes": st.st_blocks * 512,
        "inode": st.st_ino,
        "nlink": st.st_nlink,
        "mode": st.st_mode,
        "uid": st.st_uid,
        "gid": st.st_gid,
        "mtime_ns": st.st_mtime_ns,
        "flags": getattr(st, "st_flags", None),
        "xattr_sha256": attrs,
    }


def exact_ref(path: Path) -> dict:
    return {"path": str(path.relative_to(CAP)), "bytes": path.stat().st_size, "sha256": digest(path)}


def safe_regular(path: Path) -> bool:
    current = CAP
    try:
        relative = path.relative_to(CAP)
    except ValueError:
        return False
    for component in relative.parts:
        current = current / component
        st = current.lstat()
        if os.path.islink(current):
            return False
    return path.is_file()


def assert_no_open_handles(path: Path) -> None:
    result = subprocess.run(
        ["/usr/sbin/lsof", "-Fpn", "--", str(path.resolve())],
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )
    if result.returncode == 1 and not result.stdout.strip() and not result.stderr.strip():
        return
    raise RuntimeError(f"OPEN_HANDLE_OR_LSOF_UNCERTAIN: {path}: rc={result.returncode}")


def load_plan() -> tuple[dict, Path]:
    path = CAP / PLAN_REL
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != PLAN_SHA256:
        raise RuntimeError("PLAN_SHA256_MISMATCH")
    plan = json.loads(raw)
    rows = plan.get("inventory", {}).get("candidate_files", [])
    if (
        plan.get("schema") != "closed-public-verify-local-identity-apfs-compression-plan-v1"
        or plan.get("status") != "READ_ONLY_CANDIDATE_PLAN_NOT_APPLIED"
        or len(rows) != 23
        or len(rows) > 40
        or plan.get("selection", {}).get("eligible_count") != len(rows)
        or plan.get("authority", {}).get("compression_performed") is not False
    ):
        raise RuntimeError("PLAN_SCHEMA_OR_SCOPE_MISMATCH")
    return plan, path


def check_candidate(row: dict) -> tuple[Path, Path, dict]:
    ref = row["identity_ref"]
    identity = CAP / ref["path"]
    terminal = CAP / row["terminal_ref"]["path"]
    if not safe_regular(identity) or not safe_regular(terminal):
        raise RuntimeError(f"NONREGULAR_OR_SYMLINK: {identity}")
    if "reserve" in identity.parts or "sealed" in identity.parts:
        raise RuntimeError(f"PROTECTED_PATH: {identity}")
    if digest(identity) != ref["sha256"] or identity.stat().st_size != ref["bytes"]:
        raise RuntimeError(f"IDENTITY_BYTES_DRIFT: {identity}")
    if digest(terminal) != row["terminal_ref"]["sha256"] or terminal.stat().st_size != row["terminal_ref"]["bytes"]:
        raise RuntimeError(f"TERMINAL_BYTES_DRIFT: {terminal}")
    terminal_doc = json.loads(terminal.read_text())
    if (terminal_doc.get("operation"), terminal_doc.get("status"), terminal_doc.get("exit_code")) != ("verify-local", "SUCCEEDED", 0):
        raise RuntimeError(f"TERMINAL_NOT_CLOSED_PUBLIC_VERIFY: {terminal}")
    output = row["terminal_output_ref"]
    match = next((item for item in terminal_doc.get("outputs", []) if item.get("path") == ref["path"]), None)
    if match != output or output.get("sha256") != ref["sha256"] or output.get("bytes") != ref["bytes"]:
        raise RuntimeError(f"TERMINAL_OUTPUT_JOIN_MISMATCH: {identity}")
    before = file_info(identity)
    expected = row["stat"]
    for name in ("logical_bytes", "allocated_bytes", "nlink", "mode", "uid", "gid", "mtime_ns", "flags"):
        if before[name] != expected[name]:
            raise RuntimeError(f"STAT_DRIFT_{name}: {identity}")
    if before["nlink"] != 1 or before["flags"] & COMPRESSION_FLAG:
        raise RuntimeError(f"LINK_OR_COMPRESSION_STATE_UNEXPECTED: {identity}")
    assert_no_open_handles(identity)
    return identity, terminal, before


def set_metadata(path: Path, before: dict) -> None:
    os.chown(path, before["uid"], before["gid"], follow_symlinks=False)
    os.chmod(path, before["mode"] & 0o7777, follow_symlinks=False)
    os.utime(path, ns=(path.stat().st_atime_ns, before["mtime_ns"]), follow_symlinks=False)


def run(*, execute: bool) -> dict:
    plan, plan_path = load_plan()
    out = CAP / OUT_REL
    if out.exists() or out.is_symlink():
        raise RuntimeError(f"OUTPUT_ALREADY_EXISTS: {out}")
    rows = plan["inventory"]["candidate_files"]
    if not execute:
        with campaign_lock(CAP):
            checked = [check_candidate(row) for row in rows]
            free_now = shutil.disk_usage(CAP).free
            required = FLOOR_BYTES + TEMP_MARGIN_BYTES + max(row["stat"]["logical_bytes"] for row in rows)
            if free_now < required:
                raise RuntimeError(f"INSUFFICIENT_FREE_SPACE_FOR_SAFE_TEMP: {free_now} < {required}")
            return {
                "schema": "closed-verify-local-identity-compression-run-v1",
                "status": "PREFLIGHT_ONLY_PASSED_NO_COMPRESSION",
                "candidate_count": len(checked),
                "free_bytes": free_now,
                "required_free_bytes": required,
                "mutations": 0,
                "campaign_admission": False,
                "query_invoked": False,
                "reserve_access": False,
            }
    out.mkdir(parents=True, exist_ok=False)
    events = out / "events.jsonl"
    started = {
        "schema": "closed-verify-local-identity-compression-run-v1",
        "status": "STARTED",
        "plan_ref": exact_ref(plan_path),
        "candidate_count": len(rows),
        "execute_requested": execute,
        "campaign_admission": False,
        "query_invoked": False,
        "reserve_access": False,
        "source_or_gate_changed": False,
        "started_utc_ns": time.time_ns(),
    }
    create_json(out / "started.json", started)
    append_event(events, {"state": "STARTED", "utc_ns": time.time_ns(), "plan_sha256": PLAN_SHA256})
    private = CAP / PRIVATE_REL
    private.mkdir(parents=True, exist_ok=False)
    floor_guard = FLOOR_BYTES + TEMP_MARGIN_BYTES + max(row["stat"]["logical_bytes"] for row in rows)
    initial_free = shutil.disk_usage(CAP).free
    if initial_free < floor_guard:
        raise RuntimeError(f"INSUFFICIENT_FREE_SPACE_FOR_SAFE_TEMP: {initial_free} < {floor_guard}")
    results = []
    with campaign_lock(CAP):
        # Preflight the entire set before the first replacement.
        checked = [check_candidate(row) for row in rows]
        if any(info["nlink"] != 1 for _, _, info in checked):
            raise RuntimeError("LINK_COUNT_CHANGED_DURING_PREFLIGHT")
        append_event(events, {"state": "LOCKED_FULL_PREFLIGHT_PASSED", "utc_ns": time.time_ns(), "free_bytes": initial_free})
        for index, (row, checked_row) in enumerate(zip(rows, checked), start=1):
            identity, terminal, before = checked_row
            # Repeat the output and no-open-handle checks immediately before this file.
            identity, terminal, before = check_candidate(row)
            free_before = shutil.disk_usage(CAP).free
            required_free = FLOOR_BYTES + TEMP_MARGIN_BYTES + before["logical_bytes"]
            if free_before < required_free:
                raise RuntimeError(f"FREE_SPACE_GUARD_BEFORE_FILE_{index}: {free_before} < {required_free}")
            token = f"{index:02d}-{row['action_id']}"
            log = out / "per-file" / f"{token}.jsonl"
            temp = identity.with_name(f".{identity.name}.compressed-{uuid.uuid4().hex}.tmp")
            backup = private / f"{token}.json"
            intent = {
                "state": "FILE_INTENT_DURABLE",
                "utc_ns": time.time_ns(),
                "index": index,
                "identity_ref": row["identity_ref"],
                "terminal_ref": row["terminal_ref"],
                "before_stat": before,
                "temporary_path": str(temp.relative_to(CAP)),
                "private_recovery_copy_path": str(backup.relative_to(CAP)),
                "free_bytes_before": free_before,
                "required_free_bytes": required_free,
            }
            append_event(log, intent)
            append_event(events, {"state": "FILE_INTENT_DURABLE", "index": index, "action_id": row["action_id"], "utc_ns": time.time_ns()})
            ditto = subprocess.run(["/usr/bin/ditto", "--hfsCompression", str(identity), str(temp)], capture_output=True, text=True, timeout=120, check=False)
            if ditto.returncode != 0:
                raise RuntimeError(f"DITTO_FAILED_FILE_{index}: {ditto.stderr[-1000:]}")
            if digest(temp) != row["identity_ref"]["sha256"]:
                raise RuntimeError(f"TEMP_SHA_MISMATCH_FILE_{index}")
            temp_stat = file_info(temp)
            if temp_stat["logical_bytes"] != before["logical_bytes"] or temp_stat["nlink"] != 1 or not (temp_stat["flags"] & COMPRESSION_FLAG):
                raise RuntimeError(f"TEMP_COMPRESSION_OR_SIZE_CHECK_FAILED_FILE_{index}")
            # ditto should preserve the metadata; normalize only fields explicitly approved.
            set_metadata(temp, before)
            temp_stat = file_info(temp)
            for name in ("logical_bytes", "mode", "uid", "gid", "mtime_ns", "xattr_sha256"):
                if temp_stat[name] != before[name]:
                    raise RuntimeError(f"TEMP_METADATA_MISMATCH_{name}_FILE_{index}")
            if not (temp_stat["flags"] & COMPRESSION_FLAG):
                raise RuntimeError(f"TEMP_LOST_COMPRESSION_FLAG_FILE_{index}")
            with temp.open("rb") as stream:
                os.fsync(stream.fileno())
            append_event(log, {"state": "COMPRESSED_TEMP_VERIFIED", "utc_ns": time.time_ns(), "sha256": digest(temp), "stat": temp_stat})

            cp = subprocess.run(["/bin/cp", "-c", "-p", str(temp), str(backup)], capture_output=True, text=True, timeout=120, check=False)
            if cp.returncode != 0:
                raise RuntimeError(f"RECOVERY_CLONE_FAILED_FILE_{index}: {cp.stderr[-1000:]}")
            if digest(backup) != row["identity_ref"]["sha256"]:
                raise RuntimeError(f"RECOVERY_CLONE_SHA_MISMATCH_FILE_{index}")
            backup_stat = file_info(backup)
            for name in ("logical_bytes", "mode", "uid", "gid", "mtime_ns", "xattr_sha256"):
                if backup_stat[name] != before[name]:
                    raise RuntimeError(f"RECOVERY_CLONE_METADATA_MISMATCH_{name}_FILE_{index}")
            if backup_stat["nlink"] != 1 or not (backup_stat["flags"] & COMPRESSION_FLAG):
                raise RuntimeError(f"RECOVERY_CLONE_NOT_PRIVATE_COMPRESSED_FILE_{index}")
            with backup.open("rb") as stream:
                os.fsync(stream.fileno())
            fsync_dir(private)
            append_event(log, {"state": "PRIVATE_RECOVERY_CLONE_VERIFIED", "utc_ns": time.time_ns(), "sha256": digest(backup), "stat": backup_stat})

            # Last checks immediately before atomic replacement.
            if digest(identity) != row["identity_ref"]["sha256"] or file_info(identity) != before:
                raise RuntimeError(f"SOURCE_CHANGED_BEFORE_REPLACE_FILE_{index}")
            assert_no_open_handles(identity)
            append_event(log, {"state": "REPLACEMENT_STARTED", "utc_ns": time.time_ns(), "source": row["identity_ref"]["path"], "temp_sha256": digest(temp)})
            os.replace(temp, identity)
            fsync_dir(identity.parent)
            after = file_info(identity)
            if digest(identity) != row["identity_ref"]["sha256"]:
                raise RuntimeError(f"REPLACED_IDENTITY_SHA_MISMATCH_FILE_{index}")
            for name in ("logical_bytes", "mode", "uid", "gid", "mtime_ns", "xattr_sha256"):
                if after[name] != before[name]:
                    raise RuntimeError(f"REPLACED_IDENTITY_METADATA_MISMATCH_{name}_FILE_{index}")
            if after["nlink"] != 1 or not (after["flags"] & COMPRESSION_FLAG):
                raise RuntimeError(f"REPLACED_IDENTITY_NOT_PRIVATE_COMPRESSED_FILE_{index}")
            free_after = shutil.disk_usage(CAP).free
            item = {
                "index": index,
                "action_id": row["action_id"],
                "identity_ref": row["identity_ref"],
                "terminal_ref": row["terminal_ref"],
                "before": before,
                "after": after,
                "private_recovery_copy": {"path": str(backup.relative_to(CAP)), "bytes": backup.stat().st_size, "sha256": digest(backup), "allocated_bytes": backup.stat().st_blocks * 512},
                "per_file_allocation_reduction_bytes": before["allocated_bytes"] - after["allocated_bytes"],
                "free_bytes_before": free_before,
                "free_bytes_after": free_after,
                "observed_free_delta_bytes": free_after - free_before,
            }
            append_event(log, {"state": "REPLACED_AND_VERIFIED", "utc_ns": time.time_ns(), "result": item})
            append_event(events, {"state": "REPLACED_AND_VERIFIED", "index": index, "action_id": row["action_id"], "utc_ns": time.time_ns()})
            results.append(item)

    result = {
        "schema": "closed-verify-local-identity-compression-result-v1",
        "status": "ALL_CANDIDATE_IDENTITIES_REENCODED_LOGICAL_BYTES_AND_METADATA_VERIFIED",
        "plan_ref": exact_ref(plan_path),
        "count": len(results),
        "logical_bytes_preserved": sum(x["after"]["logical_bytes"] for x in results),
        "allocated_bytes_before": sum(x["before"]["allocated_bytes"] for x in results),
        "allocated_bytes_after": sum(x["after"]["allocated_bytes"] for x in results),
        "per_file_allocation_reduction_bytes": sum(x["per_file_allocation_reduction_bytes"] for x in results),
        "observed_free_bytes_before_first": initial_free,
        "observed_free_bytes_after_last": shutil.disk_usage(CAP).free,
        "private_compressed_recovery_copies_retained": len(results),
        "files_deleted": 0,
        "campaign_admission": False,
        "query_invoked": False,
        "reserve_access": False,
        "source_or_gate_changed": False,
        "files": results,
    }
    create_json(out / "result.json", result)
    append_event(events, {"state": result["status"], "utc_ns": time.time_ns(), "result_sha256": digest(out / "result.json")})
    terminal = {
        "schema": "closed-verify-local-identity-compression-terminal-v1",
        "status": result["status"],
        "result_ref": exact_ref(out / "result.json"),
        "count": len(results),
        "completed_utc_ns": time.time_ns(),
        "campaign_admission": False,
        "query_invoked": False,
        "reserve_access": False,
        "source_or_gate_changed": False,
    }
    create_json(out / "terminal-v1.json", terminal)
    return result


def main() -> None:
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--preflight-only", action="store_true")
    group.add_argument("--execute", action="store_true")
    args = parser.parse_args()
    try:
        result = run(execute=args.execute)
        print(json.dumps({k: result[k] for k in ("status", "count", "candidate_count", "free_bytes", "required_free_bytes", "logical_bytes_preserved", "allocated_bytes_before", "allocated_bytes_after", "per_file_allocation_reduction_bytes", "observed_free_bytes_before_first", "observed_free_bytes_after_last", "private_compressed_recovery_copies_retained") if k in result}, sort_keys=True))
    except Exception as error:
        out = CAP / OUT_REL
        if out.exists() and not (out / "terminal-v1.json").exists():
            failure = {
                "schema": "closed-verify-local-identity-compression-terminal-v1",
                "status": "STOPPED_ON_DRIFT_OR_IO_ERROR_NO_AUTOMATIC_RETRY",
                "error_type": type(error).__name__,
                "error": str(error),
                "utc_ns": time.time_ns(),
                "campaign_admission": False,
                "query_invoked": False,
                "reserve_access": False,
                "source_or_gate_changed": False,
                "partial_state_must_be_reviewed": True,
            }
            create_json(out / "terminal-v1.json", failure)
        raise


if __name__ == "__main__":
    main()
