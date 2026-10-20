#!/usr/bin/env python3
"""Reverify a v4 archive with namespace-aware outer /proc identity joining.

This is a post-run offline verifier revision. It does not alter or replace the
verifier bytes executed by the archived fixture and does not change the scope
or qualification classification of the underlying run.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import tarfile

EXPECTED_WORKER_HEAP = 16 * 1024 * 1024
EXPECTED_HELPER_RUST_HEAP = 31 * 1024 * 1024
EXPECTED_HELPER_AS = 40 * 1024 * 1024
MIN_HELD_PUT_NS = 400_000_000
MAX_HELPER_VM_KIB = EXPECTED_HELPER_AS // 1024
HELPER_EXE = "/opt/granular-telemetry/telemetry-extension"


class EvidenceError(ValueError):
    pass


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def file_sha(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _safe_member_name(name: str) -> str:
    normalized = name
    while normalized.startswith("./"):
        normalized = normalized[2:]
    path = PurePosixPath(normalized)
    if not normalized or path.is_absolute() or ".." in path.parts:
        raise EvidenceError(f"unsafe tar member path: {name!r}")
    return normalized


def read_verified_archive(path: Path, expected_sha256: str, expected_bytes: int) -> tuple[dict[str, bytes], dict]:
    if path.is_symlink() or not path.is_file():
        raise EvidenceError("archive must be a non-symlink regular file")
    if (type(expected_bytes) is not int or expected_bytes <= 0
            or not isinstance(expected_sha256, str) or not re.fullmatch(r"[0-9a-f]{64}", expected_sha256)
            or path.stat().st_size != expected_bytes or file_sha(path) != expected_sha256):
        raise EvidenceError("raw archive size or SHA-256 differs from its sidecar receipt")

    payload: dict[str, bytes] = {}
    directories = set()
    with tarfile.open(path, mode="r:gz") as archive:
        members = archive.getmembers()
        if len(members) > 20_000:
            raise EvidenceError("tar member count exceeds verifier bound")
        for member in members:
            name = _safe_member_name(member.name)
            if member.isdir():
                directories.add(name)
                continue
            if not member.isfile():
                raise EvidenceError(f"unexpected non-file archive member: {member.name}")
            if name in payload:
                raise EvidenceError(f"duplicate archive member: {name}")
            source = archive.extractfile(member)
            if source is None:
                raise EvidenceError(f"archive member cannot be read: {name}")
            payload[name] = source.read()

    rows = payload.get("artifact-hashes.tsv")
    if rows is None:
        raise EvidenceError("archive hash inventory is missing")
    listed: dict[str, str] = {}
    for line_number, line in enumerate(rows.decode("utf-8").splitlines(), 1):
        try:
            expected, absolute = line.split("  ", 1)
        except ValueError as error:
            raise EvidenceError(f"malformed artifact hash row {line_number}") from error
        marker = "/results/"
        if not re.fullmatch(r"[0-9a-f]{64}", expected) or marker not in absolute:
            raise EvidenceError(f"invalid artifact hash row {line_number}")
        relative = _safe_member_name(absolute.rsplit(marker, 1)[1])
        if relative == "artifact-hashes.tsv" or relative in listed:
            raise EvidenceError(f"duplicate or self-referential inventory row: {relative}")
        listed[relative] = expected

    actual = set(payload) - {"artifact-hashes.tsv"}
    if actual != set(listed):
        raise EvidenceError(
            f"hash inventory membership mismatch: unlisted={sorted(actual-set(listed))}, "
            f"missing={sorted(set(listed)-actual)}")
    mismatches = [name for name, expected in listed.items() if sha256(payload[name]) != expected]
    if mismatches:
        raise EvidenceError(f"raw artifact hashes mismatch: {mismatches[:8]}")
    return payload, {
        "archive_bytes": path.stat().st_size,
        "archive_sha256": expected_sha256,
        "regular_file_members": len(payload),
        "hash_inventory_rows": len(listed),
        "hashes_match": True,
        "directories": len(directories),
    }


def json_member(payload: dict[str, bytes], name: str, cap: int = 32 * 1024 * 1024):
    raw = payload.get(name)
    if raw is None or len(raw) > cap:
        raise EvidenceError(f"missing or oversized JSON artifact: {name}")
    value = json.loads(raw)
    if not isinstance(value, dict):
        raise EvidenceError(f"JSON object expected: {name}")
    return value


def _int(value):
    return value if type(value) is int else None


def _nspid_values(value):
    if not isinstance(value, str):
        return None
    parts = value.split()
    if not parts or any(not item.isdigit() or int(item) <= 0 for item in parts):
        return None
    values = [int(item) for item in parts]
    # NSpid values live in distinct namespace levels, so equal integers at
    # different positions do not identify the same process namespace.
    return values


def validate_helper_process_rows(rows, expected_identity: dict,
                                 expected_exe_sha256: str,
                                 expected_exe_bytes: int,
                                 max_vm_kib: int = MAX_HELPER_VM_KIB,
                                 expected_exe: str = HELPER_EXE):
    """Join inner PID identity to host observations through the NSpid suffix.

    The in-container report's legacy `host_pid` field is the PID visible inside
    that container. The outer sampler sees the full host-to-container NSpid
    chain, so derive its host PID from those observations and require a unique,
    stable outer identity.
    """
    helper_namespace_pid = expected_identity.get("namespace_pid") if isinstance(expected_identity, dict) else None
    expected_start_ticks = expected_identity.get("start_ticks") if isinstance(expected_identity, dict) else None
    inner_namespace = expected_identity.get("nspid_hierarchy") if isinstance(expected_identity, dict) else None
    if (type(helper_namespace_pid) is not int or helper_namespace_pid <= 0
            or type(expected_start_ticks) is not int or expected_start_ticks <= 0
            or not isinstance(inner_namespace, list)
            or any(type(item) is not int or item <= 0 for item in inner_namespace)
            or not inner_namespace or inner_namespace[-1] != helper_namespace_pid
            or not isinstance(expected_exe_sha256, str)
            or re.fullmatch(r"[0-9a-f]{64}", expected_exe_sha256) is None
            or type(expected_exe_bytes) is not int or expected_exe_bytes <= 0):
        return False, {"reason": "invalid_expected_process_identity_or_exe_hash", "matched_rows": 0}
    matched = []
    for entry in rows:
        process = entry.get("helper") if isinstance(entry, dict) else None
        if not isinstance(process, dict):
            continue
        namespace = _nspid_values(process.get("nspid"))
        if (namespace is None or len(namespace) <= len(inner_namespace)
                or namespace[-len(inner_namespace):] != inner_namespace):
            continue
        matched.append((entry, process, namespace))

    if not matched:
        return False, {"reason": "helper_pid_not_found_in_nspid_hierarchy", "matched_rows": 0}
    identities = set()
    namespace_identities = set()
    errors = []
    maps_seen = 0
    for entry, process, namespace in matched:
        host_pid = process.get("pid")
        start_ticks = process.get("start_ticks")
        status = process.get("status_values")
        if process.get("stat_error") is not None:
            errors.append("proc_stat_read_error")
        if process.get("status_error") is not None:
            errors.append("proc_status_read_error")
        if (type(host_pid) is not int or host_pid <= 0 or namespace[0] != host_pid
                or type(start_ticks) is not int or start_ticks <= 0):
            errors.append("invalid_pid_or_start_ticks")
            continue
        identities.add((host_pid, start_ticks))
        namespace_identities.add(tuple(namespace))
        if start_ticks != expected_start_ticks:
            errors.append("kernel_start_ticks_mismatch")
        if namespace[-len(inner_namespace):] != inner_namespace or len(namespace) <= len(inner_namespace):
            errors.append("inner_pid_namespace_suffix_mismatch")
        if process.get("exe") != expected_exe:
            errors.append("executable_path_mismatch")
        if (process.get("exe_hash_error") is not None
                or process.get("exe_sha256") != expected_exe_sha256
                or process.get("exe_sha256_matches_expected") is not True
                or type(process.get("exe_hash_bytes")) is not int
                or process.get("exe_hash_bytes") != expected_exe_bytes):
            errors.append("live_executable_sha256_mismatch_or_unavailable")
        vm = None
        if isinstance(status, dict):
            raw_vm = status.get("VmSize")
            if isinstance(raw_vm, str):
                tokens = raw_vm.split()
                if len(tokens) >= 2 and tokens[0].isdigit() and tokens[1] == "kB":
                    vm = int(tokens[0])
        if vm is None:
            errors.append("missing_vmsize")
        elif vm > max_vm_kib:
            errors.append("vmsize_cap_exceeded")
        snapshot = process.get("maps_snapshot")
        if isinstance(snapshot, dict):
            maps_seen += 1
            if (type(snapshot.get("bytes")) is not int or snapshot["bytes"] < 0
                    or snapshot["bytes"] > 65_536 or snapshot.get("truncated") is not False
                    or not isinstance(snapshot.get("path"), str)):
                errors.append("invalid_maps_snapshot")

    if len(identities) != 1:
        errors.append("ambiguous_or_changed_outer_host_pid_start_ticks")
    if len(namespace_identities) != 1:
        errors.append("ambiguous_or_changed_outer_nspid_hierarchy")
    if maps_seen == 0:
        errors.append("no_maps_snapshot")
    if len(matched) < 3:
        errors.append("too_few_live_helper_samples")
    return not errors, {
        "reason": None if not errors else ";".join(sorted(set(errors))),
        "matched_rows": len(matched),
        "outer_host_pid": next(iter(identities))[0] if len(identities) == 1 else None,
        "start_ticks": next(iter(identities))[1] if len(identities) == 1 else None,
        "outer_nspid_hierarchy": list(next(iter(namespace_identities))) if len(namespace_identities) == 1 else None,
        "inner_namespace_suffix": inner_namespace,
        "legacy_inner_host_pid_field": expected_identity.get("host_pid"),
        "maps_snapshots": maps_seen,
        "max_vm_kib": max((
            int(process["status_values"]["VmSize"].split()[0])
            for _, process, _ in matched
            if isinstance(process.get("status_values"), dict)
            and isinstance(process["status_values"].get("VmSize"), str)
            and process["status_values"]["VmSize"].split()
            and process["status_values"]["VmSize"].split()[0].isdigit()), default=None),
        "max_vm_cap_kib": max_vm_kib,
    }


def _s3_body_member(event):
    body_path = event.get("body_path")
    if not isinstance(body_path, str) or "/output/" not in body_path:
        return None
    return _safe_member_name(body_path.rsplit("/output/", 1)[1])


def validate_pressure_metrics(overlap):
    helper_pid = overlap.get("helper_pid")
    worker_pid = overlap.get("worker_pid")
    live = _int(overlap.get("worker_charged_live_bytes_at_hold"))
    peak = _int(overlap.get("worker_charged_peak_bytes_at_hold"))
    cap = _int(overlap.get("worker_capacity_bytes"))
    samples = overlap.get("helper_vm_samples_during_held_put") or []
    helper_samples_ok = bool(samples) and all(
        isinstance(sample, dict) and sample.get("pid") == helper_pid
        and type(sample.get("vmsize_kib")) is int
        and sample["vmsize_kib"] <= MAX_HELPER_VM_KIB
        and sample.get("within_40_mib_vmsize") is True for sample in samples)
    ok = (overlap.get("verified") is True
          and type(worker_pid) is int and type(helper_pid) is int and worker_pid != helper_pid
          and cap == EXPECTED_WORKER_HEAP
          and live is not None and 12 * 1024 * 1024 <= live <= EXPECTED_WORKER_HEAP
          and peak is not None and live <= peak <= EXPECTED_WORKER_HEAP
          and len(samples) >= 3 and helper_samples_ok)
    return ok, {"worker_pid": worker_pid, "helper_pid": helper_pid,
                "worker_live_bytes": live, "worker_peak_bytes": peak,
                "worker_cap_bytes": cap, "helper_samples": len(samples)}


def validate_held_put(overlap, put_events):
    key = overlap.get("helper_first_chunk_put_key")
    matches = [event for event in put_events if event.get("key") == key]
    hold_ns = _int(overlap.get("s3_response_hold_ns"))
    overlap_ns = _int(overlap.get("overlap_window_ns"))
    ok = (hold_ns is not None and hold_ns >= MIN_HELD_PUT_NS
          and overlap_ns is not None and overlap_ns >= MIN_HELD_PUT_NS
          and len(matches) == 1 and matches[0].get("status") == 200
          and matches[0].get("response_gate_released") is True
          and matches[0].get("response_hold_ns") == hold_ns
          and type(matches[0].get("bytes")) is int and matches[0]["bytes"] > 0
          and isinstance(matches[0].get("sha256"), str)
          and re.fullmatch(r"[0-9a-f]{64}", matches[0]["sha256"]) is not None)
    return ok, {"held_put_matches": len(matches), "hold_ns": hold_ns,
                "overlap_window_ns": overlap_ns,
                "body_bytes": matches[0].get("bytes") if len(matches) == 1 else None}


def validate_allocator_caps(report):
    launcher = report.get("helper_launcher_rlimit") or {}
    snapshots = report.get("helper_allocator_snapshots") or []
    ok = (launcher.get("requested_bytes") == EXPECTED_HELPER_AS
          and launcher.get("effective_bytes") == EXPECTED_HELPER_AS
          and launcher.get("hard_bytes") == EXPECTED_HELPER_AS
          and type(launcher.get("vm_size_before_bytes")) is int
          and 0 < launcher["vm_size_before_bytes"] < EXPECTED_HELPER_AS
          and {item.get("boundary") for item in snapshots if isinstance(item, dict)}
              == {"startup", "shutdown"}
          and len(snapshots) == 2
          and all(isinstance(item, dict)
                  and item.get("cap_bytes") == EXPECTED_HELPER_RUST_HEAP
                  and type(item.get("high_water_bytes")) is int
                  and 0 <= item["high_water_bytes"] <= EXPECTED_HELPER_RUST_HEAP
                  and type(item.get("denied_allocations")) is int
                  and item["denied_allocations"] == 0 for item in snapshots))
    return ok, {"launcher": launcher, "allocator_snapshots": snapshots}


def verify_payload_evidence(report, payload, candidate_manifest, candidate_manifest_bytes,
                            preparation_receipt, helper_process_samples):
    checks: dict[str, bool] = {}
    notes: dict[str, object] = {}
    report_fixture_sha = report.get("fixture_sha256")
    executed = report.get("executed_fixture_inputs") or []
    executed_fixture = next((row for row in executed if isinstance(row, dict)
                             and row.get("path", "").endswith("pressure_v4_protocol_fixture.py")), {})
    rows_by_path = {row.get("path"): row for row in candidate_manifest.get("files", [])
                    if isinstance(row, dict)}

    copied_manifest = payload.get("candidate-manifest.json", b"")
    checks["candidate_manifest_bound_to_preparation"] = (
        bool(copied_manifest)
        and sha256(candidate_manifest_bytes) == preparation_receipt.get("candidate_manifest_sha256")
        and copied_manifest == candidate_manifest_bytes
        and candidate_manifest.get("classification") == "NOT_CANONICAL_NOT_ADMISSION"
        and candidate_manifest.get("admission_eligible") is False)
    checks["candidate_manifest_raw_copy_matches_input"] = (
        bool(copied_manifest) and json.loads(copied_manifest) == candidate_manifest)
    helper_row = rows_by_path.get("binaries/telemetry-extension", {})
    launcher_row = rows_by_path.get("binaries/telemetry-limit-launcher", {})
    fixture_row = next((row for path, row in rows_by_path.items()
                        if path.endswith("pressure_v4_protocol_fixture.py")), {})
    checks["exact_helper_launcher_and_gate_fixture_hashes"] = (
        isinstance(helper_row.get("sha256"), str) and helper_row.get("bytes", 0) > 0
        and isinstance(launcher_row.get("sha256"), str) and launcher_row.get("bytes", 0) > 0
        and isinstance(fixture_row.get("sha256"), str)
        and report_fixture_sha == fixture_row.get("sha256")
        and executed_fixture.get("sha256") == fixture_row.get("sha256")
        and preparation_receipt.get("gate_harness", {}).get("sha256") == fixture_row.get("sha256"))
    try:
        guest_candidate_validation = json.loads(payload.get("guest-run.log", b"").splitlines()[0])
    except (IndexError, json.JSONDecodeError, UnicodeDecodeError):
        guest_candidate_validation = {}
    checks["guest_preexec_candidate_hash_inventory"] = (
        guest_candidate_validation.get("candidate_id") == candidate_manifest.get("candidate_id")
        and guest_candidate_validation.get("classification") == "NOT_CANONICAL_NOT_ADMISSION"
        and guest_candidate_validation.get("admission_eligible") is False
        and guest_candidate_validation.get("files") == len(candidate_manifest.get("files", []))
        and guest_candidate_validation.get("helper_sha256") == helper_row.get("sha256")
        and guest_candidate_validation.get("launcher_sha256") == launcher_row.get("sha256")
        and guest_candidate_validation.get("gate_harness_sha256") == fixture_row.get("sha256")
        and guest_candidate_validation.get("helper_address_space_bytes") == EXPECTED_HELPER_AS
        and guest_candidate_validation.get("helper_rust_allocator_bytes") == EXPECTED_HELPER_RUST_HEAP
        and guest_candidate_validation.get("worker_fixed_heap_bytes") == EXPECTED_WORKER_HEAP)
    binary_snapshots = report.get("binary_snapshots") or {}
    launcher_snapshot = binary_snapshots.get("telemetry_extension") or {}
    probe_snapshot = binary_snapshots.get("supplemental_pressure_probe") or {}
    probe_manifest_row = rows_by_path.get("supplemental/pressure-probe-x86_64", {})
    checks["executed_launcher_and_probe_snapshots_match_manifest"] = (
        launcher_snapshot.get("sha256") == launcher_row.get("sha256")
        and launcher_snapshot.get("bytes") == launcher_row.get("bytes")
        and probe_snapshot.get("sha256") == probe_manifest_row.get("sha256")
        and probe_snapshot.get("bytes") == probe_manifest_row.get("bytes"))
    checks["scope_labels_preserved"] = (
        report.get("qualification_state") == "UNQUALIFIED_FOR_COMBINED_64_MIB"
        and report.get("used_real_aws_credentials") is False
        and report.get("fault_case") is None
        and candidate_manifest.get("admission_eligible") is False)

    overlap = report.get("simultaneous_pressure_overlap") or {}
    helper_pid = overlap.get("helper_pid")
    s3_events = report.get("s3_events") or []
    put_events = [event for event in s3_events if isinstance(event, dict) and event.get("method") == "PUT"]
    body_checks = []
    by_key = {}
    for event in put_events:
        key = event.get("key")
        if isinstance(key, str):
            by_key.setdefault(key, []).append(event)
        member = _s3_body_member(event)
        body = payload.get(member, b"") if member else b""
        body_checks.append(bool(body) and event.get("status") == 200
                           and len(body) == event.get("bytes")
                           and sha256(body) == event.get("sha256"))
    held_key = overlap.get("helper_first_chunk_put_key")
    held_events = by_key.get(held_key, [])
    checks["worker_and_helper_pressure_metrics"], notes["pressure_metrics"] = validate_pressure_metrics(overlap)
    checks["gated_chunk_put_positive_and_long_enough"], notes["held_put"] = validate_held_put(overlap, put_events)
    checks["s3_put_bodies_match_archived_bytes"] = bool(body_checks) and all(body_checks)
    checks["held_put_is_the_verified_successful_chunk"] = checks["gated_chunk_put_positive_and_long_enough"]

    probe_lines = report.get("probe_stdout_lines") or []
    marker = next((line for line in probe_lines if isinstance(line, str)
                   and line.startswith("SUPPLEMENTAL_PRESSURE_HELD ")), None)
    finished = next((line for line in probe_lines if isinstance(line, str)
                     and line.startswith("WORKER_FINISHED ")), None)
    worker = report.get("worker_before_runtime_done") or {}
    index = report.get("trace_index_before_runtime_done") or {}
    marker_values = {}
    if marker:
        try:
            marker_values = dict(item.split("=", 1) for item in marker.split()[1:])
        except ValueError:
            marker_values = {}
    finished_json = {}
    if finished:
        try:
            finished_json = json.loads(finished[len("WORKER_FINISHED "):])
        except json.JSONDecodeError:
            finished_json = {}
    chunks = index.get("chunks") or []
    chunk_puts_ok = bool(chunks)
    for chunk in chunks:
        if not isinstance(chunk, dict):
            chunk_puts_ok = False
            break
        key = f"{worker.get('artifact_prefix')}/trace/{chunk.get('filename')}"
        event_matches = by_key.get(key, [])
        if (len(event_matches) != 1 or event_matches[0].get("status") != 200
                or event_matches[0].get("bytes") != chunk.get("bytes")
                or event_matches[0].get("sha256") != chunk.get("sha256")):
            chunk_puts_ok = False
            break
    attempted = _int(worker.get("attempted_event_count"))
    written = _int(worker.get("written_event_count"))
    checks["worker_trace_complete_before_runtime_done"] = (
        worker.get("trace_complete") is True and worker.get("trace_status") == "complete"
        and worker.get("archive_complete") is True
        and attempted is not None and attempted > 0 and written == attempted
        and index.get("enabled") is True and index.get("complete") is True
        and index.get("failure_reasons") == []
        and index.get("attempted_events") == attempted and index.get("written_events") == written
        and index.get("rejected_events") == 0 and index.get("open_spans") == 0
        and index.get("local_spool_remaining_bytes") == 0
        and marker_values.get("synthetic") == "true"
        and marker_values.get("pressure_bytes") == str(10 * 1024 * 1024)
        and marker_values.get("worker_capacity_bytes") == str(EXPECTED_WORKER_HEAP)
        and marker_values.get("denied_allocations") == "0"
        and finished_json.get("trace_complete") is True
        and finished_json.get("written_event_count") == written
        and chunk_puts_ok)
    checks["trace_runtime_done_receipt_and_artifact_acknowledgements"] = (
        report.get("runtime_done_sent_for") == worker.get("request_id")
        and worker.get("request_id") == report.get("late_receipt", {}).get("aws_request_id")
        and report.get("late_receipt", {}).get("attempt_id") == worker.get("attempt_id")
        and report.get("late_receipt", {}).get("status") == "COMPLETE"
        and report.get("late_receipt", {}).get("trace_complete") is True
        and report.get("late_receipt", {}).get("resources_complete") is True
        and report.get("late_receipt", {}).get("archive_complete") is True
        and report.get("late_receipt", {}).get("final_workspace_cleanup") is True
        and report.get("late_receipt", {}).get("retained_chunks_complete") is True
        and report.get("late_receipt", {}).get("errors") == []
        and report.get("late_receipt", {}).get("collector_s3_status", {}).get("complete") is True
        and report.get("late_receipt", {}).get("sampler_summary", {}).get("availability") == "COMPLETE"
        and report.get("late_receipt", {}).get("sampler_summary", {}).get("flush_status") == "OK"
        and report.get("late_receipt", {}).get("sampler_summary", {}).get("sync_status") == "OK"
        and report.get("late_receipt", {}).get("sampler_summary", {}).get("write_error") is None
        and report.get("late_receipt", {}).get("sampler_summary", {}).get("missed_ticks") == 0)

    sampler = report.get("late_receipt", {}).get("sampler_summary", {})
    sampler_domain = sampler.get("clock_domain")
    trace_domain = (index.get("collector_costs") or {}).get("clock_domain")
    checks["sampler_scope_and_clock_domains"] = (
        sampler.get("complete") is True and type(sampler.get("samples")) is int
        and sampler["samples"] > 0 and sampler.get("target_interval_ns") == 100_000_000
        and sampler.get("buffer_bytes") == 65_536
        and report.get("target_sample_count") == sampler.get("samples")
        and report.get("target_sample_worker_pid") == worker.get("worker_pid")
        and type(worker.get("worker_start_ticks")) is int and worker["worker_start_ticks"] > 0
        and isinstance(sampler_domain, str) and isinstance(trace_domain, str)
        and sampler_domain != trace_domain)

    process_ok, process_detail = validate_helper_process_rows(
        helper_process_samples, overlap.get("helper_target_identity"),
        expected_exe_sha256=helper_row.get("sha256"),
        expected_exe_bytes=helper_row.get("bytes"))
    checks["helper_process_namespace_identity_binary_and_vmsize"] = process_ok
    notes["helper_process_identity"] = process_detail
    samples = report.get("helper_allocator_snapshots") or []
    checks["helper_process_limit_and_rust_allocator_caps"], notes["allocator_caps"] = validate_allocator_caps(report)
    exhaustion = report.get("fallible_exhaustion") or {}
    exhaustion_line = exhaustion.get("stdout", "").strip()
    checks["separate_fallible_exhaustion_witness"] = (
        exhaustion.get("observed") is True and exhaustion.get("exit_code") == 0
        and "SUPPLEMENTAL_FALLIBLE_EXHAUSTION observed=true" in exhaustion_line
        and "requested_bytes=17825792" in exhaustion_line
        and "denied_allocations=1" in exhaustion_line
        and "capacity_bytes=16777216" in exhaustion_line
        and "fallback_behavior=IN_SCOPE_NULL_NO_SYSTEM_FALLBACK_SOURCE_BOUND" in exhaustion_line
        and exhaustion.get("stdout_sha256") == sha256(exhaustion.get("stdout", "").encode()))
    notes["separate_fallible_exhaustion"] = {
        "observed": exhaustion.get("observed"),
        "exit_code": exhaustion.get("exit_code"),
        "scope": exhaustion.get("scope"),
        "interpretation": "Separate supplemental fixed-heap allocator witness; does not establish recorder or production allocation exhaustion behavior.",
    }

    platform_batches = report.get("telemetry_batches") or []
    platform_events = [event for event in put_events if isinstance(event.get("key"), str)
                       and "/platform-raw/" in event["key"]]
    checks["positive_platform_upload"] = (
        len(platform_batches) > 0 and platform_batches[0].get("status") == 200
        and len(platform_events) > 0 and platform_events[0].get("status") == 200
        and platform_events[0].get("sha256") == platform_batches[0].get("sha256")
        and report.get("runtime_events") == ["register", "subscribe", "invoke", "shutdown"])

    # Recompute the fixture's completion bit independently from already parsed
    # local values. In v3, dict values were evaluated before result.update(), so
    # the completion expression observed missing cap fields and wrote false.
    rounds = report.get("sequential_rounds")
    requested_rounds = report.get("requested_rounds")
    recomputed = (
        report.get("extension_exit_code") == 0
        and report.get("probe_exit_code") == 0
        and type(requested_rounds) is int and requested_rounds == 1
        and isinstance(rounds, list) and len(rounds) == requested_rounds
        and report.get("sampler_clock_domains_distinct") is True
        and overlap.get("verified") is True
        and report.get("fallible_exhaustion", {}).get("observed") is True
        and validate_allocator_caps(report)[0]
        and all(isinstance(item, dict)
                and item.get("late_receipt", {}).get("status") == "COMPLETE"
                and item.get("worker_before_runtime_done", {}).get("trace_complete") is True
                for item in rounds))
    notes["stored_fixture_completion"] = {
        "stored_complete": report.get("complete"),
        "stored_error": report.get("error"),
        "fixture_qualification_state": report.get("qualification_state"),
        "recomputed_fixture_completion": recomputed,
        "complete_bit_consistent": report.get("complete") is recomputed,
        "interpretation": "Fixture completion is independently recomputed from parsed post-run fields; this does not qualify a combined 64 MiB budget.",
    }
    checks["fixture_completion_bit_matches_recomputed_fields"] = (
        report.get("complete") is True and recomputed is True)
    checks["s3_object_bodies_match_hashes"] = checks["s3_put_bodies_match_archived_bytes"]
    checks["candidate_classification_is_nonadmission"] = (
        candidate_manifest.get("admission_eligible") is False
        and candidate_manifest.get("classification") == "NOT_CANONICAL_NOT_ADMISSION"
        and report.get("qualification_state") == "UNQUALIFIED_FOR_COMBINED_64_MIB")

    required = [
        "candidate_manifest_bound_to_preparation", "candidate_manifest_raw_copy_matches_input",
        "exact_helper_launcher_and_gate_fixture_hashes", "guest_preexec_candidate_hash_inventory",
        "executed_launcher_and_probe_snapshots_match_manifest", "scope_labels_preserved",
        "worker_and_helper_pressure_metrics", "gated_chunk_put_positive_and_long_enough",
        "s3_put_bodies_match_archived_bytes", "held_put_is_the_verified_successful_chunk",
        "worker_trace_complete_before_runtime_done", "trace_runtime_done_receipt_and_artifact_acknowledgements",
        "sampler_scope_and_clock_domains", "helper_process_namespace_identity_binary_and_vmsize",
        "helper_process_limit_and_rust_allocator_caps", "positive_platform_upload",
        "separate_fallible_exhaustion_witness",
        "fixture_completion_bit_matches_recomputed_fields",
        "candidate_classification_is_nonadmission",
    ]
    notes["narrow_pass_criteria"] = required
    return checks, notes


def verify(archive_path: Path, receipt_path: Path, preparation_path: Path,
           candidate_path: Path) -> dict:
    receipt = json.loads(receipt_path.read_text())
    payload, archive_check = read_verified_archive(
        archive_path, receipt.get("archive_sha256"), receipt.get("archive_bytes"))
    preparation = json.loads(preparation_path.read_text())
    candidate_bytes = candidate_path.read_bytes()
    candidate = json.loads(candidate_bytes)
    if not isinstance(candidate, dict):
        raise EvidenceError("candidate manifest must be an object")
    archive_report = json_member(payload, "pressure-overlap/report.json")
    samples_raw = payload.get("helper-process-samples.jsonl", b"")
    process_samples = [json.loads(line) for line in samples_raw.splitlines() if line]
    sidecar_archive_matches = (
        receipt.get("archive_sha256") == archive_check["archive_sha256"]
        and receipt.get("archive_bytes") == archive_check["archive_bytes"]
        and receipt.get("guest_exit_code") == 0
        and receipt.get("status") == "RESULTS_ARCHIVED")
    checks, notes = verify_payload_evidence(archive_report, payload, candidate,
                                            candidate_bytes, preparation, process_samples)
    checks["sidecar_receipt_matches_successful_guest_archive"] = sidecar_archive_matches
    rows_by_path = {row.get("path"): row for row in candidate.get("files", [])
                    if isinstance(row, dict)}
    fixture_row = next((row for path, row in rows_by_path.items()
                        if isinstance(path, str) and path.endswith("pressure_v4_protocol_fixture.py")), {})
    executed = archive_report.get("executed_fixture_inputs") or []
    executed_fixture = next((row for row in executed if isinstance(row, dict)
                             and row.get("path", "").endswith("pressure_v4_protocol_fixture.py")), {})
    checks["runtime_report_fixture_sha_matches_executed_fixture"] = (
        bool(fixture_row.get("sha256"))
        and archive_report.get("fixture_sha256") == fixture_row.get("sha256")
        and executed_fixture.get("sha256") == fixture_row.get("sha256")
        and archive_report.get("complete") is True and archive_report.get("error") is None)
    helper_identity = (archive_report.get("simultaneous_pressure_overlap") or {}).get("helper_target_identity")
    helper_row = rows_by_path.get("binaries/telemetry-extension", {})
    helper_sha256 = helper_row.get("sha256")
    checks["helper_process_maps_files_present_and_bounded"] = _verify_maps_files(
        payload, process_samples, helper_identity, helper_sha256, helper_row.get("bytes"))
    supplemental_pass = all(checks.values())
    return {
        "schema_version": 1,
        "verification_provenance": "POST_RUN_OFFLINE_NAMESPACE_AWARE_REPLAY; archived guest verifier result is preserved separately",
        "verifier_source": {
            "path": str(Path(__file__).resolve()),
            "bytes": Path(__file__).stat().st_size,
            "sha256": file_sha(Path(__file__)),
        },
        "status": ("SUPPLEMENTAL_PRESSURE_PROTOCOL_PASS_NOT_ADMISSION"
                   if supplemental_pass else "SUPPLEMENTAL_VERIFICATION_FAILED"),
        "classification": "SUPPLEMENTAL_LOCAL_X86_PRESSURE_OVERLAP_ONLY_NOT_ADMISSION",
        "admission_eligible": False,
        "combined_64_mib_qualified": False,
        "archive_integrity": archive_check,
        "checks": checks,
        "narrow_pass": supplemental_pass,
        "notes": notes,
        "limitations": [
            "This verifies synthetic worker fixed-heap pressure overlapping one gated local TLS chunk PUT.",
            "The worker charged-live and helper VmSize observations are not a synchronized total allocator maximum.",
            "The guest pre-execution candidate inventory and host-side /proc/PID/exe digest both bind the selected helper bytes, with start_ticks checked around the read.",
            "This supplemental protocol pass is not combined 64 MiB qualification.",
            "This does not qualify the complete worker/exporter 64 MiB budget or Lambda deployment.",
            "The fixture and verifier are supplemental engineering evidence, not campaign outcome measurements.",
            "The namespace-aware verifier is a post-run offline correction; the original archived verifier remains unchanged and failed its host-PID join predicate.",
        ],
    }


def _verify_maps_files(payload: dict[str, bytes], process_samples, expected_identity,
                       expected_exe_sha256, expected_exe_bytes):
    helper_namespace_pid = expected_identity.get("namespace_pid") if isinstance(expected_identity, dict) else None
    expected_start_ticks = expected_identity.get("start_ticks") if isinstance(expected_identity, dict) else None
    inner_namespace = expected_identity.get("nspid_hierarchy") if isinstance(expected_identity, dict) else None
    if (type(helper_namespace_pid) is not int or helper_namespace_pid <= 0
            or type(expected_start_ticks) is not int or expected_start_ticks <= 0
            or not isinstance(inner_namespace, list) or not inner_namespace
            or any(type(item) is not int or item <= 0 for item in inner_namespace)
            or inner_namespace[-1] != helper_namespace_pid):
        return False
    matched = []
    for entry in process_samples:
        process = entry.get("helper") if isinstance(entry, dict) else None
        if isinstance(process, dict):
            ns = _nspid_values(process.get("nspid"))
            if (ns and len(ns) > len(inner_namespace)
                    and ns[-len(inner_namespace):] == inner_namespace
                    and type(process.get("pid")) is int and process.get("pid") > 0
                    and ns[0] == process.get("pid")
                    and process.get("start_ticks") == expected_start_ticks
                    and process.get("exe") == expected_identity.get("exe") == HELPER_EXE
                    and process.get("exe_sha256") == expected_exe_sha256
                    and process.get("exe_sha256_matches_expected") is True
                    and process.get("exe_hash_error") is None
                    and process.get("exe_hash_bytes") == expected_exe_bytes):
                matched.append(process)
    map_records = [row.get("maps_snapshot") for row in matched
                   if isinstance(row.get("maps_snapshot"), dict)]
    counts = {}
    for row in matched:
        key = (row.get("pid"), row.get("start_ticks"))
        counts[key] = counts.get(key, 0) + (1 if isinstance(row.get("maps_snapshot"), dict) else 0)
    identities = {(row.get("pid"), row.get("start_ticks")) for row in matched}
    namespaces = {tuple(_tuple) for _tuple in
                  (_nspid_values(row.get("nspid")) for row in matched) if _tuple}
    if (len(matched) < 3 or not map_records or any(count > 8 for count in counts.values())
            or len(identities) != 1 or len(namespaces) != 1):
        return False
    for record in map_records:
        name = record.get("path")
        if (not isinstance(name, str) or PurePosixPath(name).name != name
                or type(record.get("bytes")) is not int or not 0 <= record["bytes"] <= 65_536
                or record.get("truncated") is not False):
            return False
        content = payload.get(f"helper-maps/{name}")
        if content is None or len(content) != record["bytes"]:
            return False
        if HELPER_EXE not in content.decode("utf-8", "replace"):
            return False
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--archive-receipt", type=Path, required=True)
    parser.add_argument("--preparation-receipt", type=Path, required=True)
    parser.add_argument("--candidate-manifest", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists() or args.output.is_symlink():
        parser.error("verification output must be a new file")
    result = verify(args.archive, args.archive_receipt, args.preparation_receipt,
                    args.candidate_manifest)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as output:
        json.dump(result, output, indent=2, sort_keys=True)
        output.write("\n")
    print(json.dumps({"status": result["status"], "narrow_pass": result["narrow_pass"],
                      "failed_checks": [key for key, passed in result["checks"].items() if not passed],
                      "output": str(args.output)}, sort_keys=True))
    return 0 if result["narrow_pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
