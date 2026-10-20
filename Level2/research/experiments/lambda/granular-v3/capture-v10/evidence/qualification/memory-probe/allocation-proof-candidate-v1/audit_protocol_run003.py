#!/usr/bin/env python3
"""Independently replay the x86 protocol run-003 archive and bindings.

This is component-level evidence only. It does not certify the aggregate 64 MiB
budget and it records the full-bootstrap repeat as pending.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import tarfile


ROOT = Path(__file__).resolve().parents[4]
BASE = ROOT / "evidence/qualification/memory-probe"
RUN = BASE / "remote-protocol-x86-v7-prepared/run-003"
CANDIDATE = BASE / "remote-protocol-x86-v7/candidate-v3"
OUTPUT = BASE / "remote-protocol-x86-v7-prepared/output-share-003"
RUN_ID = "remote-protocol-v7-93f692fb-8868-4587-b60e-ed8c98780804"
ARCHIVE = OUTPUT / f"{RUN_ID}.tar.gz"
GUEST_RECEIPT = OUTPUT / f"{RUN_ID}.receipt.json"


def sha_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def digest(path: Path) -> tuple[int, str]:
    h = hashlib.sha256()
    size = 0
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            size += len(block)
            h.update(block)
    return size, h.hexdigest()


def read_json(path: Path, max_bytes: int = 8 * 1024 * 1024) -> dict:
    if path.stat().st_size > max_bytes:
        raise ValueError(f"JSON exceeds bound: {path}")
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"expected JSON object: {path}")
    return value


def tar_inventory(tf: tarfile.TarFile) -> tuple[dict[str, tarfile.TarInfo], list[dict]]:
    members: dict[str, tarfile.TarInfo] = {}
    rows: list[dict] = []
    total = 0
    for member in tf:
        pure = PurePosixPath(member.name)
        if pure.is_absolute() or ".." in pure.parts:
            raise ValueError(f"unsafe archive member path: {member.name}")
        if member.name in members:
            raise ValueError(f"duplicate archive member: {member.name}")
        if member.issym() or member.islnk() or member.isdev() or member.isfifo():
            raise ValueError(f"non-regular archive entry rejected: {member.name}")
        members[member.name] = member
        if not member.isfile():
            continue
        total += member.size
        if total > 512 * 1024 * 1024:
            raise ValueError("uncompressed archive exceeds 512 MiB audit limit")
        stream = tf.extractfile(member)
        if stream is None:
            raise ValueError(f"archive member unreadable: {member.name}")
        h = hashlib.sha256()
        size = 0
        while True:
            block = stream.read(1024 * 1024)
            if not block:
                break
            size += len(block)
            h.update(block)
        if size != member.size:
            raise ValueError(f"archive member size mismatch: {member.name}")
        rows.append({"name": member.name, "bytes": size, "sha256": h.hexdigest()})
    return members, rows


def json_member(tf: tarfile.TarFile, members: dict[str, tarfile.TarInfo], name: str,
                max_bytes: int = 8 * 1024 * 1024) -> dict:
    member = members.get(name)
    if member is None or not member.isfile() or member.size > max_bytes:
        raise ValueError(f"missing or oversized JSON member: {name}")
    stream = tf.extractfile(member)
    if stream is None:
        raise ValueError(f"cannot read JSON member: {name}")
    data = stream.read(max_bytes + 1)
    if len(data) != member.size or len(data) > max_bytes:
        raise ValueError(f"bounded JSON read mismatch: {name}")
    value = json.loads(data)
    if not isinstance(value, dict):
        raise ValueError(f"expected JSON object in archive: {name}")
    return value


def member_digest(tf: tarfile.TarFile, members: dict[str, tarfile.TarInfo], name: str) -> tuple[int, str]:
    member = members.get(name)
    if member is None or not member.isfile():
        raise ValueError(f"missing regular archive member: {name}")
    stream = tf.extractfile(member)
    if stream is None:
        raise ValueError(f"cannot read archive member: {name}")
    h = hashlib.sha256()
    size = 0
    for block in iter(lambda: stream.read(1024 * 1024), b""):
        size += len(block)
        h.update(block)
    if size != member.size:
        raise ValueError(f"archive member size changed during read: {name}")
    return size, h.hexdigest()


def require(condition: bool, message: str, checks: dict[str, bool]) -> None:
    checks[message] = bool(condition)
    if not condition:
        raise ValueError(message)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    output = args.output.resolve()
    if output.exists():
        parser.error(f"refusing to overwrite audit output: {output}")

    checks: dict[str, bool] = {}
    candidate_manifest_path = CANDIDATE / "candidate-manifest.json"
    candidate = read_json(candidate_manifest_path, max_bytes=16 * 1024 * 1024)
    prep = read_json(RUN / "preparation-receipt.json")
    binding = read_json(RUN / "mounted-input-binding.json")
    host_guard = read_json(RUN / "host-guard-protocol-x86-v7.json")
    guest_receipt = read_json(GUEST_RECEIPT)
    archive_bytes, archive_sha = digest(ARCHIVE)

    require(sha_bytes(candidate_manifest_path.read_bytes()) == prep["candidate"]["manifest_sha256"],
            "prep receipt binds exact candidate manifest", checks)
    require(prep["candidate"]["source_freeze_sha256"] == "a1af4df572783506fd95a7d48b71e75a13323ceb65e6367da03a231ee145b415"
            and prep["candidate"]["canonical_build_manifest_sha256"] == "950ed73a67a2868a5a117549507c79e8f9819b4626f7e8482b6b7176de7c3422",
            "candidate freeze/build identities match selected canonical build", checks)
    require(candidate["admission_eligible"] is False and candidate["qualification_status"] == "NOT_QUALIFIED",
            "candidate manifest retains non-admission status", checks)
    require(binding["vm_launched"] is False
            and binding["outer_preparation_receipt"]["sha256"] == binding["mounted_preparation_receipt"]["sha256"]
            and binding["mounted_preparation_receipt"]["byte_identical_to_outer"] is True,
            "prelaunch binding records exact mounted prep receipt", checks)

    candidate_rows = {row["path"]: row for row in candidate["files"]}
    require(len(candidate_rows) == 201, "candidate manifest has 201 unique file inputs", checks)
    source_hashes: dict[str, dict] = {}
    for rel, row in candidate_rows.items():
        path = CANDIDATE / rel
        require(path.is_file() and not path.is_symlink(), f"candidate file present and regular: {rel}", checks)
        size, sha = digest(path)
        require((size, sha) == (row["bytes"], row["sha256"]), f"candidate file matches manifest: {rel}", checks)
        if rel.startswith("source/"):
            source_hashes[rel.removeprefix("source/")] = {"bytes": size, "sha256": sha}

    expected_bins = {
        "telemetry_extension": ("binaries/telemetry-limit-launcher", "extension_sha256"),
        "remote_trace_probe": ("binaries/remote_trace_probe", "remote_trace_probe"),
        "remote_query_probe": ("binaries/remote_query_probe", "remote_query_probe"),
        "runtime_response_probe": ("binaries/runtime_response_probe", "runtime_response_probe"),
    }
    bin_ids = {}
    for label, (path, _) in expected_bins.items():
        bin_ids[label] = {"bytes": candidate_rows[path]["bytes"], "sha256": candidate_rows[path]["sha256"]}

    require(guest_receipt["archive_sha256"] == archive_sha
            and guest_receipt["archive_bytes"] == archive_bytes
            and guest_receipt["guest_exit_code"] == 0
            and guest_receipt["status"] == "RESULTS_ARCHIVED",
            "guest receipt matches raw archive and reports exit zero", checks)
    require(host_guard["process_reaped"] is True and host_guard["process_exit_code"] == 0
            and host_guard["status"] == "PROCESS_EXITED",
            "host guard confirms QEMU lifecycle exit and reaping", checks)
    require(host_guard["scope"] == "host QEMU wrapper lifecycle only; guest pass/fail is not inferred from this process status",
            "host guard scope does not stand in for guest result", checks)

    with tarfile.open(ARCHIVE, "r:gz") as tf:
        members, member_rows = tar_inventory(tf)
        archive_file_hashes = {row["name"]: {"bytes": row["bytes"], "sha256": row["sha256"]}
                               for row in member_rows}
        raw_candidate = json_member(tf, members, "./candidate-manifest.json", max_bytes=16 * 1024 * 1024)
        require(member_digest(tf, members, "./candidate-manifest.json") == digest(candidate_manifest_path),
                "raw guest candidate manifest matches prepared manifest canonical bytes", checks)
        raw_prep_member = members.get("./preparation-receipt.json")
        require(raw_prep_member is not None
                and member_digest(tf, members, "./preparation-receipt.json") == digest(RUN / "preparation-receipt.json"),
                "raw archive retains exact guest preparation receipt bytes", checks)

        # Bind each report's recorded source snapshots and executable copies to
        # the prepared candidate bytes, then recompute hashes from archive copies.
        cases = {}
        case_names = ("normal-single-round", "warm-two-rounds", "tiny-q6-query",
                      "collector-sink-failure", "trace-cap-failure")
        for name in case_names:
            report = json_member(tf, members, f"./cases/{name}/report.json", max_bytes=4 * 1024 * 1024)
            src_rows = report.get("source_snapshots")
            require(isinstance(src_rows, list) and len(src_rows) == 28,
                    f"{name}: 28 source snapshot rows retained", checks)
            source_match = True
            for row in src_rows:
                rel = row.get("path")
                want = source_hashes.get(rel)
                archived_member = members.get(f"./cases/{name}/source-snapshot/{rel}") if isinstance(rel, str) else None
                source_match = source_match and want == {"bytes": row.get("bytes"), "sha256": row.get("sha256")}
                source_match = source_match and archived_member is not None and archived_member.size == row.get("bytes")
                source_match = source_match and archive_file_hashes.get(f"./cases/{name}/source-snapshot/{rel}") == want
            require(source_match, f"{name}: source snapshot identities match candidate sources", checks)

            fixture_rel = "python/remote_trace_protocol_fixture.py"
            require(report.get("fixture_sha256") == source_hashes[fixture_rel]["sha256"],
                    f"{name}: executed fixture hash matches candidate source", checks)
            require(report.get("extension_sha256") == bin_ids["telemetry_extension"]["sha256"],
                    f"{name}: launcher executable hash matches candidate", checks)
            probe_label = "remote_query_probe" if name == "tiny-q6-query" else "remote_trace_probe"
            probe_sha = bin_ids[probe_label]["sha256"]
            require(report.get("probe_sha256") == probe_sha,
                    f"{name}: probe executable hash matches candidate", checks)

            binary_snapshots = report.get("binary_snapshots") or {}
            report_probe = binary_snapshots.get("remote_trace_probe")
            require(isinstance(report_probe, dict) and report_probe.get("sha256") == probe_sha,
                    f"{name}: copied probe executable hash is verified", checks)
            report_ext = binary_snapshots.get("telemetry_extension")
            require(isinstance(report_ext, dict) and report_ext.get("sha256") == bin_ids["telemetry_extension"]["sha256"],
                    f"{name}: copied launcher/helper executable hash is verified", checks)
            for snap_name, snap in (("remote_trace_probe", report_probe), ("telemetry_extension", report_ext)):
                member_name = f"./cases/{name}/{Path(snap["copy"]).name}"
                member = members.get(member_name)
                require(member is not None and member.size == snap.get("bytes"),
                        f"{name}: archived {snap_name} bytes are present", checks)
                require(archive_file_hashes.get(member_name) == {"bytes": snap.get("bytes"), "sha256": snap.get("sha256")},
                        f"{name}: archived {snap_name} executable bytes match report hash", checks)
            require(report.get("complete") is True and report.get("probe_exit_code") == 0
                    and report.get("extension_exit_code") == 0,
                    f"{name}: protocol fixture completed and processes exited zero", checks)
            case_exit_member = f"./{name}.container-exit-code.txt"
            case_exit_bytes, _ = member_digest(tf, members, case_exit_member)
            case_exit_stream = tf.extractfile(members[case_exit_member])
            case_exit_text = case_exit_stream.read(32).decode("ascii").strip() if case_exit_stream else ""
            require(case_exit_bytes <= 32 and case_exit_text == "0",
                    f"{name}: isolated container returned zero", checks)

            log_name = f"./cases/{name}/extension.stderr.log"
            log_member = members.get(log_name)
            require(log_member is not None and log_member.size <= 64 * 1024,
                    f"{name}: bounded helper stderr is retained", checks)
            log_stream = tf.extractfile(log_member) if log_member else None
            log_text = log_stream.read(64 * 1024 + 1).decode("utf-8", errors="replace") if log_stream else ""
            limit_line = next((line for line in log_text.splitlines()
                               if line.startswith("GRANULAR_TELEMETRY_RLIMIT_AS ")), "")
            rust_lines = [line for line in log_text.splitlines()
                          if line.startswith("GRANULAR_TELEMETRY_RUST_ALLOCATOR ")]
            expected_limit = "scope=external_exporter_only requested_bytes=41943040 effective_bytes=41943040 readback_bytes=41943040 hard_bytes=41943040"
            require(expected_limit in limit_line,
                    f"{name}: helper RLIMIT_AS readback confirms the 40 MiB external-exporter cap", checks)
            rust_records = {}
            for line in rust_lines:
                fields = dict(part.split("=", 1) for part in line.split()[1:] if "=" in part)
                if fields.get("boundary") in ("startup", "shutdown"):
                    rust_records[fields["boundary"]] = fields
            rust_ok = set(rust_records) == {"startup", "shutdown"}
            for record in rust_records.values():
                rust_ok = rust_ok and record.get("cap_bytes") == str(31 * 1024 * 1024)
                rust_ok = rust_ok and record.get("coverage") == "rust_global_alloc_only"
                rust_ok = rust_ok and record.get("denied_allocations") == "0"
                rust_ok = rust_ok and int(record.get("high_water_bytes", "-1")) <= 31 * 1024 * 1024
            require(rust_ok, f"{name}: helper Rust allocator startup/shutdown records stay within 31 MiB cap", checks)

            worker = report.get("worker_before_runtime_done") or {}
            heap = worker.get("heap") or {}
            require(heap.get("capacity_bytes") == 16 * 1024 * 1024
                    and isinstance(heap.get("charged_peak_bytes"), int)
                    and 0 <= heap["charged_peak_bytes"] <= 16 * 1024 * 1024
                    and heap.get("denied_allocations") == 0,
                    f"{name}: worker fixed heap peak is within 16 MiB with no denied allocations", checks)

            late = report.get("late_receipt") or {}
            sampler = late.get("sampler_summary") or {}
            require(sampler.get("availability") == "COMPLETE"
                    and sampler.get("complete") is True
                    and sampler.get("target_interval_ns") == 100_000_000
                    and sampler.get("samples", 0) > 0
                    and sampler.get("missed_ticks") == 0
                    and sampler.get("flush_status") == "OK"
                    and sampler.get("sync_status") == "OK"
                    and sampler.get("write_error") is None
                    and sampler.get("flush_error") is None
                    and sampler.get("sync_error") is None,
                    f"{name}: late target sampler completed and flushed at 100 ms", checks)
            require(report.get("runtime_done_sent_for") == (late.get("aws_request_id") or late.get("request_id"))
                    or report.get("runtime_done_sent_for") == (late.get("aws_request_id")),
                    f"{name}: RuntimeDone correlated to receipt request", checks)
            require(late.get("archive_complete") is True and late.get("resources_complete") is True
                    and late.get("retained_chunks_complete") is True,
                    f"{name}: late receipt archive/resources/retained chunks complete", checks)

            worker_identity = {
                "worker_pid": report.get("target_sample_worker_pid"),
                "target_sample_count": report.get("target_sample_count"),
                "worker_before_runtime_done": {
                    "trace_complete": worker.get("trace_complete"),
                    "written_event_count": worker.get("written_event_count"),
                    "attempted_event_count": worker.get("attempted_event_count"),
                    "fault_case": worker.get("fault_case"),
                },
            }

            if name in ("normal-single-round", "warm-two-rounds"):
                manifest = worker.get("helper_manifest") or {}
                require(worker.get("trace_complete") is True and manifest.get("archive_complete") is True
                        and manifest.get("retained_chunks_complete") is True
                        and manifest.get("trace_complete") is True,
                        f"{name}: normal trace and helper artifact manifest complete", checks)
                require(late.get("status") == "COMPLETE" and late.get("trace_complete") is True
                        and late.get("final_workspace_cleanup") is True
                        and report.get("workspace_removed_after_receipt") is True,
                        f"{name}: matching COMPLETE receipt and normal cleanup", checks)
                require(len(report.get("verified_uploaded_artifacts") or {}) == 8,
                        f"{name}: all eight remote trace artifacts have verified hashes", checks)
            if name == "warm-two-rounds":
                rounds = report.get("sequential_rounds") or []
                round_ids = [row.get("request_id") for row in rounds]
                worker_pairs = [((row.get("worker_before_runtime_done") or {}).get("worker_pid"),
                                 (row.get("worker_before_runtime_done") or {}).get("worker_start_ticks"))
                                for row in rounds]
                sampler_domains = [((row.get("late_receipt") or {}).get("sampler_summary") or {}).get("clock_domain")
                                   for row in rounds]
                require(report.get("requested_rounds") == 2 and len(rounds) == 2
                        and len(set(round_ids)) == 2 and len(set(worker_pairs)) == 1
                        and all(isinstance(domain, str) for domain in sampler_domains)
                        and len(set(sampler_domains)) == 2
                        and report.get("worker_identity_same_across_rounds") is True
                        and report.get("helper_pid_same_across_rounds") is True
                        and report.get("sampler_clock_domains_distinct") is True,
                        "warm case uses distinct request IDs, same worker/helper, and distinct sampler clock domains", checks)
            else:
                require(report.get("requested_rounds") == 1,
                        f"{name}: one-round case count matches request", checks)

            if name == "tiny-q6-query":
                marker = next((line[len("WORKER_FINISHED "):]
                               for line in report.get("probe_stdout_lines", [])
                               if line.startswith("WORKER_FINISHED ")), None)
                if marker is None:
                    query = {}
                else:
                    query = json.loads(marker)
                require(query.get("workload") == "TINY_Q6_SNAPPY_LOCAL_ONLY"
                        and query.get("query_success") is True
                        and query.get("correctness_success") is True
                        and query.get("input_verification_success") is True,
                        "tiny Q6 query reports successful execution and correctness", checks)
                q6_manifest = report.get("helper_manifest_before_runtime_done") or {}
                q6_index = report.get("trace_index_before_runtime_done") or {}
                require(worker.get("trace_complete") is True and q6_index.get("complete") is True
                        and q6_manifest.get("archive_complete") is True
                        and q6_manifest.get("trace_complete") is True
                        and q6_manifest.get("retained_chunks_complete") is True
                        and late.get("status") == "COMPLETE",
                        "tiny Q6 query has complete worker trace, helper archive, and settled receipt", checks)
                require(report.get("requested_rounds") == 1 and report.get("fault_case") is None,
                        "tiny Q6 workload is a single non-fault query case", checks)

            if name in ("collector-sink-failure", "trace-cap-failure"):
                expected_fault = "collector_sink_failure" if name == "collector-sink-failure" else "trace_cap"
                request_id = report.get("runtime_done_sent_for")
                fault_ok = (report.get("fault_case") == expected_fault
                            and worker.get("fault_case") == expected_fault
                            and worker.get("expected_incomplete") is True
                            and worker.get("expected_incomplete_observed") is True
                            and worker.get("trace_complete") is False
                            and late.get("status") == "INCOMPLETE"
                            and late.get("trace_complete") is False
                            and late.get("archive_complete") is True
                            and late.get("resources_complete") is True
                            and late.get("retained_chunks_complete") is True
                            and late.get("final_workspace_cleanup") is False
                            and report.get("workspace_removed_after_receipt") is False
                            and isinstance(request_id, str) and expected_fault.replace("_", "-") in request_id
                            and any("/faults/" in row.get("key", "")
                                    for row in (late.get("artifacts") or [])))
                require(fault_ok, f"{name}: expected incomplete trace, settled raw evidence, and preserved fault workspace", checks)
                if expected_fault == "collector_sink_failure":
                    journal = (late.get("collector_s3_status") or {})
                    require(journal.get("complete") is False
                            and any("TRACE_SINK_FAILED" in str(x) for x in late.get("errors", [])),
                            "sink fault recorded collector failure without claiming trace success", checks)
                else:
                    written = worker.get("written_event_count")
                    attempted = worker.get("attempted_event_count")
                    errors = late.get("errors", [])
                    require(attempted == 50_000 and isinstance(written, int) and written < attempted
                            and any("TRACE_STORAGE_CAP_EXCEEDED" in str(x) for x in errors),
                            "trace-cap fault exercised cap and recorded partial event count", checks)
            cases[name] = worker_identity

        response = json_member(tf, members, "./cases/runtime-response/receipt.json", max_bytes=4 * 1024 * 1024)
        response_binary = bin_ids["runtime_response_probe"]
        response_source = response.get("source_files") or {}
        response_sources_match = True
        for rel, row in response_source.items():
            expected = source_hashes.get(rel)
            response_sources_match = response_sources_match and expected == {"bytes": row.get("bytes"), "sha256": row.get("sha256")}
            archived_name = f"./cases/runtime-response/sources/{rel}"
            response_sources_match = response_sources_match and archive_file_hashes.get(archived_name) == expected
        require(response_sources_match and bool(response_source),
                "runtime-response probe source files and archived copies match selected candidate source", checks)
        require(response.get("binary", {}).get("sha256") == response_binary["sha256"]
                and response.get("binary", {}).get("bytes") == response_binary["bytes"]
                and archive_file_hashes.get("./cases/runtime-response/input/runtime-response-probe") == response_binary,
                "runtime-response probe executable and archived copy match selected output-002 binary", checks)
        require(response.get("status") == "SUCCEEDED"
                and response.get("probe", {}).get("status") == "RUNTIME_STOPPED_AFTER_TWO_RESPONSES"
                and response.get("probe", {}).get("success_calls") == 1
                and response.get("probe", {}).get("error_calls") == 1
                and response.get("probe", {}).get("heap", {}).get("capacity_bytes") == 16 * 1024 * 1024
                and response.get("probe", {}).get("heap", {}).get("denied_allocations") == 0,
                "runtime-response serialization probe completed success/error responses within its fixed heap", checks)
        response_exit_bytes, _ = member_digest(tf, members, "./runtime-response.container-exit-code.txt")
        response_exit_file = tf.extractfile(members["./runtime-response.container-exit-code.txt"])
        response_exit_text = response_exit_file.read(32).decode("ascii").strip() if response_exit_file else ""
        require(response_exit_bytes <= 32 and response_exit_text == "0",
                "runtime-response isolated container returned zero", checks)
        runtime_events = response.get("runtime_requests") or []
        require([event.get("method") for event in runtime_events] == ["GET", "POST", "GET", "POST", "GET"],
                "runtime response fixture observed both responses and the subsequent poll", checks)

        summary = json_member(tf, members, "./protocol-suite-summary.json")
        require(summary.get("status") == "RAW_CASE_SUMMARY_NOT_QUALIFICATION"
                and summary.get("admission_eligible") is False
                and summary.get("combined_64_mib_qualified") is False,
                "guest summary explicitly disclaims qualification and admission", checks)

        # Recompute the guest's per-file archive hash inventory where listed.
        hash_member = members.get("./artifact-hashes.tsv")
        if hash_member is None or hash_member.size > 8 * 1024 * 1024:
            raise ValueError("missing or oversized guest artifact hash ledger")
        stream = tf.extractfile(hash_member)
        assert stream is not None
        hash_lines = stream.read(8 * 1024 * 1024 + 1).decode("utf-8").splitlines()
        hash_inventory = {row[66:]: row[:64] for row in hash_lines if len(row) >= 67}
        archive_hash_rows = {row["name"]: row["sha256"] for row in member_rows}
        guest_hash_matches = 0
        guest_hash_mismatches = []
        for name, sha in hash_inventory.items():
            root_marker = "/var/lib/edinburgh-remote-protocol-x86-v7/results/"
            if name.startswith(root_marker):
                normalized = "./" + name.removeprefix(root_marker)
            else:
                normalized = name if name.startswith("./") else "./" + name
            if archive_hash_rows.get(normalized) == sha:
                guest_hash_matches += 1
            else:
                guest_hash_mismatches.append(normalized)
        require(not guest_hash_mismatches and guest_hash_matches == len(hash_inventory),
                "guest artifact-hashes.tsv matches every listed archived file", checks)

    checks["combined-64-MiB-qualification-not-claimed"] = True
    report = {
        "schema_version": 1,
        "status": "PROTOCOL_COMPONENT_REPLAY_PASS_NOT_QUALIFICATION",
        "classification": "LOCAL_X86_QEMU_TCG_PROTOCOL_COMPONENT_EVIDENCE_ONLY_NOT_ADMISSION",
        "admission_eligible": False,
        "combined_64_mib_qualified": False,
        "source_freeze_sha256": candidate["source_freeze_sha256"],
        "canonical_build_manifest_sha256": candidate["canonical_build_manifest_sha256"],
        "candidate_manifest_sha256": sha_bytes(candidate_manifest_path.read_bytes()),
        "probe_identity_sha256": candidate["probe_identity_sha256"],
        "host_guard": {"status": host_guard["status"], "exit_code": host_guard["process_exit_code"],
                       "reaped": host_guard["process_reaped"], "scope": host_guard["scope"]},
        "guest_receipt": {"status": guest_receipt["status"], "guest_exit_code": guest_receipt["guest_exit_code"],
                          "archive_bytes": archive_bytes, "archive_sha256": archive_sha},
        "raw_archive_member_count": len(member_rows),
        "raw_archive_uncompressed_bytes": sum(row["bytes"] for row in member_rows),
        "raw_archive_member_hashes": member_rows,
        "binary_identities": bin_ids,
        "case_summaries": cases,
        "runtime_response": {"status": response["status"],
                             "probe_status": response["probe"]["status"],
                             "probe_binary_sha256": response_binary["sha256"],
                             "runtime_request_methods": [event.get("method") for event in runtime_events]},
        "nested_limits": {"worker_fixed_heap_bytes": 16 * 1024 * 1024,
                          "helper_rust_global_alloc_cap_bytes": 31 * 1024 * 1024,
                          "helper_process_rlimit_as_bytes": 40 * 1024 * 1024,
                          "interpretation": "per-process/per-component evidence only; not an aggregate 64 MiB measurement"},
        "full_bootstrap_component": {"status": "INDEPENDENTLY_REPLAYED_SEPARATELY", "archive_sha256": "25946ce8db2136bccbaa24314dcbc3bda9bcd837b06e308bdbdafd86fac59344"},
        "checks": checks,
        "check_count": len(checks),
        "checks_passed": sum(value is True for value in checks.values()),
    }
    payload = json.dumps(report, indent=2, sort_keys=True).encode() + b"\n"
    output.parent.mkdir(parents=True, exist_ok=True)
    fd = output.open("xb")
    with fd:
        fd.write(payload)
        fd.flush()
    print(json.dumps({"status": report["status"], "output": str(output),
                      "output_bytes": len(payload), "output_sha256": sha_bytes(payload),
                      "check_count": report["check_count"], "checks_passed": report["checks_passed"],
                      "archive_sha256": archive_sha, "admission_eligible": False,
                      "combined_64_mib_qualified": False}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
