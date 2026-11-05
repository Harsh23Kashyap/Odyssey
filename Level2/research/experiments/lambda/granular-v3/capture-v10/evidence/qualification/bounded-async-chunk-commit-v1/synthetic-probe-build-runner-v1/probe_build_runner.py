#!/usr/bin/env python3
"""Draft runner for a source-verified synthetic remote-trace probe build only."""
from __future__ import annotations
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path, PurePosixPath
import platform
import shutil
import stat
import sys
import time

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
BASE = ROOT / "evidence/qualification/bounded-async-chunk-commit-v1"
SOURCE_CANDIDATE = BASE / "hosted-native-build-v1/candidate-manifest.json"
SOURCE_CANDIDATE_SHA256 = "076218b532785bf4dcb033db095e51e384f7acade094dc39db5e774977f8a600"
SOURCE_REVIEW = BASE / "hosted-native-build-v1/root-build-source-input-review-v1.json"
SOURCE_REVIEW_SHA256 = "c9ec800afe872077bd586cebe35ef4bc7154e8e937cde339d9307b1ffb0677e4"
DRIVER_PATH = BASE / "hosted-native-build-v1/build_native_driver.py"
DRIVER_SHA256 = "41165c8f8ccea8bbd5255ee5fc04d166b65a1c8763e601bb4b6ab00707344c5f"
DRIVER_REVIEW = BASE / "hosted-native-build-v1/root-driver-source-review-v2.json"
DRIVER_REVIEW_SHA256 = "cc32d97ed75a3028a6acc1c4b1149321322c5985ec56bcfa077248ae19ac0358"
DERIVATION_REVIEW = BASE / "synthetic-probe-derivation-root-review-v1.json"
DERIVATION_REVIEW_SHA256 = "4a66538e2a840deecdb907010cfc265f42426a7ff1643a6155d54a0f68289635"
DERIVED_PROBE = BASE / "helper-qualification-v3-runner-v1/probe/src/bin/remote_trace_probe.rs"
DERIVED_PROBE_SHA256 = "fdf62ef60cad6203bd81afcd98337fe94e67653a8bdc71f782ca4e14cf35701a"
BASE_PROBE_SHA256 = "c218bc498bfcbca2a930d9a4cf197fb8520da886654ed7f0d3d3e3d5ba687e9f"
WORKER_DEP_SHA256 = "e44fda6d8e5a32191162378e4deba6146016daa3bb0827274459262f353b6ebf"
IPC_DEP_SHA256 = "41dd8d3d4f62228e342f9a6874d7d549a14b221e25fcc9fe0518bc7ca7af3697"
FREEZE_PATH = ROOT / "evidence/source/freeze.json"
FREEZE_SHA256 = "cf534fcb0c32da20b21dd7d5667628cf71af82464f3f8eb4a921e724b67b7a76"
BUILD_MANIFEST_PATH = ROOT / "evidence/build/manifest.json"
BUILD_MANIFEST_SHA256 = "612057fe9ae192393aedfefc603bc7581a864c8379c7c22f9b585e2c24dabc07"
TOOLCHAIN_MANIFEST = BASE / "hosted-native-build-v1/toolchain/root-reviewed-toolchain-manifest-v1.json"
TOOLCHAIN_MANIFEST_SHA256 = None
TOOLCHAIN_REVIEW = BASE / "hosted-native-build-v1/toolchain/root-toolchain-review-v1.json"
TOOLCHAIN_REVIEW_SHA256 = None
OUTPUT_REL = "evidence/qualification/bounded-async-chunk-commit-v1/synthetic-probe-build-runner-v1/runs"
CANDIDATE_PATH = HERE / "candidate-v4.json"
SOURCE_MANIFEST_PATH = HERE / "source-manifest-v4.json"
START_FREE = 10 * 1024**3
STOP_FREE = 2 * 1024**3
BUILD_TIMEOUT = 85 * 60
FINALIZATION_MARGIN = 20 * 60
MAX_TOTAL_SECONDS = 105 * 60
TARGET = "x86_64-unknown-linux-gnu"
CANDIDATE_REL = "evidence/qualification/bounded-async-chunk-commit-v1/synthetic-probe-build-runner-v1/candidate.json"

class Refusal(RuntimeError):
    pass

def sha_file(path: Path) -> tuple[str, int]:
    path = Path(path)
    before = path.lstat()
    if not stat.S_ISREG(before.st_mode) or stat.S_ISLNK(before.st_mode):
        raise Refusal("INPUT_NOT_REGULAR:" + str(path))
    h = hashlib.sha256()
    total = 0
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
            total += len(block)
    after = path.stat()
    if (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns) != (
            after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns):
        raise Refusal("INPUT_CHANGED_DURING_HASH:" + str(path))
    return h.hexdigest(), total

def read_json(path: Path, expected_sha: str, max_bytes: int = 1024 * 1024) -> dict:
    path = Path(path)
    before = path.lstat()
    if not stat.S_ISREG(before.st_mode) or stat.S_ISLNK(before.st_mode):
        raise Refusal("INPUT_NOT_REGULAR:" + path.name)
    if not 0 < before.st_size <= max_bytes:
        raise Refusal("INPUT_JSON_SIZE:" + path.name)
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
    try:
        opened = os.fstat(fd)
        identity = lambda st: (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns)
        if identity(before) != identity(opened):
            raise Refusal("INPUT_CHANGED_BEFORE_READ:" + path.name)
        parts, total = [], 0
        while True:
            block = os.read(fd, min(1024 * 1024, max_bytes - total + 1))
            if not block:
                break
            total += len(block)
            if total > max_bytes:
                raise Refusal("INPUT_JSON_SIZE:" + path.name)
            parts.append(block)
        after_fd = os.fstat(fd)
        after_path = path.lstat()
        if identity(opened) != identity(after_fd) or identity(opened) != identity(after_path) or total != opened.st_size:
            raise Refusal("INPUT_CHANGED_DURING_READ:" + path.name)
    finally:
        os.close(fd)
    raw = b"".join(parts)
    if hashlib.sha256(raw).hexdigest() != expected_sha:
        raise Refusal("PINNED_JSON_IDENTITY:" + path.name)
    try:
        value = json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise Refusal("INPUT_JSON_INVALID:" + path.name) from error
    if not isinstance(value, dict):
        raise Refusal("JSON_OBJECT_REQUIRED:" + path.name)
    return value

def validate_runner_candidate():
    candidate = json.loads(CANDIDATE_PATH.read_bytes())
    if candidate.get("schema") != "synthetic-probe-workspace-build-candidate-v1":
        raise Refusal("RUNNER_CANDIDATE_SCHEMA")
    if candidate.get("status") != "DRAFT_REQUIRES_ROOT_TOOLCHAIN_AND_EXECUTION_REVIEW":
        raise Refusal("RUNNER_CANDIDATE_STATUS")
    if candidate.get("execution_allowed") is not False:
        raise Refusal("RUNNER_CANDIDATE_EXECUTION_FLAG")
    manifest_path = SOURCE_MANIFEST_PATH
    manifest_ref = candidate.get("source_manifest")
    expected_manifest_rel = "evidence/qualification/bounded-async-chunk-commit-v1/synthetic-probe-build-runner-v1/source-manifest-v4.json"
    if not isinstance(manifest_ref, dict) or manifest_ref.get("path") != expected_manifest_rel:
        raise Refusal("RUNNER_SOURCE_MANIFEST_PATH")
    manifest_sha, _ = sha_file(manifest_path)
    if manifest_sha != manifest_ref.get("sha256"):
        raise Refusal("RUNNER_SOURCE_MANIFEST_PIN")
    manifest = json.loads(manifest_path.read_bytes())
    rows = manifest.get("files")
    expected_paths = {"README.md", "probe_build_runner.py", "test_probe_build_runner.py"}
    if not isinstance(rows, list) or {row.get("path") for row in rows if isinstance(row, dict)} != expected_paths:
        raise Refusal("RUNNER_SOURCE_MANIFEST_ROWS")
    seen = set()
    for row in rows:
        rel = row.get("path")
        if (not isinstance(rel, str) or rel in seen
                or "__pycache__" in Path(rel).parts or rel.endswith(".pyc")):
            raise Refusal("RUNNER_SOURCE_MANIFEST_ROW")
        seen.add(rel)
        path = HERE / rel
        digest, size = sha_file(path)
        if (digest, size) != (row.get("sha256"), row.get("bytes")):
            raise Refusal("RUNNER_SOURCE_ROW_MISMATCH:" + rel)
    own_sha, _ = sha_file(HERE / "probe_build_runner.py")
    if candidate.get("runner_sha256") != own_sha:
        raise Refusal("RUNNER_SOURCE_SHA")
    if candidate.get("build_command") != [
            "cargo", "build", "--offline", "--locked", "--target", TARGET,
            "--bin", "remote-trace-probe", "-j", "2"]:
        raise Refusal("RUNNER_BUILD_COMMAND_PIN")
    return candidate

def load_driver():
    digest, _ = sha_file(DRIVER_PATH)
    if digest != DRIVER_SHA256:
        raise Refusal("HOSTED_DRIVER_SHA_MISMATCH")
    review = read_json(DRIVER_REVIEW, DRIVER_REVIEW_SHA256)
    if (review.get("schema") != "hosted-native-build-driver-root-source-review-v2"
            or review.get("status") != "SOURCE_REVIEWED_NOT_EXECUTED_ON_LINUX"
            or review.get("files", {}).get("build_native_driver.py") != DRIVER_SHA256
            or review.get("linux_build_executed") is not False):
        raise Refusal("HOSTED_DRIVER_REVIEW_INVALID")
    spec = importlib.util.spec_from_file_location("reviewed_hosted_native_build_driver", DRIVER_PATH)
    if spec is None or spec.loader is None:
        raise Refusal("HOSTED_DRIVER_IMPORT_FAILED")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

def validate_fixed_inputs():
    if sha_file(FREEZE_PATH)[0] != FREEZE_SHA256:
        raise Refusal("SOURCE_FREEZE_CHANGED")
    build = json.loads(BUILD_MANIFEST_PATH.read_bytes())
    if sha_file(BUILD_MANIFEST_PATH)[0] != BUILD_MANIFEST_SHA256:
        raise Refusal("BUILD_MANIFEST_CHANGED")
    if build.get("source_freeze_sha256") != FREEZE_SHA256:
        raise Refusal("BUILD_SOURCE_FREEZE_BINDING")
    derivation = read_json(DERIVATION_REVIEW, DERIVATION_REVIEW_SHA256)
    if (derivation.get("schema") != "phase-b-synthetic-probe-derivation-root-review-v1"
            or derivation.get("status") != "EXACT_TWO_CHANGE_DERIVATION_AND_DEPENDENCY_BYTES_VERIFIED_NOT_BUILT"
            or derivation.get("base_probe_sha256") != BASE_PROBE_SHA256
            or derivation.get("synthetic_probe_sha256") != DERIVED_PROBE_SHA256
            or derivation.get("probe_built") is not False
            or derivation.get("production_tree_modified") is not False):
        raise Refusal("PROBE_DERIVATION_REVIEW_INVALID")
    changes = derivation.get("changes")
    if changes != ["healthy event count1000 to50000", "distinct synthetic qualification metadata label"]:
        raise Refusal("PROBE_DERIVATION_CHANGE_SET")
    deps = derivation.get("unchanged_production_dependencies")
    if deps != {"src/bin/worker_remote_trace.rs": WORKER_DEP_SHA256,
                "src/worker_chunk_ipc.rs": IPC_DEP_SHA256}:
        raise Refusal("PROBE_DEPENDENCY_REVIEW_INVALID")
    if sha_file(DERIVED_PROBE)[0] != DERIVED_PROBE_SHA256:
        raise Refusal("DERIVED_PROBE_SOURCE_CHANGED")
    return derivation

def validate_derived_probe(base_bytes: bytes, derived_bytes: bytes) -> bool:
    base = base_bytes.decode("utf-8")
    expected = base.replace("const EVENT_COUNT: u64 = 1_000;",
                            "const EVENT_COUNT: u64 = 50_000;")
    if expected == base:
        return False
    expected = expected.replace('fixture: "LOCAL_REMOTE_PROTOCOL_FIXTURE"',
                                'fixture: "PHASE_B_SYNTHETIC_MULTICHUNK_PROBE"')
    return expected != base and expected.encode("utf-8") == derived_bytes

def load_verified_inputs(source_root: Path, toolchain_manifest: Path,
                         toolchain_review: Path, toolchain_manifest_sha: str | None,
                         toolchain_review_sha: str | None):
    candidate = validate_runner_candidate()
    if (candidate.get("toolchain_manifest_sha256") is None
            or candidate.get("toolchain_review_sha256") is None
            or toolchain_manifest_sha is None or toolchain_review_sha is None):
        raise Refusal("ROOT_REVIEWED_LINUX_TOOLCHAIN_REQUIRED")
    if candidate.get("toolchain_manifest_sha256") != toolchain_manifest_sha:
        raise Refusal("TOOLCHAIN_MANIFEST_CANDIDATE_PIN")
    if candidate.get("toolchain_review_sha256") != toolchain_review_sha:
        raise Refusal("TOOLCHAIN_REVIEW_CANDIDATE_PIN")
    driver = load_driver()
    validate_fixed_inputs()
    source = driver.inspect_source(source_root, SOURCE_CANDIDATE, SOURCE_CANDIDATE_SHA256,
                                   SOURCE_REVIEW, SOURCE_REVIEW_SHA256)
    if source["path_count"] != 24404 or source["path_bytes"] != 438489819:
        raise Refusal("SOURCE_CLOSURE_SIZE_CHANGED")
    source["manifest_path"] = str(SOURCE_CANDIDATE.resolve())
    source["review_path"] = str(SOURCE_REVIEW.resolve())
    source["review_input_sha256"] = SOURCE_REVIEW_SHA256
    tool = driver.validate_toolchain(toolchain_manifest, toolchain_manifest_sha,
                                     toolchain_review, toolchain_review_sha)
    if tool["manifest"]["host_target"] != TARGET:
        raise Refusal("TOOLCHAIN_TARGET_MISMATCH")
    return driver, source, tool

def build_command(cargo: str, target_dir: Path) -> list[str]:
    return [cargo, "build", "--offline", "--locked", "--target", TARGET,
            "--bin", "remote-trace-probe", "-j", "2"]

def build_environment(driver, tools: dict, out: Path, base_env: dict) -> dict:
    env = driver.sanitized_build_env(base_env, tools, out)
    env["CARGO_PROFILE_DEV_DEBUG"] = "0"
    env["CARGO_INCREMENTAL"] = "0"
    env["CARGO_TARGET_DIR"] = str(out / "build-target")
    env["CARGO_NET_OFFLINE"] = "true"
    return env

def safe_dest(root: Path, rel: str) -> Path:
    q = PurePosixPath(rel)
    if q.is_absolute() or not q.parts or any(part in ("", ".", "..") for part in q.parts):
        raise Refusal("STAGE_PATH_UNSAFE")
    dest = Path(root)
    for part in q.parts:
        dest = dest / part
        if dest.exists() and dest.is_symlink():
            raise Refusal("STAGE_PATH_SYMLINK")
    try:
        dest.resolve(strict=False).relative_to(Path(root).resolve(strict=True))
    except ValueError as e:
        raise Refusal("STAGE_PATH_OUTSIDE_ROOT") from e
    return dest

def stage_source(driver, source_info: dict, destination: Path, free_bytes_fn, deadline: float | None = None):
    destination = Path(destination)
    if destination.exists() or destination.is_symlink():
        raise Refusal("STAGE_DESTINATION_EXISTS")
    destination.mkdir(mode=0o700, parents=True)
    copied = []
    total = 0
    for row in source_info["member_rows"]:
        if deadline is not None and time.monotonic() >= deadline:
            raise Refusal("BUILD_DEADLINE_DURING_SOURCE_STAGE")
        if free_bytes_fn() < STOP_FREE:
            raise Refusal("DISK_FREE_BELOW_STOP_DURING_SOURCE_STAGE")
        src = driver.safe_relative(source_info["root"], row["path"])
        dst = safe_dest(destination, row["path"])
        dst.parent.mkdir(parents=True, exist_ok=True)
        h = hashlib.sha256()
        n = 0
        with src.open("rb") as reader, dst.open("xb") as writer:
            while True:
                block = reader.read(1024 * 1024)
                if not block:
                    break
                if deadline is not None and time.monotonic() >= deadline:
                    raise Refusal("BUILD_DEADLINE_DURING_SOURCE_STAGE")
                writer.write(block)
                h.update(block)
                n += len(block)
            writer.flush()
            os.fsync(writer.fileno())
        os.chmod(dst, row["mode"])
        if (h.hexdigest(), n, stat.S_IMODE(dst.stat().st_mode)) != (
                row["sha256"], row["bytes"], row["mode"]):
            raise Refusal("STAGED_SOURCE_READBACK_MISMATCH:" + row["path"])
        copied.append(row["path"])
        total += n
    if total != source_info["path_bytes"] or len(copied) != source_info["path_count"]:
        raise Refusal("STAGED_SOURCE_TOTAL_MISMATCH")
    return {"file_count": len(copied), "source_bytes": total}

def overlay_probe(driver, source_info: dict, staged_root: Path, derived_probe: Path):
    rel = "src/bin/remote_trace_probe.rs"
    original = driver.safe_relative(staged_root, rel)
    digest, size, st = driver.hash_file(original, 2 * 1024 * 1024)
    if digest != BASE_PROBE_SHA256 or size != 7259:
        raise Refusal("STAGED_BASE_PROBE_MISMATCH")
    derived = Path(derived_probe).read_bytes()
    if hashlib.sha256(derived).hexdigest() != DERIVED_PROBE_SHA256:
        raise Refusal("DERIVED_PROBE_PIN_MISMATCH")
    if not validate_derived_probe(original.read_bytes(), derived):
        raise Refusal("PROBE_DERIVATION_NOT_EXACT")
    temp = original.with_name(".remote_trace_probe.rs.overlay-" + str(os.getpid()))
    try:
        with temp.open("xb") as f:
            f.write(derived)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(temp, stat.S_IMODE(st.st_mode))
        os.replace(temp, original)
        fd = os.open(original.parent, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    finally:
        temp.unlink(missing_ok=True)
    overlay_digest, overlay_size, _ = driver.hash_file(original, 2 * 1024 * 1024)
    if overlay_digest != DERIVED_PROBE_SHA256 or overlay_size != len(derived):
        raise Refusal("PROBE_OVERLAY_READBACK")
    return {"path": rel, "base_sha256": digest, "derived_sha256": overlay_digest,
            "bytes": overlay_size, "mode": stat.S_IMODE(st.st_mode),
            "only_overlay_path": True}

def verify_staged_source(driver, source_info: dict, staged_root: Path, *, probe_overlaid: bool = True):
    for row in source_info["member_rows"]:
        p = driver.safe_relative(staged_root, row["path"])
        digest, size, st = driver.hash_file(p, driver.MAX_SOURCE_BYTES)
        if probe_overlaid and row["path"] == "src/bin/remote_trace_probe.rs":
            expected, expected_size = DERIVED_PROBE_SHA256, 7265
        else:
            expected, expected_size = row["sha256"], row["bytes"]
        if (digest, size, stat.S_IMODE(st.st_mode)) != (expected, expected_size, row["mode"]):
            raise Refusal("STAGED_SOURCE_DRIFT:" + row["path"])
    return True

def classify_result(result: dict, driver) -> tuple[str, str | None]:
    if result.get("stop_reason"):
        return "SYNTHETIC_PROBE_BUILD_ABORTED_GUARD", str(result["stop_reason"])
    if not driver.command_logs_complete(result):
        return "SYNTHETIC_PROBE_BUILD_FAILED", "COMMAND_LOGS_INCOMPLETE"
    if result.get("exit_code") != 0:
        return "SYNTHETIC_PROBE_BUILD_FAILED", "COMMAND_EXIT_NONZERO"
    return "SYNTHETIC_PROBE_BUILD_COMMAND_SUCCEEDED", None

def atomic_json(driver, path: Path, value: dict):
    driver.atomic_json(path, value)

def run_build(args, *, platform_fn=lambda: (sys.platform, platform.machine()),
              disk_usage_fn=shutil.disk_usage, command_runner=None,
              source_validator=load_verified_inputs):
    plat, machine = platform_fn()
    if plat != "linux" or machine.lower() not in ("x86_64", "amd64"):
        raise Refusal("HOST_MUST_BE_LINUX_X86_64")
    driver, source, tool = source_validator(args.source_root, args.toolchain_manifest,
            args.toolchain_review, args.toolchain_manifest_sha256, args.toolchain_review_sha256)
    out = Path(args.output).absolute()
    if out.exists() or out.is_symlink():
        raise Refusal("OUTPUT_PATH_ALREADY_EXISTS")
    out_parent = out.parent.resolve(strict=True)
    if source["root"] == out_parent or source["root"] in out_parent.parents:
        raise Refusal("OUTPUT_MUST_BE_OUTSIDE_SOURCE")
    free_start = disk_usage_fn(out_parent).free
    if free_start < START_FREE:
        raise Refusal("DISK_START_FREE_BELOW_10_GIB")
    out.mkdir(mode=0o700)
    (out / "logs").mkdir(mode=0o700)
    source_info = source
    source_root = out / "workspace"
    started_at = time.monotonic()
    build_deadline = started_at + BUILD_TIMEOUT
    started = {"schema": "synthetic-probe-build-start-v1",
        "status": "STARTED_NOT_PRODUCTION_BUILD_ADMISSION",
        "source_candidate_sha256": SOURCE_CANDIDATE_SHA256,
        "source_review_sha256": SOURCE_REVIEW_SHA256,
        "source_freeze_sha256": FREEZE_SHA256,
        "build_manifest_sha256": BUILD_MANIFEST_SHA256,
        "probe_derivation_review_sha256": DERIVATION_REVIEW_SHA256,
        "probe_source_sha256": DERIVED_PROBE_SHA256,
        "toolchain_manifest_sha256": tool["manifest_sha256"],
        "toolchain_review_sha256": tool["review_sha256"],
        "disk_free_start_bytes": free_start, "minimum_start_free_bytes": START_FREE,
        "stop_free_bytes": STOP_FREE, "build_timeout_seconds": BUILD_TIMEOUT,
        "finalization_margin_seconds": FINALIZATION_MARGIN,
        "total_budget_seconds": MAX_TOTAL_SECONDS,
        "aws_called": False, "lambda_invoked": False, "deployed": False}
    atomic_json(driver, out / "started.json", started)
    progress = {"schema": "synthetic-probe-build-progress-v1", "status": "STAGING_SOURCE",
                "commands": [], "staged": None}
    atomic_json(driver, out / "progress.json", progress)
    terminal = {"schema": "synthetic-probe-build-terminal-v1",
                "status": "SYNTHETIC_PROBE_BUILD_FAILED", "commands": [],
                "artifacts": [], "aws_called": False, "lambda_invoked": False,
                "deployed": False, "partial_outputs_retained": True}
    result = None
    try:
        staged = stage_source(driver, source_info, source_root,
                              lambda: disk_usage_fn(out_parent).free, build_deadline)
        progress["staged"] = staged
        verify_staged_source(driver, source_info, source_root, probe_overlaid=False)
        overlay = overlay_probe(driver, source_info, source_root, DERIVED_PROBE)
        progress["overlay"] = overlay
        atomic_json(driver, out / "progress.json", progress)
        verify_staged_source(driver, source_info, source_root, probe_overlaid=True)
        if not driver.source_unchanged(source_info):
            raise Refusal("ORIGINAL_SOURCE_CHANGED_AFTER_STAGE")
        if time.monotonic() >= build_deadline:
            raise Refusal("BUILD_DEADLINE_BEFORE_CARGO")
        env = build_environment(driver, tool["tools"], out, os.environ)
        command = build_command(tool["tools"]["cargo"]["path"], out / "build-target")
        free_fn = lambda: disk_usage_fn(out_parent).free
        result = (command_runner or driver.execute_command)(
            command, source_root, env, out / "logs", "synthetic-probe-build",
            build_deadline - time.monotonic(), free_fn)
        progress["commands"].append(result)
        atomic_json(driver, out / "progress.json", progress)
        status, failure = classify_result(result, driver)
        terminal["status"] = status
        terminal["failure"] = failure
        terminal["commands"] = progress["commands"]
        terminal["source_unchanged_after_build"] = driver.source_unchanged(source_info)
        terminal["staged_source_unchanged_after_build"] = verify_staged_source(
            driver, source_info, source_root)
        if status == "SYNTHETIC_PROBE_BUILD_COMMAND_SUCCEEDED":
            binary = out / "build-target" / TARGET / "debug" / "remote-trace-probe"
            terminal["artifacts"].append(driver.elf_identity(binary))
            terminal["status"] = "SYNTHETIC_PROBE_BUILD_SUCCEEDED_NOT_HELPER_QUALIFIED"
        if terminal["source_unchanged_after_build"] is not True:
            raise Refusal("ORIGINAL_SOURCE_CHANGED_DURING_BUILD")
    except Exception as error:
        terminal["status"] = "SYNTHETIC_PROBE_BUILD_FAILED"
        terminal["failure"] = {"type": type(error).__name__, "message": str(error)[:800]}
        try:
            terminal["source_unchanged_after_build"] = driver.source_unchanged(source_info)
        except Exception:
            terminal["source_unchanged_after_build"] = False
    finally:
        tools_ok, tools_rows = driver.revalidate_tool_files(tool["tools"])
        terminal["toolchain_unchanged_after_build"] = tools_ok
        terminal["tool_executable_rechecks"] = tools_rows
        if terminal.get("status") == "SYNTHETIC_PROBE_BUILD_SUCCEEDED_NOT_HELPER_QUALIFIED" and not tools_ok:
            terminal["status"] = "SYNTHETIC_PROBE_BUILD_FAILED_TOOLCHAIN_CHANGED"
        if time.monotonic() - started_at > MAX_TOTAL_SECONDS:
            terminal["status"] = "SYNTHETIC_PROBE_BUILD_FAILED_FINALIZATION_BUDGET"
            terminal["failure"] = "TOTAL_105_MINUTE_BUDGET_EXCEEDED"
        terminal["disk_free_end_bytes"] = disk_usage_fn(out_parent).free
        terminal["duration_seconds"] = round(time.monotonic() - started_at, 3)
        terminal["output_directory"] = str(out)
        atomic_json(driver, out / "terminal.json", terminal)
    return terminal

def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-root", type=Path, required=True)
    parser.add_argument("--toolchain-manifest", type=Path, default=TOOLCHAIN_MANIFEST)
    parser.add_argument("--toolchain-review", type=Path, default=TOOLCHAIN_REVIEW)
    parser.add_argument("--toolchain-manifest-sha256", default=TOOLCHAIN_MANIFEST_SHA256)
    parser.add_argument("--toolchain-review-sha256", default=TOOLCHAIN_REVIEW_SHA256)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--preflight-only", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.preflight_only:
            driver, source, tool = load_verified_inputs(args.source_root,
                args.toolchain_manifest, args.toolchain_review,
                args.toolchain_manifest_sha256, args.toolchain_review_sha256)
            print(json.dumps({"status": "SYNTHETIC_PROBE_BUILD_INPUTS_VALIDATED_NOT_BUILT",
                "source_files": source["path_count"], "source_bytes": source["path_bytes"],
                "toolchain_manifest_sha256": tool["manifest_sha256"],
                "execution_performed": False}, sort_keys=True))
            return 0
        result = run_build(args)
    except Exception as error:
        print(json.dumps({"status": "REFUSED", "reason": f"{type(error).__name__}:{str(error)[:500]}",
                          "build_performed": False, "aws_called": False,
                          "lambda_invoked": False}, sort_keys=True))
        return 2
    print(json.dumps(result, sort_keys=True))
    return 0 if result.get("status") == "SYNTHETIC_PROBE_BUILD_SUCCEEDED_NOT_HELPER_QUALIFIED" else 1

if __name__ == "__main__":
    raise SystemExit(main())
