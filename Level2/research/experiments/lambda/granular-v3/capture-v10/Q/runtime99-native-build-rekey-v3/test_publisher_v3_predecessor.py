"""Focused read-only checks for the V22 predecessor closure used by publisher V3."""
from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PUBLISHER_PATH = Path(__file__).with_name("publish_runtime99_build_rekey_v3_candidate.py")
spec = importlib.util.spec_from_file_location("runtime99_build_rekey_v3_under_test", PUBLISHER_PATH)
publisher = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = publisher
spec.loader.exec_module(publisher)


def baseline_refs():
    return {
        "canonical_build": {
            "path": "evidence/build/manifest.json",
            "bytes": 12278,
            "sha256": "8f366f6d11a95b7ab385b666b34954522064a008e1c57824908ca82d07f5936b",
        },
        "source_closure": {
            "path": "Q/runtime99-source-delta-v1/composite-remote-closure-v5-candidate.json",
            "bytes": 47051,
            "sha256": "d279a9146af94dd4ff7344ee1f974e9d9998b951919dd9d07a85529fb46f1c03",
        },
        "native_parent": {
            "path": "evidence/build/history/manifest.json.2731cf75f942e937a06d874f624c940b7031f5c4836ddde087cdb0d80fa04b3b.json",
            "bytes": 12278,
            "sha256": "2731cf75f942e937a06d874f624c940b7031f5c4836ddde087cdb0d80fa04b3b",
        },
    }


class V22PredecessorClosureTests(unittest.TestCase):
    def test_actual_v22_predecessor_closure_and_native_bodies_verify(self):
        result = publisher.validate_predecessor_chain(ROOT, baseline_refs())
        self.assertEqual(result["canonical_build_ref"]["sha256"], publisher.CANONICAL_PREDECESSOR_SHA256)
        self.assertEqual(result["source_closure_ref"]["sha256"], publisher.CANONICAL_PREDECESSOR_CLOSURE_SHA256)
        self.assertEqual(result["closure_outer_members"], 80)
        self.assertEqual(result["closure_inherited_members"], 33)
        self.assertEqual(result["closure_remote_full_get_objects"], 6)
        self.assertEqual(len(result["actual_native_artifacts"]), 5)

    def test_changed_closure_pin_is_refused(self):
        refs = baseline_refs()
        refs["source_closure"] = dict(refs["source_closure"], sha256="0" * 64)
        with self.assertRaisesRegex(ValueError, "REF_IDENTITY_MISMATCH"):
            publisher.validate_predecessor_chain(ROOT, refs)


if __name__ == "__main__":
    unittest.main()
