#!/usr/bin/env python3
"""Bounded local diagnosis of one retained current-bootstrap fixture trace."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path, PurePosixPath
import sys
import tempfile
import zipfile

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[6]
ARTIFACT = ROOT / "evidence/qualification/bounded-async-chunk-commit-v1/post-phase-b-admission-audit-v1/current-bootstrap-hosted-launch-v1/run-42088200661/artifact-13443632220.zip"
EXPECTED_ZIP_BYTES = 32600348
EXPECTED_ZIP_SHA256 = "9f9f24d565fc2c77c686b351bc2e3d75ae41289046e3fcb0b0d32a678f3df23e"
TRACE_PREFIX = "campaigns/lambda-granular-v3-capture-r10/stress/Q6-sf1-m1769-n2/fixture-full-bootstrap-q6-sf1-v1-001/trace/"
OUT = Path(__file__).resolve().parent / "trace-diagnostic-v1.json"

def sha_file(path):
    h = hashlib.sha256()
    n = 0
    with Path(path).open("rb") as f:
        for b in iter(lambda: f.read(1024 * 1024), b""):
            h.update(b)
            n += len(b)
    return h.hexdigest(), n

def archive_name(local_path):
    p = PurePosixPath(local_path)
    parts = p.parts
    if len(parts) < 3 or parts[0] != "/" or parts[1] != "output" or parts[2] != "s3-objects":
        raise ValueError("ZIP_OBJECT_PATH_REFUSED")
    return "/".join(parts[2:])

def hash_zip_member(z, name, cap):
    h = hashlib.sha256()
    n = 0
    with z.open(name) as f:
        for b in iter(lambda: f.read(1024 * 1024), b""):
            n += len(b)
            if n > cap:
                raise ValueError("ZIP_MEMBER_CAP")
            h.update(b)
    return h.hexdigest(), n

def stage_zip_member(z, member, dest, expected_bytes, expected_sha):
    h = hashlib.sha256()
    n = 0
    with z.open(member) as src, dest.open("xb") as out:
        for b in iter(lambda: src.read(1024 * 1024), b""):
            n += len(b)
            if n > expected_bytes:
                raise ValueError("TRACE_CHUNK_OVERLONG")
            h.update(b)
            out.write(b)
        out.flush()
        os.fsync(out.fileno())
    if (n, h.hexdigest()) != (expected_bytes, expected_sha):
        raise ValueError("TRACE_CHUNK_IDENTITY")
    return {"zip_member": member, "bytes": n, "sha256": h.hexdigest()}

def load_trace_reader():
    path = ROOT / "python/trace_reader.py"
    spec = importlib.util.spec_from_file_location("diagnostic_trace_reader", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module, sha_file(path)[0]

def main():
    artifact_sha, artifact_bytes = sha_file(ARTIFACT)
    if (artifact_bytes, artifact_sha) != (EXPECTED_ZIP_BYTES, EXPECTED_ZIP_SHA256):
        raise ValueError("OUTER_ARTIFACT_IDENTITY_MISMATCH")
    reader, reader_sha = load_trace_reader()

    with zipfile.ZipFile(ARTIFACT) as z:
        infos = z.infolist()
        if len(infos) > 200 or sum(x.file_size for x in infos) > 64 * 1024 * 1024:
            raise ValueError("ARTIFACT_MEMBER_BOUNDS")
        required = {"observation.json", "fixture-status.json", "execution.json",
                    "runtime-response.json", "helper-capture-receipt.json",
                    "verified-s3-artifacts.json", "s3-events.json"}
        names = {x.filename for x in infos}
        if not required.issubset(names):
            raise ValueError("DIAGNOSTIC_METADATA_MISSING")

        obs_raw = z.read("observation.json")
        obs = json.loads(obs_raw)
        fixture = json.loads(z.read("fixture-status.json"))
        execution = json.loads(z.read("execution.json"))
        response = json.loads(z.read("runtime-response.json"))
        helper = json.loads(z.read("helper-capture-receipt.json"))
        verified = json.loads(z.read("verified-s3-artifacts.json"))
        s3_events = json.loads(z.read("s3-events.json"))

        index = obs.get("trace_index")
        if not isinstance(index, dict) or index.get("complete") is not True:
            raise ValueError("OBSERVATION_TRACE_INDEX_INCOMPLETE")
        if index.get("attempted_events") != 178326 or index.get("written_events") != 178326:
            raise ValueError("TRACE_EVENT_COUNT_BINDING")

        vmap = {x["key"]: x for x in verified}
        emap = {x["key"]: x for x in s3_events
                if x.get("method") == "PUT" and x.get("status") == 200}
        index_key = TRACE_PREFIX + "trace-index.json"
        index_ref = vmap.get(index_key)
        index_event = emap.get(index_key)
        if not index_ref or not index_event:
            raise ValueError("TRACE_INDEX_PROVENANCE_MISSING")
        index_member = archive_name(index_ref["local_object_path"])
        index_sha, index_n = hash_zip_member(z, index_member, 256 * 1024)
        if (index_n, index_sha) != (index_ref["bytes"], index_ref["sha256"]):
            raise ValueError("TRACE_INDEX_OBJECT_IDENTITY")
        if (index_event.get("bytes"), index_event.get("sha256")) != (index_n, index_sha):
            raise ValueError("TRACE_INDEX_S3_EVENT_BINDING")
        index_raw = z.read(index_member)
        actual_index = json.loads(index_raw)
        if actual_index != index:
            raise ValueError("OBSERVATION_TRACE_INDEX_DIFFERS_FROM_VERIFIED_OBJECT")
        if (index_ref["bytes"], index_ref["sha256"]) != (
                helper["trace_index"]["bytes"], helper["trace_index"]["sha256"]):
            raise ValueError("HELPER_TRACE_INDEX_BINDING")

        chunks = actual_index.get("chunks")
        if not isinstance(chunks, list) or len(chunks) != 8:
            raise ValueError("TRACE_CHUNK_SET_REFUSED")
        chunk_sources = []
        for row in chunks:
            key = TRACE_PREFIX + row["filename"]
            event = emap.get(key)
            if not event:
                raise ValueError("TRACE_CHUNK_PUT_MISSING")
            if (event.get("bytes"), event.get("sha256")) != (row["bytes"], row["sha256"]):
                raise ValueError("TRACE_CHUNK_INDEX_S3_MISMATCH")
            chunk_sources.append({"row": row, "event": event,
                                  "member": archive_name(event["path"])})

        with tempfile.TemporaryDirectory(prefix="trace-diagnostic-run42088200661-") as td:
            trace_dir = Path(td)
            (trace_dir / "trace-index.json").write_bytes(index_raw)
            chunk_receipts = []
            for source in chunk_sources:
                row = source["row"]
                identity = stage_zip_member(z, source["member"], trace_dir / row["filename"],
                                            row["bytes"], row["sha256"])
                chunk_receipts.append({
                    "filename": row["filename"], "events": row["events"],
                    "first_sequence": row["first_sequence"], "last_sequence": row["last_sequence"],
                    **identity, "s3_key": source["event"]["key"],
                    "s3_bytes": source["event"]["bytes"], "s3_sha256": source["event"]["sha256"],
                    "s3_etag": source["event"].get("etag")
                })

            audit = reader.inspect(trace_dir)
            if audit.get("events") != 178326:
                raise ValueError("TRACE_READER_EVENT_COUNT")

            page_names = set(reader.PAGE_SCOPES) | set(reader.PAGE_METADATA)
            sample_id = None
            for event in reader.events(trace_dir, actual_index):
                if event["boundary"] in page_names and event.get("page_id") is not None:
                    sample_id = event["page_id"]
                    break
            if sample_id is None:
                raise ValueError("NO_PAGE_EVENT_SAMPLE")
            sample = None
            for event in reader.events(trace_dir, actual_index):
                if event["boundary"] not in page_names or event.get("page_id") != sample_id:
                    continue
                if sample is None:
                    sample = {"file_id": event.get("file_id"),
                              "row_group_id": event.get("row_group_id"),
                              "column_id": event.get("column_id"),
                              "page_id": sample_id, "records": []}
                sample["records"].append({
                    k: event[k] for k in ("sequence", "boundary", "kind", "offset_ns",
                        "duration_ns", "thread_id", "span_id", "parent_span_id",
                        "file_id", "row_group_id", "column_id", "page_id", "value_a", "value_b")
                })
            if sample is None:
                raise ValueError("PAGE_SAMPLE_LOST")
            sample["metadata_records"] = [r for r in sample["records"]
                                          if r["boundary"] in reader.PAGE_METADATA]
            sample["timing_spans"] = [
                {k: r[k] for k in ("sequence", "boundary", "kind", "offset_ns", "duration_ns")}
                for r in sample["records"] if r["boundary"] in reader.PAGE_SCOPES
            ]
            sample["timer_semantics"] = "Nested page/column/task durations can overlap; these values are not summed as query wall time."

            paired_counts={}
            for event in reader.events(trace_dir,actual_index):
                name=event["boundary"]
                if name not in ("parquet.codec.decompress","parquet.page.decode_setup","parquet.values.decode","parquet.batch.decode_to_arrow"):continue
                entry=paired_counts.setdefault(name,{"trace_events":0,"begins":0,"ends":0,"begin_ids":set(),"end_ids":set()})
                entry["trace_events"]+=1
                if event["kind"]==1:entry["begins"]+=1;entry["begin_ids"].add(event["span_id"])
                if event["kind"]==2:entry["ends"]+=1;entry["end_ids"].add(event["span_id"])
            paired_summary={}
            for name,entry in paired_counts.items():
                paired_summary[name]={k:entry[k] for k in ("trace_events","begins","ends")}
                paired_summary[name].update({"paired_unique_span_ids":len(entry["begin_ids"] & entry["end_ids"]),
                  "unpaired_ids":len(entry["begin_ids"] ^ entry["end_ids"]),"count_semantics":"Events include begin and end records; paired IDs count completed spans."})
            counts = audit.get("boundary_event_counts", {})
            categories = {
                "direct_read_or_input": [k for k in sorted(counts)
                                         if "read" in k or k.startswith("input.verify")],
                "codec": [k for k in sorted(counts) if "codec" in k],
                "decode": [k for k in sorted(counts)
                           if "decode" in k or "level.definition" in k or "level.repetition" in k],
                "partition_or_task": [k for k in sorted(counts)
                                      if "partition" in k or "task." in k]
            }
            relevant_names = {n for group in categories.values() for n in group}
            result = {
                "schema": "current-bootstrap-trace-diagnostic-v1",
                "paired_span_counts":paired_summary,
                "status": "LOCAL_QUALIFICATION_TRACE_READER_COMPLETE" if audit.get("complete") else "LOCAL_QUALIFICATION_TRACE_READER_INCOMPLETE",
                "scope": "Single hosted local-mock Q6/SF1 bootstrap fixture; not Lambda benchmarking, not a performance result, and not campaign admission.",
                "artifact": {"run_id": "42088200661", "artifact_id": "13443632220",
                             "bytes": artifact_bytes, "sha256": artifact_sha,
                             "zip_member_count": len(infos)},
                "fixture_status": fixture.get("status"),
                "runtime_response_flags": {k: response.get(k) for k in (
                    "query_success", "correctness_success", "trace_complete",
                    "platform_join_complete", "archive_complete")},
                "execution_status": execution.get("status"),
                "execution_flags": {k: execution.get(k) for k in (
                    "query_success", "correctness_success", "finalization_error",
                    "private_material_scan")},
                "observation_flags": {k: obs.get(k) for k in (
                    "query_success", "correctness_success", "trace_complete",
                    "archive_complete", "platform_join_complete", "benchmark_eligible",
                    "remote_trace_status", "cell_id", "campaign_id", "request_id",
                    "attempt_id", "process_uuid")},
                "observation_member": {"bytes": len(obs_raw), "sha256": hashlib.sha256(obs_raw).hexdigest()},
                "trace_index": {"s3_key": index_key, "bytes": index_n,
                                "sha256": index_sha, "zip_member": index_member,
                                "complete": actual_index.get("complete"),
                                "attempted_events": actual_index.get("attempted_events"),
                                "written_events": actual_index.get("written_events"),
                                "chunk_count": len(chunks),
                                "sequence_ranges": [[x["first_sequence"], x["last_sequence"]] for x in chunks]},
                "chunks": chunk_receipts,
                "trace_reader": {"path": "python/trace_reader.py", "sha256": reader_sha,
                                 "result": audit, "boundary_categories": categories,
                                 "relevant_boundary_counts": {k: counts[k] for k in sorted(relevant_names)}},
                "parquet_page_example": sample,
                "interpretation": {
                    "page_size_metadata_value_a": "compressed page bytes, per the pinned trace identity contract",
                    "page_size_metadata_value_b": "uncompressed page bytes, per the pinned trace identity contract",
                    "codec_event_scope": "Codec boundary counts and spans are instrumentation evidence; they do not by themselves establish codec CPU cost or query-level totals.",
                    "timings": "Boundary spans may overlap; do not sum them as query wall time.",
                    "data_access": "Read archived telemetry chunks and metadata only; the Parquet input was not reopened or rescanned."
                },
                "external_effects": {"network": False, "aws": False, "lambda_invoked": False,
                                     "docker_invoked": False, "model_fit": False,
                                     "reserve_access": False}
            }
    raw = (json.dumps(result, indent=2, sort_keys=True) + "\n").encode()
    with OUT.open("xb") as f:
        f.write(raw)
        f.flush()
        os.fsync(f.fileno())
    print(json.dumps({"status": result["status"], "events": audit["events"],
                      "trace_complete": audit["complete"],
                      "identity_coverage_complete": audit["identity_coverage"]["complete"],
                      "page_id": sample_id, "receipt": str(OUT),
                      "receipt_sha256": hashlib.sha256(raw).hexdigest()}, sort_keys=True))

if __name__ == "__main__":
    main()
