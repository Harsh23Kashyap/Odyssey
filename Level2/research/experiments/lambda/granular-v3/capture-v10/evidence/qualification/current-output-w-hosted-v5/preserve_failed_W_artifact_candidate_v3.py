"""Candidate recipe to preserve one official failed W build artifact in S3.

This file is inert on import. Cloud access requires explicit --execute.
It keeps the ZIP in memory and records no credentials or download URLs.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import io
import json
import os
import select
import signal
import platform
from datetime import datetime, timezone
from importlib.metadata import version
from pathlib import Path
import subprocess
import sys
import time
import zipfile

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError


CAMPAIGN_ID = "lambda-granular-v3-capture-r10"
SCHEMA_VERSION = 1
ARTIFACT_ID = 13523712606
RUN_ID = 42251752090
SOURCE_SHA = "9b03d7a34000a46e0071b1e839dd2ef4f9bac3ad"
REPOSITORY = "Harsh23Kashyap/Odyssey"
EXPECTED_BYTES = 5350070
EXPECTED_SHA256 = "7a038c1cdce0c676f6c1a508f637e50bd3689c05067bbc0b060cebe1a220c615"
MAX_ZIP_BYTES = 10 * 1024 * 1024
TIMEOUT_SECONDS = 60
BUCKET = "harsh-lambda-full-v1-356764711652"
OWNER = "356764711652"
REGION = "us-west-1"
PROFILE = "edinburgh-shyam"
IAM_ARN = "arn:aws:iam::356764711652:user/harsh"
KEY = (
    "campaigns/lambda-granular-v3-capture-r10/qualification/"
    "W-build-failures/run-42251752090/artifact-13523712606/"
    f"{EXPECTED_SHA256}.zip"
)
HERE = Path(__file__).resolve().parent
EVIDENCE = HERE / "preserve-failed-W-artifact-v2.json"
MAX_MEMBERS = 12
EXPECTED_MEMBERS = {
    "build-logs/bootstrap-request-native-preflight-regressions.json": 327,
    "build-logs/bootstrap-request-native-preflight-regressions.stderr": 23191,
    "build-logs/bootstrap-request-native-preflight-regressions.stdout": 328,
    "build-logs/bootstrap.json": 449,
    "build-logs/bootstrap.stderr": 29750,
    "build-logs/bootstrap.stdout": 0,
    "build-logs/focused-release-rust-tests.json": 305,
    "build-logs/focused-release-rust-tests.stderr": 7088,
    "build-logs/focused-release-rust-tests.stdout": 0,
    "failure.json": 177,
    "source-materialization.json": 5282957,
    "download-proof.json": 3458,
}


def identity() -> dict:
    return {"campaign_id": CAMPAIGN_ID, "schema_version": SCHEMA_VERSION,
            "artifact_id": ARTIFACT_ID, "run_id": RUN_ID, "source_sha": SOURCE_SHA,
            "bucket": BUCKET, "key": KEY, "expected_bytes": EXPECTED_BYTES,
            "expected_sha256": EXPECTED_SHA256}


def check_zip(data: bytes) -> dict:
    """Pure bounded ZIP integrity/CRC and identity check."""
    if len(data) > MAX_ZIP_BYTES or len(data) != EXPECTED_BYTES:
        raise ValueError("ZIP byte length outside expected bound/identity")
    sha = hashlib.sha256(data).hexdigest()
    if sha != EXPECTED_SHA256:
        raise ValueError("ZIP SHA-256 mismatch")
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        infos = archive.infolist()
        if len(infos) != MAX_MEMBERS or {i.filename: i.file_size for i in infos} != EXPECTED_MEMBERS:
            raise ValueError("ZIP member inventory mismatch")
        if archive.testzip() is not None:
            raise ValueError("ZIP CRC failure")
    return {**identity(), "bytes": len(data), "sha256": sha, "members": len(infos)}


def write_state(status: str, *, create: bool = False, **fields) -> None:
    event = {"status": status, "utc": datetime.now(timezone.utc).isoformat(),
             "monotonic_seconds": round(time.monotonic(), 6), **fields}
    if create:
        fd = os.open(EVIDENCE, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as stream:
            json.dump({**identity(), "events": [event]}, stream, sort_keys=True, indent=2)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        dirfd = os.open(EVIDENCE.parent, os.O_RDONLY)
        try:
            os.fsync(dirfd)
        finally:
            os.close(dirfd)
        return
    current = json.loads(EVIDENCE.read_text())
    current["events"].append(event)
    current["status"] = status
    current.update(fields)
    tmp = EVIDENCE.with_suffix(".tmp")
    with tmp.open("w") as stream:
        json.dump(current, stream, sort_keys=True, indent=2)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(tmp, EVIDENCE)
    dirfd = os.open(EVIDENCE.parent, os.O_RDONLY)
    try:
        os.fsync(dirfd)
    finally:
        os.close(dirfd)


def gh_json(endpoint: str) -> dict:
    process = subprocess.Popen(["gh", "api", endpoint], stdout=subprocess.PIPE,
                               stderr=subprocess.DEVNULL)
    assert process.stdout is not None
    os.set_blocking(process.stdout.fileno(), False)
    deadline = time.monotonic() + TIMEOUT_SECONDS
    chunks = []
    size = 0
    try:
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError("GitHub metadata exceeded 60 seconds")
            ready, _, _ = select.select([process.stdout], [], [], remaining)
            if not ready:
                raise TimeoutError("GitHub metadata exceeded 60 seconds")
            chunk = os.read(process.stdout.fileno(), min(8192, 65537 - size))
            if not chunk:
                break
            size += len(chunk)
            if size > 65536:
                raise ValueError("GitHub metadata exceeded 64 KiB cap")
            chunks.append(chunk)
        if process.wait(timeout=max(0.01, deadline - time.monotonic())) != 0:
            raise RuntimeError("gh api metadata request failed")
        return json.loads(b"".join(chunks))
    except Exception:
        process.kill()
        process.wait()
        raise


def fetch_zip(endpoint: str) -> bytes:
    process = subprocess.Popen(["gh", "api", endpoint], stdout=subprocess.PIPE,
                               stderr=subprocess.DEVNULL)
    assert process.stdout is not None
    os.set_blocking(process.stdout.fileno(), False)
    deadline = time.monotonic() + TIMEOUT_SECONDS
    chunks = []
    size = 0
    try:
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError("GitHub ZIP request exceeded 60 seconds")
            ready, _, _ = select.select([process.stdout], [], [], remaining)
            if not ready:
                raise TimeoutError("GitHub ZIP request exceeded 60 seconds")
            chunk = os.read(process.stdout.fileno(), min(65536, MAX_ZIP_BYTES + 1 - size))
            if not chunk:
                break
            size += len(chunk)
            if size > MAX_ZIP_BYTES:
                raise ValueError("GitHub artifact ZIP exceeded 10 MiB memory cap")
            chunks.append(chunk)
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError("GitHub ZIP request exceeded 60 seconds")
        if process.wait(timeout=remaining) != 0:
            raise RuntimeError("gh api ZIP request failed")
        return b"".join(chunks)
    except Exception:
        process.kill()
        process.wait()
        raise


def verify_s3_bytes(body) -> tuple[int, str]:
    digest = hashlib.sha256()
    count = 0
    while True:
        chunk = body.read(1024 * 1024)
        if not chunk:
            break
        count += len(chunk)
        if count > EXPECTED_BYTES:
            raise ValueError("S3 response exceeded expected length")
        digest.update(chunk)
    actual = digest.hexdigest()
    if count != EXPECTED_BYTES or actual != EXPECTED_SHA256:
        raise ValueError("S3 complete GET length/SHA-256 mismatch")
    return count, actual


def get_conditions(etag: str, version_id: str | None = None) -> dict:
    """Build a deterministic conditional S3 GET for PUT or HEAD identity."""
    result = {"IfMatch": etag, "ChecksumMode": "ENABLED"}
    if version_id:
        result["VersionId"] = version_id
    return result


def self_test() -> None:
    global EXPECTED_BYTES, EXPECTED_SHA256, EXPECTED_MEMBERS, MAX_MEMBERS
    original = EXPECTED_BYTES, EXPECTED_SHA256, EXPECTED_MEMBERS, MAX_MEMBERS
    members = {"one.txt": b"one", "empty": b""}
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, content in members.items():
            zf.writestr(name, content)
    good = buf.getvalue()
    EXPECTED_BYTES = len(good)
    EXPECTED_SHA256 = hashlib.sha256(good).hexdigest()
    EXPECTED_MEMBERS = {name: len(value) for name, value in members.items()}
    MAX_MEMBERS = len(members)
    assert check_zip(good)["sha256"] == EXPECTED_SHA256
    wrong_hash = bytes([good[0] ^ 1]) + good[1:]
    for bad in (wrong_hash, good[:-1], good + b"x"):
        try:
            check_zip(bad)
        except (ValueError, zipfile.BadZipFile):
            pass
        else:
            raise AssertionError("truncated/overrun ZIP was accepted")
    changed = dict(EXPECTED_MEMBERS)
    EXPECTED_MEMBERS = {"wrong": 3}
    try:
        check_zip(good)
    except ValueError:
        pass
    else:
        raise AssertionError("member mismatch was accepted")
    EXPECTED_MEMBERS = changed
    try:
        verify_s3_bytes(io.BytesIO(good))
    except ValueError:
        pass
    # Bind S3 verifier identity to this synthetic test payload.
    EXPECTED_BYTES = len(good)
    EXPECTED_SHA256 = hashlib.sha256(good).hexdigest()
    assert verify_s3_bytes(io.BytesIO(good)) == (len(good), EXPECTED_SHA256)
    for body in (io.BytesIO(good[:-1]), io.BytesIO(good + b"x")):
        try:
            verify_s3_bytes(body)
        except ValueError:
            pass
        else:
            raise AssertionError("truncated/overrun S3 body was accepted")
    assert get_conditions('"etag"') == {"IfMatch": '"etag"', "ChecksumMode": "ENABLED"}
    assert get_conditions('"etag"', "version-7")["VersionId"] == "version-7"
    EXPECTED_BYTES, EXPECTED_SHA256, EXPECTED_MEMBERS, MAX_MEMBERS = original


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--execute", action="store_true", help="explicitly permit cloud operations")
    args = parser.parse_args()
    if args.self_test:
        self_test()
        print("in-memory ZIP and S3-byte helper tests passed")
        return 0
    if not args.execute:
        print("Cloud operations refused: pass --execute to enable.", file=sys.stderr)
        return 2
    if os.environ.get("GITHUB_REPOSITORY", REPOSITORY) != REPOSITORY:
        print("Cloud operations refused: GITHUB_REPOSITORY does not match pinned repository.", file=sys.stderr)
        return 2
    if version("boto3") != "1.43.103" or version("botocore") != "1.43.103":
        print("Cloud operations refused: boto3/botocore must both be 1.43.103.", file=sys.stderr)
        return 2
    if hasattr(signal, "SIGALRM"):
        signal.signal(signal.SIGALRM, lambda *_: (_ for _ in ()).throw(TimeoutError("180-second script alarm")))
        signal.alarm(180)

    started = time.monotonic()
    write_state("STARTED", create=True, maximum_puts=1, maximum_complete_gets=1,
                puts=0, complete_gets=0, retries=0, local_raw_zip_written=False,
                lambda_invoked=False, reserve_accessed=False)
    try:
        endpoint = f"repos/{REPOSITORY}/actions/artifacts/{ARTIFACT_ID}"
        metadata = gh_json(endpoint)
        wr = metadata.get("workflow_run") or {}
        if (metadata.get("id") != ARTIFACT_ID or metadata.get("expired") is not False
                or metadata.get("size_in_bytes") != EXPECTED_BYTES
                or metadata.get("digest") != f"sha256:{EXPECTED_SHA256}"
                or metadata.get("name") != "current-output-w-build-42251752090"
                or wr.get("id") != RUN_ID or wr.get("head_sha") != SOURCE_SHA):
            raise ValueError("official GitHub artifact metadata identity mismatch")
        write_state("GITHUB_METADATA_VERIFIED", metadata_id=metadata["id"],
                    workflow_run_id=wr.get("id"), source_sha=wr.get("head_sha"))
        data = fetch_zip(endpoint + "/zip")
        archive_identity = check_zip(data)
        write_state("ZIP_IN_MEMORY_VERIFIED", zip_sha256=archive_identity["sha256"],
                    zip_bytes=archive_identity["bytes"], zip_members=archive_identity["members"])

        cfg = Config(connect_timeout=5, read_timeout=TIMEOUT_SECONDS,
                     retries={"total_max_attempts": 1})
        session = boto3.Session(profile_name=PROFILE, region_name=REGION)
        sts = session.client("sts", config=cfg)
        caller = sts.get_caller_identity()
        if caller.get("Account") != OWNER or caller.get("Arn") != IAM_ARN:
            raise ValueError("AWS caller identity mismatch")
        write_state("AWS_IDENTITY_VERIFIED", caller_account=caller["Account"],
                    caller_arn=caller["Arn"], profile=PROFILE, region=REGION,
                    expected_bucket_owner=OWNER)
        s3 = session.client("s3", config=cfg)
        checksum = base64.b64encode(bytes.fromhex(EXPECTED_SHA256)).decode("ascii")
        put_id = None
        put_etag = put_version = put_status = None
        existing_object_reconciled = False
        write_state("PUT_ATTEMPTED", puts=1)
        try:
            put = s3.put_object(Bucket=BUCKET, Key=KEY, Body=data,
                ContentLength=EXPECTED_BYTES, ExpectedBucketOwner=OWNER,
                IfNoneMatch="*", ChecksumAlgorithm="SHA256", ChecksumSHA256=checksum,
                ContentType="application/zip", Metadata={"campaign-id": CAMPAIGN_ID,
                    "schema-version": str(SCHEMA_VERSION), "artifact-id": str(ARTIFACT_ID),
                    "source-sha": SOURCE_SHA, "sha256": EXPECTED_SHA256})
            put_id = put["ResponseMetadata"]["RequestId"]
            put_etag = put.get("ETag")
            put_version = put.get("VersionId")
            write_state("PUT_COMPLETED", puts=1, put_request_id=put_id,
                        put_http_status=put["ResponseMetadata"].get("HTTPStatusCode"),
                        put_etag=put_etag, put_version_id=put_version)
            put_status = put["ResponseMetadata"].get("HTTPStatusCode")
        except ClientError as exc:
            if exc.response.get("ResponseMetadata", {}).get("HTTPStatusCode") != 412:
                raise
            put_response = exc.response.get("ResponseMetadata", {})
            put_id = put_response.get("RequestId")
            put_status = put_response.get("HTTPStatusCode")
            existing_object_reconciled = True
            write_state("CONDITIONAL_PUT_FOUND_EXISTING_OBJECT", puts=1,
                        put_request_id=put_id,
                        put_http_status=put_status,
                        existing_object_reconciled=True)
            head = s3.head_object(Bucket=BUCKET, Key=KEY, ExpectedBucketOwner=OWNER,
                                  ChecksumMode="ENABLED")
            if head.get("ContentLength") != EXPECTED_BYTES:
                raise ValueError("existing object length mismatch")
            write_state("COMPLETE_GET_ATTEMPTED", puts=1, complete_gets=1,
                        head_request_id=head["ResponseMetadata"]["RequestId"],
                        head_http_status=head["ResponseMetadata"].get("HTTPStatusCode"),
                        head_etag=head.get("ETag"), head_version_id=head.get("VersionId"))
            get = s3.get_object(Bucket=BUCKET, Key=KEY, ExpectedBucketOwner=OWNER,
                **get_conditions(head["ETag"], head.get("VersionId")))
        else:
            write_state("COMPLETE_GET_ATTEMPTED", puts=1, complete_gets=1)
            get = s3.get_object(Bucket=BUCKET, Key=KEY, ExpectedBucketOwner=OWNER,
                **get_conditions(put["ETag"], put_version))
        get_id = get["ResponseMetadata"].get("RequestId")
        get_version = get.get("VersionId")
        write_state("GET_RESPONSE_RECEIVED", get_request_id=get_id,
                    get_http_status=get["ResponseMetadata"].get("HTTPStatusCode"),
                    get_etag=get.get("ETag"), get_version_id=get_version,
                    checksum_sha256=get.get("ChecksumSHA256"), puts=1,
                    complete_gets=1, existing_object_reconciled=existing_object_reconciled)
        if get.get("ContentLength") != EXPECTED_BYTES or get.get("ChecksumSHA256") != checksum:
            get["Body"].close()
            raise ValueError("S3 GET metadata checksum/length mismatch")
        try:
            count, actual = verify_s3_bytes(get["Body"])
        finally:
            get["Body"].close()
        write_state("COMPLETED_FULL_GET_VERIFIED", bytes=count, sha256=actual,
            caller_account=caller["Account"], caller_arn=caller["Arn"],
            profile=PROFILE, region=REGION, expected_bucket_owner=OWNER,
            put_request_id=put_id, put_http_status=put_status, put_etag=put_etag,
            put_version_id=put_version, get_request_id=get_id,
            get_http_status=get["ResponseMetadata"].get("HTTPStatusCode"),
            get_etag=get.get("ETag"), get_version_id=get_version,
            checksum_sha256=get.get("ChecksumSHA256"), puts=1,
            complete_gets=1, elapsed_seconds=round(time.monotonic() - started, 3),
            existing_object_reconciled=existing_object_reconciled, local_raw_zip_written=False,
            lambda_invoked=False, reserve_accessed=False)
        return 0
    except Exception as exc:
        # Store type and sanitized message only; never persist subprocess stderr,
        # credentials, request URLs, or response bodies.
        write_state("FAILED", error_type=type(exc).__name__,
                    elapsed_seconds=round(time.monotonic() - started, 3),
                    local_raw_zip_written=False, lambda_invoked=False, reserve_accessed=False)
        if hasattr(signal, "SIGALRM"):
            signal.alarm(0)
        print(f"Cloud preservation failed; recorded error type {type(exc).__name__}.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
