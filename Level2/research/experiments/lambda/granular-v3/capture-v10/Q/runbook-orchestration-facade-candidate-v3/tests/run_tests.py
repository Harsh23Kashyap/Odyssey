#!/usr/bin/env python3
from __future__ import annotations

import hashlib
import importlib.util
import json
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
ROOT = HERE.parents[1]
TEST_FILE = HERE / "tests/test_v3.py"
spec = importlib.util.spec_from_file_location("test_v3", TEST_FILE)
tests = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tests)
suite = unittest.defaultTestLoader.loadTestsFromModule(tests)
result = unittest.TextTestRunner(verbosity=2).run(suite)
if not result.wasSuccessful():
    raise SystemExit(1)

def sha(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()

manifest_path = HERE / "config/manifest.json"
manifest = json.loads(manifest_path.read_text())
facade_path = HERE / "python/campaign.py"
orchestrator_path = HERE / "python/orchestrator.py"
test_path = HERE / "tests/test_v3.py"
assert manifest["backend"]["sha256"] == tests.facade.FROZEN_CAMPAIGN_SHA256
assert manifest["backend"]["archived_source_object"].endswith(tests.facade.FROZEN_CAMPAIGN_SHA256)
assert sha(ROOT / manifest["backend"]["archived_source_object"]) == tests.facade.FROZEN_CAMPAIGN_SHA256
assert manifest["source_freeze"]["sha256"] == tests.facade.SOURCE_FREEZE_MANIFEST_SHA256
freeze_ref = tests.facade.verify_frozen_python_closure(ROOT)
for relative, expected in tests.facade.FRONTDOOR_PINS.items():
    assert sha(ROOT / relative) == expected

record = {
    "schema_version": 1,
    "status": "ISOLATED_FULL_INTERFACE_CANDIDATE_TESTED_NOT_INSTALLED",
    "tests_run": result.testsRun,
    "tests_failures": len(result.failures),
    "tests_errors": len(result.errors),
    "backend_campaign_sha256": tests.facade.FROZEN_CAMPAIGN_SHA256,
    "archived_campaign_object_sha256": sha(ROOT / manifest["backend"]["archived_source_object"]),
    "source_freeze_ref": freeze_ref,
    "candidate_entrypoint_ref": {"path": str(facade_path.relative_to(ROOT)), "bytes": facade_path.stat().st_size, "sha256": sha(facade_path)},
    "orchestrator_ref": {"path": str(orchestrator_path.relative_to(ROOT)), "bytes": orchestrator_path.stat().st_size, "sha256": sha(orchestrator_path)},
    "test_ref": {"path": str(test_path.relative_to(ROOT)), "bytes": test_path.stat().st_size, "sha256": sha(test_path)},
    "manifest_ref": {"path": str(manifest_path.relative_to(ROOT)), "bytes": manifest_path.stat().st_size, "sha256": sha(manifest_path)},
    "gate_written": False,
    "child_executor_invoked_by_test_suite": False,
    "aws_or_worker_dispatch": False,
    "reserve_access_by_test_suite": False,
    "installation": False,
}
output = HERE / "candidate-validation-v3.json"
output.write_text(json.dumps(record, indent=2, sort_keys=True) + "\n")
print(json.dumps({"status": record["status"], "tests_run": result.testsRun,
                  "tests_failed": 0, "candidate_validation": str(output.relative_to(ROOT))}, sort_keys=True))
