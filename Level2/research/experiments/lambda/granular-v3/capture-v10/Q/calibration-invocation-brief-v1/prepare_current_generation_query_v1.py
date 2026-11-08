import hashlib, json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CELL, ATTEMPT = "Q3-sf2-m10240-n1", "3772403c-53a1-45b0-a022-eaa56a94a849"
ledger = ROOT / "evidence/raw/readiness.jsonl"
offset = 0
row_bytes = None
line_number = None
for number, raw in enumerate(ledger.open("rb"), 1):
    if ATTEMPT.encode() in raw:
        data = json.loads(raw)
        if data.get("record_type") == "OUTCOME":
            row_bytes, line_number = raw, number
            break
    offset += len(raw)
assert row_bytes is not None
row = json.loads(row_bytes)
obs = row["observation"]
assert row["cell_id"] == CELL and row["cohort"] == "readiness"
assert obs["query_success"] and obs["query_correct"] and obs["benchmark_eligible"]
dispatch = next(json.loads(raw) for raw in ledger.open("rb") if ATTEMPT.encode() in raw and json.loads(raw).get("record_type") == "DISPATCH")
identity = dispatch["deployment_identity"]
assert identity["function_name"].startswith("harsh-lambda-granular-v3-r10-g99a0fdc081f4-2731cf75-")
assert identity["package_sha256"] == "abb21034d154c6129e7dd73bfd63cc4e29f4f91759c0ac7245ac3daa375d1aad"
base = Path("evidence/attempts/readiness") / CELL / ATTEMPT
join = json.loads((ROOT / base / "application-timing-join.json").read_text())
plan = json.loads((ROOT / base / "plan-comparison.json").read_text())
trace = json.loads((ROOT / base / "trace-audit.json").read_text())
assert join["audit"]["measurement_complete"] and trace["complete"]
def ref(rel):
    raw = (ROOT / rel).read_bytes()
    return {"path": rel.as_posix(), "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}
refs = [ref(Path("evidence/attempts/readiness") / CELL / ATTEMPT / name) for name in ["request.json", "application-timing-join.json", "plan-comparison.json", "trace-audit.json", "artifact-index.json"]]
refs += [ref(Path("evidence/raw/readiness.jsonl"))]
stage = obs["stages_ns"]
join_metrics = []
for operator in obs.get("operator_metrics", []):
    if operator.get("family") != "join":
        continue
    selected = {m["name"]: {"value": m.get("value"), "unit": m.get("unit"), "semantics": m.get("semantics"), "availability": m.get("availability")} for m in operator.get("metrics", []) if m.get("name") in {"elapsed_compute", "join_time", "build_time", "build_input_rows", "input_rows", "output_rows", "build_mem_used"}}
    join_metrics.append({"node_id": operator.get("node_id"), "name": operator.get("name"), "partition_count": operator.get("partition_count"), "metrics": selected})
row_ref = {"path": "evidence/raw/readiness.jsonl", "line": line_number, "byte_offset": offset, "byte_length": len(row_bytes), "row_sha256": hashlib.sha256(row_bytes).hexdigest()}
brief = {
 "schema_version": 2, "label": "Q3-sf2-m10240-n1 query readiness worked invocation",
 "attempt_id": ATTEMPT, "cell_id": CELL, "cohort": row["cohort"], "benchmark_eligible": obs["benchmark_eligible"], "query_success": obs["query_success"], "query_correct": obs["query_correct"], "trace_complete": obs["trace_complete"], "archive_complete": obs["archive_complete"], "memory_mb": obs["actual_memory_mb"], "deployment_identity": identity,
 "source_outcome_row": row_ref,
 "application_boundary": obs["application_timing_contract"], "model_stages_ns": obs["model_stages_ns"], "selected_query_stages_ns": {k:stage[k] for k in ["planning_ns","query_collect_ns","fetch_ns","input_verify_ns","handler_ns"]},
 "native_join_metrics": join_metrics, "probe_side_identity": "not separately labelled in these native operator metrics", "plan": {"sha256": obs.get("plan_sha256"), "comparison_status": obs.get("plan_comparison",{}).get("status"), "worker_nodes_status": plan.get("worker_nodes_status"), "observed_operator_probe_status": plan.get("observed_operator_probe_status")},
 "trace": {"complete": trace["complete"], "inclusive_overlapping_duration_sums_ns": trace["inclusive_overlapping_duration_sums_ns"], "warning": trace["warning"], "full_get_proof_status": "not present in this trace-audit artifact"},
 "interpretation": "Query-mode sample. elapsed_compute and trace duration sums are inclusive/overlapping elapsed measures, not OS CPU time or additive query wall time. Direct outer application handler wall is reported separately; do not sum operator elapsed values as wall time.", "refs":refs
}
(ROOT / "Q/calibration-invocation-brief-v1/current-generation-query-brief.json").write_text(json.dumps(brief,indent=2,sort_keys=True)+"\n")
lines=[f"# Current-generation query readiness worked invocation: `{CELL}`","",f"Readiness attempt `{ATTEMPT}`; query success/correctness, trace and archive are recorded true; benchmark eligibility is recorded true.",f"Dispatch generation: `{identity['function_name']}`; package SHA-256 `{identity['package_sha256']}`.","",f"Memory: {obs['actual_memory_mb']} MB. Application timing boundary: `{obs['application_timing_contract']}`.","","Selected measured outer stages (ns):"]
lines += [f"- `{k}`: {v}" for k,v in brief["selected_query_stages_ns"].items()]
lines += ["",f"Trace audit complete: `{trace['complete']}`. {trace['warning']} Full GET proof status is not present in this trace-audit artifact.","","Native join operator metrics (node, value, unit, semantics):","```json",json.dumps(join_metrics,indent=2,sort_keys=True),"```","The metrics report `build_input_rows` and aggregate `input_rows`; this artifact does not separately label the probe-side identity. The measured `planning_ns` stage is available, but no separately named plan-build timer is present.","","`elapsed_compute`, `join_time`, `build_time`, and trace durations are elapsed measures that can overlap; they are not OS CPU time and must not be added to claim query wall time. Keep the direct outer handler wall boundary separate.","","Outcome row binding: `evidence/raw/readiness.jsonl`, line %d, byte offset %d, length %d, SHA-256 `%s`."%(line_number,offset,len(row_bytes),row_ref['row_sha256']),"","Evidence references:"]
lines += [f"- `{x['path']}` SHA-256 `{x['sha256']}`" for x in refs]
(ROOT / "Q/calibration-invocation-brief-v1/current-generation-query-brief.md").write_text("\n".join(lines)+"\n")
