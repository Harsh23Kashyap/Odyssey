"""Group-safe transparent compression for two pinned historical V2 hardlink pairs."""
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

PLAN_REL = Path("Q/historical-v2-hardlink-compression-plan-v1/plan.json")
PLAN_SHA256 = "1c8dfb66102dc0e53a24f78d19c793b2e13c63e662d720fa1eceb978254e4f2f"
OUT_REL = Path("Q/historical-v2-hardlink-compression-plan-v1/applied-v1")
PRIVATE_REL = OUT_REL / "private-compressed-recovery-copies"
TEMP_MARGIN_BYTES = 64 * 1024**2
COMPRESSION_FLAG = 32
GROUP_PATHS = {
    "discovery": (
        "evidence/historical-import/v2/raw/discovery.jsonl",
        "evidence/historical/v2/raw/discovery.jsonl",
    ),
    "confirmation": (
        "evidence/historical-import/v2/raw/confirmation.jsonl",
        "evidence/historical/v2/raw/confirmation.jsonl",
    ),
}
ALL_PATHS = tuple(path for pair in GROUP_PATHS.values() for path in pair)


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


def xattr_hashes(path: Path) -> dict[str, str]:
    names = subprocess.run(["/usr/bin/xattr", str(path)], capture_output=True, text=True, timeout=20, check=True).stdout.splitlines()
    return {
        name: hashlib.sha256(subprocess.run(["/usr/bin/xattr", "-p", name, str(path)], capture_output=True, timeout=20, check=True).stdout).hexdigest()
        for name in sorted(names)
    }


def file_info(path: Path) -> dict:
    st = path.stat(follow_symlinks=False)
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
        "xattr_sha256": xattr_hashes(path),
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


def assert_no_open_handles(path: Path) -> None:
    result = subprocess.run(["/usr/sbin/lsof", "-Fpn", "--", str(path.resolve())], capture_output=True, text=True, timeout=30, check=False)
    if result.returncode != 1 or result.stdout.strip() or result.stderr.strip():
        raise RuntimeError(f"OPEN_HANDLE_OR_LSOF_UNCERTAIN: {path}: rc={result.returncode}")


def load_plan() -> tuple[dict, Path]:
    path = CAP / PLAN_REL
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != PLAN_SHA256:
        raise RuntimeError("PLAN_SHA256_MISMATCH")
    plan = json.loads(raw)
    expected = set(ALL_PATHS)
    if (
        plan.get("schema") != "historical-v2-raw-hardlink-compression-plan-v1"
        or plan.get("status") != "READ_ONLY_INVENTORY_PLAN_NOT_APPLIED"
        or {row.get("path") for row in plan.get("files", [])} != expected
        or len(plan.get("files", [])) != 4
        or plan.get("decision", {}).get("compression_performed") is not False
        or plan.get("decision", {}).get("reserve_access") is not False
    ):
        raise RuntimeError("PLAN_SCHEMA_OR_PATH_SCOPE_MISMATCH")
    if plan.get("decision", {}).get("campaign_lock_acquired") is not False:
        raise RuntimeError("PLAN_AUTHORITY_STATE_MISMATCH")
    return plan, path


def rows_by_path(plan: dict) -> dict[str, dict]:
    return {row["path"]: row for row in plan["files"]}


def check_group(plan_rows: dict[str, dict], name: str) -> tuple[list[Path], list[dict]]:
    rels = GROUP_PATHS[name]
    paths = [CAP / rel for rel in rels]
    snapshots = []
    for rel, path in zip(rels, paths):
        if "/reserve/" in f"/{rel}/" or "native" in rel.split("/"):
            raise RuntimeError(f"FORBIDDEN_SCOPE_PATH: {rel}")
        if not safe_regular(path):
            raise RuntimeError(f"NONREGULAR_OR_SYMLINK: {rel}")
        row = plan_rows.get(rel)
        if row is None or digest(path) != row["sha256"]:
            raise RuntimeError(f"CONTENT_HASH_DRIFT: {rel}")
        current = file_info(path)
        for key in ("logical_bytes", "allocated_bytes", "device", "inode", "nlink", "mode", "uid", "gid", "mtime_ns", "flags", "xattr_sha256"):
            if current[key] != row[key]:
                raise RuntimeError(f"SNAPSHOT_DRIFT_{key}: {rel}")
        if current["nlink"] != 2 or current["flags"] & COMPRESSION_FLAG:
            raise RuntimeError(f"LINK_OR_COMPRESSION_STATE_UNEXPECTED: {rel}")
        assert_no_open_handles(path)
        snapshots.append(current)
    if snapshots[0]["device"] != snapshots[1]["device"] or snapshots[0]["inode"] != snapshots[1]["inode"]:
        raise RuntimeError(f"ALIASES_DO_NOT_SHARE_INODE: {name}")
    for key in ("logical_bytes", "sha256", "mode", "uid", "gid", "mtime_ns", "xattr_sha256"):
        values = [plan_rows[rel][key] for rel in rels]
        if values[0] != values[1]:
            raise RuntimeError(f"ALIAS_METADATA_MISMATCH_{key}: {name}")
    return paths, snapshots


def normalize_metadata(path: Path, before: dict) -> None:
    os.chown(path, before["uid"], before["gid"], follow_symlinks=False)
    os.chmod(path, before["mode"] & 0o7777, follow_symlinks=False)
    os.utime(path, ns=(path.stat().st_atime_ns, before["mtime_ns"]), follow_symlinks=False)


def expected_unchanged(path: Path, row: dict) -> bool:
    current = file_info(path)
    keys = ("logical_bytes", "mode", "uid", "gid", "mtime_ns", "xattr_sha256")
    return digest(path) == row["sha256"] and all(current[key] == row[key] for key in keys)


def run(*, execute: bool) -> dict:
    plan, plan_path = load_plan()
    out = CAP / OUT_REL
    if out.exists() or out.is_symlink():
        raise RuntimeError("OUTPUT_ALREADY_EXISTS_NO_AUTOMATIC_RESUME")
    plan_rows = rows_by_path(plan)
    largest = max(row["logical_bytes"] for row in plan["files"])
    required = TEMP_MARGIN_BYTES + 2 * largest
    if not execute:
        with campaign_lock(CAP):
            checked = {name: check_group(plan_rows, name) for name in GROUP_PATHS}
            free = shutil.disk_usage(CAP).free
            if free < required:
                raise RuntimeError(f"TEMP_MARGIN_UNAVAILABLE: {free} < {required}")
            return {"status": "PREFLIGHT_ONLY_PASSED_NO_COMPRESSION", "groups": len(checked), "path_count": 4, "free_bytes": free, "required_free_bytes": required, "mutations": 0, "campaign_admission": False, "query_invoked": False, "reserve_access": False}

    out.mkdir(parents=True, exist_ok=False)
    events = out / "events.jsonl"
    started = {
        "schema": "historical-v2-raw-hardlink-compression-run-v1",
        "status": "STARTED",
        "plan_ref": {"path": str(plan_path.relative_to(CAP)), "bytes": plan_path.stat().st_size, "sha256": PLAN_SHA256},
        "groups": list(GROUP_PATHS),
        "path_count": 4,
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
    initial_free = shutil.disk_usage(CAP).free
    if initial_free < required:
        raise RuntimeError(f"TEMP_MARGIN_UNAVAILABLE: {initial_free} < {required}")

    results = []
    with campaign_lock(CAP):
        checked = {name: check_group(plan_rows, name) for name in GROUP_PATHS}
        append_event(events, {"state": "LOCKED_FULL_PREFLIGHT_PASSED", "utc_ns": time.time_ns(), "free_bytes": initial_free})
        for index, (name, rels) in enumerate(GROUP_PATHS.items(), start=1):
            paths, before_list = check_group(plan_rows, name)
            before = before_list[0]
            free_before = shutil.disk_usage(CAP).free
            group_required = TEMP_MARGIN_BYTES + 2 * before["logical_bytes"]
            if free_before < group_required:
                raise RuntimeError(f"TEMP_MARGIN_UNAVAILABLE_BEFORE_GROUP_{name}: {free_before} < {group_required}")
            token = f"{index:02d}-{name}-{plan_rows[rels[0]]['sha256']}"
            log = out / "per-group" / f"{token}.jsonl"
            nonce = uuid.uuid4().hex
            temp_a = paths[0].with_name(f".{paths[0].name}.compressed-{nonce}.tmp")
            temp_b = paths[1].with_name(f".{paths[1].name}.compressed-{nonce}.tmp")
            recovery_a = private / f"{token}-a.bin"
            recovery_b = private / f"{token}-b.bin"
            append_event(log, {
                "state": "GROUP_INTENT_DURABLE",
                "utc_ns": time.time_ns(),
                "group": name,
                "paths": list(rels),
                "before_snapshots": before_list,
                "temporary_paths": [str(temp_a.relative_to(CAP)), str(temp_b.relative_to(CAP))],
                "private_recovery_paths": [str(recovery_a.relative_to(CAP)), str(recovery_b.relative_to(CAP))],
                "free_bytes_before": free_before,
                "required_free_bytes": group_required,
                "replacement_progress": "NONE",
            })
            append_event(events, {"state": "GROUP_INTENT_DURABLE", "group": name, "utc_ns": time.time_ns()})

            ditto = subprocess.run(["/usr/bin/ditto", "--hfsCompression", str(paths[0]), str(temp_a)], capture_output=True, text=True, timeout=300, check=False)
            if ditto.returncode != 0 or digest(temp_a) != plan_rows[rels[0]]["sha256"]:
                raise RuntimeError(f"DITTO_OR_TEMP_HASH_FAILED_{name}: {ditto.stderr[-1000:]}")
            temp_info = file_info(temp_a)
            if temp_info["logical_bytes"] != before["logical_bytes"] or temp_info["nlink"] != 1 or not (temp_info["flags"] & COMPRESSION_FLAG):
                raise RuntimeError(f"TEMP_NOT_PRIVATE_COMPRESSED_{name}")
            normalize_metadata(temp_a, before)
            temp_info = file_info(temp_a)
            for key in ("logical_bytes", "mode", "uid", "gid", "mtime_ns", "xattr_sha256"):
                if temp_info[key] != before[key]:
                    raise RuntimeError(f"TEMP_METADATA_DRIFT_{key}_{name}")
            if not (temp_info["flags"] & COMPRESSION_FLAG):
                raise RuntimeError(f"TEMP_COMPRESSION_FLAG_LOST_{name}")
            os.link(temp_a, temp_b)
            fsync_dir(temp_a.parent)
            fsync_dir(temp_b.parent)
            if file_info(temp_a)["inode"] != file_info(temp_b)["inode"] or file_info(temp_a)["nlink"] != 2:
                raise RuntimeError(f"TEMP_ALIAS_LINK_GROUP_FAILED_{name}")
            with temp_a.open("rb") as stream:
                os.fsync(stream.fileno())
            append_event(log, {"state": "COMPRESSED_TEMP_GROUP_VERIFIED", "utc_ns": time.time_ns(), "sha256": digest(temp_a), "stat": file_info(temp_a), "temp_aliases_share_inode": True})

            cp = subprocess.run(["/bin/cp", "-c", "-p", str(temp_a), str(recovery_a)], capture_output=True, text=True, timeout=300, check=False)
            if cp.returncode != 0 or digest(recovery_a) != plan_rows[rels[0]]["sha256"]:
                raise RuntimeError(f"RECOVERY_COPY_FAILED_{name}: {cp.stderr[-1000:]}")
            recovery_info = file_info(recovery_a)
            for key in ("logical_bytes", "mode", "uid", "gid", "mtime_ns", "xattr_sha256"):
                if recovery_info[key] != before[key]:
                    raise RuntimeError(f"RECOVERY_METADATA_DRIFT_{key}_{name}")
            if recovery_info["nlink"] != 1 or not (recovery_info["flags"] & COMPRESSION_FLAG):
                raise RuntimeError(f"RECOVERY_COPY_NOT_PRIVATE_COMPRESSED_{name}")
            os.link(recovery_a, recovery_b)
            fsync_dir(private)
            if file_info(recovery_a)["inode"] != file_info(recovery_b)["inode"] or file_info(recovery_a)["nlink"] != 2:
                raise RuntimeError(f"RECOVERY_ALIAS_GROUP_FAILED_{name}")
            with recovery_a.open("rb") as stream:
                os.fsync(stream.fileno())
            append_event(log, {"state": "PRIVATE_COMPRESSED_RECOVERY_GROUP_VERIFIED", "utc_ns": time.time_ns(), "paths": [str(recovery_a.relative_to(CAP)), str(recovery_b.relative_to(CAP))], "sha256": digest(recovery_a), "stat": file_info(recovery_a)})

            # Recheck the original two-name hardlink group immediately before the first replacement.
            current_paths, current_before = check_group(plan_rows, name)
            if current_before != before_list:
                raise RuntimeError(f"SOURCE_GROUP_CHANGED_BEFORE_REPLACE_{name}")
            for path in current_paths:
                assert_no_open_handles(path)
            append_event(log, {"state": "REPLACEMENT_INTENT_DURABLE", "utc_ns": time.time_ns(), "paths": list(rels), "replacement_progress": "NONE", "recovery_group": [str(recovery_a.relative_to(CAP)), str(recovery_b.relative_to(CAP))]})

            # Replacing the aliases one at a time is recoverable: both verified recovery
            # aliases are durable first, and each step has a durable progress receipt.
            os.replace(temp_a, paths[0])
            fsync_dir(paths[0].parent)
            append_event(log, {"state": "FIRST_ALIAS_REPLACED", "utc_ns": time.time_ns(), "path": rels[0], "replacement_progress": "ONE_OF_TWO", "inode": file_info(paths[0])["inode"]})
            os.replace(temp_b, paths[1])
            fsync_dir(paths[1].parent)
            append_event(log, {"state": "SECOND_ALIAS_REPLACED", "utc_ns": time.time_ns(), "path": rels[1], "replacement_progress": "TWO_OF_TWO"})

            after_a = file_info(paths[0])
            after_b = file_info(paths[1])
            if after_a["device"] != after_b["device"] or after_a["inode"] != after_b["inode"] or after_a["nlink"] != 2 or after_b["nlink"] != 2:
                raise RuntimeError(f"FINAL_HARDLINK_GROUP_INVALID_{name}")
            for path, after, rel in zip(paths, (after_a, after_b), rels):
                if digest(path) != plan_rows[rel]["sha256"]:
                    raise RuntimeError(f"FINAL_HASH_MISMATCH_{rel}")
                for key in ("logical_bytes", "mode", "uid", "gid", "mtime_ns", "xattr_sha256"):
                    if after[key] != plan_rows[rel][key]:
                        raise RuntimeError(f"FINAL_METADATA_DRIFT_{key}_{rel}")
                if not (after["flags"] & COMPRESSION_FLAG):
                    raise RuntimeError(f"FINAL_COMPRESSION_FLAG_MISSING_{rel}")
            free_after = shutil.disk_usage(CAP).free
            item = {
                "group": name,
                "paths": list(rels),
                "sha256": plan_rows[rels[0]]["sha256"],
                "logical_bytes": before["logical_bytes"],
                "before": before_list,
                "after": [after_a, after_b],
                "final_aliases_same_inode": True,
                "final_nlink": 2,
                "private_compressed_recovery_paths": [str(recovery_a.relative_to(CAP)), str(recovery_b.relative_to(CAP))],
                "private_recovery_sha256": digest(recovery_a),
                "free_bytes_before": free_before,
                "free_bytes_after": free_after,
            }
            append_event(log, {"state": "GROUP_REPLACED_AND_REVERIFIED", "utc_ns": time.time_ns(), "result": item})
            append_event(events, {"state": "GROUP_REPLACED_AND_REVERIFIED", "group": name, "utc_ns": time.time_ns()})
            results.append(item)

    result = {
        "schema": "historical-v2-raw-hardlink-compression-result-v1",
        "status": "BOTH_HISTORICAL_V2_HARDLINK_GROUPS_REENCODED_AND_VERIFIED",
        "plan_ref": {"path": str(plan_path.relative_to(CAP)), "bytes": plan_path.stat().st_size, "sha256": PLAN_SHA256},
        "group_count": len(results),
        "path_count": 4,
        "logical_bytes_preserved": sum(row["logical_bytes"] for row in results),
        "unique_allocated_bytes_before": sum(row["before"][0]["allocated_bytes"] for row in results),
        "unique_allocated_bytes_after": sum(row["after"][0]["allocated_bytes"] for row in results),
        "private_compressed_recovery_groups_retained": len(results),
        "paths_deleted": 0,
        "only_exact_alias_paths_replaced": True,
        "campaign_admission": False,
        "query_invoked": False,
        "reserve_access": False,
        "source_or_gate_changed": False,
        "groups": results,
    }
    create_json(out / "result.json", result)
    append_event(events, {"state": result["status"], "utc_ns": time.time_ns(), "result_sha256": digest(out / "result.json")})
    create_json(out / "terminal-v1.json", {
        "schema": "historical-v2-raw-hardlink-compression-terminal-v1",
        "status": result["status"],
        "result_ref": {"path": str((out / "result.json").relative_to(CAP)), "bytes": (out / "result.json").stat().st_size, "sha256": digest(out / "result.json")},
        "completed_utc_ns": time.time_ns(),
        "campaign_admission": False,
        "query_invoked": False,
        "reserve_access": False,
        "source_or_gate_changed": False,
    })
    return result


def main() -> None:
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--preflight-only", action="store_true")
    group.add_argument("--execute", action="store_true")
    args = parser.parse_args()
    out = CAP / OUT_REL
    try:
        result = run(execute=args.execute)
        print(json.dumps({key: result[key] for key in ("status", "groups", "group_count", "path_count", "free_bytes", "required_free_bytes", "logical_bytes_preserved", "unique_allocated_bytes_before", "unique_allocated_bytes_after") if key in result}, sort_keys=True))
    except Exception as error:
        if args.execute and out.exists() and not (out / "terminal-v1.json").exists():
            create_json(out / "terminal-v1.json", {
                "schema": "historical-v2-raw-hardlink-compression-terminal-v1",
                "status": "STOPPED_ON_DRIFT_OR_IO_ERROR_NO_AUTOMATIC_RETRY",
                "error_type": type(error).__name__,
                "error": str(error),
                "completed_utc_ns": time.time_ns(),
                "partial_state_requires_manual_review": True,
                "campaign_admission": False,
                "query_invoked": False,
                "reserve_access": False,
                "source_or_gate_changed": False,
            })
        raise


if __name__ == "__main__":
    main()
