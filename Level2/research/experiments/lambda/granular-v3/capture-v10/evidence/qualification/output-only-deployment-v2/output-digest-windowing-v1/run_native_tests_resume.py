#!/usr/bin/env python3
"""Resume the exact candidate native test in the already-populated Cargo target.

The runner accepts only the pinned r1 disk-floor stop receipt with no test
summary. It writes r2 logs/results and never deletes or recreates the Cargo
target or r1 evidence.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time
from typing import Any

HERE = Path(__file__).resolve().parent
CAPTURE = HERE.parents[3]
DEFAULT_CANDIDATE = CAPTURE / "evidence/qualification/output-only-deployment-v2/source-candidates/output-digest-windowed-r1"
EXPECTED_CANDIDATE_SHA = "a796dff3405a03e1bb96571604716621f306135f97da89aa98d93b5a7c4b1482"
NATIVE_RUNNER = HERE / "run_native_tests.py"
NATIVE_RUNNER_SHA = "6f7e5ddb23c028d7a8b2b5967fb54b54d0cb2464d04bc59a67fa096272f524db"
R1_RESULT = CAPTURE / "evidence/build/output-role-candidate" / EXPECTED_CANDIDATE_SHA / "attempt-1/native-tests-r1/result.json"
R1_RESULT_SHA = "b8cd419a3639b673aefb38878a0e8a1aa3dd22f85b9fb95299934714dbd493a7"
ATTEMPT_ROOT = CAPTURE / "evidence/build/output-role-candidate" / EXPECTED_CANDIDATE_SHA / "attempt-1"
TARGET_DIR = ATTEMPT_ROOT / "cargo-target"
R2_DIR = ATTEMPT_ROOT / "native-tests-r2"
R2_RESULT = R2_DIR / "result.json"
MIN_FREE_BYTES = 48 * 1024**3
EXPECTED_COMMAND = [
    "/Users/harshkashyap/.cargo/bin/cargo", "test", "--offline", "--locked", "--features", "lambda",
    "--lib", "-j", "4", "auxiliary::tests", "--", "--test-threads=1",
]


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


def require(condition: bool, reason: str) -> None:
    if not condition:
        raise Refusal(reason)


def free_bytes() -> int:
    import shutil
    return shutil.disk_usage(CAPTURE).free


def validate_prior_stop() -> tuple[dict, str]:
    require(NATIVE_RUNNER.is_file() and sha_file(NATIVE_RUNNER) == NATIVE_RUNNER_SHA,
            "NATIVE_RUNNER_PIN_MISMATCH")
    require(R1_RESULT.is_file() and not R1_RESULT.is_symlink()
            and sha_file(R1_RESULT) == R1_RESULT_SHA, "R1_STOP_RECEIPT_PIN_MISMATCH")
    result_raw = R1_RESULT.read_bytes()
    result = json.loads(result_raw)
    require(result.get("status") == "NATIVE_TESTS_INCOMPLETE_OR_FAILED"
            and result.get("candidate_manifest_sha256") == EXPECTED_CANDIDATE_SHA
            and result.get("runner_sha256") == NATIVE_RUNNER_SHA
            and result.get("stopped_for_disk_floor") is True
            and result.get("interrupted") is False
            and result.get("minimum_free_bytes") == MIN_FREE_BYTES
            and result.get("cargo_target_dir") == str(TARGET_DIR)
            and len(result.get("tests", [])) == 1,
            "R1_RECEIPT_NOT_EXPECTED_DISK_STOP")
    row = result["tests"][0]
    require(row.get("filter") == "auxiliary::tests"
            and row.get("command") == EXPECTED_COMMAND
            and row.get("expected_pass_count") == 14
            and row.get("observed_pass_count") is None
            and row.get("passed") is False
            and row.get("returncode") == -2,
            "R1_TEST_RESULT_NOT_EMPTY_DISK_STOP")
    for log_key in ("stdout_path", "stderr_path"):
        log = Path(row[log_key])
        require(log.is_file() and not log.is_symlink(), "R1_LOG_MISSING_OR_SYMLINK")
        require("test result:" not in log.read_text(errors="replace"), "R1_HAS_TEST_RESULT_SUMMARY")
    require(TARGET_DIR.is_dir() and not TARGET_DIR.is_symlink(), "EXISTING_CARGO_TARGET_MISSING")
    return result, sha_bytes(result_raw)


def load_native_module():
    import importlib.util
    require(NATIVE_RUNNER.is_file() and not NATIVE_RUNNER.is_symlink()
            and sha_file(NATIVE_RUNNER) == NATIVE_RUNNER_SHA,
            "NATIVE_RUNNER_PIN_MISMATCH_BEFORE_IMPORT")
    spec = importlib.util.spec_from_file_location("native_resume_source", NATIVE_RUNNER)
    if not spec or not spec.loader:
        raise Refusal("NATIVE_RUNNER_IMPORT_FAILED")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def plan() -> dict[str, Any]:
    native = load_native_module()
    manifest = native.validate_candidate(DEFAULT_CANDIDATE, EXPECTED_CANDIDATE_SHA)
    prior, prior_sha = validate_prior_stop()
    require(len(manifest["files"]) == 24479, "CANDIDATE_FILE_COUNT_MISMATCH")
    require(not R2_DIR.exists() and not R2_DIR.is_symlink(), "R2_OUTPUT_ALREADY_EXISTS")
    current_free = free_bytes()
    require(current_free >= MIN_FREE_BYTES, f"DISK_FLOOR_NOT_MET:{current_free}<{MIN_FREE_BYTES}")
    cargo, env, tools = native.toolchain(DEFAULT_CANDIDATE)
    env["CARGO_TARGET_DIR"] = str(TARGET_DIR)
    command = [cargo, "test", "--offline", "--locked", "--features", "lambda", "--lib", "-j", "4",
               "auxiliary::tests", "--", "--test-threads=1"]
    # The resolved executable is pinned through the same manifest version check;
    # ensure it is byte-for-byte the path from r1's captured argv.
    require(command == EXPECTED_COMMAND, "CARGO_COMMAND_CHANGED_FROM_R1")
    return {
        "status": "NATIVE_TEST_RESUME_PLAN_READY_NOT_EXECUTED",
        "runner_sha256": sha_file(Path(__file__)),
        "prior_native_runner_sha256": NATIVE_RUNNER_SHA,
        "candidate_manifest_sha256": EXPECTED_CANDIDATE_SHA,
        "candidate_file_count": len(manifest["files"]),
        "prior_r1_result_path": str(R1_RESULT),
        "prior_r1_result_sha256": prior_sha,
        "prior_r1_status": prior["status"],
        "prior_r1_stopped_for_disk_floor": prior["stopped_for_disk_floor"],
        "command": command,
        "working_directory": str(DEFAULT_CANDIDATE),
        "existing_cargo_target_dir": str(TARGET_DIR),
        "new_result_dir": str(R2_DIR),
        "toolchain": tools,
        "test_profile_environment": {"CARGO_PROFILE_DEV_DEBUG": "0", "CARGO_PROFILE_TEST_DEBUG": "0",
                                      "CARGO_INCREMENTAL": "0", "CARGO_TARGET_DIR": str(TARGET_DIR)},
        "observed_free_bytes": current_free,
        "minimum_free_bytes": MIN_FREE_BYTES,
        "poll_seconds": 1,
        "preservation": {"r1_logs_and_result": "UNCHANGED", "existing_cargo_target": "RESUMED_IN_PLACE",
                         "fresh_cargo_target": False, "target_clean_or_deleted": False,
                         "active_default_target_touched": False, "aws_calls": 0,
                         "campaign_admission": False},
    }


def parse_passes(text: str) -> int | None:
    import re
    matches = re.findall(r"test result: ok\. (\d+) passed;", text)
    return int(matches[-1]) if matches else None


def execute(plan_value: dict[str, Any]) -> dict[str, Any]:
    require(plan_value.get("status") == "NATIVE_TEST_RESUME_PLAN_READY_NOT_EXECUTED", "PLAN_STATUS")
    require(plan_value.get("runner_sha256") == sha_file(Path(__file__)), "RESUME_RUNNER_CHANGED")
    current = plan()
    a, b = dict(current), dict(plan_value)
    a.pop("observed_free_bytes", None)
    b.pop("observed_free_bytes", None)
    require(a == b, "RESUME_PLAN_CHANGED_AFTER_PREFLIGHT")
    start_free = free_bytes()
    require(start_free >= MIN_FREE_BYTES, f"DISK_FLOOR_NOT_MET:{start_free}<{MIN_FREE_BYTES}")
    R2_DIR.mkdir(parents=False, exist_ok=False)
    native = load_native_module()
    _cargo, env, _tools = native.toolchain(DEFAULT_CANDIDATE)
    env["CARGO_TARGET_DIR"] = str(TARGET_DIR)
    command = plan_value["command"]
    stdout_path = R2_DIR / "test-1.stdout.log"
    stderr_path = R2_DIR / "test-1.stderr.log"
    started = time.time()
    stopped = interrupted = False
    monitor_error = None
    with stdout_path.open("xb") as stdout, stderr_path.open("xb") as stderr:
        proc = subprocess.Popen(command, cwd=DEFAULT_CANDIDATE, env=env, stdout=stdout,
                                stderr=stderr, start_new_session=True)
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
    stdout_text = stdout_path.read_text(errors="replace")
    stderr_text = stderr_path.read_text(errors="replace")
    passed = parse_passes(stdout_text + "\n" + stderr_text)
    # Revalidate frozen source, the reviewed base result, and this runner after
    # the child exits, before recording any terminal success or failure.
    native = load_native_module()
    final_manifest = native.validate_candidate(DEFAULT_CANDIDATE, EXPECTED_CANDIDATE_SHA)
    _prior_after, prior_after_sha = validate_prior_stop()
    require(len(final_manifest["files"]) == 24479, "CANDIDATE_FILE_COUNT_CHANGED_DURING_RESUME")
    require(prior_after_sha == plan_value["prior_r1_result_sha256"], "R1_RECEIPT_CHANGED_DURING_RESUME")
    require(sha_file(Path(__file__)) == plan_value["runner_sha256"], "RESUME_RUNNER_CHANGED_DURING_RUN")
    success = code == 0 and passed == 14 and not stopped and not interrupted and monitor_error is None
    result = {
        "status": "NATIVE_TESTS_PASSED" if success else "NATIVE_TESTS_INCOMPLETE_OR_FAILED",
        "runner_sha256": sha_file(Path(__file__)),
        "prior_r1_result_path": str(R1_RESULT),
        "prior_r1_result_sha256": plan_value["prior_r1_result_sha256"],
        "candidate_manifest_sha256": EXPECTED_CANDIDATE_SHA,
        "candidate_file_count": 24479,
        "filter": "auxiliary::tests", "expected_pass_count": 14, "observed_pass_count": passed,
        "command": command, "returncode": code,
        "started_unix_seconds": started, "ended_unix_seconds": time.time(),
        "free_bytes_start": start_free, "free_bytes_end": free_bytes(),
        "minimum_free_bytes": MIN_FREE_BYTES, "stopped_for_disk_floor": stopped,
        "interrupted": interrupted, "monitor_error_type": monitor_error,
        "stdout_path": str(stdout_path), "stderr_path": str(stderr_path),
        "existing_cargo_target_dir": str(TARGET_DIR), "fresh_target_created": False,
        "r1_evidence_modified": False, "campaign_admission": False, "aws_calls": 0,
    }
    result_path = R2_DIR / "result.json"
    with result_path.open("xb") as stream:
        stream.write(canonical(result))
    result["result_path"] = str(result_path)
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args(argv)
    value = plan()
    if args.execute:
        result = execute(value)
        print(json.dumps(result, sort_keys=True, indent=2))
        return 0 if result["status"] == "NATIVE_TESTS_PASSED" else 2
    print(json.dumps(value, sort_keys=True, indent=2))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Refusal as exc:
        print(json.dumps({"status": "REFUSED", "reason": str(exc), "aws_calls": 0,
                          "campaign_admission": False}, sort_keys=True), file=sys.stderr)
        raise SystemExit(2)
