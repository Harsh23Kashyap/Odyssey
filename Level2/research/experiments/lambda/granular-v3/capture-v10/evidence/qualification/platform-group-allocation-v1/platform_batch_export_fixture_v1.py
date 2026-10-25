"""Exercise a real two-event platform batch through the capped helper and TLS mock S3."""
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
import tempfile
import threading
import time
from urllib.request import ProxyHandler, Request, build_opener
from urllib.parse import urlsplit

import exporter_memory_fixture as harness
import helper_capture
import re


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
CONTAINER_IMAGE = "python@sha256:2ed6491b93cd49272ee6de2b5a38440c3448360322c089fc23e370722d74179d"
DEFAULT_CA_BUNDLE = Path("/etc/ssl/certs/ca-certificates.crt")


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


def proc_memory_sample(pid):
    """Bounded helper observation pinned to the live PID and namespace chain."""
    proc = Path(f"/proc/{pid}")
    start_before = read_proc_start_ticks(proc / "stat")
    with (proc / "status").open("rb") as stream:
        raw = stream.read(16 * 1024 + 1)
    if len(raw) > 16 * 1024:
        raise RuntimeError("helper proc status exceeded 16 KiB observation bound")
    status = raw.decode("ascii")
    values = parse_proc_memory_status(status)
    nspid = parse_nspid(status)
    exe = os.readlink(proc / "exe")
    start_after = read_proc_start_ticks(proc / "stat")
    if start_before is None or start_before != start_after:
        raise RuntimeError("helper PID start_ticks changed during bounded identity observation")
    if nspid is None or nspid[-1] != pid:
        raise RuntimeError("helper NSpid chain does not end in spawned namespace PID")
    return {"monotonic_ns": time.monotonic_ns(), "pid": pid, **values,
            "start_ticks": start_before, "nspid_hierarchy": nspid, "exe": exe,
            "scope": "external /proc observation; VmRSS is not the 40 MiB RLIMIT_AS contract"}


def read_proc_start_ticks(path):
    with Path(path).open("rb") as stream:
        raw = stream.read(4096 + 1)
    if len(raw) > 4096:
        raise ValueError("helper proc stat exceeded 4 KiB observation bound")
    text = raw.decode("ascii")
    close = text.rfind(")")
    if close < 0:
        raise ValueError("helper proc stat omitted comm terminator")
    fields = text[close + 2:].split()
    if len(fields) <= 19 or not fields[19].isdigit():
        raise ValueError("helper proc stat omitted valid start_ticks")
    return int(fields[19])


def parse_nspid(status):
    for line in status.splitlines():
        if line.startswith("NSpid:"):
            parts = line.split(":", 1)[1].split()
            if not parts or any(not item.isdigit() or int(item) <= 0 for item in parts):
                return None
            values = [int(item) for item in parts]
            # Numeric PIDs may repeat at different namespace depths; the list
            # position carries the namespace identity.
            return values
    return None


def parse_proc_memory_status(status):
    values = {}
    for name in ("VmSize", "VmRSS", "Threads"):
        match = re.search(rf"^{name}:\s+(\d+)(?:\s+kB)?$", status, re.MULTILINE)
        if match:
            values[name.lower() + ("_kib" if name != "Threads" else "")] = int(match.group(1))
    if "vmsize_kib" not in values or "vmrss_kib" not in values:
        raise ValueError("proc status omitted VmSize or VmRSS")
    return values


def validate_pressure_marker(line, helper_pid):
    if not line.startswith("SUPPLEMENTAL_PRESSURE_HELD "):
        raise ValueError("supplemental probe omitted its pressure hold marker")
    fields = dict(item.split("=", 1) for item in line.strip().split()[1:])
    worker_pid = int(fields["pid"])
    live = int(fields["worker_charged_live_bytes"])
    peak = int(fields["worker_charged_peak_bytes"])
    cap = int(fields["worker_capacity_bytes"])
    if (fields.get("synthetic") != "true"
            or int(fields["pressure_bytes"]) != 10 * 1024 * 1024
            or peak < 12 * 1024 * 1024 or live < 12 * 1024 * 1024
            or live > 16 * 1024 * 1024 or cap != 16 * 1024 * 1024
            or int(fields["denied_allocations"]) != 0 or worker_pid == helper_pid):
        raise ValueError("supplemental worker pressure evidence is outside its contract")
    return {"fields": fields, "worker_pid": worker_pid, "live": live,
            "peak": peak, "cap": cap}


def validate_pressure_overlap(samples, helper_pid, response_hold_ns):
    if (len(samples) < 3 or response_hold_ns is None or response_hold_ns < 400_000_000
            or any(sample.get("pid") != helper_pid for sample in samples)
            or any(not sample.get("within_40_mib_vmsize") for sample in samples)):
        return False
    identities = {(sample.get("start_ticks"), tuple(sample.get("nspid_hierarchy") or ()),
                   sample.get("exe")) for sample in samples}
    return (len(identities) == 1
            and all(isinstance(sample.get("nspid_hierarchy"), list)
                    and sample["nspid_hierarchy"]
                    and sample["nspid_hierarchy"][-1] == helper_pid for sample in samples)
            and all(sample.get("start_ticks", 0) > 0 for sample in samples)
            and all(sample.get("exe") == "/opt/granular-telemetry/telemetry-extension"
                    for sample in samples))


def completion_predicate(*, extension_exit_code, round_results, sampler_domains_count,
                         requested_rounds, pressure_overlap, fallible_exhaustion,
                         helper_launcher_rlimit, helper_allocator_snapshots, fault_case):
    """Compute fixture completion from parsed locals before publishing result fields."""
    complete = (extension_exit_code == 0
                and len(round_results) == requested_rounds
                and sampler_domains_count == requested_rounds
                and pressure_overlap is not None and pressure_overlap.get("verified") is True
                and fallible_exhaustion.get("observed") is True
                and helper_launcher_rlimit.get("requested_bytes") == 40 * 1024 * 1024
                and 0 < helper_launcher_rlimit.get("effective_bytes", 0) <= 40 * 1024 * 1024
                and 0 < helper_launcher_rlimit.get("hard_bytes", 0) <= 40 * 1024 * 1024
                and helper_launcher_rlimit.get("vm_size_before_bytes", 0)
                    < helper_launcher_rlimit.get("effective_bytes", 0)
                and {item.get("boundary") for item in helper_allocator_snapshots}
                    == {"startup", "shutdown"}
                and all(item.get("cap_bytes") == 31 * 1024 * 1024
                        and item.get("high_water_bytes", 0) <= 31 * 1024 * 1024
                        and item.get("denied_allocations") == 0
                        for item in helper_allocator_snapshots))
    if fault_case is None:
        return complete and all(item["late_receipt"].get("status") == "COMPLETE"
                                and item["worker_before_runtime_done"].get("trace_complete") is True
                                for item in round_results)
    return complete and all(item["late_receipt"].get("status") == "INCOMPLETE"
                            and item["late_receipt"].get("trace_complete") is False
                            and item["late_receipt"].get("resources_complete") is True
                            and item["late_receipt"].get("archive_complete") is True
                            and item["late_receipt"].get("final_workspace_cleanup") is False
                            and item["retention_integrity"]["audit"].get("complete") is True
                            and item["helper_receipt_settled"]
                            and item["helper_receipt_incomplete"]
                            and item["partial_workspace_retained"] for item in round_results)


def gate_aware_s3_handler(objects, events, output, put_gate):
    """Wrap the unchanged bounded S3 mock and hold only its selected successful PUT response."""
    handler = harness.s3_handler(objects, events, output)
    original_send_response = handler.send_response
    gate_lock = put_gate.setdefault("lock", threading.Lock())
    put_gate.setdefault("used", False)

    def send_response(self, code, message=None):
        target = (code == 200 and self.command == "PUT"
                  and urlsplit(self.path).path.endswith(put_gate["key_suffix"]))
        if target:
            with gate_lock:
                first = not put_gate["used"]
                if first:
                    put_gate["used"] = True
            if first:
                started = time.monotonic_ns()
                put_gate["entered"].set()
                released = put_gate["release"].wait(put_gate["timeout_seconds"])
                held_ns = time.monotonic_ns() - started
                event = next((item for item in reversed(events)
                              if item.get("method") == "PUT"
                              and item.get("key", "").endswith(put_gate["key_suffix"])), None)
                if event is not None:
                    event["response_hold_ns"] = held_ns
                    event["response_gate_released"] = released
                put_gate["held_ns"] = held_ns
                put_gate["released"] = released
        return original_send_response(self, code, message)

    handler.send_response = send_response
    return handler


def wait_gate_response_record(events, suffix, timeout=5):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        item = next((event for event in events
                     if event.get("method") == "PUT"
                     and event.get("key", "").endswith(suffix)), None)
        if item is not None and item.get("response_hold_ns") is not None:
            return item
        time.sleep(0.01)
    raise TimeoutError("held S3 PUT response record was not finalized")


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


def sha_file(path):
    digest = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def gate_platform_s3_handler(objects, events, output, gate):
    handler = harness.s3_handler(objects, events, output)
    original_response = handler.response

    def response(self, status, body=b'', metadata=None, *, head=False):
        bucket, key = self.bucket_key()
        event = None
        if status == 200 and self.command == 'PUT':
            event = next((item for item in reversed(events)
                          if item.get('method') == 'PUT' and item.get('key') == key), None)
            if event is not None:
                event['tls'] = self.connection.version()
        is_target = (status == 200 and self.command == 'PUT' and bucket == harness.BUCKET
                     and '/platform/' in '/' + key.lstrip('/'))
        if is_target and not gate['used']:
            gate['used'] = True
            gate['key'] = key
            gate['started_ns'] = time.monotonic_ns()
            gate['entered'].set()
            gate['released'] = gate['release'].wait(gate['timeout_seconds'])
            gate['held_ns'] = time.monotonic_ns() - gate['started_ns']
            event = next((item for item in reversed(events)
                          if item.get('method') == 'PUT' and item.get('key') == key), None)
            if event is not None:
                event['gate_held_ns'] = gate['held_ns']
                event['gate_released'] = gate['released']
        result = original_response(self, status, body, metadata, head=head)
        if event is not None and status == 200:
            event['response_completed'] = True
            event['response_completed_monotonic_ns'] = time.monotonic_ns()
        return result

    handler.response = response
    return handler


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--binary', required=True, type=Path, help='current telemetry limit launcher')
    parser.add_argument('--extension-binary', required=True, type=Path, help='launcher target extension binary')
    parser.add_argument('--source-freeze', required=True, type=Path, help='current frozen source receipt')
    parser.add_argument('--manifest', required=True, type=Path, help='current build manifest')
    parser.add_argument('--base-harness', required=True, type=Path, help='unmodified pressure fixture this copy derives from')
    parser.add_argument('--expected-freeze-sha256', required=True)
    parser.add_argument('--expected-manifest-sha256', required=True)
    parser.add_argument('--expected-launcher-sha256', required=True)
    parser.add_argument('--expected-extension-sha256', required=True)
    parser.add_argument('--expected-base-harness-sha256', required=True)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--timeout-seconds', type=int, default=45)
    args = parser.parse_args()
    if platform.system() != 'Linux' or not Path('/.dockerenv').exists():
        parser.error('must run in the pinned isolated Linux Docker container')
    try:
        addresses = {item[4][0] for item in socket.getaddrinfo('sandbox.localdomain', 4243,
                                                                 type=socket.SOCK_STREAM)}
    except OSError:
        addresses = set()
    if not addresses or not all(ip.startswith('127.') or ip == '::1' for ip in addresses):
        parser.error('sandbox.localdomain must resolve only to loopback')
    if not 10 <= args.timeout_seconds <= 120:
        parser.error('timeout must be 10..120 seconds')
    launcher = args.binary.resolve(strict=True)
    extension = args.extension_binary.resolve(strict=True)
    freeze_path = args.source_freeze.resolve(strict=True)
    manifest_path = args.manifest.resolve(strict=True)
    base_harness = args.base_harness.resolve(strict=True)
    manifest = json.loads(manifest_path.read_text())
    if sha_file(manifest_path) != args.expected_manifest_sha256:
        parser.error('build manifest hash mismatch')
    if (manifest.get('source_freeze_sha256') != args.expected_freeze_sha256
            or manifest.get('launcher_sha256') != args.expected_launcher_sha256
            or manifest.get('extension_sha256') != args.expected_extension_sha256
            or manifest.get('extension_deployment_status') != 'PENDING_DEPLOYMENT'):
        parser.error('manifest does not bind the expected frozen, not-deployed binaries')
    if sha_file(freeze_path) != args.expected_freeze_sha256:
        parser.error('source freeze hash mismatch')
    if sha_file(base_harness) != args.expected_base_harness_sha256:
        parser.error('unmodified base fixture hash mismatch')
    if (sha_file(launcher) != args.expected_launcher_sha256
            or sha_file(extension) != args.expected_extension_sha256):
        parser.error('binary hash mismatch')
    if args.output.exists():
        parser.error('output path must be fresh')
    args.output.mkdir(parents=True)
    for fixed in ('/tmp/granular-telemetry-spool', '/tmp/granular-telemetry-status.json',
                  '/tmp/granular-worker-chunk-upload.sock', '/tmp/granular-correlations'):
        path = Path(fixed)
        if path.is_dir() and not path.is_symlink():
            shutil.rmtree(path)
        elif path.exists() or path.is_symlink():
            path.unlink()

    request_id = REQUEST  # same request ID and correlation namespace as the source fixture
    request_prefix = PREFIX
    correlation = Path('/tmp/granular-correlations') / f'{request_id}.json'
    correlation.parent.mkdir(parents=True, exist_ok=True)
    correlation.write_text(json.dumps({'artifact_prefix': request_prefix}) + '\n')
    (args.output / 'request-correlation.json').write_bytes(correlation.read_bytes())
    batch = [
        {'type': 'platform.runtimeDone', 'record': {'requestId': request_id}},
        {'type': 'platform.report', 'record': {'requestId': request_id}},
    ]
    raw_batch = json.dumps(batch, separators=(',', ':')).encode()
    if len(raw_batch) > harness.MAX_TELEMETRY_BODY:
        parser.error('two-event batch exceeds the configured Telemetry API body cap')
    (args.output / 'raw-platform-envelope.json').write_bytes(raw_batch)

    state = harness.RuntimeState()
    runtime = harness.ThreadingHTTPServer(('127.0.0.1', 0), harness.runtime_handler(state))
    runtime.daemon_threads = True
    runtime_thread = threading.Thread(target=runtime.serve_forever, daemon=True)
    runtime_thread.start()
    objects, s3_events = {}, []
    gate = {'entered': threading.Event(), 'release': threading.Event(), 'used': False,
            'released': False, 'timeout_seconds': args.timeout_seconds,
            'started_ns': None, 'held_ns': None, 'key': None}
    s3 = None
    s3_thread = None
    process = None
    stdout_path = args.output / 'helper.stdout.log'
    stderr_path = args.output / 'helper.stderr.log'
    fixture_error = None
    result = None
    try:
        with tempfile.TemporaryDirectory(prefix='platform-group-export-') as temporary:
            cert, key = Path(temporary) / 'mock-server.crt', Path(temporary) / 'mock-server.key'
            generated = subprocess.run([
                'openssl', 'req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-days', '1',
                '-subj', '/CN=127.0.0.1', '-addext', 'subjectAltName=IP:127.0.0.1,DNS:localhost',
                '-addext', 'basicConstraints=critical,CA:FALSE', '-addext', 'extendedKeyUsage=serverAuth',
                '-keyout', str(key), '-out', str(cert)], capture_output=True, check=True, timeout=20)
            (args.output / 'certificate-generation.stderr.log').write_bytes(generated.stderr)
            default_ca = DEFAULT_CA_BUNDLE.read_bytes()
            mock_cert = cert.read_bytes()
            combined = args.output / 'combined-ca-bundle.pem'
            combined.write_bytes(default_ca + (b'\n' if not default_ca.endswith(b'\n') else b'') + mock_cert)
            (args.output / 'mock-server-certificate.pem').write_bytes(mock_cert)
            (args.output / 'truststore-metadata.json').write_text(json.dumps({
                'container_image': CONTAINER_IMAGE,
                'default_ca_bytes': len(default_ca), 'default_ca_sha256': hashlib.sha256(default_ca).hexdigest(),
                'mock_certificate_bytes': len(mock_cert), 'mock_certificate_sha256': hashlib.sha256(mock_cert).hexdigest(),
                'combined_bundle_bytes': combined.stat().st_size, 'combined_bundle_sha256': sha_file(combined),
                'tls_verification': 'required; system defaults plus generated loopback mock certificate',
                'ssl_cert_file': str(combined)}, indent=2, sort_keys=True) + '\n')
            s3 = harness.ThreadingHTTPServer(('127.0.0.1', 0),
                    gate_platform_s3_handler(objects, s3_events, args.output, gate))
            s3.daemon_threads = True
            tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            tls.load_cert_chain(cert, key)
            s3.socket = tls.wrap_socket(s3.socket, server_side=True)
            s3_thread = threading.Thread(target=s3.serve_forever, daemon=True)
            s3_thread.start()
            client_context = ssl.create_default_context(cafile=str(combined))
            if client_context.verify_mode != ssl.CERT_REQUIRED or not client_context.check_hostname:
                raise RuntimeError('TLS client context is not verifying peer and hostname')
            with socket.create_connection(s3.server_address, timeout=3) as sock:
                with client_context.wrap_socket(sock, server_hostname='127.0.0.1') as verified:
                    peer_sha = hashlib.sha256(verified.getpeercert(binary_form=True)).hexdigest()

            env = {k: v for k, v in os.environ.items()
                   if not k.startswith(('AWS_', 'TELEMETRY_'))
                   and k.upper() not in ('HTTP_PROXY', 'HTTPS_PROXY', 'ALL_PROXY', 'NO_PROXY')}
            env.update({'AWS_LAMBDA_RUNTIME_API': f'127.0.0.1:{runtime.server_port}',
                        'CAMPAIGN_BUCKET': harness.BUCKET, 'CAMPAIGN_ID': harness.CAMPAIGN,
                        'AWS_ENDPOINT_URL_S3': f'https://127.0.0.1:{s3.server_port}',
                        'AWS_ACCESS_KEY_ID': 'fixture-access-key', 'AWS_SECRET_ACCESS_KEY': 'fixture-secret-key',
                        'AWS_REGION': 'us-east-1', 'AWS_EC2_METADATA_DISABLED': 'true',
                        'SSL_CERT_FILE': str(combined), 'NO_PROXY': '127.0.0.1,localhost,sandbox.localdomain',
                        'no_proxy': '127.0.0.1,localhost,sandbox.localdomain',
                        'AWS_CONFIG_FILE': '/dev/null', 'AWS_SHARED_CREDENTIALS_FILE': '/dev/null',
                        # Sentinel proves the launcher replaces inherited values.
                        'MALLOC_ARENA_MAX': '7'})
            with stdout_path.open('wb') as stdout, stderr_path.open('wb') as stderr:
                process = subprocess.Popen([str(launcher)], env=env, stdout=stdout, stderr=stderr)
            if not state.registered.wait(10) or not state.subscribed.wait(10):
                raise RuntimeError('helper did not register and subscribe to platform telemetry')
            env_deadline = time.monotonic() + 5
            inherited = {}
            process_start_ticks = None
            process_exe = None
            while time.monotonic() < env_deadline:
                if process.poll() is not None:
                    raise RuntimeError('helper exited before post-exec environment verification')
                start_before = read_proc_start_ticks(Path(f'/proc/{process.pid}/stat'))
                proc_env = Path(f'/proc/{process.pid}/environ').read_bytes().split(b'\0')
                start_after = read_proc_start_ticks(Path(f'/proc/{process.pid}/stat'))
                process_exe = os.readlink(f'/proc/{process.pid}/exe')
                if start_before == start_after and process_exe == '/opt/granular-telemetry/telemetry-extension':
                    process_start_ticks = start_after
                    inherited = {}
                    for entry in proc_env:
                        if b'=' in entry:
                            k, v = entry.split(b'=', 1)
                            inherited[os.fsdecode(k)] = os.fsdecode(v)
                    if (inherited.get('SSL_CERT_FILE') == str(combined)
                            and inherited.get('MALLOC_ARENA_MAX') == '1'):
                        break
                time.sleep(0.05)
            else:
                raise RuntimeError('post-exec helper environment/PID identity did not stabilize')
            (args.output / 'helper-inherited-environment.json').write_text(json.dumps({
                'helper_pid': process.pid, 'start_ticks': process_start_ticks, 'exe': process_exe,
                'ssl_cert_file': inherited.get('SSL_CERT_FILE'),
                'malloc_arena_max': inherited.get('MALLOC_ARENA_MAX'), 'verification': 'PASS'},
                indent=2, sort_keys=True) + '\n')
            ack = send_telemetry(batch)
            if ack.get('status') != 200:
                raise RuntimeError('telemetry receiver did not ACK batch')
            if not gate['entered'].wait(args.timeout_seconds):
                raise TimeoutError('normalized platform TLS PUT did not reach response gate')
            samples = []
            for _ in range(5):
                if process.poll() is not None:
                    raise RuntimeError('helper exited before platform PUT observation')
                sample = proc_memory_sample(process.pid)
                sample['within_40_mib_vmsize'] = sample['vmsize_kib'] * 1024 <= 40 * 1024 * 1024
                samples.append(sample)
                time.sleep(0.05)
            target_event = next((e for e in reversed(s3_events)
                                 if e.get('method') == 'PUT' and e.get('key') == gate['key']), None)
            if target_event is None:
                raise RuntimeError('normalized platform PUT event missing at gate')
            target_body = Path(target_event['body_path']).read_bytes()
            normalized = json.loads(target_body)
            if normalized.get('events') != batch or normalized.get('raw_batch_key', '').find('/platform-raw/') < 0:
                raise RuntimeError('normalized platform record does not preserve both input events/raw linkage')
            if target_event.get('tls') not in ('TLSv1.2', 'TLSv1.3'):
                raise RuntimeError('normalized platform PUT was not observed over TLS')
            gate['release'].set()
            deadline = time.monotonic() + args.timeout_seconds
            while time.monotonic() < deadline:
                raw_events = [e for e in s3_events if e.get('method') == 'PUT' and '/platform-raw/' in e.get('key', '')]
                norm_events = [e for e in s3_events if e.get('method') == 'PUT' and '/platform/' in '/' + e.get('key', '').lstrip('/')]
                if (raw_events and norm_events
                        and all(e.get('response_completed') is True for e in raw_events + norm_events)):
                    break
                if process.poll() is not None:
                    raise RuntimeError('helper exited before raw and normalized objects were confirmed')
                time.sleep(0.025)
            else:
                raise TimeoutError('raw platform object did not complete')
            raw_event = raw_events[-1]
            if Path(raw_event['body_path']).read_bytes() != raw_batch:
                raise RuntimeError('raw uploaded platform batch differs byte-for-byte from sent batch')
            if len(norm_events) != 1 or norm_events[0].get('key') != gate['key']:
                raise RuntimeError('expected exactly one normalized platform object for this two-event batch')
            state.event_queue.put({'eventType': 'SHUTDOWN', 'deadlineMs': int(time.time() * 1000) + 15_000})
            process.wait(timeout=args.timeout_seconds)
            stderr = stderr_path.read_bytes()
            stdout = stdout_path.read_bytes()
            snapshots = harness.parse_allocator_snapshots(stderr)
            launcher_rlimit = harness.parse_launcher_rlimit(stderr)
            rlimit_readback = harness.parse_rlimit_readback(stderr)
            final_status = harness.parse_final_status(stderr)
            denied = [row for row in snapshots if row.get('denied_allocations') != 0]
            within_vm = bool(samples) and all(s.get('within_40_mib_vmsize') for s in samples)
            allocator_ok = all(row.get('cap_bytes') == 31 * 1024 * 1024
                               and row.get('high_water_bytes', 0) <= 31 * 1024 * 1024
                               and row.get('live_bytes', 0) <= 31 * 1024 * 1024
                               for row in snapshots)
            rlimit_ok = (launcher_rlimit is not None
                         and launcher_rlimit.get('requested_bytes') == 40 * 1024 * 1024
                         and 0 < launcher_rlimit.get('effective_bytes', 0) <= 40 * 1024 * 1024
                         and 0 < launcher_rlimit.get('hard_bytes', 0) <= 40 * 1024 * 1024
                         and rlimit_readback is not None
                         and rlimit_readback.get('requested_bytes') == 40 * 1024 * 1024
                         and rlimit_readback.get('effective_bytes') == rlimit_readback.get('readback_bytes')
                         and 0 < rlimit_readback.get('effective_bytes', 0) <= 40 * 1024 * 1024
                         and 0 < rlimit_readback.get('readback_bytes', 0) <= 40 * 1024 * 1024
                         and 0 < rlimit_readback.get('hard_bytes', 0) <= 40 * 1024 * 1024
                         and rlimit_readback.get('readback_bytes', 0) >= rlimit_readback.get('process_vm_size_bytes', 1))
            status_ok = (final_status is not None
                         and final_status.get('shutdown_flush_complete') is True
                         and final_status.get('pending_files') == 0
                         and final_status.get('orphan_files') == 0
                         and final_status.get('export_errors') == 0
                         and final_status.get('receive_errors') == 0)
            complete = (process.returncode == 0 and not denied and allocator_ok
                        and rlimit_ok and status_ok and within_vm
                        and b'GRANULAR_TELEMETRY_ALLOC_FAILURE' not in stderr
                        and gate.get('released') is True and gate.get('held_ns', 0) >= 100_000_000
                        and target_event.get('response_completed') is True
                        and raw_events[-1].get('response_completed') is True
                        and target_event.get('tls') in ('TLSv1.2', 'TLSv1.3')
                        and raw_events[-1].get('tls') in ('TLSv1.2', 'TLSv1.3')
                        and {row.get('boundary') for row in snapshots} == {'startup', 'shutdown'})
            result = {'schema_version': 1, 'status': 'PASS' if complete else 'FAIL',
                'scope': 'LOCAL_REAL_PLATFORM_BATCH_GROUP_PARSE_AND_TLS_EXPORT',
                'used_real_aws_credentials': False, 'container_image': CONTAINER_IMAGE,
                'source_freeze_sha256': args.expected_freeze_sha256,
                'build_manifest_sha256': args.expected_manifest_sha256,
                'base_harness_path': str(base_harness),
                'base_harness_sha256': args.expected_base_harness_sha256,
                'derived_harness_path': str(Path(__file__).resolve()),
                'derived_harness_sha256': sha_file(Path(__file__).resolve()),
                'launcher_sha256': args.expected_launcher_sha256,
                'extension_sha256': args.expected_extension_sha256,
                'request_id': request_id, 'telemetry_ack': ack,
                'raw_batch_bytes': len(raw_batch), 'raw_batch_sha256': hashlib.sha256(raw_batch).hexdigest(),
                'raw_upload': {'key': raw_event['key'], 'bytes': raw_event['bytes'], 'sha256': raw_event['sha256'],
                               'tls': raw_event.get('tls')},
                'normalized_upload': {'key': target_event['key'], 'bytes': len(target_body),
                    'sha256': hashlib.sha256(target_body).hexdigest(), 'event_count': len(normalized['events']),
                    'events_equal_input': normalized['events'] == batch, 'tls': target_event.get('tls'),
                    'held_response_ns': gate['held_ns'], 'response_released': gate['released']},
                'helper_pid': process.pid, 'helper_samples_during_platform_put': samples,
                'helper_within_40_mib_vmsize_at_gate': within_vm,
                'launcher_rlimit': launcher_rlimit, 'rlimit_readback': rlimit_readback,
                'allocator_snapshots': snapshots, 'allocator_denials': denied,
                'allocator_within_31_mib': allocator_ok, 'rlimit_contract_pass': rlimit_ok,
                'shutdown_status_pass': status_ok,
                'final_status': final_status, 'runtime_events': state.events,
                'truststore_peer_certificate_sha256': peer_sha,
                'stdout_sha256': hashlib.sha256(stdout).hexdigest(), 'stderr_sha256': hashlib.sha256(stderr).hexdigest(),
                's3_events': s3_events,
                'limitation': 'Local loopback TLS/export path evidence only; not AWS delivery, RSS proof, worker/helper combined 64 MiB qualification, deployment, or main-campaign admission'}
            (args.output / 'result.json').write_text(json.dumps(result, indent=2, sort_keys=True) + '\n')
            print(json.dumps({'status': result['status'], 'request_id': request_id,
                              'helper_within_40_mib_vmsize_at_gate': within_vm,
                              'event_count': len(normalized['events']), 'launcher_rlimit': launcher_rlimit}, sort_keys=True))
            if not complete:
                raise RuntimeError('platform-group export acceptance checks failed; inspect result.json and logs')
    except Exception as exc:
        fixture_error = f'{type(exc).__name__}: {exc}'
        if result is None:
            result = {'schema_version': 1, 'status': 'FAIL',
                      'scope': 'LOCAL_REAL_PLATFORM_BATCH_GROUP_PARSE_AND_TLS_EXPORT',
                      'fixture_error': fixture_error, 's3_events': s3_events,
                      'stdout_path': str(stdout_path), 'stderr_path': str(stderr_path),
                      'canonical_or_production_mutation': False}
            (args.output / 'result.json').write_text(json.dumps(result, indent=2, sort_keys=True) + '\n')
    finally:
        gate['release'].set()
        if process is not None and process.poll() is None:
            try:
                state.event_queue.put_nowait({'eventType': 'SHUTDOWN',
                    'deadlineMs': int(time.time() * 1000) + 5_000})
                process.wait(timeout=5)
            except Exception:
                process.kill(); process.wait(timeout=5)
        if process is not None:
            stdout = stdout_path.read_bytes() if stdout_path.exists() else b''
            stderr = stderr_path.read_bytes() if stderr_path.exists() else b''
            if not (args.output / 'helper.stderr.log').exists():
                (args.output / 'helper.stderr.log').write_bytes(stderr)
            (args.output / 'helper-logs-hashes.json').write_text(json.dumps({
                'stdout_sha256': hashlib.sha256(stdout).hexdigest(),
                'stderr_sha256': hashlib.sha256(stderr).hexdigest()}, indent=2, sort_keys=True) + '\n')
        if s3 is not None:
            s3.shutdown(); s3.server_close()
            if s3_thread is not None: s3_thread.join(timeout=3)
        runtime.shutdown(); runtime.server_close(); runtime_thread.join(timeout=3)
    if fixture_error:
        print(f'platform batch fixture failed: {fixture_error}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
