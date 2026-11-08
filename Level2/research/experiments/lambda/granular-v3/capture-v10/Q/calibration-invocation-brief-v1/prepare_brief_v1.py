import hashlib, json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ATTEMPT = "6867904d-a8cd-4d5f-b978-3d69b854713d"
CELL = "Q3-sf10-m1769-n1"
BASE = Path("evidence/attempts/calibration") / CELL / ATTEMPT
rows = [json.loads(line) for line in (ROOT / "evidence/raw/calibration.jsonl").open() if ATTEMPT in line]
dispatch = next(r for r in rows if r["record_type"] == "DISPATCH")
outcome = next(r for r in rows if r["record_type"] == "OUTCOME")
assert dispatch["cell_id"] == outcome["cell_id"] == CELL and outcome["cohort"] == "conditioning"
obs = outcome["observation"]
completion = obs["application_completion"]
join = json.loads((ROOT / BASE / "application-timing-join.json").read_text())
plan = json.loads((ROOT / BASE / "plan-comparison.json").read_text())
trace = json.loads((ROOT / BASE / "trace-audit.json").read_text())
assert join["audit"]["measurement_complete"] and trace["complete"] and trace["full_get_proof_complete"]
assert obs["physical_plan"] is None and obs["raw_execution_stages_ns"] is None
assert plan["status"] == "UNAVAILABLE" and plan["observed_operator_probe_status"] is None
def ref(rel):
    raw = (ROOT / rel).read_bytes()
    return {"path": rel.as_posix(), "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}
refs = [ref(Path("evidence/raw/calibration.jsonl")), ref(BASE / "request.json"), ref(BASE / "application-timing-join.json"), ref(BASE / "plan-comparison.json"), ref(BASE / "trace-audit.json"), ref(BASE / "trace-auditor-receipt.json"), ref(BASE / "artifact-index.json")]
brief = {
 "schema_version": 1, "label": "conditioning worked invocation; not a retained/qualification estimate",
 "attempt_id": ATTEMPT, "cell_id": CELL, "cohort": outcome["cohort"], "memory_mb": obs["actual_memory_mb"],
 "controller_round_trip_ns": outcome["controller_round_trip_ns"],
 "application_boundary": completion["boundary"], "clock": completion["clock"],
 "application_stages_ns": completion["application_stages_ns"],
 "application_stage_availability": completion["availability"],
 "outer_stage_model_ns": join["model_stages_ns"],
 "trace": {"integrity": trace["trace_integrity_status"], "full_get_proof_complete": trace["full_get_proof_complete"], "event_counts": trace["boundary_event_counts"], "inclusive_overlapping_duration_sums_ns": trace["inclusive_overlapping_duration_sums_ns"], "warning": trace["warning"]},
 "native_join_metrics": {"status": "UNAVAILABLE_IN_LOCAL_OBSERVATION", "elapsed_compute": "not reported in local row for this attempt", "build_time": "not reported", "probe_time": "not reported", "probe_side": "unavailable"},
 "plan": {"physical_plan": "null in local row", "plan_sha256": "null in local row", "comparison_status": plan["status"], "worker_nodes_status": plan["worker_nodes_status"], "observed_operator_probe_status": plan["observed_operator_probe_status"]},
 "interpretation": "elapsed_compute, if later supplied from native metrics, is an overlapping elapsed metric and is not OS CPU time. Trace duration sums are inclusive/overlapping; do not sum them as query wall time. Application handler_ns is direct application-future wall time. Controller round trip is a separate outer boundary.",
 "refs": refs
}
(ROOT / "Q/calibration-invocation-brief-v1/attempt-brief.json").write_text(json.dumps(brief, indent=2, sort_keys=True)+"\n")
lines = [f"# Worked calibration invocation: `{CELL}`", "", f"**Conditioning sample** (attempt `{ATTEMPT}`); not a retained or qualification estimate.", "", f"Memory: {obs['actual_memory_mb']} MB. Controller round trip: {outcome['controller_round_trip_ns']} ns.", "", f"Application boundary: `{completion['boundary']}`; clock: {completion['clock']}.", "", "Measured application stages (ns):"]
lines += [f"- `{k}`: {v} ({completion['availability'][k]})" for k,v in completion['application_stages_ns'].items()]
lines += ["", "Outer partition (ns), from the local application timing join:"]
lines += [f"- `{k}`: {v}" for k,v in join['model_stages_ns'].items()]
lines += ["", "Trace audit is COMPLETE with full GET proof. Its inclusive nested durations overlap and must not be summed as query wall time. Likewise `elapsed_compute` is an overlapping elapsed metric, not OS CPU time.", "", "**Join detail unavailable for this attempt:** physical plan and raw execution stages are null; plan comparison is UNAVAILABLE, worker nodes are unavailable, and no observed operator probe status or probe-side identity is present. The local evidence does not support native join build/probe or per-operator elapsed timings.", "", "Evidence files (local):"]
lines += [f"- `{x['path']}` (SHA-256 `{x['sha256']}`)" for x in refs]
(ROOT / "Q/calibration-invocation-brief-v1/attempt-brief.md").write_text("\n".join(lines)+"\n")
