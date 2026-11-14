"""Strict verifier for reusing the exact parent native tests for the auditor poll fix.

The verifier consumes a hash-pinned Q proof bundle as data. It never imports or
runs Q candidate code, Cargo, AWS, Lambda, or a campaign gate.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import stat
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath

PARENT_ACTION_ID = "349fd275a3764179a0e30133a9b5712b"
PARENT_IDENTITY_SHA256 = "193cb3ad0ce952e48007aeef9a6ba2ccf3a4424cd696a3fdb4e41844d08a2e2f"
PARENT_TERMINAL_SHA256 = "d20d0426d4394dc069d88cb2d23e8eb69a40f8310dfc0358d34e2a2e454f1509"
PARENT_LOCAL_CHECKS_SHA256 = "2f30cb0d62a6eaa798742696a02749a4f7d4e9ce25b06396e8d2732a1592cf91"
PARENT_FREEZE_SHA256 = "0c8d59f8ff51bbe1f7bf0130a174719c783aa477b7ab325dc3457d1da67e0fd0"
PARENT_FREEZE_BYTES = 15152267
PARENT_BUILD_SHA256 = "3ad413921124994af6bd093b10af533f9381ee65afbf62d3a1c88a8ea5a92d57"
PARENT_BUILD_BYTES = 12433
PROOF_MANIFEST_SHA256 = "7cb3862bcef1bff6023ca0d45b4597b2b277e5bc5a315c33fc33694eafc2eee0"
PROOF_MANIFEST_BYTES = 9220
PROOF_RELATIVE = "Q/auditor-read-poll-transport-v1/native-parent-refresh-v2"
SOURCE_PINS_RELATIVE = "Q/artifact-body-read-transport-v1/native-reuse-extension-v1/source-pins.json"
SOURCE_EXTENSION_RELATIVE = "Q/artifact-body-read-transport-v1/native-reuse-extension-v1/source-extension.json"
SOURCE_EXTENSION_BYTES = 1451
SOURCE_EXTENSION_SHA256 = "f40385ddef6434608a12957e63cb725994a495f5e24860d3e28beeb4650046c7"
SOURCE_PIN_REFRESH_RELATIVE = "Q/auditor-read-poll-transport-v1/source-pin-refresh-v1.json"
SOURCE_PIN_REFRESH_SHA256 = "260416a64020fabd8fc6a4833135446c6c701ce7a0817bf118915711ee4c2836"
SOURCE_PIN_REFRESH_BYTES = 1164
HISTORICAL_VIEW_REFRESH_RELATIVE = "Q/auditor-read-poll-transport-v1/historical-view-source-refresh-v1.json"
HISTORICAL_VIEW_REFRESH_SHA256 = "6c7fb9e59f336584ab2878f5a753498ed4088efa0c07ff3aa657f20906e74e08"
HISTORICAL_VIEW_REFRESH_BYTES = 553
SOURCE_PINS_DRAFT_STATUS = "DRAFT_SOURCE_PINS_NOT_APPROVED"
SOURCE_PINS_APPROVED_STATUS = "ROOT_REVIEWED_NATIVE_PARENT_REUSE_SOURCE_PINS"
MAX_FILE_BYTES = 32 * 1024 * 1024
MAX_SOURCE_ROW_BYTES = 2 * 1024 * 1024 * 1024
MAX_SOURCE_TOTAL_BYTES = 2 * 1024 * 1024 * 1024
FLOOR_BYTES = 51_539_607_552
FLOOR_MARGIN_BYTES = 64 * 1024 * 1024
DIR_FLAGS = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0)
READ_FLAGS = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)

# These are the six audited source changes, all pre-existing paths in the parent.
BASE_SOURCE_ROWS = {
    "python/archive_auditor_session.py": (95029, "65f31783bb203b5453b29fc58e6a0e7d159fb0425244ed1db37eb74a1827c8fc"),
    "tests/test_archive_auditor_session.py": (51735, "6b11fd10913057e65bf77dd4c24e45f360ae77674edd9ff59e41642f2c79a213"),
    "python/current_generation_archive_auditor_policy.json": (2967, "e5a4b0c0d7a0b65a19523a61ea988c16bb67f996fcb3f1e9184b02c0373ad65f"),
    "python/current_generation_archive_auditor.py": (41801, "0d034d04af2859661ee19c3b7707d6174e2954dfdde43638e42444d7b8993289"),
    "python/campaign.py": (148792, "040a386be782e477b737a7a22823f39ffafaf67377b2197508e8161c3c5db5bf"),
    "python/allocation_runtime_continuity.py": (10434, "94bdc8ee79221fb37f48a0ad7fd46f19905126e2f5d13f0c13105f099f7c0b8a"),
}
ADDITIONAL_SOURCE_PATHS = {
    "python/current_native_parent_reuse.py",
    "python/native_test_evidence_reuse.py",
    "tests/test_current_native_parent_reuse.py",
    "python/remote_archive.py",
    "python/forecast.py",
    "tests/test_artifact_read_retry.py",
    "tests/test_forecast_read_retry.py",
}
EXPECTED_ADDED_PATHS = {"python/current_native_parent_reuse.py", "tests/test_current_native_parent_reuse.py",
                        "tests/test_artifact_read_retry.py", "tests/test_forecast_read_retry.py"}
EXTENSION_PATHS = {"python/remote_archive.py", "python/forecast.py",
                   "tests/test_artifact_read_retry.py", "tests/test_forecast_read_retry.py"}
EXTRACTION_STEPS = {
    "rust-tests": ["cargo", "test", "--offline", "--locked", "--workspace", "--features", "lambda", "-j", "4"],
    "telemetry-fixed-heap-tests": ["cargo", "test", "--offline", "--locked", "--manifest-path", "crates/telemetry-fixed-heap/Cargo.toml"],
    "telemetry-shared-ring-tests": ["cargo", "test", "--offline", "--locked", "--manifest-path", "crates/telemetry-shared-ring/Cargo.toml"],
    "recorder-tests": ["cargo", "test", "--offline", "--locked", "--manifest-path", "crates/granular-trace/Cargo.toml"],
}
RESULT_RE = re.compile(rb"test result: ok\. (\d+) passed; 0 failed(?:;[^\n]*)?")


class ReuseEvidenceError(ValueError):
    pass


def _need(value: bool, code: str) -> None:
    if not value:
        raise ReuseEvidenceError(code)


def _sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _safe_rel(rel: str) -> PurePosixPath:
    p = PurePosixPath(rel)
    _need(isinstance(rel, str) and not p.is_absolute() and p.as_posix() == rel
          and bool(p.parts) and all(part not in ("", ".", "..") for part in p.parts), "PATH_NOT_CANONICAL:" + str(rel))
    return p


def _open_dir(root: Path, rel: str = "") -> int:
    """Open every directory component with dirfd and O_NOFOLLOW; close on all failures."""
    fd = os.open(root, DIR_FLAGS)
    try:
        if rel:
            parts = _safe_rel(rel).parts
            for part in parts:
                child = os.open(part, DIR_FLAGS, dir_fd=fd)
                os.close(fd)
                fd = child
        return fd
    except BaseException:
        os.close(fd)
        raise


def _open_file(root: Path, rel: str, flags: int = READ_FLAGS, mode: int = 0o600) -> int:
    parts = _safe_rel(rel).parts
    parent_fd = _open_dir(root, "/".join(parts[:-1]))
    try:
        return os.open(parts[-1], flags | getattr(os, "O_NOFOLLOW", 0), mode, dir_fd=parent_fd)
    finally:
        os.close(parent_fd)


def _read(root: Path, rel: str, expected: tuple[int, str] | None = None,
          cap: int = MAX_FILE_BYTES) -> bytes:
    fd = _open_file(root, rel)
    try:
        before = os.fstat(fd)
        _need(stat.S_ISREG(before.st_mode) and before.st_size <= cap, "INPUT_TYPE_OR_SIZE:" + rel)
        digest, chunks, total = hashlib.sha256(), [], 0
        while True:
            block = os.read(fd, 1024 * 1024)
            if not block:
                break
            total += len(block)
            _need(total <= cap, "INPUT_GROWTH_LIMIT:" + rel)
            digest.update(block)
            chunks.append(block)
        after = os.fstat(fd)
        _need((before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns, before.st_ctime_ns)
              == (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns, after.st_ctime_ns),
              "INPUT_CHANGED_DURING_READ:" + rel)
        if expected is not None:
            _need((total, digest.hexdigest()) == expected, "INPUT_HASH_OR_SIZE:" + rel)
        return b"".join(chunks)
    finally:
        os.close(fd)


def _hash_file(root: Path, rel: str, expected_size: int, expected_sha: str,
               cap: int = MAX_SOURCE_ROW_BYTES, expected_mode: int | None = None) -> dict:
    _need(type(expected_size) is int and 0 <= expected_size <= cap, "FILE_SIZE_BOUND:" + rel)
    fd = _open_file(root, rel)
    try:
        before = os.fstat(fd)
        _need(stat.S_ISREG(before.st_mode) and before.st_size == expected_size, "FILE_TYPE_OR_SIZE:" + rel)
        if expected_mode is not None:
            _need(type(expected_mode) is int and 0 <= expected_mode <= 0o777
                  and stat.S_IMODE(before.st_mode) == expected_mode, "FILE_MODE:" + rel)
        digest, total = hashlib.sha256(), 0
        while True:
            block = os.read(fd, 1024 * 1024)
            if not block:
                break
            total += len(block)
            _need(total <= cap and total <= expected_size, "FILE_GROWTH_LIMIT:" + rel)
            digest.update(block)
        after = os.fstat(fd)
        _need((before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns, before.st_ctime_ns)
              == (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns, after.st_ctime_ns),
              "FILE_CHANGED_DURING_HASH:" + rel)
        actual = digest.hexdigest()
        _need(total == expected_size and actual == expected_sha, "FILE_HASH:" + rel)
        return {"bytes": total, "sha256": actual}
    finally:
        os.close(fd)


def _json(raw: bytes, label: str):
    try:
        return json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ReuseEvidenceError("INVALID_JSON:" + label) from exc


def _identity_rows(identity: dict, *, max_rows: int = 100_000) -> dict[str, tuple[int, str]]:
    _need(isinstance(identity, dict) and identity.get("schema_version") == 3, "IDENTITY_SCHEMA")
    rows = identity.get("artifacts")
    _need(isinstance(rows, list) and 0 < len(rows) <= max_rows, "IDENTITY_ROWS")
    result = {}
    for row in rows:
        _need(isinstance(row, dict) and set(row) == {"path", "bytes", "sha256"}, "IDENTITY_ROW_SHAPE")
        path, size, digest = row["path"], row["bytes"], row["sha256"]
        _safe_rel(path)
        _need(path not in result and type(size) is int and 0 <= size <= MAX_SOURCE_ROW_BYTES
              and isinstance(digest, str) and re.fullmatch(r"[0-9a-f]{64}", digest), "IDENTITY_ROW_VALUE")
        result[path] = (size, digest)
    return result


def validate_source_delta(parent_identity: dict, current_identity: dict,
                          additional_pins: dict[str, tuple[int, str]]) -> dict:
    """Pure exact-set guard; additional paths must be externally pinned."""
    old, new = _identity_rows(parent_identity), _identity_rows(current_identity)
    _need(set(additional_pins) == ADDITIONAL_SOURCE_PATHS, "ADDITIONAL_PIN_SET")
    _need(old.keys() <= new.keys(), "SOURCE_PATH_REMOVED")
    _need(new.keys() - old.keys() == EXPECTED_ADDED_PATHS,
          "SOURCE_PATH_ADDITION_SET")
    expected_changed = set(BASE_SOURCE_ROWS) | ADDITIONAL_SOURCE_PATHS
    changed = {path for path in old.keys() & new.keys() if old[path] != new[path]}
    changed |= set(new.keys() - old.keys())
    _need(changed == expected_changed, "SOURCE_DELTA_SET:" + ",".join(sorted(changed)))
    for path, expected in BASE_SOURCE_ROWS.items():
        _need(new.get(path) == expected, "BASE_REPAIR_SOURCE_PIN:" + path)
    for path, expected in additional_pins.items():
        _need(new.get(path) == expected, "ADDITIONAL_SOURCE_PIN:" + path)
    return {"changed_paths": sorted(changed), "artifact_count": len(new),
            "parent_artifact_count": len(old), "native_and_cargo_sources_unchanged": True}


def validate_source_extension(data, parent_identity, current_identity):
    """Validate the four exact reviewed extension rows against both identities."""
    _need(isinstance(data, dict) and set(data) == {"schema_version", "status", "reviewed_by", "reviewed_utc", "parent_identity_sha256", "base_proof_manifest_sha256", "source_rows"}, "EXTENSION_SCHEMA")
    _need(type(data["schema_version"]) is int and data["schema_version"] == 1 and data["status"] == "ROOT_REVIEWED_OBJECT_READ_SOURCE_EXTENSION" and data["parent_identity_sha256"] == PARENT_IDENTITY_SHA256 and data["base_proof_manifest_sha256"] == PROOF_MANIFEST_SHA256, "EXTENSION_PARENT_BINDING")
    try:
        reviewed_dt = datetime.fromisoformat(data["reviewed_utc"]) if isinstance(data["reviewed_utc"], str) else None
    except ValueError:
        reviewed_dt = None
    _need(isinstance(data["reviewed_by"], str) and data["reviewed_by"].strip()
          and reviewed_dt is not None and reviewed_dt.utcoffset() == timezone.utc.utcoffset(None), "EXTENSION_REVIEW")
    rows = data["source_rows"]
    _need(isinstance(rows, list) and len(rows) == 4, "EXTENSION_ROWS")
    old, new = _identity_rows(parent_identity), _identity_rows(current_identity)
    observed = set()
    for row in rows:
        _need(isinstance(row, dict) and set(row) == {"path", "parent_bytes", "parent_sha256", "current_bytes", "current_sha256"}, "EXTENSION_ROW_SHAPE")
        path = row["path"]
        _need(isinstance(path, str) and path in EXTENSION_PATHS and path not in observed, "EXTENSION_PATH")
        observed.add(path)
        before = None if row["parent_bytes"] is None and row["parent_sha256"] is None else (row["parent_bytes"], row["parent_sha256"])
        _need(old.get(path) == before, "EXTENSION_OLD_PIN:" + path)
        _need(new.get(path) == (row["current_bytes"], row["current_sha256"]), "EXTENSION_NEW_PIN:" + path)
    _need(observed == EXTENSION_PATHS, "EXTENSION_PATH_SET")


def _source_pins(root: Path) -> tuple[dict[str, tuple[int, str]], str]:
    rel = SOURCE_PINS_RELATIVE
    raw = _read(root, rel, cap=64 * 1024)
    pins = _json(raw, "source pins")
    _need(set(pins) == {"schema_version", "status", "proof_manifest_sha256", "reviewed_by",
                        "reviewed_utc", "review_receipt_sha256", "additional_source_files"},
          "SOURCE_PIN_SCHEMA_FIELDS")
    _need(pins.get("schema_version") == 1 and pins.get("proof_manifest_sha256") == PROOF_MANIFEST_SHA256,
          "SOURCE_PIN_MANIFEST_BINDING")
    _need(pins.get("status") == SOURCE_PINS_APPROVED_STATUS, "SOURCE_PIN_REVIEW_REQUIRED")
    reviewed_utc = pins.get("reviewed_utc")
    try:
        reviewed_dt = datetime.fromisoformat(reviewed_utc) if isinstance(reviewed_utc, str) else None
    except ValueError:
        reviewed_dt = None
    _need(isinstance(pins.get("reviewed_by"), str) and pins["reviewed_by"].strip()
          and reviewed_dt is not None and reviewed_dt.utcoffset() == timezone.utc.utcoffset(None)
          and isinstance(pins.get("review_receipt_sha256"), str)
          and re.fullmatch(r"[0-9a-f]{64}", pins["review_receipt_sha256"]), "SOURCE_PIN_REVIEW_RECEIPT")
    rows = pins.get("additional_source_files")
    _need(isinstance(rows, list) and len(rows) == len(ADDITIONAL_SOURCE_PATHS), "SOURCE_PIN_ROWS")
    result = {}
    for row in rows:
        _need(isinstance(row, dict) and set(row) == {"path", "bytes", "sha256"}, "SOURCE_PIN_ROW_SHAPE")
        path, size, digest = row["path"], row["bytes"], row["sha256"]
        _need(path in ADDITIONAL_SOURCE_PATHS and path not in result, "SOURCE_PIN_PATH")
        _need(type(size) is int and size >= 0 and isinstance(digest, str)
              and re.fullmatch(r"[0-9a-f]{64}", digest), "SOURCE_PIN_VALUE")
        result[path] = (size, digest)
    _need(set(result) == ADDITIONAL_SOURCE_PATHS, "SOURCE_PIN_COVERAGE")
    return result, _sha(raw)


def _member_map(manifest: dict) -> dict[str, tuple[int, str]]:
    rows = manifest.get("bundle_members")
    _need(isinstance(rows, list) and len(rows) == 21, "PROOF_MEMBER_COUNT")
    result = {}
    for row in rows:
        _need(isinstance(row, dict) and set(row) == {"path", "bytes", "sha256", "source_path"}, "PROOF_MEMBER_ROW")
        path, size, digest = row["path"], row["bytes"], row["sha256"]
        _safe_rel(path)
        _need(path not in result and path.startswith(("parent-action/", "reference-snapshots/")), "PROOF_MEMBER_PATH")
        _need(type(size) is int and 0 <= size <= MAX_FILE_BYTES
              and isinstance(digest, str) and re.fullmatch(r"[0-9a-f]{64}", digest), "PROOF_MEMBER_VALUE")
        result[path] = (size, digest)
    expected_names = {
        "parent-action/terminal.json", "parent-action/verified-source-identity.json", "parent-action/local-checks.json",
        "reference-snapshots/freeze.json", "reference-snapshots/build-manifest.json",
    }
    for step in EXTRACTION_STEPS:
        expected_names.update({f"parent-action/{step}-started.json", f"parent-action/{step}-exit.json",
                               f"parent-action/{step}.stdout.log", f"parent-action/{step}.stderr.log"})
    _need(set(result) == expected_names, "PROOF_MEMBER_SET")
    return result


def _audit_tree(root: Path, members: dict[str, tuple[int, str]]) -> None:
    expected_dirs = {"parent-action", "reference-snapshots"}
    rootfd = _open_dir(root, PROOF_RELATIVE + "/bundle")
    files, dirs = set(), set()
    def descend(fd: int, prefix: str = "") -> None:
        for name in os.listdir(fd):
            _need(name not in (".", "..") and "/" not in name, "BUNDLE_ENTRY")
            rel = f"{prefix}/{name}" if prefix else name
            info = os.stat(name, dir_fd=fd, follow_symlinks=False)
            if stat.S_ISDIR(info.st_mode):
                dirs.add(rel)
                child = os.open(name, DIR_FLAGS, dir_fd=fd)
                try:
                    descend(child, rel)
                finally:
                    os.close(child)
            elif stat.S_ISREG(info.st_mode):
                files.add(rel)
            else:
                raise ReuseEvidenceError("BUNDLE_NONREGULAR:" + rel)
    try:
        descend(rootfd)
    finally:
        os.close(rootfd)
    _need(files == set(members) and dirs == expected_dirs, "BUNDLE_TREE_MISMATCH")


def _verify_parent_and_current_bytes(root: Path, freeze: dict, parent_identity: dict,
                                     current_identity: dict,
                                     additional_pins: dict[str, tuple[int, str]]) -> dict:
    freeze_rows = freeze.get("artifacts")
    _need(isinstance(freeze_rows, list) and len(freeze_rows) == 46027, "PARENT_FREEZE_ROWS")
    old = _identity_rows(parent_identity)
    new = _identity_rows(current_identity)
    normalized, archived_rows, current_rows = {}, [], []
    parent_total = current_total = 0
    _need(len(new) <= 100_000 and set(old) <= set(new), "CURRENT_SOURCE_SET")
    for row in freeze_rows:
        _need(isinstance(row, dict), "FREEZE_ROW_SHAPE")
        path, size, digest = row.get("path"), row.get("bytes"), row.get("sha256")
        _safe_rel(path)
        _need(path not in normalized and type(size) is int and 0 <= size <= MAX_SOURCE_ROW_BYTES
              and isinstance(digest, str) and re.fullmatch(r"[0-9a-f]{64}", digest), "FREEZE_ROW_VALUE")
        normalized[path] = (size, digest)
        cas_path = row.get("archived_path")
        _need(cas_path == "evidence/source/objects/" + digest, "FREEZE_CAS_BINDING:" + path)
        archive = _hash_file(root, cas_path, size, digest, expected_mode=row.get("mode"))
        archived_rows.append({"path": path, **archive})
        parent_total += size
        _need(parent_total <= MAX_SOURCE_TOTAL_BYTES, "PARENT_SOURCE_TOTAL_LIMIT")
        current_row = new.get(path)
        _need(current_row is not None, "CURRENT_SOURCE_ROW_MISSING:" + path)
        live = _hash_file(root, path, current_row[0], current_row[1], expected_mode=row.get("mode"))
        current_rows.append({"path": path, **live})
        current_total += current_row[0]
        _need(current_total <= MAX_SOURCE_TOTAL_BYTES, "CURRENT_SOURCE_TOTAL_LIMIT")
    _need(old == normalized, "PARENT_IDENTITY_FREEZE_MISMATCH")
    _need(set(normalized) <= set(new), "CURRENT_SOURCE_PATHS_MISSING")
    added_rows = _audit_added_source_bytes(root, new, set(normalized), additional_pins)
    current_rows.extend(added_rows)
    current_total += sum(row["bytes"] for row in added_rows)
    _need(current_total <= MAX_SOURCE_TOTAL_BYTES, "CURRENT_SOURCE_TOTAL_LIMIT")
    _need(len(current_rows) == len(new), "CURRENT_SOURCE_AUDIT_ROW_COUNT")
    return {
        "parent_archived_source_byte_audit": {
            "row_count": len(archived_rows), "total_bytes": parent_total,
            "rows_sha256": _sha(json.dumps(archived_rows, sort_keys=True, separators=(",", ":")).encode()),
            "verified_from": "CONTENT_ADDRESSED_PARENT_FREEZE_OBJECTS",
        },
        "current_source_byte_audit": {
            "row_count": len(current_rows), "total_bytes": current_total,
            "rows_sha256": _sha(json.dumps(current_rows, sort_keys=True, separators=(",", ":")).encode()),
            "verified_from": "CURRENT_CHECKOUT_SOURCE_FILES",
        },
    }


def _audit_added_source_bytes(root: Path, current_rows: dict[str, tuple[int, str]],
                              parent_paths: set[str],
                              additional_pins: dict[str, tuple[int, str]]) -> list[dict]:
    """Hash new-only source paths too; identity metadata alone is not byte proof."""
    added = set(current_rows) - parent_paths
    expected_added = EXPECTED_ADDED_PATHS
    _need(added == expected_added, "CURRENT_ADDED_SOURCE_SET")
    observed = []
    for path in sorted(added):
        pin = additional_pins.get(path)
        _need(pin is not None and current_rows.get(path) == pin, "CURRENT_ADDED_SOURCE_PIN:" + path)
        digest = _hash_file(root, path, pin[0], pin[1])
        observed.append({"path": path, **digest})
    return observed


def _verify_native_artifacts(root: Path, build: dict) -> dict:
    _need(build.get("source_freeze_sha256") == PARENT_FREEZE_SHA256
          and build.get("verified_source_identity_sha256") == PARENT_IDENTITY_SHA256
          and build.get("architecture") == "x86_64"
          and build.get("build_mode") == "ADOPTED_VERIFIED_HOSTED_NATIVE_ARTIFACTS"
          and build.get("campaign_admission") is False, "BUILD_IDENTITY")
    artdir = PurePosixPath(build.get("lambda_dir", ""))
    _need(not artdir.is_absolute() and all(p not in ("", ".", "..") for p in artdir.parts), "BUILD_ARTIFACT_DIR")
    specs = {
        "bootstrap": (artdir.as_posix() + "/bootstrap/bootstrap", "52069d3bb97e1eaca3722fbbcf03eac34f348957a03b76ac2199fa6c20807ccf"),
        "extension": (artdir.as_posix() + "/telemetry-extension/bootstrap", "180feaee2d1a6281c99b9fc7b3c1fb70f69eba0ae54220e0c84d263548703430"),
        "launcher": (artdir.parent.as_posix() + "/telemetry-limit-launcher", "171b69ce291245c2585ee45546f4e2e77bdbced1dd27a58ad0c16190d269989b"),
        "worker_package": (build.get("worker_package_path"), "abb21034d154c6129e7dd73bfd63cc4e29f4f91759c0ac7245ac3daa375d1aad"),
        "telemetry_layer": (build.get("telemetry_layer_path"), "eba0ae73fd2ec7a82d466fab5e705ae3e3a6ec94d5fdda2e679349fffe00224a"),
    }
    manifest_fields = {"bootstrap": "bootstrap_sha256", "extension": "extension_sha256", "launcher": "launcher_sha256",
                       "worker_package": "package_sha256", "telemetry_layer": "telemetry_layer_sha256"}
    result = {}
    for label, (path, expected) in specs.items():
        _need(isinstance(path, str) and build.get(manifest_fields[label]) == expected, "BUILD_NATIVE_HASH:" + label)
        digest = _hash_file(root, path, _file_size_from_stat(root, path), expected, cap=128 * 1024 * 1024)
        result[label] = {"path": path, **digest}
    return result


def _file_size_from_stat(root: Path, rel: str) -> int:
    # Open securely to obtain a bounded size; _hash_file reopens and checks it.
    fd = _open_file(root, rel)
    try:
        info = os.fstat(fd)
        _need(stat.S_ISREG(info.st_mode) and 0 <= info.st_size <= 128 * 1024 * 1024, "NATIVE_FILE_SIZE:" + rel)
        return info.st_size
    finally:
        os.close(fd)


def _validate_steps(root: Path, manifest: dict, member_hashes: dict[str, tuple[int, str]],
                    terminal: dict) -> list[dict]:
    step_meta = manifest.get("parent_native_step_evidence")
    _need(isinstance(step_meta, list) and len(step_meta) == 4, "STEP_PROOF_COUNT")
    by_name = {row.get("step"): row for row in step_meta if isinstance(row, dict)}
    _need(set(by_name) == set(EXTRACTION_STEPS), "STEP_PROOF_SET")
    total = 0
    previous_end = terminal.get("started_utc_ns")
    _need(type(previous_end) is int and type(terminal.get("completed_utc_ns")) is int,
          "PARENT_TERMINAL_TIME_FIELDS")
    for step, argv in EXTRACTION_STEPS.items():
        start_rel = f"parent-action/{step}-started.json"
        exit_rel = f"parent-action/{step}-exit.json"
        stdout_rel = f"parent-action/{step}.stdout.log"
        stderr_rel = f"parent-action/{step}.stderr.log"
        start = _json(_read(root, PROOF_RELATIVE + "/bundle/" + start_rel, member_hashes[start_rel]), step + ".started")
        exit_row = _json(_read(root, PROOF_RELATIVE + "/bundle/" + exit_rel, member_hashes[exit_rel]), step + ".exit")
        stdout = _read(root, PROOF_RELATIVE + "/bundle/" + stdout_rel, member_hashes[stdout_rel])
        stderr = _read(root, PROOF_RELATIVE + "/bundle/" + stderr_rel, member_hashes[stderr_rel])
        _need(start.get("status") == "STARTED" and start.get("argv") == argv
              and exit_row.get("argv") == argv and exit_row.get("exit_code") == 0, "STEP_STATUS:" + step)
        start_ns, end_ns = start.get("started_utc_ns"), exit_row.get("completed_utc_ns")
        _need(type(start_ns) is int and type(end_ns) is int and previous_end <= start_ns <= end_ns
              <= terminal["completed_utc_ns"], "STEP_TIME_ORDER:" + step)
        previous_end = end_ns
        _need(exit_row.get("stdout_sha256") == member_hashes[stdout_rel][1]
              and exit_row.get("stderr_sha256") == member_hashes[stderr_rel][1], "STEP_LOG_BINDING:" + step)
        matches = [int(x) for x in RESULT_RE.findall(stdout + stderr)]
        _need(matches and not re.search(rb"test result: FAILED|test result: .+?; [1-9][0-9]* failed", stdout + stderr),
              "STEP_FAILED_OR_EMPTY:" + step)
        count = sum(matches)
        _need(by_name[step].get("exit_code") == 0 and by_name[step].get("fresh_execution") is True
              and by_name[step].get("passed_count_including_doc_tests") == count, "STEP_COUNT_BINDING:" + step)
        total += count
    _need(total == 490 and manifest.get("native_test_count_including_doc_tests") == 490
          and manifest.get("fresh_native_tests_in_this_action") is False, "NATIVE_TEST_TOTAL_OR_CLAIM")
    return step_meta


def _is_poll_case(current_identity: dict) -> bool:
    rows = current_identity.get("artifacts") if isinstance(current_identity, dict) else None
    if not isinstance(rows, list):
        return False
    return any(isinstance(row, dict) and row.get("path") == "python/archive_auditor_session.py"
               and row.get("sha256") == BASE_SOURCE_ROWS["python/archive_auditor_session.py"][1]
               for row in rows)


def _verify_source_refresh_receipts(root: Path) -> list[str]:
    policy_raw = _read(root, SOURCE_PIN_REFRESH_RELATIVE,
                       (SOURCE_PIN_REFRESH_BYTES, SOURCE_PIN_REFRESH_SHA256), cap=4096)
    policy = _json(policy_raw, "source pin refresh")
    _need(policy.get("status") == "EXACT_VALIDATOR_SOURCE_PIN_CHAIN_REFRESH_ONLY"
          and policy.get("updated_client_sha256") == BASE_SOURCE_ROWS["python/archive_auditor_session.py"][1]
          and policy.get("updated_policy_sha256") == BASE_SOURCE_ROWS["python/current_generation_archive_auditor_policy.json"][1]
          and policy.get("non_pin_python_ast_unchanged") is True
          and policy.get("all_other_policy_fields_unchanged") is True, "SOURCE_PIN_REFRESH_RECEIPT")
    historical_raw = _read(root, HISTORICAL_VIEW_REFRESH_RELATIVE,
                           (HISTORICAL_VIEW_REFRESH_BYTES, HISTORICAL_VIEW_REFRESH_SHA256), cap=4096)
    historical = _json(historical_raw, "historical source refresh")
    _need(historical.get("status") == "HISTORICAL_PARENT_VIEW_EXACT_ARCHIVED_SOURCE_MAPPING_REFRESH"
          and historical.get("before_sha256") == "ddd31375c3d43bf16fe697bf19bb087421627242a6b00e5a156e1a99bdfc85ef"
          and historical.get("after_sha256") == BASE_SOURCE_ROWS["python/allocation_runtime_continuity.py"][1]
          and historical.get("authoritative_parent_refs_changed") is False
          and historical.get("file_ref_equality_guard_unchanged") is True, "HISTORICAL_VIEW_REFRESH_RECEIPT")
    return [SOURCE_PIN_REFRESH_RELATIVE, HISTORICAL_VIEW_REFRESH_RELATIVE]


def verify(root: Path, current_identity: dict, output_path: Path | None = None) -> dict:
    """Validate the exact parent evidence for verify-local's reuse branch.

    The caller owns the before/after source identity check and output receipt. This
    verifier independently validates the supplied pre-test identity's exact delta
    and hashes every current and archived source row before returning.
    """
    root = Path(root).resolve(strict=True)
    if not _is_poll_case(current_identity):
        raise ReuseEvidenceError("CURRENT_PARENT_REUSE_CASE_MISMATCH")
    free = __import__("shutil").disk_usage(root).free
    _need(free >= FLOOR_BYTES + FLOOR_MARGIN_BYTES, "DISK_FLOOR:" + str(free))
    manifest_raw = _read(root, PROOF_RELATIVE + "/manifest.json", (PROOF_MANIFEST_BYTES, PROOF_MANIFEST_SHA256), cap=MAX_FILE_BYTES)
    manifest = _json(manifest_raw, "proof manifest")
    _need(manifest.get("schema_version") == 1 and manifest.get("status") == "STRICT_PARENT_NATIVE_TEST_BUNDLE_VERIFIED"
          and manifest.get("parent_action_id") == PARENT_ACTION_ID
          and manifest.get("parent_terminal_sha256") == PARENT_TERMINAL_SHA256
          and manifest.get("parent_identity_sha256") == PARENT_IDENTITY_SHA256
          and manifest.get("native_execution_claim") == "FRESH_IN_PARENT_ACTION_REUSED_FOR_THIS_PYTHON_ONLY_REPAIR"
          and manifest.get("fresh_native_tests_in_this_action") is False,
          "PROOF_MANIFEST_BINDING")
    safety = manifest.get("safety", {})
    _need(all(safety.get(key) is False for key in ("cargo_invoked", "aws_called", "lambda_invoked",
                                                   "campaign_gate_written", "reserve_accessed",
                                                   "source_or_native_artifacts_changed")),
          "PROOF_SAFETY_SCOPE")
    base_delta = manifest.get("source_compatibility", {}).get("exact_changed_paths")
    _need(base_delta == sorted(BASE_SOURCE_ROWS), "PROOF_BASE_SOURCE_DELTA")
    member_hashes = _member_map(manifest)
    _audit_tree(root, member_hashes)
    actual_members = []
    for rel, expected in sorted(member_hashes.items()):
        raw = _read(root, PROOF_RELATIVE + "/bundle/" + rel, expected)
        spec = next((item for item in manifest["bundle_members"] if item["path"] == rel), None)
        _need(spec is not None and spec["bytes"] == len(raw) and spec["sha256"] == _sha(raw), "BUNDLE_MEMBER_REF:" + rel)
        actual_members.append(spec)
    _need(actual_members == sorted(manifest["bundle_members"], key=lambda x: x["path"]), "BUNDLE_MEMBER_ORDER")

    parent_identity_raw = _read(root, PROOF_RELATIVE + "/bundle/parent-action/verified-source-identity.json",
                                member_hashes["parent-action/verified-source-identity.json"])
    parent_identity = _json(parent_identity_raw, "parent identity")
    _need(_sha(parent_identity_raw) == PARENT_IDENTITY_SHA256 and parent_identity.get("schema_version") == 3,
          "PARENT_IDENTITY_PIN")
    pins, source_pins_sha256 = _source_pins(root)
    source_refresh_refs = _verify_source_refresh_receipts(root)
    extension_raw = _read(root, SOURCE_EXTENSION_RELATIVE, (SOURCE_EXTENSION_BYTES, SOURCE_EXTENSION_SHA256), cap=64 * 1024)
    validate_source_extension(_json(extension_raw, "source extension"), parent_identity, current_identity)
    source_delta = validate_source_delta(parent_identity, current_identity, pins)
    freeze_raw = _read(root, PROOF_RELATIVE + "/bundle/reference-snapshots/freeze.json",
                       (PARENT_FREEZE_BYTES, PARENT_FREEZE_SHA256), cap=MAX_FILE_BYTES)
    build_raw = _read(root, PROOF_RELATIVE + "/bundle/reference-snapshots/build-manifest.json",
                      (PARENT_BUILD_BYTES, PARENT_BUILD_SHA256), cap=1024 * 1024)
    freeze, build = _json(freeze_raw, "parent freeze"), _json(build_raw, "parent build")
    _need(build.get("source_freeze_sha256") == PARENT_FREEZE_SHA256
          and build.get("verified_source_identity_sha256") == PARENT_IDENTITY_SHA256, "SNAPSHOT_BINDING")
    byte_audit = _verify_parent_and_current_bytes(root, freeze, parent_identity, current_identity, pins)
    native_hashes = _verify_native_artifacts(root, build)
    _need(manifest.get("native_build_identity", {}).get("native_artifacts") == native_hashes,
          "NATIVE_ARTIFACT_MANIFEST_BINDING")
    _need(manifest.get("native_build_identity", {}).get("source_freeze_sha256") == PARENT_FREEZE_SHA256
          and manifest.get("native_build_identity", {}).get("build_manifest_sha256") == PARENT_BUILD_SHA256
          and manifest.get("native_build_identity", {}).get("build_verified_source_identity_sha256") == PARENT_IDENTITY_SHA256,
          "NATIVE_PARENT_MANIFEST_BINDING")
    _need(manifest.get("source_compatibility", {}).get("parent_archived_source_byte_audit")
          == byte_audit["parent_archived_source_byte_audit"], "PARENT_SOURCE_AUDIT_MANIFEST_BINDING")

    terminal = _json(_read(root, PROOF_RELATIVE + "/bundle/parent-action/terminal.json",
                           member_hashes["parent-action/terminal.json"]), "parent terminal")
    _need(terminal.get("action_id") == PARENT_ACTION_ID and terminal.get("status") == "SUCCEEDED"
          and terminal.get("exit_code") == 0 and terminal.get("result", {}).get("status") == "VERIFIED_LOCAL_ONLY"
          and terminal.get("argv", [])[-1:] == ["verify-local"] and terminal.get("cwd") == str(root), "PARENT_TERMINAL")
    local_checks = _json(_read(root, PROOF_RELATIVE + "/bundle/parent-action/local-checks.json",
                               member_hashes["parent-action/local-checks.json"]), "parent local checks")
    _need(local_checks.get("status") == "LOCAL_TESTS_AND_REFERENCES_PRESENT"
          and local_checks.get("native_test_execution") == "FRESH_RUST_TESTS_EXECUTED", "PARENT_LOCAL_CHECKS")
    steps = _validate_steps(root, manifest, member_hashes, terminal)
    _need(source_delta["changed_paths"] == sorted(set(BASE_SOURCE_ROWS) | ADDITIONAL_SOURCE_PATHS),
          "FINAL_EXACT_SOURCE_SET")

    # campaign.verify_local snapshots source identity before running Python tests
    # and rejects the gate if it changes afterward. This return intentionally
    # reports reuse; it never labels native tests fresh in the current action.
    return {
        "schema": "native-test-reuse-v1",
        "status": "RUST_TESTS_REUSED_FROM_VERIFIED_PARENT_NOT_FRESH",
        "parent_action_id": PARENT_ACTION_ID,
        "parent_terminal_sha256": PARENT_TERMINAL_SHA256,
        "parent_source_identity_sha256": PARENT_IDENTITY_SHA256,
        "current_source_identity_sha256": hashlib.sha256(
            (json.dumps(current_identity, indent=2, sort_keys=True, allow_nan=False) + "\n").encode()).hexdigest(),
        "parent_source_byte_audit": byte_audit["parent_archived_source_byte_audit"],
        "current_source_byte_audit": byte_audit["current_source_byte_audit"],
        "parent_source_freeze_sha256": PARENT_FREEZE_SHA256,
        "parent_build_manifest_sha256": PARENT_BUILD_SHA256,
        "parent_proof_manifest_sha256": PROOF_MANIFEST_SHA256,
        "source_pins_sha256": source_pins_sha256,
        "native_hashes": native_hashes,
        "steps": steps,
        "fresh_native_tests_executed": False,
        "campaign_admission": False,
        "deployment_or_readiness_claim": False,
        "current_source_delta": source_delta,
        "artifact_paths": [
            PROOF_RELATIVE + "/manifest.json",
            SOURCE_PINS_RELATIVE,
            SOURCE_EXTENSION_RELATIVE,
            *source_refresh_refs,
            *[PROOF_RELATIVE + "/bundle/" + rel for rel in sorted(member_hashes)],
            *[row["path"] for row in native_hashes.values()],
        ],
    }
