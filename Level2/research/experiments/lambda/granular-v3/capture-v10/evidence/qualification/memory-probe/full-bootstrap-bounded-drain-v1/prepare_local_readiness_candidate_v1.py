#!/usr/bin/env python3
"""Prepare a separate, fail-closed LOCAL_PINNED_X86_READINESS receipt candidate.

This is an offline evidence issuer. It does not mutate the canonical qualification
receipt, execute tests, access AWS, or assert main-campaign admission.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[4]
BASE = Path("evidence/qualification/memory-probe/full-bootstrap-bounded-drain-v1")
FREEZE_SHA = "a1e6b5b1be3556b473d8ab41e8d658ef2fc79d39b7fc33c7b9719c7b38f5fac1"
BUILD_SHA = "b994bc8910adb65464bffa6423f941521fa26aafcc7bfd4cdccff79761b928da"
WORKER_SHA = "360f1aab8c5c88406e13edb7bd87c86c6355a971fa72f96fef401cfff9c2f687"
LAYER_SHA = "28ceb340f805bd893bb45d17f8e447d33bdafa2c9b1bce12e44a4f0532b17201"
OLD_CANONICAL_SHA = "488b44b57c3c2148e37662eb61a5e242407ec7cf03add54a10fd86380e0dc596"
PRESSURE_ARCHIVE = Path("/tmp/edinburgh-qual/pressure-current-v1/run001-output/pressure-current-v1-run-001-73e495ad-b024-4e07-be82-1b8d3eef94dc.tar.gz")
PRESSURE_RECEIPT = PRESSURE_ARCHIVE.with_name(PRESSURE_ARCHIVE.name.removesuffix(".tar.gz") + ".receipt.json")
VM_DIR = Path("/tmp/edinburgh-qual/pressure-current-v1/run001/vm")
EXPECTED_REMOTE_IDENTITY = {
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


def sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def require_file(rel_or_abs: Path, expected: str | None = None) -> tuple[Path, dict]:
    path = rel_or_abs if rel_or_abs.is_absolute() else ROOT / rel_or_abs
    if path.is_symlink() or not path.is_file():
        raise RuntimeError(f"required regular file missing or symlink: {path}")
    actual = sha(path)
    if expected is not None and actual != expected:
        raise RuntimeError(f"SHA-256 mismatch for {path}: {actual}")
    return path, {"path": str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else str(path),
                  "bytes": path.stat().st_size, "sha256": actual}


def load(rel: Path, expected: str | None = None):
    path, ref = require_file(rel, expected)
    return json.loads(path.read_text()), ref


def exclusive_preserve(src: Path, dst: Path, expected: str) -> None:
    data = src.read_bytes()
    if hashlib.sha256(data).hexdigest() != expected:
        raise RuntimeError("canonical qualification receipt changed from reviewed bytes")
    try:
        fd = os.open(dst, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        if dst.read_bytes() != data:
            raise RuntimeError("existing hash-named history copy differs from canonical bytes")
    else:
        with os.fdopen(fd, "wb") as out:
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
        if dst.read_bytes() != data:
            raise RuntimeError("history copy readback mismatch")


def main() -> int:
    sys.path.insert(0, str(ROOT / "python"))
    from campaign import (BOOTSTRAP_BUILD_PROFILE, EXTENSION_BUILD_PROFILE,
                          EXTENSION_PROFILE_OVERRIDE)

    freeze, freeze_ref = load(Path("evidence/source/freeze.json"))
    build, build_ref = load(Path("evidence/build/manifest.json"), BUILD_SHA)
    contract, contract_ref = load(Path("config/telemetry-allocation-contract-v2.json"),
        "a3cc3cc9d0dc5da17849b20e0453ecb0b8ca1e46b5c36492497269a5062b130d")
    if freeze.get("status") != "FROZEN" or freeze_ref["sha256"] != FREEZE_SHA:
        raise RuntimeError("current frozen-source identity mismatch")
    if (build.get("source_freeze_sha256") != FREEZE_SHA or build.get("architecture") != "x86_64"
            or build.get("remote_trace_memory_identity") != EXPECTED_REMOTE_IDENTITY
            or build.get("extension_build_profile") != EXTENSION_BUILD_PROFILE
            or build.get("bootstrap_build_profile") != BOOTSTRAP_BUILD_PROFILE
            or build.get("extension_profile_override") != EXTENSION_PROFILE_OVERRIDE):
        raise RuntimeError("current build identity/profile/limits mismatch")
    if contract.get("contract_id") != "lambda-granular-v3-remote-helper-telemetry-allocation-v1":
        raise RuntimeError("unexpected telemetry contract")
    if (contract.get("accounting_envelope_bytes") != 56 * 1024**2
            or contract.get("combined_allocation_cap_bytes") != 64 * 1024**2
            or contract.get("unassigned_headroom_bytes") != 8 * 1024**2
            or contract.get("physical_rss_hard_cap") is not False):
        raise RuntimeError("approved finite envelope semantics changed")

    package_review, pkg_ref = load(BASE / "package-review-v1.json",
        "11a9f211d2f84c8b329b0135c2d330857e7772a42cd51c6b6a2c3b4b406ec3ba")
    if (package_review.get("status") != "ROOT_REVIEWED_PACKAGE_IDENTITIES_ONLY"
            or package_review.get("runtime_qualification_claimed") is not False
            or package_review.get("source_freeze_sha256") != FREEZE_SHA
            or package_review.get("manifest_sha256") != BUILD_SHA
            or package_review.get("artifacts", {}).get("worker", {}).get("sha256") != WORKER_SHA
            or package_review.get("artifacts", {}).get("layer", {}).get("sha256") != LAYER_SHA):
        raise RuntimeError("package review does not bind exact current package")
    for name, expected in (("worker", WORKER_SHA), ("layer", LAYER_SHA)):
        artifact_path = Path(package_review["artifacts"][name]["path"])
        _, artifact_ref = require_file(artifact_path, expected)
        if artifact_ref["bytes"] != package_review["artifacts"][name]["bytes"]:
            raise RuntimeError(f"{name} artifact byte count changed")
        if name == "worker":
            worker_artifact_ref = artifact_ref
        else:
            layer_artifact_ref = artifact_ref

    owner_rel = Path("evidence/qualification/memory-probe/telemetry-allocation-ownership-bounded-drain-v1")
    owner, owner_ref = load(owner_rel / "source-ownership-review.json",
        "53c72c28047755ceaa2114f2cb4cdb458e2f77d451b3fc1febd3e5e8a80303e7")
    owner_receipt, owner_receipt_ref = load(owner_rel / "receipt.json",
        "2bcd9c72d1fad2b171b4c31e41e69fad053320370c18c87561338948e67a961e")
    if (owner.get("status") != "SOURCE_SCOPE_REVIEW_CURRENT_FREEZE_NOT_QUALIFICATION"
            or owner.get("identity", {}).get("source_freeze_sha256") != FREEZE_SHA
            or owner.get("identity", {}).get("build_manifest_sha256") != BUILD_SHA
            or owner.get("identity", {}).get("worker_package_sha256") != WORKER_SHA
            or owner.get("identity", {}).get("telemetry_layer_sha256") != LAYER_SHA
            or "no new uncovered telemetry allocation" not in owner.get("qualification_conclusion", "").lower()
            or owner_receipt.get("source_freeze_sha256") != FREEZE_SHA
            or owner_receipt.get("build_manifest_sha256") != BUILD_SHA):
        raise RuntimeError("current source ownership review identity or conclusion mismatch")

    pair, pair_ref = load(BASE / "paired-run-archive-audit-v2.json",
        "bf85dc951050bde476919aea1e03d61c796793983f839c4d0479495af58f4003")
    if (pair.get("status") != "PAIRED_ARCHIVES_AUDITED"
            or pair.get("build", {}).get("source_freeze_sha256") != FREEZE_SHA
            or pair.get("build", {}).get("manifest_sha256") != BUILD_SHA
            or pair.get("execution_claims", {}).get("cloud_calls_by_auditor") is not False
            or pair.get("execution_claims", {}).get("vm_started_by_auditor") is not False):
        raise RuntimeError("paired Q3/Q9 archive audit mismatch")
    q_refs = []
    for run in ("Q3", "Q9"):
        row = pair["runs"][run]
        if (not row.get("archive", {}).get("expected_sha256_matches")
                or row.get("archive", {}).get("receipt", {}).get("status") != "RESULTS_ARCHIVED"
                or row.get("archive", {}).get("receipt", {}).get("guest_exit_code") != 0
                or row.get("trace_audit", {}).get("complete") is not True
                or row.get("trace_audit", {}).get("rejected_events") != 0
                or row.get("trace_audit", {}).get("decoded_open_spans") != 0
                or row.get("lifecycle", {}).get("helper_final_workspace_cleanup") is not True):
            raise RuntimeError(f"{run} archive is incomplete")
        _, arc = require_file(Path(row["archive"]["path"]), row["archive"]["sha256"])
        _, rec = require_file(Path(row["archive"]["receipt"]["path"]), row["archive"]["receipt"]["sha256"])
        q_refs.extend([arc, rec])

    protocol, proto_ref = load(BASE / "protocol-current-v1/audit-report.json",
        "87ba2447b7bd3f747226228ca23fee9030ba14e0fbd27b7ec21849c596611c88")
    ps = protocol.get("suite_summary", {})
    if (protocol.get("result") != "PASS_COMPONENTS_ONLY"
            or ps.get("status") != "RAW_CASE_SUMMARY_NOT_QUALIFICATION"
            or ps.get("admission_eligible") is not False
            or ps.get("combined_64_mib_qualified") is not False
            or protocol.get("identities", {}).get("source_freeze_sha256") != FREEZE_SHA
            or protocol.get("identities", {}).get("canonical_build_manifest_sha256") != BUILD_SHA):
        raise RuntimeError("protocol evidence is not a current, non-admission component pass")
    proto_archive = protocol["archive"]["identity"]
    proto_path = BASE / "protocol-current-v1/q3-run001-output/remote-protocol-v10-5fb3d59b-918b-4c11-a02e-3506fb80adb6.tar.gz"
    _, proto_archive_ref = require_file(proto_path, proto_archive["sha256"])
    proto_receipt_path = proto_path.with_name(proto_path.name.removesuffix(".tar.gz") + ".receipt.json")
    proto_receipt, proto_receipt_ref = load(proto_receipt_path)
    if (proto_receipt.get("status") != "RESULTS_ARCHIVED"
            or proto_receipt.get("guest_exit_code") != 0
            or proto_receipt.get("archive_sha256") != proto_archive["sha256"]
            or proto_receipt.get("admission_eligible") is not False):
        raise RuntimeError("protocol raw receipt does not bind audited component archive")

    pressure, pressure_ref = load(BASE / "pressure-current-v1/independent-audit-run001-v1.json",
        "ff67d43f7b48e9eeab895e3c6fff7b134f29a86b7fad01454e16c96ccf592bab")
    candidate, candidate_ref = load(BASE / "pressure-current-v1/candidate-001/candidate-manifest.json",
        "fc6f6dea65aff26386c99fa2021eccbb234aa6b6f70e568bb35f0d21e08a68ae")
    if (pressure.get("status") != "SUPPLEMENTAL_PRESSURE_PROTOCOL_PASS_NOT_ADMISSION"
            or pressure.get("narrow_pass") is not True
            or pressure.get("admission_eligible") is not False
            or pressure.get("combined_64_mib_qualified") is not False
            or not pressure.get("checks") or not all(pressure["checks"].values())
            or pressure.get("independent_audit", {}).get("source_freeze_sha256") != FREEZE_SHA
            or pressure.get("independent_audit", {}).get("build_manifest_sha256") != BUILD_SHA
            or pressure.get("independent_audit", {}).get("candidate_manifest_sha256") != candidate_ref["sha256"]
            or pressure.get("independent_audit", {}).get("archive_sha256") != pressure.get("archive_integrity", {}).get("archive_sha256")
            or candidate.get("source_freeze_sha256") != FREEZE_SHA
            or candidate.get("canonical_build_manifest_sha256") != BUILD_SHA
            or candidate.get("canonical_build", {}).get("package_sha256") != WORKER_SHA
            or candidate.get("canonical_build", {}).get("telemetry_layer_sha256") != LAYER_SHA):
        raise RuntimeError("pressure report/candidate current identity or pass status mismatch")
    raw_ref = require_file(PRESSURE_ARCHIVE, pressure["archive_integrity"]["archive_sha256"])[1]
    raw_receipt, raw_receipt_ref = load(PRESSURE_RECEIPT)
    if (raw_receipt.get("status") != "RESULTS_ARCHIVED" or raw_receipt.get("guest_exit_code") != 0
            or raw_receipt.get("admission_eligible") is not False
            or raw_receipt.get("archive_sha256") != pressure["archive_integrity"]["archive_sha256"]):
        raise RuntimeError("pressure raw sidecar is not the audited successful non-admission run")
    audit_identity = pressure["independent_audit"]
    if (audit_identity.get("host_guard_receipt_sha256") != "8da7a4729a153fd34ae1264ee9a47b927012ec317baa4e91a2439f32defd2640"
            or audit_identity.get("strict_verifier_sha256") != "bf1c6d74c3c80602dd870f9bd1ae8f08609ec0ef672f667d1d335d37370ae4c3"):
        raise RuntimeError("pressure audit provenance changed")
    _, strict_verifier_ref = require_file(Path(audit_identity["strict_verifier_path"]),
        audit_identity["strict_verifier_sha256"])
    prep_ref = require_file(VM_DIR / "preparation-receipt.json",
        "68c14b559ffdbf3394bccb38b99f7ccea38ec18dbec347775017c4ed7c662825")[1]
    guard_ref = require_file(VM_DIR / "host-guard-simultaneous-pressure-current-v1-run-001.json",
        "8da7a4729a153fd34ae1264ee9a47b927012ec317baa4e91a2439f32defd2640")[1]

    build_action, build_action_ref = load(Path("evidence/actions/a3c01e2645a64422910a93c0a5e0fba6/terminal.json"),
        "6a0dc45c2ab5d85b2757fe4089719f64bf789a613b95498d498a5ced3ee63de7")
    if build_action.get("exit_code") != 0 or build_action.get("action_id") != "a3c01e2645a64422910a93c0a5e0fba6":
        raise RuntimeError("current build action not terminal-success")

    canonical_path = ROOT / "evidence/qualification/telemetry-allocation-x86.json"
    _, canonical_ref = require_file(Path("evidence/qualification/telemetry-allocation-x86.json"), OLD_CANONICAL_SHA)
    history = ROOT / "evidence/qualification/history" / f"telemetry-allocation-x86.json.{OLD_CANONICAL_SHA}.json"
    exclusive_preserve(canonical_path, history, OLD_CANONICAL_SHA)

    script_ref = require_file(Path(__file__).resolve())[1]
    evidence = [freeze_ref, build_ref, build_action_ref, contract_ref, pkg_ref,
                worker_artifact_ref, layer_artifact_ref,
                owner_ref, owner_receipt_ref, pair_ref, *q_refs, proto_ref,
                proto_archive_ref, proto_receipt_ref, candidate_ref, pressure_ref, raw_ref,
                raw_receipt_ref, prep_ref, guard_ref, canonical_ref,
                strict_verifier_ref,
                {"path": str(history.relative_to(ROOT)), "bytes": history.stat().st_size,
                 "sha256": sha(history)}]
    if evidence[-1]["sha256"] != OLD_CANONICAL_SHA:
        raise RuntimeError("canonical history preservation failed")

    candidate_receipt = {
        "schema_version": 1,
        "qualification_stage": "LOCAL_PINNED_X86_READINESS",
        "outcome": "PASS",
        "contract_id": contract["contract_id"],
        "source_freeze_sha256": FREEZE_SHA,
        "build_manifest_sha256": BUILD_SHA,
        "worker_package_sha256": WORKER_SHA,
        "telemetry_layer_sha256": LAYER_SHA,
        "architecture": "x86_64",
        "covered_scope": contract["requested_scope"],
        "accounting_envelope_bytes": 56 * 1024**2,
        "unassigned_headroom_bytes": 8 * 1024**2,
        "combined_allocation_cap_bytes": 64 * 1024**2,
        "physical_rss_hard_cap": False,
        "review_script_sha256": script_ref["sha256"],
        "remote_trace_memory_identity": EXPECTED_REMOTE_IDENTITY,
        "build_profiles": {
            "extension_build_profile": EXTENSION_BUILD_PROFILE,
            "bootstrap_build_profile": BOOTSTRAP_BUILD_PROFILE,
            "extension_profile_override": EXTENSION_PROFILE_OVERRIDE,
        },
        "scope_limits": [
            "56 MiB additive accounting envelope: 16 MiB worker fixed heap plus 40 MiB helper RLIMIT_AS.",
            "The 4 MiB producer arena is nested in worker fixed heap; helper 31 MiB Rust allocator cap and shared ring mapping are nested in helper RLIMIT_AS.",
            "8 MiB remains unassigned within the 64 MiB total; this is not a physical RSS cap.",
            "Pressure and protocol receipts are finite component evidence; they do not qualify AWS behavior, full worker query runtime allocations, physical RSS, or main campaign readiness/stress/overhead/fault gates.",
        ],
        "main_campaign_admitted": False,
        "decision": "Finite local pinned-x86 readiness evidence candidate for the exact current freeze/build. Q3/Q9, protocol, ownership, and pressure inputs are bound as component evidence; this candidate itself does not admit main-campaign dispatch.",
        "evidence": evidence,
    }
    out = ROOT / BASE / "local-readiness-candidate-v1.json"
    payload = (json.dumps(candidate_receipt, indent=2, sort_keys=True) + "\n").encode()
    try:
        fd = os.open(out, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        raise RuntimeError(f"candidate already exists; refusing overwrite: {out}")
    with os.fdopen(fd, "wb") as f:
        f.write(payload)
        f.flush()
        os.fsync(f.fileno())
    print(json.dumps({"candidate_path": str(out), "candidate_sha256": hashlib.sha256(payload).hexdigest(),
                      "canonical_receipt_preserved_sha256": OLD_CANONICAL_SHA,
                      "evidence_count": len(evidence), "main_campaign_admitted": False}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
