#!/usr/bin/env python3
"""One-shot streaming full-GET and member verifier for the reviewed archive.

It never writes an archive or extracts members to disk. Network execution is
blocked unless a separate root review binds this verifier and all exact inputs.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import importlib.util
import json
import os
import pathlib
import stat
import sys
import tarfile
from datetime import datetime, timezone

CAP = pathlib.Path(__file__).resolve().parents[3]
BASE_REL = "Q/retired-build-cache-retention-v1/v2"
MANIFEST_REL = BASE_REL + "/manifest-v2.json"
UPLOAD_REVIEW_REL = BASE_REL + "/root-preservation-review-v2.json"
RESULT_REL = BASE_REL + "/upload-run-v1/result-v1.json"
UPLOAD_STARTED_REL = BASE_REL + "/upload-run-v1/upload-started.json"
VERIFIER_REL = BASE_REL + "/verify_full_get_v2.py"
FULL_GET_REL = BASE_REL + "/full-get-v2"
FULL_GET_REVIEW_REL = FULL_GET_REL + "/root-review-v2.json"
ACCOUNT = "356764711652"
PROFILE = "edinburgh-shyam"
REGION = "us-west-1"
BUCKET = "harsh-lambda-full-v1-356764711652"
MANIFEST_SHA = "447bf03fef3f963bc9072d80f5ca800a08dff8836beb67fbaa61237e188906d3"
UPLOAD_REVIEW_SHA = "ef38764843303579044c51b55b21b14fd679985142acc817bd4cad50b5b4afb4"
UPLOAD_RESULT_SHA = "32e685a93187f3f9b70522e035486c2f9d56207f5455820cd59137aac722a5ee"
MAX_ARCHIVE_BYTES = 1024 * 1024 * 1024
READ_CHUNK = 1024 * 1024


def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def file_ref(rel: str) -> dict:
    p = CAP / rel
    if p.is_symlink() or not p.is_file():
        raise RuntimeError("EXPECTED_NONSYMLINK_REGULAR_FILE:" + rel)
    raw = p.read_bytes()
    return {"path": rel, "bytes": len(raw), "sha256": sha(raw)}


def safe_json_ref(rel: str, expected: dict) -> tuple[dict, bytes]:
    actual = file_ref(rel)
    if actual != expected:
        raise RuntimeError("PINNED_JSON_REF_MISMATCH:" + rel)
    raw = (CAP / rel).read_bytes()
    return json.loads(raw), raw


class HashingBody:
    """Wrap the streaming response body without buffering the whole object."""
    def __init__(self, body):
        self.body = body
        self.digest = hashlib.sha256()
        self.bytes_read = 0

    def read(self, size: int = -1) -> bytes:
        if size is None or size < 0 or size > READ_CHUNK:
            size = READ_CHUNK
        chunk = self.body.read(size)
        if chunk:
            self.digest.update(chunk)
            self.bytes_read += len(chunk)
        return chunk

    def readable(self):
        return True

    def seekable(self):
        return False


def hash_member(fileobj, expected_bytes: int) -> tuple[int, str]:
    h = hashlib.sha256()
    total = 0
    while True:
        chunk = fileobj.read(READ_CHUNK)
        if not chunk:
            break
        total += len(chunk)
        if total > expected_bytes:
            raise RuntimeError("TAR_MEMBER_OVERSIZE")
        h.update(chunk)
    if total != expected_bytes:
        raise RuntimeError("TAR_MEMBER_SIZE_MISMATCH")
    return total, h.hexdigest()


def verify_archive_stream(body, manifest: dict, expected_archive_bytes: int, expected_archive_sha256: str) -> dict:
    raw = HashingBody(body)
    gz = gzip.GzipFile(fileobj=raw, mode="rb")
    verified = []
    tar_logical = 0
    try:
        with tarfile.open(fileobj=gz, mode="r|") as tf:
            iterator = iter(tf)
            embedded = next(iterator, None)
            if embedded is None or embedded.name != "_retention/manifest.json" or not embedded.isreg():
                raise RuntimeError("EMBEDDED_MANIFEST_MISSING_OR_INVALID")
            if embedded.size < 1 or embedded.size > 2 * 1024 * 1024:
                raise RuntimeError("EMBEDDED_MANIFEST_SIZE_REFUSED")
            embedded_file = tf.extractfile(embedded)
            embedded_raw = embedded_file.read(embedded.size + 1) if embedded_file else b""
            expected_embedded = (json.dumps(manifest, sort_keys=True, separators=(",", ":")) + "\n").encode()
            if embedded_raw != expected_embedded:
                raise RuntimeError("EMBEDDED_MANIFEST_CONTENT_MISMATCH")

            expected_rows = sorted(manifest["members"], key=lambda row: row["path"])
            seen = {embedded.name}
            for row in expected_rows:
                member = next(iterator, None)
                rel = row["path"]
                if member is None or member.name != rel:
                    raise RuntimeError("MEMBER_ORDER_OR_MISSING:" + rel)
                if member.name in seen:
                    raise RuntimeError("DUPLICATE_TAR_MEMBER:" + member.name)
                seen.add(member.name)
                if not member.isreg() or member.linkname:
                    raise RuntimeError("NONREGULAR_TAR_MEMBER:" + member.name)
                if (member.size != row["bytes"] or stat.S_IMODE(member.mode) != row["mode"]
                        or member.uid != row["uid"] or member.gid != row["gid"]
                        or int(member.mtime) != row["mtime_ns"] // 1_000_000_000):
                    raise RuntimeError("TAR_MEMBER_METADATA_MISMATCH:" + rel)
                src = tf.extractfile(member)
                if src is None:
                    raise RuntimeError("TAR_MEMBER_BODY_MISSING:" + rel)
                n, digest = hash_member(src, row["bytes"])
                if digest != row["sha256"]:
                    raise RuntimeError("TAR_MEMBER_SHA256_MISMATCH:" + rel)
                verified.append({"path": rel, "bytes": n, "sha256": digest})
                tar_logical += n
            extra = next(iterator, None)
            if extra is not None:
                raise RuntimeError("UNKNOWN_OR_DUPLICATE_TAR_MEMBER:" + extra.name)

            # Consume tar trailer/padding and force gzip CRC/trailer validation.
            while True:
                tail = tf.fileobj.read(READ_CHUNK)
                if not tail:
                    break
                if any(tail):
                    raise RuntimeError("NONZERO_TAR_TRAILING_DATA")
        while True:
            tail = gz.read(READ_CHUNK)
            if not tail:
                break
            if any(tail):
                raise RuntimeError("NONZERO_GZIP_TRAILING_DATA")
    finally:
        gz.close()

    # Read the underlying streaming body through EOF even if gzip read-ahead
    # stopped before the last HTTP bytes. Hash those bytes as part of the S3 body.
    raw_tail = 0
    while True:
        chunk = raw.read(READ_CHUNK)
        if not chunk:
            break
        raw_tail += len(chunk)
    if raw.bytes_read != expected_archive_bytes:
        raise RuntimeError("REMOTE_CONTENT_LENGTH_MISMATCH")
    if raw.digest.hexdigest() != expected_archive_sha256:
        raise RuntimeError("REMOTE_ARCHIVE_SHA256_MISMATCH")
    if len(verified) != manifest["member_count"] or tar_logical != manifest["logical_bytes"]:
        raise RuntimeError("MEMBER_COUNT_OR_LOGICAL_BYTES_MISMATCH")
    return {"archive_bytes": raw.bytes_read, "archive_sha256": raw.digest.hexdigest(),
            "members_verified": len(verified), "logical_bytes_verified": tar_logical,
            "raw_tail_bytes_after_gzip": raw_tail, "members": verified}


def verify_remote_object(s3, result: dict, manifest: dict) -> tuple[dict, str]:
    """Perform exactly one conditional GetObject, then stream-verify to EOF."""
    request = {"Bucket": BUCKET, "Key": result["key"], "ExpectedBucketOwner": ACCOUNT,
               "IfMatch": result["etag"], "ChecksumMode": "ENABLED"}
    if result.get("version_id") is not None:
        request["VersionId"] = result["version_id"]
    response = s3.get_object(**request)
    body = response["Body"]
    request_id = response.get("ResponseMetadata", {}).get("RequestId")
    try:
        if (response.get("ResponseMetadata", {}).get("HTTPStatusCode") != 200
                or response.get("ETag") != result["etag"]
                or response.get("ContentLength") != result["archive_bytes"]
                or response.get("VersionId") != result.get("version_id")
                or not request_id):
            raise RuntimeError("FULL_GET_RESPONSE_METADATA_MISMATCH")
        return verify_archive_stream(body, manifest, result["archive_bytes"], result["archive_sha256"]), request_id
    finally:
        body.close()


def append_event(path: pathlib.Path, row: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    data = (json.dumps(row, sort_keys=True, separators=(",", ":")) + "\n").encode()
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    try:
        view = memoryview(data)
        while view:
            n = os.write(fd, view)
            if n <= 0:
                raise OSError("SHORT_WRITE")
            view = view[n:]
        os.fsync(fd)
    finally:
        os.close(fd)


def failure_progress(compressed_bytes: int, request_id: str | None) -> dict:
    return {"compressed_bytes_consumed": compressed_bytes,
            "members_verified_before_failure": None,
            "member_count_availability": "NOT_RECORDED_DURING_STREAM_FAILURE",
            "response_request_id": request_id}


def write_json_once(path: pathlib.Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = (json.dumps(value, sort_keys=True, indent=2) + "\n").encode()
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


def load_local_inputs(review_path: pathlib.Path, review_sha: str) -> tuple[dict, dict, dict, dict]:
    manifest_path = CAP / MANIFEST_REL
    manifest_raw = manifest_path.read_bytes()
    if sha(manifest_raw) != MANIFEST_SHA:
        raise RuntimeError("MANIFEST_PIN_MISMATCH")
    upload_review_raw = (CAP / UPLOAD_REVIEW_REL).read_bytes()
    if sha(upload_review_raw) != UPLOAD_REVIEW_SHA:
        raise RuntimeError("UPLOAD_REVIEW_PIN_MISMATCH")
    result_raw = (CAP / RESULT_REL).read_bytes()
    if sha(result_raw) != UPLOAD_RESULT_SHA:
        raise RuntimeError("UPLOAD_RESULT_PIN_MISMATCH")
    review_raw = review_path.read_bytes()
    if sha(review_raw) != review_sha:
        raise RuntimeError("FULL_GET_REVIEW_SHA_MISMATCH")
    manifest = json.loads(manifest_raw)
    upload_review = json.loads(upload_review_raw)
    result = json.loads(result_raw)
    review = json.loads(review_raw)
    if manifest.get("schema_version") != "retired-build-cache-retention-manifest-v2":
        raise RuntimeError("MANIFEST_SCHEMA_MISMATCH")
    if result.get("status") != "MULTIPART_COMPLETE_UPLOAD_ONLY_FULL_GET_PENDING" or result.get("object_count") != 1:
        raise RuntimeError("UPLOAD_RESULT_NOT_COMPLETE_SINGLE_OBJECT")
    if (result.get("manifest_sha256") != MANIFEST_SHA or result.get("archive_bytes", 0) > MAX_ARCHIVE_BYTES
            or result.get("logical_bytes") != manifest.get("logical_bytes") or result.get("member_count") != manifest.get("member_count")):
        raise RuntimeError("UPLOAD_RESULT_MANIFEST_JOIN_MISMATCH")
    if upload_review.get("key") != result.get("key") or upload_review.get("status") != "ROOT_REVIEWED_EXACT_BUILD_CACHE_MULTIPART_PRESERVATION_V2":
        raise RuntimeError("UPLOAD_REVIEW_RESULT_JOIN_MISMATCH")
    if (review.get("schema_version") != "retired-build-cache-full-get-root-review-v2"
            or review.get("status") != "ROOT_REVIEWED_EXACT_FULL_GET_MEMBER_VERIFICATION"):
        raise RuntimeError("FULL_GET_ROOT_REVIEW_STATUS_REFUSED")
    expected_refs = {
        "verifier_ref": {"path": VERIFIER_REL, "bytes": (CAP / VERIFIER_REL).stat().st_size, "sha256": sha((CAP / VERIFIER_REL).read_bytes())},
        "manifest_ref": {"path": MANIFEST_REL, "bytes": len(manifest_raw), "sha256": MANIFEST_SHA},
        "upload_review_ref": {"path": UPLOAD_REVIEW_REL, "bytes": len(upload_review_raw), "sha256": UPLOAD_REVIEW_SHA},
        "upload_result_ref": {"path": RESULT_REL, "bytes": len(result_raw), "sha256": UPLOAD_RESULT_SHA},
    }
    for key, expected in expected_refs.items():
        if review.get(key) != expected:
            raise RuntimeError("FULL_GET_REVIEW_REF_MISMATCH:" + key)
    if (review.get("account") != ACCOUNT or review.get("profile") != PROFILE or review.get("region") != REGION
            or review.get("bucket") != BUCKET or review.get("key") != result.get("key")
            or review.get("etag") != result.get("etag") or review.get("version_id") != result.get("version_id")
            or review.get("content_length") != result.get("archive_bytes")
            or review.get("archive_sha256") != result.get("archive_sha256")
            or review.get("max_get_attempts") != 1):
        raise RuntimeError("FULL_GET_REVIEW_OBJECT_JOIN_MISMATCH")
    if any(review.get(flag) is not False for flag in ("local_removal", "campaign_admission", "deployment_authorized", "dispatch_authorized", "query_invoked", "native_recompiled_by_archiver")):
        raise RuntimeError("FULL_GET_REVIEW_FORBIDDEN_FLAG")
    if result.get("bucket") != BUCKET or result.get("key") != upload_review.get("key"):
        raise RuntimeError("PINNED_BUCKET_KEY_MISMATCH")
    return manifest, upload_review, result, review


def execute(review_path: pathlib.Path, review_sha: str, receipt_dir: pathlib.Path) -> dict:
    manifest, upload_review, result, review = load_local_inputs(review_path, review_sha)
    # Reuse the exact reviewed manifest validator from the pinned uploader bytes.
    uploader_ref = upload_review.get("uploader_ref", {})
    uploader_path = CAP / uploader_ref.get("path", "")
    uploader_raw = uploader_path.read_bytes()
    if len(uploader_raw) != uploader_ref.get("bytes") or sha(uploader_raw) != uploader_ref.get("sha256"):
        raise RuntimeError("UPLOADER_SOURCE_DRIFT")
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader("verified_retired_cache_uploader", loader=None))
    module.__file__ = str(uploader_path)
    exec(compile(uploader_raw, str(uploader_path), "exec"), module.__dict__)
    module.load_exact_manifest(CAP / MANIFEST_REL, MANIFEST_SHA)

    receipt_dir = receipt_dir.absolute()
    receipt_dir.relative_to(CAP / FULL_GET_REL)
    if receipt_dir.exists():
        raise RuntimeError("FULL_GET_RECEIPT_DIR_EXISTS_NO_RESUME")
    receipt_dir.mkdir(parents=True, exist_ok=False)
    operations = receipt_dir / "operations.jsonl"
    append_event(operations, {"status": "STARTED", "operation": "retired-build-cache-exact-full-get-v2",
        "review_ref": {"path": review_path.relative_to(CAP).as_posix(), "bytes": review_path.stat().st_size, "sha256": review_sha},
        "manifest_sha256": MANIFEST_SHA, "upload_result_sha256": UPLOAD_RESULT_SHA,
        "bucket": BUCKET, "key": result["key"], "etag": result["etag"], "version_id": result.get("version_id"),
        "content_length": result["archive_bytes"], "archive_sha256": result["archive_sha256"],
        "started_utc": datetime.now(timezone.utc).isoformat(), "max_s3_get_requests": 1,
        "local_archive_write": False, "member_extraction": False, "local_removal": False})

    body = None
    raw_reader = None
    try:
        import boto3
        from botocore.config import Config
        from botocore.exceptions import ClientError

        session = boto3.Session(profile_name=PROFILE, region_name=REGION)
        cfg = Config(connect_timeout=5, read_timeout=120, retries={"total_max_attempts": 1, "mode": "standard"}, s3={"addressing_style": "path"})
        sts = session.client("sts", region_name=REGION, config=Config(connect_timeout=5, read_timeout=20, retries={"total_max_attempts": 1, "mode": "standard"}))
        identity = sts.get_caller_identity()
        if identity.get("Account") != ACCOUNT or identity.get("Arn") != review.get("principal_arn"):
            raise RuntimeError("AWS_CALLER_IDENTITY_MISMATCH")
        s3 = session.client("s3", region_name=REGION, config=cfg)
        request = {"Bucket": BUCKET, "Key": result["key"], "ExpectedBucketOwner": ACCOUNT,
                   "IfMatch": result["etag"], "ChecksumMode": "ENABLED"}
        if result.get("version_id") is not None:
            request["VersionId"] = result["version_id"]
        response = s3.get_object(**request)
        body = response["Body"]
        etag = response.get("ETag")
        content_length = response.get("ContentLength")
        version_id = response.get("VersionId")
        request_id = response.get("ResponseMetadata", {}).get("RequestId")
        if (response.get("ResponseMetadata", {}).get("HTTPStatusCode") != 200 or etag != result["etag"]
                or content_length != result["archive_bytes"] or version_id != result.get("version_id")
                or not request_id):
            raise RuntimeError("FULL_GET_RESPONSE_METADATA_MISMATCH")
        append_event(operations, {"status": "GET_RESPONSE_METADATA_VERIFIED_STREAMING", "bucket": BUCKET,
            "key": result["key"], "etag": etag, "version_id": version_id, "content_length": content_length,
            "request_id": request_id, "received_utc": datetime.now(timezone.utc).isoformat()})
        raw_reader = HashingBody(body)
        summary = verify_archive_stream(raw_reader, manifest, result["archive_bytes"], result["archive_sha256"])
        proof = {"schema_version": "retired-build-cache-full-get-proof-v2",
            "status": "FULL_GET_BYTES_AND_ALL_MEMBERS_VERIFIED_NOT_RELEASE_AUTHORITY",
            "result_ref": {"path": RESULT_REL, "bytes": len((CAP / RESULT_REL).read_bytes()), "sha256": UPLOAD_RESULT_SHA},
            "manifest_ref": {"path": MANIFEST_REL, "bytes": (CAP / MANIFEST_REL).stat().st_size, "sha256": MANIFEST_SHA},
            "upload_review_ref": {"path": UPLOAD_REVIEW_REL, "bytes": (CAP / UPLOAD_REVIEW_REL).stat().st_size, "sha256": UPLOAD_REVIEW_SHA},
            "full_get_review_ref": {"path": review_path.relative_to(CAP).as_posix(), "bytes": review_path.stat().st_size, "sha256": review_sha},
            "object": {"bucket": BUCKET, "key": result["key"], "etag": etag, "version_id": version_id,
                       "content_length": content_length, "request_id": request_id,
                       "archive_bytes": summary["archive_bytes"], "archive_sha256": summary["archive_sha256"]},
            "member_count": summary["members_verified"], "logical_bytes": summary["logical_bytes_verified"],
            "raw_tail_bytes_after_gzip": summary["raw_tail_bytes_after_gzip"],
            "local_archive_written": False, "member_extraction": False, "local_removal": False,
            "campaign_admission": False, "deployment_authorized": False, "dispatch_authorized": False,
            "query_invoked": False, "native_recompiled_by_archiver": False,
            "verified_utc": datetime.now(timezone.utc).isoformat()}
        proof_path = receipt_dir / "proof-v1.json"
        write_json_once(proof_path, proof)
        append_event(operations, {"status": proof["status"], "proof_sha256": sha(proof_path.read_bytes()),
            "archive_bytes": summary["archive_bytes"], "archive_sha256": summary["archive_sha256"],
            "member_count": summary["members_verified"], "logical_bytes": summary["logical_bytes_verified"],
            "request_id": request_id, "completed_utc": datetime.now(timezone.utc).isoformat()})
        return proof
    except BaseException as exc:
        if raw_reader is not None:
            consumed = raw_reader.bytes_read
        else:
            consumed = 0
        append_event(operations, {"status": "FAILED_FULL_GET_REQUIRES_REVIEW_NO_RETRY", "error_type": type(exc).__name__,
            **failure_progress(consumed, request_id if "request_id" in locals() else None),
            "failed_utc": datetime.now(timezone.utc).isoformat()})
        raise
    finally:
        if body is not None:
            body.close()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--review", default=FULL_GET_REVIEW_REL)
    ap.add_argument("--review-sha256", required=True)
    ap.add_argument("--profile", required=True)
    ap.add_argument("--region", required=True)
    ap.add_argument("--bucket", required=True)
    ap.add_argument("--bucket-owner", required=True)
    ap.add_argument("--receipt-dir", default=FULL_GET_REL + "/run-v1")
    ap.add_argument("--execute", action="store_true")
    args = ap.parse_args()
    if (args.profile != PROFILE or args.region != REGION or args.bucket != BUCKET or args.bucket_owner != ACCOUNT):
        raise RuntimeError("CLI_TARGET_MISMATCH")
    review_path = pathlib.Path(args.review)
    review = json.loads(review_path.read_bytes())
    if sha(review_path.read_bytes()) != args.review_sha256:
        raise RuntimeError("FULL_GET_REVIEW_SHA_MISMATCH")
    load_local_inputs(review_path, args.review_sha256)
    if not args.execute:
        print(json.dumps({"status": "DRY_RUN_LOCAL_REFS_VALIDATED_NO_NETWORK", "manifest_sha256": MANIFEST_SHA,
                          "upload_result_sha256": UPLOAD_RESULT_SHA, "get_requests": 0}, sort_keys=True))
        return 0
    proof = execute(review_path, args.review_sha256, CAP / args.receipt_dir)
    print(json.dumps({"status": proof["status"], "proof_path": str((CAP / args.receipt_dir / "proof-v1.json").relative_to(CAP)),
                      "archive_sha256": proof["object"]["archive_sha256"], "members": proof["member_count"]}, sort_keys=True))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"RETIRED_CACHE_FULL_GET_REFUSED:{type(exc).__name__}:{exc}", file=sys.stderr)
        raise SystemExit(2)
