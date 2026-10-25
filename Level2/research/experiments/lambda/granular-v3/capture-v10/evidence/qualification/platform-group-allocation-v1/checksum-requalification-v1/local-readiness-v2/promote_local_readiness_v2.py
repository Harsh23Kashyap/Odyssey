#!/usr/bin/env python3
"""Root-review-gated promoter for local-readiness-candidate-v2.json.

Prepared for review only. Do not run until root has reviewed the exact
candidate and current canonical hashes. On execution it preserves the old
canonical bytes under their hash before atomic replacement and rolls back if
the live campaign allocation/build gate rejects the candidate.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[5]
HERE = Path(__file__).resolve().parent
CANONICAL = ROOT / "evidence/qualification/telemetry-allocation-x86.json"
HISTORY = ROOT / "evidence/qualification/history"
APPROVED = HERE / "local-readiness-approved-v2.json"
PROMOTION = HERE / "local-readiness-promotion-v2.json"
EXPECTED_FREEZE = "10416f686b563c0949c298c57192d2b06e84308b6a083ed5cd2dffbe34b3a3b4"
EXPECTED_MANIFEST = "3dc2c2eebc693d8958c3e39d3572b540a74448ea7b3f1533efbf53da6fa5287d"
EXPECTED_CANONICAL = "2b2261bb94cb8476c89b5c1a1f9f8b2cdaa0adac77c8fa25b5154845bbd1c1e9"
EXPECTED_CANDIDATE = "dc5cf4c3ed2111243dfc4a04197146836c8f8280198c9958eb3cb9e7e9d6d225"


def sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def checked_ref(item: dict) -> Path:
    path = Path(item["path"])
    path = path if path.is_absolute() else ROOT / path
    if path.is_symlink() or not path.is_file() or path.stat().st_size != item.get("bytes") or sha(path) != item.get("sha256"):
        raise RuntimeError(f"EVIDENCE_REFERENCE_INVALID:{path}")
    return path


def write_new(path: Path, payload: bytes) -> None:
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as stream:
        stream.write(payload)
        stream.flush()
        os.fsync(stream.fileno())


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--candidate-sha256", required=True)
    parser.add_argument("--canonical-sha256", required=True)
    parser.add_argument("--root-review", action="store_true",
                        help="assert independent review of these exact candidate and canonical bytes")
    parser.add_argument("--preflight-only", action="store_true",
                        help="verify candidate and all evidence refs without writing or replacing any file")
    args = parser.parse_args()
    if not args.root_review and not args.preflight_only:
        raise RuntimeError("ROOT_REVIEW_REQUIRED")
    candidate_path = HERE / "local-readiness-candidate-v3.json"
    if APPROVED.exists() or PROMOTION.exists():
        raise RuntimeError("PROMOTION_ALREADY_RECORDED")
    if args.candidate_sha256 != EXPECTED_CANDIDATE or sha(candidate_path) != args.candidate_sha256:
        raise RuntimeError("CANDIDATE_BYTES_CHANGED_OR_NOT_REVIEWED")
    if (args.canonical_sha256 != EXPECTED_CANONICAL or CANONICAL.is_symlink()
            or not CANONICAL.is_file() or sha(CANONICAL) != args.canonical_sha256):
        raise RuntimeError("CANONICAL_PRECONDITION_CHANGED")

    original = CANONICAL.read_bytes()
    candidate = json.loads(candidate_path.read_text())
    contract = json.loads((ROOT / "config/telemetry-allocation-contract-v2.json").read_text())
    if (candidate.get("qualification_stage") != "LOCAL_PINNED_X86_READINESS"
            or candidate.get("outcome") != "PASS"
            or candidate.get("main_campaign_admitted") is not False
            or candidate.get("source_freeze_sha256") != EXPECTED_FREEZE
            or candidate.get("build_manifest_sha256") != EXPECTED_MANIFEST
            or candidate.get("canonical_receipt_precondition_sha256") != args.canonical_sha256
            or candidate.get("contract_id") != contract.get("contract_id")
            or not set(contract.get("requested_scope", [])).issubset(set(candidate.get("covered_scope", [])))
            or not candidate.get("evidence")):
        raise RuntimeError("CANDIDATE_SCHEMA_OR_IDENTITY_INVALID")
    if candidate.get("remote_trace_memory_identity") != {
            "worker_fixed_heap_bytes": 16 * 1024**2,
            "worker_producer_arena_bytes": 4 * 1024**2,
            "helper_rlimit_as_bytes": 40 * 1024**2,
            "helper_rust_global_alloc_cap_bytes": 31 * 1024**2,
            "shared_ring_mapping_bytes": 1_052_672,
            "ring_slots": 4096,
            "ring_record_bytes": 176,
            "trace_protocol_version": 1,
            "producer_wait_ms": 100}:
        raise RuntimeError("MEMORY_IDENTITY_INVALID")
    pressure = candidate.get("full_truststore_pressure_evidence", {})
    if (pressure.get("classification") != "AL2023_PRESSURE_FIXTURE_COMPLETED_LOCAL_SCOPE_ONLY_NOT_64_MIB_OR_AWS_QUALIFICATION"
            or pressure.get("interpretation", {}).get("aws_qualification") is not False
            or pressure.get("interpretation", {}).get("combined_64_mib_qualified") is not False
            or pressure.get("interpretation", {}).get("rss_claim") is not False):
        raise RuntimeError("LOCAL_PRESSURE_SCOPE_OR_LIMITATIONS_INVALID")
    platform_snapshot = candidate.get("platform_event_batch_snapshot_evidence", {})
    normalized_ref = pressure.get("platform_normalized_body", {})
    normalized_path = checked_ref(normalized_ref)
    normalized_body = json.loads(normalized_path.read_bytes())
    if (platform_snapshot.get("semantics") != "ARCHIVED_THIS_BATCH_ONLY; global_capture_complete=false"
            or pressure.get("interpretation", {}).get("global_capture_complete") is not False
            or normalized_body.get("delivery_status") != "ARCHIVED_THIS_BATCH_ONLY"
            or normalized_body.get("global_capture_complete") is not False):
        raise RuntimeError("PLATFORM_SNAPSHOT_GLOBAL_CAPTURE_SCOPE_INVALID")
    evidence_keys = set()
    for item in candidate["evidence"]:
        checked_ref(item)
        evidence_keys.add((item.get("path"), item.get("sha256")))
    for key, value in pressure.items():
        if key == "verified_copied_output_files":
            refs = value
        elif isinstance(value, dict) and {"path", "bytes", "sha256"}.issubset(value):
            refs = [value]
        else:
            continue
        for item in refs:
            checked_ref(item)
            if (item.get("path"), item.get("sha256")) not in evidence_keys:
                raise RuntimeError(f"PRESSURE_EVIDENCE_NOT_INCLUDED_IN_CANDIDATE_LIST:{key}")
    current_build = json.loads((ROOT / "evidence/build/manifest.json").read_text())
    if (sha(ROOT / "evidence/source/freeze.json") != EXPECTED_FREEZE
            or sha(ROOT / "evidence/build/manifest.json") != EXPECTED_MANIFEST
            or current_build.get("source_freeze_sha256") != EXPECTED_FREEZE):
        raise RuntimeError("CURRENT_SOURCE_BUILD_CHANGED")
    import sys
    sys.path.insert(0, str(ROOT / "python"))
    from campaign import gate_is_current, require_telemetry_allocation_qualification
    if not gate_is_current(ROOT, "build"):
        raise RuntimeError("BUILD_GATE_NOT_CURRENT")
    if args.preflight_only:
        print(json.dumps({"status": "PROMOTION_PREFLIGHT_PASS_NO_MUTATION",
                          "candidate_sha256": args.candidate_sha256,
                          "candidate_evidence_count": len(candidate["evidence"]),
                          "canonical_sha256_unchanged": args.canonical_sha256,
                          "main_campaign_admitted": False,
                          "canonical_modified": False}, sort_keys=True))
        return

    history_path = HISTORY / f"telemetry-allocation-x86.json.{args.canonical_sha256}.json"
    HISTORY.mkdir(parents=True, exist_ok=True)
    if history_path.exists():
        if history_path.is_symlink() or history_path.read_bytes() != original:
            raise RuntimeError("HASH_HISTORY_COLLISION")
    else:
        write_new(history_path, original)
    if sha(history_path) != args.canonical_sha256:
        raise RuntimeError("HASH_HISTORY_VERIFY_FAILED")

    candidate["root_review"] = {
        "candidate_sha256": args.candidate_sha256,
        "original_receipt_sha256": args.canonical_sha256,
        "method": "Rehashed all evidence, preserved active canonical bytes by hash, atomically replaced canonical, and checked the live build/allocation gate.",
    }
    approved_payload = (json.dumps(candidate, indent=2, sort_keys=True) + "\n").encode()
    write_new(APPROVED, approved_payload)
    pending = CANONICAL.with_name(CANONICAL.name + ".pending-local-readiness-v2")
    write_new(pending, approved_payload)
    os.replace(pending, CANONICAL)
    try:
        require_telemetry_allocation_qualification(ROOT, contract)
        if not gate_is_current(ROOT, "build"):
            raise RuntimeError("BUILD_GATE_CHANGED")
    except BaseException:
        rollback = CANONICAL.with_name(CANONICAL.name + f".rollback-local-readiness-v2-{os.getpid()}")
        write_new(rollback, original)
        os.replace(rollback, CANONICAL)
        raise
    result = {
        "status": "LOCAL_PINNED_X86_READINESS_ACCEPTED_NOT_MAIN_ADMISSION",
        "canonical_sha256": sha(CANONICAL),
        "approved_receipt_path": str(APPROVED.relative_to(ROOT)),
        "historical_receipt_sha256": args.canonical_sha256,
        "candidate_sha256": args.candidate_sha256,
        "evidence_count": len(candidate["evidence"]),
        "main_campaign_admitted": False,
        "created_utc": datetime.now(timezone.utc).isoformat(),
    }
    write_new(PROMOTION, (json.dumps(result, indent=2, sort_keys=True) + "\n").encode())
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
