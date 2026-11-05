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

PHASE_B_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PHASE_B_DIR))
from helper_process_observer import HelperProcessSampler
from validation import validate_remote_trace_index, validate_helper_process_summary
from evidence_copy import copy_failure_files


ATTEMPT = "fixture-remote-attempt-1"
REQUEST = "fixture-remote-request-1"
CAMPAIGN = harness.CAMPAIGN
BUCKET = harness.BUCKET
PREFIX = f"campaigns/{CAMPAIGN}/requests/{REQUEST}"
MAX_MANIFEST_BYTES = 4 * 1024 * 1024
MAX_RECEIPT_BYTES = 512 * 1024
MAX_TRACE_INDEX_BYTES = 16 * 1024 * 1024
MAX_RETAINED_JOURNAL_BYTES = 16 * 1024 * 1024
MAX_ROUNDS = 8


def copy_outer_tls_assets(temp_dir, cert_source, key_source):
    """Copy outer-generated TLS material into the fixture's private tempdir."""
    temp_dir = Path(temp_dir)
    cert = temp_dir / "server-cert.pem"
    key = temp_dir / "server-key.pem"
    shutil.copyfile(cert_source, cert)
    shutil.copyfile(key_source, key)
    return cert, key


def round_identity(round_number, fault_case=None):
    if fault_case is not None:
        if round_number != 1:
            raise ValueError("fault injection supports one round only")
        safe_fault = fault_case.replace("_", "-")
        attempt = f"{ATTEMPT}-fault-{safe_fault}"
        request = f"{REQUEST}-fault-{safe_fault}"
        return attempt, request, f"campaigns/{CAMPAIGN}/faults/{fault_case}/{attempt}"
    if round_number == 1:
        return ATTEMPT, REQUEST, PREFIX
    attempt = f"{ATTEMPT}-r{round_number}"
    request = f"{REQUEST}-r{round_number}"
    return attempt, request, f"{PREFIX}/round-{round_number}"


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


def wait_helper_receipt_settled(request, process, timeout=10, allow_incomplete=False):
    """Wait until the helper actor consumed the receipt upload ACK before next Begin."""
    deadline = time.monotonic() + timeout
    status_path = Path("/tmp/granular-telemetry-status.json")
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError(f"extension exited before helper settled receipt: {process.returncode}")
        if status_path.is_file():
            status = read_json_capped(status_path, 2 * 1024 * 1024)
            if request in status.get("helper_capture_incomplete_requests", []):
                if allow_incomplete:
                    return status
                raise RuntimeError(f"helper settled {request} as incomplete")
            if request in status.get("helper_capture_complete_requests", []):
                return status
        time.sleep(0.025)
    raise TimeoutError(f"helper did not settle receipt for {request}")


def validate_manifest(path, attempt=ATTEMPT, request=REQUEST, prefix=PREFIX,
                      trace_complete=True, fault_case=None):
    manifest = read_json_capped(path, MAX_MANIFEST_BYTES)
    for field, expected in (("attempt_id", attempt), ("aws_request_id", request),
                            ("artifact_prefix", prefix)):
        if manifest.get(field) != expected:
            raise ValueError(f"helper trace manifest identity mismatch: {field}")
    if manifest.get("trace_complete") is not trace_complete:
        raise ValueError("helper trace manifest completeness differs from expected outcome")
    if manifest.get("fault_case") != fault_case:
        raise ValueError("helper trace manifest fault identity mismatch")
    collector = manifest.get("collector_s3_status")
    if not isinstance(collector, dict) or (trace_complete and collector.get("complete") is not True):
        raise ValueError("collector S3 journal status is missing or incomplete")
    artifacts = manifest.get("artifacts")
    if not isinstance(artifacts, list) or not artifacts:
        raise ValueError("helper manifest has no artifact references")
    keys = set()
    for artifact in artifacts:
        if not isinstance(artifact, dict):
            raise ValueError("malformed helper artifact reference")
        key, digest, size, reference = (artifact.get("key"), artifact.get("sha256"),
                                        artifact.get("bytes"), artifact.get("artifact_reference"))
        if (not isinstance(key, str) or not key.startswith(prefix + "/")
                or not isinstance(digest, str) or len(digest) != 64
                or not isinstance(size, int) or size < 0
                or not isinstance(reference, str) or not reference):
            raise ValueError("helper artifact ref lacks key/hash/size/upload acknowledgment")
        if key in keys:
            raise ValueError("duplicate key in helper artifact refs")
        keys.add(key)
    required_suffixes = ["/trace/trace-index.json", "/trace/chunks.jsonl",
                         "/trace/uploads.jsonl", "/trace/collector-s3.jsonl",
                         "/trace/retained-chunks.jsonl"]
    if trace_complete:
        required_suffixes.append("/trace/finalization.json")
    missing = [suffix for suffix in required_suffixes if not any(key.endswith(suffix) for key in keys)]
    if missing:
        raise ValueError(f"helper manifest missing required artifact refs: {missing}")
    return manifest


def validate_receipt(encoded, objects, manifest, attempt=ATTEMPT, request=REQUEST,
                     prefix=PREFIX, worker_pid=None, worker_start_ticks=None,
                     fault_case=None):
    if len(encoded) > MAX_RECEIPT_BYTES:
        raise ValueError("helper receipt exceeds cap")
    receipt = json.loads(encoded)
    expected = {"attempt_id": attempt, "aws_request_id": request,
                "artifact_prefix": prefix}
    for field, value in expected.items():
        if receipt.get(field) != value:
            raise ValueError(f"late helper receipt identity mismatch: {field}")
    if not expected_receipt_outcomes(receipt, fault_case):
        raise ValueError("late helper receipt outcomes differ from expected fault/normal result")
    retained_count = receipt.get("retained_chunk_count")
    if fault_case is not None and (receipt.get("retained_chunks_complete") is not True
                                   or type(retained_count) is not int or retained_count <= 0):
        raise ValueError("fault receipt lacks complete raw retained chunk evidence")
    if receipt.get("worker_pid", 0) <= 0 or receipt.get("worker_start_ticks", 0) <= 0:
        raise ValueError("late helper receipt lacks worker incarnation")
    if worker_pid is not None and receipt["worker_pid"] != worker_pid:
        raise ValueError("worker PID changed between sequential captures")
    if worker_start_ticks is not None and receipt["worker_start_ticks"] != worker_start_ticks:
        raise ValueError("worker start identity changed between sequential captures")
    if receipt.get("collector_s3_status") != manifest.get("collector_s3_status"):
        raise ValueError("receipt and pre-runtimeDone collector status differ")
    artifacts = receipt.get("artifacts")
    if not isinstance(artifacts, list) or len(artifacts) > 64:
        raise ValueError("receipt artifact list invalid")
    by_key = {item.get("key"): item for item in artifacts if isinstance(item, dict)}
    required = {f"{prefix}/trace/target-process.jsonl",
                f"{prefix}/trace/chunks.jsonl",
                f"{prefix}/trace/uploads.jsonl",
                f"{prefix}/trace/collector-s3.jsonl",
                f"{prefix}/trace/trace-index.json",
                f"{prefix}/trace/helper-trace-artifacts.json"}
    if receipt["trace_complete"]:
        required.add(f"{prefix}/trace/finalization.json")
    if "retained_chunks_complete" in receipt:
        required.add(f"{prefix}/trace/retained-chunks.jsonl")
    if not required <= set(by_key):
        raise ValueError("late receipt omitted sampler or trace journal artifacts")
    actual_uploads = {}
    for key, reference in by_key.items():
        if not key.startswith(prefix + "/") or not reference.get("artifact_reference"):
            raise ValueError("receipt has invalid artifact key or missing upload ACK")
        with harness.objects_lock:
            stored = objects.get(key)
        if stored is None:
            raise ValueError(f"mock S3 lacks receipt artifact {key}")
        body = stored["body"]
        if len(body) != reference.get("bytes") or hashlib.sha256(body).hexdigest() != reference.get("sha256"):
            raise ValueError(f"uploaded object differs from receipt identity: {key}")
        actual_uploads[key] = {"bytes": len(body), "sha256": hashlib.sha256(body).hexdigest()}
    sample_bytes = objects[f"{prefix}/trace/target-process.jsonl"]["body"]
    sample_lines = [json.loads(line) for line in sample_bytes.splitlines() if line]
    if not sample_lines:
        raise ValueError("target sampler archive has no rows")
    pid, start_ticks = receipt["worker_pid"], receipt["worker_start_ticks"]
    for sample in sample_lines:
        target = sample.get("target", {})
        if target.get("pid") != pid or target.get("expected_start_ticks") != start_ticks:
            raise ValueError("target sampler row does not name the live worker incarnation")
        if not isinstance(sample.get("sampler_pid"), int) or sample["sampler_pid"] == pid:
            raise ValueError("target sampler row lacks distinct helper PID")
        if (sample.get("clock_domain") != (receipt.get("sampler_summary") or {}).get("clock_domain")
                or sample.get("utc_anchor_ns") != (receipt.get("sampler_summary") or {}).get("utc_anchor_ns")):
            raise ValueError("target sampler row clock does not match helper summary")
    summary = receipt.get("sampler_summary") or {}
    if summary.get("samples") != len(sample_lines) or summary.get("complete") is not True:
        raise ValueError("sampler summary does not match uploaded sample rows")
    if (not isinstance(summary.get("sampler_pid"), int)
            or isinstance(summary.get("sampler_pid"), bool)
            or summary["sampler_pid"] <= 0):
        raise ValueError("sampler summary lacks helper PID")
    for sample in sample_lines:
        if (sample.get("schema_version") != 4
                or sample.get("sampler_pid") != summary["sampler_pid"]):
            raise ValueError("sample schema/helper PID differs from sampler summary")
    helper_capture.validate_receipt(
        {"attempt_id": attempt, "artifact_prefix": prefix, "artifact_bucket": BUCKET},
        {"request_id": request, "resources": {"availability": "HELPER_PENDING_RUNTIME_DONE"}},
        receipt,
    )
    return receipt, actual_uploads, len(sample_lines)


def expected_receipt_outcomes(receipt, fault_case=None):
    expected = ({"status": "INCOMPLETE", "trace_complete": False,
                 "resources_complete": True, "archive_complete": True,
                 "final_workspace_cleanup": False}
                if fault_case is not None else
                {"status": "COMPLETE", "trace_complete": True,
                 "resources_complete": True, "archive_complete": True,
                 "final_workspace_cleanup": True})
    boolean_fields = {"trace_complete", "resources_complete", "archive_complete",
                      "final_workspace_cleanup"}
    return all(
        (type(receipt.get(field)) is bool if field in boolean_fields else True)
        and receipt.get(field) == value
        for field, value in expected.items())


def audit_fault_retention(output, objects, s3_events, workspace, prefix):
    """Verify retained journal, exact raw object bytes, and mock PUT identities."""
    journal_key = f"{prefix}/trace/retained-chunks.jsonl"
    index_key = f"{prefix}/trace/trace-index.json"
    with harness.objects_lock:
        journal = objects.get(journal_key)
        index_object = objects.get(index_key)
    if journal is None or index_object is None:
        raise ValueError("fault archive lacks retained journal or trace index")
    if (len(journal["body"]) > MAX_RETAINED_JOURNAL_BYTES
            or len(index_object["body"]) > MAX_TRACE_INDEX_BYTES):
        raise ValueError("fault archive retention journal or index exceeds its cap")
    for key, item in ((journal_key, journal), (index_key, index_object)):
        body = item["body"]
        digest = hashlib.sha256(body).hexdigest()
        if item.get("sha256") != digest:
            raise ValueError(f"fault archive object hash differs from stored body: {key}")
        if not any(event.get("method") == "PUT" and event.get("key") == key
                   and event.get("bytes") == len(body) and event.get("sha256") == digest
                   for event in s3_events):
            raise ValueError(f"mock PUT identity missing for fault archive object {key}")
    audit_dir = output / "fault-retention-audit"
    audit_dir.mkdir(parents=True, exist_ok=True)
    journal_path = audit_dir / "retained-chunks.jsonl"
    journal_path.write_bytes(journal["body"])
    (audit_dir / "trace-index.json").write_bytes(index_object["body"])
    index = json.loads(index_object["body"])
    request = {"artifact_prefix": prefix, "artifact_bucket": BUCKET}
    audit, references = helper_capture.audit_retained_chunks(journal_path, index, request)
    if not audit.get("complete"):
        raise ValueError(f"fault retained-chunk audit incomplete: {audit.get('errors')}")
    verified = []
    for reference in references:
        key = reference["key"]
        with harness.objects_lock:
            stored = objects.get(key)
        if stored is None:
            raise ValueError(f"mock S3 lacks retained raw chunk {key}")
        body = stored["body"]
        digest = hashlib.sha256(body).hexdigest()
        if len(body) != reference["bytes"] or digest != reference["sha256"]:
            raise ValueError(f"retained raw bytes differ from journal identity: {key}")
        matching_put = [event for event in s3_events
                        if event.get("method") == "PUT" and event.get("key") == key]
        if not any(event.get("bytes") == len(body) and event.get("sha256") == digest
                   for event in matching_put):
            raise ValueError(f"mock PUT identity missing for retained chunk {key}")
        filename = key.rsplit("/", 1)[-1]
        if "/retained-chunks/" in key:
            ordinal = int(filename[:8])
        else:
            ordinal = int(filename.removeprefix("chunk-").removesuffix(".gtrace"))
        indexed = next((chunk for chunk in index["chunks"]
                        if chunk.get("ordinal") == ordinal), None)
        if indexed is None:
            raise ValueError(f"retained raw reference has no indexed ordinal: {key}")
        original = workspace / "trace" / indexed["filename"]
        if original.is_file():
            raw = original.read_bytes()
            if len(raw) != len(body) or hashlib.sha256(raw).hexdigest() != digest or raw != body:
                raise ValueError(f"retained raw upload differs from original chunk bytes: {key}")
        elif not key.endswith("/" + indexed["filename"]):
            raise ValueError(f"retained original chunk disappeared before independent comparison: {key}")
        verified.append({"key": key, "bytes": len(body), "sha256": digest,
                         "put_count": len(matching_put), "original_file_compared": original.is_file()})
    return {"audit": audit, "journal_bytes": len(journal["body"]),
            "journal_sha256": hashlib.sha256(journal["body"]).hexdigest(),
            "verified_raw_uploads": verified}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", required=True, type=Path, help="native telemetry extension binary")
    parser.add_argument("--launcher-binary", required=True, type=Path, help="reviewed static 40 MiB launcher ELF")
    parser.add_argument("--probe-binary", required=True, type=Path, help="native remote-trace-probe binary")
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--source-root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--timeout-seconds", type=int, default=90)
    parser.add_argument("--rounds", type=int, default=2,
                        help=f"sequential captures in one worker/helper process (1..{MAX_ROUNDS})")
    parser.add_argument("--fault-case", choices=("collector_sink_failure", "trace_cap"),
                        help="inject one bounded worker trace fault and audit raw retention")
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
    if args.fault_case is None and args.rounds != 2:
        parser.error("healthy Phase B requires exactly two same-process rounds")
    if args.fault_case is not None and args.rounds != 1:
        parser.error("fault Phase B requires exactly one round")
    if args.fault_case is not None and args.rounds != 1:
        parser.error("fault injection supports one round only")
    extension = args.binary.resolve(strict=True)
    launcher = args.launcher_binary.resolve(strict=True)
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
    optional_query_probe = repo / "src/bin/remote_query_probe.rs"
    if optional_query_probe.is_file():
        source_paths.append(optional_query_probe)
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
    synthetic_probe_source = PHASE_B_DIR / "probe/src/bin/remote_trace_probe.rs"
    if synthetic_probe_source.is_symlink() or not synthetic_probe_source.is_file():
        raise FileNotFoundError("Phase B synthetic probe source is missing or unsafe")
    probe_snapshot = args.output / "source-snapshot/candidate/probe/src/bin/remote_trace_probe.rs"
    probe_snapshot.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(synthetic_probe_source, probe_snapshot)
    snapshots.append({"path": "candidate/probe/src/bin/remote_trace_probe.rs",
                      "bytes": synthetic_probe_source.stat().st_size,
                      "sha256": hashlib.sha256(synthetic_probe_source.read_bytes()).hexdigest()})
    extension_copy = args.output / "telemetry-extension.bin"
    probe_copy = args.output / "remote-trace-probe.bin"
    shutil.copyfile(extension, extension_copy)
    shutil.copyfile(probe, probe_copy)
    probe_copy.chmod(0o755)

    for fixed in ("/tmp/granular-telemetry-spool", "/tmp/granular-telemetry-status.json",
                  harness.SOCKET_PATH if hasattr(harness, "SOCKET_PATH") else "/tmp/granular-worker-chunk-upload.sock",
                  "/tmp/granular-correlations"):
        path = Path(fixed)
        if path.is_dir() and not path.is_symlink():
            shutil.rmtree(path)
        elif path.exists() or path.is_symlink():
            path.unlink()
    for round_number in range(1, args.rounds + 1):
        attempt, _, _ = round_identity(round_number, args.fault_case)
        path = Path(f"/tmp/harsh-granular-v3-{attempt}")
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
    helper_sampler = None
    helper_observation = None
    probe_process = None
    reader_thread = None
    current_round = 1
    telemetry_batches = []
    worker_transcript = []
    error = None
    first_attempt, first_request, first_prefix = round_identity(1, args.fault_case)
    probe_command = [str(probe_copy), first_attempt, first_request, first_prefix,
                     "--rounds", str(args.rounds)]
    if args.fault_case is not None:
        probe_command.extend(["--fault-case", args.fault_case])
    result = {"schema_version": 1,
              "scope": "LOCAL_NATIVE_REMOTE_TRACE_PROTOCOL_ONLY",
              "qualification_state": "UNQUALIFIED_FOR_COMBINED_64_MIB",
              "requested_rounds": args.rounds,
              "fault_case": args.fault_case,
              "sequential_rounds": [],
              "used_real_aws_credentials": False,
              "s3_endpoint_scope": "mock TLS S3 server on container loopback; fixture placeholder credentials only",
              "extension_command": [str(extension)],
              "probe_command": probe_command,
              "source_snapshots": snapshots,
              "fixture_sha256": hashlib.sha256(fixture_path.read_bytes()).hexdigest(),
              "fixture_source_generation": "PHASE_B_ASYNC_COMMITTER_CANDIDATE_ONLY",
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
            cert_source_value = os.environ.get("QUALIFICATION_TLS_CERTIFICATE")
            key_source_value = os.environ.get("QUALIFICATION_TLS_PRIVATE_KEY")
            setup_receipt_value = os.environ.get("QUALIFICATION_TLS_SETUP_RECEIPT")
            if not cert_source_value or not key_source_value or not setup_receipt_value:
                raise RuntimeError("outer-generated TLS certificate, key, and setup receipt are required")
            cert_source, key_source, setup_source = map(Path, (
                cert_source_value, key_source_value, setup_receipt_value))
            if any(path.is_symlink() or not path.is_file()
                   for path in (cert_source, key_source, setup_source)):
                raise FileNotFoundError("outer TLS fixture inputs must be regular non-symlink files")
            setup_metadata = read_json_capped(setup_source, 64 * 1024)
            cert_hash = hashlib.sha256(cert_source.read_bytes()).hexdigest()
            key_hash = hashlib.sha256(key_source.read_bytes()).hexdigest()
            if (setup_metadata.get("status") != "OUTER_GUEST_OPENSSL_TLS_ASSETS_READY"
                    or setup_metadata.get("public_certificate_sha256") != cert_hash
                    or setup_metadata.get("test_private_key_sha256") != key_hash):
                raise RuntimeError("outer TLS setup receipt does not bind certificate/key bytes")
            cert, key = copy_outer_tls_assets(temp, cert_source, key_source)
            tls_setup = {
                "mode": "PREGENERATED_IN_SEALED_OUTER_GUEST",
                "setup_receipt_path": str(setup_source),
                "setup_receipt_sha256": hashlib.sha256(setup_source.read_bytes()).hexdigest(),
                "public_certificate_sha256": cert_hash,
                "test_private_key_sha256": key_hash,
                "private_key_archived": False,
            }
            result["tls_setup"] = tls_setup
            (args.output / "public-certificate.pem").write_bytes(cert.read_bytes())
            (args.output / "certificate-generation.stderr.log").write_bytes(
                b"openssl certificate generation was performed in the isolated outer guest; "
                b"see outer-openssl-setup.json\n")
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
                extension_process = subprocess.Popen([str(launcher)], env=env, stdout=stdout, stderr=stderr)
            if not state.registered.wait(10) or not state.subscribed.wait(10):
                raise RuntimeError("extension failed registration or telemetry subscription")
            # The launcher execs the helper in place after setting RLIMIT_AS.
            # Wait for runtime registration before the first /proc snapshot so
            # the observer reads the helper's exact fixed limit, not launcher setup.
            helper_sampler = HelperProcessSampler(extension_process.pid)
            result["helper_process_identity"] = {
                "launcher_exec_pid": extension_process.pid,
                "launcher_binary_path": str(launcher),
                "helper_binary_path": str(extension),
                "start_ticks": helper_sampler.start_ticks,
                "launches_helper_via_exec": True,
            }

            correlations = Path("/tmp/granular-correlations")
            correlations.mkdir(parents=True, exist_ok=True)
            first_attempt, first_request, first_prefix = round_identity(1, args.fault_case)
            (correlations / f"{first_request}.json").write_text(json.dumps({"artifact_prefix": first_prefix}))
            state.event_queue.put({"eventType": "INVOKE", "requestId": first_request,
                                   "deadlineMs": int(time.time() * 1000) + 60_000})
            wait_next_calls(state, 1, extension_process)

            probe_stdout = subprocess.PIPE
            probe_started = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
            with probe_err.open("wb") as probe_stderr:
                probe_process = subprocess.Popen(probe_command,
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
            reader_thread = threading.Thread(target=read_lines, daemon=True)
            reader_thread.start()
            round_results = []
            worker_identity = None
            helper_pid = None
            sampler_domains = set()
            previous_metadata_keys = set()
            for round_number in range(1, args.rounds + 1):
                current_round = round_number
                attempt, request, prefix = round_identity(round_number, args.fault_case)
                deadline = time.monotonic() + args.timeout_seconds
                line = read_worker_line(lines, worker_transcript, max(1, deadline - time.monotonic()))
                marker = "WORKER_FINISHED "
                if not line.startswith(marker):
                    raise RuntimeError(f"probe did not emit WORKER_FINISHED for round {round_number}")
                worker = json.loads(line[len(marker):])
                expected_trace_complete = args.fault_case is None
                if worker.get("round", round_number) != round_number \
                        or worker.get("trace_complete") is not expected_trace_complete \
                        or (expected_trace_complete and worker.get("trace_status") != "complete") \
                        or (not expected_trace_complete and worker.get("trace_status") == "complete"):
                    raise RuntimeError(f"worker trace outcome differs from round {round_number} expectation")
                if args.fault_case is not None and worker.get("fault_case") != args.fault_case:
                    raise RuntimeError("worker did not report the requested injected fault")
                if args.fault_case is not None:
                    requested_events = 50_000 if args.fault_case == "trace_cap" else 1_000
                    if (worker.get("attempted_event_count") != requested_events
                            or not isinstance(worker.get("written_event_count"), int)
                            or worker["written_event_count"] <= 0):
                        raise RuntimeError("fault probe did not report its bounded attempted and written event counts")
                if (worker.get("attempt_id", attempt) != attempt
                        or worker.get("request_id", request) != request
                        or worker.get("artifact_prefix", prefix) != prefix):
                    raise RuntimeError(f"worker round {round_number} identity mismatch")
                if worker.get("heap", {}).get("capacity_bytes") != 16 * 1024 * 1024 \
                        or worker.get("heap", {}).get("denied_allocations") != 0:
                    raise RuntimeError("worker fixed heap evidence missing or denied allocations occurred")
                current_identity = (worker.get("worker_pid"), worker.get("worker_start_ticks"))
                if worker_identity is None:
                    worker_identity = current_identity
                elif current_identity != worker_identity:
                    raise RuntimeError("worker PID/start identity changed between rounds")
                if current_identity[0] != probe_process.pid:
                    raise RuntimeError("probe PID does not match helper target identity")

                waiting = read_worker_line(lines, worker_transcript, max(1, deadline - time.monotonic()))
                expected_wait = ("WORKER_WAITING_FOR_RUNTIME_DONE" if args.rounds == 1 else
                                 f"WORKER_WAITING_FOR_RUNTIME_DONE round={round_number}")
                if waiting.strip() != expected_wait:
                    raise RuntimeError(f"worker did not hold its PID for helper sampling round {round_number}")

                workspace = Path(f"/tmp/harsh-granular-v3-{attempt}")
                index = read_json_capped(workspace / "trace/trace-index.json", 4 * 1024 * 1024)
                local_durable_events = index.get("written_events")
                if type(local_durable_events) is not int:
                    raise RuntimeError(f"round {round_number} local trace index lacks durable event count")
                if args.fault_case is None and local_durable_events < 50_000:
                    raise RuntimeError(f"round {round_number} lacks the 50,000-event pressure set")
                if args.fault_case is not None and not 0 < local_durable_events < 50_000:
                    raise RuntimeError("trace-cap fault did not preserve a nonempty shorter durable prefix")
                chunks = index.get("chunks") or []
                if not chunks or chunks[0].get("first_sequence") != 0:
                    raise RuntimeError(f"round {round_number} trace sequence did not restart at zero")
                metadata = index.get("metadata") or {}
                if args.fault_case is None:
                    metadata_key = ("qualification/local_remote_metadata" if round_number == 1 else
                                    f"qualification/local_remote_metadata/round-{round_number}")
                    if metadata_key not in metadata:
                        raise RuntimeError(f"round {round_number} metadata is absent")
                    leaked = previous_metadata_keys.intersection(metadata)
                    if leaked:
                        raise RuntimeError(f"previous-round metadata leaked into round {round_number}: {sorted(leaked)}")
                    previous_metadata_keys.add(metadata_key)
                manifest_path = workspace / "trace/helper-trace-artifacts.json"
                manifest = validate_manifest(manifest_path, attempt, request, prefix,
                                             expected_trace_complete, args.fault_case)
                manifest_hash = hashlib.sha256(manifest_path.read_bytes()).hexdigest()

                # Keep the worker alive until this exact invocation's runtimeDone,
                # helper sampler receipt, and archive cleanup are all verified.
                helper_sampler.mark(f"round_{round_number}_runtime_done_sent")
                telemetry_batches.append(send_telemetry([
                    {"type": "platform.runtimeDone", "record": {"requestId": request}},
                    {"type": "platform.report", "record": {"requestId": request}},
                ]))
                receipt_key = f"{prefix}/trace/helper-capture-receipt.json"
                stored_receipt = wait_uploaded(objects, receipt_key)
                helper_status = wait_helper_receipt_settled(
                    request, extension_process, allow_incomplete=args.fault_case is not None)
                receipt_sha = hashlib.sha256(stored_receipt["body"]).hexdigest()
                receipt_put = next((event for event in s3_events
                                    if event.get("method") == "PUT" and event.get("key") == receipt_key), {})
                if (stored_receipt.get("sha256") != receipt_sha
                        or receipt_put.get("sha256") != receipt_sha
                        or receipt_put.get("bytes") != len(stored_receipt["body"])):
                    raise RuntimeError(f"round {round_number} receipt body hash differs from stored object metadata")
                receipt, verified_uploads, sample_count = validate_receipt(
                    stored_receipt["body"], objects, manifest, attempt, request, prefix,
                    worker_identity[0], worker_identity[1], args.fault_case)
                helper_sampler.mark(f"round_{round_number}_receipt_received")
                remote_index_key = f"{prefix}/trace/trace-index.json"
                remote_index_obj = objects.get(remote_index_key)
                if not isinstance(remote_index_obj, dict) or not isinstance(remote_index_obj.get("body"), bytes):
                    raise RuntimeError("uploaded trace index body missing")
                remote_index = json.loads(remote_index_obj["body"])
                index_validation = validate_remote_trace_index(
                    remote_index, expected_attempted_events=50_000,
                    expected_complete=args.fault_case is None,
                    require_multichunk=args.fault_case is None)
                clock_domain = (receipt.get("sampler_summary") or {}).get("clock_domain")
                if not isinstance(clock_domain, str) or clock_domain in sampler_domains:
                    raise RuntimeError("helper resource clock domain was reused between rounds")
                sampler_domains.add(clock_domain)
                current_helper_pid = receipt["sampler_summary"]["sampler_pid"]
                if helper_pid is None:
                    helper_pid = current_helper_pid
                elif current_helper_pid != helper_pid:
                    raise RuntimeError("helper PID changed between sequential captures")
                if args.fault_case is None and workspace.exists():
                    raise RuntimeError(f"round {round_number} receipt completed without workspace cleanup")
                if args.fault_case is not None and not workspace.is_dir():
                    raise RuntimeError("fault capture did not retain the partial worker workspace")
                retention_result = None
                if args.fault_case is not None:
                    retention_result = audit_fault_retention(
                        args.output, objects, s3_events, workspace, prefix)
                round_result = {"round": round_number, "attempt_id": attempt,
                                "request_id": request, "artifact_prefix": prefix,
                                "worker_before_runtime_done": worker,
                                "trace_index_before_runtime_done": index,
                                "helper_manifest_before_runtime_done": manifest,
                                "manifest_sha256": manifest_hash,
                                "runtime_done_sent_for": request,
                                "helper_receipt_settled": request in (
                                    helper_status.get("helper_capture_complete_requests", [])
                                    + helper_status.get("helper_capture_incomplete_requests", [])),
                                "helper_receipt_incomplete": request in helper_status.get(
                                    "helper_capture_incomplete_requests", []),
                                "late_receipt": receipt,
                                "receipt_sha256": receipt_sha,
                                "verified_uploaded_artifacts": verified_uploads,
                                "target_sample_count": sample_count,
                                "workspace_removed_after_receipt": not workspace.exists(),
                                "partial_workspace_retained": workspace.is_dir(),
                                "retention_integrity": retention_result,
                                "retained_workspace_trace_files": sorted(
                                    path.name for path in (workspace / "trace").glob("chunk-*.gtrace"))
                                    if args.fault_case is not None else []}
                round_result["uploaded_trace_index_validation"] = index_validation
                helper_sampler.mark(f"round_{round_number}_artifacts_validated")
                round_results.append(round_result)

                release = "RUNTIME_DONE" if args.rounds == 1 else f"RUNTIME_DONE {round_number}"
                probe_process.stdin.write(release + "\n")
                probe_process.stdin.flush()
                if round_number < args.rounds:
                    current_round = round_number + 1
                    next_attempt, next_request, next_prefix = round_identity(round_number + 1, args.fault_case)
                    (correlations / f"{next_request}.json").write_text(json.dumps({"artifact_prefix": next_prefix}))
                    state.event_queue.put({"eventType": "INVOKE", "requestId": next_request,
                                           "deadlineMs": int(time.time() * 1000) + 60_000})
                    wait_next_calls(state, round_number + 1, extension_process)

            probe_code = probe_process.wait(timeout=10)
            result["probe_exit_code"] = probe_code
            result["probe_command_finished_utc"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
            if probe_code != 0:
                raise RuntimeError(f"worker probe exited {probe_code} after runtimeDone")
            wait_next_calls(state, args.rounds + 1, extension_process)
            helper_sampler.announce_expected_exit(tuple(range(1, args.rounds + 1)))
            state.event_queue.put({"eventType": "SHUTDOWN", "deadlineMs": int(time.time() * 1000) + 15_000})
            try:
                extension_process.wait(timeout=args.timeout_seconds)
            except subprocess.TimeoutExpired:
                raise TimeoutError("extension did not exit after shutdown event")
            if helper_sampler is not None:
                helper_sampler.confirm_parent_exit(extension_process.pid, extension_process.returncode)
                helper_observation = helper_sampler.stop()
            else:
                helper_observation = None
            if helper_observation is None:
                raise RuntimeError("helper process observer unavailable")
            # Preserve the measured samples and completed round evidence even if
            # strict observer validation rejects the terminal sampling record.
            result["helper_process_observation"] = helper_observation
            result["sequential_rounds"] = round_results
            result["extension_exit_code"] = extension_process.returncode
            if extension_process.returncode != 0:
                raise RuntimeError(f"extension exited {extension_process.returncode} after shutdown")
            helper_process_validation = validate_helper_process_summary(
                helper_observation, required_rounds=tuple(range(1, args.rounds + 1)),
                require_expected_exit=True)
            result["helper_process_validation"] = helper_process_validation
            result.update({"extension_exit_code": extension_process.returncode,
                           "extension_command_started_utc": extension_started,
                           "extension_command_finished_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                           "runtime_events": state.events,
                           "telemetry_batches": telemetry_batches,
                           "s3_uploaded_keys": [event.get("key") for event in s3_events
                                                if event.get("method") == "PUT"],
                           "s3_events": s3_events,
                           "probe_stdout_lines": worker_transcript,
                           "sequential_rounds": round_results,
                           "worker_identity_same_across_rounds": len({(item["worker_before_runtime_done"].get("worker_pid"), item["worker_before_runtime_done"].get("worker_start_ticks")) for item in round_results}) == 1,
                           "helper_pid_same_across_rounds": helper_pid is not None and all(
                               item["late_receipt"].get("sampler_summary", {}).get("sampler_pid") == helper_pid
                               for item in round_results),
                           "sampler_clock_domains_distinct": len(sampler_domains) == args.rounds,
                           "complete": extension_process.returncode == 0
                               and len(round_results) == args.rounds
                               and len(sampler_domains) == args.rounds
                               and (all(item["late_receipt"].get("status") == "COMPLETE"
                                        and item["worker_before_runtime_done"].get("trace_complete") is True
                                        for item in round_results) if args.fault_case is None else
                                    all(item["late_receipt"].get("status") == "INCOMPLETE"
                                        and item["late_receipt"].get("trace_complete") is False
                                        and item["late_receipt"].get("resources_complete") is True
                                        and item["late_receipt"].get("archive_complete") is True
                                        and item["late_receipt"].get("final_workspace_cleanup") is False
                                        and item["retention_integrity"]["audit"].get("complete") is True
                                        and item["helper_receipt_settled"]
                                        and item["helper_receipt_incomplete"]
                                        and item["partial_workspace_retained"]
                                        for item in round_results)),
                           "limitation": "Local native protocol path with mock Runtime, Telemetry, and TLS S3 only; does not measure a combined 64 MiB process policy or certify Lambda deployment.",
                           "finished_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())})
            if round_results:
                first_round = round_results[0]
                result.update({"worker_before_runtime_done": first_round["worker_before_runtime_done"],
                               "trace_index_before_runtime_done": first_round["trace_index_before_runtime_done"],
                               "helper_manifest_before_runtime_done": first_round["helper_manifest_before_runtime_done"],
                               "worker_command_started_utc": probe_started,
                               "manifest_sha256": first_round["manifest_sha256"],
                               "runtime_done_sent_for": first_round["request_id"],
                               "late_receipt": first_round["late_receipt"],
                               "verified_uploaded_artifacts": first_round["verified_uploaded_artifacts"],
                               "target_sample_count": first_round["target_sample_count"],
                               "target_sample_worker_pid": worker_identity[0],
                               "workspace_removed_after_receipt": first_round["workspace_removed_after_receipt"]})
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
                    release = ("RUNTIME_DONE" if args.rounds == 1
                               else f"RUNTIME_DONE {current_round}")
                    probe_process.stdin.write(release + "\n")
                    probe_process.stdin.flush()
                probe_process.wait(timeout=5)
            except Exception:
                probe_process.kill()
                probe_process.wait(timeout=5)
        if extension_process is not None and extension_process.poll() is None:
            extension_process.kill()
            extension_process.wait(timeout=5)
        if helper_sampler is not None and helper_observation is None:
            try:
                helper_observation = helper_sampler.stop()
                result["helper_process_observation"] = helper_observation
            except Exception as sample_error:
                result["helper_process_observation_error"] = f"{type(sample_error).__name__}: {sample_error}"
        if reader_thread is not None:
            reader_thread.join(timeout=5)
            result["probe_stdout_reader_finished"] = not reader_thread.is_alive()
        # Keep surviving partial evidence before Docker removes its isolated /tmp.
        attempt_sources = [
            (f"attempt-{number}", Path(f"/tmp/harsh-granular-v3-{round_identity(number, args.fault_case)[0]}"))
            for number in range(1, args.rounds + 1)
        ]
        try:
            retained = copy_failure_files(
                (*attempt_sources,
                 ("platform-spool", Path("/tmp/granular-telemetry-spool")),
                 ("correlations", Path("/tmp/granular-correlations"))),
                args.output / "surviving-workspace",
                max_bytes=96 * 1024 * 1024,
                max_files=4096)
            result["surviving_workspace"] = retained
            result["surviving_workspace_bytes"] = sum(row["bytes"] for row in retained)
        except Exception as preserve_error:
            result["surviving_workspace"] = []
            result["surviving_workspace_error"] = (
                f"{type(preserve_error).__name__}: {preserve_error}")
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
