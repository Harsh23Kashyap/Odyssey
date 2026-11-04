#!/usr/bin/env python3
"""Prepare or issue the local x86 telemetry qualification receipt.

The only write path to the canonical receipt is --issue, which requires a
hash-bound independent approval and reruns the source-backed candidate
validator under the campaign lock. This module never calls AWS or deploys.
"""
from __future__ import annotations

import argparse
import fcntl
import hashlib
import importlib.util
import json
import os
import stat
import sys
import time
import uuid
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[4]
HERE = Path(__file__).resolve().parent
VALIDATOR_REL = "evidence/qualification/filesystem-device-rebind-v1/current-local-candidate-v3/validate_candidate.py"
PINNED_VALIDATOR_REL = "evidence/qualification/filesystem-device-rebind-v1/current-local-candidate-v3/validate_candidate.py"
ISSUER_REL = "evidence/qualification/filesystem-device-rebind-v1/local-qualification-issuer-v3/issuer.py"
CANDIDATE_REL = "evidence/qualification/repaired-instrument-linux-admission-v1/current-local-candidate-v1/candidate-input-partial-v2.json"
FREEZE_REL = "evidence/source/freeze.json"
BUILD_REL = "evidence/build/manifest.json"
CONTRACT_REL = "config/telemetry-allocation-contract-v2.json"
CONFIG_REL = "config/campaign.json"
CANONICAL_REL = "evidence/qualification/telemetry-allocation-x86.json"
HISTORY_REL = "evidence/qualification/history"
LOCK_REL = "evidence/locks/campaign.lock"
REQUIRED_CATEGORIES = (
    "actual_bootstrap_full_trace", "warm_trace_on", "warm_trace_off",
    "fresh_controls", "whole_memory_scope", "producer_wait",
    "failure_teardown", "archive_identity",
)
SCOPE_CATEGORY_COVERAGE = {
    "worker telemetry allocations": ["actual_bootstrap_full_trace", "whole_memory_scope", "warm_trace_on", "warm_trace_off", "fresh_controls"],
    "AWS SDK allocations used by telemetry export": ["actual_bootstrap_full_trace", "whole_memory_scope", "warm_trace_on", "warm_trace_off"],
    "TLS allocations used by telemetry export": ["actual_bootstrap_full_trace", "whole_memory_scope", "warm_trace_on", "warm_trace_off"],
    "telemetry exporter runtime allocations": ["actual_bootstrap_full_trace", "whole_memory_scope", "warm_trace_on", "warm_trace_off", "fresh_controls"],
    "native allocation paths and process memory observations": ["whole_memory_scope", "actual_bootstrap_full_trace"],
    "cross-process shared trace ring mapping": ["actual_bootstrap_full_trace", "warm_trace_on", "warm_trace_off", "fresh_controls", "whole_memory_scope"],
}
EXPECTED_IDENTITY = {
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
MAX_JSON = 64 * 1024 * 1024


class Refusal(ValueError):
    pass


def _safe_file(root: Path, rel: str) -> Path:
    if not isinstance(rel, str) or not rel:
        raise Refusal("EVIDENCE_PATH_REQUIRED")
    p_rel = PurePosixPath(rel)
    if p_rel.is_absolute() or any(x in ("", ".", "..") for x in p_rel.parts):
        raise Refusal("UNSAFE_EVIDENCE_PATH:" + rel)
    if any(x.casefold() in {"reserve", "sealed-reserve", "sealed_reserve"} for x in p_rel.parts):
        raise Refusal("RESERVE_PATH_FORBIDDEN")
    base = root.resolve(strict=True)
    p = base
    for part in p_rel.parts:
        p = p / part
        try:
            st = p.lstat()
        except OSError as exc:
            raise Refusal("MISSING_EVIDENCE:" + rel) from exc
        if stat.S_ISLNK(st.st_mode):
            raise Refusal("SYMLINK_PATH_FORBIDDEN:" + rel)
    st = p.stat()
    if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1 or not p.resolve(strict=True).is_relative_to(base):
        raise Refusal("NOT_PRIVATE_REGULAR_FILE:" + rel)
    return p


def _sha(path: Path) -> str:
    before = path.lstat()
    if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1:
        raise Refusal("NOT_PRIVATE_REGULAR_FILE:" + str(path))
    h = hashlib.sha256()
    total = 0
    with path.open("rb") as stream:
        opened = os.fstat(stream.fileno())
        if (opened.st_dev, opened.st_ino, opened.st_size, opened.st_mtime_ns) != (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns):
            raise Refusal("FILE_CHANGED_BEFORE_HASH:" + str(path))
        while True:
            block = stream.read(1024 * 1024)
            if not block:
                break
            h.update(block)
            total += len(block)
        after = os.fstat(stream.fileno())
    current = path.lstat()
    if total != before.st_size or (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns, before.st_ctime_ns) != (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns, after.st_ctime_ns) or (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns, after.st_ctime_ns) != (current.st_dev, current.st_ino, current.st_size, current.st_mtime_ns, current.st_ctime_ns):
        raise Refusal("FILE_CHANGED_DURING_HASH:" + str(path))
    return h.hexdigest()


def _read_json(root: Path, rel: str) -> dict:
    path = _safe_file(root, rel)
    before = path.lstat()
    if before.st_size > MAX_JSON:
        raise Refusal("JSON_SIZE_LIMIT:" + rel)
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
    try:
        with os.fdopen(fd, "rb") as stream:
            opened = os.fstat(stream.fileno())
            if (opened.st_dev, opened.st_ino, opened.st_size, opened.st_mtime_ns) != (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns):
                raise Refusal("JSON_CHANGED_BEFORE_READ:" + rel)
            raw = stream.read(MAX_JSON + 1)
            after = os.fstat(stream.fileno())
    except BaseException:
        raise
    current = path.lstat()
    if (len(raw) != before.st_size or len(raw) > MAX_JSON or
            (opened.st_dev, opened.st_ino, opened.st_size, opened.st_mtime_ns, opened.st_ctime_ns) != (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns, after.st_ctime_ns) or
            (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns, after.st_ctime_ns) != (current.st_dev, current.st_ino, current.st_size, current.st_mtime_ns, current.st_ctime_ns)):
        raise Refusal("JSON_READ_IDENTITY_MISMATCH:" + rel)
    value = json.loads(raw)
    if not isinstance(value, dict):
        raise Refusal("JSON_OBJECT_REQUIRED:" + rel)
    return value


def _load_validator(root: Path):
    if VALIDATOR_REL != PINNED_VALIDATOR_REL:
        raise Refusal("CANDIDATE_VALIDATOR_PATH_PIN_MISMATCH")
    path = _safe_file(root, PINNED_VALIDATOR_REL)
    spec = importlib.util.spec_from_file_location("current_candidate_validator", path)
    if spec is None or spec.loader is None:
        raise Refusal("CANDIDATE_VALIDATOR_IMPORT_FAILED")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module, _sha(path)


def _collect_refs(value, out: dict[str, tuple[int, str]]) -> None:
    if isinstance(value, dict):
        path, size, digest = value.get("path"), value.get("bytes"), value.get("sha256")
        if isinstance(path, str) and type(size) is int and isinstance(digest, str):
            pair = (size, digest)
            if path in out and out[path] != pair:
                raise Refusal("CONFLICTING_EVIDENCE_REFERENCE:" + path)
            out[path] = pair
        for item in value.values():
            _collect_refs(item, out)
    elif isinstance(value, list):
        for item in value:
            _collect_refs(item, out)


def validated_state(root: Path, candidate_rel: str) -> dict:
    candidate_path = _safe_file(root, candidate_rel)
    candidate = _read_json(root, candidate_rel)
    validator, validator_sha = _load_validator(root)
    if candidate.get("schema") != "current-local-candidate-input-v1":
        raise Refusal("CANDIDATE_SCHEMA_INVALID")
    result = validator.validate(candidate, fixture_mode=False)
    if result.get("candidate_status") != "READY_FOR_INDEPENDENT_REVIEW_NOT_ISSUED":
        raise Refusal("CANDIDATE_NOT_REVIEW_READY:" + str(result.get("candidate_status")))
    checked = result.get("categories_checked", {})
    if set(checked) != set(REQUIRED_CATEGORIES) or any(v != "SEMANTICS_AND_HASHES_CHECKED" for v in checked.values()):
        raise Refusal("CANDIDATE_CATEGORY_SET_INCOMPLETE")
    if result.get("canonical_receipt_written") is not False or result.get("main_campaign_admitted") is not False or result.get("cloud_admission_separate") is not True:
        raise Refusal("CANDIDATE_SCOPE_INVALID")
    identity = result.get("identity")
    if not isinstance(identity, dict) or identity.get("remote_trace_memory_identity") != EXPECTED_IDENTITY:
        raise Refusal("VALIDATED_IDENTITY_MISSING_OR_CHANGED")
    freeze = _safe_file(root, FREEZE_REL)
    build_path = _safe_file(root, BUILD_REL)
    build = _read_json(root, BUILD_REL)
    package_path = build.get("worker_package_path")
    layer_path = build.get("telemetry_layer_path")
    if not isinstance(package_path, str) or not isinstance(layer_path, str):
        raise Refusal("CURRENT_BUILD_ARTIFACT_PATHS_MISSING")
    package = _safe_file(root, package_path)
    layer = _safe_file(root, layer_path)
    artifact_identity = {
        "source_freeze_sha256": _sha(freeze),
        "build_manifest_sha256": _sha(build_path),
        "worker_package_sha256": _sha(package),
        "telemetry_layer_sha256": _sha(layer),
    }
    for key, value in artifact_identity.items():
        if identity.get(key) != value:
            raise Refusal("VALIDATED_CURRENT_IDENTITY_MISMATCH:" + key)
    if build.get("architecture") != "x86_64" or build.get("remote_trace_memory_identity") != EXPECTED_IDENTITY:
        raise Refusal("CURRENT_BUILD_ARCHITECTURE_OR_MEMORY_IDENTITY_MISMATCH")
    alloc = _read_json(root, "config/telemetry-allocation-contract-v2.json")
    if alloc.get("contract_id") != "lambda-granular-v3-remote-helper-telemetry-allocation-v1":
        raise Refusal("ALLOCATION_CONTRACT_ID_MISMATCH")
    scope = alloc.get("requested_scope")
    if not isinstance(scope, list) or set(scope) != set(SCOPE_CATEGORY_COVERAGE) or any(not isinstance(x, str) or not x for x in scope) or len(set(scope)) != len(scope):
        raise Refusal("ALLOCATION_REQUESTED_SCOPE_INVALID")
    if any(not set(categories).issubset(REQUIRED_CATEGORIES) for categories in SCOPE_CATEGORY_COVERAGE.values()):
        raise Refusal("SCOPE_CATEGORY_COVERAGE_INVALID")
    refs: dict[str, tuple[int, str]] = {}
    _collect_refs(candidate, refs)
    evidence = []
    for rel, (size, digest) in sorted(refs.items()):
        p = _safe_file(root, rel)
        if p.stat().st_size != size or _sha(p) != digest:
            raise Refusal("VALIDATED_EVIDENCE_REFERENCE_CHANGED:" + rel)
        evidence.append({"path": rel, "bytes": size, "sha256": digest})
    binary_identity = {}
    for role, row in identity.get("binary_roles", {}).items():
        if not isinstance(row, dict) or not isinstance(row.get("path"), str):
            raise Refusal("VALIDATED_BINARY_ROLE_MALFORMED:" + str(role))
        binary_path = _safe_file(root, row["path"])
        binary_sha = _sha(binary_path)
        if binary_sha != row.get("sha256"):
            raise Refusal("CURRENT_BINARY_ROLE_CHANGED:" + str(role))
        binary_identity[role] = {"path": row["path"], "sha256": binary_sha}
    if set(binary_identity) != {"bootstrap", "telemetry_extension", "telemetry_limit_launcher"}:
        raise Refusal("CURRENT_BINARY_ROLE_SET_MISMATCH")
    if not evidence:
        raise Refusal("CANDIDATE_HAS_NO_EVIDENCE_REFERENCES")
    canonical = _safe_file(root, CANONICAL_REL)
    return {
        "candidate_path": candidate_rel,
        "candidate_sha256": _sha(candidate_path),
        "candidate_bytes": candidate_path.stat().st_size,
        "validator_path": VALIDATOR_REL,
        "validator_sha256": validator_sha,
        "issuer_path": ISSUER_REL,
        "issuer_sha256": _sha(_safe_file(root, ISSUER_REL)),
        "validation_result": result,
        "validation_result_sha256": _sha_bytes(_json_bytes(result)),
        "canonical_precondition_sha256": _sha(canonical),
        "canonical_precondition_bytes": canonical.stat().st_size,
        "identity": identity,
        "build": build,
        "artifact_identity": artifact_identity,
        "binary_identity": binary_identity,
        "contract_id": alloc["contract_id"],
        "covered_scope": scope,
        "evidence": evidence,
    }


def _sha_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _json_bytes(value) -> bytes:
    return (json.dumps(value, sort_keys=True, indent=2, allow_nan=False) + "\n").encode()


def _review_template(state: dict, result_rel: str) -> dict:
    return {
        "schema": "local-pinned-x86-qualification-independent-review-v3",
        "status": "PENDING_ROOT_REVIEW_V3",
        "action": "ISSUE_CANONICAL_LOCAL_QUALIFICATION",
        "reviewer": "",
        "candidate_path": state["candidate_path"],
        "candidate_sha256": state["candidate_sha256"],
        "validation_result_path": result_rel,
        "validation_result_sha256": state["validation_result_sha256"],
        "validator_path": state["validator_path"],
        "validator_sha256": state["validator_sha256"],
        "issuer_path": state["issuer_path"],
        "issuer_sha256": state["issuer_sha256"],
        "source_freeze_sha256": state["artifact_identity"]["source_freeze_sha256"],
        "build_manifest_sha256": state["artifact_identity"]["build_manifest_sha256"],
        "worker_package_sha256": state["artifact_identity"]["worker_package_sha256"],
        "telemetry_layer_sha256": state["artifact_identity"]["telemetry_layer_sha256"],
        "telemetry_extension_sha256": state["binary_identity"]["telemetry_extension"]["sha256"],
        "bootstrap_sha256": state["binary_identity"]["bootstrap"]["sha256"],
        "launcher_sha256": state["binary_identity"]["telemetry_limit_launcher"]["sha256"],
        "canonical_precondition_sha256": state["canonical_precondition_sha256"],
        "canonical_precondition_bytes": state["canonical_precondition_bytes"],
        "validated_categories": list(REQUIRED_CATEGORIES),
        "contract_id": state["contract_id"],
        "covered_scope": state["covered_scope"],
        "scope_category_coverage": SCOPE_CATEGORY_COVERAGE,
        "main_campaign_admitted": False,
        "cloud_admission_separate": True,
        "no_deployment_authorized": True,
    }


def prepare_review(root: Path, candidate_rel: str, output_rel: str) -> dict:
    state = validated_state(root, candidate_rel)
    out = _safe_new_dir(root, output_rel)
    result_rel = output_rel.rstrip("/") + "/candidate-validation-result.json"
    review_rel = output_rel.rstrip("/") + "/independent-review-template.json"
    result_path = out / "candidate-validation-result.json"
    review_path = out / "independent-review-template.json"
    _write_new(result_path, _json_bytes(state["validation_result"]))
    template = _review_template(state, result_rel)
    _write_new(review_path, _json_bytes(template))
    return {"status": "READY_FOR_INDEPENDENT_REVIEW_NOT_ISSUED", "candidate_path": candidate_rel,
            "candidate_sha256": state["candidate_sha256"], "result_path": result_rel,
            "result_sha256": _sha(result_path), "review_template_path": review_rel,
            "review_template_sha256": _sha(review_path), "canonical_receipt_written": False,
            "main_campaign_admitted": False, "cloud_called": False}


def _safe_new_dir(root: Path, rel: str) -> Path:
    p_rel = PurePosixPath(rel)
    if p_rel.is_absolute() or any(x in ("", ".", "..") for x in p_rel.parts) or any(x.casefold() in {"reserve", "sealed-reserve", "sealed_reserve"} for x in p_rel.parts):
        raise Refusal("UNSAFE_OUTPUT_DIRECTORY")
    base = root.resolve(strict=True)
    try:
        issuer_rel = HERE.resolve().relative_to(ROOT.resolve()).as_posix()
    except ValueError as exc:
        raise Refusal("ISSUER_NAMESPACE_NOT_IN_CAPTURE_ROOT") from exc
    if not rel.startswith(issuer_rel + "/"):
        raise Refusal("OUTPUT_DIRECTORY_OUTSIDE_ISSUER_NAMESPACE")
    out = base.joinpath(*p_rel.parts)
    parent = base
    for part in p_rel.parts[:-1]:
        parent = parent / part
        try:
            st = parent.lstat()
        except FileNotFoundError:
            continue
        if stat.S_ISLNK(st.st_mode) or not stat.S_ISDIR(st.st_mode):
            raise Refusal("OUTPUT_DIRECTORY_COMPONENT_EXISTS_UNSAFE")
    if out.exists():
        raise Refusal("OUTPUT_DIRECTORY_MUST_BE_NEW")
    out.mkdir(parents=True, exist_ok=False)
    return out


def _write_new(path: Path, raw: bytes) -> None:
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o600)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(raw); stream.flush(); os.fsync(stream.fileno())
    except BaseException:
        try: path.unlink()
        except OSError: pass
        raise


def _approved_review(root: Path, state: dict, result_rel: str, review_rel: str, expected_sha: str) -> dict:
    path = _safe_file(root, review_rel)
    if _sha(path) != expected_sha:
        raise Refusal("INDEPENDENT_REVIEW_HASH_MISMATCH")
    review = _read_json(root, review_rel)
    expected = _review_template(state, result_rel)
    expected["status"] = "APPROVED_V3"
    if review.get("reviewer") != "" and (not isinstance(review.get("reviewer"), str) or not review["reviewer"].strip()):
        raise Refusal("INDEPENDENT_REVIEWER_ID_REQUIRED")
    if not isinstance(review.get("reviewer"), str) or not review["reviewer"].strip():
        raise Refusal("INDEPENDENT_REVIEWER_ID_REQUIRED")
    if any(review.get(k) != v for k, v in expected.items() if k != "reviewer"):
        raise Refusal("INDEPENDENT_REVIEW_SCOPE_OR_HASH_MISMATCH")
    result_path = _safe_file(root, result_rel)
    if _sha(result_path) != state["validation_result_sha256"] or _read_json(root, result_rel) != state["validation_result"]:
        raise Refusal("REVIEWED_VALIDATION_RESULT_CHANGED")
    return review


def _receipt(state: dict, review: dict, review_rel: str, review_sha: str) -> dict:
    b = state["build"]
    return {
        "schema_version": 1,
        "contract_id": state["contract_id"],
        "outcome": "PASS",
        "qualification_stage": "LOCAL_PINNED_X86_READINESS",
        "architecture": "x86_64",
        "covered_scope": state["covered_scope"],
        "scope_category_coverage": SCOPE_CATEGORY_COVERAGE,
        "source_freeze_sha256": state["artifact_identity"]["source_freeze_sha256"],
        "build_manifest_sha256": state["artifact_identity"]["build_manifest_sha256"],
        "worker_package_sha256": state["artifact_identity"]["worker_package_sha256"],
        "telemetry_layer_sha256": state["artifact_identity"]["telemetry_layer_sha256"],
        "telemetry_extension_sha256": b.get("extension_sha256"),
        "bootstrap_sha256": b.get("bootstrap_sha256"),
        "launcher_sha256": b.get("launcher_sha256"),
        "remote_trace_memory_identity": state["identity"]["remote_trace_memory_identity"],
        "launcher_rlimit_as_bytes": b.get("launcher_rlimit_as_bytes"),
        "extension_payload_install_path": b.get("extension_payload_install_path"),
        "extension_build_profile": b.get("extension_build_profile"),
        "bootstrap_build_profile": b.get("bootstrap_build_profile"),
        "extension_profile_override": b.get("extension_profile_override"),
        "evidence": state["evidence"],
        "candidate_validation": {
            "candidate_path": state["candidate_path"], "candidate_sha256": state["candidate_sha256"],
            "result_sha256": state["validation_result_sha256"], "validator_path": state["validator_path"],
            "validator_sha256": state["validator_sha256"], "issuer_path": state["issuer_path"],
            "issuer_sha256": state["issuer_sha256"], "validated_categories": list(REQUIRED_CATEGORIES),
        },
        "independent_review": {"status": "APPROVED_V3", "reviewer": review["reviewer"],
            "path": review_rel, "sha256": review_sha},
        "main_campaign_admitted": False,
        "cloud_admission_separate": True,
    }


def _validate_production(root: Path, receipt: dict) -> None:
    sys.path.insert(0, str(root / "python"))
    import campaign
    config = _read_json(root, CONFIG_REL)
    alloc = _read_json(root, CONTRACT_REL)
    with __import__("tempfile").TemporaryDirectory(prefix="local-qualification-receipt-") as td:
        temp_root = Path(td)
        for rel in (CONFIG_REL, CONTRACT_REL, "config/telemetry-memory-pool-v1.json", FREEZE_REL, BUILD_REL):
            source = _safe_file(root, rel); target = temp_root / rel
            target.parent.mkdir(parents=True, exist_ok=True); target.write_bytes(source.read_bytes())
        b = _read_json(root, BUILD_REL)
        for key in ("worker_package_path", "telemetry_layer_path"):
            rel = b[key]; source = _safe_file(root, rel); target = temp_root / rel
            target.parent.mkdir(parents=True, exist_ok=True); target.write_bytes(source.read_bytes())
        q = temp_root / CANONICAL_REL; q.parent.mkdir(parents=True, exist_ok=True); q.write_bytes(_json_bytes(receipt))
        campaign.telemetry_resource_contract(config, temp_root)
        campaign.require_telemetry_allocation_qualification(temp_root, alloc)


def issue(root: Path, candidate_rel: str, result_rel: str, review_rel: str, review_sha: str, action_rel: str) -> dict:
    lockpath = root / LOCK_REL
    if lockpath.parent.is_symlink() or not lockpath.parent.is_dir():
        raise Refusal("CAMPAIGN_LOCK_DIRECTORY_UNSAFE")
    with lockpath.open("a+") as lock:
        try:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise Refusal("CAMPAIGN_OPERATION_ALREADY_ACTIVE") from exc
        state = validated_state(root, candidate_rel)
        review = _approved_review(root, state, result_rel, review_rel, review_sha)
        receipt = _receipt(state, review, review_rel, review_sha)
        _validate_production(root, receipt)
        action = _safe_new_dir(root, action_rel)
        canonical = _safe_file(root, CANONICAL_REL)
        old_raw = canonical.read_bytes()
        old_sha = _sha_bytes(old_raw)
        if old_sha != state["canonical_precondition_sha256"]:
            raise Refusal("CANONICAL_RECEIPT_PRECONDITION_CHANGED")
        history_dir = root / HISTORY_REL
        if history_dir.exists() or history_dir.is_symlink():
            if history_dir.is_symlink() or not history_dir.is_dir():
                raise Refusal("CANONICAL_HISTORY_DIRECTORY_UNSAFE")
        else:
            history_dir.mkdir(parents=True, exist_ok=False)
        history = history_dir / f"telemetry-allocation-x86.{old_sha}.json"
        if history.exists() or history.is_symlink():
            if history.is_symlink() or not history.is_file() or history.read_bytes() != old_raw:
                raise Refusal("CANONICAL_HISTORY_CONFLICT")
        else:
            _write_new(history, old_raw); os.chmod(history, 0o444)
            hfd = os.open(history.parent, os.O_RDONLY)
            try: os.fsync(hfd)
            finally: os.close(hfd)
        payload = _json_bytes(receipt)
        start = {"status": "ISSUANCE_STARTED_AFTER_INDEPENDENT_REVIEW", "candidate_sha256": state["candidate_sha256"],
                 "review_sha256": review_sha, "canonical_precondition_sha256": old_sha,
                 "proposed_receipt_sha256": _sha_bytes(payload), "main_campaign_admitted": False}
        _write_new(action / "issuance-started.json", _json_bytes(start))
        if _sha(canonical) != old_sha:
            raise Refusal("CANONICAL_RECEIPT_CHANGED_BEFORE_REPLACE")
        temp = canonical.with_name(canonical.name + ".issuer-tmp-" + uuid.uuid4().hex)
        _write_new(temp, payload)
        os.replace(temp, canonical)
        dfd = os.open(canonical.parent, os.O_RDONLY)
        try: os.fsync(dfd)
        finally: os.close(dfd)
        try:
            cfg = _read_json(root, CONFIG_REL); alloc = _read_json(root, CONTRACT_REL)
            sys.path.insert(0, str(root / "python")); import campaign
            campaign.telemetry_resource_contract(cfg, root)
            campaign.require_telemetry_allocation_qualification(root, alloc)
        except BaseException as exc:
            rollback = canonical.with_name(canonical.name + ".issuer-rollback-" + uuid.uuid4().hex)
            _write_new(rollback, old_raw); os.replace(rollback, canonical)
            dfd = os.open(canonical.parent, os.O_RDONLY)
            try: os.fsync(dfd)
            finally: os.close(dfd)
            if _sha(canonical) != old_sha:
                raise RuntimeError("CANONICAL_ROLLBACK_FAILED") from exc
            _write_new(action / "rollback-receipt.json", _json_bytes({"status": "ROLLED_BACK_AFTER_VALIDATOR_REJECTION",
                "canonical_restored_sha256": old_sha, "error_type": type(exc).__name__,
                "main_campaign_admitted": False}))
            return {"status": "ROLLED_BACK_AFTER_VALIDATOR_REJECTION", "canonical_sha256": old_sha}
        complete = {"status": "LOCAL_PINNED_X86_QUALIFICATION_ISSUED_NOT_CAMPAIGN_ADMISSION",
                    "canonical_receipt_sha256": _sha(canonical), "history_sha256": _sha(history),
                    "candidate_sha256": state["candidate_sha256"], "review_sha256": review_sha,
                    "main_campaign_admitted": False, "cloud_admission_separate": True}
        _write_new(action / "issuance-complete.json", _json_bytes(complete))
        return complete


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate", default=CANDIDATE_REL)
    parser.add_argument("--prepare-review", metavar="NEW_DIRECTORY", help="Validate locally and write a pending review package only.")
    parser.add_argument("--issue", nargs=4, metavar=("RESULT", "REVIEW", "REVIEW_SHA256", "NEW_ACTION_DIRECTORY"))
    parser.add_argument("--root", type=Path, default=ROOT, help=argparse.SUPPRESS)
    args = parser.parse_args()
    try:
        root = args.root.resolve(strict=True)
        if args.prepare_review:
            result = prepare_review(root, args.candidate, args.prepare_review)
        elif args.issue:
            result_rel, review_rel, review_sha, action_rel = args.issue
            result = issue(root, args.candidate, result_rel, review_rel, review_sha, action_rel)
        else:
            parser.error("choose --prepare-review or --issue")
    except (Refusal, OSError, ValueError, ImportError) as exc:
        print(json.dumps({"status": "REFUSED", "reason": str(exc)}, sort_keys=True), file=sys.stderr)
        return 2
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
