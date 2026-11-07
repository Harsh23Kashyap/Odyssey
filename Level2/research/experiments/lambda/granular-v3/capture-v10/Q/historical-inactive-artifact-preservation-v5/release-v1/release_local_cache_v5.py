#!/usr/bin/env python3
"""Read-only by default; release only the exact root-reviewed V5 cache set.

This tool never downloads or extracts the archive. A separate full-GET/member
audit and API adoption receipt must be supplied and joined by a root review.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import pathlib
import stat
import subprocess
import sys
from datetime import datetime, timezone

CAP = pathlib.Path(__file__).resolve().parents[3]
BASE = "Q/historical-inactive-artifact-preservation-v5"
INV_REL = BASE + "/inventory-v5.json"
INV_BYTES = 23724
INV_SHA = "959e42ee7b70b3359ab2d7e49428a77b5c6426c8916e33928296b9b74a87b436"
UPLOAD_REVIEW_REL = BASE + "/root-preservation-review-v1.json"
UPLOAD_REVIEW_BYTES = 0  # Filled from the immutable V5 review at runtime; SHA is pinned below.
UPLOAD_REVIEW_SHA = ""
UPLOAD_RESULT_REL = BASE + "/upload-run-v1/result-v1.json"
UPLOAD_RESULT_BYTES = 0  # The final receipt is produced by the recorded upload run.
UPLOAD_RESULT_SHA = ""
UPLOADER_REL = BASE + "/stream_preserve_inactive_artifacts_v5.py"
UPLOADER_BYTES = 37708
UPLOADER_SHA = "5d9ffbc7881150d0741156d70483067fd8a042d197ddfc2e9e28827ca6b4cf6a"
RELEASE_REL = BASE + "/release-v1"
RELEASE_REVIEW_REL = RELEASE_REL + "/root-release-review-v1.json"
STRICT_REL = "Q/runtime99-controller-allowlist-v24/strict-source-transition-result-v1.json"
STRICT_SHA = "1aafc8068016ba6fa71323877a76fa466e508963623605a48fd7b6e81d4d1521"
FLOOR_BYTES = 51_539_607_552
EXPECTED_BUCKET = "harsh-lambda-full-v1-356764711652"
EXPECTED_REGION = "us-west-1"
EXPECTED_ACCOUNT = "356764711652"
EXPECTED_PROFILE = "edinburgh-shyam"
EXPECTED_ARCHIVE_BYTES = 389810336
EXPECTED_ARCHIVE_SHA = "f144d03d1059921a4f65b211fdd4447fe31501cbc2501facc0a9a9358799000d"
EXPECTED_COUNT = 22
EXPECTED_LOGICAL_BYTES = 391718533


def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def canonical(value: object) -> bytes:
    return (json.dumps(value, sort_keys=True, indent=2) + "\n").encode()


def utc() -> str:
    return datetime.now(timezone.utc).isoformat()


def safe_rel(rel: str) -> str:
    p = pathlib.PurePosixPath(rel)
    if not isinstance(rel, str) or not rel or p.is_absolute() or p.as_posix() != rel or any(x in ("", ".", "..") for x in p.parts) or "\\" in rel:
        raise RuntimeError("INVALID_RELATIVE_PATH")
    return rel


def read_ref(root: pathlib.Path, ref: dict, *, cap: int = 64 * 1024 * 1024) -> bytes:
    if not isinstance(ref, dict) or set(ref) != {"path", "bytes", "sha256"}:
        raise RuntimeError("REF_SHAPE")
    rel = safe_rel(ref["path"])
    path = root / rel
    cur = root
    for part in pathlib.PurePosixPath(rel).parts:
        cur = cur / part
        st = cur.lstat()
        if stat.S_ISLNK(st.st_mode):
            raise RuntimeError("REF_SYMLINK:" + rel)
    if not path.is_file() or path.stat().st_size > cap:
        raise RuntimeError("REF_FILE_OR_CAP:" + rel)
    raw = path.read_bytes()
    if len(raw) != ref["bytes"] or sha(raw) != ref["sha256"]:
        raise RuntimeError("REF_IDENTITY:" + rel)
    return raw


def exact_ref(root: pathlib.Path, rel: str, size: int, digest: str, cap: int = 64 * 1024 * 1024) -> tuple[bytes, dict]:
    ref = {"path": rel, "bytes": size, "sha256": digest}
    return read_ref(root, ref, cap=cap), ref


def durable_write(path: pathlib.Path, raw: bytes) -> dict:
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    if path.exists() or path.is_symlink():
        if path.is_symlink() or not path.is_file() or path.read_bytes() != raw:
            raise RuntimeError("SIDECAR_DRIFT:" + str(path))
    else:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        try:
            view = memoryview(raw)
            while view:
                n = os.write(fd, view)
                if n <= 0:
                    raise OSError("SHORT_WRITE")
                view = view[n:]
            os.fsync(fd)
        finally:
            os.close(fd)
        dfd = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(dfd)
        finally:
            os.close(dfd)
    return {"path": path.relative_to(CAP).as_posix(), "bytes": len(raw), "sha256": sha(raw)}


def append_event(path: pathlib.Path, event: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    raw = canonical(event)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    try:
        view = memoryview(raw)
        while view:
            n = os.write(fd, view)
            if n <= 0:
                raise OSError("SHORT_WRITE")
            view = view[n:]
        os.fsync(fd)
    finally:
        os.close(fd)
    dfd = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(dfd)
    finally:
        os.close(dfd)


def identity(path: pathlib.Path) -> dict:
    before = path.lstat()
    if not stat.S_ISREG(before.st_mode) or stat.S_ISLNK(before.st_mode) or before.st_nlink != 1:
        raise RuntimeError("MEMBER_NOT_PRIVATE_REGULAR:" + str(path))
    h = hashlib.sha256()
    size = 0
    with path.open("rb") as src:
        for block in iter(lambda: src.read(1024 * 1024), b""):
            h.update(block)
            size += len(block)
    after = path.lstat()
    attrs = ("st_dev", "st_ino", "st_size", "st_mtime_ns", "st_uid", "st_gid", "st_nlink")
    if any(getattr(before, a) != getattr(after, a) for a in attrs) or stat.S_IMODE(before.st_mode) != stat.S_IMODE(after.st_mode):
        raise RuntimeError("MEMBER_CHANGED_DURING_HASH:" + str(path))
    return {"bytes": size, "sha256": h.hexdigest(), "device": before.st_dev, "inode": before.st_ino,
            "mtime_ns": before.st_mtime_ns, "mode": stat.S_IMODE(before.st_mode), "uid": before.st_uid,
            "gid": before.st_gid, "nlink": before.st_nlink}


def load_inventory(root: pathlib.Path) -> tuple[dict, bytes, dict]:
    raw, ref = exact_ref(root, INV_REL, INV_BYTES, INV_SHA)
    inv = json.loads(raw)
    if inv.get("schema_version") != "historical-inactive-build-artifact-inventory-v5" or inv.get("status") != "INACTIVE_BUILD_ARTIFACT_INVENTORY_READY_FOR_ROOT_REVIEW":
        raise RuntimeError("INVENTORY_SCHEMA_OR_STATUS")
    if inv.get("member_count") != EXPECTED_COUNT or inv.get("logical_bytes") != EXPECTED_LOGICAL_BYTES or len(inv.get("members", [])) != EXPECTED_COUNT or sum(r["bytes"] for r in inv["members"]) != EXPECTED_LOGICAL_BYTES:
        raise RuntimeError("INVENTORY_SELECTION_COUNTS")
    paths = [r.get("path") for r in inv["members"]]
    if len(set(paths)) != EXPECTED_COUNT:
        raise RuntimeError("INVENTORY_DUPLICATE_PATH")
    for row in inv["members"]:
        rel = safe_rel(row["path"])
        if not any(rel.startswith(prefix + "/") for prefix in inv["candidate_family_roots"]):
            raise RuntimeError("MEMBER_OUTSIDE_APPROVED_FAMILIES:" + rel)
        if rel in set(inv["current_strict_proof_paths"]) | set(inv["current_native_paths_protected"]) | set(inv["current_toolchain_input_paths"]):
            raise RuntimeError("MEMBER_IS_PROTECTED:" + rel)
        if any(rel.startswith(p + "/") for p in inv["current_w_protected_prefixes"]):
            raise RuntimeError("MEMBER_IS_W_PROTECTED:" + rel)
        if row.get("nlink") != 1:
            raise RuntimeError("MEMBER_LINK_COUNT")
    return inv, raw, ref


def validate_archive_evidence(root: pathlib.Path, review: dict, inv_ref: dict) -> dict:
    # All future-produced proof files are passed as exact refs in the root review.
    refs = {name: review.get(name) for name in (
        "upload_review_ref", "upload_result_ref", "full_get_root_review_ref", "full_get_target_ref",
        "full_get_terminal_ref", "member_audit_ref", "api_root_adoption_ref")}
    if any(not isinstance(ref, dict) for ref in refs.values()):
        raise RuntimeError("REVIEW_EVIDENCE_REFS_MISSING")
    raw = {name: read_ref(root, ref) for name, ref in refs.items()}
    docs = {name: json.loads(body) for name, body in raw.items()}
    upload_review = docs["upload_review_ref"]
    result = docs["upload_result_ref"]
    full_review = docs["full_get_root_review_ref"]
    target = docs["full_get_target_ref"]
    terminal = docs["full_get_terminal_ref"]
    audit = docs["member_audit_ref"]
    adoption = docs["api_root_adoption_ref"]
    if upload_review.get("schema_version") != "inactive-build-artifact-preservation-root-review-v5" or upload_review.get("status") != "ROOT_REVIEWED_INACTIVE_BUILD_ARTIFACT_MULTIPART_PRESERVATION_V5":
        raise RuntimeError("UPLOAD_ROOT_REVIEW_STATUS")
    if upload_review.get("inventory_ref") != inv_ref or upload_review.get("uploader_ref") != {"path": UPLOADER_REL, "bytes": UPLOADER_BYTES, "sha256": UPLOADER_SHA}:
        raise RuntimeError("UPLOAD_REVIEW_INVENTORY_OR_UPLOADER_JOIN")
    if result.get("status") != "MULTIPART_COMPLETE_UPLOAD_ONLY_FULL_GET_PENDING" or result.get("inventory_sha256") != INV_SHA:
        raise RuntimeError("UPLOAD_RESULT_NOT_COMPLETE")
    archive = {k: result.get(k) for k in ("bucket", "key", "etag", "version_id", "archive_bytes", "archive_sha256")}
    if archive != {"bucket": EXPECTED_BUCKET, "key": result.get("key"), "etag": result.get("etag"), "version_id": result.get("version_id"), "archive_bytes": EXPECTED_ARCHIVE_BYTES, "archive_sha256": EXPECTED_ARCHIVE_SHA}:
        raise RuntimeError("UPLOAD_ARCHIVE_IDENTITY")
    if result.get("member_count") != EXPECTED_COUNT or result.get("logical_bytes") != EXPECTED_LOGICAL_BYTES:
        raise RuntimeError("UPLOAD_MEMBER_TOTALS")
    if (full_review.get("schema") != "hosted-exact-archive-readback-root-review-v3" or
        full_review.get("status") != "ROOT_APPROVED_HOSTED_EXACT_ARCHIVE_READBACK_V3" or
        full_review.get("target_manifest_ref") != refs["full_get_target_ref"]):
        raise RuntimeError("FULL_GET_REVIEW_TARGET_JOIN")
    if (target.get("schema") != "hosted-exact-archive-target-v1" or target.get("member_count") != EXPECTED_COUNT or
        target.get("logical_bytes") != EXPECTED_LOGICAL_BYTES or target.get("object", {}).get("bucket") != EXPECTED_BUCKET or
        target.get("object", {}).get("key") != result.get("key") or target.get("object", {}).get("etag") != result.get("etag") or
        target.get("object", {}).get("bytes") != EXPECTED_ARCHIVE_BYTES or target.get("object", {}).get("sha256") != EXPECTED_ARCHIVE_SHA):
        raise RuntimeError("FULL_GET_TARGET_OBJECT_JOIN")
    if (terminal.get("schema") != "hosted-exact-archive-v3-terminal-v1" or terminal.get("status") != "FULL_GET_AND_ALL_MEMBERS_SHA256_VERIFIED" or
        terminal.get("target_manifest_ref") != refs["full_get_target_ref"] or terminal.get("object") != target.get("object") or
        terminal.get("archive_sha256") != EXPECTED_ARCHIVE_SHA or terminal.get("members_verified") != EXPECTED_COUNT or
        terminal.get("logical_bytes_verified") != EXPECTED_LOGICAL_BYTES or terminal.get("get_attempts") != 1 or
        terminal.get("bytes_received") != EXPECTED_ARCHIVE_BYTES or terminal.get("archive_file_written") is not False or
        terminal.get("member_files_extracted") is not False or any(terminal.get(k) is not False for k in ("aws_credentials_used", "query_invoked", "reserve_access"))):
        raise RuntimeError("FULL_GET_TERMINAL_SCOPE_OR_IDENTITY")
    if (audit.get("schema") != "hosted-exact-archive-member-audit-v2" or audit.get("status") != "ALL_MEMBERS_VERIFIED_FROM_FULL_GET" or
        audit.get("object") != target.get("object") or audit.get("member_count") != EXPECTED_COUNT or
        audit.get("logical_bytes") != EXPECTED_LOGICAL_BYTES or terminal.get("member_audit_sha256") != sha(raw["member_audit_ref"]) or
        terminal.get("member_audit_bytes") != len(raw["member_audit_ref"])):
        raise RuntimeError("MEMBER_AUDIT_JOIN")
    audit_rows = audit.get("members")
    local_rows = [{k: row[k] for k in ("path", "bytes", "sha256", "mode", "uid", "gid", "mtime_ns")} for row in json.loads(read_ref(root, inv_ref)) ["members"]]
    if not isinstance(audit_rows, list) or [{k: row.get(k) for k in ("path", "bytes", "sha256", "mode", "uid", "gid", "mtime_ns")} for row in audit_rows] != local_rows:
        raise RuntimeError("MEMBER_AUDIT_INVENTORY_ROWS")
    # The API receipt schema/status are declared by the separate root release review;
    # the receipt must then bind the exact target, terminal and member-audit refs.
    adoption_policy = review.get("api_root_adoption_binding")
    if not isinstance(adoption_policy, dict) or adoption.get("schema") != adoption_policy.get("schema") or adoption.get("status") != adoption_policy.get("status"):
        raise RuntimeError("API_ROOT_ADOPTION_SCHEMA_STATUS")
    if adoption.get("target_manifest_ref") != refs["full_get_target_ref"] or adoption.get("full_get_terminal_ref") != refs["full_get_terminal_ref"] or adoption.get("member_audit_ref") != refs["member_audit_ref"]:
        raise RuntimeError("API_ROOT_ADOPTION_EVIDENCE_JOIN")
    if any(adoption.get(k) is not False for k in ("local_removal", "campaign_admission", "deployment_authorized", "dispatch_authorized", "query_invoked")):
        raise RuntimeError("API_ROOT_ADOPTION_SCOPE")
    if any(review.get(k) is not False for k in ("campaign_admission", "deployment_authorized", "dispatch_authorized", "query_invoked", "remote_archive_removal")):
        raise RuntimeError("RELEASE_REVIEW_FORBIDDEN_FLAGS")
    return {**refs, "archive": archive}


def load_release_review(root: pathlib.Path, review_sha: str) -> tuple[dict, bytes, dict]:
    review_path = root / RELEASE_REVIEW_REL
    if review_path.is_symlink() or not review_path.is_file():
        raise RuntimeError("ROOT_RELEASE_REVIEW_MISSING")
    raw = review_path.read_bytes()
    if sha(raw) != review_sha:
        raise RuntimeError("ROOT_RELEASE_REVIEW_SHA")
    review = json.loads(raw)
    tool_path = pathlib.Path(__file__).resolve()
    tool_raw = tool_path.read_bytes()
    tool_ref = {"path": tool_path.relative_to(root).as_posix(), "bytes": len(tool_raw), "sha256": sha(tool_raw)}
    if (review.get("schema") != "inactive-build-artifact-local-release-review-v5" or
        review.get("status") != "ROOT_REVIEWED_INACTIVE_BUILD_ARTIFACT_LOCAL_RELEASE_V5" or
        review.get("release_authorized") is not True or review.get("release_tool_ref") != tool_ref):
        raise RuntimeError("ROOT_RELEASE_REVIEW_SCOPE_OR_TOOL")
    return review, raw, {"path": RELEASE_REVIEW_REL, "bytes": len(raw), "sha256": sha(raw)}


def validate_current(root: pathlib.Path, inv: dict) -> None:
    strict_ref = inv["current_strict_result_ref"]
    strict_raw = read_ref(root, strict_ref)
    strict = json.loads(strict_raw)
    if strict.get("status") != "QUALIFIED_NATIVE_RUNTIME99_CONTROLLER_SOURCE_TRANSITION":
        raise RuntimeError("CURRENT_STRICT_RESULT_STATUS")
    proof_paths = {r.get("path") for r in strict.get("binding", {}).get("proof_refs", []) if isinstance(r, dict)}
    selected = {r["path"] for r in inv["members"]}
    if selected & proof_paths:
        raise RuntimeError("SELECTED_MEMBER_IS_CURRENT_PROOF")
    build = json.loads(read_ref(root, inv["current_build_manifest_ref"]))
    lam = build["lambda_dir"]
    expected = {
        build["worker_package_path"]: build["package_sha256"],
        build["telemetry_layer_path"]: build["telemetry_layer_sha256"],
        lam + "/bootstrap/bootstrap": build["bootstrap_sha256"],
        lam + "/telemetry-extension/bootstrap": build["extension_sha256"],
        str(pathlib.PurePosixPath(lam).parent / "telemetry-limit-launcher"): build["launcher_sha256"],
    }
    rows = []
    for rel, digest in expected.items():
        ident = identity(root / rel)
        if ident["sha256"] != digest:
            raise RuntimeError("CURRENT_NATIVE_HASH_DRIFT:" + rel)
        rows.append({"path": rel, "bytes": ident["bytes"], "sha256": ident["sha256"]})
    if rows != inv["current_native_artifact_refs"]:
        raise RuntimeError("CURRENT_NATIVE_REF_LIST_DRIFT")
    runtime_index = json.loads(read_ref(root, inv["current_runtime99_index_ref"]))
    if runtime_index.get("source_freeze_sha256") != "99a0fdc081f4435d23820418dc2d0b8ba85c9f2a2e208ce276e8dc2f0078b084" or runtime_index.get("build_manifest_sha256") != "2731cf75f942e937a06d874f624c940b7031f5c4836ddde087cdb0d80fa04b3b":
        raise RuntimeError("RUNTIME99_PARENT_INDEX_DRIFT")


def validate_members(root: pathlib.Path, inv: dict, allowed_missing: set[str] = frozenset()) -> tuple[list[pathlib.Path], list[dict]]:
    paths, rows = [], []
    for row in inv["members"]:
        rel = safe_rel(row["path"])
        p = root / rel
        cur = root
        for part in pathlib.PurePosixPath(rel).parts:
            cur = cur / part
            if cur.is_symlink():
                raise RuntimeError("MEMBER_SYMLINK_COMPONENT:" + rel)
        if not p.exists() and rel in allowed_missing:
            continue
        ident = identity(p)
        expected = {k: row[k] for k in ("bytes", "sha256", "device", "inode", "mtime_ns", "mode", "uid", "gid", "nlink")}
        if ident != expected:
            raise RuntimeError("MEMBER_PREIMAGE_DRIFT:" + rel)
        paths.append(p)
        rows.append({"path": rel, **ident})
    return paths, rows


def no_open_handles(paths: list[pathlib.Path]) -> None:
    for start in range(0, len(paths), 32):
        cp = subprocess.run(["lsof", "-t", *map(str, paths[start:start + 32])], capture_output=True, text=True, check=False)
        if cp.returncode not in (0, 1) or cp.stdout.strip():
            raise RuntimeError("OPEN_HANDLE_OR_LSOF_FAILURE")


def load_events(path: pathlib.Path) -> dict[str, list[dict]]:
    events: dict[str, list[dict]] = {}
    if not path.exists():
        return events
    for line in path.read_text().splitlines():
        if line:
            row = json.loads(line)
            if row.get("path"):
                events.setdefault(row["path"], []).append(row)
    return events


def preflight(root: pathlib.Path, review_sha: str) -> dict:
    inv, inv_raw, inv_ref = load_inventory(root)
    review, review_raw, review_ref = load_release_review(root, review_sha)
    if review.get("inventory_ref") != inv_ref:
        raise RuntimeError("RELEASE_INVENTORY_JOIN")
    ev = validate_archive_evidence(root, review, inv_ref)
    if review.get("archive") != ev["archive"] or review.get("archive_sha256") != EXPECTED_ARCHIVE_SHA or review.get("archive_bytes") != EXPECTED_ARCHIVE_BYTES:
        raise RuntimeError("RELEASE_ARCHIVE_BINDING")
    if review.get("member_count") != EXPECTED_COUNT or review.get("logical_bytes") != EXPECTED_LOGICAL_BYTES:
        raise RuntimeError("RELEASE_SCOPE_TOTALS")
    validate_current(root, inv)
    run_dir = root / RELEASE_REL / "run-v1"
    journal = run_dir / "operations.jsonl"
    events = load_events(journal)
    allowed_missing = {p for p, rows in events.items() if any(e.get("status") == "UNLINK_STARTED" for e in rows)}
    paths, present = validate_members(root, inv, allowed_missing)
    no_open_handles(paths)
    free = os.statvfs(root).f_bavail * os.statvfs(root).f_frsize
    removed_started = len(inv["members"]) - len(paths)
    return {"status": "V5_RELEASE_PREFLIGHT_OK_NO_UNLINK", "inventory_ref": inv_ref,
            "root_release_review_ref": review_ref, "present_members": len(paths),
            "members_with_prior_unlink_intent": removed_started, "logical_bytes": EXPECTED_LOGICAL_BYTES,
            "free_bytes_observed": free, "floor_bytes": FLOOR_BYTES, "floor_satisfied": free >= FLOOR_BYTES,
            "archive": ev["archive"], "member_identity_rows": present, "evidence_refs": ev}


def release(root: pathlib.Path, review_sha: str, execute: bool) -> dict:
    result = preflight(root, review_sha)
    if not execute:
        return result
    inv, inv_raw, inv_ref = load_inventory(root)
    review, review_raw, review_ref = load_release_review(root, review_sha)
    evidence = validate_archive_evidence(root, review, inv_ref)
    run_dir = root / RELEASE_REL / "run-v1"
    # Refuse symlinked or unexpected parent paths before creating recovery records.
    for p in (root / BASE, root / RELEASE_REL, run_dir):
        if p.exists() and p.is_symlink():
            raise RuntimeError("RELEASE_DIR_SYMLINK")
    inv_copy = durable_write(run_dir / "inventory-v5.json", inv_raw)
    proof_sidecars = {}
    for key, ref in evidence.items():
        if key == "archive":
            continue
        raw = read_ref(root, ref)
        proof_sidecars[key.replace("_ref", "") + ".json"] = durable_write(run_dir / (key.replace("_ref", "") + ".json"), raw)
    restore = {"schema": "inactive-build-artifact-v5-remote-restore-sidecar-v1",
        "status": "EXACT_V5_ARCHIVE_FULL_GET_AND_MEMBER_AUDIT_VERIFIED",
        "archive": evidence["archive"], "inventory_ref": inv_ref, "inventory_copy_ref": inv_copy,
        "proof_sidecars": proof_sidecars, "restore_method": "GET the exact bucket/key/version with ExpectedBucketOwner; verify compressed byte count and SHA, then verify all 22 tar members against inventory-v5.json before restoring any member; restore each path atomically with recorded mode, uid, gid, and mtime, then verify SHA/stat.",
        "local_removal_authorized": False, "campaign_admission": False, "deployment_authorized": False,
        "dispatch_authorized": False, "query_invoked": False}
    restore_ref = durable_write(run_dir / "remote-restore-sidecar-v1.json", canonical(restore))
    started = {"schema": "inactive-build-artifact-v5-release-started-v1",
        "status": "RELEASE_INTENT_DURABLE_NO_MEMBER_UNLINKED_YET", "inventory_ref": inv_ref,
        "inventory_copy_ref": inv_copy, "release_review_ref": review_ref, "release_review_sha256": review_sha,
        "archive": evidence["archive"], "restore_sidecar_ref": restore_ref, "member_count": EXPECTED_COUNT,
        "logical_bytes": EXPECTED_LOGICAL_BYTES, "campaign_admission": False, "deployment_authorized": False,
        "dispatch_authorized": False, "query_invoked": False, "started_utc": utc()}
    durable_write(run_dir / "STARTED.json", canonical(started))
    journal = run_dir / "operations.jsonl"
    if not journal.exists():
        append_event(journal, {"status": "RELEASE_STARTED_AFTER_SIDECARS_DURABLE", "utc": utc(),
            "inventory_sha256": INV_SHA, "archive_sha256": EXPECTED_ARCHIVE_SHA,
            "member_count": EXPECTED_COUNT, "logical_bytes": EXPECTED_LOGICAL_BYTES})
    try:
        events = load_events(journal)
        for row in inv["members"]:
            rel = row["path"]
            path = root / rel
            rows = events.get(rel, [])
            done = any(x.get("status") in ("UNLINK_COMPLETED", "UNLINK_RECONCILED_ABSENT_AFTER_STARTED") for x in rows)
            started_before = any(x.get("status") == "UNLINK_STARTED" for x in rows)
            if done:
                if path.exists() or path.is_symlink():
                    raise RuntimeError("UNLINKED_MEMBER_REAPPEARED:" + rel)
                continue
            if not path.exists():
                if not started_before:
                    raise RuntimeError("UNEXPLAINED_MISSING_MEMBER:" + rel)
                append_event(journal, {"status": "UNLINK_RECONCILED_ABSENT_AFTER_STARTED", "path": rel,
                    "bytes": row["bytes"], "sha256": row["sha256"], "utc": utc()})
                events.setdefault(rel, []).append({"status": "UNLINK_RECONCILED_ABSENT_AFTER_STARTED"})
                continue
            validate_current(root, inv)
            ident = identity(path)
            expected = {k: row[k] for k in ("bytes", "sha256", "device", "inode", "mtime_ns", "mode", "uid", "gid", "nlink")}
            if ident != expected:
                raise RuntimeError("MEMBER_CHANGED_BEFORE_UNLINK:" + rel)
            no_open_handles([path])
            append_event(journal, {"status": "UNLINK_STARTED", "path": rel, "bytes": row["bytes"],
                "sha256": row["sha256"], "identity": ident, "utc": utc()})
            path.unlink()
            dfd = os.open(path.parent, os.O_RDONLY)
            try:
                os.fsync(dfd)
            finally:
                os.close(dfd)
            append_event(journal, {"status": "UNLINK_COMPLETED", "path": rel, "bytes": row["bytes"],
                "sha256": row["sha256"], "utc": utc()})
            events.setdefault(rel, []).extend([{"status": "UNLINK_STARTED"}, {"status": "UNLINK_COMPLETED"}])
        validate_current(root, inv)
        free = os.statvfs(root).f_bavail * os.statvfs(root).f_frsize
        status = "ALL_MEMBERS_RELEASED_RECOVERABLE_FROM_VERIFIED_REMOTE_ARCHIVE" if free >= FLOOR_BYTES else "ALL_MEMBERS_RELEASED_CAMPAIGN_CACHE_HOLD_REMAINS"
        terminal = {"schema": "inactive-build-artifact-v5-release-terminal-v1", "status": status,
            "member_count": EXPECTED_COUNT, "logical_bytes": EXPECTED_LOGICAL_BYTES,
            "free_bytes_after": free, "floor_bytes": FLOOR_BYTES, "floor_satisfied": free >= FLOOR_BYTES,
            "archive_sha256": EXPECTED_ARCHIVE_SHA, "campaign_admission": False,
            "deployment_authorized": False, "dispatch_authorized": False, "query_invoked": False,
            "completed_utc": utc()}
        durable_write(run_dir / "terminal.json", canonical(terminal))
        append_event(journal, {"status": status, "utc": terminal["completed_utc"], "free_bytes_after": free,
            "floor_satisfied": terminal["floor_satisfied"], "archive_sha256": EXPECTED_ARCHIVE_SHA})
        return terminal
    except Exception as exc:
        failure = {"schema": "inactive-build-artifact-v5-release-terminal-v1", "status": "PARTIAL_RELEASE_REQUIRES_RECONCILIATION",
            "failure_type": type(exc).__name__, "failure": str(exc), "inventory_sha256": INV_SHA,
            "archive_sha256": EXPECTED_ARCHIVE_SHA, "campaign_admission": False, "deployment_authorized": False,
            "dispatch_authorized": False, "query_invoked": False, "failed_utc": utc()}
        durable_write(run_dir / "terminal.json", canonical(failure))
        append_event(journal, {"status": failure["status"], "utc": failure["failed_utc"],
            "failure_type": failure["failure_type"], "failure": failure["failure"]})
        raise


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--root-release-review-sha256", required=True)
    ap.add_argument("--execute", action="store_true")
    args = ap.parse_args()
    try:
        result = release(CAP, args.root_release_review_sha256, args.execute)
        print(json.dumps({k: v for k, v in result.items() if k != "member_identity_rows"}, sort_keys=True))
        return 0
    except Exception as exc:
        print(f"V5_LOCAL_RELEASE_REFUSED:{type(exc).__name__}:{exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
