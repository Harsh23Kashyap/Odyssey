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
from controller import block_ledger_binding

BLOCKS = ("readiness", "calibration", "faults")
BASELINE = Path(__file__).with_name("platform-revalidation-baseline-v1.json")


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


def run(blocks, apply):
    baseline = json.loads(BASELINE.read_text())["blocks"]
    config = configuration(ROOT)
    proofs = {block: verify_archived_platform(ROOT, config, block, baseline[block]) for block in blocks}
    if apply:
        require_gate(ROOT, "freeze-source")
        require_gate(ROOT, "build")
        verify_sources(ROOT)
        for block, proof in proofs.items():
            binding = proof["ledger_binding"]
            inputs = [
                Path(__file__), BASELINE, ROOT / "config/campaign.json",
                ROOT / "evidence/source/freeze.json", ROOT / "evidence/build/manifest.json",
                ROOT / binding["ledger_path"], ROOT / binding["order_path"],
                ROOT / proof["historical_receipt_ref"]["path"],
            ]
            receipt = run_action(ROOT, "platform-" + block, sys.argv,
                                 lambda directory: proof, inputs=inputs,
                                 why="Revalidate archived platform outputs against the current terminal block.")
            mark_gate(ROOT, "platform-" + block, receipt)
            require_gate(ROOT, "platform-" + block)
    return {"status": "REFRESHED" if apply else "VERIFIED_WITHOUT_WRITES", "blocks": list(proofs)}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("blocks", nargs="+", choices=BLOCKS)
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
