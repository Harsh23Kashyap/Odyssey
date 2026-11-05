#!/usr/bin/env python3
"""Preserve one locally verified hosted toolchain ZIP through reviewed presigned URLs.

The URLs are process environment inputs only. They are never included in argv,
receipts, exception text, or logs. This program performs no retries of PUT.
"""
import argparse
import base64
import hashlib
import http.client
import json
import os
import pathlib
import ssl
import time
import urllib.parse

EXPECTED_BYTES = 693642301
EXPECTED_SHA256 = "48d7f488b55b59709255329a9c4a59bfbeee2c0a338ea6d3e644775c0fafad80"
EXPECTED_HEAD_SHA = "065d616e4ecc68e8ec0861197de08e114d7f387d"
EXPECTED_BUCKET_OWNER = "356764711652"
EXPECTED_S3_HOST = "harsh-lambda-full-v1-356764711652.s3.us-west-1.amazonaws.com"
EXPECTED_S3_PATH = "/campaigns/lambda-granular-v3-capture-r10/qualification/github-actions/run-41995213269/artifact-13399244218.zip"
MAX_RECEIPT = 64 * 1024
CHUNK = 1024 * 1024
PUT_TIMEOUT = 600
GET_TIMEOUT = 240


class PreserveError(RuntimeError):
    def __init__(self, code):
        super().__init__(code)
        self.code = code


def sha_file(path, deadline):
    h = hashlib.sha256()
    size = 0
    with pathlib.Path(path).open("rb") as f:
        while True:
            if time.monotonic() >= deadline:
                raise PreserveError("DEADLINE_BEFORE_UPLOAD")
            block = f.read(CHUNK)
            if not block:
                break
            size += len(block)
            if size > EXPECTED_BYTES:
                raise PreserveError("LOCAL_ARCHIVE_OVERSIZE")
            h.update(block)
    return size, h.hexdigest()


def parse_secret_url(raw, expected_method):
    if not raw or len(raw) > 16384:
        raise PreserveError("PRESIGNED_URL_MISSING_OR_OVERSIZE")
    parsed = urllib.parse.urlsplit(raw)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password or parsed.port not in (None, 443):
        raise PreserveError("PRESIGNED_URL_INVALID")
    if not parsed.path or not parsed.query:
        raise PreserveError("PRESIGNED_URL_INVALID")
    if parsed.hostname.lower() != EXPECTED_S3_HOST or urllib.parse.unquote(parsed.path) != EXPECTED_S3_PATH:
        raise PreserveError("PRESIGNED_URL_RESOURCE_MISMATCH")
    return parsed


def operation_deadline(deadline, seconds):
    return min(deadline, time.monotonic() + seconds)


def safe_headers(response):
    headers = response.getheaders()
    lower = {str(k).lower(): str(v) for k, v in headers}
    return {
        "etag": lower.get("etag"),
        "version_id": lower.get("x-amz-version-id"),
        "request_id": lower.get("x-amz-request-id"),
        "checksum_sha256": lower.get("x-amz-checksum-sha256"),
    }


def put_archive(path, url, deadline, connection_factory=None):
    parsed = parse_secret_url(url, "PUT")
    if time.monotonic() >= deadline:
        raise PreserveError("DEADLINE_BEFORE_PUT")
    deadline = operation_deadline(deadline, PUT_TIMEOUT)
    deadline = min(deadline, time.monotonic() + GET_TIMEOUT)
    conn = (connection_factory or http.client.HTTPSConnection)(
        parsed.hostname, 443, timeout=min(30, max(1, deadline-time.monotonic())),
        context=ssl.create_default_context(),
    )
    target = parsed.path + "?" + parsed.query
    digest_b64 = base64.b64encode(bytes.fromhex(EXPECTED_SHA256)).decode("ascii")
    headers = {
        "Content-Length": str(EXPECTED_BYTES),
        "Content-Type": "application/zip",
        "If-None-Match": "*",
        "x-amz-expected-bucket-owner": EXPECTED_BUCKET_OWNER,
        "x-amz-checksum-sha256": digest_b64,
        "User-Agent": "hosted-toolchain-artifact-preserver/1",
    }
    try:
        conn.connect()
        if conn.sock is not None:
            conn.sock.settimeout(min(30, max(1, deadline-time.monotonic())))
        conn.putrequest("PUT", target)
        for name, value in headers.items():
            conn.putheader(name, value)
        conn.endheaders()
        sent = 0
        with pathlib.Path(path).open("rb") as stream:
            while True:
                if time.monotonic() >= deadline:
                    raise PreserveError("DEADLINE_DURING_PUT")
                block = stream.read(CHUNK)
                if not block:
                    break
                sent += len(block)
                if sent > EXPECTED_BYTES:
                    raise PreserveError("LOCAL_ARCHIVE_OVERSIZE")
                conn.send(block)
        if sent != EXPECTED_BYTES:
            raise PreserveError("LOCAL_ARCHIVE_SIZE_CHANGED")
        if time.monotonic() >= deadline:
            raise PreserveError("DEADLINE_BEFORE_PUT_RESPONSE")
        response = conn.getresponse()
        identity = safe_headers(response)
        response.read(8193)
        if response.status not in (200, 201, 204):
            raise PreserveError("PUT_HTTP_STATUS_" + str(response.status))
        return {"status": response.status, **identity}
    except PreserveError:
        raise
    except Exception:
        # A lost response can mean the conditional PUT committed. Never retry.
        raise PreserveError("PUT_OUTCOME_AMBIGUOUS_RECONCILE_HEAD") from None
    finally:
        conn.close()


def verify_get(url, put_identity, deadline, connection_factory=None):
    parsed = parse_secret_url(url, "GET")
    if time.monotonic() >= deadline:
        raise PreserveError("DEADLINE_BEFORE_GET")
    if not put_identity.get("etag"):
        raise PreserveError("PUT_ETAG_REQUIRED_FOR_READBACK")
    deadline = operation_deadline(deadline, GET_TIMEOUT)
    conn = (connection_factory or http.client.HTTPSConnection)(
        parsed.hostname, 443, timeout=min(30, max(1, deadline-time.monotonic())),
        context=ssl.create_default_context(),
    )
    try:
        conn.connect()
        if conn.sock is not None:
            conn.sock.settimeout(min(30, max(1, deadline-time.monotonic())))
        conn.putrequest("GET", parsed.path + "?" + parsed.query)
        conn.putheader("x-amz-expected-bucket-owner", EXPECTED_BUCKET_OWNER)
        if put_identity.get("etag"):
            conn.putheader("If-Match", put_identity["etag"])
        conn.putheader("Accept-Encoding", "identity")
        conn.endheaders()
        if time.monotonic() >= deadline:
            raise PreserveError("DEADLINE_BEFORE_GET_RESPONSE")
        response = conn.getresponse()
        identity = safe_headers(response)
        if response.status != 200:
            raise PreserveError("GET_HTTP_STATUS_" + str(response.status))
        if put_identity.get("etag") and identity.get("etag") != put_identity["etag"]:
            raise PreserveError("GET_ETAG_MISMATCH")
        if put_identity.get("version_id") and identity.get("version_id") != put_identity["version_id"]:
            raise PreserveError("GET_VERSION_ID_MISMATCH")
        digest = hashlib.sha256()
        size = 0
        while True:
            if time.monotonic() >= deadline:
                raise PreserveError("DEADLINE_DURING_GET")
            block = response.read(min(CHUNK, EXPECTED_BYTES-size+1))
            if not block:
                break
            size += len(block)
            if size > EXPECTED_BYTES:
                raise PreserveError("GET_BODY_OVERSIZE")
            digest.update(block)
        actual = digest.hexdigest()
        if size != EXPECTED_BYTES or actual != EXPECTED_SHA256:
            raise PreserveError("GET_BODY_IDENTITY_MISMATCH")
        return {"bytes": size, "sha256": actual, **identity}
    except PreserveError:
        raise
    except Exception:
        raise PreserveError("GET_OUTCOME_FAILED") from None
    finally:
        conn.close()


def write_receipt(path, row, replace=False):
    p = pathlib.Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    raw = (json.dumps(row, sort_keys=True, separators=(",", ":")) + "\n").encode()
    if len(raw) > MAX_RECEIPT:
        raise PreserveError("RECEIPT_SIZE_LIMIT")
    if replace:
        tmp = p.with_name(p.name + ".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(raw); f.flush(); os.fsync(f.fileno())
        os.replace(tmp, p)
        dfd=os.open(p.parent, os.O_RDONLY)
        try: os.fsync(dfd)
        finally: os.close(dfd)
    else:
        fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(raw); f.flush(); os.fsync(f.fileno())


def preserve(archive, audit_path, out_path, deadline, env=None, put_fn=put_archive, get_fn=verify_get):
    env = os.environ if env is None else env
    audit = json.loads(pathlib.Path(audit_path).read_text())
    if audit.get("schema") != "hosted-toolchain-local-zip-audit-v1" or audit.get("artifact_bytes") != EXPECTED_BYTES or audit.get("artifact_sha256") != EXPECTED_SHA256 or audit.get("head_sha") != EXPECTED_HEAD_SHA:
        raise PreserveError("AUDIT_IDENTITY_MISMATCH")
    size, sha = sha_file(archive, deadline)
    if size != EXPECTED_BYTES or sha != EXPECTED_SHA256:
        raise PreserveError("LOCAL_ARCHIVE_IDENTITY_MISMATCH")
    put_url = env.get("HOSTED_TOOLCHAIN_ARCHIVE_PUT_URL")
    get_url = env.get("HOSTED_TOOLCHAIN_ARCHIVE_GET_URL")
    if not put_url or not get_url:
        raise PreserveError("PRESIGNED_URL_SECRET_MISSING")
    row = {
        "schema": "hosted-toolchain-artifact-preservation-v1",
        "status": "PUT_STARTED",
        "run_id": 41995213269,
        "artifact_id": 13399244218,
        "artifact_bytes": size,
        "artifact_sha256": sha,
        "head_sha": EXPECTED_HEAD_SHA,
        "s3_bucket": "harsh-lambda-full-v1-356764711652",
        "s3_key": "campaigns/lambda-granular-v3-capture-r10/qualification/github-actions/run-41995213269/artifact-13399244218.zip",
        "put": None,
        "get": None,
        "urls_persisted": False,
    }
    # Durable STARTED receipt precedes network mutation.
    write_receipt(out_path, row)
    try:
        put = put_fn(archive, put_url, deadline)
    except PreserveError as exc:
        row["status"] = "PUT_OUTCOME_UNKNOWN" if exc.code.startswith(("PUT_OUTCOME", "DEADLINE_DURING_PUT", "DEADLINE_BEFORE_PUT_RESPONSE")) else "FAILED"
        row["error_code"] = exc.code
        write_receipt(out_path, row, replace=True)
        return row
    row["put"] = put
    row["status"] = "PUT_ACKNOWLEDGED"
    if not put.get("etag"):
        row["status"] = "PUT_ACKNOWLEDGED_RECONCILE_REQUIRED"
        row["error_code"] = "PUT_ETAG_REQUIRED_FOR_READBACK"
        write_receipt(out_path, row, replace=True)
        return row
    # Replace only our own receipt after the acknowledged response.
    write_receipt(out_path, row, replace=True)
    try:
        get = get_fn(get_url, put, deadline)
    except PreserveError as exc:
        row["status"] = "PUT_ACKNOWLEDGED_GET_FAILED"
        row["error_code"] = exc.code
        write_receipt(out_path, row, replace=True)
        return row
    if get.get("bytes") != EXPECTED_BYTES or get.get("sha256") != EXPECTED_SHA256:
        row["status"] = "PUT_ACKNOWLEDGED_GET_FAILED"
        row["error_code"] = "GET_BODY_IDENTITY_MISMATCH"
        write_receipt(out_path, row, replace=True)
        return row
    if put.get("etag") and get.get("etag") != put["etag"]:
        row["status"] = "PUT_ACKNOWLEDGED_GET_FAILED"
        row["error_code"] = "GET_ETAG_MISMATCH"
        write_receipt(out_path, row, replace=True)
        return row
    if put.get("version_id") and get.get("version_id") != put["version_id"]:
        row["status"] = "PUT_ACKNOWLEDGED_GET_FAILED"
        row["error_code"] = "GET_VERSION_ID_MISMATCH"
        write_receipt(out_path, row, replace=True)
        return row
    row["get"] = get
    row["status"] = "PRESERVED_FULL_GET_VERIFIED"
    write_receipt(out_path, row, replace=True)
    return row


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--zip", "--archive", dest="archive", required=True)
    parser.add_argument("--audit", required=True)
    parser.add_argument("--output", "--out", dest="out", required=True)
    parser.add_argument("--deadline-seconds", "--deadline-monotonic", dest="deadline_seconds", required=True, type=float, help="absolute monotonic deadline")
    args = parser.parse_args(argv)
    try:
        row = preserve(args.archive, args.audit, args.out, args.deadline_seconds)
        print(json.dumps({"status": row["status"], "receipt": args.out}, sort_keys=True))
        return 0 if row["status"] == "PRESERVED_FULL_GET_VERIFIED" else 2
    except PreserveError as exc:
        print(json.dumps({"status": "ERROR", "code": exc.code}, sort_keys=True))
        return 2
    except Exception:
        print(json.dumps({"status": "ERROR", "code": "SANITIZED_FAILURE"}, sort_keys=True))
        return 3


if __name__ == "__main__":
    raise SystemExit(main())
