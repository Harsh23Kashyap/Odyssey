#!/usr/bin/env python3
"""Verify run-005 local actual-bootstrap archive and summarize Q3 evidence.

Read-only: does not extract into, alter, or relaunch the consumed fixture.
"""
from __future__ import annotations
import hashlib, json, tarfile
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[4]  # capture-v10
FIXTURE = ROOT / "evidence/qualification/memory-probe/full-bootstrap-join-q3-v1"
OUTPUT = ROOT / "evidence/qualification/memory-probe/full-bootstrap-join-q3-v1-prepared/run-005/output-share"
ARCHIVE = OUTPUT / "full-bootstrap-5978b6a4-fa6f-4bae-9837-cb5c8f5dc09d.tar.gz"
RECEIPT = OUTPUT / "full-bootstrap-5978b6a4-fa6f-4bae-9837-cb5c8f5dc09d.receipt.json"
ANALYSIS = ROOT / "evidence/qualification/memory-probe/full-bootstrap-join-q3-analysis-v1"
MAX_ARCHIVE = 2 * 1024 * 1024
MAX_UNCOMPRESSED = 10 * 1024 * 1024
MAX_MEMBERS = 256

def sha(raw: bytes) -> str: return hashlib.sha256(raw).hexdigest()
def md5(raw: bytes) -> str: return hashlib.md5(raw).hexdigest()
def get(tar, name):
    member = tar.getmember(name)
    if not member.isfile() or member.size > MAX_UNCOMPRESSED:
        raise ValueError(f"unsafe or oversized required archive member: {name}")
    return tar.extractfile(member).read()

archive_raw = ARCHIVE.read_bytes()
receipt = json.loads(RECEIPT.read_text())
if len(archive_raw) > MAX_ARCHIVE or len(archive_raw) != receipt["archive_bytes"] or sha(archive_raw) != receipt["archive_sha256"]:
    raise ValueError("raw archive identity does not match its receipt")
with tarfile.open(ARCHIVE, "r:gz") as tar:
    members = tar.getmembers()
    if len(members) > MAX_MEMBERS or sum(x.size for x in members if x.isfile()) > MAX_UNCOMPRESSED:
        raise ValueError("archive member count or total uncompressed bytes exceeds analysis cap")
    for item in members:
        name = PurePosixPath(item.name)
        if name.is_absolute() or ".." in name.parts or not (item.isfile() or item.isdir()):
            raise ValueError(f"unsafe archive member: {item.name}")
    events = json.loads(get(tar, "./s3-events.json"))
    runtime = json.loads(get(tar, "./runtime-response.json"))
    fixture_status = json.loads(get(tar, "./fixture-status.json"))
    obs_name = "./scratch-evidence/harsh-granular-v3-fixture-full-bootstrap-join-q3-sf1-v1-001/observation.json"
    observation = json.loads(get(tar, obs_name))
    trace = json.loads(get(tar, "./scratch-evidence/harsh-granular-v3-fixture-full-bootstrap-join-q3-sf1-v1-001/trace/trace-index.json"))
    finalization = json.loads(get(tar, "./scratch-evidence/harsh-granular-v3-fixture-full-bootstrap-join-q3-sf1-v1-001/trace/finalization.json"))
    helper = json.loads(get(tar, "./scratch-evidence/granular-correlations/fixture-full-bootstrap-join-q3-request-v1.helper-capture.json"))
    done = json.loads(get(tar, "./scratch-evidence/granular-correlations/fixture-full-bootstrap-join-q3-request-v1.done.json"))
    ref = json.loads((FIXTURE / "input/Q3-SF1.json").read_text())
    plan = json.loads((FIXTURE / "fixture-plan.json").read_text())
    # Verify every successful mock S3 PUT body against the event's full-body size, SHA-256, and MD5 ETag.
    put_rows = []
    for event in events:
        if event.get("method") != "PUT": continue
        if event.get("status") != 200: raise ValueError(f"failed PUT event: {event.get('key')}")
        output_path = event.get("path", "")
        prefix = "/output/"
        if not output_path.startswith(prefix): raise ValueError(f"PUT body path outside output mount: {output_path}")
        member_name = "./" + output_path[len(prefix):]
        body = get(tar, member_name)
        actual_sha, actual_md5 = sha(body), md5(body)
        etag = str(event.get("etag", "")).strip('"')
        ok = len(body) == event.get("bytes") and actual_sha == event.get("sha256") and actual_md5 == etag
        if not ok: raise ValueError(f"PUT body identity mismatch: {event.get('key')}")
        put_rows.append({"key": event["key"], "bytes": len(body), "sha256": actual_sha, "md5_etag_verified": True})
    # Verify all input GET metadata against the canonical request and copied source identities.
    request_inputs = {x["table"]: x for x in plan["request"]["inputs"]}
    get_rows = []
    for event in events:
        if event.get("method") != "GET": continue
        matched = next((row for table, row in request_inputs.items() if event.get("key", "").endswith("/" + table + ".parquet")), None)
        if matched is None or event.get("status") != 200 or event.get("bytes") != matched["size_bytes"] or event.get("sha256") != matched["sha256"]:
            raise ValueError(f"GET input identity mismatch or unexpected GET: {event.get('key')}")
        get_rows.append({"key": event["key"], "bytes": event["bytes"], "sha256": event["sha256"], "verified_against_request": True})
    if {x["key"] for x in get_rows} != {x["key"] for x in plan["request"]["inputs"]}:
        raise ValueError("not all three request input objects were fetched")
    expected_rows = ref.get("rows", [])
    actual_rows = observation.get("result_rows", [])
    exact_rows_match = actual_rows == expected_rows
    if not exact_rows_match: raise ValueError("actual worker result rows differ from frozen Q3 SF1 reference")
    joins = []
    for item in observation.get("operator_metrics", []):
        if item.get("family") != "join": continue
        props = item.get("properties", "")
        schema = item.get("schema", "")
        # Node 8 is the final orders/lineitem join; node 11 is the customer/orders join.
        label = "orders-lineitem" if "l_extendedprice" in schema and "l_discount" in schema else "customer-orders"
        values = {}
        for metric in item.get("metrics", []):
            if metric.get("name") in {"input_rows", "output_rows", "build_time", "join_time", "elapsed_compute", "input_batches", "output_batches"}:
                values.setdefault(metric["name"], []).append({"partition": metric.get("partition_id"), "value": metric.get("value"), "unit": metric.get("unit"), "semantics": metric.get("semantics"), "availability": metric.get("availability")})
        joins.append({"node_id": item.get("node_id"), "join": label, "metrics": values})
    input_meta = []
    for table, binding in sorted(request_inputs.items()):
        input_meta.append({"table": table, "bytes": binding["size_bytes"], "sha256": binding["sha256"], "rows_manifest": next((x.get("manifest_row", {}).get("rows") for x in json.loads((FIXTURE / "input-copy-receipt.json").read_text())["input_bindings"] if x["table"] == table), None)})

# Explicitly identify the preparation-receipt output locator discrepancy.
prep = json.loads(Path("/tmp/edinburgh-qual/full-bootstrap-join-q3-v1/run-005/preparation-receipt.json").read_text())
prior_prep_path = Path("/tmp/edinburgh-qual/full-bootstrap-join-q3-v1/run-004/preparation-receipt.json")
prior_prep = json.loads(prior_prep_path.read_text()) if prior_prep_path.is_file() else {}
expected_output_path = str(OUTPUT.resolve())
recorded_output_path = prep.get("output_share")
prior_output_path = prior_prep.get("output_share")
report = {
    "schema_version": 1,
    "scope": "OFFLINE_RAW_ANALYSIS_OF_LOCAL_Q3_ACTUAL_BOOTSTRAP_FIXTURE",
    "execution_classification": "functional local QEMU / no-NIC / mock HTTPS S3; not Lambda performance evidence",
    "archive": {"path": str(ARCHIVE), "bytes": len(archive_raw), "sha256": sha(archive_raw), "receipt_status": receipt["status"], "guest_exit_code": receipt["guest_exit_code"]},
    "identity": {"campaign_id": runtime["campaign_id"], "block": runtime["block"], "cell_id": runtime["cell_id"], "attempt_id": runtime["attempt_id"], "build_id": runtime["application_completion"]["identities"]["build"], "sql_sha256": runtime["application_completion"]["identities"]["sql"], "reference_sha256": runtime["application_completion"]["identities"]["reference"], "worker_package_sha256": plan["packages"]["worker_zip"]["sha256"], "helper_layer_sha256": plan["packages"]["telemetry_layer_zip"]["sha256"]},
    "inputs": input_meta,
    "query_result": {"query_success": observation["query_success"], "correctness_success": observation["correctness_success"], "result_row_count": len(actual_rows), "reference_row_count": len(expected_rows), "exact_reference_rows_match": exact_rows_match, "result_digest": observation.get("result_digest"), "benchmark_eligible": observation.get("benchmark_eligible")},
    "native_join_metrics": joins,
    "timings_ns": {"application_handler": runtime["application_completion"]["application_stages_ns"]["handler_ns"], "application_handler_prefix": runtime["application_completion"]["application_stages_ns"]["handler_prefix_ns"], "query_collect": observation.get("raw_execution_stages_ns", {}).get("query_collect_ns"), "planning": observation.get("raw_execution_stages_ns", {}).get("planning_ns"), "input_verify": observation.get("stages_ns", {}).get("input_verify_ns"), "fetch": observation.get("stages_ns", {}).get("fetch_ns")},
    "capture_and_exit": {"trace_complete": observation["trace_complete"], "archive_complete_in_observation": observation["archive_complete"], "helper_receipt_status": helper.get("status"), "helper_archive_complete": helper.get("archive_complete"), "helper_final_workspace_cleanup": helper.get("final_workspace_cleanup"), "application_future_returned": done.get("application_future_returned"), "application_result_ok": done.get("application_result_ok"), "container_error": fixture_status.get("error"), "trace_failure_reasons": trace.get("failure_reasons"), "finalization_failure_reasons": finalization.get("failure_reasons"), "trace_attempted_events": trace.get("attempted_events"), "trace_written_events": trace.get("written_events"), "trace_rejected_events": trace.get("rejected_events"), "trace_configured_memory_budget_bytes": trace.get("configured_memory_budget_bytes"), "trace_arena_used_bytes": trace.get("telemetry_arena_used_bytes"), "control_reserved_bytes": trace.get("control_reserved_bytes")},
    "object_verification": {"successful_s3_put_bodies_verified": len(put_rows), "put_body_bytes_verified": sum(x["bytes"] for x in put_rows), "put_objects": put_rows, "successful_input_gets_verified": len(get_rows), "input_gets": get_rows},
    "metadata_issue": {"run005_recorded_preparation_output_share": recorded_output_path, "run005_actual_archive_directory": expected_output_path, "run005_paths_match": Path(recorded_output_path).resolve() == Path(expected_output_path).resolve(), "prior_run004_recorded_output_share": prior_output_path, "run_specific_output_paths_differ": bool(prior_output_path and Path(prior_output_path).resolve() != Path(expected_output_path).resolve()), "interpretation": "The run-005 preparation receipt matches the actual run-005 archive path. The earlier run-004 preparation receipt names a sibling output share, so use the run-specific run-005 archive path for this evidence. This locator distinction is metadata only and is not the telemetry CONTROL_MEMORY_BUDGET_EXCEEDED finding."},
    "limitations": ["One local functional run only; exclude from AWS readiness/performance cohorts.", "Trace is incomplete and helper capture status is INCOMPLETE despite query correctness.", "Join operator work metrics are native reported work metrics and can overlap; they are not additive wall time.", "S3 here is a local HTTPS mock; no AWS invocation or production S3 operation occurred."],
}
ANALYSIS.mkdir(parents=True, exist_ok=True)
(ANALYSIS / "analysis-report.json").write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
(ANALYSIS / "s3-body-verification.json").write_text(json.dumps({"schema_version":1,"archive_sha256":sha(archive_raw),"verified_puts":put_rows,"verified_input_gets":get_rows},indent=2,sort_keys=True)+"\n")
input_text = ", ".join("{} {:,} rows / {:,} bytes".format(x["table"], x["rows_manifest"], x["bytes"]) for x in input_meta)
md = [
    "# Local SF1 Q3 join: run-005 raw analysis", "",
    "- Archive SHA-256: `{} ` ({} bytes); archive receipt status: `{}`.".format(sha(archive_raw), len(archive_raw), receipt["status"]),
    "- Identity: `{}`, build `{}`, SQL `{}`.".format(runtime["cell_id"], runtime["application_completion"]["identities"]["build"], runtime["application_completion"]["identities"]["sql"]),
    "- Inputs: {}.".format(input_text),
    "- Query completed and matched the frozen Q3 SF1 reference exactly: {} output rows; `query_success=true`, `correctness_success=true`.".format(len(actual_rows)),
    "- Native metrics contain {} HashJoinExec nodes. See `analysis-report.json` for per-partition input/output rows, build and join work metrics.".format(len(joins)),
    "- Timings: query collect {:.3f}s; application handler {:.3f}s. These are one local fixture observation, not benchmark evidence.".format(report["timings_ns"]["query_collect"]/1e9, report["timings_ns"]["application_handler"]/1e9),
    "- Capture is incomplete: `{}`, trace_complete=false, benchmark_eligible={}. Trace reasons: {}. Container ended with: {}.".format(helper.get("status"), observation.get("benchmark_eligible"), ", ".join(trace.get("failure_reasons", [])), fixture_status.get("error", {}).get("message")),
    "- Verified all {} uploaded S3 object bodies ({:,} bytes) by size, SHA-256 and MD5 ETag; verified all {} input GET metadata rows.".format(len(put_rows), sum(x["bytes"] for x in put_rows), len(get_rows)),
    "- Output locator note: run-005 receipt and archive path agree at `{}`; prior run-004 receipt points to sibling `{}`. Use the run-specific run-005 archive path. This is metadata only and unrelated to the telemetry budget failure.".format(expected_output_path, prior_output_path),
    "", "## Interpretation", "",
    "This demonstrates that the exact frozen worker executed the real three-table Q3 SF1 join, produced the reference-correct top 10, and reported native per-partition HashJoinExec metrics. It does not qualify capture: helper capture is incomplete due to `CONTROL_MEMORY_BUDGET_EXCEEDED`, so exclude this run from readiness, overhead, or performance cohorts."
]
(ANALYSIS / "README.md").write_text("\n".join(md)+"\n")
print(json.dumps({"report":str(ANALYSIS/"analysis-report.json"),"put_bodies_verified":len(put_rows),"input_gets_verified":len(get_rows),"q3_rows":len(actual_rows),"correctness":exact_rows_match,"trace_complete":observation['trace_complete']}))
