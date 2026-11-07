"""Read-only calibration target projection from current controller semantics."""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "python"))
import campaign
import controller
from deployment_generation import load_generation_index


def analyze() -> dict:
    config = campaign.configuration(ROOT)
    order_path = ROOT / "evidence/orders/calibration.json"
    order_raw = order_path.read_bytes()
    order = json.loads(order_raw)
    ledger_path = controller.ledger_path(ROOT, "calibration")
    before = hashlib.sha256(ledger_path.read_bytes()).hexdigest()
    records = controller.read_records(ledger_path)

    worker = controller.build_artifact_path(ROOT, "worker_package_path", "worker.zip")
    layer = (None if controller.platform_capture_mode(config) in
             ("cloudwatch_only", "telemetry_api_internal") else
             controller.build_artifact_path(ROOT, "telemetry_layer_path", "telemetry-layer.zip"))
    generation, bridge = controller.resolve_operation_generation(
        ROOT, config, worker, layer, purpose="calibration")
    generation_index = load_generation_index(generation, config)
    cohort = controller.deployment_generation_cohort(
        ROOT, config, "calibration", order, records, require_restart_review=True,
        generation_override=generation, generation_bridge=bridge)
    current_ids = cohort["current_attempt_ids"]
    states = {
        cell["cell_id"]: controller.CellState(
            config["blocks"]["calibration"],
            [row for row in records if row.get("cell_id") == cell["cell_id"]],
            current_ids, cell_id=cell["cell_id"])
        for cell in order
    }
    after = hashlib.sha256(ledger_path.read_bytes()).hexdigest()
    if before != after:
        raise RuntimeError("CALIBRATION_LEDGER_CHANGED_DURING_READ")

    attempt_outcomes = {row.get("attempt_id"): row for row in records
                        if row.get("record_type") in ("OUTCOME", "RESOLUTION")}
    dispatch_by_id = {row.get("attempt_id"): row for row in records
                      if row.get("record_type") == "DISPATCH"}
    unresolved = sorted(set(dispatch_by_id) - set(attempt_outcomes))
    details = []
    for cell in order:
        state = states[cell["cell_id"]]
        needed = (max(0, state.definition["conditioning"] - state.conditioned) +
                  max(0, state.definition["retained"] - state.retained))
        cap = state.definition["cap"]
        slots = max(0, cap - len(state.dispatches))
        eligible_settled = sum(
            attempt_id in current_ids and dispatch_by_id.get(attempt_id, {}).get("cell_id") == cell["cell_id"]
            for attempt_id in attempt_outcomes)
        details.append({
            "cell_id": cell["cell_id"],
            "complete": state.complete,
            "conditioning_successes": state.conditioned,
            "retained_successes": state.retained,
            "retained_target": state.definition["retained"],
            "eligible_current_generation_settled": eligible_settled,
            "charged_dispatches": len(state.dispatches),
            "effective_cell_cap": cap,
            "remaining_dispatch_slots": slots,
            "minimum_additional_successes_if_all_future_runs_match_current_generation_and_continue_process": needed,
            "cap_can_cover_that_minimum": slots >= needed,
            "pending_attempt_ids": state.pending,
        })

    generation_identity = {
        "source_freeze_sha256": generation.source_freeze_sha256,
        "build_manifest_sha256": generation.build_manifest_sha256,
        "worker_package_sha256": generation.worker_package_sha256,
        "telemetry_layer_sha256": generation.telemetry_layer_sha256,
        "function_prefix": generation.function_prefix,
    }
    index_raw = (generation.directory / "index.json").read_bytes()
    return {
        "schema": "calibration-target-estimate-v1",
        "status": "READ_ONLY_LOCAL_PROJECTION",
        "campaign_id": config["campaign_id"],
        "block": "calibration",
        "config_ref": {"path": "config/campaign.json", "sha256": config["_config_sha256"]},
        "order_ref": {"path": "evidence/orders/calibration.json",
                       "bytes": len(order_raw), "sha256": hashlib.sha256(order_raw).hexdigest()},
        "ledger_ref": {"path": str(ledger_path.relative_to(ROOT)),
                       "records": len(records), "sha256": before},
        "generation_identity": generation_identity,
        "generation_index_ref": {
            "path": str((generation.directory / "index.json").relative_to(ROOT)),
            "bytes": len(index_raw), "sha256": hashlib.sha256(index_raw).hexdigest()},
        "runtime99_bridge_active": bool(bridge),
        "target_per_cell": {
            "conditioning": config["blocks"]["calibration"]["conditioning"],
            "retained": config["blocks"]["calibration"]["retained"],
            "target_retained_cells": config["blocks"]["calibration"]["cells"],
        },
        "ledger_counts": {
            "dispatches": len(dispatch_by_id),
            "settled": len(attempt_outcomes),
            "unresolved": unresolved,
        },
        "summary": {
            "cells": len(details),
            "current_generation_complete_cells": sum(row["complete"] for row in details),
            "current_generation_incomplete_cells": sum(not row["complete"] for row in details),
            "minimum_additional_successes_if_future_runs_match_current_generation_and_continue_process":
                sum(row["minimum_additional_successes_if_all_future_runs_match_current_generation_and_continue_process"]
                    for row in details if not row["complete"]),
            "incomplete_cells_where_remaining_cap_is_below_that_minimum":
                sum(not row["cap_can_cover_that_minimum"] for row in details if not row["complete"]),
        },
        "cells": details,
        "scope_limits": [
            "Projection uses controller CellState and deployment_generation_cohort eligibility.",
            "Success-count estimate assumes each future call matches the active generation and preserves the current process; it is not a dispatch plan.",
            "Pending attempts remain charged and their eventual eligibility is unknown until settled.",
            "No budget ceiling is treated as a completion target.",
        ],
    }


if __name__ == "__main__":
    print(json.dumps(analyze(), sort_keys=True, separators=(",", ":")))
