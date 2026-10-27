from __future__ import annotations

import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[4]
BASE = ROOT / "evidence/qualification/in-region-archive-auditor-v1"
V12 = ROOT / "evidence/qualification/partial-audit-continuation-v1/qualification-issuer-v12"
COMPAT = V12 / "compatibility-v12-r2/compatibility-receipt.json"
SIDECAR_CANDIDATE = V12 / "compatibility-v12-r2/archive_auditor_binding.json.candidate"
PREVIOUS_FREEZE = BASE / "controller-stage/root-promotion-v1/prior/evidence/source/freeze.json"

sys.path[:0] = [str(ROOT / "python"), str(BASE / "controller-stage")]
import archive
import campaign
from archive_auditor_session import validate_worker_compatibility
import controller


class CompatibilityCandidateTests(unittest.TestCase):
    def test_actual_sidecar_previous_identity_keeps_source_build_pins(self):
        receipt = json.loads(COMPAT.read_bytes())
        sidecar = json.loads(SIDECAR_CANDIDATE.read_bytes())
        compat = sidecar["compatibility"]
        previous = compat["previous_worker_identity"]
        current = compat["current_worker_identity"]
        self.assertEqual(previous["source_freeze_sha256"], receipt["previous_source_freeze_sha256"])
        self.assertEqual(previous["build_manifest_sha256"], receipt["previous_build_manifest_sha256"])
        self.assertNotIn("source_freeze_sha256", current)
        self.assertNotIn("build_manifest_sha256", current)

        previous_paths, _ = controller._source_map_from_freeze(
            ROOT, PREVIOUS_FREEZE, previous=True)
        current_paths = {
            str(path.relative_to(ROOT)): archive.digest(path)
            for path in archive.source_paths(ROOT)
        }
        current_paths.pop("python/archive_auditor_binding.json", None)
        previous_inputs = {
            path: digest for path, digest in previous_paths.items()
            if campaign.requires_worker_rebuild(ROOT, ROOT / path)
        }
        current_inputs = {
            path: digest for path, digest in current_paths.items()
            if campaign.requires_worker_rebuild(ROOT, ROOT / path)
        }
        self.assertEqual(previous_inputs, current_inputs)
        self.assertEqual(compat["previous_worker_inputs"], previous_inputs)
        self.assertEqual(compat["current_worker_inputs"], current_inputs)

        # Exercise the validator with the exact dictionaries installed in the
        # sidecar; do not synthesize missing previous-generation pins here.
        validated = validate_worker_compatibility(
            receipt,
            previous=previous,
            current=current,
            worker_inputs_previous=compat["previous_worker_inputs"],
            worker_inputs_current=compat["current_worker_inputs"],
            source_paths_previous=previous_paths,
            source_paths_current=current_paths,
            policy_sidecar_path="python/archive_auditor_binding.json",
        )
        self.assertEqual(validated["status"], "IDENTICAL_WORKER_AND_QUERY_CLOSURE")


if __name__ == "__main__":
    unittest.main()
