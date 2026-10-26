#!/usr/bin/env python3
"""Record the explicit 2026-10-26 owner consent for three readiness cell caps."""
from pathlib import Path
from collections import Counter
import json
import sys

ROOT = Path(__file__).resolve().parents[3]
RECEIPT = ROOT / "evidence/receipts/approvals/readiness-cell-cap-amendment-2026-10-26.json"
CONSENT = "Approve up to 2 extra attempts for each of these 3 cells"
CALL_ID = "call_6cef5bff896c4a8f89feb1b2b313510d"
CELLS = [
    {"cell_id": "Q3-sf2-m10240-n1", "old_cell_cap": 4, "additional_attempts": 2,
     "new_cell_cap": 6, "dispatches_at_approval": 4},
    {"cell_id": "Q6-sf2-m10240-n1", "old_cell_cap": 2, "additional_attempts": 2,
     "new_cell_cap": 4, "dispatches_at_approval": 2},
    {"cell_id": "Q1-sf5-m10240-n1", "old_cell_cap": 2, "additional_attempts": 2,
     "new_cell_cap": 4, "dispatches_at_approval": 2},
]


def main():
    sys.path.insert(0, str(ROOT / "python"))
    from actions import atomic_create_json, run_action, digest

    config_path = ROOT / "config/campaign.json"
    old_approval = ROOT / "python/readiness_cell_approval.json"
    ledger = ROOT / "evidence/raw/readiness.jsonl"

    def record(action_dir):
        config = json.loads(config_path.read_text())
        if config.get("campaign_id") != "lambda-granular-v3-capture-r10" or config.get("attempt_ceiling") != 15584:
            raise RuntimeError("CONSENT_CAMPAIGN_OR_GLOBAL_CEILING_CHANGED")
        if config["blocks"]["readiness"].get("cells") != 40 or config["blocks"]["readiness"].get("cap") != 2:
            raise RuntimeError("CONSENT_BASELINE_READINESS_CAP_CHANGED")
        if digest(old_approval) != "af648fe9bdc5b2efc5c3bc44e4e1ce072ada26c8521232168788d5f67ba56342":
            raise RuntimeError("EXISTING_Q3_APPROVAL_CHANGED")
        rows = [json.loads(line) for line in ledger.read_text().splitlines()]
        dispatches = {row["attempt_id"]: row for row in rows if row.get("record_type") == "DISPATCH"}
        outcomes = {row["attempt_id"]: row for row in rows if row.get("record_type") in ("OUTCOME", "RESOLUTION")}
        counts = Counter(row.get("cell_id") for row in dispatches.values())
        for item in CELLS:
            cell = item["cell_id"]
            ids = {aid for aid, row in dispatches.items() if row.get("cell_id") == cell}
            if len(ids) != item["dispatches_at_approval"] or len(ids & outcomes.keys()) != len(ids):
                raise RuntimeError("TARGET_LIFETIME_DISPATCH_SNAPSHOT_CHANGED:" + cell)
            if item["old_cell_cap"] != counts[cell]:
                raise RuntimeError("TARGET_BASELINE_CAP_DOES_NOT_MATCH_CHARGED_DISPATCHES:" + cell)
        receipt = {
            "schema_version": 1,
            "status": "OWNER_APPROVED",
            "approval_type": "READINESS_CELL_CAP_AMENDMENT_ONLY",
            "campaign_id": "lambda-granular-v3-capture-r10",
            "block": "readiness",
            "approval_quote": CONSENT,
            "approval_source": {"call_id": CALL_ID, "response_index": 0,
                                "approved_date": "2026-10-26"},
            "cells": CELLS,
            "global_attempt_ceiling": 15584,
            "shared_readiness_ceiling": 181,
            "dispatch_refunds": False,
            "all_previous_dispatches_remain_charged": True,
            "other_cells_unchanged": True,
        }
        if RECEIPT.exists() or RECEIPT.is_symlink():
            raise RuntimeError("CAP_AMENDMENT_RECEIPT_ALREADY_EXISTS_REVIEW_BEFORE_REPLAY")
        atomic_create_json(RECEIPT, receipt)
        return {"status": "EXPLICIT_CELL_CAP_CONSENT_RECORDED_NOT_APPLIED",
                "approval_path": str(RECEIPT.relative_to(ROOT)), "approval_sha256": digest(RECEIPT),
                "approved_cells": CELLS, "global_attempt_ceiling": 15584,
                "shared_readiness_ceiling": 181, "dispatch_refunds": False,
                "ledger_rows_at_recording": len(rows),
                "artifact_paths": [RECEIPT]}

    result = run_action(ROOT, "record-readiness-cell-cap-consent-v2", sys.argv, record,
                        inputs=[Path(__file__).resolve(), config_path, old_approval, ledger],
                        why="Record the owner's exact bounded approval for two additional lifetime attempts on each of three named readiness cells. Preserve the existing Q3 approval and all ledger charges; do not apply source policy or dispatch.")
    print(json.dumps({"action_id": result["action_id"], "status": result["status"],
                      "result": result.get("result")}, default=str))


if __name__ == "__main__":
    main()
