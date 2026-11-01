"""Local TLS/S3 fixture for the allocation probe; never contacts AWS.

All credentials in the probe are fixed fixture strings. Certificates and keys
are generated in a temporary directory and removed after the experiment.
"""
import argparse
import hashlib
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from pathlib import Path
import platform
import re
import ssl
import subprocess
import tempfile
import threading
import time
from urllib.parse import parse_qs, urlsplit

MAX_PAYLOAD = 8 * 1024 * 1024


def allocator_snapshots(stderr):
    pattern = re.compile(rb"GRANULAR_TELEMETRY_RUST_ALLOCATOR boundary=(\S+) cap_bytes=(\d+) live_bytes=(\d+) high_water_bytes=(\d+) denied_allocations=(\d+)")
    return [{"boundary": match[0].decode("ascii"), "cap_bytes": int(match[1]),
             "live_bytes": int(match[2]), "high_water_bytes": int(match[3]),
             "denied_allocations": int(match[4])} for match in pattern.findall(stderr)]


def probe_completed(run):
    counts = {name: sum(event["method"] == name for event in run["events"])
              for name in ("PUT", "HEAD", "GET")}
    return (run["exit_code"] == 0 and run["allocator_snapshot_complete"]
            and bool(run["allocator_snapshots"])
            and counts["PUT"] >= 2 and counts["HEAD"] >= 1 and counts["GET"] >= 1
            and all(event.get("tls") for event in run["events"])
            and all(value["denied_allocations"] == 0
                    and value["live_bytes"] <= value["high_water_bytes"] <= value["cap_bytes"]
                    for value in run["allocator_snapshots"]))


def decode_body(body, aws_chunked):
    if not aws_chunked:
        if len(body) > MAX_PAYLOAD:
            raise ValueError("fixture payload limit")
        return body
    decoded = bytearray()
    offset = 0
    while True:
        end = body.index(b"\r\n", offset)
        size = int(body[offset:end].split(b";", 1)[0], 16)
        offset = end + 2
        if not size:
            return bytes(decoded)
        if len(decoded) + size > MAX_PAYLOAD or offset + size + 2 > len(body):
            raise ValueError("fixture chunk limit or truncated body")
        decoded.extend(body[offset:offset + size])
        if body[offset + size:offset + size + 2] != b"\r\n":
            raise ValueError("fixture chunk delimiter")
        offset += size + 2


def handler_for(objects, events):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *_):
            pass

        def respond(self, status, body=b"", metadata=None, *, head=False):
            self.send_response(status)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Content-Type", "application/xml")
            self.send_header("Connection", "close")
            self.send_header("x-amz-request-id", f"fixture-{len(events)}")
            if metadata:
                self.send_header("x-amz-meta-sha256", metadata["sha256"])
                self.send_header("ETag", metadata["etag"])
                self.send_header("x-amz-version-id", "fixture-v1")
            self.end_headers()
            if not head:
                self.wfile.write(body)
            self.close_connection = True

        def do_PUT(self):
            length = int(self.headers.get("Content-Length", "0"))
            if length <= 0 or length > MAX_PAYLOAD + 1024 * 1024:
                self.respond(413)
                return
            body = decode_body(self.rfile.read(length),
                               "aws-chunked" in self.headers.get("Content-Encoding", ""))
            key = urlsplit(self.path).path
            events.append({"method": "PUT", "bytes": len(body), "tls": self.connection.version()})
            if key in objects and self.headers.get("If-None-Match") == "*":
                self.respond(412, b"<Error><Code>PreconditionFailed</Code></Error>")
                return
            metadata = {"body": body, "sha256": hashlib.sha256(body).hexdigest(),
                        "etag": '"' + hashlib.md5(body).hexdigest() + '"'}
            objects[key] = metadata
            self.respond(200, metadata=metadata)

        def read_object(self, head=False):
            parsed = urlsplit(self.path)
            metadata = objects.get(parsed.path)
            events.append({"method": "HEAD" if head else "GET", "tls": self.connection.version()})
            if not metadata:
                self.respond(404, b"<Error><Code>NoSuchKey</Code></Error>", head=head)
                return
            version = parse_qs(parsed.query).get("versionId")
            if (version and version != ["fixture-v1"]) or (
                    self.headers.get("If-Match") not in (None, metadata["etag"])):
                self.respond(412, b"<Error><Code>PreconditionFailed</Code></Error>", head=head)
                return
            self.respond(200, metadata["body"], metadata, head=head)

        def do_GET(self):
            self.read_object()

        def do_HEAD(self):
            self.read_object(head=True)

    return Handler


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--payload-bytes", type=int, default=1024 * 1024)
    parser.add_argument("--limit-mib", type=int, action="append")
    args = parser.parse_args()
    if not 0 < args.payload_bytes <= MAX_PAYLOAD:
        parser.error("payload must be between 1 byte and 8 MiB")
    binary = args.binary.resolve(strict=True)
    args.output.mkdir(parents=True, exist_ok=False)
    runs = []
    with tempfile.TemporaryDirectory(prefix="granular-local-tls-") as temporary:
        folder = Path(temporary)
        cert, key = folder / "cert.pem", folder / "key.pem"
        generated = subprocess.run([
            "openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
            "-subj", "/CN=localhost", "-addext", "subjectAltName=IP:127.0.0.1,DNS:localhost",
            "-addext", "basicConstraints=critical,CA:FALSE",
            "-addext", "extendedKeyUsage=serverAuth",
            "-keyout", str(key), "-out", str(cert)], capture_output=True, check=True)
        (args.output / "certificate-generation.stderr.log").write_bytes(generated.stderr)
        public_cert_sha = hashlib.sha256(cert.read_bytes()).hexdigest()
        (args.output / "public-certificate.pem").write_bytes(cert.read_bytes())
        objects, events = {}, []
        server = HTTPServer(("127.0.0.1", 0), handler_for(objects, events))
        server.timeout = 2
        tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        tls.load_cert_chain(cert, key)
        server.socket = tls.wrap_socket(server.socket, server_side=True)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        endpoint = f"https://127.0.0.1:{server.server_port}"
        try:
            for number, limit in enumerate(args.limit_mib or [None]):
                objects.clear()
                first = len(events)
                env = {k: v for k, v in os.environ.items() if not k.startswith(("AWS_", "TELEMETRY_PROBE_"))
                       and k.upper() not in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY")}
                env.update(SSL_CERT_FILE=str(cert), NO_PROXY="127.0.0.1,localhost",
                           AWS_EC2_METADATA_DISABLED="true", MALLOC_ARENA_MAX="1")
                command = [str(binary), "--endpoint", endpoint, "--bucket", "fixture", "--key", "probe-object",
                           "--payload-bytes", str(args.payload_bytes)]
                if limit is not None:
                    command.extend(["--rlimit-as-mib", str(limit)])
                started = time.monotonic_ns()
                try:
                    result = subprocess.run(command, env=env, capture_output=True, timeout=45)
                    stdout, stderr, exit_code = result.stdout, result.stderr, result.returncode
                    outcome = "EXITED"
                except subprocess.TimeoutExpired as error:
                    stdout, stderr, exit_code = error.stdout or b"", error.stderr or b"", None
                    outcome = "TIMEOUT"
                (args.output / f"run-{number}.stdout.log").write_bytes(stdout)
                (args.output / f"run-{number}.stderr.log").write_bytes(stderr)
                snapshots = allocator_snapshots(stderr)
                boundaries = {value["boundary"] for value in snapshots}
                telemetry_complete = {"startup", "client_ready", "after_runtime_drop"} <= boundaries
                runs.append({"limit_mib": limit, "exit_code": exit_code, "outcome": outcome,
                             "elapsed_ns": time.monotonic_ns() - started, "events": events[first:],
                             "allocator_snapshots": snapshots, "allocator_snapshot_complete": telemetry_complete,
                             "stdout_sha256": hashlib.sha256(stdout).hexdigest(),
                             "stderr_sha256": hashlib.sha256(stderr).hexdigest()})
                runs[-1]["process_high_water_snapshots"] = [
                    {"boundary": boundary.decode("ascii"), "max_rss_bytes": int(value)}
                    for boundary, value in re.findall(rb"TELEMETRY_PROBE_OS boundary=(\S+) max_rss_bytes=(\d+)", stderr)]
                runs[-1]["local_tls_probe_complete"] = probe_completed(runs[-1])
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=3)
    report = {"schema_version": 1, "purpose": "LOCAL_FEASIBILITY_ONLY_NOT_CAMPAIGN_ADMISSION",
              "platform": platform.platform(), "machine": platform.machine(),
              "binary_sha256": hashlib.sha256(binary.read_bytes()).hexdigest(),
              "public_certificate_sha256": public_cert_sha, "payload_bytes": args.payload_bytes,
              "rust_allocator_excludes_native_paths": True, "runs": runs}
    (args.output / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))
    return 0 if all(probe_completed(run) for run in runs) else 1


if __name__ == "__main__":
    raise SystemExit(main())
