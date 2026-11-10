#!/usr/bin/env python3
"""Conditionally preserve two exact local archives with S3 full-GET checks."""

from __future__ import annotations

import datetime
import hashlib
import json
import os
from pathlib import Path
import stat

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError


BASE = Path(__file__).resolve().parent
CAP = BASE.parents[1]
BUCKET = "harsh-lambda-full-v1-356764711652"
REGION = "us-west-1"
PROFILE = "edinburgh-shyam"
CAMPAIGN = "lambda-granular-v3-capture-r10"
CHUNK = 1024 * 1024
NOW = lambda: datetime.datetime.now(datetime.timezone.utc).isoformat()
ITEMS = (
    {
        "name": "source-evidence.tar.gz",
        "path": "Q/v12-source-bundle-preparation-20261111-v1/source-evidence.tar.gz",
        "bytes": 271_415_126,
        "sha256": "7a156095680f0375ec3ba69c7706b4b50b70fb799b1ba5bf8fd3e38e1f843bbd",
    },
    {
        "name": "operator-metrics.jsonl.gz",
        "path": "Q/historical-normalized-recovery-20261111-v1/operator-metrics.jsonl.gz",
        "bytes": 30_004_786,
        "sha256": "e3a7f5e3759e1e5f897d4cbba73dd811ba5f4e0941b343898669df3b1d2d42e9",
    },
)


def save_new(path: Path, value) -> None:
    payload = (json.dumps(value, sort_keys=True, indent=2) + "\n").encode()
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(payload)
        f.flush()
        os.fsync(f.fileno())


def hash_source(path: Path):
    resolved = path.resolve(strict=True)
    if not resolved.is_relative_to(CAP) or resolved != path:
        raise RuntimeError(f"SOURCE_PATH_NOT_CANONICAL:{path}")
    st = path.lstat()
    if not stat.S_ISREG(st.st_mode):
        raise RuntimeError(f"SOURCE_NOT_REGULAR:{path}")
    h = hashlib.sha256()
    size = 0
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
    with os.fdopen(fd, "rb") as f:
        actual_stat = os.fstat(f.fileno())
        if not stat.S_ISREG(actual_stat.st_mode) or actual_stat.st_size != st.st_size:
            raise RuntimeError(f"SOURCE_CHANGED_BEFORE_READ:{path}")
        while True:
            chunk = f.read(CHUNK)
            if not chunk:
                break
            size += len(chunk)
            h.update(chunk)
    after = path.lstat()
    if after.st_size != st.st_size or after.st_mtime_ns != st.st_mtime_ns:
        raise RuntimeError(f"SOURCE_CHANGED_DURING_HASH:{path}")
    return size, h.hexdigest(), st.st_mtime_ns


def main() -> int:
    save_new(BASE / "STARTED.json", {
        "status": "STARTED", "started_utc": NOW(),
        "operation": "Conditional S3 preservation of two preexisting local archive files; no local copy",
        "query_invoked": False, "lambda_invoked": False, "reserve_access": False,
        "items": [{k: v for k, v in item.items()} for item in ITEMS],
    })
    completed = []
    try:
        session = boto3.Session(profile_name=PROFILE, region_name=REGION)
        config = Config(connect_timeout=8, read_timeout=90, retries={"max_attempts": 2})
        identity = session.client("sts", config=config).get_caller_identity()
        if identity.get("Account") != "356764711652":
            raise RuntimeError("AWS_ACCOUNT_MISMATCH")
        s3 = session.client("s3", config=config)
        for i, item in enumerate(ITEMS, 1):
            source = CAP / item["path"]
            started_path = BASE / f"item-{i:02d}-STARTED.json"
            result_path = BASE / f"item-{i:02d}-result.json"
            save_new(started_path, {"status": "STARTED", "started_utc": NOW(), "item": item,
                                    "query_invoked": False, "lambda_invoked": False, "reserve_access": False})
            size, digest, mtime = hash_source(source)
            if size != item["bytes"] or digest != item["sha256"]:
                raise RuntimeError(f"SOURCE_HASH_OR_SIZE_MISMATCH:{item['name']}:{size}:{digest}")
            key = (f"campaigns/{CAMPAIGN}/engineering/settled-recorder-loss-371dc6b5-v1/"
                   f"related-archives/{digest}/{item['name']}")
            put_status = "CREATED_CONDITIONALLY"
            version_id = None
            try:
                fd = os.open(source, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
                with os.fdopen(fd, "rb") as body:
                    current = os.fstat(body.fileno())
                    if not stat.S_ISREG(current.st_mode) or current.st_size != size or current.st_mtime_ns != mtime:
                        raise RuntimeError(f"SOURCE_CHANGED_BEFORE_UPLOAD:{item['name']}")
                    response = s3.put_object(
                        Bucket=BUCKET, Key=key, Body=body, ContentLength=size,
                        ContentType="application/gzip", IfNoneMatch="*",
                        Metadata={"sha256": digest},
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
                    if remote_bytes > size:
                        raise RuntimeError(f"REMOTE_GET_EXCEEDS_SIZE:{item['name']}")
                    remote_hash.update(chunk)
            finally:
                body.close()
            if remote_bytes != size or remote_hash.hexdigest() != digest:
                raise RuntimeError(f"REMOTE_FULL_GET_MISMATCH:{item['name']}")
            result = {
                "status": "ARCHIVED_AND_FULL_GET_SHA_VERIFIED", "finished_utc": NOW(),
                "source_ref": {"path": item["path"], "bytes": size, "sha256": digest},
                "remote_ref": {"bucket": BUCKET, "key": key, "bytes": remote_bytes,
                               "sha256": remote_hash.hexdigest(), "etag": remote.get("ETag"),
                               "version_id": remote.get("VersionId"),
                               "verification": "DOWNLOADED_FULL_OBJECT_SHA256"},
                "put_status": put_status, "query_invoked": False, "lambda_invoked": False,
                "reserve_access": False, "local_source_modified": False,
            }
            save_new(result_path, result)
            completed.append(result)
        save_new(BASE / "result.json", {
            "status": "BOTH_RELATED_ARCHIVES_FULL_GET_VERIFIED", "finished_utc": NOW(),
            "items": completed, "query_invoked": False, "lambda_invoked": False,
            "reserve_access": False, "local_sources_modified": False,
        })
        print(json.dumps({"status": "BOTH_RELATED_ARCHIVES_FULL_GET_VERIFIED", "items": completed}, sort_keys=True))
        return 0
    except BaseException as exc:
        try:
            save_new(BASE / "FAILED.json", {
                "status": "FAILED", "finished_utc": NOW(),
                "error_type": type(exc).__name__, "error": str(exc),
                "completed_items": completed, "query_invoked": False,
                "lambda_invoked": False, "reserve_access": False,
            })
        except FileExistsError:
            pass
        raise


if __name__ == "__main__":
    raise SystemExit(main())
