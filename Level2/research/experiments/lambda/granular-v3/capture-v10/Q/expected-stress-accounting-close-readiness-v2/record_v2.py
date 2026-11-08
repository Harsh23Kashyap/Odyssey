#!/usr/bin/env python3
"""Bounded pinned stress accounting and readiness-note correction."""
from __future__ import annotations

import hashlib
import importlib.util
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(__file__).resolve().parent
READINESS = ROOT / "Q/post-qualification-runbook-readiness-v1/READINESS.md"
BACKUP = OUT / "READINESS-v1-before-correction.md"
UPDATED = OUT / "READINESS-v2.md"
RESULT = OUT / "expected-stress-accounting-v1.json"

sys.path.insert(0, str(ROOT / "python"))
import campaign  # noqa: E402

def sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()

gate_path = ROOT / "evidence/gates/platform-stress.json"
assert sha(gate_path) == campaign.HISTORICAL_STRESS_GATE_SHA256
gate = json.loads(gate_path.read_text())
assert gate.get("receipt_path") == campaign.HISTORICAL_STRESS_RECEIPT_PATH
assert gate.get("receipt_sha256") == campaign.HISTORICAL_STRESS_RECEIPT_SHA256

module, loader_ref = campaign._load_pinned_qualification_accounting_module(
    ROOT, "python/expected_failure_accounting.py", campaign.EXPECTED_STRESS_ACCOUNTING_SHA256)
result = module.evaluate(ROOT)
assert result.get("status") == "ACCOUNTED_WITH_PLATFORM_INCOMPLETE_NOT_ADMITTED"
assert result.get("accounting_complete") is True
assert len(result.get("scientific_accepted_attempt_ids", [])) == 14
assert len(result.get("expected_failure_attempts", [])) == 4
assert len(result.get("historical_excluded_attempt_ids", [])) == 18
assert result.get("platform_gate_eligible") is False
assert result.get("gate_written") is False
assert result.get("scientific_failure_rows_included") is False
missing = result.get("platform_completeness_preserved", {}).get("current_missing_runtime_done_attempts")
assert missing == sorted(("293e760b-cb6c-488c-b47c-6ce668e4e133", "454ca257-7203-4b2c-8cc2-387d2dc832c9"))

refs = result.get("consumed_refs", [])
for ref in refs:
    path = ROOT / ref["path"]
    assert path.is_file() and not path.is_symlink()
    assert path.stat().st_size == ref["bytes"] and sha(path) == ref["sha256"]

safe_result = {
    "schema_version": 1,
    "status": result["status"],
    "accounting_complete": result["accounting_complete"],
    "scientific_accepted_count": len(result["scientific_accepted_attempt_ids"]),
    "expected_failure_count": len(result["expected_failure_attempts"]),
    "historical_excluded_count": len(result["historical_excluded_attempt_ids"]),
    "current_missing_runtime_done_attempt_ids": missing,
    "platform_gate_eligible": result["platform_gate_eligible"],
    "gate_written": result["gate_written"],
    "scientific_failure_rows_included": result["scientific_failure_rows_included"],
    "historical_stress_gate_ref": {"path": "evidence/gates/platform-stress.json", "bytes": gate_path.stat().st_size, "sha256": sha(gate_path)},
    "historical_stress_receipt_ref": {"path": campaign.HISTORICAL_STRESS_RECEIPT_PATH, "bytes": (ROOT / campaign.HISTORICAL_STRESS_RECEIPT_PATH).stat().st_size, "sha256": sha(ROOT / campaign.HISTORICAL_STRESS_RECEIPT_PATH)},
    "accounting_module_loader_ref": loader_ref,
    "consumed_refs": refs,
}
RESULT.write_text(json.dumps(safe_result, indent=2, sort_keys=True) + "\n")

old = READINESS.read_text()
stale = "Final `close` currently re-parses every block ledger after requiring report/reserve/platform-reserve/platform-auxiliary gates. A candidate will remove the redundant direct reserve read only if the existing strict platform-reserve gate proves the current terminal full ledger. Ordinary block pending-attempt validation must remain. This candidate is not installed or qualified by this note."
replacement = "Final `close` requires report/reserve/platform-reserve/platform-auxiliary gates, then checks pending attempts for non-reserve blocks; its explicit loop skips reserve because the strict platform-reserve gate already validates reserve terminality. Close and archive handling retain integrity metadata under the procedural seal. Integrity-only gate binding is necessary bookkeeping, not reserve outcome analysis; no extra source fix is identified by this audit."
assert old in old and old.count(stale) == 1
assert not BACKUP.exists() and not UPDATED.exists()
shutil.copyfile(READINESS, BACKUP)
READINESS.write_text(old.replace(stale, replacement, 1))
UPDATED.write_text(READINESS.read_text())
assert READINESS.read_text().count(replacement) == 1
assert READINESS.read_text().count(stale) == 0
assert UPDATED.read_bytes() == READINESS.read_bytes()

print(json.dumps({"status": safe_result["status"], "accounting_complete": True,
                  "accepted": 14, "expected_failures": 4, "historical_excluded": 18,
                  "retained_platform_incomplete": True,
                  "result": str(RESULT.relative_to(ROOT)),
                  "readiness_version": str(UPDATED.relative_to(ROOT)),
                  "readiness_backup": str(BACKUP.relative_to(ROOT))}, sort_keys=True))
