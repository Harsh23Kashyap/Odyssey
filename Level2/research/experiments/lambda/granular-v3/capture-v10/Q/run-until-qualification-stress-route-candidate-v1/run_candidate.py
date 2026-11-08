#!/usr/bin/env python3
"""Run isolated route tests and bind a read-only live evidence check."""
from __future__ import annotations

import hashlib
import importlib.util
import json
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
OUT = HERE / "candidate-validation-v1.json"
READINESS = ROOT / "Q/post-qualification-runbook-readiness-v1/READINESS.md"
BACKUP = HERE / "READINESS-v2-before-correction.md"
UPDATED = HERE / "READINESS-v3.md"

def sha(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()

spec = importlib.util.spec_from_file_location("qualification_route_candidate", HERE / "candidate.py")
candidate = importlib.util.module_from_spec(spec)
spec.loader.exec_module(candidate)
suite_spec = importlib.util.spec_from_file_location("test_candidate", HERE / "test_candidate.py")
tests = importlib.util.module_from_spec(suite_spec)
suite_spec.loader.exec_module(tests)
suite = unittest.defaultTestLoader.loadTestsFromModule(tests)
test_result = unittest.TextTestRunner(verbosity=2).run(suite)
if not test_result.wasSuccessful():
    raise SystemExit(1)

sys.path.insert(0, str(ROOT / "python"))
import campaign

# Verify real, non-reserve pins without calling any action/gate writer.
gate_path = ROOT / "evidence/gates/platform-stress.json"
gate_raw = gate_path.read_bytes()
gate = json.loads(gate_raw)
receipt_path = ROOT / campaign.HISTORICAL_STRESS_RECEIPT_PATH
receipt_raw = receipt_path.read_bytes()
receipt = json.loads(receipt_raw)
accounting_path = HERE.parent / "expected-stress-accounting-close-readiness-v2/expected-stress-accounting-v1.json"
accounting = json.loads(accounting_path.read_text())
actual_valid = candidate.historical_stress_route_valid(
    gate_hash=sha(gate_path), gate={**gate,
        "pinned_gate_sha256": campaign.HISTORICAL_STRESS_GATE_SHA256,
        "pinned_ledger_binding": campaign.HISTORICAL_STRESS_BINDING},
    receipt_hash=sha(receipt_path), receipt={**receipt,
        "pinned_receipt_sha256": campaign.HISTORICAL_STRESS_RECEIPT_SHA256},
    accounting=accounting)
assert actual_valid is True
assert gate.get("name") == "platform-stress"
assert accounting.get("platform_gate_eligible") is False

campaign_source = ROOT / "python/campaign.py"
operations_source = ROOT / "python/operations.py"
qual_code = campaign_source.read_text()
ops_code = operations_source.read_text()
assert "platform_evidence = qualification_platform_evidence(root)" in qual_code
assert "require_gate(root, 'platform-stress')" in qual_code
assert "'platform:stress'" in ops_code

old = READINESS.read_text()
old_para = "Final `close` requires report/reserve/platform-reserve/platform-auxiliary gates, then checks pending attempts for non-reserve blocks; its explicit loop skips reserve because the strict platform-reserve gate already validates reserve terminality. Close and archive handling retain integrity metadata under the procedural seal. Integrity-only gate binding is necessary bookkeeping, not reserve outcome analysis; no extra source fix is identified by this audit."
new_para = "Final `close` requires report/reserve/platform-reserve/platform-auxiliary gates, then checks pending attempts for non-reserve blocks; its explicit loop skips reserve because the strict platform-reserve gate already validates reserve terminality. Close and archive handling retain integrity metadata under the procedural seal. Integrity-only gate binding is necessary bookkeeping, not reserve outcome analysis; no extra source fix is identified by this audit.\n\nThe current cumulative `run --until qualification` alias remains blocked by its standalone `platform:stress` step: that step rejects the intentionally retained historical stress-gate sentinel before the final `qualification` command can apply the exact expected-failure accounting route. The final qualification validator accepts only the pinned old gate/receipt plus accounting 14 accepted, 4 expected failures, 18 historical exclusions, exact missing runtime IDs, and explicit non-admission; it does not pass or rewrite `platform-stress`. An isolated candidate at `Q/run-until-qualification-stress-route-candidate-v1/` skips only that redundant alias step and leaves the validator and every other gate strict. It is NOT INSTALLED and NOT ADMISSION evidence.\n\nUntil review and source identity qualification, run the remaining ordinary steps individually after platform calibration: `python3 python/campaign.py overhead`, `python3 python/campaign.py platform --block overhead`, `python3 python/campaign.py faults`, `python3 python/campaign.py platform --block faults`, `python3 python/campaign.py operator-mapping`, then `python3 python/campaign.py qualification`. Each command retains its existing prerequisite and current-gate checks."
assert old_para in old and old.count(old_para) == 1
assert not BACKUP.exists() and not UPDATED.exists()
BACKUP.write_text(old)
READINESS.write_text(old.replace(old_para, new_para, 1))
UPDATED.write_text(READINESS.read_text())
assert UPDATED.read_bytes() == READINESS.read_bytes()
assert READINESS.read_text().count("NOT INSTALLED and NOT ADMISSION evidence") == 1

record = {
    "schema_version": 1,
    "status": "ISOLATED_CANDIDATE_TESTED_NOT_INSTALLED",
    "tests_run": test_result.testsRun,
    "tests_failures": len(test_result.failures),
    "tests_errors": len(test_result.errors),
    "actual_historical_stress_route_valid": actual_valid,
    "platform_gate_remains_historical_and_ineligible": accounting["platform_gate_eligible"] is False,
    "gate_sha256": sha(gate_path),
    "gate_receipt_sha256": sha(receipt_path),
    "accounting_ref": {"path": str(accounting_path.relative_to(ROOT)), "bytes": accounting_path.stat().st_size, "sha256": sha(accounting_path)},
    "campaign_source_ref": {"path": "python/campaign.py", "bytes": campaign_source.stat().st_size, "sha256": sha(campaign_source)},
    "operations_source_ref": {"path": "python/operations.py", "bytes": operations_source.stat().st_size, "sha256": sha(operations_source)},
    "candidate_source_ref": {"path": str((HERE / "candidate.py").relative_to(ROOT)), "bytes": (HERE / "candidate.py").stat().st_size, "sha256": sha(HERE / "candidate.py")},
    "test_source_ref": {"path": str((HERE / "test_candidate.py").relative_to(ROOT)), "bytes": (HERE / "test_candidate.py").stat().st_size, "sha256": sha(HERE / "test_candidate.py")},
    "readiness_v3_sha256": sha(UPDATED),
    "result_artifact_path": str(OUT.relative_to(ROOT)),
}
OUT.write_text(json.dumps(record, indent=2, sort_keys=True) + "\n")
print(json.dumps({"status": record["status"], "tests_run": test_result.testsRun,
    "tests_failed": 0, "actual_route_valid": actual_valid,
    "readiness_v3_sha256": record["readiness_v3_sha256"]}, sort_keys=True))
