"""Isolated APFS integration harness for the pinned V2 hardlink executor."""
from __future__ import annotations

import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile
import time
from contextlib import redirect_stdout

CAPTURE = Path(__file__).resolve().parents[2]
EXECUTOR = CAPTURE / "Q/historical-v2-hardlink-compression-plan-v1/apply_groups_v1.py"
EXECUTOR_SHA256 = "38b6ef46b631c3717c6e9df80020ec3356ddb68cd95cd9f6ae870867d9e1be2e"
RESULT = CAPTURE / "Q/historical-v2-hardlink-compression-plan-v1/fixture-test-result-v2.json"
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


def digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def xattr_hashes(path: Path) -> dict[str, str]:
    names = subprocess.run(["/usr/bin/xattr", str(path)], capture_output=True, text=True, timeout=20, check=True).stdout.splitlines()
    return {
        name: hashlib.sha256(subprocess.run(["/usr/bin/xattr", "-p", name, str(path)], capture_output=True, timeout=20, check=True).stdout).hexdigest()
        for name in sorted(names)
    }


def metadata(path: Path) -> dict:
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


def write_plan(root: Path) -> tuple[dict, str]:
    rows = []
    groups = []
    for name, relatives in GROUP_PATHS.items():
        pair = [root / relative for relative in relatives]
        first = pair[0]
        for path in pair:
            path.parent.mkdir(parents=True, exist_ok=True)
        payload = (f"fixture-{name}-".encode() + (b"0123456789abcdef\n" * (8192 + (4096 if name == "confirmation" else 0))))
        first.write_bytes(payload)
        os.chmod(first, 0o640)
        os.utime(first, ns=(1_700_000_000_000_000_000, 1_700_000_000_000_000_000))
        os.link(first, pair[1])
        os.chmod(first, 0o640)
        os.utime(first, ns=(1_700_000_000_000_000_000, 1_700_000_000_000_000_000))
        snap = metadata(first)
        for rel, path in zip(relatives, pair):
            row = {"path": rel, **snap, "sha256": digest(path)}
            rows.append(row)
        groups.append({
            "name": name,
            "paths": list(relatives),
            "device": snap["device"],
            "inode": snap["inode"],
            "expected_alias_count": 2,
            "observed_nlink": 2,
            "unique_logical_bytes": snap["logical_bytes"],
            "unique_allocated_bytes": snap["allocated_bytes"],
            "required_executor_constraint": "Process both aliases as one group and preserve one shared inode.",
        })
    plan = {
        "schema": "historical-v2-raw-hardlink-compression-plan-v1",
        "status": "READ_ONLY_INVENTORY_PLAN_NOT_APPLIED",
        "scope": {"exact_path_count": 4, "paths": [r for pair in GROUP_PATHS.values() for r in pair], "current_reserve_access": False, "current_native_artifacts_access": False, "historical_paths_only": True},
        "files": rows,
        "hardlink_groups": groups,
        "open_handle_checks": [],
        "decision": {
            "transparent_apfs_compression_only": True,
            "compression_performed": False,
            "deletion_performed": False,
            "logical_bytes_or_hashes_changed": False,
            "source_or_gate_changed": False,
            "campaign_admission": False,
            "query_invoked": False,
            "reserve_access": False,
            "current_native_artifacts_touched": False,
            "campaign_lock_acquired": False,
            "executor_prepared": False,
            "future_group_safe_executor_required": True,
        },
        "estimated_unique_allocated_bytes": sum(g["unique_allocated_bytes"] for g in groups),
        "prepared_utc_ns": time.time_ns(),
    }
    plan_path = root / "Q/historical-v2-hardlink-compression-plan-v1/plan.json"
    plan_path.parent.mkdir(parents=True, exist_ok=True)
    raw = (json.dumps(plan, sort_keys=True, indent=2, allow_nan=False) + "\n").encode()
    with plan_path.open("xb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    return plan, hashlib.sha256(raw).hexdigest()


def load_executor():
    actual = digest(EXECUTOR)
    if actual != EXECUTOR_SHA256:
        raise RuntimeError(f"EXECUTOR_SHA256_MISMATCH: {actual}")
    sys.dont_write_bytecode = True
    spec = importlib.util.spec_from_file_location("historical_v2_apply_groups_fixture", EXECUTOR)
    if spec is None or spec.loader is None:
        raise RuntimeError("EXECUTOR_IMPORT_SPEC_FAILED")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    if digest(EXECUTOR) != EXECUTOR_SHA256:
        raise RuntimeError("EXECUTOR_CHANGED_DURING_IMPORT")
    return module


def assert_apfs(root: Path) -> None:
    device = subprocess.check_output(["/bin/df", "-P", str(root)], text=True).splitlines()[-1].split()[0]
    if not device.startswith("/dev/"):
        raise RuntimeError("FIXTURE_MOUNT_DEVICE_NOT_IDENTIFIED")
    proc = subprocess.run(["/usr/sbin/diskutil", "info", "-plist", device], capture_output=True, timeout=30, check=True)
    import plistlib
    info = plistlib.loads(proc.stdout)
    values = " ".join(str(value) for value in info.values()).lower()
    if "apfs" not in values:
        raise RuntimeError("FIXTURE_VOLUME_IS_NOT_REPORTED_AS_APFS")


def fixture_call(module, root: Path, plan_sha: str, *, execute: bool) -> dict:
    # These are the only runtime overrides: all executor logic remains unmodified.
    module.CAP = root
    module.PLAN_SHA256 = plan_sha
    old_argv = sys.argv
    sys.argv = [str(EXECUTOR), "--execute" if execute else "--preflight-only"]
    output = io.StringIO()
    try:
        with redirect_stdout(output):
            module.main()
    except Exception as exc:
        return {"error_type": type(exc).__name__, "error": str(exc), "stdout": output.getvalue()}
    finally:
        sys.argv = old_argv
    stdout = output.getvalue().strip()
    return {"result": json.loads(stdout), "stdout": stdout}


def verify_success(module, root: Path, plan: dict) -> dict:
    report = []
    rows = {row["path"]: row for row in plan["files"]}
    for name, relatives in GROUP_PATHS.items():
        pair = [root / relative for relative in relatives]
        infos = [metadata(path) for path in pair]
        hashes = [digest(path) for path in pair]
        if infos[0]["device"] != infos[1]["device"] or infos[0]["inode"] != infos[1]["inode"]:
            raise RuntimeError(f"FINAL_ALIASES_NOT_SAME_INODE_{name}")
        if any(info["nlink"] != 2 for info in infos):
            raise RuntimeError(f"FINAL_NLINK_NOT_TWO_{name}")
        if hashes[0] != hashes[1] or hashes[0] != rows[relatives[0]]["sha256"]:
            raise RuntimeError(f"FINAL_HASH_MISMATCH_{name}")
        for rel, info in zip(relatives, infos):
            before = rows[rel]
            for key in ("logical_bytes", "mode", "uid", "gid", "mtime_ns", "xattr_sha256"):
                if info[key] != before[key]:
                    raise RuntimeError(f"FINAL_METADATA_MISMATCH_{key}_{rel}")
            if not (info["flags"] & module.COMPRESSION_FLAG):
                raise RuntimeError(f"FINAL_NOT_COMPRESSED_{rel}")
        recovery_rel = root / module.PRIVATE_REL
        recovery_files = sorted(recovery_rel.glob(f"*-{name}-*-*.bin"))
        if len(recovery_files) != 2:
            raise RuntimeError(f"RECOVERY_ALIAS_COUNT_MISMATCH_{name}: {recovery_files}")
        rec_infos = [metadata(path) for path in recovery_files]
        if rec_infos[0]["inode"] != rec_infos[1]["inode"] or rec_infos[0]["nlink"] != 2:
            raise RuntimeError(f"RECOVERY_GROUP_NOT_PRIVATE_HARDLINK_{name}")
        if any(digest(path) != rows[relatives[0]]["sha256"] for path in recovery_files):
            raise RuntimeError(f"RECOVERY_HASH_MISMATCH_{name}")
        if rec_infos[0]["inode"] == infos[0]["inode"]:
            raise RuntimeError(f"RECOVERY_NOT_COW_PRIVATE_{name}")
        if not (rec_infos[0]["flags"] & module.COMPRESSION_FLAG):
            raise RuntimeError(f"RECOVERY_NOT_COMPRESSED_{name}")
        report.append({"group": name, "sha256": hashes[0], "logical_bytes": infos[0]["logical_bytes"], "final_inode": infos[0]["inode"], "final_nlink": infos[0]["nlink"], "recovery_inode": rec_infos[0]["inode"], "recovery_nlink": rec_infos[0]["nlink"], "compressed": True})
    return {"groups": report, "file_count": 4, "all_logical_hashes_and_metadata_preserved": True, "final_alias_groups_valid": True, "private_compressed_recovery_groups_valid": True}


def run_drift_refusal(module, base: Path) -> dict:
    root = base / "drift-refusal"
    root.mkdir()
    plan, plan_sha = write_plan(root)
    changed = root / GROUP_PATHS["discovery"][0]
    with changed.open("ab") as stream:
        stream.write(b"drift\n")
        stream.flush()
        os.fsync(stream.fileno())
    before = {rel: {"sha256": digest(root / rel), **metadata(root / rel)} for pair in GROUP_PATHS.values() for rel in pair}
    try:
        refusal = fixture_call(module, root, plan_sha, execute=True)
    except (AssertionError, RuntimeError):
        raise
    if refusal.get("error_type") not in ("AssertionError", "RuntimeError"):
        raise RuntimeError("DRIFTED_ALIAS_WAS_NOT_REFUSED")
    after = {rel: {"sha256": digest(root / rel), **metadata(root / rel)} for pair in GROUP_PATHS.values() for rel in pair}
    if before != after:
        raise RuntimeError("DRIFT_REFUSAL_CHANGED_AN_INPUT_PATH")
    out = root / module.OUT_REL
    terminal = json.loads((out / "terminal-v1.json").read_text())
    if terminal.get("status") != "STOPPED_ON_DRIFT_OR_IO_ERROR_NO_AUTOMATIC_RETRY":
        raise RuntimeError("DRIFT_REFUSAL_TERMINAL_MISSING")
    return {"status": "DRIFT_REFUSED_BEFORE_REPLACEMENT", "error_receipt": terminal["status"], "error": refusal.get("error"), "stdout": refusal.get("stdout", ""), "input_paths_unchanged_after_refusal": True}


def main() -> None:
    if RESULT.exists() or RESULT.is_symlink():
        raise SystemExit(f"RESULT_ALREADY_EXISTS: {RESULT}")
    module = load_executor()
    temp_root = Path(tempfile.mkdtemp(prefix="historical-v2-hardlink-fixture-", dir="/tmp")).resolve()
    output = {"schema": "historical-v2-hardlink-fixture-test-result-v1", "status": "STARTED", "executor_sha256": EXECUTOR_SHA256, "fixture_root": str(temp_root), "campaign_admission": False, "query_invoked": False, "reserve_access": False}
    success = False
    try:
        assert_apfs(temp_root)
        plan, plan_sha = write_plan(temp_root)
        output["fixture_plan_sha256"] = plan_sha
        preflight_call = fixture_call(module, temp_root, plan_sha, execute=False)
        if "result" not in preflight_call:
            raise RuntimeError(f"FIXTURE_PREFLIGHT_FAILED: {preflight_call}")
        execute_call = fixture_call(module, temp_root, plan_sha, execute=True)
        if "result" not in execute_call:
            raise RuntimeError(f"FIXTURE_EXECUTE_FAILED: {execute_call}")
        verified = verify_success(module, temp_root, plan)
        drift = run_drift_refusal(module, temp_root)
        output.update({"status": "FIXTURE_INTEGRATION_PASSED", "preflight": preflight_call["result"], "preflight_stdout": preflight_call["stdout"], "execution": execute_call["result"], "execution_stdout": execute_call["stdout"], "verified": verified, "drift_refusal": drift})
        success = True
    except Exception as exc:
        output.update({"status": "FIXTURE_INTEGRATION_FAILED_FIXTURE_RETAINED", "error_type": type(exc).__name__, "error": str(exc)})
        raise
    finally:
        if success:
            shutil.rmtree(temp_root)
            output["fixture_root_cleaned_after_success"] = True
            output["fixture_root"] = str(temp_root)
            output["completed_utc_ns"] = time.time_ns()
            RESULT.parent.mkdir(parents=True, exist_ok=True)
            raw = (json.dumps(output, sort_keys=True, indent=2, allow_nan=False) + "\n").encode()
            fd = os.open(RESULT, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            try:
                view = memoryview(raw)
                while view:
                    count = os.write(fd, view)
                    if count <= 0:
                        raise OSError("SHORT_RESULT_WRITE")
                    view = view[count:]
                os.fsync(fd)
            finally:
                os.close(fd)
            dfd = os.open(RESULT.parent, os.O_RDONLY)
            try:
                os.fsync(dfd)
            finally:
                os.close(dfd)
            output["result_sha256"] = hashlib.sha256(raw).hexdigest()
            print(json.dumps(output, sort_keys=True))
        else:
            output["fixture_root_retained"] = True
            output["completed_utc_ns"] = time.time_ns()
            print(json.dumps(output, sort_keys=True), file=sys.stderr)


if __name__ == "__main__":
    main()
