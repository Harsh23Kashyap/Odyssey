#!/usr/bin/env python3
from __future__ import annotations

import hashlib
import importlib.util
import json
import shutil
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
ROOT = HERE.parents[1]
TESTS = HERE / "tests/test_candidate.py"
spec = importlib.util.spec_from_file_location("test_candidate", TESTS)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
suite = unittest.defaultTestLoader.loadTestsFromModule(module)
run = unittest.TextTestRunner(verbosity=2).run(suite)
if not run.wasSuccessful():
    raise SystemExit(1)

candidate_path = HERE / "python/campaign.py"
spec = importlib.util.spec_from_file_location("qualification_facade_v2", candidate_path)
facade = importlib.util.module_from_spec(spec)
spec.loader.exec_module(facade)
proof = facade.validate_historical_stress(ROOT)

def sha(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()

manifest_path = HERE / "config/manifest.json"
manifest = json.loads(manifest_path.read_text())
readme_path = HERE / "README-v2.md"
review_note_path = HERE / "ROOT-REVIEW-REMAINING-v1.md"
assert manifest["backend"]["sha256"] == facade.FROZEN_CAMPAIGN_SHA256
assert manifest["qualification_platform_evidence_ast"]["body_slice"] == list(facade.STRESS_PROOF_BODY_SLICE)
assert manifest["historical_platform_stress_sentinel_sha256"] == facade.HISTORICAL_STRESS_GATE_SHA256
for relative, expected in facade.FRONTDOOR_PINS.items():
    assert sha(ROOT / relative) == expected

record = {
    "schema_version": 1,
    "status": "ISOLATED_V2_CANDIDATE_TESTED_NOT_INSTALLED",
    "tests_run": run.testsRun,
    "tests_failures": len(run.failures),
    "tests_errors": len(run.errors),
    "live_read_only_historical_proof": proof,
    "manifest_ref": {"path": str(manifest_path.relative_to(ROOT)), "bytes": manifest_path.stat().st_size, "sha256": sha(manifest_path)},
    "readme_ref": {"path": str(readme_path.relative_to(ROOT)), "bytes": readme_path.stat().st_size, "sha256": sha(readme_path)},
    "remaining_work_review_note_ref": {"path": str(review_note_path.relative_to(ROOT)), "bytes": review_note_path.stat().st_size, "sha256": sha(review_note_path)},
    "candidate_facade_ref": {"path": str(candidate_path.relative_to(ROOT)), "bytes": candidate_path.stat().st_size, "sha256": sha(candidate_path)},
    "test_ref": {"path": str(TESTS.relative_to(ROOT)), "bytes": TESTS.stat().st_size, "sha256": sha(TESTS)},
    "runner_ref": {"path": str(Path(__file__).relative_to(ROOT)), "bytes": Path(__file__).stat().st_size, "sha256": sha(Path(__file__))},
    "backend_source_sha256": facade.FROZEN_CAMPAIGN_SHA256,
    "backend_source_bytes": facade.FROZEN_CAMPAIGN_BYTES,
    "backend_archive_object_sha256": sha(ROOT / facade.FROZEN_CAMPAIGN_OBJECT),
    "gate_written": False,
    "child_executor_invoked": False,
    "aws_or_worker_dispatch": False,
}
result_path = HERE / "candidate-validation-v2.json"
result_path.write_text(json.dumps(record, indent=2, sort_keys=True) + "\n")

readiness = ROOT / "Q/post-qualification-runbook-readiness-v1/READINESS.md"
backup = HERE / "READINESS-v4-before-v2-implementation.md"
versioned = HERE / "READINESS-v5.md"
old = readiness.read_text()
old_block = "The cumulative `run --until qualification` alias still has a stale standalone `platform:stress` checkpoint for the retained historical sentinel. Candidate v1 was rejected and remains preserved. Candidate v2 now has an isolated facade and tests at `Q/run-until-qualification-stress-route-candidate-v2/`: it pins the frozen CAP campaign source/archive object, projects only `qualification_platform_evidence` AST body[4:9] (lines 1074–1118) with original campaign globals, and delegates aliases to the frozen model frontdoor plus operations resolver. Ordinary/current/missing stress gates stay on the normal child-command path; only the exact sentinel can pass via accounting metadata, without marking the gate passed. Ten synthetic route/guard tests and one live read-only proof check passed. This is a tested candidate only: NOT INSTALLED, NOT ADMISSION, and NOT a source-freeze or qualification pass. The backend and gates remain unchanged. Final normal qualification remains mandatory before auxiliary/discovery."
new_block = "The cumulative `run --until qualification` alias still has a stale standalone `platform:stress` checkpoint for the retained historical sentinel. Candidate v1 was rejected and remains preserved. Candidate v2 now has an isolated facade and tests at `Q/run-until-qualification-stress-route-candidate-v2/`: it pins the frozen CAP campaign source/archive object, projects only `qualification_platform_evidence` AST body[4:9] (lines 1074–1118) with original campaign globals, and delegates aliases to the frozen model frontdoor plus operations resolver. Ordinary/current/missing stress gates stay on the normal child-command path; only the exact sentinel can pass via accounting metadata, without marking the gate passed. Ten synthetic route/guard tests and one live read-only proof check passed. This is a tested candidate only: NOT INSTALLED, NOT ADMISSION, and NOT a source-freeze or qualification pass. The backend and gates remain unchanged. Final normal qualification remains mandatory before auxiliary/discovery."
assert old.count(old_block) == 1
if not backup.exists() and not versioned.exists():
    shutil.copyfile(readiness, backup)
    readiness.write_text(old.replace(old_block, new_block, 1))
    versioned.write_text(readiness.read_text())
else:
    assert versioned.is_file() and versioned.read_bytes() == readiness.read_bytes()
assert versioned.read_bytes() == readiness.read_bytes()
assert "NOT INSTALLED, NOT ADMISSION" in readiness.read_text()
record["readiness_v5_ref"] = {"path": str(versioned.relative_to(ROOT)), "bytes": versioned.stat().st_size, "sha256": sha(versioned)}
result_path.write_text(json.dumps(record, indent=2, sort_keys=True) + "\n")
print(json.dumps({"status": record["status"], "tests_run": run.testsRun,
                  "tests_failed": 0, "live_proof_status": proof["status"],
                  "readiness_v5_sha256": record["readiness_v5_ref"]["sha256"]}, sort_keys=True))
