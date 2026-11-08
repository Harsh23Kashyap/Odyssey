#!/usr/bin/env python3
"""Record the distinct objective-plan identity omitted by verification v1."""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

CAP = Path(__file__).resolve().parents[2]
OBJECTIVE_PLAN = Path(
    "/Users/harshkashyap/.codex/plans/01a14ea6-1fc4-7452-9e4d-bdd891c5eca4/"
    "01a14f84-d743-7d91-bad3-b936890c23a3/PLAN.md"
)
V1 = CAP / "Q/historical-v2-import-verification-v1/verification-v1.json"
OUT = CAP / "Q/historical-v2-import-verification-v1/verification-v2-plan-identity-correction.json"


def main() -> int:
    if OUT.exists() or OUT.is_symlink():
        raise SystemExit("CORRECTION_RECEIPT_ALREADY_EXISTS")
    raw = OBJECTIVE_PLAN.read_bytes()
    text = raw.decode("utf-8")
    heading = "### 2.2 Recover existing detail before collecting new measurements"
    lines = [i for i, line in enumerate(text.splitlines(), 1) if line == heading]
    if len(lines) != 1:
        raise SystemExit("OBJECTIVE_PLAN_HEADING_NOT_UNIQUE")
    prior = json.loads(V1.read_text())
    report = {
        "schema": "historical-v2-import-verification-plan-identity-correction-v2",
        "status": "OBJECTIVE_PLAN_IDENTITY_CORRECTED_IMPORT_RECEIPT_UNCHANGED",
        "prior_import_receipt_ref": {
            "path": "Q/historical-v2-import-verification-v1/verification-v1.json",
            "bytes": V1.stat().st_size,
            "sha256": hashlib.sha256(V1.read_bytes()).hexdigest(),
            "historical_import_status": prior["status"],
        },
        "v1_plan_scope": "The prior receipt inspected the project SHYAM-NEXT-PHASE-PLAN.md, not the objective plan file.",
        "objective_plan_ref": {
            "path": str(OBJECTIVE_PLAN),
            "bytes": len(raw),
            "sha256": hashlib.sha256(raw).hexdigest(),
            "section_2_2_heading": heading,
            "heading_line": lines[0],
        },
        "correction": "The objective plan contains section 2.2. The no-section-2.2 observation applies only to the separate project plan checked in verification-v1; historical import counts and hashes in verification-v1 are unchanged.",
        "historical_import_repeated": False,
    }
    OUT.write_text(json.dumps(report, sort_keys=True, indent=2) + "\n")
    print(json.dumps({"path": str(OUT.relative_to(CAP)), "bytes": OUT.stat().st_size,
                      "sha256": hashlib.sha256(OUT.read_bytes()).hexdigest(),
                      "heading_line": lines[0]}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
