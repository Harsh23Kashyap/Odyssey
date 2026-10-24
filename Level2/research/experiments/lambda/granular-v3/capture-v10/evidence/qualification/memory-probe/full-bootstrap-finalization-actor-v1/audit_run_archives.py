#!/usr/bin/env python3
"""Read-only bounded integrity and consistency audit for paired Q3/Q9 runs.

Maps mock-S3 PUT events to archived object blobs, streams and hashes every PUT,
and reads only bounded metadata plus trace records. It never extracts files.
"""

from __future__ import annotations

import hashlib
import json
import os
import struct
import tarfile
from pathlib import Path, PurePosixPath
from typing import Any

HERE = Path(__file__).resolve().parent
MAX_ARCHIVE_BYTES = 64 * 1024 * 1024
MAX_MEMBERS = 256
MAX_MEMBER_BYTES = 64 * 1024 * 1024
MAX_SELECTED_JSON_BYTES = 2 * 1024 * 1024
TRACE_MAGIC = b"GTRACE3\0"
TRACE_RECORD_BYTES = 176
TRACE_BLOCK_RECORDS = 8192

RUNS = {
    "Q3": {
        "archive": HERE / "q3-run001-output/full-bootstrap-f9d7cddc-d410-425b-9dba-295982bb0ac2.tar.gz",
        "sha256": "5949e7c20a737bda614eb5243382169798113f420d3f9b0971e9246205c4f5a5",
        "reference": HERE.parents[3] / "evidence/references/Q3-SF1.json",
    },
    "Q9": {
        "archive": HERE / "q9-run001-output/full-bootstrap-c6077081-3d09-4b5b-a007-6c3b847460c2.tar.gz",
        "sha256": "98771b051d680b58a6305f91df9d35b0e8062e6a2c3f9e468de5b477f0b4e32d",
        "reference": HERE.parents[3] / "evidence/references/Q9-SF1.json",
    },
}


def sha_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def canonical_member(name: str) -> str:
    if "\\" in name:
        raise ValueError(f"backslash is not allowed in archive path {name!r}")
    path = PurePosixPath(name)
    if path.is_absolute() or ".." in path.parts:
        raise ValueError(f"unsafe archive path {name!r}")
    return path.as_posix()


def member_index(tar: tarfile.TarFile) -> tuple[dict[str, tarfile.TarInfo], int, int]:
    infos = tar.getmembers()
    if len(infos) > MAX_MEMBERS:
        raise ValueError(f"archive has more than {MAX_MEMBERS} members")
    index: dict[str, tarfile.TarInfo] = {}
    total = 0
    for info in infos:
        name = canonical_member(info.name)
        if info.isfile():
            if name in index:
                raise ValueError(f"duplicate canonical archive member {name!r}")
            total += info.size
            if info.size > MAX_MEMBER_BYTES or total > MAX_MEMBER_BYTES:
                raise ValueError("archive uncompressed member byte bound exceeded")
            index[name] = info
        elif not info.isdir():
            raise ValueError(f"unsupported archive member type: {info.name!r}")
    return index, len(infos), total


def bounded_read(tar: tarfile.TarFile, info: tarfile.TarInfo, limit: int = MAX_SELECTED_JSON_BYTES) -> bytes:
    if info.size > limit:
        raise ValueError(f"selected member too large: {info.name} ({info.size})")
    stream = tar.extractfile(info)
    if stream is None:
        raise ValueError(f"could not open member: {info.name}")
    data = stream.read(limit + 1)
    if len(data) != info.size or len(data) > limit:
        raise ValueError(f"member read length mismatch: {info.name}")
    return data


def find_member(index: dict[str, tarfile.TarInfo], suffix: str) -> tarfile.TarInfo:
    matches = [info for name, info in index.items() if name.endswith(suffix)]
    if len(matches) != 1:
        raise ValueError(f"expected one member ending {suffix!r}; found {len(matches)}")
    return matches[0]


def json_member(tar: tarfile.TarFile, index: dict[str, tarfile.TarInfo], suffix: str) -> tuple[str, dict[str, Any]]:
    info = find_member(index, suffix)
    value = json.loads(bounded_read(tar, info))
    if not isinstance(value, dict):
        raise ValueError(f"JSON object expected in {info.name}")
    return info.name, value


def jsonl_bytes(data: bytes, label: str) -> list[dict[str, Any]]:
    rows = []
    for line_no, line in enumerate(data.splitlines(), 1):
        if line:
            row = json.loads(line)
            if not isinstance(row, dict):
                raise ValueError(f"JSON object expected at {label}:{line_no}")
            rows.append(row)
    return rows


def verify_put_blobs(tar: tarfile.TarFile, index: dict[str, tarfile.TarInfo], events: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    by_key: dict[str, dict[str, Any]] = {}
    for event in events:
        if event.get("method") != "PUT":
            continue
        key = event.get("key")
        path = event.get("path")
        if not isinstance(key, str) or not isinstance(path, str) or event.get("status") != 200:
            raise ValueError(f"PUT event lacks successful key/path: {event}")
        blob_name = canonical_member(path.removeprefix("/output/"))
        info = index.get(blob_name)
        if info is None:
            raise ValueError(f"PUT blob missing from archive: {key} -> {blob_name}")
        if info.size != event.get("bytes"):
            raise ValueError(f"PUT byte length differs for {key}")
        stream = tar.extractfile(info)
        if stream is None:
            raise ValueError(f"could not stream PUT blob {blob_name}")
        h = hashlib.sha256()
        counted = 0
        while True:
            block = stream.read(1024 * 1024)
            if not block:
                break
            counted += len(block)
            h.update(block)
        actual = h.hexdigest()
        if counted != info.size or actual != event.get("sha256"):
            raise ValueError(f"PUT byte hash mismatch for {key}")
        if key in by_key:
            raise ValueError(f"duplicate mock-S3 PUT key {key}")
        by_key[key] = {"key": key, "blob_member": blob_name, "bytes": counted, "sha256": actual, "status": event["status"]}
    return by_key


def object_by_suffix(tar: tarfile.TarFile, index: dict[str, tarfile.TarInfo], objects: dict[str, dict[str, Any]], suffix: str) -> tuple[str, bytes]:
    keys = [key for key in objects if key.endswith(suffix)]
    if len(keys) != 1:
        raise ValueError(f"expected one uploaded object key ending {suffix!r}; found {len(keys)}")
    info = index[objects[keys[0]]["blob_member"]]
    return keys[0], bounded_read(tar, info)


def decode_trace_objects(tar: tarfile.TarFile, index: dict[str, tarfile.TarInfo], objects: dict[str, dict[str, Any]], index_rows: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], dict[str, Any], list[int]]:
    ordinals = [row.get("ordinal") for row in index_rows]
    if len(ordinals) != len(set(ordinals)):
        raise ValueError("trace index contains duplicate chunk ordinals")
    decoded = []
    open_spans: set[int] = set()
    duplicate_begins = 0
    unmatched_ends = 0
    all_sequences: list[int] = []
    for row in sorted(index_rows, key=lambda item: item["ordinal"]):
        key = row["key"] if "key" in row else None
        if key is None:
            matches = [k for k in objects if k.endswith("/" + row["filename"])]
            if len(matches) != 1:
                raise ValueError(f"cannot uniquely map chunk {row['filename']}")
            key = matches[0]
        obj = objects[key]
        info = index[obj["blob_member"]]
        stream = tar.extractfile(info)
        if stream is None:
            raise ValueError(f"could not stream {row['filename']}")
        magic = stream.read(len(TRACE_MAGIC))
        if magic != TRACE_MAGIC:
            raise ValueError(f"invalid trace magic for {row['filename']}")
        payload_bytes = info.size - len(TRACE_MAGIC)
        if payload_bytes < 0 or payload_bytes % TRACE_RECORD_BYTES:
            raise ValueError(f"invalid record-aligned trace chunk {row['filename']}")
        remaining = payload_bytes
        first = last = None
        count = 0
        chunk_sequences: list[int] = []
        while remaining:
            read_records = min(TRACE_BLOCK_RECORDS, remaining // TRACE_RECORD_BYTES)
            block = stream.read(read_records * TRACE_RECORD_BYTES)
            if len(block) != read_records * TRACE_RECORD_BYTES:
                raise ValueError(f"truncated trace chunk {row['filename']}")
            for offset in range(0, len(block), TRACE_RECORD_BYTES):
                seq = struct.unpack_from("<Q", block, offset)[0]
                span = struct.unpack_from("<Q", block, offset + 24)[0]
                kind = struct.unpack_from("<Q", block, offset + 48)[0]
                if first is None:
                    first = seq
                all_sequences.append(seq)
                chunk_sequences.append(seq)
                last = seq
                count += 1
                if kind == 1 and span:
                    if span in open_spans:
                        duplicate_begins += 1
                    open_spans.add(span)
                elif kind == 2 and span:
                    if span not in open_spans:
                        unmatched_ends += 1
                    else:
                        open_spans.remove(span)
            remaining -= len(block)
        actual = {"ordinal": row["ordinal"], "filename": row["filename"], "bytes": info.size, "events": count, "first_sequence": first, "last_sequence": last, "wire_order_adjacent_inversions": sum(a > b for a, b in zip(chunk_sequences, chunk_sequences[1:])), "wire_order_nonconsecutive_pairs": sum(b != a + 1 for a, b in zip(chunk_sequences, chunk_sequences[1:])), "key": key, "sha256": obj["sha256"]}
        for field in ("bytes", "events", "first_sequence", "last_sequence", "sha256"):
            if row.get(field) != actual[field]:
                raise ValueError(f"decoded chunk {row['filename']} disagrees with index on {field}")
        decoded.append(actual)
    return decoded, {"accepted_open_spans_at_end": len(open_spans), "duplicate_begin_span_records": duplicate_begins, "unmatched_end_span_records": unmatched_ends}, all_sequences


def audit_run(name: str, spec: dict[str, Any]) -> dict[str, Any]:
    archive_path: Path = spec["archive"]
    archive_bytes = archive_path.stat().st_size
    if archive_bytes > MAX_ARCHIVE_BYTES:
        raise ValueError(f"archive too large: {archive_bytes}")
    archive_hash = sha_file(archive_path)
    if archive_hash != spec["sha256"]:
        raise ValueError(f"archive hash mismatch for {name}: {archive_hash}")
    receipt_path = Path(str(archive_path)[:-7] + ".receipt.json")
    if receipt_path.stat().st_size > MAX_SELECTED_JSON_BYTES:
        raise ValueError("local archive receipt exceeds bound")
    receipt = json.loads(receipt_path.read_bytes())
    if receipt.get("archive_sha256") != archive_hash or receipt.get("archive_bytes") != archive_bytes:
        raise ValueError(f"local archive receipt mismatch for {name}")

    with tarfile.open(archive_path, "r:gz") as tar:
        index, member_count, uncompressed_bytes = member_index(tar)
        event_info = find_member(index, "s3-events.json")
        events_value = json.loads(bounded_read(tar, event_info))
        if not isinstance(events_value, list):
            raise ValueError("s3-events.json must contain a list")
        events = events_value
        objects = verify_put_blobs(tar, index, events)

        observation_key, observation_bytes = object_by_suffix(tar, index, objects, "/observation.json")
        observation = json.loads(observation_bytes)
        helper_path, helper = json_member(tar, index, ".helper-capture.json")
        done_path, done = json_member(tar, index, ".done.json")
        response_path, response = json_member(tar, index, "runtime-response.json")
        trace_key, trace_bytes = object_by_suffix(tar, index, objects, "/trace/trace-index.json")
        trace = json.loads(trace_bytes)
        final_key, final_bytes = object_by_suffix(tar, index, objects, "/trace/finalization.json")
        finalization = json.loads(final_bytes)
        chunks_key, chunks_bytes = object_by_suffix(tar, index, objects, "/trace/chunks.jsonl")
        chunks = jsonl_bytes(chunks_bytes, chunks_key)
        retained_key, retained_bytes = object_by_suffix(tar, index, objects, "/trace/retained-chunks.jsonl")
        retained = jsonl_bytes(retained_bytes, retained_key)
        uploads_key, uploads_bytes = object_by_suffix(tar, index, objects, "/trace/uploads.jsonl")
        uploads = jsonl_bytes(uploads_bytes, uploads_key)
        collector_key, collector_bytes = object_by_suffix(tar, index, objects, "/trace/collector-s3.jsonl")
        collector = jsonl_bytes(collector_bytes, collector_key)

        indexed_rows = trace.get("chunks", [])
        trace_chunks, span_check, sequences = decode_trace_objects(tar, index, objects, indexed_rows)

    ref_path: Path = spec["reference"]
    if ref_path.stat().st_size > MAX_SELECTED_JSON_BYTES:
        raise ValueError(f"reference exceeds size limit: {ref_path}")
    ref_bytes = ref_path.read_bytes()
    reference = json.loads(ref_bytes)
    ref_hash = hashlib.sha256(ref_bytes).hexdigest()
    ids = observation.get("identities", {})
    helper_id = helper.get("attempt_id")
    trace_id = trace.get("invocation_id")
    observation_id = observation.get("attempt_id")
    request_id = observation.get("request_id")
    acked = sum(row.get("kind") == "upload_end" and row.get("outcome") == "ACKNOWLEDGED" for row in uploads)
    failed_uploads = sum(row.get("kind") == "upload_end" and row.get("outcome") != "ACKNOWLEDGED" for row in uploads)
    retained_by_ord = {row.get("ordinal"): row for row in retained}
    chunk_journal_ordinals = [row.get("ordinal") for row in chunks]
    retained_ordinals = [row.get("ordinal") for row in retained]
    if len(chunk_journal_ordinals) != len(set(chunk_journal_ordinals)):
        raise ValueError("chunks.jsonl contains duplicate ordinals")
    if len(retained_ordinals) != len(set(retained_ordinals)):
        raise ValueError("retained-chunks.jsonl contains duplicate ordinals")
    index_by_ordinal = {row["ordinal"]: row for row in trace_chunks}
    chunk_journal_matches = len(chunks) == len(trace_chunks) and all(
        index_by_ordinal.get(row.get("ordinal"), {}).get("bytes") == row.get("bytes")
        and index_by_ordinal.get(row.get("ordinal"), {}).get("sha256") == row.get("sha256")
        and index_by_ordinal.get(row.get("ordinal"), {}).get("events") == row.get("events")
        for row in chunks
    )
    retained_matches = len(retained) == len(trace_chunks) and all(
        retained_by_ord.get(row["ordinal"], {}).get("matches_index") is True
        and retained_by_ord[row["ordinal"]].get("expected_sha256") == row["sha256"]
        and retained_by_ord[row["ordinal"]].get("expected_bytes") == row["bytes"]
        for row in trace_chunks
    )
    chunk_events = sum(row["events"] for row in trace_chunks)
    sequence_contiguous = all(
        left["last_sequence"] + 1 == right["first_sequence"]
        for left, right in zip(trace_chunks, trace_chunks[1:])
    )
    sequence_ids = sorted(set(sequences))
    sequence_missing_in_range = (sequence_ids[-1] - sequence_ids[0] + 1 - len(sequence_ids)) if sequence_ids else 0
    missing_samples = []
    expected_seq = sequence_ids[0] if sequence_ids else 0
    for seq in sequence_ids:
        if seq > expected_seq and len(missing_samples) < 20:
            missing_samples.extend(range(expected_seq, min(seq, expected_seq + 20)))
        expected_seq = seq + 1
        if len(missing_samples) >= 20:
            break
    sequence_inversions = sum(left > right for left, right in zip(sequences, sequences[1:]))
    nonconsecutive_wire_pairs = sum(right != left + 1 for left, right in zip(sequences, sequences[1:]))
    largest = max(trace_chunks, key=lambda row: row["bytes"], default=None)
    costs = trace.get("collector_costs", {})
    cost_row = next((row for row in costs.get("chunks", []) if largest and row.get("ordinal") == largest["ordinal"]), None)
    if cost_row:
        cost_row = dict(cost_row)
        cost_row["seal_elapsed_ns_derived"] = cost_row.get("durable_offset_ns", 0) - cost_row.get("seal_start_offset_ns", 0)
    puts = [event for event in events if event.get("method") == "PUT"]

    return {
        "archive": {"path": str(archive_path), "bytes": archive_bytes, "sha256": archive_hash, "expected_sha256_matches": True, "receipt": {"path": str(receipt_path), "status": receipt.get("status"), "guest_exit_code": receipt.get("guest_exit_code"), "raw_results_bytes": receipt.get("raw_results_bytes"), "scope": receipt.get("scope"), "identity_matches_archive": True}},
        "bounded_read": {"member_count": member_count, "regular_file_bytes": uncompressed_bytes, "max_archive_bytes": MAX_ARCHIVE_BYTES, "max_member_and_uncompressed_total_bytes": MAX_MEMBER_BYTES, "max_selected_json_bytes": MAX_SELECTED_JSON_BYTES, "mock_s3_put_bytes_streamed_and_hashed": sum(row["bytes"] for row in objects.values()), "mock_s3_put_count": len(puts), "mock_s3_puts_verified": len(objects), "extracted": False},
        "identity": {"attempt_id_observation": observation_id, "attempt_id_helper": helper_id, "invocation_id_trace": trace_id, "request_id_observation": request_id, "request_id_done": done.get("request_id"), "aws_request_id_helper": helper.get("aws_request_id"), "attempt_ids_match": observation_id == helper_id == trace_id, "request_ids_match": request_id == done.get("request_id") == helper.get("aws_request_id"), "reference_file": str(ref_path), "reference_sha256": ref_hash, "reference_sha_matches_observation": ids.get("reference") == ref_hash, "sql_sha_matches_reference": ids.get("sql") == reference.get("sql_sha256"), "observation_rows_match_reference": observation.get("result_rows") == reference.get("rows"), "build": ids.get("build"), "config": ids.get("config"), "data": ids.get("data"), "telemetry": ids.get("telemetry")},
        "observation": {key: observation.get(key) for key in ("query", "campaign_id", "cell_id", "attempt_id", "request_id", "query_success", "correctness_success", "trace_complete", "archive_complete", "cleanup_success", "benchmark_eligible", "failure", "result_digest")},
        "mock_s3_locator": {"observation_key": observation_key, "trace_index_key": trace_key, "finalization_key": final_key, "chunks_key": chunks_key, "retained_chunks_key": retained_key, "uploads_key": uploads_key, "collector_s3_key": collector_key, "observation_object_member": objects[observation_key]["blob_member"]},
        "trace_audit": {
            "attempted_events": trace.get("attempted_events"), "written_events": trace.get("written_events"), "rejected_events": trace.get("rejected_events"), "open_spans_index": trace.get("open_spans"), "complete": trace.get("complete"), "failure_reasons": trace.get("failure_reasons"),
            "decoded_trace_record_count": chunk_events, "decoded_count_matches_written": chunk_events == trace.get("written_events"), "decoded_open_spans": span_check["accepted_open_spans_at_end"], "span_record_consistency": span_check,
            "decoded_open_spans_matches_index": span_check["accepted_open_spans_at_end"] == trace.get("open_spans"),
            "attempted_equals_written_plus_rejected": trace.get("attempted_events") == trace.get("written_events", 0) + trace.get("rejected_events", 0),
            "index_chunk_wire_endpoints_contiguous": sequence_contiguous, "first_wire_sequence": trace_chunks[0]["first_sequence"] if trace_chunks else None, "last_wire_sequence": trace_chunks[-1]["last_sequence"] if trace_chunks else None,
            "accepted_sequence_min": sequence_ids[0] if sequence_ids else None, "accepted_sequence_max": sequence_ids[-1] if sequence_ids else None,
            "accepted_sequence_id_duplicates": len(sequences) - len(sequence_ids), "accepted_sequence_missing_ids_within_min_max": sequence_missing_in_range, "accepted_sequence_missing_id_sample": missing_samples,
            "accepted_sequence_ids_form_zero_based_prefix": bool(sequence_ids) and sequence_ids[0] == 0 and sequence_missing_in_range == 0,
            "wire_order_adjacent_inversions": sequence_inversions, "wire_order_nonconsecutive_pairs": nonconsecutive_wire_pairs,
            "sequence_allocation_source": "granular-trace emit_admitted allocates with atomic fetch_add before boundary insertion and publish_remote; concurrent wire publication can reorder sequence IDs",
            "unrecorded_event_count": trace.get("rejected_events"), "rejected_event_order_known_from_archive": False,
            "chunk_count": len(trace_chunks), "chunk_ordinals": [row["ordinal"] for row in trace_chunks], "chunk_bytes_sum": sum(row["bytes"] for row in trace_chunks), "per_chunk_wire_order": [{key: row[key] for key in ("ordinal", "wire_order_adjacent_inversions", "wire_order_nonconsecutive_pairs")} for row in trace_chunks], "largest_chunk_decoded": largest, "largest_chunk_writer_costs": cost_row,
            "chunks_journal_unique_ordinals": True, "chunks_journal_matches_decoded_index": chunk_journal_matches, "retained_index_matches_decoded_chunks": retained_matches, "upload_acknowledgements": acked, "upload_failed_records": failed_uploads, "collector_put_records": len(collector), "collector_all_successful": all(row.get("logical_success") is True and row.get("capture_complete") is True for row in collector),
            "ring_finalization": {key: finalization.get(key) for key in ("ring_capacity", "ring_reserved", "ring_consumed", "ring_abandoned", "ring_closed", "ring_overflow", "ring_incomplete", "attempted_events", "committed_events", "rejected_events", "producer_wait_count", "producer_wait_ns", "producer_max_wait_ns", "configured_producer_wait_ms", "complete_at_seal", "failure_reasons") if key in finalization},
            "upload_queue_capacity": trace.get("upload_queue_capacity"), "ring_event_queue_capacity_field": trace.get("queue_capacity"), "local_spool_high_water_bytes": trace.get("local_spool_high_water_bytes"),
        },
        "lifecycle": {"helper_status": helper.get("status"), "helper_errors": helper.get("errors"), "helper_resources_complete": helper.get("resources_complete"), "helper_trace_complete": helper.get("trace_complete"), "helper_archive_complete": helper.get("archive_complete"), "helper_retained_chunks_complete": helper.get("retained_chunks_complete"), "helper_final_workspace_cleanup": helper.get("final_workspace_cleanup"), "done_application_future_returned": done.get("application_future_returned"), "runtime_response_final_workspace_cleanup": response.get("final_workspace_cleanup"), "runtime_response_cleanup_semantics": response.get("finalization", {}).get("workspace_cleanup"), "observation_cleanup_success": observation.get("cleanup_success")},
    }


def main() -> None:
    report = {"schema_version": 2, "purpose": "paired archived Q3/Q9 run audit; not Lambda resource qualification", "tool": str(Path(__file__).resolve()), "runs": {name: audit_run(name, spec) for name, spec in RUNS.items()}}
    output = HERE / "paired-run-archive-audit-v1.json"
    fd = os.open(output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as stream:
        stream.write(json.dumps(report, sort_keys=True, indent=2) + "\n")
        stream.flush()
        os.fsync(stream.fileno())
    print(json.dumps({"report": str(output), "runs": {name: {"archive_sha256": item["archive"]["sha256"], "observation_key": item["mock_s3_locator"]["observation_key"], "query_success": item["observation"]["query_success"], "correctness_success": item["observation"]["correctness_success"], "trace_complete": item["trace_audit"]["complete"]} for name, item in report["runs"].items()}}, sort_keys=True))


if __name__ == "__main__":
    main()
