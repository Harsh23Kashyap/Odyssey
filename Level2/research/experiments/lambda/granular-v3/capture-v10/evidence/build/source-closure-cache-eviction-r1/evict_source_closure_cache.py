#!/usr/bin/env python3
"""Preflight or evict only pinned, remotely full-GET-verified old build caches.

Default is read-only. --execute is root-controlled and performs no network I/O:
it writes an fsynced restore-pointer/intent before unlinking only the exact
single-link files in plan.json. The selected source/build bundle tarballs and
three superseded artifact directories remain recoverable from their pinned
S3 full-GET references; all inventories, receipts, manifests, and history stay.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import stat
import sys
from typing import Any

HERE = Path(__file__).resolve().parent
CAPTURE = HERE.parents[2]
PLAN = HERE / "plan.json"
PLAN_SHA = "ebf76b4a6b67fe5ef3ae04b71541bdd6249a7478195bfda26f6b701ed4e50b22"
TRANSACTIONS = HERE / "transactions" / PLAN_SHA


class Refusal(ValueError):
    pass


def need(condition: bool, code: str) -> None:
    if not condition:
        raise Refusal(code)


def sha_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def canonical(value: Any) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                       allow_nan=False) + "\n").encode()


def safe_path(relative: str) -> Path:
    rel = PurePosixPath(relative)
    need(bool(rel.parts) and not rel.is_absolute() and ".." not in rel.parts,
         "UNSAFE_RELATIVE_PATH:" + relative)
    path = CAPTURE.joinpath(*rel.parts)
    cursor = CAPTURE
    need(not cursor.is_symlink(), "CAPTURE_ROOT_SYMLINK")
    for part in rel.parts:
        cursor /= part
        need(not cursor.is_symlink(), "SYMLINK_PATH_COMPONENT:" + relative)
    return path


def read_plan() -> dict[str, Any]:
    need(PLAN.is_file() and not PLAN.is_symlink() and sha_file(PLAN) == PLAN_SHA,
         "PLAN_PIN_MISMATCH")
    value = json.loads(PLAN.read_bytes())
    need(value.get("status") == "FIXED_REMOTE_VERIFIED_OLD_SOURCE_BUILD_CACHE_EVICTION_PLAN_NOT_APPLIED"
         and value.get("root_marker") == "capture-v10"
         and value.get("selected_path_count") == 23
         and value.get("archive_bundle_count") == 8
         and value.get("artifact_member_count") == 15,
         "PLAN_SUBJECT_MISMATCH")
    need(sha_file(CAPTURE / "evidence/build/manifest.json") == value["root_active_build_manifest_sha256"],
         "ACTIVE_BUILD_MANIFEST_CHANGED")
    return value


def proof_for_archive(item: dict[str, Any]) -> dict[str, Any]:
    archive = safe_path(item["path"])
    receipt_path = safe_path(item["receipt_path"])
    verification_path = safe_path(item["verification_path"])
    inventory_path = safe_path(item["inventory_path"])
    need(receipt_path.is_file() and sha_file(receipt_path) == item["receipt_sha256"],
         "ARCHIVE_RECEIPT_CHANGED:" + item["id"])
    need(verification_path.is_file() and sha_file(verification_path) == item["verification_sha256"],
         "ARCHIVE_VERIFICATION_CHANGED:" + item["id"])
    need(inventory_path.is_file() and sha_file(inventory_path) == item["inventory_sha256"],
         "ARCHIVE_INVENTORY_CHANGED:" + item["id"])
    receipt = json.loads(receipt_path.read_bytes())
    verification = json.loads(verification_path.read_bytes())
    need(receipt.get("status") == item["receipt_status"], "ARCHIVE_RECEIPT_STATUS:" + item["id"])
    need(verification.get("status") == item["verification_status"],
         "ARCHIVE_VERIFICATION_STATUS:" + item["id"])
    if item["kind"] == "SOURCE_DELTA":
        need(receipt.get("status") == "DELTA_AND_INVENTORY_FULL_GET_VERIFIED"
             and verification.get("status") == "ALL_DELTA_S3_OBJECTS_FULL_GET_VERIFIED",
             "DELTA_FULL_GET_STATUS_REQUIRED")
        objects = receipt.get("objects", [])
        bundle_field = "delta_bundle_sha256"
    else:
        need(receipt.get("status") == "S3_FULL_GET_VERIFIED"
             and verification.get("status") == "ALL_S3_OBJECTS_FULL_GET_VERIFIED",
             "SOURCE_CLOSURE_FULL_GET_STATUS_REQUIRED")
        objects = receipt.get("s3_objects", [])
        bundle_field = "bundle_sha256"
    remote = item["remote_reference"]
    row = item["full_get_receipt"]
    need(isinstance(row, dict) and row.get("full_get_sha256_verified") is True,
         "BUNDLE_OBJECT_NOT_FULL_GET_VERIFIED:" + item["id"])
    need(row in objects, "BUNDLE_PROOF_ROW_MISSING:" + item["id"])
    need((remote.get("key"), remote.get("sha256"), remote.get("bytes"), remote.get("version_id"))
         == (row.get("key"), row.get("sha256"), row.get("bytes"), row.get("version_id")),
         "REMOTE_BUNDLE_REFERENCE_MISMATCH:" + item["id"])
    need(remote.get("bucket") == receipt.get("s3_bucket"), "REMOTE_BUNDLE_BUCKET_MISMATCH:" + item["id"])
    need(remote.get("sha256") == item["sha256"] and remote.get("bytes") == item["bytes"],
         "LOCAL_REMOTE_BUNDLE_IDENTITY_MISMATCH:" + item["id"])
    need(verification.get(bundle_field) == remote.get("sha256"),
         "VERIFICATION_BUNDLE_HASH_MISMATCH:" + item["id"])
    need(verification.get("receipt_sha256") == item["receipt_sha256"],
         "REMOTE_RECEIPT_HASH_BINDING_MISMATCH:" + item["id"])
    receipt_get = verification.get("receipt_full_get")
    need(isinstance(receipt_get, dict) and receipt_get.get("full_get_sha256_verified") is True
         and receipt_get.get("sha256") == item["receipt_sha256"],
         "UPLOAD_RECEIPT_NOT_FULL_GET_VERIFIED:" + item["id"])
    return {"archive": archive, "receipt": receipt, "verification": verification,
            "inventory": json.loads(inventory_path.read_bytes())}


def validate_local_file(relative: str, expected_sha: str, expected_bytes: int,
                        expected_links: int, allow_absent: bool) -> dict[str, Any]:
    path = safe_path(relative)
    if not path.exists():
        need(allow_absent, "CACHE_FILE_MISSING_WITHOUT_PRIOR_INTENT:" + relative)
        return {"path": relative, "present": False, "bytes": expected_bytes,
                "sha256": expected_sha, "link_count": 0}
    st = path.lstat()
    need(stat.S_ISREG(st.st_mode) and not path.is_symlink(), "CACHE_FILE_NOT_REGULAR:" + relative)
    need(st.st_nlink == expected_links == 1, "CACHE_FILE_LINK_COUNT_CHANGED:" + relative)
    need(st.st_size == expected_bytes and sha_file(path) == expected_sha,
         "CACHE_FILE_IDENTITY_CHANGED:" + relative)
    return {"path": relative, "present": True, "bytes": st.st_size,
            "sha256": expected_sha, "link_count": st.st_nlink,
            "device": st.st_dev, "inode": st.st_ino}


def validate_artifact(item: dict[str, Any], archive_items: dict[str, dict[str, Any]],
                      allow_absent: bool = False) -> dict[str, Any]:
    ident = item["source_closure_id"]
    archive_item = archive_items.get(ident)
    need(archive_item is not None and archive_item["kind"] == "SOURCE_BUILD_CLOSURE",
         "ARTIFACT_HAS_NO_FULL_BUILD_CLOSURE:" + item["path"])
    checked = proof_for_archive(archive_item)
    invrow = [row for row in checked["inventory"].get("members", []) if row.get("path") == item["path"]]
    need(len(invrow) == 1 and invrow[0].get("sha256") == item["sha256"]
         and invrow[0].get("bytes") == item["bytes"],
         "ARTIFACT_NOT_BOUND_TO_ARCHIVED_SOURCE_BUILD_CLOSURE:" + item["path"])
    need(item.get("inventory_path") == archive_item["inventory_path"]
         and item.get("inventory_sha256") == archive_item["inventory_sha256"]
         and item.get("source_archive_path") == archive_item["path"]
         and item.get("source_archive_sha256") == archive_item["sha256"]
         and item.get("source_archive_remote_reference") == archive_item["remote_reference"],
         "ARTIFACT_RESTORE_REFERENCE_MISMATCH:" + item["path"])
    return validate_local_file(item["path"], item["sha256"], item["bytes"],
                               item["link_count"], allow_absent=allow_absent)


def validate_plan(value: dict[str, Any], allow_intended_absent: bool = False) -> dict[str, Any]:
    archive_items = {item["id"]: item for item in value["items"]}
    need(len(archive_items) == len(value["items"]), "DUPLICATE_ARCHIVE_ID")
    inode_ids = set()
    observed_bytes = 0
    validated = []
    # Validate every source-closure receipt and object proof before local files.
    proof_cache = {}
    for item in value["items"]:
        proof_cache[item["id"]] = proof_for_archive(item)
        row = validate_local_file(item["path"], item["sha256"], item["bytes"],
                                  item["link_count"], allow_absent=allow_intended_absent)
        if row["present"]:
            identity = (row["device"], row["inode"])
            need(identity not in inode_ids, "DUPLICATE_LOCAL_INODE:" + row["path"])
            inode_ids.add(identity)
            observed_bytes += row["bytes"]
        validated.append(row)
    for item in value["artifacts"]:
        row = validate_artifact(item, archive_items, allow_absent=allow_intended_absent)
        if row["present"]:
            identity = (row["device"], row["inode"])
            need(identity not in inode_ids, "DUPLICATE_LOCAL_INODE:" + row["path"])
            inode_ids.add(identity)
            observed_bytes += row["bytes"]
        validated.append(row)
    if allow_intended_absent:
        progress_dir = TRANSACTIONS / "removed"
        intent_path = TRANSACTIONS / "intent.json"
        pointer_path = TRANSACTIONS / "restore-pointers.json"
        need(intent_path.is_file() and not intent_path.is_symlink(), "PRIOR_INTENT_MISSING")
        intent = json.loads(intent_path.read_bytes())
        need(intent.get("plan_sha256") == PLAN_SHA and intent.get("remote_delete") is False,
             "PRIOR_INTENT_MISMATCH")
        need(pointer_path.is_file() and not pointer_path.is_symlink()
             and sha_file(pointer_path) == intent.get("restore_pointers_sha256"),
             "PRIOR_RESTORE_POINTER_MISMATCH")
        for row in validated:
            if row["present"]:
                continue
            progress = progress_dir / (hashlib.sha256(row["path"].encode()).hexdigest() + ".json")
            need(progress.is_file() and not progress.is_symlink(), "MISSING_CACHE_WITHOUT_PROGRESS:" + row["path"])
            proof = json.loads(progress.read_bytes())
            need(proof.get("status") == "LOCAL_CACHE_COPY_EVICTED_REMOTE_RETAINED"
                 and proof.get("path") == row["path"] and proof.get("bytes") == row["bytes"]
                 and proof.get("sha256") == row["sha256"]
                 and proof.get("restore_pointers_sha256") == intent.get("restore_pointers_sha256"),
                 "CACHE_PROGRESS_MISMATCH:" + row["path"])
    expected_present = (sum(row["bytes"] for row in validated if row["present"]) if allow_intended_absent
                        else value["unique_inode_bytes"])
    need(observed_bytes == expected_present, "PLAN_BYTES_MISMATCH")
    return {"files": validated, "present_bytes": observed_bytes,
            "remote_archive_count": len(value["items"]),
            "source_build_closures": sum(i["kind"] == "SOURCE_BUILD_CLOSURE" for i in value["items"]),
            "artifacts": len(value["artifacts"])}


def fsync_dir(path: Path) -> None:
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def durable_create(path: Path, value: Any) -> None:
    try:
        relative = path.relative_to(CAPTURE).as_posix()
    except ValueError as exc:
        raise Refusal("TRANSACTION_PATH_OUTSIDE_CAPTURE") from exc
    need(safe_path(relative) == path, "TRANSACTION_PATH_MISMATCH")
    path.parent.mkdir(parents=True, exist_ok=True)
    need(not path.is_symlink(), "TRANSACTION_PATH_SYMLINK")
    payload = canonical(value)
    if path.exists():
        need(path.is_file() and path.read_bytes() == payload, "EXISTING_TRANSACTION_CONTENT_MISMATCH")
        return
    with path.open("xb") as stream:
        stream.write(payload)
        stream.flush()
        os.fsync(stream.fileno())
    fsync_dir(path.parent)


def transaction_rows(plan: dict[str, Any]) -> list[dict[str, Any]]:
    rows = []
    for item in plan["items"]:
        rows.append({"path": item["path"], "bytes": item["bytes"], "sha256": item["sha256"],
                     "remote_reference": item["remote_reference"],
                     "verification_path": item["verification_path"],
                     "verification_sha256": item["verification_sha256"],
                     "receipt_path": item["receipt_path"], "receipt_sha256": item["receipt_sha256"]})
    for item in plan["artifacts"]:
        rows.append({"path": item["path"], "bytes": item["bytes"], "sha256": item["sha256"],
                     "remote_reference": item["source_archive_remote_reference"],
                     "source_archive_path": item["source_archive_path"],
                     "source_archive_sha256": item["source_archive_sha256"],
                     "inventory_path": item["inventory_path"], "inventory_sha256": item["inventory_sha256"]})
    return rows


def execute(plan: dict[str, Any]) -> dict[str, Any]:
    prior = TRANSACTIONS / "intent.json"
    pointer_path = TRANSACTIONS / "restore-pointers.json"
    terminal_path = TRANSACTIONS / "terminal.json"
    current = read_plan()
    need(current == plan, "PLAN_CHANGED_BEFORE_APPLY")
    validation = validate_plan(current, allow_intended_absent=prior.exists())
    pointers = {"status": "DURABLE_S3_RESTORE_POINTERS_BEFORE_LOCAL_UNLINK",
                "plan_sha256": PLAN_SHA, "no_remote_delete": True,
                "restore_method": "For bundle rows call python/remote_archive.py verify_remote_reference with remote_reference to restore the exact archive path; for artifact rows, restore and SHA-verify the referenced full source-and-build archive, then recover only the exact inventory member path/bytes/SHA.",
                "items": transaction_rows(current)}
    durable_create(pointer_path, pointers)
    pointer_sha = sha_file(pointer_path)
    durable_create(prior, {"operation": "EVICT_PINNED_OLD_REMOTE_VERIFIED_SOURCE_BUILD_CACHE_COPIES",
                           "plan_sha256": PLAN_SHA, "restore_pointers_path": str(pointer_path.relative_to(CAPTURE)),
                           "restore_pointers_sha256": pointer_sha,
                           "items": transaction_rows(current), "remote_delete": False})
    progress_dir = TRANSACTIONS / "removed"
    for row in transaction_rows(current):
        path = safe_path(row["path"])
        progress = progress_dir / (hashlib.sha256(row["path"].encode()).hexdigest() + ".json")
        if not path.exists():
            need(progress.is_file() and not progress.is_symlink(), "MISSING_CACHE_WITHOUT_PROGRESS:" + row["path"])
            continue
        st = path.lstat()
        need(stat.S_ISREG(st.st_mode) and not path.is_symlink() and st.st_nlink == 1
             and st.st_size == row["bytes"] and sha_file(path) == row["sha256"],
             "CACHE_CHANGED_BEFORE_UNLINK:" + row["path"])
        need(pointer_path.is_file() and sha_file(pointer_path) == pointer_sha,
             "RESTORE_POINTER_NOT_DURABLE")
        path.unlink()
        fsync_dir(path.parent)
        durable_create(progress, {"status": "LOCAL_CACHE_COPY_EVICTED_REMOTE_RETAINED",
                                  "path": row["path"], "bytes": row["bytes"], "sha256": row["sha256"],
                                  "restore_pointers_sha256": pointer_sha})
    post = validate_plan(current, allow_intended_absent=True)
    need(all(not safe_path(row["path"]).exists() for row in transaction_rows(current)),
         "SELECTED_CACHE_COPY_STILL_PRESENT")
    terminal = {"status": "EVICTION_COMPLETE_REMOTE_BYTES_RETAINED",
                "plan_sha256": PLAN_SHA, "restore_pointers_path": str(pointer_path.relative_to(CAPTURE)),
                "restore_pointers_sha256": pointer_sha,
                "evicted_path_count": len(transaction_rows(current)),
                "reclaimable_unique_inode_bytes": current["unique_inode_bytes"],
                "remote_delete": False, "campaign_admission": False,
                "postcheck": post}
    durable_create(terminal_path, terminal)
    return terminal


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--execute", action="store_true", help="apply exact pinned local cache eviction")
    args = parser.parse_args(argv)
    plan = read_plan()
    validation = validate_plan(plan, allow_intended_absent=(TRANSACTIONS / "intent.json").exists())
    if args.execute:
        result = execute(plan)
    else:
        result = {"status": "READ_ONLY_PRECHECK_PASSED_NO_EVICTION",
                  "plan_sha256": PLAN_SHA, "selected_path_count": plan["selected_path_count"],
                  "archive_bundle_count": plan["archive_bundle_count"],
                  "artifact_member_count": plan["artifact_member_count"],
                  "unique_inode_bytes": plan["unique_inode_bytes"],
                  "validation": validation, "aws_calls": 0, "remote_delete": False}
    print(json.dumps(result, sort_keys=True, indent=2))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Refusal as exc:
        print(json.dumps({"status": "REFUSED", "reason": str(exc), "aws_calls": 0,
                          "remote_delete": False}, sort_keys=True), file=sys.stderr)
        raise SystemExit(2)
