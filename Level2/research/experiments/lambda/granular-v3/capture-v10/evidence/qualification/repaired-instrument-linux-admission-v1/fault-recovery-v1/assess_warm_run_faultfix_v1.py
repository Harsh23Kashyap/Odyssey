#!/usr/bin/env python3
"""Fail-closed offline assessment for one completed warm-protocol output directory.

This tool reads only its argument directory and the pinned v14 guest source that
defines resource caps. It never promotes a synthetic fixture to main admission.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import sys

HERE = Path(__file__).resolve().parent
WARM = HERE.parents[3] / "evidence/qualification/repaired-instrument-warm-protocol-v2"
MAX_MANIFEST_BYTES = 2 * 1024 * 1024
MAX_JSON_BYTES = 32 * 1024 * 1024  # bounded complete warm report/runner JSON
MAX_FILE_BYTES = 32 * 1024 * 1024
MAX_TOTAL_BYTES = 1024 * 1024 * 1024  # offline artifact budget; runtime caps are unchanged
MAX_FILES = 4096
EXTERNAL_SIDECARS = {"artifact-hashes.tsv", "results-copy-status.json"}
OPTIONAL_SIDECARS = {"actual-assessment.json"}
EXPECTED_BINDINGS = {
    "source_freeze_sha256": "0f600b9cf95860030e78cbe7e6185b48375ae82c8960982322393a0e19f6c039",
    "build_manifest_sha256": "0e6407e2ea1166faad0e02eae50fda4177fc3460cc875f6a9ec7d57e12c01715",
    "helper_sha256": "8fbd1ad2b3e62b2ce728d6b416e423027529eacc7b89f10786154b59305bd1e9",
    "launcher_sha256": "171b69ce291245c2585ee45546f4e2e77bdbced1dd27a58ad0c16190d269989b",
    "probe_sha256": "b9646288e8b0bea83623212a7df670e9a0506327952a90ce7cc740b059820f01",
    "supplemental_source_sha256": "f9915cf63a6250342d02d94d35a2a1a8689b35c8dd565d6a44d0a2685983bad8",
    "supplemental_manifest_sha256": "f849a6d6bf69da100e8118dec96c8730b2b41b4c5b4de70975372e6407ed80f1",
    "supplemental_lock_sha256": "67379cfc42627d6c293fd2158728085d110e5ca0cde96401d41eef03883a99ed",
    "container_image": "sha256:cf372407df7d815064757de1f75ed003d020d5255f77b963f2da7583d00fdaaa",
}
PINNED_GUEST_RUN_SHA256 = "fd16173f6918244e2c8274bc0f5065a5885c399ff07022e29f991f4f7595d06b"
PINNED_HOST_LAUNCH_SHA256 = "3bc432c5b7f8267fdf8657dad1e5dfa6e9575ad9484630aa063a00ca8bf6cfaa"
HEX64 = re.compile(r"^[0-9a-f]{64}$")
LEGACY_Q6_FIXTURE = "b1ccd8671cdb353c18fd12c9afffe9647556911eb7d0c25e4fb9c0f9289035ed"
CURRENT_V6_FIXTURE = "663d931c152737d6a39f07eafd5a0ecd38dd0bd14969f80beb61e4f3e0484ce4"  # approved run006 v6 source digest
CURRENT_V4_FIXTURE = "41e21801d4f65c1dca8d02bb41ddf17007ce5bbafdcaeb6a76bd748e99e7b444"  # reviewed V4 fixture
FAULTFIX_V1_FIXTURE = "152287c6900f2f83cfe1113a3524a2895edfda0bc880a30f1d6a152e6d2338fc"  # exact isolated retirement-prefix repair
SCENARIO_IDS = ("on-warm20", "off-warm20", "on-fresh1", "on-fresh2",
                "off-fresh1", "off-fresh2", "failure-trace_cap", "failure-collector_sink_failure")
APPROVED_FIXTURES_BY_SCENARIO = {
    scenario: (({LEGACY_Q6_FIXTURE, CURRENT_V6_FIXTURE} if scenario == "on-warm20"
                else {CURRENT_V6_FIXTURE}) | {CURRENT_V4_FIXTURE} | ({FAULTFIX_V1_FIXTURE} if scenario in ("failure-trace_cap", "failure-collector_sink_failure") else set()))
    for scenario in SCENARIO_IDS
}


class AssessmentRefused(ValueError):
    """Input is incomplete, unsafe, or fails identity verification."""


def sha256_file(path: Path) -> tuple[str, int]:
    h = hashlib.sha256()
    total = 0
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            total += len(block)
            if total > MAX_FILE_BYTES:
                raise AssessmentRefused("ARTIFACT_FILE_SIZE_LIMIT")
            h.update(block)
    return h.hexdigest(), total


def _safe_rel(raw: str) -> PurePosixPath:
    if not isinstance(raw, str) or not raw or "\\" in raw or raw.startswith("/"):
        raise AssessmentRefused("ARTIFACT_PATH_INVALID")
    p = PurePosixPath(raw)
    if p.as_posix() != raw or any(part in ("", ".", "..") for part in p.parts):
        raise AssessmentRefused("ARTIFACT_PATH_INVALID")
    return p


def _regular_under(root: Path, rel: PurePosixPath) -> Path:
    cur = root
    for part in rel.parts:
        cur = cur / part
        try:
            st = cur.lstat()
        except FileNotFoundError as exc:
            raise AssessmentRefused("ARTIFACT_MISSING:" + rel.as_posix()) from exc
        if stat.S_ISLNK(st.st_mode):
            raise AssessmentRefused("ARTIFACT_SYMLINK:" + rel.as_posix())
    if not stat.S_ISREG(cur.lstat().st_mode):
        raise AssessmentRefused("ARTIFACT_NOT_REGULAR:" + rel.as_posix())
    return cur


def _json_no_duplicates(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise AssessmentRefused("JSON_DUPLICATE_KEY:" + key)
        result[key] = value
    return result


def read_json(root: Path, rel: str) -> dict:
    path = _regular_under(root, _safe_rel(rel))
    size = path.stat().st_size
    if size <= 0 or size > MAX_JSON_BYTES:
        raise AssessmentRefused("JSON_SIZE_LIMIT:" + rel)
    try:
        value = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_json_no_duplicates)
    except AssessmentRefused:
        raise
    except Exception as exc:
        raise AssessmentRefused("JSON_INVALID:" + rel) from exc
    if not isinstance(value, dict):
        raise AssessmentRefused("JSON_ROOT_NOT_OBJECT:" + rel)
    return value


def verify_artifact_inventory(root: Path) -> dict:
    manifest = root / "artifact-hashes.tsv"
    if manifest.is_symlink() or not manifest.is_file():
        raise AssessmentRefused("MISSING_ARTIFACT_HASH_MANIFEST")
    if manifest.stat().st_size <= 0 or manifest.stat().st_size > MAX_MANIFEST_BYTES:
        raise AssessmentRefused("ARTIFACT_MANIFEST_SIZE_LIMIT")
    lines = manifest.read_text(encoding="utf-8").splitlines()
    if not lines or len(lines) > MAX_FILES:
        raise AssessmentRefused("ARTIFACT_MANIFEST_ROW_LIMIT")
    rows = {}
    total_bytes = 0
    for line in lines:
        if len(line) > 4096 or "\r" in line:
            raise AssessmentRefused("ARTIFACT_MANIFEST_LINE_INVALID")
        parts = line.split("  ")
        if len(parts) != 2 or not HEX64.fullmatch(parts[0]) or not parts[1].startswith("./"):
            raise AssessmentRefused("ARTIFACT_MANIFEST_LINE_INVALID")
        rel = parts[1][2:]
        safe = _safe_rel(rel)
        if rel in rows:
            raise AssessmentRefused("ARTIFACT_MANIFEST_DUPLICATE_PATH")
        path = _regular_under(root, safe)
        digest, length = sha256_file(path)
        if digest != parts[0]:
            raise AssessmentRefused("ARTIFACT_HASH_MISMATCH:" + rel)
        total_bytes += length
        if total_bytes > MAX_TOTAL_BYTES:
            raise AssessmentRefused("ARTIFACT_TOTAL_SIZE_LIMIT")
        rows[rel] = {"sha256": digest, "bytes": length}

    # Walk without following links and require the manifest to cover every artifact.
    actual = set()
    for current, dirs, files in os.walk(root, followlinks=False):
        current_path = Path(current)
        for name in list(dirs):
            p = current_path / name
            if p.is_symlink() or not p.is_dir():
                raise AssessmentRefused("ARTIFACT_TREE_UNSAFE")
        for name in files:
            p = current_path / name
            rel = p.relative_to(root).as_posix()
            if p.is_symlink() or not p.is_file():
                raise AssessmentRefused("ARTIFACT_TREE_UNSAFE")
            actual.add(rel)
            if len(actual) > MAX_FILES + len(EXTERNAL_SIDECARS) + 1:
                raise AssessmentRefused("ARTIFACT_TREE_FILE_LIMIT")
    expected_actual = set(rows) | EXTERNAL_SIDECARS | {"artifact-hashes.tsv"}
    actual_sidecars = actual & OPTIONAL_SIDECARS
    if actual != expected_actual | actual_sidecars:
        missing = sorted(expected_actual - actual)
        unlisted = sorted(actual - expected_actual)
        raise AssessmentRefused("ARTIFACT_SET_MISMATCH:missing=" + ",".join(missing[:4]) +
                                ":unlisted=" + ",".join(unlisted[:4]))
    sidecar_bytes = 0
    for name in EXTERNAL_SIDECARS | actual_sidecars:
        p = _regular_under(root, _safe_rel(name))
        n = p.stat().st_size
        if n <= 0 or n > MAX_JSON_BYTES:
            raise AssessmentRefused("SIDECAR_SIZE_LIMIT:" + name)
        sidecar_bytes += n
    return {"listed_files": len(rows), "listed_bytes": total_bytes,
            "unlisted_sidecars": sorted(EXTERNAL_SIDECARS | actual_sidecars),
            "host_assessment_optional_and_untrusted": "actual-assessment.json" in actual_sidecars,
            "sidecar_bytes": sidecar_bytes,
            "manifest_sha256": hashlib.sha256(manifest.read_bytes()).hexdigest(),
            "verified_files": rows}


def _terminal_int(path: Path, name: str) -> int:
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 64:
        raise AssessmentRefused("MISSING_TERMINAL_STATUS:" + name)
    raw = path.read_text(encoding="ascii").strip()
    if not re.fullmatch(r"-?[0-9]{1,3}", raw):
        raise AssessmentRefused("TERMINAL_STATUS_INVALID:" + name)
    return int(raw)


def _require(condition: bool, code: str) -> None:
    if not condition:
        raise AssessmentRefused(code)


def _resource_contract() -> dict:
    guest = WARM / "vm-source-templates-v14" / "guest-run.sh"
    launch = WARM / "vm-source-templates-v14" / "launch-host.sh"
    if sha256_file(guest)[0] != PINNED_GUEST_RUN_SHA256:
        raise AssessmentRefused("PINNED_GUEST_RESOURCE_CONTRACT_CHANGED")
    if sha256_file(launch)[0] != PINNED_HOST_LAUNCH_SHA256:
        raise AssessmentRefused("PINNED_HOST_RESOURCE_CONTRACT_CHANGED")
    return {
        "basis": "pinned v14 guest-run and host-launch source",
        "guest_run_sha256": PINNED_GUEST_RUN_SHA256,
        "host_launch_sha256": PINNED_HOST_LAUNCH_SHA256,
        "container": {"memory_bytes": 192 * 1024 * 1024,
                      "memory_swap_bytes": 192 * 1024 * 1024,
                      "cpus": 2, "pids_limit": 96,
                      "tmpfs_bytes": 96 * 1024 * 1024,
                      "network": "none", "rootfs_read_only": True,
                      "capabilities_dropped": "ALL",
                      "user": "65534:65534"},
        "vm_guard_seconds": 1800,
    }


def _check_bindings(report: dict) -> dict:
    supplemental = report.get("supplemental_probe_binding") or {}
    bindings = {
        "source_freeze_sha256": report.get("source_freeze_sha256"),
        "build_manifest_sha256": report.get("build_manifest_sha256"),
        "helper_sha256": report.get("helper_sha256"),
        "launcher_sha256": report.get("launcher_sha256"),
        "probe_sha256": report.get("probe_sha256"),
        "supplemental_source_sha256": supplemental.get("source_sha256"),
        "supplemental_manifest_sha256": supplemental.get("manifest_sha256"),
        "supplemental_lock_sha256": supplemental.get("lock_sha256"),
        "container_image": report.get("container_image"),
    }
    for name, expected in EXPECTED_BINDINGS.items():
        if bindings.get(name) != expected:
            raise AssessmentRefused("BINDING_MISMATCH:" + name)
    snapshots = report.get("binary_snapshots") or {}
    if snapshots.get("telemetry_extension", {}).get("sha256") != EXPECTED_BINDINGS["helper_sha256"]:
        raise AssessmentRefused("BINDING_MISMATCH:helper_binary_snapshot")
    if snapshots.get("supplemental_pressure_probe", {}).get("sha256") != EXPECTED_BINDINGS["probe_sha256"]:
        raise AssessmentRefused("BINDING_MISMATCH:probe_binary_snapshot")
    if supplemental.get("binary_sha256") != EXPECTED_BINDINGS["probe_sha256"]:
        raise AssessmentRefused("BINDING_MISMATCH:supplemental_probe_binary")
    if report.get("extension_sha256") != EXPECTED_BINDINGS["helper_sha256"]:
        raise AssessmentRefused("BINDING_MISMATCH:extension_sha256")
    return bindings


def _helper_memory_caps(report: dict) -> dict:
    """Check the helper RLIMIT and allocator bounds from every scenario report."""
    rlimit = report.get("helper_launcher_rlimit") or {}
    rlimit_checks = {
        "requested_40_mib": type(rlimit.get("requested_bytes")) is int
            and rlimit.get("requested_bytes") == 40 * 1024 * 1024,
        "effective_limit_within_40_mib": type(rlimit.get("effective_bytes")) is int
            and 0 < rlimit["effective_bytes"] <= 40 * 1024 * 1024,
        "hard_limit_within_40_mib": type(rlimit.get("hard_bytes")) is int
            and 0 < rlimit["hard_bytes"] <= 40 * 1024 * 1024,
        "initial_helper_vmsize_below_effective_limit": type(rlimit.get("vm_size_before_bytes")) is int
            and type(rlimit.get("effective_bytes")) is int
            and rlimit["vm_size_before_bytes"] < rlimit["effective_bytes"],
    }
    snapshots = report.get("helper_allocator_snapshots")
    snapshot_checks = {
        "startup_shutdown_boundaries": isinstance(snapshots, list) and len(snapshots) == 2
            and all(isinstance(item, dict) for item in snapshots)
            and {item.get("boundary") for item in snapshots if isinstance(item, dict)}
                == {"startup", "shutdown"},
        "31_mib_cap_and_high_water": isinstance(snapshots, list) and len(snapshots) == 2
            and all(isinstance(item, dict)
                    and item.get("cap_bytes") == 31 * 1024 * 1024
                    and type(item.get("high_water_bytes")) is int
                    and 0 <= item["high_water_bytes"] <= 31 * 1024 * 1024
                    for item in snapshots),
        "no_helper_allocator_denials": isinstance(snapshots, list) and len(snapshots) == 2
            and all(isinstance(item, dict)
                    and type(item.get("denied_allocations")) is int
                    and item["denied_allocations"] == 0
                    for item in snapshots),
    }
    checks = {**rlimit_checks, **snapshot_checks}
    return {"passed": all(checks.values()), "checks": checks,
            "helper_launcher_rlimit": rlimit,
            "helper_allocator_snapshots": snapshots if isinstance(snapshots, list) else None}


def _verify_sink_failure(report: dict, scenario_id: str, rounds: list,
                         requested: int) -> dict:
    """Validate the expected collector sink fault without fabricating overlap."""
    _require(scenario_id == "failure-collector_sink_failure",
             "SINK_FAILURE_SCENARIO_MISMATCH")
    _require(report.get("fault_case") == "collector_sink_failure"
             and report.get("failure_case") == "collector_sink_failure",
             "SINK_FAILURE_FAULT_IDENTITY_MISMATCH")
    _require(report.get("failure_type") == "COLLECTOR_SINK_FAILURE",
             "SINK_FAILURE_TYPE_MISMATCH")
    _require(report.get("fault_triggered") is True
             and report.get("helper_teardown_complete") is True
             and report.get("worker_teardown_complete") is True
             and report.get("partial_evidence_retained") is True,
             "SINK_FAILURE_TEARDOWN_OR_RETENTION_INCOMPLETE")
    _require(report.get("complete") is True and report.get("error") is None
             and report.get("fallible_exhaustion", {}).get("observed") is True,
             "SINK_FAILURE_FIXTURE_COMPLETION_INVALID")
    _require(requested == 1 and len(rounds) == 1,
             "SINK_FAILURE_ROUND_COUNT_INVALID")
    policy = report.get("network_overlap_policy") or {}
    _require(policy.get("applicability") == "NOT_APPLICABLE"
             and policy.get("key_suffix") is None
             and policy.get("gate_kind") == "none",
             "SINK_FAILURE_POLICY_NOT_NON_APPLICABLE")
    row = rounds[0]
    worker = row.get("worker_before_runtime_done") or {}
    worker_heap = worker.get("heap") or {}
    _require(worker.get("pressure_bytes") == 10 * 1024 * 1024
             and worker_heap.get("capacity_bytes") == 16 * 1024 * 1024
             and type(worker_heap.get("charged_peak_bytes")) is int
             and 12 * 1024 * 1024 <= worker_heap["charged_peak_bytes"] <= 16 * 1024 * 1024,
             "SINK_FAILURE_WORKER_PRESSURE_CAPACITY_INVALID")
    _require(worker.get("fault_case") == "collector_sink_failure"
             and worker.get("trace_complete") is False
             and worker.get("trace_status") != "complete"
             and type(worker.get("attempted_event_count")) is int
             and worker.get("attempted_event_count") == 1000
             and type(worker.get("written_event_count")) is int
             and worker.get("written_event_count") > 0,
             "SINK_FAILURE_WORKER_FAULT_EVIDENCE_INVALID")
    receipt = row.get("late_receipt") or {}
    _require(row.get("helper_receipt_settled") is True
             and row.get("helper_receipt_incomplete") is True
             and receipt.get("status") == "INCOMPLETE"
             and receipt.get("trace_complete") is False
             and receipt.get("resources_complete") is True
             and receipt.get("archive_complete") is True
             and receipt.get("final_workspace_cleanup") is False
             and receipt.get("retained_chunks_complete") is True
             and type(receipt.get("retained_chunk_count")) is int
             and receipt.get("retained_chunk_count") > 0,
             "SINK_FAILURE_LATE_RECEIPT_INVALID")
    _require(row.get("partial_workspace_retained") is True
             and row.get("workspace_removed_after_receipt") is False
             and (row.get("retention_integrity") or {}).get("audit", {}).get("complete") is True,
             "SINK_FAILURE_PARTIAL_RETENTION_AUDIT_INVALID")
    overlap = row.get("simultaneous_pressure_overlap") or {}
    hold_peak = overlap.get("worker_charged_peak_bytes_at_hold")
    _require(overlap.get("worker_capacity_bytes") == 16 * 1024 * 1024
             and type(hold_peak) is int
             and 12 * 1024 * 1024 <= hold_peak <= 16 * 1024 * 1024
             and hold_peak <= worker_heap["charged_peak_bytes"],
             "SINK_FAILURE_OVERLAP_WORKER_PRESSURE_CAPACITY_INVALID")
    _require(overlap.get("applicability") == "NOT_APPLICABLE"
             and overlap.get("verified") is False
             and overlap.get("gate_observed") is False
             and overlap.get("gate_kind") == "none"
             and overlap.get("observed_worker_chunk_put_count") == 0
             and overlap.get("helper_vm_samples_during_held_put") == [],
             "SINK_FAILURE_OVERLAP_NOT_EXPLICITLY_NON_APPLICABLE")
    prefix = row.get("artifact_prefix")
    _require(isinstance(prefix, str) and prefix.startswith("campaigns/"),
             "SINK_FAILURE_PREFIX_INVALID")
    events = report.get("s3_events")
    _require(isinstance(events, list), "SINK_FAILURE_RAW_S3_EVENTS_MISSING")
    chunk_puts = [event for event in events if isinstance(event, dict)
                  and event.get("method") == "PUT"
                  and isinstance(event.get("key"), str)
                  and event["key"].startswith(prefix + "/trace/chunk-")
                  and event["key"].endswith(".gtrace")]
    _require(not chunk_puts, "SINK_FAILURE_RAW_CHUNK_PUT_OBSERVED")
    helper_memory = _helper_memory_caps(report)
    _require(helper_memory["passed"], "SINK_FAILURE_HELPER_MEMORY_CAP_EVIDENCE_INVALID")
    return {
        "status": "VERIFIED_EXPECTED_SINK_FAILURE",
        "fault_case": "collector_sink_failure",
        "attempted_event_count": 1000,
        "worker_trace_incomplete": True,
        "late_receipt_status": "INCOMPLETE",
        "resources_complete": True,
        "archive_complete": True,
        "partial_workspace_retained_and_audited": True,
        "network_overlap": "NOT_APPLICABLE_NO_WORKER_CHUNK_PUT",
        "request_chunk_put_count_from_raw_events": 0,
        "helper_rlimit_cap_check": all(helper_memory["checks"][name] for name in (
            "requested_40_mib", "effective_limit_within_40_mib",
            "hard_limit_within_40_mib", "initial_helper_vmsize_below_effective_limit")),
        "helper_allocator_cap_check": all(helper_memory["checks"][name] for name in (
            "startup_shutdown_boundaries", "31_mib_cap_and_high_water",
            "no_helper_allocator_denials")),
        "late_sampler_target_samples": receipt.get("sampler_summary", {}).get("samples"),
        "late_sampler_scope": "target worker sampling in helper receipt; not helper VmSize",
        "helper_vmsize_sample_available": False,
    }


def assess(output_dir: Path) -> dict:
    root = Path(output_dir)
    if root.is_symlink() or not root.is_dir():
        raise AssessmentRefused("OUTPUT_ROOT_UNSAFE")
    root = root.resolve(strict=True)
    inventory = verify_artifact_inventory(root)

    # A completed output requires mutually consistent terminal guest and container receipts.
    guest_exit = _terminal_int(root / "guest-exit-code.txt", "guest-exit-code")
    container_exit = _terminal_int(root / "container-exit-code.txt", "container-exit-code")
    guest = read_json(root, "guest-exit-receipt.json")
    copy_status = read_json(root, "results-copy-status.json")
    matrix = read_json(root, "scenario/matrix-receipt.json")
    _require(guest.get("status") in ("GUEST_RUN_SUCCEEDED", "GUEST_RUN_FAILED"), "GUEST_TERMINAL_STATUS_INVALID")
    _require(guest.get("guest_exit_code") == guest_exit, "GUEST_EXIT_CODE_MISMATCH")
    _require(guest.get("container_exit_code") == container_exit, "CONTAINER_EXIT_CODE_MISMATCH")
    _require(guest.get("container_started") is True, "CONTAINER_TERMINAL_STATUS_MISSING")
    terminal_success = guest_exit == 0 and container_exit == 0
    _require(guest.get("status") == ("GUEST_RUN_SUCCEEDED" if terminal_success else "GUEST_RUN_FAILED"),
             "GUEST_TERMINAL_STATUS_CONTRADICTS_EXIT")
    _require(copy_status.get("results_copy_status") == "COPIED" and copy_status.get("copy_exit_code") == 0,
             "OUTPUT_COPY_NOT_COMPLETE")
    _require(copy_status.get("guest_exit_code") == guest_exit and copy_status.get("container_exit_code") == container_exit,
             "OUTPUT_COPY_TERMINAL_MISMATCH")
    workload_marker = root / "workload-started.marker"
    marker_started = False
    if workload_marker.is_file() and not workload_marker.is_symlink() and workload_marker.stat().st_size <= 16:
        marker_started = workload_marker.read_text(encoding="ascii").strip() == "true"
    _require(guest.get("workload_started") is marker_started, "WORKLOAD_TERMINAL_MISMATCH")
    _require(guest.get("overlay_members_verified") is True, "OVERLAY_VERIFICATION_INCOMPLETE")
    _require(matrix.get("scenario_count") == 1 and isinstance(matrix.get("scenarios"), list) and len(matrix["scenarios"]) == 1,
             "MATRIX_TERMINAL_STATUS_INVALID")

    scenario_id = matrix.get("scenario_id")
    _require(isinstance(scenario_id, str) and scenario_id in APPROVED_FIXTURES_BY_SCENARIO, "SCENARIO_ID_INVALID")
    runner_path = f"scenario/{scenario_id}/runner-receipt.json"
    report_path = f"scenario/{scenario_id}/capture/report.json"
    runner = read_json(root, runner_path)
    report = read_json(root, report_path)
    report_fault = report.get("fault_case")
    if scenario_id.startswith("failure-"):
        _require(isinstance(report_fault, str) and scenario_id == "failure-" + report_fault,
                 "SCENARIO_FAULT_CASE_MISMATCH")
    else:
        _require(report_fault is None, "NORMAL_SCENARIO_HAS_FAULT_CASE")
    evidence_path = f"scenario/{scenario_id}/capture/evidence.json"
    evidence = read_json(root, evidence_path)
    _require(sha256_file(root / report_path)[0] == sha256_file(root / evidence_path)[0],
             "REPORT_EVIDENCE_IDENTITY_MISMATCH")
    scenario = runner.get("scenario") or {}
    _require(scenario.get("id") == scenario_id, "RUNNER_SCENARIO_ID_MISMATCH")
    _require(scenario.get("rounds") == report.get("requested_rounds"), "REQUESTED_ROUNDS_MISMATCH")
    _require(scenario.get("trace_mode") == report.get("trace_mode"), "TRACE_MODE_MISMATCH")
    _require(runner.get("result", {}).get("error") == report.get("error"), "REPORT_RUNNER_ERROR_MISMATCH")
    _require(runner.get("exit_code") == _terminal_int(root / "container-exit-code.txt", "container-exit-code"),
             "RUNNER_EXIT_CODE_MISMATCH")
    _require(runner.get("timed_out") is False and runner.get("drains_done") is True, "RUNNER_NOT_TERMINAL")
    _require(matrix["scenarios"][0].get("id") == scenario_id, "MATRIX_SCENARIO_ID_MISMATCH")
    _require(matrix["scenarios"][0].get("passed") is (runner.get("passed") is True), "MATRIX_RUNNER_OUTCOME_MISMATCH")

    bindings = _check_bindings(report)
    fixture_sha = report.get("fixture_sha256")
    if fixture_sha not in APPROVED_FIXTURES_BY_SCENARIO[scenario_id]:
        raise AssessmentRefused("BINDING_MISMATCH:fixture_sha256_for_scenario")
    bindings["fixture_sha256"] = fixture_sha
    requested = report.get("requested_rounds")
    rounds = report.get("sequential_rounds")
    _require(type(requested) is int and 1 <= requested <= 100, "REQUESTED_ROUNDS_INVALID")
    _require(isinstance(rounds, list) and len(rounds) <= requested, "ROUND_RESULTS_INVALID")
    observed_rounds = [row.get("round") for row in rounds if isinstance(row, dict)]
    _require(len(observed_rounds) == len(rounds) and observed_rounds == list(range(1, len(rounds) + 1)),
             "ROUND_SEQUENCE_INVALID")
    _require(evidence.get("requested_rounds") == requested and evidence.get("trace_mode") == report.get("trace_mode"),
             "DUPLICATE_REPORT_BINDING_MISMATCH")

    error = report.get("error")
    if error is not None and not isinstance(error, str):
        raise AssessmentRefused("REPORT_ERROR_INVALID")
    round_pressure = []
    helper_sample_vmsize_bytes = []
    all_pressure_samples = []
    for row in rounds:
        worker = row.get("worker_before_runtime_done") or {}
        overlap = row.get("simultaneous_pressure_overlap") or {}
        identity = overlap.get("helper_target_identity") or {}
        raw_samples = overlap.get("helper_vm_samples_during_held_put")
        samples = raw_samples if isinstance(raw_samples, list) else []
        samples_well_formed = all(isinstance(sample, dict) for sample in samples)
        helper_pid = overlap.get("helper_pid")
        sample_pids = {sample.get("pid") for sample in samples if isinstance(sample, dict)}
        sample_start_ticks = {sample.get("start_ticks") for sample in samples if isinstance(sample, dict)}
        sample_nspids = {tuple(sample.get("nspid_hierarchy", [])) for sample in samples if isinstance(sample, dict)}
        vmsizes = [sample.get("vmsize_kib") * 1024 for sample in samples
                   if isinstance(sample, dict) and type(sample.get("vmsize_kib")) is int]
        helper_sample_vmsize_bytes.extend(vmsizes)
        all_pressure_samples.extend(samples)
        checks = {
            "round_overlap_verified": overlap.get("verified") is True,
            "at_least_three_samples": len(samples) >= 3 and samples_well_formed,
            "response_hold_at_least_400ms": type(overlap.get("s3_response_hold_ns")) is int and overlap["s3_response_hold_ns"] >= 400_000_000,
            "sample_pid_matches_helper": bool(samples) and identity.get("host_pid", helper_pid) == helper_pid and sample_pids == {helper_pid},
            "sample_start_ticks_stable": bool(samples) and len(sample_start_ticks) == 1 and identity.get("start_ticks") in sample_start_ticks,
            "sample_nspid_stable": bool(samples) and sample_nspids == {tuple(identity.get("nspid_hierarchy", []))} and bool(identity.get("nspid_hierarchy")),
            "all_samples_within_40mib_vmsize": bool(samples) and samples_well_formed and all(
                sample.get("within_40_mib_vmsize") is True and type(sample.get("vmsize_kib")) is int and sample["vmsize_kib"] <= 40 * 1024
                for sample in samples),
            "canonical_helper_executable": identity.get("exe") == "/opt/granular-telemetry/telemetry-extension",
            "worker_pressure_bytes_exactly_10mib": worker.get("pressure_bytes") == 10 * 1024 * 1024,
            "worker_heap_capacity_exactly_16mib": type((worker.get("heap") or {}).get("capacity_bytes")) is int and
                worker["heap"]["capacity_bytes"] == 16 * 1024 * 1024,
            "worker_heap_peak_within_16mib": type((worker.get("heap") or {}).get("charged_peak_bytes")) is int and
                12 * 1024 * 1024 <= worker["heap"]["charged_peak_bytes"] <= 16 * 1024 * 1024,
            "worker_peak_within_capacity": type(overlap.get("worker_charged_peak_bytes_at_hold")) is int and
                type(overlap.get("worker_capacity_bytes")) is int and
                overlap.get("worker_capacity_bytes") == 16 * 1024 * 1024 and
                12 * 1024 * 1024 <= overlap["worker_charged_peak_bytes_at_hold"] <= 16 * 1024 * 1024 and
                overlap["worker_charged_peak_bytes_at_hold"] <=
                    (worker.get("heap") or {}).get("charged_peak_bytes", -1),
        }
        round_pressure.append({"round": row.get("round"), "checks": checks, "passed": all(checks.values()),
                               "sample_count": len(samples), "response_hold_ns": overlap.get("s3_response_hold_ns")})
    pressure_checks_pass = bool(round_pressure) and all(item["passed"] for item in round_pressure)
    pressure_pass = pressure_checks_pass and len(round_pressure) == requested
    pacing_rows = [row.get("runtime_done_pacing") for row in rounds if isinstance(row, dict)]
    warm_pacing_required = requested > 1 and report.get("fresh_process") is False and report.get("fault_case") is None
    pacing_valid = (
        len(pacing_rows) == len(rounds) and len(rounds) == requested and
        all(isinstance(p, dict) and p.get("required") is True and
            p.get("minimum_elapsed_seconds", 0) >= 13.0 and
            p.get("minimum_met_before_runtime_done") is True and
            p.get("elapsed_after_wait_seconds", 0) >= 13.0 and
            p.get("elapsed_after_platform_runtime_done_send_seconds", 0) >= 13.0
            for p in pacing_rows)
    )
    if not warm_pacing_required:
        pacing_status = "NOT_REQUIRED_FOR_SCENARIO"
    elif pacing_valid:
        pacing_status = "COMPLETE"
    elif not pacing_rows or all(p is None for p in pacing_rows):
        pacing_status = "NOT_ATTESTED"
    else:
        pacing_status = "INCOMPLETE_OR_FAILED"
    pacing = {"status": pacing_status,
              "required": warm_pacing_required,
              "required_minimum_seconds_per_warm_round": 13.0 if warm_pacing_required else 0.0,
              "requested_rounds": requested, "observed_rounds": len(rounds),
              "round_attestations": pacing_rows}

    helper_memory = _helper_memory_caps(report)
    sink_fault = None
    if report.get("fixture_sha256") in {CURRENT_V4_FIXTURE, FAULTFIX_V1_FIXTURE} and report.get("fault_case") == "collector_sink_failure":
        sink_fault = _verify_sink_failure(report, scenario_id, rounds, requested)
    worker_rounds = [row.get("worker_before_runtime_done", {}) for row in rounds]
    runtime_limits = {
        "worker_heap_capacity_bytes": sorted({w.get("heap", {}).get("capacity_bytes") for w in worker_rounds if w.get("heap")}),
        "telemetry_arena_capacity_bytes": sorted({w.get("trace_index_before_runtime_done", {}).get("telemetry_arena_capacity_bytes") for w in rounds if w.get("trace_index_before_runtime_done")}),
        "remote_producer_arena_bytes": sorted({w.get("trace_index_before_runtime_done", {}).get("remote_producer_arena_bytes") for w in rounds if w.get("trace_index_before_runtime_done")}),
        "pressure_payload_bytes": sorted({w.get("pressure_bytes") for w in worker_rounds if w.get("pressure_bytes") is not None}),
        "max_sampled_helper_virtual_bytes": max(helper_sample_vmsize_bytes) if helper_sample_vmsize_bytes else None,
        "helper_vm_limit_check": (bool(round_pressure) and all(item["checks"]["all_samples_within_40mib_vmsize"] for item in round_pressure)),
        "helper_vm_limit_status": ("NOT_SAMPLED_NO_GATED_PUT" if sink_fault is not None else
                                   "SAMPLED" if round_pressure else "NOT_ATTESTED"),
        "helper_rlimit_and_allocator_cap_check": helper_memory["passed"],
        "helper_memory_cap_evidence": helper_memory,
    }
    resource_caps = _resource_contract()
    execution_pass = (
        guest_exit == 0 and container_exit == 0 and runner.get("passed") is True and
        report.get("complete") is True and error is None and len(rounds) == requested and
        matrix.get("passed_count") == 1 and (pressure_pass or sink_fault is not None) and
        helper_memory["passed"] and workload_marker.is_file() and
        (not warm_pacing_required or pacing_valid)
    )
    failure_reasons = []
    if guest_exit != 0: failure_reasons.append("GUEST_EXIT_NONZERO")
    if container_exit != 0: failure_reasons.append("CONTAINER_EXIT_NONZERO")
    if runner.get("passed") is not True: failure_reasons.append("SCENARIO_RUNNER_FAILED")
    if report.get("complete") is not True: failure_reasons.append("FIXTURE_REPORT_INCOMPLETE")
    if error: failure_reasons.append("FIXTURE_ERROR_PRESENT")
    if len(rounds) != requested: failure_reasons.append("REQUESTED_ROUNDS_NOT_COMPLETED")
    if not pressure_pass and sink_fault is None: failure_reasons.append("PRESSURE_OVERLAP_CHECKS_INCOMPLETE")
    if warm_pacing_required and not pacing_valid: failure_reasons.append("WARM_ROUND_PACING_INCOMPLETE")
    if not helper_memory["passed"]: failure_reasons.append("HELPER_MEMORY_CAP_EVIDENCE_INCOMPLETE")
    status = "PASSED_DIAGNOSTIC_ONLY" if execution_pass else "FAILED_DIAGNOSTIC_ONLY"
    return {
        "schema_version": 1,
        "status": status,
        "assessment_scope": "offline single-output diagnostic; synthetic fixture is never main admission",
        "main_admission": False,
        "output_directory": str(root),
        "artifact_inventory": {k: v for k, v in inventory.items() if k != "verified_files"},
        "terminal_outcomes": {
            "guest_exit_code": guest_exit, "container_exit_code": container_exit,
            "guest_receipt_status": guest.get("status"), "container_started": guest.get("container_started"),
            "workload_started": marker_started, "output_copy_status": copy_status.get("results_copy_status"),
            "runner_exit_code": runner.get("exit_code"), "runner_passed": runner.get("passed"),
            "matrix_status": matrix.get("status"), "matrix_passed_count": matrix.get("passed_count"),
            "host_action": None, "host_assessment_sidecar_used": False,
        },
        "scenario": {"id": scenario_id, "trace_mode": report.get("trace_mode"),
                     "fresh_process": report.get("fresh_process"), "requested_rounds": requested,
                     "actual_rounds": len(rounds), "round_sequence": observed_rounds},
        "error": error,
        "pressure": {"status": ("NOT_APPLICABLE_VERIFIED_COLLECTOR_SINK_FAILURE" if sink_fault is not None else
                                  "COMPLETE_ALL_REQUESTED_ROUNDS" if pressure_pass else
                                  "PASS_FOR_RECORDED_ROUND(S)" if pressure_checks_pass else "INCOMPLETE_OR_FAILED"),
                     "rounds": round_pressure, "recorded_round_count": len(round_pressure),
                     "sample_count": len(all_pressure_samples)},
        "fault_assessment": sink_fault,
        "pacing": pacing,
        "resource_caps": resource_caps,
        "runtime_limits_observed": runtime_limits,
        "fixture_build_bindings": bindings,
        "failure_reasons": failure_reasons,
        "qualification_state": "DIAGNOSTIC_ONLY_NOT_QUALIFICATION",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output_directory", type=Path)
    args = parser.parse_args()
    try:
        result = assess(args.output_directory)
    except AssessmentRefused as exc:
        print(json.dumps({"status": "ASSESSMENT_REFUSED", "reason": str(exc),
                          "main_admission": False}, sort_keys=True))
        return 2
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
