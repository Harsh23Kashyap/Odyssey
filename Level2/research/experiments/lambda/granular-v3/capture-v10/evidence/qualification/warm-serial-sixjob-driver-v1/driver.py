"""Fail-closed serial driver for the six remaining AL2023 diagnostic jobs.

This file does not change qualification code or promote results to admission. Real
execution requires a separate root-reviewed approval file and --execute-reviewed.
"""
from __future__ import annotations

import argparse
import fcntl
from contextlib import contextmanager
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
import uuid

ROOT = Path(__file__).resolve().parents[3]
HERE = Path(__file__).resolve().parent
WARM = ROOT / "evidence/qualification/repaired-instrument-warm-protocol-v2"
TEMPLATE_ROOT = WARM / "remaining-scenario-templates-v1"
BUNDLE = WARM / "input-bundle-actual-v7"
PRESERVE = ROOT / "evidence/qualification/warm-output-preservation-template-v1"
ASSESSOR = WARM / "source/assess_warm_run.py"
PARENT = ROOT / "evidence/qualification/memory-probe/full-system-x86-v1/run-003/offline-run.qcow2"
IMAGE_ROOT = ROOT / "evidence/qualification/platform-group-allocation-v1/al2023-analysis/preflight-run009-work/input-images"
IMAGE_TAR = IMAGE_ROOT / "provided-al2023-linux-amd64-v1.tar"
OVERLAY = ROOT / "evidence/qualification/platform-group-allocation-v1/al2023-analysis/images/python312-overlay-run001"
FLOOR_BYTES = 51539607552
PREFLIGHT_EXTRA_BYTES = 3 * 1024**3
START_HEADROOM_BYTES = 1024**3
STOP_HEADROOM_BYTES = 512 * 1024**2
POLL_MS = 100
VM_GUARD_SECONDS = 1800
JOBS = (
    "on-fresh1", "on-fresh2", "off-fresh1", "off-fresh2",
    "failure-trace_cap", "failure-collector_sink_failure",
)
LOCAL_CAPTURE_STEPS = ("preflight", "prepare", "verify_prepared", "launch",
                        "verify_terminal", "assess", "postflight")
ARCHIVE_STEPS = (
    "preflight", "prepare", "verify_prepared", "launch", "verify_terminal",
    "assess", "prepare_archive_inventory", "write_source_review", "archive",
    "verify_archive", "write_reclaim_review", "reclaim", "verify_reclaim",
    "postflight",
)
BODY_SCOPE = "{scenario}/capture/uploaded-objects/*.body"
COPY_SCOPE = "uploaded-bodies-and-verified-copies"
APPROVAL_STATUS = "ROOT_APPROVED_SERIAL_SIX_JOB_DIAGNOSTIC_RUN"
PLAN_SCHEMA = "warm-serial-sixjob-local-capture-plan-v2"
EXECUTION_MODE = "local-capture-only"
MAX_JSON_BYTES = 32 * 1024 * 1024


class DriverError(RuntimeError):
    pass


def need(ok: bool, code: str) -> None:
    if not ok:
        raise DriverError(code)


def scenario_contract(scenario: str) -> dict:
    need(scenario in JOBS, "UNKNOWN_SCENARIO:" + scenario)
    fault_case = (scenario.removeprefix("failure-") if scenario.startswith("failure-") else None)
    return {"expected_rounds": 1, "trace_mode": "off" if scenario.startswith("off-") else "on",
            "fresh_process": not scenario.startswith("failure-"), "fault_case": fault_case}


def verify_terminal_receipts(copy: dict, guest: dict, guest_code: int, container_code: int) -> None:
    need(copy.get("results_copy_status") == "COPIED" and copy.get("copy_exit_code") == 0
         and copy.get("guest_exit_code") == guest_code
         and copy.get("container_exit_code") == container_code,
         "OUTPUT_COPY_EXIT_CODE_MISMATCH")
    need(guest.get("status") == "GUEST_RUN_SUCCEEDED"
         and guest.get("guest_exit_code") == guest_code == 0
         and guest.get("container_exit_code") == container_code == 0
         and guest.get("main_admission") is False,
         "GUEST_TERMINAL_EXIT_CODE_MISMATCH")


def verify_guard_receipts(storage: dict, host: dict) -> None:
    need(storage.get("status") == "PROCESS_EXITED" and storage.get("process_exit_code") == 0
         and storage.get("floor_bytes") == FLOOR_BYTES
         and storage.get("start_headroom_bytes") == START_HEADROOM_BYTES
         and storage.get("stop_headroom_bytes") == STOP_HEADROOM_BYTES
         and storage.get("poll_ms") == POLL_MS and storage.get("storage_cancelled") is False,
         "STORAGE_GUARD_TERMINAL_OR_POLICY")
    need(host.get("status") == "PROCESS_EXITED" and host.get("process_exit_code") == 0
         and host.get("process_reaped") is True and host.get("max_seconds") == VM_GUARD_SECONDS,
         "VM_GUARD_TERMINAL_OR_POLICY")


def sha_file(path: Path) -> str:
    path = Path(path)
    st = path.lstat()
    need(not path.is_symlink() and path.is_file(), "PIN_PATH_NOT_REGULAR:" + str(path))
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def read_json(path: Path, cap: int = MAX_JSON_BYTES) -> dict:
    path = Path(path)
    st = path.lstat()
    need(not path.is_symlink() and path.is_file() and 0 < st.st_size <= cap,
         "JSON_UNSAFE_OR_SIZE:" + str(path))
    raw = path.read_bytes()
    need(len(raw) == st.st_size, "JSON_CHANGED_WHILE_READ:" + str(path))
    try:
        value = json.loads(raw)
    except Exception as error:
        raise DriverError("JSON_INVALID:" + str(path)) from error
    need(isinstance(value, dict), "JSON_ROOT_NOT_OBJECT:" + str(path))
    return value


def durable_json(path: Path, value: dict) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    raw = (json.dumps(value, indent=2, sort_keys=True) + "\n").encode()
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        view = memoryview(raw)
        while view:
            count = os.write(fd, view)
            if count <= 0:
                raise OSError("DURABLE_JSON_NO_PROGRESS")
            view = view[count:]
        os.fsync(fd)
    finally:
        os.close(fd)
    dfd = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(dfd)
    finally:
        os.close(dfd)


def append_event(path: Path, value: dict) -> None:
    raw = (json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n").encode()
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    try:
        view = memoryview(raw)
        while view:
            count = os.write(fd, view)
            if count <= 0:
                raise OSError("JOURNAL_NO_PROGRESS")
            view = view[count:]
        os.fsync(fd)
    finally:
        os.close(fd)
    dfd = os.open(Path(path).parent, os.O_RDONLY)
    try:
        os.fsync(dfd)
    finally:
        os.close(dfd)


def _source_recipe_jobs(review: dict) -> dict[str, dict]:
    rows = review.get("recipes")
    need(review.get("schema") == "remaining-vm-recipes-run001-review-v1"
         and review.get("status") == "SOURCE_ONLY_RECIPES_PREPARED_NOT_EXECUTED"
         and review.get("no_vm_files_created") is True and isinstance(rows, list),
         "SOURCE_RECIPE_REVIEW_INVALID")
    result = {row.get("scenario"): row for row in rows if isinstance(row, dict)}
    need(tuple(result) == JOBS or set(result) == set(JOBS), "SOURCE_RECIPE_JOB_SET")
    return result


def make_source_plan(root: Path = ROOT) -> dict:
    """Build a source-only hash manifest; never prepares or launches a VM."""
    root = Path(root).resolve(strict=True)
    batch_path = root / "evidence/qualification/repaired-instrument-warm-protocol-v2/remaining-vm-recipes-run001-review.json"
    template_manifest_path = root / "evidence/qualification/repaired-instrument-warm-protocol-v2/remaining-scenario-templates-v1/scenario-template-manifest.json"
    bundle_manifest_path = root / "evidence/qualification/repaired-instrument-warm-protocol-v2/input-bundle-actual-v7/input-manifest.json"
    build_manifest_path = root / "evidence/build/manifest.json"
    batch = read_json(batch_path)
    template_manifest = read_json(template_manifest_path)
    bundle_manifest = read_json(bundle_manifest_path)
    build = read_json(build_manifest_path)
    recipe_rows = _source_recipe_jobs(batch)
    scenario_map = template_manifest.get("scenarios")
    need(isinstance(scenario_map, dict) and set(JOBS).issubset(scenario_map), "TEMPLATE_SCENARIO_SET")
    need(sha_file(batch_path) == "fa22178accff0a13a79c255200803b6208df994f38e6c590923b8d765c4fd9fd",
         "RECIPE_REVIEW_HASH")
    need(sha_file(template_manifest_path) == "2f311490d868af8489b910919a43e93b75a3dfcbbc06a25ae0468675b0f2db71",
         "TEMPLATE_MANIFEST_HASH")
    need(sha_file(bundle_manifest_path) == "12d6c206f1206f8b7399ce7d4672373724e65013b3570acba6f6c79a43eae11d",
         "V7_BUNDLE_MANIFEST_HASH")
    need(sha_file(build_manifest_path) == "0e6407e2ea1166faad0e02eae50fda4177fc3460cc875f6a9ec7d57e12c01715",
         "PRODUCTION_BUILD_MANIFEST_HASH")
    need(batch.get("shared_bundle_manifest_sha256") == sha_file(bundle_manifest_path),
         "BATCH_BUNDLE_BINDING")
    need(bundle_manifest.get("status") == "INPUT_BUNDLE_STAGED_NOT_RUN"
         and bundle_manifest.get("source_freeze_sha256") == build.get("source_freeze_sha256")
         and bundle_manifest.get("build_manifest_sha256") == sha_file(build_manifest_path),
         "CURRENT_BUNDLE_BUILD_BINDING")
    need(build.get("source_freeze_sha256") == "0f600b9cf95860030e78cbe7e6185b48375ae82c8960982322393a0e19f6c039"
         and build.get("reuse_identical_worker_requested") is False,
         "PRODUCTION_BUILD_IDENTITY")
    need(bundle_manifest.get("helper_sha256") == build.get("extension_sha256")
         and bundle_manifest.get("launcher_sha256") == build.get("launcher_sha256")
         and bundle_manifest.get("probe_sha256") == "b9646288e8b0bea83623212a7df670e9a0506327952a90ce7cc740b059820f01",
         "V7_PRODUCTION_BINARY_BINDING")

    jobs = []
    for scenario in JOBS:
        row = recipe_rows[scenario]
        need(row.get("ast_parse") == "OK" and row.get("work_output_created") is False,
             "SOURCE_RECIPE_NOT_STATIC:" + scenario)
        recipe = root / row["recipe"]
        need(sha_file(recipe) == row["sha256"], "RECIPE_SHA:" + scenario)
        template_dir = TEMPLATE_ROOT / scenario
        scenario_template = scenario_map[scenario]
        file_hashes = scenario_template.get("all_file_sha256")
        need(isinstance(file_hashes, dict) and file_hashes, "TEMPLATE_FILES_MISSING:" + scenario)
        actual = {}
        for path in template_dir.rglob("*"):
            if path.is_symlink():
                raise DriverError("TEMPLATE_SYMLINK:" + str(path))
            if path.is_file():
                actual[path.relative_to(template_dir).as_posix()] = sha_file(path)
        need(actual == file_hashes, "TEMPLATE_TREE_SHA:" + scenario)
        host_plan = read_json(template_dir / "host-launch-plan.json")
        need(host_plan.get("scenario_id") == scenario and host_plan.get("scenario_jobs") == [scenario]
             and host_plan.get("network") == "none"
             and host_plan.get("outer_guard_floor_bytes") == FLOOR_BYTES
             and host_plan.get("disk_preflight_floor_plus_bytes") == PREFLIGHT_EXTRA_BYTES
             and host_plan.get("outer_guard_start_headroom_bytes") == START_HEADROOM_BYTES
             and host_plan.get("outer_guard_stop_headroom_bytes") == STOP_HEADROOM_BYTES
             and host_plan.get("vm_guard_seconds") == VM_GUARD_SECONDS,
             "HOST_PLAN_GUARD_OR_SCENARIO:" + scenario)
        jobs.append({
            "scenario_id": scenario, "run_id": scenario + "-run001",
            "recipe": row["recipe"], "recipe_sha256": row["sha256"],
            "template_dir": template_dir.relative_to(root).as_posix(),
            "host_plan_sha256": row["template_plan_sha256"],
            "template_file_sha256": file_hashes,
            **scenario_contract(scenario),
        })

    image_receipt = IMAGE_ROOT / "provided-al2023-linux-amd64-v1-recovery.json"
    overlay_manifest = OVERLAY / "overlay-files.sha256.json"
    overlay_verify = OVERLAY.parent / "python312-overlay-run001-verification.json"
    base_audit = ROOT / "evidence/qualification/platform-group-allocation-v1/al2023-analysis/preflight-run009-independent-audit-v2.json"
    production = {
        "build_manifest": {"path": build_manifest_path.relative_to(root).as_posix(), "sha256": sha_file(build_manifest_path)},
        "source_freeze_sha256": build["source_freeze_sha256"],
        "worker_zip": {"path": build["worker_package_path"], "sha256": build["package_sha256"]},
        "bootstrap": {"path": f"evidence/build/artifacts/{build['source_freeze_sha256']}/lambda/bootstrap/bootstrap",
                      "sha256": build["bootstrap_sha256"]},
        "helper": {"path": f"evidence/build/artifacts/{build['source_freeze_sha256']}/lambda/telemetry-extension/bootstrap",
                   "sha256": build["extension_sha256"]},
        "launcher": {"path": f"evidence/build/artifacts/{build['source_freeze_sha256']}/telemetry-limit-launcher",
                     "sha256": build["launcher_sha256"]},
        "telemetry_layer": {"path": build["telemetry_layer_path"], "sha256": build["telemetry_layer_sha256"]},
    }
    fixed_files = [
        batch_path, template_manifest_path, bundle_manifest_path, build_manifest_path,
        root / "evidence/qualification/repaired-instrument-warm-protocol-v2/source/assess_warm_run.py",
        root / "evidence/qualification/warm-output-preservation-template-v1/prepare.py",
        root / "evidence/qualification/warm-output-preservation-template-v1/scope.py",
        root / "evidence/qualification/warm-output-preservation-template-v1/preserve.py",
        root / "evidence/qualification/warm-output-preservation-template-v1/archive_core.py",
        root / "evidence/qualification/warm-output-preservation-template-v1/reclaim.py",
        root / "evidence/qualification/warm-output-preservation-template-v1/verify.py",
        root / "evidence/qualification/repaired-instrument-warm-protocol-v2/vm-source-templates-v14/guest-run.sh",
        root / "evidence/qualification/repaired-instrument-warm-protocol-v2/vm-source-templates-v14/launch-host.sh",
        root / "evidence/qualification/repaired-instrument-warm-protocol-v2/vm-source-templates-v14/run_al2023_no_nic.sh",
        root / "evidence/qualification/repaired-instrument-warm-protocol-v2/vm-source-templates-v14/storage_guard.py",
        root / "evidence/qualification/repaired-instrument-warm-protocol-v2/vm-source-templates-v14/vm_guard.py",
        PARENT, IMAGE_TAR, image_receipt, overlay_manifest, overlay_verify, base_audit,
    ]
    need(template_manifest_path in fixed_files, "TEMPLATE_MANIFEST_NOT_SOURCE_PINNED")
    source_hashes = {p.relative_to(root).as_posix(): sha_file(p) for p in fixed_files}
    overlay_data = read_json(overlay_manifest)
    need(overlay_data.get("regular_file_count") == 599, "OVERLAY_FILE_COUNT")
    image_data = read_json(image_receipt)
    need(image_data.get("verification", {}).get("archive_sha256") == "36074d65f9fc0e374385509d21ec732c3f56fe08aa38de5943e313ba32faf091",
         "AL2023_IMAGE_RECEIPT_BINDING")
    verify_data = read_json(overlay_verify)
    need(verify_data.get("status") == "INDEPENDENT_SELECTED_OVERLAY_HASH_VERIFICATION_PASSED"
         and verify_data.get("overlay_manifest_sha256") == source_hashes[overlay_manifest.relative_to(root).as_posix()],
         "PYTHON_OVERLAY_RECEIPT")
    audit_data = read_json(base_audit)
    need(audit_data.get("status") == "LOCAL_AL2023_PYTHON_SSL_CA_AND_SEVEN_ELF_LDD_PREFLIGHT_PASSED"
         and all(audit_data.get("checks", {}).values()), "AL2023_BASE_AUDIT")
    return {
        "schema": PLAN_SCHEMA, "status": "SOURCE_ONLY_LOCAL_CAPTURE_PLAN_ROOT_REVIEW_REQUIRED",
        "execution_mode": EXECUTION_MODE, "jobs": jobs, "source_hashes": source_hashes,
        "production": production,
        "bundle_manifest_sha256": sha_file(bundle_manifest_path),
        "bundle_files": bundle_manifest["files"],
        "scenario_template_manifest_sha256": sha_file(template_manifest_path),
        "recipe_batch_review_sha256": sha_file(batch_path),
        "base_parent": {"path": PARENT.relative_to(root).as_posix(), "sha256": sha_file(PARENT)},
        "image_archive": {"path": IMAGE_TAR.relative_to(root).as_posix(), "sha256": sha_file(IMAGE_TAR)},
        "overlay_manifest": {"path": overlay_manifest.relative_to(root).as_posix(),
                             "sha256": sha_file(overlay_manifest),
                             "verification_receipt_sha256": sha_file(overlay_verify),
                             "regular_file_count": overlay_data["regular_file_count"],
                             "entries": overlay_data["entries"]},
        "guards": {"disk_floor_bytes": FLOOR_BYTES, "preflight_extra_bytes": PREFLIGHT_EXTRA_BYTES,
                   "start_headroom_bytes": START_HEADROOM_BYTES, "stop_headroom_bytes": STOP_HEADROOM_BYTES,
                   "poll_ms": POLL_MS, "vm_guard_seconds": VM_GUARD_SECONDS, "network": "none"},
        "status_semantics": {"diagnostic_pass": "PASSED_DIAGNOSTIC_ONLY",
                             "capture_status": "LOCAL_CAPTURE_PASSED_ARCHIVE_PENDING",
                             "archive_complete": False, "main_admission": False,
                             "stop_on_first_error": True, "retry": False,
                             "archive_and_reclaim_executed": False},
    }


def write_source_plan() -> Path:
    plan = make_source_plan()
    plan_path = HERE / "source-plan-local-capture.json"
    durable_json(plan_path, plan)
    return plan_path


def verify_source_plan(root: Path, plan: dict) -> dict:
    root = Path(root).resolve(strict=True)
    need(plan.get("schema") == PLAN_SCHEMA
         and plan.get("status") == "SOURCE_ONLY_LOCAL_CAPTURE_PLAN_ROOT_REVIEW_REQUIRED"
         and plan.get("execution_mode") == EXECUTION_MODE,
         "SOURCE_PLAN_STATUS_OR_MODE")
    need([j.get("scenario_id") for j in plan.get("jobs", [])] == list(JOBS), "SOURCE_PLAN_JOB_ORDER")
    for rel, digest in plan.get("source_hashes", {}).items():
        need(sha_file(root / rel) == digest, "SOURCE_CODE_OR_AUTHORITY_CHANGED:" + rel)
    need(sha_file(root / plan["base_parent"]["path"]) == plan["base_parent"]["sha256"], "PARENT_QCOW_SHA")
    need(sha_file(root / plan["image_archive"]["path"]) == plan["image_archive"]["sha256"], "AL2023_IMAGE_ARCHIVE_SHA")
    need(sha_file(root / plan["overlay_manifest"]["path"]) == plan["overlay_manifest"]["sha256"], "OVERLAY_MANIFEST_SHA")
    overlay_root = root / "evidence/qualification/platform-group-allocation-v1/al2023-analysis/images/python312-overlay-run001"
    overlay_entries = plan["overlay_manifest"]["entries"]
    files = [x for x in overlay_entries if x.get("type") == "file"]
    expected = {x["path"]: x for x in files}
    actual = {}
    for p in overlay_root.rglob("*"):
        if p.is_symlink():
            raise DriverError("OVERLAY_SYMLINK:" + str(p))
        if p.is_file() and p.name != "overlay-files.sha256.json":
            actual[p.relative_to(overlay_root).as_posix()] = p
    need(set(actual) == set(expected) and len(expected) == 599, "OVERLAY_FILE_SET")
    for rel, row in expected.items():
        p = actual[rel]
        need(p.stat().st_size == row["bytes"] and sha_file(p) == row["sha256"],
             "OVERLAY_MEMBER_SHA:" + rel)
    bundle_root = root / "evidence/qualification/repaired-instrument-warm-protocol-v2/input-bundle-actual-v7"
    rows = plan["bundle_files"]
    expected_bundle = {r["path"]: r for r in rows}
    actual_bundle = {}
    for p in bundle_root.rglob("*"):
        if p.is_symlink():
            raise DriverError("BUNDLE_SYMLINK:" + str(p))
        if p.is_file() and p.name != "input-manifest.json":
            actual_bundle[p.relative_to(bundle_root).as_posix()] = p
    need(set(actual_bundle) == set(expected_bundle), "BUNDLE_FILE_SET")
    for rel, row in expected_bundle.items():
        p = actual_bundle[rel]
        need(p.stat().st_size == row["bytes"] and sha_file(p) == row["sha256"],
             "BUNDLE_MEMBER_SHA:" + rel)
    manifest_path = bundle_root / "input-manifest.json"
    need(sha_file(manifest_path) == plan["bundle_manifest_sha256"], "BUNDLE_MANIFEST_SHA")
    build = read_json(root / plan["production"]["build_manifest"]["path"])
    need(build.get("source_freeze_sha256") == plan["production"]["source_freeze_sha256"]
         and build.get("reuse_identical_worker_requested") is False, "WORKER_BUILD_REUSE_POLICY")
    for name in ("worker_zip", "bootstrap", "helper", "launcher", "telemetry_layer"):
        pin = plan["production"][name]
        need(sha_file(root / pin["path"]) == pin["sha256"], "PRODUCTION_ARTIFACT_SHA:" + name)
    batch = read_json(root / "evidence/qualification/repaired-instrument-warm-protocol-v2/remaining-vm-recipes-run001-review.json")
    recipe_rows = _source_recipe_jobs(batch)
    template_manifest_rel = "evidence/qualification/repaired-instrument-warm-protocol-v2/remaining-scenario-templates-v1/scenario-template-manifest.json"
    need(sha_file(root / template_manifest_rel) == plan["source_hashes"].get(template_manifest_rel),
         "TEMPLATE_MANIFEST_SHA")
    for job in plan["jobs"]:
        scenario = job["scenario_id"]
        template_dir = root / job["template_dir"]
        actual_templates = {}
        for p in template_dir.rglob("*"):
            if p.is_symlink():
                raise DriverError("TEMPLATE_SYMLINK:" + str(p))
            if p.is_file():
                actual_templates[p.relative_to(template_dir).as_posix()] = sha_file(p)
        need(actual_templates == job["template_file_sha256"], "TEMPLATE_TREE_SHA:" + scenario)
        contract = scenario_contract(scenario)
        need(all(job.get(key) == value for key, value in contract.items()), "SCENARIO_CONTRACT:" + scenario)
        recipe_row = recipe_rows[scenario]
        need(recipe_row["recipe"] == job["recipe"] and recipe_row["sha256"] == job["recipe_sha256"],
             "RECIPE_PLAN_BINDING:" + scenario)
        need(sha_file(root / job["recipe"]) == job["recipe_sha256"], "RECIPE_SHA:" + scenario)
        plan_file = root / job["template_dir"] / "host-launch-plan.json"
        need(sha_file(plan_file) == job["host_plan_sha256"], "HOST_PLAN_SHA:" + scenario)
    return {
        "source_hash_count": len(plan["source_hashes"]),
        "overlay_files_verified": len(files), "bundle_files_verified": len(rows),
        "production_artifact_sha256": {k: v["sha256"] for k, v in plan["production"].items()
                                       if isinstance(v, dict)},
        "parent_sha256": plan["base_parent"]["sha256"],
        "main_admission": False,
    }


def verify_root_approval(root: Path, plan_path: Path, plan: dict, approval_path: Path) -> dict:
    approval = read_json(approval_path)
    plan_sha = sha_file(plan_path)
    driver_sha = sha_file(Path(__file__))
    need(approval.get("status") == APPROVAL_STATUS
         and approval.get("execution_mode") == EXECUTION_MODE
         and approval.get("archive_and_reclaim") is False
         and approval.get("source_plan_sha256") == plan_sha
         and approval.get("driver_sha256") == driver_sha
         and approval.get("jobs") == list(JOBS)
         and approval.get("serial") is True
         and approval.get("stop_on_first_error") is True
         and approval.get("retry") is False
         and approval.get("main_admission") is False
         and approval.get("no_lambda_or_deploy") is True,
         "ROOT_APPROVAL_BINDING")
    return {"approval_sha256": sha_file(approval_path), "source_plan_sha256": plan_sha,
            "driver_sha256": driver_sha, "status": approval["status"]}


def _recorded(root: Path, argv: list[str], why: str, timeout: int | None = None) -> dict:
    recorder = root / "python/record_command.py"
    command = [sys.executable, str(recorder), "--why", why, "--", *argv]
    try:
        completed = subprocess.run(command, cwd=root, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired as error:
        raise DriverError("RECORDED_COMMAND_TIMEOUT:" + why) from error
    matches = []
    import re
    for line in completed.stdout.splitlines():
        match = re.fullmatch(r"([0-9a-f]{32}) (SUCCEEDED|FAILED|BLOCKED)", line.strip())
        if match:
            matches.append((match.group(1), match.group(2)))
    need(len(matches) == 1, "RECORD_COMMAND_RECEIPT_ID:" + why)
    action_id, printed_status = matches[0]
    receipt = root / "evidence/actions" / action_id / "terminal.json"
    value = read_json(receipt)
    need(value.get("action_id") == action_id and value.get("status") == printed_status
         and value.get("cwd") == str(root), "ACTION_RECEIPT_BINDING:" + why)
    need(value.get("argv") == argv, "ACTION_ARGV_BINDING:" + why)
    need(completed.returncode == 0 and printed_status == "SUCCEEDED" and value.get("exit_code") == 0,
         "RECORDED_COMMAND_FAILED:" + why)
    return {"action_id": action_id, "status": printed_status, "terminal_path": str(receipt),
            "terminal_sha256": sha_file(receipt),
            "stdout_log": str(receipt.parent / "command.stdout.log"),
            "stderr_log": str(receipt.parent / "command.stderr.log"),
            "command": argv}


def _read_action_json(action: dict) -> dict:
    return read_json(Path(action["stdout_log"]))


def _load_scope_modules() -> tuple[object, object]:
    sys.path.insert(0, str(PRESERVE))
    import scope
    spec = importlib.util.spec_from_file_location("warm_assessor", ASSESSOR)
    need(spec is not None and spec.loader is not None, "ASSESSOR_IMPORT")
    assessor = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = assessor
    spec.loader.exec_module(assessor)
    return scope, assessor


class LiveOps:
    def __init__(self, root: Path, plan: dict, run_dir: Path, source_snapshot: dict):
        self.root = Path(root)
        self.plan = plan
        self.run_dir = run_dir
        self.source_snapshot = source_snapshot
        self.current = {}
        self.child_inodes: set[tuple[int, int]] = set()
        self.scope, self.assessor = _load_scope_modules()

    def record_step(self, stage: str, job: dict) -> dict:
        scenario = job["scenario_id"]
        base = WARM
        work = base / (job["run_id"] + "-work")
        output = base / (job["run_id"] + "-output")
        if stage == "preflight":
            free = shutil.disk_usage(self.root).free
            need(free >= FLOOR_BYTES + PREFLIGHT_EXTRA_BYTES, "FLOOR_PLUS_3_GIB:" + str(free))
            need(not work.exists() and not work.is_symlink()
                 and not output.exists() and not output.is_symlink(), "RUN_PATH_ALREADY_EXISTS:" + scenario)
            processes = subprocess.run(["/bin/ps", "-axo", "comm="], cwd=self.root,
                                       capture_output=True, text=True, check=True).stdout.splitlines()
            need(not any(Path(row.strip()).name.startswith("qemu-system") for row in processes),
                 "QEMU_ALREADY_RUNNING")
            return {"free_bytes": free, "work_path": str(work), "output_path": str(output)}
        if stage == "prepare":
            recipe = self.root / job["recipe"]
            action = _recorded(self.root, [sys.executable, str(recipe)],
                               "Prepare reviewed AL2023 diagnostic recipe " + scenario, timeout=300)
            self.current[scenario] = {"work": work, "output": output, "prepare_action": action}
            return {"action": action}
        if stage == "verify_prepared":
            state = self.current[scenario]
            receipt = read_json(work / "preparation-receipt.json")
            need(receipt.get("status") == "PREPARED_NOT_LAUNCHED"
                 and receipt.get("scenario") == scenario
                 and receipt.get("parent_sha256") == self.plan["base_parent"]["sha256"]
                 and receipt.get("input_manifest_sha256") == self.plan["bundle_manifest_sha256"],
                 "PREPARATION_RECEIPT_BINDING:" + scenario)
            plan_value = receipt.get("template_plan") or {}
            need(plan_value.get("scenario_id") == scenario and plan_value.get("scenario_jobs") == [scenario]
                 and plan_value.get("network") == "none"
                 and plan_value.get("outer_guard_floor_bytes") == FLOOR_BYTES
                 and plan_value.get("disk_preflight_floor_plus_bytes") == PREFLIGHT_EXTRA_BYTES
                 and plan_value.get("outer_guard_start_headroom_bytes") == START_HEADROOM_BYTES
                 and plan_value.get("outer_guard_stop_headroom_bytes") == STOP_HEADROOM_BYTES
                 and plan_value.get("vm_guard_seconds") == VM_GUARD_SECONDS,
                 "PREPARATION_PLAN_GUARDS:" + scenario)
            env = receipt.get("environment") or {}
            expected = {
                "ROOT": str(self.root), "WORK": str(work), "OUTPUT": str(output),
                "PARENT_QCOW": str(PARENT), "CURRENT_INPUT": str(BUNDLE),
                "CURRENT_CANDIDATE": str(BUNDLE / "candidate"),
                "IMAGE_ROOT": str(IMAGE_ROOT), "PYTHON_OVERLAY": str(OVERLAY),
            }
            need(all(env.get(k) == v for k, v in expected.items()), "PREPARATION_ENV_BINDING:" + scenario)
            need(str(env.get("QMP_SOCKET", "")).startswith("/tmp/edinburgh-qual-")
                 and env.get("QMP_SOCKET", "").endswith(".sock"), "QMP_UNIQUE_PATH")
            template_dir = self.root / job["template_dir"]
            prep_rows = receipt.get("files")
            need(isinstance(prep_rows, list) and prep_rows, "PREPARATION_FILE_INVENTORY")
            expected_files = {}
            for row in prep_rows:
                rel = row.get("path")
                need(isinstance(rel, str) and rel not in expected_files and not Path(rel).is_absolute()
                     and ".." not in Path(rel).parts, "PREPARATION_FILE_PATH")
                path = work / rel
                expected_files[rel] = row
                need(not path.is_symlink() and path.is_file()
                     and path.stat().st_size == row.get("bytes")
                     and sha_file(path) == row.get("sha256"), "PREPARATION_MEMBER_HASH:" + rel)
            actual_files = {p.relative_to(work).as_posix() for p in work.rglob("*") if p.is_file()}
            actual_files.discard("preparation-receipt.json")
            need(actual_files == set(expected_files), "PREPARATION_TREE_FILE_SET")
            need(output.is_dir() and not output.is_symlink()
                 and not any(output.iterdir()), "OUTPUT_NOT_EMPTY_UNLAUNCHED")
            seed_pin = read_json(self.root / "evidence/qualification/repaired-instrument-warm-protocol-v2/remaining-vm-recipes-run001-review.json")
            recipe_row = next(x for x in seed_pin["recipes"] if x["scenario"] == scenario)
            need(sha_file(work / "seed/user-data") == recipe_row["seed_user_data_sha256"],
                 "SEED_USER_DATA_SHA:" + scenario)
            self.current[scenario].update({"preparation": receipt, "prep_rows": expected_files})
            return {"preparation_receipt_sha256": sha_file(work / "preparation-receipt.json"),
                    "prep_file_count": len(expected_files), "bundle_manifest_sha256": receipt["input_manifest_sha256"],
                    "network": plan_value["network"], "qmp_socket": env["QMP_SOCKET"]}
        if stage == "launch":
            state = self.current[scenario]
            path = work / "launch-reviewed.sh"
            action = _recorded(self.root, ["bash", str(path)],
                               "Launch serialized no-NIC AL2023 diagnostic VM " + scenario, timeout=VM_GUARD_SECONDS + 240)
            self.current[scenario]["launch_action"] = action
            storage_receipt = read_json(work / "storage-guard-receipt.json")
            host_receipt = read_json(work / "host-guard-repaired-instrument-warm-protocol.json")
            verify_guard_receipts(storage_receipt, host_receipt)
            parent_sha = sha_file(PARENT)
            need(parent_sha == self.plan["base_parent"]["sha256"], "PARENT_QCOW_CHANGED_AFTER_RUN")
            child = work / "private-child.qcow2"
            need(not child.is_symlink() and child.is_file() and child.stat().st_size > 0,
                 "UNIQUE_CHILD_QCOW_MISSING")
            st = child.stat()
            inode = (st.st_dev, st.st_ino)
            need(inode not in self.child_inodes, "CHILD_QCOW_INODE_REUSED")
            self.child_inodes.add(inode)
            info_action = _recorded(self.root, ["qemu-img", "info", "--output=json", str(child)],
                                    "Read back unique child QCOW backing identity " + scenario, timeout=30)
            info = _read_action_json(info_action)
            backing = info.get("backing-filename")
            need(info.get("format") == "qcow2" and backing == str(PARENT),
                 "CHILD_QCOW_BACKING_IDENTITY")
            state["child"] = {"path": str(child), "dev": st.st_dev, "inode": st.st_ino,
                              "size": st.st_size, "backing": backing, "qemu_img_action": info_action}
            state["parent_sha256_after_launch"] = parent_sha
            return {"launch_action": action, "parent_sha256_after_launch": parent_sha,
                    "child": state["child"]}
        if stage == "verify_terminal":
            state = self.current[scenario]
            output = state["output"]
            deadline = time.monotonic() + 30.0
            required = [output / "results-copy-status.json", output / "guest-exit-receipt.json",
                        output / "guest-exit-code.txt", output / "container-exit-code.txt",
                        output / "scenario/matrix-receipt.json"]
            while time.monotonic() < deadline and not all(p.is_file() and not p.is_symlink() for p in required):
                time.sleep(0.1)
            need(all(p.is_file() and not p.is_symlink() for p in required),
                 "AUTHORITATIVE_GUEST_TERMINAL_MISSING")
            code = read_json(output / "results-copy-status.json")
            guest = read_json(output / "guest-exit-receipt.json")
            guest_code = int((output / "guest-exit-code.txt").read_text().strip())
            container_code = int((output / "container-exit-code.txt").read_text().strip())
            verify_terminal_receipts(code, guest, guest_code, container_code)
            matrix = read_json(output / "scenario/matrix-receipt.json")
            need(matrix.get("scenario_id") == scenario and matrix.get("scenario_count") == 1
                 and matrix.get("scenarios", [{}])[0].get("id") == scenario,
                 "AUTHORITATIVE_SCENARIO_MISMATCH")
            return {"copy_status": code, "guest_status": guest.get("status"),
                    "matrix_status": matrix.get("status")}
        if stage == "assess":
            state = self.current[scenario]
            command = [sys.executable, str(ASSESSOR), str(state["output"])]
            action = _recorded(self.root, command, "Independently assess complete diagnostic output " + scenario, timeout=300)
            result = _read_action_json(action)
            plan_row = next(x for x in self.plan["jobs"] if x["scenario_id"] == scenario)
            contract = scenario_contract(scenario)
            fixture_report = read_json(state["output"] / "scenario" / scenario / "capture" / "report.json")
            need(fixture_report.get("requested_rounds") == contract["expected_rounds"]
                 and fixture_report.get("trace_mode") == contract["trace_mode"]
                 and fixture_report.get("fresh_process") is contract["fresh_process"]
                 and fixture_report.get("fault_case") == contract["fault_case"],
                 "FIXTURE_SCENARIO_CONTRACT:" + scenario)
            need(result.get("status") == "PASSED_DIAGNOSTIC_ONLY"
                 and result.get("main_admission") is False
                 and result.get("scenario", {}).get("id") == scenario
                 and result.get("scenario", {}).get("requested_rounds") == contract["expected_rounds"]
                 and result.get("scenario", {}).get("actual_rounds") == contract["expected_rounds"]
                 and result.get("scenario", {}).get("trace_mode") == contract["trace_mode"]
                 and result.get("scenario", {}).get("fresh_process") is contract["fresh_process"]
                 and result.get("resource_caps") == self.assessor._resource_contract(),
                 "INDEPENDENT_ASSESSMENT_NOT_PASS_DIAGNOSTIC:" + scenario)
            runtime = result.get("runtime_limits_observed") or {}
            memory = runtime.get("helper_memory_cap_evidence") or {}
            need(memory.get("passed") is True
                 and memory.get("helper_launcher_rlimit", {}).get("requested_bytes") == 40 * 1024**2
                 and memory.get("helper_launcher_rlimit", {}).get("effective_bytes", 0) <= 40 * 1024**2
                 and all(row.get("cap_bytes") == 31 * 1024**2
                         and row.get("denied_allocations") == 0
                         for row in memory.get("helper_allocator_snapshots", [])),
                 "HELPER_MEMORY_CAP_EVIDENCE:" + scenario)
            self.current[scenario]["assessment"] = result
            self.current[scenario]["assessment_action"] = action
            return {"assessment_action": action, "assessment_status": result["status"],
                    "scenario": result["scenario"], "resource_caps": result["resource_caps"],
                    "runtime_limits_observed": runtime}
        if stage == "prepare_archive_inventory":
            state = self.current[scenario]
            output = state["output"]
            base = output / "scenario" / scenario / "capture"
            copies = [base / n for n in ("telemetry-extension.bin", "supplemental-pressure-probe.bin",
                                          "evidence.json", "partial-round-results.json")]
            direct_bodies = list((base / "uploaded-objects").glob("*.body")) if (base / "uploaded-objects").is_dir() else []
            need(bool(direct_bodies) and all(p.is_file() and not p.is_symlink() for p in copies),
                 "EXPECTED_BODY_OR_COPY_MEMBER_MISSING:" + scenario)
            selector = COPY_SCOPE
            fixture_sha = state["assessment"].get("fixture_build_bindings", {}).get("fixture_sha256")
            need(isinstance(fixture_sha, str) and len(fixture_sha) == 64, "ASSESSOR_FIXTURE_SHA")
            recipe = state["launch_action"]["action_id"]
            command = [
                sys.executable, str(PRESERVE / "prepare.py"),
                "--run-id", scenario + "-run001", "--host-action", recipe,
                "--fixture-sha256", fixture_sha, "--selected-scope", selector,
            ]
            action = _recorded(self.root, command, "Prepare full-output inventory for reviewed preservation " + scenario,
                               timeout=300)
            out = _read_action_json(action)
            need(out.get("status") == "WARM_OUTPUT_INVENTORY_PREPARED_ROOT_REVIEW_REQUIRED"
                 and out.get("scenario_id") == scenario and out.get("source_modified") is False
                 and out.get("archive_created") is False, "INVENTORY_PREPARE_RECEIPT")
            manifest_path = Path(out["manifest_path"])
            review_path = Path(out["root_review_path"])
            manifest = read_json(manifest_path)
            need(manifest.get("selected_scope") == selector and manifest.get("host_action") == recipe,
                 "MANIFEST_SCOPE_OR_HOST_ACTION")
            state.update({"inventory_action": action, "manifest_path": manifest_path,
                          "source_review_path": review_path, "manifest": manifest,
                          "selector": selector})
            return {"action": action, "manifest_path": str(manifest_path),
                    "selected_scope": selector, "selected_count": out["selected_count"],
                    "selected_bytes": out["selected_bytes"],
                    "manifest_sha256": sha_file(manifest_path)}
        if stage == "write_source_review":
            state = self.current[scenario]
            manifest = state["manifest"]
            expected = self.scope.review_payload(manifest)
            durable_json(state["source_review_path"], expected)
            state["source_review"] = expected
            return {"source_review_path": str(state["source_review_path"]),
                    "source_review_sha256": sha_file(state["source_review_path"]),
                    "source_review_status": expected["status"]}
        if stage == "archive":
            state = self.current[scenario]
            action = _recorded(self.root, [
                sys.executable, str(PRESERVE / "preserve.py"), "--execute-reviewed",
                "--manifest", str(state["manifest_path"]), "--review", str(state["source_review_path"]),
            ], "Preserve full reviewed diagnostic tree to S3 " + scenario, timeout=3600)
            state["archive_action"] = action
            out = _read_action_json(action)
            need(out.get("status") == "REMOTE_ARCHIVE_ALL_MEMBERS_AND_COMPRESSED_SHA_VERIFIED"
                 and out.get("scenario_id") == scenario and out.get("run_id") == scenario + "-run001"
                 and out.get("source_retained") is True and out.get("local_offload") is False,
                 "ARCHIVE_COMMAND_RESULT")
            run_root = PRESERVE / "runs" / (scenario + "-run001")
            candidates = [p for p in run_root.iterdir() if p.is_dir() and not p.is_symlink()]
            matching = [p for p in candidates if
                        (p / "remote-proof.json").is_file()
                        and read_json(p / "remote-proof.json").get("key") == out.get("key")]
            need(len(matching) == 1, "ARCHIVE_PROOF_RUN_DIRECTORY")
            state["archive_run_dir"] = matching[0]
            state["remote_proof_path"] = matching[0] / "remote-proof.json"
            return {"action": action, "remote_proof_path": str(state["remote_proof_path"]),
                    "remote_proof_sha256": sha_file(state["remote_proof_path"]),
                    "archive_key": out["key"], "archive_sha256": out["archive_sha256"]}
        if stage == "verify_archive":
            state = self.current[scenario]
            proof = read_json(state["remote_proof_path"])
            manifest = state["manifest"]
            selected = self.scope.selected_members(manifest["files"], state["selector"], scenario)
            need(proof.get("status") == "REMOTE_ARCHIVE_ALL_MEMBERS_AND_COMPRESSED_SHA_VERIFIED"
                 and proof.get("range") == "FULL_GET" and proof.get("single_full_get") is True
                 and proof.get("source_retained") is True and proof.get("offload_performed") is False
                 and proof.get("manifest_file_sha256") == sha_file(state["manifest_path"])
                 and proof.get("inventory_sha256") == sha_file(state["manifest_path"])
                 and proof.get("root_review_sha256") == sha_file(state["source_review_path"])
                 and proof.get("selected_scope") == state["selector"]
                 and proof.get("selected_count") == len(selected)
                 and proof.get("selected_bytes") == sum(row["bytes"] for row in selected),
                 "REMOTE_ARCHIVE_PROOF_BINDING")
            state["remote_proof"] = proof
            return {"remote_proof_sha256": sha_file(state["remote_proof_path"]),
                    "selected_count": len(selected), "selected_bytes": proof["selected_bytes"],
                    "remote_full_get": True}
        if stage == "write_reclaim_review":
            state = self.current[scenario]
            manifest = state["manifest"]
            proof = state["remote_proof"]
            review = {
                "status": "ROOT_APPROVED_EXACT_WARM_BODY_RECLAIM",
                "source": str((self.root / manifest["source_rel"]).resolve()),
                "source_dev": manifest["source_dev"], "source_inode": manifest["source_inode"],
                "scenario_id": scenario, "run_id": manifest["run_id"],
                "inventory_sha256": sha_file(state["manifest_path"]),
                "manifest_sha256": self.scope.review_payload(manifest)["manifest_sha256"],
                "root_review_sha256": sha_file(state["source_review_path"]),
                "remote_proof_sha256": sha_file(state["remote_proof_path"]),
                "bucket": proof["bucket"], "key": proof["key"], "archive_bytes": proof["bytes"],
                "archive_sha256": proof["sha256"], "selected_count": proof["selected_count"],
                "selected_bytes": proof["selected_bytes"], "selected_scope": state["selector"],
            }
            path = Path(state["source_review_path"]).parent / "reclaim-review.json"
            durable_json(path, review)
            state["reclaim_review_path"] = path
            state["reclaim_review"] = review
            return {"reclaim_review_path": str(path), "reclaim_review_sha256": sha_file(path),
                    "selected_count": review["selected_count"], "selected_bytes": review["selected_bytes"]}
        if stage == "reclaim":
            state = self.current[scenario]
            action = _recorded(self.root, [
                sys.executable, str(PRESERVE / "reclaim.py"), "--manifest", str(state["manifest_path"]),
                "--source-review", str(state["source_review_path"]), "--remote-proof",
                str(state["remote_proof_path"]), "--reclaim-review", str(state["reclaim_review_path"]),
                "--execute-reviewed",
            ], "Reclaim exact remotely verified members for " + scenario, timeout=300)
            state["reclaim_action"] = action
            return {"action": action, "result": _read_action_json(action)}
        if stage == "verify_reclaim":
            state = self.current[scenario]
            done_files = list((PRESERVE / "reclaim-runs").glob("*/reclaim-done.json"))
            candidates = []
            for path in done_files:
                value = read_json(path)
                if value.get("run_id") == scenario + "-run001":
                    candidates.append((path, value))
            need(len(candidates) == 1, "RECLAIM_DONE_RECEIPT")
            path, done = candidates[0]
            need(done.get("status") == "EXACT_REVIEWED_WARM_BODY_MEMBERS_RECLAIMED"
                 and done.get("scenario_id") == scenario
                 and done.get("remote_proof_sha256") == sha_file(state["remote_proof_path"])
                 and done.get("inventory_sha256") == sha_file(state["manifest_path"])
                 and done.get("build_admission") is False,
                 "RECLAIM_DONE_BINDING")
            state["reclaim_done_path"] = path
            return {"reclaim_done_path": str(path), "reclaim_done_sha256": sha_file(path),
                    "removed_file_count": done["removed_file_count"],
                    "removed_logical_bytes": done["removed_logical_bytes"],
                    "build_admission": False}
        if stage == "postflight":
            free = shutil.disk_usage(self.root).free
            need(free >= FLOOR_BYTES, "HARD_FREE_SPACE_FLOOR_AFTER_RECLAIM")
            parent_sha = sha_file(PARENT)
            need(parent_sha == self.plan["base_parent"]["sha256"], "PARENT_QCOW_SHA_AFTER_RECLAIM")
            return {"free_bytes": free, "parent_sha256": parent_sha, "main_admission": False}
        raise DriverError("UNKNOWN_STAGE:" + stage)


def execute_jobs(jobs: list[dict], ops, record, *, stages: tuple[str, ...],
                  success_status: str, overall_status: str, archive_complete: bool):
    """Serial fail-stop state machine. Exceptions stop the first job; there are no retries."""
    results = []
    for job in jobs:
        scenario = job["scenario_id"]
        job_result = {"scenario_id": scenario, "status": "RUNNING", "steps": []}
        record({"event": "JOB_STARTED", "scenario_id": scenario})
        try:
            for stage in stages:
                record({"event": "STEP_STARTED", "scenario_id": scenario, "stage": stage})
                output = ops.record_step(stage, job)
                job_result["steps"].append({"stage": stage, "result": output})
                record({"event": "STEP_SUCCEEDED", "scenario_id": scenario, "stage": stage})
            job_result["status"] = success_status
            job_result["archive_complete"] = archive_complete
            record({"event": "JOB_COMPLETED", "scenario_id": scenario,
                    "status": job_result["status"], "archive_complete": archive_complete,
                    "main_admission": False})
            results.append(job_result)
        except Exception as error:
            job_result["status"] = "STOPPED_FIRST_ERROR"
            job_result["error_type"] = type(error).__name__
            job_result["error"] = str(error)
            record({"event": "JOB_STOPPED_FIRST_ERROR", "scenario_id": scenario,
                    "stage": stage, "error_type": type(error).__name__, "error": str(error),
                    "retry": False, "remaining_jobs_not_started": True})
            results.append(job_result)
            return {"status": "STOPPED_FIRST_ERROR", "results": results,
                    "remaining_jobs_not_started": True, "retry": False, "main_admission": False}
    return {"status": overall_status, "results": results,
            "remaining_jobs_not_started": False, "retry": False,
            "archive_complete": archive_complete, "main_admission": False}


@contextmanager
def serial_run_lock():
    lock_path = HERE / ".serial-run.lock"
    fd = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o600)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise DriverError("SERIAL_DRIVER_ALREADY_RUNNING") from error
        yield
    finally:
        try:
            fcntl.flock(fd, fcntl.LOCK_UN)
        finally:
            os.close(fd)


def execute(root: Path, plan_path: Path, approval_path: Path) -> dict:
    root = Path(root).resolve(strict=True)
    plan_path = Path(plan_path).resolve(strict=True)
    plan = read_json(plan_path)
    source_snapshot = verify_source_plan(root, plan)
    approval = verify_root_approval(root, plan_path, plan, approval_path)
    need(plan.get("execution_mode") == EXECUTION_MODE, "EXECUTION_MODE_NOT_LOCAL_CAPTURE_ONLY")
    free = shutil.disk_usage(root).free
    need(free >= FLOOR_BYTES + PREFLIGHT_EXTRA_BYTES, "INITIAL_FLOOR_PLUS_3_GIB")
    run_id = uuid.uuid4().hex
    run_dir = HERE / "runs" / run_id
    with serial_run_lock():
        run_dir.mkdir(parents=True, mode=0o700)
        journal = run_dir / "events.jsonl"
        snapshot = {"status": "STARTED_SERIAL_LOCAL_CAPTURE_ONLY", "execution_mode": EXECUTION_MODE,
                    "run_id": run_id, "source_plan_sha256": sha_file(plan_path),
                    "driver_sha256": sha_file(Path(__file__)), "approval": approval,
                    "source_snapshot": source_snapshot, "initial_free_bytes": free,
                    "job_ids": list(JOBS), "resource_policy": plan["guards"],
                    "archive_complete": False, "main_admission": False,
                    "start_utc_ns": time.time_ns()}
        durable_json(run_dir / "run-intent.json", snapshot)
        ops = LiveOps(root, plan, run_dir, source_snapshot)
        result = execute_jobs(
            plan["jobs"], ops, lambda event: append_event(journal, event),
            stages=LOCAL_CAPTURE_STEPS, success_status="LOCAL_CAPTURE_PASSED_ARCHIVE_PENDING",
            overall_status="LOCAL_CAPTURE_PASSED_ARCHIVE_PENDING", archive_complete=False,
        )
        result.update({"run_id": run_id, "execution_mode": EXECUTION_MODE,
                       "source_plan_sha256": snapshot["source_plan_sha256"],
                       "driver_sha256": snapshot["driver_sha256"],
                       "approval_sha256": approval["approval_sha256"],
                       "initial_free_bytes": free, "final_free_bytes": shutil.disk_usage(root).free,
                       "archive_complete": False, "main_admission": False})
        durable_json(run_dir / "run-result.json", result)
        return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--write-local-capture-plan", action="store_true",
                        help="write a hash-pinned plan; performs no VM, archive, or reclaim action")
    parser.add_argument("--local-capture-only", action="store_true",
                        help="execute only preflight, prepare, launch, terminal, assess, and postflight")
    parser.add_argument("--execute-reviewed", action="store_true")
    parser.add_argument("--plan", type=Path, default=HERE / "source-plan-local-capture.json")
    parser.add_argument("--root-approval", type=Path)
    args = parser.parse_args()
    if args.write_local_capture_plan:
        print(json.dumps({"status": "SOURCE_ONLY_LOCAL_CAPTURE_PLAN_WRITTEN",
                          "path": str(write_source_plan()), "vm_or_cloud_action": False}, sort_keys=True))
        return 0
    if not args.execute_reviewed or not args.local_capture_only or args.root_approval is None:
        parser.error("execution requires --execute-reviewed --local-capture-only and --root-approval")
    result = execute(ROOT, args.plan, args.root_approval)
    print(json.dumps({"status": result["status"], "run_id": result["run_id"],
                      "job_count": len(result["results"]), "retry": False,
                      "archive_complete": False, "main_admission": False}, sort_keys=True))
    return 0 if result["status"] == "LOCAL_CAPTURE_PASSED_ARCHIVE_PENDING" else 2


if __name__ == "__main__":
    raise SystemExit(main())
