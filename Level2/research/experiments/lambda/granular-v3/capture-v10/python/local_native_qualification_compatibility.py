#!/usr/bin/env python3
"""Verify a reviewed controller-only successor can reuse local native evidence.

This module never writes a canonical receipt, deploys, queries, or admits a
campaign. Its positive result means only that the exact parent local native
proof remains byte-applicable to the successor's unchanged runtime artifacts.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import stat
import sys
from pathlib import Path, PurePosixPath

SCHEMA = "local-native-qualification-compatibility-v1"
PARENT_RECEIPT_PATH = "evidence/qualification/telemetry-allocation-x86.json"
PARENT_RECEIPT_SHA256 = "6cc1de6a7284ba9e64c437f29b2536fb9f2b955520f0d95674281381d4b14348"
PARENT_FREEZE_SHA256 = "0f600b9cf95860030e78cbe7e6185b48375ae82c8960982322393a0e19f6c039"
PARENT_BUILD_SHA256 = "0e6407e2ea1166faad0e02eae50fda4177fc3460cc875f6a9ec7d57e12c01715"
PARENT_ASSET_COPY_PATH = "evidence/qualification/readiness-budget-epoch-v1/parent-asset-copies-v1.json"
PARENT_ASSET_COPY_SHA256 = "d215ed1f151c639f61caaa03c15595cc1a050835926e3e6d9cd083d02e2e8a96"
PARENT_FREEZE_BYTES = 15135346
PARENT_BUILD_BYTES = 7218
PARENT_RECEIPT_BYTES = 15662
PARENT_FREEZE_PATH = "evidence/source/objects/" + PARENT_FREEZE_SHA256
PARENT_BUILD_PATH = "evidence/source/objects/" + PARENT_BUILD_SHA256
PARENT_RECEIPT_OBJECT_PATH = "evidence/source/objects/" + PARENT_RECEIPT_SHA256
SUCCESSOR_FREEZE_PATH = "evidence/source/freeze.json"
SUCCESSOR_BUILD_PATH = "evidence/build/manifest.json"
ROOT_REVIEW_PATH = "evidence/qualification/local-native-qualification-compatibility-v1/root-review.json"
MAX_JSON_BYTES = 64 * 1024 * 1024
MAX_ARTIFACT_BYTES = 4 * 1024 * 1024 * 1024
CHUNK_BYTES = 1024 * 1024
BUILD_REUSE_FIELDS = frozenset({
    "build_mode", "previous_build_manifest_sha256", "reuse_check",
    "reuse_reason", "reuse_identical_worker_requested",
})
BUILD_PATH_FIELDS = frozenset({
    "worker_package_path", "telemetry_layer_path", "lambda_dir",
    "command", "extension_command", "launcher_command",
})
REUSE_BUILD_MODE = "REUSED_IDENTICAL_FROZEN_WORKER_BINARIES"
REUSE_CHECK = (
    "All src/, crates/, Cargo manifests and locked dependency inputs matched "
    "the previously frozen source closure; controller Python changes are "
    "represented in the new source identity."
)

EXPECTED_CATEGORIES = (
    "actual_bootstrap_full_trace", "warm_trace_on", "warm_trace_off",
    "fresh_controls", "whole_memory_scope", "producer_wait",
    "failure_teardown", "archive_identity",
)
EXPECTED_CONTRACT = "lambda-granular-v3-remote-helper-telemetry-allocation-v1"
EXPECTED_MEMORY_IDENTITY = {
    "worker_fixed_heap_bytes": 16 * 1024 * 1024,
    "worker_producer_arena_bytes": 4 * 1024 * 1024,
    "helper_rlimit_as_bytes": 40 * 1024 * 1024,
    "helper_rust_global_alloc_cap_bytes": 31 * 1024 * 1024,
    "shared_ring_mapping_bytes": 1_052_672,
    "ring_slots": 4096,
    "ring_record_bytes": 176,
    "trace_protocol_version": 1,
    "producer_wait_ms": 100,
}
EXPECTED_BOOTSTRAP_PROFILE = {
    "package": "edinburgh-granular-v3", "profile": "release",
    "opt_level": 3, "lto": "thin", "codegen_units": 1,
}
EXPECTED_EXTENSION_PROFILE = {
    "package": "edinburgh-granular-v3", "profile": "release",
    "opt_level": "z", "lto": "thin", "codegen_units": 1,
}
EXPECTED_INSTALL_PATH = "/opt/granular-telemetry/telemetry-extension"
EXPECTED_EXTENSION_OVERRIDE = 'profile.release.package."edinburgh-granular-v3".opt-level="z"'

# Exact source files allowed to change/add/delete for this controller-only
# transition. Content-addressed object rows for these files are separately
# allowed only when the object basename is their exact SHA-256.
CONTROLLER_ALLOWLIST = frozenset({
    "python/hosted_native_adoption/hosted_native_adoption_candidate.py",
    'python/budget_policy.py',
    'python/archive.py',
    'python/campaign.py',
    'python/controller.py',
    'python/current_generation_archive_auditor.py',
    'python/current_generation_archive_auditor_policy.json',
    'python/local_native_qualification_compatibility.py',
    'python/readiness_budget_epoch_admission.py',
    'python/readiness_cell_cap_extension.py',
    'evidence/qualification/in-region-archive-auditor-v1/deploy-stage-v1/admission.py',
    'python/readiness_budget_epoch_approval.json',
    'python/readiness_budget_epoch_contract.json',
    'python/readiness_budget_epoch_policy.py',
    'tests/test_current_generation_archive_auditor.py',
    'tests/test_local_native_qualification_compatibility.py',
    'tests/test_readiness_budget_epoch_admission.py',
    'tests/test_readiness_budget_epoch_policy.py',
    'tests/test_telemetry_memory_pool.py',
    'tests/test_controller_current_generation_auditor.py',
    'tests/test_budget_reallocation.py',
    'tests/test_cell_cap_amendment.py',
    'tests/test_phase_continuation.py',
    'tests/test_worker_build_inputs.py',
    'python/fresh_qualification_budget_policy.py',
    'python/fresh_qualification_budget_contract.json',
    'python/fresh_qualification_budget_approval.json',
    'tests/test_fresh_qualification_budget_policy.py',
    'python/native_test_evidence_reuse.py',
    'tests/test_native_test_evidence_reuse.py',
})


class CompatibilityError(ValueError):
    pass


def _need(condition: bool, code: str) -> None:
    if not condition:
        raise CompatibilityError(code)


def _root(root: Path) -> Path:
    root = Path(root)
    _need(root.is_dir() and not root.is_symlink(), "CAPTURE_ROOT_INVALID")
    return root.resolve(strict=True)


def _parts(relative: str) -> tuple[str, ...]:
    _need(isinstance(relative, str) and relative != "", "PATH_INVALID")
    _need("\\" not in relative, "PATH_SEPARATOR_INVALID")
    p = PurePosixPath(relative)
    _need(not p.is_absolute() and all(x not in ("", ".", "..") for x in p.parts),
          "PATH_NOT_CANONICAL_RELATIVE")
    _need(p.as_posix() == relative, "PATH_NOT_CANONICAL_RELATIVE")
    return p.parts


def _open_regular(root: Path, relative: str) -> int:
    parts = _parts(relative)
    flags_dir = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0)
    flags_file = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(root, flags_dir)
    try:
        for component in parts[:-1]:
            nxt = os.open(component, flags_dir, dir_fd=fd)
            os.close(fd)
            fd = nxt
        result = os.open(parts[-1], flags_file, dir_fd=fd)
        st = os.fstat(result)
        _need(stat.S_ISREG(st.st_mode), "INPUT_NOT_REGULAR")
        _need(st.st_size <= MAX_ARTIFACT_BYTES, "INPUT_SIZE_CAP")
        return result
    except OSError as exc:
        raise CompatibilityError("INPUT_PATH_UNSAFE") from exc
    finally:
        os.close(fd)


def _read_bytes(root: Path, relative: str, limit: int) -> bytes:
    fd = _open_regular(root, relative)
    try:
        before = os.fstat(fd)
        _need(before.st_size <= limit, "JSON_SIZE_CAP")
        chunks = []
        total = 0
        while True:
            chunk = os.read(fd, min(CHUNK_BYTES, limit + 1 - total))
            if not chunk:
                break
            chunks.append(chunk)
            total += len(chunk)
            _need(total <= limit, "JSON_SIZE_CAP")
        after = os.fstat(fd)
        _need(_stable(before, after), "INPUT_CHANGED_DURING_READ")
        return b"".join(chunks)
    finally:
        os.close(fd)


def _stable(a, b) -> bool:
    return (a.st_dev, a.st_ino, a.st_mode, a.st_size, a.st_mtime_ns, a.st_ctime_ns) == (
        b.st_dev, b.st_ino, b.st_mode, b.st_size, b.st_mtime_ns, b.st_ctime_ns
    )


def _pairs_no_duplicates(pairs):
    out = {}
    for k, v in pairs:
        _need(k not in out, "JSON_DUPLICATE_KEY")
        out[k] = v
    return out


def _json(root: Path, relative: str) -> tuple[dict, str]:
    raw = _read_bytes(root, relative, MAX_JSON_BYTES)
    try:
        value = json.loads(raw, object_pairs_hook=_pairs_no_duplicates)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise CompatibilityError("JSON_INVALID") from exc
    _need(isinstance(value, dict), "JSON_OBJECT_REQUIRED")
    return value, hashlib.sha256(raw).hexdigest()


def _digest_file(root: Path, relative: str, expected_mode: int | None = None) -> tuple[str, int]:
    fd = _open_regular(root, relative)
    h = hashlib.sha256()
    total = 0
    try:
        before = os.fstat(fd)
        if expected_mode is not None:
            _need(type(expected_mode) is int and 0 <= expected_mode <= 0o777,
                  "FREEZE_MODE_INVALID:" + relative)
            _need(stat.S_IMODE(before.st_mode) == expected_mode,
                  "FROZEN_SOURCE_MODE_MISMATCH:" + relative)
        while True:
            chunk = os.read(fd, CHUNK_BYTES)
            if not chunk:
                break
            total += len(chunk)
            _need(total <= MAX_ARTIFACT_BYTES, "INPUT_SIZE_CAP")
            h.update(chunk)
        after = os.fstat(fd)
        _need(_stable(before, after), "INPUT_CHANGED_DURING_HASH")
        _need(total == before.st_size, "INPUT_SIZE_CHANGED")
        return h.hexdigest(), total
    finally:
        os.close(fd)


def _canonical_sha(value) -> str:
    raw = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    return hashlib.sha256(raw).hexdigest()


def _verify_frozen_source_bytes(root: Path, rows: dict[str, dict], *, archived: bool) -> dict:
    """Hash every source row against its immutable old object or current path."""
    verified_rows = []
    total_bytes = 0
    for source_path in sorted(rows):
        row = rows[source_path]
        target = row.get("archived_path") if archived else source_path
        _need(isinstance(target, str), "FROZEN_SOURCE_OBJECT_PATH_MISSING:" + source_path)
        expected_sha = row["sha256"]
        if archived:
            _need(_object_digest_row(target) == expected_sha,
                  "FROZEN_SOURCE_OBJECT_PATH_NOT_CONTENT_ADDRESSED:" + source_path)
        mode = row.get("mode")
        if mode is not None:
            _need(type(mode) is int and 0 <= mode <= 0o777,
                  "FREEZE_MODE_INVALID:" + source_path)
        actual_sha, actual_bytes = _digest_file(root, target, expected_mode=mode)
        _need(actual_sha == expected_sha and actual_bytes == row["bytes"],
              ("PARENT_ARCHIVED_SOURCE_BYTES_MISMATCH:" if archived
               else "SUCCESSOR_CURRENT_SOURCE_BYTES_MISMATCH:") + source_path)
        total_bytes += actual_bytes
        verified_rows.append({"path": source_path, "bytes": actual_bytes, "sha256": actual_sha})
    return {
        "row_count": len(verified_rows),
        "total_bytes": total_bytes,
        "rows_sha256": _canonical_sha(verified_rows),
        "verified_from": "PARENT_CONTENT_ADDRESSED_OBJECTS" if archived else "SUCCESSOR_CURRENT_CHECKOUT",
    }


def _source_identity_sha(freeze_doc: dict, rows: dict[str, dict]) -> str:
    _need(freeze_doc.get("pending_approval_references", []) == [],
          "PENDING_SOURCE_APPROVALS_PRESENT")
    identity = {
        "schema_version": 3,
        "artifacts": [
            {"path": path, "bytes": rows[path]["bytes"], "sha256": rows[path]["sha256"]}
            for path in (row["path"] for row in freeze_doc["artifacts"])
        ],
    }
    raw = (json.dumps(identity, indent=2, sort_keys=True, allow_nan=False) + "\n").encode()
    return hashlib.sha256(raw).hexdigest()


def _freeze_rows(doc: dict) -> dict[str, dict]:
    rows = doc.get("artifacts")
    _need(isinstance(rows, list) and 0 < len(rows) <= 100_000, "FREEZE_ROWS_INVALID")
    out = {}
    for row in rows:
        _need(isinstance(row, dict), "FREEZE_ROW_INVALID")
        path = row.get("path")
        _parts(path)
        _need(path not in out, "FREEZE_DUPLICATE_PATH")
        _need(type(row.get("bytes")) is int and row["bytes"] >= 0, "FREEZE_SIZE_INVALID")
        _need(isinstance(row.get("sha256"), str) and re.fullmatch(r"[0-9a-f]{64}", row["sha256"]),
              "FREEZE_SHA_INVALID")
        out[path] = row
    return out


def _row_signature(row: dict | None):
    if row is None:
        return None
    # File content and executable/permission metadata matter. Device/inode/time
    # fields describe the host checkout and are intentionally excluded.
    excluded = {"dev", "inode", "mtime_ns", "ctime_ns", "nlink", "archived_path"}
    return {k: v for k, v in row.items() if k not in excluded}


def _object_digest_row(path: str) -> str | None:
    match = re.fullmatch(r"evidence/source/objects/([0-9a-f]{64})", path)
    return match.group(1) if match else None


def _source_diff(old_rows: dict, new_rows: dict) -> list[dict]:
    changes = []
    direct_digests = set()
    for path in sorted(set(old_rows) | set(new_rows)):
        old, new = old_rows.get(path), new_rows.get(path)
        if _row_signature(old) == _row_signature(new):
            continue
        if path in CONTROLLER_ALLOWLIST:
            category = "controller_allowlist"
            if old:
                direct_digests.add(old["sha256"])
            if new:
                direct_digests.add(new["sha256"])
        elif _object_digest_row(path) in direct_digests:
            category = "derived_controller_content_object"
        else:
            # Object rows can sort before their source paths; check all
            # allowlisted source rows directly before refusing.
            if _object_digest_row(path) and _object_digest_row(path) in {
                row["sha256"] for key in CONTROLLER_ALLOWLIST
                for row in (old_rows.get(key), new_rows.get(key)) if row
            }:
                category = "derived_controller_content_object"
            else:
                raise CompatibilityError("NON_CONTROLLER_SOURCE_DIFF:" + path)
        changes.append({
            "path": path,
            "kind": category,
            "old_sha256": old.get("sha256") if old else None,
            "new_sha256": new.get("sha256") if new else None,
            "old_bytes": old.get("bytes") if old else None,
            "new_bytes": new.get("bytes") if new else None,
        })
    return changes


def _verify_allowlisted_files(root: Path, old_rows: dict, new_rows: dict) -> None:
    for path in sorted(CONTROLLER_ALLOWLIST):
        old, new = old_rows.get(path), new_rows.get(path)
        if old:
            archived = old.get("archived_path")
            _need(isinstance(archived, str), "PARENT_CONTROLLER_OBJECT_MISSING:" + path)
            actual, size = _digest_file(root, archived)
            _need(actual == old["sha256"] and size == old["bytes"],
                  "PARENT_CONTROLLER_OBJECT_MISMATCH:" + path)
        if new:
            actual, size = _digest_file(root, path)
            _need(actual == new["sha256"] and size == new["bytes"],
                  "SUCCESSOR_CONTROLLER_SOURCE_MISMATCH:" + path)
    allowed_digests = {
        row["sha256"]
        for path in CONTROLLER_ALLOWLIST
        for row in (old_rows.get(path), new_rows.get(path))
        if row is not None
    }
    for rows in (old_rows, new_rows):
        for path, row in rows.items():
            object_sha = _object_digest_row(path)
            if object_sha and object_sha in allowed_digests:
                actual, size = _digest_file(root, path)
                _need(actual == row["sha256"] == object_sha and size == row["bytes"],
                      "CONTROLLER_CONTENT_OBJECT_MISMATCH:" + path)


def _expected_artifact_paths(freeze_sha: str) -> dict[str, str]:
    base = f"evidence/build/artifacts/{freeze_sha}"
    return {
        "worker_package_path": base + "/worker.zip",
        "telemetry_layer_path": base + "/telemetry-layer.zip",
        "lambda_dir": base + "/lambda",
        "bootstrap": base + "/lambda/bootstrap/bootstrap",
        "extension": base + "/lambda/telemetry-extension/bootstrap",
        "launcher": base + "/telemetry-limit-launcher",
    }


def _native_identity(root: Path, build: dict, freeze_sha: str) -> dict:
    expected_paths = _expected_artifact_paths(freeze_sha)
    for key in ("worker_package_path", "telemetry_layer_path", "lambda_dir"):
        _need(build.get(key) == expected_paths[key], "BUILD_ARTIFACT_PATH_MISMATCH:" + key)
    hashes = {}
    for name, field in (
        ("worker_package_path", "package_sha256"),
        ("telemetry_layer_path", "telemetry_layer_sha256"),
        ("bootstrap", "bootstrap_sha256"),
        ("extension", "extension_sha256"),
        ("launcher", "launcher_sha256"),
    ):
        path = expected_paths[name]
        actual, size = _digest_file(root, path)
        _need(actual == build.get(field), "BUILD_ARTIFACT_BYTES_MISMATCH:" + name)
        hashes[name] = {"path": path, "sha256": actual, "bytes": size}
    return {
        "architecture": build.get("architecture"),
        "artifacts": hashes,
        "remote_trace_memory_identity": build.get("remote_trace_memory_identity"),
        "launcher_rlimit_as_bytes": build.get("launcher_rlimit_as_bytes"),
        "extension_payload_install_path": build.get("extension_payload_install_path"),
        "extension_build_profile": build.get("extension_build_profile"),
        "bootstrap_build_profile": build.get("bootstrap_build_profile"),
        "extension_profile_override": build.get("extension_profile_override"),
        "build_toolchain": build.get("build_toolchain"),
    }


def _native_equal(left: dict, right: dict) -> bool:
    if set(left) != set(right):
        return False
    for key in left:
        if key != "artifacts":
            if left[key] != right[key]:
                return False
            continue
        if set(left[key]) != set(right[key]):
            return False
        for name in left[key]:
            a, b = left[key][name], right[key][name]
            if (a.get("sha256"), a.get("bytes")) != (b.get("sha256"), b.get("bytes")):
                return False
    return True


def _normalize_build(value, old_sha: str, new_sha: str, field: str | None = None):
    """Normalize only source identities and paths that campaign.build rekeys."""
    if isinstance(value, dict):
        return {
            k: _normalize_build(v, old_sha, new_sha, k)
            for k, v in value.items()
            if k not in ("source_freeze_sha256", "verified_source_identity_sha256")
            and k not in BUILD_REUSE_FIELDS
        }
    if isinstance(value, list):
        return [_normalize_build(x, old_sha, new_sha, field) for x in value]
    if isinstance(value, str) and field in BUILD_PATH_FIELDS:
        return value.replace(old_sha, "<SOURCE_FREEZE>").replace(new_sha, "<SOURCE_FREEZE>")
    return value


def _verify_reuse_provenance(new_build: dict, old_build_sha: str) -> None:
    _need(new_build.get("build_mode") == REUSE_BUILD_MODE,
          "SUCCESSOR_BUILD_NOT_IDENTICAL_REUSE")
    _need(new_build.get("previous_build_manifest_sha256") == old_build_sha,
          "SUCCESSOR_REUSE_PARENT_BUILD_MISMATCH")
    _need(new_build.get("reuse_check") == REUSE_CHECK,
          "SUCCESSOR_REUSE_CHECK_MISSING")
    reason = new_build.get("reuse_reason")
    requested = new_build.get("reuse_identical_worker_requested")
    _need(type(requested) is bool, "SUCCESSOR_REUSE_REQUEST_FLAG_INVALID")
    _need((reason == "EXPLICIT_IDENTICAL_WORKER_OPT_IN" and requested is True)
          or (reason == "CARGO_LAMBDA_UNAVAILABLE_STRICT_REUSE_FALLBACK" and requested is False),
          "SUCCESSOR_REUSE_REASON_INVALID")


def _validate_parent_asset_copies(root: Path) -> str:
    copies, copies_sha = _json(root, PARENT_ASSET_COPY_PATH)
    _need(copies_sha == PARENT_ASSET_COPY_SHA256, "PARENT_ASSET_COPY_MANIFEST_SHA_MISMATCH")
    _need(copies.get("status") == "QUALIFIED_PREDECESSOR_BYTES_COPIED_TO_CONTENT_ADDRESSED_OBJECTS",
          "PARENT_ASSET_COPY_STATUS_INVALID")
    expected = {
        "evidence/source/freeze.json": (PARENT_FREEZE_PATH, PARENT_FREEZE_SHA256, PARENT_FREEZE_BYTES),
        "evidence/build/manifest.json": (PARENT_BUILD_PATH, PARENT_BUILD_SHA256, PARENT_BUILD_BYTES),
        PARENT_RECEIPT_PATH: (PARENT_RECEIPT_OBJECT_PATH, PARENT_RECEIPT_SHA256, PARENT_RECEIPT_BYTES),
    }
    rows = copies.get("rows")
    _need(isinstance(rows, list) and len(rows) == len(expected), "PARENT_ASSET_COPY_ROWS_INVALID")
    observed = {}
    for row in rows:
        _need(isinstance(row, dict) and isinstance(row.get("source_path"), str),
              "PARENT_ASSET_COPY_ROW_INVALID")
        _need(row["source_path"] not in observed, "PARENT_ASSET_COPY_DUPLICATE_SOURCE")
        observed[row["source_path"]] = row
    _need(set(observed) == set(expected), "PARENT_ASSET_COPY_COVERAGE_MISMATCH")
    for source_path, (object_path, expected_sha, expected_bytes) in expected.items():
        row = observed[source_path]
        _need(row == {"source_path": source_path, "immutable_path": object_path,
                      "bytes": expected_bytes, "sha256": expected_sha},
              "PARENT_ASSET_COPY_ROW_BINDING_MISMATCH:" + source_path)
        actual_sha, actual_bytes = _digest_file(root, object_path)
        _need((actual_sha, actual_bytes) == (expected_sha, expected_bytes),
              "PARENT_ASSET_COPY_OBJECT_MISMATCH:" + source_path)
    return copies_sha


def _validate_parent_receipt(root: Path) -> tuple[dict, str, str]:
    asset_copies_sha = _validate_parent_asset_copies(root)
    receipt, sha = _json(root, PARENT_RECEIPT_PATH)
    receipt_copy_sha, receipt_copy_bytes = _digest_file(root, PARENT_RECEIPT_OBJECT_PATH)
    _need(sha == PARENT_RECEIPT_SHA256 and receipt_copy_sha == sha,
          "PARENT_RECEIPT_SHA_MISMATCH")
    _need(receipt_copy_bytes == PARENT_RECEIPT_BYTES, "PARENT_RECEIPT_COPY_BYTES_MISMATCH")
    _need(receipt.get("outcome") == "PASS", "PARENT_RECEIPT_NOT_PASS")
    _need(receipt.get("qualification_stage") == "LOCAL_PINNED_X86_READINESS", "PARENT_STAGE_MISMATCH")
    _need(receipt.get("contract_id") == EXPECTED_CONTRACT, "PARENT_CONTRACT_MISMATCH")
    _need(receipt.get("source_freeze_sha256") == PARENT_FREEZE_SHA256, "PARENT_FREEZE_PIN_MISMATCH")
    _need(receipt.get("build_manifest_sha256") == PARENT_BUILD_SHA256, "PARENT_BUILD_PIN_MISMATCH")
    _need(receipt.get("architecture") == "x86_64", "PARENT_ARCHITECTURE_MISMATCH")
    _need(receipt.get("remote_trace_memory_identity") == EXPECTED_MEMORY_IDENTITY, "PARENT_MEMORY_CONTRACT_MISMATCH")
    _need(receipt.get("main_campaign_admitted") is False and receipt.get("cloud_admission_separate") is True,
          "PARENT_SCOPE_CLAIM_INVALID")
    val = receipt.get("candidate_validation", {})
    _need(val.get("validated_categories") == list(EXPECTED_CATEGORIES), "PARENT_CATEGORIES_INCOMPLETE")
    return receipt, sha, asset_copies_sha


def inspect(root: Path) -> dict:
    """Compute a review payload without treating it as an approval or PASS."""
    root = _root(root)
    parent, parent_sha, asset_copies_sha = _validate_parent_receipt(root)
    old_freeze, old_freeze_sha = _json(root, PARENT_FREEZE_PATH)
    old_build, old_build_sha = _json(root, PARENT_BUILD_PATH)
    new_freeze, new_freeze_sha = _json(root, SUCCESSOR_FREEZE_PATH)
    new_build, new_build_sha = _json(root, SUCCESSOR_BUILD_PATH)
    _need(old_freeze_sha == PARENT_FREEZE_SHA256, "PARENT_FREEZE_BYTES_MISMATCH")
    _need(old_build_sha == PARENT_BUILD_SHA256, "PARENT_BUILD_BYTES_MISMATCH")
    _need(old_build.get("source_freeze_sha256") == old_freeze_sha, "PARENT_BUILD_FREEZE_LINK_MISMATCH")
    _need(new_build.get("source_freeze_sha256") == new_freeze_sha, "SUCCESSOR_BUILD_FREEZE_LINK_MISMATCH")
    _verify_reuse_provenance(new_build, old_build_sha)
    for receipt_field, build_field in (
        ("bootstrap_sha256", "bootstrap_sha256"),
        ("telemetry_extension_sha256", "extension_sha256"),
        ("launcher_sha256", "launcher_sha256"),
        ("worker_package_sha256", "package_sha256"),
        ("telemetry_layer_sha256", "telemetry_layer_sha256"),
    ):
        _need(parent.get(receipt_field) == old_build.get(build_field),
              "PARENT_RECEIPT_NATIVE_HASH_MISMATCH:" + receipt_field)
    _need(new_freeze_sha != old_freeze_sha, "SUCCESSOR_FREEZE_NOT_NEW")
    old_rows, new_rows = _freeze_rows(old_freeze), _freeze_rows(new_freeze)
    old_source_identity_sha = _source_identity_sha(old_freeze, old_rows)
    new_source_identity_sha = _source_identity_sha(new_freeze, new_rows)
    _need(old_build.get("verified_source_identity_sha256") == old_source_identity_sha,
          "PARENT_VERIFIED_SOURCE_IDENTITY_MISMATCH")
    _need(new_build.get("verified_source_identity_sha256") == new_source_identity_sha,
          "SUCCESSOR_VERIFIED_SOURCE_IDENTITY_MISMATCH")
    parent_source_verification = _verify_frozen_source_bytes(root, old_rows, archived=True)
    successor_source_verification = _verify_frozen_source_bytes(root, new_rows, archived=False)
    changes = _source_diff(old_rows, new_rows)
    _verify_allowlisted_files(root, old_rows, new_rows)

    # Every runtime configuration/input map remains byte-identical. This
    # includes SQL and any newly added config file, not a caller-selected list.
    old_config = {p: _row_signature(r) for p, r in old_rows.items() if p.startswith("config/")}
    new_config = {p: _row_signature(r) for p, r in new_rows.items() if p.startswith("config/")}
    _need(old_config == new_config, "CONFIG_OR_INPUT_MAP_CHANGED")
    old_cargo = {p: _row_signature(r) for p, r in old_rows.items()
                 if p == "Cargo.lock" or p.endswith("/Cargo.lock") or p.endswith("/Cargo.toml")
                 or p in ("rust-toolchain", "rust-toolchain.toml", ".cargo/config", ".cargo/config.toml")}
    new_cargo = {p: _row_signature(r) for p, r in new_rows.items()
                 if p == "Cargo.lock" or p.endswith("/Cargo.lock") or p.endswith("/Cargo.toml")
                 or p in ("rust-toolchain", "rust-toolchain.toml", ".cargo/config", ".cargo/config.toml")}
    _need(old_cargo == new_cargo, "CARGO_OR_TOOLCHAIN_INPUT_CHANGED")

    # Verify current critical config and Cargo bytes against the successor
    # freeze, and old versions against their content-addressed frozen objects.
    critical = sorted(set(old_config) | set(old_cargo))
    for path in critical:
        old_row, new_row = old_rows.get(path), new_rows.get(path)
        _need(old_row is not None and new_row is not None, "CRITICAL_INPUT_PATHSET_CHANGED:" + path)
        old_obj = old_row.get("archived_path")
        _need(isinstance(old_obj, str), "PARENT_CONTENT_OBJECT_MISSING:" + path)
        old_digest, old_size = _digest_file(root, old_obj)
        _need(old_digest == old_row["sha256"] and old_size == old_row["bytes"],
              "PARENT_CONTENT_OBJECT_MISMATCH:" + path)
        current_digest, current_size = _digest_file(root, path)
        _need(current_digest == new_row["sha256"] and current_size == new_row["bytes"],
              "SUCCESSOR_CRITICAL_INPUT_MISMATCH:" + path)

    _need(_normalize_build(old_build, old_freeze_sha, new_freeze_sha)
          == _normalize_build(new_build, old_freeze_sha, new_freeze_sha),
          "NON_SOURCE_BUILD_SETTING_CHANGED")
    old_identity = _native_identity(root, old_build, old_freeze_sha)
    new_identity = _native_identity(root, new_build, new_freeze_sha)
    _need(_native_equal(old_identity, new_identity), "NATIVE_RUNTIME_ARTIFACT_OR_PROFILE_CHANGED")
    _need(old_identity["architecture"] == "x86_64", "NATIVE_ARCHITECTURE_NOT_X86_64")
    _need(old_identity["remote_trace_memory_identity"] == EXPECTED_MEMORY_IDENTITY,
          "NATIVE_MEMORY_IDENTITY_CHANGED")
    _need(old_identity["launcher_rlimit_as_bytes"] == 40 * 1024 * 1024,
          "NATIVE_LAUNCHER_LIMIT_CHANGED")
    _need(old_identity["extension_payload_install_path"] == EXPECTED_INSTALL_PATH,
          "NATIVE_INSTALL_PATH_CHANGED")
    _need(old_identity["bootstrap_build_profile"] == EXPECTED_BOOTSTRAP_PROFILE,
          "BOOTSTRAP_PROFILE_CHANGED")
    _need(old_identity["extension_build_profile"] == EXPECTED_EXTENSION_PROFILE,
          "EXTENSION_PROFILE_CHANGED")
    _need(old_identity["extension_profile_override"] == EXPECTED_EXTENSION_OVERRIDE,
          "EXTENSION_PROFILE_OVERRIDE_CHANGED")

    source_diff_sha = _canonical_sha(changes)
    native_equality_sha = _canonical_sha({
        "parent_receipt_sha256": parent_sha,
        "parent_native_identity": old_identity,
        "successor_native_identity": new_identity,
        "equal": _native_equal(old_identity, new_identity),
    })
    return {
        "schema": SCHEMA,
        "status": "PRECHECK_ONLY_NOT_APPROVED",
        "parent_receipt_sha256": parent_sha,
        "parent_asset_copy_manifest_sha256": asset_copies_sha,
        "parent_source_freeze_sha256": old_freeze_sha,
        "parent_build_manifest_sha256": old_build_sha,
        "successor_source_freeze_sha256": new_freeze_sha,
        "successor_build_manifest_sha256": new_build_sha,
        "parent_verified_source_identity_sha256": old_source_identity_sha,
        "successor_verified_source_identity_sha256": new_source_identity_sha,
        "source_diff": changes,
        "source_diff_sha256": source_diff_sha,
        "parent_source_byte_verification": parent_source_verification,
        "successor_source_byte_verification": successor_source_verification,
        "native_equality_sha256": native_equality_sha,
        "parent_native_identity": old_identity,
        "successor_native_identity": new_identity,
        "local_native_evidence_reused": True,
        "fresh_native_measurement": False,
        "campaign_admission": False,
    }


def verify(root: Path) -> dict:
    root = _root(root)
    report = inspect(root)
    review, review_sha = _json(root, ROOT_REVIEW_PATH)
    _need(review.get("schema") == "local-native-controller-only-derivation-review-v2",
          "ROOT_REVIEW_SCHEMA_MISMATCH")
    _need(review.get("status") == "ROOT_APPROVED_CONTROLLER_ONLY_NATIVE_DERIVATION_V2",
          "ROOT_REVIEW_NOT_APPROVED")
    for field in (
        "parent_receipt_sha256", "parent_asset_copy_manifest_sha256", "parent_source_freeze_sha256",
        "parent_build_manifest_sha256", "successor_source_freeze_sha256",
        "successor_build_manifest_sha256", "parent_verified_source_identity_sha256",
        "successor_verified_source_identity_sha256", "source_diff_sha256",
        "parent_source_byte_verification", "successor_source_byte_verification",
        "native_equality_sha256",
    ):
        _need(review.get(field) == report[field], "ROOT_REVIEW_BINDING_MISMATCH:" + field)
    _need(review.get("source_diff") == report["source_diff"], "ROOT_REVIEW_DIFF_MISMATCH")
    _need(review.get("verifier_sha256") == _digest_file(root, "python/local_native_qualification_compatibility.py")[0],
          "ROOT_REVIEW_VERIFIER_MISMATCH")
    return {
        "schema": SCHEMA,
        "status": "COMPATIBLE_LOCAL_NATIVE_PARENT_NOT_CAMPAIGN_ADMISSION",
        "root_review_sha256": review_sha,
        "parent_receipt_sha256": report["parent_receipt_sha256"],
        "successor_source_freeze_sha256": report["successor_source_freeze_sha256"],
        "successor_build_manifest_sha256": report["successor_build_manifest_sha256"],
        "parent_verified_source_identity_sha256": report["parent_verified_source_identity_sha256"],
        "successor_verified_source_identity_sha256": report["successor_verified_source_identity_sha256"],
        "source_diff_sha256": report["source_diff_sha256"],
        "native_equality_sha256": report["native_equality_sha256"],
        "local_native_evidence_reused": True,
        "fresh_native_measurement": False,
        "campaign_admission": False,
        "deployment_or_readiness_claim": False,
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--inspect", action="store_true",
                        help="emit a non-approval review payload only")
    args = parser.parse_args(argv)
    root = Path(__file__).resolve().parents[1]
    try:
        result = inspect(root) if args.inspect else verify(root)
    except (CompatibilityError, OSError) as exc:
        print(json.dumps({"status": "REFUSED", "reason": str(exc)}, sort_keys=True))
        return 2
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
