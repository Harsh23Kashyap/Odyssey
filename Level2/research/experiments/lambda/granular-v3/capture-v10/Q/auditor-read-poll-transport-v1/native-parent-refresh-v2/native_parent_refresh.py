#!/usr/bin/env python3
"""Isolated, exact-parent native-test evidence bundle and verifier.

This candidate is intentionally outside python/ and tests/. It never invokes
Cargo, AWS, Lambda, campaign gates, or any capture action. It copies only the
already-successful 349fd local verification's immutable native-test evidence.
"""
from __future__ import annotations

import ast
import hashlib
import json
import os
import re
import shutil
import stat
import sys
from pathlib import Path, PurePosixPath

CAP = Path(__file__).resolve().parents[3]
CASE = Path(__file__).resolve().parent
PARENT_ACTION_ID = "349fd275a3764179a0e30133a9b5712b"
PARENT_ACTION = "evidence/actions/" + PARENT_ACTION_ID
PARENT_TERMINAL_SHA256 = "d20d0426d4394dc069d88cb2d23e8eb69a40f8310dfc0358d34e2a2e454f1509"
PARENT_IDENTITY_SHA256 = "193cb3ad0ce952e48007aeef9a6ba2ccf3a4424cd696a3fdb4e41844d08a2e2f"
PARENT_LOCAL_CHECKS_SHA256 = "2f30cb0d62a6eaa798742696a02749a4f7d4e9ce25b06396e8d2732a1592cf91"
FREEZE_SHA256 = "0c8d59f8ff51bbe1f7bf0130a174719c783aa477b7ab325dc3457d1da67e0fd0"
BUILD_SHA256 = "3ad413921124994af6bd093b10af533f9381ee65afbf62d3a1c88a8ea5a92d57"
FREEZE_BYTES = 15152267
BUILD_BYTES = 12433
FLOOR_BYTES = 51_539_607_552
MARGIN_BYTES = 64 * 1024 * 1024
MAX_EVIDENCE_FILE = 16 * 1024 * 1024
MAX_ARTIFACT_BYTES = 128 * 1024 * 1024
MAX_SOURCE_ROW_BYTES = 2 * 1024 * 1024 * 1024

POLL_SOURCE = "python/archive_auditor_session.py"
POLL_SOURCE_SHA256 = "65f31783bb203b5453b29fc58e6a0e7d159fb0425244ed1db37eb74a1827c8fc"
POLL_SOURCE_OLD_SHA256 = "ff3e9294a77ab2f4325287e4e3a4c0ce7e103d20f25b63f7d1d20f0bcc628858"
POLL_TEST = "tests/test_archive_auditor_session.py"
POLL_TEST_SHA256 = "6b11fd10913057e65bf77dd4c24e45f360ae77674edd9ff59e41642f2c79a213"
POLL_TEST_OLD_SHA256 = "28d26d0c5f0a2cf156e09d47ceb1a4ec19c151f5508ad07abad8ef24feab1349"
POLICY = "python/current_generation_archive_auditor_policy.json"
POLICY_OLD_SHA256 = "8dc43522758db2dba07d04661e156380784a087968ecad7753860b5bf5cd8965"
POLICY_NEW_SHA256 = "e5a4b0c0d7a0b65a19523a61ea988c16bb67f996fcb3f1e9184b02c0373ad65f"
AUDITOR = "python/current_generation_archive_auditor.py"
AUDITOR_OLD_SHA256 = "53c29320c6fd8f1f5e687bdc06f2b2cd7a81d7cdd88f886940f4a5e597f11a52"
AUDITOR_NEW_SHA256 = "0d034d04af2859661ee19c3b7707d6174e2954dfdde43638e42444d7b8993289"
CAMPAIGN = "python/campaign.py"
CAMPAIGN_OLD_SHA256 = "58b3c0bf1dd874d6e386b564207164949cccc2962ad180a82c16a55e92330920"
CAMPAIGN_NEW_SHA256 = "040a386be782e477b737a7a22823f39ffafaf67377b2197508e8161c3c5db5bf"
ALLOCATION = "python/allocation_runtime_continuity.py"
ALLOCATION_OLD_SHA256 = "ddd31375c3d43bf16fe697bf19bb087421627242a6b00e5a156e1a99bdfc85ef"
ALLOCATION_NEW_SHA256 = "94bdc8ee79221fb37f48a0ad7fd46f19905126e2f5d13f0c13105f099f7c0b8a"
HISTORICAL_VIEW_REPORT = "Q/auditor-read-poll-transport-v1/historical-view-source-refresh-v1.json"
HISTORICAL_VIEW_REPORT_SHA256 = "6c7fb9e59f336584ab2878f5a753498ed4088efa0c07ff3aa657f20906e74e08"
SOURCE_PIN_REPORT = "Q/auditor-read-poll-transport-v1/source-pin-refresh-v1.json"
SOURCE_PIN_REPORT_SHA256 = "260416a64020fabd8fc6a4833135446c6c701ce7a0817bf118915711ee4c2836"
OLD_POLICY_SESSION_SHA256 = POLL_SOURCE_OLD_SHA256
NEW_POLICY_SESSION_SHA256 = POLL_SOURCE_SHA256

STEPS = {
    "rust-tests": {
        "argv": ["cargo", "test", "--offline", "--locked", "--workspace", "--features", "lambda", "-j", "4"],
        "start": (344, "2be96e9f5cc86b6b8f248aeb2413368b10064fe1739dcf7ecc4980e15c2cbef5"),
        "exit": (382, "5d20d6039f579f60b4f2b00d5839bfdb692dfdf04d1aa9b8ab104717d93e12fd"),
        "stdout": (38152, "04b5c47905ae5025fc469af485095a916175227d78d104dd86f2529b8121e82b"),
        "stderr": (54079, "0639edab258cef5f148a3562c8ca096b47d3545e352fdf525fb00249fbf7b68f"),
    },
    "telemetry-fixed-heap-tests": {
        "argv": ["cargo", "test", "--offline", "--locked", "--manifest-path", "crates/telemetry-fixed-heap/Cargo.toml"],
        "start": (343, "5717c5d1578221fd3f19e6a227762bc05c2c24269e3462251559edc9bb87c9cf"),
        "exit": (381, "ccb4baeb1f4d4ae61aa4438f2e05ea31ddda77e7d8f2450f4769ec778fce13d5"),
        "stdout": (1069, "ed26ec22b5ab4e6da42f840b5c9a52e20dd84bef0801b3758d2ce84f67dea317"),
        "stderr": (628, "827db133436da3d4c89e7a7e9cbe1e45e7eb67eb40ac8a0504f4eb27e3846b62"),
    },
    "telemetry-shared-ring-tests": {
        "argv": ["cargo", "test", "--offline", "--locked", "--manifest-path", "crates/telemetry-shared-ring/Cargo.toml"],
        "start": (344, "7421376834aec6a7c166db44e783c2094fac9639d968a4fd47fd5256f95aac37"),
        "exit": (382, "ef3a6251f1f19e89a468dffcbdf6877d40713863a0ddee688eecc4ae068d6637"),
        "stdout": (1698, "0aea510f102fb2e7c955ffc9a6a7e4e7b4507790937a7485b478ad4b5afb4bd8"),
        "stderr": (632, "b2345f75fba09a70d3e3c2f1f4b65e0263bbbd755a3d551c69a6785d54467ac5"),
    },
    "recorder-tests": {
        "argv": ["cargo", "test", "--offline", "--locked", "--manifest-path", "crates/granular-trace/Cargo.toml"],
        "start": (337, "4d8e6a3000bb16edf770cb432b3c3e0771c79da342946fcef6105e0265e03c47"),
        "exit": (375, "1c446d7b36aaae6a44451b9f0fc588d03572708f3bbe27861312d0005d1c55d4"),
        "stdout": (7307, "4f88c6c8e14275704633319505300e944b83e0d58978aa79c72fbd3b6e0419fa"),
        "stderr": (3106, "f4fd732bb60876f4ec5e11576ecb9bddba1cf5a868f70f5755c5b6aa1661d8c6"),
    },
}

CORE_MEMBERS = {
    "terminal.json": (34518, PARENT_TERMINAL_SHA256),
    "verified-source-identity.json": (9858692, PARENT_IDENTITY_SHA256),
    "local-checks.json": (3112, PARENT_LOCAL_CHECKS_SHA256),
}
EXACT_CHANGED_PATHS = {
    POLL_SOURCE, POLL_TEST, POLICY, AUDITOR, CAMPAIGN, ALLOCATION,
}
NATIVE = {
    "bootstrap": ("lambda/bootstrap/bootstrap", "52069d3bb97e1eaca3722fbbcf03eac34f348957a03b76ac2199fa6c20807ccf"),
    "extension": ("lambda/telemetry-extension/bootstrap", "180feaee2d1a6281c99b9fc7b3c1fb70f69eba0ae54220e0c84d263548703430"),
    "launcher": ("telemetry-limit-launcher", "171b69ce291245c2585ee45546f4e2e77bdbced1dd27a58ad0c16190d269989b"),
    "worker_package": (None, "abb21034d154c6129e7dd73bfd63cc4e29f4f91759c0ac7245ac3daa375d1aad"),
    "telemetry_layer": (None, "eba0ae73fd2ec7a82d466fab5e705ae3e3a6ec94d5fdda2e679349fffe00224a"),
}
STEP_RE = re.compile(rb"test result: ok\. (\d+) passed; 0 failed(?:;[^\n]*)?")
DIR_FLAGS = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0)
READ_FLAGS = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)


class CandidateError(RuntimeError):
    pass


def need(ok: bool, code: str) -> None:
    if not ok:
        raise CandidateError(code)


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _open_dir_beneath(root: Path, rel_dir: str = "", *, create: bool = False) -> int:
    """Open a directory chain using dirfd + O_NOFOLLOW for every component."""
    fd = os.open(root, DIR_FLAGS)
    if not rel_dir:
        return fd
    posix = PurePosixPath(rel_dir)
    need(not posix.is_absolute() and posix.as_posix() == rel_dir
         and all(part not in ("", ".", "..") for part in posix.parts), "NONCANONICAL_DIR:" + rel_dir)
    try:
        for part in posix.parts:
            if create:
                try:
                    os.mkdir(part, mode=0o700, dir_fd=fd)
                except FileExistsError:
                    pass
            child = os.open(part, DIR_FLAGS, dir_fd=fd)
            os.close(fd)
            fd = child
        return fd
    except BaseException:
        os.close(fd)
        raise


def _open_file_beneath(root: Path, rel: str, flags: int = READ_FLAGS, mode: int = 0o600) -> int:
    posix = PurePosixPath(rel)
    need(not posix.is_absolute() and posix.as_posix() == rel
         and all(part not in ("", ".", "..") for part in posix.parts), "NONCANONICAL_PATH:" + rel)
    parent = "/".join(posix.parts[:-1])
    directory_fd = _open_dir_beneath(root, parent)
    try:
        return os.open(posix.parts[-1], flags | getattr(os, "O_NOFOLLOW", 0), mode, dir_fd=directory_fd)
    finally:
        os.close(directory_fd)


def _write_file_beneath(root: Path, rel: str, raw: bytes, *, allow_same: bool = False) -> None:
    posix = PurePosixPath(rel)
    need(not posix.is_absolute() and posix.as_posix() == rel
         and all(part not in ("", ".", "..") for part in posix.parts), "NONCANONICAL_WRITE_PATH:" + rel)
    parent = "/".join(posix.parts[:-1])
    directory_fd = _open_dir_beneath(root, parent, create=True)
    try:
        try:
            fd = os.open(posix.parts[-1], os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0),
                         0o600, dir_fd=directory_fd)
        except FileExistsError:
            need(allow_same, "WRITE_TARGET_EXISTS:" + rel)
            existing = stable_read(root, rel, (len(raw), sha(raw)), cap=max(len(raw), 1))
            need(existing == raw, "WRITE_TARGET_DIFFERS:" + rel)
            return
        try:
            view = memoryview(raw)
            while view:
                written = os.write(fd, view)
                need(written > 0, "SHORT_WRITE:" + rel)
                view = view[written:]
            os.fsync(fd)
        finally:
            os.close(fd)
        os.fsync(directory_fd)
    finally:
        os.close(directory_fd)


def stable_read(root: Path, rel: str, expected: tuple[int, str] | None = None,
                cap: int = MAX_EVIDENCE_FILE) -> bytes:
    fd = _open_file_beneath(root, rel)
    try:
        before = os.fstat(fd)
        need(stat.S_ISREG(before.st_mode) and before.st_size <= cap, "FILE_TYPE_OR_SIZE:" + rel)
        chunks, digest, total = [], hashlib.sha256(), 0
        while True:
            block = os.read(fd, 1024 * 1024)
            if not block:
                break
            total += len(block)
            need(total <= cap, "FILE_SIZE_LIMIT:" + rel)
            digest.update(block)
            chunks.append(block)
        after = os.fstat(fd)
        need((before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns, before.st_ctime_ns)
             == (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns, after.st_ctime_ns),
             "FILE_CHANGED_DURING_READ:" + rel)
        if expected is not None:
            need((total, digest.hexdigest()) == expected, "PIN_MISMATCH:" + rel)
        return b"".join(chunks)
    finally:
        os.close(fd)


def hash_file(path: Path, expected: str, cap: int = MAX_ARTIFACT_BYTES) -> tuple[int, str]:
    try:
        rel = path.relative_to(CAP).as_posix()
    except ValueError as exc:
        raise CandidateError("NATIVE_ARTIFACT_OUTSIDE_CAPTURE_ROOT:" + str(path)) from exc
    fd = _open_file_beneath(CAP, rel)
    try:
        before = os.fstat(fd)
        need(stat.S_ISREG(before.st_mode) and before.st_size <= cap, "NATIVE_ARTIFACT_TYPE_OR_SIZE")
        digest = hashlib.sha256()
        total = 0
        while True:
            block = os.read(fd, 1024 * 1024)
            if not block:
                break
            total += len(block)
            digest.update(block)
        after = os.fstat(fd)
        need((before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns, before.st_ctime_ns)
             == (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns, after.st_ctime_ns),
             "NATIVE_ARTIFACT_CHANGED_DURING_HASH")
        value = digest.hexdigest()
        need(value == expected, "NATIVE_ARTIFACT_SHA_MISMATCH:" + str(path))
        return total, value
    finally:
        os.close(fd)


def digest_source_row(root: Path, rel: str, expected_size: int, expected_sha: str,
                      expected_mode: int | None = None) -> dict:
    need(type(expected_size) is int and 0 <= expected_size <= MAX_SOURCE_ROW_BYTES, "SOURCE_ROW_SIZE:" + rel)
    fd = _open_file_beneath(root, rel)
    try:
        before = os.fstat(fd)
        need(stat.S_ISREG(before.st_mode) and before.st_size == expected_size, "SOURCE_ROW_TYPE_OR_SIZE:" + rel)
        if expected_mode is not None:
            need(type(expected_mode) is int and 0 <= expected_mode <= 0o777
                 and stat.S_IMODE(before.st_mode) == expected_mode, "SOURCE_ROW_MODE:" + rel)
        digest = hashlib.sha256()
        total = 0
        while True:
            block = os.read(fd, 1024 * 1024)
            if not block:
                break
            total += len(block)
            need(total <= expected_size, "SOURCE_ROW_GREW:" + rel)
            digest.update(block)
        after = os.fstat(fd)
        need((before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns, before.st_ctime_ns)
             == (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns, after.st_ctime_ns),
             "SOURCE_ROW_CHANGED_DURING_HASH:" + rel)
        actual = digest.hexdigest()
        need(total == expected_size and actual == expected_sha, "SOURCE_ROW_HASH:" + rel)
        return {"bytes": total, "sha256": actual}
    finally:
        os.close(fd)


def parsed(raw: bytes, label: str):
    try:
        return json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise CandidateError("INVALID_JSON:" + label) from exc


def source_identity() -> dict:
    sys.path.insert(0, str(CAP / "python"))
    import campaign
    return campaign.source_identity(CAP, allow_pending_approvals=True)


def identity_map(identity: dict) -> dict[str, tuple[int, str]]:
    rows = identity.get("artifacts")
    need(isinstance(rows, list) and len(rows) == 46027, "IDENTITY_ROWS_INVALID")
    result = {}
    for row in rows:
        need(isinstance(row, dict) and set(row) == {"path", "bytes", "sha256"}, "IDENTITY_ROW_SHAPE")
        path, size, digest = row["path"], row["bytes"], row["sha256"]
        need(isinstance(path, str) and path not in result, "IDENTITY_PATH_DUPLICATE")
        need(type(size) is int and size >= 0 and isinstance(digest, str)
             and re.fullmatch(r"[0-9a-f]{64}", digest), "IDENTITY_ROW_VALUE")
        result[path] = (size, digest)
    return result


def assert_exact_source_delta(parent_identity: dict, freeze_raw: bytes) -> dict:
    current = source_identity()
    before = identity_map(parent_identity)
    after = identity_map(current)
    need(before.keys() == after.keys(), "SOURCE_PATH_SET_CHANGED")
    changed = {path for path in before if before[path] != after[path]}
    need(changed == EXACT_CHANGED_PATHS, "SOURCE_DELTA_NOT_EXACT:" + ",".join(sorted(changed)))
    expected_hashes = {
        POLL_SOURCE: POLL_SOURCE_SHA256,
        POLL_TEST: POLL_TEST_SHA256,
        POLICY: POLICY_NEW_SHA256,
        AUDITOR: AUDITOR_NEW_SHA256,
        CAMPAIGN: CAMPAIGN_NEW_SHA256,
        ALLOCATION: ALLOCATION_NEW_SHA256,
    }
    for path, digest in expected_hashes.items():
        need(after[path][1] == digest, "CURRENT_SOURCE_HASH_MISMATCH:" + path)
    assert_pin_only_deltas()
    need(source_identity() == current, "SOURCE_CHANGED_DURING_AUDIT")
    source_audits = audit_source_bytes(parent_identity, current, freeze_raw)
    need(source_identity() == current, "SOURCE_CHANGED_DURING_BYTE_AUDIT")
    canonical = json.dumps(current, sort_keys=True, separators=(",", ":")).encode()
    return {
        "schema_version": 1,
        "parent_source_identity_sha256": PARENT_IDENTITY_SHA256,
        "current_identity_canonical_sha256": sha(canonical),
        "artifact_count": len(after),
        "exact_changed_paths": sorted(changed),
        "native_and_cargo_source_rows_unchanged": True,
        "other_source_rows_unchanged": True,
        "pin_only_module_and_policy_checks": "PASS",
        "parent_archived_source_byte_audit": source_audits["parent_archived"],
        "current_source_byte_audit": source_audits["current"],
    }


def old_cas(path: str, digest: str, size: int) -> bytes:
    rel = "evidence/source/objects/" + digest
    return stable_read(CAP, rel, (size, digest), cap=1024 * 1024)


def normalized_ast(raw: bytes, names: set[str], label: str) -> str:
    tree = ast.parse(raw, filename=label)
    found = {name: 0 for name in names}
    for node in tree.body:
        if isinstance(node, ast.Assign):
            targets = {target.id for target in node.targets if isinstance(target, ast.Name)}
            chosen = targets & names
            if chosen:
                need(len(chosen) == 1 and len(targets) == 1, "PIN_ASSIGNMENT_SHAPE:" + label)
                name = next(iter(chosen))
                found[name] += 1
                node.value = ast.Constant(value="<PIN:" + name + ">")
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.target.id in names:
            found[node.target.id] += 1
            node.value = ast.Constant(value="<PIN:" + node.target.id + ">")
    need(found == {name: 1 for name in names}, "PIN_ASSIGNMENT_COUNT:" + label)
    return ast.dump(tree, include_attributes=False)


def assert_pin_only_deltas() -> None:
    policy_old = parsed(old_cas(POLICY, POLICY_OLD_SHA256, 2967), POLICY + " old")
    policy_new = parsed(stable_read(CAP, POLICY, (2967, POLICY_NEW_SHA256)), POLICY + " current")
    old_copy, new_copy = json.loads(json.dumps(policy_old)), json.loads(json.dumps(policy_new))
    old_ref = old_copy.get("auditor_session_client")
    new_ref = new_copy.get("auditor_session_client")
    need(old_ref == {"path": POLL_SOURCE, "sha256": OLD_POLICY_SESSION_SHA256}, "OLD_POLICY_PIN")
    need(new_ref == {"path": POLL_SOURCE, "sha256": NEW_POLICY_SESSION_SHA256}, "NEW_POLICY_PIN")
    old_ref["sha256"] = new_ref["sha256"] = "<POLL_SOURCE_PIN>"
    need(old_copy == new_copy, "POLICY_OTHER_FIELDS_CHANGED")

    old_auditor = old_cas(AUDITOR, AUDITOR_OLD_SHA256, 41801)
    new_auditor = stable_read(CAP, AUDITOR, (41801, AUDITOR_NEW_SHA256))
    need(normalized_ast(old_auditor, {"POLICY_SHA256", "AUDITOR_SESSION_CLIENT_SHA256"}, AUDITOR)
         == normalized_ast(new_auditor, {"POLICY_SHA256", "AUDITOR_SESSION_CLIENT_SHA256"}, AUDITOR),
         "AUDITOR_NON_PIN_AST_CHANGED")
    old_campaign = old_cas(CAMPAIGN, CAMPAIGN_OLD_SHA256, 148792)
    new_campaign = stable_read(CAP, CAMPAIGN, (148792, CAMPAIGN_NEW_SHA256), cap=2 * 1024 * 1024)
    need(normalized_ast(old_campaign, {"CURRENT_AUDITOR_POLICY_SHA256"}, CAMPAIGN)
         == normalized_ast(new_campaign, {"CURRENT_AUDITOR_POLICY_SHA256"}, CAMPAIGN),
         "CAMPAIGN_NON_PIN_AST_CHANGED")
    old_allocation = old_cas(ALLOCATION, ALLOCATION_OLD_SHA256, 10241)
    new_allocation = stable_read(CAP, ALLOCATION, (10434, ALLOCATION_NEW_SHA256))
    old_tree, new_tree = ast.parse(old_allocation), ast.parse(new_allocation)
    old_loop = [node for node in ast.walk(old_tree) if isinstance(node, ast.For)
                and isinstance(node.target, ast.Name) and node.target.id == "path"
                and isinstance(node.iter, ast.Tuple)]
    new_loop = [node for node in ast.walk(new_tree) if isinstance(node, ast.For)
                and isinstance(node.target, ast.Name) and node.target.id == "path"
                and isinstance(node.iter, ast.Tuple)]
    need(len(old_loop) == len(new_loop) == 1, "HISTORICAL_MAPPING_LOOP_COUNT")
    old_values = [elt.value for elt in old_loop[0].iter.elts]
    new_values = [elt.value for elt in new_loop[0].iter.elts]
    appended = [POLL_SOURCE, AUDITOR, POLICY]
    need(new_values == old_values + appended, "HISTORICAL_MAPPING_DELTA")
    old_loop[0].iter.elts.append(ast.Constant(value="<EXACT_THREE_HISTORICAL_PATHS>"))
    new_loop[0].iter.elts = new_loop[0].iter.elts[:-3] + [ast.Constant(value="<EXACT_THREE_HISTORICAL_PATHS>")]
    need(ast.dump(old_tree, include_attributes=False) == ast.dump(new_tree, include_attributes=False),
         "HISTORICAL_MAPPING_NON_TUPLE_AST_CHANGED")
    hist_report = parsed(stable_read(CAP, HISTORICAL_VIEW_REPORT,
                                    (553, HISTORICAL_VIEW_REPORT_SHA256), cap=4096), "historical view report")
    need(hist_report.get("status") == "HISTORICAL_PARENT_VIEW_EXACT_ARCHIVED_SOURCE_MAPPING_REFRESH"
         and hist_report.get("before_sha256") == ALLOCATION_OLD_SHA256
         and hist_report.get("after_sha256") == ALLOCATION_NEW_SHA256
         and hist_report.get("authoritative_parent_refs_changed") is False
         and hist_report.get("file_ref_equality_guard_unchanged") is True,
         "HISTORICAL_VIEW_REPORT_BINDING")
    pin_report = parsed(stable_read(CAP, SOURCE_PIN_REPORT,
                                   (1164, SOURCE_PIN_REPORT_SHA256), cap=4096), "source pin report")
    need(pin_report.get("status") == "EXACT_VALIDATOR_SOURCE_PIN_CHAIN_REFRESH_ONLY"
         and pin_report.get("updated_client_sha256") == POLL_SOURCE_SHA256
         and pin_report.get("updated_policy_sha256") == POLICY_NEW_SHA256
         and pin_report.get("non_pin_python_ast_unchanged") is True
         and pin_report.get("all_other_policy_fields_unchanged") is True,
         "SOURCE_PIN_REPORT_BINDING")


def audit_source_bytes(parent_identity: dict, current_identity: dict, freeze_raw: bytes) -> dict:
    """Reproduce the strict reuse route's full parent-CAS and current-byte audit."""
    freeze = parsed(freeze_raw, "parent source freeze")
    rows = freeze.get("artifacts")
    need(isinstance(rows, list) and len(rows) == 46027, "PARENT_FREEZE_ROWS")
    parent_map = identity_map(parent_identity)
    current_map = identity_map(current_identity)
    need(len(parent_map) == len(rows) and set(parent_map) == set(current_map), "SOURCE_IDENTITY_PATH_BINDING")
    normalized = {}
    archived_summary_rows = []
    current_summary_rows = []
    total_archive = total_current = 0
    for row in rows:
        need(isinstance(row, dict), "PARENT_FREEZE_ROW")
        path, size, digest = row.get("path"), row.get("bytes"), row.get("sha256")
        need(isinstance(path, str) and path not in normalized, "PARENT_FREEZE_PATH")
        need(type(size) is int and 0 <= size <= MAX_SOURCE_ROW_BYTES
             and isinstance(digest, str) and re.fullmatch(r"[0-9a-f]{64}", digest), "PARENT_FREEZE_ROW_VALUE")
        expected_identity_row = (size, digest)
        normalized[path] = expected_identity_row
        archived = row.get("archived_path")
        cas_expected = "evidence/source/objects/" + digest
        need(archived == cas_expected and PurePosixPath(archived).as_posix() == archived,
             "PARENT_FREEZE_CAS_PATH:" + path)
        mode = row.get("mode")
        result = digest_source_row(CAP, archived, size, digest, mode)
        archived_summary_rows.append({"path": path, **result})
        total_archive += size
        need(total_archive <= 2 * MAX_SOURCE_ROW_BYTES, "PARENT_ARCHIVE_TOTAL_LIMIT")
        live_row = current_map.get(path)
        need(live_row is not None, "CURRENT_SOURCE_ROW_MISSING:" + path)
        live = digest_source_row(CAP, path, expected_size=live_row[0], expected_sha=live_row[1], expected_mode=mode)
        current_summary_rows.append({"path": path, **live})
        total_current += live["bytes"]
        need(total_current <= 2 * MAX_SOURCE_ROW_BYTES, "CURRENT_SOURCE_TOTAL_LIMIT")
    need(parent_map == normalized, "PARENT_IDENTITY_FREEZE_BINDING")
    need(set(current_map) == set(normalized), "CURRENT_SOURCE_PATH_SET")
    for path, expected in current_map.items():
        if path in normalized and path not in EXACT_CHANGED_PATHS:
            need(normalized[path] == expected, "UNEXPECTED_SOURCE_ROW_DIFF:" + path)
    return {
        "parent_archived": {
            "row_count": len(archived_summary_rows), "total_bytes": total_archive,
            "rows_sha256": sha(json.dumps(archived_summary_rows, sort_keys=True, separators=(",", ":")).encode()),
            "verified_from": "CONTENT_ADDRESSED_PARENT_FREEZE_OBJECTS",
        },
        "current": {
            "row_count": len(current_summary_rows), "total_bytes": total_current,
            "rows_sha256": sha(json.dumps(current_summary_rows, sort_keys=True, separators=(",", ":")).encode()),
            "verified_from": "CURRENT_CHECKOUT_SOURCE_FILES",
        },
    }


def native_identity(freeze_raw: bytes, build_raw: bytes) -> dict:
    need((len(freeze_raw), sha(freeze_raw)) == (FREEZE_BYTES, FREEZE_SHA256), "SNAPSHOT_FREEZE_PIN")
    need((len(build_raw), sha(build_raw)) == (BUILD_BYTES, BUILD_SHA256), "SNAPSHOT_BUILD_PIN")
    freeze, build = parsed(freeze_raw, "freeze"), parsed(build_raw, "build")
    need(freeze.get("status") in ("FROZEN", "SOURCE_FROZEN", "VERIFIED_SOURCE_FREEZE"), "FREEZE_STATUS")
    need(build.get("source_freeze_sha256") == FREEZE_SHA256, "BUILD_FREEZE_BINDING")
    need(build.get("verified_source_identity_sha256") == PARENT_IDENTITY_SHA256, "BUILD_PARENT_SOURCE_BINDING")
    need(build.get("architecture") == "x86_64", "BUILD_ARCHITECTURE")
    need(build.get("build_mode") == "ADOPTED_VERIFIED_HOSTED_NATIVE_ARTIFACTS"
         and build.get("campaign_admission") is False
         and build.get("extension_deployment_status") == "PENDING_DEPLOYMENT",
         "BUILD_SCOPE_OR_MODE")
    art_dir = Path(build.get("lambda_dir", ""))
    need(not art_dir.is_absolute() and ".." not in art_dir.parts, "BUILD_LAMBDA_DIR_PATH")
    art_dir_full = CAP / art_dir
    build_artifact_specs = {
        "bootstrap": (art_dir_full / "bootstrap/bootstrap", build.get("bootstrap_sha256")),
        "extension": (art_dir_full / "telemetry-extension/bootstrap", build.get("extension_sha256")),
        "launcher": (art_dir_full.parent / "telemetry-limit-launcher", build.get("launcher_sha256")),
        "worker_package": (CAP / build.get("worker_package_path", ""), build.get("package_sha256")),
        "telemetry_layer": (CAP / build.get("telemetry_layer_path", ""), build.get("telemetry_layer_sha256")),
    }
    output = {}
    for name, (path, expected) in build_artifact_specs.items():
        expected_fixed = NATIVE[name][1]
        need(expected == expected_fixed, "BUILD_NATIVE_PIN:" + name)
        size, digest = hash_file(path, expected)
        output[name] = {"path": path.relative_to(CAP).as_posix(), "bytes": size, "sha256": digest}
    return {
        "source_freeze_sha256": FREEZE_SHA256,
        "build_manifest_sha256": BUILD_SHA256,
        "build_verified_source_identity_sha256": PARENT_IDENTITY_SHA256,
        "architecture": "x86_64",
        "native_artifacts": output,
        "fresh_native_build_performed": False,
        "native_artifact_bytes_unchanged": True,
    }


def evidence_member_specs() -> dict[str, tuple[int, str]]:
    result = {"parent-action/" + rel: (PARENT_ACTION + "/" + rel, expected)
              for rel, expected in CORE_MEMBERS.items()}
    for step, data in STEPS.items():
        result[f"parent-action/{step}-started.json"] = (PARENT_ACTION + f"/{step}-started.json", data["start"])
        result[f"parent-action/{step}-exit.json"] = (PARENT_ACTION + f"/{step}-exit.json", data["exit"])
        result[f"parent-action/{step}.stdout.log"] = (PARENT_ACTION + f"/{step}.stdout.log", data["stdout"])
        result[f"parent-action/{step}.stderr.log"] = (PARENT_ACTION + f"/{step}.stderr.log", data["stderr"])
    result["reference-snapshots/freeze.json"] = ("evidence/source/freeze.json", (FREEZE_BYTES, FREEZE_SHA256))
    result["reference-snapshots/build-manifest.json"] = ("evidence/build/manifest.json", (BUILD_BYTES, BUILD_SHA256))
    return result


def validate_parent_action(evidence_root: Path = CAP, prefix: str = PARENT_ACTION) -> tuple[list[dict], int]:
    terminal = parsed(stable_read(evidence_root, prefix + "/terminal.json", CORE_MEMBERS["terminal.json"]), "terminal")
    need(terminal.get("action_id") == PARENT_ACTION_ID and terminal.get("status") == "SUCCEEDED"
         and terminal.get("exit_code") == 0, "PARENT_ACTION_NOT_SUCCESS")
    need(terminal.get("argv", [])[-1:] == ["verify-local"], "PARENT_ACTION_NOT_VERIFY_LOCAL")
    need(terminal.get("result", {}).get("status") == "VERIFIED_LOCAL_ONLY", "PARENT_ACTION_RESULT")
    need(terminal.get("cwd") == str(CAP), "PARENT_ACTION_CWD")
    local_checks = parsed(stable_read(evidence_root, prefix + "/local-checks.json", CORE_MEMBERS["local-checks.json"]), "local-checks")
    need(local_checks.get("native_test_execution") == "FRESH_RUST_TESTS_EXECUTED", "PARENT_NATIVE_TESTS_NOT_FRESH")
    need(local_checks.get("status") == "LOCAL_TESTS_AND_REFERENCES_PRESENT", "PARENT_LOCAL_CHECK_STATUS")
    started_ns, completed_ns = terminal.get("started_utc_ns"), terminal.get("completed_utc_ns")
    need(type(started_ns) is int and type(completed_ns) is int and started_ns <= completed_ns,
         "PARENT_ACTION_TIME_BOUNDS")

    step_results, total, previous_end = [], 0, started_ns
    for step, spec in STEPS.items():
        raws = {}
        for label, suffix in (("start", "-started.json"), ("exit", "-exit.json"), ("stdout", ".stdout.log"), ("stderr", ".stderr.log")):
            size, expected = spec[label]
            raws[label] = stable_read(evidence_root, f"{prefix}/{step}{suffix}", (size, expected))
        start, exit_row = parsed(raws["start"], step + " start"), parsed(raws["exit"], step + " exit")
        need(start.get("status") == "STARTED" and start.get("argv") == spec["argv"], "PARENT_STEP_START:" + step)
        need(exit_row.get("argv") == spec["argv"] and exit_row.get("exit_code") == 0, "PARENT_STEP_EXIT:" + step)
        step_start, step_end = start.get("started_utc_ns"), exit_row.get("completed_utc_ns")
        need(type(step_start) is int and type(step_end) is int and previous_end <= step_start <= step_end <= completed_ns,
             "PARENT_STEP_TIME_ORDER:" + step)
        previous_end = step_end
        need(exit_row.get("stdout_sha256") == spec["stdout"][1]
             and exit_row.get("stderr_sha256") == spec["stderr"][1], "PARENT_STEP_LOG_BINDING:" + step)
        matches = [int(value) for value in STEP_RE.findall(raws["stdout"] + raws["stderr"])]
        need(matches and sum(matches) > 0, "PARENT_STEP_TESTS_MISSING:" + step)
        need(not re.search(rb"test result: FAILED|test result: .+?; [1-9][0-9]* failed", raws["stdout"] + raws["stderr"]),
             "PARENT_STEP_FAILURE_TEXT:" + step)
        total += sum(matches)
        step_results.append({"step": step, "argv": spec["argv"], "exit_code": 0,
                             "passed_count_including_doc_tests": sum(matches), "fresh_execution": True})
    need(total == 490, "PARENT_NATIVE_TEST_TOTAL:" + str(total))
    return step_results, total


def canonical_json(value: dict) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True) + "\n").encode()


def exact_bundle_tree() -> None:
    expected_files = set(evidence_member_specs())
    expected_dirs = {"parent-action", "reference-snapshots"}
    rootfd = _open_dir_beneath(CASE, "bundle")
    observed_files, observed_dirs = set(), set()
    def walk(fd: int, prefix: str = "") -> None:
        for name in os.listdir(fd):
            need(name not in (".", "..") and "/" not in name, "BUNDLE_COMPONENT")
            rel = f"{prefix}/{name}" if prefix else name
            item = os.stat(name, dir_fd=fd, follow_symlinks=False)
            if stat.S_ISDIR(item.st_mode):
                observed_dirs.add(rel)
                child = os.open(name, DIR_FLAGS, dir_fd=fd)
                try:
                    walk(child, rel)
                finally:
                    os.close(child)
            elif stat.S_ISREG(item.st_mode):
                observed_files.add(rel)
            else:
                raise CandidateError("BUNDLE_NONREGULAR_MEMBER:" + rel)
    try:
        walk(rootfd)
    finally:
        os.close(rootfd)
    need(observed_files == expected_files, "BUNDLE_MEMBER_SET_MISMATCH")
    need(observed_dirs == expected_dirs, "BUNDLE_DIRECTORY_SET_MISMATCH")


def expected_manifest(source_delta: dict, native: dict, steps: list[dict], total: int, members: list[dict]) -> dict:
    return {
        "schema_version": 1,
        "status": "STRICT_PARENT_NATIVE_TEST_BUNDLE_VERIFIED",
        "parent_action_id": PARENT_ACTION_ID,
        "parent_terminal_sha256": PARENT_TERMINAL_SHA256,
        "parent_identity_sha256": PARENT_IDENTITY_SHA256,
        "parent_local_checks_sha256": PARENT_LOCAL_CHECKS_SHA256,
        "parent_native_step_evidence": steps,
        "native_test_count_including_doc_tests": total,
        "native_execution_claim": "FRESH_IN_PARENT_ACTION_REUSED_FOR_THIS_PYTHON_ONLY_REPAIR",
        "fresh_native_tests_in_this_action": False,
        "source_compatibility": source_delta,
        "native_build_identity": native,
        "bundle_members": sorted(members, key=lambda x: x["path"]),
        "safety": {
            "cargo_invoked": False,
            "aws_called": False,
            "lambda_invoked": False,
            "campaign_gate_written": False,
            "reserve_accessed": False,
            "source_or_native_artifacts_changed": False,
        },
    }


def build() -> dict:
    free = shutil.disk_usage(CAP).free
    need(free >= FLOOR_BYTES + MARGIN_BYTES, "DISK_FLOOR:" + str(free))
    need(CASE.is_dir() and not CASE.is_symlink(), "CASE_DIR")
    case_fd = _open_dir_beneath(CASE)
    try:
        try:
            os.stat("bundle", dir_fd=case_fd, follow_symlinks=False)
            raise CandidateError("BUNDLE_ALREADY_EXISTS")
        except FileNotFoundError:
            os.mkdir("bundle", mode=0o700, dir_fd=case_fd)
        try:
            os.stat("manifest.json", dir_fd=case_fd, follow_symlinks=False)
            raise CandidateError("MANIFEST_ALREADY_EXISTS")
        except FileNotFoundError:
            pass
    finally:
        os.close(case_fd)
    freeze_raw = stable_read(CAP, "evidence/source/freeze.json", (FREEZE_BYTES, FREEZE_SHA256), cap=32 * 1024 * 1024)
    build_raw = stable_read(CAP, "evidence/build/manifest.json", (BUILD_BYTES, BUILD_SHA256), cap=1024 * 1024)
    parent_identity_raw = stable_read(CAP, PARENT_ACTION + "/verified-source-identity.json", CORE_MEMBERS["verified-source-identity.json"])
    parent_identity = parsed(parent_identity_raw, "parent identity")
    source_delta = assert_exact_source_delta(parent_identity, freeze_raw)
    native = native_identity(freeze_raw, build_raw)
    steps, total = validate_parent_action()
    members = []
    for dest_rel, (source_rel, expected) in sorted(evidence_member_specs().items()):
        raw = stable_read(CAP, source_rel, expected, cap=32 * 1024 * 1024 if dest_rel.endswith("freeze.json") else MAX_EVIDENCE_FILE)
        _write_file_beneath(CASE, "bundle/" + dest_rel, raw)
        members.append({"path": dest_rel, "bytes": len(raw), "sha256": sha(raw), "source_path": source_rel})
    manifest = expected_manifest(source_delta, native, steps, total, members)
    manifest_raw = canonical_json(manifest)
    _write_file_beneath(CASE, "manifest.json", manifest_raw)
    return {"manifest_sha256": sha(manifest_raw), "manifest_bytes": len(manifest_raw),
            "bundle_member_count": len(members), "bundle_bytes": sum(x["bytes"] for x in members),
            "source_delta": source_delta["exact_changed_paths"], "native_tests_reused": total}


def verify() -> dict:
    free = shutil.disk_usage(CAP).free
    need(free >= FLOOR_BYTES + MARGIN_BYTES, "DISK_FLOOR:" + str(free))
    freeze_rel = "reference-snapshots/freeze.json"
    build_rel = "reference-snapshots/build-manifest.json"
    freeze_raw = stable_read(CASE / "bundle", freeze_rel, (FREEZE_BYTES, FREEZE_SHA256), cap=32 * 1024 * 1024)
    build_raw = stable_read(CASE / "bundle", build_rel, (BUILD_BYTES, BUILD_SHA256), cap=1024 * 1024)
    parent_identity = parsed(stable_read(CASE / "bundle", "parent-action/verified-source-identity.json",
                                         CORE_MEMBERS["verified-source-identity.json"]), "parent identity")
    source_delta = assert_exact_source_delta(parent_identity, freeze_raw)
    native = native_identity(freeze_raw, build_raw)
    steps, total = validate_parent_action(CASE / "bundle", "parent-action")
    exact_bundle_tree()
    actual_members = []
    for bundle_rel, (source_rel, expected) in sorted(evidence_member_specs().items()):
        raw = stable_read(CASE / "bundle", bundle_rel, expected,
                          cap=32 * 1024 * 1024 if bundle_rel.endswith("freeze.json") else MAX_EVIDENCE_FILE)
        actual_members.append({"path": bundle_rel, "bytes": len(raw), "sha256": sha(raw), "source_path": source_rel})
    expected = expected_manifest(source_delta, native, steps, total, actual_members)
    manifest_raw = stable_read(CASE, "manifest.json", cap=2 * 1024 * 1024)
    manifest = parsed(manifest_raw, "manifest")
    need(manifest == expected and manifest_raw == canonical_json(expected), "MANIFEST_CONTENT_MISMATCH")
    need(len(actual_members) == 21 and total == 490, "BUNDLE_COVERAGE_OR_COUNT")
    result = {
        "schema_version": 1,
        "status": "CANDIDATE_VERIFIED_NOT_INTEGRATED_NOT_GATE",
        "manifest_sha256": sha(manifest_raw),
        "manifest_bytes": len(manifest_raw),
        "bundle_member_count": len(actual_members),
        "bundle_bytes": sum(item["bytes"] for item in actual_members),
        "parent_action_id": PARENT_ACTION_ID,
        "native_tests_reused": total,
        "native_tests_fresh_in_this_verification": False,
        "source_delta": source_delta,
        "native_identity": native,
        "cargo_invoked": False,
        "aws_called": False,
        "lambda_invoked": False,
        "campaign_gate_written": False,
        "reserve_accessed": False,
    }
    _write_file_beneath(CASE, "candidate-verification.json", canonical_json(result), allow_same=True)
    return result


if __name__ == "__main__":
    if sys.argv[1:] == ["build"]:
        print(json.dumps(build(), sort_keys=True))
    elif sys.argv[1:] == ["verify"]:
        print(json.dumps(verify(), sort_keys=True))
    else:
        raise SystemExit("usage: native_parent_refresh.py {build|verify}")
