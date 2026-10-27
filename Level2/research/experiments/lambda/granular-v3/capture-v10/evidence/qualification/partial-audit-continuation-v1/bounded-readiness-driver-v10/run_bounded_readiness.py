#!/usr/bin/env python3
"""Supervise at most one reviewed readiness batches; never advance other blocks.

This is an explicit ``--apply`` driver. Each readiness CLI call is individually
recorded, DNS-wrapped, bounded to two queries, settled and audited before the
next batch. A failed or ineligible attempt stops the driver. It never starts a
platform, stress, main, or reserve block.
"""
from __future__ import annotations

import argparse
import fcntl
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import uuid

SOURCE_FREEZE_SHA256 = "bf7c78815a37e115bbedc0e4fcdcd6f24dbbe5765788024dce50cfa57202d1c3"
BUILD_MANIFEST_SHA256 = "8477bc91b3273d51cb53e59d1f54ce8ea4ea0fda4eddc2064b85773f846db283"
QUALIFICATION_SHA256 = "b182e10d3c58dca4109062d92820a5a7df91d9e2f7ff6061a6b67dbd242c0b79"
STOP_REQUEST_SHA256 = "05952a787ddab1725009b7151061d1daa1e18d3c41f631e8cf1cd362d333cb33"
BASE_RESUME = "evidence/qualification/partial-audit-continuation-v1/readiness-resume-v2/prepare_bounded_resume.py"
BASE_RESUME_SHA256 = "b3e13df860ba3e69d673d28bad88653afb7443bb55e4542250c114fd2e7ef79e"
DNS_ADAPTER = "evidence/qualification/controller-network-dns-v1/dns_retry_adapter.py"
DNS_ADAPTER_SHA256 = "d9f6a69926690831cfa13725e0d3faa594aed24b915c0b8c4e099bbef2f5c22d"
RECONCILER = "evidence/qualification/stop-resume-current-auditor-v9/readiness-sweep-v1/reconcile_terminal_sessions.py"
RECONCILER_SHA256 = "75fc2b975fe3cc0c48c4ce8cbf65070ff0e02b4e599d2fae995c88ae257ce928"
AUTO_TERMINAL_AUDITOR = "evidence/qualification/partial-audit-continuation-v1/auto-terminal-readiness-v2/audit_auto_terminal_sessions.py"
AUTO_TERMINAL_AUDITOR_SHA256 = "b51ba97f74feae8fdc7d680417a000d5a70b7addfe35f9a44c2228ed01a47442"
AUTO_TERMINAL_INTEGRATION = "evidence/qualification/partial-audit-continuation-v1/bounded-readiness-driver-v10/bounded_readiness_v10_integration.py"
AUTO_TERMINAL_INTEGRATION_SHA256 = "a787bc045abf5024c5c4742ae539642394982aef5c932cc6e0d8f42dd538cfbb"
ADMISSION = "evidence/qualification/in-region-archive-auditor-v1/deploy-stage-v1/admission.py"
ADMISSION_SHA256 = "225d5578a6702f71eda5d2a532db1f81bd20fcdfd3e57a108741d1362b7d5e1f"
CAMPAIGN_SHA256 = "4c079b41567c239d14dfeee5f6ea6cfebd042d463622e20758d3664452321fe1"
CONTROLLER_SHA256 = "848ed0823887cc01799d8091b61b404d24ac5d997205b966bd12d3025a4af912"
ARCHIVE_CLIENT_SHA256 = "ab38188d57cefe120e9b5a9b47fd3f8af6d33b8fe0bdb04d75d9f6aa9ea453ee"
AUDITOR_BINDING_SHA256 = "7a77b389f8dce2522ba6285fe997ba22d0cb12cfc272e7404fd0da2f6c2147ff"
AUDITOR_PACKAGE_SHA256 = "d4565f00e98f95e80cab5c7cbe627030cdeaed3bf60ebbc579bfa2a0958c0639"
AUDITOR_SOURCE_SHA256 = "c5e7cb117f1f19e789f8fa94a49e8387a17dc38e470b47f9fb6ff593ad9ec228"
AUDITOR_SESSION_SOURCE_SHA256 = "dd4127d611fdcbea4e9e8f45a99d0f279fd80c49580958b09a1b29f083a01e06"
AUDITOR_DEPLOYMENT_CONFIG_SHA256 = "f9c092616c98f6b23014705e7e936595a0bb7d1eafd03f8d42c3e826a1509416"
AUDITOR_SOURCE_MANIFEST_SHA256 = "f93ffec75dcac50e21e5270aea247e027579cc24ed9823c67266e1e30ee419b6"
ANALYSIS_LEDGER_RELATIVE = "evidence/qualification/in-region-archive-auditor-v1/deploy-stage-v1/analysis-ledger.jsonl"
DRIVER_EVIDENCE_ROOT = "evidence/qualification/partial-audit-continuation-v1/bounded-readiness-driver-v10"
START = {'accepted_attempts': 38, 'auditor_session_dispatches': 19, 'auditor_session_outcomes': 19, 'global_dispatches': 785, 'local_readiness_dispatches': 48, 'local_readiness_outcomes': 48, 'shared_readiness_dispatches': 149}
GATE_RECORD_SHA256 = {
    "inputs": "6357ecbab21c1ad9b7b2d6507d1c9bbe684a98c6beffb33d439d92da0f1aa6f4",
    "input-heads": "fdce114802e5867263fe036236bcf0fd5b3790539177a594897eea38b3e6eb43",
    "forecast": "540ca79559bc33aaae5b3660aa395acdfb953033a63a026bcc41b0374206dc1d"
}
GATE_RECEIPT_SHA256 = {
    "inputs": "ffb4945ddc0d639a4119fe3025ffc6b54c95c5c667cd0c69a61388bec4084a52",
    "input-heads": "0447331c122ff6cc1ec7738c691e1fef78e8045391ab4f8cb551d3b682dc6bee",
    "forecast": "527da0e42616c06a97f21a2e903f238eb2fc7104904660b07476c75aebe404c3"
}
RECOVERED_BATCH_AUDIT = "evidence/qualification/action-attribution-recovery-v1/accepted-batch-audit/audit-terminal.json"
RECOVERED_BATCH_AUDIT_SHA256 = "bc1bc52bc8d82eb4441cd1dac974797320e97373eae116fd3133753c28368e5d"
RECOVERED_SESSION_ID = "ae812e30-e50a-489e-a9c7-8c71a257f80f"
RECOVERED_QUERY_IDS = {"adace5ad-5727-4ffc-81ef-85443f0fe1e9", "b8731b38-cc9b-4662-9518-9b2c3f368d0c"}
RECOVERED_SESSION_EVIDENCE = "evidence/qualification/stop-resume-current-auditor-v9/readiness-sweep-v1/session-reconciliation/b9e9a0975a5c45e490c5858491b1d976/ae812e30-e50a-489e-a9c7-8c71a257f80f/terminal-evidence.json"
RECOVERED_SESSION_EVIDENCE_SHA256 = "3a3a11de766ef150ad3a4a44af306a5082f7366f0b8563b46ad2caaae69c7de2"
V7_ACCEPTED_BATCH_PROOF = "evidence/qualification/json-stream-recovery-v1/accepted-batch-audit/audit-terminal.json"
V7_ACCEPTED_BATCH_PROOF_SHA256 = "f94cb6492ab78a875b3645f72256d86c7f6741dfcd63efef8d108c84da971594"
V8_ACCEPTED_BATCH_PROOF = "evidence/qualification/auditor-profile-routing-v1/accepted-batch-audit/audit-terminal.json"
V8_ACCEPTED_BATCH_PROOF_SHA256 = "60e7380aea09afe0b31bc3b51525c8a918c1508de921f3573d841c13f6b34709"
V10_CONTINUATION_REVIEW = 'evidence/qualification/v10-finalization-v1/prepared-final/continuation-review.json'
V10_CONTINUATION_REVIEW_SHA256 = 'c35d53a8a3e521c67679600dbfcc5809cf183dde99c33c7248a83890f5752975'
RECOVERY_WORKER_ID = "777b21a0-ee55-475d-8f53-07f8cb675e5f"
EMPTY_SESSION_ID = "9e642acd-690d-4fa0-87b8-e2546e200e53"
GLOBAL_CEILING = 15584
READINESS_ALLOCATION = 181
READINESS_CELLS = 40
REMAINING_CELLS = 2
MAX_ATTEMPTS_PER_BATCH = 2
MAX_BATCHES = 1
RETAINED_PER_CELL = 1
EXPECTED_CELL_CAPS = {
    "Q3-sf2-m10240-n1": 6,
    "Q6-sf2-m10240-n1": 4,
    "Q1-sf5-m10240-n1": 4,
}
QUALIFICATION_FLAGS = (
    "query_correct", "trace_complete", "archive_complete",
    "collector_s3_capture_complete", "platform_join_complete",
    "identity_complete", "cleanup_success", "benchmark_eligible",
)
REQUIRED_GATES = ("prepare", "references", "verify-local", "freeze-source", "build",
                  "forecast", "inputs", "input-heads", "deploy")


class DriverError(RuntimeError):
    pass


def require(condition: bool, code: str) -> None:
    if not condition:
        raise DriverError(code)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def json_bytes(value: object) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(",", ":"),
                       ensure_ascii=True, allow_nan=False) + "\n").encode("utf-8")


def load_pinned_module(root: Path, relative: str, expected_sha: str, name: str):
    path = root / relative
    require(path.is_file() and not path.is_symlink(), "PINNED_MODULE_MISSING:" + relative)
    require(sha256(path) == expected_sha, "PINNED_MODULE_HASH_CHANGED:" + relative)
    spec = importlib.util.spec_from_file_location(name, path)
    require(spec is not None and spec.loader is not None, "PINNED_MODULE_IMPORT_FAILED:" + relative)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def require_final_context_pins() -> None:
    values = (SOURCE_FREEZE_SHA256, BUILD_MANIFEST_SHA256, QUALIFICATION_SHA256,
              CONTROLLER_SHA256, ARCHIVE_CLIENT_SHA256, AUDITOR_BINDING_SHA256, RECOVERED_SESSION_EVIDENCE_SHA256, V7_ACCEPTED_BATCH_PROOF_SHA256, V8_ACCEPTED_BATCH_PROOF_SHA256,
              *GATE_RECORD_SHA256.values(), *GATE_RECEIPT_SHA256.values(), V10_CONTINUATION_REVIEW_SHA256)
    require(all(isinstance(value, str) and len(value) == 64
                and all(c in "0123456789abcdef" for c in value) for value in values),
            "FINAL_CONTEXT_PINS_PENDING_ROOT_REVIEW")
    require_final_baseline_pins()


def require_final_baseline_pins():
    require(all(type(value) is int and value >= 0 for value in START.values()), "FINAL_BASELINE_COUNTERS_PENDING_ROOT_REVIEW")
    require(START["local_readiness_dispatches"] == START["local_readiness_outcomes"] and START["auditor_session_dispatches"] == START["auditor_session_outcomes"] and START["accepted_attempts"] + REMAINING_CELLS == READINESS_CELLS, "FINAL_BASELINE_NOT_SETTLED_OR_NOT_TWO_CELLS_REMAINING")


def validate_baseline(actual: dict) -> None:
    for key, expected in START.items():
        require(actual.get(key) == expected, "READINESS_START_BASELINE_CHANGED:" + key)
    require(actual.get("attempt_ceiling") == GLOBAL_CEILING, "GLOBAL_CEILING_CHANGED")
    require(actual.get("readiness_allocation") == READINESS_ALLOCATION, "READINESS_ALLOCATION_CHANGED")


def expected_counters(batch_receipts: list[dict]) -> dict:
    """Derive expected counts only from the pinned start and verified batch deltas."""
    queries = 0
    sessions = 0
    accepted = 0
    for index, receipt in enumerate(batch_receipts, 1):
        require(receipt.get("batch") == index and receipt.get("status") == "BATCH_VERIFIED_SUCCESS",
                "BATCH_HISTORY_NOT_CONTIGUOUS_OR_VERIFIED")
        query_count = receipt.get("verified_query_count")
        session_count = receipt.get("verified_session_count")
        eligible_count = receipt.get("verified_eligible_count")
        require(type(query_count) is int and 1 <= query_count <= MAX_ATTEMPTS_PER_BATCH,
                "BATCH_QUERY_DELTA_INVALID")
        require(type(session_count) is int and session_count >= 1,
                "BATCH_SESSION_DELTA_INVALID")
        require(eligible_count == query_count, "BATCH_DID_NOT_PROGRESS_ALL_QUERIES")
        queries += query_count
        sessions += session_count
        accepted += eligible_count
    return {
        "global_dispatches": START["global_dispatches"] + queries + sessions,
        "shared_readiness_dispatches": START["shared_readiness_dispatches"] + queries,
        "local_readiness_dispatches": START["local_readiness_dispatches"] + queries,
        "local_readiness_outcomes": START["local_readiness_outcomes"] + queries,
        "auditor_session_dispatches": START["auditor_session_dispatches"] + sessions,
        "auditor_session_outcomes": START["auditor_session_outcomes"] + sessions,
        "accepted_attempts": START["accepted_attempts"] + accepted,
        "query_delta": queries,
        "session_delta": sessions,
        "accepted_delta": accepted,
    }


def select_success_cells(order: list[dict], states: dict, limit: int) -> list[str]:
    """Simulate successful readiness retention to choose at most two distinct cells."""
    require(1 <= limit <= MAX_ATTEMPTS_PER_BATCH, "BATCH_LIMIT_MUST_BE_1_OR_2")
    result = []
    for cell in order:
        state = states[cell["cell_id"]]
        require(not state.pending, "PENDING_READINESS_ATTEMPT_PRESENT")
    for cell in order:
        state = states[cell["cell_id"]]
        if state.complete:
            continue
        if not state.can_dispatch():
            continue
        require(state.definition.get("conditioning") == 0
                and state.definition.get("retained") == RETAINED_PER_CELL,
                "READINESS_SUCCESS_CELL_SIMULATION_ASSUMPTION_CHANGED")
        result.append(cell["cell_id"])
        if len(result) == limit:
            break
    require(bool(result) and len(result) == len(set(result)), "NO_DISTINCT_INCOMPLETE_CELLS")
    return result


def validate_success_outcomes(dispatches: list[dict], outcomes: list[dict], planned_cells: list[str]) -> None:
    dispatch_by_id = {row.get("attempt_id"): row for row in dispatches}
    outcome_by_id = {row.get("attempt_id"): row for row in outcomes}
    require(len(dispatches) == len(outcomes) and 1 <= len(dispatches) <= MAX_ATTEMPTS_PER_BATCH,
            "BATCH_DISPATCH_OUTCOME_COUNT_INVALID")
    require(len(dispatch_by_id) == len(dispatches) and set(dispatch_by_id) == set(outcome_by_id),
            "BATCH_PENDING_OR_ORPHAN_ATTEMPT")
    observed_cells = []
    for attempt_id, outcome in outcome_by_id.items():
        dispatch = dispatch_by_id[attempt_id]
        require(dispatch.get("block") == "readiness" and outcome.get("block") == "readiness",
                "BATCH_CROSSED_READINESS_SCOPE")
        require(dispatch.get("cell_id") == outcome.get("cell_id")
                and dispatch.get("cell_id") in planned_cells, "BATCH_CELL_NOT_IN_REVIEWED_PLAN")
        observed_cells.append(dispatch["cell_id"])
        qualification = outcome.get("qualification") or {}
        require(all(qualification.get(flag) is True for flag in QUALIFICATION_FLAGS)
                and qualification.get("qualification_errors") == [],
                "BATCH_OUTCOME_NOT_FULLY_ELIGIBLE")
        observation = outcome.get("observation") or {}
        require(observation.get("query_success") is True
                and observation.get("correctness_success") is True,
                "BATCH_QUERY_OR_CORRECTNESS_FAILED")
    require(len(observed_cells) == len(set(observed_cells))
            and observed_cells == planned_cells[:len(observed_cells)],
            "BATCH_DID_NOT_COMPLETE_REVIEWED_DISTINCT_CELLS")


def _rooted_regular_file(root: Path, relative: str | Path, error_code: str) -> Path:
    root = Path(root).resolve()
    rel = Path(relative)
    require(not rel.is_absolute() and ".." not in rel.parts, error_code)
    candidate = root / rel
    cursor = root
    for part in rel.parts:
        cursor = cursor / part
        require(not cursor.is_symlink(), error_code)
    resolved = candidate.resolve(strict=True)
    require(resolved.is_relative_to(root) and resolved.is_file(), error_code)
    return resolved


def _read_bound_json(root, relative, expected_sha):
    path = _rooted_regular_file(root, relative, "V10_BOUND_PROOF_PATH_INVALID")
    require(sha256(path) == expected_sha, "V10_BOUND_PROOF_HASH_CHANGED")
    value = json.loads(path.read_bytes())
    require(isinstance(value, dict), "V10_BOUND_PROOF_NOT_OBJECT")
    return value


def _v10_binding(root):
    value = _read_bound_json(root, "python/archive_auditor_binding.json", AUDITOR_BINDING_SHA256)
    binding = value.get("binding")
    require(isinstance(binding, dict), "V10_AUDITOR_BINDING_MISSING")
    return binding


def _v10_fullget_json(root, proof, binding, expected_key):
    relative = Path(proof.get("path", ""))
    require(not any("reserve" in part.lower() or "confirmation" in part.lower() for part in relative.parts), "V10_FULLGET_PROTECTED_PATH_REFUSED")
    require(proof.get("verification") == "DOWNLOADED_FULL_OBJECT_SHA256" and proof.get("bucket") == binding["bucket"] and proof.get("key") == expected_key and type(proof.get("bytes")) is int and proof["bytes"] > 0, "V10_FULLGET_IDENTITY_OR_COVERAGE_INVALID")
    return _json_from_fullget_proof(root, proof)


def validate_worker_recovery_audit(root, controller, analysis_rows, report):
    if report.get("status") == "ROOT_RECONCILED_CLOSED_SUCCESS":
        sid = report.get("session_id")
        ds = [r for r in analysis_rows if r.get("record_type") == "DISPATCH" and r.get("attempt_id") == sid]
        ts = [r for r in analysis_rows if r.get("record_type") == "OUTCOME" and (r.get("session_id") or r.get("attempt_id")) == sid]
        require(len(ds) == len(ts) == 1, "V10_RECONCILED_SESSION_NOT_UNIQUELY_SETTLED")
        original = validate_terminal_proofs(root, ts[0])
        require(original == report, "V10_RECONCILED_EVIDENCE_NOT_ORIGINAL_TERMINAL")
        query_ids = [ref.get("attempt_id") for ref in original["job_refs"]]
        require(1 <= len(query_ids) <= 2 and len(set(query_ids)) == len(query_ids) and RECOVERY_WORKER_ID in query_ids, "V10_RECONCILED_QUERY_SCOPE_INVALID")
        rows = controller.read_records(controller.ledger_path(root, "readiness"))
        by_dispatch = {r["attempt_id"]: r for r in rows if r.get("record_type") == "DISPATCH"}
        by_outcome = {r["attempt_id"]: r for r in rows if r.get("record_type") == "OUTCOME"}
        for aid in query_ids:
            require(aid in by_dispatch and aid in by_outcome, "V10_RECONCILED_QUERY_RECORD_MISSING")
            validate_success_outcomes([by_dispatch[aid]], [by_outcome[aid]], [by_dispatch[aid]["cell_id"]])
        referenced = validate_nonreserve_session(root, ds[0], ts[0], original, sid, set(query_ids))
        require(referenced == set(query_ids), "V10_RECONCILED_QUERY_COVERAGE_INVALID")
        require(not (Path(root) / "evidence/raw/reserve.jsonl").exists(), "V10_RESERVE_PHASE_ALREADY_EXISTS_STOP_BEFORE_REGISTRY_READ")
        registry = _rooted_regular_file(root, "evidence/qualification/in-region-archive-auditor/job-registry.jsonl", "V10_REGISTRY_MISSING")
        assigned = sorted([r for r in controller.read_records(registry) if r.get("session_id") == sid], key=lambda row: row.get("job_number", -1))
        require(len(assigned) == len(original["job_refs"]) and [r.get("job_number") for r in assigned] == list(range(len(assigned))), "V10_RECONCILED_JOB_REGISTRY_COVERAGE_CHANGED")
        for assignment, ref in zip(assigned, original["job_refs"]):
            job = _json_from_fullget_proof(root, next(proof for proof in ref["objects"] if "/jobs/" in proof["key"]))
            raw_manifest = json.dumps(job["manifest"], sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
            require(assignment.get("charge") == "CONSUMED_NO_REFUND" and assignment.get("attempt_id") == ref["attempt_id"] and assignment.get("manifest_sha256") == hashlib.sha256(raw_manifest).hexdigest(), "V10_RECONCILED_JOB_REGISTRY_BINDING_CHANGED")
        return
    require(report.get("status") == "AUTO_TERMINAL_SESSIONS_AUDITED" and report.get("audit_client_sha256") == ARCHIVE_CLIENT_SHA256 and all(report.get(k) == 0 and type(report.get(k)) is int for k in ("worker_invocations", "lambda_invocations", "ledger_writes_performed")), "V10_WORKER_RECOVERY_NOT_MACHINE_AUDITED")
    query_ids = report.get("query_ids"); session_ids = report.get("session_ids"); items = report.get("sessions")
    require(isinstance(query_ids, list) and 1 <= len(query_ids) <= 2 and len(set(query_ids)) == len(query_ids) and RECOVERY_WORKER_ID in query_ids and isinstance(session_ids, list) and 1 <= len(session_ids) <= 2 and len(set(session_ids)) == len(session_ids) and isinstance(items, list) and len(items) == len(session_ids) and {item.get("session_id") for item in items} == set(session_ids), "V10_WORKER_RECOVERY_AUDIT_SCOPE_INVALID")
    rows = controller.read_records(controller.ledger_path(root, "readiness"))
    dispatches = [row for row in rows if row.get("record_type") == "DISPATCH" and row.get("attempt_id") in query_ids]
    outcomes = [row for row in rows if row.get("record_type") == "OUTCOME" and row.get("attempt_id") in query_ids]
    require(len(dispatches) == len(outcomes) == len(query_ids), "V10_RECOVERY_QUERY_RECORDS_MISSING")
    # Validate each independently; report ordering need not be the dispatch order.
    by_outcome = {row["attempt_id"]: row for row in outcomes}
    for row in dispatches: validate_success_outcomes([row], [by_outcome[row["attempt_id"]]], [row["cell_id"]])
    require(not (Path(root) / "evidence/raw/reserve.jsonl").exists(), "V10_RESERVE_PHASE_ALREADY_EXISTS_STOP_BEFORE_REGISTRY_READ")
    registry = _rooted_regular_file(root, "evidence/qualification/in-region-archive-auditor/job-registry.jsonl", "V10_REGISTRY_MISSING")
    assignments = controller.read_records(registry)
    binding = _v10_binding(root); covered = set()
    for item in items:
        sid = item["session_id"]
        ds = [r for r in analysis_rows if r.get("record_type") == "DISPATCH" and r.get("attempt_id") == sid]
        ts = [r for r in analysis_rows if r.get("record_type") == "OUTCOME" and (r.get("session_id") or r.get("attempt_id")) == sid]
        require(len(ds) == len(ts) == 1, "V10_RECOVERY_SESSION_NOT_UNIQUELY_SETTLED")
        saved = _read_bound_json(root, item["proof_path"], item["proof_sha256"])
        require(saved.get("status") == "AUTO_TERMINAL_SESSION_AUDITED" and saved.get("session_id") == sid and saved.get("query_ids") == item.get("query_ids") and all(saved.get(k) == 0 and type(saved.get(k)) is int for k in ("worker_invocations", "lambda_invocations", "ledger_writes_performed")), "V10_RECOVERY_SESSION_PROOF_INVALID")
        material = saved.get("compatibility_validation_material")
        require(isinstance(material, dict) and material == item.get("compatibility_validation_material") and saved.get("objects") == [*material.get("objects", []), material.get("close_full_get")], "V10_RECOVERY_COMPATIBILITY_BINDING_CHANGED")
        referenced = validate_nonreserve_session(root, ds[0], ts[0], material, sid, set(query_ids))
        assigned = sorted([row for row in assignments if row.get("session_id") == sid], key=lambda row: row.get("job_number", -1))
        require(len(assigned) == len(material["job_refs"]) and [row.get("job_number") for row in assigned] == list(range(len(assigned))), "V10_RECOVERY_JOB_REGISTRY_COVERAGE_CHANGED")
        for assignment, ref in zip(assigned, material["job_refs"]):
            job_proof = next(proof for proof in ref["objects"] if "/jobs/" in proof["key"])
            job = _json_from_fullget_proof(root, job_proof)
            raw_manifest = json.dumps(job["manifest"], sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
            require(assignment.get("charge") == "CONSUMED_NO_REFUND" and assignment.get("attempt_id") == ref["attempt_id"] and assignment.get("manifest_sha256") == hashlib.sha256(raw_manifest).hexdigest(), "V10_RECOVERY_JOB_REGISTRY_BINDING_CHANGED")
        require(not covered & referenced and set(saved["query_ids"]) == referenced, "V10_RECOVERY_QUERY_DUPLICATE_OR_PROOF_MISMATCH")
        prefix = binding["session_prefix"].rstrip("/") + "/" + sid
        close = _v10_fullget_json(root, material["close_full_get"], binding, prefix + "/CLOSE.json")
        require(close.get("schema_version") == 1 and close.get("session_id") == sid and close.get("next_job_number") == material.get("jobs_succeeded"), "V10_RECOVERY_CLOSE_COUNTS_INVALID")
        for proof in material["objects"]:
            require(proof.get("verification") == "DOWNLOADED_FULL_OBJECT_SHA256" and proof.get("bucket") == binding["bucket"] and proof.get("key", "").startswith(prefix + "/"), "V10_RECOVERY_FULLGET_SOURCE_INVALID")
        covered.update(referenced)
    require(covered == set(query_ids), "V10_RECOVERY_AUDIT_COVERAGE_INCOMPLETE")


def validate_empty_session_audit(root, controller, report, empty_terminal, empty_metadata):
    require(report.get("schema_version") == 1 and report.get("status") == "ZERO_JOB_SESSION_FULLGET_AUDITED" and report.get("session_id") == EMPTY_SESSION_ID and report.get("query_ids") == [] and report.get("job_assignment_count") == 0 and type(report.get("job_assignment_count")) is int and all(report.get(k) == 0 and type(report.get(k)) is int for k in ("worker_invocations", "lambda_invocations", "ledger_writes_performed")), "V10_EMPTY_SESSION_NOT_MACHINE_AUDITED")
    objects = report.get("objects"); require(isinstance(objects, list) and len(objects) == 3, "V10_EMPTY_SESSION_FULLGET_SET_INCOMPLETE")
    binding = _v10_binding(root); prefix = binding["session_prefix"].rstrip("/") + "/" + EMPTY_SESSION_ID
    docs = []
    for proof, role in zip(objects, ("START", "END", "CLOSE")):
        docs.append(_v10_fullget_json(root, proof, binding, prefix + "/" + role + ".json"))
        original = empty_metadata.get(role.lower() + "_full_get") or {}
        if role == "START" and not original:
            require(report.get("original_start_full_get_available") is False, "V10_EMPTY_SESSION_START_AVAILABILITY_MISREPRESENTED")
        else:
            require(isinstance(original, dict) and bool(original) and all(proof.get(key) == original.get(key) for key in ("sha256", "bytes", "etag", "version_id")), "V10_EMPTY_SESSION_CORE_FULLGET_BINDING_CHANGED")
    start, end, close = docs
    require(all(doc.get("schema_version") == 1 and doc.get("session_id") == EMPTY_SESSION_ID for doc in docs) and start.get("auditor_source_sha256") == AUDITOR_SOURCE_SHA256 and start.get("auditor_code_sha256") == end.get("auditor_code_sha256") == AUDITOR_PACKAGE_SHA256 and start.get("session_source_sha256") == end.get("session_source_sha256") == AUDITOR_SESSION_SOURCE_SHA256 and isinstance(start.get("audit_request_id"), str) and bool(start["audit_request_id"]) and start.get("audit_request_id") == end.get("audit_request_id"), "V10_EMPTY_SESSION_SOURCE_OR_REQUEST_INVALID")
    require(end.get("status") == "CLOSED" and end.get("error_code") is None and all(type(end.get(key)) is int and end[key] == 0 for key in ("next_job_number", "jobs_succeeded", "jobs_failed")) and type(close.get("next_job_number")) is int and close["next_job_number"] == 0, "V10_EMPTY_SESSION_COUNTS_INVALID")
    require(not (Path(root) / "evidence/raw/reserve.jsonl").exists(), "V10_RESERVE_PHASE_ALREADY_EXISTS_STOP_BEFORE_REGISTRY_READ")
    registry = _rooted_regular_file(root, "evidence/qualification/in-region-archive-auditor/job-registry.jsonl", "V10_REGISTRY_MISSING")
    jobs = controller.read_records(registry)
    require(not any(row.get("session_id") == EMPTY_SESSION_ID for row in jobs), "V10_EMPTY_SESSION_HAS_ASSIGNED_JOB")


def validate_v10_continuation_review(root, controller, analysis_rows):
    require_final_baseline_pins()
    continuation = _read_bound_json(root, V10_CONTINUATION_REVIEW, V10_CONTINUATION_REVIEW_SHA256)
    require(continuation.get("schema_version") == 1 and continuation.get("status") == "ROOT_REVIEWED_V10_READINESS_BASELINE" and continuation.get("baseline") == START, "V10_CONTINUATION_REVIEW_SCHEMA_OR_BASELINE_MISMATCH")
    require(continuation.get("source_freeze_sha256") == SOURCE_FREEZE_SHA256 and continuation.get("build_manifest_sha256") == BUILD_MANIFEST_SHA256 and continuation.get("qualification_sha256") == QUALIFICATION_SHA256, "V10_CONTINUATION_CONTEXT_MISMATCH")
    worker_rows = controller.read_records(controller.ledger_path(root, "readiness"))
    worker_dispatches = [row for row in worker_rows if row.get("record_type") == "DISPATCH" and row.get("attempt_id") == RECOVERY_WORKER_ID]
    worker_outcomes = [row for row in worker_rows if row.get("record_type") == "OUTCOME" and row.get("attempt_id") == RECOVERY_WORKER_ID]
    require(len(worker_dispatches) == len(worker_outcomes) == 1, "V10_RECOVERY_WORKER_NOT_UNIQUELY_SETTLED")
    validate_success_outcomes(worker_dispatches, worker_outcomes, [worker_dispatches[0]["cell_id"]])
    require(continuation.get("recovered_worker_attempt_id") == RECOVERY_WORKER_ID and continuation.get("recovered_worker_outcome_sha256") == hashlib.sha256(json_bytes(worker_outcomes[0])).hexdigest(), "V10_RECOVERED_WORKER_OUTCOME_BINDING_CHANGED")
    empty_dispatches = [row for row in analysis_rows if row.get("record_type") == "DISPATCH" and row.get("attempt_id") == EMPTY_SESSION_ID]
    empty_outcomes = [row for row in analysis_rows if row.get("record_type") == "OUTCOME" and (row.get("session_id") or row.get("attempt_id")) == EMPTY_SESSION_ID]
    require(len(empty_dispatches) == len(empty_outcomes) == 1 and empty_outcomes[0].get("terminal_status") == "COMPLETED", "V10_EMPTY_SESSION_NOT_UNIQUELY_CLOSED")
    empty_terminal = empty_outcomes[0]
    require(continuation.get("empty_auditor_session_id") == EMPTY_SESSION_ID and continuation.get("empty_session_terminal_sha256") == hashlib.sha256(json_bytes(empty_terminal)).hexdigest(), "V10_EMPTY_SESSION_TERMINAL_BINDING_CHANGED")
    empty = _read_bound_json(root, empty_terminal["evidence_path"], empty_terminal["evidence_sha256"])
    require(empty.get("session_id") == EMPTY_SESSION_ID and empty.get("session_end_status") == "CLOSED" and empty.get("session_end_closed") is True and empty.get("session_end_counts_consistent") is True and all(type(empty.get(key)) is int and empty[key] == 0 for key in ("session_verified_job_count", "session_partial_job_count", "session_end_next_job_number")), "V10_EMPTY_SESSION_PROTOCOL_NOT_ZERO_JOB_CLOSED")
    proofs = continuation.get("fullget_proofs")
    require(isinstance(proofs, list) and {item.get("purpose") for item in proofs} == {"worker_recovery", "empty_session_closure"} and len(proofs) == 2, "V10_RECOVERY_FULLGET_PROOFS_REQUIRED")
    materials = {}
    for item in proofs:
        relative = Path(item["path"])
        require(not any("reserve" in part.lower() or "confirmation" in part.lower() for part in relative.parts), "V10_RECOVERY_PROOF_SCOPE_REFUSED")
        materials[item["purpose"]] = _read_bound_json(root, str(relative), item["sha256"])
    validate_worker_recovery_audit(root, controller, analysis_rows, materials["worker_recovery"])
    validate_empty_session_audit(root, controller, materials["empty_session_closure"], empty_terminal, empty)


def validate_terminal_proofs(root: Path, terminal_record: dict) -> dict:
    evidence_relative = Path(terminal_record["evidence_path"])
    require(not evidence_relative.is_absolute() and ".." not in evidence_relative.parts,
            "AUDITOR_TERMINAL_EVIDENCE_PATH_OUTSIDE_ROOT")
    evidence_path = _rooted_regular_file(root, evidence_relative, "AUDITOR_TERMINAL_EVIDENCE_MISSING")
    require(sha256(evidence_path) == terminal_record.get("evidence_sha256"),
            "AUDITOR_TERMINAL_EVIDENCE_HASH_MISMATCH")
    evidence = json.loads(evidence_path.read_text())
    require(evidence.get("schema_version") == 1
            and evidence.get("status") == "ROOT_RECONCILED_CLOSED_SUCCESS"
            and evidence.get("terminal_status") == "COMPLETED"
            and evidence.get("worker_or_auditor_invocations_performed") == 0,
            "AUDITOR_TERMINAL_STATUS_NOT_COMPLETE")
    require(evidence.get("session_id") == terminal_record.get("session_id"),
            "AUDITOR_TERMINAL_SESSION_ID_MISMATCH")
    jobs = evidence.get("jobs_succeeded")
    refs = evidence.get("job_refs")
    proofs = evidence.get("objects")
    require(type(jobs) is int and jobs > 0
            and type(evidence.get("jobs_failed")) is int and evidence.get("jobs_failed") == 0
            and isinstance(refs, list) and len(refs) == jobs
            and isinstance(proofs, list) and len(proofs) == 2 + 2 * jobs,
            "AUDITOR_TERMINAL_FULLGET_OBJECT_SET_INCOMPLETE")
    total_bytes = sum(item.get("bytes", -1) for item in proofs if type(item.get("bytes")) is int)
    require(type(evidence.get("session_full_get_bytes")) is int
            and type(evidence.get("total_full_get_bytes")) is int
            and evidence["session_full_get_bytes"] == evidence["total_full_get_bytes"] == total_bytes
            and total_bytes > 0,
            "AUDITOR_TERMINAL_FULLGET_BYTE_TOTAL_MISMATCH")
    for proof in proofs:
        require(proof.get("verification") == "DOWNLOADED_FULL_OBJECT_SHA256"
                and isinstance(proof.get("sha256"), str)
                and type(proof.get("bytes")) is int,
                "AUDITOR_TERMINAL_OBJECT_NOT_FULLGET_VERIFIED")
        path = _rooted_regular_file(root, proof["path"], "AUDITOR_TERMINAL_OBJECT_PATH_OUTSIDE_ROOT")
        require(path.is_file()
                and path.stat().st_size == proof["bytes"]
                and sha256(path) == proof["sha256"],
                "AUDITOR_TERMINAL_LOCAL_FULLGET_BYTES_MISMATCH")
    return evidence


def _json_from_fullget_proof(root: Path, proof: dict) -> dict:
    full_path = _rooted_regular_file(root, proof["path"], "AUDITOR_BOUNDARY_OBJECT_PATH_OUTSIDE_ROOT")
    require(full_path.is_file()
            and full_path.stat().st_size == proof.get("bytes")
            and sha256(full_path) == proof.get("sha256"),
            "AUDITOR_BOUNDARY_OBJECT_FULLGET_MISMATCH")
    value = json.loads(full_path.read_text())
    require(isinstance(value, dict), "AUDITOR_BOUNDARY_OBJECT_JSON_SHAPE")
    return value


def validate_nonreserve_session(root: Path, dispatch: dict, terminal_record: dict,
                                evidence: dict, session_id: str,
                                expected_query_ids: set[str]) -> set[str]:
    """Prove ANALYSIS scope from immutable dispatch and full-GET session objects.

    The historical session DISPATCH schema has no `reserve_integrity_only`
    field. Missing that field is not evidence of an ordinary analysis session;
    START, each job wrapper/manifest/result, END, and terminal source binding
    must all prove the non-reserve ANALYSIS path explicitly.
    """
    require(dispatch.get("attempt_id") == session_id
            and dispatch.get("schema_version") == 1
            and dispatch.get("campaign_id") == "lambda-granular-v3-capture-r10"
            and dispatch.get("block") == "analysis"
            and dispatch.get("dispatch_kind") == "ARCHIVE_AUDITOR_SESSION"
            and dispatch.get("charge") == "CONSUMED_NO_REFUND"
            and dispatch.get("global_attempt_ceiling") == GLOBAL_CEILING
            and dispatch.get("package_sha256") == AUDITOR_PACKAGE_SHA256
            and dispatch.get("source_manifest_sha256") == AUDITOR_SOURCE_SHA256
            and type(dispatch.get("analysis_session_ceiling")) is int
            and isinstance(dispatch.get("source_manifest_sha256"), str)
            and isinstance(dispatch.get("package_sha256"), str),
            "AUDITOR_DISPATCH_NOT_ANALYSIS_SCOPE")
    require(dispatch.get("reserve_integrity_only") is not True,
            "RESERVE_SESSION_IN_READINESS_BATCH")
    require(terminal_record.get("record_type") == "OUTCOME"
            and terminal_record.get("session_id") == session_id
            and terminal_record.get("terminal_status") == "COMPLETED"
            and terminal_record.get("block") == dispatch.get("block") == "analysis"
            and terminal_record.get("campaign_id") == dispatch.get("campaign_id")
            and terminal_record.get("package_sha256") == dispatch.get("package_sha256")
            and terminal_record.get("published_function_version") == dispatch.get("published_function_version"),
            "AUDITOR_TERMINAL_DISPATCH_FIELDS_MISMATCH")
    require(evidence.get("session_id") == session_id
            and evidence.get("source_manifest_sha256") == dispatch.get("source_manifest_sha256"),
            "AUDITOR_TERMINAL_SOURCE_BINDING_MISMATCH")

    proofs = evidence.get("objects")
    refs = evidence.get("job_refs")
    require(isinstance(proofs, list) and isinstance(refs, list) and refs,
            "AUDITOR_SCOPE_PROOF_SET_MISSING")
    proof_by_key = {}
    for proof in proofs:
        key = proof.get("key")
        require(isinstance(key, str) and key not in proof_by_key,
                "AUDITOR_SCOPE_PROOF_KEY_MISSING_OR_DUPLICATE")
        proof_by_key[key] = proof
    start_keys = [key for key in proof_by_key if key.endswith("/START.json")]
    end_keys = [key for key in proof_by_key if key.endswith("/END.json")]
    require(len(start_keys) == len(end_keys) == 1, "AUDITOR_SCOPE_START_OR_END_PROOF_MISSING")
    start = _json_from_fullget_proof(Path(root), proof_by_key[start_keys[0]])
    end = _json_from_fullget_proof(Path(root), proof_by_key[end_keys[0]])
    require(start.get("session_id") == session_id == end.get("session_id")
            and start.get("auditor_source_sha256") == dispatch.get("source_manifest_sha256")
            and start.get("auditor_code_sha256") == dispatch.get("package_sha256")
            and start.get("auditor_source_sha256") == AUDITOR_SOURCE_SHA256
            and start.get("auditor_code_sha256") == AUDITOR_PACKAGE_SHA256
            and start.get("session_source_sha256") == AUDITOR_SESSION_SOURCE_SHA256
            and evidence.get("auditor_code_sha256") == start.get("auditor_code_sha256")
            and start.get("session_source_sha256") == evidence.get("session_source_sha256")
            and end.get("auditor_code_sha256") == start.get("auditor_code_sha256")
            and end.get("session_source_sha256") == start.get("session_source_sha256")
            and start.get("audit_request_id") == end.get("audit_request_id")
            and start.get("audit_request_id") == evidence.get("audit_request_id")
            and end.get("status") == "CLOSED"
            and type(end.get("jobs_failed")) is int and end.get("jobs_failed") == 0
            and type(end.get("jobs_succeeded")) is int
            and type(end.get("next_job_number")) is int
            and end.get("jobs_succeeded") == len(refs)
            and end.get("next_job_number") == len(refs),
            "AUDITOR_SCOPE_SESSION_CLOSE_INVALID")
    require(type(evidence.get("jobs_succeeded")) is int
            and evidence.get("jobs_succeeded") == len(refs)
            and type(evidence.get("jobs_failed")) is int and evidence.get("jobs_failed") == 0,
            "AUDITOR_SCOPE_TERMINAL_JOB_COUNTS_INVALID")
    require(type(evidence.get("session_full_get_bytes")) is int
            and evidence.get("session_full_get_bytes") == sum(p["bytes"] for p in proofs)
            and evidence.get("session_full_get_bytes") == evidence.get("total_full_get_bytes"),
            "AUDITOR_SCOPE_FULLGET_BYTE_TOTAL_MISMATCH")
    analysis_path = _rooted_regular_file(root, ANALYSIS_LEDGER_RELATIVE,
                                        "AUDITOR_SCOPE_ANALYSIS_LEDGER_PATH_INVALID")
    ledger_raw = analysis_path.read_bytes()
    analysis_hashes = _ledger_lines(analysis_path)
    require(analysis_hashes.get("DISPATCH:" + session_id) == terminal_record.get("dispatch_sha256"),
            "AUDITOR_TERMINAL_DISPATCH_HASH_MISMATCH")
    terminal_offsets = []
    offset = 0
    for line in ledger_raw.splitlines(keepends=True):
        require(line.endswith(b"\n"), "AUDITOR_SCOPE_ANALYSIS_LEDGER_TORN")
        row = json.loads(line)
        if (row.get("attempt_id") == session_id
                and row.get("record_type") in ("OUTCOME", "RESOLUTION")):
            terminal_offsets.append(offset)
        offset += len(line)
    require(len(terminal_offsets) == 1
            and hashlib.sha256(ledger_raw[:terminal_offsets[0]]).hexdigest()
                == evidence.get("analysis_ledger_sha256_before_terminal_append"),
            "AUDITOR_SCOPE_ANALYSIS_LEDGER_PREFIX_BINDING_MISMATCH")

    audit_request_ids = set()
    query_ids = set()
    job_numbers = []
    ordered_job_result_keys = []
    for ref in refs:
        attempt_id = ref.get("attempt_id")
        job_number = ref.get("job_number")
        require(isinstance(attempt_id, str) and attempt_id not in query_ids
                and type(job_number) is int,
                "AUDITOR_SCOPE_JOB_REFERENCE_INVALID")
        query_ids.add(attempt_id)
        job_numbers.append(job_number)
        remote_objects = ref.get("objects")
        require(isinstance(remote_objects, list) and len(remote_objects) == 2,
                "AUDITOR_SCOPE_JOB_RESULT_PROOFS_MISSING")
        by_suffix = {}
        for item in remote_objects:
            key = item.get("key")
            proof = proof_by_key.get(key)
            require(proof is not None and proof.get("sha256") == item.get("sha256")
                    and proof.get("bytes") == item.get("bytes") and proof == item,
                    "AUDITOR_SCOPE_JOB_PROOF_NOT_IN_FULLGET_SET")
            if isinstance(key, str) and "/jobs/" in key:
                by_suffix["job"] = proof
            elif isinstance(key, str) and "/results/" in key:
                by_suffix["result"] = proof
        require(set(by_suffix) == {"job", "result"},
                "AUDITOR_SCOPE_JOB_RESULT_PATHS_INVALID")
        job = _json_from_fullget_proof(Path(root), by_suffix["job"])
        result = _json_from_fullget_proof(Path(root), by_suffix["result"])
        manifest = job.get("manifest")
        require(job.get("mode") == "ANALYSIS"
                and result.get("mode") == "ANALYSIS"
                and isinstance(manifest, dict)
                and manifest.get("audit_mode") == "ANALYSIS"
                and manifest.get("block") == "readiness"
                and manifest.get("campaign_id") == "lambda-granular-v3-capture-r10"
                and manifest.get("attempt_id") == attempt_id,
                "AUDITOR_SCOPE_NONRESERVE_ANALYSIS_MODE_UNPROVEN")
        require(job.get("session_id") == result.get("session_id") == session_id
                and job.get("job_number") == result.get("job_number") == job_number
                and result.get("status") == "VERIFIED"
                and result.get("original_query_request_id") == manifest.get("expected_request_id"),
                "AUDITOR_SCOPE_JOB_RESULT_BINDING_INVALID")
        require(manifest.get("reserve_integrity_only") is not True
                and job.get("reserve_integrity_only") is not True
                and result.get("reserve_integrity_only") is not True,
                "RESERVE_SESSION_IN_READINESS_BATCH")
        audit_request_ids.add(result.get("audit_request_id"))
        ordered_job_result_keys.extend([by_suffix["job"]["key"], by_suffix["result"]["key"]])
        query_ledger = _rooted_regular_file(root, "evidence/raw/readiness.jsonl",
                                            "AUDITOR_SCOPE_QUERY_LEDGER_PATH_INVALID")
        query_hashes = _canonical_record_hashes(query_ledger)
        require(query_hashes.get("DISPATCH:" + attempt_id) == ref.get("query_dispatch_sha256")
                and query_hashes.get("OUTCOME:" + attempt_id) == ref.get("query_outcome_sha256"),
                "AUDITOR_SCOPE_QUERY_LEDGER_BINDING_MISMATCH")
    require(sorted(job_numbers) == list(range(len(refs))), "AUDITOR_SCOPE_JOB_NUMBERS_INVALID")
    require(query_ids.issubset(expected_query_ids), "AUDITOR_SCOPE_QUERY_SET_MISMATCH")
    require(len(audit_request_ids) == 1 and None not in audit_request_ids
            and end.get("audit_request_id") in audit_request_ids
            and start.get("audit_request_id") in audit_request_ids,
            "AUDITOR_SCOPE_AUDIT_REQUEST_BINDING_INVALID")
    require([proof.get("key") for proof in proofs]
            == [start_keys[0], *ordered_job_result_keys, end_keys[0]],
            "AUDITOR_SCOPE_FULLGET_OBJECT_ROLES_OR_ORDER_INVALID")
    return query_ids


def _read_records(controller, root: Path, block: str) -> list[dict]:
    return controller.read_records(controller.ledger_path(root, block))


def _ledger_lines(path: Path) -> dict[str, str]:
    result = {}
    if not path.exists():
        return result
    with path.open("rb") as stream:
        for line_number, line in enumerate(stream, 1):
            require(line.endswith(b"\n"), "LEDGER_TORN_RECORD:" + str(path))
            row = json.loads(line)
            attempt_id = row.get("attempt_id")
            require(isinstance(attempt_id, str), "LEDGER_ATTEMPT_ID_MISSING:" + str(path))
            if row.get("record_type") in ("DISPATCH", "OUTCOME", "RESOLUTION"):
                key = row["record_type"] + ":" + attempt_id
                require(key not in result, "DUPLICATE_LEDGER_RECORD:" + key)
                result[key] = hashlib.sha256(line).hexdigest()
    return result


def _canonical_record_hashes(path: Path) -> dict[str, str]:
    """Hash parsed ledger rows using the auditor's canonical JSON-line form."""
    path = Path(path)
    if not path.exists():
        return {}
    require(not path.is_symlink(), "CANONICAL_LEDGER_PATH_IS_SYMLINK:" + str(path))
    result = {}
    with path.open("rb") as stream:
        for line in stream:
            require(line.endswith(b"\n"), "LEDGER_TORN_RECORD:" + str(path))
            row = json.loads(line)
            if row.get("record_type") in ("DISPATCH", "OUTCOME", "RESOLUTION"):
                attempt_id = row.get("attempt_id")
                require(isinstance(attempt_id, str), "LEDGER_ATTEMPT_ID_MISSING:" + str(path))
                key = row["record_type"] + ":" + attempt_id
                require(key not in result, "DUPLICATE_LEDGER_RECORD:" + key)
                result[key] = hashlib.sha256(json_bytes(row)).hexdigest()
    return result


def snapshot_ledger_prefix(path: Path) -> dict:
    path = Path(path)
    require(not path.is_symlink(), "LEDGER_PREFIX_PATH_IS_SYMLINK:" + str(path))
    raw = path.read_bytes() if path.exists() else b""
    return {"length": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}


def verify_ledger_prefix(path: Path, snapshot: dict) -> None:
    path = Path(path)
    require(not path.is_symlink(), "LEDGER_PREFIX_PATH_IS_SYMLINK:" + str(path))
    raw = path.read_bytes() if path.exists() else b""
    length = snapshot["length"]
    require(type(length) is int and length >= 0 and len(raw) >= length,
            "LEDGER_PREFIX_TRUNCATED:" + str(path))
    require(hashlib.sha256(raw[:length]).hexdigest() == snapshot["sha256"],
            "LEDGER_PREFIX_MUTATED_OR_REORDERED:" + str(path))


def dns_log_relative(run_id: str, batch_name: str, command_id: str) -> str:
    require(batch_name.startswith("batch-") and command_id,
            "DNS_LOG_NAMESPACE_INVALID")
    return str(Path(DNS_ADAPTER).parent / "readiness-bounded-driver-v10"
               / run_id / batch_name / command_id / "dns-events.jsonl")


def driver_run_path(root: Path, run_id: str) -> Path:
    return Path(root) / DRIVER_EVIDENCE_ROOT / "runs" / run_id


def _append_event(path: Path, event: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = json_bytes(event)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    try:
        with os.fdopen(fd, "ab", closefd=False) as stream:
            fcntl.flock(stream.fileno(), fcntl.LOCK_EX)
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
            fcntl.flock(stream.fileno(), fcntl.LOCK_UN)
    finally:
        os.close(fd)


def _write_once(path: Path, raw: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())


def _json_documents(raw: bytes) -> list[dict]:
    text = raw.decode("utf-8", "replace")
    decoder = json.JSONDecoder()
    documents = []
    cursor = 0
    while cursor < len(text):
        while cursor < len(text) and text[cursor].isspace():
            cursor += 1
        if cursor == len(text):
            break
        try:
            value, end = decoder.raw_decode(text, cursor)
        except json.JSONDecodeError:
            cursor += 1
            continue
        if isinstance(value, dict):
            documents.append(value)
        cursor = end
    return documents


def explicit_zero_progress_cache_hold(stdout: bytes, new_dispatch_count: int,
                                      new_outcome_count: int) -> bool:
    if new_dispatch_count != 0 or new_outcome_count != 0:
        return False
    for document in _json_documents(stdout):
        result = document.get("result", document)
        if (isinstance(result, dict) and result.get("state") == "PAUSED_LOCAL_ARCHIVE_CACHE"
                and type(result.get("new_attempts")) is int and result["new_attempts"] == 0
                and result.get("reason") == "VERIFIED_ARCHIVE_OR_LOCAL_HEADROOM_REQUIRES_RECOVERY"
                and result.get("retry_allowed") is False):
            return True
    return False


def _strict_stdout_documents(raw: bytes) -> list[dict]:
    def pairs(items):
        value = {}
        for key, item in items:
            require(key not in value, "STDOUT_DUPLICATE_JSON_KEY")
            value[key] = item
        return value
    try:
        text = raw.decode("utf-8")
        decoder = json.JSONDecoder(object_pairs_hook=pairs)
        docs, cursor = [], 0
        while cursor < len(text):
            while cursor < len(text) and text[cursor].isspace(): cursor += 1
            if cursor == len(text): break
            value, cursor = decoder.raw_decode(text, cursor)
            require(isinstance(value, dict), "STDOUT_JSON_DOCUMENT_NOT_OBJECT")
            docs.append(value)
        return docs
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise DriverError("STDOUT_JSON_STREAM_INVALID") from error


def attribute_command_actions(root: Path, stdout: bytes, target_rel: str,
                              target_args: list[str], log_rel: str,
                              before: set[str], after: set[str], *, command_started_ns=None, command_completed_ns=None) -> tuple[list[dict], list[str]]:
    """Attribute only exact fresh receipts named in this subprocess's stdout.

    Global action directory deltas are retained as observations; concurrent
    actions never determine whether this child succeeded.
    """
    root = Path(root).resolve()
    docs = _strict_stdout_documents(stdout)
    named = [doc for doc in docs if "action_id" in doc]
    ids = [doc["action_id"] for doc in named]
    require(all(isinstance(aid, str) and len(aid) == 32
                and all(c in "0123456789abcdef" for c in aid) for aid in ids)
            and len(ids) == len(set(ids)), "STDOUT_ACTION_IDS_INVALID_OR_DUPLICATE")
    wrappers = [doc for doc in named if doc.get("operation") == "run-local-entrypoint-with-bounded-dns-retries"]
    require(len(wrappers) == 1, "EXACT_DNS_WRAPPER_STDOUT_RECEIPT_REQUIRED")
    wrapper = wrappers[0]
    target = root / target_rel
    expected_wrapper_argv = [str(root / DNS_ADAPTER), "--root", str(root),
        "--log", str(root / log_rel), "--", str(target), *target_args]
    selected = []
    def receipt(doc, expected_operation, expected_argv, *, full_envelope=False):
        aid = doc["action_id"]
        require(aid not in before and aid in after, "STDOUT_ACTION_NOT_FRESH:" + aid)
        directory = root / "evidence/actions" / aid
        started_path, terminal_path = directory / "started.json", directory / "terminal.json"
        require(not directory.is_symlink() and started_path.is_file() and terminal_path.is_file()
                and not started_path.is_symlink() and not terminal_path.is_symlink(),
                "ATTRIBUTED_ACTION_RECEIPT_MISSING:" + aid)
        started = json.loads(started_path.read_bytes()); terminal = json.loads(terminal_path.read_bytes())
        require(started.get("action_id") == terminal.get("action_id") == aid
                and started.get("status") == "STARTED"
                and started.get("operation") == terminal.get("operation") == expected_operation
                and started.get("argv") == terminal.get("argv") == expected_argv
                and started.get("cwd") == terminal.get("cwd") == str(root),
                "ATTRIBUTED_ACTION_ID_OPERATION_ARGV_OR_ROOT_MISMATCH:" + aid)
        require(type(started.get("started_utc_ns")) is int
                and terminal.get("started_utc_ns") == started["started_utc_ns"]
                and type(terminal.get("completed_utc_ns")) is int
                and terminal["completed_utc_ns"] >= started["started_utc_ns"],
                "ATTRIBUTED_ACTION_TIMESTAMPS_INVALID:" + aid)
        require(terminal.get("status") == doc.get("status") == "SUCCEEDED"
                and doc.get("result") == terminal.get("result"),
                "ATTRIBUTED_ACTION_STATUS_OR_RESULT_MISMATCH:" + aid)
        if command_started_ns is not None:
            require(command_started_ns <= started["started_utc_ns"] <= terminal["completed_utc_ns"] <= command_completed_ns, "ATTRIBUTED_ACTION_OUTSIDE_COMMAND_INTERVAL")
        if "exit_code" in terminal:
            require(terminal["exit_code"] == 0, "ATTRIBUTED_ACTION_NONZERO_EXIT")
        if full_envelope:
            require(doc == terminal, "DNS_WRAPPER_STDOUT_DISK_ENVELOPE_MISMATCH")
        inputs = {item.get("path"): item.get("sha256") for item in started.get("inputs", [])}
        require(inputs.get(str(target)) == sha256(target), "ATTRIBUTED_TARGET_INPUT_HASH_MISMATCH")
        if full_envelope:
            require(inputs.get(str(root / DNS_ADAPTER)) == sha256(root / DNS_ADAPTER), "DNS_WRAPPER_SOURCE_INPUT_HASH_MISMATCH")
        selected.append({"action_id": aid, "operation": expected_operation,
                         "status": terminal["status"], "terminal_sha256": sha256(terminal_path)})
        return terminal
    wrapped = receipt(wrapper, "run-local-entrypoint-with-bounded-dns-retries", expected_wrapper_argv, full_envelope=True)
    require(wrapped.get("result", {}).get("target_path") == target_rel
            and wrapped["result"].get("target_sha256") == sha256(target)
            and wrapped["result"].get("dns_event_log_path") == log_rel,
            "DNS_WRAPPER_TARGET_OR_LOG_BINDING_MISMATCH")
    children = [doc for doc in named if doc["action_id"] != wrapper["action_id"]]
    if target_rel == "python/campaign.py":
        operations = [value for value in target_args if value in ("readiness", "stress", "render-journal")]
        require(len(operations) == 1, "CAMPAIGN_OPERATION_NOT_EXACTLY_IDENTIFIED")
        operation = operations[0]
        if operation == "render-journal":
            require(not children, "RENDER_JOURNAL_UNEXPECTED_CHILD_RECEIPT")
        else:
            require(len(children) == 1, "EXACT_CAMPAIGN_CHILD_STDOUT_RECEIPT_REQUIRED")
            receipt(children[0], operation, [sys.executable, str(target), *target_args])
    else:
        require(target_rel == AUTO_TERMINAL_AUDITOR and not children,
                "UNEXPECTED_LOCAL_TOOL_CHILD_RECEIPT")
    require({row["action_id"] for row in selected} == set(ids), "UNATTRIBUTED_STDOUT_ACTION_RECEIPT")
    return selected, sorted((after - before) - set(ids))


class SupervisedReadinessDriver:
    def __init__(self, root: Path, qualification_sha: str, *, max_batches: int = MAX_BATCHES):
        require_final_context_pins()
        self.root = Path(root).resolve()
        self.qualification_sha = qualification_sha
        self.max_batches = max_batches
        self.run_id = str(uuid.uuid4())
        self.run_dir = driver_run_path(self.root, self.run_id)
        self.progress_path = self.run_dir / "progress.jsonl"
        self.root_sys_path = str(self.root / "python")
        if self.root_sys_path not in sys.path:
            sys.path.insert(0, self.root_sys_path)
        import campaign
        import controller
        import remote_archive
        self.campaign, self.controller, self.remote_archive = campaign, controller, remote_archive
        self.base = load_pinned_module(self.root, BASE_RESUME, BASE_RESUME_SHA256, "bounded_resume_v2_pinned")
        self.reconciler = load_pinned_module(self.root, RECONCILER, RECONCILER_SHA256,
                                             "terminal_session_reconciler_pinned")
        self.auto_terminal = load_pinned_module(self.root, AUTO_TERMINAL_INTEGRATION,
            AUTO_TERMINAL_INTEGRATION_SHA256, "auto_terminal_readiness_v4_integration")
        self._verify_code_pins()

    def _verify_code_pins(self):
        pins = {
            RECOVERED_BATCH_AUDIT: RECOVERED_BATCH_AUDIT_SHA256,
            V10_CONTINUATION_REVIEW: V10_CONTINUATION_REVIEW_SHA256,
            V7_ACCEPTED_BATCH_PROOF: V7_ACCEPTED_BATCH_PROOF_SHA256,
            V8_ACCEPTED_BATCH_PROOF: V8_ACCEPTED_BATCH_PROOF_SHA256,
            RECOVERED_SESSION_EVIDENCE: RECOVERED_SESSION_EVIDENCE_SHA256,
            "python/campaign.py": CAMPAIGN_SHA256,
            "python/controller.py": CONTROLLER_SHA256,
            "python/archive_auditor_session.py": ARCHIVE_CLIENT_SHA256,
            "python/archive_auditor_binding.json": AUDITOR_BINDING_SHA256,
            DNS_ADAPTER: DNS_ADAPTER_SHA256,
            RECONCILER: RECONCILER_SHA256,
            AUTO_TERMINAL_AUDITOR: AUTO_TERMINAL_AUDITOR_SHA256,
            AUTO_TERMINAL_INTEGRATION: AUTO_TERMINAL_INTEGRATION_SHA256,
            ADMISSION: ADMISSION_SHA256,
            BASE_RESUME: BASE_RESUME_SHA256,
            "evidence/qualification/in-region-archive-auditor-v1/deploy-stage-v1/package/deployment-config.json": AUDITOR_DEPLOYMENT_CONFIG_SHA256,
            "evidence/qualification/in-region-archive-auditor-v1/deploy-stage-v1/package/source-manifest.json": AUDITOR_SOURCE_MANIFEST_SHA256,
        }
        for relative, expected in pins.items():
            path = self.root / relative
            require(path.is_file() and sha256(path) == expected, "SOURCE_PIN_CHANGED:" + relative)
        analysis_rows = self.controller.read_records(self.root / ANALYSIS_LEDGER_RELATIVE)
        dispatches = [row for row in analysis_rows if row.get("record_type") == "DISPATCH" and row.get("attempt_id") == RECOVERED_SESSION_ID]
        outcomes = [row for row in analysis_rows if row.get("record_type") == "OUTCOME" and (row.get("session_id") or row.get("attempt_id")) == RECOVERED_SESSION_ID]
        require(len(dispatches) == len(outcomes) == 1, "RECOVERED_SESSION_BASELINE_NOT_UNIQUELY_SETTLED")
        terminal = outcomes[0]
        require(terminal.get("evidence_path") == RECOVERED_SESSION_EVIDENCE and terminal.get("evidence_sha256") == RECOVERED_SESSION_EVIDENCE_SHA256, "RECOVERED_SESSION_EVIDENCE_BINDING_CHANGED")
        material = validate_terminal_proofs(self.root, terminal)
        referenced = validate_nonreserve_session(self.root, dispatches[0], terminal, material, RECOVERED_SESSION_ID, RECOVERED_QUERY_IDS)
        require(referenced == RECOVERED_QUERY_IDS, "RECOVERED_SESSION_QUERY_COVERAGE_CHANGED")
        validate_v10_continuation_review(self.root, self.controller, analysis_rows)
        auditor_config = json.loads((self.root / "evidence/qualification/in-region-archive-auditor-v1/deploy-stage-v1/package/deployment-config.json").read_text())
        require(auditor_config.get("campaign_id") == "lambda-granular-v3-capture-r10"
                and auditor_config.get("auditor_code_sha256") == AUDITOR_PACKAGE_SHA256
                and auditor_config.get("auditor_source_sha256") == AUDITOR_SOURCE_SHA256
                and auditor_config.get("session_source_sha256") == AUDITOR_SESSION_SOURCE_SHA256
                and auditor_config.get("source_manifest_sha256") == AUDITOR_SOURCE_MANIFEST_SHA256,
                "AUDITOR_DEPLOYMENT_CONFIG_BINDING_MISMATCH")
        require(sha256(self.root / "evidence/source/freeze.json") == SOURCE_FREEZE_SHA256,
                "SOURCE_FREEZE_PIN_CHANGED")
        require(sha256(self.root / "evidence/build/manifest.json") == BUILD_MANIFEST_SHA256,
                "BUILD_MANIFEST_PIN_CHANGED")
        qualification = self.root / "evidence/qualification/telemetry-allocation-x86.json"
        require(qualification.is_file() and sha256(qualification) == self.qualification_sha == QUALIFICATION_SHA256,
                "CANONICAL_QUALIFICATION_PIN_CHANGED")

    def _check_current_gates(self):
        root, campaign = self.root, self.campaign
        cfg = campaign.configuration(root)
        require(cfg.get("campaign_id") == "lambda-granular-v3-capture-r10", "CAMPAIGN_ID_CHANGED")
        require(cfg.get("attempt_ceiling") == GLOBAL_CEILING, "GLOBAL_CEILING_CHANGED")
        readiness = cfg["blocks"]["readiness"]
        require(readiness.get("cells") == READINESS_CELLS and readiness.get("cap") == 2
                and readiness.get("approved_cell_caps") == EXPECTED_CELL_CAPS,
                "READINESS_CAP_POLICY_CHANGED")
        allocation = json.loads((root / "config/telemetry-allocation-contract-v2.json").read_text())
        campaign.telemetry_resource_contract(cfg, root)
        campaign.require_telemetry_allocation_qualification(root, allocation)
        receipt = json.loads((root / "evidence/qualification/telemetry-allocation-x86.json").read_text())
        require(receipt.get("source_freeze_sha256") == SOURCE_FREEZE_SHA256
                and receipt.get("build_manifest_sha256") == BUILD_MANIFEST_SHA256,
                "CANONICAL_QUALIFICATION_SOURCE_OR_BUILD_MISMATCH")
        gates = {name: campaign.require_gate(root, name) for name in REQUIRED_GATES}
        for name, expected_gate_sha in GATE_RECORD_SHA256.items():
            gate_path = root / "evidence/gates" / (name + ".json")
            require(gate_path.is_file() and sha256(gate_path) == expected_gate_sha,
                    "CURRENT_INPUT_GATE_RECORD_CHANGED:" + name)
            require(gates[name].get("receipt_sha256") == GATE_RECEIPT_SHA256[name],
                    "CURRENT_INPUT_GATE_RECEIPT_CHANGED:" + name)
            terminal_receipt = root / gates[name]["receipt_path"]
            require(terminal_receipt.is_file()
                    and sha256(terminal_receipt) == GATE_RECEIPT_SHA256[name],
                    "CURRENT_INPUT_GATE_TERMINAL_CHANGED:" + name)
        terminal = root / gates["deploy"]["receipt_path"]
        deploy = json.loads(terminal.read_text())
        result = deploy.get("result", {})
        bridge = result.get("controller_generation_bridge") or {}
        validation = bridge.get("compatibility_validation") or {}
        require(bridge.get("status") == "IDENTICAL_NATIVE_RUNTIME_CONTROLLER_ONLY_BRIDGE"
                and validation.get("status") == "IDENTICAL_WORKER_AND_QUERY_CLOSURE",
                "DEPLOY_GENERATION_BRIDGE_NOT_VALID")
        require(bridge.get("controller_source_freeze_sha256") == SOURCE_FREEZE_SHA256
                and bridge.get("controller_build_manifest_sha256") == BUILD_MANIFEST_SHA256,
                "DEPLOY_CONTROLLER_GENERATION_MISMATCH")
        require(result.get("functions") == len(cfg["matrix"]["memory_mb"])
                and result.get("telemetry_extension_status") == "DEPLOYED",
                "DEPLOY_FUNCTION_OR_LAYER_CHECK_FAILED")
        index_relative = ("evidence/deployment/generations/" + bridge["deployed_source_freeze_sha256"]
                          + "/" + bridge["deployed_build_manifest_sha256"] + "/index.json")
        index_output = next((item for item in deploy.get("outputs", [])
                             if item.get("path") == index_relative), None)
        index = root / index_relative
        require(index_output and index.is_file() and sha256(index) == index_output.get("sha256"),
                "DEPLOY_OWNED_FUNCTION_INDEX_NOT_PINNED")
        self.campaign.require_gate(root, "deploy")
        return cfg, readiness, gates, {
            "source_freeze_sha256": SOURCE_FREEZE_SHA256,
            "build_manifest_sha256": BUILD_MANIFEST_SHA256,
            "deployed_source_freeze_sha256": bridge["deployed_source_freeze_sha256"],
            "deployed_build_manifest_sha256": bridge["deployed_build_manifest_sha256"],
            "owned_function_index_path": index_relative,
            "owned_function_index_sha256": index_output["sha256"],
        }

    def _pending_analysis_ids(self) -> set[str]:
        path = self.root / self.controller.ARCHIVE_AUDITOR_SESSION_LEDGER
        rows = self.controller.read_records(path)
        dispatches = {r.get("session_id", r.get("attempt_id")) for r in rows
                      if r.get("record_type") == "DISPATCH"}
        outcomes = {r.get("session_id", r.get("attempt_id")) for r in rows
                    if r.get("record_type") in ("OUTCOME", "RESOLUTION")}
        require(len(dispatches) == sum(r.get("record_type") == "DISPATCH" for r in rows),
                "DUPLICATE_AUDITOR_SESSION_DISPATCH")
        require(len(outcomes) == sum(r.get("record_type") in ("OUTCOME", "RESOLUTION") for r in rows),
                "DUPLICATE_AUDITOR_SESSION_OUTCOME")
        return dispatches - outcomes

    def _all_nonreserve_worker_pending(self) -> set[str]:
        pending = set()
        cfg = self.campaign.configuration(self.root)
        for block in cfg["blocks"]:
            if block == "reserve":
                continue
            rows = _read_records(self.controller, self.root, block)
            dispatch = {r.get("attempt_id") for r in rows if r.get("record_type") == "DISPATCH"}
            terminal = {r.get("attempt_id") for r in rows if r.get("record_type") in ("OUTCOME", "RESOLUTION")}
            pending.update(f"{block}:{item}" for item in dispatch - terminal)
        return pending

    def _current_state(self):
        self._verify_code_pins()
        cfg, readiness, gates, deployment = self._check_current_gates()
        stop_path = self.root / "evidence/control/stop-request.json"
        require(stop_path.is_file() and sha256(stop_path) == STOP_REQUEST_SHA256,
                "STOP_REQUEST_CHANGED")
        ack_path = self.root / "evidence/control/stop-resumed.json"
        require(not ack_path.exists(), "STOP_ACK_STILL_ACTIVE_OR_UNARCHIVED")
        rows = _read_records(self.controller, self.root, "readiness")
        dispatches = [r for r in rows if r.get("record_type") == "DISPATCH"]
        outcomes = [r for r in rows if r.get("record_type") in ("OUTCOME", "RESOLUTION")]
        self.base.validate_terminal_ids([r.get("attempt_id") for r in dispatches],
                                        [r.get("attempt_id") for r in outcomes],
                                        len(dispatches), "READINESS")
        order = json.loads((self.root / "evidence/orders/readiness.json").read_text())
        cohort = self.controller.deployment_generation_cohort(
            self.root, cfg, "readiness", order, rows, require_restart_review=True)
        current_ids = cohort["current_attempt_ids"]
        states = {cell["cell_id"]: self.controller.CellState(
            readiness, [r for r in rows if r.get("cell_id") == cell["cell_id"]],
            current_ids, cell_id=cell["cell_id"]) for cell in order}
        accepted = sum(1 for item in outcomes if item.get("attempt_id") in current_ids
                       and item.get("qualification", {}).get("benchmark_eligible") is True)
        self.base._verify_partial_manifest(self.root, self.controller, self.remote_archive, rows)
        require(not self._pending_analysis_ids(), "PENDING_ANALYSIS_SESSION_BEFORE_BATCH")
        require(not self._all_nonreserve_worker_pending(), "PENDING_WORKER_ATTEMPT_BEFORE_BATCH")

        # Use the source's approved shared-accounting API. It exposes counts only
        # for reserve and never reads reserve outcomes or timings.
        live = self.controller.shared_budget_summary(self.root, cfg)
        return {
            "config": cfg,
            "readiness": readiness,
            "gates": gates,
            "deployment": deployment,
            "rows": rows,
            "dispatches": dispatches,
            "outcomes": outcomes,
            "order": order,
            "states": states,
            "cohort": cohort,
            "accepted": accepted,
            "live_budget": live,
        }

    def _assert_expected(self, state: dict, expected: dict, *, baseline: bool = False) -> None:
        local_d = len(state["dispatches"])
        local_o = len(state["outcomes"])
        live = state["live_budget"]
        session_rows = self.controller.read_records(self.root / self.controller.ARCHIVE_AUDITOR_SESSION_LEDGER)
        session_d = [r for r in session_rows if r.get("record_type") == "DISPATCH"]
        session_o = [r for r in session_rows if r.get("record_type") in ("OUTCOME", "RESOLUTION")]
        actual = {
            "global_dispatches": live["total_dispatches"],
            "shared_readiness_dispatches": live["blocks"]["readiness"]["dispatches"],
            "readiness_allocation": live["blocks"]["readiness"]["allocation"],
            "local_readiness_dispatches": local_d,
            "local_readiness_outcomes": local_o,
            "auditor_session_dispatches": len(session_d),
            "auditor_session_outcomes": len(session_o),
            "attempt_ceiling": live["attempt_ceiling"],
            "accepted_attempts": state["accepted"],
        }
        for key, expected_value in expected.items():
            if key in actual:
                require(actual[key] == expected_value, "EXPECTED_COUNTER_CHANGED:" + key)
        require(actual["attempt_ceiling"] == GLOBAL_CEILING, "GLOBAL_CEILING_CHANGED")
        require(actual["readiness_allocation"] == READINESS_ALLOCATION, "READINESS_ALLOCATION_CHANGED")
        require(actual["global_dispatches"] < GLOBAL_CEILING, "GLOBAL_BUDGET_EXHAUSTED")
        require(live["blocks"]["readiness"]["remaining"] > 0, "READINESS_BUDGET_EXHAUSTED")
        require(actual["local_readiness_dispatches"] == actual["local_readiness_outcomes"],
                "READINESS_LEDGER_NOT_TERMINAL")
        require(len(session_d) == len(session_o), "AUDITOR_SESSION_LEDGER_NOT_TERMINAL")
        if baseline:
            baseline_snapshot = {**actual, "readiness_allocation": actual["readiness_allocation"]}
            validate_baseline(baseline_snapshot)

    def _invoke(self, run_dir: Path, command_id: str, target_rel: str, target_args: list[str]) -> dict:
        target = self.root / target_rel
        require(target.is_file() and not target.is_symlink(), "CLI_TARGET_MISSING_OR_SYMLINK:" + target_rel)
        if target_rel == "python/campaign.py":
            require(sha256(target) == CAMPAIGN_SHA256, "CAMPAIGN_SOURCE_CHANGED")
        if target_rel == DNS_ADAPTER:
            raise DriverError("DNS_ADAPTER_CANNOT_WRAP_ITSELF")
        command_dir = run_dir / "commands" / command_id
        command_dir.mkdir(parents=True, exist_ok=False)
        log_rel = dns_log_relative(self.run_id, run_dir.name, command_id)
        log_path = self.root / log_rel
        argv = [sys.executable, str(self.root / DNS_ADAPTER), "--root", str(self.root),
                "--log", log_rel, "--", target_rel, *target_args]
        record = {"schema_version": 1, "command_id": command_id, "argv": argv,
                  "target_path": target_rel, "target_sha256": sha256(target),
                  "started_utc_ns": time.time_ns(), "status": "STARTED",
                  "local_evidence_command": target_rel == AUTO_TERMINAL_AUDITOR}
        _write_once(command_dir / "started.json", json_bytes(record))
        _append_event(self.progress_path, {"event": "CLI_START", "command_id": command_id,
                                           "target": target_rel, "target_sha256": record["target_sha256"],
                                           "utc_ns": record["started_utc_ns"]})
        before = {p.name for p in (self.root / "evidence/actions").iterdir() if p.is_dir()}
        try:
            # Recheck every frozen dependency immediately before each local
            # CLI. A source mutation between batches must stop before another
            # campaign or reconciliation command is started.
            self._verify_code_pins()
            completed = subprocess.run(argv, cwd=self.root, capture_output=True, check=False)
        except BaseException as error:
            record.update(status="INTERRUPTED", error_type=type(error).__name__,
                          error=str(error), completed_utc_ns=time.time_ns())
            _write_once(command_dir / "stdout.bin", b"")
            _write_once(command_dir / "stderr.bin", b"")
            _write_once(command_dir / "terminal.json", json_bytes(record))
            _append_event(self.progress_path, {"event": "CLI_INTERRUPTED", "command_id": command_id,
                                               "error_type": type(error).__name__})
            raise
        stdout_path, stderr_path = command_dir / "stdout.bin", command_dir / "stderr.bin"
        _write_once(stdout_path, completed.stdout)
        _write_once(stderr_path, completed.stderr)
        after = {p.name for p in (self.root / "evidence/actions").iterdir() if p.is_dir()}
        action_rows = []
        attribution_error = None
        try:
            action_rows, concurrent_actions = attribute_command_actions(
                self.root, completed.stdout, target_rel, target_args, log_rel, before, after,
                command_started_ns=record["started_utc_ns"], command_completed_ns=time.time_ns())
        except DriverError as error:
            concurrent_actions = sorted(after - before)
            attribution_error = str(error)
        record.update({
            "status": "SUCCEEDED" if completed.returncode == 0 else "FAILED",
            "exit_code": completed.returncode,
            "completed_utc_ns": time.time_ns(),
            "stdout_path": str(stdout_path.relative_to(self.root)),
            "stdout_sha256": sha256(stdout_path),
            "stderr_path": str(stderr_path.relative_to(self.root)),
            "stderr_sha256": sha256(stderr_path),
            "actions": action_rows,
            "concurrent_action_ids": concurrent_actions,
            "action_attribution_error": attribution_error,
        })
        _write_once(command_dir / "terminal.json", json_bytes(record))
        _append_event(self.progress_path, {"event": "CLI_END", "command_id": command_id,
                                           "status": record["status"], "exit_code": completed.returncode,
                                           "action_count": len(action_rows),
                                           "stdout_sha256": record["stdout_sha256"],
                                           "stderr_sha256": record["stderr_sha256"]})
        require(completed.returncode == 0, "CLI_NONZERO_EXIT:" + command_id)
        require(attribution_error is None, "CLI_ACTION_ATTRIBUTION_FAILED:" + str(attribution_error))
        if target_rel == AUTO_TERMINAL_AUDITOR:
            # This local proof tool performs S3 GETs only and has no campaign
            # action receipt. Its immutable command stdout/stderr and DNS log
            # are the execution record; any action records it unexpectedly
            # creates must still be successful.
            require(all(row.get("status") == "SUCCEEDED" for row in action_rows),
                    "LOCAL_AUDITOR_ACTION_RECEIPT_FAILED")
        else:
            require(action_rows and all(row.get("status") == "SUCCEEDED" for row in action_rows),
                    "CLI_ACTION_RECEIPT_NOT_SUCCESSFUL:" + command_id)
        return {"record": record, "stdout": completed.stdout, "stderr": completed.stderr,
                "action_rows": action_rows}

    def _make_reconcile_review(self, plan: dict, path: Path) -> None:
        review = {
            "schema_version": 1,
            "status": "ROOT_REVIEWED_AUDITOR_SESSION_RECONCILIATION",
            "analysis_ledger_sha256": plan["analysis_ledger_sha256"],
            "job_registry_sha256": plan["job_registry_sha256"],
            "job_budget_sha256": plan["job_budget_sha256"],
            "binding_sha256": plan["binding_sha256"],
            "session_ids": plan["session_ids"],
            "main_campaign_admitted": False,
            "reserve_ledger_opened": False,
            "reason": "Reconcile only successful closed ANALYSIS sessions created by this readiness batch; preserve all raw GET proofs and worker outcomes.",
        }
        _write_once(path, json_bytes(review))
        self.reconciler._validate_review(path, plan)

    def _archive_ack(self, ack_path: Path, batch_dir: Path) -> dict:
        require(ack_path.is_file() and not ack_path.is_symlink(), "BATCH_ACK_MISSING_BEFORE_RETIREMENT")
        raw = ack_path.read_bytes()
        ack = json.loads(raw)
        review_path = self.root / ack["review_path"]
        require(review_path.is_file() and sha256(review_path) == ack.get("review_sha256"),
                "BATCH_ACK_REVIEW_BINDING_INVALID")
        digest = hashlib.sha256(raw).hexdigest()
        history = self.root / "evidence/control/history" / f"stop-resumed.json.{digest}.json"
        if history.exists():
            require(history.is_file() and history.read_bytes() == raw, "ACK_HISTORY_HASH_COLLISION")
        else:
            _write_once(history, raw)
        ack_path.unlink()
        directory_fd = os.open(ack_path.parent, os.O_RDONLY)
        try:
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)
        saved = batch_dir / "retired-stop-ack.json"
        _write_once(saved, json_bytes({"path": str(history.relative_to(self.root)),
                                      "sha256": digest, "bytes": len(raw),
                                      "stop_request_sha256": ack.get("stop_request_sha256")}))
        return {"path": str(history.relative_to(self.root)), "sha256": digest, "bytes": len(raw)}

    def _archive_ack_under_locks(self, ack_path: Path, batch_dir: Path, config: dict) -> dict:
        with self.campaign.campaign_lock(self.root), self.controller.shared_budget_lock(self.root, config):
            return self._archive_ack(ack_path, batch_dir)

    def _retire_owned_ack_after_exception(self, ack_path: Path, batch_dir: Path,
                                          config: dict, error: BaseException,
                                          *, locks_held: bool = False,
                                          created_by_this_locked_call: bool = False) -> None:
        """Fail closed on every exception while this batch owns the resume ACK.

        The hash-named history entry preserves the exact permit body. If normal
        archival fails before removing the active path, move/link the owned
        bytes into that history path before unlinking the permit. A failure to
        write the optional batch pointer cannot leave the permission active.
        """
        if not ack_path.exists():
            return
        try:
            require(ack_path.is_file() and not ack_path.is_symlink(),
                    "OWNED_BATCH_ACK_PATH_INVALID")
            raw = ack_path.read_bytes()
            ack = json.loads(raw)
            review_path = (self.root / ack.get("review_path", "")).resolve()
            expected_review = (batch_dir / "root-reviewed-batch.json").resolve()
            require(review_path == expected_review and review_path.is_file()
                    and sha256(review_path) == ack.get("review_sha256"),
                    "OWNED_BATCH_ACK_REVIEW_BINDING_INVALID")
            review = json.loads(review_path.read_bytes())
            require(ack.get("operation") == "RESUME_AFTER_REVIEW"
                    and review.get("run_id") == self.run_id
                    and review.get("batch") == int(batch_dir.name.rsplit("-", 1)[-1]),
                    "OWNED_BATCH_ACK_IDENTITY_MISMATCH")
        except BaseException as cleanup_error:
            if not created_by_this_locked_call:
                if hasattr(error, "add_note"):
                    error.add_note(f"Could not establish ACK ownership for cleanup: {cleanup_error!r}")
                return
            # This path was absent at the start of the current locked
            # _create_batch_review_and_ack call, which then attempted the
            # atomic create. A partial write is therefore still ours, even if
            # the JSON/review is incomplete and ordinary ownership checks
            # cannot parse it. Preserve the exact bytes under their hash.
            if not ack_path.is_file() or ack_path.is_symlink():
                if hasattr(error, "add_note"):
                    error.add_note(f"Could not read failed-create ACK for retirement: {cleanup_error!r}")
                return
            raw = ack_path.read_bytes()
            try:
                ack = json.loads(raw)
            except (json.JSONDecodeError, UnicodeDecodeError):
                ack = {}
            if hasattr(error, "add_note"):
                error.add_note(f"Could not establish ACK ownership for cleanup: {cleanup_error!r}")

        try:
            if locks_held:
                self._archive_ack(ack_path, batch_dir)
            else:
                self._archive_ack_under_locks(ack_path, batch_dir, config)
        except BaseException as archive_error:
            if hasattr(error, "add_note"):
                error.add_note(f"Normal ACK archival failed; applying fail-closed retirement: {archive_error!r}")

        # Normal archival can fail after preserving history but before unlink,
        # or after unlink while writing the small batch pointer. In either
        # case preserve the body under its content hash and ensure the active
        # resume permission is absent.
        digest = hashlib.sha256(raw).hexdigest()
        history = self.root / "evidence/control/history" / f"stop-resumed.json.{digest}.json"
        try:
            if history.exists():
                require(history.is_file() and history.read_bytes() == raw,
                        "OWNED_ACK_HISTORY_HASH_COLLISION")
                if ack_path.exists():
                    ack_path.unlink()
            elif ack_path.exists():
                history.parent.mkdir(parents=True, exist_ok=True)
                try:
                    os.link(ack_path, history)
                except OSError:
                    # A same-filesystem rename preserves the reviewed bytes
                    # without requiring another allocation on a full disk.
                    os.replace(ack_path, history)
                if ack_path.exists():
                    ack_path.unlink()
            if ack_path.exists():
                ack_path.unlink()
            for directory in {ack_path.parent, history.parent}:
                directory_fd = os.open(directory, os.O_RDONLY)
                try:
                    os.fsync(directory_fd)
                finally:
                    os.close(directory_fd)
            if history.is_file() and history.read_bytes() == raw:
                saved = batch_dir / "retired-stop-ack.json"
                if not saved.exists():
                    _write_once(saved, json_bytes({"path": str(history.relative_to(self.root)),
                        "sha256": digest, "bytes": len(raw),
                        "stop_request_sha256": ack.get("stop_request_sha256"),
                        "retirement": "FAIL_CLOSED_EXCEPTION_CLEANUP"}))
        except BaseException as cleanup_error:
            if hasattr(error, "add_note"):
                error.add_note(f"Fail-closed ACK archival encountered an error: {cleanup_error!r}")
            # Last attempt: the body is already in memory and this exact path
            # was verified as this batch's ACK. Never leave it authorizing a
            # continuation because evidence bookkeeping failed.
            try:
                if ack_path.exists() and ack_path.read_bytes() == raw:
                    ack_path.unlink()
            except BaseException as unlink_error:
                if hasattr(error, "add_note"):
                    error.add_note(f"Could not unlink owned ACK after archival failure: {unlink_error!r}")

    def _write_failure_terminal(self, error: BaseException) -> None:
        """Leave an immutable terminal receipt when a guard stops the driver."""
        target = self.run_dir / "driver-terminal.json"
        if target.exists():
            return
        completed_batches = []
        for receipt in sorted(self.run_dir.glob("batch-*/batch-terminal.json")):
            completed_batches.append({"path": str(receipt.relative_to(self.root)),
                                      "sha256": sha256(receipt)})
        record = {
            "schema_version": 1,
            "status": "DRIVER_STOPPED_WITHOUT_COMPLETION",
            "run_id": self.run_id,
            "completed_utc_ns": time.time_ns(),
            "failure_type": type(error).__name__,
            "failure_code": str(error)[:240] if isinstance(error, DriverError) else "UNEXPECTED_EXCEPTION",
            "source_freeze_sha256": SOURCE_FREEZE_SHA256,
            "build_manifest_sha256": BUILD_MANIFEST_SHA256,
            "qualification_receipt_sha256": self.qualification_sha,
            "verified_batch_receipts": completed_batches,
            "stop_ack_present": (self.root / "evidence/control/stop-resumed.json").exists(),
            "main_campaign_admitted": False,
            "next_phase_started": False,
        }
        _write_once(target, json_bytes(record))
        try:
            _append_event(self.progress_path, {"event": "DRIVER_END",
                                               "status": record["status"],
                                               "failure_type": record["failure_type"],
                                               "failure_code": record["failure_code"],
                                               "terminal_sha256": sha256(target)})
        except OSError:
            # The immutable terminal receipt is primary; a full disk or other
            # progress-log write error must not mask the original guard.
            pass

    def _create_batch_review_and_ack(self, batch_dir: Path, number: int, expected: dict,
                                     state: dict, planned_cells: list[str], limit: int,
                                     gate_identity: dict, prior_receipt_paths: list[str]) -> tuple[Path, Path]:
        ack_path = self.root / "evidence/control/stop-resumed.json"
        require(not ack_path.exists(), "STOP_ACK_ALREADY_EXISTS")
        stop_path = self.root / "evidence/control/stop-request.json"
        require(sha256(stop_path) == STOP_REQUEST_SHA256, "STOP_REQUEST_CHANGED")
        raw_path = self.controller.ledger_path(self.root, "readiness")
        review = {
            "schema_version": 1,
            "operation": "ROOT_REVIEWED_BOUNDED_READINESS_RESUME_BATCH",
            "run_id": self.run_id,
            "batch": number,
            "created_utc_ns": time.time_ns(),
            "source_freeze_sha256": SOURCE_FREEZE_SHA256,
            "build_manifest_sha256": BUILD_MANIFEST_SHA256,
            "qualification_receipt_sha256": self.qualification_sha,
            "config_sha256": sha256(self.root / "config/campaign.json"),
            "deploy_owned_generation": gate_identity,
            "readiness_ledger_sha256": sha256(raw_path),
            "readiness_dispatch_count": len(state["dispatches"]),
            "readiness_outcome_count": len(state["outcomes"]),
            "accepted_attempt_count": state["accepted"],
            "expected_counters": expected,
            "planned_distinct_cells": planned_cells,
            "query_attempt_limit": limit,
            "prior_verified_batch_receipts": prior_receipt_paths,
            "current_generation": state["cohort"]["identity"],
            "main_campaign_admitted": False,
            "caps_changed": False,
            "reserve_unsealed": False,
            "query_dispatch_authorized": True,
            "scope": "READINESS_ONLY",
        }
        review_path = batch_dir / "root-reviewed-batch.json"
        _write_once(review_path, json_bytes(review))
        ack = {
            "campaign_id": "lambda-granular-v3-capture-r10",
            "operation": "RESUME_AFTER_REVIEW",
            "stop_request_sha256": STOP_REQUEST_SHA256,
            "review_path": str(review_path.relative_to(self.root)),
            "review_sha256": sha256(review_path),
            "source_freeze_sha256": SOURCE_FREEZE_SHA256,
            "build_manifest_sha256": BUILD_MANIFEST_SHA256,
            "local_readiness_receipt_sha256": self.qualification_sha,
            "main_campaign_admitted": False,
            "cell_caps_changed": False,
            "reason": (f"Run readiness batch {number} only for {planned_cells} with at most {limit} successful worker attempts; "
                       "every prior dispatch remains charged and any failed/ineligible result stops this driver."),
            "created_utc_ns": time.time_ns(),
        }
        try:
            self.campaign.atomic_create_json(ack_path, ack)
            require(self.controller.stop_requested(self.root, state["config"]) is None,
                    "BATCH_ACK_NOT_ACCEPTED_BY_CONTROLLER")
        except BaseException as error:
            # The caller already holds both campaign locks here.
            self._retire_owned_ack_after_exception(ack_path, batch_dir,
                state["config"], error, locks_held=True,
                created_by_this_locked_call=True)
            raise
        return review_path, ack_path

    def _run_batch(self, number: int, expected: dict, prior_receipts: list[str]) -> dict:
        batch_dir = self.run_dir / f"batch-{number:02d}"
        batch_dir.mkdir(parents=True, exist_ok=False)
        with self.campaign.campaign_lock(self.root), self.controller.shared_budget_lock(
                self.root, self.campaign.configuration(self.root)):
            state = self._current_state()
            self._assert_expected(state, expected)
            require(len(state["dispatches"]) < START["local_readiness_dispatches"] + REMAINING_CELLS,
                    "READINESS_TARGET_ATTEMPT_COUNT_EXCEEDED")
            order, states = state["order"], state["states"]
            limit = min(MAX_ATTEMPTS_PER_BATCH, REMAINING_CELLS - expected["accepted_delta"])
            require(limit > 0, "READINESS_TARGET_REACHED_BEFORE_FINAL_GATE")
            planned_cells = select_success_cells(order, states, limit)
            limit = len(planned_cells)
            before_query_lines = _ledger_lines(self.controller.ledger_path(self.root, "readiness"))
            analysis_path = self.root / self.controller.ARCHIVE_AUDITOR_SESSION_LEDGER
            before_analysis_lines = _ledger_lines(analysis_path)
            before_query_prefix = snapshot_ledger_prefix(self.controller.ledger_path(self.root, "readiness"))
            before_analysis_prefix = snapshot_ledger_prefix(analysis_path)
            _, ack_path = self._create_batch_review_and_ack(
                batch_dir, number, expected, state, planned_cells, limit,
                state["deployment"], prior_receipts)
        try:
            _append_event(self.progress_path, {"event": "BATCH_START", "batch": number,
                                               "planned_cells": planned_cells, "limit": limit,
                                               "expected": expected})
            command_result = self._invoke(batch_dir, "readiness-cli", "python/campaign.py",
                                          ["--root", str(self.root), "readiness", "--limit", str(limit)])
        except BaseException as error:
            self._retire_owned_ack_after_exception(ack_path, batch_dir,
                state["config"], error)
            raise
        try:
            retired_ack = self._archive_ack_under_locks(ack_path, batch_dir, state["config"])
        except BaseException as error:
            self._retire_owned_ack_after_exception(ack_path, batch_dir,
                state["config"], error)
            raise
        require(command_result["record"]["status"] == "SUCCEEDED", "READINESS_CLI_FAILED")

        query_ledger_path = self.controller.ledger_path(self.root, "readiness")
        verify_ledger_prefix(query_ledger_path, before_query_prefix)
        verify_ledger_prefix(analysis_path, before_analysis_prefix)

        after_query_rows = _read_records(self.controller, self.root, "readiness")
        after_dispatches = [r for r in after_query_rows if r.get("record_type") == "DISPATCH"]
        after_outcomes = [r for r in after_query_rows if r.get("record_type") in ("OUTCOME", "RESOLUTION")]
        before_ids = {key.split(":", 1)[1] for key in before_query_lines if key.startswith("DISPATCH:")}
        after_ids = {r.get("attempt_id") for r in after_dispatches}
        new_ids = after_ids - before_ids
        new_dispatches = [r for r in after_dispatches if r.get("attempt_id") in new_ids]
        new_outcomes = [r for r in after_outcomes if r.get("attempt_id") in new_ids]
        if explicit_zero_progress_cache_hold(command_result["stdout"], len(new_dispatches), len(new_outcomes)):
            require(_ledger_lines(analysis_path) == before_analysis_lines,
                    "CACHE_HOLD_ANALYSIS_LEDGER_CHANGED_REQUIRES_RECONCILIATION")
            raise DriverError("READINESS_CACHE_HOLD_NO_DISPATCH_REQUIRES_RECOVERY")
        require(len(new_ids) == len(new_dispatches) == len(new_outcomes) == limit,
                "READINESS_BATCH_PROGRESS_OR_TERMINAL_COUNT_INVALID")
        # Pair and scope records before auditor reconciliation. Eligibility is
        # checked after reconciliation so a completed closed session can still
        # be settled when its worker sample must stop the sweep.
        self.base.validate_terminal_ids([r.get("attempt_id") for r in new_dispatches],
                                        [r.get("attempt_id") for r in new_outcomes],
                                        len(new_ids), "BATCH_READINESS")
        observed_cell_order = [r.get("cell_id") for r in new_dispatches]
        require(1 <= len(new_ids) <= limit
                and all(cell_id in planned_cells for cell_id in observed_cell_order)
                and observed_cell_order == planned_cells[:len(observed_cell_order)]
                and len(observed_cell_order) == len(set(observed_cell_order)),
                "BATCH_CELL_NOT_IN_REVIEWED_PLAN")
        after_query_lines = _ledger_lines(self.controller.ledger_path(self.root, "readiness"))
        query_refs = []
        dispatch_by_id = {r["attempt_id"]: r for r in new_dispatches}
        outcome_by_id = {r["attempt_id"]: r for r in new_outcomes}
        for attempt_id in sorted(new_ids):
            query_refs.append({"attempt_id": attempt_id, "cell_id": dispatch_by_id[attempt_id]["cell_id"],
                               "dispatch_line_sha256": after_query_lines["DISPATCH:" + attempt_id],
                               "outcome_line_sha256": after_query_lines["OUTCOME:" + attempt_id]})

        before_session_ids = {key.split(":", 1)[1] for key in before_analysis_lines if key.startswith("DISPATCH:")}
        after_analysis_lines = _ledger_lines(analysis_path)
        after_session_ids = {key.split(":", 1)[1] for key in after_analysis_lines if key.startswith("DISPATCH:")}
        new_sessions = after_session_ids - before_session_ids
        require(not self._pending_analysis_ids() and 1 <= len(new_sessions) <= limit,
                "BATCH_ANALYSIS_SESSION_SET_MISMATCH")
        job_registry_path = self.root / "evidence/qualification/in-region-archive-auditor/job-registry.jsonl"
        registry_rows = [json.loads(line) for line in job_registry_path.read_text().splitlines()] if job_registry_path.exists() else []
        batch_assignments = [row for row in registry_rows if row.get("session_id") in new_sessions]
        job_attempt_ids = {row.get("attempt_id") for row in batch_assignments}
        require(job_attempt_ids == new_ids,
                "AUTO_TERMINAL_JOB_OUTSIDE_BATCH")
        audit_batch = self.auto_terminal.audit_terminal_batch(
            self, batch_dir, new_sessions, new_ids, validate_nonreserve_session)
        preflight = {"record": audit_batch["preflight_command"]}
        applied = {"record": audit_batch["audit_command"]}
        require(audit_batch.get("ledger_writes_performed") == 0,
                "AUTO_TERMINAL_AUDITOR_MUTATED_LEDGER")

        verify_ledger_prefix(query_ledger_path, before_query_prefix)
        verify_ledger_prefix(analysis_path, before_analysis_prefix)

        after_analysis_rows = self.controller.read_records(analysis_path)
        session_dispatch_rows = {r.get("session_id", r.get("attempt_id")): r
                                 for r in after_analysis_rows if r.get("record_type") == "DISPATCH"}
        session_outcome_rows = {r.get("session_id", r.get("attempt_id")): r
                                for r in after_analysis_rows if r.get("record_type") in ("OUTCOME", "RESOLUTION")}
        require(new_sessions.issubset(session_outcome_rows), "AUDITOR_SESSION_STILL_NONTERMINAL")
        require(self._pending_analysis_ids() == set(), "ANALYSIS_SESSION_REMAINS_PENDING")
        session_refs = audit_batch["sessions"]
        reconciled_query_ids = set()
        after_analysis_lines = _ledger_lines(analysis_path)
        for ref in session_refs:
            session_id = ref["session_id"]
            require(session_id in new_sessions and session_id in session_dispatch_rows
                    and session_id in session_outcome_rows,
                    "AUTO_TERMINAL_SESSION_LEDGER_BINDING_MISSING")
            require(ref.get("dispatch_row_sha256") == after_analysis_lines["DISPATCH:" + session_id]
                    and ref.get("terminal_row_sha256") == after_analysis_lines["OUTCOME:" + session_id],
                    "AUTO_TERMINAL_LEDGER_LINE_HASH_CHANGED")
            require(not (reconciled_query_ids & set(ref["query_ids"])),
                    "AUDITOR_QUERY_REFERENCED_BY_MULTIPLE_SESSIONS")
            reconciled_query_ids.update(ref["query_ids"])

        validate_success_outcomes(new_dispatches, new_outcomes, planned_cells)
        require(reconciled_query_ids == new_ids, "BATCH_QUERY_AUDITOR_FULLGET_COVERAGE_MISMATCH")

        # The prior gate does not auto-advance other phases. Recompute all
        # cohort/flag/cap guards from the now-settled append-only ledgers.
        after_state = self._current_state()
        new_accepted = after_state["accepted"] - expected["accepted_attempts"]
        require(new_accepted == limit, "READINESS_BATCH_DID_NOT_ADD_EXPECTED_ACCEPTED_ATTEMPTS")
        require(not self._all_nonreserve_worker_pending(), "WORKER_DISPATCH_PENDING_AFTER_BATCH")
        new_query_delta = len(new_ids)
        new_session_delta = len(new_sessions)
        next_counts = {
            "global_dispatches": expected["global_dispatches"] + new_query_delta + new_session_delta,
            "shared_readiness_dispatches": expected["shared_readiness_dispatches"] + new_query_delta,
            "local_readiness_dispatches": expected["local_readiness_dispatches"] + new_query_delta,
            "local_readiness_outcomes": expected["local_readiness_outcomes"] + new_query_delta,
            "auditor_session_dispatches": expected["auditor_session_dispatches"] + new_session_delta,
            "auditor_session_outcomes": expected["auditor_session_outcomes"] + new_session_delta,
            "accepted_attempts": expected["accepted_attempts"] + limit,
            "attempt_ceiling": GLOBAL_CEILING,
            "readiness_allocation": READINESS_ALLOCATION,
        }
        self._assert_expected(after_state, next_counts)

        # Retire the ACK before the journal refresh and before any later batch.
        render = self._invoke(batch_dir, "render-journal", "python/campaign.py",
                             ["--root", str(self.root), "render-journal"])
        require(render["record"]["status"] == "SUCCEEDED", "JOURNAL_RENDER_FAILED")
        current_complete_cells = sum(state.complete for state in after_state["states"].values())
        batch_receipt = {
            "schema_version": 1,
            "batch": number,
            "status": "BATCH_VERIFIED_SUCCESS",
            "source_freeze_sha256": SOURCE_FREEZE_SHA256,
            "build_manifest_sha256": BUILD_MANIFEST_SHA256,
            "qualification_receipt_sha256": self.qualification_sha,
            "expected_before": expected,
            "expected_after": next_counts,
            "planned_cells": planned_cells,
            "verified_query_count": new_query_delta,
            "verified_session_count": new_session_delta,
            "verified_eligible_count": new_accepted,
            "queries": query_refs,
            "auditor_sessions": session_refs,
            "retired_stop_ack": retired_ack,
            "readiness_cli_action_refs": command_result["record"]["actions"],
            "auto_terminal_preflight_command": preflight["record"],
            "auto_terminal_fullget_command": applied["record"],
            "journal_action_refs": render["record"]["actions"],
            "completed_cells": current_complete_cells,
            "readiness_ledger_sha256": sha256(self.controller.ledger_path(self.root, "readiness")),
            "main_campaign_admitted": False,
            "scope": "READINESS_ONLY",
        }
        receipt_path = batch_dir / "batch-terminal.json"
        _write_once(receipt_path, json_bytes(batch_receipt))
        _append_event(self.progress_path, {"event": "BATCH_END", "batch": number,
                                           "status": "BATCH_VERIFIED_SUCCESS",
                                           "queries": new_query_delta, "sessions": new_session_delta,
                                           "accepted": new_accepted,
                                           "completed_cells": current_complete_cells,
                                           "receipt_path": str(receipt_path.relative_to(self.root)),
                                           "receipt_sha256": sha256(receipt_path)})
        return batch_receipt

    def run(self) -> dict:
        require(self.max_batches == MAX_BATCHES, "BATCH_COUNT_OVERRIDE_NOT_APPROVED")
        require(self.qualification_sha == QUALIFICATION_SHA256, "CANONICAL_QUALIFICATION_SHA_REQUIRED")
        require(not (self.root / "evidence/control/stop-resumed.json").exists(), "STOP_ACK_MUST_BE_ABSENT_AT_START")
        require(not self.run_dir.exists(), "DRIVER_RUN_DIRECTORY_ALREADY_EXISTS")
        self.run_dir.mkdir(parents=True, exist_ok=False)
        lock_path = self.root / "evidence/locks/bounded-readiness-driver.lock"
        lock_path.parent.mkdir(parents=True, exist_ok=True)
        with lock_path.open("a+b") as lock:
            try:
                fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as error:
                self._write_failure_terminal(DriverError("ANOTHER_BOUNDED_READINESS_DRIVER_ACTIVE"))
                raise DriverError("ANOTHER_BOUNDED_READINESS_DRIVER_ACTIVE") from error
            try:
                state = self._current_state()
                live = state["live_budget"]
                session_rows = self.controller.read_records(self.root / self.controller.ARCHIVE_AUDITOR_SESSION_LEDGER)
                counts = {
                    "global_dispatches": live["total_dispatches"],
                    "shared_readiness_dispatches": live["blocks"]["readiness"]["dispatches"],
                    "readiness_allocation": live["blocks"]["readiness"]["allocation"],
                    "local_readiness_dispatches": len(state["dispatches"]),
                    "local_readiness_outcomes": len(state["outcomes"]),
                    "auditor_session_dispatches": sum(r.get("record_type") == "DISPATCH" for r in session_rows),
                    "auditor_session_outcomes": sum(r.get("record_type") in ("OUTCOME", "RESOLUTION") for r in session_rows),
                    "attempt_ceiling": live["attempt_ceiling"],
                    "accepted_attempts": state["accepted"],
                }
                validate_baseline(counts)
                nonreadiness_hashes = {
                    block: sha256(self.controller.ledger_path(self.root, block))
                    for block in state["config"]["blocks"]
                    if block not in ("readiness", "reserve") and self.controller.ledger_path(self.root, block).exists()
                }
                start_receipt = {
                    "schema_version": 1, "status": "DRIVER_STARTED",
                    "run_id": self.run_id, "created_utc_ns": time.time_ns(),
                    "source_freeze_sha256": SOURCE_FREEZE_SHA256,
                    "build_manifest_sha256": BUILD_MANIFEST_SHA256,
                    "qualification_receipt_sha256": self.qualification_sha,
                    "baseline": counts, "nonreadiness_ledger_sha256": nonreadiness_hashes,
                    "maximum_batches": MAX_BATCHES,
                    "maximum_worker_attempts_per_batch": MAX_ATTEMPTS_PER_BATCH,
                    "remaining_cells_target": REMAINING_CELLS,
                    "worker_invocations_performed": 0,
                    "main_campaign_admitted": False,
                }
                _write_once(self.run_dir / "driver-start.json", json_bytes(start_receipt))
                _append_event(self.progress_path, {"event": "DRIVER_START", "run_id": self.run_id,
                                                   "baseline": counts, "max_batches": MAX_BATCHES})
                receipts = []
                expected = {
                    **START,
                    "attempt_ceiling": GLOBAL_CEILING,
                    "readiness_allocation": READINESS_ALLOCATION,
                    "query_delta": 0, "session_delta": 0, "accepted_delta": 0,
                }
                for number in range(1, MAX_BATCHES + 1):
                    current = self._current_state()
                    self._assert_expected(current, expected)
                    require({block: sha256(self.controller.ledger_path(self.root, block))
                             for block in nonreadiness_hashes}
                            == nonreadiness_hashes, "NONREADINESS_LEDGER_CHANGED_DURING_READINESS_DRIVER")
                    if sum(item.complete for item in current["states"].values()) == READINESS_CELLS:
                        self.campaign.require_gate(self.root, "readiness")
                        break
                    require(number <= MAX_BATCHES, "READINESS_BATCH_LIMIT_REACHED")
                    require(expected["accepted_delta"] < REMAINING_CELLS,
                            "READINESS_PROGRESS_EXCEEDED_REMAINING_TARGET")
                    receipt = self._run_batch(number, expected, [
                        str((self.run_dir / f"batch-{item['batch']:02d}" / "batch-terminal.json").relative_to(self.root))
                        for item in receipts])
                    receipts.append(receipt)
                    expected = expected_counters(receipts)
                    if receipt["completed_cells"] == READINESS_CELLS:
                        self.campaign.require_gate(self.root, "readiness")
                        break
                final = self._current_state()
                complete_cells = sum(item.complete for item in final["states"].values())
                if complete_cells == READINESS_CELLS:
                    self.campaign.require_gate(self.root, "readiness")
                    status = "READINESS_COMPLETE_STOPPED_BEFORE_NEXT_BLOCK"
                else:
                    status = "DRIVER_STOPPED_BEFORE_COMPLETION"
                    require(False, "READINESS_NOT_COMPLETE_WITHIN_EIGHT_BATCHES")
                terminal = {
                    "schema_version": 1, "status": status,
                    "run_id": self.run_id, "completed_utc_ns": time.time_ns(),
                    "batches": len(receipts), "query_attempts": sum(r["verified_query_count"] for r in receipts),
                    "auditor_sessions": sum(r["verified_session_count"] for r in receipts),
                    "accepted_attempts": final["accepted"], "completed_cells": complete_cells,
                    "source_freeze_sha256": SOURCE_FREEZE_SHA256,
                    "build_manifest_sha256": BUILD_MANIFEST_SHA256,
                    "qualification_receipt_sha256": self.qualification_sha,
                    "main_campaign_admitted": False,
                    "next_phase_started": False,
                }
                _write_once(self.run_dir / "driver-terminal.json", json_bytes(terminal))
                _append_event(self.progress_path, {"event": "DRIVER_END", "status": status,
                                                   "batches": len(receipts), "accepted_attempts": final["accepted"],
                                                   "completed_cells": complete_cells})
                return terminal
            except BaseException as error:
                try:
                    self._write_failure_terminal(error)
                except OSError:
                    pass
                raise
            finally:
                fcntl.flock(lock.fileno(), fcntl.LOCK_UN)

    def preflight(self) -> dict:
        """Read local gates and counters only; never create an ACK or launch a CLI."""
        state = self._current_state()
        session_rows = self.controller.read_records(
            self.root / self.controller.ARCHIVE_AUDITOR_SESSION_LEDGER)
        live = state["live_budget"]
        counters = {
            "global_dispatches": live["total_dispatches"],
            "shared_readiness_dispatches": live["blocks"]["readiness"]["dispatches"],
            "readiness_allocation": live["blocks"]["readiness"]["allocation"],
            "local_readiness_dispatches": len(state["dispatches"]),
            "local_readiness_outcomes": len(state["outcomes"]),
            "auditor_session_dispatches": sum(r.get("record_type") == "DISPATCH" for r in session_rows),
            "auditor_session_outcomes": sum(r.get("record_type") in ("OUTCOME", "RESOLUTION") for r in session_rows),
            "attempt_ceiling": live["attempt_ceiling"],
            "accepted_attempts": state["accepted"],
        }
        validate_baseline(counters)
        self._assert_expected(state, {**START, "attempt_ceiling": GLOBAL_CEILING,
                                      "readiness_allocation": READINESS_ALLOCATION}, baseline=True)
        incomplete = [key for key, item in state["states"].items()
                      if not item.complete and item.can_dispatch()]
        require(len(incomplete) >= REMAINING_CELLS, "READINESS_REMAINING_CELL_COUNT_CHANGED")
        return {"status": "LOCAL_READINESS_PREFLIGHT_PASSED_NO_CLI_OR_NETWORK",
            "counters": counters, "dispatchable_incomplete_cells": len(incomplete),
            "source_freeze_sha256": SOURCE_FREEZE_SHA256,
            "build_manifest_sha256": BUILD_MANIFEST_SHA256,
            "qualification_receipt_sha256": self.qualification_sha,
            "required_gates": list(REQUIRED_GATES), "readiness_only": True,
            "reserve_ledger_opened": False, "worker_invocations": 0,
            "lambda_invocations": 0}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--qualification-sha", required=True)
    parser.add_argument("--apply", action="store_true", help="Run the reviewed readiness-only batches")
    parser.add_argument("--preflight", action="store_true",
                        help="Check local gates/counters only; creates no ACK and invokes no CLI")
    args = parser.parse_args()
    require(args.apply != args.preflight, "CHOOSE_EXACTLY_ONE_OF_APPLY_OR_PREFLIGHT")
    try:
        driver = SupervisedReadinessDriver(args.root, args.qualification_sha)
        terminal = driver.preflight() if args.preflight else driver.run()
        print(json.dumps(terminal, sort_keys=True))
        return 0
    except Exception as error:
        print(json.dumps({"status": "READINESS_DRIVER_PREFLIGHT_OR_RUN_BLOCKED",
            "error_code": str(error)[:240], "error_type": type(error).__name__,
            "cli_invocations": 0 if args.preflight else None,
            "main_campaign_admitted": False, "next_phase_started": False}, sort_keys=True),
            file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
