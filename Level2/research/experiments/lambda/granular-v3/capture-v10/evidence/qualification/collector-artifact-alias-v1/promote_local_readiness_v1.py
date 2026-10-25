#!/usr/bin/env python3
"""Root-review-gated promoter for the collector artifact alias candidate.

Promotion is deliberately separate from preparation. It validates every
candidate reference, preserves the active canonical receipt by hash, replaces
the canonical atomically, and restores the original bytes if the live gate
rejects the receipt. Do not run without an independent review of exact hashes.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import tarfile
import tempfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
BASE = Path(__file__).resolve().parent
CANONICAL = ROOT / "evidence/qualification/telemetry-allocation-x86.json"
HISTORY = ROOT / "evidence/qualification/history"
EXPECTED_FREEZE = "c613a56d42e300419908371dbc0974990b50015c302cf0b2911344c7179292ef"
EXPECTED_MANIFEST = "7df2125675925d9bce4d7d22dae411a15c72ec0dd0e9bf8c41522d6d203aadc0"
EXPECTED_PRIOR_CANONICAL = "e8cbae4dda938618de7bfb86268ed86bee01a7a57aacebf410aa182cc0fa24c0"
EXPECTED_SOURCE_DELTA = "769fb8b2e91dee11a59496689b9095609fbd01be7b0f8cf7579bcecc6f6471f6"
EXPECTED_OFFLINE_AUDIT = "8969e3962e96fc3b0447577e31764874a55aac9875585721fb0893ace8de1e5e"
EXPECTED_OFFLINE_ACTION = "e53af0ee3ea7e35a04b816da5f3ac64d0878fe2563c2430573fbbe67d674892b"
CANDIDATE = BASE / "local-readiness-candidate-v1.json"
APPROVED = BASE / "local-readiness-approved-v1.json"
PROMOTION = BASE / "local-readiness-promotion-v1.json"


def sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def resolve_ref(item: dict) -> Path:
    if not isinstance(item, dict) or not isinstance(item.get("path"), str):
        raise RuntimeError("INVALID_EVIDENCE_REFERENCE")
    path = Path(item["path"])
    path = path if path.is_absolute() else ROOT / path
    if (path.is_symlink() or not path.is_file()
            or path.stat().st_size != item.get("bytes") or sha(path) != item.get("sha256")):
        raise RuntimeError(f"EVIDENCE_REFERENCE_MISMATCH:{path}")
    if "archive_member" in item:
        with tarfile.open(path, "r:gz") as archive:
            member = archive.getmember(item["archive_member"])
            extracted = archive.extractfile(member)
            if extracted is None:
                raise RuntimeError(f"ARCHIVE_MEMBER_MISSING:{item['archive_member']}")
            content = extracted.read()
        if (len(content) != item.get("member_bytes")
                or hashlib.sha256(content).hexdigest() != item.get("member_sha256")):
            raise RuntimeError(f"ARCHIVE_MEMBER_IDENTITY_MISMATCH:{item['archive_member']}")
    return path


def atomic_write(path: Path, payload: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(payload); stream.flush(); os.fsync(stream.fileno())
        os.replace(temp_name, path)
        directory_fd = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)
    except BaseException:
        try:
            os.unlink(temp_name)
        except FileNotFoundError:
            pass
        raise


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--candidate-sha256", required=True)
    parser.add_argument("--canonical-sha256", required=True)
    parser.add_argument("--root-review", action="store_true",
                        help="required only after independent review of these exact bytes")
    args = parser.parse_args()
    if not args.root_review:
        raise RuntimeError("ROOT_REVIEW_REQUIRED")
    if APPROVED.exists() or PROMOTION.exists():
        raise RuntimeError("PROMOTION_ALREADY_RECORDED_PRESERVE_AND_VERSION")
    if (args.candidate_sha256 != sha(CANDIDATE)
            or args.canonical_sha256 != EXPECTED_PRIOR_CANONICAL
            or CANONICAL.is_symlink() or sha(CANONICAL) != args.canonical_sha256):
        raise RuntimeError("CANDIDATE_OR_CANONICAL_PRECONDITION_CHANGED")
    candidate_bytes = CANDIDATE.read_bytes()
    candidate = json.loads(candidate_bytes)
    if (candidate.get("qualification_stage") != "LOCAL_PINNED_X86_READINESS"
            or candidate.get("outcome") != "PASS"
            or candidate.get("source_freeze_sha256") != EXPECTED_FREEZE
            or candidate.get("build_manifest_sha256") != EXPECTED_MANIFEST
            or candidate.get("canonical_receipt_precondition_sha256") != args.canonical_sha256
            or candidate.get("main_campaign_admitted") is not False
            or not candidate.get("evidence")):
        raise RuntimeError("CANDIDATE_SCHEMA_OR_SCOPE_INVALID")
    for row in candidate["evidence"]:
        resolve_ref(row)
    delta = candidate.get("local_readiness_source_delta", {})
    if (delta.get("root_review", {}).get("sha256") != EXPECTED_SOURCE_DELTA
            or delta.get("changed_frozen_paths") != ["python/qualification.py", "tests/test_collector_journal.py"]
            or delta.get("worker_input_changes") is not False
            or delta.get("attempt_limits_changed") is not False
            or delta.get("raw_ledger_rewritten") is not False):
        raise RuntimeError("ROOT_REVIEWED_SOURCE_DELTA_BINDING_MISSING")
    offline = candidate.get("collector_artifact_alias_reaudit", {})
    if (offline.get("audit", {}).get("sha256") != EXPECTED_OFFLINE_AUDIT
            or offline.get("action", {}).get("sha256") != EXPECTED_OFFLINE_ACTION
            or offline.get("raw_ledger_changed") is not False or offline.get("lambda_invoked") is not False
            or offline.get("records") != 16 or offline.get("put_attempts") != 16
            or offline.get("head_attempts") != 0 or offline.get("bytes") != 24540):
        raise RuntimeError("OFFLINE_ORIGINAL_OBSERVATION_REAUDIT_BINDING_MISSING")
    if sha(ROOT / "evidence/source/freeze.json") != EXPECTED_FREEZE:
        raise RuntimeError("ACTIVE_FREEZE_CHANGED")
    manifest_path = ROOT / "evidence/build/manifest.json"
    manifest = json.loads(manifest_path.read_text())
    if (sha(manifest_path) != EXPECTED_MANIFEST or manifest.get("source_freeze_sha256") != EXPECTED_FREEZE
            or manifest.get("build_mode") != "REUSED_IDENTICAL_FROZEN_WORKER_BINARIES"
            or manifest.get("package_sha256") != candidate.get("worker_package_sha256")
            or manifest.get("telemetry_layer_sha256") != candidate.get("telemetry_layer_sha256")):
        raise RuntimeError("ACTIVE_BUILD_OR_CANDIDATE_IDENTITY_MISMATCH")

    old_bytes = CANONICAL.read_bytes()
    HISTORY.mkdir(parents=True, exist_ok=True)
    historical = HISTORY / f"telemetry-allocation-x86.json.{args.canonical_sha256}.json"
    if historical.exists():
        if historical.is_symlink() or sha(historical) != args.canonical_sha256 or historical.read_bytes() != old_bytes:
            raise RuntimeError("HISTORICAL_CANONICAL_HASH_PATH_CONFLICT")
    else:
        fd = os.open(historical, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as stream:
            stream.write(old_bytes); stream.flush(); os.fsync(stream.fileno())

    atomic_write(CANONICAL, candidate_bytes)
    try:
        sys_path = str(ROOT / "python")
        import sys
        if sys_path not in sys.path:
            sys.path.insert(0, sys_path)
        from campaign import gate_is_current, require_telemetry_allocation_qualification
        if not gate_is_current(ROOT, "build"):
            raise RuntimeError("CURRENT_BUILD_GATE_NOT_CURRENT")
        allocation_path = ROOT / "config/telemetry-allocation-contract-v2.json"
        allocation = json.loads(allocation_path.read_text())
        require_telemetry_allocation_qualification(ROOT, allocation)
    except BaseException:
        atomic_write(CANONICAL, old_bytes)
        raise

    approved_payload = (json.dumps({
        "status": "LOCAL_PINNED_X86_READINESS_ACCEPTED_NOT_MAIN_ADMISSION",
        "candidate_sha256": args.candidate_sha256,
        "canonical_sha256": sha(CANONICAL),
        "historical_receipt_sha256": args.canonical_sha256,
        "main_campaign_admitted": False,
        "created_utc": datetime.now(timezone.utc).isoformat(),
    }, indent=2, sort_keys=True) + "\n").encode()
    promotion_payload = (json.dumps({
        "status": "CANONICAL_LOCAL_READINESS_REBOUND",
        "source_freeze_sha256": EXPECTED_FREEZE,
        "build_manifest_sha256": EXPECTED_MANIFEST,
        "canonical_sha256": sha(CANONICAL),
        "historical_canonical_path": str(historical.relative_to(ROOT)),
        "historical_canonical_sha256": args.canonical_sha256,
        "main_campaign_admitted": False,
        "deployment_status": "NOT_DEPLOYED",
        "created_utc": datetime.now(timezone.utc).isoformat(),
    }, indent=2, sort_keys=True) + "\n").encode()
    for path, payload in ((APPROVED, approved_payload), (PROMOTION, promotion_payload)):
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as stream:
            stream.write(payload); stream.flush(); os.fsync(stream.fileno())
    print(json.dumps({"status": "PROMOTED_LOCAL_READINESS_ONLY",
        "canonical_sha256": sha(CANONICAL), "historical_canonical_sha256": args.canonical_sha256,
        "main_campaign_admitted": False, "deployment_status": "NOT_DEPLOYED"}, indent=2))


if __name__ == "__main__":
    main()
