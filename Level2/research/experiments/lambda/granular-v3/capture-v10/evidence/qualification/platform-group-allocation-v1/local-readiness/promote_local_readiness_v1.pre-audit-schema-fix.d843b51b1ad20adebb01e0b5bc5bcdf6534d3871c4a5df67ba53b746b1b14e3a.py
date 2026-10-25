#!/usr/bin/env python3
"""Root-review-gated promoter for the local platform-group readiness receipt.

Never execute before independent root review of the exact candidate and active
canonical hashes. Promotion preserves the active receipt by content hash, writes
an approved copy, atomically replaces canonical, and runs the live build gate;
gate failure restores the original canonical bytes.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import tarfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
BASE = Path(__file__).resolve().parent
CANONICAL = ROOT / "evidence/qualification/telemetry-allocation-x86.json"
HISTORY = ROOT / "evidence/qualification/history"
EXPECTED_FREEZE = "8b178c97e102f3bbe6390e0a07987d7525b4bd4d7d8beb4958ad6a54a8761eb3"
EXPECTED_MANIFEST = "058aa84b25035fde26c1d0fd7881160712b81d3eb84ea7f23eeabe03b3814976"
EXPECTED_CANONICAL = "1d11d11b7d832ddab2d212ef786dc216d085f9f57dbf4fd69b69589b56e90ddd"
EXPECTED_SOURCE_DELTA_REVIEW = "76988c9a1c56abefb5f82bdbd0d17b887a8c417d1792be8a0edd080a6fd26a8c"
EXPECTED_SOURCE_DELTA_PATCH = "7fab1dd7b8a07537fea48e3159f0a4453783782a9a84fe798416f1b97175c00c"
EXPECTED_PRESSURE_CANDIDATE_ID = "current-platform-group-full-pressure-v2"
EXPECTED_PRESSURE_CANDIDATE_MANIFEST = "a87cd682a1528ceb30bee618b6974485f0788c8425f1bf5465987a642f1a4120"
EXPECTED_PRESSURE_CANDIDATE_BYTES = 201198
EXPECTED_PRESSURE_CANDIDATE_PATH = ROOT / "evidence/qualification/platform-group-allocation-v1/full-pressure/candidate-run002"
EXPECTED_SOURCE_DELTA_ACTION = "d9ee685eea918e5f2707133f384ae20cdeac85ae2a5d235017c2e02aea52ab6a"
EXPECTED_PROBE_REUSE_RECEIPT = "bc9104768cf1874ece6bb9cd55c6a93b083402f120ccf71d6df27cdbc05c3dff"
EXPECTED_PROBE_REUSE_RECORD = "c58100b2ae636c64c18c75251853800710c0a94ed9414f575153f6fcf63ed67b"
EXPECTED_GUEST_PREFLIGHT_TERMINAL = "b34bc35f6697c83120c0da6c57b491cf7065b283116b73f1806feec099e4bb35"
EXPECTED_GUEST_PREFLIGHT_STDOUT = "c9b6d200950ee824bb63c4d65a405aaabec4252afe8f3ee54c5deb20e5af85d1"
EXPECTED_GUEST_PREFLIGHT_EXIT = "bd2f3c138c4fb4a4bafb5d3ca81c01aef00ccb162b184907c8472125619a3538"
EXPECTED_PLATFORM_AUDIT = "1128ee0f6264215cf20b36a60c41299e9d2ef97e2791dd4409da9c65b3e7a33e"
EXPECTED_PLATFORM_CANDIDATE = "efa263d0658a4460610b14f4210e805a421365cf6da65c9ca8e7e7b77ce83937"
EXPECTED_PLATFORM_ARCHIVE = "966eb34f29a551f78f1b39420039f71f0fae864f4ff7be7db198026abb6547ad"
EXPECTED_PLATFORM_SIDECAR = "d3c26a70dd2b742a1169355141f0b91f3518cc8a893e7105c2b5a9139007a4e3"
EXPECTED_PLATFORM_HARNESS = "4717d5fa6dc8cbf911990947a984a24c4ea7d5e832275bd2a5c938d36df497c0"
EXPECTED_PLATFORM_PREPARATION = "f0b5699fdabcf70387d1c6b75ba3f3c555871f65532e883770995ff9610d4132"
EXPECTED_PLATFORM_GUARD = "270e3813db77cd7b79309c0b465998cf6ae9c339ae7ee633e739b690d88db29c"


EXPECTED_PRESSURE_AUDIT_PATH = ROOT / "evidence/qualification/platform-group-allocation-v1/full-pressure/independent-audit-run002-v1.json"
EXPECTED_PRESSURE_AUDIT_SHA = "2706be9a0dd4f2deda1f3bf11b1b8ab38855825240ec12d7a348f98f9770273b"
EXPECTED_PRESSURE_ARCHIVE_PATH = ROOT / "evidence/qualification/platform-group-allocation-v1/full-pressure/run002-output/full-truststore-v1-run-002-9009e416-365f-4341-9a2b-7bce9937d66d.tar.gz"
EXPECTED_PRESSURE_ARCHIVE_SHA = "dd8e3560529a840c16d7b39efb16dfc20d221fa99f9e30903dd93fd6ad9adebe"
EXPECTED_PRESSURE_SIDECAR_PATH = ROOT / "evidence/qualification/platform-group-allocation-v1/full-pressure/run002-output/full-truststore-v1-run-002-9009e416-365f-4341-9a2b-7bce9937d66d.receipt.json"
EXPECTED_PRESSURE_SIDECAR_SHA = "302c384690b3bda76661a71c3a52c6c434c4c48c56adb449bc71b73fb26df05d"
EXPECTED_PRESSURE_PREPARATION_PATH = ROOT / "evidence/qualification/platform-group-allocation-v1/full-pressure/run002-work/preparation-receipt.json"
EXPECTED_PRESSURE_PREPARATION_SHA = "bff9c8d7c4ef94562d02fa9f1bcc7d72ab8cfe5748dabf81b25acd2860610014"
EXPECTED_PRESSURE_GUARD_PATH = ROOT / "evidence/qualification/platform-group-allocation-v1/full-pressure/run002-work/host-guard-simultaneous-full-truststore-v1-run-002.json"
EXPECTED_PRESSURE_GUARD_SHA = "360898812fe366d8034c734ed6e997f07e00159c3ea27e283dcade810af64d40"
EXPECTED_POSTPRESSURE_EVENTS = "79563fbaabe892d538f75fe14f768d66757403ae4c4e02c50330ebb69bfff4eb"


def sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def verify_ref(item: dict) -> Path:
    path = Path(item["path"])
    path = path if path.is_absolute() else ROOT / path
    if path.is_symlink() or not path.is_file() or path.stat().st_size != item.get("bytes") or sha(path) != item.get("sha256"):
        raise RuntimeError(f"EVIDENCE_REFERENCE_INVALID:{path}")
    if "archive_member" in item:
        with tarfile.open(path, "r:gz") as tf:
            member = tf.getmember(item["archive_member"])
            content = tf.extractfile(member).read()
        if len(content) != item.get("member_bytes") or hashlib.sha256(content).hexdigest() != item.get("member_sha256"):
            raise RuntimeError(f"ARCHIVE_MEMBER_REFERENCE_INVALID:{item['archive_member']}")
    return path


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--candidate-sha256", required=True)
    ap.add_argument("--canonical-sha256", required=True)
    ap.add_argument("--root-review", action="store_true",
                    help="assert independent root review of these exact candidate/canonical bytes")
    args = ap.parse_args()
    if not args.root_review:
        raise RuntimeError("ROOT_REVIEW_REQUIRED")
    candidate_path = BASE / "local-readiness-candidate-v1.json"
    approved_path = BASE / "local-readiness-approved-v1.json"
    promotion_path = BASE / "local-readiness-promotion-v1.json"
    if approved_path.exists() or promotion_path.exists():
        raise RuntimeError("PROMOTION_ALREADY_RECORDED")
    if sha(candidate_path) != args.candidate_sha256:
        raise RuntimeError("CANDIDATE_BYTES_CHANGED")
    if (args.canonical_sha256 != EXPECTED_CANONICAL or CANONICAL.is_symlink()
            or not CANONICAL.is_file() or sha(CANONICAL) != args.canonical_sha256):
        raise RuntimeError("CANONICAL_PRECONDITION_CHANGED")
    original = CANONICAL.read_bytes()
    candidate = json.loads(candidate_path.read_text())
    if (candidate.get("qualification_stage") != "LOCAL_PINNED_X86_READINESS"
            or candidate.get("outcome") != "PASS" or candidate.get("main_campaign_admitted") is not False
            or candidate.get("source_freeze_sha256") != EXPECTED_FREEZE
            or candidate.get("build_manifest_sha256") != EXPECTED_MANIFEST
            or candidate.get("canonical_receipt_precondition_sha256") != args.canonical_sha256
            or not candidate.get("evidence")):
        raise RuntimeError("CANDIDATE_SCHEMA_OR_IDENTITY_INVALID")
    pressure = candidate.get("full_truststore_pressure_evidence", {})
    if set(pressure) != {"audit", "archive", "sidecar", "preparation", "host_guard", "candidate_manifest",
                         "probe_reuse_receipt", "probe_reuse_equivalence", "probe_reuse_preparation_report",
                         "guest_input_preflight_terminal", "guest_input_preflight_stdout", "guest_input_preflight_exit",
                         "postpressure_platform_event_audit"}:
        raise RuntimeError("CURRENT_FULL_TRUSTSTORE_PRESSURE_REFERENCES_MISSING")
    pressure_audit_path = verify_ref(pressure["audit"])
    pressure_audit = json.loads(pressure_audit_path.read_text())
    if (pressure_audit.get("status") != "SUPPLEMENTAL_PRESSURE_PROTOCOL_PASS_NOT_ADMISSION"
            or pressure_audit.get("narrow_pass") is not True
            or pressure_audit.get("admission_eligible") is not False
            or pressure_audit.get("combined_64_mib_qualified") is not False
            or len(pressure_audit.get("checks", {})) != 25
            or not pressure_audit["checks"] or not all(pressure_audit["checks"].values())
            or pressure_audit.get("independent_audit", {}).get("source_freeze_sha256") != EXPECTED_FREEZE
            or pressure_audit.get("independent_audit", {}).get("build_manifest_sha256") != EXPECTED_MANIFEST
            or pressure_audit.get("independent_audit", {}).get("candidate_manifest_sha256") != EXPECTED_PRESSURE_CANDIDATE_MANIFEST
            or pressure_audit.get("archive_integrity", {}).get("archive_sha256") != pressure["archive"].get("sha256")
            or pressure_audit.get("archive_integrity", {}).get("archive_bytes") != pressure["archive"].get("bytes")
            or pressure_audit.get("archive_integrity", {}).get("hashes_match") is not True):
        raise RuntimeError("CURRENT_FULL_TRUSTSTORE_PRESSURE_PASS_REQUIRED")
    pressure_refs_verified = {key: verify_ref(value) for key, value in pressure.items()}
    for key, expected_path, expected_sha in (
            ("audit", EXPECTED_PRESSURE_AUDIT_PATH, EXPECTED_PRESSURE_AUDIT_SHA),
            ("archive", EXPECTED_PRESSURE_ARCHIVE_PATH, EXPECTED_PRESSURE_ARCHIVE_SHA),
            ("sidecar", EXPECTED_PRESSURE_SIDECAR_PATH, EXPECTED_PRESSURE_SIDECAR_SHA),
            ("preparation", EXPECTED_PRESSURE_PREPARATION_PATH, EXPECTED_PRESSURE_PREPARATION_SHA),
            ("host_guard", EXPECTED_PRESSURE_GUARD_PATH, "360898812fe366d8034c734ed6e997f07e00159c3ea27e283dcade810af64d40")):
        if (Path(pressure[key]["path"]).resolve() != expected_path.resolve()
                or pressure[key]["sha256"] != expected_sha):
            raise RuntimeError(f"CURRENT_FULL_TRUSTSTORE_RUN002_EVIDENCE_PIN_MISMATCH:{key}")
    if (pressure_audit.get("independent_audit", {}).get("archive_sha256") != pressure["archive"].get("sha256")
            or pressure_audit.get("independent_audit", {}).get("host_guard_receipt_sha256") != pressure["host_guard"].get("sha256")):
        raise RuntimeError("CURRENT_FULL_TRUSTSTORE_PRESSURE_BINDING_INVALID")
    pressure_sidecar = json.loads(verify_ref(pressure["sidecar"]).read_text())
    pressure_prep = json.loads(verify_ref(pressure["preparation"]).read_text())
    pressure_manifest = json.loads(verify_ref(pressure["candidate_manifest"]).read_text())
    pressure_guard = json.loads(verify_ref(pressure["host_guard"]).read_text())
    if (pressure["candidate_manifest"].get("sha256") != EXPECTED_PRESSURE_CANDIDATE_MANIFEST
            or pressure["candidate_manifest"].get("bytes") != EXPECTED_PRESSURE_CANDIDATE_BYTES
            or pressure_manifest.get("candidate_id") != EXPECTED_PRESSURE_CANDIDATE_ID
            or pressure_manifest.get("source_freeze_sha256") != EXPECTED_FREEZE
            or pressure_manifest.get("canonical_build_manifest_sha256") != EXPECTED_MANIFEST
            or pressure_manifest.get("canonical_build_action_id") != "03ebeba75d084672aa2d8708528c9261"
            or pressure_manifest.get("canonical_build", {}).get("package_sha256") != "eef900621130f138f19a8b3c45730bb2320ea5c2cff59d380671e12b5e0ed304"
            or pressure_manifest.get("canonical_build", {}).get("telemetry_layer_sha256") != "92fe600af0b297c76dd25cdd26d3e79003665def9847be27af55167669f72dba"
            or pressure_prep.get("candidate_id") != EXPECTED_PRESSURE_CANDIDATE_ID
            or pressure_prep.get("candidate_manifest_sha256") != EXPECTED_PRESSURE_CANDIDATE_MANIFEST
            or pressure_prep.get("admission_eligible") is not False
            or Path(pressure_prep.get("candidate_path", "")).resolve() != EXPECTED_PRESSURE_CANDIDATE_PATH.resolve()
            or pressure_sidecar.get("status") != "RESULTS_ARCHIVED"
            or pressure_sidecar.get("guest_exit_code") != 0
            or pressure_sidecar.get("candidate_id") != EXPECTED_PRESSURE_CANDIDATE_ID
            or pressure_sidecar.get("archive_sha256") != pressure["archive"].get("sha256")
            or pressure_sidecar.get("archive_bytes") != pressure["archive"].get("bytes")
            or pressure_sidecar.get("admission_eligible") is not False
            or pressure_guard.get("status") != "PROCESS_EXITED"
            or pressure_guard.get("process_exit_code") != 0 or pressure_guard.get("process_reaped") is not True
            or pressure_guard.get("phase") != "simultaneous-full-truststore-v1-run-002"):
        raise RuntimeError("CURRENT_FULL_TRUSTSTORE_CANDIDATE_PREPARATION_BINDING_INVALID")
    reuse = json.loads(verify_ref(pressure["probe_reuse_receipt"]).read_text())
    equivalence = json.loads(verify_ref(pressure["probe_reuse_equivalence"]).read_text())
    reuse_report = json.loads(verify_ref(pressure["probe_reuse_preparation_report"]).read_text())
    preflight_terminal = json.loads(verify_ref(pressure["guest_input_preflight_terminal"]).read_text())
    preflight_stdout = verify_ref(pressure["guest_input_preflight_stdout"]).read_text()
    preflight_exit = json.loads(verify_ref(pressure["guest_input_preflight_exit"]).read_text())
    preflight_lines = [json.loads(line) for line in preflight_stdout.splitlines() if line.strip()]
    if (pressure["probe_reuse_receipt"].get("sha256") != EXPECTED_PROBE_REUSE_RECEIPT
            or pressure["probe_reuse_equivalence"].get("sha256") != EXPECTED_PROBE_REUSE_RECORD
            or reuse.get("status") != "REUSED_IDENTICAL_BINARY_NOT_RUN_NOT_RUNTIME_QUALIFIED"
            or reuse.get("source_inputs_unchanged") is not True
            or reuse.get("source_hashes_before_sha256") != reuse.get("source_hashes_after_sha256")
            or reuse.get("source_freeze_sha256") != EXPECTED_FREEZE
            or reuse.get("build_binding", {}).get("build_manifest_sha256") != EXPECTED_MANIFEST
            or reuse.get("source_file_count") != 18
            or equivalence.get("status") != "INPUT_EQUIVALENCE_PROVED_FOR_REUSE_ONLY"
            or equivalence.get("probe_execution") != "NOT_RUN"
            or equivalence.get("rust_compile_inputs_old_and_current_sha256_equal") is not True
            or "src/bin/telemetry_extension.rs" not in equivalence.get("excluded_changed_inputs", [])
            or equivalence.get("current_source_freeze_sha256") != EXPECTED_FREEZE
            or equivalence.get("current_canonical_build_manifest_sha256") != EXPECTED_MANIFEST
            or reuse_report.get("status") != "PRESSURE_PROBE_REUSE_VERIFIED_ONLY_BUNDLE_AND_GUEST_PREPARATION_PENDING"
            or reuse_report.get("reuse_receipt_sha256") != EXPECTED_PROBE_REUSE_RECEIPT
            or preflight_terminal.get("status") != "SUCCEEDED" or preflight_terminal.get("exit_code") != 0
            or preflight_exit.get("exit_code") != 0 or len(preflight_lines) != 2
            or preflight_lines[1].get("candidate_sha256") != EXPECTED_PRESSURE_CANDIDATE_MANIFEST
            or preflight_lines[1].get("candidate_bytes") != EXPECTED_PRESSURE_CANDIDATE_BYTES
            or preflight_lines[1].get("exact_guest_input_preflight") != "PASS"
            or preflight_lines[1].get("runtime_executed") is not False):
        raise RuntimeError("CURRENT_PRESSURE_PROBE_REUSE_OR_GUEST_INPUT_PREFLIGHT_INVALID")
    postpressure_events = json.loads(verify_ref(pressure["postpressure_platform_event_audit"]).read_text())
    expected_postpressure_checks = {
        "normalized_platform_put_exact_key_status_body_hash",
        "normalized_records_link_exact_raw_batch_and_events",
        "platform_puts_follow_successfully_released_held_chunk",
        "raw_events_json_match_runtime_done_and_report",
        "raw_platform_put_exact_key_status_body_hash",
        "runtime_completion_and_helper_shutdown_clean",
        "telemetry_batch_ack_matches_raw_body",
    }
    if (pressure["postpressure_platform_event_audit"].get("sha256") != EXPECTED_POSTPRESSURE_EVENTS
            or postpressure_events.get("status") != "PASS_SUPPLEMENTAL_POSTPRESSURE_PLATFORM_EVENT_ARCHIVE_CHECK"
            or postpressure_events.get("all_checks_pass") is not True
            or postpressure_events.get("admission_eligible") is not False
            or set(postpressure_events.get("checks", {})) != expected_postpressure_checks
            or not all(postpressure_events["checks"].values())
            or postpressure_events.get("archive_sha256") != EXPECTED_PRESSURE_ARCHIVE_SHA
            or postpressure_events.get("raw_platform_event", {}).get("member") != "pressure-overlap/uploaded-objects/object-0012.body"
            or postpressure_events.get("raw_platform_event", {}).get("sha256") != "b44fd376f13aeb4b7d8064040440d0dc0717049e9c3afe3bc6625092b3b49b7f"
            or postpressure_events.get("normalized_platform_event", {}).get("member") != "pressure-overlap/uploaded-objects/object-0013.body"
            or postpressure_events.get("normalized_platform_event", {}).get("sha256") != "32b551cf8793981f538219ddaf01dd054f6e8dfb3ca65684089512c87cd3674a"
            or postpressure_events.get("helper_final_workspace_cleanup") is not True
            or postpressure_events.get("helper_status") != "COMPLETE"):
        raise RuntimeError("CURRENT_POSTPRESSURE_PLATFORM_EVENT_AUDIT_INVALID")
    prep_path = Path(pressure["preparation"]["path"])
    prep_path = prep_path if prep_path.is_absolute() else ROOT / prep_path
    archive_path = Path(pressure["archive"]["path"])
    archive_path = archive_path if archive_path.is_absolute() else ROOT / archive_path
    with tarfile.open(archive_path, "r:gz") as tf:
        prep_members = [m for m in tf.getmembers() if m.name.endswith("/preparation-receipt.json")]
        if len(prep_members) != 1 or tf.extractfile(prep_members[0]).read() != prep_path.read_bytes():
            raise RuntimeError("CURRENT_FULL_TRUSTSTORE_ARCHIVE_PREPARATION_MISMATCH")
    source_delta = candidate.get("local_readiness_source_delta", {})
    delta_review_ref = source_delta.get("source_delta_review", {})
    delta_patch_ref = source_delta.get("source_delta_patch", {})
    delta_action_ref = source_delta.get("source_delta_review_action", {})
    if (delta_review_ref.get("sha256") != EXPECTED_SOURCE_DELTA_REVIEW
            or delta_patch_ref.get("sha256") != EXPECTED_SOURCE_DELTA_PATCH
            or delta_action_ref.get("sha256") != EXPECTED_SOURCE_DELTA_ACTION):
        raise RuntimeError("ROOT_REVIEWED_SOURCE_DELTA_REFERENCES_MISSING")
    delta_review = json.loads(verify_ref(delta_review_ref).read_text())
    verify_ref(delta_patch_ref)
    delta_action = json.loads(verify_ref(delta_action_ref).read_text())
    if (delta_review.get("status") != "ROOT_REVIEWED_SOURCE_DELTA"
            or delta_review.get("changed_frozen_paths") != ["src/bin/telemetry_extension.rs"]
            or delta_review.get("limits_changed") is not False
            or delta_review.get("worker_ownership_change") is not False
            or delta_review.get("runtime_qualification_claimed") is not False
            or delta_review.get("diff", {}).get("sha256") != EXPECTED_SOURCE_DELTA_PATCH
            or delta_review.get("current_freeze", {}).get("sha256") != EXPECTED_FREEZE
            or delta_review.get("baseline_freeze", {}).get("sha256") != "04fd8471cdc116e9a30d2bb4331c000ba59b4222145a129f3dcb720950897cce"
            or delta_action.get("status") != "SUCCEEDED" or delta_action.get("exit_code") != 0):
        raise RuntimeError("ROOT_REVIEWED_SOURCE_DELTA_CONTENT_INVALID")
    component = candidate.get("qualification_evidence_index", {})
    if set(component) != {"paired_run_audit", "six_case_protocol_audit", "package_identity_review",
                         "platform_batch_fixture_audit"}:
        raise RuntimeError("CURRENT_COMPONENT_AUDIT_REFERENCES_MISSING")
    component_docs = {key: json.loads(verify_ref(item).read_text()) for key, item in component.items()}
    pair = component_docs["paired_run_audit"]
    if (pair.get("status") != "PAIRED_ARCHIVES_AUDITED"
            or pair.get("build") != {"action_id": "03ebeba75d084672aa2d8708528c9261",
                "manifest_sha256": EXPECTED_MANIFEST, "source_freeze_sha256": EXPECTED_FREEZE}):
        raise RuntimeError("CURRENT_Q3_Q9_AUDIT_BINDING_INVALID")
    for name, count in (("Q3", 200915), ("Q9", 302859)):
        row = pair.get("runs", {}).get(name, {})
        if (row.get("trace_audit", {}).get("complete") is not True
                or row.get("trace_audit", {}).get("decoded_trace_record_count") != count
                or row.get("archive", {}).get("receipt", {}).get("guest_exit_code") != 0
                or row.get("identity", {}).get("build") != "eef900621130f138f19a8b3c45730bb2320ea5c2cff59d380671e12b5e0ed304"):
            raise RuntimeError(f"CURRENT_{name}_AUDIT_BINDING_INVALID")
    protocol = component_docs["six_case_protocol_audit"]
    if (protocol.get("result") != "PASS_COMPONENTS_ONLY"
            or protocol.get("identities", {}).get("canonical_build_manifest_sha256") != EXPECTED_MANIFEST
            or protocol.get("identities", {}).get("source_freeze_sha256") != EXPECTED_FREEZE
            or len(protocol.get("suite_summary", {}).get("cases", [])) != 6
            or protocol.get("suite_summary", {}).get("combined_64_mib_qualified") is not False
            or protocol.get("suite_summary", {}).get("admission_eligible") is not False):
        raise RuntimeError("CURRENT_SIX_CASE_COMPONENT_AUDIT_INVALID")
    package = component_docs["package_identity_review"]
    if (package.get("manifest_sha256") != EXPECTED_MANIFEST
            or package.get("source_freeze_sha256") != EXPECTED_FREEZE
            or package.get("runtime_qualification_claimed") is not False):
        raise RuntimeError("CURRENT_PACKAGE_REVIEW_INVALID")
    fixture = component_docs["platform_batch_fixture_audit"]
    fixture_detail = {row.get("name"): row.get("detail") for row in fixture.get("checks", [])}
    fixture_candidate_detail = fixture_detail.get("candidate_scope_and_build_binding", {})
    fixture_normalized = fixture_detail.get("saved_normalized_json_and_hash", {}).get("reported", {})
    fixture_tls = fixture_detail.get("tls_put_records_and_response_completion", {}).get("puts", [])
    fixture_raw_batch = fixture_detail.get("raw_input_two_event_identity", {}).get("detail", {})
    fixture_raw_put = fixture_detail.get("saved_raw_put_bytes_and_hash", {}).get("detail", {}).get("reported", {})
    fixture_receipt = fixture_detail.get("archive_receipt_binding", {}).get("receipt", {})
    platform_refs = candidate.get("platform_group_fixture_evidence", {})
    if set(platform_refs) != {"audit", "candidate_manifest", "archive", "sidecar", "harness", "preparation", "host_guard"}:
        raise RuntimeError("CURRENT_PLATFORM_GROUP_FIXTURE_REFERENCES_MISSING")
    platform_paths = {key: verify_ref(item) for key, item in platform_refs.items()}
    fixture_manifest = json.loads(platform_paths["candidate_manifest"].read_text())
    fixture_sidecar = json.loads(platform_paths["sidecar"].read_text())
    fixture_prep = json.loads(platform_paths["preparation"].read_text())
    fixture_guard = json.loads(platform_paths["host_guard"].read_text())
    if (platform_refs["audit"].get("sha256") != EXPECTED_PLATFORM_AUDIT
            or platform_refs["candidate_manifest"].get("sha256") != EXPECTED_PLATFORM_CANDIDATE
            or platform_refs["archive"].get("sha256") != EXPECTED_PLATFORM_ARCHIVE
            or platform_refs["sidecar"].get("sha256") != EXPECTED_PLATFORM_SIDECAR
            or platform_refs["harness"].get("sha256") != EXPECTED_PLATFORM_HARNESS
            or platform_refs["preparation"].get("sha256") != EXPECTED_PLATFORM_PREPARATION
            or platform_refs["host_guard"].get("sha256") != EXPECTED_PLATFORM_GUARD
            or fixture.get("audit_status") != "PASS" or fixture.get("pass_count") != 34
            or fixture.get("fail_count") != 0 or fixture.get("incomplete_count") != 0
            or any(row.get("status") != "PASS" for row in fixture.get("checks", []))
            or fixture.get("candidate_manifest_sha256") != EXPECTED_PLATFORM_CANDIDATE
            or fixture_candidate_detail.get("source_freeze_sha256") != EXPECTED_FREEZE
            or fixture_candidate_detail.get("build_manifest_sha256") != EXPECTED_MANIFEST
            or fixture_candidate_detail.get("derived_harness_sha256") != EXPECTED_PLATFORM_HARNESS
            or fixture_manifest.get("candidate_id") != "platform-group-allocation-current-8b178c97-v6"
            or fixture_manifest.get("build_manifest_sha256") != EXPECTED_MANIFEST
            or fixture_manifest.get("derived_harness_sha256") != EXPECTED_PLATFORM_HARNESS
            or fixture_manifest.get("admission_eligible") is not False
            or fixture_normalized.get("event_count") != 2
            or fixture_normalized.get("events_equal_input") is not True
            or fixture_normalized.get("response_released") is not True
            or fixture_normalized.get("held_response_ns", 0) <= 0
            or fixture_normalized.get("sha256") != "6c6cfb94f7aaef5ac30e05c4890302910e4d83ad1708b35fa998c059284b48a8"
            or fixture_normalized.get("tls") != "TLSv1.3" or len(fixture_tls) != 2
            or any(row.get("completed") is not True or row.get("tls") != "TLSv1.3" for row in fixture_tls)
            or fixture_raw_batch.get("raw_sha256") != "b44fd376f13aeb4b7d8064040440d0dc0717049e9c3afe3bc6625092b3b49b7f"
            or fixture_raw_put.get("sha256") != "b44fd376f13aeb4b7d8064040440d0dc0717049e9c3afe3bc6625092b3b49b7f"
            or fixture_raw_put.get("bytes") != 160
            or fixture_receipt.get("archive_sha256") != EXPECTED_PLATFORM_ARCHIVE
            or fixture_sidecar.get("status") != "RESULTS_ARCHIVED"
            or fixture_sidecar.get("guest_exit_code") != 0
            or fixture_sidecar.get("admission_eligible") is not False
            or fixture_sidecar.get("archive_sha256") != EXPECTED_PLATFORM_ARCHIVE
            or fixture_sidecar.get("candidate_manifest_sha256") != EXPECTED_PLATFORM_CANDIDATE
            or fixture_prep.get("candidate_manifest_sha256") != EXPECTED_PLATFORM_CANDIDATE
            or fixture_prep.get("source_freeze_sha256") != EXPECTED_FREEZE
            or fixture_prep.get("build_manifest_sha256") != EXPECTED_MANIFEST
            or fixture_guard.get("status") != "PROCESS_EXITED"
            or fixture_guard.get("process_exit_code") != 0 or fixture_guard.get("process_reaped") is not True
            or fixture_guard.get("phase") != "platform-group-allocation-run-006"):
        raise RuntimeError("CURRENT_PLATFORM_GROUP_FIXTURE_AUDIT_OR_RAW_BINDING_INVALID")
    evidence = []
    seen = set()
    for item in candidate["evidence"]:
        path = verify_ref(item)
        if path.resolve() == CANONICAL.resolve():
            if item.get("sha256") != args.canonical_sha256:
                raise RuntimeError("CANONICAL_REFERENCE_MISMATCH")
            item = {**item, "path": str((HISTORY / f"telemetry-allocation-x86.json.{args.canonical_sha256}.json").relative_to(ROOT))}
        key = (item.get("path"), item.get("sha256"), item.get("archive_member"))
        if key not in seen:
            evidence.append(item)
            seen.add(key)
    evidence_keys = {(item.get("path"), item.get("sha256")) for item in evidence}
    for item in pressure.values():
        if (item.get("path"), item.get("sha256")) not in evidence_keys:
            raise RuntimeError("PRESSURE_REFERENCE_NOT_INCLUDED_IN_CANDIDATE_EVIDENCE")
    for item in component.values():
        if (item.get("path"), item.get("sha256")) not in evidence_keys:
            raise RuntimeError("COMPONENT_REFERENCE_NOT_INCLUDED_IN_CANDIDATE_EVIDENCE")
    for item in platform_refs.values():
        if (item.get("path"), item.get("sha256")) not in evidence_keys:
            raise RuntimeError("PLATFORM_GROUP_FIXTURE_REFERENCE_NOT_INCLUDED_IN_CANDIDATE_EVIDENCE")
    for item in (delta_review_ref, delta_patch_ref, delta_action_ref):
        if (item.get("path"), item.get("sha256")) not in evidence_keys:
            raise RuntimeError("SOURCE_DELTA_REFERENCE_NOT_INCLUDED_IN_CANDIDATE_EVIDENCE")
    if not evidence:
        raise RuntimeError("EMPTY_EVIDENCE_LIST")
    if not all(p.is_file() for p in pressure_refs_verified.values()):
        raise RuntimeError("CURRENT_FULL_TRUSTSTORE_PRESSURE_REFERENCE_INVALID")

    HISTORY.mkdir(exist_ok=True)
    history_path = HISTORY / f"telemetry-allocation-x86.json.{args.canonical_sha256}.json"
    try:
        fd = os.open(history_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        if history_path.read_bytes() != original:
            raise RuntimeError("HASH_HISTORY_COLLISION")
    else:
        with os.fdopen(fd, "wb") as f:
            f.write(original)
            f.flush()
            os.fsync(f.fileno())
    if sha(history_path) != args.canonical_sha256:
        raise RuntimeError("HASH_HISTORY_VERIFY_FAILED")

    candidate["evidence"] = evidence
    candidate["created_utc"] = datetime.now(timezone.utc).isoformat()
    candidate["decision"] = (
        "Root accepts the exact current build for LOCAL_PINNED_X86_READINESS under the finite additive "
        "16 MiB worker telemetry heap plus 40 MiB helper address-space envelope. Evidence is local component "
        "evidence only; it establishes neither a physical RSS cap, full 64 MiB saturation, AWS qualification, "
        "nor main-campaign admission."
    )
    candidate["root_review"] = {
        "candidate_sha256": args.candidate_sha256,
        "original_receipt_sha256": args.canonical_sha256,
        "method": "Rehashed every candidate reference, preserved active canonical bytes by hash, replaced canonical atomically, and validated the exact live build gate.",
    }
    payload = (json.dumps(candidate, indent=2, sort_keys=True) + "\n").encode()
    with approved_path.open("xb") as f:
        f.write(payload)
        f.flush()
        os.fsync(f.fileno())
    temporary = CANONICAL.with_name(CANONICAL.name + ".pending-local-readiness")
    with temporary.open("xb") as f:
        f.write(payload)
        f.flush()
        os.fsync(f.fileno())
    os.replace(temporary, CANONICAL)
    try:
        import sys
        sys.path.insert(0, str(ROOT / "python"))
        from campaign import gate_is_current, require_telemetry_allocation_qualification
        contract = json.loads((ROOT / "config/telemetry-allocation-contract-v2.json").read_text())
        require_telemetry_allocation_qualification(ROOT, contract)
        if not gate_is_current(ROOT, "build"):
            raise RuntimeError("BUILD_GATE_CHANGED")
    except BaseException:
        rollback = CANONICAL.with_name(CANONICAL.name + f".rollback-local-readiness-{os.getpid()}")
        with rollback.open("xb") as f:
            f.write(original)
            f.flush()
            os.fsync(f.fileno())
        os.replace(rollback, CANONICAL)
        raise
    result = {
        "status": "LOCAL_PINNED_X86_READINESS_ACCEPTED_NOT_MAIN_ADMISSION",
        "canonical_sha256": sha(CANONICAL),
        "approved_receipt_path": str(approved_path.relative_to(ROOT)),
        "historical_receipt_sha256": args.canonical_sha256,
        "candidate_sha256": args.candidate_sha256,
        "evidence_count": len(evidence),
        "main_campaign_admitted": False,
        "created_utc": datetime.now(timezone.utc).isoformat(),
    }
    with promotion_path.open("x") as f:
        json.dump(result, f, indent=2)
        f.write("\n")
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
