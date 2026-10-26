#!/usr/bin/env python3
"""Bind the unchanged readiness ledger prefix to a deployed new generation.

Run after deployment and normal deploy-gate validation but before any readiness
continuation. This never dispatches or invokes. It writes only a review receipt
and action evidence; it will refuse any ledger change since plan preparation.
"""
from __future__ import annotations
import hashlib, json, os, sys
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
PLAN_PATH = HERE / "next-generation-plan.json"
PREP_PATH = HERE / "plan-preparation-receipt.json"
EXPECTED_STOP_SHA256 = "05952a787ddab1725009b7151061d1daa1e18d3c41f631e8cf1cd362d333cb33"
EXPECTED_PRIOR_RESUME_SHA256 = "54a1cccf4a7111340e5842490bb95cbd0c6bf4c2a8e08ff6609f830bf9b4acaa"
REVIEW_PATH = ROOT / "evidence/reviews/deployment-generation-restarts/readiness.json"


def sha_bytes(data): return hashlib.sha256(data).hexdigest()
def sha_file(path): return sha_bytes(Path(path).read_bytes())

def main():
    sys.path.insert(0, str(ROOT / "python"))
    from actions import run_action
    from campaign import campaign_lock, configuration, launch_preconditions, require_gate
    from controller import (build_artifact_path, deployment_generation_cohort,
                            ledger_path, platform_capture_mode, read_records)
    from deployment_generation import generation_index_path, load_generation_index, resolve_generation
    from budget_policy import approved_cell_caps

    plan = json.loads(PLAN_PATH.read_text()); prep = json.loads(PREP_PATH.read_text())
    if (sha_file(PLAN_PATH) != prep.get("plan_sha256")
            or prep.get("status") != "PREPARATION_COMPLETE_NO_AWS"
            or plan.get("status") != "PREPARED_LOCAL_ONLY_NOT_DEPLOYED"):
        raise RuntimeError("NEXT_GENERATION_PLAN_HASH_MISMATCH")
    config = configuration(ROOT); launch_preconditions(ROOT); require_gate(ROOT, "deploy")
    if (sha_file(ROOT / "evidence/control/stop-request.json") != EXPECTED_STOP_SHA256
            or sha_file(ROOT / "evidence/control/stop-resumed.json") != EXPECTED_PRIOR_RESUME_SHA256):
        raise RuntimeError("ORIGINAL_STOP_OR_PRIOR_F3_RESUME_CHANGED")
    package = build_artifact_path(ROOT, "worker_package_path", "worker.zip")
    layer = None if platform_capture_mode(config) in ("cloudwatch_only", "telemetry_api_internal") else build_artifact_path(ROOT, "telemetry_layer_path", "telemetry-layer.zip")
    generation = resolve_generation(ROOT, config, package, layer)
    planned = plan.get("generation", {})
    if (generation.source_freeze_sha256, generation.build_manifest_sha256,
        generation.worker_package_sha256, generation.telemetry_layer_sha256,
        generation.function_prefix) != (planned.get("source_freeze_sha256"),
            planned.get("build_manifest_sha256"), planned.get("worker_package_sha256"),
            planned.get("telemetry_layer_sha256"), planned.get("function_prefix")):
        raise RuntimeError("GENERATION_DIFFERS_FROM_PREPARED_PLAN")
    index_path = generation_index_path(generation)
    index = load_generation_index(generation, config)
    if index.get("invoked") is not False:
        raise RuntimeError("GENERATION_ALREADY_INVOKED")
    from controller import ledger_path as get_ledger_path
    ledger = get_ledger_path(ROOT, "readiness")
    raw = ledger.read_bytes()
    planned_prefix = plan.get("readiness_history", {})
    if (len(raw), sha_bytes(raw)) != (planned_prefix.get("prefix_bytes"), planned_prefix.get("prefix_sha256")):
        raise RuntimeError("READINESS_LEDGER_CHANGED_SINCE_PLAN_REVIEW")
    if not raw.endswith(b"\n"):
        raise RuntimeError("READINESS_LEDGER_TORN")
    lines = raw.splitlines(keepends=True)
    rows = [json.loads(line) for line in lines]
    dispatches = {row["attempt_id"]: row for row in rows if row.get("record_type") == "DISPATCH"}
    outcomes = {row["attempt_id"]: row for row in rows if row.get("record_type") in ("OUTCOME", "RESOLUTION")}
    if set(dispatches) != set(outcomes):
        raise RuntimeError("UNPAIRED_READINESS_ATTEMPT")
    approved_overrides = dict(approved_cell_caps(ROOT, config))
    expected_overrides = {"Q3-sf2-m10240-n1": 6,
                          "Q6-sf2-m10240-n1": 4,
                          "Q1-sf5-m10240-n1": 4}
    if approved_overrides != expected_overrides:
        raise RuntimeError("APPROVED_READINESS_CELL_CAPS_CHANGED")
    default_cap = config["blocks"]["readiness"]["cap"]
    counts = {}
    for row in dispatches.values():
        cell = row.get("cell_id")
        if not isinstance(cell, str) or not cell:
            raise RuntimeError("READINESS_CELL_ID_MISSING")
        counts[cell] = counts.get(cell, 0) + 1
    effective_caps = {cell: approved_overrides.get(cell, default_cap) for cell in counts}
    for cell, count in counts.items():
        if count > effective_caps[cell]:
            raise RuntimeError("READINESS_LIFETIME_CAP_EXCEEDED:" + cell)
    e760_rows = [row for row in dispatches.values() if row.get("attempt_id", "").startswith("e760")]
    if len(e760_rows) != 1 or e760_rows[0].get("cell_id") != "Q6-sf5-m10240-n2":
        raise RuntimeError("E760_NOT_BOUND_TO_EXPECTED_READINESS_CELL")
    if any(not row.get("deployment_identity") for row in dispatches.values()):
        raise RuntimeError("HISTORICAL_DEPLOYMENT_IDENTITY_MISSING")
    line_hash = {(row["record_type"], row["attempt_id"]): sha_bytes(line)
                 for line in lines for row in [json.loads(line)]
                 if row.get("record_type") in ("DISPATCH", "OUTCOME", "RESOLUTION")}
    reviewed = []
    for attempt_id, outcome in outcomes.items():
        reviewed.append({"attempt_id": attempt_id,
                         "dispatch_line_sha256": line_hash[("DISPATCH", attempt_id)],
                         "outcome_line_sha256": line_hash[(outcome["record_type"], attempt_id)],
                         "record_type": outcome["record_type"],
                         "prior_deployment_identity": dispatches[attempt_id]["deployment_identity"]})
    review = {
        "schema_version": 1,
        "status": "ENGINEERING_REVIEWED_RESTART_APPROVED",
        "decision": "CONTINUE_WITH_CURRENT_DEPLOYMENT_GENERATION",
        "block": "readiness",
        "reviewed_by": "Root engineering review; verify and authorize before running this recipe",
        "reviewed_utc": datetime.now(timezone.utc).isoformat(),
        "rationale": "Bind each charged readiness dispatch to exactly one immutable terminal record and preserve the entire current ledger prefix. This review does not refund charges, change approved caps, admit the main campaign, or assert physical RSS qualification.",
        "current_generation": {"source_freeze_sha256": generation.source_freeze_sha256,
                               "build_manifest_sha256": generation.build_manifest_sha256,
                               "worker_package_sha256": generation.worker_package_sha256,
                               "telemetry_layer_sha256": generation.telemetry_layer_sha256,
                               "function_prefix": generation.function_prefix},
        "deployment_index_sha256": sha_file(index_path),
        "baseline_ledger_prefix_bytes": len(raw),
        "baseline_ledger_prefix_sha256": sha_bytes(raw),
        "reviewed_historical_attempts": reviewed,
        "lifetime_counts": counts,
        "approved_cell_cap_overrides": approved_overrides,
        "default_cell_cap": default_cap,
        "effective_observed_cell_caps": effective_caps,
        "e760_cell_id": e760_rows[0]["cell_id"],
        "e760_cell_remaining": effective_caps[e760_rows[0]["cell_id"]] - counts[e760_rows[0]["cell_id"]],
        "attempt_caps_changed": False,
        "any_cell_exhausted": any(counts[cell] >= effective_caps[cell] for cell in counts),
    }
    with campaign_lock(ROOT):
        action = run_action(ROOT, "review-next-generation-readiness-history-prefix", sys.argv,
            lambda action_dir: write_review(action_dir, ledger, raw, review, config),
            inputs=[Path(__file__).resolve(), PLAN_PATH, PREP_PATH, ledger, index_path,
                    ROOT / "config/campaign.json", ROOT / "python/budget_policy.py",
                    ROOT / "python/readiness_cell_approval.json",
                    ROOT / "python/readiness_cell_cap_amendment.json",
                    ROOT / "evidence/control/stop-request.json",
                    ROOT / "evidence/control/stop-resumed.json"],
            why="Review and bind the unchanged readiness ledger prefix to the exact newly deployed generation before any readiness continuation. Preserve all charge counts and caps; no dispatch or invocation.")
    print(json.dumps({"action_id": action["action_id"], "status": action["status"],
                      "review_sha256": sha_file(REVIEW_PATH), "historical_attempts": len(reviewed),
                      "lifetime_counts": counts, "effective_caps": effective_caps, "invoked": False}, sort_keys=True))


def write_review(action_dir, ledger, raw, review, config):
    from controller import read_records, deployment_generation_cohort
    if ledger.read_bytes() != raw:
        raise RuntimeError("READINESS_LEDGER_CHANGED_DURING_REVIEW")
    if REVIEW_PATH.is_symlink():
        raise RuntimeError("READINESS_REVIEW_SYMLINK")
    history = REVIEW_PATH.parent / "history"
    if REVIEW_PATH.exists():
        previous = REVIEW_PATH.read_bytes()
        dest = history / (sha_bytes(previous) + ".json")
        history.mkdir(parents=True, exist_ok=True)
        if dest.exists() and dest.read_bytes() != previous:
            raise RuntimeError("READINESS_REVIEW_HISTORY_HASH_COLLISION")
        if not dest.exists(): dest.write_bytes(previous)
        (action_dir / "prior-readiness-review.json").write_bytes(previous)
    tmp = REVIEW_PATH.with_name(".readiness.next-generation.pending")
    if tmp.exists(): raise RuntimeError("READINESS_REVIEW_TEMP_EXISTS")
    tmp.write_text(json.dumps(review, indent=2, sort_keys=True) + "\n")
    os.replace(tmp, REVIEW_PATH)
    try:
        records = read_records(ledger)
        cohort = deployment_generation_cohort(ROOT, config, "readiness",
            json.loads((ROOT / "evidence/orders/readiness.json").read_text()), records,
            require_restart_review=True)
        if cohort["current_attempt_ids"] or len(cohort["historical_attempt_ids"]) != len(review["reviewed_historical_attempts"]):
            raise RuntimeError("GENERATION_HISTORY_COHORT_MISMATCH")
        if ledger.read_bytes() != raw:
            raise RuntimeError("READINESS_LEDGER_MUTATED")
    except BaseException:
        REVIEW_PATH.unlink(missing_ok=True)
        previous_path = history / (sha_bytes((action_dir / "prior-readiness-review.json").read_bytes()) + ".json") if (action_dir / "prior-readiness-review.json").exists() else None
        if previous_path and previous_path.exists(): REVIEW_PATH.write_bytes(previous_path.read_bytes())
        raise
    return {"status": "NEW_GENERATION_HISTORY_REVIEWED_CAPS_UNCHANGED",
            "historical_attempts": len(review["reviewed_historical_attempts"]),
            "lifetime_counts": review["lifetime_counts"], "invoked": False,
            "main_campaign_admitted": False}


if __name__ == "__main__": main()
