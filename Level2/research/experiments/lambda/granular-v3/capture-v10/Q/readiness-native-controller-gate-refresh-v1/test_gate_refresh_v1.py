from __future__ import annotations

import hashlib
import importlib.util
import json
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
CAP = HERE.parents[1]
PREPARE_PATH = HERE / "prepare_gate_refresh_v1.py"
LEGACY_VALIDATOR_PATH = CAP / "Q/readiness-native-runtime-bridge-fix-v1/root_metadata_refresh_v1.py"


def load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise AssertionError("MODULE_LOAD_FAILED:" + str(path))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


prepare = load("native_gate_refresh_proposal_tests", PREPARE_PATH)
validator = load("native_epoch_existing_production_overlay_validator", LEGACY_VALIDATOR_PATH)


class NativeGateRefreshTests(unittest.TestCase):
    def test_full_production_admission_context_accepts_proposed_overlay(self) -> None:
        proposed, proposal = prepare.make_proposal()
        before_canonical = {
            name: hashlib.sha256((CAP / rel).read_bytes()).hexdigest()
            for name, rel in prepare.DOCS.items()
        }
        result = validator.validate(proposed, prepare.DOCS, True)
        after_canonical = {
            name: hashlib.sha256((CAP / rel).read_bytes()).hexdigest()
            for name, rel in prepare.DOCS.items()
        }
        self.assertEqual(result["status"], "FULL_PRODUCTION_NATIVE_AND_READINESS_CONTEXT_VALIDATED")
        self.assertTrue(result["overlay_used"])
        self.assertFalse(result["query_invoked"])
        self.assertFalse(result["cloud_calls"])
        self.assertFalse(result["source_changed"])
        self.assertEqual(before_canonical, after_canonical)
        self.assertFalse(proposal["authority"]["root_review_issued"])
        self.assertFalse(proposal["authority"]["campaign_admission"])

    def test_change_is_limited_to_gate_and_derived_refs(self) -> None:
        proposed_raw, proposal = prepare.make_proposal()
        old = {
            name: json.loads((CAP / path).read_bytes())
            for name, path in prepare.DOCS.items()
        }
        new = {name: json.loads(raw) for name, raw in proposed_raw.items()}
        self.assertEqual(proposal["changed_fields"], {
            "candidate": ["native_transition_gate_ref"],
            "review": ["candidate_ref"],
            "activation": ["candidate_ref", "root_review_sha256"],
        })
        self.assertEqual({k: v for k, v in new["candidate"].items()
                          if k != "native_transition_gate_ref"},
                         {k: v for k, v in old["candidate"].items()
                          if k != "native_transition_gate_ref"})
        self.assertEqual({k: v for k, v in new["review"].items() if k != "candidate_ref"},
                         {k: v for k, v in old["review"].items() if k != "candidate_ref"})
        self.assertEqual({k: v for k, v in new["activation"].items()
                          if k not in ("candidate_ref", "root_review_sha256")},
                         {k: v for k, v in old["activation"].items()
                          if k not in ("candidate_ref", "root_review_sha256")})
        self.assertEqual(new["candidate"]["native_transition_gate_ref"],
                         proposal["current_controller_gate_ref"])
        self.assertEqual(proposal["preserved_limits"], {
            "readiness_attempt_limit": 231,
            "global_attempt_limit": 15584,
            "all_previous_dispatches_remain_charged": True,
        })
        self.assertEqual(len(proposal["active_bridge_v3_refs"]), 3)

    def test_old_gate_ref_still_fails_production_context(self) -> None:
        old_docs = {name: (CAP / path).read_bytes() for name, path in prepare.DOCS.items()}
        with self.assertRaisesRegex(ValueError, "READINESS_NATIVE_EPOCH_REVIEWED_CONTROLLER_GATE_REF_MISMATCH"):
            validator.validate(old_docs, prepare.DOCS, True)


if __name__ == "__main__":
    unittest.main()
