#!/usr/bin/env python3
"""In-container actual bootstrap + helper protocol fixture (versioned v7 candidate; executed only after separate root review)."""
from __future__ import annotations

import argparse
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import queue
import shutil
import signal
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from urllib.parse import unquote, urlsplit
from urllib.request import ProxyHandler, Request, build_opener

SOURCE_ROOT = Path("/sources") if Path("/sources/python").is_dir() else Path(__file__).resolve().parents[4]
FIXTURE_ROOT = Path("/fixture") if Path("/fixture").is_dir() else Path(__file__).resolve().parent
sys.path.insert(0, str(SOURCE_ROOT / "python"))
sys.path.insert(0, str(FIXTURE_ROOT))
import exporter_memory_fixture as base

STREAM = 64 * 1024
MAX_TELEMETRY = 256 * 1024
MAX_TELEMETRY_BATCHES = 32
MAX_TELEMETRY_EVENTS = 1024
MAX_PUT_OBJECT = 16 * 1024 * 1024
MAX_PUT_OBJECTS = 4096
MAX_TOTAL_PUT_BYTES = 16 * 1024 ** 3
MAX_LOG_BYTES = 1024 * 1024
MAX_ENVIRONMENT_STATUS_OBJECTS = 16
MAX_ENVIRONMENT_OBJECT_BYTES = 256 * 1024
RUNTIME_FUNCTION_VERSION = "$LATEST"
MEASURED_DIGEST_FIELDS = (
    "algorithm", "rows", "schema", "ordered_sha256", "sorted_row_hashes_sha256",
    "sum_sha256_mod_2_256", "second_sum_sha256_mod_2_256",
)
REFERENCE_DIGEST_POLICY = {
    "float_policy": "UNSUPPORTED_TOLERANT_VALIDATION",
    "sorted_hash_protocol": {
        "algorithm": "external_merge_fixed32_bytes",
        "chunk_rows": 262144,
        "duplicates": "preserved",
        "temporary_spools": "removed_after_successful_digest",
    },
    "validation_strength": "PROBABILISTIC_FULL_ROW_MULTIPLICITY_SCREENING",
}


def validate_reference_digest(actual, reference):
    """Compare observed digest fields; validate reference policy separately."""
    if not isinstance(actual, dict) or not isinstance(reference, dict):
        raise ValueError("T01_DIGEST_OBJECT_REQUIRED")
    if any(key not in actual or key not in reference for key in MEASURED_DIGEST_FIELDS):
        raise ValueError("T01_MEASURED_DIGEST_FIELD_MISSING")
    if any(actual[key] != reference[key] for key in MEASURED_DIGEST_FIELDS):
        raise ValueError("T01_FULL_SF1_MEASURED_DIGEST_MISMATCH")
    if any(reference.get(key) != expected for key, expected in REFERENCE_DIGEST_POLICY.items()):
        raise ValueError("T01_REFERENCE_DIGEST_POLICY_MISMATCH")
    if actual.get("assurance") != "PROBABILISTIC_DIGEST_SCREENING_ONLY" or \
            actual.get("exact_types_supported") is not True:
        raise ValueError("T01_ACTUAL_DIGEST_ASSURANCE_MISMATCH")


def hash_file(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def md5_file(path):
    digest = hashlib.md5()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(STREAM), b""):
            digest.update(block)
    return digest.hexdigest()


def copy_stream(source, target, cap):
    digest = hashlib.sha256()
    md5 = hashlib.md5()
    copied = 0
    while True:
        block = source.read(STREAM)
        if not block:
            break
        copied += len(block)
        if copied > cap:
            raise ValueError("stream exceeds bounded S3 object cap")
        target.write(block)
        digest.update(block)
        md5.update(block)
    return copied, digest.hexdigest(), md5.hexdigest()


def response(handler, status, body=b"", headers=()):
    handler.send_response(status)
    handler.send_header("Content-Length", str(len(body)))
    handler.send_header("Connection", "close")
    for key, value in headers:
        handler.send_header(key, value)
    handler.end_headers()
    if body:
        handler.wfile.write(body)
    handler.close_connection = True


def drain_capped(pipe, path, cap=MAX_LOG_BYTES):
    seen = 0
    written = 0
    with Path(path).open("wb") as output:
        while True:
            block = pipe.read(STREAM)
            if not block:
                break
            seen += len(block)
            if written < cap:
                keep = block[:cap - written]
                output.write(keep)
                written += len(keep)
    return {"bytes_seen": seen, "bytes_saved": written, "bytes_discarded": seen - written,
            "sha256_saved": hash_file(path)}


class OneInvocationRuntimeState:
    def __init__(self, request, request_id):
        self.request = request
        self.request_id = request_id
        self.sent = threading.Event()
        self.responded = threading.Event()
        self.response_bytes = b""
        self.response_path = None
        self.status = None
        self.lock = threading.Lock()
        self.next_count = 0
        self.request_headers = {}
        self.worker_terminated = threading.Event()
        self.second_poll_waiting = threading.Event()


def runtime_api_handler(state):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        def log_message(self, *_args): pass
        def do_GET(self):
            if self.path != "/2018-06-01/runtime/invocation/next":
                response(self, 404, b"unknown route"); return
            with state.lock:
                state.next_count += 1
                first = state.next_count == 1
            if not first:
                state.second_poll_waiting.set()
                state.worker_terminated.wait()
                self.close_connection = True
                return
            body = json.dumps(state.request, separators=(",", ":")).encode()
            state.request_headers = {"request_id": state.request_id,
                                     "deadline_ms": int(time.time() * 1000) + 240_000}
            state.sent.set()
            response(self, 200, body, (("Content-Type", "application/json"),
                                       ("Lambda-Runtime-Aws-Request-Id", state.request_id),
                                       ("Lambda-Runtime-Deadline-Ms", str(state.request_headers["deadline_ms"]))))
        def do_POST(self):
            prefix = f"/2018-06-01/runtime/invocation/{state.request_id}/"
            tail = self.path[len(prefix):] if self.path.startswith(prefix) else ""
            if tail not in ("response", "error"):
                response(self, 404, b"wrong request identity"); return
            try:
                length = int(self.headers.get("Content-Length", "-1"))
            except ValueError:
                length = -1
            if length < 0 or length > 8 * 1024 * 1024:
                response(self, 413, b"response body over cap"); return
            body = self.rfile.read(length)
            if len(body) != length:
                response(self, 400, b"truncated body"); return
            state.status = {"path": self.path, "bytes": len(body),
                            "sha256": hashlib.sha256(body).hexdigest(),
                            "function_error_type": self.headers.get("Lambda-Runtime-Function-Error-Type")}
            state.response_path = self.path
            state.response_bytes = body
            state.responded.set()
            response(self, 202)
    return Handler


def combined_lambda_api_handler(extension_state, runtime_state):
    extension_handler = base.runtime_handler(extension_state)
    runtime_handler = runtime_api_handler(runtime_state)

    class Handler(extension_handler):
        def do_GET(self):
            if self.path == "/2018-06-01/runtime/invocation/next":
                return runtime_handler.do_GET(self)
            return super().do_GET()
        def do_POST(self):
            if self.path.startswith("/2018-06-01/runtime/invocation/"):
                return runtime_handler.do_POST(self)
            return super().do_POST()
    return Handler


def telemetry_handler(batches, events):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        def log_message(self, *_args): pass
        def do_POST(self):
            if self.path != "/":
                response(self, 404); return
            try:
                length = int(self.headers.get("Content-Length", "-1"))
                if length < 0 or length > MAX_TELEMETRY:
                    response(self, 413); return
                raw = self.rfile.read(length)
                if len(raw) != length:
                    response(self, 400); return
                value = json.loads(raw)
                records = value if isinstance(value, list) else [value]
                if not records or any(not isinstance(r, dict) for r in records):
                    response(self, 400); return
                if len(batches) >= MAX_TELEMETRY_BATCHES or len(events) + len(records) > MAX_TELEMETRY_EVENTS:
                    response(self, 413); return
                batches.append(raw)
                events.extend(records)
                response(self, 200, b"{}", (("Content-Type", "application/json"),))
            except Exception as error:
                events.append({"fixture_telemetry_error": type(error).__name__})
                response(self, 400)
    return Handler


def helper_listener_url():
    return "http://127.0.0.1:4243/"


def assert_helper_listener_port_unbound():
    probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        probe.bind(("127.0.0.1", 4243))
    finally:
        probe.close()


def post_platform_batch(url, records, sent_batches, sent_events):
    parsed = urlsplit(url)
    if parsed.scheme != "http" or parsed.path != "/" or parsed.query or parsed.fragment:
        raise ValueError("platform events must POST to the helper root listener")
    raw = json.dumps(records, separators=(",", ":")).encode()
    if not records or len(raw) > MAX_TELEMETRY:
        raise ValueError("platform event batch is empty or over the bounded cap")
    sent_batches.append(raw)
    sent_events.extend(records)
    request = Request(url, data=raw, headers={"Content-Type": "application/json"}, method="POST")
    with build_opener(ProxyHandler({})).open(request, timeout=10) as reply:
        body = reply.read(128)
        return raw, reply.status, body


def _is_uuid(value):
    if not isinstance(value, str):
        return False
    try:
        return str(uuid.UUID(value)) == value.lower()
    except (ValueError, AttributeError, TypeError):
        return False


def classify_put_key(key, campaign_id, attempt_prefix):
    """Return exact helper-output class; no campaign-wide prefix is admitted."""
    prefix = attempt_prefix.rstrip("/")
    if isinstance(key, str) and key.startswith(prefix + "/"):
        return "attempt"
    parts = key.split("/") if isinstance(key, str) else []
    if (len(parts) == 5 and parts[0] == "campaigns" and parts[1] == campaign_id
            and parts[2] in ("platform-status", "platform-raw")
            and _is_uuid(parts[3]) and parts[4].endswith(".json")
            and _is_uuid(parts[4][:-5])):
        return parts[2]
    return None


def validate_environment_upload_payload(kind, key, raw, campaign_id, request_id,
                                        expected_events, observed_environment_id=None):
    """Validate the helper's narrowly-scoped status or raw event upload."""
    kind_from_key = classify_put_key(key, campaign_id, "__no_attempt_prefix__")
    parts = key.split("/") if isinstance(key, str) else []
    if kind != kind_from_key or len(parts) != 5:
        raise ValueError("helper environment upload key is outside the exact status/raw schema")
    environment_id = parts[3]
    value = json.loads(raw)
    if kind == "platform-status":
        if (not isinstance(value, dict) or value.get("schema_version") != 4
                or value.get("environment_id") != environment_id):
            raise ValueError("helper status upload schema/environment identity mismatch")
    elif kind == "platform-raw":
        if (not isinstance(value, list) or value != expected_events or len(value) != 2
                or any(not isinstance(row, dict) for row in value)
                or value[0].get("type") != "platform.runtimeDone"
                or value[1].get("type") != "platform.report"
                or value[0].get("record", {}).get("requestId") != request_id
                or value[1].get("record", {}).get("requestId") != request_id):
            raise ValueError("helper raw batch is not the exact fixture runtimeDone/report pair")
    else:
        raise ValueError("unknown helper environment upload type")
    if observed_environment_id is not None and observed_environment_id != environment_id:
        raise ValueError("helper environment upload UUID changed within one invocation")
    return environment_id


def s3_handler(input_path, allowed_bucket, allowed_key, allowed_prefix, objects_dir, events,
               expected_input_bytes=231669547,
               expected_input_sha256="fb17456ab8b1da1c2c6563f72b7253fac9aa9a5de226bd79b41a2c5fe782c151",
               total_put_bytes_cap=MAX_TOTAL_PUT_BYTES,
               campaign_id="lambda-granular-v3-capture-r10",
               request_id="fixture-runtime-id",
               expected_platform_events=None):
    objects_dir.mkdir(parents=True, exist_ok=True)
    lock = threading.Lock()
    object_metadata = {}
    counter = 0
    stored_bytes = 0
    environment_id = None
    environment_upload_counts = {"platform-status": 0, "platform-raw": 0}
    expected_platform_events = expected_platform_events or [
        {"type": "platform.runtimeDone", "record": {"requestId": request_id}},
        {"type": "platform.report", "record": {"requestId": request_id}},
    ]
    allowed_prefix = allowed_prefix.rstrip("/")
    if not allowed_prefix:
        raise ValueError("request artifact prefix is required")

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        def log_message(self, *_args): pass
        def identity_from_path(self):
            path = unquote(urlsplit(self.path).path).lstrip("/")
            bucket, sep, key = path.partition("/")
            return bucket, key if sep else ""
        def send_object_metadata(self, status, metadata=None, body=b"", head=False):
            headers = []
            if metadata:
                headers.extend((("ETag", metadata["etag"]),
                                ("x-amz-meta-sha256", metadata["sha256"]),
                                ))
            response(self, status, body, headers)
        def do_GET(self):
            bucket, key = self.identity_from_path()
            if bucket != allowed_bucket or key != allowed_key:
                events.append({"method": "GET", "bucket": bucket, "key": key,
                               "status": 403, "reason": "input_allowlist_denied"})
                response(self, 403, b"<Error><Code>AccessDenied</Code></Error>")
                return
            size = input_path.stat().st_size
            digest = hash_file(input_path)
            if digest != expected_input_sha256 or size != expected_input_bytes:
                response(self, 500, b"input identity mismatch"); return
            try:
                self.send_response(200)
                self.send_header("Content-Length", str(size))
                self.send_header("ETag", '"' + md5_file(input_path) + '"')
                self.send_header("x-amz-meta-sha256", digest)
                self.send_header("Connection", "close")
                self.end_headers()
                sent = 0
                with input_path.open("rb") as source:
                    while True:
                        block = source.read(STREAM)
                        if not block: break
                        self.wfile.write(block)
                        sent += len(block)
                events.append({"method": "GET", "bucket": bucket, "key": key, "status": 200,
                               "bytes": sent, "sha256": digest, "stream_chunk_bytes": STREAM})
                self.close_connection = True
            except (BrokenPipeError, ConnectionResetError):
                events.append({"method": "GET_ABORTED", "bucket": bucket, "key": key,
                               "bytes_sent": locals().get("sent", 0)})
        def do_HEAD(self):
            bucket, key = self.identity_from_path()
            with lock: metadata = object_metadata.get((bucket, key))
            if metadata is None:
                self.send_object_metadata(404); return
            self.send_response(200)
            self.send_header("Content-Length", str(metadata["bytes"]))
            self.send_header("ETag", metadata["etag"])
            self.send_header("x-amz-meta-sha256", metadata["sha256"])
            self.send_header("Connection", "close")
            self.end_headers(); self.close_connection = True
            events.append({"method": "HEAD", "bucket": bucket, "key": key, "status": 200,
                           "bytes": metadata["bytes"], "sha256": metadata["sha256"]})
        def do_PUT(self):
            nonlocal counter, stored_bytes, environment_id
            bucket, key = self.identity_from_path()
            put_kind = classify_put_key(key, campaign_id, allowed_prefix)
            if bucket != allowed_bucket or put_kind is None:
                response(self, 400, b"<Error><Code>InvalidBucketOrKey</Code></Error>"); return
            raw_length = self.headers.get("Content-Length")
            try: wire_length = int(raw_length)
            except (TypeError, ValueError): wire_length = -1
            if wire_length < 0 or wire_length > MAX_PUT_OBJECT + 512 * 1024:
                response(self, 413, b"<Error><Code>FixturePutLimit</Code></Error>"); return
            is_chunked = "aws-chunked" in self.headers.get("Content-Encoding", "")
            target_dir = objects_dir / "s3-objects"
            target_dir.mkdir(parents=True, exist_ok=True)
            tmp = target_dir / f".upload-part-{uuid.uuid4().hex}"
            digest = hashlib.sha256(); md5 = hashlib.md5(); written = 0
            try:
                with tmp.open("wb") as sink:
                    if not is_chunked:
                        remaining = wire_length
                        while remaining:
                            block = self.rfile.read(min(STREAM, remaining))
                            if not block: raise ValueError("truncated S3 PUT")
                            remaining -= len(block); written += len(block)
                            if written > MAX_PUT_OBJECT: raise ValueError("S3 object exceeds cap")
                            sink.write(block); digest.update(block); md5.update(block)
                    else:
                        consumed = 0
                        while True:
                            line = self.rfile.readline(8193)
                            consumed += len(line)
                            if len(line) > 8192 or not line.endswith(b"\r\n"):
                                raise ValueError("invalid AWS chunk header")
                            try: chunk_size = int(line[:-2].split(b";", 1)[0], 16)
                            except ValueError as error: raise ValueError("invalid AWS chunk size") from error
                            if chunk_size == 0:
                                trailer = self.rfile.readline(8193); consumed += len(trailer)
                                while trailer not in (b"\r\n", b""):
                                    if len(trailer) > 8192: raise ValueError("AWS trailer over cap")
                                    trailer = self.rfile.readline(8193); consumed += len(trailer)
                                if consumed != wire_length: raise ValueError("AWS chunked content-length mismatch")
                                break
                            if chunk_size < 0 or written + chunk_size > MAX_PUT_OBJECT:
                                raise ValueError("S3 object exceeds cap")
                            remaining = chunk_size
                            while remaining:
                                block = self.rfile.read(min(STREAM, remaining))
                                if not block: raise ValueError("truncated AWS chunk")
                                remaining -= len(block); consumed += len(block); written += len(block)
                                sink.write(block); digest.update(block); md5.update(block)
                            delimiter = self.rfile.read(2); consumed += len(delimiter)
                            if delimiter != b"\r\n": raise ValueError("bad AWS chunk delimiter")
                    sink.flush(); os.fsync(sink.fileno())
                if put_kind in ("platform-status", "platform-raw"):
                    if written > MAX_ENVIRONMENT_OBJECT_BYTES:
                        raise ValueError("helper environment object exceeds bounded size")
                    with lock:
                        checked_environment_id = validate_environment_upload_payload(
                            put_kind, key, tmp.read_bytes(), campaign_id, request_id,
                            expected_platform_events, environment_id)
                        if environment_id is None:
                            environment_id = checked_environment_id
                        environment_upload_counts[put_kind] += 1
                        if (environment_upload_counts["platform-status"] > MAX_ENVIRONMENT_STATUS_OBJECTS
                                or environment_upload_counts["platform-raw"] > 1):
                            raise ValueError("helper environment upload count exceeds invocation bounds")
                sha = digest.hexdigest()
                if self.headers.get("If-None-Match") != "*" or self.headers.get("x-amz-meta-sha256") != sha:
                    raise ValueError("immutable upload identity mismatch")
                with lock:
                    if len(object_metadata) >= MAX_PUT_OBJECTS:
                        raise ValueError("fixture S3 object-count cap exceeded")
                    if stored_bytes + written > total_put_bytes_cap:
                        raise ValueError("fixture S3 aggregate output cap exceeded")
                    previous = object_metadata.get((bucket, key))
                    if previous is not None:
                        tmp.unlink(missing_ok=True)
                        response(self, 412, b"<Error><Code>PreconditionFailed</Code></Error>")
                        events.append({"method": "PUT_DUPLICATE", "bucket": bucket, "key": key})
                        return
                    counter += 1
                    final = target_dir / f"object-{counter:04d}.bin"
                    os.replace(tmp, final)
                    meta = {"bytes": written, "sha256": sha, "etag": '"' + md5.hexdigest() + '"',
                            "path": str(final)}
                    object_metadata[(bucket, key)] = meta
                    stored_bytes += written
                events.append({"method": "PUT", "bucket": bucket, "key": key, "status": 200,
                               **meta})
                self.send_response(200)
                self.send_header("Content-Length", "0")
                self.send_header("ETag", meta["etag"])
                self.send_header("x-amz-meta-sha256", sha)
                self.send_header("Connection", "close")
                self.end_headers(); self.close_connection = True
            except Exception as error:
                try: tmp.unlink()
                except FileNotFoundError: pass
                events.append({"method": "PUT_REJECTED", "bucket": bucket, "key": key,
                               "error_type": type(error).__name__})
                response(self, 400, b"<Error><Code>FixturePutRejected</Code></Error>")
    Handler.object_metadata = object_metadata
    return Handler


def validate_successful_put_set(events, expected_puts, bucket, attempt_prefix,
                                environment_keys=()):
    """Require all PUTs to equal verified attempt plus exact helper environment refs."""
    prefix = attempt_prefix.rstrip("/")
    if not prefix:
        raise ValueError("request artifact prefix is required")
    actual = {}
    for event in events:
        if event.get("method") != "PUT":
            continue
        key = event.get("key")
        if (event.get("bucket") != bucket or not isinstance(key, str) or key in actual
                or not (key.startswith(prefix + "/") or key in environment_keys)):
            raise ValueError("successful S3 PUT is outside the exact attempt/environment set or duplicated")
        actual[key] = {"bytes": event.get("bytes"), "sha256": event.get("sha256")}
    if actual != expected_puts:
        raise ValueError("successful S3 PUT set differs from verified attempt/environment artifacts")
    return actual


def verify_helper_environment_artifacts(metadata, events, bucket, campaign_id,
                                        attempt_prefix, request_id, expected_events,
                                        output_dir):
    """Join and hash-check helper status, raw batch, and correlated platform row."""
    successful = [row for row in events if row.get("method") == "PUT"]
    status_rows = []
    raw_rows = []
    for event in successful:
        if event.get("bucket") != bucket:
            raise ValueError("helper environment PUT used an unexpected bucket")
        kind = classify_put_key(event.get("key"), campaign_id, attempt_prefix)
        if kind == "platform-status":
            status_rows.append(event)
        elif kind == "platform-raw":
            raw_rows.append(event)
        elif kind not in ("attempt", None):
            raise ValueError("unexpected helper output class")
    if not 1 <= len(status_rows) <= MAX_ENVIRONMENT_STATUS_OBJECTS or len(raw_rows) != 1:
        raise ValueError("helper status/raw upload count is outside the fixture bounds")
    raw_event = raw_rows[0]
    raw_key = raw_event["key"]
    raw_parts = raw_key.split("/")
    environment_id, batch_id = raw_parts[3], raw_parts[4][:-5]
    env_ids = {environment_id}
    evidence = []
    environment_keys = set()

    def check_event_object(event, role, kind):
        key = event.get("key")
        meta = metadata.get((bucket, key))
        if (meta is None or event.get("status") != 200
                or event.get("bytes") != meta.get("bytes")
                or event.get("sha256") != meta.get("sha256")
                or meta.get("bytes", MAX_ENVIRONMENT_OBJECT_BYTES + 1) > MAX_ENVIRONMENT_OBJECT_BYTES):
            raise ValueError(f"helper {kind} upload is missing or has inconsistent local metadata")
        path = Path(meta["path"])
        if not path.is_file() or path.stat().st_size != meta["bytes"] or hash_file(path) != meta["sha256"]:
            raise ValueError(f"helper {kind} upload failed local full-object SHA-256 verification")
        body = path.read_bytes()
        if kind == "platform-status":
            checked_id = validate_environment_upload_payload(
                kind, key, body, campaign_id, request_id, expected_events, environment_id)
            env_ids.add(checked_id)
        elif kind == "platform-raw":
            checked_id = validate_environment_upload_payload(
                kind, key, body, campaign_id, request_id, expected_events, environment_id)
            env_ids.add(checked_id)
        environment_keys.add(key)
        evidence.append({"role": role, "key": key, "bytes": meta["bytes"],
                         "sha256": meta["sha256"], "local_object_path": str(path)})
        return meta, body

    for row in status_rows:
        check_event_object(row, "environment_status", "platform-status")
    raw_meta, raw_body = check_event_object(raw_event, "environment_raw_batch", "platform-raw")
    if len(env_ids) != 1:
        raise ValueError("helper status/raw environment UUIDs disagree")
    if json.loads(raw_body) != expected_events:
        raise ValueError("helper raw batch differs from the local fixture's sent platform events")

    platform_key = f"{attempt_prefix.rstrip('/')}/platform/{batch_id}-{request_id}.json"
    platform_event = [row for row in successful if row.get("key") == platform_key]
    if len(platform_event) != 1:
        raise ValueError("correlated helper platform record is missing or duplicated")
    platform_meta = metadata.get((bucket, platform_key))
    if (platform_meta is None or platform_meta.get("bytes", MAX_ENVIRONMENT_OBJECT_BYTES + 1)
            > MAX_ENVIRONMENT_OBJECT_BYTES):
        raise ValueError("correlated helper platform record is missing or oversized")
    platform_path = Path(platform_meta["path"])
    if (not platform_path.is_file() or platform_path.stat().st_size != platform_meta["bytes"]
            or hash_file(platform_path) != platform_meta["sha256"]):
        raise ValueError("correlated helper platform record failed local SHA-256 verification")
    platform = json.loads(platform_path.read_bytes())
    if (not isinstance(platform, dict) or platform.get("schema_version") != 3
            or platform.get("environment_id") != environment_id
            or platform.get("source") != "AWS_TELEMETRY_API"
            or platform.get("raw_batch_key") != raw_key
            or platform.get("events") != expected_events
            or platform.get("global_capture_complete") is not False):
        raise ValueError("correlated helper platform record does not join the verified raw batch")
    platform_identity = {"key": platform_key, "bytes": platform_meta["bytes"],
                         "sha256": platform_meta["sha256"],
                         "local_object_path": str(platform_path)}
    (output_dir / "helper-environment-artifacts.json").write_text(
        json.dumps({"status": "HELPER_ENVIRONMENT_UPLOADS_FULLY_JOINED_AND_SHA256_VERIFIED",
                    "environment_id": environment_id, "request_id": request_id,
                    "status_artifacts": evidence[:-1], "raw_batch": evidence[-1],
                    "platform_record": platform_identity,
                    "global_capture_complete": False}, indent=2, sort_keys=True) + "\n")
    return {"environment_keys": environment_keys, "platform_key": platform_key,
            "platform_identity": {"bytes": platform_meta["bytes"],
                                  "sha256": platform_meta["sha256"]},
            "environment_evidence": evidence,
            "raw_batch_key": raw_key, "environment_id": environment_id}


def build_worker_environment(parent_env, request, bucket, lambda_port, s3_port, ca_cert):
    """Build the isolated Lambda Runtime API environment with required version."""
    child_env = {k: v for k, v in parent_env.items()
                 if not k.startswith(("AWS_", "TELEMETRY_"))
                 and k.upper() not in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY")}
    child_env.update({"AWS_LAMBDA_RUNTIME_API": f"127.0.0.1:{lambda_port}",
                      "AWS_LAMBDA_FUNCTION_MEMORY_SIZE": str(request["spec"]["memory_mb"]),
                      "AWS_LAMBDA_FUNCTION_NAME": "fixture-worker",
                      "AWS_LAMBDA_FUNCTION_VERSION": RUNTIME_FUNCTION_VERSION,
                      "BUILD_ID": request["expected_identities"]["build"],
                      "TELEMETRY_BUILD_ID": request["expected_identities"]["telemetry"],
                      "CONFIG_ID": request["expected_identities"]["config"],
                      "DATA_ID": request["expected_identities"]["data"],
                      "CAMPAIGN_ID": request["campaign_id"], "CAMPAIGN_BUCKET": bucket,
                      "AWS_ENDPOINT_URL_S3": f"https://127.0.0.1:{s3_port}",
                      "AWS_ACCESS_KEY_ID": "fixture-access-key", "AWS_SECRET_ACCESS_KEY": "fixture-secret-key",
                      "AWS_REGION": "us-west-1", "AWS_EC2_METADATA_DISABLED": "true",
                      "AWS_CONFIG_FILE": "/dev/null", "AWS_SHARED_CREDENTIALS_FILE": "/dev/null",
                      "SSL_CERT_FILE": str(ca_cert), "NO_PROXY": "127.0.0.1,localhost,sandbox.localdomain",
                      "no_proxy": "127.0.0.1,localhost,sandbox.localdomain",
                      "MALLOC_ARENA_MAX": "1"})
    return child_env


def start_server(handler, tls_context=None, port=0):
    server = ThreadingHTTPServer(("0.0.0.0", port), handler)
    server.daemon_threads = True
    if tls_context:
        server.socket = tls_context.wrap_socket(server.socket, server_side=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, thread


def wait_for(predicate, description, timeout=120):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        value = predicate()
        if value: return value
        time.sleep(0.05)
    raise TimeoutError(f"timed out waiting for {description}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--self-test", action="store_true", help="test bounded mock S3 GET/PUT routes only")
    parser.add_argument("--plan", type=Path)
    parser.add_argument("--input", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--tls-cert", type=Path)
    parser.add_argument("--tls-key", type=Path)
    parser.add_argument("--tls-ca", type=Path)
    args = parser.parse_args()
    if args.self_test:
        assert_helper_listener_port_unbound()
        from urllib.error import HTTPError
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            input_file = root / "input.bin"
            input_file.write_bytes(b"small-input-stream-check")
            events = []
            server, thread = start_server(s3_handler(
                input_file, "bucket", "inputs/allowed.bin",
                "campaigns/lambda-granular-v3-capture-r10/test-attempt", root / "out", events,
                input_file.stat().st_size, hash_file(input_file)))
            try:
                with build_opener(ProxyHandler({})).open(
                        f"http://127.0.0.1:{server.server_port}/bucket/inputs/allowed.bin", timeout=3) as response:
                    assert response.read() == input_file.read_bytes()
                try:
                    build_opener(ProxyHandler({})).open(
                        f"http://127.0.0.1:{server.server_port}/bucket/inputs/denied.bin", timeout=3)
                    raise AssertionError("non-allowlisted input GET was accepted")
                except Exception as error:
                    if isinstance(error, AssertionError): raise
                    assert getattr(error, "code", None) == 403
                body = b"bounded-upload-payload"
                put = Request(f"http://127.0.0.1:{server.server_port}/bucket/campaigns/lambda-granular-v3-capture-r10/test-attempt/test.bin",
                              data=body, method="PUT", headers={"If-None-Match": "*",
                              "x-amz-meta-sha256": hashlib.sha256(body).hexdigest()})
                with build_opener(ProxyHandler({})).open(put, timeout=3) as response:
                    assert response.status == 200
                assert len(server.RequestHandlerClass.object_metadata) == 1
                meta = next(iter(server.RequestHandlerClass.object_metadata.values()))
                assert Path(meta["path"]).read_bytes() == body
                assert hash_file(Path(meta["path"])) == meta["sha256"]
                encoded_payload = b"aws-chunked-check"
                aws_chunked = (f"{len(encoded_payload):x};chunk-signature=fixture\r\n".encode()
                               + encoded_payload + b"\r\n0;chunk-signature=fixture\r\n\r\n")
                encoded_sha = hashlib.sha256(encoded_payload).hexdigest()
                chunked_put = Request(
                    f"http://127.0.0.1:{server.server_port}/bucket/campaigns/lambda-granular-v3-capture-r10/test-attempt/chunked.bin",
                    data=aws_chunked, method="PUT",
                    headers={"Content-Length": str(len(aws_chunked)),
                             "Content-Encoding": "aws-chunked",
                             "If-None-Match": "*", "x-amz-meta-sha256": encoded_sha})
                with build_opener(ProxyHandler({})).open(chunked_put, timeout=3) as response:
                    assert response.status == 200
                assert len(server.RequestHandlerClass.object_metadata) == 2
                assert any(value["sha256"] == encoded_sha
                           for value in server.RequestHandlerClass.object_metadata.values())
                outside_prefix = Request(
                    f"http://127.0.0.1:{server.server_port}/bucket/"
                    "campaigns/lambda-granular-v3-capture-r10/test-attempt-other/denied.bin",
                    data=body, method="PUT", headers={"If-None-Match": "*",
                    "x-amz-meta-sha256": hashlib.sha256(body).hexdigest()})
                try:
                    build_opener(ProxyHandler({})).open(outside_prefix, timeout=3)
                    raise AssertionError("PUT outside the exact attempt prefix was accepted")
                except Exception as error:
                    if isinstance(error, AssertionError): raise
                    assert getattr(error, "code", None) == 400
            finally:
                server.shutdown(); server.server_close(); thread.join(timeout=2)
        received_batches, received_events = [], []
        mock_helper, mock_helper_thread = start_server(telemetry_handler(received_batches, received_events))
        sent_batches, sent_events = [], []
        try:
            event_records = [{"type": "platform.runtimeDone", "record": {"requestId": "fixture-runtime-id"}},
                             {"type": "platform.report", "record": {"requestId": "fixture-runtime-id"}}]
            raw_batch, status, body = post_platform_batch(
                f"http://127.0.0.1:{mock_helper.server_port}/", event_records, sent_batches, sent_events)
            assert status == 200 and body == b"{}"
            assert received_batches == [raw_batch] and received_events == event_records
        finally:
            mock_helper.shutdown(); mock_helper.server_close(); mock_helper_thread.join(timeout=2)
        extension_state = base.RuntimeState()
        runtime_state = OneInvocationRuntimeState({"schema_version": 3, "attempt_id": "fixture-attempt"},
                                                  "fixture-runtime-id")
        server, thread = start_server(combined_lambda_api_handler(extension_state, runtime_state))
        http = build_opener(ProxyHandler({}))
        root = f"http://127.0.0.1:{server.server_port}"
        try:
            registration = Request(root + "/2020-01-01/extension/register",
                                   data=b'{"events":["INVOKE","SHUTDOWN"]}', method="POST",
                                   headers={"Content-Type": "application/json",
                                            "Lambda-Extension-Name": "granular-telemetry"})
            with http.open(registration, timeout=3) as reply:
                assert reply.status == 200 and reply.headers["Lambda-Extension-Identifier"] == "fixture-extension-id"
            subscription_body = {"schemaVersion": "2025-01-29", "types": ["platform"],
                                 "buffering": {"maxItems": 1000, "maxBytes": 262144, "timeoutMs": 1000},
                                 "destination": {"protocol": "HTTP", "URI": "http://sandbox.localdomain:4243"}}
            subscription = Request(root + "/2022-07-01/telemetry",
                                   data=json.dumps(subscription_body).encode(), method="PUT",
                                   headers={"Content-Type": "application/json",
                                            "Lambda-Extension-Identifier": "fixture-extension-id"})
            with http.open(subscription, timeout=3) as reply: assert reply.status == 200
            extension_state.event_queue.put({"eventType": "INVOKE", "requestId": "fixture-runtime-id",
                                             "deadlineMs": int(time.time() * 1000) + 10000})
            next_extension = Request(root + "/2020-01-01/extension/event/next",
                                     headers={"Lambda-Extension-Identifier": "fixture-extension-id"})
            with http.open(next_extension, timeout=3) as reply:
                assert json.loads(reply.read())["eventType"] == "INVOKE"
            with http.open(root + "/2018-06-01/runtime/invocation/next", timeout=3) as reply:
                assert json.loads(reply.read()) == runtime_state.request
                assert reply.headers["Lambda-Runtime-Aws-Request-Id"] == "fixture-runtime-id"
            runtime_response = Request(root + "/2018-06-01/runtime/invocation/fixture-runtime-id/response",
                                       data=b'{"query_success":true}', method="POST")
            with http.open(runtime_response, timeout=3) as reply: assert reply.status == 202
            assert runtime_state.response_bytes == b'{"query_success":true}'
        finally:
            server.shutdown(); server.server_close(); thread.join(timeout=2)
        print(json.dumps({"mock_s3_route_tests": 4, "combined_runtime_extension_routes": 4,
                          "helper_event_route_tests": 2, "helper_listener_port_prebound": False,
                          "helper_event_post_path": "/", "put_storage": "disk-backed",
                          "worker_started": False}))
        return
    if not args.plan or not args.input or not args.output:
        parser.error("normal container execution requires --plan, --input, and --output")
    plan = json.loads(args.plan.read_text())
    request = plan["request"]
    request_id = plan["request_id"]
    attempt = request["attempt_id"]
    prefix = request["artifact_prefix"]
    bucket = request["input_bucket"]
    key = request["inputs"][0]["key"]
    if (request["mode"] != "auxiliary" or len(request["inputs"]) != 1
            or request["inputs"][0]["table"] != "lineitem"
            or request["inputs"][0]["sha256"] != hash_file(args.input)):
        raise SystemExit("canonical request/input identity mismatch")
    args.output.mkdir(parents=True, exist_ok=True)
    output_stat = os.statvfs(args.output)
    output_free = output_stat.f_bavail * output_stat.f_frsize
    output_cap = min(MAX_TOTAL_PUT_BYTES, max(0, output_free - 128 * 1024 ** 2))
    if output_cap < 512 * 1024 ** 2:
        raise OSError("fixture artifact output needs at least 640 MiB free before run")
    transcript = {"schema_version": 1, "scope": "HOST_ONLY_ACTUAL_BOOTSTRAP",
                  "status": "RUNNING", "attempt_id": attempt, "request_id": request_id,
                  "artifact_prefix": prefix, "request_sha256": hashlib.sha256(
                      json.dumps(request, separators=(",", ":")).encode()).hexdigest(),
                  "actual_aws_credentials": False, "network_mode": "none",
                  "container_memory_limit_bytes": 768 * 1024 * 1024,
                  "mock_s3_max_put_object_bytes": MAX_PUT_OBJECT,
                  "mock_s3_max_put_objects": MAX_PUT_OBJECTS,
                  "mock_s3_total_put_bytes_cap": output_cap,
                  "runtime_response": None, "telemetry_batches": [],
                  "telemetry_sink": "actual_helper_listener", "s3_events": []}
    (args.output / "fixture-status.json").write_text(json.dumps(transcript, indent=2) + "\n")
    if not args.tls_cert or not args.tls_key or not args.tls_ca:
        raise SystemExit("normal fixture execution requires outer-guest test TLS assets")
    cert, private_key, ca_cert = args.tls_cert, args.tls_key, args.tls_ca
    for path in (cert, private_key, ca_cert):
        if path.is_symlink() or not path.is_file():
            raise SystemExit("test TLS assets must be regular non-symlink files")
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(str(cert), str(private_key))

    extension_state = base.RuntimeState()
    runtime_state = OneInvocationRuntimeState(request, request_id)
    lambda_api, lambda_thread = start_server(combined_lambda_api_handler(extension_state, runtime_state))
    telemetry_batches, telemetry_events = [], []
    helper_events_url = helper_listener_url()
    batch = [{"type": "platform.runtimeDone", "record": {"requestId": request_id}},
             {"type": "platform.report", "record": {"requestId": request_id}}]
    s3_events = []
    s3_api, s3_thread = start_server(s3_handler(args.input, bucket, key, prefix, args.output, s3_events,
                                                total_put_bytes_cap=output_cap,
                                                campaign_id=request["campaign_id"],
                                                request_id=request_id,
                                                expected_platform_events=batch), context)
    (Path("/tmp/granular-correlations")).mkdir(parents=True, exist_ok=True)
    (Path("/tmp/granular-correlations") / f"{request_id}.json").write_text(json.dumps({"artifact_prefix": prefix}))

    child_env = build_worker_environment(os.environ, request, bucket,
                                         lambda_api.server_port, s3_api.server_port, ca_cert)

    launcher = Path("/input/telemetry-limit-launcher")
    worker = Path("/input/bootstrap")
    extension_log = args.output / "extension.stderr.log"
    worker_log = args.output / "worker.stderr.log"
    extension = worker_process = None
    drainers = []
    extension_drainer = worker_drainer = None
    try:
        extension = subprocess.Popen([str(launcher)], env=child_env,
                                     stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        def drain_extension():
            drainers.append({"process": "extension", **drain_capped(extension.stderr, extension_log)})
        extension_drainer = threading.Thread(target=drain_extension, daemon=True)
        extension_drainer.start()
        wait_for(lambda: extension_state.registered.is_set() and extension_state.subscribed.is_set(),
                 "extension API registration and subscription", 20)
        extension_state.event_queue.put({"eventType": "INVOKE", "requestId": request_id,
                                         "deadlineMs": int(time.time() * 1000) + 240_000})
        worker_process = subprocess.Popen([str(worker)], env=child_env,
                                          stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                          stderr=subprocess.PIPE)
        def drain_worker():
            drainers.append({"process": "worker", **drain_capped(worker_process.stderr, worker_log)})
        worker_drainer = threading.Thread(target=drain_worker, daemon=True)
        worker_drainer.start()
        def response_or_worker_exit():
            if runtime_state.responded.is_set(): return True
            if worker_process.poll() is not None:
                raise RuntimeError(f"bootstrap exited before Runtime API response: {worker_process.returncode}")
            return False
        wait_for(response_or_worker_exit, "bootstrap runtime response", 240)
        if runtime_state.response_path != f"/2018-06-01/runtime/invocation/{request_id}/response":
            raise RuntimeError(f"bootstrap posted Runtime API error: {runtime_state.response_path}")
        decoded_response = json.loads(runtime_state.response_bytes)
        if decoded_response.get("query_success") is not True or decoded_response.get("correctness_success") is not True:
            raise ValueError("actual bootstrap did not report correct auxiliary results")
        transcript["runtime_response"] = {**runtime_state.status,
                                           "path": runtime_state.response_path,
                                           "query_success": decoded_response.get("query_success"),
                                           "correctness_success": decoded_response.get("correctness_success"),
                                           "body_path": str(args.output / "runtime-response.json")}
        (args.output / "runtime-response.json").write_bytes(runtime_state.response_bytes)
        # platform.report follows the exact runtimeDone for this invocation.
        raw_batch = json.dumps(batch, separators=(",", ":")).encode()
        raw_batch, telemetry_status, telemetry_body = post_platform_batch(
            helper_events_url, batch, telemetry_batches, telemetry_events)
        telemetry_ack = telemetry_status == 200
        transcript["telemetry_batches"].append({"bytes": len(raw_batch),
                                                 "sha256": hashlib.sha256(raw_batch).hexdigest(),
                                                 "ack": telemetry_ack,
                                                 "ack_body": telemetry_body.decode("ascii", "replace")})
        wait_for(lambda: extension_state.next_calls >= 2, "helper runtimeDone drain", 120)
        receipt_path = Path("/tmp/granular-correlations") / f"{request_id}.helper-capture.json"
        def read_bounded_receipt():
            if not receipt_path.is_file(): return None
            size = receipt_path.stat().st_size
            if size > 512 * 1024: raise ValueError("helper receipt exceeds 512 KiB cap")
            if size <= 0: return None
            raw = receipt_path.read_bytes()
            if len(raw) != size: raise ValueError("helper receipt changed while read")
            return raw
        receipt_raw = wait_for(read_bounded_receipt, "helper capture receipt", 120)
        receipt = json.loads(receipt_raw)
        for field, expected in (("attempt_id", attempt), ("aws_request_id", request_id),
                                ("artifact_prefix", prefix)):
            if receipt.get(field) != expected: raise ValueError(f"receipt identity mismatch: {field}")
        if receipt.get("status") != "COMPLETE" or receipt.get("final_workspace_cleanup") is not True:
            raise ValueError("helper receipt is not fully complete")
        artifacts = receipt.get("artifacts")
        if not isinstance(artifacts, list) or not artifacts or len(artifacts) > 64:
            raise ValueError("helper receipt artifact list missing or over cap")
        metadata = s3_api.RequestHandlerClass.object_metadata
        worker_artifact = decoded_response.get("artifact")
        if not isinstance(worker_artifact, dict):
            raise ValueError("Runtime API response omitted worker observation artifact identity")
        observation_key = worker_artifact.get("key")
        if (not isinstance(observation_key, str) or not observation_key.startswith(prefix + "/")
                or not observation_key.endswith("/observation.json")):
            raise ValueError("worker observation artifact is outside attempt prefix or wrong type")
        observation_meta = metadata.get((request["artifact_bucket"], observation_key))
        if (observation_meta is None or observation_meta["bytes"] != worker_artifact.get("bytes")
                or observation_meta["sha256"] != worker_artifact.get("sha256")
                or observation_meta["bytes"] > 8 * 1024 * 1024):
            raise ValueError("worker observation artifact was not uploaded with its declared identity")
        observation_raw = Path(observation_meta["path"]).read_bytes()
        observation = json.loads(observation_raw)
        if request.get("mode") != "auxiliary" or request.get("auxiliary_cell_id") != "T01-sf1-m1769-n1":
            raise ValueError("T01_REQUEST_IDENTITY")
        expected_ref = json.loads(request["reference_json"])
        actual_digest = observation.get("digest")
        expected_digest = expected_ref.get("digest", {})
        validate_reference_digest(actual_digest, expected_digest)
        if actual_digest.get("rows") != 6001215 or actual_digest.get("algorithm") != "v3-typed-row-v1":
            raise ValueError("T01_REFERENCE_ROW_OR_ALGORITHM_MISMATCH")
        for field, expected in (("attempt_id", attempt), ("request_id", request_id),
                                ("campaign_id", request["campaign_id"]),
                                ("cell_id", request["cell_id"]), ("block", request["block"])):
            if observation.get(field) != expected:
                raise ValueError(f"worker observation identity mismatch: {field}")
        if observation.get("query_success") is not True or observation.get("correctness_success") is not True:
            raise ValueError("uploaded worker observation does not report successful auxiliary correctness")
        (args.output / "observation.json").write_bytes(observation_raw)
        verified_attempt_artifacts = []
        expected_puts = {}

        def verify_attempt_ref(item, role, allow_identical_reference=False):
            ref_key = item.get("key") if isinstance(item, dict) else None
            if (not isinstance(ref_key, str) or not ref_key.startswith(prefix + "/")
                    or not isinstance(item.get("bytes"), int) or item["bytes"] < 0
                    or not isinstance(item.get("sha256"), str) or len(item["sha256"]) != 64
                    or any(char not in "0123456789abcdef" for char in item["sha256"])):
                raise ValueError(f"{role} reference is outside the exact attempt prefix")
            if ref_key in expected_puts:
                if expected_puts[ref_key] != {"bytes": item["bytes"], "sha256": item["sha256"]}:
                    raise ValueError(f"conflicting attempt artifact reference: {ref_key}")
                if allow_identical_reference:
                    return
                raise ValueError(f"duplicate attempt artifact reference: {ref_key}")
            meta = metadata.get((bucket, ref_key))
            if (meta is None or meta["bytes"] != item.get("bytes")
                    or meta["sha256"] != item.get("sha256")
                    or Path(meta["path"]).stat().st_size != meta["bytes"]
                    or hash_file(Path(meta["path"])) != meta["sha256"]):
                raise ValueError(f"attempt artifact is missing or failed full SHA-256 verification: {ref_key}")
            identity = {"bytes": meta["bytes"], "sha256": meta["sha256"]}
            expected_puts[ref_key] = identity
            verified_attempt_artifacts.append({"role": role, "key": ref_key, **identity,
                                               "local_object_path": meta["path"]})

        for item in artifacts:
            verify_attempt_ref(item, "helper_trace_or_resource_artifact")
        helper_receipt_key = prefix + "/trace/helper-capture-receipt.json"
        verify_attempt_ref({"key": helper_receipt_key, "bytes": len(receipt_raw),
                            "sha256": hashlib.sha256(receipt_raw).hexdigest()},
                           "helper_capture_receipt")
        retained_key = prefix + "/trace/retained-chunks.jsonl"
        retained_meta = metadata.get((bucket, retained_key))
        if retained_meta is None:
            raise ValueError("helper receipt omitted the retained-chunks journal upload")
        if (retained_meta["bytes"] > 16 * 1024 * 1024
                or not Path(retained_meta["path"]).is_file()
                or hash_file(Path(retained_meta["path"])) != retained_meta["sha256"]):
            raise ValueError("retained-chunks journal is missing, oversized, or hash-invalid")
        retained_rows = Path(retained_meta["path"]).read_bytes().splitlines()
        if len(retained_rows) > 4096:
            raise ValueError("retained-chunks journal row count exceeds the bounded cap")
        if receipt.get("retained_chunks_complete") is not True:
            raise ValueError("helper receipt does not report complete retained chunks")
        index_key = prefix + "/trace/trace-index.json"
        index_meta = metadata.get((bucket, index_key))
        if index_meta is None or index_meta["bytes"] > MAX_PUT_OBJECT:
            raise ValueError("trace index is missing or oversized")
        index_path = Path(index_meta["path"])
        if (not index_path.is_file() or index_path.stat().st_size != index_meta["bytes"]
                or hash_file(index_path) != index_meta["sha256"]):
            raise ValueError("trace index failed full-object SHA-256 verification")
        index = json.loads(index_path.read_bytes())
        if (not isinstance(index, dict) or index.get("invocation_id") != attempt
                or index.get("complete") is not True):
            raise ValueError("trace index attempt identity or completion flag mismatch")
        chunks = index.get("chunks")
        if not isinstance(chunks, list) or len(chunks) > 4096:
            raise ValueError("trace index chunk list is missing or over cap")
        chunks_by_ordinal = {}
        for chunk in chunks:
            if not isinstance(chunk, dict):
                raise ValueError("trace index chunk row is not an object")
            ordinal, filename = chunk.get("ordinal"), chunk.get("filename")
            if (not isinstance(ordinal, int) or ordinal < 0 or ordinal in chunks_by_ordinal
                    or not isinstance(filename, str)
                    or filename != f"chunk-{ordinal:08d}.gtrace"):
                raise ValueError("trace index chunk identity is malformed or duplicated")
            chunks_by_ordinal[ordinal] = chunk
        upload_rows = index.get("sink_uploads")
        if not isinstance(upload_rows, list) or len(upload_rows) != len(chunks):
            raise ValueError("trace index sink upload rows do not cover every chunk")
        upload_ordinals = {}
        for row in upload_rows:
            if not isinstance(row, dict) or not isinstance(row.get("ordinal"), int):
                raise ValueError("trace index sink upload row is malformed")
            ordinal = row["ordinal"]
            upload_ordinals[ordinal] = upload_ordinals.get(ordinal, 0) + 1
        if set(upload_ordinals) != set(chunks_by_ordinal) or any(n != 1 for n in upload_ordinals.values()):
            raise ValueError("trace index sink upload ordinal set is inconsistent")
        acknowledgements = index.get("sink_acknowledgements")
        if not isinstance(acknowledgements, list) or len(acknowledgements) > 4096:
            raise ValueError("trace index sink acknowledgements are missing or over cap")
        acknowledged_by_ordinal = {}
        for encoded_ack in acknowledgements:
            if not isinstance(encoded_ack, str) or len(encoded_ack) > 16 * 1024:
                raise ValueError("trace index acknowledgement is malformed or oversized")
            ack = json.loads(encoded_ack)
            ack_key = ack.get("key") if isinstance(ack, dict) else None
            filename = ack_key.rsplit("/", 1)[-1] if isinstance(ack_key, str) else None
            chunk = next((row for row in chunks_by_ordinal.values()
                          if row.get("filename") == filename), None)
            if (not isinstance(ack_key, str) or chunk is None
                    or ack_key != prefix + "/trace/" + filename
                    or ack.get("bucket") != bucket
                    or ack.get("bytes") != chunk.get("bytes")
                    or ack.get("sha256") != chunk.get("sha256")):
                raise ValueError("trace chunk acknowledgement is outside the exact attempt/bucket")
            verify_attempt_ref({"key": ack_key, "bytes": ack.get("bytes"),
                                "sha256": ack.get("sha256")}, "acknowledged_trace_chunk")
            ordinal = chunk["ordinal"]
            if ordinal in acknowledged_by_ordinal:
                raise ValueError("trace index has duplicate acknowledgements for one chunk")
            acknowledged_by_ordinal[ordinal] = ack_key
        retained_by_ordinal = {}
        for raw_row in retained_rows:
            if not raw_row or len(raw_row) > 16 * 1024:
                raise ValueError("retained-chunks journal contains an empty or oversized row")
            row = json.loads(raw_row)
            if not isinstance(row, dict):
                raise ValueError("retained-chunks journal row is not an object")
            ordinal = row.get("ordinal")
            chunk = chunks_by_ordinal.get(ordinal)
            if (chunk is None or ordinal in retained_by_ordinal
                    or row.get("expected_bytes") != chunk.get("bytes")
                    or row.get("expected_sha256") != chunk.get("sha256")):
                raise ValueError("retained-chunks journal row does not match one unique trace index chunk")
            chunk_key = row.get("key") if isinstance(row, dict) else None
            if (row.get("outcome") not in ("RETAINED_UPLOAD", "ORIGINAL_ACKNOWLEDGED")
                    or row.get("matches_index") is not True
                    or not isinstance(chunk_key, str)
                    or not chunk_key.startswith(prefix + "/trace/")):
                raise ValueError("retained-chunks row is not a successful indexed attempt reference")
            if row.get("outcome") == "ORIGINAL_ACKNOWLEDGED":
                expected_key = prefix + "/trace/" + chunk["filename"]
                if (chunk_key != expected_key or acknowledged_by_ordinal.get(ordinal) != expected_key
                        or row.get("bytes") != chunk.get("bytes")
                        or row.get("sha256") != chunk.get("sha256")):
                    raise ValueError("original retained row does not match the acknowledged trace chunk")
            else:
                expected_key = (f"{prefix}/trace/retained-chunks/{ordinal:08d}-"
                                f"{chunk.get('sha256')}.gtrace")
                if (chunk_key != expected_key or row.get("bytes") != chunk.get("bytes")
                        or row.get("sha256") != chunk.get("sha256")):
                    raise ValueError("retained copy key or identity differs from its indexed chunk")
            verify_attempt_ref({"key": chunk_key, "bytes": row.get("bytes"),
                                "sha256": row.get("sha256")}, "retained_trace_chunk",
                               allow_identical_reference=(row.get("outcome") == "ORIGINAL_ACKNOWLEDGED"))
            retained_by_ordinal[ordinal] = row
        if set(retained_by_ordinal) != set(chunks_by_ordinal):
            raise ValueError("retained-chunks journal does not account for every indexed chunk")
        verify_attempt_ref(worker_artifact, "worker_observation")
        worker_artifacts = observation.get("artifacts")
        if not isinstance(worker_artifacts, list) or len(worker_artifacts) > 64:
            raise ValueError("worker observation artifact list missing or over cap")
        for item in worker_artifacts:
            verify_attempt_ref(item, "worker_sidecar_artifact")
        completion_artifact = decoded_response.get("application_completion_artifact")
        if completion_artifact not in (None, {}):
            verify_attempt_ref(completion_artifact, "application_completion_artifact")
        pre_collection = observation.get("pre_collection_artifact")
        if not isinstance(pre_collection, dict):
            raise ValueError("worker observation omitted its pre-collection artifact receipt")
        if pre_collection.get("key") != prefix + "/pre-collection.json":
            raise ValueError("pre-collection artifact key is not the exact request attempt object")
        verify_attempt_ref(pre_collection, "worker_pre_collection")

        transcript["helper_receipt"] = {"path": str(receipt_path), "bytes": len(receipt_raw),
                                        "sha256": hashlib.sha256(receipt_raw).hexdigest(),
                                        "status": receipt["status"],
                                        "trace_complete": receipt.get("trace_complete"),
                                        "resources_complete": receipt.get("resources_complete"),
                                        "archive_complete": receipt.get("archive_complete"),
                                        "final_workspace_cleanup": receipt.get("final_workspace_cleanup")}
        (args.output / "helper-capture-receipt.json").write_bytes(receipt_raw)
        (args.output / "telemetry-envelope.json").write_bytes(raw_batch)
        extension_state.event_queue.put({"eventType": "SHUTDOWN",
                                         "deadlineMs": int(time.time() * 1000) + 15_000})
        try: extension.wait(timeout=30)
        except subprocess.TimeoutExpired: extension.terminate(); extension.wait(timeout=5)
        if worker_process.poll() is None: worker_process.terminate()
        try: worker_process.wait(timeout=5)
        except subprocess.TimeoutExpired: worker_process.kill(); worker_process.wait(timeout=5)
        runtime_state.worker_terminated.set()
        # Both producers have exited. This is the closed set of successful PUTs,
        # including any terminal status upload triggered by SHUTDOWN.
        environment = verify_helper_environment_artifacts(
            metadata, s3_events, bucket, request["campaign_id"], prefix, request_id,
            batch, args.output)
        if environment["platform_key"] in expected_puts:
            raise ValueError("platform record duplicates another attempt artifact key")
        expected_puts[environment["platform_key"]] = environment["platform_identity"]
        verified_attempt_artifacts.append({"role": "correlated_helper_platform_record",
                                           "key": environment["platform_key"],
                                           **environment["platform_identity"],
                                           "local_object_path": metadata[(bucket, environment["platform_key"])]["path"]})
        all_expected_keys = set(expected_puts) | environment["environment_keys"]
        validate_successful_put_set(s3_events, expected_puts | {
            row["key"]: {"bytes": row["bytes"], "sha256": row["sha256"]}
            for row in environment["environment_evidence"]
        }, bucket, prefix, environment["environment_keys"])
        if len(all_expected_keys) != len(expected_puts) + len(environment["environment_keys"]):
            raise ValueError("attempt and helper environment artifact sets overlap")
        verified = {"status": "ALL_SUCCESSFUL_PUTS_EXACTLY_MATCH_VERIFIED_ARTIFACTS",
                    "attempt_prefix": prefix, "attempt_artifacts": verified_attempt_artifacts,
                    "helper_environment_keys": sorted(environment["environment_keys"]),
                    "successful_put_count": len(expected_puts) + len(environment["environment_keys"])}
        (args.output / "verified-s3-artifacts.json").write_text(
            json.dumps(verified, indent=2, sort_keys=True) + "\n")
        transcript["verified_artifact_count"] = len(verified_attempt_artifacts)
        transcript["verified_successful_put_count"] = verified["successful_put_count"]
        transcript["helper_environment_id"] = environment["environment_id"]
        transcript["worker_exit_code_after_response"] = worker_process.returncode
        transcript["extension_exit_code"] = extension.returncode
        transcript["s3_events"] = s3_events
        for event in s3_events:
            if event.get("method") == "PUT" and event.get("path"):
                path = Path(event["path"])
                if not path.is_file() or path.stat().st_size != event["bytes"] or hash_file(path) != event["sha256"]:
                    raise ValueError(f"S3 uploaded object verification failed: {event.get('key')}")
        transcript["status"] = "SUCCEEDED"
    except Exception as error:
        transcript["status"] = "FAILED"
        transcript["error"] = {"type": type(error).__name__, "message": str(error)[:2048]}
        if worker_process is not None and worker_process.poll() is None:
            worker_process.kill(); worker_process.wait(timeout=5)
        if runtime_state is not None:
            runtime_state.worker_terminated.set()
        if extension is not None and extension.poll() is None:
            extension.kill(); extension.wait(timeout=5)
        transcript["s3_events"] = s3_events
        raise
    finally:
        if runtime_state is not None and (worker_process is None or worker_process.poll() is not None):
            runtime_state.worker_terminated.set()
        for server, thread in ((lambda_api, lambda_thread), (s3_api, s3_thread)):
            server.shutdown(); server.server_close(); thread.join(timeout=3)
        (args.output / "fixture-status.json").write_text(json.dumps(transcript, indent=2, sort_keys=True) + "\n")
        (args.output / "s3-events.json").write_text(json.dumps(s3_events, indent=2, sort_keys=True) + "\n")
        (args.output / "telemetry-events.json").write_text(json.dumps(telemetry_events, indent=2, sort_keys=True) + "\n")


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        output_arg = next((sys.argv[i + 1] for i, value in enumerate(sys.argv[:-1])
                           if value == "--output"), None)
        if output_arg:
            output = Path(output_arg)
            if output.is_dir() and not output.is_symlink():
                status_path = output / "fixture-status.json"
                previous = {}
                try:
                    if status_path.is_file() and status_path.stat().st_size <= 1024 * 1024:
                        previous = json.loads(status_path.read_text())
                except Exception:
                    previous = {"prior_status_record": "unreadable_or_invalid"}
                previous.update({"status": "FAILED", "error": {"type": type(error).__name__,
                                 "message": str(error)[:2048], "stage": "container_fixture"}})
                status_path.write_text(json.dumps(previous, indent=2, sort_keys=True) + "\n")
        raise
