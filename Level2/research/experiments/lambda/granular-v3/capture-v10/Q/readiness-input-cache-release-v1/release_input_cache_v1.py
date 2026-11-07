#!/usr/bin/env python3
"""One-use, root-reviewed release of six locally cached, remotely verified copies."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import pathlib
import stat
import subprocess
import sys
import types
from datetime import datetime, timezone

CAP = pathlib.Path(__file__).resolve().parents[2]
BASE = "Q/readiness-input-cache-release-v1"
INVENTORY_REL = BASE + "/inventory-v1.json"
INVENTORY_BYTES = 8090
INVENTORY_SHA = "bf08ba97e2aa9109463e4c57858ed9a63b400996390350223999a351e528f6ad"
TOOL_REL = BASE + "/release_input_cache_v1.py"
REVIEW_REL = BASE + "/root-release-review-v1.json"
RUN_REL = BASE + "/run-v1"
V5_VALIDATOR_REL = "Q/historical-inactive-artifact-preservation-v5/release-v1/release_local_cache_v5.py"
V5_VALIDATOR_SHA = "a22ce60d4a00280030510b8402ea185682e7f27f02326e8f3c411c1095d136e5"
STRICT_REL = "Q/runtime99-controller-allowlist-v24/strict-source-transition-result-v1.json"
STRICT_SHA = "1aafc8068016ba6fa71323877a76fa466e508963623605a48fd7b6e81d4d1521"
T7_PROOF_REL = "Q/current-t01-bootstrap-witness-v7-raw-audit-v1/root-execution-v4/proof-v1.json"
T7_PROOF_BYTES = 31094
T7_PROOF_SHA = "5e1bd9894dae32f5ece5ee48d61c985fc0741c83f9d68604750e2f4d172b1b69"
V8_INPUT_REL = "Q/runtime99-source-delta-v1/package-v8-inputs/root-reviewed-input-manifest-v1.json"
V8_INPUT_BYTES = 35976
V8_INPUT_SHA = "f34a372233d6de19aa19e258e2b58bb7a9c0fe6f5e4d01c8f3a70875b40b58b9"
FLOOR_BYTES = 51_539_607_552


def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def canonical(value: object) -> bytes:
    return (json.dumps(value, sort_keys=True, indent=2) + "\n").encode()


def utc() -> str:
    return datetime.now(timezone.utc).isoformat()


def read_exact(root: pathlib.Path, ref: dict, cap: int = 32 * 1024 * 1024) -> bytes:
    if not isinstance(ref, dict) or set(ref) != {"path", "bytes", "sha256"}:
        raise RuntimeError("REF_SHAPE")
    rel = pathlib.PurePosixPath(ref["path"])
    if rel.is_absolute() or rel.as_posix() != ref["path"] or ".." in rel.parts or "\\" in ref["path"]:
        raise RuntimeError("REF_PATH")
    path = root / ref["path"]
    cur = root
    for part in rel.parts:
        cur = cur / part
        if cur.is_symlink():
            raise RuntimeError("REF_SYMLINK:" + ref["path"])
    raw = path.read_bytes()
    if len(raw) != ref["bytes"] or len(raw) > cap or sha(raw) != ref["sha256"]:
        raise RuntimeError("REF_IDENTITY:" + ref["path"])
    return raw


def exact_file(root: pathlib.Path, rel: str, size: int, digest: str) -> bytes:
    return read_exact(root, {"path": rel, "bytes": size, "sha256": digest})


def write_durable(path: pathlib.Path, raw: bytes) -> dict:
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    if path.exists() or path.is_symlink():
        raise RuntimeError("OUTPUT_EXISTS:" + str(path))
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


def append_durable(path: pathlib.Path, row: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    raw = (json.dumps(row, sort_keys=True, separators=(",", ":")) + "\n").encode()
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


def member_identity(path: pathlib.Path) -> dict:
    before = path.lstat()
    if not stat.S_ISREG(before.st_mode) or stat.S_ISLNK(before.st_mode) or before.st_nlink != 1:
        raise RuntimeError("MEMBER_NOT_PRIVATE_REGULAR:" + str(path))
    h = hashlib.sha256()
    size = 0
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
            size += len(block)
    after = path.lstat()
    stable = ("st_dev", "st_ino", "st_size", "st_mtime_ns", "st_uid", "st_gid", "st_nlink")
    if any(getattr(before, k) != getattr(after, k) for k in stable) or stat.S_IMODE(before.st_mode) != stat.S_IMODE(after.st_mode):
        raise RuntimeError("MEMBER_CHANGED_DURING_HASH:" + str(path))
    return {"bytes": size, "sha256": h.hexdigest(), "device": before.st_dev, "inode": before.st_ino,
            "mtime_ns": before.st_mtime_ns, "mode": stat.S_IMODE(before.st_mode), "uid": before.st_uid,
            "gid": before.st_gid, "nlink": before.st_nlink}


def validate_receipt(root: pathlib.Path, row: dict) -> None:
    doc = json.loads(read_exact(root, row["remote_receipt_ref"]))
    if doc.get("status") in ("FULL_OBJECT_SHA256_VERIFIED", "CONDITIONAL_ARCHIVE_FULL_REMOTE_READBACK_VERIFIED"):
        if doc.get("key") != row["remote_key"] or doc.get("bytes") != row["bytes"] or doc.get("sha256") != row["sha256"]:
            raise RuntimeError("REMOTE_RECEIPT_JOIN:" + row["path"])
        return
    def walk(x: object) -> bool:
        if isinstance(x, dict):
            key_ok = x.get("key") == row["remote_key"] or x.get("s3_key") == row["remote_key"]
            full = x.get("full_get")
            verified = x.get("full_get_sha256_verified") is True or (isinstance(full, dict) and full.get("verified") is True and full.get("bytes") == row["bytes"] and full.get("sha256") == row["sha256"])
            if key_ok and x.get("bytes") == row["bytes"] and x.get("sha256") == row["sha256"] and verified:
                return True
            return any(walk(v) for v in x.values())
        if isinstance(x, list):
            return any(walk(v) for v in x)
        return False
    if not walk(doc):
        raise RuntimeError("REMOTE_RECEIPT_OBJECT_JOIN:" + row["path"])


def load_inventory(root: pathlib.Path) -> tuple[dict, bytes, dict]:
    raw = exact_file(root, INVENTORY_REL, INVENTORY_BYTES, INVENTORY_SHA)
    inv = json.loads(raw)
    if inv.get("schema") != "readiness-input-cache-release-inventory-v1" or inv.get("status") != "PREPARED_NOT_ROOT_REVIEWED_NOT_RELEASED":
        raise RuntimeError("INVENTORY_SCHEMA_STATUS")
    if inv.get("member_count") != 6 or len(inv.get("members", [])) != 6 or inv.get("logical_bytes") != 686312638 or sum(r.get("bytes", 0) for r in inv["members"]) != 686312638:
        raise RuntimeError("INVENTORY_TOTALS")
    return inv, raw, {"path": INVENTORY_REL, "bytes": len(raw), "sha256": sha(raw)}


def validate_current_guards(root: pathlib.Path, inv: dict) -> None:
    # Reuse the exact reviewed current-native validator instead of rebuilding its checks.
    body = (root / V5_VALIDATOR_REL).read_bytes()
    if sha(body) != V5_VALIDATOR_SHA:
        raise RuntimeError("V5_CURRENT_GUARD_TOOL_DRIFT")
    mod = types.ModuleType("pinned_v5_release_guard")
    mod.__file__ = str(root / V5_VALIDATOR_REL)
    exec(compile(body, mod.__file__, "exec"), mod.__dict__)
    old_inv, _, _ = mod.load_inventory(root)
    mod.validate_current(root, old_inv)
    strict = json.loads(exact_file(root, STRICT_REL, 21479, STRICT_SHA))
    protected = {r["path"] for r in strict.get("binding", {}).get("proof_refs", []) if isinstance(r, dict) and isinstance(r.get("path"), str)}
    source = set(strict.get("binding", {}).get("changed_paths", []))
    v8 = json.loads(exact_file(root, V8_INPUT_REL, V8_INPUT_BYTES, V8_INPUT_SHA))
    def collect(value: object) -> None:
        if isinstance(value, dict):
            if isinstance(value.get("path"), str):
                protected.add(value["path"])
            for child in value.values(): collect(child)
        elif isinstance(value, list):
            for child in value: collect(child)
    collect(v8)
    prior = json.loads((root / "Q/historical-inactive-artifact-preservation-v5/inventory-v5.json").read_bytes())
    protected |= set(prior.get("current_strict_proof_paths", [])) | set(prior.get("current_native_paths_protected", [])) | set(prior.get("current_toolchain_input_paths", []))
    prefixes = prior.get("current_w_protected_prefixes", [])
    for row in inv["members"]:
        if row["path"] in protected or row["path"] in source or any(row["path"].startswith(p + "/") for p in prefixes):
            raise RuntimeError("MEMBER_NOW_PROTECTED:" + row["path"])
    # Independently bind the two T7 downloaded copies to the raw-audit proof.
    proof_ref = inv.get("v7_raw_audit_proof_ref")
    expected_ref = {"path": T7_PROOF_REL, "bytes": T7_PROOF_BYTES, "sha256": T7_PROOF_SHA}
    if proof_ref != expected_ref:
        raise RuntimeError("T7_PROOF_REF_DRIFT")
    proof = json.loads(exact_file(root, T7_PROOF_REL, T7_PROOF_BYTES, T7_PROOF_SHA))
    if proof.get("schema") != "t7-raw-semantic-audit-v1" or proof.get("status") != "OFFLINE_RAW_ARTIFACT_AUDIT_PASSED_LOCAL_FUNCTIONAL_ONLY" or proof.get("run") != "42355289677" or proof.get("head_sha") != "1d536ceea9e9ee15bc36b86034cb3eaa6201d447":
        raise RuntimeError("T7_PROOF_STATUS_OR_IDENTITY")
    if any(proof.get(k) is not False for k in ("campaign_admission", "deployment_authorized", "lambda_invoked")):
        raise RuntimeError("T7_PROOF_SCOPE")
    fetch = {r.get("object"): r for r in proof.get("proof", {}).get("fetch_receipts", []) if isinstance(r, dict)}
    for row in inv["members"]:
        if row["path"].endswith("/lineitem.parquet") or row["path"].endswith("/provided-al2023-linux-amd64-v1.tar"):
            obj_name = "input" if row["path"].endswith("/lineitem.parquet") else "image"
            proof_row = fetch.get(obj_name)
            receipt = json.loads(read_exact(root, row["remote_receipt_ref"]))
            if not isinstance(proof_row, dict) or proof_row.get("key") != row["remote_key"] or proof_row.get("object_bytes") != row["bytes"] or proof_row.get("object_sha256") != row["sha256"] or proof_row.get("duplicate_artifact_copy_equal") is not True or proof_row.get("sha256") != row["remote_receipt_ref"]["sha256"] or proof_row.get("bytes") != len(canonical(receipt)):
                raise RuntimeError("T7_FETCH_PROOF_JOIN:" + row["path"])


def validate_review(root: pathlib.Path, expected_sha: str, inv_ref: dict) -> tuple[dict, dict]:
    raw = (root / REVIEW_REL).read_bytes()
    if sha(raw) != expected_sha:
        raise RuntimeError("ROOT_REVIEW_SHA")
    review = json.loads(raw)
    tool_raw = (root / TOOL_REL).read_bytes()
    tool_ref = {"path": TOOL_REL, "bytes": len(tool_raw), "sha256": sha(tool_raw)}
    if review.get("schema") != "readiness-input-cache-local-release-review-v1" or review.get("status") != "ROOT_REVIEWED_READINESS_INPUT_CACHE_LOCAL_RELEASE_V1":
        raise RuntimeError("ROOT_REVIEW_SCHEMA_STATUS")
    if review.get("release_tool_ref") != tool_ref or review.get("inventory_ref") != inv_ref or review.get("local_removal_authorized") is not True:
        raise RuntimeError("ROOT_REVIEW_TOOL_INVENTORY_OR_AUTHORITY")
    if any(review.get(k) is not False for k in ("campaign_admission", "deployment_authorized", "dispatch_authorized", "query_invoked")):
        raise RuntimeError("ROOT_REVIEW_SCOPE")
    if review.get("preservation_basis") != "PRIOR_FULL_GET_RECEIPTS_AND_T7_RAW_AUDIT":
        raise RuntimeError("PRESERVATION_BASIS_NOT_EXPLICIT")
    # A separately completed fresh readback is optional. An interrupted one is
    # never treated as proof; the pinned historical full-GET receipts remain the
    # required basis for this bounded release.
    fresh_ref = review.get("fresh_full_get_ref")
    if fresh_ref is not None:
        if not isinstance(fresh_ref, dict) or fresh_ref.get("path") != BASE + "/fresh-full-get-v1/terminal.json":
            raise RuntimeError("FRESH_FULL_GET_REF_SHAPE")
        fresh = json.loads(read_exact(root, fresh_ref, cap=8 * 1024 * 1024))
        if fresh.get("status") != "ALL_SIX_FRESH_FULL_GET_VERIFIED" or fresh.get("body_bytes") != 686312638 or fresh.get("local_body_files_written") is not False:
            raise RuntimeError("FRESH_FULL_GET_TERMINAL_STATUS")
        if any(fresh.get(k) is not False for k in ("query_invoked", "lambda_invoked", "reserve_access")):
            raise RuntimeError("FRESH_FULL_GET_SCOPE")
        expected = {(r["path"], r["remote_key"], r["bytes"], r["sha256"]) for r in json.loads(read_exact(root, inv_ref))["members"]}
        observed = set()
        for obj in fresh.get("objects", []):
            observed.add((obj.get("path"), obj.get("key"), obj.get("bytes"), obj.get("sha256")))
            if obj.get("bucket") != "harsh-lambda-full-v1-356764711652" or obj.get("status") != "FRESH_FULL_GET_SHA256_VERIFIED" or obj.get("http_status") != 200 or obj.get("get_attempts") != 1 or not obj.get("etag"):
                raise RuntimeError("FRESH_FULL_GET_OBJECT_METADATA")
        if len(fresh.get("objects", [])) != 6 or observed != expected:
            raise RuntimeError("FRESH_FULL_GET_OBJECT_SET")
    return review, {"path": REVIEW_REL, "bytes": len(raw), "sha256": sha(raw)}


def no_open_handles(paths: list[pathlib.Path]) -> None:
    for i in range(0, len(paths), 16):
        cp = subprocess.run(["lsof", "-t", *map(str, paths[i:i + 16])], capture_output=True, text=True, check=False)
        if cp.returncode not in (0, 1) or cp.stdout.strip():
            raise RuntimeError("OPEN_HANDLE_OR_LSOF_FAILURE")


def preflight(root: pathlib.Path, review_sha: str) -> dict:
    inv, _, inv_ref = load_inventory(root)
    review, review_ref = validate_review(root, review_sha, inv_ref)
    if review.get("members") != [{k: r[k] for k in ("path", "bytes", "sha256")} for r in inv["members"]]:
        raise RuntimeError("ROOT_REVIEW_MEMBER_SET")
    validate_current_guards(root, inv)
    paths, rows = [], []
    for row in inv["members"]:
        p = root
        for part in pathlib.PurePosixPath(row["path"]).parts:
            p = p / part
            if p.is_symlink():
                raise RuntimeError("MEMBER_SYMLINK:" + row["path"])
        ident = member_identity(p)
        if any(ident.get(k) != row.get(k) for k in ("bytes", "sha256", "device", "inode", "mtime_ns", "mode", "uid", "gid", "nlink")):
            raise RuntimeError("MEMBER_PREIMAGE_DRIFT:" + row["path"])
        validate_receipt(root, row)
        paths.append(p)
        rows.append({"path": row["path"], **ident})
    no_open_handles(paths)
    st = os.statvfs(root)
    free = st.f_bavail * st.f_frsize
    return {"status": "SIX_FILE_RELEASE_PREFLIGHT_OK_NO_UNLINK", "inventory_ref": inv_ref, "root_review_ref": review_ref,
            "member_count": len(rows), "logical_bytes": inv["logical_bytes"], "free_bytes_observed": free,
            "floor_bytes": FLOOR_BYTES, "floor_satisfied": free >= FLOOR_BYTES, "member_identity_rows": rows}


def release(root: pathlib.Path, review_sha: str, execute: bool) -> dict:
    result = preflight(root, review_sha)
    if not execute: return result
    inv, inv_raw, inv_ref = load_inventory(root)
    _, review_ref = validate_review(root, review_sha, inv_ref)
    run = root / RUN_REL
    if (run / "terminal.json").exists() or (run / "terminal.json").is_symlink():
        raise RuntimeError("TERMINAL_EXISTS_MANUAL_RECONCILIATION")
    validate_current_guards(root, inv)
    review, review_ref = validate_review(root, review_sha, inv_ref)
    restore = {"schema": "readiness-input-cache-remote-restore-sidecar-v1", "status": "EXACT_REMOTE_GET_REFERENCES_AND_LOCAL_PREIMAGES_PINNED",
               "inventory_ref": inv_ref, "preservation_basis": review["preservation_basis"], "fresh_full_get_ref": review.get("fresh_full_get_ref"), "members": inv["members"], "restore_method": "For each selected member only, GET the exact bucket/key, stream into a temporary file, verify exact byte count and SHA-256, restore mode/uid/gid/mtime, atomically replace the missing path, fsync its parent, and verify the restored stat and SHA. No extraction and no substitute key.",
               "local_removal_authorized": False, "campaign_admission": False, "deployment_authorized": False, "dispatch_authorized": False, "query_invoked": False}
    restore_ref = write_durable(run / "remote-restore-sidecar-v1.json", canonical(restore))
    write_durable(run / "inventory-v1.json", inv_raw)
    started = {"schema": "readiness-input-cache-release-started-v1", "status": "RELEASE_INTENT_DURABLE_NO_UNLINK_YET",
               "inventory_ref": inv_ref, "root_review_ref": review_ref, "root_review_sha256": review_sha,
               "restore_sidecar_ref": restore_ref, "member_count": 6, "logical_bytes": 686312638,
               "campaign_admission": False, "deployment_authorized": False, "dispatch_authorized": False, "query_invoked": False, "started_utc": utc()}
    write_durable(run / "STARTED.json", canonical(started))
    journal = run / "operations.jsonl"
    append_durable(journal, {"status": "RELEASE_STARTED_AFTER_SIDECARS_DURABLE", "utc": utc(), "inventory_sha256": INVENTORY_SHA})
    try:
        for row in inv["members"]:
            validate_current_guards(root, inv)
            path = root / row["path"]
            ident = member_identity(path)
            if any(ident.get(k) != row.get(k) for k in ("bytes", "sha256", "device", "inode", "mtime_ns", "mode", "uid", "gid", "nlink")):
                raise RuntimeError("MEMBER_CHANGED_BEFORE_UNLINK:" + row["path"])
            no_open_handles([path])
            append_durable(journal, {"status": "UNLINK_STARTED", "path": row["path"], "identity": ident, "utc": utc()})
            path.unlink()
            fd = os.open(path.parent, os.O_RDONLY)
            try: os.fsync(fd)
            finally: os.close(fd)
            append_durable(journal, {"status": "UNLINK_COMPLETED", "path": row["path"], "bytes": row["bytes"], "sha256": row["sha256"], "utc": utc()})
        validate_current_guards(root, inv)
        free = os.statvfs(root).f_bavail * os.statvfs(root).f_frsize
        ok = free >= FLOOR_BYTES
        terminal = {"schema": "readiness-input-cache-release-terminal-v1", "status": "ALL_SIX_RELEASED_FROM_VERIFIED_REMOTE_OBJECTS" if ok else "ALL_SIX_RELEASED_CAMPAIGN_CACHE_HOLD_REMAINS",
                    "member_count": 6, "logical_bytes": 686312638, "free_bytes_after": free, "floor_bytes": FLOOR_BYTES, "floor_satisfied": ok,
                    "campaign_admission": False, "deployment_authorized": False, "dispatch_authorized": False, "query_invoked": False, "completed_utc": utc()}
        write_durable(run / "terminal.json", canonical(terminal))
        return terminal
    except Exception as exc:
        fail = {"schema": "readiness-input-cache-release-terminal-v1", "status": "PARTIAL_RELEASE_REQUIRES_MANUAL_RECONCILIATION", "failure": f"{type(exc).__name__}:{exc}",
                "inventory_ref": inv_ref, "campaign_admission": False, "deployment_authorized": False, "dispatch_authorized": False, "query_invoked": False, "failed_utc": utc()}
        write_durable(run / "terminal.json", canonical(fail))
        append_durable(journal, {"status": fail["status"], "failure": fail["failure"], "utc": fail["failed_utc"]})
        raise


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root-review-sha256", required=True)
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args()
    try:
        print(json.dumps(release(CAP, args.root_review_sha256, args.execute), sort_keys=True))
        return 0
    except Exception as exc:
        print(f"INPUT_CACHE_RELEASE_REFUSED:{type(exc).__name__}:{exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
