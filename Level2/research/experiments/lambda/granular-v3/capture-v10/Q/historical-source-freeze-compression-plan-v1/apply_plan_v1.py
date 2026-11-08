"""Re-encode only the exact reviewed historical freeze-manifest plan."""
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

PLAN_REL = Path("Q/historical-source-freeze-compression-plan-v1/plan-v1.json")
PLAN_SHA256 = "4f165db50b35d1e8446bc2d392d329cd1669adbafe7107e82c8c61564b9b2c1c"
OUT_REL = Path("Q/historical-source-freeze-compression-plan-v1/applied-v1")
RECOVERY_REL = OUT_REL / "private-compressed-recovery-copies"
FLOOR_TEMP_MARGIN = 64 * 1024**2
COMPRESSION_FLAG = 32
PROTECTED_SOURCE_HASHES = {
    "7f4e1ae2b2f8b6ebb4f97dbb5b17c6417248f411055da52c6b43cf66363c7dc1",
    "99a0fdc081f4435d23820418dc2d0b8ba85c9f2a2e208ce276e8dc2f0078b084",
    "75d130aaabf943daea8c538c73a16621614b09708033547e886d8322f39df8c5",
    "c0c072092a217efc6bf4edbcf8cbc90fcc6d0f4d18358edf190321114ae66e4c",
}


def sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def write_all(fd: int, data: bytes) -> None:
    view = memoryview(data)
    while view:
        n = os.write(fd, view)
        if n <= 0:
            raise OSError("SHORT_WRITE")
        view = view[n:]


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
    raw = (json.dumps(value, sort_keys=True, indent=2, allow_nan=False) + "\n").encode()
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        write_all(fd, raw)
        os.fsync(fd)
    finally:
        os.close(fd)
    fsync_dir(path.parent)


def append_event(path: Path, row: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        write_all(fd, (json.dumps(row, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode())
        os.fsync(fd)
    finally:
        os.close(fd)


def info(path: Path) -> dict:
    st = path.stat(follow_symlinks=False)
    names = subprocess.run(["/usr/bin/xattr", str(path)], capture_output=True, text=True, timeout=20, check=True).stdout.splitlines()
    attrs = {}
    for name in sorted(names):
        data = subprocess.run(["/usr/bin/xattr", "-p", name, str(path)], capture_output=True, timeout=20, check=True).stdout
        attrs[name] = hashlib.sha256(data).hexdigest()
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


def safe_regular(path: Path) -> bool:
    try:
        relative = path.relative_to(CAP)
    except ValueError:
        return False
    cur = CAP
    for component in relative.parts:
        cur = cur / component
        cur.lstat()
        if cur.is_symlink():
            return False
    return path.is_file()


def assert_unopened(path: Path) -> None:
    p = subprocess.run(["/usr/sbin/lsof", "-Fpn", "--", str(path.resolve())], capture_output=True, text=True, timeout=20, check=False)
    if p.returncode != 1 or p.stdout.strip() or p.stderr.strip():
        raise RuntimeError(f"OPEN_HANDLE_OR_LSOF_UNCERTAIN: {path}: rc={p.returncode}")


def refs_docs() -> list[Path]:
    docs = [
        CAP / "evidence/source/freeze.json",
        CAP / "evidence/build/manifest.json",
        CAP / "evidence/deployment/index.json",
        CAP / "Q/runtime99-cohort-observer-transition-v1/strict-source-transition-result-v1.json",
        CAP / "Q/runtime99-cohort-observer-transition-v1/postfreeze-build-candidate-v1.json",
        CAP / "Q/runtime99-cohort-observer-transition-v1/postfreeze-build-candidate-result-v1.json",
        CAP / "Q/runtime99-cohort-observer-transition-v1/graph-install-v1/root-install-decision-v1.json",
        CAP / "Q/runtime99-cohort-observer-transition-v1/source-package-v1/package-input-manifest-v1.json",
        CAP / "Q/runtime99-cohort-observer-transition-v1/source-package-v1/manifest-v9-candidate.json",
        CAP / "Q/runtime99-cohort-observer-transition-v1/source-package-v1/remote-closure-v9-candidate.json",
        CAP / "Q/runtime99-cohort-observer-transition-v1/source-package-v1/root-preservation-review-v1.json",
    ]
    for base in (
        CAP / "Q/runtime99-cohort-observer-transition-v1",
        CAP / "evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1",
    ):
        if base.is_dir():
            docs.extend(p for p in base.rglob("*.json") if p.is_file() and not p.is_symlink())
    return sorted(set(docs))


def active_ref_hits(candidate_shas: set[str]) -> dict[str, list[str]]:
    hits = {sha_value: [] for sha_value in candidate_shas}
    markers = {key: key.encode() for key in candidate_shas}
    for path in refs_docs():
        try:
            raw = path.read_bytes()
        except OSError:
            continue
        for value, marker in markers.items():
            if marker in raw:
                hits[value].append(str(path.relative_to(CAP)))
    return {key: value for key, value in hits.items() if value}


def load_plan() -> tuple[dict, Path]:
    path = CAP / PLAN_REL
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != PLAN_SHA256:
        raise RuntimeError("PLAN_SHA256_MISMATCH")
    plan = json.loads(raw)
    rows = plan.get("candidate_files", [])
    if (
        plan.get("schema") != "historical-source-freeze-transparent-compression-plan-v1"
        or plan.get("status") != "READ_ONLY_CANDIDATE_PLAN_NOT_APPLIED"
        or len(rows) != 17
        or len(rows) > 40
        or plan.get("authority", {}).get("compression_performed") is not False
    ):
        raise RuntimeError("PLAN_SCHEMA_OR_SCOPE_MISMATCH")
    return plan, path


def check_file(row: dict) -> tuple[Path, dict]:
    rel = Path(row["path"])
    if not (
        (rel.parent == Path("evidence/source/objects") and rel.name == row["sha256"])
        or (rel.parent == Path("evidence/source/history") and rel.name == f"freeze.json.{row['sha256']}.json")
    ):
        raise RuntimeError(f"PATH_NOT_IN_HISTORICAL_FREEZE_SCOPE: {rel}")
    if row["sha256"] in PROTECTED_SOURCE_HASHES:
        raise RuntimeError(f"PROTECTED_SOURCE_HASH: {rel}")
    path = CAP / rel
    if not safe_regular(path):
        raise RuntimeError(f"NONREGULAR_OR_SYMLINK: {rel}")
    if sha(path) != row["sha256"]:
        raise RuntimeError(f"CONTENT_SHA_DRIFT: {rel}")
    if row["sha256"] in active_ref_hits({row["sha256"]}):
        raise RuntimeError(f"CANDIDATE_REFERENCED_BY_CURRENT_PROOF: {rel}")
    obj = json.loads(path.read_bytes())
    arts = obj.get("artifacts")
    if (
        obj.get("schema_version") != 3
        or obj.get("status") != "FROZEN"
        or not isinstance(arts, list)
        or len(arts) != row["artifact_count"]
        or not all(
            isinstance(a, dict)
            and isinstance(a.get("path"), str)
            and type(a.get("bytes")) is int
            and isinstance(a.get("sha256"), str)
            and len(a["sha256"]) == 64
            for a in arts
        )
        or len({a["path"] for a in arts}) != len(arts)
    ):
        raise RuntimeError(f"FROZEN_MANIFEST_SCHEMA_DRIFT: {rel}")
    st = info(path)
    expected = row["stat"]
    for key in ("logical_bytes", "allocated_bytes", "nlink", "mode", "uid", "gid", "mtime_ns", "flags"):
        if st[key] != expected[key]:
            raise RuntimeError(f"STAT_DRIFT_{key}: {rel}")
    if st["nlink"] != 1 or st["flags"] & COMPRESSION_FLAG:
        raise RuntimeError(f"LINK_OR_COMPRESSION_STATE_UNEXPECTED: {rel}")
    assert_unopened(path)
    return path, st


def restore_mode_owner_time(path: Path, before: dict) -> None:
    os.chown(path, before["uid"], before["gid"], follow_symlinks=False)
    os.chmod(path, before["mode"] & 0o7777, follow_symlinks=False)
    os.utime(path, ns=(path.stat().st_atime_ns, before["mtime_ns"]), follow_symlinks=False)


def run(*, execute: bool) -> dict:
    plan, plan_path = load_plan()
    out = CAP / OUT_REL
    if out.exists() or out.is_symlink():
        raise RuntimeError("APPLY_OUTPUT_ALREADY_EXISTS_NO_RESUME")
    rows = plan["candidate_files"]
    if not execute:
        with campaign_lock(CAP):
            checked = [check_file(row) for row in rows]
            required = FLOOR_TEMP_MARGIN + max(row["bytes"] for row in rows)
            free = shutil.disk_usage(CAP).free
            if free < required:
                raise RuntimeError(f"TEMP_MARGIN_UNAVAILABLE: {free} < {required}")
            return {"status": "PREFLIGHT_ONLY_PASSED_NO_COMPRESSION", "count": len(checked), "free_bytes": free, "required_free_bytes": required, "mutations": 0}

    out.mkdir(parents=True, exist_ok=False)
    events = out / "events.jsonl"
    started = {
        "schema": "historical-source-freeze-compression-run-v1",
        "status": "STARTED",
        "plan_ref": {"path": str(plan_path.relative_to(CAP)), "bytes": plan_path.stat().st_size, "sha256": PLAN_SHA256},
        "candidate_count": len(rows),
        "maintenance_only_below_dispatch_floor_per_owner_authorization": True,
        "campaign_admission": False,
        "query_invoked": False,
        "reserve_access": False,
        "source_or_gate_changed": False,
        "started_utc_ns": time.time_ns(),
    }
    create_json(out / "started.json", started)
    append_event(events, {"state": "STARTED", "utc_ns": time.time_ns(), "plan_sha256": PLAN_SHA256})
    recovery_dir = CAP / RECOVERY_REL
    recovery_dir.mkdir(parents=True, exist_ok=False)
    results = []
    initial_free = shutil.disk_usage(CAP).free
    with campaign_lock(CAP):
        preflight = [check_file(row) for row in rows]
        append_event(events, {"state": "LOCKED_FULL_PREFLIGHT_PASSED", "utc_ns": time.time_ns(), "free_bytes": initial_free})
        for i, (row, (source, before)) in enumerate(zip(rows, preflight), start=1):
            source, before = check_file(row)
            free_before = shutil.disk_usage(CAP).free
            required = FLOOR_TEMP_MARGIN + before["logical_bytes"]
            if free_before < required:
                raise RuntimeError(f"TEMP_MARGIN_UNAVAILABLE_BEFORE_FILE_{i}: {free_before} < {required}")
            token = f"{i:02d}-{row['sha256']}"
            file_log = out / "per-file" / f"{token}.jsonl"
            temp = source.with_name(f".{source.name}.compressed-{uuid.uuid4().hex}.tmp")
            backup = recovery_dir / f"{token}.json"
            append_event(file_log, {
                "state": "FILE_INTENT_DURABLE",
                "utc_ns": time.time_ns(),
                "source_ref": {"path": row["path"], "bytes": row["bytes"], "sha256": row["sha256"]},
                "source_stat_before": before,
                "temporary_path": str(temp.relative_to(CAP)),
                "private_recovery_copy_path": str(backup.relative_to(CAP)),
                "free_bytes_before": free_before,
                "temporary_margin_required_bytes": required,
            })
            append_event(events, {"state": "FILE_INTENT_DURABLE", "index": i, "sha256": row["sha256"], "utc_ns": time.time_ns()})

            ditto = subprocess.run(["/usr/bin/ditto", "--hfsCompression", str(source), str(temp)], capture_output=True, text=True, timeout=120, check=False)
            if ditto.returncode != 0:
                raise RuntimeError(f"DITTO_FAILED_FILE_{i}: {ditto.stderr[-1000:]}")
            if sha(temp) != row["sha256"]:
                raise RuntimeError(f"TEMP_SHA_MISMATCH_FILE_{i}")
            temp_info = info(temp)
            if temp_info["logical_bytes"] != before["logical_bytes"] or temp_info["nlink"] != 1 or not (temp_info["flags"] & COMPRESSION_FLAG):
                raise RuntimeError(f"TEMP_NOT_COMPRESSED_OR_PRIVATE_FILE_{i}")
            restore_mode_owner_time(temp, before)
            temp_info = info(temp)
            for key in ("logical_bytes", "mode", "uid", "gid", "mtime_ns", "xattr_sha256"):
                if temp_info[key] != before[key]:
                    raise RuntimeError(f"TEMP_METADATA_DRIFT_{key}_FILE_{i}")
            if not (temp_info["flags"] & COMPRESSION_FLAG):
                raise RuntimeError(f"TEMP_COMPRESSION_FLAG_LOST_FILE_{i}")
            with temp.open("rb") as f:
                os.fsync(f.fileno())
            append_event(file_log, {"state": "COMPRESSED_TEMP_VERIFIED", "utc_ns": time.time_ns(), "temp_stat": temp_info, "sha256": sha(temp)})

            cp = subprocess.run(["/bin/cp", "-c", "-p", str(temp), str(backup)], capture_output=True, text=True, timeout=120, check=False)
            if cp.returncode != 0 or sha(backup) != row["sha256"]:
                raise RuntimeError(f"RECOVERY_COPY_FAILED_FILE_{i}: {cp.stderr[-1000:]}")
            backup_info = info(backup)
            for key in ("logical_bytes", "mode", "uid", "gid", "mtime_ns", "xattr_sha256"):
                if backup_info[key] != before[key]:
                    raise RuntimeError(f"RECOVERY_METADATA_DRIFT_{key}_FILE_{i}")
            if backup_info["nlink"] != 1 or not (backup_info["flags"] & COMPRESSION_FLAG):
                raise RuntimeError(f"RECOVERY_COPY_NOT_PRIVATE_COMPRESSED_FILE_{i}")
            with backup.open("rb") as f:
                os.fsync(f.fileno())
            fsync_dir(recovery_dir)
            append_event(file_log, {"state": "PRIVATE_COMPRESSED_RECOVERY_COPY_VERIFIED", "utc_ns": time.time_ns(), "recovery_stat": backup_info, "sha256": sha(backup)})

            # Refuse if the source changed after the temp and recovery copy were made.
            if sha(source) != row["sha256"] or info(source) != before:
                raise RuntimeError(f"SOURCE_CHANGED_BEFORE_REPLACE_FILE_{i}")
            assert_unopened(source)
            append_event(file_log, {"state": "REPLACEMENT_STARTED", "utc_ns": time.time_ns(), "sha256": row["sha256"]})
            os.replace(temp, source)
            fsync_dir(source.parent)
            after = info(source)
            if sha(source) != row["sha256"]:
                raise RuntimeError(f"REPLACED_SHA_MISMATCH_FILE_{i}")
            for key in ("logical_bytes", "mode", "uid", "gid", "mtime_ns", "xattr_sha256"):
                if after[key] != before[key]:
                    raise RuntimeError(f"REPLACED_METADATA_DRIFT_{key}_FILE_{i}")
            if after["nlink"] != 1 or not (after["flags"] & COMPRESSION_FLAG):
                raise RuntimeError(f"REPLACED_LINK_OR_COMPRESSION_FLAG_FAILURE_FILE_{i}")
            free_after = shutil.disk_usage(CAP).free
            result_row = {
                "index": i,
                "path": row["path"],
                "sha256": row["sha256"],
                "logical_bytes": row["bytes"],
                "before": before,
                "after": after,
                "private_recovery_copy": {"path": str(backup.relative_to(CAP)), "sha256": sha(backup), "bytes": backup.stat().st_size, "allocated_bytes": backup.stat().st_blocks * 512},
                "per_file_allocation_reduction_bytes": before["allocated_bytes"] - after["allocated_bytes"],
                "free_bytes_before": free_before,
                "free_bytes_after": free_after,
                "observed_free_delta_bytes": free_after - free_before,
            }
            append_event(file_log, {"state": "REPLACED_AND_REVERIFIED", "utc_ns": time.time_ns(), "result": result_row})
            append_event(events, {"state": "REPLACED_AND_REVERIFIED", "index": i, "sha256": row["sha256"], "utc_ns": time.time_ns()})
            results.append(result_row)

    result = {
        "schema": "historical-source-freeze-compression-result-v1",
        "status": "ALL_APPROVED_HISTORICAL_FREEZE_MANIFESTS_REENCODED_LOGICAL_IDENTITY_VERIFIED",
        "plan_ref": {"path": str(plan_path.relative_to(CAP)), "bytes": plan_path.stat().st_size, "sha256": PLAN_SHA256},
        "count": len(results),
        "logical_bytes_preserved": sum(r["logical_bytes"] for r in results),
        "allocated_bytes_before": sum(r["before"]["allocated_bytes"] for r in results),
        "allocated_bytes_after": sum(r["after"]["allocated_bytes"] for r in results),
        "per_file_allocation_reduction_bytes": sum(r["per_file_allocation_reduction_bytes"] for r in results),
        "observed_free_bytes_before_first": initial_free,
        "observed_free_bytes_after_last": shutil.disk_usage(CAP).free,
        "private_compressed_recovery_copies_retained": len(results),
        "files_deleted": 0,
        "dispatch_floor_lowered": False,
        "campaign_admission": False,
        "query_invoked": False,
        "reserve_access": False,
        "source_or_gate_changed": False,
        "files": results,
    }
    create_json(out / "result.json", result)
    append_event(events, {"state": result["status"], "utc_ns": time.time_ns(), "result_sha256": sha(out / "result.json")})
    terminal = {
        "schema": "historical-source-freeze-compression-terminal-v1",
        "status": result["status"],
        "result_ref": {"path": str((out / "result.json").relative_to(CAP)), "bytes": (out / "result.json").stat().st_size, "sha256": sha(out / "result.json")},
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
        keys = ("status", "count", "candidate_count", "free_bytes", "required_free_bytes", "logical_bytes_preserved", "allocated_bytes_before", "allocated_bytes_after", "per_file_allocation_reduction_bytes", "observed_free_bytes_before_first", "observed_free_bytes_after_last", "private_compressed_recovery_copies_retained")
        print(json.dumps({k: result[k] for k in keys if k in result}, sort_keys=True))
    except Exception as exc:
        out = CAP / OUT_REL
        if out.exists() and not (out / "terminal-v1.json").exists():
            create_json(out / "terminal-v1.json", {
                "schema": "historical-source-freeze-compression-terminal-v1",
                "status": "STOPPED_ON_DRIFT_OR_IO_ERROR_NO_AUTOMATIC_RETRY",
                "error_type": type(exc).__name__,
                "error": str(exc),
                "completed_utc_ns": time.time_ns(),
                "partial_state_requires_review": True,
                "campaign_admission": False,
                "query_invoked": False,
                "reserve_access": False,
                "source_or_gate_changed": False,
            })
        raise


if __name__ == "__main__":
    main()
