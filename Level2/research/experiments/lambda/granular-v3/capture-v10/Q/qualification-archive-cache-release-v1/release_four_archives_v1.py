#!/usr/bin/env python3
"""Release four exact historical archive copies; read-only unless root-reviewed."""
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
OUT = ROOT / "Q/qualification-archive-cache-release-v1/run-v1"
STRICT_REL = "Q/runtime99-controller-allowlist-v24/strict-source-transition-result-v1.json"
STRICT_SHA = "1aafc8068016ba6fa71323877a76fa466e508963623605a48fd7b6e81d4d1521"
FREEZE_REL = "evidence/source/freeze.json"
FREEZE_SHA = "75d130aaabf943daea8c538c73a16621614b09708033547e886d8322f39df8c5"
BUILD_REL = "evidence/build/manifest.json"
BUILD_SHA = "60f33b3f881838e0a48f7b49b16196ee9ad334c72b77cdc113451d7af16d0648"
BUCKET = "harsh-lambda-full-v1-356764711652"
ITEMS = (
    {
        "path": "evidence/qualification/output-only-deployment-v2/source-freezes/output-digest-windowed-r1/source.tar.gz",
        "bytes": 90_007_993,
        "sha256": "8d44975349c701b17da3c29cbd124c5e0f2c96b21e9ea0d896d7ab25d04cc96e",
        "kind": "output-source-bundle",
        "proofs": (
            ("evidence/qualification/output-only-deployment-v2/source-freezes/output-digest-windowed-r1/source-bundle-s3-receipt.json", "057cc463ece372f1f21f9baf757f7d3f04af01a96f57a85624645789b501f0c2"),
            ("evidence/qualification/output-only-deployment-v2/source-freezes/output-digest-windowed-r1/archive-local-verification.json", "eb8fe8d28e50196f3b8239882651554ec3eef06bfc1e477ea570337a60ad88bd"),
            ("evidence/qualification/output-only-deployment-v2/source-freezes/output-digest-windowed-r1/freeze.json", "bc925309bb10bd913566c2ad3757680709636c2f346780847173c16cabdeb3f2"),
        ),
    },
    {
        "path": "evidence/qualification/memory-probe/candidate-helper-retest-x86-v3/run-001-output/candidate-helper-v3-e85f8ac6-9555-4ee1-8389-7d4071221189.tar.gz",
        "bytes": 74_760_197,
        "sha256": "6374e6d3bd360f53d39c721f801aec371672d5ae1b35d5eb303a71e3a2c4275f",
        "kind": "candidate-helper-offline-protocol-fixture",
        "proofs": (
            ("evidence/qualification/memory-probe/candidate-helper-retest-x86-v3/archive-v3-upload-v1/archive-receipt.json", "a2a81dac36c256bbbe3815af9fdb011927c6a703063b06a92641c637da4b07f0"),
            ("evidence/qualification/memory-probe/candidate-helper-retest-x86-v3/archive-v3-upload-v1/archive-verification.json", "85ccf2f5237966dc7238d6455b5c6e034f71582c6458ee18d4cfe04b035097e9"),
            ("evidence/qualification/memory-probe/candidate-helper-retest-x86-v3/run-001-output/candidate-helper-v3-e85f8ac6-9555-4ee1-8389-7d4071221189.receipt.json", "639035aca1df1e15c845f288d05947768d92e28e67c260e8d467de9f2bffde43"),
        ),
    },
    {
        "path": "evidence/qualification/memory-probe/full-system-x86-v1/run-003/output/x86-tcg-20261020T191811Z.tar.gz",
        "bytes": 78_088_163,
        "sha256": "2694f269c13f8b9e8483050928b62c1933a7b39152e4b7bc30743938daa14b01",
        "kind": "offline-x86-tcg-run003-evidence",
        "proofs": (
            ("evidence/qualification/memory-probe/full-system-x86-v1/archive-run003-upload-v2/archive-receipt.json", "6b2b8a397370cab2b728a149252fc3b023cba0a894fcee8ee751c5e486f998e7"),
            ("evidence/qualification/memory-probe/full-system-x86-v1/archive-run003-upload-v2/archive-verification.json", "a3ac1e75ec456b4dedd8e8a0936bced284e9bc71e6dd00bde85df7d7ee9e073a"),
        ),
    },
    {
        "path": "evidence/qualification/memory-probe/full-bootstrap-bounded-drain-v1/protocol-current-v1/protocol-preservation-v1/protocol-current-evidence.tar.gz",
        "bytes": 64_689_713,
        "sha256": "7cbb9dbc307dca67b530dfe538e14c4bb07b6c2bbcbe86548c61c5b2dac1d042",
        "kind": "protocol-current-offline-preservation",
        "proofs": (
            ("evidence/qualification/memory-probe/full-bootstrap-bounded-drain-v1/protocol-current-v1/protocol-preservation-v1/preservation-receipt.json", "a571dcddfe8154b0e61d14b0ba1cd2554c12078336ee0c8c997d8cd853667625"),
            ("evidence/qualification/memory-probe/full-bootstrap-bounded-drain-v1/protocol-current-v1/protocol-preservation-v1/selection-index.json", "50d0df822b78401b914652ddfd0c5baa3b6668d55bf14330f3270d9fca52baaa"),
        ),
    },
)


def canon(value):
    return (json.dumps(value, sort_keys=True, indent=2) + "\n").encode()


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def read_pin(rel, expected_sha):
    raw = (ROOT / rel).read_bytes()
    if sha(raw) != expected_sha:
        raise RuntimeError("PIN_MISMATCH:" + rel)
    return json.loads(raw)


def identity(rel, expected_bytes, expected_sha):
    path = ROOT / rel
    current = ROOT
    for part in pathlib.PurePosixPath(rel).parts:
        current = current / part
        if stat.S_ISLNK(current.lstat().st_mode):
            raise RuntimeError("SYMLINK_COMPONENT:" + rel)
    before = path.lstat()
    if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1:
        raise RuntimeError("NOT_PRIVATE_REGULAR_FILE:" + rel)
    h = hashlib.sha256()
    count = 0
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            count += len(block)
            h.update(block)
    after = path.lstat()
    fields = ("st_dev", "st_ino", "st_size", "st_mtime_ns", "st_uid", "st_gid", "st_nlink")
    if any(getattr(before, key) != getattr(after, key) for key in fields):
        raise RuntimeError("CHANGED_DURING_READ:" + rel)
    actual = h.hexdigest()
    if count != expected_bytes or actual != expected_sha:
        raise RuntimeError("LOCAL_ARCHIVE_IDENTITY_MISMATCH:" + rel)
    return {"bytes": count, "sha256": actual, "mode": stat.S_IMODE(after.st_mode),
            "mtime_ns": after.st_mtime_ns, "uid": after.st_uid, "gid": after.st_gid,
            "nlink": after.st_nlink, "device": after.st_dev, "inode": after.st_ino}


def checked_remote(row, item):
    if (row.get("bytes") != item["bytes"] or row.get("sha256") != item["sha256"]
            or row.get("full_get_sha256_verified") is not True or row.get("version_id") is not None):
        raise RuntimeError("REMOTE_FULL_GET_BINDING_FAILED:" + item["path"])
    if row.get("bucket") != BUCKET:
        raise RuntimeError("REMOTE_BUCKET_BINDING_FAILED:" + item["path"])
    key = row.get("key") or row.get("s3_key")
    if not key:
        raise RuntimeError("REMOTE_RESTORE_KEY_MISSING:" + item["path"])
    return {"bucket": row.get("bucket", BUCKET), "key": key, "bytes": item["bytes"],
            "sha256": item["sha256"], "etag": row.get("etag"),
            "version_id": row.get("version_id"), "full_get_sha256_verified": True}


def proof(item):
    docs = [read_pin(rel, expected) for rel, expected in item["proofs"]]
    kind = item["kind"]
    if kind == "output-source-bundle":
        receipt, local_audit, freeze = docs
        if receipt.get("status") != "SOURCE_BUNDLE_S3_FULL_BYTES_VERIFIED":
            raise RuntimeError("SOURCE_BUNDLE_REMOTE_STATUS")
        if local_audit.get("status") != "ALL_SOURCE_ARCHIVE_MEMBERS_FULL_SHA256_VERIFIED":
            raise RuntimeError("SOURCE_BUNDLE_MEMBER_AUDIT_STATUS")
        archive = freeze.get("source_bundle") or {}
        ref = receipt.get("reference") or {}
        if (archive.get("bytes") != item["bytes"] or archive.get("sha256") != item["sha256"]
                or pathlib.PurePosixPath(archive.get("path", "")).name != pathlib.PurePosixPath(item["path"]).name
                or receipt.get("freeze_sha256") != item["proofs"][2][1]):
            raise RuntimeError("SOURCE_BUNDLE_FREEZE_JOIN")
        row = {"bucket": ref.get("bucket"), "key": ref.get("key"), "bytes": ref.get("bytes"),
               "sha256": ref.get("sha256"), "etag": ref.get("etag"),
               "version_id": ref.get("version_id"),
               "full_get_sha256_verified": ref.get("verification") == "DOWNLOADED_FULL_OBJECT_SHA256"}
        return checked_remote(row, item)
    if kind == "candidate-helper-offline-protocol-fixture":
        receipt, verification, run_receipt = docs
        if (receipt.get("status") != "PROTOCOL_V3_PASS_EVIDENCE_FULL_GET_VERIFIED"
                or verification.get("status") != "RECEIPT_FULL_GET_VERIFIED"
                or run_receipt.get("status") != "RESULTS_ARCHIVED"
                or run_receipt.get("admission_eligible") is not False):
            raise RuntimeError("HELPER_V3_SCOPE_OR_GET_STATUS")
        row = next((x for x in receipt.get("run_evidence_items", [])
                    if x.get("sha256") == item["sha256"] and x.get("bytes") == item["bytes"]), None)
        if not row or run_receipt.get("archive_sha256") != item["sha256"]:
            raise RuntimeError("HELPER_V3_ARCHIVE_JOIN")
        full_get = verification.get("receipt_full_get", {})
        if full_get.get("full_get_sha256_verified") is not True:
            raise RuntimeError("HELPER_V3_RECEIPT_GET_MISSING")
        row = {**row, "key": row.get("s3_key"), "bucket": receipt.get("s3_bucket")}
        return checked_remote(row, item)
    if kind == "offline-x86-tcg-run003-evidence":
        receipt, verification = docs
        if (receipt.get("status") != "ALL_SELECTED_MIXED_RESULT_EVIDENCE_FULL_GET_VERIFIED"
                or verification.get("status") != "RECEIPT_FULL_GET_VERIFIED"):
            raise RuntimeError("FULLSYSTEM_RUN003_GET_STATUS")
        row = next((x for x in receipt.get("items", [])
                    if x.get("sha256") == item["sha256"] and x.get("bytes") == item["bytes"]), None)
        if not row:
            raise RuntimeError("FULLSYSTEM_RUN003_ARCHIVE_JOIN")
        return checked_remote({**row, "key": row.get("s3_key"), "bucket": receipt.get("s3_bucket")}, item)
    if kind == "protocol-current-offline-preservation":
        receipt, index = docs
        if (receipt.get("status") != "PROTOCOL_CURRENT_PRESERVATION_FULL_GET_VERIFIED"
                or receipt.get("admission_eligible") is not False
                or receipt.get("no_qualification_upgrade") is not True
                or index.get("status") != "PROTOCOL_CURRENT_COMPONENT_INTEGRATION_EVIDENCE_SELECTED"):
            raise RuntimeError("PROTOCOL_CURRENT_GET_OR_SCOPE_STATUS")
        archive_ref = receipt.get("archive", {})
        if archive_ref.get("sha256") != item["sha256"] or archive_ref.get("bytes") != item["bytes"]:
            raise RuntimeError("PROTOCOL_CURRENT_ARCHIVE_REF")
        row = next((x for x in receipt.get("objects", [])
                    if x.get("sha256") == item["sha256"] and x.get("bytes") == item["bytes"]), None)
        if not row:
            raise RuntimeError("PROTOCOL_CURRENT_FULL_GET_ROW")
        return checked_remote({**row, "bucket": BUCKET}, item)
    raise RuntimeError("UNKNOWN_ITEM_KIND")


def check():
    strict = read_pin(STRICT_REL, STRICT_SHA)
    if strict.get("status") != "QUALIFIED_NATIVE_RUNTIME99_CONTROLLER_SOURCE_TRANSITION":
        raise RuntimeError("CURRENT_STRICT_STATUS_CHANGED")
    read_pin(FREEZE_REL, FREEZE_SHA)
    read_pin(BUILD_REL, BUILD_SHA)
    rows = []
    for item in ITEMS:
        remote = proof(item)
        local = identity(item["path"], item["bytes"], item["sha256"])
        rows.append({**item, "local_identity": local, "restore": remote})
    for source in (ROOT / "python").rglob("*.py"):
        text = source.read_text(errors="ignore")
        for item in ITEMS:
            if item["path"] in text or pathlib.PurePosixPath(item["path"]).name in text:
                raise RuntimeError("PRODUCTION_PYTHON_REFERENCE:" + str(source.relative_to(ROOT)))
    return {
        "schema": "qualification-archive-local-release-inventory-v1",
        "status": "PREFLIGHT_ONLY_NOT_RELEASED",
        "item_count": len(rows),
        "items": rows,
        "strict_source_ref": {"path": STRICT_REL, "bytes": (ROOT / STRICT_REL).stat().st_size, "sha256": STRICT_SHA},
        "source_freeze_ref": {"path": FREEZE_REL, "bytes": (ROOT / FREEZE_REL).stat().st_size, "sha256": FREEZE_SHA},
        "build_manifest_ref": {"path": BUILD_REL, "bytes": (ROOT / BUILD_REL).stat().st_size, "sha256": BUILD_SHA},
        "free_bytes_before": shutil.disk_usage(ROOT).free,
        "minimum_free_bytes": FLOOR,
        "release_bytes": sum(item["bytes"] for item in rows),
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
    stable = {key: value for key, value in inventory.items() if key != "free_bytes_before"}
    inventory_sha = sha(canon(stable))
    inventory["inventory_sha256"] = inventory_sha
    print(canon(inventory).decode(), end="")
    if not args.execute:
        return
    if not args.root_review or not args.root_review_sha256:
        raise RuntimeError("EXACT_ROOT_REVIEW_REQUIRED")
    review_path = pathlib.Path(args.root_review)
    review_raw = review_path.read_bytes()
    if sha(review_raw) != args.root_review_sha256:
        raise RuntimeError("ROOT_REVIEW_HASH_MISMATCH")
    review = json.loads(review_raw)
    helper_sha = sha(pathlib.Path(__file__).read_bytes())
    if (review.get("schema") != "qualification-archive-local-release-root-review-v1"
            or review.get("status") != "ROOT_APPROVED_EXACT_FOUR_ARCHIVE_RELEASE"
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
        stable_current = {key: value for key, value in current.items() if key != "free_bytes_before"}
        if stable_current != stable:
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
        durable(OUT / "STARTED.json", canon({"status": "STARTED", "inventory_sha256": inventory_sha,
                "helper_sha256": helper_sha, "root_review_sha256": args.root_review_sha256}))
        for index, item in enumerate(inventory["items"], 1):
            base = OUT / f"item-{index:02d}"
            durable(base / "restore-locator.json", canon(item["restore"]))
            durable(base / "beforeimage.json", canon({"path": item["path"], "identity": item["local_identity"],
                    "proofs": item["proofs"], "restore_locator": "restore-locator.json"}))
            durable(base / "unlink-intent.json", canon({"status": "INTENT_DURABLE", "path": item["path"],
                    "bytes": item["bytes"], "sha256": item["sha256"], "beforeimage": "beforeimage.json",
                    "restore_locator": "restore-locator.json"}))
        for index, item in enumerate(inventory["items"], 1):
            target = ROOT / item["path"]
            if identity(item["path"], item["bytes"], item["sha256"]) != item["local_identity"]:
                raise RuntimeError("TARGET_CHANGED_BEFORE_UNLINK:" + item["path"])
            target.unlink()
            fd = os.open(target.parent, os.O_RDONLY)
            os.fsync(fd)
            os.close(fd)
            durable(OUT / f"item-{index:02d}" / "terminal.json", canon({"status": "RELEASED_LOCAL_ARCHIVE_COPY",
                    "path": item["path"], "bytes": item["bytes"], "sha256": item["sha256"],
                    "restore_locator": "restore-locator.json"}))
        durable(OUT / "terminal.json", canon({"status": "RELEASED_FOUR_LOCAL_ARCHIVE_COPIES",
                "release_bytes": inventory["release_bytes"], "free_bytes_after": shutil.disk_usage(ROOT).free,
                "minimum_free_bytes": FLOOR, "campaign_admission": False, "deployment_authorized": False,
                "dispatch_authorized": False, "query_invoked": False, "reserve_access": False}))


if __name__ == "__main__":
    main()
