#!/usr/bin/env python3
"""Pinned, disk-guarded output-role build runner.

Default mode validates the immutable archived-r1 source candidate, toolchain,
and disk budget, then writes a build plan. It does not compile or contact AWS.
Compilation requires the explicit --execute flag and writes only to new,
external artifact/cache directories keyed by the candidate manifest hash.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import signal
import subprocess
import sys
import tarfile
import tempfile
import time
from typing import Any


HERE = Path(__file__).resolve().parent
CAPTURE = HERE.parents[3]
CANDIDATE = CAPTURE / "evidence/qualification/output-only-deployment-v2/source-candidates/archived-r1"
EXPECTED_CANDIDATE_SHA = "29bfea6b262a8e03856c1d6c791c11dc4d3e0dba1abd4d4fcdc845d3c745eb27"
EXPECTED_FILES_SHA = "7f442ad7ddc59b6daa3adcac6be5a301fe64063e8a08584605227f7e2827dcb0"
SOURCE_FREEZE_DIR = CAPTURE / "evidence/qualification/output-only-deployment-v2/source-freezes/archived-r1"
SOURCE_FREEZE_MANIFEST_SHA = "2c9a52a98e4fcf13e10e50df977ced5564d686c01891d65286a7cde7fee1ddd4"
SOURCE_ARCHIVE_SHA = "217fc3e82ca3c3d9b10be1d9975e1bbe66818ef672421b30e83744375c783ab2"
SOURCE_ARCHIVE_BYTES = 89968511
SOURCE_ARCHIVE_LOCAL_VERIFY_SHA = "6cdf933d4f20ca35d079df0c9dcc3f2c6c8c66eb0793fcd8ff1576228988ed24"
SOURCE_ARCHIVE_S3_RECEIPT_SHA = "631ff56b250360213b157c00ef9fdb7ae95757c6c8480d2b30c23a6303535d74"
MIN_FREE_BYTES = 48 * 1024**3
PLAN_PARENT = HERE / "plans"


class Refusal(ValueError):
    pass


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def canonical(value: Any) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False) + "\n").encode()


def file_sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def require(ok: bool, reason: str) -> None:
    if not ok:
        raise Refusal(reason)


def reject_symlink_ancestors(path: Path) -> None:
    absolute = path.absolute()
    cursor = Path(absolute.anchor)
    for part in absolute.parts[1:]:
        cursor = cursor / part
        require(not cursor.is_symlink(), f"PATH_COMPONENT_SYMLINK:{cursor}")


def safe_regular(root: Path, rel: str) -> Path:
    posix = PurePosixPath(rel)
    require(not posix.is_absolute() and ".." not in posix.parts and bool(posix.parts), f"UNSAFE_SOURCE_PATH:{rel}")
    path = root.joinpath(*posix.parts)
    cursor = root
    require(not root.is_symlink(), "CANDIDATE_ROOT_SYMLINK")
    for part in posix.parts:
        cursor = cursor / part
        require(not cursor.is_symlink(), f"SOURCE_SYMLINK:{rel}")
    require(path.is_file(), f"SOURCE_FILE_MISSING:{rel}")
    return path


def validate_candidate(root: Path | None = None) -> dict[str, Any]:
    root = CANDIDATE if root is None else root
    root = root.absolute()
    require(root == CANDIDATE.absolute(), "UNAPPROVED_CANDIDATE_PATH")
    manifest_path = safe_regular(root, "SOURCE-CANDIDATE-MANIFEST.json")
    manifest_raw = manifest_path.read_bytes()
    require(sha(manifest_raw) == EXPECTED_CANDIDATE_SHA, "CANDIDATE_MANIFEST_SHA_MISMATCH")
    manifest = json.loads(manifest_raw)
    require(manifest.get("status") == "OUTPUT_ROLE_SOURCE_CANDIDATE_ONLY_NOT_BUILD_OR_ADMISSION", "CANDIDATE_STATUS_MISMATCH")
    require(manifest.get("files_manifest_sha256") == EXPECTED_FILES_SHA, "CANDIDATE_FILES_MANIFEST_PIN_MISMATCH")
    require(manifest.get("build_status") == "NOT_BUILT" and manifest.get("linux_qualification_status") == "NOT_QUALIFIED" and manifest.get("deployment_status") == "NOT_DEPLOYED" and manifest.get("campaign_admission") is False, "CANDIDATE_CLAIMS_NOT_PENDING")
    rows = manifest.get("files")
    require(isinstance(rows, list) and rows and sha(canonical(rows)) == EXPECTED_FILES_SHA, "CANDIDATE_FILE_LIST_DIGEST_MISMATCH")
    names = [row.get("path") for row in rows]
    require(all(isinstance(name, str) for name in names) and names == sorted(names) and len(set(names)) == len(names), "CANDIDATE_FILE_LIST_ORDER_OR_DUPLICATE")
    expected = set(names)
    actual: set[str] = set()
    for path in root.rglob("*"):
        if path.is_symlink():
            raise Refusal(f"CANDIDATE_TREE_SYMLINK:{path.relative_to(root)}")
        if path.is_file() and path.relative_to(root).as_posix() != "SOURCE-CANDIDATE-MANIFEST.json":
            actual.add(path.relative_to(root).as_posix())
    require(actual == expected, "CANDIDATE_FILE_SET_CHANGED")
    for row in rows:
        source = safe_regular(root, row["path"])
        stat = source.stat()
        require(stat.st_size == row.get("bytes") and file_sha(source) == row.get("sha256"), f"CANDIDATE_FILE_IDENTITY_CHANGED:{row['path']}")
    return manifest


def validate_toolchain(root: Path | None = None) -> dict[str, Any]:
    root = CANDIDATE if root is None else root
    manifest = json.loads(safe_regular(root, "config/build-toolchain.json").read_bytes())
    require(manifest.get("status") == "PINNED_LOCAL_BUILD_TOOLCHAIN" and manifest.get("target") == "x86_64-unknown-linux-gnu", "TOOLCHAIN_MANIFEST_STATUS_OR_TARGET")
    tool_rows = manifest["tools"]
    cargo_lambda = CAPTURE / "tools/cargo-lambda-v1.9.2/cargo-lambda"
    zig = CAPTURE / "tools/zig/0.14.1/ziglang/zig"
    expected = ((cargo_lambda, tool_rows["cargo_lambda_executable"]), (zig, tool_rows["zig_executable"]))
    resolved = {}
    for path, row in expected:
        require(path.is_file() and os.access(path, os.X_OK), f"PINNED_TOOL_MISSING_OR_NOT_EXECUTABLE:{path}")
        require(path.stat().st_size == row["bytes"] and file_sha(path) == row["sha256"], f"PINNED_TOOL_HASH_MISMATCH:{path.name}")
        resolved[path.name] = str(path)
    for archive in (tool_rows["cargo_lambda_archive"], tool_rows["zig_wheel"]):
        path = CAPTURE / archive["path"]
        require(path.is_file() and path.stat().st_size == archive["bytes"] and file_sha(path) == archive["sha256"], f"PINNED_TOOL_ARCHIVE_MISMATCH:{path.name}")
    cargo_path = shutil.which("cargo")
    rustc_path = shutil.which("rustc")
    require(cargo_path is not None and rustc_path is not None, "CARGO_OR_RUSTC_NOT_FOUND")
    env = clean_build_env(cargo_path, zig)
    cargo_version = subprocess.run([cargo_path, "--version"], cwd=root, env=env, check=True, capture_output=True, text=True).stdout.strip()
    rustc_version = subprocess.run([rustc_path, "--version"], cwd=root, env=env, check=True, capture_output=True, text=True).stdout.strip()
    require(cargo_version == manifest["cargo_version"], f"CARGO_VERSION_MISMATCH:{cargo_version}")
    require(rustc_version == manifest["rustc_version"], f"RUSTC_VERSION_MISMATCH:{rustc_version}")
    resolved["cargo"] = str(Path(cargo_path).resolve())
    resolved["rustc"] = str(Path(rustc_path).resolve())
    resolved["cargo_sha256"] = file_sha(Path(cargo_path))
    resolved["rustc_sha256"] = file_sha(Path(rustc_path))
    return {"manifest_sha256": file_sha(root / "config/build-toolchain.json"), "cargo_version": cargo_version, "rustc_version": rustc_version, "cargo_lambda_version": manifest["cargo_lambda_version"], "zig_version": manifest["zig_version"], "tools": resolved, "toolchain_sha256s": {name: row["sha256"] for name, row in tool_rows.items() if isinstance(row, dict) and "sha256" in row}}


def validate_source_freeze() -> dict[str, Any]:
    freeze_path = SOURCE_FREEZE_DIR / "freeze.json"
    local_verify_path = SOURCE_FREEZE_DIR / "archive-local-verification.json"
    s3_receipt_path = SOURCE_FREEZE_DIR / "source-bundle-s3-receipt.json"
    archive_path = SOURCE_FREEZE_DIR / "source.tar.gz"
    for path in (freeze_path, local_verify_path, s3_receipt_path, archive_path):
        reject_symlink_ancestors(path)
    require(file_sha(freeze_path) == SOURCE_FREEZE_MANIFEST_SHA, "SOURCE_FREEZE_MANIFEST_SHA_MISMATCH")
    freeze = json.loads(freeze_path.read_bytes())
    require(freeze.get("status") == "OUTPUT_SOURCE_BYTES_FROZEN_NOT_BUILD_OR_DEPLOYMENT", "SOURCE_FREEZE_STATUS_MISMATCH")
    require(freeze.get("source_candidate_manifest_sha256") == EXPECTED_CANDIDATE_SHA and freeze.get("files_manifest_sha256") == EXPECTED_FILES_SHA, "SOURCE_FREEZE_CANDIDATE_IDENTITY_MISMATCH")
    require(freeze.get("source_files") == 24475 and freeze.get("source_bytes") == 445155754, "SOURCE_FREEZE_SIZE_MISMATCH")
    require(freeze.get("build_status") == "NOT_BUILT" and freeze.get("linux_qualification_status") == "NOT_QUALIFIED" and freeze.get("deployment_status") == "NOT_DEPLOYED" and freeze.get("campaign_admission") is False, "SOURCE_FREEZE_STATUS_CLAIMS")
    bundle = freeze.get("source_bundle", {})
    require(bundle.get("path") == str(archive_path.relative_to(CAPTURE)) and bundle.get("bytes") == SOURCE_ARCHIVE_BYTES and bundle.get("sha256") == SOURCE_ARCHIVE_SHA and bundle.get("encoding") == "deterministic_tar_gzip_mtime0", "SOURCE_FREEZE_BUNDLE_IDENTITY")
    require(archive_path.stat().st_size == SOURCE_ARCHIVE_BYTES and file_sha(archive_path) == SOURCE_ARCHIVE_SHA, "SOURCE_ARCHIVE_BYTES_MISMATCH")
    require(file_sha(local_verify_path) == SOURCE_ARCHIVE_LOCAL_VERIFY_SHA, "SOURCE_ARCHIVE_LOCAL_PROOF_SHA_MISMATCH")
    local = json.loads(local_verify_path.read_bytes())
    require(local.get("status") == "ALL_SOURCE_ARCHIVE_MEMBERS_FULL_SHA256_VERIFIED" and local.get("source_bundle_sha256") == SOURCE_ARCHIVE_SHA and local.get("source_manifest_sha256") == EXPECTED_CANDIDATE_SHA and local.get("members") == 24476 and local.get("uncompressed_bytes") == 449373815, "SOURCE_ARCHIVE_LOCAL_PROOF_MISMATCH")
    require(file_sha(s3_receipt_path) == SOURCE_ARCHIVE_S3_RECEIPT_SHA, "SOURCE_ARCHIVE_S3_RECEIPT_SHA_MISMATCH")
    s3 = json.loads(s3_receipt_path.read_bytes())
    ref = s3.get("reference", {})
    require(s3.get("status") == "SOURCE_BUNDLE_S3_FULL_BYTES_VERIFIED" and s3.get("freeze_sha256") == SOURCE_FREEZE_MANIFEST_SHA and s3.get("source_candidate_manifest_sha256") == EXPECTED_CANDIDATE_SHA and s3.get("lambda_invocations") == 0, "SOURCE_ARCHIVE_S3_RECEIPT_STATUS")
    require(ref.get("sha256") == SOURCE_ARCHIVE_SHA and ref.get("bytes") == SOURCE_ARCHIVE_BYTES and ref.get("verification") == "DOWNLOADED_FULL_OBJECT_SHA256" and ref.get("version_state") == "UNVERSIONED" and ref.get("version_id") is None and bool(ref.get("etag")), "SOURCE_ARCHIVE_S3_RECEIPT_OBJECT_IDENTITY")
    require(isinstance(ref.get("bucket"), str) and isinstance(ref.get("key"), str) and ref.get("key", "").endswith("/" + SOURCE_ARCHIVE_SHA), "SOURCE_ARCHIVE_S3_RECEIPT_KEY")
    return {"freeze_manifest_path": str(freeze_path), "freeze_manifest_sha256": SOURCE_FREEZE_MANIFEST_SHA, "archive_path": str(archive_path), "archive_sha256": SOURCE_ARCHIVE_SHA, "archive_bytes": SOURCE_ARCHIVE_BYTES, "local_verification_path": str(local_verify_path), "local_verification_sha256": SOURCE_ARCHIVE_LOCAL_VERIFY_SHA, "local_verified_members": local["members"], "local_uncompressed_bytes": local["uncompressed_bytes"], "remote_receipt_path": str(s3_receipt_path), "remote_receipt_sha256": SOURCE_ARCHIVE_S3_RECEIPT_SHA, "remote_storage_identity": "UNVERSIONED_CONTENT_SHA256_WITH_FULL_GET_VERIFICATION", "remote_bucket": ref["bucket"], "remote_key": ref["key"], "remote_etag": ref["etag"], "remote_mutation_limit": ref.get("mutation_limit")}


def output_paths(candidate_sha: str) -> tuple[Path, Path, Path]:
    # r1's output directory is immutable history: its first CLI attempt exited
    # before compilation. The corrected command gets a distinct r2 path.
    root = CAPTURE / "evidence/build/output-role-candidate" / candidate_sha / "attempt-2"
    return root, root / "cargo-target", root / "lambda"


def free_bytes(path: Path) -> int:
    return shutil.disk_usage(path).free


def clean_build_env(cargo_path: str, zig_path: Path, target_dir: Path | None = None) -> dict[str, str]:
    env = os.environ.copy()
    for name in list(env):
        if name.startswith(("CARGO_PROFILE_", "CARGO_TARGET_", "CARGO_BUILD_", "CC_", "AR_")) or name in {
            "RUSTFLAGS", "CARGO_ENCODED_RUSTFLAGS", "CARGO", "RUSTC", "RUSTC_WRAPPER",
            "RUSTC_WORKSPACE_WRAPPER", "RUSTUP_TOOLCHAIN", "RUSTC_BOOTSTRAP", "CC", "AR",
            "CFLAGS", "CXXFLAGS", "LDFLAGS",
        }:
            env.pop(name, None)
    env["PATH"] = f"{zig_path.parent}{os.pathsep}{Path(cargo_path).parent}{os.pathsep}{env.get('PATH', '')}"
    env["CARGO_NET_OFFLINE"] = "true"
    if target_dir is not None:
        env["CARGO_TARGET_DIR"] = str(target_dir)
    return env


def build_command(toolchain: dict[str, Any], target_dir: Path, lambda_dir: Path) -> tuple[list[str], dict[str, str]]:
    cargo_lambda = Path(toolchain["tools"]["cargo-lambda"])
    env = clean_build_env(toolchain["tools"]["cargo"], Path(toolchain["tools"]["zig"]), target_dir)
    args = [str(cargo_lambda), "lambda", "build", "--release", "--locked", "--offline", "--x86-64", "--features", "lambda", "--bin", "bootstrap", "--lambda-dir", str(lambda_dir), "--output-format", "binary", "-j", "4"]
    return args, env


def plan(root: Path | None = None, minimum_free: int | None = None) -> dict[str, Any]:
    root = CANDIDATE if root is None else root
    minimum_free = MIN_FREE_BYTES if minimum_free is None else minimum_free
    require(minimum_free >= MIN_FREE_BYTES, "DISK_FLOOR_CANNOT_BE_LOWERED")
    source = validate_candidate(root)
    toolchain = validate_toolchain(root)
    source_freeze = validate_source_freeze()
    build_root, target_dir, lambda_dir = output_paths(EXPECTED_CANDIDATE_SHA)
    require(not build_root.exists(), "OUTPUT_BUILD_DIRECTORY_ALREADY_EXISTS")
    current_free = free_bytes(CAPTURE)
    require(current_free >= minimum_free, f"DISK_FLOOR_NOT_MET:{current_free}<{minimum_free}")
    args, _ = build_command(toolchain, target_dir, lambda_dir)
    return {
        "schema_version": 1,
        "status": "OUTPUT_BUILD_PLAN_READY_NOT_EXECUTED",
        "runner_source_sha256": file_sha(Path(__file__)),
        "candidate_manifest_sha256": EXPECTED_CANDIDATE_SHA,
        "candidate_files_manifest_sha256": EXPECTED_FILES_SHA,
        "candidate_file_count": len(source["files"]),
        "candidate_source_bytes": sum(row["bytes"] for row in source["files"]),
        "toolchain": toolchain,
        "source_freeze": source_freeze,
        "build": {"command": args, "cwd": str(root), "target_dir": str(target_dir), "lambda_dir": str(lambda_dir), "expected_bootstrap": str(lambda_dir / "bootstrap/bootstrap"), "binary_scope": "OUTPUT_ROLE_BOOTSTRAP_ONLY", "minimum_free_bytes": minimum_free, "observed_free_bytes": current_free, "disk_guard_poll_seconds": 1.0},
        "source_bundle": {"status": "LOCAL_AND_S3_FULL_OBJECT_HASH_VERIFIED_UNVERSIONED", "freeze_manifest_sha256": SOURCE_FREEZE_MANIFEST_SHA, "archive_sha256": SOURCE_ARCHIVE_SHA, "archive_bytes": SOURCE_ARCHIVE_BYTES, "archive_local_verification_sha256": SOURCE_ARCHIVE_LOCAL_VERIFY_SHA, "s3_receipt_sha256": SOURCE_ARCHIVE_S3_RECEIPT_SHA, "version_state": "UNVERSIONED"},
        "preservation": {"main_role_build_or_package": "UNCHANGED", "active_source_or_config": "UNCHANGED", "aws_calls": 0, "deployment": "NOT_ATTEMPTED", "qualification": "NOT_ESTABLISHED"},
    }


def snapshot_candidate() -> str:
    return sha(canonical(validate_candidate()))


def execute(build_plan: dict[str, Any], poll_seconds: float = 1.0) -> dict[str, Any]:
    require(build_plan.get("status") == "OUTPUT_BUILD_PLAN_READY_NOT_EXECUTED", "BUILD_PLAN_STATUS")
    require(build_plan.get("runner_source_sha256") == file_sha(Path(__file__)), "BUILD_PLAN_RUNNER_SOURCE_MISMATCH")
    require(build_plan.get("candidate_manifest_sha256") == EXPECTED_CANDIDATE_SHA and build_plan.get("candidate_files_manifest_sha256") == EXPECTED_FILES_SHA, "BUILD_PLAN_CANDIDATE_PIN")
    current_toolchain = validate_toolchain()
    require(current_toolchain == build_plan.get("toolchain"), "TOOLCHAIN_CHANGED_AFTER_PLAN")
    current_freeze = validate_source_freeze()
    require(current_freeze == build_plan.get("source_freeze"), "SOURCE_FREEZE_CHANGED_AFTER_PLAN")
    source_before = snapshot_candidate()
    build_root, target_dir, lambda_dir = output_paths(EXPECTED_CANDIDATE_SHA)
    reject_symlink_ancestors(build_root)
    expected_command, _ = build_command(current_toolchain, target_dir, lambda_dir)
    require(build_plan.get("build", {}).get("command") == expected_command, "BUILD_COMMAND_CHANGED_AFTER_PLAN")
    require(build_plan["build"].get("cwd") == str(CANDIDATE), "BUILD_CWD_CHANGED_AFTER_PLAN")
    require(build_plan["build"].get("target_dir") == str(target_dir) and build_plan["build"].get("lambda_dir") == str(lambda_dir), "BUILD_OUTPUT_PATH_CHANGED_AFTER_PLAN")
    require(build_plan["build"].get("expected_bootstrap") == str(lambda_dir / "bootstrap/bootstrap"), "BUILD_EXPECTED_BINARY_PATH_CHANGED")
    require(build_plan["build"].get("minimum_free_bytes", 0) >= MIN_FREE_BYTES, "BUILD_PLAN_DISK_FLOOR_LOWERED")
    require(poll_seconds == build_plan["build"].get("disk_guard_poll_seconds") == 1.0, "DISK_GUARD_POLL_INTERVAL_CHANGED")
    require(not build_root.exists(), "OUTPUT_BUILD_DIRECTORY_ALREADY_EXISTS")
    minimum = build_plan["build"]["minimum_free_bytes"]
    free_start = free_bytes(CAPTURE)
    require(free_start >= minimum, f"DISK_FLOOR_NOT_MET:{free_start}<{minimum}")
    build_root.mkdir(parents=True, exist_ok=False)
    target_dir.mkdir()
    lambda_dir.mkdir()
    log_out = build_root / "stdout.log"
    log_err = build_root / "stderr.log"
    command = build_plan["build"]["command"]
    env = clean_build_env(build_plan["toolchain"]["tools"]["cargo"], Path(build_plan["toolchain"]["tools"]["zig"]), target_dir)
    started = time.time()
    stopped_for_disk = False
    interrupted = False
    monitor_error = None
    with log_out.open("xb") as stdout, log_err.open("xb") as stderr:
        proc = subprocess.Popen(command, cwd=build_plan["build"]["cwd"], env=env, stdout=stdout, stderr=stderr, start_new_session=True)
        try:
            while proc.poll() is None:
                current = free_bytes(CAPTURE)
                if current < minimum:
                    stopped_for_disk = True
                    break
                time.sleep(poll_seconds)
        except KeyboardInterrupt:
            interrupted = True
        except Exception as exc:
            monitor_error = type(exc).__name__
        finally:
            if proc.poll() is None and (stopped_for_disk or interrupted or monitor_error is not None):
                os.killpg(proc.pid, signal.SIGINT)
                try:
                    proc.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    os.killpg(proc.pid, signal.SIGKILL)
                    proc.wait()
        return_code = proc.wait()
    after = snapshot_candidate()
    binary = Path(build_plan["build"]["expected_bootstrap"])
    binary_info = None
    if not stopped_for_disk and return_code == 0 and binary.is_file():
        binary_info = {"path": str(binary), "bytes": binary.stat().st_size, "sha256": file_sha(binary)}
    status = "STOPPED_DISK_FLOOR" if stopped_for_disk else "INTERRUPTED" if interrupted else "MONITOR_ERROR" if monitor_error else "BUILD_EXITED"
    return {"schema_version": 1, "status": status, "monitor_error_type": monitor_error, "returncode": return_code, "started_unix_seconds": started, "ended_unix_seconds": time.time(), "free_bytes_start": free_start, "free_bytes_end": free_bytes(CAPTURE), "minimum_free_bytes": minimum, "candidate_snapshot_sha256_before": source_before, "candidate_snapshot_sha256_after": after, "candidate_unchanged": source_before == after, "command": command, "stdout_path": str(log_out), "stderr_path": str(log_err), "bootstrap": binary_info, "qualification_status": "NOT_ESTABLISHED", "deployment_status": "NOT_ATTEMPTED", "aws_calls": 0}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--plan-output", type=Path, required=True)
    parser.add_argument("--minimum-free-bytes", type=int, default=MIN_FREE_BYTES)
    parser.add_argument("--execute", action="store_true", help="run the output-only build after all pins and disk guards pass")
    args = parser.parse_args(argv)
    result = plan(minimum_free=args.minimum_free_bytes)
    out = args.plan_output.absolute()
    allowed = PLAN_PARENT.absolute()
    require(".." not in args.plan_output.parts and out.parent == allowed, "PLAN_OUTPUT_OUTSIDE_STAGING")
    cursor = out
    while cursor != cursor.parent:
        require(not cursor.is_symlink(), f"PLAN_OUTPUT_SYMLINK:{cursor}")
        cursor = cursor.parent
    require(not out.exists(), "PLAN_OUTPUT_EXISTS")
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("xb") as f:
        f.write(canonical(result))
    if args.execute:
        run = execute(result)
        run_path = out.with_name(out.stem + ".run.json")
        require(not run_path.exists(), "BUILD_RUN_RECEIPT_EXISTS")
        with run_path.open("xb") as f:
            f.write(canonical(run))
        print(json.dumps(run, sort_keys=True, indent=2))
        return 0 if run["status"] == "BUILD_EXITED" and run["returncode"] == 0 and run["candidate_unchanged"] and run["bootstrap"] else 2
    print(json.dumps(result, sort_keys=True, indent=2))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Refusal as exc:
        print(json.dumps({"status": "REFUSED", "reason": str(exc), "aws_calls": 0}, sort_keys=True), file=sys.stderr)
        raise SystemExit(2)
