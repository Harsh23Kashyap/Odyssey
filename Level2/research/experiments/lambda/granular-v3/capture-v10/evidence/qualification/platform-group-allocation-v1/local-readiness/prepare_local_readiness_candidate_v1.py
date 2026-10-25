#!/usr/bin/env python3
"""Prepare an offline, noncanonical LOCAL_PINNED_X86_READINESS candidate.

All identity inputs are explicit. Full-truststore pressure inputs are mandatory;
without the new exact-build pressure pass this script must not issue a candidate.
It never writes the canonical receipt, calls cloud APIs, or changes admission.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
BASE = Path(__file__).resolve().parent
FREEZE = "8b178c97e102f3bbe6390e0a07987d7525b4bd4d7d8beb4958ad6a54a8761eb3"
MANIFEST = "058aa84b25035fde26c1d0fd7881160712b81d3eb84ea7f23eeabe03b3814976"
BUILD_ACTION = "03ebeba75d084672aa2d8708528c9261"
WORKER = "eef900621130f138f19a8b3c45730bb2320ea5c2cff59d380671e12b5e0ed304"
LAYER = "92fe600af0b297c76dd25cdd26d3e79003665def9847be27af55167669f72dba"
EXTENSION = "5a6c9f40a8ae6466e74f60515051fe88843dde3ae4acede1b5072a269f6332b2"
BOOTSTRAP = "e47d96429f37121969611045fbccb0778668fabd841d65fa6840263bda272e33"
LAUNCHER = "13b78ffc7cca4c437eca8d863d86effc230761a7c8f14d1d5296ddccbb9875bb"
CANONICAL = ROOT / "evidence/qualification/telemetry-allocation-x86.json"
SOURCE_DELTA_REVIEW = ROOT / "evidence/qualification/platform-group-allocation-v1/source-delta-review.json"
SOURCE_DELTA_REVIEW_SHA = "76988c9a1c56abefb5f82bdbd0d17b887a8c417d1792be8a0edd080a6fd26a8c"
SOURCE_DELTA_PATCH = ROOT / "evidence/qualification/platform-group-allocation-v1/source-delta-reviewed.patch"
SOURCE_DELTA_PATCH_SHA = "7fab1dd7b8a07537fea48e3159f0a4453783782a9a84fe798416f1b97175c00c"
SOURCE_DELTA_ACTION = ROOT / "evidence/actions/6ed71b297fef462f9575db91837101c4/terminal.json"
SOURCE_DELTA_BASELINE = ROOT / "evidence/source/history/freeze.json.04fd8471cdc116e9a30d2bb4331c000ba59b4222145a129f3dcb720950897cce.json"
BASELINE_CURRENT = "1d11d11b7d832ddab2d212ef786dc216d085f9f57dbf4fd69b69589b56e90ddd"
PAIR_AUDIT = ROOT / "evidence/qualification/platform-group-allocation-v1/worker-fixtures/paired-run-archive-audit-v1.json"
PROTOCOL_AUDIT = ROOT / "evidence/qualification/platform-group-allocation-v1/worker-fixtures/protocol/audit-report-run003-v2.json"
PROTOCOL_PREP = ROOT / "evidence/qualification/platform-group-allocation-v1/worker-fixtures/protocol/run003-work/preparation-receipt.json"
PROTOCOL_GUARD = ROOT / "evidence/qualification/platform-group-allocation-v1/worker-fixtures/protocol/run003-work/host-guard-platform-group-protocol-v1.json"
PROTOCOL_ARCHIVE = ROOT / "evidence/qualification/platform-group-allocation-v1/worker-fixtures/protocol/run003-output/remote-platform-group-protocol-v1-30a02d68-8b62-4ce0-8604-f1036c71105a.tar.gz"
PROTOCOL_SIDECAR = PROTOCOL_ARCHIVE.with_name("remote-platform-group-protocol-v1-30a02d68-8b62-4ce0-8604-f1036c71105a.receipt.json")
PRESSURE_CANDIDATE = ROOT / "evidence/qualification/platform-group-allocation-v1/full-pressure/candidate-run002"
PRESSURE_CANDIDATE_ID = "current-platform-group-full-pressure-v2"
PRESSURE_CANDIDATE_MANIFEST_SHA = "a87cd682a1528ceb30bee618b6974485f0788c8425f1bf5465987a642f1a4120"
PRESSURE_CANDIDATE_MANIFEST_BYTES = 201198
PROBE_REUSE_RECEIPT_SHA = "bc9104768cf1874ece6bb9cd55c6a93b083402f120ccf71d6df27cdbc05c3dff"
PROBE_REUSE_RECORD_SHA = "c58100b2ae636c64c18c75251853800710c0a94ed9414f575153f6fcf63ed67b"
PREFLIGHT_ACTION_DIR = ROOT / "evidence/actions/ad735526a3304132a94e2ee9e73fd15f"
TEST_ACTION = ROOT / "evidence/actions/390f12b3370a4c3d93f16ccddeed3701"
PACKAGE_REVIEW = ROOT / "evidence/qualification/platform-group-allocation-v1/worker-fixtures/package-review-v1.json"
PLATFORM_FIXTURE_AUDIT = ROOT / "evidence/qualification/platform-group-allocation-v1/audit-run-006.json"
PLATFORM_FIXTURE_AUDIT_SHA = "1128ee0f6264215cf20b36a60c41299e9d2ef97e2791dd4409da9c65b3e7a33e"
PLATFORM_FIXTURE_CANDIDATE = ROOT / "evidence/qualification/platform-group-allocation-v1/candidate-run-006/candidate-manifest.json"
PLATFORM_FIXTURE_CANDIDATE_SHA = "efa263d0658a4460610b14f4210e805a421365cf6da65c9ca8e7e7b77ce83937"
PLATFORM_FIXTURE_ARCHIVE = ROOT / "evidence/qualification/platform-group-allocation-v1/run-006-output/platform-group-allocation-v1-run-006-268fa6b1-a456-4b3b-be24-806cee7b4511.tar.gz"
PLATFORM_FIXTURE_ARCHIVE_SHA = "966eb34f29a551f78f1b39420039f71f0fae864f4ff7be7db198026abb6547ad"
PLATFORM_FIXTURE_SIDECAR = ROOT / "evidence/qualification/platform-group-allocation-v1/run-006-output/platform-group-allocation-v1-run-006-268fa6b1-a456-4b3b-be24-806cee7b4511.receipt.json"
PLATFORM_FIXTURE_SIDECAR_SHA = "d3c26a70dd2b742a1169355141f0b91f3518cc8a893e7105c2b5a9139007a4e3"
PLATFORM_FIXTURE_HARNESS = ROOT / "evidence/qualification/platform-group-allocation-v1/platform_batch_export_fixture_v1.py"
PLATFORM_FIXTURE_HARNESS_SHA = "4717d5fa6dc8cbf911990947a984a24c4ea7d5e832275bd2a5c938d36df497c0"
PLATFORM_FIXTURE_PREPARATION = ROOT / "evidence/qualification/platform-group-allocation-v1/run-006-work/preparation-receipt.json"
PLATFORM_FIXTURE_PREPARATION_SHA = "f0b5699fdabcf70387d1c6b75ba3f3c555871f65532e883770995ff9610d4132"
PLATFORM_FIXTURE_GUARD = ROOT / "evidence/qualification/platform-group-allocation-v1/run-006-work/host-guard-platform-group-allocation-run-006.json"
PLATFORM_FIXTURE_GUARD_SHA = "270e3813db77cd7b79309c0b465998cf6ae9c339ae7ee633e739b690d88db29c"
PRESSURE_AUDIT_PATH = ROOT / "evidence/qualification/platform-group-allocation-v1/full-pressure/independent-audit-run002-v1.json"
PRESSURE_AUDIT_SHA = "2706be9a0dd4f2deda1f3bf11b1b8ab38855825240ec12d7a348f98f9770273b"
PRESSURE_ARCHIVE_PATH = ROOT / "evidence/qualification/platform-group-allocation-v1/full-pressure/run002-output/full-truststore-v1-run-002-9009e416-365f-4341-9a2b-7bce9937d66d.tar.gz"
PRESSURE_ARCHIVE_SHA = "dd8e3560529a840c16d7b39efb16dfc20d221fa99f9e30903dd93fd6ad9adebe"
PRESSURE_SIDECAR_PATH = ROOT / "evidence/qualification/platform-group-allocation-v1/full-pressure/run002-output/full-truststore-v1-run-002-9009e416-365f-4341-9a2b-7bce9937d66d.receipt.json"
PRESSURE_SIDECAR_SHA = "302c384690b3bda76661a71c3a52c6c434c4c48c56adb449bc71b73fb26df05d"
PRESSURE_PREPARATION_PATH = ROOT / "evidence/qualification/platform-group-allocation-v1/full-pressure/run002-work/preparation-receipt.json"
PRESSURE_PREPARATION_SHA = "bff9c8d7c4ef94562d02fa9f1bcc7d72ab8cfe5748dabf81b25acd2860610014"
PRESSURE_HOST_GUARD_PATH = ROOT / "evidence/qualification/platform-group-allocation-v1/full-pressure/run002-work/host-guard-simultaneous-full-truststore-v1-run-002.json"
PRESSURE_HOST_GUARD_SHA = "360898812fe366d8034c734ed6e997f07e00159c3ea27e283dcade810af64d40"
POSTPRESSURE_PLATFORM_EVENTS_PATH = ROOT / "evidence/qualification/platform-group-allocation-v1/full-pressure/postpressure-platform-events-run002-v1.json"
POSTPRESSURE_PLATFORM_EVENTS_SHA = "79563fbaabe892d538f75fe14f768d66757403ae4c4e02c50330ebb69bfff4eb"
CONTRACT = ROOT / "config/telemetry-allocation-contract-v2.json"


def sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def ref(path: Path, expected: str | None = None) -> dict:
    path = path if path.is_absolute() else ROOT / path
    if path.is_symlink() or not path.is_file():
        raise RuntimeError(f"missing/non-regular evidence: {path}")
    actual = sha(path)
    if expected and actual != expected:
        raise RuntimeError(f"evidence hash mismatch: {path}: {actual}")
    return {"path": str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else str(path),
            "bytes": path.stat().st_size, "sha256": actual}


def read_ref(path: Path, expected: str | None = None) -> tuple[dict, dict]:
    r = ref(path, expected)
    return json.loads(path.read_text()), r


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--freeze-sha256", required=True)
    ap.add_argument("--manifest-sha256", required=True)
    ap.add_argument("--canonical-sha256", required=True)
    ap.add_argument("--pressure-audit", type=Path, required=True)
    ap.add_argument("--pressure-audit-sha256", required=True)
    ap.add_argument("--pressure-archive", type=Path, required=True)
    ap.add_argument("--pressure-archive-sha256", required=True)
    ap.add_argument("--pressure-sidecar", type=Path, required=True)
    ap.add_argument("--pressure-sidecar-sha256", required=True)
    ap.add_argument("--pressure-preparation", type=Path, required=True)
    ap.add_argument("--pressure-preparation-sha256", required=True)
    ap.add_argument("--pressure-host-guard", type=Path, required=True)
    ap.add_argument("--pressure-host-guard-sha256", required=True)
    a = ap.parse_args()
    if (a.freeze_sha256, a.manifest_sha256) != (FREEZE, MANIFEST):
        raise RuntimeError("exact reviewed source/build hashes are required")
    if CANONICAL.is_symlink() or sha(CANONICAL) != a.canonical_sha256 or a.canonical_sha256 != BASELINE_CURRENT:
        raise RuntimeError("active canonical qualification precondition changed")

    freeze_ref = ref(ROOT / "evidence/source/freeze.json", FREEZE)
    manifest, manifest_ref = read_ref(ROOT / "evidence/build/manifest.json", MANIFEST)
    build_action, build_action_ref = read_ref(ROOT / f"evidence/actions/{BUILD_ACTION}/terminal.json")
    if (freeze_ref["sha256"] != FREEZE or manifest.get("source_freeze_sha256") != FREEZE
            or manifest.get("architecture") != "x86_64" or build_action.get("status") != "SUCCEEDED"
            or build_action.get("exit_code") != 0 or build_action.get("action_id") != BUILD_ACTION):
        raise RuntimeError("current frozen source/build action identity mismatch")
    import sys
    sys.path.insert(0, str(ROOT / "python"))
    from campaign import gate_is_current
    if not gate_is_current(ROOT, "build"):
        raise RuntimeError("current build gate is not current")
    build_gate_ref = ref(ROOT / "evidence/gates/build.json")

    # Use the root-reviewed exact previous freeze and patch, then independently
    # recompute the complete artifact-map delta. No inferred source-delta schema.
    source_delta, source_delta_ref = read_ref(SOURCE_DELTA_REVIEW, SOURCE_DELTA_REVIEW_SHA)
    source_patch_ref = ref(SOURCE_DELTA_PATCH, SOURCE_DELTA_PATCH_SHA)
    source_delta_action, source_delta_action_ref = read_ref(
        SOURCE_DELTA_ACTION, "d9ee685eea918e5f2707133f384ae20cdeac85ae2a5d235017c2e02aea52ab6a")
    if source_delta_action.get("status") != "SUCCEEDED" or source_delta_action.get("exit_code") != 0:
        raise RuntimeError("recorded source-delta review action failed")
    baseline_ref = ref(SOURCE_DELTA_BASELINE, "04fd8471cdc116e9a30d2bb4331c000ba59b4222145a129f3dcb720950897cce")
    baseline = json.loads(SOURCE_DELTA_BASELINE.read_text())
    current = json.loads((ROOT / "evidence/source/freeze.json").read_text())
    old = {x["path"]: x for x in baseline.get("artifacts", [])}
    now = {x["path"]: x for x in current.get("artifacts", [])}
    changed = {p for p in old.keys() & now.keys() if old[p].get("sha256") != now[p].get("sha256")}
    added = set(now) - set(old)
    if (changed != {"src/bin/telemetry_extension.rs"} or added or set(old) - set(now)
            or source_delta.get("status") != "ROOT_REVIEWED_SOURCE_DELTA"
            or source_delta.get("baseline_freeze") != {"path": str(SOURCE_DELTA_BASELINE.relative_to(ROOT)),
                "bytes": baseline_ref["bytes"], "sha256": baseline_ref["sha256"]}
            or source_delta.get("current_freeze") != {"path": "evidence/source/freeze.json",
                "bytes": freeze_ref["bytes"], "sha256": FREEZE}
            or source_delta.get("changed_frozen_paths") != ["src/bin/telemetry_extension.rs"]
            or source_delta.get("diff") != {"path": str(SOURCE_DELTA_PATCH.relative_to(ROOT)),
                "bytes": source_patch_ref["bytes"], "sha256": source_patch_ref["sha256"]}
            or source_delta.get("limits_changed") is not False
            or source_delta.get("worker_ownership_change") is not False
            or source_delta.get("runtime_qualification_claimed") is not False):
        raise RuntimeError(f"root-reviewed source delta binding failed: changed={sorted(changed)} added={sorted(added)}")
    old_source_hash = old["src/bin/telemetry_extension.rs"]["sha256"]
    new_source_hash = now["src/bin/telemetry_extension.rs"]["sha256"]
    if [x.get("sha256") for x in source_delta.get("source_objects", [])] != [old_source_hash, new_source_hash]:
        raise RuntimeError("reviewed source objects do not match frozen old/current Rust bytes")
    approved_controller, controller_ref = read_ref(
        ROOT / "evidence/qualification/approved-cell-cap-controller-v1/controller-only-rebind-approved-v1.json")
    if (approved_controller.get("outcome") != "PASS"
            or approved_controller.get("controller_only_rebind", {}).get("current_freeze_sha256") != "04fd8471cdc116e9a30d2bb4331c000ba59b4222145a129f3dcb720950897cce"
            or approved_controller.get("main_campaign_admitted") is not False):
        raise RuntimeError("prior controller-only approval is missing or has wrong scope")
    approved_refs = {x.get("path"): x.get("sha256") for x in approved_controller.get("evidence", [])}
    for path in ("python/budget_policy.py", "python/campaign.py", "python/controller.py",
                 "python/readiness_cell_approval.json"):
        if approved_refs.get(path) != now.get(path, {}).get("sha256"):
            raise RuntimeError(f"controller-only Python amendment differs from accepted source: {path}")

    test_terminal, test_ref = read_ref(TEST_ACTION / "terminal.json")
    rust_test, rust_ref = read_ref(TEST_ACTION / "rust-tests-exit.json")
    python_test, python_ref = read_ref(TEST_ACTION / "python-tests-exit.json")
    tested_sources, tested_sources_ref = read_ref(TEST_ACTION / "verified-source-identity.json")
    if (test_terminal.get("status") != "SUCCEEDED" or test_terminal.get("exit_code") != 0
            or rust_test.get("exit_code") != 0 or python_test.get("exit_code") != 0):
        raise RuntimeError("full local verification action did not pass")
    tested = {x.get("path"): x.get("sha256") for x in tested_sources.get("artifacts", [])}
    for source_path in ("src/bin/telemetry_extension.rs", "tests/test_cell_cap_amendment.py",
                        "python/budget_policy.py", "python/campaign.py", "python/controller.py",
                        "python/readiness_cell_approval.json"):
        if tested.get(source_path) != now.get(source_path, {}).get("sha256"):
            raise RuntimeError(f"verification action source differs from frozen candidate: {source_path}")

    pair, pair_ref = read_ref(PAIR_AUDIT)
    if pair.get("status") != "PAIRED_ARCHIVES_AUDITED" or pair.get("build") != {
            "action_id": BUILD_ACTION, "manifest_sha256": MANIFEST, "source_freeze_sha256": FREEZE}:
        raise RuntimeError("Q3/Q9 paired archive audit is not current-build-bound")
    refs = [freeze_ref, manifest_ref, build_action_ref, build_gate_ref, controller_ref, test_ref, rust_ref,
            python_ref, tested_sources_ref, pair_ref]
    for source_path in sorted(changed | added):
        refs.append(ref(ROOT / source_path, now[source_path]["sha256"]))
    refs += [source_delta_ref, source_patch_ref, source_delta_action_ref, baseline_ref]
    refs += [ref(ROOT / item["path"], item["sha256"]) for item in source_delta["source_objects"]]
    ownership_review = ROOT / "evidence/qualification/memory-probe/telemetry-allocation-ownership-bounded-drain-v1/source-ownership-review.json"
    ownership, ownership_ref = read_ref(ownership_review, "53c72c28047755ceaa2114f2cb4cdb458e2f77d451b3fc1febd3e5e8a80303e7")
    if ownership.get("status") != "SOURCE_SCOPE_REVIEW_CURRENT_FREEZE_NOT_QUALIFICATION":
        raise RuntimeError("historical ownership review context changed")
    refs.append(ownership_ref)
    for name, count in (("Q3", 200915), ("Q9", 302859)):
        row = pair.get("runs", {}).get(name, {})
        trace = row.get("trace_audit", {})
        archive = row.get("archive", {})
        if (not archive.get("expected_sha256_matches") or archive.get("receipt", {}).get("status") != "RESULTS_ARCHIVED"
                or archive.get("receipt", {}).get("guest_exit_code") != 0 or trace.get("complete") is not True
                or trace.get("decoded_trace_record_count") != count
                or row.get("identity", {}).get("build") != WORKER
                or row.get("identity", {}).get("telemetry") != LAYER
                or row.get("lifecycle", {}).get("helper_final_workspace_cleanup") is not True):
            raise RuntimeError(f"{name} current-build trace/archive audit failed")
        refs += [ref(Path(archive["path"]), archive["sha256"]),
                 ref(Path(archive["receipt"]["path"]), archive["receipt"]["sha256"])]

    protocol, protocol_ref = read_ref(PROTOCOL_AUDIT)
    if (protocol.get("result") != "PASS_COMPONENTS_ONLY"
            or protocol.get("identities", {}).get("canonical_build_manifest_sha256") != MANIFEST
            or protocol.get("identities", {}).get("source_freeze_sha256") != FREEZE
            or len(protocol.get("suite_summary", {}).get("cases", [])) != 6
            or protocol.get("suite_summary", {}).get("combined_64_mib_qualified") is not False
            or protocol.get("suite_summary", {}).get("admission_eligible") is not False
            or any(c.get("complete") is not True and c.get("status") != "SUCCEEDED"
                   for c in protocol["suite_summary"]["cases"])):
        raise RuntimeError("six-case protocol audit is not an exact-build component-only pass")
    prep, prep_ref = read_ref(PROTOCOL_PREP)
    guard, guard_ref = read_ref(PROTOCOL_GUARD)
    sidecar, sidecar_ref = read_ref(PROTOCOL_SIDECAR)
    archive_ref = ref(PROTOCOL_ARCHIVE, protocol.get("archive", {}).get("identity", {}).get("sha256"))
    if (sidecar.get("status") != "RESULTS_ARCHIVED" or sidecar.get("guest_exit_code") != 0
            or sidecar.get("archive_sha256") != archive_ref["sha256"]
            or guard.get("status") != "PROCESS_EXITED" or guard.get("process_exit_code") != 0
            or guard.get("process_reaped") is not True
            or prep.get("candidate", {}).get("source_freeze_sha256") != FREEZE
            or prep.get("candidate", {}).get("canonical_build_manifest_sha256") != MANIFEST
            or protocol.get("durable_run", {}).get("host_guard_receipt_sha256") != guard_ref["sha256"]):
        raise RuntimeError("protocol archive, sidecar, preparation, or completed host guard mismatch")
    with tarfile.open(PROTOCOL_ARCHIVE, "r:gz") as tf:
        members = [m for m in tf.getmembers() if m.name.endswith("/preparation-receipt.json")]
        if len(members) != 1 or tf.extractfile(members[0]).read() != PROTOCOL_PREP.read_bytes():
            raise RuntimeError("protocol archive does not preserve exact preparation receipt")
    refs += [protocol_ref, prep_ref, guard_ref, sidecar_ref, archive_ref]

    fixture_audit, fixture_audit_ref = read_ref(PLATFORM_FIXTURE_AUDIT, PLATFORM_FIXTURE_AUDIT_SHA)
    fixture_candidate, fixture_candidate_ref = read_ref(PLATFORM_FIXTURE_CANDIDATE, PLATFORM_FIXTURE_CANDIDATE_SHA)
    fixture_archive_ref = ref(PLATFORM_FIXTURE_ARCHIVE, PLATFORM_FIXTURE_ARCHIVE_SHA)
    fixture_sidecar, fixture_sidecar_ref = read_ref(PLATFORM_FIXTURE_SIDECAR, PLATFORM_FIXTURE_SIDECAR_SHA)
    fixture_harness_ref = ref(PLATFORM_FIXTURE_HARNESS, PLATFORM_FIXTURE_HARNESS_SHA)
    fixture_prep, fixture_prep_ref = read_ref(PLATFORM_FIXTURE_PREPARATION, PLATFORM_FIXTURE_PREPARATION_SHA)
    fixture_guard, fixture_guard_ref = read_ref(PLATFORM_FIXTURE_GUARD, PLATFORM_FIXTURE_GUARD_SHA)
    fixture_checks = {row.get("name"): row for row in fixture_audit.get("checks", []) if isinstance(row, dict)}
    raw_identity = fixture_checks.get("archive_receipt_binding", {}).get("detail", {}).get("receipt", {})
    harness_binding = fixture_checks.get("candidate_scope_and_build_binding", {}).get("detail", {})
    normalized = fixture_checks.get("saved_normalized_json_and_hash", {}).get("detail", {}).get("reported", {})
    tls_puts = fixture_checks.get("tls_put_records_and_response_completion", {}).get("detail", {}).get("puts", [])
    raw_batch_identity = fixture_checks.get("raw_input_two_event_identity", {}).get("detail", {})
    raw_put = fixture_checks.get("saved_raw_put_bytes_and_hash", {}).get("detail", {}).get("reported", {})
    if (fixture_audit.get("audit_status") != "PASS" or fixture_audit.get("pass_count") != 34
            or fixture_audit.get("fail_count") != 0 or fixture_audit.get("incomplete_count") != 0
            or any(row.get("status") != "PASS" for row in fixture_audit.get("checks", []))
            or fixture_audit.get("candidate_manifest_sha256") != PLATFORM_FIXTURE_CANDIDATE_SHA
            or harness_binding.get("source_freeze_sha256") != FREEZE
            or harness_binding.get("build_manifest_sha256") != MANIFEST
            or harness_binding.get("derived_harness_sha256") != PLATFORM_FIXTURE_HARNESS_SHA
            or fixture_candidate.get("candidate_id") != "platform-group-allocation-current-8b178c97-v6"
            or fixture_candidate.get("source_freeze_sha256") != FREEZE
            or fixture_candidate.get("build_manifest_sha256") != MANIFEST
            or fixture_candidate.get("derived_harness_sha256") != PLATFORM_FIXTURE_HARNESS_SHA
            or fixture_candidate.get("admission_eligible") is not False
            or fixture_sidecar.get("status") != "RESULTS_ARCHIVED" or fixture_sidecar.get("guest_exit_code") != 0
            or fixture_sidecar.get("admission_eligible") is not False
            or fixture_sidecar.get("candidate_id") != fixture_candidate.get("candidate_id")
            or fixture_sidecar.get("candidate_manifest_sha256") != PLATFORM_FIXTURE_CANDIDATE_SHA
            or fixture_sidecar.get("archive_sha256") != PLATFORM_FIXTURE_ARCHIVE_SHA
            or fixture_sidecar.get("archive_bytes") != fixture_archive_ref["bytes"]
            or raw_identity.get("candidate_manifest_sha256") != PLATFORM_FIXTURE_CANDIDATE_SHA
            or raw_identity.get("archive_sha256") != PLATFORM_FIXTURE_ARCHIVE_SHA
            or raw_batch_identity.get("raw_sha256") != "b44fd376f13aeb4b7d8064040440d0dc0717049e9c3afe3bc6625092b3b49b7f"
            or raw_put.get("sha256") != "b44fd376f13aeb4b7d8064040440d0dc0717049e9c3afe3bc6625092b3b49b7f"
            or raw_put.get("bytes") != 160
            or normalized.get("event_count") != 2 or normalized.get("events_equal_input") is not True
            or normalized.get("sha256") != "6c6cfb94f7aaef5ac30e05c4890302910e4d83ad1708b35fa998c059284b48a8"
            or normalized.get("response_released") is not True or normalized.get("held_response_ns", 0) <= 0
            or normalized.get("tls") != "TLSv1.3"
            or len(tls_puts) != 2 or any(p.get("completed") is not True or p.get("tls") != "TLSv1.3" for p in tls_puts)
            or fixture_prep.get("candidate_manifest_sha256") != PLATFORM_FIXTURE_CANDIDATE_SHA
            or fixture_prep.get("source_freeze_sha256") != FREEZE
            or fixture_prep.get("build_manifest_sha256") != MANIFEST
            or fixture_prep.get("admission_eligible") is not False
            or fixture_guard.get("status") != "PROCESS_EXITED" or fixture_guard.get("process_exit_code") != 0
            or fixture_guard.get("process_reaped") is not True
            or fixture_guard.get("phase") != "platform-group-allocation-run-006"):
        raise RuntimeError("current platform-group fixture audit/raw/build/TLS evidence does not pass")
    refs += [fixture_audit_ref, fixture_candidate_ref, fixture_archive_ref, fixture_sidecar_ref,
             fixture_harness_ref, fixture_prep_ref, fixture_guard_ref]

    package, package_ref = read_ref(PACKAGE_REVIEW)
    if (package.get("status") != "ROOT_REVIEWED_PACKAGE_IDENTITIES_ONLY"
            or package.get("manifest_sha256") != MANIFEST or package.get("source_freeze_sha256") != FREEZE
            or package.get("runtime_qualification_claimed") is not False):
        raise RuntimeError("package identity review mismatch")
    for key, expected in (("worker", WORKER), ("layer", LAYER), ("extension", EXTENSION),
                          ("bootstrap", BOOTSTRAP), ("launcher", LAUNCHER)):
        art = package.get("artifacts", {}).get(key)
        if not art or art.get("sha256") != expected or ref(Path(art["path"]), expected)["bytes"] != art.get("bytes"):
            raise RuntimeError(f"{key} artifact identity mismatch")
        refs.append(ref(Path(art["path"]), expected))
    refs.append(package_ref)

    # Full-truststore current-build pressure is an explicit hard gate. Never use
    # the focused platform fixture's low VmSize as a substitute for this proof.
    pressure, pressure_ref = read_ref(a.pressure_audit, a.pressure_audit_sha256)
    pressure_sidecar, pressure_sidecar_ref = read_ref(a.pressure_sidecar, a.pressure_sidecar_sha256)
    pressure_prep, pressure_prep_ref = read_ref(a.pressure_preparation, a.pressure_preparation_sha256)
    pressure_guard, pressure_guard_ref = read_ref(a.pressure_host_guard, a.pressure_host_guard_sha256)
    pressure_archive_ref = ref(a.pressure_archive, a.pressure_archive_sha256)
    pressure_candidate_manifest, pressure_candidate_ref = read_ref(
        PRESSURE_CANDIDATE / "candidate-manifest.json", PRESSURE_CANDIDATE_MANIFEST_SHA)
    if pressure_candidate_ref["bytes"] != PRESSURE_CANDIDATE_MANIFEST_BYTES:
        raise RuntimeError("full-truststore candidate manifest byte count changed")
    for actual, expected_path, expected_sha in (
            (pressure_ref, PRESSURE_AUDIT_PATH, PRESSURE_AUDIT_SHA),
            (pressure_archive_ref, PRESSURE_ARCHIVE_PATH, PRESSURE_ARCHIVE_SHA),
            (pressure_sidecar_ref, PRESSURE_SIDECAR_PATH, PRESSURE_SIDECAR_SHA),
            (pressure_prep_ref, PRESSURE_PREPARATION_PATH, PRESSURE_PREPARATION_SHA),
            (pressure_guard_ref, PRESSURE_HOST_GUARD_PATH, PRESSURE_HOST_GUARD_SHA)):
        if Path(actual["path"]).resolve() != expected_path.resolve() or actual["sha256"] != expected_sha:
            raise RuntimeError(f"full-truststore run002 evidence pin mismatch: {expected_path}")
    reuse_receipt_path = ROOT / "evidence/qualification/platform-group-allocation-v1/full-pressure/probe-reuse-output-current/build-receipt.json"
    reuse_receipt, reuse_receipt_ref = read_ref(reuse_receipt_path, PROBE_REUSE_RECEIPT_SHA)
    equivalence_path = PRESSURE_CANDIDATE / "identities/probe-reuse-input-equivalence-v1.json"
    equivalence, equivalence_ref = read_ref(equivalence_path, PROBE_REUSE_RECORD_SHA)
    reuse_report_path = ROOT / "evidence/qualification/platform-group-allocation-v1/full-pressure/local-reuse-preparation-report.json"
    reuse_report, reuse_report_ref = read_ref(reuse_report_path)
    if (pressure_candidate_manifest.get("scope") != "CURRENT_RUNTIME_FULL_TRUSTSTORE_PRESSURE_WITH_EXPLICIT_REUSED_PROBES"
            or pressure_candidate_manifest.get("classification") != "NOT_CANONICAL_NOT_ADMISSION"
            or pressure_candidate_manifest.get("admission_eligible") is not False
            or pressure_candidate_manifest.get("pressure_probe_reuse_receipt") != {
                "bytes": reuse_receipt_ref["bytes"],
                "path": str(reuse_receipt_path.relative_to(ROOT)),
                "sha256": PROBE_REUSE_RECEIPT_SHA}
            or reuse_receipt.get("status") != "REUSED_IDENTICAL_BINARY_NOT_RUN_NOT_RUNTIME_QUALIFIED"
            or reuse_receipt.get("exit_code") != 0
            or reuse_receipt.get("source_inputs_unchanged") is not True
            or reuse_receipt.get("source_hashes_before_sha256") != reuse_receipt.get("source_hashes_after_sha256")
            or reuse_receipt.get("source_freeze_sha256") != FREEZE
            or reuse_receipt.get("build_binding", {}).get("build_manifest_sha256") != MANIFEST
            or reuse_receipt.get("build_binding", {}).get("source_freeze_sha256") != FREEZE
            or reuse_receipt.get("source_file_count") != 18
            or equivalence.get("status") != "INPUT_EQUIVALENCE_PROVED_FOR_REUSE_ONLY"
            or equivalence.get("probe_execution") != "NOT_RUN"
            or equivalence.get("current_source_freeze_sha256") != FREEZE
            or equivalence.get("current_canonical_build_manifest_sha256") != MANIFEST
            or equivalence.get("rust_compile_inputs_old_and_current_sha256_equal") is not True
            or "src/bin/telemetry_extension.rs" not in equivalence.get("excluded_changed_inputs", [])):
        raise RuntimeError("explicit current source probe-reuse identity record invalid")
    if (reuse_report.get("status") != "PRESSURE_PROBE_REUSE_VERIFIED_ONLY_BUNDLE_AND_GUEST_PREPARATION_PENDING"
            or reuse_report.get("source_freeze_sha256") != FREEZE
            or reuse_report.get("canonical_build_manifest_sha256") != MANIFEST
            or reuse_report.get("reuse_receipt_sha256") != PROBE_REUSE_RECEIPT_SHA):
        raise RuntimeError("probe reuse prep report does not bind current identity")
    postpressure_events, postpressure_events_ref = read_ref(
        POSTPRESSURE_PLATFORM_EVENTS_PATH, POSTPRESSURE_PLATFORM_EVENTS_SHA)
    expected_postpressure_checks = {
        "normalized_platform_put_exact_key_status_body_hash",
        "normalized_records_link_exact_raw_batch_and_events",
        "platform_puts_follow_successfully_released_held_chunk",
        "raw_events_json_match_runtime_done_and_report",
        "raw_platform_put_exact_key_status_body_hash",
        "runtime_completion_and_helper_shutdown_clean",
        "telemetry_batch_ack_matches_raw_body",
    }
    if (postpressure_events.get("status") != "PASS_SUPPLEMENTAL_POSTPRESSURE_PLATFORM_EVENT_ARCHIVE_CHECK"
            or postpressure_events.get("all_checks_pass") is not True
            or postpressure_events.get("admission_eligible") is not False
            or set(postpressure_events.get("checks", {})) != expected_postpressure_checks
            or not all(postpressure_events["checks"].values())
            or postpressure_events.get("archive_sha256") != PRESSURE_ARCHIVE_SHA
            or postpressure_events.get("raw_platform_event", {}).get("member") != "pressure-overlap/uploaded-objects/object-0012.body"
            or postpressure_events.get("raw_platform_event", {}).get("sha256") != "b44fd376f13aeb4b7d8064040440d0dc0717049e9c3afe3bc6625092b3b49b7f"
            or postpressure_events.get("normalized_platform_event", {}).get("member") != "pressure-overlap/uploaded-objects/object-0013.body"
            or postpressure_events.get("normalized_platform_event", {}).get("sha256") != "32b551cf8793981f538219ddaf01dd054f6e8dfb3ca65684089512c87cd3674a"
            or postpressure_events.get("helper_final_workspace_cleanup") is not True
            or postpressure_events.get("helper_status") != "COMPLETE"):
        raise RuntimeError("same-process post-pressure platform event evidence is not complete")
    refs.append(postpressure_events_ref)
    preflight_terminal, preflight_terminal_ref = read_ref(
        PREFLIGHT_ACTION_DIR / "terminal.json", "b34bc35f6697c83120c0da6c57b491cf7065b283116b73f1806feec099e4bb35")
    preflight_stdout_ref = ref(
        PREFLIGHT_ACTION_DIR / "command.stdout.log", "c9b6d200950ee824bb63c4d65a405aaabec4252afe8f3ee54c5deb20e5af85d1")
    preflight_stdout = (PREFLIGHT_ACTION_DIR / "command.stdout.log").read_text()
    preflight_exit, preflight_exit_ref = read_ref(
        PREFLIGHT_ACTION_DIR / "command-exit.json", "bd2f3c138c4fb4a4bafb5d3ca81c01aef00ccb162b184907c8472125619a3538")
    preflight_lines = [json.loads(line) for line in preflight_stdout.splitlines() if line.strip()]
    if (preflight_terminal.get("status") != "SUCCEEDED" or preflight_terminal.get("exit_code") != 0
            or preflight_exit.get("exit_code") != 0 or len(preflight_lines) != 2
            or preflight_lines[1].get("candidate_sha256") != PRESSURE_CANDIDATE_MANIFEST_SHA
            or preflight_lines[1].get("candidate_bytes") != PRESSURE_CANDIDATE_MANIFEST_BYTES
            or preflight_lines[1].get("exact_guest_input_preflight") != "PASS"
            or preflight_lines[1].get("runtime_executed") is not False):
        raise RuntimeError("recorded exact guest inline-input preflight did not pass for candidate002")
    refs += [reuse_receipt_ref, equivalence_ref, reuse_report_ref,
             preflight_terminal_ref, preflight_stdout_ref, preflight_exit_ref]
    checks = pressure.get("checks", {})
    pressure_ids = pressure.get("independent_audit", {})
    pressure_integrity = pressure.get("archive_integrity", {})
    if (pressure.get("status") != "SUPPLEMENTAL_PRESSURE_PROTOCOL_PASS_NOT_ADMISSION"
            or pressure.get("narrow_pass") is not True or pressure.get("admission_eligible") is not False
            or pressure.get("combined_64_mib_qualified") is not False or len(checks) != 25
            or not checks or not all(checks.values())
            or pressure_ids.get("source_freeze_sha256") != FREEZE
            or pressure_ids.get("build_manifest_sha256") != MANIFEST
            or pressure_ids.get("candidate_manifest_sha256") != PRESSURE_CANDIDATE_MANIFEST_SHA
            or pressure_ids.get("archive_sha256") != a.pressure_archive_sha256
            or pressure_ids.get("host_guard_receipt_sha256") != pressure_guard_ref["sha256"]
            or pressure_integrity.get("archive_sha256") != a.pressure_archive_sha256
            or pressure_integrity.get("hashes_match") is not True
            or pressure_integrity.get("archive_bytes") != pressure_archive_ref["bytes"]):
        raise RuntimeError("required current-build full-truststore pressure audit is not a 25-check pass")
    if (pressure_sidecar.get("status") != "RESULTS_ARCHIVED" or pressure_sidecar.get("guest_exit_code") != 0
            or pressure_sidecar.get("archive_sha256") != a.pressure_archive_sha256
            or pressure_sidecar.get("archive_bytes") != pressure_archive_ref["bytes"]
            or pressure_sidecar.get("admission_eligible") is not False
            or pressure_sidecar.get("candidate_id") != PRESSURE_CANDIDATE_ID
            or pressure_guard.get("status") != "PROCESS_EXITED" or pressure_guard.get("process_exit_code") != 0
            or pressure_guard.get("process_reaped") is not True):
        raise RuntimeError("pressure raw receipt or completed host guard mismatch")
    if (pressure_prep.get("admission_eligible") is not False
            or pressure_prep.get("candidate_id") != PRESSURE_CANDIDATE_ID
            or Path(pressure_prep.get("candidate_path", "")).resolve() != PRESSURE_CANDIDATE.resolve()
            or pressure_prep.get("candidate_manifest_sha256") != PRESSURE_CANDIDATE_MANIFEST_SHA
            or pressure_candidate_manifest.get("candidate_id") != PRESSURE_CANDIDATE_ID
            or pressure_candidate_manifest.get("source_freeze_sha256") != FREEZE
            or pressure_candidate_manifest.get("canonical_build_manifest_sha256") != MANIFEST
            or pressure_candidate_manifest.get("canonical_build_action_id") != BUILD_ACTION
            or pressure_candidate_manifest.get("canonical_build", {}).get("package_sha256") != WORKER
            or pressure_candidate_manifest.get("canonical_build", {}).get("telemetry_layer_sha256") != LAYER
            or pressure_candidate_manifest.get("canonical_build", {}).get("extension_sha256") != EXTENSION
            or pressure_candidate_manifest.get("canonical_build", {}).get("bootstrap_sha256") != BOOTSTRAP
            or pressure_candidate_manifest.get("canonical_build", {}).get("launcher_sha256") != LAUNCHER
            or pressure_guard.get("phase") != "simultaneous-full-truststore-v1-run-002"):
        raise RuntimeError("pressure preparation/guard is not the exact current-build full-truststore run")
    with tarfile.open(a.pressure_archive, "r:gz") as tf:
        members = [m for m in tf.getmembers() if m.name.endswith("/preparation-receipt.json")]
        if len(members) != 1 or tf.extractfile(members[0]).read() != a.pressure_preparation.read_bytes():
            raise RuntimeError("pressure archive does not preserve exact preparation receipt")
    refs += [pressure_ref, pressure_sidecar_ref, pressure_prep_ref, pressure_guard_ref, pressure_archive_ref, pressure_candidate_ref]

    contract, contract_ref = read_ref(CONTRACT)
    if (not contract.get("requested_scope") or contract.get("accounting_envelope_bytes") != 56 * 1024**2
            or contract.get("unassigned_headroom_bytes") != 8 * 1024**2
            or contract.get("combined_allocation_cap_bytes") != 64 * 1024**2
            or contract.get("physical_rss_hard_cap") is not False):
        raise RuntimeError("allocation scope/cap contract changed")
    expected_memory = {"worker_fixed_heap_bytes": 16 * 1024**2, "worker_producer_arena_bytes": 4 * 1024**2,
                       "helper_rlimit_as_bytes": 40 * 1024**2, "helper_rust_global_alloc_cap_bytes": 31 * 1024**2,
                       "shared_ring_mapping_bytes": 1052672, "ring_slots": 4096, "ring_record_bytes": 176,
                       "trace_protocol_version": 1, "producer_wait_ms": 100}
    if manifest.get("remote_trace_memory_identity") != expected_memory:
        raise RuntimeError("build resource identity changed")
    current_ref = ref(CANONICAL, a.canonical_sha256)
    candidate = copy.deepcopy(json.loads(CANONICAL.read_text()))
    if "controller_only_rebind" in candidate:
        candidate["historical_controller_only_rebind"] = candidate.pop("controller_only_rebind")
    issuer_ref = ref(Path(__file__))
    refs.append(issuer_ref)
    pressure_evidence = {"audit": pressure_ref, "archive": pressure_archive_ref,
                        "sidecar": pressure_sidecar_ref, "preparation": pressure_prep_ref,
                        "host_guard": pressure_guard_ref,
                        "candidate_manifest": pressure_candidate_ref,
                        "postpressure_platform_event_audit": postpressure_events_ref,
                        "probe_reuse_receipt": reuse_receipt_ref,
                        "probe_reuse_equivalence": equivalence_ref,
                        "probe_reuse_preparation_report": reuse_report_ref,
                        "guest_input_preflight_terminal": preflight_terminal_ref,
                        "guest_input_preflight_stdout": preflight_stdout_ref,
                        "guest_input_preflight_exit": preflight_exit_ref}
    candidate.update({"source_freeze_sha256": FREEZE, "build_manifest_sha256": MANIFEST,
                      "worker_package_sha256": WORKER, "telemetry_layer_sha256": LAYER,
                      "architecture": "x86_64", "outcome": "PASS",
                      "covered_scope": contract["requested_scope"], "accounting_envelope_bytes": 56 * 1024**2,
                      "unassigned_headroom_bytes": 8 * 1024**2, "combined_allocation_cap_bytes": 64 * 1024**2,
                      "physical_rss_hard_cap": False, "remote_trace_memory_identity": expected_memory,
                      "review_script_sha256": issuer_ref["sha256"],
                      "canonical_receipt_precondition_sha256": a.canonical_sha256,
                      "main_campaign_admitted": False,
                      "local_readiness_source_delta": {"baseline_canonical_sha256": BASELINE_CURRENT,
                          "prior_controller_source_freeze_sha256": approved_controller["controller_only_rebind"]["current_freeze_sha256"],
                          "changed_frozen_paths_from_prior_accepted_freeze": sorted(changed),
                          "added_frozen_paths_from_prior_accepted_freeze": sorted(added),
                          "rust_group_allocation_source_sha256": now["src/bin/telemetry_extension.rs"]["sha256"],
                          "source_delta_review": source_delta_ref,
                          "source_delta_patch": source_patch_ref,
                          "source_delta_review_action": source_delta_action_ref,
                          "scope": "Only src/bin/telemetry_extension.rs changed since the previously accepted 04fd source freeze; root-reviewed patch confirms bounded dynamic group allocation with prior limits and worker ownership unchanged."},
                      "full_truststore_pressure_evidence": pressure_evidence,
                      "qualification_evidence_index": {"paired_run_audit": pair_ref,
                          "six_case_protocol_audit": protocol_ref, "package_identity_review": package_ref,
                          "platform_batch_fixture_audit": fixture_audit_ref},
                      "platform_group_fixture_evidence": {"audit": fixture_audit_ref,
                          "candidate_manifest": fixture_candidate_ref, "archive": fixture_archive_ref,
                          "sidecar": fixture_sidecar_ref, "harness": fixture_harness_ref,
                          "preparation": fixture_prep_ref, "host_guard": fixture_guard_ref},
                      "decision": "Candidate for LOCAL_PINNED_X86_READINESS on the exact current x86_64 build, including audited full-truststore simultaneous pressure and platform-group allocation evidence. This is finite local component evidence; it does not establish physical RSS, full 64 MiB saturation, AWS qualification, or main-campaign admission.",
                      "evidence": refs + [contract_ref, current_ref]})
    # Validate candidate receipt shape against the live campaign gate before writing.
    # The promoter later invokes require_telemetry_allocation_qualification on
    # the replaced canonical receipt and rolls back if the live gate rejects it.
    if (candidate.get("qualification_stage") != "LOCAL_PINNED_X86_READINESS"
            or candidate.get("contract_id") != contract.get("contract_id")
            or set(contract["requested_scope"]) - set(candidate["covered_scope"])):
        raise RuntimeError("candidate does not satisfy current qualification contract")
    out = BASE / "local-readiness-candidate-v1.json"
    data = (json.dumps(candidate, indent=2, sort_keys=True) + "\n").encode()
    fd = os.open(out, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    print(json.dumps({"candidate": str(out.relative_to(ROOT)), "sha256": hashlib.sha256(data).hexdigest(),
                      "evidence_count": len(candidate["evidence"]), "main_campaign_admitted": False,
                      "canonical_modified": False, "pressure_pass_required": True}, indent=2))


if __name__ == "__main__":
    main()
