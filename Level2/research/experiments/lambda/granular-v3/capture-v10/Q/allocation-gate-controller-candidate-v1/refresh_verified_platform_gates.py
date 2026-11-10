"""Reissue source-bound platform receipts from verified, terminal archived outputs."""

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "python"))

from actions import campaign_lock, digest, run_action
from archive import verify_sources
from campaign import configuration, gate_path, mark_gate, require_gate
from controller import block_ledger_binding, read_records, validate_fault_outcome

BLOCKS = ("readiness", "calibration", "faults")
BASELINE = Path(__file__).with_name("platform-revalidation-baseline-v1.json")
FAULT_BASELINE = Path(__file__).with_name("qualification-gate-refresh-baseline.json")


def verify_archived_platform(root, config, block, recorded):
    gate_name = "platform-" + block
    gate = json.loads(gate_path(root, gate_name).read_text())
    terminal_ref = recorded["historical_receipt_ref"]
    if gate["receipt_path"] != terminal_ref["path"] or gate["receipt_sha256"] != terminal_ref["sha256"]:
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
    if (gate["receipt_path"] != baseline["path"] or gate["receipt_sha256"] != baseline["sha256"]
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


def run(blocks, apply):
    baseline = json.loads(BASELINE.read_text())["blocks"]
    config = configuration(ROOT)
    proofs = {
        ("faults" if block == "fault-capture" else "platform-" + block):
        verify_fault_capture(ROOT, config) if block == "fault-capture"
        else verify_archived_platform(ROOT, config, block, baseline[block])
        for block in blocks
    }
    if apply:
        require_gate(ROOT, "freeze-source")
        require_gate(ROOT, "build")
        verify_sources(ROOT)
        for gate_name, proof in proofs.items():
            binding = proof["ledger_binding"]
            inputs = [
                Path(__file__), FAULT_BASELINE if gate_name == "faults" else BASELINE, ROOT / "config/campaign.json",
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
    parser.add_argument("blocks", nargs="+", choices=(*BLOCKS, "fault-capture"))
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
