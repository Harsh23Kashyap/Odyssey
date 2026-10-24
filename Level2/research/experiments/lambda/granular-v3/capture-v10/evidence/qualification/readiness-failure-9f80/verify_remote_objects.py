#!/usr/bin/env python3
"""Stream-verify the recorded objects for readiness attempt 9f80c58e.

Read-only S3 operation: GET only. Object bytes are hashed in memory in 1 MiB
blocks and never written to the local workspace. This script deliberately makes
no archive, trace-completeness, or cohort-qualification claim.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import sys
from datetime import datetime, timezone

ATTEMPT_ID = "9f80c58e-9b83-4dd6-8a16-6368ea23e671"
HERE = Path(__file__).resolve().parent
INDEX_PATH = HERE / "index.json"
REQUEST_PATH = (
    HERE.parents[1]
    / "attempts"
    / "readiness"
    / "Q3-sf2-m10240-n1"
    / ATTEMPT_ID
    / "request.json"
)
INDEX_V2_PATH = HERE / "index-v2.json"
RECEIPT_PATH = HERE / "verify-remote-objects-receipt.json"
MAX_OBJECTS = 1000
MAX_TOTAL_BYTES = 17 * 1024**3
READ_SIZE = 1024 * 1024
MAX_INDEX_FILE_BYTES = 4 * 1024 * 1024
MAX_REQUEST_FILE_BYTES = 4 * 1024 * 1024


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while block := stream.read(READ_SIZE):
            digest.update(block)
    return digest.hexdigest()


def read_json_bounded(path: Path, cap: int) -> object:
    with path.open("rb") as stream:
        encoded = stream.read(cap + 1)
    if len(encoded) > cap:
        raise ValueError(f"INPUT_FILE_TOO_LARGE:{path.name}")
    return json.loads(encoded)


def error_code(error: Exception) -> str:
    response = getattr(error, "response", None)
    if isinstance(response, dict):
        value = response.get("Error", {}).get("Code")
        if isinstance(value, str):
            return value[:128]
    return type(error).__name__[:128]


def validate_inputs(index: object, request: object) -> tuple[str, str, list[dict]]:
    if not isinstance(index, dict) or not isinstance(request, dict):
        raise ValueError("INDEX_OR_REQUEST_SHAPE")
    if index.get("attempt_id") != ATTEMPT_ID or request.get("attempt_id") != ATTEMPT_ID:
        raise ValueError("ATTEMPT_ID_MISMATCH")
    bucket = request.get("artifact_bucket")
    request_prefix = request.get("artifact_prefix")
    if not isinstance(bucket, str) or not bucket or not isinstance(request_prefix, str):
        raise ValueError("REQUEST_BUCKET_OR_PREFIX_MISSING")
    prefix = request_prefix.rstrip("/") + "/"
    if index.get("bucket") != bucket or index.get("prefix") != prefix:
        raise ValueError("INDEX_BUCKET_OR_PREFIX_MISMATCH")
    objects = index.get("objects")
    if not isinstance(objects, list) or not objects or len(objects) > MAX_OBJECTS:
        raise ValueError("OBJECT_COUNT_LIMIT")
    total = 0
    seen = set()
    for item in objects:
        if not isinstance(item, dict):
            raise ValueError("OBJECT_ENTRY_SHAPE")
        key = item.get("key")
        size = item.get("bytes")
        if (not isinstance(key, str) or not key.startswith(prefix)
                or any(part in ("", ".", "..") for part in key[len(prefix):].split("/"))
                or type(size) is not int or size < 0):
            raise ValueError("OBJECT_KEY_OR_SIZE_INVALID")
        if key in seen:
            raise ValueError("DUPLICATE_OBJECT_KEY")
        seen.add(key)
        total += size
        if total > MAX_TOTAL_BYTES:
            raise ValueError("EXPECTED_TOTAL_BYTE_LIMIT")
        version_id = item.get("version_id", item.get("VersionId"))
        if version_id is not None and (not isinstance(version_id, str) or not version_id):
            raise ValueError("VERSION_ID_INVALID")
        expected_sha = item.get("sha256")
        if expected_sha is not None and (
            not isinstance(expected_sha, str) or len(expected_sha) != 64
            or any(character not in "0123456789abcdef" for character in expected_sha)
        ):
            raise ValueError("EXPECTED_SHA256_INVALID")
    return bucket, prefix, objects


def stream_object(s3, bucket: str, item: dict, remaining_budget: int) -> dict:
    key = item["key"]
    expected_bytes = item["bytes"]
    version_id = item.get("version_id", item.get("VersionId"))
    get_args = {"Bucket": bucket, "Key": key}
    if version_id is not None:
        get_args["VersionId"] = version_id
    result = {
        "key": key,
        "expected_bytes": expected_bytes,
        "expected_sha256": item.get("sha256"),
        "expected_etag": item.get("etag"),
        "requested_version_id": version_id,
        "streamed_bytes": 0,
        "sha256": None,
        "etag": None,
        "version_id": None,
        "metadata_sha256": None,
        "content_length": None,
        "checks": {},
        "read_status": "NOT_STARTED",
        "error_code": None,
    }
    response = None
    digest = hashlib.sha256()
    total = 0
    budget_exceeded = False
    try:
        response = s3.get_object(**get_args)
        result["etag"] = response.get("ETag")
        result["version_id"] = response.get("VersionId")
        result["content_length"] = response.get("ContentLength")
        metadata = response.get("Metadata") or {}
        if isinstance(metadata, dict):
            result["metadata_sha256"] = metadata.get("sha256", metadata.get("SHA256"))
        body = response["Body"]
        try:
            while True:
                available = remaining_budget - total
                if available == 0:
                    if response.get("ContentLength") == total:
                        break
                    budget_exceeded = True
                    result["read_status"] = "TOTAL_STREAM_BUDGET_EXCEEDED"
                    break
                block = body.read(min(READ_SIZE, available))
                if not block:
                    break
                if len(block) > available:
                    allowed = available
                    if allowed:
                        digest.update(block[:allowed])
                        total += allowed
                    budget_exceeded = True
                    result["read_status"] = "TOTAL_STREAM_BUDGET_EXCEEDED"
                    break
                digest.update(block)
                total += len(block)
        finally:
            body.close()
        result["streamed_bytes"] = total
        result["sha256"] = digest.hexdigest()
        if not budget_exceeded:
            result["read_status"] = "STREAMED"
        result["checks"] = {
            "bytes_match_expected": total == expected_bytes,
            "content_length_match_expected": response.get("ContentLength") == expected_bytes,
            "etag_match_expected": item.get("etag") is None or response.get("ETag") == item.get("etag"),
            "version_id_match_requested": version_id is None or response.get("VersionId") == version_id,
            "sha256_match_expected": item.get("sha256") is None or digest.hexdigest() == item.get("sha256"),
            "sha256_match_s3_metadata": (
                result["metadata_sha256"] is None or digest.hexdigest() == result["metadata_sha256"]
            ),
            "stream_budget_respected": not budget_exceeded,
        }
    except Exception as error:
        result["read_status"] = "GET_OR_STREAM_ERROR"
        result["error_code"] = error_code(error)
        result["streamed_bytes"] = total
        result["sha256"] = digest.hexdigest() if total else None
        result["checks"] = {"stream_budget_respected": not budget_exceeded}
    return result


def write_immutable(path: Path, value: dict) -> None:
    encoded = (json.dumps(value, sort_keys=True, indent=2) + "\n").encode("utf-8")
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    fd = os.open(path, flags, 0o600)
    with os.fdopen(fd, "wb") as stream:
        stream.write(encoded)
        stream.flush()
        os.fsync(stream.fileno())


def main() -> int:
    for output in (INDEX_V2_PATH, RECEIPT_PATH):
        if output.exists():
            raise FileExistsError(f"immutable output already exists: {output.name}")
    index = read_json_bounded(INDEX_PATH, MAX_INDEX_FILE_BYTES)
    request = read_json_bounded(REQUEST_PATH, MAX_REQUEST_FILE_BYTES)
    bucket, prefix, objects = validate_inputs(index, request)
    import boto3

    s3 = boto3.Session(profile_name="edinburgh-shyam", region_name="us-west-1").client("s3")
    results = []
    measured_total = 0
    stop_after_budget = False
    for item in objects:
        remaining = MAX_TOTAL_BYTES - measured_total
        result = stream_object(s3, bucket, item, remaining)
        results.append(result)
        measured_total += result["streamed_bytes"]
        if result["read_status"] == "TOTAL_STREAM_BUDGET_EXCEEDED":
            stop_after_budget = True
            break

    all_objects_attempted = len(results) == len(objects)
    all_streamed = all_objects_attempted and all(
        item["read_status"] == "STREAMED" for item in results
    )
    checks_pass = all_streamed and all(
        all(item["checks"].values()) for item in results
    )
    generated_at = datetime.now(timezone.utc).isoformat()
    index_v2 = {
        "schema_version": 2,
        "attempt_id": ATTEMPT_ID,
        "bucket": bucket,
        "prefix": prefix,
        "source_index_sha256": sha256_file(INDEX_PATH),
        "source_request_sha256": sha256_file(REQUEST_PATH),
        "object_count_listed": len(objects),
        "object_count_attempted": len(results),
        "expected_bytes_total": sum(item["bytes"] for item in objects),
        "streamed_bytes_total": measured_total,
        "max_streamed_bytes": MAX_TOTAL_BYTES,
        "stream_block_bytes": READ_SIZE,
        "get_only": True,
        "local_object_bytes_saved": False,
        "all_objects_attempted": all_objects_attempted,
        "all_objects_streamed": all_streamed,
        "integrity_checks_passed": checks_pass,
        "budget_stopped_early": stop_after_budget,
        "objects": results,
    }
    index_digest = hashlib.sha256(
        (json.dumps(index_v2, sort_keys=True, indent=2) + "\n").encode("utf-8")
    ).hexdigest()
    receipt = {
        "schema_version": 1,
        "operation": "READ_ONLY_S3_GET_STREAM_HASH",
        "attempt_id": ATTEMPT_ID,
        "bucket": bucket,
        "prefix": prefix,
        "generated_at_utc": generated_at,
        "source_index_sha256": index_v2["source_index_sha256"],
        "source_request_sha256": index_v2["source_request_sha256"],
        "index_v2_sha256": index_digest,
        "object_count_listed": len(objects),
        "object_count_attempted": len(results),
        "expected_bytes_total": index_v2["expected_bytes_total"],
        "streamed_bytes_total": measured_total,
        "all_objects_attempted": all_objects_attempted,
        "all_objects_streamed": all_streamed,
        "integrity_checks_passed": checks_pass,
        "no_local_object_cache": True,
        "no_archive_or_completion_claim": True,
    }
    # Both outputs are new files. Existing originals are never opened for write.
    write_immutable(INDEX_V2_PATH, index_v2)
    write_immutable(RECEIPT_PATH, receipt)
    print(json.dumps(receipt, indent=2, sort_keys=True))
    return 0 if checks_pass else 1


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:
        print(f"verification setup failed: {error_code(error)}", file=sys.stderr)
        raise SystemExit(2)
