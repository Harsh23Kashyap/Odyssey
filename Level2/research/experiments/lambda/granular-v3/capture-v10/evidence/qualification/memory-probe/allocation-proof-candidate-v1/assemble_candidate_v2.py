#!/usr/bin/env python3
"""Assemble current, independently replayed local component evidence only."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
BASE = ROOT / "evidence/qualification/memory-probe"
HERE = BASE / "allocation-proof-candidate-v1"


def digest(path: Path) -> dict:
    h = hashlib.sha256()
    size = 0
    with path.open("rb") as stream:
        while block := stream.read(1024 * 1024):
            size += len(block)
            h.update(block)
    return {"path": str(path.relative_to(ROOT)), "bytes": size, "sha256": h.hexdigest()}


def read(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def all_checks_pass(report: dict) -> bool:
    checks = report.get("checks")
    return (isinstance(checks, dict) and len(checks) == report.get("check_count")
            and all(value is True for value in checks.values()))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    output = args.output.resolve()
    if output.exists():
        parser.error(f"refusing to overwrite {output}")

    protocol_path = HERE / "protocol-run-003-independent-audit-v3.json"
    root_protocol_path = HERE / "root-protocol-run003-audit.json"
    bootstrap_path = HERE / "full-bootstrap-v9-independent-audit-v2.json"
    root_bootstrap_path = HERE / "root-full-bootstrap-v9-audit-v3.json"
    bootstrap_correction_path = HERE / "full-bootstrap-v9-audit-correction-receipt.json"
    ownership_v5_path = ROOT / "evidence/design/telemetry-allocation-ownership-current-v5/ownership-review.json"
    ownership_v5_receipt_path = ROOT / "evidence/design/telemetry-allocation-ownership-current-v5/review-receipt.json"
    protocol = read(protocol_path)
    root_protocol = read(root_protocol_path)
    bootstrap = read(bootstrap_path)
    root_bootstrap = read(root_bootstrap_path)
    bootstrap_correction = read(bootstrap_correction_path)
    ownership_v5 = read(ownership_v5_path)
    ownership_v5_receipt = read(ownership_v5_receipt_path)
    if protocol.get("status") != "PROTOCOL_COMPONENT_REPLAY_PASS_NOT_QUALIFICATION" or not all_checks_pass(protocol):
        raise ValueError("protocol replay is not a full passing component replay")
    if root_protocol.get("status") != "PROTOCOL_COMPONENT_REPLAY_PASS_FULL_BOOTSTRAP_PENDING" or root_protocol.get("guest_receipt", {}).get("archive_sha256") != protocol["guest_receipt"]["archive_sha256"] or not all_checks_pass(root_protocol):
        raise ValueError("root protocol archive replay disagrees or has failed checks")
    if bootstrap.get("status") != "FULL_BOOTSTRAP_COMPONENT_REPLAY_PASS_NOT_QUALIFICATION" or not all_checks_pass(bootstrap):
        raise ValueError("independent full-bootstrap replay did not pass all checks")
    if root_bootstrap.get("status") != bootstrap.get("status") or root_bootstrap.get("archive_sha256") != bootstrap.get("archive_sha256"):
        raise ValueError("root and independent full-bootstrap replays disagree on archive/status")
    if bootstrap_correction.get("raw_archive_sha256") != bootstrap.get("archive_sha256") or bootstrap_correction.get("qualification_claim") is not False:
        raise ValueError("bootstrap correction receipt does not bind same raw archive or overclaims")
    if (ownership_v5.get("status") != "FINITE_CURRENT_WORKER_SOURCE_REVIEW_NO_ESCAPE_FOUND_NOT_64MIB_QUALIFICATION"
            or ownership_v5.get("verdict", {}).get("concrete_worker_telemetry_heap_escape_found") is not False
            or ownership_v5.get("canonical_build", {}).get("source_freeze_sha256") != protocol.get("source_freeze_sha256")
            or ownership_v5.get("canonical_build", {}).get("manifest_sha256") != protocol.get("canonical_build_manifest_sha256")
            or ownership_v5_receipt.get("review_json", {}).get("sha256") != digest(ownership_v5_path)["sha256"]):
        raise ValueError("finite current worker ownership review is absent, stale, or inconsistent")
    if protocol.get("admission_eligible") is not False or bootstrap.get("admission_eligible") is not False:
        raise ValueError("component reports must remain explicitly non-admission")
    if protocol.get("combined_64_mib_qualified") is not False or bootstrap.get("combined_64_mib_qualified") is not False:
        raise ValueError("component reports must not claim aggregate 64 MiB qualification")

    output.relative_to(ROOT)
    prior = read(HERE / "candidate-assembly-002.json")
    result = json.loads(json.dumps(prior))
    result["schema_version"] = 2
    result["assembly_state"] = "CURRENT_COMPONENT_EVIDENCE_REPLAYED_NOT_QUALIFICATION"
    result["scope"] = (
        "Current local component evidence only: six x86 protocol cases and one actual-bootstrap Q6 run, "
        "plus separately classified pressure evidence. Does not certify whole-worker allocation ownership, "
        "aggregate 64 MiB memory, AWS behavior/performance, deployment, or campaign admission."
    )
    result["admission_eligible"] = False
    result["combined_64_mib_qualified"] = False
    result["prior_assembly"] = digest(HERE / "candidate-assembly-002.json")
    result["current_component_audits"] = {
        "protocol_run_003": {
            "audit": digest(protocol_path),
            "root_independent_audit": digest(root_protocol_path),
            "root_replay_scope_note": "Root protocol replay report predates the completed full-bootstrap repeat; its pending label is historical for that separate component.",
            "raw_archive": {
                "path": "evidence/qualification/memory-probe/remote-protocol-x86-v7-prepared/output-share-003/remote-protocol-v7-93f692fb-8868-4587-b60e-ed8c98780804.tar.gz",
                "bytes": protocol["guest_receipt"]["archive_bytes"],
                "sha256": protocol["guest_receipt"]["archive_sha256"],
            },
            "source_freeze_sha256": protocol["source_freeze_sha256"],
            "canonical_build_manifest_sha256": protocol["canonical_build_manifest_sha256"],
            "candidate_manifest_sha256": protocol["candidate_manifest_sha256"],
            "probe_identity_sha256": protocol["probe_identity_sha256"],
            "six_case_checks": protocol["case_summaries"],
            "runtime_response": protocol["runtime_response"],
            "check_count": protocol["check_count"],
            "checks_passed": protocol["checks_passed"],
            "status": protocol["status"],
            "admission_eligible": False,
            "combined_64_mib_qualified": False,
        },
        "actual_bootstrap_q6_v9_serial_run_002": {
            "independent_audit": digest(bootstrap_path),
            "root_independent_audit": digest(root_bootstrap_path),
            "audit_correction_receipt": digest(bootstrap_correction_path),
            "raw_archive": {
                "path": "evidence/qualification/memory-probe/full-bootstrap-x86-v9-serial-prepared/output-share/full-bootstrap-eec81650-c577-4c6f-a727-d4643f204a9d.tar.gz",
                "bytes": bootstrap["archive_bytes"],
                "sha256": bootstrap["archive_sha256"],
            },
            "source_freeze_sha256": "a1af4df572783506fd95a7d48b71e75a13323ceb65e6367da03a231ee145b415",
            "canonical_build_manifest_sha256": "950ed73a67a2868a5a117549507c79e8f9819b4626f7e8482b6b7176de7c3422",
            "actual_s3_objects_acknowledged_and_body_verified": 8,
            "nested_limits_observed": {
                "helper_process_rlimit_as_bytes": bootstrap["helper_rlimit_as_bytes"],
                "helper_rust_global_allocator_cap_bytes": bootstrap["helper_rust_allocator_cap_bytes"],
                "worker_fixed_heap_capacity_bytes": bootstrap["worker_fixed_heap_cap_bytes"],
            },
            "worker_heap_snapshot": bootstrap["worker_heap"],
            "helper_sampler": bootstrap["helper_sampler"],
            "check_count": bootstrap["check_count"],
            "status": bootstrap["status"],
            "guest_exit_code": 0,
            "host_guard_exit_code": 0,
            "execution_scope": "no-NIC QEMU/TCG Linux functional full-bootstrap fixture, 768 MiB container cap",
            "admission_eligible": False,
            "combined_64_mib_qualified": False,
        },
    }
    result["configured_telemetry_envelope"] = {
        "status": "ENFORCED_COMPONENT_LIMITS_AND_FINITE_REVIEW_NO_ESCAPE_FOUND_NOT_QUALIFICATION",
        "worker_fixed_heap_cap_bytes": 16 * 1024 * 1024,
        "helper_whole_process_rlimit_as_bytes": 40 * 1024 * 1024,
        "configured_additive_envelope_bytes": 56 * 1024 * 1024,
        "target_budget_bytes": 64 * 1024 * 1024,
        "headroom_bytes": 8 * 1024 * 1024,
        "accounting_basis": (
            "The contract is a scoped accounting envelope, not total worker RSS. The worker's in-scope synchronous telemetry "
            "allocations use its no-System-fallback fixed heap. The helper's 40 MiB RLIMIT_AS applies to its whole "
            "process, including Rust/native runtime, SDK/TLS, threads, and shared ring mapping. Shared ring backing "
            "is counted once; mapping the same backing into both processes does not create a second backing copy."
        ),
        "not_claimed": [
            "This is not an observed 56 MiB RSS peak or aggregate physical-memory measurement.",
            "The 40 MiB helper limit is address space; the nested 31 MiB Rust allocator cap covers Rust GlobalAlloc only.",
            "The worker process and DataFusion/query/runtime baseline allocations are outside the telemetry-only heap cap.",
            "The finite source review is not a proof covering every possible future dependency/runtime allocation site."
        ],
    }
    result["source_ownership_v5"] = {
        "review": digest(ownership_v5_path),
        "review_receipt": digest(ownership_v5_receipt_path),
        "action_id": ownership_v5_receipt.get("action_receipt", {}).get("action_id"),
        "status": ownership_v5.get("status"),
        "reviewed_source_files": len(ownership_v5.get("reviewed_source_files", [])),
        "source_freeze_sha256": ownership_v5.get("source_freeze", {}).get("sha256"),
        "canonical_build_manifest_sha256": ownership_v5.get("canonical_build", {}).get("manifest_sha256"),
        "concrete_worker_telemetry_heap_escape_found": ownership_v5.get("verdict", {}).get("concrete_worker_telemetry_heap_escape_found"),
        "verdict": ownership_v5.get("verdict", {}).get("statement"),
        "not_qualification": True,
    }
    result["actual_bootstrap_component"] = {
        "status": "SUCCEEDED_COMPONENT_REPLAYED",
        "current_run": result["current_component_audits"]["actual_bootstrap_q6_v9_serial_run_002"],
        "historical_failed_v7": prior.get("actual_bootstrap_component"),
    }
    result["staged_current_protocol_suite"] = {
        "candidate_manifest_sha256": protocol["candidate_manifest_sha256"],
        "source_freeze_sha256": protocol["source_freeze_sha256"],
        "canonical_build_manifest_sha256": protocol["canonical_build_manifest_sha256"],
            "status": "SIX_CASES_EXECUTED_AND_TWO_INDEPENDENT_REPLAYS_PASSED",
        "case_summaries": protocol["case_summaries"],
        "runtime_response": protocol["runtime_response"],
        "check_count": protocol["check_count"],
        "vm_launched": True,
        "admission_eligible": False,
    }
    result["runtime_response_component"] = {
        "status": "CURRENT_OUTPUT_002_RUNTIME_RESPONSE_PROBE_REPLAYED_PASS",
        "binary_sha256": protocol["runtime_response"]["probe_binary_sha256"],
        "protocol_archive_sha256": protocol["guest_receipt"]["archive_sha256"],
        "methods": protocol["runtime_response"]["runtime_request_methods"],
        "historical_binary_sha256": prior.get("runtime_response_component", {}).get("historical_binary_sha256"),
        "admission_eligible": False,
    }
    result["pending_exact_runs"] = []
    result["remaining_gates"] = [
        "The 56 MiB configured additive envelope is enforced in the local Linux functional fixtures, and finite current-source review found no concrete worker telemetry heap escape. This assembly is still not the root's qualification decision and is not an aggregate RSS result.",
        "The worker source review explicitly leaves Lambda runtime event deserialization before the handler and response serialization/transport after the handler outside the synchronous telemetry allocation scopes; these are runtime boundaries, not claimed telemetry heap measurements.",
        "The source review is finite to the frozen production paths and does not claim every possible future dependency/runtime allocation site. The worker's ordinary runtime and DataFusion/query allocations remain outside the telemetry-only heap cap by design.",
        "The 31 MiB helper Rust global allocator cap covers Rust GlobalAlloc only; the separate 40 MiB helper RLIMIT_AS is the whole-process control covering native allocations, libraries, SDK/TLS/runtime state, threads, and process mappings.",
        "The x86 Linux runs use QEMU/TCG and local mocks; they do not establish native x86 performance or AWS Lambda behavior/performance.",
        "No production Lambda invocation, deployment, campaign dispatch, or admission decision is included."
    ]
    result["evidence_failures_preserved"] = [
        {"attempt": "protocol-v7-run-001", "classification": "FAILED_BEFORE_CASES_MISSING_MOUNTED_PREPARATION_RECEIPT"},
        {"attempt": "protocol-v7-run-002", "classification": "FAILED_CASE_ARGUMENT_VALIDATION_TIMEOUT_180_OUTSIDE_20_TO_120"},
        {"attempt": "full-bootstrap-v7", "classification": "FAILED_WORKER_RUNTIME_EVENT_MISSING_OPTIONAL_INSTALLATION_ID"},
        {"attempt": "full-bootstrap-v8", "classification": "FAILED_AFTER_SUCCESSFUL_QUERY_DURING_MOCK_RUNTIME_TEARDOWN"},
    ]
    result["assembly_script_v2"] = digest(Path(__file__).resolve())

    payload = json.dumps(result, indent=2, sort_keys=True).encode() + b"\n"
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("xb") as stream:
        stream.write(payload)
        stream.flush()
    print(json.dumps({"output": str(output), "bytes": len(payload),
                      "sha256": hashlib.sha256(payload).hexdigest(),
                      "status": result["assembly_state"], "admission_eligible": False,
                      "combined_64_mib_qualified": False}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
