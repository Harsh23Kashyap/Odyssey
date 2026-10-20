#!/usr/bin/env python3
"""In-container actual bootstrap + helper protocol fixture (not yet executed)."""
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
        self.post_response_poll = threading.Event()
        self.release_post_response_poll = threading.Event()
        self.worker_terminated = threading.Event()
        self.post_response_poll_closed = threading.Event()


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
                state.post_response_poll.set()
                if not state.release_post_response_poll.wait(300):
                    response(self, 504, b"fixture timed out waiting for controlled worker termination"); return
                if not state.worker_terminated.is_set():
                    response(self, 500, b"post-response poll released before worker termination"); return
                # The worker has been explicitly stopped after a successful response.
                # Close the long-poll socket without inventing another Runtime API response.
                state.post_response_poll_closed.set()
                self.close_connection = True
                try: self.connection.shutdown(socket.SHUT_RDWR)
                except OSError: pass
                self.connection.close()
                return
            body = json.dumps(state.request, separators=(",", ":")).encode()
            state.request_headers = {
                "request_id": state.request_id,
                "deadline_ms": int(time.time() * 1000) + 240_000,
                "invoked_function_arn": "arn:aws:lambda:us-west-1:000000000000:function:fixture-worker",
                "trace_id": "Root=1-65a00000-0123456789abcdef01234567;Parent=0123456789abcdef;Sampled=1",
            }
            state.sent.set()
            response(self, 200, body, (("Content-Type", "application/json"),
                                       ("Lambda-Runtime-Aws-Request-Id", state.request_id),
                                       ("Lambda-Runtime-Deadline-Ms", str(state.request_headers["deadline_ms"])),
                                       ("Lambda-Runtime-Invoked-Function-Arn", state.request_headers["invoked_function_arn"]),
                                       ("Lambda-Runtime-Trace-Id", state.request_headers["trace_id"])))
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


def runtime_config_from_env(env):
    """Mirror the pinned Config::from_env required and optional fields."""
    return {
        "function_name": env["AWS_LAMBDA_FUNCTION_NAME"],
        "memory": int(env["AWS_LAMBDA_FUNCTION_MEMORY_SIZE"]),
        "version": env["AWS_LAMBDA_FUNCTION_VERSION"],
        "log_stream": env.get("AWS_LAMBDA_LOG_STREAM_NAME", ""),
        "log_group": env.get("AWS_LAMBDA_LOG_GROUP_NAME", ""),
    }


def validate_pinned_runtime_source_contract():
    contract_path = FIXTURE_ROOT / "runtime-contract-receipt.json"
    contract = json.loads(contract_path.read_text())
    lib = SOURCE_ROOT / "vendor/lambda_runtime-0.14.4/src/lib.rs"
    types = SOURCE_ROOT / "vendor/lambda_runtime-0.14.4/src/types.rs"
    for rel, source in (("vendor/lambda_runtime-0.14.4/src/lib.rs", lib),
                        ("vendor/lambda_runtime-0.14.4/src/types.rs", types)):
        expected = contract["sources"][rel]
        if source.stat().st_size != expected["bytes"] or hash_file(source) != expected["sha256"]:
            raise ValueError("mounted Lambda runtime sources differ from the pinned runtime contract")
    return contract


def validate_optional_mobile_context_payloads(contract, client_payload, cognito_payload):
    """Check source-derived required fields; ordinary Invoke never needs these optional payloads."""
    client_fields = contract["optional_mobile_context_schema"]["client_required_fields"]
    cognito_fields = contract["optional_mobile_context_schema"]["cognito_required_fields"]
    client = client_payload.get("client", {})
    if not isinstance(client, dict) or any(not isinstance(client.get(key), str) for key in client_fields):
        raise ValueError("ClientApplication is missing a required string field")
    if not isinstance(client_payload.get("custom", {}), dict) or not all(
            isinstance(k, str) and isinstance(v, str) for k, v in client_payload.get("custom", {}).items()):
        raise ValueError("ClientContext.custom must be a string map")
    if not isinstance(client_payload.get("environment", {}), dict) or not all(
            isinstance(k, str) and isinstance(v, str) for k, v in client_payload.get("environment", {}).items()):
        raise ValueError("ClientContext.environment must be a string map")
    if not isinstance(cognito_payload, dict) or any(
            not isinstance(cognito_payload.get(key), str) for key in cognito_fields):
        raise ValueError("CognitoIdentity is missing a required string field")
    return True


def runtime_config_contract_self_test():
    contract = validate_pinned_runtime_source_contract()
    valid = {"AWS_LAMBDA_FUNCTION_NAME": "fixture-worker",
             "AWS_LAMBDA_FUNCTION_MEMORY_SIZE": "1769",
             "AWS_LAMBDA_FUNCTION_VERSION": "$LATEST",
             "AWS_LAMBDA_LOG_STREAM_NAME": "fixture-stream",
             "AWS_LAMBDA_LOG_GROUP_NAME": "/aws/lambda/fixture-worker"}
    parsed = runtime_config_from_env(valid)
    assert parsed == {"function_name": "fixture-worker", "memory": 1769,
                      "version": "$LATEST", "log_stream": "fixture-stream",
                      "log_group": "/aws/lambda/fixture-worker"}
    defaults = runtime_config_from_env({key: valid[key] for key in contract["environment"]["required"]})
    assert defaults["log_stream"] == defaults["log_group"] == ""
    for name in contract["environment"]["required"]:
        missing = dict(valid); missing.pop(name)
        try:
            runtime_config_from_env(missing)
        except (KeyError, ValueError):
            pass
        else:
            raise AssertionError(f"required Lambda env accepted missing key: {name}")
    bad_memory = dict(valid); bad_memory["AWS_LAMBDA_FUNCTION_MEMORY_SIZE"] = "not-an-int"
    try:
        runtime_config_from_env(bad_memory)
    except ValueError:
        pass
    else:
        raise AssertionError("invalid Lambda memory configuration accepted")
    # Exercise optional AWS Mobile SDK payloads independently of ordinary Invoke.
    client_fields = contract["optional_mobile_context_schema"]["client_required_fields"]
    cognito_fields = contract["optional_mobile_context_schema"]["cognito_required_fields"]
    valid_client_app = {name: "fixture-" + name for name in client_fields}
    valid_client = {"client": valid_client_app, "custom": {"fixture": "true"}, "environment": {}}
    valid_cognito = {"identityId": "fixture-identity", "identityPoolId": "fixture-pool"}
    assert validate_optional_mobile_context_payloads(contract, valid_client, valid_cognito)
    for missing in client_fields:
        malformed = {**valid_client, "client": dict(valid_client_app)}
        malformed["client"].pop(missing)
        try:
            validate_optional_mobile_context_payloads(contract, malformed, valid_cognito)
        except ValueError:
            pass
        else:
            raise AssertionError(f"missing ClientApplication field accepted: {missing}")
    for missing in cognito_fields:
        malformed = dict(valid_cognito); malformed.pop(missing)
        try:
            validate_optional_mobile_context_payloads(contract, valid_client, malformed)
        except ValueError:
            pass
        else:
            raise AssertionError(f"missing CognitoIdentity field accepted: {missing}")
    assert validate_optional_mobile_context_payloads(contract, {"client": valid_client_app}, valid_cognito)
    return contract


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


def s3_handler(input_path, allowed_bucket, allowed_key, objects_dir, events,
               expected_input_bytes=231669547,
               expected_input_sha256="fb17456ab8b1da1c2c6563f72b7253fac9aa9a5de226bd79b41a2c5fe782c151",
               total_put_bytes_cap=MAX_TOTAL_PUT_BYTES):
    objects_dir.mkdir(parents=True, exist_ok=True)
    lock = threading.Lock()
    object_metadata = {}
    counter = 0
    stored_bytes = 0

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
                                ("x-amz-version-id", "fixture-object-v1")))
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
                self.send_header("x-amz-version-id", "fixture-sf1-lineitem-v1")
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
            self.send_header("x-amz-version-id", "fixture-object-v1")
            self.send_header("Connection", "close")
            self.end_headers(); self.close_connection = True
            events.append({"method": "HEAD", "bucket": bucket, "key": key, "status": 200,
                           "bytes": metadata["bytes"], "sha256": metadata["sha256"]})
        def do_PUT(self):
            nonlocal counter, stored_bytes
            bucket, key = self.identity_from_path()
            if bucket != allowed_bucket or not key.startswith("campaigns/lambda-granular-v3-capture-r10/"):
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
                self.send_header("x-amz-version-id", "fixture-object-v1")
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
    args = parser.parse_args()
    if args.self_test:
        runtime_contract = runtime_config_contract_self_test()
        assert_helper_listener_port_unbound()
        from urllib.error import HTTPError
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            input_file = root / "input.bin"
            input_file.write_bytes(b"small-input-stream-check")
            events = []
            server, thread = start_server(s3_handler(
                input_file, "bucket", "inputs/allowed.bin", root / "out", events,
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
                put = Request(f"http://127.0.0.1:{server.server_port}/bucket/campaigns/lambda-granular-v3-capture-r10/test.bin",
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
                    f"http://127.0.0.1:{server.server_port}/bucket/campaigns/lambda-granular-v3-capture-r10/chunked.bin",
                    data=aws_chunked, method="PUT",
                    headers={"Content-Length": str(len(aws_chunked)),
                             "Content-Encoding": "aws-chunked",
                             "If-None-Match": "*", "x-amz-meta-sha256": encoded_sha})
                with build_opener(ProxyHandler({})).open(chunked_put, timeout=3) as response:
                    assert response.status == 200
                assert len(server.RequestHandlerClass.object_metadata) == 2
                assert any(value["sha256"] == encoded_sha
                           for value in server.RequestHandlerClass.object_metadata.values())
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
                for header in ("Lambda-Runtime-Deadline-Ms", "Lambda-Runtime-Invoked-Function-Arn",
                               "Lambda-Runtime-Trace-Id"):
                    assert header in reply.headers, f"pinned runtime header absent: {header}"
                for header in ("Lambda-Runtime-Client-Context", "Lambda-Runtime-Cognito-Identity"):
                    assert header not in reply.headers, f"ordinary Invoke must omit optional mobile header: {header}"
            runtime_response = Request(root + "/2018-06-01/runtime/invocation/fixture-runtime-id/response",
                                       data=b'{"query_success":true}', method="POST")
            with http.open(runtime_response, timeout=3) as reply: assert reply.status == 202
            assert runtime_state.response_bytes == b'{"query_success":true}'
            second_poll_errors = []
            def issue_second_poll():
                try: http.open(root + "/2018-06-01/runtime/invocation/next", timeout=5)
                except Exception as error: second_poll_errors.append(type(error).__name__)
            second_poll_thread = threading.Thread(target=issue_second_poll, daemon=True)
            second_poll_thread.start()
            assert runtime_state.post_response_poll.wait(2), "second next poll did not begin"
            time.sleep(0.1)
            assert second_poll_thread.is_alive(), "second next poll did not remain pending"
            assert not second_poll_errors, "second next poll completed before worker termination"
            runtime_state.worker_terminated.set()
            runtime_state.release_post_response_poll.set()
            second_poll_thread.join(timeout=2)
            assert not second_poll_thread.is_alive() and runtime_state.post_response_poll_closed.is_set()
            assert second_poll_errors, "second next poll received a fabricated Runtime API response"
        finally:
            runtime_state.worker_terminated.set(); runtime_state.release_post_response_poll.set()
            server.shutdown(); server.server_close(); thread.join(timeout=2)
        print(json.dumps({"mock_s3_route_tests": 4, "combined_runtime_extension_routes": 4,
                          "helper_event_route_tests": 2, "helper_listener_port_prebound": False,
                          "helper_event_post_path": "/", "put_storage": "disk-backed",
                          "worker_started": False,
                          "lambda_runtime_config": "required-and-optional-env-tested",
                          "lambda_runtime_next_headers_sent": len(runtime_contract["ordinary_invoke_headers_sent"]),
                          "optional_mobile_schema_fields_checked": 7,
                          "second_next_poll": "pending_until_controlled_worker_stop_no_fake_http_response"}))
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
    if (request["mode"] != "capture_only" or len(request["inputs"]) != 1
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
    tls_dir = Path("/tmp/full-bootstrap-fixture"); tls_dir.mkdir(parents=True, exist_ok=True)
    cert, private_key = tls_dir / "cert.pem", tls_dir / "key.pem"
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
                    "-subj", "/CN=127.0.0.1", "-addext", "subjectAltName=IP:127.0.0.1,DNS:localhost",
                    "-addext", "basicConstraints=critical,CA:FALSE", "-addext", "extendedKeyUsage=serverAuth",
                    "-keyout", str(private_key), "-out", str(cert)], check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=20)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); context.load_cert_chain(cert, private_key)

    extension_state = base.RuntimeState()
    runtime_state = OneInvocationRuntimeState(request, request_id)
    lambda_api, lambda_thread = start_server(combined_lambda_api_handler(extension_state, runtime_state))
    telemetry_batches, telemetry_events = [], []
    helper_events_url = helper_listener_url()
    s3_events = []
    s3_api, s3_thread = start_server(s3_handler(args.input, bucket, key, args.output, s3_events,
                                                total_put_bytes_cap=output_cap), context)
    (Path("/tmp/granular-correlations")).mkdir(parents=True, exist_ok=True)
    (Path("/tmp/granular-correlations") / f"{request_id}.json").write_text(json.dumps({"artifact_prefix": prefix}))

    child_env = {k: v for k, v in os.environ.items()
                 if not k.startswith(("AWS_", "TELEMETRY_"))
                 and k.upper() not in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY")}
    child_env.update({"AWS_LAMBDA_RUNTIME_API": f"127.0.0.1:{lambda_api.server_port}",
                      "AWS_LAMBDA_FUNCTION_MEMORY_SIZE": str(request["spec"]["memory_mb"]),
                      "AWS_LAMBDA_FUNCTION_NAME": "fixture-worker",
                      "AWS_LAMBDA_FUNCTION_VERSION": "$LATEST",
                      "AWS_LAMBDA_LOG_STREAM_NAME": "fixture-log-stream",
                      "AWS_LAMBDA_LOG_GROUP_NAME": "/aws/lambda/fixture-worker",
                      "BUILD_ID": request["expected_identities"]["build"],
                      "TELEMETRY_BUILD_ID": request["expected_identities"]["telemetry"],
                      "CONFIG_ID": request["expected_identities"]["config"],
                      "DATA_ID": request["expected_identities"]["data"],
                      "CAMPAIGN_ID": request["campaign_id"], "CAMPAIGN_BUCKET": bucket,
                      "AWS_ENDPOINT_URL_S3": f"https://127.0.0.1:{s3_api.server_port}",
                      "AWS_ACCESS_KEY_ID": "fixture-access-key", "AWS_SECRET_ACCESS_KEY": "fixture-secret-key",
                      "AWS_REGION": "us-west-1", "AWS_EC2_METADATA_DISABLED": "true",
                      "AWS_CONFIG_FILE": "/dev/null", "AWS_SHARED_CREDENTIALS_FILE": "/dev/null",
                      "SSL_CERT_FILE": str(cert), "NO_PROXY": "127.0.0.1,localhost,sandbox.localdomain",
                      "no_proxy": "127.0.0.1,localhost,sandbox.localdomain",
                      "MALLOC_ARENA_MAX": "1"})

    transcript["lambda_runtime_config"] = runtime_config_from_env(child_env)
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
            raise ValueError("actual bootstrap did not report correct Q6 results")
        transcript["runtime_response"] = {**runtime_state.status,
                                           "path": runtime_state.response_path,
                                           "query_success": decoded_response.get("query_success"),
                                           "correctness_success": decoded_response.get("correctness_success"),
                                           "body_path": str(args.output / "runtime-response.json")}
        (args.output / "runtime-response.json").write_bytes(runtime_state.response_bytes)
        # platform.report follows the exact runtimeDone for this invocation.
        batch = [{"type": "platform.runtimeDone", "record": {"requestId": request_id}},
                 {"type": "platform.report", "record": {"requestId": request_id}}]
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
        for field, expected in (("attempt_id", attempt), ("request_id", request_id),
                                ("campaign_id", request["campaign_id"]),
                                ("cell_id", request["cell_id"]), ("block", request["block"])):
            if observation.get(field) != expected:
                raise ValueError(f"worker observation identity mismatch: {field}")
        if observation.get("query_success") is not True or observation.get("correctness_success") is not True:
            raise ValueError("uploaded worker observation does not report successful Q6 correctness")
        (args.output / "observation.json").write_bytes(observation_raw)
        verified_artifacts = []
        for item in artifacts:
            key = item.get("key") if isinstance(item, dict) else None
            if not isinstance(key, str) or not key.startswith(prefix + "/"):
                raise ValueError("helper receipt contains an out-of-prefix artifact")
            meta = metadata.get((bucket, key))
            if meta is None or meta["bytes"] != item.get("bytes") or meta["sha256"] != item.get("sha256"):
                raise ValueError(f"helper receipt does not match uploaded S3 object: {key}")
            if hash_file(Path(meta["path"])) != meta["sha256"]:
                raise ValueError(f"uploaded S3 object hash mismatch: {key}")
            verified_artifacts.append({"key": key, "bytes": meta["bytes"], "sha256": meta["sha256"],
                                       "local_object_path": meta["path"]})
        (args.output / "verified-s3-artifacts.json").write_text(
            json.dumps(verified_artifacts, indent=2, sort_keys=True) + "\n")
        transcript["helper_receipt"] = {"path": str(receipt_path), "bytes": len(receipt_raw),
                                        "sha256": hashlib.sha256(receipt_raw).hexdigest(),
                                        "status": receipt["status"],
                                        "trace_complete": receipt.get("trace_complete"),
                                        "resources_complete": receipt.get("resources_complete"),
                                        "archive_complete": receipt.get("archive_complete"),
                                        "final_workspace_cleanup": receipt.get("final_workspace_cleanup")}
        transcript["verified_artifact_count"] = len(verified_artifacts)
        (args.output / "helper-capture-receipt.json").write_bytes(receipt_raw)
        (args.output / "telemetry-envelope.json").write_bytes(raw_batch)
        def worker_waiting_for_next_invocation():
            if worker_process.poll() is not None:
                raise RuntimeError(f"bootstrap exited before fixture-controlled termination: {worker_process.returncode}")
            return runtime_state.post_response_poll.is_set()
        wait_for(worker_waiting_for_next_invocation, "post-response Runtime API long poll", 15)
        time.sleep(0.25)
        if worker_process.poll() is not None:
            raise RuntimeError(f"bootstrap exited or panicked before fixture-controlled termination: {worker_process.returncode}")
        transcript["post_response_worker_alive_before_controlled_stop"] = True
        transcript["worker_termination"] = {"mode": "CONTROLLED_SIGTERM_AFTER_SUCCESSFUL_RESPONSE_AND_HELPER_RECEIPT",
                                              "trigger": "fixture verified response, helper receipt, and second long poll",
                                              "unexpected_early_exit": False}
        worker_process.terminate()
        try: worker_process.wait(timeout=5)
        except subprocess.TimeoutExpired: worker_process.kill(); worker_process.wait(timeout=5)
        runtime_state.worker_terminated.set()
        runtime_state.release_post_response_poll.set()
        if worker_process.returncode != -signal.SIGTERM:
            raise RuntimeError(f"worker did not exit via expected controlled SIGTERM: {worker_process.returncode}")
        transcript["worker_exit_code_after_response"] = worker_process.returncode
        worker_err = worker_log.read_bytes() if worker_log.exists() else b""
        if b"panicked at" in worker_err or b"thread 'main' panicked" in worker_err:
            raise RuntimeError("worker stderr contains a panic before controlled termination")
        transcript["worker_panic_marker_absent"] = True
        wait_for(lambda: runtime_state.post_response_poll_closed.is_set(), "closed post-response long-poll socket", 5)
        transcript["second_next_poll"] = {"pending_until_controlled_stop": True,
                                           "fixture_sent_second_invoke_response": False,
                                           "socket_closed_after_worker_stop": True}
        extension_state.event_queue.put({"eventType": "SHUTDOWN",
                                         "deadlineMs": int(time.time() * 1000) + 15_000})
        try: extension.wait(timeout=30)
        except subprocess.TimeoutExpired: extension.terminate(); extension.wait(timeout=5)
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
        runtime_state.worker_terminated.set()
        runtime_state.release_post_response_poll.set()
        if extension is not None and extension.poll() is None:
            extension.kill(); extension.wait(timeout=5)
        transcript["s3_events"] = s3_events
        raise
    finally:
        runtime_state.worker_terminated.set()
        runtime_state.release_post_response_poll.set()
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
