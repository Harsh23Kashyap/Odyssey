"""Run the standalone exporter against bounded local Runtime, Telemetry, and S3 fakes.

This is exporter-process feasibility evidence only. Worker files are synthetic
transport payloads; they are not valid query trace records.
"""
import argparse
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import itertools
import json
import os
from pathlib import Path
import platform
import re
import socket
import ssl
import subprocess
import tempfile
import threading
import time
from urllib.parse import unquote, urlsplit
from telemetry_memory_fixture import decode_body as decode_aws_chunked

MAX_HTTP_BODY = 64 * 1024 * 1024
MAX_TELEMETRY_BODY = 256 * 1024
MAX_IPC_FRAME = 16 * 1024
MAX_S3_OBJECTS = 64
MAX_S3_TOTAL_BYTES = 64 * 1024 * 1024
MAX_WORKER_PAYLOAD = 8 * 1024 * 1024
PROCESS_AS_CAP_BYTES = 40 * 1024 * 1024
RUST_ALLOCATOR_CAP_BYTES = 31 * 1024 * 1024
CAMPAIGN = "fixture-campaign"
BUCKET = "fixture-bucket"
ATTEMPT = "fixture-attempt-1"


def read_body(handler, cap=MAX_HTTP_BODY):
    raw = handler.headers.get("Content-Length")
    if raw is None:
        raise ValueError("Content-Length required")
    length = int(raw)
    if length < 0 or length > cap:
        raise ValueError("request body exceeds fixture cap")
    body = handler.rfile.read(length)
    if len(body) != length:
        raise ValueError("truncated request body")
    return body


def parse_ipc_frame(data):
    if len(data) < 4:
        raise ValueError("short IPC frame header")
    length = int.from_bytes(data[:4], "big")
    if not 0 < length <= MAX_IPC_FRAME or len(data) != length + 4:
        raise ValueError("invalid IPC frame length")
    return json.loads(data[4:])


def validate_registration(headers, value):
    return headers.get("Lambda-Extension-Name") == "granular-telemetry" \
        and headers.get("Content-Type", "").lower() == "application/json" \
        and value == {"events": ["INVOKE", "SHUTDOWN"]}


def validate_subscription(headers, value):
    expected = {"schemaVersion": "2025-01-29", "types": ["platform"],
                "buffering": {"maxItems": 1000, "maxBytes": 262144, "timeoutMs": 1000},
                "destination": {"protocol": "HTTP", "URI": "http://sandbox.localdomain:4243"}}
    return headers.get("Lambda-Extension-Identifier") == "fixture-extension-id" \
        and headers.get("Content-Type", "").lower() == "application/json" and value == expected


def conditional_identity_matches(metadata, if_match, version_id):
    return metadata is not None and (if_match is None or if_match == metadata["etag"]) \
        and (version_id is None or version_id == "fixture-v1")


def validate_immutable_put(headers, body):
    return headers.get("If-None-Match") == "*" \
        and headers.get("x-amz-meta-sha256") == hashlib.sha256(body).hexdigest()


def frame_ipc_message(value):
    payload = json.dumps(value, separators=(",", ":")).encode()
    if not payload or len(payload) > MAX_IPC_FRAME:
        raise ValueError("IPC message exceeds fixture frame cap")
    return len(payload).to_bytes(4, "big") + payload


def evidence_complete(evidence):
    required = {"register", "subscribe", "invoke", "shutdown"}
    if evidence.get("exit_code") != 0 or not required.issubset(set(evidence.get("runtime_events", []))):
        return False
    if not evidence.get("telemetry_ack") or not evidence.get("runtime_drain_observed"):
        return False
    if set(evidence.get("worker_acks", [])) != {"artifact", "chunk"}:
        return False
    keys = evidence.get("uploaded_keys", [])
    if not any("/platform-raw/" in key for key in keys):
        return False
    if not any("/platform/" in key for key in keys):
        return False
    if not any("/platform-status/" in key for key in keys):
        return False
    if not any(key.endswith("fixture-artifact.bin") for key in keys):
        return False
    if not any(key.endswith("chunk-00000000.gtrace") for key in keys):
        return False
    status = evidence.get("final_status") or {}
    rlimit = evidence.get("rlimit_readback") or {}
    launcher = evidence.get("launcher_rlimit") or {}
    allocator = evidence.get("allocator_snapshots") or []
    if launcher.get("requested_bytes") != PROCESS_AS_CAP_BYTES \
            or not 0 < launcher.get("effective_bytes", 0) <= PROCESS_AS_CAP_BYTES \
            or not 0 < launcher.get("hard_bytes", 0) <= PROCESS_AS_CAP_BYTES \
            or launcher.get("vm_size_before_bytes", 0) >= launcher.get("effective_bytes", 0):
        return False
    if {item.get("boundary") for item in allocator} != {"startup", "shutdown"} \
            or any(item.get("denied_allocations") != 0
                   or item.get("high_water_bytes", 0) > item.get("cap_bytes", 0)
                   or item.get("cap_bytes") != RUST_ALLOCATOR_CAP_BYTES for item in allocator):
        return False
    if status.get("pending_bytes") != 0 or status.get("accepted_batches", 0) <= 0 \
            or status.get("accepted_batches") != status.get("exported_batches"):
        return False
    if any(status.get(field) != 0 for field in (
            "status_write_errors", "remote_status_errors", "malformed_batches",
            "aws_drop_notifications", "unjoined_events")):
        return False
    if "fixture-req-1" not in status.get("runtime_done_archived_requests", []):
        return False
    objects = {item.get("key"): item for item in evidence.get("uploaded_objects", [])}
    expected = expected_worker_payloads(evidence.get("payload_bytes_per_worker_object", 58))
    replies = evidence.get("worker_replies") or {}
    for kind, (key, payload) in expected.items():
        event = objects.get(key)
        reply = replies.get(kind) or {}
        try:
            reference = json.loads(reply.get("reference") or "null")
        except json.JSONDecodeError:
            return False
        digest = hashlib.sha256(payload).hexdigest()
        if not reply.get("ok") or event is None or event.get("sha256") != digest \
                or event.get("bytes") != len(payload) or not event.get("body_present") \
                or not event.get("body_sha256_verified") \
                or reference.get("key") != key or reference.get("sha256") != digest \
                or reference.get("bytes") != len(payload):
            return False
    return bool(status.get("shutdown_flush_complete")) and status.get("pending_files") == 0 \
        and status.get("orphan_files") == 0 and status.get("export_errors") == 0 \
        and status.get("receive_errors") == 0 and status.get("invocation_drain_failures") == 0 \
        and rlimit.get("requested_bytes") == PROCESS_AS_CAP_BYTES \
        and 0 < rlimit.get("readback_bytes", 0) <= PROCESS_AS_CAP_BYTES \
        and 0 < rlimit.get("hard_bytes", 0) <= PROCESS_AS_CAP_BYTES \
        and rlimit.get("effective_bytes") == rlimit.get("readback_bytes") \
        and rlimit.get("readback_bytes", 0) >= rlimit.get("process_vm_size_bytes", 1)


def parse_rlimit_readback(stderr):
    pattern = re.compile(rb"GRANULAR_TELEMETRY_RLIMIT_AS scope=external_exporter_only requested_bytes=(\d+) effective_bytes=(\d+) readback_bytes=(\d+) hard_bytes=(\d+) process_vm_size_bytes=(\d+)")
    matches = pattern.findall(stderr)
    if len(matches) != 1:
        return None
    labels = ("requested_bytes", "effective_bytes", "readback_bytes", "hard_bytes", "process_vm_size_bytes")
    return dict(zip(labels, (int(value) for value in matches[0])))


def parse_launcher_rlimit(stderr):
    pattern = re.compile(rb"GRANULAR_TELEMETRY_LAUNCHER_RLIMIT_AS requested_bytes=(\d+) effective_bytes=(\d+) hard_bytes=(\d+) vm_size_before_bytes=(\d+)")
    matches = pattern.findall(stderr)
    if len(matches) != 1:
        return None
    labels = ("requested_bytes", "effective_bytes", "hard_bytes", "vm_size_before_bytes")
    return dict(zip(labels, (int(value) for value in matches[0])))


def parse_allocator_snapshots(stderr):
    pattern = re.compile(rb"GRANULAR_TELEMETRY_RUST_ALLOCATOR boundary=(\S+) cap_bytes=(\d+) live_bytes=(\d+) high_water_bytes=(\d+) denied_allocations=(\d+)")
    names = ("boundary", "cap_bytes", "live_bytes", "high_water_bytes", "denied_allocations")
    result = []
    for match in pattern.findall(stderr):
        result.append(dict(zip(names, (match[0].decode("ascii"), *(int(value) for value in match[1:])))))
    return result


def synthetic_payload(prefix, size):
    if size < 58 or size > MAX_WORKER_PAYLOAD:
        raise ValueError("worker payload size must be 58..8 MiB")
    marker = prefix + b"\nSYNTHETIC_FIXTURE_NOT_QUERY_TRACE\n"
    return marker + bytes(size - len(marker))


def expected_worker_payloads(size=58):
    artifact = synthetic_payload(b"ARTIFACT", size)
    chunk = synthetic_payload(b"CHUNK", size)
    return {
        "artifact": (f"campaigns/{CAMPAIGN}/fixture/fixture-artifact.bin", artifact),
        "chunk": (f"campaigns/{CAMPAIGN}/trace/chunk-00000000.gtrace", chunk),
    }


def parse_final_status(stderr):
    marker = b"GRANULAR_TELEMETRY_FINAL_STATUS "
    for line in stderr.splitlines():
        if line.startswith(marker):
            try:
                return json.loads(line[len(marker):])
            except json.JSONDecodeError:
                return None
    return None


class RuntimeState:
    def __init__(self):
        self.events = []
        self.event_queue = __import__("queue").Queue(maxsize=2)
        self.subscription = None
        self.registered = threading.Event()
        self.subscribed = threading.Event()
        self.next_calls = 0
        self.lock = threading.Lock()


def runtime_handler(state):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def setup(self):
            super().setup()
            self.connection.settimeout(10)

        def log_message(self, *_):
            pass

        def reply(self, status, body=b"", headers=()):
            self.send_response(status)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Connection", "close")
            for key, value in headers:
                self.send_header(key, value)
            self.end_headers()
            if body:
                self.wfile.write(body)
            self.close_connection = True

        def do_POST(self):
            if self.path != "/2020-01-01/extension/register":
                self.reply(404)
                return
            raw = read_body(self, 16 * 1024)
            request = json.loads(raw)
            if not validate_registration(self.headers, request):
                self.reply(400)
                return
            state.events.append("register")
            state.registered.set()
            self.reply(200, b"{}", (("Lambda-Extension-Identifier", "fixture-extension-id"),))

        def do_PUT(self):
            if self.path != "/2022-07-01/telemetry":
                self.reply(404)
                return
            raw = read_body(self, 16 * 1024)
            sub = json.loads(raw)
            if not validate_subscription(self.headers, sub):
                self.reply(400)
                return
            state.subscription = sub
            state.events.append("subscribe")
            state.subscribed.set()
            self.reply(200, b"{}")

        def do_GET(self):
            if self.path != "/2020-01-01/extension/event/next" or \
                    self.headers.get("Lambda-Extension-Identifier") != "fixture-extension-id":
                self.reply(404)
                return
            with state.lock:
                state.next_calls += 1
            try:
                event = state.event_queue.get(timeout=45)
            except __import__("queue").Empty:
                self.reply(504)
                return
            if event["eventType"] == "INVOKE":
                state.events.append("invoke")
            elif event["eventType"] == "SHUTDOWN":
                state.events.append("shutdown")
            self.reply(200, json.dumps(event).encode(), (("Content-Type", "application/json"),))

    return Handler


def s3_handler(objects, events, output):
    stored_bytes = 0
    body_counter = itertools.count(1)

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def setup(self):
            super().setup()
            self.connection.settimeout(10)

        def log_message(self, *_):
            pass

        def bucket_key(self):
            path = unquote(urlsplit(self.path).path).lstrip("/")
            host = self.headers.get("Host", "").split(":", 1)[0]
            if path.startswith(BUCKET + "/"):
                return BUCKET, path[len(BUCKET) + 1:]
            if host == BUCKET + ".127.0.0.1" or host == BUCKET + ".localhost":
                return BUCKET, path
            return None, path

        def response(self, status, body=b"", metadata=None, *, head=False):
            self.send_response(status)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Connection", "close")
            self.send_header("x-amz-request-id", f"fixture-{len(events)}")
            if metadata:
                self.send_header("ETag", metadata["etag"])
                self.send_header("x-amz-meta-sha256", metadata["sha256"])
                self.send_header("x-amz-version-id", "fixture-v1")
            self.end_headers()
            if body and not head:
                self.wfile.write(body)
            self.close_connection = True

        def do_PUT(self):
            bucket, key = self.bucket_key()
            try:
                wire_body = read_body(self)
            except (ValueError, OSError):
                self.response(413)
                return
            try:
                body = decode_aws_chunked(wire_body, "aws-chunked" in self.headers.get("Content-Encoding", ""))
            except (ValueError, IndexError):
                self.response(400, b"<Error><Code>InvalidChunkEncoding</Code></Error>")
                return
            if bucket != BUCKET or not key or not key.startswith(f"campaigns/{CAMPAIGN}/"):
                self.response(400, b"<Error><Code>InvalidBucketOrKey</Code></Error>")
                return
            digest = hashlib.sha256(body).hexdigest()
            if not validate_immutable_put(self.headers, body):
                self.response(400, b"<Error><Code>ImmutableIdentityRequired</Code></Error>")
                return
            metadata = {"body": body, "sha256": digest, "etag": '"' + hashlib.md5(body).hexdigest() + '"'}
            nonlocal stored_bytes
            with objects_lock:
                if key in objects:
                    self.response(412, b"<Error><Code>PreconditionFailed</Code></Error>")
                    events.append({"method": "PUT_DUPLICATE", "key": key, "host": self.headers.get("Host")})
                    return
                if len(objects) >= MAX_S3_OBJECTS or stored_bytes + len(body) > MAX_S3_TOTAL_BYTES:
                    self.response(507, b"<Error><Code>FixtureCapacityExceeded</Code></Error>")
                    return
                objects[key] = metadata
                stored_bytes += len(body)
                index = next(body_counter)
            body_path = output / "uploaded-objects" / f"object-{index:04d}.body"
            body_path.parent.mkdir(parents=True, exist_ok=True)
            body_path.write_bytes(body)
            event = {"method": "PUT", "status": 200, "bucket": bucket, "key": key,
                     "host": self.headers.get("Host"), "bytes": len(body),
                     "sha256": digest, "body_path": str(body_path)}
            events.append(event)
            self.response(200, metadata=metadata)

        def read_object(self, head=False):
            bucket, key = self.bucket_key()
            query = dict(item.split("=", 1) for item in urlsplit(self.path).query.split("&") if "=" in item)
            with objects_lock:
                metadata = objects.get(key) if bucket == BUCKET else None
            status = 200 if metadata is not None else 404
            if metadata is not None and not conditional_identity_matches(
                    metadata, self.headers.get("If-Match"), query.get("versionId")):
                status, metadata = 412, None
            events.append({"method": "HEAD" if head else "GET", "bucket": bucket, "key": key,
                           "host": self.headers.get("Host"), "status": status})
            if metadata is None:
                self.response(status, b"<Error><Code>NoSuchKey</Code></Error>" if status == 404 else
                              b"<Error><Code>PreconditionFailed</Code></Error>", head=head)
            else:
                self.response(200, metadata["body"], metadata, head=head)

        def do_HEAD(self):
            self.read_object(head=True)

        def do_GET(self):
            self.read_object()

    return Handler


objects_lock = threading.Lock()


def send_worker_request(request):
    frame = frame_ipc_message(request)
    deadline = time.monotonic() + 10
    last_error = None
    while time.monotonic() < deadline:
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
                client.settimeout(10)
                client.connect("/tmp/granular-worker-chunk-upload.sock")
                client.sendall(frame)
                length_bytes = bytearray()
                while len(length_bytes) < 4:
                    part = client.recv(4 - len(length_bytes))
                    if not part:
                        raise ValueError("truncated IPC reply header")
                    length_bytes.extend(part)
                length = int.from_bytes(length_bytes, "big")
                if not 0 < length <= MAX_IPC_FRAME:
                    raise ValueError("invalid IPC reply frame")
                response = bytearray()
                while len(response) < length:
                    part = client.recv(length - len(response))
                    if not part:
                        raise ValueError("truncated IPC reply")
                    response.extend(part)
                return json.loads(response)
        except (FileNotFoundError, ConnectionRefusedError, TimeoutError, OSError) as error:
            last_error = error
            time.sleep(0.05)
    raise RuntimeError(f"worker IPC socket did not become usable: {last_error}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--timeout-seconds", type=int, default=45)
    parser.add_argument("--payload-bytes", type=int, default=58,
                        help="synthetic bytes in each worker artifact and chunk (58..8388608)")
    args = parser.parse_args()
    if platform.system() != "Linux" or not Path("/.dockerenv").exists():
        parser.error("must run inside an isolated Linux Docker container")
    try:
        receiver_addresses = {item[4][0] for item in socket.getaddrinfo("sandbox.localdomain", 4243,
                                                                        type=socket.SOCK_STREAM)}
    except OSError:
        receiver_addresses = set()
    if not receiver_addresses or not all(ip.startswith("127.") or ip == "::1" for ip in receiver_addresses):
        parser.error("Docker must map sandbox.localdomain to loopback (for example --add-host sandbox.localdomain:127.0.0.1)")
    if args.timeout_seconds < 10 or args.timeout_seconds > 120:
        parser.error("timeout must be 10..120 seconds")
    if args.payload_bytes < 58 or args.payload_bytes > MAX_WORKER_PAYLOAD:
        parser.error("payload size must be 58..8388608 bytes")
    binary = args.binary.resolve(strict=True)
    args.output.mkdir(parents=True, exist_ok=False)
    for fixed in ("/tmp/granular-telemetry-spool", "/tmp/granular-telemetry-status.json",
                  "/tmp/granular-worker-chunk-upload.sock", f"/tmp/harsh-granular-v3-{ATTEMPT}",
                  "/tmp/granular-correlations"):
        path = Path(fixed)
        if path.is_dir() and not path.is_symlink():
            import shutil
            shutil.rmtree(path)
        elif path.exists() or path.is_symlink():
            path.unlink()

    state = RuntimeState()
    runtime = ThreadingHTTPServer(("127.0.0.1", 0), runtime_handler(state))
    runtime.daemon_threads = True
    runtime_thread = threading.Thread(target=runtime.serve_forever, daemon=True)
    runtime_thread.start()
    s3_events, telemetry = [], []
    objects = {}
    proc = None
    s3 = None
    s3_thread = None
    fixture_error = None
    fixture_exit_code = 1
    raw_batch = b""
    telemetry_ack = False
    runtime_drain_observed = False
    worker_replies = {}
    stdout_path = args.output / "exporter.stdout.log"
    stderr_path = args.output / "exporter.stderr.log"
    try:
        with tempfile.TemporaryDirectory(prefix="exporter-fixture-") as temp:
            cert, key = Path(temp) / "cert.pem", Path(temp) / "key.pem"
            generated = subprocess.run([
                "openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
                "-subj", "/CN=127.0.0.1", "-addext", "subjectAltName=IP:127.0.0.1,DNS:localhost",
                "-addext", "basicConstraints=critical,CA:FALSE", "-addext", "extendedKeyUsage=serverAuth",
                "-keyout", str(key), "-out", str(cert)], capture_output=True, check=True, timeout=20)
            (args.output / "certificate-generation.stderr.log").write_bytes(generated.stderr)
            (args.output / "public-certificate.pem").write_bytes(cert.read_bytes())
            s3 = ThreadingHTTPServer(("127.0.0.1", 0), s3_handler(objects, s3_events, args.output))
            s3.daemon_threads = True
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            context.load_cert_chain(cert, key)
            s3.socket = context.wrap_socket(s3.socket, server_side=True)
            s3_thread = threading.Thread(target=s3.serve_forever, daemon=True)
            s3_thread.start()

            env = {k: v for k, v in os.environ.items()
                   if not k.startswith(("AWS_", "TELEMETRY_"))
                   and k.upper() not in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY")}
            env.update({"AWS_LAMBDA_RUNTIME_API": f"127.0.0.1:{runtime.server_port}",
                        "CAMPAIGN_BUCKET": BUCKET, "CAMPAIGN_ID": CAMPAIGN,
                        "AWS_ENDPOINT_URL_S3": f"https://127.0.0.1:{s3.server_port}",
                        "AWS_ACCESS_KEY_ID": "fixture-access-key", "AWS_SECRET_ACCESS_KEY": "fixture-secret-key",
                        "AWS_REGION": "us-east-1", "AWS_EC2_METADATA_DISABLED": "true",
                        "SSL_CERT_FILE": str(cert), "NO_PROXY": "127.0.0.1,localhost,sandbox.localdomain",
                        "no_proxy": "127.0.0.1,localhost,sandbox.localdomain", "AWS_CONFIG_FILE": "/dev/null",
                        "AWS_SHARED_CREDENTIALS_FILE": "/dev/null", "MALLOC_ARENA_MAX": "1"})
            stdout_file = stdout_path.open("wb")
            stderr_file = stderr_path.open("wb")
            try:
                proc = subprocess.Popen([str(binary)], env=env, stdout=stdout_file, stderr=stderr_file)
            finally:
                stdout_file.close()
                stderr_file.close()
            if not state.registered.wait(10) or not state.subscribed.wait(10):
                raise RuntimeError("exporter did not register/subscribe before 10-second limit")

            attempt = Path(f"/tmp/harsh-granular-v3-{ATTEMPT}")
            trace_dir = attempt / "trace"
            trace_dir.mkdir(parents=True)
            artifact = attempt / "fixture-artifact.bin"
            expected_payloads = expected_worker_payloads(args.payload_bytes)
            artifact_bytes = expected_payloads["artifact"][1]
            artifact.write_bytes(artifact_bytes)
            chunk_path = trace_dir / "chunk-00000000.gtrace"
            chunk_bytes = expected_payloads["chunk"][1]
            chunk_path.write_bytes(chunk_bytes)
            correlations = Path("/tmp/granular-correlations")
            correlations.mkdir(parents=True, exist_ok=True)
            (correlations / "fixture-req-1.json").write_text(json.dumps({
                "artifact_prefix": f"campaigns/{CAMPAIGN}/requests/fixture-req-1"}))
            (correlations / "fixture-req-1.done.json").write_text(json.dumps({
                "request_id": "fixture-req-1", "status": "SYNTHETIC_FIXTURE_COMPLETE"}))
            artifact_reply = send_worker_request({"kind": "artifact", "request": {
                "attempt_id": ATTEMPT, "path": str(artifact), "key": f"campaigns/{CAMPAIGN}/fixture/fixture-artifact.bin",
                "bytes": len(artifact_bytes), "sha256": hashlib.sha256(artifact_bytes).hexdigest()}})
            chunk_reply = send_worker_request({"kind": "chunk", "request": {
                "attempt_id": ATTEMPT, "path": str(chunk_path), "key": f"campaigns/{CAMPAIGN}/trace/chunk-00000000.gtrace",
                "chunk": {"ordinal": 0, "filename": chunk_path.name, "bytes": len(chunk_bytes),
                          "sha256": hashlib.sha256(chunk_bytes).hexdigest(), "events": 1,
                          "first_sequence": 1, "last_sequence": 1}}})
            worker_replies = {"artifact": artifact_reply, "chunk": chunk_reply}

            state.event_queue.put({"eventType": "INVOKE", "requestId": "fixture-req-1",
                                   "deadlineMs": int(time.time() * 1000) + 30_000})
            telemetry_batch = [{"type": "platform.runtimeDone", "record": {"requestId": "fixture-req-1"}},
                               {"type": "platform.report", "record": {"requestId": "fixture-req-1"}}]
            raw_batch = json.dumps(telemetry_batch, separators=(",", ":")).encode()
            if len(raw_batch) > MAX_TELEMETRY_BODY:
                raise RuntimeError("synthetic telemetry envelope exceeds the subscription byte cap")
            (args.output / "raw-platform-envelope.json").write_bytes(raw_batch)
            import urllib.request
            request = urllib.request.Request("http://sandbox.localdomain:4243/", data=raw_batch,
                                             headers={"Content-Type": "application/json"}, method="POST")
            local_http = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            with local_http.open(request, timeout=5) as response:
                telemetry_ack = response.status == 200
                telemetry.append({"status": response.status, "ack_body": response.read(64).decode("ascii", "replace")})
            # The next event request is made only after INVOKE drain has observed
            # runtimeDone and its remotely published status revision.
            deadline = time.monotonic() + args.timeout_seconds
            while time.monotonic() < deadline:
                with state.lock:
                    next_calls = state.next_calls
                if next_calls >= 2:
                    break
                if proc.poll() is not None:
                    break
                time.sleep(0.05)
            runtime_drain_observed = next_calls >= 2
            state.event_queue.put({"eventType": "SHUTDOWN", "deadlineMs": int(time.time() * 1000) + 15_000})
            try:
                proc.wait(timeout=args.timeout_seconds)
                exit_code = proc.returncode
                outcome = "EXITED"
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=5)
                exit_code, outcome = None, "TIMEOUT"
            stdout, stderr = stdout_path.read_bytes(), stderr_path.read_bytes()
            (args.output / "s3-events.json").write_text(json.dumps(s3_events, indent=2) + "\n")
            (args.output / "telemetry-http.json").write_text(json.dumps(telemetry, indent=2) + "\n")
            final_status = parse_final_status(stderr)
            rlimit_readback = parse_rlimit_readback(stderr)
            uploaded_objects = []
            for event in s3_events:
                if event.get("method") != "PUT":
                    continue
                body_file = Path(event["body_path"])
                body = body_file.read_bytes() if body_file.is_file() else b""
                uploaded_objects.append({**event, "body_present": body_file.is_file(),
                                         "body_sha256_verified": hashlib.sha256(body).hexdigest() == event.get("sha256")})
            evidence = {"schema_version": 1, "scope": "LOCAL_EXPORTER_PROCESS_FEASIBILITY_ONLY",
                        "machine": platform.machine(), "outcome": outcome, "exit_code": exit_code,
                        "runtime_events": state.events, "telemetry_ack": telemetry_ack,
                        "runtime_drain_observed": runtime_drain_observed,
                        "worker_acks": [kind for kind, reply in (("artifact", artifact_reply), ("chunk", chunk_reply)) if reply.get("ok")],
                        "worker_replies": {"artifact": artifact_reply, "chunk": chunk_reply},
                        "uploaded_keys": [event["key"] for event in s3_events if event["method"] == "PUT"],
                        "uploaded_objects": uploaded_objects,
                        "final_status": final_status, "rlimit_readback": rlimit_readback,
                        "launcher_rlimit": parse_launcher_rlimit(stderr),
                        "allocator_snapshots": parse_allocator_snapshots(stderr),
                        "binary_sha256": hashlib.sha256(binary.read_bytes()).hexdigest(),
                        "fixture_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                        "stdout_sha256": hashlib.sha256(stdout).hexdigest(), "stderr_sha256": hashlib.sha256(stderr).hexdigest(),
                        "raw_platform_envelope_sha256": hashlib.sha256(raw_batch).hexdigest(),
                        "s3_events_sha256": hashlib.sha256(json.dumps(s3_events, sort_keys=True).encode()).hexdigest(),
                        "synthetic_worker_payloads": True,
                        "payload_bytes_per_worker_object": args.payload_bytes,
                        "limitation": "40MiB process RLIMIT_AS applies to exporter only; its Rust global allocator separately remains capped at 31MiB; fake servers run in same container without exporter RLIMIT; synthetic chunk is not valid query trace data"}
            (args.output / "evidence.json").write_text(json.dumps(evidence, indent=2) + "\n")
            (args.output / "report.json").write_text(json.dumps({**evidence, "fixture_complete": evidence_complete(evidence)}, indent=2) + "\n")
            print(json.dumps({**evidence, "fixture_complete": evidence_complete(evidence)}, indent=2))
            fixture_exit_code = 0 if evidence_complete(evidence) else 1
    except Exception as error:
        fixture_error = f"{type(error).__name__}: {error}"
    finally:
        if proc is not None and proc.poll() is None:
            proc.kill()
            proc.wait(timeout=5)
        if proc is not None:
            stdout = stdout_path.read_bytes() if stdout_path.exists() else b""
            stderr = stderr_path.read_bytes() if stderr_path.exists() else b""
            if not (args.output / "report.json").exists() or fixture_error is not None:
                failure = {"schema_version": 1, "scope": "LOCAL_EXPORTER_PROCESS_FEASIBILITY_ONLY",
                           "outcome": "FIXTURE_ERROR" if fixture_error else "EXPORTER_EXITED_BEFORE_COMPLETE_FIXTURE",
                           "fixture_error": fixture_error, "exit_code": proc.returncode,
                           "runtime_events": state.events, "s3_events": s3_events,
                           "uploaded_keys": [event["key"] for event in s3_events if event.get("method") == "PUT"],
                           "telemetry_ack": telemetry_ack, "runtime_drain_observed": runtime_drain_observed,
                           "worker_replies": worker_replies,
                           "worker_acks": [kind for kind, reply in worker_replies.items() if reply.get("ok")],
                           "uploaded_objects": [{**event, "body_present": Path(event.get("body_path", "")).is_file()}
                               for event in s3_events if event.get("method") == "PUT"],
                           "raw_platform_envelope_sha256": hashlib.sha256(raw_batch).hexdigest(),
                           "rlimit_readback": parse_rlimit_readback(stderr),
                           "launcher_rlimit": parse_launcher_rlimit(stderr),
                           "allocator_snapshots": parse_allocator_snapshots(stderr),
                           "final_status": parse_final_status(stderr),
                           "stdout_sha256": hashlib.sha256(stdout).hexdigest(),
                           "stderr_sha256": hashlib.sha256(stderr).hexdigest(),
                           "stdout_path": str(stdout_path), "stderr_path": str(stderr_path),
                           "fixture_complete": False}
                (args.output / "report.json").write_text(json.dumps(failure, indent=2) + "\n")
        elif not (args.output / "report.json").exists():
            (args.output / "exporter.stdout.log").write_bytes(b"")
            (args.output / "exporter.stderr.log").write_bytes(b"")
            failure = {"schema_version": 1, "scope": "LOCAL_EXPORTER_PROCESS_FEASIBILITY_ONLY",
                       "outcome": "FIXTURE_SETUP_ERROR", "fixture_error": fixture_error,
                       "stdout_sha256": hashlib.sha256(b"").hexdigest(),
                       "stderr_sha256": hashlib.sha256(b"").hexdigest(), "fixture_complete": False}
            (args.output / "report.json").write_text(json.dumps(failure, indent=2) + "\n")
        if fixture_error is not None:
            print(f"exporter fixture failed: {fixture_error}")
        (args.output / "s3-events.json").write_text(json.dumps(s3_events, indent=2) + "\n")
        (args.output / "telemetry-http.json").write_text(json.dumps(telemetry, indent=2) + "\n")
        if s3 is not None:
            s3.shutdown()
            s3.server_close()
            if s3_thread is not None:
                s3_thread.join(timeout=3)
        runtime.shutdown()
        runtime.server_close()
        runtime_thread.join(timeout=3)
    return 1 if fixture_error else fixture_exit_code


if __name__ == "__main__":
    raise SystemExit(main())
