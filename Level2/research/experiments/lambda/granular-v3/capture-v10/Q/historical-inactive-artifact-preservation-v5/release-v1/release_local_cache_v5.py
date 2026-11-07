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
UPLOAD_REVIEW_BYTES = 3271
UPLOAD_REVIEW_SHA = "c4f4c5799823fa02de885ef5c08fc079eb688cc5ae7c8f7aec0d5d02f5b27055"
UPLOAD_RESULT_REL = BASE + "/upload-run-v1/result-v1.json"
UPLOAD_RESULT_BYTES = 1040
UPLOAD_RESULT_SHA = "b8697f844c3dd41e48ef343b8e85f3881ec82795f166ac69bd75840d94d26485"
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
HOSTED_PROOF_SCHEMA = "root-verified-hosted-v5-full-get-v1"
HOSTED_PROOF_STATUS = "ROOT_VERIFIED_V5_FULL_GET_AND_ALL_22_MEMBERS"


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
        try:
            st = cur.lstat()
        except OSError:
            raise RuntimeError("REF_COMPONENT_UNAVAILABLE:" + rel) from None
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
    raw = (json.dumps(event, sort_keys=True, separators=(",", ":")) + "\n").encode()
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
    if inv.get("schema_version") != "historical-inactive-build-artifact-preservation-plan-v5" or inv.get("status") != "LOCAL_INVENTORY_PREPARED_NOT_UPLOADED_NOT_RELEASED":
        raise RuntimeError("INVENTORY_SCHEMA_OR_STATUS")
    if inv.get("member_count") != EXPECTED_COUNT or inv.get("logical_bytes") != EXPECTED_LOGICAL_BYTES or len(inv.get("members", [])) != EXPECTED_COUNT or sum(r["bytes"] for r in inv["members"]) != EXPECTED_LOGICAL_BYTES:
        raise RuntimeError("INVENTORY_SELECTION_COUNTS")
    paths = [r.get("path") for r in inv["members"]]
    if len(set(paths)) != EXPECTED_COUNT:
        raise RuntimeError("INVENTORY_DUPLICATE_PATH")
    for row in inv["members"]:
        rel = safe_rel(row["path"])
        if rel in set(inv["current_strict_proof_paths"]) | set(inv["current_native_paths_protected"]) | set(inv["current_toolchain_input_paths"]):
            raise RuntimeError("MEMBER_IS_PROTECTED:" + rel)
        if any(rel.startswith(p + "/") for p in inv["current_w_protected_prefixes"]):
            raise RuntimeError("MEMBER_IS_W_PROTECTED:" + rel)
        if not any(rel.startswith(prefix + "/") for prefix in inv["candidate_family_roots"]):
            raise RuntimeError("MEMBER_OUTSIDE_APPROVED_FAMILIES:" + rel)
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
    if refs["upload_review_ref"] != {"path": UPLOAD_REVIEW_REL, "bytes": UPLOAD_REVIEW_BYTES, "sha256": UPLOAD_REVIEW_SHA}:
        raise RuntimeError("UPLOAD_REVIEW_PIN")
    if upload_review.get("inventory_ref") != inv_ref or upload_review.get("uploader_ref") != {"path": UPLOADER_REL, "bytes": UPLOADER_BYTES, "sha256": UPLOADER_SHA}:
        raise RuntimeError("UPLOAD_REVIEW_INVENTORY_OR_UPLOADER_JOIN")
    if (upload_review.get("bucket") != EXPECTED_BUCKET or upload_review.get("region") != EXPECTED_REGION or
        upload_review.get("account") != EXPECTED_ACCOUNT or upload_review.get("profile") != EXPECTED_PROFILE or
        upload_review.get("campaign_admission") is not False or upload_review.get("deployment_authorized") is not False or
        upload_review.get("dispatch_authorized") is not False or upload_review.get("query_invoked") is not False or
        upload_review.get("local_removal") is not False):
        raise RuntimeError("UPLOAD_REVIEW_SCOPE")
    if (upload_review.get("expected_counted_archive_bytes") != EXPECTED_ARCHIVE_BYTES or
        upload_review.get("expected_counted_archive_sha256") != EXPECTED_ARCHIVE_SHA or
        upload_review.get("key_prefix") is None or not result.get("key", "").startswith(upload_review["key_prefix"])):
        raise RuntimeError("UPLOAD_REVIEW_ARCHIVE_PIN")
    if result.get("status") != "MULTIPART_COMPLETE_UPLOAD_ONLY_FULL_GET_PENDING" or result.get("inventory_sha256") != INV_SHA:
        raise RuntimeError("UPLOAD_RESULT_NOT_COMPLETE")
    archive = {k: result.get(k) for k in ("bucket", "key", "etag", "version_id", "archive_bytes", "archive_sha256")}
    if archive != {"bucket": EXPECTED_BUCKET, "key": result.get("key"), "etag": result.get("etag"), "version_id": result.get("version_id"), "archive_bytes": EXPECTED_ARCHIVE_BYTES, "archive_sha256": EXPECTED_ARCHIVE_SHA}:
        raise RuntimeError("UPLOAD_ARCHIVE_IDENTITY")
    if result.get("member_count") != EXPECTED_COUNT or result.get("logical_bytes") != EXPECTED_LOGICAL_BYTES:
        raise RuntimeError("UPLOAD_MEMBER_TOTALS")
    prefix = "campaigns/lambda-granular-v3-capture-r10/qualification/retired-build-artifacts-v5/" + INV_SHA + "/"
    suffix = result.get("key", "")[len(prefix):] if isinstance(result.get("key"), str) and result["key"].startswith(prefix) else ""
    if not suffix or len(suffix.split("/")) != 2 or any(x in ("", ".", "..") for x in suffix.split("/")):
        raise RuntimeError("UPLOAD_KEY_SCOPE")
    if any(result.get(k) is not False for k in ("campaign_admission", "deployment_authorized", "dispatch_authorized", "query_invoked", "local_removal", "native_recompiled_by_archiver")):
        raise RuntimeError("UPLOAD_RESULT_FORBIDDEN_FLAGS")
    if (full_review.get("schema") != "hosted-exact-archive-readback-root-review-v3" or
        full_review.get("status") != "ROOT_APPROVED_HOSTED_EXACT_ARCHIVE_READBACK_V3" or
        full_review.get("target_manifest_ref") != refs["full_get_target_ref"] or
        full_review.get("member_manifest_ref") != inv_ref or full_review.get("target_object") != target.get("object") or
        full_review.get("get_only_authorized") is not True or
        any(full_review.get(k) is not False for k in ("local_removal", "campaign_admission", "deployment_authorized", "query_invoked", "aws_credentials_used", "head_authorized", "put_authorized", "delete_authorized", "lambda_invocation", "reserve_access"))):
        raise RuntimeError("FULL_GET_REVIEW_TARGET_JOIN")
    if (target.get("schema") != "hosted-exact-archive-target-v1" or target.get("status") != "TARGET_BYTES_PINNED_PENDING_ROOT_REVIEW" or target.get("member_count") != EXPECTED_COUNT or
        target.get("logical_bytes") != EXPECTED_LOGICAL_BYTES or target.get("object", {}).get("bucket") != EXPECTED_BUCKET or
        target.get("object", {}).get("region") != EXPECTED_REGION or target.get("object", {}).get("expected_bucket_owner") != EXPECTED_ACCOUNT or
        target.get("object", {}).get("key") != result.get("key") or target.get("object", {}).get("etag") != result.get("etag") or
        target.get("object", {}).get("version_id") != result.get("version_id") or target.get("object", {}).get("bytes") != EXPECTED_ARCHIVE_BYTES or target.get("object", {}).get("sha256") != EXPECTED_ARCHIVE_SHA or
        target.get("member_manifest_ref") != inv_ref):
        raise RuntimeError("FULL_GET_TARGET_OBJECT_JOIN")
    upload_evidence = target.get("upload_evidence_refs")
    if (not isinstance(upload_evidence, list) or refs["upload_review_ref"] not in upload_evidence or
        refs["upload_result_ref"] not in upload_evidence or upload_review.get("uploader_ref") not in upload_evidence or
        full_review.get("upload_evidence_refs") != upload_evidence):
        raise RuntimeError("FULL_GET_UPLOAD_EVIDENCE_JOIN")
    for ref in upload_evidence:
        read_ref(root, ref)
    if (terminal.get("schema") != "hosted-exact-archive-v3-terminal-v1" or terminal.get("status") != "FULL_GET_AND_ALL_MEMBERS_SHA256_VERIFIED" or
        terminal.get("target_manifest_ref") != refs["full_get_target_ref"] or terminal.get("object") != target.get("object") or
        terminal.get("root_review_sha256") != refs["full_get_root_review_ref"]["sha256"] or terminal.get("root_review_path") != refs["full_get_root_review_ref"]["path"] or
        terminal.get("archive_sha256") != EXPECTED_ARCHIVE_SHA or terminal.get("members_verified") != EXPECTED_COUNT or
        terminal.get("logical_bytes_verified") != EXPECTED_LOGICAL_BYTES or terminal.get("get_attempts") != 1 or
        terminal.get("bytes_received") != EXPECTED_ARCHIVE_BYTES or terminal.get("archive_file_written") is not False or
        terminal.get("member_files_extracted") is not False or any(terminal.get(k) is not False for k in ("aws_credentials_used", "query_invoked", "reserve_access")) or
        any(terminal.get(k) != 0 for k in ("head_attempts", "put_attempts", "delete_attempts", "lambda_invocations"))):
        raise RuntimeError("FULL_GET_TERMINAL_SCOPE_OR_IDENTITY")
    if (audit.get("schema") != "hosted-exact-archive-member-audit-v2" or audit.get("status") != "ALL_MEMBERS_VERIFIED_FROM_FULL_GET" or
        audit.get("object") != target.get("object") or audit.get("member_count") != EXPECTED_COUNT or
        audit.get("logical_bytes") != EXPECTED_LOGICAL_BYTES or terminal.get("member_audit_sha256") != sha(raw["member_audit_ref"]) or
        terminal.get("member_audit_bytes") != len(raw["member_audit_ref"])):
        raise RuntimeError("MEMBER_AUDIT_JOIN")
    audit_rows = audit.get("members")
    local_rows = [{k: row[k] for k in ("path", "bytes", "sha256")} for row in json.loads(read_ref(root, inv_ref))["members"]]
    if not isinstance(audit_rows, list) or [{k: row.get(k) for k in ("path", "bytes", "sha256")} for row in audit_rows] != local_rows:
        raise RuntimeError("MEMBER_AUDIT_INVENTORY_ROWS")
    # The API receipt schema/status are declared by the separate root release review;
    # the receipt must then bind the exact target, terminal and member-audit refs.
    adoption_policy = review.get("api_root_adoption_binding")
    if not isinstance(adoption_policy, dict) or adoption.get("schema") != adoption_policy.get("schema") or adoption.get("status") != adoption_policy.get("status"):
        raise RuntimeError("API_ROOT_ADOPTION_SCHEMA_STATUS")
    if (adoption.get("schema") != HOSTED_PROOF_SCHEMA or adoption.get("status") != HOSTED_PROOF_STATUS or
        adoption.get("target_manifest_ref") != refs["full_get_target_ref"] or adoption.get("terminal_ref") != refs["full_get_terminal_ref"] or
        adoption.get("member_audit_ref") != refs["member_audit_ref"] or adoption.get("root_review_ref") != refs["full_get_root_review_ref"]):
        raise RuntimeError("API_ROOT_ADOPTION_EVIDENCE_JOIN")
    if any(adoption.get(k) is not False for k in ("local_release_authorized", "campaign_admission", "query_invoked")) or any(
        k in adoption and adoption.get(k) is not False for k in ("deployment_authorized", "dispatch_authorized")):
        raise RuntimeError("API_ROOT_ADOPTION_SCOPE")
    for key in ("artifact_metadata_ref", "artifact_zip_ref", "run_metadata_ref"):
        if not isinstance(adoption.get(key), dict):
            raise RuntimeError("API_ROOT_ADOPTION_ARTIFACT_REFS")
    metadata = json.loads(read_ref(root, adoption["artifact_metadata_ref"], cap=2 * 1024 * 1024))
    zip_ref = adoption["artifact_zip_ref"]
    run = json.loads(read_ref(root, adoption["run_metadata_ref"], cap=4 * 1024 * 1024))
    if (metadata.get("total_count") != 1 or len(metadata.get("artifacts", [])) != 1 or
        metadata["artifacts"][0].get("size_in_bytes") != zip_ref.get("bytes") or
        metadata["artifacts"][0].get("digest") != "sha256:" + zip_ref.get("sha256") or
        metadata["artifacts"][0].get("workflow_run", {}).get("id") != adoption.get("run_id") or
        metadata["artifacts"][0].get("workflow_run", {}).get("head_sha") != adoption.get("head_sha")):
        raise RuntimeError("API_ROOT_ADOPTION_ARTIFACT_METADATA_JOIN")
    if (run.get("id") != adoption.get("run_id") or run.get("head_sha") != adoption.get("head_sha") or
        run.get("workflow_id") != 408424526 or run.get("event") != "workflow_dispatch" or run.get("conclusion") != "success"):
        raise RuntimeError("API_ROOT_ADOPTION_RUN_METADATA_JOIN")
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
    tool_ref = review.get("release_tool_ref")
    if not isinstance(tool_ref, dict) or tool_ref.get("path") != RELEASE_REL + "/release_local_cache_v5.py":
        raise RuntimeError("RELEASE_TOOL_REF_SHAPE")
    read_ref(root, tool_ref)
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
    generation = runtime_index.get("generation", {})
    if generation.get("source_freeze_sha256") != "99a0fdc081f4435d23820418dc2d0b8ba85c9f2a2e208ce276e8dc2f0078b084" or generation.get("build_manifest_sha256") != "2731cf75f942e937a06d874f624c940b7031f5c4836ddde087cdb0d80fa04b3b" or generation.get("worker_package_sha256") != "abb21034d154c6129e7dd73bfd63cc4e29f4f91759c0ac7245ac3daa375d1aad" or generation.get("telemetry_layer_sha256") != "eba0ae73fd2ec7a82d466fab5e705ae3e3a6ec94d5fdda2e679349fffe00224a":
        raise RuntimeError("RUNTIME99_PARENT_INDEX_DRIFT")
    freeze_path = root / "evidence/source/freeze.json"
    if freeze_path.is_symlink() or not freeze_path.is_file() or freeze_path.stat().st_size > 32 * 1024 * 1024:
        raise RuntimeError("CURRENT_CONTROLLER_FREEZE_UNAVAILABLE")
    freeze_raw = freeze_path.read_bytes()
    if sha(freeze_raw) != inv["current_controller_source_freeze_sha256"]:
        raise RuntimeError("CURRENT_CONTROLLER_FREEZE_DRIFT")
    for ref in strict.get("binding", {}).get("proof_refs", []):
        if not isinstance(ref, dict) or not {"path", "bytes", "sha256"}.issubset(ref):
            raise RuntimeError("CURRENT_STRICT_PROOF_REF_SHAPE")
        read_ref(root, {k: ref[k] for k in ("path", "bytes", "sha256")}, cap=128 * 1024 * 1024)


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
    if (run_dir / "terminal.json").exists() or (run_dir / "terminal.json").is_symlink():
        raise RuntimeError("PRIOR_TERMINAL_REQUIRES_MANUAL_RECONCILIATION")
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
    started_path = run_dir / "STARTED.json"
    started_raw = canonical(started)
    if started_path.exists():
        if started_path.is_symlink() or not started_path.is_file():
            raise RuntimeError("STARTED_RECEIPT_INVALID")
        prior_started = json.loads(started_path.read_bytes())
        stable = ("schema", "status", "inventory_ref", "inventory_copy_ref", "release_review_ref",
                  "release_review_sha256", "archive", "restore_sidecar_ref", "member_count", "logical_bytes",
                  "campaign_admission", "deployment_authorized", "dispatch_authorized", "query_invoked")
        if any(prior_started.get(k) != started.get(k) for k in stable):
            raise RuntimeError("STARTED_RECEIPT_DRIFT")
    else:
        durable_write(started_path, started_raw)
    # Recheck all 22 members and every live guard immediately before the first
    # unlink; the earlier read-only preflight is not treated as a lock.
    validate_current(root, inv)
    all_paths, _ = validate_members(root, inv)
    no_open_handles(all_paths)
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
