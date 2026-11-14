"""Strict reuse of one immutable successful parent Rust-test bundle.

This module only authenticates local evidence and current source/native identity. It
never runs Cargo, queries AWS, issues a canonical gate, or claims fresh Rust tests.
"""
from __future__ import annotations

import gzip
import hashlib
import io
import json
import os
import re
import shutil
import stat
import tarfile
from pathlib import Path, PurePosixPath

PARENT_ACTION = "evidence/actions/0bae2434f593412eb0c8f083a42fe3b0"
PARENT_TERMINAL_SHA256 = "36c552d492ed819a31dfac204db23a3dd148e46e53aba0aeea87c08d7c7e14a7"
PARENT_IDENTITY_SHA256 = "e035d833b57bee1e271cca32be0dd96bd637a044d95f78049d9b000ce07665fa"
PARENT_FREEZE_SHA256 = "0f600b9cf95860030e78cbe7e6185b48375ae82c8960982322393a0e19f6c039"
PARENT_BUILD_SHA256 = "0e6407e2ea1166faad0e02eae50fda4177fc3460cc875f6a9ec7d57e12c01715"
PARENT_NATIVE_RECEIPT_SHA256 = "6cc1de6a7284ba9e64c437f29b2536fb9f2b955520f0d95674281381d4b14348"
PARENT_ASSET_COPY_SHA256 = "d215ed1f151c639f61caaa03c15595cc1a050835926e3e6d9cd083d02e2e8a96"
PARENT_GATE_COPY = "evidence/qualification/native-test-parent-proof-v1/parent-verify-local-gate.json"
PARENT_GATE_COPY_SHA256 = "bf0615c079784921de408fb8a2b4363984b277a01cc6c1feb3e72025c2626e50"
PARENT_MANIFEST = "evidence/qualification/native-test-parent-proof-v1/manifest-v1.json"
PARENT_MANIFEST_SHA256 = "36bafcdf0e32ec457e8bc33028c26bbdc106ddf6e969ceabe1ad3fd64864a7ef"
PARENT_ARCHIVE = "evidence/qualification/native-test-parent-proof-v1/native-test-parent-proof-v1.tar.gz"
PARENT_ARCHIVE_SHA256 = "570658d53424e57d1893f85f4f241f5d898fb0ada1ef0af0303c84328d4539b3"
PARENT_REMOTE_PROOF = "evidence/qualification/native-test-parent-proof-v1/archive-upload-v1.json"
PARENT_REMOTE_PROOF_SHA256 = "c824c389199dc56f4b98f13c6cb81f128eafbed844a0cb8ce6bcff3bf57c6a4d"
FLOOR_BYTES = 51_539_607_552
MARGIN_BYTES = 64 * 1024 * 1024
CHUNK = 1024 * 1024
STEP_EXPECTED = {
    "rust-tests": (["cargo", "test", "--offline", "--locked", "--workspace", "--features", "lambda", "-j", "4"],
        "79b93f7c49521b03e3fe9b985e3930b17afa94ac5de23ad38470e51971568f09",
        "31ea8121b8133d974e5f3fb87356897be3007f5e2759ead25b1472d3abf13522",
        "efccb2d570997ec5422984c591dc7d53ad8fa9fd808df0129f54851496aae82c",
        "8d07d202f83525c43235154f042c39eb978db8b88ce4dc292c608fa1a32b8871"),
    "recorder-tests": (["cargo", "test", "--offline", "--locked", "--manifest-path", "crates/granular-trace/Cargo.toml"],
        "c88fa7b592db7722d9a015e5b4cd005289ad56582e7cfb12e267b0adbdb57352",
        "7d8b7d0537aa7ace7fc83a62a553a6afa3e36690f335b05d188bcc70372b2cb9",
        "844054c3e0db5b2017b0c986e8dedc2dedefbc3b9606e555625d9ad29d85878a",
        "5bb71dbbdd78f9a56344130efd19d10c4143281eabbb019af17c81d00201d9e1"),
    "telemetry-fixed-heap-tests": (["cargo", "test", "--offline", "--locked", "--manifest-path", "crates/telemetry-fixed-heap/Cargo.toml"],
        "9656934366972fccbc8e6ef92fcff5893a61d82a747869a9b2107ecb1e63865d",
        "7af1e21477f3e79441da272512cf953cac212c0208e16fa7aa471f5e2cfe3310",
        "5a661d0ca866ce119d18a82bde4778635f6470a715448b5695c2a4a5e0124ebf",
        "437326d679f041d0cf28fcaf205cc9efc0f8f3f21bde71c7ee84e3d74c7dd97f"),
    "telemetry-shared-ring-tests": (["cargo", "test", "--offline", "--locked", "--manifest-path", "crates/telemetry-shared-ring/Cargo.toml"],
        "92a7df2d18459b31abc73953664d42b1d07bd6effaf14ff2503ecb4e6606a02f",
        "b0eb14e9001f0743d644119e265e16ee7db5f8cf6f30505a15d2834cb33f3386",
        "ace26495dd86f76fee87d61bc5d9cc57ca1ca2380112a6658a5f8e5e699113c2",
        "57d4684b573dbc40ee811475667ec8c6e2e2963eaefd8a457a63aa8edacbec3d"),
}
NATIVE = {
    "bootstrap": ("evidence/build/artifacts/0f600b9cf95860030e78cbe7e6185b48375ae82c8960982322393a0e19f6c039/lambda/bootstrap/bootstrap", "6d958f2a5d10b19ae850653b6e1381c52d714dfeadbddd5b3ac63d20a71f4bc3"),
    "helper": ("evidence/build/artifacts/0f600b9cf95860030e78cbe7e6185b48375ae82c8960982322393a0e19f6c039/lambda/telemetry-extension/bootstrap", "8fbd1ad2b3e62b2ce728d6b416e423027529eacc7b89f10786154b59305bd1e9"),
    "launcher": ("evidence/build/artifacts/0f600b9cf95860030e78cbe7e6185b48375ae82c8960982322393a0e19f6c039/telemetry-limit-launcher", "171b69ce291245c2585ee45546f4e2e77bdbced1dd27a58ad0c16190d269989b"),
    "worker_package": ("evidence/build/artifacts/0f600b9cf95860030e78cbe7e6185b48375ae82c8960982322393a0e19f6c039/worker.zip", "20a7d986c6f94d6704402bd7a7e91727300aa224d523934917f3137cac5c6b8c"),
    "telemetry_layer": ("evidence/build/artifacts/0f600b9cf95860030e78cbe7e6185b48375ae82c8960982322393a0e19f6c039/telemetry-layer.zip", "f9058d855509641c22fe3e85373b807c0f6520cc7addd6ef2ffe5f903b42bac8"),
}

class ReuseError(ValueError):
    pass

def need(ok, code):
    if not ok:
        raise ReuseError(code)

def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()

def _safe_path(root: Path, rel: str) -> Path:
    p = PurePosixPath(rel)
    need(not p.is_absolute() and p.as_posix() == rel and all(x not in ("", ".", "..") for x in p.parts), "PATH_NOT_CANONICAL")
    current = root
    for part in p.parts:
        current = current / part
        need(not current.is_symlink(), "PATH_SYMLINK:" + rel)
    need(current.is_file(), "PATH_MISSING:" + rel)
    return current

def _read(root: Path, rel: str, expected_sha: str, cap: int = 64 * 1024 * 1024) -> bytes:
    path = _safe_path(root, rel)
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
    try:
        before = os.fstat(fd)
        need(stat.S_ISREG(before.st_mode) and before.st_size <= cap, "INPUT_TYPE_OR_SIZE:" + rel)
        h, data, total = hashlib.sha256(), [], 0
        while True:
            b = os.read(fd, CHUNK)
            if not b:
                break
            data.append(b); h.update(b); total += len(b)
        after = os.fstat(fd)
        need((before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns, before.st_ctime_ns) ==
             (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns, after.st_ctime_ns), "INPUT_CHANGED:" + rel)
        need(h.hexdigest() == expected_sha, "INPUT_SHA:" + rel)
        return b"".join(data)
    finally:
        os.close(fd)

def require_digest(path: Path, expected_sha: str, expected_bytes: int | None = None) -> int:
    path = Path(path)
    h = hashlib.sha256()
    with path.open("rb") as stream:
        before = os.fstat(stream.fileno())
        need(stat.S_ISREG(before.st_mode), "ARTIFACT_NOT_REGULAR")
        total = 0
        while True:
            chunk = stream.read(CHUNK)
            if not chunk:
                break
            h.update(chunk)
            total += len(chunk)
        after = os.fstat(stream.fileno())
    need((before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns, before.st_ctime_ns) ==
         (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns, after.st_ctime_ns),
         "ARTIFACT_CHANGED_DURING_HASH")
    need(h.hexdigest() == expected_sha, "ARTIFACT_SHA_MISMATCH")
    need(expected_bytes is None or total == expected_bytes, "ARTIFACT_SIZE_MISMATCH")
    return total

def check_floor(root: Path) -> int:
    free = shutil.disk_usage(root).free
    need(free >= FLOOR_BYTES + MARGIN_BYTES, f"DISK_FLOOR:{free}")
    return free

def validate_step_bytes(step: str, started_raw: bytes, exit_raw: bytes, stdout: bytes, stderr: bytes) -> dict:
    need(step in STEP_EXPECTED, "UNKNOWN_STEP")
    argv, started_sha, exit_sha, stdout_sha, stderr_sha = STEP_EXPECTED[step]
    need(sha(started_raw) == started_sha and sha(exit_raw) == exit_sha and
         sha(stdout) == stdout_sha and sha(stderr) == stderr_sha, "STEP_RAW_SHA_MISMATCH:" + step)
    started, exited = json.loads(started_raw), json.loads(exit_raw)
    need(started.get("status") == "STARTED" and started.get("argv") == argv, "STEP_START_INVALID:" + step)
    need(exited.get("argv") == argv and exited.get("exit_code") == 0, "STEP_EXIT_INVALID:" + step)
    need(exited.get("stdout_sha256") == sha(stdout) and exited.get("stderr_sha256") == sha(stderr), "STEP_LOG_BINDING:" + step)
    need(bool(re.search(rb"test result: ok\. (\d+) passed; 0 failed", stdout + stderr)), "STEP_TESTS_NOT_PASSING:" + step)
    return {"step": step, "argv": argv, "exit_code": 0, "fresh_execution": False,
            "started_sha256": started_sha, "exit_sha256": exit_sha,
            "stdout_sha256": stdout_sha, "stderr_sha256": stderr_sha}

def validate_archive_members(archive_raw: bytes, members: list[dict]) -> None:
    need(sha(archive_raw) == PARENT_ARCHIVE_SHA256, "PARENT_ARCHIVE_SHA")
    expected = {row["path"]: row for row in members}
    need(len(expected) == len(members) == 24, "PARENT_MEMBER_SET")
    try:
        with gzip.GzipFile(fileobj=io.BytesIO(archive_raw), mode="rb") as gz, tarfile.open(fileobj=gz, mode="r:") as tf:
            seen = set()
            for item in tf:
                need(item.isfile(), "ARCHIVE_NONREGULAR_MEMBER")
                name = item.name
                need(name not in seen and name in expected, "ARCHIVE_MEMBER_NAME")
                payload = tf.extractfile(item).read()
                row = expected[name]
                need(len(payload) == row["bytes"] and sha(payload) == row["sha256"], "ARCHIVE_MEMBER_BYTES:" + name)
                seen.add(name)
            need(seen == set(expected), "ARCHIVE_MEMBER_COVERAGE")
    except (OSError, tarfile.TarError, EOFError) as exc:
        raise ReuseError("PARENT_ARCHIVE_INVALID") from exc

def _verify_current_native(root: Path) -> dict:
    build_raw = _read(root, "evidence/build/manifest.json", PARENT_BUILD_SHA256)
    build = json.loads(build_raw)
    need(build.get("source_freeze_sha256") == PARENT_FREEZE_SHA256 and
         build.get("verified_source_identity_sha256") == PARENT_IDENTITY_SHA256,
         "BUILD_SOURCE_BINDING")
    field_map = {"bootstrap_sha256": "bootstrap", "extension_sha256": "helper",
                 "launcher_sha256": "launcher", "package_sha256": "worker_package",
                 "telemetry_layer_sha256": "telemetry_layer"}
    for field, label in field_map.items():
        need(build.get(field) == NATIVE[label][1], "BUILD_NATIVE_IDENTITY:" + field)
    hashes = {}
    for label, (rel, expected) in NATIVE.items():
        require_digest(_safe_path(root, rel), expected)
        hashes[label] = expected
    receipt = json.loads(_read(root, "evidence/qualification/telemetry-allocation-x86.json", PARENT_NATIVE_RECEIPT_SHA256))
    need(receipt.get("outcome") == "PASS" and receipt.get("main_campaign_admitted") is False and
         receipt.get("source_freeze_sha256") == PARENT_FREEZE_SHA256 and
         receipt.get("build_manifest_sha256") == PARENT_BUILD_SHA256 and
         receipt.get("bootstrap_sha256") == NATIVE["bootstrap"][1] and
         receipt.get("telemetry_extension_sha256") == NATIVE["helper"][1] and
         receipt.get("launcher_sha256") == NATIVE["launcher"][1] and
         receipt.get("worker_package_sha256") == NATIVE["worker_package"][1] and
         receipt.get("telemetry_layer_sha256") == NATIVE["telemetry_layer"][1],
         "NATIVE_QUALIFICATION_IDENTITY")
    return hashes

def _verify_legacy(root: Path, current_identity: dict, output_path: Path | None = None) -> dict:
    root = Path(root).resolve(strict=True)
    free = check_floor(root)
    manifest_raw = _read(root, PARENT_MANIFEST, PARENT_MANIFEST_SHA256)
    manifest = json.loads(manifest_raw)
    need(manifest.get("status") == "LOCAL_DETERMINISTIC_PARENT_TEST_PROOF_READY_FOR_REVIEW" and
         manifest.get("raw_member_bytes") == 25_167_657 and manifest.get("member_count") == 24,
         "PARENT_MANIFEST_STATUS")
    remote_raw = _read(root, PARENT_REMOTE_PROOF, PARENT_REMOTE_PROOF_SHA256)
    remote = json.loads(remote_raw)
    need(remote.get("status") == "PARENT_NATIVE_TEST_EVIDENCE_ARCHIVED_FULL_GET_VERIFIED" and
         remote.get("fresh_native_execution_claim") is False and remote.get("campaign_admission") is False and
         remote.get("manifest_sha256") == PARENT_MANIFEST_SHA256 and
         remote.get("archive_sha256") == PARENT_ARCHIVE_SHA256 and remote.get("member_count") == 24 and
         remote.get("usage", {}).get("full_get_objects") == 2, "PARENT_REMOTE_PROOF")
    archive_raw = _read(root, PARENT_ARCHIVE, PARENT_ARCHIVE_SHA256, cap=16 * 1024 * 1024)
    validate_archive_members(archive_raw, manifest["members"])
    for row in manifest["members"]:
        prefix = "capture-v10/"
        need(row["path"].startswith(prefix), "MEMBER_PREFIX")
        rel = row["path"][len(prefix):]
        raw = _read(root, rel, row["sha256"], cap=max(row["bytes"], 1))
        need(len(raw) == row["bytes"], "MEMBER_LOCAL_BYTES:" + rel)
    gate = json.loads(_read(root, PARENT_GATE_COPY, PARENT_GATE_COPY_SHA256))
    need(gate == {"config_sha256": "68d26e8c6a005fe9054bf40c4bb4b0dccb923c082979c867f2401735563e43da",
                  "name": "verify-local", "receipt_path": PARENT_ACTION + "/terminal.json",
                  "receipt_sha256": PARENT_TERMINAL_SHA256}, "PARENT_GATE_COPY")
    terminal = json.loads(_read(root, PARENT_ACTION + "/terminal.json", PARENT_TERMINAL_SHA256))
    need(terminal.get("action_id") == "0bae2434f593412eb0c8f083a42fe3b0" and terminal.get("operation") == "verify-local"
         and terminal.get("exit_code") == 0 and terminal.get("status") == "SUCCEEDED"
         and terminal.get("result", {}).get("status") == "VERIFIED_LOCAL_ONLY", "PARENT_TERMINAL")
    old_identity_raw = _read(root, PARENT_ACTION + "/verified-source-identity.json", PARENT_IDENTITY_SHA256)
    old_identity = json.loads(old_identity_raw)
    need(old_identity.get("schema_version") == 3, "PARENT_SOURCE_IDENTITY")
    import local_native_qualification_compatibility as compat
    old_rows = {r["path"]: r for r in old_identity.get("artifacts", [])}
    new_rows = {r["path"]: r for r in current_identity.get("artifacts", [])}
    need(len(old_rows) == 45_971 and 45_971 <= len(new_rows) <= 100_000, "SOURCE_ROW_COUNT")
    old_freeze_doc = json.loads(_read(root, "evidence/source/objects/" + PARENT_FREEZE_SHA256, PARENT_FREEZE_SHA256, cap=64 * 1024 * 1024))
    frozen_parent_rows = compat._freeze_rows(old_freeze_doc)
    frozen_identity_rows = {
        path: {"path": path, "bytes": row["bytes"], "sha256": row["sha256"]}
        for path, row in frozen_parent_rows.items()
    }
    need(old_rows == frozen_identity_rows, "PARENT_IDENTITY_FREEZE_BINDING")
    diff = compat._source_diff(old_rows, new_rows)
    need(all(row.get("kind") in ("controller_allowlist", "derived_controller_content_object") for row in diff),
         "NON_CONTROLLER_SOURCE_CHANGE")
    parent_source_audit = compat._verify_frozen_source_bytes(root, frozen_parent_rows, archived=True)
    successor_source_audit = compat._verify_frozen_source_bytes(root, new_rows, archived=False)
    need(parent_source_audit["row_count"] == len(old_rows) and
         successor_source_audit["row_count"] == len(new_rows), "SOURCE_BYTE_AUDIT_COUNT")
    native = _verify_current_native(root)
    _read(root, "evidence/qualification/readiness-budget-epoch-v1/parent-asset-copies-v1.json", PARENT_ASSET_COPY_SHA256)
    step_proofs = []
    for step, (_, started_sha, exit_sha, stdout_sha, stderr_sha) in STEP_EXPECTED.items():
        prefix = PARENT_ACTION + "/" + step
        start_raw = _read(root, prefix + "-started.json", started_sha)
        exit_raw = _read(root, prefix + "-exit.json", exit_sha)
        stdout = _read(root, prefix + ".stdout.log", stdout_sha)
        stderr = _read(root, prefix + ".stderr.log", stderr_sha)
        step_proofs.append(validate_step_bytes(step, start_raw, exit_raw, stdout, stderr))
    source_raw = (json.dumps(current_identity, indent=2, sort_keys=True, allow_nan=False) + "\n").encode()
    diff_raw = json.dumps(diff, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    return {
        "schema": "native-test-reuse-v1",
        "status": "RUST_TESTS_REUSED_FROM_VERIFIED_PARENT_NOT_FRESH",
        "parent_action_id": "0bae2434f593412eb0c8f083a42fe3b0",
        "parent_terminal_sha256": PARENT_TERMINAL_SHA256,
        "parent_source_identity_sha256": PARENT_IDENTITY_SHA256,
        "current_source_identity_sha256": sha(source_raw),
        "source_diff_sha256": sha(diff_raw),
        "parent_source_byte_audit": parent_source_audit,
        "current_source_byte_audit": successor_source_audit,
        "parent_build_manifest_sha256": PARENT_BUILD_SHA256,
        "parent_source_freeze_sha256": PARENT_FREEZE_SHA256,
        "parent_native_qualification_sha256": PARENT_NATIVE_RECEIPT_SHA256,
        "native_hashes": native,
        "parent_proof_manifest_sha256": PARENT_MANIFEST_SHA256,
        "parent_archive_sha256": PARENT_ARCHIVE_SHA256,
        "parent_remote_full_get_proof_sha256": PARENT_REMOTE_PROOF_SHA256,
        "parent_asset_copy_manifest_sha256": PARENT_ASSET_COPY_SHA256,
        "steps": step_proofs,
        "fresh_native_tests_executed": False,
        "campaign_admission": False,
        "deployment_or_readiness_claim": False,
        "disk_free_before_bytes": free,
        "artifact_paths": [PARENT_GATE_COPY, PARENT_MANIFEST, PARENT_ARCHIVE, PARENT_REMOTE_PROOF,
            "evidence/qualification/readiness-budget-epoch-v1/parent-asset-copies-v1.json",
            "evidence/source/objects/" + PARENT_FREEZE_SHA256,
            "evidence/source/objects/" + PARENT_BUILD_SHA256,
            "evidence/source/objects/" + PARENT_NATIVE_RECEIPT_SHA256,
            *[rel for rel, _expected in NATIVE.values()],
            PARENT_ACTION + "/terminal.json", PARENT_ACTION + "/verified-source-identity.json",
            *[PARENT_ACTION + "/" + s + suffix for s in STEP_EXPECTED for suffix in
              ("-started.json", "-exit.json", ".stdout.log", ".stderr.log")]],
    }


# Narrow source marker for this exact Python-only auditor polling repair. The
# original 0bae2434 legacy verifier remains byte-for-byte in _verify_legacy.
_CURRENT_PARENT_POLL_SOURCE_SHA256 = (
    "65f31783bb203b5453b29fc58e6a0e7d159fb0425244ed1db37eb74a1827c8fc"
)


def verify(root: Path, current_identity: dict, output_path: Path | None = None) -> dict:
    """Dispatch this one exact source marker; otherwise preserve legacy reuse."""
    rows = current_identity.get("artifacts") if isinstance(current_identity, dict) else None
    if not isinstance(rows, list):
        return _verify_legacy(root, current_identity, output_path)
    if any(isinstance(row, dict) and row.get("path") == "python/archive_auditor_session.py"
           and row.get("sha256") == _CURRENT_PARENT_POLL_SOURCE_SHA256 for row in rows):
        from current_native_parent_reuse import verify as verify_current_parent
        return verify_current_parent(root, current_identity, output_path)
    return _verify_legacy(root, current_identity, output_path)
