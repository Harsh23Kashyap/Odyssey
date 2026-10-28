#!/usr/bin/env python3
"""Pinned, disk-guarded native tests for one prepared digest-window candidate.

Default mode is read-only and writes a plan to stdout. --execute is intended
for root-controlled use after reviewing that plan. All cargo artifacts and
logs go to a new external directory keyed by the exact candidate manifest SHA.
"""
from __future__ import annotations

import argparse
import hashlib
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
MIN_FREE_BYTES = 48 * 1024**3
OUTPUT_ROOT = CAPTURE / "evidence/build/output-role-candidate"
TESTS = (
    ("auxiliary::tests", 14),
)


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


def require(value: bool, message: str) -> None:
    if not value:
        raise Refusal(message)


def safe_regular(root: Path, relative: str) -> Path:
    rel = PurePosixPath(relative)
    require(bool(rel.parts) and not rel.is_absolute() and ".." not in rel.parts,
            "UNSAFE_CANDIDATE_PATH:" + relative)
    path = root.joinpath(*rel.parts)
    cursor = root
    require(not cursor.is_symlink(), "CANDIDATE_ROOT_SYMLINK")
    for part in rel.parts:
        cursor = cursor / part
        require(not cursor.is_symlink(), "CANDIDATE_SYMLINK:" + relative)
    require(path.is_file(), "CANDIDATE_FILE_MISSING:" + relative)
    return path


def validate_candidate(root: Path, expected_sha256: str) -> dict[str, Any]:
    root = root.absolute()
    require(root == DEFAULT_CANDIDATE.absolute(), "UNAPPROVED_CANDIDATE_PATH")
    manifest_path = safe_regular(root, "SOURCE-CANDIDATE-MANIFEST.json")
    raw = manifest_path.read_bytes()
    require(sha_bytes(raw) == expected_sha256, "CANDIDATE_MANIFEST_SHA_MISMATCH")
    manifest = json.loads(raw)
    require(manifest.get("status") == "OUTPUT_ROLE_SOURCE_CANDIDATE_ONLY_NOT_BUILD_OR_ADMISSION"
            and manifest.get("campaign_admission") is False
            and manifest.get("build_status") == "NOT_BUILT"
            and manifest.get("linux_qualification_status") == "NOT_QUALIFIED"
            and manifest.get("deployment_status") == "NOT_DEPLOYED",
            "CANDIDATE_STATUS_NOT_PENDING")
    rows = manifest.get("files")
    require(isinstance(rows, list) and rows, "CANDIDATE_FILE_ROWS_MISSING")
    names = [row.get("path") for row in rows]
    require(all(isinstance(name, str) for name in names)
            and names == sorted(names) and len(names) == len(set(names)),
            "CANDIDATE_ROWS_NOT_SORTED_OR_DUPLICATED")
    require(sha_bytes(canonical(rows)) == manifest.get("files_manifest_sha256"),
            "CANDIDATE_ROWS_DIGEST_MISMATCH")
    actual: set[str] = set()
    for path in root.rglob("*"):
        require(not path.is_symlink(), "CANDIDATE_TREE_SYMLINK:" + str(path.relative_to(root)))
        if path.is_file() and path.relative_to(root).as_posix() != "SOURCE-CANDIDATE-MANIFEST.json":
            actual.add(path.relative_to(root).as_posix())
    require(actual == set(names), "CANDIDATE_FILESET_MISMATCH")
    for row in rows:
        path = safe_regular(root, row["path"])
        require(path.stat().st_size == row.get("bytes") and sha_file(path) == row.get("sha256"),
                "CANDIDATE_FILE_IDENTITY_MISMATCH:" + row["path"])
    runtime_sha = manifest.get("runtime_source_identities_sha256")
    require(isinstance(runtime_sha, str), "RUNTIME_IDENTITIES_PIN_MISSING")
    runtime_path = safe_regular(root, "provenance/source/runtime-candidate-identities.json")
    require(sha_file(runtime_path) == runtime_sha, "RUNTIME_IDENTITIES_PIN_MISMATCH")
    runtime = json.loads(runtime_path.read_bytes())
    require(runtime.get("status") == "CANDIDATE_SOURCE_IDENTITY_ONLY_NOT_EXECUTION_PROOF"
            and runtime.get("native_test_status") == "NOT_RUN_FOR_THIS_CANDIDATE_REVISION",
            "RUNTIME_IDENTITY_STATUS_MISMATCH")
    aux_row = next((row for row in runtime.get("source_files", [])
                    if row.get("path") == "src/auxiliary.rs"), None)
    aux_manifest_row = next((row for row in rows if row.get("path") == "src/auxiliary.rs"), None)
    require(aux_row is not None and aux_manifest_row is not None
            and aux_row.get("candidate_sha256") == aux_manifest_row.get("sha256")
            and aux_row.get("candidate_bytes") == aux_manifest_row.get("bytes"),
            "RUNTIME_IDENTITY_AUXILIARY_BINDING_MISMATCH")
    return manifest


def toolchain(root: Path) -> tuple[str, dict[str, str], dict[str, Any]]:
    config_path = safe_regular(root, "config/build-toolchain.json")
    config = json.loads(config_path.read_bytes())
    require(config.get("status") == "PINNED_LOCAL_BUILD_TOOLCHAIN", "TOOLCHAIN_STATUS")
    cargo = shutil.which("cargo")
    rustc = shutil.which("rustc")
    zig = CAPTURE / "tools/zig/0.14.1/ziglang/zig"
    require(cargo and rustc, "CARGO_OR_RUSTC_MISSING")
    zig_row = config["tools"]["zig_executable"]
    require(zig.is_file() and os.access(zig, os.X_OK)
            and zig.stat().st_size == zig_row["bytes"] and sha_file(zig) == zig_row["sha256"],
            "PINNED_ZIG_MISMATCH")
    env = os.environ.copy()
    clear = ("CARGO_PROFILE_", "CARGO_TARGET_", "CARGO_BUILD_", "CC_", "AR_")
    for key in list(env):
        if key.startswith(clear) or key in {
            "RUSTFLAGS", "CARGO_ENCODED_RUSTFLAGS", "CARGO", "RUSTC", "RUSTC_WRAPPER",
            "RUSTC_WORKSPACE_WRAPPER", "RUSTUP_TOOLCHAIN", "RUSTC_BOOTSTRAP", "CC", "AR",
            "CFLAGS", "CXXFLAGS", "LDFLAGS", "CARGO_INCREMENTAL",
        }:
            env.pop(key, None)
    env["PATH"] = f"{zig.parent}{os.pathsep}{Path(cargo).parent}{os.pathsep}{env.get('PATH', '')}"
    env["CARGO_NET_OFFLINE"] = "true"
    env["CARGO_PROFILE_DEV_DEBUG"] = "0"
    env["CARGO_PROFILE_TEST_DEBUG"] = "0"
    env["CARGO_INCREMENTAL"] = "0"
    cargo_version = subprocess.run([cargo, "--version"], cwd=root, env=env, check=True,
                                   capture_output=True, text=True).stdout.strip()
    rustc_version = subprocess.run([rustc, "--version"], cwd=root, env=env, check=True,
                                   capture_output=True, text=True).stdout.strip()
    require(cargo_version == config["cargo_version"], "CARGO_VERSION_MISMATCH")
    require(rustc_version == config["rustc_version"], "RUSTC_VERSION_MISMATCH")
    resolved = {"cargo": str(Path(cargo).resolve()), "rustc": str(Path(rustc).resolve()),
                "zig": str(zig), "cargo_version": cargo_version, "rustc_version": rustc_version,
                "zig_sha256": zig_row["sha256"], "build_toolchain_config_sha256": sha_file(config_path)}
    return cargo, env, resolved


def output_paths(candidate_sha: str) -> tuple[Path, Path, Path, Path]:
    attempt = OUTPUT_ROOT / candidate_sha / "attempt-1"
    run_root = attempt / "native-tests-r1"
    target = attempt / "cargo-target"
    lambda_dir = attempt / "lambda"
    return attempt, run_root, target, lambda_dir


def plan(root: Path, candidate_sha: str) -> dict[str, Any]:
    manifest = validate_candidate(root, candidate_sha)
    cargo, env, tool = toolchain(root)
    attempt, run_root, target, lambda_dir = output_paths(candidate_sha)
    require(not attempt.exists(), "CANDIDATE_BUILD_ATTEMPT_ALREADY_EXISTS")
    free = shutil.disk_usage(CAPTURE).free
    require(free >= MIN_FREE_BYTES, f"DISK_FLOOR_NOT_MET:{free}<{MIN_FREE_BYTES}")
    commands = [[cargo, "test", "--offline", "--locked", "--features", "lambda", "--lib", "-j", "4",
                 filter_name, "--", "--test-threads=1"] for filter_name, _ in TESTS]
    return {
        "status": "NATIVE_TEST_PLAN_READY_NOT_EXECUTED",
        "candidate_root": str(root.absolute()),
        "candidate_manifest_sha256": candidate_sha,
        "candidate_file_count": len(manifest["files"]),
        "runner_sha256": sha_file(Path(__file__)),
        "toolchain": tool,
        "commands": commands,
        "expected_pass_counts": {name: count for name, count in TESTS},
        "working_directory": str(root.absolute()),
        "attempt_root": str(attempt),
        "test_output_dir": str(run_root),
        "cargo_target_dir": str(target),
        "release_build_lambda_dir": str(lambda_dir),
        "test_profile_environment": {"CARGO_PROFILE_DEV_DEBUG": "0",
                                      "CARGO_PROFILE_TEST_DEBUG": "0",
                                      "CARGO_INCREMENTAL": "0"},
        "target_directory_shared_with_release_build": True,
        "cross_architecture_fingerprint_reuse": "POSSIBLE_NOT_GUARANTEED",
        "observed_free_bytes": free,
        "minimum_free_bytes": MIN_FREE_BYTES,
        "monitor_poll_seconds": 1,
        "preservation": {"active_default_target_touched": False, "aws_calls": 0,
                         "campaign_admission": False, "build_status": "NOT_BUILT"},
    }


def parse_passes(text: str) -> int | None:
    import re
    matches = re.findall(r"test result: ok\. (\d+) passed;", text)
    return int(matches[-1]) if matches else None


def execute(plan_value: dict[str, Any]) -> dict[str, Any]:
    candidate = Path(plan_value["candidate_root"])
    candidate_sha = plan_value["candidate_manifest_sha256"]
    require(plan_value.get("status") == "NATIVE_TEST_PLAN_READY_NOT_EXECUTED", "PLAN_STATUS")
    require(plan_value.get("runner_sha256") == sha_file(Path(__file__)), "RUNNER_CHANGED_AFTER_PLAN")
    current = plan(candidate, candidate_sha)
    current_without_free = dict(current)
    supplied_without_free = dict(plan_value)
    current_without_free.pop("observed_free_bytes", None)
    supplied_without_free.pop("observed_free_bytes", None)
    require(current_without_free == supplied_without_free, "PLAN_CHANGED_AFTER_PREFLIGHT")
    attempt, run_root, target, _lambda_dir = output_paths(candidate_sha)
    require(not attempt.exists(), "CANDIDATE_BUILD_ATTEMPT_ALREADY_EXISTS")
    free_start = shutil.disk_usage(CAPTURE).free
    require(free_start >= MIN_FREE_BYTES, f"DISK_FLOOR_NOT_MET:{free_start}<{MIN_FREE_BYTES}")
    run_root.mkdir(parents=True, exist_ok=False)
    target.mkdir()
    env = toolchain(candidate)[1]
    env["CARGO_TARGET_DIR"] = str(target)
    records = []
    stopped = False
    interrupted = False
    monitor_error = None
    for index, (command, (filter_name, expected_count)) in enumerate(zip(plan_value["commands"], TESTS), 1):
        if stopped or interrupted or monitor_error:
            break
        out_path = run_root / f"test-{index}.stdout.log"
        err_path = run_root / f"test-{index}.stderr.log"
        started = time.time()
        return_code = None
        with out_path.open("xb") as stdout, err_path.open("xb") as stderr:
            proc = subprocess.Popen(command, cwd=candidate, env=env, stdout=stdout,
                                    stderr=stderr, start_new_session=True)
            try:
                while proc.poll() is None:
                    if shutil.disk_usage(CAPTURE).free < MIN_FREE_BYTES:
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
            return_code = proc.wait()
        stdout_text = out_path.read_text(errors="replace")
        stderr_text = err_path.read_text(errors="replace")
        passed = parse_passes(stdout_text + "\n" + stderr_text)
        records.append({"filter": filter_name, "command": command, "expected_pass_count": expected_count,
                        "observed_pass_count": passed, "returncode": return_code,
                        "started_unix_seconds": started, "ended_unix_seconds": time.time(),
                        "stdout_path": str(out_path), "stderr_path": str(err_path),
                        "passed": return_code == 0 and passed == expected_count})
        if return_code != 0 or passed != expected_count:
            break
    final_candidate = validate_candidate(candidate, candidate_sha)
    success = (len(records) == len(TESTS) and all(row["passed"] for row in records)
               and not stopped and not interrupted and monitor_error is None)
    result = {
        "status": "NATIVE_TESTS_PASSED" if success else "NATIVE_TESTS_INCOMPLETE_OR_FAILED",
        "candidate_manifest_sha256": candidate_sha,
        "candidate_file_count": len(final_candidate["files"]),
        "runner_sha256": sha_file(Path(__file__)),
        "toolchain": plan_value["toolchain"],
        "test_profile_environment": plan_value["test_profile_environment"],
        "tests": records,
        "stopped_for_disk_floor": stopped,
        "interrupted": interrupted,
        "monitor_error_type": monitor_error,
        "free_bytes_start": free_start,
        "free_bytes_end": shutil.disk_usage(CAPTURE).free,
        "minimum_free_bytes": MIN_FREE_BYTES,
        "cargo_target_dir": str(target),
        "qualification_status": "NATIVE_TESTS_ONLY_NOT_LINUX_QUALIFICATION",
        "campaign_admission": False,
        "aws_calls": 0,
    }
    result_path = run_root / "result.json"
    with result_path.open("xb") as stream:
        stream.write(canonical(result))
    result["result_path"] = str(result_path)
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate", type=Path, default=DEFAULT_CANDIDATE)
    parser.add_argument("--candidate-manifest-sha256", required=True)
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args(argv)
    plan_value = plan(args.candidate, args.candidate_manifest_sha256)
    if args.execute:
        result = execute(plan_value)
        print(json.dumps(result, sort_keys=True, indent=2))
        return 0 if result["status"] == "NATIVE_TESTS_PASSED" else 2
    print(json.dumps(plan_value, sort_keys=True, indent=2))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Refusal as exc:
        print(json.dumps({"status": "REFUSED", "reason": str(exc), "aws_calls": 0,
                          "campaign_admission": False}, sort_keys=True), file=sys.stderr)
        raise SystemExit(2)
