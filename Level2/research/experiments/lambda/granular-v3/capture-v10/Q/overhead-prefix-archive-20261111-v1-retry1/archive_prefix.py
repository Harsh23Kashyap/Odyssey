#!/usr/bin/env python3
"""Stream and preserve the exact settled 854-pair overhead ledger prefix."""

from __future__ import annotations

import collections
import datetime
import gzip
import hashlib
import json
import os
from pathlib import Path
import stat
import sys

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError


BASE = Path(__file__).resolve().parent
CAP = BASE.parents[1]
SOURCE_REL = Path("evidence/raw/overhead.jsonl")
SOURCE = CAP / SOURCE_REL
EXPECTED_PAIRS = 854
BUCKET = "harsh-lambda-full-v1-356764711652"
REGION = "us-west-1"
PROFILE = "edinburgh-shyam"
CAMPAIGN = "lambda-granular-v3-capture-r10"
CHUNK = 1024 * 1024
NOW = lambda: datetime.datetime.now(datetime.timezone.utc).isoformat()


def save_new(path: Path, value) -> None:
    payload = (json.dumps(value, sort_keys=True, indent=2) + "\n").encode()
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(payload)
        f.flush()
        os.fsync(f.fileno())


def ordinary_source_stat() -> os.stat_result:
    st = SOURCE.lstat()
    if not stat.S_ISREG(st.st_mode) or SOURCE.resolve() != SOURCE:
        raise RuntimeError("CANONICAL_OVERHEAD_SOURCE_NOT_REGULAR_OR_CONTAINED")
    return st


def open_source():
    fd = os.open(SOURCE, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
    st = os.fstat(fd)
    if not stat.S_ISREG(st.st_mode):
        os.close(fd)
        raise RuntimeError("CANONICAL_OVERHEAD_SOURCE_NOT_REGULAR")
    return os.fdopen(fd, "rb"), st


def inspect_prefix():
    before = ordinary_source_stat()
    digest = hashlib.sha256()
    rows = 0
    types = collections.Counter()
    dispatches, outcomes = set(), set()
    with open_source()[0] as stream:
        for line in stream:
            rows += 1
            digest.update(line)
            row = json.loads(line)
            kind = row.get("record_type")
            if kind not in ("DISPATCH", "OUTCOME"):
                raise RuntimeError(f"UNEXPECTED_RECORD_TYPE:{kind}")
            attempt_id = row.get("attempt_id")
            if not isinstance(attempt_id, str) or not attempt_id:
                raise RuntimeError("ATTEMPT_ID_MISSING")
            target = dispatches if kind == "DISPATCH" else outcomes
            if attempt_id in target:
                raise RuntimeError(f"DUPLICATE_{kind}:{attempt_id}")
            target.add(attempt_id)
            types[kind] += 1
    after = ordinary_source_stat()
    if before.st_size != after.st_size or before.st_mtime_ns != after.st_mtime_ns:
        raise RuntimeError("SOURCE_CHANGED_DURING_INITIAL_SCAN")
    if len(dispatches) != EXPECTED_PAIRS or len(outcomes) != EXPECTED_PAIRS:
        raise RuntimeError(f"PAIR_COUNT_MISMATCH:{len(dispatches)}:{len(outcomes)}")
    if dispatches != outcomes:
        raise RuntimeError("UNSETTLED_OR_UNMATCHED_ATTEMPT_IDS")
    return {
        "path": SOURCE_REL.as_posix(), "absolute_path": str(SOURCE),
        "bytes": before.st_size, "sha256": digest.hexdigest(), "rows": rows,
        "record_counts": dict(types), "settled_unique_pairs": len(dispatches),
        "source_mtime_ns": before.st_mtime_ns,
    }


def sha_file(path: Path):
    h = hashlib.sha256()
    size = 0
    with path.open("rb") as f:
        while True:
            chunk = f.read(CHUNK)
            if not chunk:
                break
            h.update(chunk)
            size += len(chunk)
    return size, h.hexdigest()


def main() -> int:
    started_path = BASE / "STARTED.json"
    temp_path = BASE / "overhead-ledger-prefix.jsonl.gz.tmp"
    archive_path = BASE / "overhead-ledger-prefix.jsonl.gz"
    proof_path = BASE / "source-proof.json"
    upload_started_path = BASE / "upload-STARTED.json"
    result_path = BASE / "result.json"
    failed_path = BASE / "FAILED.json"
    save_new(started_path, {
        "status": "STARTED", "started_utc": NOW(), "operation": "stream exact canonical overhead prefix to deterministic gzip; conditional archive and full GET",
        "source": SOURCE_REL.as_posix(), "expected_settled_pairs": EXPECTED_PAIRS,
        "query_invoked": False, "lambda_invoked": False, "reserve_access": False,
    })
    try:
        source_identity = inspect_prefix()
        if temp_path.exists() or archive_path.exists() or proof_path.exists() or result_path.exists():
            raise RuntimeError("OUTPUT_ALREADY_EXISTS")

        compression_hash = hashlib.sha256()
        compression_bytes = 0
        read_hash = hashlib.sha256()
        read_bytes = 0
        st_before_compress = ordinary_source_stat()
        if st_before_compress.st_size != source_identity["bytes"] or st_before_compress.st_mtime_ns != source_identity["source_mtime_ns"]:
            raise RuntimeError("SOURCE_IDENTITY_CHANGED_BEFORE_COMPRESSION")
        with temp_path.open("xb") as raw_out:
            with gzip.GzipFile(filename="", mode="wb", fileobj=raw_out, compresslevel=6, mtime=0) as zipped:
                source, _st = open_source()
                with source:
                    while True:
                        chunk = source.read(CHUNK)
                        if not chunk:
                            break
                        read_hash.update(chunk)
                        read_bytes += len(chunk)
                        zipped.write(chunk)
                if read_bytes != source_identity["bytes"] or read_hash.hexdigest() != source_identity["sha256"]:
                    raise RuntimeError("SOURCE_CHANGED_DURING_COMPRESSION")
            raw_out.flush()
            os.fsync(raw_out.fileno())
        st_after_compress = ordinary_source_stat()
        if st_after_compress.st_size != source_identity["bytes"] or st_after_compress.st_mtime_ns != source_identity["source_mtime_ns"]:
            raise RuntimeError("SOURCE_STAT_CHANGED_DURING_COMPRESSION")
        post_bytes, post_sha = sha_file(SOURCE)
        if post_bytes != source_identity["bytes"] or post_sha != source_identity["sha256"]:
            raise RuntimeError("SOURCE_CHANGED_AFTER_COMPRESSION")

        compressed_bytes, compressed_sha = sha_file(temp_path)
        decompressed_hash = hashlib.sha256()
        decompressed_bytes = 0
        with gzip.open(temp_path, "rb") as decoded:
            while True:
                chunk = decoded.read(CHUNK)
                if not chunk:
                    break
                decompressed_hash.update(chunk)
                decompressed_bytes += len(chunk)
                if decompressed_bytes > source_identity["bytes"]:
                    raise RuntimeError("GZIP_DECODE_EXCEEDS_SOURCE_SIZE")
        if decompressed_bytes != source_identity["bytes"] or decompressed_hash.hexdigest() != source_identity["sha256"]:
            raise RuntimeError("LOCAL_GZIP_ROUNDTRIP_MISMATCH")

        proof = {
            "schema_version": 1, "status": "CANONICAL_SOURCE_PREFIX_CLOSED_AND_STABLE",
            "campaign_id": CAMPAIGN, "source": source_identity,
            "source_sha256_before_compression": source_identity["sha256"],
            "source_sha256_during_compression": read_hash.hexdigest(),
            "source_sha256_after_compression": post_sha,
            "source_bytes_before_compression": source_identity["bytes"],
            "source_bytes_during_compression": read_bytes,
            "source_bytes_after_compression": post_bytes,
            "compressed_ref": {"path": temp_path.name, "bytes": compressed_bytes, "sha256": compressed_sha},
            "decoded_source_sha256": decompressed_hash.hexdigest(), "decoded_source_bytes": decompressed_bytes,
            "gzip_mtime": 0, "gzip_compresslevel": 6,
            "query_invoked": False, "lambda_invoked": False, "reserve_access": False,
        }
        save_new(proof_path, proof)
        if post_sha != source_identity["sha256"] or read_hash.hexdigest() != source_identity["sha256"]:
            raise RuntimeError("SOURCE_STABILITY_PROOF_MISMATCH")

        session = boto3.Session(profile_name=PROFILE, region_name=REGION)
        config = Config(connect_timeout=8, read_timeout=60, retries={"max_attempts": 2})
        identity = session.client("sts", config=config).get_caller_identity()
        if identity.get("Account") != "356764711652":
            raise RuntimeError("AWS_ACCOUNT_MISMATCH")
        key = (f"campaigns/{CAMPAIGN}/engineering/settled-recorder-loss-371dc6b5-v1/"
               f"ledger-prefix/{source_identity['sha256']}/overhead-ledger-prefix.jsonl.gz")
        save_new(upload_started_path, {
            "status": "STARTED", "started_utc": NOW(), "bucket": BUCKET, "key": key,
            "bytes": compressed_bytes, "sha256": compressed_sha,
            "source_bytes": source_identity["bytes"], "source_sha256": source_identity["sha256"],
            "conditional_write": "IfNoneMatch=*", "query_invoked": False,
            "lambda_invoked": False, "reserve_access": False,
        })
        s3 = session.client("s3", config=config)
        put_status = "CREATED_CONDITIONALLY"
        version_id = None
        try:
            with temp_path.open("rb") as body:
                response = s3.put_object(
                    Bucket=BUCKET, Key=key, Body=body, ContentLength=compressed_bytes,
                    ContentType="application/gzip", IfNoneMatch="*",
                    Metadata={"sha256": compressed_sha, "source-sha256": source_identity["sha256"]},
                )
            version_id = response.get("VersionId")
        except ClientError as exc:
            if exc.response.get("ResponseMetadata", {}).get("HTTPStatusCode") != 412:
                raise
            put_status = "EXISTING_OBJECT_FULL_GET_REQUIRED"
        get_args = {"Bucket": BUCKET, "Key": key}
        if version_id is not None:
            get_args["VersionId"] = version_id
        remote = s3.get_object(**get_args)
        remote_hash = hashlib.sha256()
        remote_bytes = 0
        body = remote["Body"]
        try:
            while True:
                chunk = body.read(CHUNK)
                if not chunk:
                    break
                remote_bytes += len(chunk)
                if remote_bytes > compressed_bytes:
                    raise RuntimeError("REMOTE_GET_EXCEEDS_EXPECTED_SIZE")
                remote_hash.update(chunk)
        finally:
            body.close()
        if remote_bytes != compressed_bytes or remote_hash.hexdigest() != compressed_sha:
            raise RuntimeError("REMOTE_FULL_GET_SHA_SIZE_MISMATCH")
        # Retain a stable, human-usable final archive name after verification.
        os.link(temp_path, archive_path)
        result = {
            "schema_version": 1, "campaign_id": CAMPAIGN,
            "status": "CLOSED_OVERHEAD_LEDGER_PREFIX_ARCHIVED_AND_FULL_GET_SHA_VERIFIED",
            "finished_utc": NOW(), "source_proof_ref": {"path": proof_path.name, "sha256": hashlib.sha256(proof_path.read_bytes()).hexdigest()},
            "source_ref": {"path": source_identity["path"], "bytes": source_identity["bytes"], "sha256": source_identity["sha256"], "settled_unique_pairs": source_identity["settled_unique_pairs"], "record_counts": source_identity["record_counts"]},
            "compressed_ref": {"path": archive_path.name, "bytes": compressed_bytes, "sha256": compressed_sha},
            "remote_ref": {"bucket": BUCKET, "key": key, "bytes": remote_bytes, "sha256": remote_hash.hexdigest(), "etag": remote.get("ETag"), "version_id": remote.get("VersionId"), "verification": "DOWNLOADED_FULL_OBJECT_SHA256"},
            "put_status": put_status, "local_gzip_roundtrip": "FULL_DECOMPRESSED_BYTES_SHA256_MATCH",
            "query_invoked": False, "lambda_invoked": False, "canonical_ledger_mutated": False, "reserve_access": False,
            "scope": "One exact overhead ledger prefix through the 854th settled pair; no campaign closure or trace promotion.",
        }
        save_new(result_path, result)
        print(json.dumps({k: result[k] for k in ("status", "source_ref", "compressed_ref", "remote_ref", "put_status")}, sort_keys=True))
        return 0
    except BaseException as exc:
        failure = {
            "schema_version": 1, "finished_utc": NOW(), "status": "FAILED",
            "error_type": type(exc).__name__, "error": str(exc),
            "temporary_archive": temp_path.name if temp_path.exists() else None,
            "temporary_archive_bytes": temp_path.stat().st_size if temp_path.exists() else None,
            "query_invoked": False, "lambda_invoked": False, "canonical_ledger_mutated": False,
            "reserve_access": False,
        }
        try:
            save_new(failed_path, failure)
        except FileExistsError:
            pass
        raise


if __name__ == "__main__":
    raise SystemExit(main())
