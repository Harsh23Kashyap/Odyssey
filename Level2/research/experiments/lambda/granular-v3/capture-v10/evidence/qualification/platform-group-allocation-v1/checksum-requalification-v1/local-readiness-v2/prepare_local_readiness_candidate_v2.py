#!/usr/bin/env python3
"""Issue a noncanonical local-readiness candidate from current, hash-bound evidence.

This issuer is specific to source 10416f... and build 3dc2c2.... It accepts the
root-reviewed run012 AL2023 result only as a local pressure fixture; the receipt
retains the BrokenPipe and batch-only capture limitations. It never replaces
the canonical receipt or admits the main campaign.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[5]
HERE = Path(__file__).resolve().parent
FREEZE = "10416f686b563c0949c298c57192d2b06e84308b6a083ed5cd2dffbe34b3a3b4"
MANIFEST = "3dc2c2eebc693d8958c3e39d3572b540a74448ea7b3f1533efbf53da6fa5287d"
BUILD_ACTION = "d391256ddfe84a5da608aaa9e57ba12d"
BUILD_TERMINAL_SHA = "3267d336189f912cbece6a62438a23fa5bcba90c49c77a296507ccea053e2504"
VERIFY_ACTION = "ad335d141db3418594695abb2314e5b7"
VERIFY_TERMINAL_SHA = "3ffbb38b6fbf27c089ab0e8db7add91dfbd051e2acf8d17ee46216ebfeeec83d"
SOURCE_REVIEW_PATH = ROOT / "evidence/qualification/checksum-requalification-v1/root-source-review.json"
SOURCE_REVIEW_SHA = "e2915d622e6e844f6d2f787f9c82e10df90f458b8cf9c5c6a868ce3192bbe05b"
PACKAGE_REVIEW_PATH = ROOT / f"evidence/actions/961c23fe9a2448bf8cf80b254d2d6306/package-review.json"
PACKAGE_REVIEW_SHA = "154147fae1baf1ba1aef9d24e15c78fdaf80eba1e40751770d82b645053f91cb"
PAIR_AUDIT_PATH = ROOT / "evidence/qualification/platform-group-allocation-v1/checksum-requalification-v1/q3-q9-current-build-archive-audit-v1.json"
PAIR_AUDIT_SHA = "20b3783c9703eaa26599de7f08b313cadf608b18c2f3d495cad58497ff768d93"
PROTOCOL_AUDIT_PATH = ROOT / "evidence/qualification/platform-group-allocation-v1/checksum-requalification-v1/protocol-run003-audit-v1/audit-report-v1.json"
PROTOCOL_AUDIT_SHA = "9b4263a8737a24243c4d0ceff2fc79e9540397a1d0e4d2ab34084d20d6034c17"
AL_BASE = ROOT / "evidence/qualification/platform-group-allocation-v1/al2023-analysis"
AL_AUDIT_PATH = AL_BASE / "pressure-run012-independent-audit-v1.json"
AL_AUDIT_SHA = "2018e09cdb1f28ba6d622892005e6956d892419b634f62e62cb4d165f485bb17"
AL_REPORT_PATH = AL_BASE / "pressure-run012-output/pressure-run012/pressure-fixture/report.json"
AL_REPORT_SHA = "7eb07b7d592aacd7cfdfd2545a4c44de6efd9f85be58c33fb0b34cbfe8f515c0"
AL_STDERR_PATH = AL_BASE / "pressure-run012-output/pressure-run012/full-helper-pressure.stderr.log"
AL_STDERR_SHA = "4a2f149cbea3d0cfc73a6efdd17dc9d6c899a469db0ce3585906bb805555b738"
AL_PREP_PATH = AL_BASE / "pressure-run012-work/preparation-receipt.json"
AL_PREP_SHA = "0007bd5775d21f1d05a23b31c607895cf8090e14e4853927d627dab734874c55"
AL_GUARD_PATH = AL_BASE / "pressure-run012-work/host-guard-al2023-current-helper-pressure.json"
AL_GUARD_SHA = "21211b164c86f1b47f65c7ac47a9848b7f4d55e926006c81b379ff5dc797243e"
AL_ROOT_REVIEW_PATH = AL_BASE / "pressure-run012-root-diagnostic-review-v1.json"
AL_ROOT_REVIEW_SHA = None  # Read and hash the exact saved root review; its bytes are pinned in the candidate.
AL_CANDIDATE_DIR = AL_BASE / "pressure-run009/candidate"
RAW_BODY_PATH = AL_BASE / "pressure-run012-output/pressure-run012/pressure-fixture/uploaded-objects/object-0012.body"
RAW_BODY_SHA = "b44fd376f13aeb4b7d8064040440d0dc0717049e9c3afe3bc6625092b3b49b7f"
NORMAL_BODY_PATH = AL_BASE / "pressure-run012-output/pressure-run012/pressure-fixture/uploaded-objects/object-0013.body"
NORMAL_BODY_SHA = "61c4b13eb0289244ee2c1fdee4c66b15cabe4d00757c442b229f8ff481a259e9"
CANONICAL = ROOT / "evidence/qualification/telemetry-allocation-x86.json"
CONTRACT_PATH = ROOT / "config/telemetry-allocation-contract-v2.json"
OUTPUT = HERE / "local-readiness-candidate-v3.json"


def sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def ref(path: str | Path, expected: str | None = None) -> dict:
    path = Path(path)
    path = path if path.is_absolute() else ROOT / path
    if path.is_symlink() or not path.is_file():
        raise RuntimeError(f"missing or non-regular evidence: {path}")
    actual = sha(path)
    if expected is not None and actual != expected:
        raise RuntimeError(f"evidence hash mismatch: {path}: {actual}")
    try:
        displayed = str(path.relative_to(ROOT))
    except ValueError:
        displayed = str(path)
    return {"path": displayed, "bytes": path.stat().st_size, "sha256": actual}


def read(path: str | Path, expected: str | None = None) -> tuple[dict, dict]:
    evidence_ref = ref(path, expected)
    resolved = Path(path)
    resolved = resolved if resolved.is_absolute() else ROOT / resolved
    return json.loads(resolved.read_text()), evidence_ref


def require(ok: bool, reason: str) -> None:
    if not ok:
        raise RuntimeError(reason)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--freeze-sha256", required=True)
    parser.add_argument("--manifest-sha256", required=True)
    parser.add_argument("--canonical-sha256", required=True)
    args = parser.parse_args()
    if (args.freeze_sha256, args.manifest_sha256) != (FREEZE, MANIFEST):
        raise RuntimeError("exact reviewed current source/build hashes required")
    if OUTPUT.exists() or OUTPUT.is_symlink():
        raise RuntimeError("candidate output already exists; preserve it and use a fresh issuer version")
    canonical_ref = ref(CANONICAL, args.canonical_sha256)
    if args.canonical_sha256 != "2b2261bb94cb8476c89b5c1a1f9f8b2cdaa0adac77c8fa25b5154845bbd1c1e9":
        raise RuntimeError("unexpected active canonical precondition")

    freeze_ref = ref("evidence/source/freeze.json", FREEZE)
    manifest, manifest_ref = read("evidence/build/manifest.json", MANIFEST)
    build_terminal, build_terminal_ref = read(
        ROOT / f"evidence/actions/{BUILD_ACTION}/terminal.json", BUILD_TERMINAL_SHA)
    require(build_terminal.get("action_id") == BUILD_ACTION and build_terminal.get("status") == "SUCCEEDED"
            and build_terminal.get("exit_code") == 0
            and build_terminal.get("result", {}).get("status") == "BUILT_NOT_DEPLOYED"
            and manifest.get("source_freeze_sha256") == FREEZE
            and manifest.get("architecture") == "x86_64",
            "current build action or source/build identity mismatch")
    import sys
    sys.path.insert(0, str(ROOT / "python"))
    from campaign import gate_is_current
    require(gate_is_current(ROOT, "build"), "live build gate is not current")
    build_gate_ref = ref("evidence/gates/build.json")

    verify_terminal, verify_terminal_ref = read(
        ROOT / f"evidence/actions/{VERIFY_ACTION}/terminal.json", VERIFY_TERMINAL_SHA)
    require(verify_terminal.get("action_id") == VERIFY_ACTION and verify_terminal.get("status") == "SUCCEEDED"
            and verify_terminal.get("exit_code") == 0
            and verify_terminal.get("result", {}).get("status") == "VERIFIED_LOCAL_ONLY",
            "full local verification action is not a success")
    verify_component_refs = [verify_terminal_ref]
    verify_action_dir = ROOT / "evidence/actions" / VERIFY_ACTION
    for filename in ("rust-tests-exit.json", "python-tests-exit.json", "recorder-tests-exit.json",
                     "telemetry-fixed-heap-tests-exit.json", "telemetry-shared-ring-tests-exit.json",
                     "verified-source-identity.json"):
        p = verify_action_dir / filename
        if p.exists():
            verify_component_refs.append(ref(p))

    source_review, source_review_ref = read(SOURCE_REVIEW_PATH, SOURCE_REVIEW_SHA)
    expected_changed = ["Cargo.lock", "Cargo.toml", "src/collector_s3.rs", "src/s3.rs"]
    require(source_review.get("status") == "ROOT_REVIEWED_SOURCE_DELTA"
            and source_review.get("source_freeze_sha256") == FREEZE
            and source_review.get("build_manifest_sha256") == MANIFEST
            and source_review.get("changed_frozen_paths") == expected_changed
            and source_review.get("limits_changed") is False
            and source_review.get("runtime_qualification_claimed") is False
            and source_review.get("local_verification_action") == VERIFY_ACTION
            and source_review.get("build_action") == BUILD_ACTION,
            "root source review does not bind the exact current delta")
    source_patch_ref = ref(source_review["diff"]["path"], source_review["diff"]["sha256"])
    source_object_refs = [ref(item["path"], item["sha256"]) for item in source_review.get("source_objects", [])]
    require(len(source_object_refs) == 8 and bool(source_review.get("review", {}).get("retained_invariants")),
            "root source review did not bind the expected source objects and invariants")

    package_review, package_review_ref = read(PACKAGE_REVIEW_PATH, PACKAGE_REVIEW_SHA)
    package_action, package_action_ref = read(
        ROOT / "evidence/actions/961c23fe9a2448bf8cf80b254d2d6306/terminal.json")
    require(package_action.get("status") == "SUCCEEDED" and package_action.get("exit_code") == 0
            and package_review.get("status") == "ROOT_REVIEWED_PACKAGE_IDENTITIES_ONLY"
            and package_review.get("manifest_sha256") == MANIFEST
            and package_review.get("source_freeze_sha256") == FREEZE
            and package_review.get("build_action") == BUILD_ACTION
            and package_review.get("build_terminal_sha256") == BUILD_TERMINAL_SHA
            and package_review.get("launch_authorized") is False
            and package_review.get("runtime_qualification_claimed") is False,
            "root package review identity or scope mismatch")
    package_object_refs = []
    for artifact in [*package_review.get("binaries", []), *package_review.get("packages", [])]:
        object_ref = ref(artifact["path"], artifact["sha256"])
        require(object_ref["bytes"] == artifact.get("bytes"), f"reviewed artifact byte count differs: {artifact['path']}")
        package_object_refs.append(object_ref)
    artifact_sha = {item["path"]: item["sha256"] for item in package_review.get("packages", [])}
    worker_sha = next(x["sha256"] for x in package_review["packages"] if x["path"].endswith("/worker.zip"))
    layer_sha = next(x["sha256"] for x in package_review["packages"] if x["path"].endswith("/telemetry-layer.zip"))
    require(worker_sha == manifest.get("package_sha256")
            and layer_sha == manifest.get("telemetry_layer_sha256"),
            "current reviewed worker/helper packages do not match build manifest")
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
    require(manifest.get("remote_trace_memory_identity") == expected_identity
            and manifest.get("launcher_rlimit_as_bytes") == 40 * 1024**2
            and manifest.get("extension_payload_install_path") == "/opt/granular-telemetry/telemetry-extension",
            "current build resource identity changed")

    pair, pair_ref = read(PAIR_AUDIT_PATH, PAIR_AUDIT_SHA)
    require(pair.get("status") == "PASS_AUDIT_ONLY_NOT_RESOURCE_QUALIFICATION"
            and pair.get("source_freeze_sha256") == FREEZE
            and pair.get("build_manifest_sha256") == MANIFEST
            and pair.get("build_action_id") == BUILD_ACTION
            and set(pair.get("runs", {})) == {"Q3", "Q9"},
            "current-build Q3/Q9 paired audit mismatch")
    pair_raw_refs = []
    for name in ("Q3", "Q9"):
        row = pair["runs"][name]
        checks = row.get("checks", {})
        archive = row.get("shared_audit", {}).get("archive", {})
        require(row.get("status") == "PASS_AUDIT_ONLY_NOT_RESOURCE_QUALIFICATION"
                and row.get("query_success") is True and row.get("correctness_success") is True
                and row.get("cleanup_success") is True and checks and all(v is True for v in checks.values())
                and archive.get("expected_sha256_matches") is True,
                f"{name} current archive/query/trace/cleanup checks failed")
        pair_raw_refs += [ref(archive["path"], row["archive_sha256"]),
                          ref(archive["receipt"]["path"], row["receipt_sha256"])]

    protocol, protocol_ref = read(PROTOCOL_AUDIT_PATH, PROTOCOL_AUDIT_SHA)
    protocol_candidate = protocol.get("candidate", {})
    require(protocol.get("status") == "PASS_COMPONENTS_ONLY"
            and protocol.get("admission_eligible") is False
            and protocol.get("failed_check_count") == 0
            and len(protocol.get("checks", [])) == 2159
            and all(row.get("passed") is True for row in protocol.get("checks", []))
            and protocol_candidate.get("manifest_sha256") == "8740a33ff36acd330c80c6df459e748b2a99462036f114e07f098f4c7c1a5d74",
            "protocol run003 independent component audit is not a complete pass")
    protocol_archive_path = Path(protocol["archive"]["path"])
    protocol_archive_ref = ref(protocol_archive_path, protocol["archive"]["sha256"])
    protocol_sidecar_path = protocol_archive_path.with_name(protocol_archive_path.name.removesuffix(".tar.gz") + ".receipt.json")
    protocol_sidecar, protocol_sidecar_ref = read(protocol_sidecar_path, protocol["archive"]["receipt_sha256"])
    protocol_prep_path = ROOT / "evidence/qualification/platform-group-allocation-v1/checksum-requalification-v1/protocol-vm-run003-work/preparation-receipt.json"
    protocol_prep, protocol_prep_ref = read(protocol_prep_path, protocol.get("prep_receipt_sha256"))
    protocol_guard, protocol_guard_ref = read(protocol["host_guard"]["path"], protocol["host_guard"]["sha256"])
    require(protocol_sidecar.get("status") == "RESULTS_ARCHIVED"
            and protocol_sidecar.get("guest_exit_code") == 0
            and protocol_sidecar.get("archive_sha256") == protocol_archive_ref["sha256"]
            and protocol_prep.get("candidate", {}).get("source_freeze_sha256") == FREEZE
            and protocol_prep.get("candidate", {}).get("canonical_build_manifest_sha256") == MANIFEST
            and protocol_guard.get("status") == "PROCESS_EXITED"
            and protocol_guard.get("process_exit_code") == 0
            and protocol_guard.get("process_reaped") is True,
            "protocol run003 archive / sidecar / preparation / guard binding mismatch")

    al_audit, al_audit_ref = read(AL_AUDIT_PATH, AL_AUDIT_SHA)
    al_report, al_report_ref = read(AL_REPORT_PATH, AL_REPORT_SHA)
    al_prep, al_prep_ref = read(AL_PREP_PATH, AL_PREP_SHA)
    al_guard, al_guard_ref = read(AL_GUARD_PATH, AL_GUARD_SHA)
    root_review, al_root_review_ref = read(AL_ROOT_REVIEW_PATH, AL_ROOT_REVIEW_SHA)
    al_stderr_ref = ref(AL_STDERR_PATH, AL_STDERR_SHA)
    raw_body_ref = ref(RAW_BODY_PATH, RAW_BODY_SHA)
    normalized_body_ref = ref(NORMAL_BODY_PATH, NORMAL_BODY_SHA)
    al_candidate_manifest, al_candidate_ref = read(AL_CANDIDATE_DIR / "candidate-manifest.json",
                                                    al_audit.get("candidate_manifest_sha256"))
    copied_refs = [ref(item["path"], item["sha256"]) for item in al_audit.get("verified_copied_output_files", [])]
    require(al_audit.get("status") == "AL2023_PRESSURE_FIXTURE_COMPLETED_LOCAL_SCOPE_ONLY"
            and al_audit.get("classification") == "EXACT_PINNED_AL2023_HELPER_PRESSURE_FIXTURE_EVIDENCE_NOT_QUALIFICATION"
            and al_audit.get("admission_eligible") is False
            and al_audit.get("candidate_manifest_sha256") == al_candidate_ref["sha256"]
            and al_candidate_manifest.get("source_freeze_sha256") == FREEZE
            and al_candidate_manifest.get("canonical_build_manifest_sha256") == MANIFEST
            and al_candidate_manifest.get("production_helper_sha256") == "f03b554ddc5dc4885ec7ebebab0c360d340cfcb302ef2adec22707d58800ec12"
            and al_candidate_manifest.get("production_launcher_sha256") == "13b78ffc7cca4c437eca8d863d86effc230761a7c8f14d1d5296ddccbb9875bb"
            and al_candidate_manifest.get("pressure_probe_sha256") == "e46680e703a0b1cbdd03e56a0cb359ecab671068a27f55e8448478d0a77b9c91"
            and al_prep.get("candidate", {}).get("source_freeze_sha256") == FREEZE
            and al_prep.get("candidate", {}).get("build_manifest_sha256") == MANIFEST
            and al_prep.get("candidate", {}).get("manifest_sha256") == al_candidate_ref["sha256"]
            and al_prep.get("status") == "PREPARED_NOT_LAUNCHED"
            and al_prep.get("vm_launched") is False
            and al_guard.get("status") == "PROCESS_EXITED"
            and al_guard.get("process_exit_code") == 0 and al_guard.get("process_reaped") is True
            and al_audit.get("host_guard", {}).get("process_reaped") is True,
            "run012 audit identity, prep, or terminal guard mismatch")
    require(al_report.get("complete") is True and al_report.get("error") is None
            and al_report.get("qualification_state") == "UNQUALIFIED_FOR_COMBINED_64_MIB"
            and al_report.get("used_real_aws_credentials") is False
            and al_report.get("extension_exit_code") == 0 and al_report.get("probe_exit_code") == 0
            and al_report.get("runtime_events") == ["register", "subscribe", "invoke", "shutdown"]
            and al_report.get("runtime_done_sent_for") == "fixture-remote-request-1"
            and al_report.get("helper_launcher_rlimit") == {
                "requested_bytes": 41943040, "effective_bytes": 41943040,
                "hard_bytes": 41943040, "vm_size_before_bytes": 192512},
            "run012 fixture finalization, scope, runtime lifecycle, or RLIMIT readback mismatch")
    helper_snaps = al_report.get("helper_allocator_snapshots", [])
    overlap = al_report.get("simultaneous_pressure_overlap", {})
    require(len(helper_snaps) == 2
            and all(item.get("cap_bytes") == 32505856 and item.get("denied_allocations") == 0 for item in helper_snaps)
            and overlap.get("verified") is True
            and overlap.get("worker_capacity_bytes") == 16777216
            and overlap.get("worker_charged_peak_bytes_at_hold", 1 << 63) <= 16777216
            and overlap.get("s3_response_hold_ns", 0) > 0
            and all(sample.get("within_40_mib_vmsize") is True
                    for sample in overlap.get("helper_vm_samples_during_held_put", [])),
            "run012 simultaneous pressure snapshot is incomplete or exceeds configured limits")
    final_status = root_review.get("final_status", {})
    require(root_review.get("status") == "ROOT_REVIEWED_LOCAL_PRESSURE_DIAGNOSTIC"
            and root_review.get("source_report_sha256") == AL_REPORT_SHA
            and root_review.get("recorded_puts_verified") == 17
            and final_status.get("status_write_errors") == 0
            and final_status.get("accepted_batches") == 1 and final_status.get("exported_batches") == 1
            and final_status.get("remote_status_errors") == 0
            and final_status.get("helper_capture_incomplete_requests") == []
            and final_status.get("helper_capture_complete_requests") == ["fixture-remote-request-1"]
            and final_status.get("pending_files") == 0 and final_status.get("pending_bytes") == 0
            and final_status.get("receive_errors") == 0 and final_status.get("export_errors") == 0
            and final_status.get("malformed_batches") == 0 and final_status.get("unjoined_events") == 0
            and final_status.get("aws_drop_notifications") == 0
            and final_status.get("shutdown_flush_complete") is True
            and root_review.get("broken_pipe_scope", "").startswith("TLS request-line read before parsing a new HTTP request")
            and root_review.get("batch_global_false_semantics") == "ARCHIVED_THIS_BATCH_ONLY; not final invocation completeness"
            and root_review.get("main_campaign_admitted") is False,
            "root-reviewed terminal snapshot fields/caveats do not match exact pressure run")
    events = al_report.get("s3_events", [])
    raw_events = [e for e in events if e.get("key") == "campaigns/fixture-campaign/platform-raw/9234b476-cf83-431c-838c-a82ab03768fc/169f0a96-35a7-4a9f-8a52-5d99f3b5e3ef.json"]
    norm_events = [e for e in events if e.get("key") == "campaigns/fixture-campaign/requests/fixture-remote-request-1/platform/169f0a96-35a7-4a9f-8a52-5d99f3b5e3ef-fixture-remote-request-1.json"]
    raw_doc = json.loads(RAW_BODY_PATH.read_bytes())
    normal_doc = json.loads(NORMAL_BODY_PATH.read_bytes())
    require(len(events) == 17 and len(raw_events) == len(norm_events) == 1
            and raw_events[0].get("status") == norm_events[0].get("status") == 200
            and raw_events[0].get("bytes") == 160 and norm_events[0].get("bytes") == 529
            and raw_events[0].get("sha256") == RAW_BODY_SHA
            and norm_events[0].get("sha256") == NORMAL_BODY_SHA
            and [x.get("type") for x in raw_doc] == ["platform.runtimeDone", "platform.report"]
            and normal_doc.get("events") == raw_doc
            and normal_doc.get("raw_batch_key") == raw_events[0].get("key")
            and normal_doc.get("delivery_status") == "ARCHIVED_THIS_BATCH_ONLY"
            and normal_doc.get("global_capture_complete") is False,
            "raw/normalized platform snapshot bodies, order, or batch-only scope mismatch")

    contract, contract_ref = read(CONTRACT_PATH)
    require(contract.get("contract_id") == "lambda-granular-v3-remote-helper-telemetry-allocation-v1"
            and contract.get("requested_scope") and contract.get("accounting_envelope_bytes") == 56 * 1024**2
            and contract.get("unassigned_headroom_bytes") == 8 * 1024**2
            and contract.get("combined_allocation_cap_bytes") == 64 * 1024**2
            and contract.get("physical_rss_hard_cap") is False,
            "live allocation contract scope or cap changed")
    current_ref = ref(CANONICAL, args.canonical_sha256)
    old = json.loads(CANONICAL.read_text())
    candidate = copy.deepcopy(old)
    # The previous receipt's root review applies to the previous canonical bytes.
    if "root_review" in candidate:
        candidate["previous_receipt_root_review"] = candidate.pop("root_review")
    if "controller_only_rebind" in candidate:
        candidate["historical_controller_only_rebind"] = candidate.pop("controller_only_rebind")
    if "platform_group_fixture_evidence" in candidate:
        candidate["historical_platform_group_fixture_evidence"] = candidate.pop("platform_group_fixture_evidence")

    issuer_ref = ref(Path(__file__))
    evidence_refs = [freeze_ref, manifest_ref, build_terminal_ref, build_gate_ref, *verify_component_refs,
                     source_review_ref, source_patch_ref, *source_object_refs, package_review_ref,
                     package_action_ref, *package_object_refs, pair_ref, *pair_raw_refs, protocol_ref,
                     protocol_archive_ref, protocol_sidecar_ref, protocol_prep_ref, protocol_guard_ref,
                     al_audit_ref, al_report_ref, al_stderr_ref, al_prep_ref, al_guard_ref, *copied_refs,
                     al_root_review_ref, al_candidate_ref, raw_body_ref, normalized_body_ref, contract_ref,
                     issuer_ref]
    dedup = []
    seen = set()
    for item in evidence_refs:
        key = (item["path"], item["sha256"])
        if key not in seen:
            seen.add(key)
            dedup.append(item)
    pressure_evidence = {
        "classification": "AL2023_PRESSURE_FIXTURE_COMPLETED_LOCAL_SCOPE_ONLY_NOT_64_MIB_OR_AWS_QUALIFICATION",
        "audit": al_audit_ref,
        "fixture_report": al_report_ref,
        "candidate_manifest": al_candidate_ref,
        "preparation": al_prep_ref,
        "host_guard": al_guard_ref,
        "root_diagnostic_review": al_root_review_ref,
        "server_stderr_with_broken_pipe_diagnostic": al_stderr_ref,
        "platform_raw_body": raw_body_ref,
        "platform_normalized_body": normalized_body_ref,
        "verified_copied_output_files": copied_refs,
        "final_status_snapshot": final_status,
        "interpretation": {
            "fixture_report_complete_means": "the requested local fixture run and retained receipt completed",
            "platform_capture_scope": "ARCHIVED_THIS_BATCH_ONLY; global_capture_complete=false",
            "global_capture_complete": False,
            "broken_pipe": root_review["broken_pipe_scope"],
            "rss_claim": False,
            "combined_64_mib_qualified": False,
            "aws_qualification": False,
        },
    }
    delta = {
        "baseline_canonical_sha256": args.canonical_sha256,
        "baseline_source_freeze_sha256": source_review["baseline_freeze"]["sha256"],
        "changed_frozen_paths": expected_changed,
        "source_delta_review": source_review_ref,
        "source_delta_patch": source_patch_ref,
        "source_objects": source_object_refs,
        "limits_changed": False,
        "runtime_qualification_claimed_by_source_review": False,
        "scope": source_review["review"]["behavior"],
    }
    candidate.update({
        "qualification_stage": "LOCAL_PINNED_X86_READINESS",
        "architecture": "x86_64",
        "source_freeze_sha256": FREEZE,
        "build_manifest_sha256": MANIFEST,
        "worker_package_sha256": worker_sha,
        "telemetry_layer_sha256": layer_sha,
        "build_profiles": {
            "bootstrap_build_profile": manifest.get("bootstrap_build_profile"),
            "extension_build_profile": manifest.get("extension_build_profile"),
            "extension_profile_override": manifest.get("extension_profile_override"),
        },
        "contract_id": contract["contract_id"],
        "outcome": "PASS",
        "covered_scope": list(contract["requested_scope"]),
        "accounting_envelope_bytes": 56 * 1024**2,
        "unassigned_headroom_bytes": 8 * 1024**2,
        "combined_allocation_cap_bytes": 64 * 1024**2,
        "physical_rss_hard_cap": False,
        "remote_trace_memory_identity": expected_identity,
        "canonical_receipt_precondition_sha256": args.canonical_sha256,
        "review_script_sha256": issuer_ref["sha256"],
        "main_campaign_admitted": False,
        "full_truststore_pressure_evidence": pressure_evidence,
        "local_readiness_source_delta": delta,
        "qualification_evidence_index": {
            "q3_q9_archive_audit": pair_ref,
            "six_case_protocol_audit": protocol_ref,
            "package_identity_review": package_review_ref,
            "root_source_delta_review": source_review_ref,
            "al2023_pressure_fixture_audit": al_audit_ref,
            "al2023_pressure_root_diagnostic_review": al_root_review_ref,
        },
        "platform_event_batch_snapshot_evidence": {
            "raw_body": raw_body_ref,
            "normalized_body": normalized_body_ref,
            "semantics": "ARCHIVED_THIS_BATCH_ONLY; global_capture_complete=false",
        },
        "decision": (
            "Candidate for LOCAL_PINNED_X86_READINESS on the exact reviewed source/build, supported by current "
            "Q3/Q9 archive and six-case component audits plus the root-reviewed AL2023 local simultaneous-pressure "
            "fixture. Run012 records successful fixture finalization and an archived two-event platform batch; it "
            "does not establish global platform capture, AWS behavior, a physical RSS cap, full 64 MiB saturation, "
            "or main-campaign admission. The TLS request-line BrokenPipe diagnostic remains explicitly recorded."
        ),
        "evidence": dedup,
        "created_utc": datetime.now(timezone.utc).isoformat(),
    })
    require(candidate.get("qualification_stage") == "LOCAL_PINNED_X86_READINESS"
            and candidate.get("contract_id") == contract["contract_id"]
            and set(contract["requested_scope"]).issubset(set(candidate["covered_scope"]))
            and candidate.get("outcome") == "PASS"
            and candidate.get("main_campaign_admitted") is False,
            "candidate does not satisfy the live receipt schema and bounded scope")
    require(all(ref(item["path"], item["sha256"])["bytes"] == item["bytes"] for item in dedup),
            "one or more candidate evidence refs failed final rehash")
    payload = (json.dumps(candidate, indent=2, sort_keys=True) + "\n").encode()
    fd = os.open(OUTPUT, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as stream:
        stream.write(payload)
        stream.flush()
        os.fsync(stream.fileno())
    print(json.dumps({"candidate": str(OUTPUT.relative_to(ROOT)),
                      "sha256": hashlib.sha256(payload).hexdigest(),
                      "evidence_count": len(dedup), "main_campaign_admitted": False,
                      "canonical_modified": False, "root_review_required_before_promotion": True}, indent=2))


if __name__ == "__main__":
    main()
