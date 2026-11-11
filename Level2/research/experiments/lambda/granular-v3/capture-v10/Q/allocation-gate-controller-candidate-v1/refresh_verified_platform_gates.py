"""Reissue source-bound platform receipts from verified, terminal archived outputs."""

import argparse
from collections import Counter
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "python"))

from actions import campaign_lock, digest, run_action
from archive import verify_sources
from campaign import configuration, gate_path, mark_gate, require_gate
from controller import (block_ledger_binding, calibration_epoch_view, cell_terminal_states,
                        deployment_generation_cohort, read_records, validate_fault_outcome)

BLOCKS = ("readiness", "calibration", "faults")
BASELINE = Path(__file__).with_name("platform-revalidation-baseline-v1.json")
FAULT_BASELINE = Path(__file__).with_name("qualification-gate-refresh-baseline.json")
TERMINAL_BASELINE = Path(__file__).with_name("stress-calibration-terminal-revalidation-v1.json")
READINESS_BASELINE = Path(__file__).with_name("readiness-capture-revalidation-v1.json")
CAPTURE_COMMANDS = {"readiness-capture": "readiness", "fault-capture": "faults", "stress-capture": "stress",
                    "calibration-capture": "calibration"}


def gate_preserves_historical_receipt(root, gate, historical_ref):
    if (gate["receipt_path"] == historical_ref["path"]
            and gate["receipt_sha256"] == historical_ref["sha256"]):
        return True
    current = root / gate["receipt_path"]
    if (current.resolve() != current or not current.is_relative_to(root / "evidence/actions")
            or not current.is_file() or digest(current) != gate["receipt_sha256"]):
        return False
    receipt = json.loads(current.read_text())
    return (receipt.get("status") == "SUCCEEDED" and not receipt.get("sealed_receipt")
            and receipt.get("result", {}).get("historical_receipt_ref") == historical_ref)


def verify_archived_platform(root, config, block, recorded):
    gate_name = "platform-" + block
    gate = json.loads(gate_path(root, gate_name).read_text())
    terminal_ref = recorded["historical_receipt_ref"]
    if not gate_preserves_historical_receipt(root, gate, terminal_ref):
        raise ValueError("Historical platform receipt changed: " + block)
    terminal = root / terminal_ref["path"]
    if not terminal.resolve().is_relative_to(root) or digest(terminal) != terminal_ref["sha256"]:
        raise ValueError("Historical platform receipt bytes changed: " + block)
    receipt = json.loads(terminal.read_text())
    if receipt["status"] != "SUCCEEDED" or receipt.get("sealed_receipt"):
        raise ValueError("Historical platform action was not successful: " + block)
    if gate["config_sha256"] != digest(root / "config/campaign.json"):
        raise ValueError("Historical platform configuration changed: " + block)
    binding = block_ledger_binding(root, config, block)
    result = receipt["result"]
    if (binding["terminal_full_block"] is not True or gate["ledger_binding"] != binding
            or result["ledger_binding"] != binding or result["platform_gate_eligible"] is not True
            or result["block"] != block):
        raise ValueError("Terminal platform binding changed: " + block)
    outputs = []
    for reference in receipt["outputs"]:
        path = root / reference["path"]
        if (path.resolve() != path or not path.is_relative_to(root / "evidence/platform" / block)
                or not path.is_file() or path.stat().st_size != reference["bytes"]
                or digest(path) != reference["sha256"]):
            raise ValueError("Historical platform output changed: " + reference["path"])
        outputs.append(path)
    if not outputs:
        raise ValueError("Historical platform outputs missing: " + block)
    return {"block": block, "ledger_binding": binding, "platform_gate_eligible": True,
            "historical_receipt_ref": terminal_ref, "artifact_paths": outputs}


def verify_fault_capture(root, config):
    baseline = json.loads(FAULT_BASELINE.read_text())["gates"]["faults"]["historical_terminal_ref"]
    gate = json.loads(gate_path(root, "faults").read_text())
    terminal = root / baseline["path"]
    if (not gate_preserves_historical_receipt(root, gate, baseline)
            or digest(terminal) != baseline["sha256"]
            or gate["config_sha256"] != digest(root / "config/campaign.json")):
        raise ValueError("Historical fault capture receipt changed")
    receipt = json.loads(terminal.read_text())
    binding = block_ledger_binding(root, config, "faults")
    ledger = root / binding["ledger_path"]
    if (receipt["status"] != "SUCCEEDED" or receipt.get("sealed_receipt")
            or binding["terminal_full_block"] is not True
            or receipt["outputs"] != [{"path": binding["ledger_path"], "bytes": ledger.stat().st_size,
                                       "sha256": binding["ledger_sha256"]}]):
        raise ValueError("Historical fault capture ledger binding changed")
    rows = read_records(ledger)
    dispatches = {row["attempt_id"]: row for row in rows if row["record_type"] == "DISPATCH"}
    outcomes = {row["attempt_id"]: row for row in rows if row["record_type"] == "OUTCOME"}
    order = json.loads((root / binding["order_path"]).read_text())
    cases = {row["cell_id"]: row["fault_case"] for row in order}
    if len(rows) != 32 or len(dispatches) != 16 or dispatches.keys() != outcomes.keys():
        raise ValueError("Fault attempt coverage changed")
    for attempt, outcome in outcomes.items():
        dispatch = dispatches[attempt]
        request = root / dispatch["request_path"]
        case = cases[outcome["cell_id"]]
        if (not request.resolve().is_relative_to(root / "evidence/attempts/faults")
                or digest(request) != dispatch["request_sha256"]
                or json.loads(request.read_text())["fault_case"] != case
                or outcome["cell_id"] != dispatch["cell_id"]
                or outcome["qualification"]["benchmark_eligible"] is not False):
            raise ValueError("Fault request identity or eligibility changed: " + attempt)
        check = validate_fault_outcome(case, outcome["observation"])
        if check != outcome["fault_validation"] or check["passed"] is not True:
            raise ValueError("Fault validation did not reproduce: " + attempt)
    return {**receipt["result"], "ledger_binding": binding,
            "historical_receipt_ref": baseline, "artifact_paths": [ledger]}


def verify_terminal_capture(root, config, block, recorded):
    reference = recorded["terminal_receipt_ref"]
    gate = json.loads(gate_path(root, block).read_text())
    terminal = root / reference["path"]
    if (not gate_preserves_historical_receipt(root, gate, reference)
            or terminal.resolve() != terminal or not terminal.is_relative_to(root / "evidence/actions")
            or digest(terminal) != reference["sha256"]
            or gate["config_sha256"] != digest(root / "config/campaign.json")):
        raise ValueError("Historical capture receipt changed: " + block)
    receipt = json.loads(terminal.read_text())
    binding = block_ledger_binding(root, config, block)
    ledger = root / binding["ledger_path"]
    ledger_ref = {"path": binding["ledger_path"], "sha256": binding["ledger_sha256"],
                  "bytes": ledger.stat().st_size}
    if (receipt["status"] != "SUCCEEDED" or receipt.get("sealed_receipt")
            or receipt["result"]["state"] != "CAPTURE_COMPLETE"
            or binding["terminal_full_block"] is not True
            or binding != recorded["terminal_binding"] or receipt["outputs"] != [ledger_ref]):
        raise ValueError("Historical terminal capture binding changed: " + block)
    order = json.loads((root / binding["order_path"]).read_text())
    records = read_records(ledger)
    cohort = deployment_generation_cohort(root, config, block, order, records, require_restart_review=True)
    epoch = calibration_epoch_view(root, config, block, order, records)
    states = cell_terminal_states(config["blocks"][block], order, records, cohort["current_attempt_ids"], epoch)
    statuses = Counter(row["terminal_status"] for row in states.values())
    complete = statuses["COMPLETE"] + statuses["COMPLETE_CARRIED_ORIGINAL_PROOF"]
    exhausted = {cell: row["feasibility_status"] for cell, row in states.items()
                 if row["terminal_status"] == "CAP_EXHAUSTED"}
    if (complete != receipt["result"]["completed_cells"] or complete != recorded["completed"]
            or len(exhausted) != receipt["result"]["exhausted_cells"]
            or exhausted != recorded["exhausted_cells"]):
        raise ValueError("Terminal cell accounting changed: " + block)
    if block == "readiness" and (
        complete != config["blocks"][block]["cells"] or exhausted
        or receipt["result"].get("archive_audit_closure") != {"state": "CLOSED"}
    ):
        raise ValueError("Readiness requires every cell complete and a closed archive audit")
    if block == "stress" and "UNKNOWN" in exhausted.values():
        raise ValueError("Unknown exhausted stress cells require separate review")
    return {**receipt["result"], "ledger_binding": binding, "exhausted_cell_feasibility": exhausted,
            "historical_receipt_ref": reference, "artifact_paths": [ledger]}


def run(blocks, apply):
    baseline = json.loads(BASELINE.read_text())["blocks"]
    config = configuration(ROOT)
    terminal = json.loads(TERMINAL_BASELINE.read_text())["blocks"]
    proofs = {}
    for operation in blocks:
        block = CAPTURE_COMMANDS.get(operation)
        if block == "faults":
            proofs[block] = (verify_fault_capture(ROOT, config), FAULT_BASELINE)
        elif block == "readiness":
            recorded = json.loads(READINESS_BASELINE.read_text())["blocks"][block]
            proofs[block] = (verify_terminal_capture(ROOT, config, block, recorded), READINESS_BASELINE)
        elif block is not None:
            proofs[block] = (verify_terminal_capture(ROOT, config, block, terminal[block]), TERMINAL_BASELINE)
        else:
            proofs["platform-" + operation] = (
                verify_archived_platform(ROOT, config, operation, baseline[operation]), BASELINE)
    if apply:
        require_gate(ROOT, "freeze-source")
        require_gate(ROOT, "build")
        verify_sources(ROOT)
        for gate_name, (proof, baseline_path) in proofs.items():
            binding = proof["ledger_binding"]
            inputs = [
                Path(__file__), baseline_path, ROOT / "config/campaign.json",
                ROOT / "evidence/source/freeze.json", ROOT / "evidence/build/manifest.json",
                ROOT / binding["ledger_path"], ROOT / binding["order_path"],
                ROOT / proof["historical_receipt_ref"]["path"],
            ]
            receipt = run_action(ROOT, gate_name, sys.argv,
                                 lambda directory: proof, inputs=inputs,
                                 why="Revalidate archived outputs against the current terminal block.")
            mark_gate(ROOT, gate_name, receipt)
            require_gate(ROOT, gate_name)
    return {"status": "REFRESHED" if apply else "VERIFIED_WITHOUT_WRITES", "blocks": list(proofs)}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("blocks", nargs="+", choices=(*BLOCKS, *CAPTURE_COMMANDS))
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    if args.apply:
        with campaign_lock(ROOT):
            result = run(args.blocks, True)
    else:
        result = run(args.blocks, False)
    print(json.dumps(result))


if __name__ == "__main__":
    main()
