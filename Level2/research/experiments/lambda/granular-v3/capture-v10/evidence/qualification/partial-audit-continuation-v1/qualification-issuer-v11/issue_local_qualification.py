#!/usr/bin/env python3
"""Review-gated issuer for the local x86 telemetry qualification receipt.

Default operation is read-only inspection. --prepare-candidate writes only a
new candidate and review template in this evidence directory. --issue is a
separate, root-approved local atomic replacement; it never runs an SDK query,
build, deployment, or AWS call.
"""
from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import time
from typing import Any, Callable

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
STAGE = ROOT / "evidence/qualification/in-region-archive-auditor-v1/controller-stage"
BRIDGE_PROOF = STAGE / "root-promotion-v11/postfreeze-bridge-proof.json"
CANONICAL = ROOT / "evidence/qualification/telemetry-allocation-x86.json"
SOURCE_FREEZE = ROOT / "evidence/source/freeze.json"
BUILD_MANIFEST = ROOT / "evidence/build/manifest.json"
SIDECAR = ROOT / "python/archive_auditor_binding.json"
COMPATIBILITY = ROOT / "evidence/qualification/in-region-archive-auditor-v1/controller-stage/current-backend-binding-v1/candidate-v11/compatibility-receipt.json"
ALLOCATION_CONTRACT = ROOT / "config/telemetry-allocation-contract-v2.json"
CAMPAIGN_CONFIG = ROOT / "config/campaign.json"
HISTORY = ROOT / "evidence/qualification/history"
EXPECTED = {
    "canonical_sha256": "f17b21e7945e31ac739c7c7c1c9d59b0f1c2430baf9129bdb71c2dae5a8b1edc",
    "source_freeze_sha256": "fffbfecdecf7cef76ab61eb00a92019cb1343838e2213f17bc68831b78858dc6",
    "build_manifest_sha256": "e9cf84b736747f7dca160e3d7111cb6d449709f8b6ac645d2a74ebf824e9e089",
    "sidecar_sha256": "c9c10409fe7785b3c0fdf0fcca12ec2091065439d564330809a62e46824a31ab",
    "compatibility_sha256": "eef2a087cac68c7f39a42c78c668653655b87ada333eae6403562e40742791b8",
    "bridge_proof_sha256": "00d2ff7370e3d737b3d6d695cb58bf217e622ff862922dac6c12f9d3ff5eafe2",
    "worker_package_sha256": "8c5f42192fa57cb3315b9f027ca2a239bd6ae3eaf01c09c0f9ad3b2a2f6a20ea",
    "bootstrap_sha256": "b896ea8a8b5aa13edafb8b93de9e26ce07d8bad3373201e6ecd58b1f8fbb8159",
    "helper_extension_sha256": "197369b9434606ae21c5221d56aa7a613d9122f45bd9ef048c6773e6e2702219",
    "telemetry_layer_sha256": "613d82e995075e5712363269d3f56a577908a34fa0ee6edb7a8dbbe7faa29db7",
    "launcher_sha256": "13b78ffc7cca4c437eca8d863d86effc230761a7c8f14d1d5296ddccbb9875bb",
    "preserved_evidence_rows": 1565,
}
EXPECTED_ACCEPTED_READINESS_SEEDS = 18
EXCLUDED_PARTIAL_ATTEMPT_ID = "5d194823-9474-4143-89a7-26ce06b2f57a"
NATIVE_ARTIFACTS = {
    "worker_package_sha256": ("package_sha256", "worker.zip"),
    "bootstrap_sha256": ("bootstrap_sha256", "lambda/bootstrap/bootstrap"),
    "helper_extension_sha256": ("extension_sha256", "lambda/telemetry-extension/bootstrap"),
    "telemetry_layer_sha256": ("telemetry_layer_sha256", "telemetry-layer.zip"),
    "launcher_sha256": ("launcher_sha256", "telemetry-limit-launcher"),
}
def canonical_json(value: Any) -> bytes:
    return (json.dumps(value, sort_keys=True, indent=2, ensure_ascii=True,
                       allow_nan=False) + "\n").encode("utf-8")


def sha_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def sha_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        while block := stream.read(1024 * 1024):
            h.update(block)
    return h.hexdigest()


def read_json(path: Path) -> dict:
    if path.is_symlink() or not path.is_file():
        raise ValueError("MISSING_OR_SYMLINK_JSON:" + str(path))
    return json.loads(path.read_bytes())


def checked_path(root: Path, relative: str) -> Path:
    rel = Path(relative)
    if rel.is_absolute() or ".." in rel.parts or not rel.parts:
        raise ValueError("EVIDENCE_PATH_INVALID:" + relative)
    path = root / rel
    if path.is_symlink() or not path.resolve().is_relative_to(root.resolve()) or not path.is_file():
        raise ValueError("EVIDENCE_PATH_MISSING_OR_ESCAPES_ROOT:" + relative)
    return path


def resolve_file_inside_root(path: Path, label: str) -> Path:
    """Resolve a CLI path root-relatively and reject symlinked components."""
    requested = path if path.is_absolute() else ROOT / path
    absolute = Path(os.path.abspath(requested))
    try:
        relative = absolute.relative_to(ROOT)
    except ValueError as error:
        raise ValueError(label + "_OUTSIDE_PROJECT_ROOT") from error
    cursor = ROOT
    for component in relative.parts:
        cursor = cursor / component
        if cursor.is_symlink():
            raise ValueError(label + "_PATH_CONTAINS_SYMLINK")
    if not absolute.is_file():
        raise ValueError(label + "_FILE_MISSING")
    return absolute


def resolve_fresh_directory_inside_root(path: Path) -> Path:
    requested = path if path.is_absolute() else ROOT / path
    absolute = Path(os.path.abspath(requested))
    try:
        relative = absolute.relative_to(ROOT)
    except ValueError as error:
        raise ValueError("ISSUER_ACTION_DIRECTORY_OUTSIDE_PROJECT_ROOT") from error
    cursor = ROOT
    for component in relative.parts:
        cursor = cursor / component
        if cursor.is_symlink():
            raise ValueError("ISSUER_ACTION_DIRECTORY_PATH_CONTAINS_SYMLINK")
    if absolute.exists():
        raise ValueError("ISSUER_ACTION_DIRECTORY_MUST_BE_FRESH")
    return absolute


def require_final_v11_pins() -> None:
    if BRIDGE_PROOF.is_symlink() or not BRIDGE_PROOF.is_file():
        raise ValueError("V11_FINAL_POSTFREEZE_PROOF_MISSING")
    if any(str(value).startswith("AWAITING_FINAL_V11_") for value in EXPECTED.values()):
        raise ValueError("V11_FINAL_FREEZE_BUILD_SIDECAR_COMPATIBILITY_AND_PROOF_PINS_NOT_INSTALLED")


def verify_ref(root: Path, ref: dict) -> None:
    if not isinstance(ref, dict) or not isinstance(ref.get("path"), str):
        raise ValueError("EVIDENCE_REFERENCE_SHAPE_INVALID")
    path = checked_path(root, ref["path"])
    if type(ref.get("bytes")) is not int or path.stat().st_size != ref["bytes"]:
        raise ValueError("EVIDENCE_REFERENCE_BYTE_LENGTH_MISMATCH:" + ref["path"])
    if sha_file(path) != ref.get("sha256"):
        raise ValueError("EVIDENCE_REFERENCE_SHA256_MISMATCH:" + ref["path"])


def make_prior_canonical_context(source: dict, history: Path) -> dict:
    """Capture the immediate receipt plus its complete prior context chain."""
    return {
        "schema_version": 1,
        "canonical_sha256": EXPECTED["canonical_sha256"],
        "history_path": str(history.relative_to(ROOT)),
        "history_sha256": EXPECTED["canonical_sha256"],
        "canonical_issuance": dict(source["canonical_issuance"]),
        "root_review": dict(source["root_review"]),
        "controller_context_rebind": dict(source["controller_context_rebind"]),
        "source_freeze_sha256": source.get("source_freeze_sha256"),
        "build_manifest_sha256": source.get("build_manifest_sha256"),
        "evidence_row_count": len(source.get("evidence", [])),
        "previous_prior_canonical_context": source.get("prior_canonical_context"),
    }


def verify_prior_history_chain(root: Path, context: dict) -> None:
    """Re-hash every content-addressed canonical in the inherited chain."""
    seen: set[str] = set()
    current = context
    depth = 0
    while isinstance(current, dict):
        depth += 1
        if depth > 16:
            raise ValueError("PRIOR_CANONICAL_CHAIN_TOO_DEEP")
        digest = current.get("canonical_sha256")
        relative = current.get("history_path")
        if not isinstance(digest, str) or digest in seen or not isinstance(relative, str):
            raise ValueError("PRIOR_CANONICAL_CHAIN_INVALID")
        seen.add(digest)
        history = checked_path(root, relative)
        if sha_file(history) != digest or current.get("history_sha256") != digest:
            raise ValueError("PRIOR_CANONICAL_HISTORY_HASH_MISMATCH")
        current = current.get("previous_prior_canonical_context")


def verify_evidence_rows(root: Path, candidate: dict, original: dict,
                         expected_additions: set[str]) -> dict:
    rows = candidate.get("evidence")
    old_rows = original.get("evidence")
    if not isinstance(rows, list) or len(rows) != EXPECTED["preserved_evidence_rows"] + len(expected_additions):
        raise ValueError("CANDIDATE_EVIDENCE_ROW_COUNT_MISMATCH")
    if not isinstance(old_rows, list) or len(old_rows) != EXPECTED["preserved_evidence_rows"]:
        raise ValueError("ORIGINAL_EVIDENCE_ROW_COUNT_MISMATCH")
    by_path: dict[str, dict] = {}
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("path"), str):
            raise ValueError("CANDIDATE_EVIDENCE_ROW_SHAPE_INVALID")
        if row["path"] in by_path:
            raise ValueError("DUPLICATE_CANDIDATE_EVIDENCE_PATH:" + row["path"])
        by_path[row["path"]] = row
        verify_ref(root, row)
    old_by_path = {row["path"]: row for row in old_rows}
    if len(old_by_path) != len(old_rows):
        raise ValueError("DUPLICATE_ORIGINAL_EVIDENCE_PATH")
    for path, row in old_by_path.items():
        if by_path.get(path) != row:
            raise ValueError("ORIGINAL_EVIDENCE_ROW_CHANGED:" + path)
    additions = set(by_path) - set(old_by_path)
    if additions != expected_additions:
        raise ValueError("CANDIDATE_ADDITION_SET_MISMATCH")
    return {"row_count": len(rows), "preserved_rows": len(old_rows),
            "added_rows": len(additions),
            "total_referenced_bytes": sum(row["bytes"] for row in rows)}


def verify_bridge_inputs(root: Path, candidate: dict) -> dict:
    proof_raw = BRIDGE_PROOF.read_bytes()
    if sha_bytes(proof_raw) != EXPECTED["bridge_proof_sha256"]:
        raise ValueError("POSTFREEZE_BRIDGE_PROOF_HASH_MISMATCH")
    proof = json.loads(proof_raw)
    if (proof.get("status") != "LOCAL_IDENTICAL_RUNTIME_CONTROLLER_CONTEXT_REBIND_PROOF"
            or proof.get("fresh_runtime_qualification_claimed") is not False
            or proof.get("deployment_changed") is not False or proof.get("aws_calls") != 0
            or proof.get("worker_runtime_reused") is not True):
        raise ValueError("POSTFREEZE_BRIDGE_SCOPE_INVALID")
    current_refs = {
        "original_qualification": proof.get("original_qualification"),
        "current_source_freeze": proof.get("current_source_freeze"),
        "current_build_manifest": proof.get("current_build_manifest"),
        "sidecar": proof.get("sidecar"),
        "compatibility_receipt": proof.get("compatibility_receipt"),
        "prior_generation_index": proof.get("prior_generation_index"),
    }
    for ref in current_refs.values():
        verify_ref(root, ref)
    if (current_refs["original_qualification"]["path"] != str(CANONICAL.relative_to(root))
            or current_refs["original_qualification"]["sha256"] != EXPECTED["canonical_sha256"]
            or current_refs["current_source_freeze"]["sha256"] != EXPECTED["source_freeze_sha256"]
            or current_refs["current_build_manifest"]["sha256"] != EXPECTED["build_manifest_sha256"]
            or current_refs["sidecar"]["sha256"] != EXPECTED["sidecar_sha256"]):
        raise ValueError("POSTFREEZE_BRIDGE_LIVE_INPUT_BINDING_MISMATCH")
    if sha_file(CANONICAL) != EXPECTED["canonical_sha256"]:
        raise ValueError("CURRENT_CANONICAL_PRECONDITION_CHANGED")
    if sha_file(SOURCE_FREEZE) != EXPECTED["source_freeze_sha256"]:
        raise ValueError("CURRENT_SOURCE_FREEZE_CHANGED")
    if sha_file(BUILD_MANIFEST) != EXPECTED["build_manifest_sha256"]:
        raise ValueError("CURRENT_BUILD_MANIFEST_CHANGED")
    if sha_file(SIDECAR) != EXPECTED["sidecar_sha256"]:
        raise ValueError("ACTIVE_SIDECAR_CHANGED")

    build = read_json(BUILD_MANIFEST)
    freeze = read_json(SOURCE_FREEZE)
    sidecar = read_json(SIDECAR)
    compatibility = read_json(COMPATIBILITY)
    if sha_file(COMPATIBILITY) != EXPECTED["compatibility_sha256"]:
        raise ValueError("CURRENT_COMPATIBILITY_RECEIPT_CHANGED")
    accepted_ids = compatibility.get("accepted_readiness_attempt_ids")
    proof_ids = proof.get("readiness_ledger", {}).get("accepted_attempt_ids")
    bridge_ids = proof.get("generation_bridge", {}).get("compatibility_validation", {}).get(
        "accepted_readiness_attempt_ids")
    if (not isinstance(accepted_ids, list)
            or len(accepted_ids) != EXPECTED_ACCEPTED_READINESS_SEEDS
            or any(not isinstance(item, str) or not item for item in accepted_ids)
            or len(set(accepted_ids)) != EXPECTED_ACCEPTED_READINESS_SEEDS
            or accepted_ids != proof_ids or accepted_ids != bridge_ids
            or EXCLUDED_PARTIAL_ATTEMPT_ID in accepted_ids
            or compatibility.get("readiness_attempts_rerun") is not False):
        raise ValueError("V11_ACCEPTED_READINESS_SEED_SET_CHANGED_OR_EXCLUDES_Q3_INVALIDLY")
    readiness_ledger = proof.get("readiness_ledger") or {}
    if (readiness_ledger.get("path") != "evidence/raw/readiness.jsonl"
            or sha_file(checked_path(root, readiness_ledger["path"])) != readiness_ledger.get("sha256")):
        raise ValueError("V11_READINESS_LEDGER_PROOF_CHANGED")
    ledger_rows = [json.loads(line) for line in
                   checked_path(root, readiness_ledger["path"]).read_text().splitlines() if line.strip()]
    dispatch_ids = [row.get("attempt_id") for row in ledger_rows if row.get("record_type") == "DISPATCH"]
    outcome_by_id: dict[str, list[dict]] = {}
    for row in ledger_rows:
        if row.get("record_type") == "OUTCOME":
            outcome_by_id.setdefault(row.get("attempt_id"), []).append(row)
    if any(dispatch_ids.count(attempt_id) != 1 or len(outcome_by_id.get(attempt_id, [])) != 1
           for attempt_id in accepted_ids):
        raise ValueError("V11_ACCEPTED_READINESS_LEDGER_ATTEMPT_CARDINALITY_INVALID")
    if any((outcome_by_id[attempt_id][0].get("block") != "readiness"
            or outcome_by_id[attempt_id][0].get("qualification", {}).get("query_correct") is not True
            or outcome_by_id[attempt_id][0].get("qualification", {}).get("benchmark_eligible") is not True)
           for attempt_id in accepted_ids):
        raise ValueError("V11_ACCEPTED_READINESS_LEDGER_OUTCOME_INVALID")
    excluded_rows = outcome_by_id.get(EXCLUDED_PARTIAL_ATTEMPT_ID, [])
    if (len(excluded_rows) != 1
            or excluded_rows[0].get("qualification", {}).get("benchmark_eligible") is not False):
        raise ValueError("V11_EXCLUDED_PARTIAL_ATTEMPT_ELIGIBILITY_CHANGED")
    if (build.get("source_freeze_sha256") != EXPECTED["source_freeze_sha256"]
            or candidate.get("source_freeze_sha256") != EXPECTED["source_freeze_sha256"]
            or candidate.get("build_manifest_sha256") != EXPECTED["build_manifest_sha256"]
            or candidate.get("telemetry_layer_sha256") != EXPECTED["telemetry_layer_sha256"]
            or candidate.get("worker_package_sha256") != EXPECTED["worker_package_sha256"]
            or sidecar.get("status") != "REVIEWED_ENABLED"
            or sidecar.get("reserve_integrity_only_enabled") is not True
            or sidecar.get("compatibility", {}).get("receipt_path") != str(COMPATIBILITY.relative_to(root))
            or sidecar.get("compatibility", {}).get("receipt_sha256") != sha_file(COMPATIBILITY)
            or compatibility.get("kind") != "ARCHIVE_AUDITOR_CONTROLLER_ONLY_COMPATIBILITY"):
        raise ValueError("CURRENT_FREEZE_BUILD_SIDECAR_ACTUAL_BINDING_MISMATCH")
    if (candidate.get("controller_context_rebind", {}).get("proof_sha256") != EXPECTED["bridge_proof_sha256"]
            or candidate.get("controller_context_rebind", {}).get("original_qualification_sha256") != EXPECTED["canonical_sha256"]
            or candidate.get("controller_context_rebind", {}).get("current_controller_source_freeze_sha256") != EXPECTED["source_freeze_sha256"]
            or candidate.get("controller_context_rebind", {}).get("current_controller_build_manifest_sha256") != EXPECTED["build_manifest_sha256"]
            or candidate.get("controller_context_rebind", {}).get("accepted_readiness_attempt_ids") != accepted_ids
            or candidate.get("controller_context_rebind", {}).get("fresh_runtime_qualification_claimed") is not False
            or candidate.get("controller_context_rebind", {}).get("main_campaign_admitted") is not False
            or candidate.get("main_campaign_admitted") is not False
            or candidate.get("local_only") is not True):
        raise ValueError("CANDIDATE_PROVENANCE_OR_ADMISSION_SCOPE_INVALID")
    if (proof.get("generation_bridge", {}).get("controller_source_freeze_sha256") != EXPECTED["source_freeze_sha256"]
            or proof.get("generation_bridge", {}).get("controller_build_manifest_sha256") != EXPECTED["build_manifest_sha256"]
            or proof.get("generation_bridge", {}).get("deployed_worker_package_sha256") != EXPECTED["worker_package_sha256"]
            or proof.get("generation_bridge", {}).get("deployed_telemetry_layer_sha256") != EXPECTED["telemetry_layer_sha256"]
            or proof.get("generation_bridge", {}).get("status") != "IDENTICAL_NATIVE_RUNTIME_CONTROLLER_ONLY_BRIDGE"):
        raise ValueError("CURRENT_CONTROLLER_BRIDGE_IDENTITY_MISMATCH")

    binary_refs = {}
    candidate_rows = {row["path"]: row for row in candidate["evidence"]}
    deployed_artifact_prefix = (
        "evidence/build/artifacts/"
        + proof["generation_bridge"]["deployed_source_freeze_sha256"]
        + "/"
    )
    for candidate_sha_key, (manifest_sha_key, suffix) in NATIVE_ARTIFACTS.items():
        matches = [relative for relative in candidate_rows
                   if relative.startswith(deployed_artifact_prefix)
                   and relative.endswith("/" + suffix)]
        if len(matches) != 1:
            raise ValueError("CANDIDATE_NATIVE_ARTIFACT_PATH_AMBIGUOUS:" + suffix)
        relative = matches[0]
        path = checked_path(root, relative)
        actual_sha = sha_file(path)
        if (actual_sha != build.get(manifest_sha_key)
                or actual_sha != EXPECTED[candidate_sha_key]
                or candidate_rows[relative].get("sha256") != actual_sha):
            raise ValueError("BUILD_NATIVE_ARTIFACT_HASH_MISMATCH:" + suffix)
        binary_refs[candidate_sha_key] = {"path": relative, "bytes": path.stat().st_size,
                                          "sha256": actual_sha,
                                          "build_manifest_key": manifest_sha_key}
    evidence_ref_keys = ("compatibility_receipt", "sidecar", "current_source_freeze",
                         "current_build_manifest", "prior_generation_index")
    evidence_additions = {current_refs[key]["path"] for key in evidence_ref_keys}
    evidence_additions.add(str(BRIDGE_PROOF.relative_to(root)))
    if len(evidence_additions) != len(evidence_ref_keys) + 1:
        raise ValueError("V11_POSTFREEZE_EVIDENCE_PATHS_NOT_UNIQUE")
    return {"proof_sha256": sha_bytes(proof_raw), "freeze_sha256": sha_file(SOURCE_FREEZE),
            "build_sha256": sha_file(BUILD_MANIFEST), "sidecar_sha256": sha_file(SIDECAR),
            "compatibility_sha256": sha_file(COMPATIBILITY), "native_artifacts": binary_refs,
            "proof": proof, "evidence_additions": evidence_additions}


def validate_candidate(root: Path, candidate_path: Path) -> dict:
    require_final_v11_pins()
    candidate_raw = candidate_path.read_bytes()
    candidate = json.loads(candidate_raw)
    issuer_sha = sha_file(HERE / "issue_local_qualification.py")
    if (candidate.get("review_script_sha256") != issuer_sha
            or candidate.get("preparation", {}).get("issuer_sha256") != issuer_sha):
        raise ValueError("CANDIDATE_ISSUER_SOURCE_HASH_MISMATCH")
    original = read_json(CANONICAL)
    if (sha_file(CANONICAL) != EXPECTED["canonical_sha256"]
            or candidate.get("canonical_receipt_precondition_sha256") != EXPECTED["canonical_sha256"]
            or candidate.get("candidate_only") is not True
            or candidate.get("outcome") != "PASS"
            or candidate.get("qualification_stage") != "LOCAL_PINNED_X86_READINESS"):
        raise ValueError("ISSUER_CANDIDATE_OR_CANONICAL_PRECONDITION_INVALID")
    prior = candidate.get("prior_canonical_context", {})
    history_path = checked_path(root, prior.get("history_path", ""))
    if (prior.get("canonical_sha256") != EXPECTED["canonical_sha256"]
            or prior.get("history_sha256") != EXPECTED["canonical_sha256"]
            or sha_file(history_path) != EXPECTED["canonical_sha256"]
            or history_path.read_bytes() != CANONICAL.read_bytes()
            or prior.get("canonical_issuance") != original.get("canonical_issuance")
            or prior.get("root_review") != original.get("root_review")
            or prior.get("controller_context_rebind") != original.get("controller_context_rebind")
            or prior.get("previous_prior_canonical_context") != original.get("prior_canonical_context")):
        raise ValueError("PRIOR_CANONICAL_ISSUANCE_CHAIN_NOT_PRESERVED")
    verify_prior_history_chain(root, prior)
    current = verify_bridge_inputs(root, candidate)
    evidence = verify_evidence_rows(root, candidate, original, current["evidence_additions"])
    return {"candidate": candidate, "candidate_path": str(candidate_path.resolve().relative_to(root)),
            "candidate_sha256": sha_bytes(candidate_raw),
            "candidate_bytes": len(candidate_raw), "evidence": evidence, "current": current}


def required_review_fields(verified: dict) -> dict:
    candidate = verified["candidate"]
    return {
        "status": "APPROVED", "action": "ISSUE_CANONICAL_LOCAL_QUALIFICATION",
        "candidate_sha256": verified["candidate_sha256"],
        "candidate_path": verified["candidate_path"],
        "canonical_path": str(CANONICAL.relative_to(ROOT)),
        "canonical_precondition_sha256": EXPECTED["canonical_sha256"],
        "current_source_freeze_sha256": EXPECTED["source_freeze_sha256"],
        "current_build_manifest_sha256": EXPECTED["build_manifest_sha256"],
        "sidecar_sha256": EXPECTED["sidecar_sha256"],
        "compatibility_sha256": verified["current"]["compatibility_sha256"],
        "bridge_proof_sha256": EXPECTED["bridge_proof_sha256"],
        "issuer_source_sha256": sha_file(HERE / "issue_local_qualification.py"),
        "preserved_evidence_rows": EXPECTED["preserved_evidence_rows"],
        "added_evidence_rows": len(verified["current"]["evidence_additions"]),
        "evidence_rows_total": verified["evidence"]["row_count"],
        "fresh_runtime_qualification_claimed": False,
        "main_campaign_admitted": False,
        "allow_atomic_canonical_write": True,
        "allow_rollback_on_validator_rejection": True,
    }


def verify_approval(path: Path, expected_sha: str, verified: dict) -> dict:
    if path.is_symlink() or not path.is_file():
        raise ValueError("ROOT_REVIEW_RECEIPT_MISSING_OR_SYMLINK")
    raw = path.read_bytes()
    if sha_bytes(raw) != expected_sha:
        raise ValueError("ROOT_REVIEW_RECEIPT_SHA_MISMATCH")
    review = json.loads(raw)
    expected = required_review_fields(verified)
    if any(review.get(key) != value for key, value in expected.items()):
        raise ValueError("ROOT_REVIEW_RECEIPT_SCOPE_MISMATCH")
    if not isinstance(review.get("reviewer"), str) or not review["reviewer"].strip():
        raise ValueError("ROOT_REVIEWER_IDENTITY_MISSING")
    if review.get("normal_campaign_qualification_guard") != "PASSED_IN_DISPOSABLE_VIEW":
        raise ValueError("NORMAL_CAMPAIGN_GUARD_NOT_ROOT_CONFIRMED")
    return review


def write_new(path: Path, raw: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "wb", closefd=False) as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
    finally:
        os.close(fd)
    fsync_dir(path.parent)


def fsync_dir(path: Path) -> None:
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def atomic_replace(path: Path, raw: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_symlink():
        raise ValueError("CANONICAL_TARGET_SYMLINK")
    temporary = path.parent / ("." + path.name + ".issuer-" + str(os.getpid()) + ".tmp")
    if temporary.exists() or temporary.is_symlink():
        raise ValueError("ATOMIC_REPLACE_TEMP_PATH_EXISTS")
    mode = path.stat().st_mode & 0o777 if path.exists() else 0o644
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode)
    try:
        with os.fdopen(fd, "wb", closefd=False) as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(temporary, mode)
        os.replace(temporary, path)
        fsync_dir(path.parent)
    finally:
        if temporary.exists():
            temporary.unlink()


def preserve_canonical_history(old_bytes: bytes) -> Path:
    digest = sha_bytes(old_bytes)
    history = HISTORY / f"telemetry-allocation-x86.json.{digest}.json"
    if history.exists():
        if history.is_symlink() or history.read_bytes() != old_bytes:
            raise ValueError("CANONICAL_HISTORY_CONTENT_ADDRESS_CONFLICT")
    else:
        write_new(history, old_bytes)
        os.chmod(history, 0o444)
    return history


def build_canonical_payload(candidate: dict, review: dict, review_path: Path,
                            review_sha: str, history: Path) -> bytes:
    payload = dict(candidate)
    payload["candidate_only"] = False
    payload["root_review"] = {
        "candidate_receipt_reviewed": True,
        "normal_campaign_qualification_guard": "PASSED_IN_DISPOSABLE_VIEW",
        "promotion_authorized": True,
        "status": "CANONICAL_ISSUANCE_APPROVED",
        "reviewer": review["reviewer"],
        "review_receipt_path": str(review_path.relative_to(ROOT)),
        "review_receipt_sha256": review_sha,
    }
    payload["canonical_issuance"] = {
        "status": "ISSUED_AFTER_ROOT_REVIEW",
        "canonical_precondition_sha256": EXPECTED["canonical_sha256"],
        "history_path": str(history.relative_to(ROOT)),
        "history_sha256": EXPECTED["canonical_sha256"],
        "candidate_sha256": sha_bytes(canonical_json(candidate)),
        "review_receipt_path": str(review_path.relative_to(ROOT)),
        "review_receipt_sha256": review_sha,
        "issuer_source_sha256": sha_file(HERE / "issue_local_qualification.py"),
        "fresh_runtime_qualification_claimed": False,
        "main_campaign_admitted": False,
        "issued_utc_ns": time.time_ns(),
    }
    payload["main_campaign_admitted"] = False
    payload["controller_context_rebind"] = dict(payload["controller_context_rebind"])
    payload["controller_context_rebind"].update({
        "status": "CANONICAL_LOCAL_QUALIFICATION_REBOUND",
        "fresh_runtime_qualification_claimed": False,
        "main_campaign_admitted": False,
    })
    return canonical_json(payload)


def actual_campaign_validation(root: Path) -> dict:
    sys.path.insert(0, str(root / "python"))
    import campaign
    config = campaign.configuration(root)
    allocation = read_json(root / "config/telemetry-allocation-contract-v2.json")
    campaign.telemetry_resource_contract(config, root)
    campaign.require_telemetry_allocation_qualification(root, allocation)
    return {"status": "PASS", "validator": "campaign.require_telemetry_allocation_qualification",
            "contract_validator": "campaign.telemetry_resource_contract"}


def lock_campaign(root: Path):
    path = root / "evidence/locks/campaign.lock"
    path.parent.mkdir(parents=True, exist_ok=True)
    handle = path.open("a+")
    try:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError as error:
        handle.close()
        raise RuntimeError("ANOTHER_CAMPAIGN_OPERATION_IS_ACTIVE") from error
    return handle


def issue(candidate_path: Path, review_path: Path, review_sha: str, action_dir: Path) -> dict:
    lock = lock_campaign(ROOT)
    try:
        require_final_v11_pins()
        candidate_path = candidate_path.resolve()
        verified = validate_candidate(ROOT, candidate_path)
        review_path = resolve_file_inside_root(review_path, "ROOT_REVIEW_RECEIPT")
        review = verify_approval(review_path, review_sha, verified)
        action_dir = resolve_fresh_directory_inside_root(action_dir)
        action_dir.mkdir(parents=True, exist_ok=False)
        if sha_file(CANONICAL) != EXPECTED["canonical_sha256"]:
            raise ValueError("CANONICAL_PRECONDITION_CHANGED_BEFORE_WRITE")
        candidate_bytes = candidate_path.read_bytes()
        history = preserve_canonical_history(CANONICAL.read_bytes())
        approval_sha = sha_file(review_path)
        payload = build_canonical_payload(verified["candidate"], review, review_path,
                                          approval_sha, history)
        write_new(action_dir / "issuance-started.json", canonical_json({
            "status": "READY_TO_REPLACE_AFTER_REVIEW", "candidate_sha256": verified["candidate_sha256"],
            "canonical_precondition_sha256": EXPECTED["canonical_sha256"],
            "review_sha256": approval_sha, "history_path": str(history.relative_to(ROOT)),
            "history_sha256": sha_file(history), "proposed_canonical_sha256": sha_bytes(payload)}))
        atomic_replace(CANONICAL, payload)
        try:
            validation = actual_campaign_validation(ROOT)
        except BaseException as error:
            atomic_replace(CANONICAL, history.read_bytes())
            if sha_file(CANONICAL) != EXPECTED["canonical_sha256"]:
                raise RuntimeError("ROLLBACK_FAILED_CANONICAL_HASH_MISMATCH") from error
            write_new(action_dir / "rollback-receipt.json", canonical_json({
                "status": "ROLLED_BACK_AFTER_CAMPAIGN_VALIDATOR_REJECTION",
                "canonical_sha256_restored": EXPECTED["canonical_sha256"],
                "history_path": str(history.relative_to(ROOT)),
                "history_sha256": sha_file(history),
                "error_type": type(error).__name__, "error": str(error)[:2048],
                "candidate_sha256": verified["candidate_sha256"], "review_sha256": approval_sha}))
            return {"status": "ROLLED_BACK_AFTER_VALIDATOR_REJECTION",
                    "canonical_sha256": EXPECTED["canonical_sha256"],
                    "action_dir": str(action_dir.relative_to(ROOT)), "aws_calls": 0}
        issued_sha = sha_file(CANONICAL)
        record = {"status": "CANONICAL_LOCAL_QUALIFICATION_ISSUED",
                  "canonical_path": str(CANONICAL.relative_to(ROOT)),
                  "canonical_sha256": issued_sha, "canonical_bytes": CANONICAL.stat().st_size,
                  "history_path": str(history.relative_to(ROOT)), "history_sha256": sha_file(history),
                  "precondition_sha256": EXPECTED["canonical_sha256"],
                  "candidate_sha256": verified["candidate_sha256"], "review_sha256": approval_sha,
                  "validation": validation, "fresh_runtime_qualification_claimed": False,
                  "main_campaign_admitted": False, "aws_calls": 0}
        write_new(action_dir / "issuance-complete.json", canonical_json(record))
        return record
    finally:
        fcntl.flock(lock.fileno(), fcntl.LOCK_UN)
        lock.close()


def prepare_candidate_files() -> dict:
    """Prepare a successive rebind while preserving the prior issuance chain."""
    require_final_v11_pins()
    original = read_json(CANONICAL)
    source = original
    if sha_file(CANONICAL) != EXPECTED["canonical_sha256"]:
        raise ValueError("CANONICAL_PRECONDITION_CHANGED")
    if (source.get("candidate_only") is not False
            or source.get("canonical_issuance", {}).get("status") != "ISSUED_AFTER_ROOT_REVIEW"
            or source.get("controller_context_rebind", {}).get("status") != "CANONICAL_LOCAL_QUALIFICATION_REBOUND"):
        raise ValueError("CURRENT_CANONICAL_IS_NOT_A_REVIEWED_PRIOR_REBIND")
    proof = read_json(BRIDGE_PROOF)
    if sha_file(BRIDGE_PROOF) != EXPECTED["bridge_proof_sha256"]:
        raise ValueError("V11_POSTFREEZE_PROOF_CHANGED")
    proof_refs = [proof.get(key) for key in (
        "compatibility_receipt", "sidecar", "current_source_freeze",
        "current_build_manifest", "prior_generation_index")]
    for ref in proof_refs:
        verify_ref(ROOT, ref)

    candidate = dict(source)
    candidate["canonical_receipt_precondition_sha256"] = EXPECTED["canonical_sha256"]
    prior_rebind = dict(source["controller_context_rebind"])
    prior_issuance = dict(source["canonical_issuance"])
    prior_root_review = dict(source["root_review"])
    history = preserve_canonical_history(CANONICAL.read_bytes())
    candidate["prior_canonical_context"] = make_prior_canonical_context(source, history)
    candidate["evidence"] = list(source["evidence"])
    candidate["evidence"].extend(
        {key: ref[key] for key in ("path", "bytes", "sha256")} for ref in proof_refs)
    candidate["evidence"].append({
        "path": str(BRIDGE_PROOF.relative_to(ROOT)),
        "bytes": BRIDGE_PROOF.stat().st_size,
        "sha256": sha_file(BRIDGE_PROOF),
    })
    candidate["source_freeze_sha256"] = EXPECTED["source_freeze_sha256"]
    candidate["build_manifest_sha256"] = EXPECTED["build_manifest_sha256"]
    candidate["candidate_only"] = True
    candidate["main_campaign_admitted"] = False
    candidate["root_review"] = {
        "candidate_receipt_reviewed": False,
        "status": "PENDING_ROOT_REVIEW",
        "fresh_runtime_qualification_claimed": False,
        "main_campaign_admitted": False,
    }
    candidate["controller_context_rebind"] = {
        "status": "PREPARED_CANONICAL_LOCAL_QUALIFICATION_REBIND",
        "proof_path": str(BRIDGE_PROOF.relative_to(ROOT)),
        "proof_sha256": EXPECTED["bridge_proof_sha256"],
        "original_qualification_path": str(CANONICAL.relative_to(ROOT)),
        "original_qualification_sha256": EXPECTED["canonical_sha256"],
        "current_controller_source_freeze_sha256": EXPECTED["source_freeze_sha256"],
        "current_controller_build_manifest_sha256": EXPECTED["build_manifest_sha256"],
        "previous_runtime_generation": prior_rebind.get("previous_runtime_generation"),
        "prior_rebind_sha256": sha_bytes(canonical_json(prior_rebind)),
        "prior_canonical_issuance_sha256": sha_bytes(canonical_json(prior_issuance)),
        "accepted_readiness_attempt_ids": proof["generation_bridge"]["compatibility_validation"]["accepted_readiness_attempt_ids"],
        "deployment_changed": False,
        "binary_bytes_identical": True,
        "runtime_evidence_unchanged": True,
        "fresh_runtime_qualification_claimed": False,
        "main_campaign_admitted": False,
        "prior_canonical_context_preserved": True,
    }
    candidate["preparation"] = dict(candidate["preparation"])
    candidate["preparation"].update({
        "decision_scope": "successive local pinned x86 readiness canonical issuance; inherited runtime evidence remains under original runtime generation; no fresh runtime qualification or main-campaign admission",
        "issuer": str((HERE / "issue_local_qualification.py").relative_to(ROOT)),
        "issuer_sha256": sha_file(HERE / "issue_local_qualification.py"),
        "input_candidate_path": str(CANONICAL.relative_to(ROOT)),
        "input_candidate_sha256": EXPECTED["canonical_sha256"],
        "canonical_precondition_sha256": EXPECTED["canonical_sha256"],
        "prior_canonical_issuance_sha256": sha_bytes(canonical_json(prior_issuance)),
        "prior_controller_context_rebind_sha256": sha_bytes(canonical_json(prior_rebind)),
        "prior_context_chain_preserved": source.get("prior_canonical_context") is not None,
        "recorded_command_required": True,
    })
    candidate["review_script_sha256"] = sha_file(HERE / "issue_local_qualification.py")
    candidate["issuer_proposal"] = {
        "status": "PENDING_ROOT_REVIEW", "canonical_path": str(CANONICAL.relative_to(ROOT)),
        "canonical_precondition_sha256": EXPECTED["canonical_sha256"],
        "current_source_freeze_sha256": EXPECTED["source_freeze_sha256"],
        "current_build_manifest_sha256": EXPECTED["build_manifest_sha256"],
        "sidecar_sha256": EXPECTED["sidecar_sha256"],
        "bridge_proof_path": str(BRIDGE_PROOF.relative_to(ROOT)),
        "bridge_proof_sha256": EXPECTED["bridge_proof_sha256"],
        "evidence_rows_preserved": EXPECTED["preserved_evidence_rows"],
        "evidence_rows_added": len(proof_refs) + 1,
        "evidence_row_count": EXPECTED["preserved_evidence_rows"] + len(proof_refs) + 1,
        "fresh_runtime_qualification_claimed": False,
        "main_campaign_admitted": False,
    }
    out = HERE / "canonical-qualification-candidate-v3.json"
    review_path = HERE / "root-review-template-v4.json"
    if out.exists() or review_path.exists() or out.is_symlink() or review_path.is_symlink():
        raise ValueError("ISSUER_CANDIDATE_OUTPUT_EXISTS")
    candidate_raw = canonical_json(candidate)
    write_new(out, candidate_raw)
    facts = {
        "schema_version": 1, "status": "PENDING_ROOT_REVIEW",
        "action": "ISSUE_CANONICAL_LOCAL_QUALIFICATION",
        "candidate_path": str(out.relative_to(ROOT)), "candidate_sha256": sha_bytes(candidate_raw),
        "canonical_path": str(CANONICAL.relative_to(ROOT)),
        "canonical_precondition_sha256": EXPECTED["canonical_sha256"],
        "source_freeze_sha256": EXPECTED["source_freeze_sha256"],
        "build_manifest_sha256": EXPECTED["build_manifest_sha256"],
        "sidecar_sha256": EXPECTED["sidecar_sha256"],
        "bridge_proof_sha256": EXPECTED["bridge_proof_sha256"],
        "issuer_source_sha256": sha_file(HERE / "issue_local_qualification.py"),
        "evidence_rows_preserved": EXPECTED["preserved_evidence_rows"],
        "evidence_rows_added": len(proof_refs) + 1,
        "evidence_row_count": EXPECTED["preserved_evidence_rows"] + len(proof_refs) + 1,
        "normal_campaign_qualification_guard": "PENDING_ROOT_CONFIRMATION_IN_DISPOSABLE_VIEW",
        "fresh_runtime_qualification_claimed": False,
        "main_campaign_admitted": False,
        "allow_atomic_canonical_write": False,
        "allow_rollback_on_validator_rejection": False,
        "scope": "One local x86 qualification receipt update with inherited runtime evidence; preserve exact prior canonical in content-addressed history; validate with campaign telemetry allocation validator and roll back if rejected.",
    }
    review_raw = canonical_json(facts)
    write_new(review_path, review_raw)
    return {"status": "PENDING_ROOT_REVIEW", "candidate_path": str(out.relative_to(ROOT)),
            "candidate_sha256": sha_bytes(candidate_raw),
            "review_template_path": str(review_path.relative_to(ROOT)),
            "review_template_sha256": sha_bytes(review_raw),
            "canonical_changed": False, "aws_calls": 0}


def main() -> int:
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--prepare-candidate", action="store_true",
                      help="create a corrected noncanonical candidate and root-review template")
    mode.add_argument("--inspect", action="store_true",
                      help="verify candidate evidence and current bridge pins without writes")
    mode.add_argument("--issue", action="store_true",
                      help="root-approved atomic canonical replace with postwrite validator and rollback")
    parser.add_argument("--candidate", type=Path, default=HERE / "canonical-qualification-candidate-v3.json")
    parser.add_argument("--review-receipt", type=Path)
    parser.add_argument("--review-sha256")
    parser.add_argument("--action-dir", type=Path, default=HERE / "issue-action-v1")
    args = parser.parse_args()
    if args.prepare_candidate:
        require_final_v11_pins()
        result = prepare_candidate_files()
    elif args.issue:
        if not args.review_receipt or not args.review_sha256:
            parser.error("--issue requires a root-approved review receipt and exact SHA-256")
        result = issue(args.candidate, args.review_receipt, args.review_sha256, args.action_dir)
    else:
        require_final_v11_pins()
        verified = validate_candidate(ROOT, args.candidate.resolve())
        current = {key: value for key, value in verified["current"].items() if key != "proof"}
        if isinstance(current.get("evidence_additions"), set):
            current["evidence_additions"] = sorted(current["evidence_additions"])
        result = {"status": "CANDIDATE_AND_CURRENT_IDENTITIES_VERIFIED_READ_ONLY",
                  "candidate_path": verified["candidate_path"],
                  "candidate_sha256": verified["candidate_sha256"],
                  "candidate_bytes": verified["candidate_bytes"],
                  "evidence": verified["evidence"], "current": current,
                  "canonical_changed": False, "aws_calls": 0}
    print(json.dumps(result, sort_keys=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
