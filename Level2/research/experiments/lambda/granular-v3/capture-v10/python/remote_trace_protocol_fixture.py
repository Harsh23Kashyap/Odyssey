"""Exercise the native worker remote trace protocol against local mocks only.

The extension, worker probe, Runtime API, Telemetry API, and TLS S3 endpoint all
run inside the isolated fixture container. The S3 endpoint is local and the
credentials are placeholders. This is protocol integration evidence, not a
combined 64 MiB proof.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import queue
import shutil
import socket
import ssl
import subprocess
import sys
import threading
import time
from urllib.request import ProxyHandler, Request, build_opener

import exporter_memory_fixture as harness
import helper_capture


ATTEMPT = "fixture-remote-attempt-1"
REQUEST = "fixture-remote-request-1"
CAMPAIGN = harness.CAMPAIGN
BUCKET = harness.BUCKET
PREFIX = f"campaigns/{CAMPAIGN}/requests/{REQUEST}"
MAX_MANIFEST_BYTES = 4 * 1024 * 1024
MAX_RECEIPT_BYTES = 512 * 1024


def wait_next_calls(state, count, process, timeout=15):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        with state.lock:
            if state.next_calls >= count:
                return
        if process.poll() is not None:
            raise RuntimeError(f"extension exited early: {process.returncode}")
        time.sleep(0.025)
    raise TimeoutError(f"Runtime API did not reach next call {count}")


def send_telemetry(batch):
    raw = json.dumps(batch, separators=(",", ":")).encode()
    if len(raw) > harness.MAX_TELEMETRY_BODY:
        raise ValueError("telemetry batch exceeds subscription body cap")
    request = Request("http://sandbox.localdomain:4243/", data=raw,
                      headers={"Content-Type": "application/json"}, method="POST")
    with build_opener(ProxyHandler({})).open(request, timeout=10) as response:
        return {"status": response.status, "body": response.read(64).decode("ascii", "replace"),
                "sha256": hashlib.sha256(raw).hexdigest()}


def read_json_capped(path, cap):
    path = Path(path)
    size = path.stat().st_size
    if not 0 < size <= cap:
        raise ValueError(f"invalid bounded JSON size: {path}")
    data = path.read_bytes()
    if len(data) != size or len(data) > cap:
        raise ValueError(f"JSON changed while being read: {path}")
    return json.loads(data)


def read_worker_line(lines, transcript, timeout):
    try:
        line = lines.get(timeout=timeout)
    except queue.Empty as error:
        raise TimeoutError("remote worker probe did not reach expected checkpoint") from error
    if line is None:
        raise RuntimeError("remote worker probe stdout closed unexpectedly")
    transcript.append(line)
    return line


def wait_uploaded(objects, key, timeout=35):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        with harness.objects_lock:
            item = objects.get(key)
        if item is not None:
            return item
        time.sleep(0.05)
    raise TimeoutError(f"mock S3 did not receive {key}")


def validate_manifest(path):
    manifest = read_json_capped(path, MAX_MANIFEST_BYTES)
    for field, expected in (("attempt_id", ATTEMPT), ("aws_request_id", REQUEST),
                            ("artifact_prefix", PREFIX)):
        if manifest.get(field) != expected:
            raise ValueError(f"helper trace manifest identity mismatch: {field}")
    if manifest.get("trace_complete") is not True:
        raise ValueError("helper trace manifest is not complete")
    collector = manifest.get("collector_s3_status")
    if not isinstance(collector, dict) or collector.get("complete") is not True:
        raise ValueError("collector S3 journal status is not complete")
    artifacts = manifest.get("artifacts")
    if not isinstance(artifacts, list) or not artifacts:
        raise ValueError("helper manifest has no artifact references")
    keys = set()
    for artifact in artifacts:
        if not isinstance(artifact, dict):
            raise ValueError("malformed helper artifact reference")
        key, digest, size, reference = (artifact.get("key"), artifact.get("sha256"),
                                        artifact.get("bytes"), artifact.get("artifact_reference"))
        if (not isinstance(key, str) or not key.startswith(PREFIX + "/")
                or not isinstance(digest, str) or len(digest) != 64
                or not isinstance(size, int) or size < 0
                or not isinstance(reference, str) or not reference):
            raise ValueError("helper artifact ref lacks key/hash/size/upload acknowledgment")
        if key in keys:
            raise ValueError("duplicate key in helper artifact refs")
        keys.add(key)
    required_suffixes = ("/trace/trace-index.json", "/trace/finalization.json",
                         "/trace/chunks.jsonl", "/trace/uploads.jsonl",
                         "/trace/collector-s3.jsonl")
    missing = [suffix for suffix in required_suffixes if not any(key.endswith(suffix) for key in keys)]
    if missing:
        raise ValueError(f"helper manifest missing required artifact refs: {missing}")
    return manifest


def validate_receipt(encoded, objects, manifest):
    if len(encoded) > MAX_RECEIPT_BYTES:
        raise ValueError("helper receipt exceeds cap")
    receipt = json.loads(encoded)
    expected = {"attempt_id": ATTEMPT, "aws_request_id": REQUEST,
                "artifact_prefix": PREFIX}
    for field, value in expected.items():
        if receipt.get(field) != value:
            raise ValueError(f"late helper receipt identity mismatch: {field}")
    if receipt.get("status") != "COMPLETE" or not all(
            receipt.get(field) is True for field in
            ("trace_complete", "resources_complete", "archive_complete", "final_workspace_cleanup")):
        raise ValueError("late helper receipt did not confirm complete archive and cleanup")
    if receipt.get("worker_pid", 0) <= 0 or receipt.get("worker_start_ticks", 0) <= 0:
        raise ValueError("late helper receipt lacks worker incarnation")
    if receipt.get("collector_s3_status") != manifest.get("collector_s3_status"):
        raise ValueError("receipt and pre-runtimeDone collector status differ")
    artifacts = receipt.get("artifacts")
    if not isinstance(artifacts, list) or len(artifacts) > 64:
        raise ValueError("receipt artifact list invalid")
    by_key = {item.get("key"): item for item in artifacts if isinstance(item, dict)}
    required = {f"{PREFIX}/trace/target-process.jsonl",
                f"{PREFIX}/trace/chunks.jsonl",
                f"{PREFIX}/trace/uploads.jsonl",
                f"{PREFIX}/trace/collector-s3.jsonl",
                f"{PREFIX}/trace/finalization.json",
                f"{PREFIX}/trace/trace-index.json",
                f"{PREFIX}/trace/helper-trace-artifacts.json"}
    if not required <= set(by_key):
        raise ValueError("late receipt omitted sampler or trace journal artifacts")
    actual_uploads = {}
    for key, reference in by_key.items():
        if not key.startswith(PREFIX + "/") or not reference.get("artifact_reference"):
            raise ValueError("receipt has invalid artifact key or missing upload ACK")
        with harness.objects_lock:
            stored = objects.get(key)
        if stored is None:
            raise ValueError(f"mock S3 lacks receipt artifact {key}")
        body = stored["body"]
        if len(body) != reference.get("bytes") or hashlib.sha256(body).hexdigest() != reference.get("sha256"):
            raise ValueError(f"uploaded object differs from receipt identity: {key}")
        actual_uploads[key] = {"bytes": len(body), "sha256": hashlib.sha256(body).hexdigest()}
    sample_bytes = objects[f"{PREFIX}/trace/target-process.jsonl"]["body"]
    sample_lines = [json.loads(line) for line in sample_bytes.splitlines() if line]
    if not sample_lines:
        raise ValueError("target sampler archive has no rows")
    pid, start_ticks = receipt["worker_pid"], receipt["worker_start_ticks"]
    for sample in sample_lines:
        target = sample.get("target", {})
        if target.get("pid") != pid or target.get("expected_start_ticks") != start_ticks:
            raise ValueError("target sampler row does not name the live worker incarnation")
    summary = receipt.get("sampler_summary") or {}
    if summary.get("samples") != len(sample_lines) or summary.get("complete") is not True:
        raise ValueError("sampler summary does not match uploaded sample rows")
    helper_capture.validate_receipt(
        {"attempt_id": ATTEMPT, "artifact_prefix": PREFIX, "artifact_bucket": BUCKET},
        {"request_id": REQUEST, "resources": {"availability": "HELPER_PENDING_RUNTIME_DONE"}},
        receipt,
    )
    return receipt, actual_uploads, len(sample_lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", required=True, type=Path, help="native telemetry extension binary")
    parser.add_argument("--probe-binary", required=True, type=Path, help="native remote-trace-probe binary")
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--source-root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--timeout-seconds", type=int, default=90)
    args = parser.parse_args()
    if platform.system() != "Linux" or not Path("/.dockerenv").exists():
        parser.error("must run inside an isolated Linux Docker container")
    try:
        resolved = {item[4][0] for item in socket.getaddrinfo("sandbox.localdomain", 4243,
                                                               type=socket.SOCK_STREAM)}
    except OSError:
        resolved = set()
    if not resolved or not all(ip.startswith("127.") or ip == "::1" for ip in resolved):
        parser.error("sandbox.localdomain must resolve only to loopback")
    if not 20 <= args.timeout_seconds <= 120:
        parser.error("timeout must be 20..120 seconds")
    extension = args.binary.resolve(strict=True)
    probe = args.probe_binary.resolve(strict=True)
    if args.output.exists():
        if args.output.is_symlink() or not args.output.is_dir() or any(args.output.iterdir()):
            parser.error("output must be a unique empty directory when it already exists")
    else:
        args.output.mkdir(parents=True)

    fixture_path = Path(__file__).resolve()
    repo = args.source_root.resolve(strict=True)
    source_paths = [repo / "Cargo.toml", repo / "Cargo.lock",
                    repo / "python/exporter_memory_fixture.py",
                    repo / "python/remote_trace_protocol_fixture.py",
                    repo / "python/helper_capture.py",
                    repo / "python/actions.py",
                    repo / "src/bin/remote_trace_probe.rs",
                    repo / "src/bin/telemetry_extension.rs",
                    repo / "src/bin/worker_remote_trace.rs",
                    repo / "src/worker_chunk_ipc.rs",
                    repo / "src/bin/remote_trace_session.rs",
                    repo / "src/collector_s3.rs", repo / "src/resources.rs",
                    repo / "src/s3.rs", repo / "src/lib.rs",
                    repo / "src/bin/telemetry_extension_main.rs",
                    repo / "src/bin/telemetry_process_limit.rs",
                    repo / "src/bin/telemetry_limit_launcher.c",
                    repo / "src/bin/telemetry_extension_allocator.rs",
                    repo / "src/resources/target_process.rs",
                    repo / "src/telemetry_allocations.rs",
                    repo / "crates/granular-trace/Cargo.toml",
                    repo / "crates/granular-trace/src/lib.rs",
                    repo / "crates/telemetry-fixed-heap/Cargo.toml",
                    repo / "crates/telemetry-fixed-heap/src/lib.rs",
                    repo / "crates/telemetry-shared-ring/Cargo.toml",
                    repo / "crates/telemetry-shared-ring/src/lib.rs"]
    snapshots = []
    for source in source_paths:
        if not source.is_file():
            raise FileNotFoundError(source)
        target = args.output / "source-snapshot" / source.relative_to(repo)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
        snapshots.append({"path": str(source.relative_to(repo)),
                          "bytes": source.stat().st_size,
                          "sha256": hashlib.sha256(source.read_bytes()).hexdigest()})
    extension_copy = args.output / "telemetry-extension.bin"
    probe_copy = args.output / "remote-trace-probe.bin"
    shutil.copyfile(extension, extension_copy)
    shutil.copyfile(probe, probe_copy)
    probe_copy.chmod(0o755)

    for fixed in ("/tmp/granular-telemetry-spool", "/tmp/granular-telemetry-status.json",
                  harness.SOCKET_PATH if hasattr(harness, "SOCKET_PATH") else "/tmp/granular-worker-chunk-upload.sock",
                  f"/tmp/harsh-granular-v3-{ATTEMPT}", "/tmp/granular-correlations"):
        path = Path(fixed)
        if path.is_dir() and not path.is_symlink():
            shutil.rmtree(path)
        elif path.exists() or path.is_symlink():
            path.unlink()

    state = harness.RuntimeState()
    runtime = harness.ThreadingHTTPServer(("127.0.0.1", 0), harness.runtime_handler(state))
    runtime.daemon_threads = True
    runtime_thread = threading.Thread(target=runtime.serve_forever, daemon=True)
    runtime_thread.start()
    objects, s3_events = {}, []
    s3 = None
    s3_thread = None
    extension_process = None
    probe_process = None
    telemetry_batches = []
    worker_transcript = []
    error = None
    result = {"schema_version": 1,
              "scope": "LOCAL_NATIVE_REMOTE_TRACE_PROTOCOL_ONLY",
              "qualification_state": "UNQUALIFIED_FOR_COMBINED_64_MIB",
              "used_real_aws_credentials": False,
              "s3_endpoint_scope": "mock TLS S3 server on container loopback; fixture placeholder credentials only",
              "extension_command": [str(extension)],
              "probe_command": [str(probe_copy), ATTEMPT, REQUEST, PREFIX],
              "source_snapshots": snapshots,
              "fixture_sha256": hashlib.sha256(fixture_path.read_bytes()).hexdigest(),
              "extension_sha256": hashlib.sha256(extension.read_bytes()).hexdigest(),
              "probe_sha256": hashlib.sha256(probe.read_bytes()).hexdigest(),
              "binary_snapshots": {
                  "telemetry_extension": {"source": str(extension), "copy": str(extension_copy),
                                           "bytes": extension.stat().st_size,
                                           "sha256": hashlib.sha256(extension.read_bytes()).hexdigest()},
                  "remote_trace_probe": {"source": str(probe), "copy": str(probe_copy),
                                         "bytes": probe.stat().st_size,
                                         "sha256": hashlib.sha256(probe.read_bytes()).hexdigest()}}}
    extension_out = args.output / "extension.stdout.log"
    extension_err = args.output / "extension.stderr.log"
    probe_err = args.output / "probe.stderr.log"
    probe_out = args.output / "probe.stdout.log"
    try:
        with __import__("tempfile").TemporaryDirectory(prefix="remote-trace-protocol-") as temp:
            cert, key = Path(temp) / "cert.pem", Path(temp) / "key.pem"
            generated = subprocess.run([
                "openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
                "-subj", "/CN=127.0.0.1", "-addext", "subjectAltName=IP:127.0.0.1,DNS:localhost",
                "-addext", "basicConstraints=critical,CA:FALSE", "-addext", "extendedKeyUsage=serverAuth",
                "-keyout", str(key), "-out", str(cert)], capture_output=True, check=True, timeout=20)
            (args.output / "certificate-generation.stderr.log").write_bytes(generated.stderr)
            (args.output / "public-certificate.pem").write_bytes(cert.read_bytes())
            s3 = harness.ThreadingHTTPServer(("127.0.0.1", 0), harness.s3_handler(objects, s3_events, args.output))
            s3.daemon_threads = True
            tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            tls.load_cert_chain(cert, key)
            s3.socket = tls.wrap_socket(s3.socket, server_side=True)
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
                        "SSL_CERT_FILE": str(cert),
                        "NO_PROXY": "127.0.0.1,localhost,sandbox.localdomain",
                        "no_proxy": "127.0.0.1,localhost,sandbox.localdomain",
                        "AWS_CONFIG_FILE": "/dev/null", "AWS_SHARED_CREDENTIALS_FILE": "/dev/null",
                        "MALLOC_ARENA_MAX": "1"})
            extension_started = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
            with extension_out.open("wb") as stdout, extension_err.open("wb") as stderr:
                extension_process = subprocess.Popen([str(extension)], env=env, stdout=stdout, stderr=stderr)
            if not state.registered.wait(10) or not state.subscribed.wait(10):
                raise RuntimeError("extension failed registration or telemetry subscription")

            correlations = Path("/tmp/granular-correlations")
            correlations.mkdir(parents=True, exist_ok=True)
            (correlations / f"{REQUEST}.json").write_text(json.dumps({"artifact_prefix": PREFIX}))
            state.event_queue.put({"eventType": "INVOKE", "requestId": REQUEST,
                                   "deadlineMs": int(time.time() * 1000) + 60_000})
            wait_next_calls(state, 1, extension_process)

            probe_stdout = subprocess.PIPE
            probe_started = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
            with probe_err.open("wb") as probe_stderr:
                probe_process = subprocess.Popen([str(probe_copy), ATTEMPT, REQUEST, PREFIX],
                                             stdin=subprocess.PIPE, stdout=probe_stdout,
                                             stderr=probe_stderr, text=True, bufsize=1)
            lines = queue.Queue(maxsize=8)
            def read_lines():
                with probe_out.open("wb") as output:
                    for line in probe_process.stdout:
                        if len(line) > 4 * 1024 * 1024:
                            lines.put("__OVERSIZED_LINE__\n")
                            break
                        output.write(line.encode("utf-8"))
                        output.flush()
                        lines.put(line)
                    lines.put(None)
            reader = threading.Thread(target=read_lines, daemon=True)
            reader.start()
            deadline = time.monotonic() + args.timeout_seconds
            first = read_worker_line(lines, worker_transcript, max(1, deadline - time.monotonic()))
            marker = "WORKER_FINISHED "
            if not first.startswith(marker):
                raise RuntimeError("probe did not emit WORKER_FINISHED")
            worker = json.loads(first[len(marker):])
            if worker.get("trace_complete") is not True or worker.get("trace_status") != "complete":
                raise RuntimeError("worker did not receive trace index S3 ACK before runtimeDone")
            if worker.get("heap", {}).get("capacity_bytes") != 16 * 1024 * 1024 \
                    or worker.get("heap", {}).get("denied_allocations") != 0:
                raise RuntimeError("worker fixed heap evidence missing or denied allocations occurred")
            waiting = read_worker_line(lines, worker_transcript, max(1, deadline - time.monotonic()))
            if waiting.strip() != "WORKER_WAITING_FOR_RUNTIME_DONE":
                raise RuntimeError("worker did not hold its PID open for helper sampling")
            if worker.get("worker_pid") != probe_process.pid:
                raise RuntimeError("probe PID does not match helper target identity")

            workspace = Path(f"/tmp/harsh-granular-v3-{ATTEMPT}")
            index = read_json_capped(workspace / "trace/trace-index.json", 4 * 1024 * 1024)
            if index.get("written_events", 0) < 1_000:
                raise RuntimeError("trace index does not contain 1000 representative events")
            if "qualification/local_remote_metadata" not in (index.get("metadata") or {}):
                raise RuntimeError("bounded representative metadata is absent from trace index")
            manifest = validate_manifest(workspace / "trace/helper-trace-artifacts.json")
            result.update({"worker_before_runtime_done": worker,
                           "trace_index_before_runtime_done": index,
                           "helper_manifest_before_runtime_done": manifest,
                           "worker_command_started_utc": probe_started,
                           "manifest_sha256": hashlib.sha256((workspace / "trace/helper-trace-artifacts.json").read_bytes()).hexdigest()})

            # The probe remains live until the exact matching Runtime API
            # runtimeDone event is ingested and the late sampler receipt exists.
            telemetry_batches.append(send_telemetry([
                {"type": "platform.runtimeDone", "record": {"requestId": REQUEST}},
                {"type": "platform.report", "record": {"requestId": REQUEST}},
            ]))
            result["runtime_done_sent_for"] = REQUEST
            receipt_key = f"{PREFIX}/trace/helper-capture-receipt.json"
            stored_receipt = wait_uploaded(objects, receipt_key)
            receipt, verified_uploads, sample_count = validate_receipt(
                stored_receipt["body"], objects, manifest)
            result.update({"late_receipt": receipt,
                           "verified_uploaded_artifacts": verified_uploads,
                           "target_sample_count": sample_count,
                           "target_sample_worker_pid": worker["worker_pid"],
                           "workspace_removed_after_receipt": not workspace.exists()})
            if workspace.exists():
                raise RuntimeError("helper receipt completed without removing attempt workspace")

            probe_process.stdin.write("RUNTIME_DONE\n")
            probe_process.stdin.flush()
            probe_code = probe_process.wait(timeout=10)
            result["probe_exit_code"] = probe_code
            result["probe_command_finished_utc"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
            if probe_code != 0:
                raise RuntimeError(f"worker probe exited {probe_code} after runtimeDone")
            wait_next_calls(state, 2, extension_process)
            state.event_queue.put({"eventType": "SHUTDOWN", "deadlineMs": int(time.time() * 1000) + 15_000})
            try:
                extension_process.wait(timeout=args.timeout_seconds)
            except subprocess.TimeoutExpired:
                raise TimeoutError("extension did not exit after shutdown event")
            result.update({"extension_exit_code": extension_process.returncode,
                           "extension_command_started_utc": extension_started,
                           "extension_command_finished_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                           "runtime_events": state.events,
                           "telemetry_batches": telemetry_batches,
                           "s3_uploaded_keys": [event.get("key") for event in s3_events
                                                if event.get("method") == "PUT"],
                           "s3_events": s3_events,
                           "probe_stdout_lines": worker_transcript,
                           "complete": extension_process.returncode == 0
                               and receipt.get("status") == "COMPLETE"
                               and worker.get("trace_complete") is True,
                           "limitation": "Local native protocol path with mock Runtime, Telemetry, and TLS S3 only; does not measure a combined 64 MiB process policy or certify Lambda deployment.",
                           "finished_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())})
    except Exception as exc:
        error = f"{type(exc).__name__}: {exc}"
        result.update({"complete": False, "error": error,
                       "runtime_events": state.events,
                       "telemetry_batches": telemetry_batches,
                       "s3_events": s3_events,
                       "probe_stdout_lines": worker_transcript})
    finally:
        # On a failed path, give the helper a bounded chance to observe the
        # matching runtime boundary before terminating the target process.
        if probe_process is not None and probe_process.poll() is None:
            try:
                if probe_process.stdin and not probe_process.stdin.closed:
                    probe_process.stdin.write("RUNTIME_DONE\n")
                    probe_process.stdin.flush()
                probe_process.wait(timeout=5)
            except Exception:
                probe_process.kill()
                probe_process.wait(timeout=5)
        if extension_process is not None and extension_process.poll() is None:
            extension_process.kill()
            extension_process.wait(timeout=5)
        # Keep surviving partial evidence before Docker removes its isolated /tmp.
        retained = []
        retained_bytes = 0
        for label, source in (("attempt", Path(f"/tmp/harsh-granular-v3-{ATTEMPT}")),
                              ("platform-spool", Path("/tmp/granular-telemetry-spool")),
                              ("correlations", Path("/tmp/granular-correlations"))):
            if not source.is_dir() or source.is_symlink():
                continue
            for original in sorted(source.rglob("*")):
                if not original.is_file() or original.is_symlink():
                    continue
                size = original.stat().st_size
                if retained_bytes + size > 96 * 1024 * 1024 or len(retained) >= 4096:
                    result["partial_workspace_retention_limit"] = True
                    break
                relative = Path(label) / original.relative_to(source)
                destination = args.output / "surviving-workspace" / relative
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(original, destination)
                with destination.open("rb") as saved:
                    sha = hashlib.file_digest(saved, "sha256").hexdigest()
                retained_bytes += size
                retained.append({"path": str(relative), "bytes": size, "sha256": sha})
        result["surviving_workspace"] = retained
        if probe_process is not None and probe_process.stdout:
            probe_process.stdout.close()
        if extension_process is not None:
            result["extension_stdout_sha256"] = hashlib.sha256(extension_out.read_bytes()).hexdigest() if extension_out.exists() else None
            result["extension_stderr_sha256"] = hashlib.sha256(extension_err.read_bytes()).hexdigest() if extension_err.exists() else None
        if probe_err.exists():
            result["probe_stderr_sha256"] = hashlib.sha256(probe_err.read_bytes()).hexdigest()
        if probe_out.exists():
            result["probe_stdout_sha256"] = hashlib.sha256(probe_out.read_bytes()).hexdigest()
            result["probe_stdout_bytes"] = probe_out.stat().st_size
        if extension_out.exists():
            result["extension_stdout_bytes"] = extension_out.stat().st_size
        if extension_err.exists():
            result["extension_stderr_bytes"] = extension_err.stat().st_size
        if probe_err.exists():
            result["probe_stderr_bytes"] = probe_err.stat().st_size
        result["error"] = error
        result["finished_utc"] = result.get("finished_utc", time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
        result["complete"] = result.get("complete", False) and error is None
        (args.output / "evidence.json").write_text(json.dumps(result, indent=2) + "\n")
        (args.output / "report.json").write_text(json.dumps(result, indent=2) + "\n")
        if s3 is not None:
            s3.shutdown()
            s3.server_close()
            if s3_thread is not None:
                s3_thread.join(timeout=3)
        runtime.shutdown()
        runtime.server_close()
        runtime_thread.join(timeout=3)
    print(json.dumps(result, indent=2))
    return 0 if result.get("complete") else 1


if __name__ == "__main__":
    raise SystemExit(main())
