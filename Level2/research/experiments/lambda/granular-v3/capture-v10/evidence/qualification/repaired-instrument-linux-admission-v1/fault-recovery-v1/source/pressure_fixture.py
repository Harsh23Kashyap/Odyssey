"""Exercise the native worker remote trace protocol against local mocks only.

The extension, worker probe, Runtime API, Telemetry API, and TLS S3 endpoint all
run inside the isolated fixture container. The S3 endpoint is local and the
credentials are placeholders. This is protocol integration evidence, not a
combined 64 MiB proof.
"""
import argparse
import hashlib
from http.server import BaseHTTPRequestHandler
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
from urllib.parse import unquote, urlsplit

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
MAX_ROUNDS = 20
EXPECTED_CONTAINER_IMAGE = "sha256:cf372407df7d815064757de1f75ed003d020d5255f77b963f2da7583d00fdaaa"
CONTAINER_IMAGE = os.environ.get("QUALIFICATION_CONTAINER_IMAGE", EXPECTED_CONTAINER_IMAGE)
CANONICAL_HELPER_PATH = Path("/opt/granular-telemetry/telemetry-extension")
DEFAULT_CA_BUNDLE = Path(os.environ.get("QUALIFICATION_DEFAULT_CA_BUNDLE", "/etc/ssl/certs/ca-certificates.crt"))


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


ALLOWED_FAULT_RETIREMENT_CASES = frozenset({"trace_cap", "collector_sink_failure"})


def allowed_s3_retirement_prefixes():
    """Exact generated prefixes only; no parent or caller-selected scope is accepted."""
    normal = {round_identity(number)[2] for number in range(1, MAX_ROUNDS + 1)}
    faults = {round_identity(1, fault)[2] for fault in ALLOWED_FAULT_RETIREMENT_CASES}
    return frozenset(normal | faults)


def is_safe_s3_retirement_prefix(prefix):
    return isinstance(prefix, str) and prefix in allowed_s3_retirement_prefixes()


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
    with path.open("rb") as stream:
        size = os.fstat(stream.fileno()).st_size
        if not 0 < size <= cap:
            raise ValueError(f"invalid bounded JSON size: {path}")
        data = stream.read(cap + 1)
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


def pressure_overlap_diagnostics(samples, helper_pid, response_hold_ns):
    identities = {(sample.get("start_ticks"), tuple(sample.get("nspid_hierarchy") or ()),
                   sample.get("exe")) for sample in samples}
    checks = {
        "at_least_three_samples": len(samples) >= 3,
        "gated_response_at_least_400ms": response_hold_ns is not None and response_hold_ns >= 400_000_000,
        "sample_pid_matches_helper": all(sample.get("pid") == helper_pid for sample in samples),
        "all_samples_within_40mib_vmsize": all(sample.get("within_40_mib_vmsize") for sample in samples),
        "stable_pid_start_ticks_nspid_exe": len(identities) == 1,
        "nspid_ends_at_helper_pid": all(isinstance(sample.get("nspid_hierarchy"), list)
            and sample["nspid_hierarchy"] and sample["nspid_hierarchy"][-1] == helper_pid for sample in samples),
        "positive_start_ticks": all(sample.get("start_ticks", 0) > 0 for sample in samples),
        "canonical_helper_executable": all(sample.get("exe") == "/opt/granular-telemetry/telemetry-extension"
            for sample in samples),
    }
    return {"verified": all(checks.values()), "checks": checks,
            "helper_pid": helper_pid, "response_hold_ns": response_hold_ns,
            "samples": samples}

def validate_pressure_overlap(samples, helper_pid, response_hold_ns):
    return pressure_overlap_diagnostics(samples, helper_pid, response_hold_ns)["verified"]

def pressure_gate_policy(trace_mode, fault_case, prefix):
    """Select only an upload boundary present in this fixture path."""
    if fault_case == "collector_sink_failure":
        return {"applicability": "NOT_APPLICABLE", "gate_kind": "none",
                "key_suffix": None,
                "reason": "collector sink failure returns before worker chunk persistence; retain pressure and fault evidence without a network-overlap claim"}
    if trace_mode == "off" and fault_case is None:
        return {"applicability": "REQUIRED", "gate_kind": "trace_index_control_artifact",
                "key_suffix": f"{prefix}/trace/trace-index.json",
                "reason": "trace-off creates zero detailed chunks but helper archives its terminal trace index artifact"}
    return {"applicability": "REQUIRED", "gate_kind": "first_worker_trace_chunk",
            "key_suffix": f"{prefix}/trace/chunk-00000000.gtrace",
            "reason": "worker trace chunk is the required gated upload boundary"}

def network_overlap_contract_satisfied(overlap, fault_case):
    if not isinstance(overlap, dict):
        return False
    rounds = overlap.get("rounds")
    if overlap.get("applicability") == "REQUIRED":
        return (isinstance(rounds, list) and bool(rounds)
                and overlap.get("verified") is True
                and all(isinstance(item, dict)
                        and item.get("applicability") == "REQUIRED"
                        and item.get("verified") is True
                        and item.get("gate_observed") is True for item in rounds))
    return (fault_case == "collector_sink_failure"
            and overlap.get("applicability") == "NOT_APPLICABLE"
            and overlap.get("verified") is False
            and isinstance(rounds, list) and bool(rounds)
            and all(item.get("applicability") == "NOT_APPLICABLE"
                    and item.get("verified") is False
                    and item.get("gate_observed") is False
                    and item.get("observed_worker_chunk_put_count") == 0
                    for item in rounds))

def aggregate_pressure_overlaps(rounds, requested_rounds):
    if not isinstance(rounds, list) or len(rounds) != requested_rounds:
        return {"applicability": "REQUIRED", "verified": False, "rounds": rounds}
    if all(item.get("applicability") == "NOT_APPLICABLE" for item in rounds):
        return {"applicability": "NOT_APPLICABLE", "verified": False,
                "rounds": rounds, "reason": "all requested round(s) use the explicitly non-applicable collector-sink failure path"}
    required = [item for item in rounds if item.get("applicability") == "REQUIRED"]
    return {"applicability": "REQUIRED",
            "verified": len(required) == requested_rounds and all(item.get("verified") is True
                                                                  and item.get("gate_observed") is True
                                                                  for item in required),
            "rounds": rounds,
            "not_applicable_rounds": [item for item in rounds
                                      if item.get("applicability") == "NOT_APPLICABLE"]}

def helper_launch_command(launcher):
    """Execute the hash-pinned static launcher; it execs the mounted canonical helper."""
    return [str(launcher)]

def verify_canonical_helper(path, expected_sha256):
    path = Path(path)
    if path.is_symlink() or not path.is_file():
        raise ValueError("canonical helper path is not a regular non-symlink file")
    size = path.stat().st_size
    if size <= 0:
        raise ValueError("canonical helper is empty")
    actual_sha256 = hashlib.sha256(path.read_bytes()).hexdigest()
    if actual_sha256 != expected_sha256:
        raise ValueError("canonical helper bytes differ from pinned --binary")
    return {"path": str(path), "bytes": size, "sha256": actual_sha256,
            "verification": "CANONICAL_HELPER_BYTES_MATCH_PINNED_BINARY"}

def stop_probe_after_fixture_error(process, timeout_seconds=5):
    """Stop a failed fixture probe without faking the platform Runtime completion boundary."""
    if process is None:
        return {"status": "NO_PROBE_PROCESS"}
    if process.poll() is not None:
        return {"status": "ALREADY_EXITED", "returncode": process.returncode}
    process.terminate()
    try:
        code = process.wait(timeout=timeout_seconds)
        return {"status": "TERMINATED", "returncode": code, "killed_after_timeout": False}
    except subprocess.TimeoutExpired:
        process.kill()
        code = process.wait(timeout=timeout_seconds)
        return {"status": "KILLED_AFTER_TERMINATE_TIMEOUT", "returncode": code,
                "killed_after_timeout": True}

def require_pressure_overlap(samples, helper_pid, response_hold_ns, result):
    diagnostics = pressure_overlap_diagnostics(samples, helper_pid, response_hold_ns)
    result["pressure_overlap_diagnostics"] = diagnostics
    if not diagnostics["verified"]:
        raise RuntimeError("simultaneous pressure overlap evidence incomplete")
    return diagnostics


MIN_WARM_ROUND_ELAPSED_SECONDS = 13.0

def warm_round_pacing_required(rounds, fresh_process, fault_case):
    return rounds > 1 and not fresh_process and fault_case is None

def enforce_minimum_round_pacing(started_monotonic, minimum_seconds=MIN_WARM_ROUND_ELAPSED_SECONDS,
                                 clock=None, sleep=None):
    clock = clock or time.monotonic
    sleep = sleep or time.sleep
    before = max(0.0, clock() - started_monotonic)
    remaining = max(0.0, minimum_seconds - before)
    if remaining:
        sleep(remaining)
    after = max(0.0, clock() - started_monotonic)
    return {"minimum_elapsed_seconds": minimum_seconds,
            "elapsed_before_wait_seconds": before,
            "wait_seconds": remaining,
            "elapsed_after_wait_seconds": after}

def completion_predicate(*, extension_exit_code, round_results, sampler_domains_count,
                         requested_rounds, pressure_overlap, fallible_exhaustion,
                         helper_launcher_rlimit, helper_allocator_snapshots, fault_case):
    """Compute fixture completion from parsed locals before publishing result fields."""
    complete = (extension_exit_code == 0
                and len(round_results) == requested_rounds
                and sampler_domains_count == requested_rounds
                and network_overlap_contract_satisfied(pressure_overlap, fault_case)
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


class OwnedBoundedS3State:
    """V2-owned object store accounting with hash-gated, prefix-scoped memory retirement."""
    def __init__(self, objects, events, output):
        self.objects = objects
        self.events = events
        self.output = Path(output)
        self.lock = harness.objects_lock
        self.stored_bytes = 0
        body_root = self.output / "uploaded-objects"
        existing = []
        if body_root.exists():
            for path in body_root.glob("object-*.body"):
                match = __import__("re").fullmatch(r"object-(\d+)\.body", path.name)
                if match and path.is_file() and not path.is_symlink():
                    existing.append(int(match.group(1)))
        self.body_counter = __import__("itertools").count(max(existing, default=0) + 1)
        self.registry_path = self.output / "retired-object-registry.jsonl"
        self.retired = self._load_registry()

    MAX_RETIRED_OBJECTS = 4096
    MAX_OBJECT_BYTES = 8 * 1024 * 1024

    def _load_registry(self):
        registry = {}
        if not self.registry_path.exists():
            return registry
        if self.registry_path.is_symlink() or not self.registry_path.is_file():
            raise ValueError("retired-object registry path is unsafe")
        if self.registry_path.stat().st_size > self.MAX_RETIRED_OBJECTS * 1024:
            raise ValueError("retired-object registry exceeds bounded metadata size")
        for line in self.registry_path.read_text().splitlines():
            row = json.loads(line)
            required = {"key", "sha256", "bytes", "etag", "body_path", "dev", "ino"}
            if set(row) != required or row["key"] in registry:
                raise ValueError("retired-object registry row malformed or duplicated")
            self._verify_retired_row(row, load_body=False)
            registry[row["key"]] = row
            if len(registry) > self.MAX_RETIRED_OBJECTS:
                raise ValueError("retired-object registry exhausted")
        return registry

    def _verify_retired_row(self, row, load_body=True):
        path = Path(row["body_path"])
        root = self.output / "uploaded-objects"
        if (path.is_symlink() or not path.is_file() or root.resolve() not in path.resolve().parents
                or not isinstance(row["bytes"], int) or not 0 <= row["bytes"] <= self.MAX_OBJECT_BYTES):
            raise ValueError("retired object body path or size is unsafe")
        st = path.stat()
        if st.st_size != row["bytes"] or st.st_dev != row["dev"] or st.st_ino != row["ino"]:
            raise ValueError("retired object body identity changed")
        digest = hashlib.sha256()
        md5 = hashlib.md5()
        body = bytearray() if load_body else None
        with path.open("rb") as stream:
            while True:
                block = stream.read(1024 * 1024)
                if not block:
                    break
                digest.update(block)
                md5.update(block)
                if body is not None:
                    body.extend(block)
        if digest.hexdigest() != row["sha256"] or '"' + md5.hexdigest() + '"' != row["etag"]:
            raise ValueError("retired object body checksum mismatch")
        return bytes(body) if body is not None else None

    def _persist_registry(self, rows):
        if len(rows) > self.MAX_RETIRED_OBJECTS:
            raise ValueError("retired-object registry exhausted; refusing retirement")
        temp = self.registry_path.with_suffix(".jsonl.tmp")
        payload = "".join(json.dumps(rows[k], sort_keys=True, separators=(",", ":")) + "\n"
                           for k in sorted(rows))
        if len(payload.encode()) > self.MAX_RETIRED_OBJECTS * 1024:
            raise ValueError("retired-object registry metadata cap exceeded")
        with temp.open("w") as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, self.registry_path)
        fd = os.open(self.registry_path.parent, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)

    def read_metadata(self, key):
        with self.lock:
            meta = self.objects.get(key)
            row = self.retired.get(key)
            if meta is not None:
                return meta
            if row is None:
                return None
            body = self._verify_retired_row(row)
            return {"body": body, "sha256": row["sha256"], "etag": row["etag"]}

    def retire_prefix(self, prefix):
        if not is_safe_s3_retirement_prefix(prefix):
            raise ValueError("unsafe S3 retirement prefix")
        with self.lock:
            keys = sorted(key for key in self.objects if key.startswith(prefix + "/"))
            if not keys:
                raise ValueError("no S3 objects matched retirement prefix")
            verified = []
            for key in keys:
                metadata = self.objects.get(key)
                matching = [event for event in self.events if event.get("method") == "PUT"
                            and event.get("status") == 200 and event.get("key") == key]
                if len(matching) != 1 or not isinstance(metadata, dict):
                    raise ValueError("retirement requires one successful PUT event per stored object")
                event = matching[0]
                body = metadata.get("body")
                body_path = Path(event.get("body_path", ""))
                if not isinstance(body, bytes) or body_path.is_symlink() or not body_path.is_file():
                    raise ValueError("stored payload or retained body file is missing or unsafe")
                body_bytes = len(body)
                body_sha = hashlib.sha256(body).hexdigest()
                if (body_bytes != event.get("bytes") or body_sha != metadata.get("sha256")
                        or body_sha != event.get("sha256") or body_path.stat().st_size != body_bytes):
                    raise ValueError("stored payload and PUT receipt identity differ")
                archived_hash = hashlib.sha256()
                with body_path.open("rb") as stream:
                    while True:
                        block = stream.read(1024 * 1024)
                        if not block:
                            break
                        archived_hash.update(block)
                archived_sha = archived_hash.hexdigest()
                if archived_sha != body_sha:
                    raise ValueError("retained PUT body file failed SHA256 verification")
                verified.append((key, body_bytes, body_path, body_sha))
            if len(self.retired) + len(verified) > self.MAX_RETIRED_OBJECTS:
                raise ValueError("retired-object registry exhausted; refusing retirement")
            new_rows = dict(self.retired)
            for key, size, path, sha in verified:
                st = path.stat()
                new_rows[key] = {"key": key, "sha256": sha, "bytes": size,
                                 "etag": self.objects[key]["etag"], "body_path": str(path),
                                 "dev": st.st_dev, "ino": st.st_ino}
            self._persist_registry(new_rows)
            freed_bytes = sum(item[1] for item in verified)
            if not isinstance(self.stored_bytes, int) or self.stored_bytes < freed_bytes:
                raise RuntimeError("stored-byte accounting is smaller than verified retirement payloads")
            before = self.stored_bytes
            for key, _, _, _ in verified:
                del self.objects[key]
            self.stored_bytes -= freed_bytes
            self.retired = new_rows
        return {"status": "VERIFIED_PREFIX_PAYLOADS_RETIRED_FROM_MEMORY",
                "object_count": len(verified), "bytes": freed_bytes,
                "retained_body_files": [{"path": str(path), "bytes": size, "sha256": sha}
                                        for _, size, path, sha in verified],
                "stored_bytes_before": before, "stored_bytes_after": before - freed_bytes}

    def retire_completed_platform_payloads(self, completed_request):
        """Retire completed global platform payloads; skip pending/unreceipted payloads."""
        with self.lock:
            return self._retire_completed_platform_payloads_locked(completed_request)

    def _retire_completed_platform_payloads_locked(self, completed_request):
        candidates = sorted(key for key in self.objects
                            if key.startswith(f"campaigns/{CAMPAIGN}/platform-")
                            and not key.startswith(f"campaigns/{CAMPAIGN}/requests/"))
        retired = []
        skipped = []
        for key in candidates:
            metadata = self.objects[key]
            matches = [e for e in self.events if e.get("method") == "PUT" and e.get("status") == 200
                       and e.get("key") == key]
            if len(matches) != 1:
                skipped.append(key)
                continue
            try:
                payload = json.loads(metadata["body"])
            except Exception:
                skipped.append(key)
                continue
            if "platform-raw" in key:
                def has_exact_request_id(value):
                    if isinstance(value, dict):
                        return any((name in ("requestId", "request_id") and child == completed_request)
                                   or has_exact_request_id(child) for name, child in value.items())
                    if isinstance(value, list):
                        return any(has_exact_request_id(child) for child in value)
                    return False
                eligible = has_exact_request_id(payload)
            else:
                done_value = payload.get("runtime_done_archived_requests", [])
                helper_value = payload.get("helper_capture_archived_requests", [])
                accepted, exported = payload.get("accepted_batches"), payload.get("exported_batches")
                eligible = (isinstance(done_value, list) and isinstance(helper_value, list)
                            and all(isinstance(item, str) for item in done_value + helper_value)
                            and completed_request in done_value and completed_request in helper_value
                            and type(accepted) is int and type(exported) is int and accepted == exported)
            if not eligible:
                skipped.append(key)
                continue
            event = matches[0]
            path = Path(event.get("body_path", ""))
            body = metadata["body"]
            if (len(body) > self.MAX_OBJECT_BYTES or path.is_symlink() or not path.is_file()
                    or path.stat().st_size != len(body)
                    or hashlib.sha256(path.read_bytes()).hexdigest() != metadata["sha256"]):
                raise ValueError("platform payload retained body identity mismatch")
            rows = dict(self.retired)
            st = path.stat()
            rows[key] = {"key": key, "sha256": metadata["sha256"], "bytes": len(body),
                         "etag": metadata["etag"], "body_path": str(path),
                         "dev": st.st_dev, "ino": st.st_ino}
            self._persist_registry(rows)
            del self.objects[key]
            self.stored_bytes -= len(body)
            self.retired = rows
            retired.append(key)
        return {"retired": retired, "skipped": skipped}


def gate_aware_s3_handler(objects, events, output, put_gate):
    """V2-owned bounded S3 mock; preserves verified response files after prefix memory retirement."""
    state = OwnedBoundedS3State(objects, events, output)
    gate_lock = put_gate.setdefault("lock", threading.Lock())
    put_gate.setdefault("used", False)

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

        def send_response(self, code, message=None):
            with gate_lock:
                key_suffix = put_gate["key_suffix"]
                entered = put_gate["entered"]
                release_event = put_gate["release"]
                timeout_seconds = put_gate["timeout_seconds"]
                target = (put_gate.get("enabled", True) and code == 200 and self.command == "PUT"
                          and key_suffix is not None and urlsplit(self.path).path.endswith(key_suffix))
                first = target and not put_gate["used"]
                if first:
                    put_gate["used"] = True
            if first:
                started = time.monotonic_ns()
                entered.set()
                released = release_event.wait(timeout_seconds)
                held_ns = time.monotonic_ns() - started
                event = next((item for item in reversed(events)
                              if item.get("method") == "PUT"
                              and item.get("key", "").endswith(key_suffix)), None)
                if event is not None:
                    event["response_hold_ns"] = held_ns
                    event["response_gate_released"] = released
                put_gate["held_ns"] = held_ns
                put_gate["released"] = released
            BaseHTTPRequestHandler.send_response(self, code, message)

        def do_PUT(self):
            bucket, key = self.bucket_key()
            try:
                wire_body = harness.read_body(self)
            except (ValueError, OSError):
                self.response(413)
                return
            try:
                body = harness.decode_aws_chunked(
                    wire_body, "aws-chunked" in self.headers.get("Content-Encoding", ""))
            except (ValueError, IndexError):
                self.response(400, b"<Error><Code>InvalidChunkEncoding</Code></Error>")
                return
            if bucket != BUCKET or not key or not key.startswith(f"campaigns/{CAMPAIGN}/"):
                self.response(400, b"<Error><Code>InvalidBucketOrKey</Code></Error>")
                return
            digest = hashlib.sha256(body).hexdigest()
            if not harness.validate_immutable_put(self.headers, body):
                self.response(400, b"<Error><Code>ImmutableIdentityRequired</Code></Error>")
                return
            metadata = {"body": body, "sha256": digest,
                        "etag": '"' + hashlib.md5(body).hexdigest() + '"'}
            with state.lock:
                if key in objects or key in state.retired:
                    self.response(412, b"<Error><Code>PreconditionFailed</Code></Error>")
                    events.append({"method": "PUT_DUPLICATE", "key": key,
                                   "host": self.headers.get("Host")})
                    return
                if len(body) > state.MAX_OBJECT_BYTES:
                    self.response(413, b"<Error><Code>EntityTooLarge</Code></Error>")
                    return
                if (len(objects) >= harness.MAX_S3_OBJECTS
                        or state.stored_bytes + len(body) > harness.MAX_S3_TOTAL_BYTES):
                    self.response(507, b"<Error><Code>FixtureCapacityExceeded</Code></Error>")
                    return
                body_path = None
                while body_path is None:
                    index = next(state.body_counter)
                    candidate = state.output / "uploaded-objects" / f"object-{index:04d}.body"
                    created_by_request = False
                    try:
                        candidate.parent.mkdir(parents=True, exist_ok=True)
                        with candidate.open("xb") as stream:
                            created_by_request = True
                            written = stream.write(body)
                            if written != len(body):
                                raise OSError("short write while retaining immutable PUT body")
                            stream.flush()
                            os.fsync(stream.fileno())
                        body_path = candidate
                    except FileExistsError:
                        # Immutable body path collision: preserve the preexisting file.
                        continue
                    except OSError:
                        if created_by_request:
                            try: candidate.unlink()
                            except OSError: pass
                        self.response(507, b"<Error><Code>FixtureDiskWriteFailure</Code></Error>")
                        return
                event = {"method": "PUT", "status": 200, "bucket": bucket, "key": key,
                         "host": self.headers.get("Host"), "bytes": len(body),
                         "sha256": digest, "body_path": str(body_path)}
                objects[key] = metadata
                state.stored_bytes += len(body)
                events.append(event)
            self.response(200, metadata=metadata)

        def read_object(self, head=False):
            bucket, key = self.bucket_key()
            query = dict(item.split("=", 1) for item in urlsplit(self.path).query.split("&") if "=" in item)
            try:
                metadata = state.read_metadata(key) if bucket == BUCKET else None
            except (OSError, ValueError) as exc:
                events.append({"method": "HEAD" if head else "GET", "bucket": bucket, "key": key,
                               "host": self.headers.get("Host"), "status": 500,
                               "error": type(exc).__name__})
                self.response(500, b"<Error><Code>RetiredObjectIntegrityFailure</Code></Error>", head=head)
                return
            status = 200 if metadata is not None else 404
            if metadata is not None and not harness.conditional_identity_matches(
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

        @classmethod
        def retire_prefix(cls, prefix):
            return state.retire_prefix(prefix)

        @classmethod
        def retire_completed_platform_payloads(cls, request_id):
            return state.retire_completed_platform_payloads(request_id)

    Handler.state = state
    return Handler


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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", required=True, type=Path, help="native telemetry extension binary")
    parser.add_argument("--probe-binary", required=True, type=Path, help="native remote-trace-probe binary")
    parser.add_argument("--supplemental-probe-source", required=True, type=Path,
                        help="source for supplemental probe, not production source")
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--source-root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--binding-plan", required=True, type=Path)
    parser.add_argument("--launcher-binary", required=True, type=Path)
    parser.add_argument("--timeout-seconds", type=int, default=90)
    parser.add_argument("--rounds", type=int, default=1,
                        help=f"sequential captures in one worker/helper process (1..{MAX_ROUNDS})")
    parser.add_argument("--trace-mode", choices=("on", "off"), default="on")
    parser.add_argument("--fresh-process", action="store_true")
    parser.add_argument("--fault-case", choices=("collector_sink_failure", "trace_cap"),
                        help="inject one bounded worker trace fault and audit raw retention")
    parser.add_argument("--preflight-only", action="store_true",
                        help="validate imports and frozen/supplemental input paths without starting servers or binaries")
    args = parser.parse_args()
    if args.trace_mode == "off" and args.fault_case is not None:
        parser.error("trace-off fault injection is unsupported")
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
    if not 1 <= args.rounds <= MAX_ROUNDS:
        parser.error(f"rounds must be 1..{MAX_ROUNDS}")
    if args.fault_case is not None and args.rounds != 1:
        parser.error("fault injection supports one round only")
    if args.rounds < 2 and not args.fresh_process and args.fault_case is None:
        parser.error("warm-repeat diagnosis requires at least two rounds")
    if args.fresh_process and args.rounds != 1:
        parser.error("fresh-process controls require exactly one round")
    extension = args.binary.resolve(strict=True)
    probe = args.probe_binary.resolve(strict=True)
    supplemental_source = args.supplemental_probe_source.resolve(strict=True)
    binding=json.loads(args.binding_plan.read_text());launcher=args.launcher_binary.resolve(strict=True)
    helper_sha=hashlib.sha256(extension.read_bytes()).hexdigest();launcher_sha=hashlib.sha256(launcher.read_bytes()).hexdigest()
    if CONTAINER_IMAGE != EXPECTED_CONTAINER_IMAGE:
        parser.error("fixture container image differs from pinned AL2023 image identity")
    if (binding.get("source_freeze",{}).get("sha256")!="0f600b9cf95860030e78cbe7e6185b48375ae82c8960982322393a0e19f6c039"
            or binding.get("build_manifest",{}).get("sha256")!="0e6407e2ea1166faad0e02eae50fda4177fc3460cc875f6a9ec7d57e12c01715"
            or helper_sha!=binding.get("current_binaries",{}).get("helper",{}).get("sha256")
            or launcher_sha!=binding.get("current_binaries",{}).get("launcher",{}).get("sha256")):
        parser.error("fixture helper/launcher or binding plan is not current-source-bound")
    repo=args.source_root.resolve(strict=True)
    for row in binding.get("current_probe_sources",[]):
        source=repo/row["path"]
        if not source.is_file() or source.is_symlink() or source.stat().st_size!=row["bytes"] or hashlib.sha256(source.read_bytes()).hexdigest()!=row["sha256"]:
            parser.error("current probe source differs from frozen binding: "+row["path"])
    if args.output.exists():
        if args.output.is_symlink() or not args.output.is_dir() or any(args.output.iterdir()):
            parser.error("output must be a unique empty directory when it already exists")
    else:
        args.output.mkdir(parents=True)

    fixture_path = Path(__file__).resolve()
    repo = args.source_root.resolve(strict=True)
    source_paths = [repo / "Cargo.toml", repo / "Cargo.lock",
                    repo / "python/exporter_memory_fixture.py",
                    repo / "python/telemetry_memory_fixture.py",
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
    source_path_set = {path.resolve() for path in source_paths}
    required_import_snapshots = (repo / "python/actions.py",
                                repo / "python/telemetry_memory_fixture.py")
    missing_import_snapshots = [str(path) for path in required_import_snapshots
                                if path.resolve() not in source_path_set]
    if missing_import_snapshots:
        raise ValueError("executed Python dependencies are absent from source snapshot list: "
                         + ", ".join(missing_import_snapshots))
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
    supplemental_snapshot = args.output / "source-snapshot" / "supplemental" / "pressure_probe.rs"
    supplemental_snapshot.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(supplemental_source, supplemental_snapshot)
    snapshots.append({"path": "SUPPLEMENTAL/pressure_probe.rs",
                      "bytes": supplemental_source.stat().st_size,
                      "sha256": hashlib.sha256(supplemental_source.read_bytes()).hexdigest(),
                      "classification": "supplemental probe, not frozen production source"})
    supplemental_manifest = supplemental_source.parent.parent / "Cargo.toml"
    supplemental_lock = supplemental_source.parent.parent / "Cargo.lock"
    for label, source in (("Cargo.toml", supplemental_manifest), ("Cargo.lock", supplemental_lock)):
        target = args.output / "source-snapshot" / "supplemental" / label
        shutil.copyfile(source, target)
        snapshots.append({"path": f"SUPPLEMENTAL/{label}", "bytes": source.stat().st_size,
                          "sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
                          "classification": "supplemental probe build input"})
    extension_copy = args.output / "telemetry-extension.bin"
    probe_copy = args.output / "supplemental-pressure-probe.bin"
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
    put_gate = {"key_suffix": "chunk-00000000.gtrace", "enabled": True,
                "entered": threading.Event(), "release": threading.Event(),
                "timeout_seconds": 20, "used": False, "lock": threading.Lock()}
    pressure_overlap = None
    extension_process = None
    probe_process = None
    reader_thread = None
    current_round = 1
    telemetry_batches = []
    worker_transcript = []
    error = None
    first_attempt, first_request, first_prefix = round_identity(1, args.fault_case)
    probe_command = [str(probe_copy), first_attempt, first_request, first_prefix,
                     "--trace-mode", args.trace_mode, "--rounds", str(args.rounds)]
    if args.fresh_process: probe_command.append("--fresh-process")
    if args.fault_case is not None:
        probe_command.extend(["--fault-case", args.fault_case])
    executed_fixture_paths = [
        Path(__file__).resolve(), Path(harness.__file__).resolve(),
        Path(helper_capture.__file__).resolve(),
        repo / "python/actions.py",
        repo / "python/telemetry_memory_fixture.py",
    ]
    missing = [str(path) for path in executed_fixture_paths if not path.is_file()]
    if missing:
        raise FileNotFoundError("executed fixture input missing: " + ", ".join(missing))
    result = {"schema_version": 1,
              "scope": "LOCAL_AL2023_WARM_REPEAT_HELPER_RETENTION_DIAGNOSTIC",
              "qualification_state": "DIAGNOSTIC_ONLY_NOT_QUALIFICATION",
              "requested_rounds": args.rounds,
              "trace_mode": args.trace_mode,
              "fresh_process": args.fresh_process,
              "source_freeze_sha256": binding["source_freeze"]["sha256"],
              "build_manifest_sha256": binding["build_manifest"]["sha256"],
              "helper_sha256": helper_sha,
              "launcher_sha256": launcher_sha,
              "fault_case": args.fault_case,
              "network_overlap_policy": pressure_gate_policy(args.trace_mode, args.fault_case, first_prefix),
              "sequential_rounds": [],
              "used_real_aws_credentials": False,
              "container_image": CONTAINER_IMAGE,
              "truststore_contract": "pinned-container default CA bundle plus generated mock server certificate; TLS verification required",
              "s3_endpoint_scope": "mock TLS S3 server on container loopback; fixture placeholder credentials only",
              "extension_command": helper_launch_command(launcher),
              "helper_executable_expected": str(CANONICAL_HELPER_PATH),
              "container_image_source": "loaded provided-al2023-linux-amd64-v1.tar; pinned docker image ID from vm-source-templates-v14/guest-run.sh",
              "probe_command": probe_command,
              "source_snapshots": snapshots,
              "executed_fixture_inputs": [
                  {"path": str(path), "bytes": path.stat().st_size,
                   "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                   **({"classification": "SUPPLEMENTAL_EVIDENCE_HARNESS_NOT_CANONICAL_COMPILED_INPUT"}
                      if path.resolve() == fixture_path else {})}
                  for path in executed_fixture_paths],
              "fixture_sha256": hashlib.sha256(fixture_path.read_bytes()).hexdigest(),
              "extension_sha256": hashlib.sha256(extension.read_bytes()).hexdigest(),
              "probe_sha256": hashlib.sha256(probe.read_bytes()).hexdigest(),
              "supplemental_probe_binding": {
                  "label": "SUPPLEMENTAL_PRESSURE_PROBE_NOT_FROZEN_PRODUCTION_SOURCE",
                  "source": str(supplemental_source),
                  "source_bytes": supplemental_source.stat().st_size,
                  "source_sha256": hashlib.sha256(supplemental_source.read_bytes()).hexdigest(),
                  "manifest_sha256": hashlib.sha256(supplemental_manifest.read_bytes()).hexdigest(),
                  "lock_sha256": hashlib.sha256(supplemental_lock.read_bytes()).hexdigest(),
                  "binary": str(probe),
                  "binary_bytes": probe.stat().st_size,
                  "binary_sha256": hashlib.sha256(probe.read_bytes()).hexdigest()},
              "binary_snapshots": {
                  "telemetry_extension": {"source": str(extension), "copy": str(extension_copy),
                                           "bytes": extension.stat().st_size,
                                           "sha256": hashlib.sha256(extension.read_bytes()).hexdigest()},
                  "supplemental_pressure_probe": {"source": str(probe), "copy": str(probe_copy),
                                                  "bytes": probe.stat().st_size,
                                                  "sha256": hashlib.sha256(probe.read_bytes()).hexdigest()}}}
    extension_out = args.output / "extension.stdout.log"
    extension_err = args.output / "extension.stderr.log"
    probe_err = args.output / "probe.stderr.log"
    probe_out = args.output / "probe.stdout.log"
    if args.preflight_only:
        openssl = shutil.which("openssl")
        if not openssl:
            raise FileNotFoundError("openssl executable missing from fixture image")
        version = subprocess.run([openssl, "version"], capture_output=True, timeout=3, check=True)
        result["preflight"] = {
            "status": "PREFLIGHT_PATHS_AND_IMPORTS_VALID_NO_SERVERS_OR_BINARIES_STARTED",
            "source_path_count": len(source_paths),
            "executed_fixture_input_count": len(executed_fixture_paths),
            "openssl_path": openssl,
            "openssl_version": version.stdout.decode("ascii", "replace").strip(),
            "fixture_imported": True,
            "helper_started": False,
            "launcher_started": False,
            "probe_started": False,
        }
        (args.output / "preflight.json").write_text(json.dumps(result["preflight"], indent=2, sort_keys=True) + "\n")
        print(json.dumps(result["preflight"], sort_keys=True))
        return 0
    try:
        exhaustion = subprocess.run([str(probe), "--fail-closed-exhaustion"],
                                    capture_output=True, timeout=10, check=False)
        result["fallible_exhaustion"] = {
            "scope": "separate supplemental fixed-heap allocator check; not production recorder exhaustion",
            "exit_code": exhaustion.returncode,
            "stdout": exhaustion.stdout.decode("utf-8", "replace"),
            "stderr_sha256": hashlib.sha256(exhaustion.stderr).hexdigest(),
            "stdout_sha256": hashlib.sha256(exhaustion.stdout).hexdigest(),
            "observed": exhaustion.returncode == 0 and b"observed=true" in exhaustion.stdout
                and b"IN_SCOPE_NULL_NO_SYSTEM_FALLBACK_SOURCE_BOUND" in exhaustion.stdout}
        if not result["fallible_exhaustion"]["observed"]:
            raise RuntimeError("supplemental fallible allocator exhaustion check failed")
        with __import__("tempfile").TemporaryDirectory(prefix="remote-trace-protocol-") as temp:
            cert, key = Path(temp) / "cert.pem", Path(temp) / "key.pem"
            cert_source_value = os.environ.get("QUALIFICATION_TLS_CERTIFICATE")
            key_source_value = os.environ.get("QUALIFICATION_TLS_PRIVATE_KEY")
            setup_receipt_value = os.environ.get("QUALIFICATION_TLS_SETUP_RECEIPT")
            if bool(cert_source_value) != bool(key_source_value) or bool(cert_source_value) != bool(setup_receipt_value):
                raise RuntimeError("outer-generated TLS certificate, key, and setup receipt must be provided together")
            if cert_source_value:
                cert_source, key_source, setup_source = map(Path, (cert_source_value, key_source_value, setup_receipt_value))
                if any(p.is_symlink() or not p.is_file() for p in (cert_source, key_source, setup_source)):
                    raise FileNotFoundError("outer-generated TLS fixture inputs must be regular non-symlink files")
                setup_metadata = json.loads(setup_source.read_text())
                cert_hash = hashlib.sha256(cert_source.read_bytes()).hexdigest()
                key_hash = hashlib.sha256(key_source.read_bytes()).hexdigest()
                if setup_metadata.get("status") != "OUTER_GUEST_OPENSSL_TLS_ASSETS_READY" or setup_metadata.get("public_certificate_sha256") != cert_hash or setup_metadata.get("test_private_key_sha256") != key_hash:
                    raise RuntimeError("outer TLS setup receipt does not bind certificate and key bytes")
                shutil.copyfile(cert_source, cert)
                shutil.copyfile(key_source, key)
                generation_mode = {"mode": "PREGENERATED_IN_SEALED_OUTER_GUEST", "setup_receipt_path": str(setup_source), "setup_receipt_sha256": hashlib.sha256(setup_source.read_bytes()).hexdigest(), "public_certificate_sha256": cert_hash, "test_private_key_sha256": key_hash, "private_key_archived": False}
                (args.output / "certificate-generation.stderr.log").write_bytes(b"openssl certificate generation was performed in the isolated outer guest; see outer-openssl-setup.json\n")
            else:
                generated = subprocess.run([
                    "openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
                    "-subj", "/CN=127.0.0.1", "-addext", "subjectAltName=IP:127.0.0.1,DNS:localhost",
                    "-addext", "basicConstraints=critical,CA:FALSE", "-addext", "extendedKeyUsage=serverAuth",
                    "-keyout", str(key), "-out", str(cert)], capture_output=True, check=True, timeout=20)
                (args.output / "certificate-generation.stderr.log").write_bytes(generated.stderr)
                generation_mode = {"mode": "GENERATED_INSIDE_FIXTURE_CONTAINER", "openssl_command": ["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1", "-subj", "/CN=127.0.0.1", "-addext", "subjectAltName=IP:127.0.0.1,DNS:localhost", "-addext", "basicConstraints=critical,CA:FALSE", "-addext", "extendedKeyUsage=serverAuth"]}
            (args.output / "certificate-generation-mode.json").write_text(json.dumps(generation_mode, indent=2, sort_keys=True) + "\n")
            mock_certificate = cert.read_bytes()
            (args.output / "public-certificate.pem").write_bytes(mock_certificate)
            if not DEFAULT_CA_BUNDLE.is_file() or DEFAULT_CA_BUNDLE.is_symlink():
                raise FileNotFoundError("pinned-container default CA bundle missing or symlinked")
            default_ca = DEFAULT_CA_BUNDLE.read_bytes()
            cert_marker = b"-----BEGIN CERTIFICATE-----"
            default_cert_count = default_ca.count(cert_marker)
            mock_cert_count = mock_certificate.count(cert_marker)
            if not default_ca or default_cert_count < 1 or mock_cert_count != 1:
                raise RuntimeError("default CA bundle or generated mock certificate has invalid PEM inventory")
            default_ca_archive = args.output / "default-ca-certificates.crt"
            default_ca_archive.write_bytes(default_ca)
            combined_truststore = args.output / "combined-truststore.pem"
            combined_bytes = default_ca.rstrip() + b"\n" + mock_certificate.lstrip()
            combined_truststore.write_bytes(combined_bytes)
            combined_cert_count = combined_bytes.count(cert_marker)
            if combined_cert_count != default_cert_count + 1:
                raise RuntimeError("combined truststore certificate count mismatch")
            truststore_metadata = {
                "schema_version": 1,
                "container_image": CONTAINER_IMAGE,
                "container_image_source": "provided-al2023-linux-amd64-v1.tar; verified docker image ID sha256:cf372407df7d815064757de1f75ed003d020d5255f77b963f2da7583d00fdaaa",
                "default_ca_bundle_source_path": str(DEFAULT_CA_BUNDLE),
                "default_ca_bundle_bytes": len(default_ca),
                "default_ca_bundle_sha256": hashlib.sha256(default_ca).hexdigest(),
                "default_ca_bundle_archived_path": str(default_ca_archive),
                "default_ca_certificate_count": default_cert_count,
                "mock_certificate_source_path": str(cert),
                "mock_certificate_bytes": len(mock_certificate),
                "mock_certificate_sha256": hashlib.sha256(mock_certificate).hexdigest(),
                "mock_certificate_count": mock_cert_count,
                "certificate_generation": generation_mode,
                "fixture_private_key_sha256": hashlib.sha256(key.read_bytes()).hexdigest(),
                "fixture_private_key_archived": False,
                "combined_truststore_path": str(combined_truststore),
                "combined_truststore_bytes": len(combined_bytes),
                "combined_truststore_sha256": hashlib.sha256(combined_bytes).hexdigest(),
                "combined_certificate_count": combined_cert_count,
                "tls_verification": "required; no verify=False/CERT_NONE; generated mock CA cert appended to pinned image default CA bundle",
                "ssl_cert_file_environment_variable": str(combined_truststore),
            }
            (args.output / "truststore-metadata.json").write_text(
                json.dumps(truststore_metadata, indent=2, sort_keys=True) + "\n")
            # Prove the generated server certificate validates using the exact combined bundle.
            client_context = ssl.create_default_context(cafile=str(combined_truststore))
            if client_context.verify_mode != ssl.CERT_REQUIRED or not client_context.check_hostname:
                raise RuntimeError("TLS client context does not require certificate and hostname verification")
            s3 = harness.ThreadingHTTPServer(
                ("127.0.0.1", 0),
                gate_aware_s3_handler(objects, s3_events, args.output, put_gate))
            s3.daemon_threads = True
            tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            tls.load_cert_chain(cert, key)
            s3.socket = tls.wrap_socket(s3.socket, server_side=True)
            s3_thread = threading.Thread(target=s3.serve_forever, daemon=True)
            s3_thread.start()
            with socket.create_connection(s3.server_address, timeout=3) as probe_socket:
                with client_context.wrap_socket(probe_socket, server_hostname="127.0.0.1") as verified_socket:
                    truststore_metadata["verified_tls_peer_certificate_sha256"] = hashlib.sha256(
                        verified_socket.getpeercert(binary_form=True)).hexdigest()
            (args.output / "truststore-metadata.json").write_text(
                json.dumps(truststore_metadata, indent=2, sort_keys=True) + "\n")
            env = {k: v for k, v in os.environ.items()
                   if not k.startswith(("AWS_", "TELEMETRY_"))
                   and k.upper() not in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY")}
            env.update({"AWS_LAMBDA_RUNTIME_API": f"127.0.0.1:{runtime.server_port}",
                        "CAMPAIGN_BUCKET": BUCKET, "CAMPAIGN_ID": CAMPAIGN,
                        "AWS_ENDPOINT_URL_S3": f"https://127.0.0.1:{s3.server_port}",
                        "AWS_ACCESS_KEY_ID": "fixture-access-key", "AWS_SECRET_ACCESS_KEY": "fixture-secret-key",
                        "AWS_REGION": "us-east-1", "AWS_EC2_METADATA_DISABLED": "true",
                        "SSL_CERT_FILE": str(combined_truststore),
                        "QUALIFICATION_CONTAINER_IMAGE": CONTAINER_IMAGE,
                        "NO_PROXY": "127.0.0.1,localhost,sandbox.localdomain",
                        "no_proxy": "127.0.0.1,localhost,sandbox.localdomain",
                        "AWS_CONFIG_FILE": "/dev/null", "AWS_SHARED_CREDENTIALS_FILE": "/dev/null",
                        "MALLOC_ARENA_MAX": "1"})
            extension_started = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
            canonical_helper_binding = verify_canonical_helper(CANONICAL_HELPER_PATH, helper_sha)
            result["canonical_helper_binding"] = canonical_helper_binding
            with extension_out.open("wb") as stdout, extension_err.open("wb") as stderr:
                extension_process = subprocess.Popen(helper_launch_command(launcher), env=env, stdout=stdout, stderr=stderr)
            environment_deadline = time.monotonic() + 5
            inherited_cert_file = None
            inherited_image = None
            while time.monotonic() < environment_deadline:
                if extension_process.poll() is not None:
                    raise RuntimeError("helper exited before inherited environment verification")
                proc_environment = Path(f"/proc/{extension_process.pid}/environ").read_bytes().split(b"\0")
                inherited_environment = {}
                for entry in proc_environment:
                    if b"=" in entry:
                        key_bytes, value_bytes = entry.split(b"=", 1)
                        inherited_environment[os.fsdecode(key_bytes)] = os.fsdecode(value_bytes)
                inherited_cert_file = inherited_environment.get("SSL_CERT_FILE")
                inherited_image = inherited_environment.get("QUALIFICATION_CONTAINER_IMAGE")
                if inherited_cert_file == str(combined_truststore) and inherited_image == CONTAINER_IMAGE:
                    break
                time.sleep(0.01)
            if inherited_cert_file != str(combined_truststore) or inherited_image != CONTAINER_IMAGE:
                raise RuntimeError("helper process did not inherit the bound truststore/container identity")
            (args.output / "helper-inherited-environment.json").write_text(json.dumps({
                "helper_pid": extension_process.pid,
                "ssl_cert_file_expected": str(combined_truststore),
                "ssl_cert_file_observed": inherited_cert_file,
                "container_image_expected": CONTAINER_IMAGE,
                "container_image_observed": inherited_image,
                "verification": "PASS",
            }, indent=2, sort_keys=True) + "\n")
            if not state.registered.wait(10) or not state.subscribed.wait(10):
                raise RuntimeError("extension failed registration or telemetry subscription")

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
            previous_metadata_values = set()
            for round_number in range(1, args.rounds + 1):
                current_round = round_number
                attempt, request, prefix = round_identity(round_number, args.fault_case)
                deadline = time.monotonic() + args.timeout_seconds
                line = read_worker_line(lines, worker_transcript, max(1, deadline - time.monotonic()))
                pressure_marker = validate_pressure_marker(line, extension_process.pid)
                round_started_monotonic = time.monotonic()
                pressure_fields = pressure_marker["fields"]
                worker_pressure_pid = pressure_marker["worker_pid"]
                worker_pressure_live = pressure_marker["live"]
                worker_pressure_peak = pressure_marker["peak"]
                worker_pressure_cap = pressure_marker["cap"]
                if probe_process.stdin is None:
                    raise RuntimeError("supplemental probe stdin is unavailable for pressure phase")
                gate_policy = pressure_gate_policy(args.trace_mode, args.fault_case, prefix)
                gate_required = gate_policy["applicability"] == "REQUIRED"
                with put_gate["lock"]:
                    put_gate.update({"key_suffix": gate_policy["key_suffix"],
                                     "enabled": gate_required,
                                     "entered": threading.Event(), "release": threading.Event(),
                                     "used": False, "held_ns": None, "released": None})
                probe_process.stdin.write("START_PRODUCTION\n")
                probe_process.stdin.flush()
                samples = []
                gate_event = None
                response_hold_ns = None
                if gate_required:
                    if not put_gate["entered"].wait(max(1, deadline - time.monotonic())):
                        raise TimeoutError("helper did not begin the applicable gated upload boundary")
                    held_started_ns = time.monotonic_ns()
                    for _ in range(5):
                        if probe_process.poll() is not None:
                            raise RuntimeError("worker exited while its pressure allocation should be live")
                        sample = proc_memory_sample(extension_process.pid)
                        sample["within_40_mib_vmsize"] = sample["vmsize_kib"] * 1024 <= 40 * 1024 * 1024
                        samples.append(sample)
                        time.sleep(0.1)
                    sample_identity = samples[0]
                    helper_target_identity = {
                        "namespace_pid": extension_process.pid,
                        "host_pid": sample_identity["nspid_hierarchy"][0],
                        "start_ticks": sample_identity["start_ticks"],
                        "nspid_hierarchy": sample_identity["nspid_hierarchy"],
                        "exe": sample_identity["exe"],
                    }
                    put_gate["release"].set()
                    gate_event = wait_gate_response_record(s3_events, gate_policy["key_suffix"])
                    response_hold_ns = gate_event.get("response_hold_ns")
                    pressure_overlap = {
                        "applicability": "REQUIRED",
                        "verified": validate_pressure_overlap(samples, extension_process.pid, response_hold_ns),
                        "gate_observed": gate_event.get("response_gate_released") is True,
                        "gate_kind": gate_policy["gate_kind"],
                        "gate_key": gate_event.get("key"),
                        "worker_pid": worker_pressure_pid,
                        "helper_pid": extension_process.pid,
                        "helper_target_identity": helper_target_identity,
                        "worker_charged_live_bytes_at_hold": worker_pressure_live,
                        "worker_charged_peak_bytes_at_hold": worker_pressure_peak,
                        "worker_capacity_bytes": worker_pressure_cap,
                        "helper_vm_samples_during_held_put": samples,
                        "overlap_window_ns": time.monotonic_ns() - held_started_ns,
                        "s3_response_hold_ns": response_hold_ns,
                        "scope": "worker fixed-heap pressure overlapped a real helper trace or terminal control-artifact PUT; allocator maxima are not synchronized and VmRSS is not a cap",
                    }
                    require_pressure_overlap(samples, extension_process.pid, response_hold_ns, result)
                else:
                    put_gate["release"].set()
                    pressure_overlap = {
                        "applicability": "NOT_APPLICABLE", "verified": False,
                        "gate_observed": False, "gate_kind": "none",
                        "reason": gate_policy["reason"],
                        "worker_pid": worker_pressure_pid,
                        "helper_pid": extension_process.pid,
                        "worker_charged_live_bytes_at_hold": worker_pressure_live,
                        "worker_charged_peak_bytes_at_hold": worker_pressure_peak,
                        "worker_capacity_bytes": worker_pressure_cap,
                        "helper_vm_samples_during_held_put": [],
                        "scope": "worker pressure marker and fault teardown are checked; no network overlap is claimed because this fault path has no worker chunk PUT boundary",
                    }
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
                if pressure_overlap["applicability"] == "NOT_APPLICABLE":
                    observed_chunk_puts = [event for event in s3_events
                        if event.get("method") == "PUT"
                        and event.get("key", "").startswith(prefix + "/trace/chunk-")
                        and event.get("key", "").endswith(".gtrace")]
                    pressure_overlap["observed_worker_chunk_put_count"] = len(observed_chunk_puts)
                    if observed_chunk_puts:
                        raise RuntimeError("collector sink failure unexpectedly emitted a worker chunk PUT")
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
                if worker.get("heap", {}).get("charged_peak_bytes", 0) < 12 * 1024 * 1024:
                    raise RuntimeError("worker charged heap peak did not include supplemental pressure phase")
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
                chunks = index.get("chunks") or []
                metadata = index.get("metadata") or {}
                if args.trace_mode == "on" and args.fault_case is None:
                    if index.get("written_events", 0) < 1_000:
                        raise RuntimeError(f"round {round_number} lacks the representative event set")
                    if not chunks or chunks[0].get("first_sequence") != 0:
                        raise RuntimeError(f"round {round_number} trace sequence did not restart at zero")
                    metadata_key = "supplemental-pressure-bounded-metadata"
                    if metadata_key not in metadata:
                        raise RuntimeError(f"round {round_number} metadata is absent")
                    expected_metadata = f"round-{round_number}-" + "m" * (128 * 1024 - 16)
                    if metadata.get(metadata_key) != expected_metadata or set(metadata) != {metadata_key}:
                        raise RuntimeError(f"round {round_number} metadata does not match its exact current-round value")
                    metadata_digest = hashlib.sha256(expected_metadata.encode()).hexdigest()
                    if metadata_digest in previous_metadata_values:
                        raise RuntimeError(f"previous-round metadata value repeated in round {round_number}")
                    previous_metadata_values.add(metadata_digest)
                elif args.trace_mode == "off" and args.fault_case is None:
                    if index.get("written_events", 0) != 0 or chunks or metadata:
                        raise RuntimeError("trace-off control emitted detailed trace events or metadata")
                elif args.fault_case is not None:
                    if not chunks and index.get("written_events", 0) != 0:
                        raise RuntimeError("fault trace summary malformed")
                manifest_path = workspace / "trace/helper-trace-artifacts.json"
                manifest = validate_manifest(manifest_path, attempt, request, prefix,
                                             expected_trace_complete, args.fault_case)
                manifest_hash = hashlib.sha256(manifest_path.read_bytes()).hexdigest()

                # Warm sessions must be paced before the platform RuntimeDone event
                # starts helper target sampling and before the next worker round.
                pacing_required = warm_round_pacing_required(args.rounds, args.fresh_process, args.fault_case)
                runtime_done_pacing = (enforce_minimum_round_pacing(round_started_monotonic)
                    if pacing_required else {
                        "minimum_elapsed_seconds": 0.0,
                        "elapsed_before_wait_seconds": max(0.0, time.monotonic() - round_started_monotonic),
                        "wait_seconds": 0.0,
                        "elapsed_after_wait_seconds": max(0.0, time.monotonic() - round_started_monotonic)})
                runtime_done_pacing["required"] = pacing_required
                runtime_done_pacing["minimum_met_before_runtime_done"] = (
                    not pacing_required or runtime_done_pacing["elapsed_after_wait_seconds"]
                    >= runtime_done_pacing["minimum_elapsed_seconds"])
                if not runtime_done_pacing["minimum_met_before_runtime_done"]:
                    raise RuntimeError("warm round minimum pacing not met before platform RuntimeDone")
                # Keep the worker alive through RuntimeDone, helper sampling, and cleanup.
                runtime_done_send_started = time.monotonic()
                telemetry_batches.append(send_telemetry([
                    {"type": "platform.runtimeDone", "record": {"requestId": request}},
                    {"type": "platform.report", "record": {"requestId": request}},
                ]))
                runtime_done_pacing["elapsed_at_platform_runtime_done_send_seconds"] = (
                    runtime_done_send_started - round_started_monotonic)
                runtime_done_pacing["elapsed_after_platform_runtime_done_send_seconds"] = (
                    time.monotonic() - round_started_monotonic)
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
                                "simultaneous_pressure_overlap": pressure_overlap,
                                "runtime_done_pacing": runtime_done_pacing,
                                "partial_workspace_retained": workspace.is_dir(),
                                "retention_integrity": retention_result,
                                "retained_workspace_trace_files": sorted(
                                    path.name for path in (workspace / "trace").glob("chunk-*.gtrace"))
                                    if args.fault_case is not None else []}
                round_results.append(round_result)
                result["sequential_rounds"] = round_results
                (args.output / "partial-round-results.json").write_text(json.dumps(round_results, indent=2, sort_keys=True) + "\n")
                # Body files and event metadata remain on disk; retire only the
                # verified round objects from mock-server memory and byte accounting.
                retired = s3.RequestHandlerClass.retire_prefix(prefix)
                round_result["mock_s3_payloads_retired_after_verification"] = retired
                platform_retired = s3.RequestHandlerClass.retire_completed_platform_payloads(request)
                round_result["mock_s3_platform_payloads_retired_after_verification"] = platform_retired

                release = f"RUNTIME_DONE {round_number}"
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
            state.event_queue.put({"eventType": "SHUTDOWN", "deadlineMs": int(time.time() * 1000) + 15_000})
            try:
                extension_process.wait(timeout=args.timeout_seconds)
            except subprocess.TimeoutExpired:
                raise TimeoutError("extension did not exit after shutdown event")
            launcher_rlimit = harness.parse_launcher_rlimit(extension_err.read_bytes())
            allocator_snapshots = harness.parse_allocator_snapshots(extension_err.read_bytes())
            pressure_overlaps = [item["simultaneous_pressure_overlap"] for item in round_results]
            pressure_overlap = aggregate_pressure_overlaps(pressure_overlaps, args.rounds)
            fixture_complete = completion_predicate(
                extension_exit_code=extension_process.returncode,
                round_results=round_results,
                sampler_domains_count=len(sampler_domains),
                requested_rounds=args.rounds,
                pressure_overlap=pressure_overlap,
                fallible_exhaustion=result.get("fallible_exhaustion", {}),
                helper_launcher_rlimit=launcher_rlimit,
                helper_allocator_snapshots=allocator_snapshots,
                fault_case=args.fault_case,
            )
            result.update({"extension_exit_code": extension_process.returncode,
                           "extension_command_started_utc": extension_started,
                           "extension_command_finished_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                           "runtime_events": state.events,
                           "telemetry_batches": telemetry_batches,
                           "s3_uploaded_keys": [event.get("key") for event in s3_events
                                                if event.get("method") == "PUT"],
                           "s3_events": s3_events,
                           "helper_launcher_rlimit": launcher_rlimit,
                           "helper_allocator_snapshots": allocator_snapshots,
                           "probe_stdout_lines": worker_transcript,
                           "sequential_rounds": round_results,
                           "worker_identity_same_across_rounds": len({(item["worker_before_runtime_done"].get("worker_pid"), item["worker_before_runtime_done"].get("worker_start_ticks")) for item in round_results}) == 1,
                           "helper_pid_same_across_rounds": helper_pid is not None and all(
                               item["late_receipt"].get("sampler_summary", {}).get("sampler_pid") == helper_pid
                               for item in round_results),
                           "sampler_clock_domains_distinct": len(sampler_domains) == args.rounds,
                           "simultaneous_pressure_overlap": pressure_overlap,
                           "complete": fixture_complete,
                           "limitation": "Twenty sequential synthetic worker-pressure rounds in one AL2023 helper process are a diagnostic for warm retention only; not qualification evidence, an AWS Lambda result, synchronized allocator maxima, RSS proof, or deployment evidence.",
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
        put_gate["release"].set()
        # On fixture failure, stop the probe without fabricating the platform
        # Runtime completion boundary; prior logs and workspace evidence are retained.
        if probe_process is not None and probe_process.poll() is None:
            if error is not None:
                result["probe_failure_cleanup"] = stop_probe_after_fixture_error(probe_process, timeout_seconds=5)
            else:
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
        put_gate["release"].set()
        if extension_process is not None and extension_process.poll() is None:
            extension_process.kill()
            extension_process.wait(timeout=5)
        if reader_thread is not None:
            reader_thread.join(timeout=5)
            result["probe_stdout_reader_finished"] = not reader_thread.is_alive()
        # Keep surviving partial evidence before Docker removes its isolated /tmp.
        retained = []
        retained_bytes = 0
        attempt_sources = [(f"attempt-{number}", Path(f"/tmp/harsh-granular-v3-{round_identity(number, args.fault_case)[0]}"))
                           for number in range(1, args.rounds + 1)]
        for label, source in (*attempt_sources,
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
        if args.fault_case is not None:
            rr=result.get("sequential_rounds") or []
            result.update({"failure_case":args.fault_case,
                "fault_triggered":bool(rr) and all(x.get("helper_receipt_incomplete") and x.get("late_receipt",{}).get("status")=="INCOMPLETE" for x in rr),
                "failure_type":"TRACE_CAP" if args.fault_case=="trace_cap" else "COLLECTOR_SINK_FAILURE",
                "helper_teardown_complete":bool(rr) and all(x.get("helper_receipt_settled") for x in rr),
                "worker_teardown_complete":result.get("probe_exit_code")==0 and result.get("extension_exit_code")==0,
                "partial_evidence_retained":bool(rr) and all(x.get("partial_workspace_retained") and x.get("retention_integrity",{}).get("audit",{}).get("complete") for x in rr)})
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
