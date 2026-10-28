#!/usr/bin/env python3
"""Plan or run the x86_64 output candidate build using the verified native-test cache.

Default mode is read-only. --execute is for root-controlled use after reviewing
the plan. It preserves native test logs/receipt and reuses the existing
candidate-hash attempt-1 Cargo target directory.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import signal
import subprocess
import sys
import time
from typing import Any

HERE = Path(__file__).resolve().parent
CAPTURE = HERE.parents[3]
DEFAULT_CANDIDATE = CAPTURE / "evidence/qualification/output-only-deployment-v2/source-candidates/output-digest-windowed-r1"
EXPECTED_CANDIDATE_SHA = "a796dff3405a03e1bb96571604716621f306135f97da89aa98d93b5a7c4b1482"
EXPECTED_NATIVE_RUNNER_SHA = "6f7e5ddb23c028d7a8b2b5967fb54b54d0cb2464d04bc59a67fa096272f524db"
EXPECTED_RESUME_RUNNER_SHA = "b0dabb5a183a81a6e854b18afc67364a7922f66344a28ceb550d61dee6705b89"
EXPECTED_FREEZE_SHA = "bc925309bb10bd913566c2ad3757680709636c2f346780847173c16cabdeb3f2"
EXPECTED_ARCHIVE_SHA = "8d44975349c701b17da3c29cbd124c5e0f2c96b21e9ea0d896d7ab25d04cc96e"
EXPECTED_ARCHIVE_BYTES = 90007993
EXPECTED_LOCAL_VERIFY_SHA = "eb8fe8d28e50196f3b8239882651554ec3eef06bfc1e477ea570337a60ad88bd"
MIN_FREE_BYTES = 48 * 1024**3
ATTEMPT_ROOT = CAPTURE / "evidence/build/output-role-candidate" / EXPECTED_CANDIDATE_SHA / "attempt-1"
R1_NATIVE_RESULT = ATTEMPT_ROOT / "native-tests-r1/result.json"
NATIVE_RESULT = ATTEMPT_ROOT / "native-tests-r2/result.json"
TARGET_DIR = ATTEMPT_ROOT / "cargo-target"
LAMBDA_DIR = ATTEMPT_ROOT / "lambda"
STDOUT_PATH = ATTEMPT_ROOT / "release-build.stdout.log"
STDERR_PATH = ATTEMPT_ROOT / "release-build.stderr.log"
RUN_PATH = ATTEMPT_ROOT / "release-build.run.json"
FREEZE_DIR = CAPTURE / "evidence/qualification/output-only-deployment-v2/source-freezes/output-digest-windowed-r1"

class Refusal(ValueError):
    pass


def sha_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def sha_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def canonical(value: Any) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                       allow_nan=False) + "\n").encode()


def require(condition: bool, message: str) -> None:
    if not condition:
        raise Refusal(message)


def safe_file(path: Path) -> Path:
    absolute = path.absolute()
    require(".." not in absolute.parts, "PATH_TRAVERSAL")
    cursor = Path(absolute.anchor)
    for part in absolute.parts[1:]:
        cursor /= part
        require(not cursor.is_symlink(), "PATH_COMPONENT_SYMLINK:" + str(cursor))
    require(absolute.is_file(), "FILE_REQUIRED:" + str(path))
    return absolute


def load_pinned_module(path: Path, expected_sha: str, name: str):
    require(path.is_file() and not path.is_symlink() and sha_file(path) == expected_sha,
            name + "_PIN_MISMATCH_BEFORE_IMPORT")
    spec = importlib.util.spec_from_file_location(name, path)
    require(spec is not None and spec.loader is not None, name + "_IMPORT_FAILED")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def validate_resume_result(result: dict, r1_sha: str) -> None:
    command = ["/Users/harshkashyap/.cargo/bin/cargo", "test", "--offline", "--locked",
               "--features", "lambda", "--lib", "-j", "4", "auxiliary::tests", "--",
               "--test-threads=1"]
    require(result.get("status") == "NATIVE_TESTS_PASSED"
            and result.get("runner_sha256") == EXPECTED_RESUME_RUNNER_SHA
            and result.get("prior_r1_result_sha256") == r1_sha
            and result.get("candidate_manifest_sha256") == EXPECTED_CANDIDATE_SHA
            and result.get("candidate_file_count") == 24479
            and result.get("filter") == "auxiliary::tests"
            and result.get("expected_pass_count") == 14
            and result.get("observed_pass_count") == 14
            and result.get("command") == command
            and result.get("returncode") == 0
            and result.get("stopped_for_disk_floor") is False
            and result.get("interrupted") is False
            and result.get("existing_cargo_target_dir") == str(TARGET_DIR)
            and result.get("fresh_target_created") is False
            and result.get("r1_evidence_modified") is False
            and result.get("campaign_admission") is False
            and result.get("aws_calls") == 0,
            "NATIVE_TEST_R2_RESULT_INVALID")


def verify_candidate_and_native_receipt() -> tuple[dict, dict, str, str]:
    native = load_pinned_module(HERE / "run_native_tests.py", EXPECTED_NATIVE_RUNNER_SHA,
                                "NATIVE_TEST_RUNNER")
    resume = load_pinned_module(HERE / "run_native_tests_resume.py", EXPECTED_RESUME_RUNNER_SHA,
                                "NATIVE_TEST_RESUME_RUNNER")
    manifest = native.validate_candidate(DEFAULT_CANDIDATE, EXPECTED_CANDIDATE_SHA)
    require(len(manifest["files"]) == 24479, "CANDIDATE_FILE_COUNT_MISMATCH")
    require(TARGET_DIR.is_dir() and not TARGET_DIR.is_symlink(), "VERIFIED_NATIVE_TARGET_MISSING")
    require(not (ATTEMPT_ROOT / "native-tests-r1").is_symlink(), "NATIVE_RESULT_DIR_SYMLINK")
    prior, r1_raw_sha = resume.validate_prior_stop()
    require(prior.get("status") == "NATIVE_TESTS_INCOMPLETE_OR_FAILED",
            "NATIVE_R1_STOP_RECEIPT_STATUS")
    result_path = safe_file(NATIVE_RESULT)
    result_raw = result_path.read_bytes()
    result = json.loads(result_raw)
    validate_resume_result(result, r1_raw_sha)
    for key in ("stdout_path", "stderr_path"):
        log = safe_file(Path(result[key]))
        require(log.stat().st_size >= 0, "NATIVE_TEST_R2_LOG_INVALID")
    return manifest, result, sha_bytes(result_raw), r1_raw_sha


def verify_freeze() -> dict[str, Any]:
    freeze_path = safe_file(FREEZE_DIR / "freeze.json")
    local_path = safe_file(FREEZE_DIR / "archive-local-verification.json")
    archive_path = safe_file(FREEZE_DIR / "source.tar.gz")
    require(sha_file(freeze_path) == EXPECTED_FREEZE_SHA, "SOURCE_FREEZE_SHA_MISMATCH")
    freeze = json.loads(freeze_path.read_bytes())
    require(freeze.get("status") == "OUTPUT_SOURCE_BYTES_FROZEN_NOT_BUILD_OR_DEPLOYMENT"
            and freeze.get("source_candidate_manifest_sha256") == EXPECTED_CANDIDATE_SHA
            and freeze.get("files_manifest_sha256") == "beb7ec82c9d142684a9c16b405c4d93c6a66c7cd6695603014e47bd85e5f8cee"
            and freeze.get("source_files") == 24479
            and freeze.get("source_bytes") == 445214772
            and freeze.get("build_status") == "NOT_BUILT"
            and freeze.get("linux_qualification_status") == "NOT_QUALIFIED"
            and freeze.get("deployment_status") == "NOT_DEPLOYED"
            and freeze.get("campaign_admission") is False,
            "SOURCE_FREEZE_SUBJECT_MISMATCH")
    bundle = freeze.get("source_bundle", {})
    require(bundle.get("path") == str(archive_path.relative_to(CAPTURE))
            and bundle.get("bytes") == EXPECTED_ARCHIVE_BYTES
            and bundle.get("sha256") == EXPECTED_ARCHIVE_SHA
            and archive_path.stat().st_size == EXPECTED_ARCHIVE_BYTES
            and sha_file(archive_path) == EXPECTED_ARCHIVE_SHA,
            "SOURCE_ARCHIVE_IDENTITY_MISMATCH")
    require(sha_file(local_path) == EXPECTED_LOCAL_VERIFY_SHA, "LOCAL_ARCHIVE_PROOF_SHA_MISMATCH")
    local = json.loads(local_path.read_bytes())
    require(local.get("status") == "ALL_SOURCE_ARCHIVE_MEMBERS_FULL_SHA256_VERIFIED"
            and local.get("source_bundle_sha256") == EXPECTED_ARCHIVE_SHA
            and local.get("source_manifest_sha256") == EXPECTED_CANDIDATE_SHA
            and local.get("members") == 24480
            and local.get("uncompressed_bytes") == 449434209,
            "LOCAL_ARCHIVE_PROOF_MISMATCH")
    receipt_path = FREEZE_DIR / "source-bundle-s3-receipt.json"
    remote: dict[str, Any] = {"status": "PENDING_OR_NOT_REQUIRED_FOR_LOCAL_BUILD"}
    if receipt_path.exists():
        receipt_path = safe_file(receipt_path)
        receipt = json.loads(receipt_path.read_bytes())
        ref = receipt.get("reference", {})
        require(receipt.get("status") == "SOURCE_BUNDLE_S3_FULL_BYTES_VERIFIED"
                and receipt.get("freeze_sha256") == EXPECTED_FREEZE_SHA
                and ref.get("sha256") == EXPECTED_ARCHIVE_SHA
                and ref.get("bytes") == EXPECTED_ARCHIVE_BYTES
                and ref.get("verification") == "DOWNLOADED_FULL_OBJECT_SHA256",
                "SOURCE_ARCHIVE_S3_RECEIPT_MISMATCH")
        remote = {"status": "FULL_OBJECT_GET_VERIFIED", "receipt_path": str(receipt_path),
                  "receipt_sha256": sha_file(receipt_path), "object": ref}
    return {"freeze_path": str(freeze_path), "freeze_sha256": EXPECTED_FREEZE_SHA,
            "archive_path": str(archive_path), "archive_sha256": EXPECTED_ARCHIVE_SHA,
            "archive_bytes": EXPECTED_ARCHIVE_BYTES, "local_proof_path": str(local_path),
            "local_proof_sha256": EXPECTED_LOCAL_VERIFY_SHA, "remote_archive": remote}


def toolchain() -> tuple[Path, dict[str, str], dict[str, Any]]:
    native = load_pinned_module(HERE / "run_native_tests.py", EXPECTED_NATIVE_RUNNER_SHA,
                                "NATIVE_TEST_RUNNER")
    cargo, env, resolved = native.toolchain(DEFAULT_CANDIDATE)
    config = json.loads((DEFAULT_CANDIDATE / "config/build-toolchain.json").read_bytes())
    cargo_lambda = CAPTURE / "tools/cargo-lambda-v1.9.2/cargo-lambda"
    row = config["tools"]["cargo_lambda_executable"]
    require(cargo_lambda.is_file() and os.access(cargo_lambda, os.X_OK)
            and cargo_lambda.stat().st_size == row["bytes"] and sha_file(cargo_lambda) == row["sha256"],
            "PINNED_CARGO_LAMBDA_MISMATCH")
    version = subprocess.run([str(cargo_lambda), "--version"], cwd=DEFAULT_CANDIDATE,
                             env=env, check=True, capture_output=True, text=True).stdout.strip()
    require(config.get("cargo_lambda_version") in version, "CARGO_LAMBDA_VERSION_MISMATCH")
    # The test runner sets test-only profile overrides; release settings must not inherit them.
    for name in ("CARGO_PROFILE_DEV_DEBUG", "CARGO_PROFILE_TEST_DEBUG", "CARGO_INCREMENTAL"):
        env.pop(name, None)
    env["CARGO_NET_OFFLINE"] = "true"
    env["CARGO_TARGET_DIR"] = str(TARGET_DIR)
    resolved.update({"cargo_lambda": str(cargo_lambda), "cargo_lambda_sha256": row["sha256"],
                     "cargo_lambda_version": version})
    return cargo_lambda, env, resolved


def build_command(cargo_lambda: Path) -> list[str]:
    return [str(cargo_lambda), "lambda", "build", "--release", "--locked", "--offline",
            "--x86-64", "--features", "lambda", "--bin", "bootstrap", "--lambda-dir",
            str(LAMBDA_DIR), "--output-format", "binary", "-j", "4"]


def free_bytes() -> int:
    return shutil.disk_usage(CAPTURE).free


def elf_architecture(path: Path) -> str | None:
    with path.open("rb") as stream:
        header = stream.read(20)
    if len(header) < 20 or header[:4] != b"\x7fELF" or header[4] != 2 or header[5] != 1:
        return None
    machine = int.from_bytes(header[18:20], "little")
    return "x86_64" if machine == 62 else f"ELF_MACHINE_{machine}"


def plan() -> dict[str, Any]:
    manifest, native_result, test_sha, r1_test_sha = verify_candidate_and_native_receipt()
    freeze = verify_freeze()
    cargo_lambda, env, tools = toolchain()
    require(not LAMBDA_DIR.exists() and not LAMBDA_DIR.is_symlink(), "LAMBDA_OUTPUT_ALREADY_EXISTS")
    require(not STDOUT_PATH.exists() and not STDERR_PATH.exists() and not RUN_PATH.exists(),
            "RELEASE_BUILD_OUTPUT_ALREADY_EXISTS")
    free = free_bytes()
    require(free >= MIN_FREE_BYTES, f"DISK_FLOOR_NOT_MET:{free}<{MIN_FREE_BYTES}")
    return {
        "status": "WINDOWED_OUTPUT_RELEASE_BUILD_PLAN_READY_NOT_EXECUTED",
        "runner_sha256": sha_file(Path(__file__)),
        "native_runner_sha256": EXPECTED_NATIVE_RUNNER_SHA,
        "native_resume_runner_sha256": EXPECTED_RESUME_RUNNER_SHA,
        "candidate_manifest_sha256": EXPECTED_CANDIDATE_SHA,
        "candidate_files_manifest_sha256": manifest["files_manifest_sha256"],
        "candidate_file_count": len(manifest["files"]),
        "native_test_result_path": str(NATIVE_RESULT),
        "native_test_result_sha256": test_sha,
        "native_r1_disk_stop_result_sha256": r1_test_sha,
        "native_test_result_status": native_result["status"],
        "native_test_count": 14,
        "source_freeze": freeze,
        "toolchain": tools,
        "build": {"command": build_command(cargo_lambda), "cwd": str(DEFAULT_CANDIDATE),
                  "attempt_root": str(ATTEMPT_ROOT), "existing_cargo_target_dir": str(TARGET_DIR),
                  "lambda_dir": str(LAMBDA_DIR), "expected_bootstrap": str(LAMBDA_DIR / "bootstrap/bootstrap"),
                  "minimum_free_bytes": MIN_FREE_BYTES, "observed_free_bytes": free,
                  "disk_guard_poll_seconds": 1, "binary_scope": "WINDOWED_OUTPUT_ROLE_BOOTSTRAP_ONLY"},
        "environment": {"CARGO_TARGET_DIR": str(TARGET_DIR), "CARGO_NET_OFFLINE": "true",
                        "test_debug_overrides_removed": True},
        "preservation": {"native_test_logs_and_result": "UNCHANGED", "native_cargo_target": "REUSED_IN_PLACE",
                         "main_worker_source_or_package": "UNCHANGED", "active_source_or_config": "UNCHANGED",
                         "aws_calls": 0, "deployment": "NOT_ATTEMPTED",
                         "linux_qualification": "NOT_ESTABLISHED", "campaign_admission": False},
    }


def execute(plan_value: dict[str, Any]) -> dict[str, Any]:
    require(plan_value.get("status") == "WINDOWED_OUTPUT_RELEASE_BUILD_PLAN_READY_NOT_EXECUTED", "PLAN_STATUS")
    require(plan_value.get("runner_sha256") == sha_file(Path(__file__)), "RUNNER_CHANGED_AFTER_PLAN")
    current = plan()
    curr_stable = dict(current)
    prev_stable = dict(plan_value)
    curr_stable["build"] = dict(curr_stable["build"])
    prev_stable["build"] = dict(prev_stable["build"])
    curr_stable["build"].pop("observed_free_bytes", None)
    prev_stable["build"].pop("observed_free_bytes", None)
    require(curr_stable == prev_stable, "BUILD_PLAN_CHANGED_AFTER_PREFLIGHT")
    start_free = free_bytes()
    require(start_free >= MIN_FREE_BYTES, f"DISK_FLOOR_NOT_MET:{start_free}<{MIN_FREE_BYTES}")
    # Create only the new Lambda output directory. Native results and Cargo cache
    # are retained exactly in place.
    LAMBDA_DIR.mkdir(parents=False, exist_ok=False)
    cargo_lambda, env, _ = toolchain()
    command = build_command(cargo_lambda)
    started = time.time()
    stopped = interrupted = False
    monitor_error = None
    with STDOUT_PATH.open("xb") as stdout, STDERR_PATH.open("xb") as stderr:
        proc = subprocess.Popen(command, cwd=DEFAULT_CANDIDATE, env=env,
                                stdout=stdout, stderr=stderr, start_new_session=True)
        try:
            while proc.poll() is None:
                if free_bytes() < MIN_FREE_BYTES:
                    stopped = True
                    break
                time.sleep(1)
        except KeyboardInterrupt:
            interrupted = True
        except Exception as exc:
            monitor_error = type(exc).__name__
        finally:
            if proc.poll() is None and (stopped or interrupted or monitor_error):
                os.killpg(proc.pid, signal.SIGINT)
                try:
                    proc.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    os.killpg(proc.pid, signal.SIGKILL)
                    proc.wait()
        code = proc.wait()
    # Recheck candidate, native r1/r2 evidence, release runner and source freeze
    # after the child exits before emitting the terminal receipt.
    manifest_after, _r2_after, r2_sha_after, r1_sha_after = verify_candidate_and_native_receipt()
    require(len(manifest_after["files"]) == 24479
            and r2_sha_after == plan_value["native_test_result_sha256"]
            and r1_sha_after == plan_value["native_r1_disk_stop_result_sha256"],
            "SOURCE_OR_NATIVE_EVIDENCE_CHANGED_DURING_BUILD")
    require(verify_freeze() == plan_value["source_freeze"], "SOURCE_FREEZE_CHANGED_DURING_BUILD")
    require(sha_file(Path(__file__)) == plan_value["runner_sha256"], "RELEASE_RUNNER_CHANGED_DURING_BUILD")
    binary = LAMBDA_DIR / "bootstrap/bootstrap"
    binary_info = None
    if code == 0 and not stopped and not interrupted and monitor_error is None and binary.is_file():
        arch = elf_architecture(binary)
        binary_info = {"path": str(binary), "bytes": binary.stat().st_size,
                       "sha256": sha_file(binary), "elf_architecture": arch}
    result = {
        "status": "STOPPED_DISK_FLOOR" if stopped else "INTERRUPTED" if interrupted else
                  "MONITOR_ERROR" if monitor_error else "BUILD_EXITED",
        "candidate_manifest_sha256": EXPECTED_CANDIDATE_SHA,
        "native_test_result_sha256": plan_value["native_test_result_sha256"],
        "native_r1_disk_stop_result_sha256": plan_value["native_r1_disk_stop_result_sha256"],
        "source_freeze_sha256": EXPECTED_FREEZE_SHA,
        "command": command, "returncode": code,
        "started_unix_seconds": started, "ended_unix_seconds": time.time(),
        "free_bytes_start": start_free, "free_bytes_end": free_bytes(),
        "minimum_free_bytes": MIN_FREE_BYTES, "stopped_for_disk_floor": stopped,
        "interrupted": interrupted, "monitor_error_type": monitor_error,
        "stdout_path": str(STDOUT_PATH), "stderr_path": str(STDERR_PATH),
        "bootstrap": binary_info, "qualification_status": "BUILD_ONLY_NOT_LINUX_QUALIFIED",
        "deployment_status": "NOT_ATTEMPTED", "campaign_admission": False, "aws_calls": 0,
    }
    with RUN_PATH.open("xb") as stream:
        stream.write(canonical(result))
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args(argv)
    value = plan()
    if args.execute:
        result = execute(value)
        print(json.dumps(result, sort_keys=True, indent=2))
        return 0 if (result["status"] == "BUILD_EXITED" and result["returncode"] == 0
                     and result["bootstrap"] and result["bootstrap"]["elf_architecture"] == "x86_64") else 2
    print(json.dumps(value, sort_keys=True, indent=2))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Refusal as exc:
        print(json.dumps({"status": "REFUSED", "reason": str(exc), "aws_calls": 0,
                          "campaign_admission": False}, sort_keys=True), file=sys.stderr)
        raise SystemExit(2)
