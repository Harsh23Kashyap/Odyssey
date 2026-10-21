#!/usr/bin/env python3
"""Build a review-only local allocation-readiness candidate from pinned evidence.

This tool does not update the canonical qualification receipt during candidate
preparation. Its --apply path requires an exact reviewed candidate digest and
revalidates every bound input before superseding the canonical receipt. Campaign
launch gates are intentionally separate from this receipt operation.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[4]
FREEZE_SHA256 = "1f9c308dd76e21cac6206e57ce91d3a978158faa35f459c6c9ea84c127a7948f"
BUILD_SHA256 = "aa591fec9af9082f813bf0d35f499d15d5a060e872332d36c1ee28cc3fc8cdf3"
OUT = Path(__file__).resolve().parent
CANDIDATE_PATH = OUT / "local-readiness-candidate-v4.json"
CANONICAL_PATH = ROOT / "evidence/qualification/telemetry-allocation-x86.json"

P = "evidence/qualification/memory-probe/"
OWNERSHIP = "evidence/design/telemetry-allocation-ownership-current-v6/"
Q3 = P + "full-bootstrap-q3-v8b-independent-audit-v1/"
Q9 = P + "full-bootstrap-q9-v2b-independent-audit-v1/"
Q3_ARCHIVE = P + "full-bootstrap-sf1-q3-v8b/archive-v1/"
Q9_ARCHIVE = P + "full-bootstrap-sf1-q9-v2b/archive-v1/"
PROTOCOL = P + "remote-protocol-x86-v9-independent-audit-v1/"
PROTOCOL_ARCHIVE = P + "archive-protocol-v9-run001-packet-v1/"
PRESSURE_ARCHIVE = P + "archive-pressure-v6-run001-run002-pair-packet-v1/"
PRESSURE = P + "simultaneous-pressure-x86-v6/"

EVIDENCE_PATHS = [
    "evidence/source/freeze.json",
    "evidence/build/manifest.json",
    "config/telemetry-allocation-contract-v2.json",
    OWNERSHIP + "ownership-review.json",
    OWNERSHIP + "review-receipt.json",
    OWNERSHIP + "scope-clarification-v1/scope-clarification.json",
    OWNERSHIP + "scope-clarification-v1/receipt.json",
    OWNERSHIP + "scope-clarification-v1/README.md",
    OWNERSHIP + "scope-clarification-v1/review_scope.py",
    Q3 + "audit-report.json",
    Q3 + "provenance/archive-receipt.json",
    Q9 + "audit-report.json",
    Q9 + "provenance/archive-receipt.json",
    P + "full-bootstrap-q3-q9-cleanup-reconcile-v2/cleanup-reconciliation-v2.json",
    Q3_ARCHIVE + "selection-index.json",
    Q3_ARCHIVE + "archive-receipt.json",
    Q3_ARCHIVE + "archive-verification.json",
    Q9_ARCHIVE + "selection-index.json",
    Q9_ARCHIVE + "archive-receipt.json",
    Q9_ARCHIVE + "archive-verification.json",
    PROTOCOL + "audit-report.json",
    PROTOCOL_ARCHIVE + "selection-index.json",
    PROTOCOL_ARCHIVE + "archive-receipt.json",
    PROTOCOL_ARCHIVE + "archive-verification.json",
    PRESSURE_ARCHIVE + "selection-index.json",
    PRESSURE_ARCHIVE + "archive-receipt.json",
    PRESSURE_ARCHIVE + "archive-verification.json",
    PRESSURE + "run-001-output-share/pressure-v6-run-001-17dd954c-7c86-4cc2-a1df-a75e628f0b14.receipt.json",
    PRESSURE + "run-002-output-share/pressure-v6-run-002-9e6b10a7-7208-4b2b-b74e-e34c2e210c2c.receipt.json",
    PRESSURE + "run-002-audit-v2/pressure_v6_pair_audit.py",
    "evidence/actions/28fb61bb7a914c8bb0163a806be29f55/started.json",
    "evidence/actions/28fb61bb7a914c8bb0163a806be29f55/terminal.json",
    "evidence/actions/28fb61bb7a914c8bb0163a806be29f55/command.stdout.log",
    "evidence/actions/85b2073e385143958f9916bcdb8448c9/started.json",
    "evidence/actions/85b2073e385143958f9916bcdb8448c9/terminal.json",
    "evidence/actions/85b2073e385143958f9916bcdb8448c9/command.stdout.log",
    "evidence/qualification/memory-probe/allocation-proof-candidate-v2/local-readiness-review-v1/addendum.json",
    "evidence/qualification/memory-probe/allocation-proof-candidate-v2/local-readiness-review-v1/addendum.md",
    "evidence/qualification/memory-probe/allocation-proof-candidate-v2/local-readiness-review-v1/addendum_enforcement_scope.py",
    "evidence/qualification/memory-probe/allocation-proof-candidate-v2/local-readiness-review-v1/review.json",
    "evidence/qualification/memory-probe/allocation-proof-candidate-v2/local-readiness-review-v1/review.md",
    "evidence/qualification/memory-probe/allocation-proof-candidate-v2/local-readiness-review-v1/review_local_readiness.py",
    "evidence/actions/8319212e3f9044959f3d5a097b47f4df/started.json",
    "evidence/actions/8319212e3f9044959f3d5a097b47f4df/terminal.json",
    "evidence/actions/1f1337f2afb04c7aba1fa3c3f01de3d1/started.json",
    "evidence/actions/1f1337f2afb04c7aba1fa3c3f01de3d1/terminal.json",
]


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def checked_path(relative: str) -> Path:
    path = ROOT / relative
    if path.is_symlink() or not path.is_file() or not path.resolve().is_relative_to(ROOT):
        raise ValueError(f"MISSING_OR_UNSAFE_EVIDENCE:{relative}")
    return path


def load(relative: str) -> dict:
    return json.loads(checked_path(relative).read_text())


def bind(relative: str, expected: str | None = None) -> dict:
    path = checked_path(relative)
    actual = sha256(path)
    if expected is not None and actual != expected:
        raise ValueError(f"EVIDENCE_DIGEST_MISMATCH:{relative}")
    return {"path": relative, "bytes": path.stat().st_size, "sha256": actual}


def verify_archive_packet(base: str, *, expected_status: str, freeze: str, build: str) -> dict:
    receipt_path = base + "archive-receipt.json"
    verify_path = base + "archive-verification.json"
    index_path = base + "selection-index.json"
    receipt = load(receipt_path)
    verification = load(verify_path)
    index = load(index_path)
    if receipt.get("status") != expected_status:
        raise ValueError(f"ARCHIVE_RECEIPT_STATUS:{base}")
    prefix = receipt.get("s3_prefix", "")
    if f"/{freeze}/{build}/" not in prefix:
        raise ValueError(f"ARCHIVE_PREFIX_IDENTITY:{base}")
    if len(receipt.get("objects", [])) != 2:
        raise ValueError(f"ARCHIVE_EXPECTED_ARCHIVE_AND_INDEX_OBJECTS:{base}")
    for item in receipt["objects"]:
        if item.get("full_get_sha256_verified") is not True:
            raise ValueError(f"ARCHIVE_OBJECT_NOT_FULL_GET_VERIFIED:{base}")
    archive_objects = [item for item in receipt["objects"] if item.get("sha256") == receipt.get("archive_sha256")]
    index_objects = [item for item in receipt["objects"] if item.get("sha256") == receipt.get("selection_index_sha256")]
    if len(archive_objects) != 1:
        raise ValueError(f"ARCHIVE_OBJECT_DIGEST_MISMATCH:{base}")
    if len(index_objects) != 1:
        raise ValueError(f"ARCHIVE_INDEX_DIGEST_MISMATCH:{base}")
    if archive_objects[0].get("bytes") != receipt.get("archive_bytes"):
        raise ValueError(f"ARCHIVE_OBJECT_SIZE_MISMATCH:{base}")
    if index_objects[0].get("bytes") != receipt.get("selection_index_bytes"):
        raise ValueError(f"ARCHIVE_INDEX_OBJECT_SIZE_MISMATCH:{base}")
    local_index = checked_path(index_path)
    if sha256(local_index) != receipt.get("selection_index_sha256"):
        raise ValueError(f"LOCAL_SELECTION_INDEX_DIGEST_MISMATCH:{base}")
    if local_index.stat().st_size != receipt.get("selection_index_bytes"):
        raise ValueError(f"LOCAL_SELECTION_INDEX_SIZE_MISMATCH:{base}")
    if index.get("canonical_build_manifest_sha256", index.get("build_manifest_sha256")) != build:
        raise ValueError(f"ARCHIVE_INDEX_BUILD_IDENTITY:{base}")
    if index.get("source_freeze_sha256") != freeze:
        raise ValueError(f"ARCHIVE_INDEX_FREEZE_IDENTITY:{base}")
    verification_receipt_sha = verification.get("receipt_sha256")
    if verification_receipt_sha != sha256(checked_path(receipt_path)):
        raise ValueError(f"ARCHIVE_RECEIPT_VERIFICATION_DIGEST:{base}")
    receipt_full_get = verification.get("receipt_s3", verification.get("s3_object", {}))
    if receipt_full_get.get("full_get_sha256_verified") is not True:
        raise ValueError(f"ARCHIVE_RECEIPT_NOT_FULL_GET_VERIFIED:{base}")
    if receipt_full_get.get("sha256") != verification_receipt_sha:
        raise ValueError(f"ARCHIVE_RECEIPT_GET_DIGEST_MISMATCH:{base}")
    return {
        "status": receipt["status"],
        "classification": receipt.get("classification", receipt.get("outcome_scope")),
        "archive_sha256": receipt["archive_sha256"],
        "archive_bytes": receipt["archive_bytes"],
        "selection_index_sha256": receipt["selection_index_sha256"],
        "object_count": len(receipt["objects"]),
        "all_objects_full_get_verified": True,
        "receipt_sha256": verification_receipt_sha,
        "receipt_full_get_verified": True,
    }


def build_candidate() -> dict:
    freeze_binding = bind("evidence/source/freeze.json", FREEZE_SHA256)
    build_binding = bind("evidence/build/manifest.json", BUILD_SHA256)
    freeze = load("evidence/source/freeze.json")
    build = load("evidence/build/manifest.json")
    contract = load("config/telemetry-allocation-contract-v2.json")

    if build.get("source_freeze_sha256") != FREEZE_SHA256 or build.get("architecture") != "x86_64":
        raise ValueError("CURRENT_BUILD_SOURCE_OR_ARCHITECTURE_MISMATCH")
    package = bind(build["worker_package_path"], build["package_sha256"])
    layer = bind(build["telemetry_layer_path"], build["telemetry_layer_sha256"])
    identity = build.get("remote_trace_memory_identity")
    expected_identity = {
        "worker_fixed_heap_bytes": 16 * 1024**2,
        "worker_producer_arena_bytes": 4 * 1024**2,
        "helper_rlimit_as_bytes": 40 * 1024**2,
        "helper_rust_global_alloc_cap_bytes": 31 * 1024**2,
        "shared_ring_mapping_bytes": 1_052_672,
        "ring_slots": 4096,
        "ring_record_bytes": 176,
        "trace_protocol_version": 1,
        "producer_wait_ms": 100,
    }
    if identity != expected_identity:
        raise ValueError("BUILD_REMOTE_MEMORY_IDENTITY_MISMATCH")
    if build.get("launcher_rlimit_as_bytes") != 40 * 1024**2:
        raise ValueError("BUILD_HELPER_RLIMIT_MISMATCH")
    if build.get("extension_payload_install_path") != "/opt/granular-telemetry/telemetry-extension":
        raise ValueError("BUILD_EXTENSION_INSTALL_PATH_MISMATCH")

    worker_cap = contract["worker_arena_cap_bytes"]
    helper_cap = contract["helper_process_rlimit_as_bytes"]
    reserve = contract["unassigned_headroom_bytes"]
    combined_cap = contract["combined_allocation_cap_bytes"]
    if worker_cap != 16 * 1024**2 or helper_cap != 40 * 1024**2 or reserve != 8 * 1024**2:
        raise ValueError("CONTRACT_CAPS_MISMATCH")
    if worker_cap + helper_cap != contract["accounting_envelope_bytes"]:
        raise ValueError("ACCOUNTING_ENVELOPE_ARITHMETIC_MISMATCH")
    if worker_cap + helper_cap + reserve != combined_cap:
        raise ValueError("COMBINED_CAP_ARITHMETIC_MISMATCH")
    if contract.get("physical_rss_hard_cap") is not False:
        raise ValueError("PHYSICAL_RSS_CLAIM_CONTRACT_CHANGED")

    ownership_path = OWNERSHIP + "ownership-review.json"
    ownership = load(ownership_path)
    ownership_receipt = load(OWNERSHIP + "review-receipt.json")
    scope_path = OWNERSHIP + "scope-clarification-v1/scope-clarification.json"
    scope = load(scope_path)
    scope_receipt = load(OWNERSHIP + "scope-clarification-v1/receipt.json")
    if ownership_receipt.get("status") != "SOURCE_REVIEW_RECORDED_NOT_QUALIFICATION":
        raise ValueError("OWNERSHIP_REVIEW_STATUS_CHANGED")
    if ownership_receipt.get("review_json", {}).get("sha256") != sha256(checked_path(ownership_path)):
        raise ValueError("OWNERSHIP_REVIEW_RECEIPT_MISMATCH")
    if ownership_receipt.get("source_freeze_sha256") != FREEZE_SHA256 or ownership_receipt.get("build_manifest_sha256") != BUILD_SHA256:
        raise ValueError("OWNERSHIP_REVIEW_IDENTITY_MISMATCH")
    if scope_receipt.get("status") != "SOURCE_SCOPE_CLARIFICATION_NOT_QUALIFICATION":
        raise ValueError("OWNERSHIP_SCOPE_STATUS_CHANGED")
    if scope_receipt.get("scope_report", {}).get("sha256") != sha256(checked_path(scope_path)):
        raise ValueError("OWNERSHIP_SCOPE_RECEIPT_MISMATCH")
    if scope.get("source_freeze_sha256") != FREEZE_SHA256 or scope.get("build_manifest_sha256") != BUILD_SHA256:
        raise ValueError("OWNERSHIP_SCOPE_IDENTITY_MISMATCH")
    if len(scope.get("reviewed_source_bindings", [])) != 18:
        raise ValueError("OWNERSHIP_EXPECTED_18_SOURCE_BINDINGS")
    frozen = {row["path"]: row for row in freeze.get("artifacts", [])}
    source_bindings = []
    for row in scope["reviewed_source_bindings"]:
        frozen_row = frozen.get(row["path"])
        if not frozen_row or frozen_row.get("sha256") != row.get("sha256") or frozen_row.get("bytes") != row.get("bytes"):
            raise ValueError(f"OWNERSHIP_SOURCE_NOT_IN_FREEZE:{row['path']}")
        source_bindings.append(bind(row["path"], row["sha256"]))
        source_bindings.append(bind(row["archived_path"], row["sha256"]))
    if scope.get("disposition", {}).get("whole_combined_64_mib_runtime_qualification") is not False:
        raise ValueError("OWNERSHIP_SCOPE_OVERCLAIMS_QUALIFICATION")
    if ownership.get("admission", {}).get("combined_64_mib_proven") is not False:
        raise ValueError("OWNERSHIP_REVIEW_OVERCLAIMS_QUALIFICATION")

    q3 = load(Q3 + "audit-report.json")
    q9 = load(Q9 + "audit-report.json")
    cleanup = load(P + "full-bootstrap-q3-q9-cleanup-reconcile-v2/cleanup-reconciliation-v2.json")
    if q3.get("result") != "PASS" or q9.get("result") != "PASS":
        raise ValueError("Q3_Q9_AUDIT_NOT_PASS")
    q3_raw_paths = sorted((ROOT / Q3 / "provenance").glob("full-bootstrap-*.tar.gz"))
    q9_raw_paths = sorted((ROOT / Q9 / "provenance").glob("full-bootstrap-*.tar.gz"))
    if len(q3_raw_paths) != 1 or len(q9_raw_paths) != 1:
        raise ValueError("Q3_Q9_PRESERVED_RAW_ARCHIVE_MISSING_OR_AMBIGUOUS")
    if sha256(q3_raw_paths[0]) != q3.get("archive", {}).get("identity", {}).get("sha256"):
        raise ValueError("Q3_RAW_ARCHIVE_DIGEST_MISMATCH")
    if sha256(q9_raw_paths[0]) != q9.get("archive", {}).get("identity", {}).get("sha256"):
        raise ValueError("Q9_RAW_ARCHIVE_DIGEST_MISMATCH")
    for label, report, expected_chunks in (("Q3", q3, 18), ("Q9", q9, 22)):
        runtime = report.get("runtime", {})
        if not all(runtime.get(k) is True for k in ("query_success", "correctness_success", "trace_complete", "archive_complete")):
            raise ValueError(f"{label}_FUNCTIONAL_RESULT_INCOMPLETE")
        if runtime.get("helper_chunks") != expected_chunks or runtime.get("lifecycle") != "cold":
            raise ValueError(f"{label}_SCOPE_CHANGED")
        if runtime.get("final_workspace_cleanup") is not False or runtime.get("platform_join_complete") is not False or runtime.get("benchmark_eligible") is not False:
            raise ValueError(f"{label}_PREFIX_OBSERVATION_CHANGED")
    if cleanup.get("result") != "PASS":
        raise ValueError("Q3_Q9_CLEANUP_RECONCILIATION_FAILED")
    for label, run_key in (("Q3", "Q3-v8b"), ("Q9", "Q9-v2b")):
        run = cleanup.get("runs", {}).get(run_key, {})
        late = run.get("late_helper_receipt", {})
        prefix = run.get("runtime_prefix_observation", {})
        if late.get("status") != "COMPLETE" or late.get("final_workspace_cleanup") is not True or late.get("trace_complete") is not True:
            raise ValueError(f"{label}_LATE_CLEANUP_NOT_COMPLETE")
        if prefix.get("final_workspace_cleanup") is not False or prefix.get("platform_join_complete") is not False or prefix.get("benchmark_eligible") is not False:
            raise ValueError(f"{label}_PREFIX_WAS_REWRITTEN")

    q3_archive = verify_archive_packet(Q3_ARCHIVE, expected_status="Q3_V8B_ARCHIVE_AND_INDEX_FULL_GET_VERIFIED", freeze=FREEZE_SHA256, build=BUILD_SHA256)
    q9_archive = verify_archive_packet(Q9_ARCHIVE, expected_status="Q9_V2B_ARCHIVE_AND_INDEX_FULL_GET_VERIFIED", freeze=FREEZE_SHA256, build=BUILD_SHA256)
    protocol_archive = verify_archive_packet(PROTOCOL_ARCHIVE, expected_status="ARCHIVE_INDEX_RECEIPT_FULL_GET_VERIFIED", freeze=FREEZE_SHA256, build=BUILD_SHA256)
    pressure_archive = verify_archive_packet(PRESSURE_ARCHIVE, expected_status="ARCHIVE_INDEX_RECEIPT_FULL_GET_VERIFIED", freeze=FREEZE_SHA256, build=BUILD_SHA256)

    protocol = load(PROTOCOL + "audit-report.json")
    protocol_ids = protocol.get("identities", {})
    if protocol.get("result") != "PASS_COMPONENTS_ONLY" or protocol_ids.get("source_freeze_sha256") != FREEZE_SHA256 or protocol_ids.get("canonical_build_manifest_sha256") != BUILD_SHA256:
        raise ValueError("PROTOCOL_AUDIT_IDENTITY_OR_RESULT_MISMATCH")
    cases = protocol.get("suite_summary", {}).get("cases", [])
    expected_cases = {
        "normal-single-round", "warm-two-rounds", "tiny-q6-query",
        "collector-sink-failure", "trace-cap-failure", "runtime-response-serialization",
    }
    if {row.get("case") for row in cases} != expected_cases or len(cases) != 6:
        raise ValueError("PROTOCOL_CASE_SET_MISMATCH")
    if protocol.get("suite_summary", {}).get("combined_64_mib_qualified") is not False:
        raise ValueError("PROTOCOL_AUDIT_OVERCLAIMS_QUALIFICATION")
    if not all(row.get("complete") is True for row in cases if row["case"] != "runtime-response-serialization"):
        raise ValueError("PROTOCOL_CASE_NOT_COMPLETE")
    warm = next(row for row in cases if row["case"] == "warm-two-rounds")
    q6 = next(row for row in cases if row["case"] == "tiny-q6-query")
    for key in ("helper_pid_same_across_rounds", "worker_identity_same_across_rounds", "sampler_clock_domains_distinct", "trace_complete"):
        if warm.get(key) is not True:
            raise ValueError("PROTOCOL_WARM_REUSE_ASSERTION:" + key)
    for key in ("query_success", "correctness_success", "input_verification_success", "trace_complete"):
        if q6.get(key) is not True:
            raise ValueError("PROTOCOL_Q6_ASSERTION:" + key)
    for case in cases:
        if case["case"] in ("collector-sink-failure", "trace-cap-failure") and case.get("trace_complete") is not False:
            raise ValueError("PROTOCOL_EXPECTED_FAULT_CLASSIFICATION")
    runtime_case = next(row for row in cases if row["case"] == "runtime-response-serialization")
    if runtime_case.get("status") != "SUCCEEDED" or runtime_case.get("receipt_present") is not True:
        raise ValueError("PROTOCOL_RUNTIME_RESPONSE_CASE_FAILED")

    pair_audit = json.loads(checked_path("evidence/actions/28fb61bb7a914c8bb0163a806be29f55/command.stdout.log").read_text())
    repeat_audit = json.loads(checked_path("evidence/actions/85b2073e385143958f9916bcdb8448c9/command.stdout.log").read_text())
    pair_terminal = load("evidence/actions/28fb61bb7a914c8bb0163a806be29f55/terminal.json")
    repeat_terminal = load("evidence/actions/85b2073e385143958f9916bcdb8448c9/terminal.json")
    for name, audit, terminal in (("primary", pair_audit, pair_terminal), ("repeat", repeat_audit, repeat_terminal)):
        checks = audit.get("checks", {})
        if audit.get("status") != "INDEPENDENT_SUPPLEMENTAL_PRESSURE_PAIR_PASS_NOT_ADMISSION" or audit.get("narrow_pass") is not True:
            raise ValueError(f"PRESSURE_{name}_AUDIT_STATUS")
        if len(checks) != 23 or any(value is not True for value in checks.values()):
            raise ValueError(f"PRESSURE_{name}_CHECKS")
        if audit.get("combined_64_mib_qualified") is not False or audit.get("admission_eligible") is not False:
            raise ValueError(f"PRESSURE_{name}_OVERCLAIMS_QUALIFICATION")
        if terminal.get("status") != "SUCCEEDED":
            raise ValueError(f"PRESSURE_{name}_ACTION_NOT_SUCCEEDED")
    first = pair_audit["run001"]
    second = pair_audit["run002"]
    if (first.get("attempted"), first.get("written"), first.get("rejected"), first.get("failure_reasons")) != (50000, 49912, 88, ["PRODUCER_BACKPRESSURE_TIMEOUT"]):
        raise ValueError("PRESSURE_FIRST_FAILURE_NOT_PRESERVED")
    if (second.get("attempted_events"), second.get("written_events"), second.get("worker_denied")) != (50000, 50000, 0):
        raise ValueError("PRESSURE_REPEAT_NOT_FULLY_WRITTEN")
    pair_packet = load(PRESSURE_ARCHIVE + "archive-receipt.json")
    archived_runs = pair_packet.get("outcome", {}).get("runs", [])
    if len(archived_runs) != 2 or [row.get("archive_sha256") for row in archived_runs] != [first.get("archive_sha256"), second.get("archive_sha256")]:
        raise ValueError("PRESSURE_RAW_RUN_ARCHIVE_IDENTITY_MISMATCH")
    if [row.get("guest_exit_code") for row in archived_runs] != [1, 0]:
        raise ValueError("PRESSURE_RAW_RUN_EXIT_CLASSIFICATION_MISMATCH")
    if pair_audit["run001"].get("archive_sha256") != pair_audit["run002"].get("archive_sha256") and pair_audit.get("same_candidate_and_archived_source_snapshots_run001_run002") is False:
        raise ValueError("PRESSURE_CANDIDATE_PAIR_BINDING")

    addendum_evidence_bindings = []
    addendum_path = "evidence/qualification/memory-probe/allocation-proof-candidate-v2/local-readiness-review-v1/addendum.json"
    addendum = load(addendum_path)
    prior_review = load("evidence/qualification/memory-probe/allocation-proof-candidate-v2/local-readiness-review-v1/review.json")
    prior_review_action = load("evidence/actions/8319212e3f9044959f3d5a097b47f4df/terminal.json")
    addendum_action = load("evidence/actions/1f1337f2afb04c7aba1fa3c3f01de3d1/terminal.json")
    if addendum.get("recommendation") != "A passing LOCAL_PINNED_X86_READINESS enforcement-envelope receipt is justified, provided it binds this exact source/build and states only the bounded claim above. The separate readiness/platform/deployment and main-campaign gates still apply.":
        raise ValueError("INDEPENDENT_ADDENDUM_RECOMMENDATION_MISMATCH")
    if addendum.get("decision") != "NO_CONCRETE_IN_SCOPE_OWNERSHIP_OR_ENFORCEMENT_BLOCKER_IDENTIFIED_FOR_THIS_FINITE_LOCAL_ENVELOPE_CLAIM":
        raise ValueError("INDEPENDENT_ADDENDUM_DECISION_MISMATCH")
    if addendum.get("supersedes_first_review_interpretation") is not True or prior_review.get("recommendation") != "DO_NOT_ISSUE_PASSING_LOCAL_PINNED_X86_READINESS_COMBINED_ACCOUNTING_RECEIPT":
        raise ValueError("INITIAL_REVIEW_AND_SUPERSEDING_ADDENDUM_RELATIONSHIP_MISMATCH")
    if prior_review_action.get("status") != "SUCCEEDED" or prior_review_action.get("operation") != "review-local-pinned-x86-readiness-combined-accounting":
        raise ValueError("INITIAL_REVIEW_ACTION_NOT_SUCCESSFUL")
    if addendum.get("scope", {}).get("source_freeze_sha256") != FREEZE_SHA256 or addendum.get("scope", {}).get("build_manifest_sha256") != BUILD_SHA256:
        raise ValueError("INDEPENDENT_ADDENDUM_SOURCE_BUILD_MISMATCH")
    accounting = addendum.get("accounting", {})
    if accounting != {
        "arithmetic_matches": True,
        "combined_envelope_bytes": 64 * 1024**2,
        "helper_process_rlimit_as_bytes": 40 * 1024**2,
        "helper_rust_cap_nested_in_rlimit_as": True,
        "helper_rust_global_alloc_cap_bytes": 31 * 1024**2,
        "physical_rss_hard_cap_claimed": False,
        "shared_ring_counted_once_within_helper_rlimit_as": True,
        "shared_ring_mapping_bytes": 1_052_672,
        "unassigned_headroom_bytes": 8 * 1024**2,
        "worker_fixed_heap_bytes": 16 * 1024**2,
        "worker_producer_arena_bytes": 4 * 1024**2,
        "worker_producer_arena_nested_in_heap": True,
    }:
        raise ValueError("INDEPENDENT_ADDENDUM_ACCOUNTING_MISMATCH")
    if addendum_action.get("status") != "SUCCEEDED" or addendum_action.get("operation") != "review-local-pinned-x86-enforcement-envelope-addendum":
        raise ValueError("INDEPENDENT_ADDENDUM_ACTION_NOT_SUCCESSFUL")
    if len(addendum.get("evidence_inventory", [])) < 20:
        raise ValueError("INDEPENDENT_ADDENDUM_EVIDENCE_INVENTORY_INCOMPLETE")
    for item in addendum["evidence_inventory"]:
        actual = bind(item["path"], item["sha256"])
        if actual["bytes"] != item.get("bytes"):
            raise ValueError("INDEPENDENT_ADDENDUM_EVIDENCE_SIZE_MISMATCH:" + item["path"])
        addendum_evidence_bindings.append(actual)
    if addendum.get("important_boundary") != "No synchronized worker-plus-helper sample is required to establish the bound: the worker fixed-heap maximum and helper RLIMIT_AS maximum are independently enforced ceilings; the 8 MiB is unassigned headroom. Local overlap evidence is corroborating exercise evidence, not the proof mechanism for the arithmetic bound.":
        raise ValueError("INDEPENDENT_ADDENDUM_BOUNDARY_MISMATCH")

    evidence_bindings = []
    for rel in EVIDENCE_PATHS:
        evidence_bindings.append(bind(rel))
    evidence_bindings.extend(addendum_evidence_bindings)
    evidence_bindings.extend([
        {"path": str(q3_raw_paths[0].relative_to(ROOT)), "bytes": q3_raw_paths[0].stat().st_size, "sha256": sha256(q3_raw_paths[0])},
        {"path": str(q9_raw_paths[0].relative_to(ROOT)), "bytes": q9_raw_paths[0].stat().st_size, "sha256": sha256(q9_raw_paths[0])},
    ])
    evidence_bindings.append(bind(str(Path(__file__).resolve().relative_to(ROOT))))
    evidence_bindings.extend([freeze_binding, build_binding, package, layer])
    evidence_bindings.extend(source_bindings)

    previous = None
    if CANONICAL_PATH.is_file() and not CANONICAL_PATH.is_symlink():
        previous = {"path": str(CANONICAL_PATH.relative_to(ROOT)), "sha256": sha256(CANONICAL_PATH)}

    # This is an evidence-candidate artifact, not the canonical gate receipt.
    proposed_receipt = {
        "schema_version": 1,
        "outcome": "PASS",
        "qualification_stage": "LOCAL_PINNED_X86_READINESS",
        "contract_id": contract["contract_id"],
        "architecture": "x86_64",
        "covered_scope": contract["requested_scope"],
        "source_freeze_sha256": FREEZE_SHA256,
        "build_manifest_sha256": BUILD_SHA256,
        "worker_package_sha256": build["package_sha256"],
        "telemetry_layer_sha256": build["telemetry_layer_sha256"],
        "remote_trace_memory_identity": identity,
        "accounting_envelope_bytes": worker_cap + helper_cap,
        "unassigned_headroom_bytes": reserve,
        "physical_rss_hard_cap": False,
        "main_campaign_admitted": False,
        "created_utc": addendum["created_utc"],
        "review_script_sha256": next(item["sha256"] for item in evidence_bindings if item["path"] == str(Path(__file__).resolve().relative_to(ROOT))),
        "scope_limits": [
            "The 16 MiB fixed worker heap plus 40 MiB helper RLIMIT_AS is a 56 MiB enforced accounting envelope, with 8 MiB unassigned inside the 64 MiB contract. The 4 MiB worker producer arena and 31 MiB helper Rust heap are nested; the shared ring is charged once to helper address space.",
            "This is not a physical RSS cap or a measurement of synchronized worker-plus-helper RSS.",
            "The QEMU/TCG Linux guest establishes Linux kernel behavior and local integration only; it does not establish native hardware timing or AWS Lambda behavior.",
            "The finite local readiness qualification is based on the independently enforced worker 16 MiB fixed-heap maximum and helper whole-process RLIMIT_AS maximum of 40 MiB, leaving 8 MiB unassigned. Protocol and overlap fixtures corroborate operation; they are not a synchronized maximum-RSS or full-saturation proof.",
            "The protocol report remains component-scoped. It includes normal, warm two-round, Q6, injected sink failure, injected trace cap, and runtime response serialization cases; it is not AWS or main-campaign evidence.",
            "The pressure pair has one failure (49,912/50,000 events, 88 rejected with PRODUCER_BACKPRESSURE_TIMEOUT) and one unchanged repeat that wrote 50,000/50,000 with zero allocator denials. The failure is producer backpressure, not fixed-heap allocation denial; the pair is not a reliability estimate.",
            "Q3 and Q9 are local functional fixtures. Their runtime response prefix reports cleanup and platform join false; later helper receipts show cleanup complete. Preserve the two times separately. Both runs are cold and benchmark_eligible=false.",
            "The v6 source ownership review and 18 source bindings are finite source review inputs. The independent enforcement-envelope addendum ties worker no-System-fallback and helper pre-exec RLIMIT_AS behavior to exact frozen source, while preserving broader limits on arbitrary workloads and physical RSS.",
            "No main-campaign admission, deployment authorization, universal successful capture, arbitrary workload guarantee, or physical RSS guarantee is conferred.",
        ],
        "decision": "Issue only the finite LOCAL_PINNED_X86_READINESS enforcement-envelope qualification after root review of this exact candidate. The claim is the additive accounting bound from two independently enforced ceilings; it does not claim synchronized RSS, full-cap saturation, reliability, AWS/platform validation, or main-campaign admission.",
        "evidence": evidence_bindings,
    }
    return {
        "schema_version": 4,
        "candidate_status": "PASS_CANDIDATE_READY_FOR_ROOT_REVIEW_NOT_APPLIED",
        "candidate_kind": "LOCAL_PINNED_X86_READINESS_EVIDENCE_CANDIDATE",
        "canonical_receipt_path": str(CANONICAL_PATH.relative_to(ROOT)),
        "canonical_receipt_before_candidate": previous,
        "source_freeze_sha256": FREEZE_SHA256,
        "build_manifest_sha256": BUILD_SHA256,
        "decision": "ISSUE_PASS_AFTER_REVIEW",
        "limits": {
            "worker_fixed_heap_bytes": worker_cap,
            "helper_process_rlimit_as_bytes": helper_cap,
            "nested_helper_rust_global_alloc_cap_bytes": contract["external_extension_rust_heap_cap_bytes"],
            "nested_worker_producer_arena_bytes": contract["worker_producer_arena_bytes"],
            "nested_shared_ring_mapping_bytes": contract["shared_ring_mapping_bytes"],
            "accounting_envelope_bytes": worker_cap + helper_cap,
            "unassigned_headroom_bytes": reserve,
            "combined_contract_cap_bytes": combined_cap,
            "physical_rss_hard_cap": False,
            "interpretation": "Additive enforced accounting limits, not synchronized observed RSS.",
        },
        "evidence_summary": {
            "ownership_review": {
                "status": ownership_receipt["status"],
                "scope_status": scope_receipt["status"],
                "reviewed_scope_bindings": len(source_bindings) // 2,
                "combined_runtime_qualification": False,
                "physical_rss_cap_proven": False,
            },
            "Q3": {"audit_result": q3["result"], "runtime_prefix": q3["runtime"], "archive": q3_archive, "late_cleanup": cleanup["runs"]["Q3-v8b"]["late_helper_receipt"]},
            "Q9": {"audit_result": q9["result"], "runtime_prefix": q9["runtime"], "archive": q9_archive, "late_cleanup": cleanup["runs"]["Q9-v2b"]["late_helper_receipt"]},
            "cleanup_reconciliation_result": cleanup["result"],
            "protocol": {"audit_result": protocol["result"], "case_count": len(cases), "cases": cases, "combined_qualification": False, "archive": protocol_archive},
            "pressure_pair": {
                "primary_audit_status": pair_audit["status"],
                "primary_check_count": len(pair_audit["checks"]),
                "primary_all_checks_true": all(pair_audit["checks"].values()),
                "repeat_audit_status": repeat_audit["status"],
                "repeat_check_count": len(repeat_audit["checks"]),
                "repeat_all_checks_true": all(repeat_audit["checks"].values()),
                "run001_failure": first,
                "run002_success": second,
                "reliability_established": False,
                "archive": pressure_archive,
            },
            "independent_enforcement_addendum": {
                "addendum_id": addendum["addendum_id"],
                "recommendation": addendum["recommendation"],
                "accounting": accounting,
                "evidence_inventory_count": len(addendum["evidence_inventory"]),
                "action_id": addendum_action["action_id"],
            },
            "superseded_initial_review": {
                "recommendation": prior_review["recommendation"],
                "action_id": prior_review_action["action_id"],
                "superseded_by_addendum": addendum["supersedes_first_review_interpretation"],
            },
        },
        "canonical_gate_boundary": {
            "canonical_qualification_checker": "python.campaign.require_telemetry_allocation_qualification",
            "launch_preconditions_are_separate": True,
            "deployment_and_main_campaign_gates_are_not_evaluated_or_changed": True,
            "apply_mode_available": "Requires root review of this exact candidate and the --reviewed-candidate-sha256 matching its complete file digest.",
        },
        "proposed_receipt": proposed_receipt,
        "evidence_inventory": evidence_bindings,
    }


def dry_run(action_dir: Path) -> dict:
    candidate = build_candidate()
    sys.path.insert(0, str(ROOT / "python"))
    from actions import atomic_create_json
    target = CANDIDATE_PATH
    atomic_create_json(target, candidate)
    return {"candidate": str(target), "candidate_status": candidate["candidate_status"], "decision": candidate["decision"], "canonical_unchanged": True, "artifact_paths": [target]}


def apply_candidate(candidate_path: Path, reviewed_sha256: str) -> dict:
    candidate_path = candidate_path.resolve(strict=True)
    if candidate_path.is_symlink() or not candidate_path.is_relative_to(ROOT):
        raise ValueError("UNSAFE_CANDIDATE_PATH")
    actual_candidate_sha = sha256(candidate_path)
    if actual_candidate_sha != reviewed_sha256:
        raise ValueError("REVIEWED_CANDIDATE_SHA256_MISMATCH")
    candidate = json.loads(candidate_path.read_text())
    receipt = candidate.get("proposed_receipt", {})
    if candidate.get("decision") != "ISSUE_PASS_AFTER_REVIEW" or receipt.get("outcome") != "PASS":
        raise RuntimeError("CANDIDATE_DOES_NOT_PROPOSE_PASS; CANONICAL_RECEIPT_UNCHANGED")
    if candidate != build_candidate():
        raise RuntimeError("CANDIDATE_OR_BOUND_EVIDENCE_CHANGED_SINCE_REVIEW")
    allocation = load("config/telemetry-allocation-contract-v2.json")
    if receipt.get("qualification_receipt_path", allocation.get("qualification_receipt_path")) != allocation.get("qualification_receipt_path"):
        raise RuntimeError("CANDIDATE_CANONICAL_PATH_MISMATCH")
    previous = candidate.get("canonical_receipt_before_candidate")
    if not previous or previous.get("path") != allocation.get("qualification_receipt_path"):
        raise RuntimeError("CANONICAL_RECEIPT_BASELINE_MISSING")
    if not CANONICAL_PATH.is_file() or sha256(CANONICAL_PATH) != previous.get("sha256"):
        raise RuntimeError("CANONICAL_RECEIPT_CHANGED_SINCE_CANDIDATE")

    # Apply only the dedicated canonical qualification check. Launch/deployment
    # preconditions are independent gates and must be evaluated separately.
    sys.path.insert(0, str(ROOT / "python"))
    from actions import supersede_json
    from campaign import require_telemetry_allocation_qualification
    proposed = dict(receipt)
    proposed["reviewed_candidate_sha256"] = actual_candidate_sha
    supersede_json(CANONICAL_PATH, proposed, ROOT / "evidence/qualification/history")
    require_telemetry_allocation_qualification(ROOT, allocation)
    return {"canonical_path": str(CANONICAL_PATH.relative_to(ROOT)), "reviewed_candidate_sha256": actual_candidate_sha, "canonical_qualification_check": "PASS", "launch_preconditions_checked": False}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true", help="Apply only an externally reviewed passing candidate; never run during candidate preparation.")
    parser.add_argument("--candidate", type=Path, default=CANDIDATE_PATH)
    parser.add_argument("--reviewed-candidate-sha256")
    args = parser.parse_args()
    sys.path.insert(0, str(ROOT / "python"))
    from actions import run_action
    if args.apply:
        if not args.reviewed_candidate_sha256:
            parser.error("--apply requires --reviewed-candidate-sha256")
        result = run_action(
            ROOT,
            "apply-reviewed-local-telemetry-allocation-candidate",
            [sys.executable, str(Path(__file__).resolve()), "--apply", "--candidate", str(args.candidate), "--reviewed-candidate-sha256", args.reviewed_candidate_sha256],
            lambda _: apply_candidate(args.candidate, args.reviewed_candidate_sha256),
            inputs=[Path(__file__).resolve(), args.candidate, ROOT / "config/telemetry-allocation-contract-v2.json", ROOT / "evidence/source/freeze.json", ROOT / "evidence/build/manifest.json"],
            why="Apply only a separately reviewed passing local allocation qualification candidate. This action does not evaluate launch_preconditions or authorize deployment/main-campaign use.",
        )
    else:
        result = run_action(
            ROOT,
            "prepare-local-telemetry-allocation-candidate-v4",
            [sys.executable, str(Path(__file__).resolve())],
            dry_run,
            inputs=[ROOT / rel for rel in EVIDENCE_PATHS] + [Path(__file__).resolve()],
            why="Create an evidence-only candidate bound to the current pinned source/build and local evidence. Do not update the canonical gate receipt or execute launch/deployment gates.",
        )
    print(json.dumps({"action_id": result["action_id"], "status": result["status"], "result": result.get("result", {})}, sort_keys=True))


if __name__ == "__main__":
    main()
