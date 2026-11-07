#!/usr/bin/env python3
"""Release exactly two remotely verified archive copies; read-only unless reviewed."""
import argparse
import hashlib
import json
import os
import pathlib
import shutil
import stat
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
FLOOR = 51_539_607_552
STRICT_REL = "Q/runtime99-controller-allowlist-v24/strict-source-transition-result-v1.json"
STRICT_SHA = "1aafc8068016ba6fa71323877a76fa466e508963623605a48fd7b6e81d4d1521"
FREEZE_REL = "evidence/source/freeze.json"
FREEZE_SHA = "75d130aaabf943daea8c538c73a16621614b09708033547e886d8322f39df8c5"
BUILD_REL = "evidence/build/manifest.json"
BUILD_SHA = "60f33b3f881838e0a48f7b49b16196ee9ad334c72b77cdc113451d7af16d0648"
OUT = ROOT / "Q/selected-archive-cache-release-v1/run-v1"
ITEMS = (
    {
        "path": "evidence/qualification/platform-group-allocation-v1/preservation/selected-components-v3/selected-component-readiness-evidence.tar.gz",
        "bytes": 118_489_927,
        "sha256": "58fd71d81e658f52c4e72ed4ebece0bf12765aa242ddf91cb022bf2df31eb4e5",
        "proofs": (
            ("evidence/qualification/platform-group-allocation-v1/preservation/selected-components-v3/upload-receipt.json", "57bbcf9f93e09faefd32a483f85ec284d459a0c4e0423a6f85ffc87525336bec"),
            ("evidence/qualification/platform-group-allocation-v1/preservation/selected-components-v3/upload-verification.json", "51b51feceb0fff64a4d296a7cc3a8d1d0428f8fddee3bf2792729bfa7b59c82f"),
            ("evidence/qualification/platform-group-allocation-v1/preservation/selected-components-v3/selection-index.json", "a604c5d4bf7a16789bde05c5d57089d7e79f5dc44bcce7d1cde5db677d074965"),
        ),
        "proof_kind": "selected-components-v3",
    },
    {
        "path": "evidence/qualification/checksum-requalification-v1/preservation/selected-current-v1/selected-evidence.tar.gz",
        "bytes": 77_947_773,
        "sha256": "df1824f85dd954ec77d05a78b3a0f1ce4255f56d67fb510c72828277723e2bef",
        "proofs": (
            ("evidence/qualification/checksum-requalification-v1/preservation/selected-current-v1/remote-verification.json", "21f1e6383a3333b3958ab3d69e48b29481ab6d79ec8cbab69169ad1eaa050cd1"),
            ("evidence/qualification/checksum-requalification-v1/preservation/selected-current-v1/index.json", "7c05b58b56b217b6a1261584602d9285a113daf66c30b72f41835db2dce5e50f"),
        ),
        "proof_kind": "selected-current-v1",
    },
)


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def canonical(value):
    return (json.dumps(value, sort_keys=True, indent=2) + "\n").encode()


def read_pinned(rel, expected):
    path = ROOT / rel
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != expected:
        raise RuntimeError("PIN_MISMATCH:" + rel)
    return json.loads(raw)


def local_identity(rel, expected_bytes, expected_sha):
    path = ROOT / rel
    current = ROOT
    for part in pathlib.PurePosixPath(rel).parts:
        current = current / part
        if stat.S_ISLNK(current.lstat().st_mode):
            raise RuntimeError("SYMLINK_COMPONENT:" + rel)
    before = path.lstat()
    if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1:
        raise RuntimeError("NOT_PRIVATE_REGULAR_FILE:" + rel)
    actual_sha = digest(path)
    after = path.lstat()
    fields = ("st_dev", "st_ino", "st_size", "st_mtime_ns", "st_uid", "st_gid", "st_nlink")
    if any(getattr(before, field) != getattr(after, field) for field in fields):
        raise RuntimeError("CHANGED_DURING_READ:" + rel)
    if after.st_size != expected_bytes or actual_sha != expected_sha:
        raise RuntimeError("LOCAL_ARCHIVE_IDENTITY_MISMATCH:" + rel)
    return {
        "bytes": after.st_size,
        "sha256": actual_sha,
        "mode": stat.S_IMODE(after.st_mode),
        "mtime_ns": after.st_mtime_ns,
        "uid": after.st_uid,
        "gid": after.st_gid,
        "nlink": after.st_nlink,
        "device": after.st_dev,
        "inode": after.st_ino,
    }


def verify_remote_row(row, item):
    if (row.get("bytes") != item["bytes"] or row.get("sha256") != item["sha256"]
            or row.get("full_get_sha256_verified") is not True
            or row.get("version_id") is not None):
        raise RuntimeError("REMOTE_FULL_GET_JOIN_FAILED:" + item["path"])
    return {k: row.get(k) for k in ("bytes", "sha256", "key", "full_get_sha256_verified", "version_id", "put_state")}


def verify_proof(item):
    proof_docs = [read_pinned(rel, sha) for rel, sha in item["proofs"]]
    if item["proof_kind"] == "selected-components-v3":
        receipt, verification, index = proof_docs
        if receipt.get("status") != "SELECTED_COMPONENT_PACKET_FULL_GET_VERIFIED":
            raise RuntimeError("SELECTED_V3_RECEIPT_STATUS")
        if verification.get("status") != "PACKET_AND_RECEIPT_FULL_GET_VERIFIED":
            raise RuntimeError("SELECTED_V3_VERIFICATION_STATUS")
        if index.get("archive") != {"bytes": item["bytes"], "path": pathlib.PurePosixPath(item["path"]).name, "sha256": item["sha256"]}:
            raise RuntimeError("SELECTED_V3_INDEX_ARCHIVE_JOIN")
        rows = receipt.get("objects", [])
        archive = [r for r in rows if r.get("bytes") == item["bytes"] and r.get("sha256") == item["sha256"]]
        if len(archive) != 1:
            raise RuntimeError("SELECTED_V3_RECEIPT_ARCHIVE_JOIN")
        remote = verify_remote_row(archive[0], item)
        remote.update({"bucket": "harsh-lambda-full-v1-356764711652"})
    else:
        verification, index = proof_docs
        if verification.get("status") != "SELECTED_CURRENT_COMPONENTS_FULL_GET_VERIFIED":
            raise RuntimeError("CHECKSUM_REMOTE_STATUS")
        rows = verification.get("objects", [])
        archive = [r for r in rows if r.get("bytes") == item["bytes"] and r.get("sha256") == item["sha256"]]
        if len(archive) != 1:
            raise RuntimeError("CHECKSUM_REMOTE_ARCHIVE_JOIN")
        remote = verify_remote_row(archive[0], item)
        remote.update({"bucket": "harsh-lambda-full-v1-356764711652"})
        if index.get("status") != "SELECTED_CURRENT_LOCAL_COMPONENT_EVIDENCE":
            raise RuntimeError("CHECKSUM_INDEX_STATUS")
    if not remote.get("key"):
        raise RuntimeError("REMOTE_RESTORE_KEY_MISSING")
    return remote


def check():
    strict = read_pinned(STRICT_REL, STRICT_SHA)
    if strict.get("status") != "QUALIFIED_NATIVE_RUNTIME99_CONTROLLER_SOURCE_TRANSITION":
        raise RuntimeError("CURRENT_STRICT_STATUS_CHANGED")
    read_pinned(FREEZE_REL, FREEZE_SHA)
    read_pinned(BUILD_REL, BUILD_SHA)
    items = []
    for item in ITEMS:
        remote = verify_proof(item)
        local = local_identity(item["path"], item["bytes"], item["sha256"])
        items.append({**item, "local_identity": local, "restore": remote})
    # These archives are historical packets, not a production verifier input.
    for src in (ROOT / "python").rglob("*.py"):
        text = src.read_text(errors="ignore")
        for item in ITEMS:
            if item["path"] in text or pathlib.PurePosixPath(item["path"]).name in text:
                raise RuntimeError("PRODUCTION_PYTHON_REFERENCE:" + str(src.relative_to(ROOT)))
    return {
        "schema": "selected-archive-local-release-inventory-v1",
        "status": "PREFLIGHT_ONLY_NOT_RELEASED",
        "item_count": len(items),
        "items": items,
        "strict_source_ref": {"path": STRICT_REL, "bytes": (ROOT / STRICT_REL).stat().st_size, "sha256": STRICT_SHA},
        "source_freeze_ref": {"path": FREEZE_REL, "bytes": (ROOT / FREEZE_REL).stat().st_size, "sha256": FREEZE_SHA},
        "build_manifest_ref": {"path": BUILD_REL, "bytes": (ROOT / BUILD_REL).stat().st_size, "sha256": BUILD_SHA},
        "free_bytes_before": shutil.disk_usage(ROOT).free,
        "minimum_free_bytes": FLOOR,
        "release_bytes": sum(x["bytes"] for x in items),
        "campaign_admission": False,
        "deployment_authorized": False,
        "dispatch_authorized": False,
        "query_invoked": False,
        "reserve_access": False,
        "execute_authorized": False,
    }


def durable(path, raw):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    fd = os.open(path.parent, os.O_RDONLY)
    os.fsync(fd)
    os.close(fd)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--root-review")
    parser.add_argument("--root-review-sha256")
    args = parser.parse_args()
    inventory = check()
    stable_inventory = {k: v for k, v in inventory.items() if k != "free_bytes_before"}
    inventory_sha = hashlib.sha256(canonical(stable_inventory)).hexdigest()
    inventory["inventory_sha256"] = inventory_sha
    inventory_raw = canonical(inventory)
    print(inventory_raw.decode(), end="")
    if not args.execute:
        return
    if not args.root_review or not args.root_review_sha256:
        raise RuntimeError("EXACT_ROOT_REVIEW_REQUIRED")
    review_path = pathlib.Path(args.root_review)
    review_raw = review_path.read_bytes()
    if hashlib.sha256(review_raw).hexdigest() != args.root_review_sha256:
        raise RuntimeError("ROOT_REVIEW_HASH_MISMATCH")
    review = json.loads(review_raw)
    helper_sha = hashlib.sha256(pathlib.Path(__file__).read_bytes()).hexdigest()
    if (review.get("schema") != "selected-archive-cache-release-root-review-v1"
            or review.get("status") != "ROOT_APPROVED_EXACT_TWO_ARCHIVE_RELEASE"
            or review.get("inventory_sha256") != inventory_sha
            or review.get("helper_sha256") != helper_sha
            or review.get("release_bytes") != inventory["release_bytes"]
            or review.get("strict_source_sha256") != STRICT_SHA
            or review.get("execute_authorized") is not True):
        raise RuntimeError("ROOT_REVIEW_BINDING_FAILED")
    sys.path.insert(0, str(ROOT / "python"))
    from actions import campaign_lock
    with campaign_lock(ROOT):
        current = check()
        stable_current = {k: v for k, v in current.items() if k != "free_bytes_before"}
        if stable_current != stable_inventory:
            raise RuntimeError("PREFLIGHT_CHANGED_UNDER_LOCK")
        if current["free_bytes_before"] + inventory["release_bytes"] < FLOOR:
            raise RuntimeError("PROJECTED_FREE_SPACE_BELOW_FLOOR")
        for item in ITEMS:
            proc = subprocess.run(["lsof", "--", str(ROOT / item["path"])], capture_output=True, text=True)
            if proc.returncode == 0 and proc.stdout.strip():
                raise RuntimeError("OPEN_HANDLE_PRESENT:" + item["path"])
            if proc.returncode not in (0, 1):
                raise RuntimeError("LSOF_FAILED:" + item["path"])
        OUT.mkdir(parents=True, exist_ok=False, mode=0o700)
        durable(OUT / "STARTED.json", canonical({"status": "STARTED", "inventory_sha256": inventory_sha, "helper_sha256": helper_sha, "root_review_sha256": args.root_review_sha256}))
        for i, item in enumerate(inventory["items"], 1):
            base = OUT / f"item-{i:02d}"
            durable(base / "restore-locator.json", canonical(item["restore"]))
            durable(base / "beforeimage.json", canonical({"path": item["path"], "identity": item["local_identity"], "proofs": item["proofs"], "restore_locator": "restore-locator.json"}))
            durable(base / "unlink-intent.json", canonical({"status": "INTENT_DURABLE", "path": item["path"], "bytes": item["bytes"], "sha256": item["sha256"], "beforeimage": "beforeimage.json", "restore_locator": "restore-locator.json"}))
        for i, item in enumerate(inventory["items"], 1):
            target = ROOT / item["path"]
            if local_identity(item["path"], item["bytes"], item["sha256"]) != item["local_identity"]:
                raise RuntimeError("TARGET_CHANGED_BEFORE_UNLINK:" + item["path"])
            target.unlink()
            fd = os.open(target.parent, os.O_RDONLY)
            os.fsync(fd)
            os.close(fd)
            durable(OUT / f"item-{i:02d}" / "terminal.json", canonical({"status": "RELEASED_LOCAL_ARCHIVE_COPY", "path": item["path"], "bytes": item["bytes"], "sha256": item["sha256"], "restore_locator": "restore-locator.json"}))
        durable(OUT / "terminal.json", canonical({"status": "RELEASED_TWO_LOCAL_ARCHIVE_COPIES", "release_bytes": inventory["release_bytes"], "free_bytes_after": shutil.disk_usage(ROOT).free, "minimum_free_bytes": FLOOR, "campaign_admission": False, "deployment_authorized": False, "dispatch_authorized": False, "query_invoked": False, "reserve_access": False}))


if __name__ == "__main__":
    main()
