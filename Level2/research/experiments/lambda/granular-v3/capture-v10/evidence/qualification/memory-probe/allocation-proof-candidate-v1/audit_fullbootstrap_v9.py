#!/usr/bin/env python3
"""Independently replay the full-bootstrap x86 v9 serial-repeat archive.

This is host-only Linux functional evidence. It does not establish Lambda
performance or an aggregate 64 MiB bound.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import tarfile

ROOT = Path(__file__).resolve().parents[4]
BASE = ROOT / "evidence/qualification/memory-probe"
PREP = BASE / "full-bootstrap-x86-v9-serial-prepared/run-002"
FIXTURE = BASE / "full-bootstrap-x86-v9"
OUT = BASE / "full-bootstrap-x86-v9-serial-prepared/output-share"
ARCHIVE = OUT / "full-bootstrap-eec81650-c577-4c6f-a727-d4643f204a9d.tar.gz"
GUEST_RECEIPT = OUT / "full-bootstrap-eec81650-c577-4c6f-a727-d4643f204a9d.receipt.json"
EXPECTED_ARCHIVE_SHA = "25946ce8db2136bccbaa24314dcbc3bda9bcd837b06e308bdbdafd86fac59344"
EXPECTED_HELPER_SHA = "09d5c286f7fddb13562171bb9d8b6817c88bf828219757751a24097d059e1a5d"
EXPECTED_LAUNCHER_SHA = "13b78ffc7cca4c437eca8d863d86effc230761a7c8f14d1d5296ddccbb9875bb"
EXPECTED_BOOTSTRAP_SHA = "629b8f2bd9dbdffbae47bee08cff3ecf58c4e8f1f3f180575e6820aa579eda21"
EXPECTED_WORKER_PACKAGE_SHA = "cb9316bc68704216cd2901c9033dc98d8f1392ecfda07655a89d3cad4bb0436c"
EXPECTED_LAYER_SHA = "59e4584c650fc0c8a36ce1c2db38b8519665e693262acfbd1a43902b38563d44"
EXPECTED_FREEZE_SHA = "a1af4df572783506fd95a7d48b71e75a13323ceb65e6367da03a231ee145b415"
EXPECTED_BUILD_SHA = "950ed73a67a2868a5a117549507c79e8f9819b4626f7e8482b6b7176de7c3422"
EXPECTED_DATA_SHA = "fb17456ab8b1da1c2c6563f72b7253fac9aa9a5de226bd79b41a2c5fe782c151"
EXPECTED_Q6_SHA = "763e2183922d5396feca627a8bd81a19a542352dceb6640499150fb0661d7173"
EXPECTED_ATTEMPT = "fixture-full-bootstrap-q6-sf1-v9-001"
EXPECTED_REQUEST = "fixture-full-bootstrap-request-v9-001"


def digest_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def digest_file(path: Path) -> tuple[int, str]:
    h = hashlib.sha256()
    size = 0
    with path.open("rb") as f:
        while block := f.read(1024 * 1024):
            size += len(block)
            h.update(block)
    return size, h.hexdigest()


def bounded_json_bytes(data: bytes, label: str, limit: int = 16 * 1024 * 1024):
    if len(data) > limit:
        raise ValueError(f"oversized JSON: {label}")
    return json.loads(data)


def safe_inventory(tf: tarfile.TarFile) -> tuple[dict[str, tarfile.TarInfo], dict[str, dict]]:
    members: dict[str, tarfile.TarInfo] = {}
    hashes: dict[str, dict] = {}
    total = 0
    for member in tf:
        name = member.name
        parts = PurePosixPath(name).parts
        if PurePosixPath(name).is_absolute() or ".." in parts or name in members:
            raise ValueError(f"unsafe or duplicate member path: {name}")
        if member.issym() or member.islnk() or member.isdev() or member.isfifo():
            raise ValueError(f"non-regular member: {name}")
        members[name] = member
        if not member.isfile():
            continue
        total += member.size
        if total > 512 * 1024 * 1024:
            raise ValueError("archive exceeds uncompressed bound")
        stream = tf.extractfile(member)
        if stream is None:
            raise ValueError(f"unreadable member: {name}")
        h = hashlib.sha256()
        size = 0
        while block := stream.read(1024 * 1024):
            size += len(block)
            h.update(block)
        if size != member.size:
            raise ValueError(f"member length mismatch: {name}")
        hashes[name] = {"bytes": size, "sha256": h.hexdigest()}
    return members, hashes


def member_bytes(tf: tarfile.TarFile, members, name: str, limit: int = 16 * 1024 * 1024) -> bytes:
    m = members.get(name)
    if m is None or not m.isfile() or m.size > limit:
        raise ValueError(f"missing/oversized archive member {name}")
    stream = tf.extractfile(m)
    if stream is None:
        raise ValueError(f"unreadable archive member {name}")
    data = stream.read(limit + 1)
    if len(data) != m.size or len(data) > limit:
        raise ValueError(f"bounded read mismatch {name}")
    return data


def require(checks: dict[str, bool], label: str, condition: bool):
    checks[label] = bool(condition)
    if not condition:
        raise ValueError(label)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    output = args.output.resolve()
    if output.exists():
        parser.error(f"refusing to overwrite {output}")

    checks: dict[str, bool] = {}
    prep = json.loads((PREP / "preparation-receipt.json").read_text())
    fixture_manifest_path = FIXTURE / "preparation-manifest.json"
    fixture_manifest = json.loads(fixture_manifest_path.read_text())
    source_identity_path = FIXTURE / "source-identity-receipt.json"
    source_identity = json.loads(source_identity_path.read_text())
    plan = json.loads((FIXTURE / "fixture-plan.json").read_text())
    host_guard_path = PREP / "host-guard-full-bootstrap-v9.json"
    host_guard = json.loads(host_guard_path.read_text())
    guest = json.loads(GUEST_RECEIPT.read_text())
    size, archive_sha = digest_file(ARCHIVE)

    require(checks, "raw guest archive SHA matches expected exact receipt identity",
            archive_sha == EXPECTED_ARCHIVE_SHA == guest.get("archive_sha256"))
    require(checks, "guest receipt archives exit-zero result with exact byte count",
            size == guest.get("archive_bytes") and guest.get("guest_exit_code") == 0
            and guest.get("status") == "RESULTS_ARCHIVED")
    require(checks, "QEMU host guard confirms normal process reaping only",
            host_guard.get("process_reaped") is True and host_guard.get("process_exit_code") == 0
            and host_guard.get("status") == "PROCESS_EXITED"
            and "guest pass/fail is not inferred" in host_guard.get("scope", ""))
    require(checks, "fresh guest prep has no network interface and configured caps",
            prep.get("guest_limits", {}).get("nic") == "none"
            and prep["guest_limits"].get("helper_address_space_limit_bytes") == 40 * 1024 * 1024
            and prep["guest_limits"].get("worker_fixed_heap_bytes") == 16 * 1024 * 1024)
    require(checks, "fixture is bound to current selected freeze/build identities",
            source_identity.get("source_freeze_sha256") == EXPECTED_FREEZE_SHA
            and source_identity.get("canonical_build_manifest_sha256") == EXPECTED_BUILD_SHA
            and source_identity.get("canonical_artifacts", {}).get("extension_sha256") == EXPECTED_HELPER_SHA
            and source_identity.get("canonical_artifacts", {}).get("launcher_sha256") == EXPECTED_LAUNCHER_SHA
            and source_identity.get("canonical_artifacts", {}).get("bootstrap_sha256") == EXPECTED_BOOTSTRAP_SHA
            and source_identity.get("canonical_artifacts", {}).get("package_sha256") == EXPECTED_WORKER_PACKAGE_SHA
            and source_identity.get("canonical_artifacts", {}).get("telemetry_layer_sha256") == EXPECTED_LAYER_SHA
            and source_identity.get("qualification_status") == "NOT_QUALIFIED")
    bundle_root = Path(prep["bundle_root"])
    selected_manifest_path = bundle_root / "selected-files.sha256.json"
    selected_manifest = json.loads(selected_manifest_path.read_text())
    canonical_manifest_path = bundle_root / "build-identities/canonical-build-manifest.json"
    canonical_manifest = json.loads(canonical_manifest_path.read_text())
    require(checks, "selected canonical bundle manifests match exact prep/source identities",
            digest_file(selected_manifest_path)[1] == prep.get("bundle_manifest_sha256")
            == source_identity.get("bundle_selected_manifest_sha256")
            and digest_file(canonical_manifest_path)[1] == EXPECTED_BUILD_SHA
            and selected_manifest.get("canonical_build_manifest_sha256") == EXPECTED_BUILD_SHA
            and selected_manifest.get("source_freeze_sha256") == EXPECTED_FREEZE_SHA
            and canonical_manifest.get("source_freeze_sha256") == EXPECTED_FREEZE_SHA
            and selected_manifest.get("pinned_fixture_image") == plan.get("container_image"))
    selected_files = selected_manifest.get("files", [])
    require(checks, "selected canonical bundle lists the prepared 206 exact input files",
            len(selected_files) == prep.get("bundle_file_count") == 206)
    selected_files_ok = True
    selected_paths = set()
    for row in selected_files:
        rel = row.get("path")
        if not isinstance(rel, str) or rel in selected_paths:
            selected_files_ok = False
            continue
        selected_paths.add(rel)
        source_path = bundle_root / rel
        selected_files_ok &= source_path.is_file() and not source_path.is_symlink()
        if source_path.is_file() and not source_path.is_symlink():
            selected_files_ok &= digest_file(source_path) == (row.get("bytes"), row.get("sha256"))
    require(checks, "all 206 selected bundle files match their selected manifest bytes/hashes",
            selected_files_ok)
    require(checks, "fixture plan binds exact canonical build, x86 image, dataset, and Q6 reference",
            plan.get("build_manifest_identity", {}).get("sha256") == EXPECTED_BUILD_SHA
            and plan.get("container_image") == "python@sha256:2ed6491b93cd49272ee6de2b5a38440c3448360322c089fc23e370722d74179d"
            and plan.get("dataset_identity") == "378aa63a88b12a968e2ac336cd841928a449cc3e3bb9e2b8c53966417c3b296b"
            and plan.get("input_copy", {}).get("reference_identity", {}).get("sha256") == EXPECTED_Q6_SHA
            and plan.get("container_memory_bytes") == 768 * 1024 * 1024)

    # Recompute every file listed in the fixture input manifest. This binds
    # copied worker/helper executables and the actual SF1 input/reference bytes.
    fixture_rows = {r["path"]: r for r in fixture_manifest.get("files", [])}
    require(checks, "fixture manifest has unique paths and expected file inventory",
            len(fixture_rows) == len(fixture_manifest.get("files", [])) == 23)
    for rel, row in fixture_rows.items():
        file_path = FIXTURE / rel
        require(checks, f"fixture source/input matches preparation manifest: {rel}",
                file_path.is_file() and not file_path.is_symlink()
                and digest_file(file_path) == (row.get("bytes"), row.get("sha256")))
    require(checks, "prepared bundle source manifest matches receipt identity",
            prep.get("bundle_manifest_sha256") == source_identity.get("bundle_selected_manifest_sha256"))
    require(checks, "fixture manifest reports execution was not preclaimed",
            fixture_manifest.get("execution_status") == "NOT_RUN")

    with tarfile.open(ARCHIVE, "r:gz") as tf:
        members, hashes = safe_inventory(tf)
        require(checks, "outer preparation receipt binds full fixture preparation manifest",
                prep.get("fixture_manifest_sha256") == digest_bytes(fixture_manifest_path.read_bytes()))
        status = bounded_json_bytes(member_bytes(tf, members, "./fixture-status.json"), "fixture status")
        observation = bounded_json_bytes(member_bytes(tf, members, "./observation.json"), "observation")
        helper = bounded_json_bytes(member_bytes(tf, members, "./helper-capture-receipt.json"), "helper receipt")
        runtime = bounded_json_bytes(member_bytes(tf, members, "./runtime-response.json"), "runtime response")
        extension_status = bounded_json_bytes(member_bytes(tf, members, "./scratch-evidence/granular-telemetry-status.json"), "extension status")

        require(checks, "actual bootstrap fixture succeeded with no AWS access and no network",
                status.get("status") == "SUCCEEDED" and status.get("error") is None
                and status.get("actual_aws_credentials") is False and status.get("network_mode") == "none"
                and status.get("attempt_id") == EXPECTED_ATTEMPT)
        require(checks, "actual Q6 query/reference correctness and Runtime API response succeeded",
                status.get("runtime_response", {}).get("query_success") is True
                and status.get("runtime_response", {}).get("correctness_success") is True
                and status.get("runtime_response", {}).get("sha256") == digest_bytes(member_bytes(tf, members, "./runtime-response.json")))
        require(checks, "runtime response timing identity is tied to exact attempt and request",
                runtime.get("attempt_id") == EXPECTED_ATTEMPT
                and runtime.get("request_id") == EXPECTED_REQUEST
                and runtime.get("query_success") is True
                and runtime.get("correctness_success") is True
                and runtime.get("trace_complete") is True
                and runtime.get("archive_complete") is True)
        require(checks, "observation binds campaign/cell and reports a complete trace",
                observation.get("campaign_id") == "lambda-granular-v3-capture-r10"
                and observation.get("cell_id") == "Q6-sf1-m1769-n2"
                and observation.get("attempt_id") == EXPECTED_ATTEMPT
                and observation.get("trace_complete") is True
                and observation.get("archive_complete") is True
                and observation.get("cleanup_success") is True
                and observation.get("benchmark_eligible") is False)
        require(checks, "copied SF1 lineitem identity matches expected bytes/hash",
                observation.get("effective_inputs", [{}])[0].get("sha256") == EXPECTED_DATA_SHA
                and observation.get("effective_inputs", [{}])[0].get("size_bytes") == 231669547
                and observation.get("effective_inputs", [{}])[0].get("rows") == 6001215)

        # Worker-owned fixed heap snapshot is a process-lifetime measure, not a
        # per-query or aggregate 64 MiB measurement.
        heap = observation.get("worker_telemetry_heap", {})
        require(checks, "worker fixed heap snapshot shows live/peak within 16 MiB and no denied allocations",
                heap.get("capacity_bytes") == 16 * 1024 * 1024
                and heap.get("allocatable_bytes") <= heap.get("capacity_bytes", 0)
                and 0 <= heap.get("charged_live_bytes", -1) <= heap.get("capacity_bytes", 0)
                and 0 < heap.get("charged_peak_bytes", 0) <= heap.get("capacity_bytes", 0)
                and heap.get("denied_allocations") == 0
                and heap.get("measurement_scope") == "WORKER_PROCESS_LIFETIME_CUMULATIVE"
                and heap.get("peak_scope") == "PROCESS_LIFETIME_NOT_QUERY")
        require(checks, "worker completion boundary explicitly precedes outer future return",
                observation.get("application_completion_status") == "AWAITING_OUTER_FUTURE_RETURN")
        require(checks, "fixture observes worker alive before intentional controlled SIGTERM",
                status.get("post_response_worker_alive_before_controlled_stop") is True
                and status.get("worker_termination", {}).get("mode") == "CONTROLLED_SIGTERM_AFTER_SUCCESSFUL_RESPONSE_AND_HELPER_RECEIPT"
                and status.get("worker_termination", {}).get("unexpected_early_exit") is False
                and status.get("worker_exit_code_after_response") == -15
                and status.get("worker_panic_marker_absent") is True
                and hashes.get("./worker.stderr.log", {}).get("bytes") == 0)

        # Helper caps and allocator telemetry come from raw extension stderr.
        ext_log = member_bytes(tf, members, "./extension.stderr.log", limit=64 * 1024).decode("utf-8", errors="replace")
        limit_match = re.search(r"GRANULAR_TELEMETRY_RLIMIT_AS scope=external_exporter_only requested_bytes=(\d+) effective_bytes=(\d+) readback_bytes=(\d+) hard_bytes=(\d+)", ext_log)
        rust_rows = re.findall(r"GRANULAR_TELEMETRY_RUST_ALLOCATOR boundary=([^\s]+) cap_bytes=(\d+) live_bytes=(\d+) high_water_bytes=(\d+) denied_allocations=(\d+) coverage=rust_global_alloc_only", ext_log)
        require(checks, "helper stderr shows requested/effective/readback/hard cap all 40 MiB",
                bool(limit_match) and all(int(v) == 40 * 1024 * 1024 for v in limit_match.groups()))
        startup = next((row for row in rust_rows if row[0] == "startup"), None)
        shutdown = next((row for row in rust_rows if row[0] == "shutdown"), None)
        require(checks, "helper Rust allocator startup/shutdown logs prove 31 MiB cap and no denials",
                bool(startup and shutdown)
                and all(int(row[1]) == 31 * 1024 * 1024 and int(row[4]) == 0
                        and int(row[3]) <= 31 * 1024 * 1024 for row in (startup, shutdown)))
        require(checks, "helper extension status has no receiver/export/status/parse/join/drop errors",
                extension_status.get("accepted_batches") == extension_status.get("exported_batches") == 1
                and extension_status.get("remote_status_errors") == 0
                and extension_status.get("receive_errors") == extension_status.get("export_errors") == 0
                and extension_status.get("malformed_batches") == extension_status.get("unjoined_events") == 0
                and extension_status.get("aws_drop_notifications") == 0
                and extension_status.get("pending_files") == extension_status.get("pending_bytes") == 0
                and extension_status.get("orphan_files") == extension_status.get("archived_orphan_files") == 0
                and extension_status.get("runtime_done_archived_requests") == [EXPECTED_REQUEST]
                and extension_status.get("helper_capture_complete_requests") == [EXPECTED_REQUEST]
                and extension_status.get("shutdown_flush_complete") is True)

        require(checks, "helper capture receipt reports complete archive, trace, resources, retained chunks and cleanup",
                helper.get("status") == "COMPLETE" and helper.get("archive_complete") is True
                and helper.get("trace_complete") is True and helper.get("resources_complete") is True
                and helper.get("retained_chunks_complete") is True and helper.get("retained_chunk_count") > 0
                and helper.get("final_workspace_cleanup") is True and helper.get("errors") == [])
        sampler = helper.get("sampler_summary", {})
        require(checks, "helper target sampler completed at 100 ms with flush/sync and no missed ticks",
                sampler.get("availability") == "COMPLETE" and sampler.get("complete") is True
                and sampler.get("target_interval_ns") == 100_000_000
                and sampler.get("samples", 0) > 0 and sampler.get("missed_ticks") == 0
                and sampler.get("flush_status") == sampler.get("sync_status") == "OK"
                and sampler.get("write_error") is None and sampler.get("sync_error") is None
                and sampler.get("flush_error") is None and sampler.get("utc_anchor_ns") is not None
                and sampler.get("clock_domain"))
        require(checks, "helper receipt binds worker target PID/start ticks separately from sampler PID",
                helper.get("worker_pid") == 19 and helper.get("worker_start_ticks") is not None
                and sampler.get("sampler_pid") != helper.get("worker_pid")
                and helper.get("target_process", {}).get("key", "").endswith("/trace/target-process.jsonl")
                and helper.get("target_process", {}).get("sha256") is not None)

        # Verify eight acknowledged artifacts against raw S3 PUT bytes, key,
        # length, and SHA; also verify every journaled uploaded object body.
        s3_events = bounded_json_bytes(member_bytes(tf, members, "./s3-events.json"), "S3 events")
        verified = bounded_json_bytes(member_bytes(tf, members, "./verified-s3-artifacts.json"), "verified objects")
        artifact_rows = helper.get("artifacts", [])
        require(checks, "eight final helper artifact identities are archived",
                len(artifact_rows) == 8 and len(verified) == 8)
        events_by_key = {e.get("key"): e for e in s3_events if e.get("method") == "PUT" and e.get("status") == 200}
        verified_by_key = {e.get("key"): e for e in verified}
        object_rows_ok = True
        for row in artifact_rows:
            key = row.get("key")
            event = events_by_key.get(key, {})
            obj = verified_by_key.get(key, {})
            reference = json.loads(row.get("artifact_reference", "{}"))
            object_path = obj.get("local_object_path", "")
            member_name = "." + object_path.removeprefix("/output") if object_path.startswith("/output/") else ""
            body = hashes.get(member_name)
            object_rows_ok &= (
                reference.get("outcome") == "ACKNOWLEDGED"
                and reference.get("key") == key
                and reference.get("bytes") == row.get("bytes")
                and reference.get("sha256") == row.get("sha256")
                and event.get("sha256") == row.get("sha256") and event.get("bytes") == row.get("bytes")
                and obj.get("sha256") == row.get("sha256") and obj.get("bytes") == row.get("bytes")
                and body == {"bytes": row.get("bytes"), "sha256": row.get("sha256")}
            )
        require(checks, "each acknowledged helper artifact matches S3 journal and raw object body bytes",
                object_rows_ok)
        require(checks, "platform telemetry envelope is retained with a positive upload",
                any(e.get("method") == "PUT" and e.get("status") == 200
                    and e.get("key", "").startswith("campaigns/lambda-granular-v3-capture-r10/platform-raw/")
                    for e in s3_events))

        # Retain raw member digest inventory and receipt-facing details.
        result = {
            "schema_version": 1,
            "status": "FULL_BOOTSTRAP_COMPONENT_REPLAY_PASS_NOT_QUALIFICATION",
            "archive_sha256": archive_sha,
            "archive_bytes": size,
            "regular_member_count": len(hashes),
            "regular_members": [{"name": n, **v} for n, v in sorted(hashes.items())],
            "check_count": len(checks),
            "checks": checks,
            "worker_heap": heap,
            "helper_sampler": sampler,
            "helper_rlimit_as_bytes": 40 * 1024 * 1024,
            "helper_rust_allocator_cap_bytes": 31 * 1024 * 1024,
            "worker_fixed_heap_cap_bytes": 16 * 1024 * 1024,
            "interpretation": "One host-only no-NIC QEMU/TCG full-bootstrap Q6 run with nested configured process caps and positive telemetry/helper uploads. It is not AWS behavior/performance evidence, not an aggregate live 64 MiB measurement, and not qualification/admission.",
            "admission_eligible": False,
            "combined_64_mib_qualified": False,
        }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"status": result["status"], "checks": len(checks), "output": str(output)}))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"audit failed: {type(exc).__name__}: {exc}")
        raise SystemExit(1)
