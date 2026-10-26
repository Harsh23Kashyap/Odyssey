#!/usr/bin/env python3
"""Prepare a clean, noncanonical f3/eaa local-readiness review candidate.

The issuer deliberately builds an explicit current receipt instead of copying
the active canonical receipt or v1 candidate. Mutable identity/source inputs
are copied byte-for-byte into content-addressed snapshots under this candidate.
It performs no cloud calls, VM work, deployment, or canonical write.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[5]
HERE = Path(__file__).resolve().parent
BASE = ROOT / "evidence/qualification/platform-group-allocation-v1"
H = BASE / "helper-small-arena-v1"
AL = BASE / "al2023-analysis"
V1 = H / "local-readiness-f3-v1/local-readiness-candidate-f3-v1.json"
V1_SHA = "197dacf925c4444877b0e97711c0bf342868b181467d1b1f18b4a2b528a5ea9d"
FREEZE = "f3ed100778e539375e2363cea72c846b230b4018f3effacc1e2ac0edb7f02705"
MANIFEST = "eaa172c70e78112f4bf7a881b34a17450e871924eafc2a3a38d6af17dae7f3a9"
CANONICAL_SHA = "1b1ae89234f32af3618c1cad3becb67bc2bb49ce912abe4eb252b6de39a5d501"
WORKER = "8c5f42192fa57cb3315b9f027ca2a239bd6ae3eaf01c09c0f9ad3b2a2f6a20ea"
LAYER = "613d82e995075e5712363269d3f56a577908a34fa0ee6edb7a8dbbe7faa29db7"
HELPER = "197369b9434606ae21c5221d56aa7a613d9122f45bd9ef048c6773e6e2702219"
LAUNCHER = "13b78ffc7cca4c437eca8d863d86effc230761a7c8f14d1d5296ddccbb9875bb"
OWNER_REVIEW_SHA = "0342a83972f5d7975fbd22b4464c6c607a5b9c7c4584e3e1de8a6eb82f913a6a"
OWNER_REVIEW = H / "local-readiness-f3-v1/root-current-worker-allocation-review-f3-v1.json"
CANONICAL = ROOT / "evidence/qualification/telemetry-allocation-x86.json"
CONTRACT = ROOT / "config/telemetry-allocation-contract-v2.json"
OUTPUT = HERE / "local-readiness-candidate-f3-v2-clean.json"
IMMUTABLE = HERE / "immutable-inputs"

# These active project paths are mutable names. Snapshot them under their byte
# digest and refer only to the snapshot paths in the new candidate.
SNAPSHOT_PATHS = (
    Path("evidence/qualification/telemetry-allocation-x86.json"),
    Path("evidence/source/freeze.json"),
    Path("evidence/build/manifest.json"),
    Path("evidence/gates/build.json"),
    Path("config/telemetry-allocation-contract-v2.json"),
    Path("Cargo.toml"),
    Path("src/bin/bootstrap.rs"),
    Path("src/telemetry_allocations.rs"),
    Path("crates/telemetry-fixed-heap/Cargo.toml"),
    Path("crates/telemetry-fixed-heap/src/lib.rs"),
)


def digest_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def require(condition: bool, why: str) -> None:
    if not condition:
        raise RuntimeError(why)


def rel(path: Path) -> str:
    return path.relative_to(ROOT).as_posix()


def evidence_ref(path: Path, expected: str | None = None, *, classification: str | None = None) -> dict:
    p = path if path.is_absolute() else ROOT / path
    if p.is_symlink() or not p.is_file():
        raise RuntimeError(f"MISSING_OR_NONREGULAR_EVIDENCE: {p}")
    actual = digest(p)
    if expected and actual != expected:
        raise RuntimeError(f"EVIDENCE_HASH_MISMATCH: {p}: expected {expected}, got {actual}")
    row = {"path": rel(p), "bytes": p.stat().st_size, "sha256": actual}
    if classification:
        row["classification"] = classification
    return row


def load_object(path: Path, expected: str | None = None) -> tuple[dict, dict]:
    row = evidence_ref(path, expected)
    value = json.loads(path.read_text())
    require(isinstance(value, dict), f"EXPECTED_JSON_OBJECT: {path}")
    return value, row


def snapshot(path: Path, expected: str) -> dict:
    source = ROOT / path
    source_ref = evidence_ref(source, expected)
    data = source.read_bytes()
    identity = digest_bytes(data)
    target = IMMUTABLE / identity / path
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        require(not target.is_symlink() and digest(target) == identity,
                f"IMMUTABLE_SNAPSHOT_COLLISION: {target}")
    else:
        with target.open("xb") as f:
            f.write(data)
        os.chmod(target, 0o444)
    require(target.stat().st_size == len(data) and digest(target) == identity,
            f"SNAPSHOT_COPY_MISMATCH: {path}")
    return {"path": rel(target), "bytes": len(data), "sha256": identity}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--freeze-sha256", required=True)
    ap.add_argument("--manifest-sha256", required=True)
    ap.add_argument("--canonical-sha256", required=True)
    args = ap.parse_args()
    require((args.freeze_sha256, args.manifest_sha256, args.canonical_sha256) ==
            (FREEZE, MANIFEST, CANONICAL_SHA), "EXACT_F3_EAA_CANONICAL_PRECONDITION_REQUIRED")
    require(not OUTPUT.exists() and not OUTPUT.is_symlink(),
            "V2_CANDIDATE_EXISTS; do not overwrite a prior candidate")

    # Pin and inspect the exact v1 candidate, active canonical, contract and
    # current source/build identities before making snapshots or candidate.
    v1, v1_ref = load_object(V1, V1_SHA)
    canonical, canonical_live_ref = load_object(CANONICAL, CANONICAL_SHA)
    contract, contract_live_ref = load_object(CONTRACT,
        "a3cc3cc9d0dc5da17849b20e0453ecb0b8ca1e46b5c36492497269a5062b130d")
    freeze_live, freeze_live_ref = load_object(ROOT / "evidence/source/freeze.json", FREEZE)
    build_live, build_live_ref = load_object(ROOT / "evidence/build/manifest.json", MANIFEST)
    require(build_live.get("source_freeze_sha256") == FREEZE
            and build_live.get("package_sha256") == WORKER
            and build_live.get("telemetry_layer_sha256") == LAYER
            and build_live.get("architecture") == "x86_64",
            "CURRENT_BUILD_IDENTITIES_MISMATCH")
    owner, owner_live_ref = load_object(OWNER_REVIEW, OWNER_REVIEW_SHA)
    require(owner.get("source_freeze_sha256") == FREEZE
            and owner.get("build_manifest_sha256") == MANIFEST
            and owner.get("worker_package_sha256") == WORKER
            and owner.get("worker_bootstrap_sha256") == "b896ea8a8b5aa13edafb8b93de9e26ce07d8bad3373201e6ecd58b1f8fbb8159"
            and owner.get("review_status") == "ROOT_VERIFIED_CURRENT_F3_SOURCE_TEST_AND_RUNTIME"
            and owner.get("worker_allocation_ownership_pass") is True
            and owner.get("no_system_allocator_fallback_pass") is True
            and owner.get("all_evidence_rehashed") is True,
            "ROOT_VERIFIED_CURRENT_F3_WORKER_ALLOCATION_REVIEW_MISMATCH")

    # Snapshot every mutable identity/config/source path referenced by v1.
    old_map = {row["path"]: row for row in v1["evidence"]}
    snapshot_map: dict[str, dict] = {}
    for path in SNAPSHOT_PATHS:
        old = old_map.get(path.as_posix())
        if old:
            snapshot_map[path.as_posix()] = snapshot(path, old["sha256"])
        else:
            current_hash = digest(ROOT / path)
            snapshot_map[path.as_posix()] = snapshot(path, current_hash)
    # Preserve the predecessor candidate as an immutable historical input.
    v1_snapshot = snapshot(V1.relative_to(ROOT), V1_SHA)

    # Verify and carry all 1,944 v1 proof dependencies, relocating mutable
    # source/build/config/canonical references to content-addressed snapshots.
    current_refs: list[dict] = []
    for row in v1["evidence"]:
        original = row["path"]
        if original in snapshot_map:
            target = snapshot_map[original]
            classification = "historical_predecessor_only" if original == CANONICAL.relative_to(ROOT).as_posix() else "current_f3_immutable_source_identity"
            current_refs.append({**target, "classification": classification})
            continue
        p = ROOT / original
        # Old c613 binary and run010 output are retained only as historical
        # paired-comparator evidence, never as current f3 runtime proof.
        old_comparator = ("/warm20-run010-" in "/" + original
                          or "/c613a56d42e300419908371dbc0974990b50015c302cf0b2911344c7179292ef/" in "/" + original)
        cls = "historical_comparator_not_current_f3_proof" if old_comparator else None
        current_refs.append(evidence_ref(p, row["sha256"], classification=cls))

    script_ref = evidence_ref(Path(__file__))
    current_refs.append({**script_ref, "classification": "candidate_issuer"})
    # Root allocator review is already among v1 dependencies; require its exact
    # current pin and keep it explicitly visible in the top-level index.
    require(any(r["path"] == owner_live_ref["path"] and r["sha256"] == OWNER_REVIEW_SHA
                for r in current_refs), "ROOT_ALLOCATOR_REVIEW_NOT_IN_CARRIED_EVIDENCE")

    ref_by_path = {row["path"]: row for row in current_refs}
    all_refs = dedupe(current_refs)
    historical_refs = [r for r in all_refs if r.get("classification", "").startswith("historical")]
    active_refs = [r for r in all_refs if not r.get("classification", "").startswith("historical")]
    def current(path: Path) -> dict:
        old_path = path.relative_to(ROOT).as_posix()
        if old_path in snapshot_map:
            return snapshot_map[old_path]
        row = old_map.get(old_path)
        if row:
            return ref_by_path.get(old_path) or evidence_ref(ROOT / old_path, row["sha256"])
        return evidence_ref(path)

    # Bind exact current raw query, protocol, and run011 runtime assets.
    qbase = H / "query-fixtures-002"
    q3_archive = qbase / "vm/q3/run001-output/full-bootstrap-f1544da0-b45c-491a-ab61-6524bcb5b678.tar.gz"
    q9_archive = qbase / "vm/q9/run001-output/full-bootstrap-f6bf83dd-1630-44e8-8aec-35ddde526643.tar.gz"
    p_archive = H / "protocol-run001-output/remote-helper-small-arena-protocol-v1-7964a40e-9b26-4fb9-9091-4dd063e0bc2e.tar.gz"
    p_candidate = H / "protocol-candidate-001/candidate-manifest.json"
    p_prep = H / "protocol-run001-work/preparation-receipt.json"
    p_guard = H / "protocol-run001-work/host-guard-helper-small-arena-protocol-v1.json"
    p_assertions = H / "protocol-case-assertions-v1.json"
    p_integrity = H / "protocol-archive-integrity-v1.json"
    p_source_put = H / "protocol-source-and-put-audit-v1.json"
    q_audit = H / "exported-trace-audit-v1.json"
    q_crosscheck = H / "query-identity-crosscheck-v1.json"
    warm_report = AL / "warm20-run011-output/warm20-run011/pressure-fixture/report.json"
    warm_prep = AL / "warm20-run011-work/preparation-receipt.json"
    warm_candidate = AL / "warm20-run011-candidate/candidate-manifest.json"
    warm_prelaunch = AL / "warm20-run011-work/root-prelaunch-review-v1.json"
    pair_audit = AL / "warm20-pair-audit-v1.json"
    preservation = AL / "warm20-pair-preservation-v1"

    # Cross-check all current protocol and current-helper bindings before issue.
    query_audit, _ = load_object(q_audit, "2f470210be9336acb638f09ce78ae0366a28c89a1a89d0cc81e5f4ec1cad9d0c")
    crosscheck, _ = load_object(q_crosscheck, "6c2d86e23f6f5125b5268232af8377e0afccc1e296564bae16ace25a81f20073")
    pcand, _ = load_object(p_candidate, "a0b25fd6bdd734c503691d8bbf6dbddb6ce59ebc80ca629c5eb9af7df8845284")
    passert, _ = load_object(p_assertions, "75c9f552bec75fa98d4f40cec034d7a8160b80a9235f934b8288a1d5627a4458")
    pintegrity, _ = load_object(p_integrity, "e58d85951d5b2de080892c2a245adeab0720823b023bf1434d72f697bd15e2f8")
    pput, _ = load_object(p_source_put, "67f73e1a5ebd5647949dc584b14f712cc1b212d1d209e33c32e85009fdafcc55")
    require(pcand.get("source_freeze_sha256") == FREEZE
            and pcand.get("canonical_build_manifest_sha256") == MANIFEST
            and pcand.get("qualification_status") == "NOT_QUALIFIED"
            and len(pcand.get("files", [])) == 992
            and pcand.get("binaries", {}).get("telemetry-extension") == HELPER
            and pcand.get("binaries", {}).get("telemetry-limit-launcher") == LAUNCHER,
            "CURRENT_PROTOCOL_CANDIDATE_BINDING_MISMATCH")
    require(passert.get("status") == "PASS_CASE_ASSERTIONS_ONLY"
            and len(passert.get("checks", [])) == 53
            and all(c.get("passed") is True for c in passert["checks"])
            and len(passert.get("cases", {})) == 5
            and pintegrity.get("status") == "PASS_ARCHIVE_INTEGRITY_ONLY"
            and pintegrity.get("archive_sha256") == "a64ebf61a22f4d40c48ac6b550dfbed6416a45b78fa85719683b655b38ad5986"
            and len(pintegrity.get("suite_summary", [])) == 6
            and pput.get("source_freeze_sha256") == FREEZE,
            "CURRENT_PROTOCOL_ARCHIVE_ASSERTIONS_OR_SOURCE_PUT_PROOF_MISMATCH")
    warm, _ = load_object(warm_report, "a4565559a274079cf1844ce64209edc8c448aa059808e8078f09c61b8b965ff5")
    warm_cand, _ = load_object(warm_candidate, "368b75dddac42bc6750299c096ad2226ba50359f16a94d2cb0ea41f34c5a3888")
    require(warm_cand.get("source_freeze_sha256") == FREEZE
            and warm_cand.get("canonical_build_manifest_sha256") == MANIFEST
            and warm_cand.get("production_helper_sha256") == HELPER
            and warm_cand.get("production_launcher_sha256") == LAUNCHER
            and warm.get("requested_rounds") == 20
            and warm.get("worker_identity_same_across_rounds") is True
            and warm.get("helper_pid_same_across_rounds") is True
            and warm.get("simultaneous_pressure_overlap", {}).get("verified") is True
            and len(warm.get("simultaneous_pressure_overlap", {}).get("rounds", [])) == 20,
            "CURRENT_WARM_RUN011_BINDING_OR_OVERLAP_MISMATCH")

    # Current-only evidence index. Run010 is retained in the paired archive and
    # evidence list but explicitly labeled a historical f03 comparator.
    q_raw = {
        "Q3": {"archive": current(q3_archive),
               "receipt": current(qbase / "vm/q3/run001-output/full-bootstrap-f1544da0-b45c-491a-ab61-6524bcb5b678.receipt.json"),
               "identity_lock": current(qbase / "q3/identity-lock.json"),
               "preparation": current(qbase / "vm/q3/run001-work/preparation-receipt.json")},
        "Q9": {"archive": current(q9_archive),
               "receipt": current(qbase / "vm/q9/run001-output/full-bootstrap-f6bf83dd-1630-44e8-8aec-35ddde526643.receipt.json"),
               "identity_lock": current(qbase / "q9/identity-lock.json"),
               "preparation": current(qbase / "vm/q9/run001-work/preparation-receipt.json")},
    }
    protocol_evidence = {
        "candidate_manifest": current(p_candidate), "archive": current(p_archive),
        "archive_receipt": current(p_archive.with_name(p_archive.name.removesuffix(".tar.gz") + ".receipt.json")),
        "preparation": current(p_prep), "host_guard": current(p_guard),
        "integrity": current(p_integrity), "case_assertions": current(p_assertions),
        "source_put_audit": current(p_source_put),
    }
    preservation_evidence = {
        "paired_runtime_archive": current(preservation / "paired-runtime-evidence.tar.gz"),
        "selection_manifest": current(preservation / "selection-manifest.json"),
        "root_review": current(preservation / "root-review.json"),
        "remote_full_get_verification": current(preservation / "remote-verification.json"),
        "upload_action_terminal": current(ROOT / "evidence/actions/0d66036be6eb4fe1b872c4a5f37c94f8/terminal.json"),
    }
    evidence_index = {
        "current_worker_allocation_review": current(OWNER_REVIEW),
        "current_source_delta_review": current(ROOT / "evidence/qualification/helper-small-arena-v1/root-source-review-v1.json"),
        "current_package_identity_review": current(ROOT / "evidence/qualification/helper-small-arena-v1/root-package-review-v1.json"),
        "current_Q3_Q9_trace_audit": current(q_audit),
        "current_Q3_Q9_identity_crosscheck": current(q_crosscheck),
        "current_Q3_Q9_raw_runs": q_raw,
        "current_protocol_suite": protocol_evidence,
        "current_helper_warm20_pair_audit": current(pair_audit),
        "current_helper_warm20_report": current(warm_report),
        "current_helper_warm20_preparation": current(warm_prep),
        "current_helper_warm20_candidate": current(warm_candidate),
        "current_helper_warm20_prelaunch_review": current(warm_prelaunch),
        "paired_runtime_preservation": preservation_evidence,
        "current_build_gate": snapshot_map["evidence/gates/build.json"],
    }
    truststore = {
        "classification": "CURRENT_F3_AL2023_WARM20_DIAGNOSTIC_ONLY_NOT_AWS_OR_64_MIB_QUALIFICATION",
        "source_freeze_sha256": FREEZE, "build_manifest_sha256": MANIFEST,
        "helper_sha256": HELPER, "launcher_sha256": LAUNCHER,
        "run": "warm20-run011", "rounds": 20, "verified_simultaneous_pressure_rounds": 20,
        "worker_identity_same_across_rounds": True, "helper_pid_same_across_rounds": True,
        "report": current(warm_report), "preparation_receipt": current(warm_prep),
        "candidate_manifest": current(warm_candidate), "prelaunch_review": current(warm_prelaunch),
        "pair_audit": current(pair_audit), "preservation": preservation_evidence,
        "limitations": [
            "mock TLS S3 and local AL2023 diagnostic; no AWS Lambda invocation",
            "allocator maxima are not synchronized total-process peaks",
            "VmRSS is observational and is not a hard cap",
            "warm20 findings do not establish the cause of any AWS failure",
        ],
    }
    source_review_path = ROOT / "evidence/qualification/helper-small-arena-v1/root-source-review-v1.json"
    source_review, _ = load_object(source_review_path,
        "1b36a44d244e256cf8c9a846b8bee15d9631d09ad4881716be02a50312e86d0c")
    source_delta = {
        "source_freeze_sha256": FREEZE, "build_manifest_sha256": MANIFEST,
        "root_source_review": current(source_review_path),
        "changed_frozen_paths": source_review.get("changed_paths", []),
        "qualification_pending_in_delta_review": source_review.get("qualification_pending"),
        "allocator_ownership_review": current(OWNER_REVIEW),
        "worker_package_sha256": WORKER,
        "prior_worker_closure_reused": False,
    }

    contract_scope = contract["requested_scope"]
    memory_identity = {
        "worker_fixed_heap_bytes": 16 * 1024**2,
        "worker_producer_arena_bytes": 4 * 1024**2,
        "helper_rlimit_as_bytes": 40 * 1024**2,
        "helper_rust_global_alloc_cap_bytes": 31 * 1024**2,
        "shared_ring_mapping_bytes": 1_052_672,
        "ring_slots": 4096, "ring_record_bytes": 176,
        "trace_protocol_version": 1, "producer_wait_ms": 100,
    }
    require(build_live.get("remote_trace_memory_identity") == memory_identity,
            "CURRENT_BUILD_MEMORY_IDENTITY_MISMATCH")
    script_hash = script_ref["sha256"]
    receipt = {
        "schema_version": 1,
        "qualification_stage": "LOCAL_PINNED_X86_READINESS",
        "outcome": "PASS",
        "contract_id": contract["contract_id"],
        "covered_scope": contract_scope,
        "architecture": "x86_64",
        "source_freeze_sha256": FREEZE,
        "build_manifest_sha256": MANIFEST,
        "worker_package_sha256": WORKER,
        "telemetry_layer_sha256": LAYER,
        "remote_trace_memory_identity": memory_identity,
        "build_profiles": {k: build_live[k] for k in (
            "bootstrap_build_profile", "extension_build_profile", "extension_profile_override")},
        "combined_allocation_cap_bytes": contract["combined_allocation_cap_bytes"],
        "accounting_envelope_bytes": contract["accounting_envelope_bytes"],
        "unassigned_headroom_bytes": contract["unassigned_headroom_bytes"],
        "scope_limits": [
            "16 MiB worker fixed heap plus 40 MiB helper RLIMIT_AS form the 56 MiB additive accounting envelope.",
            "4 MiB producer arena is nested in the worker heap; helper Rust allocator cap is nested in helper address space.",
            "8 MiB remains unassigned; no physical RSS hard cap or full-cap saturation is claimed.",
            "Evidence is bounded to local x86 functional, protocol, and warm pressure diagnostics; no AWS or main-campaign qualification.",
        ],
        "decision": (
            "Current f3/eaa local readiness evidence is bound to the current helper, launcher, worker package, and source/build identities. "
            "Q3/Q9 actual-bootstrap runs, the six-scenario current protocol suite, the root-verified current allocator review, and current-helper warm20 run011 support this local readiness candidate. "
            "The paired run010 result is retained only as an explicitly historical f03 comparator; no identical-worker reuse claim is carried."
        ),
        "qualification_evidence_index": evidence_index,
        "full_truststore_pressure_evidence": truststore,
        "local_readiness_source_delta": source_delta,
        "historical_context": {
            "predecessor_v1_candidate": v1_snapshot,
            "predecessor_active_canonical_snapshot": snapshot_map["evidence/qualification/telemetry-allocation-x86.json"],
            "predecessor_candidate_sha256": V1_SHA,
            "canonical_receipt_precondition_sha256": CANONICAL_SHA,
            "historical_source_build_ids": {"source_freeze_sha256": "c613a56d42e300419908371dbc0974990b50015c302cf0b2911344c7179292ef",
                "build_manifest_sha256": "7df2125675925d9bce4d7d22dae411a15c72ec0dd0e9bf8c41522d6d203aadc0"},
            "historical_warm_comparator": {"run": "warm20-run010", "helper_generation": "f03", "role": "paired historical comparator only"},
            "evidence_refs": historical_refs,
            "excluded_stale_claims": ["controller-only identical-worker reuse", "run012/f03 pressure as current f3 evidence",
                "c613/7df source/build qualification as current", "old canonical active evidence indexes and root-review claims"],
            "note": "Predecessor receipt is preserved as a SHA-pinned historical snapshot. None of its qualification claims or mutable active canonical path are copied into current fields.",
        },
        "canonical_receipt_precondition_sha256": CANONICAL_SHA,
        "main_campaign_admitted": False,
        "physical_rss_hard_cap": False,
        "local_only": True,
        "candidate_only": True,
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "review_script_sha256": script_hash,
        "root_review": {
            "status": "CANDIDATE_PREPARED_PENDING_REVIEW",
            "current_worker_allocation_review_sha256": OWNER_REVIEW_SHA,
            "candidate_receipt_reviewed": False,
            "promotion_authorized": False,
        },
        "preparation": {
            "issuer": rel(Path(__file__)), "issuer_sha256": script_hash,
            "immutable_input_root": rel(IMMUTABLE),
            "canonical_precondition_sha256": CANONICAL_SHA,
            "recorded_command_required": True,
            "decision_scope": "noncanonical local pinned x86 readiness candidate only",
        },
        "evidence": active_refs,
    }
    # Check each cited row against actual immutable/local bytes immediately
    # before creating the fresh v2 output path.
    for row in [*receipt["evidence"], *receipt["historical_context"]["evidence_refs"]]:
        evidence_ref(ROOT / row["path"], row["sha256"])
    fd = os.open(OUTPUT, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(receipt, f, indent=2, sort_keys=True)
        f.write("\n")


def dedupe(rows: list[dict]) -> list[dict]:
    out: dict[str, dict] = {}
    for row in rows:
        out[row["path"]] = row
    return [out[key] for key in sorted(out)]


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"CANDIDATE_V2_NOT_WRITTEN: {exc}", file=sys.stderr)
        raise SystemExit(2)
