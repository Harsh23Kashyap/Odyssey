from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT / "python"))
PUBLISHER_PATH = HERE / "publish_runtime99_build_rekey_v8_candidate.py"
spec = importlib.util.spec_from_file_location("runtime99_rekey_v8_test_publisher", PUBLISHER_PATH)
publisher = importlib.util.module_from_spec(spec)
spec.loader.exec_module(publisher)


class Runtime99BuildRekeyV8Tests(unittest.TestCase):
    def test_actual_current_readonly_preflight_replays_archived_predecessor(self):
        publisher_ref, _ = publisher.file_ref(
            ROOT, "Q/runtime99-cohort-observer-transition-v1/metadata-publisher-v2/publish_runtime99_build_rekey_v8_candidate.py", 256 * 1024)
        helper_ref, _ = publisher.file_ref(ROOT, publisher.HISTORICAL_REPLAY_HELPER_REL, 256 * 1024)
        self.assertEqual(publisher_ref["sha256"],
                         "978fd5974de75b9563437c7a3da3a18d4e132f590d69664d50a4c750fcd2fba9")
        self.assertEqual(helper_ref["sha256"], publisher.HISTORICAL_REPLAY_HELPER_SHA256)
        manifest_rel = "Q/runtime99-cohort-observer-transition-v1/metadata-publisher-v2/actual-input-refs-v1.json"
        manifest_ref, _ = publisher.file_ref(ROOT, manifest_rel, 128 * 1024)
        result = publisher.verify_candidate(ROOT, manifest_rel, manifest_ref["sha256"])
        self.assertEqual(result["status"], "RUNTIME99_NATIVE_PRESERVING_BUILD_REKEY_READY_NOT_PUBLISHED")
        self.assertEqual(result["predecessor_validation"]["canonical_build_ref"]["sha256"],
                         "38aa24566e350c42ff88837f3419070cc0ab6c65f3adaf0ad7af179b8534ed0a")
        self.assertEqual(result["predecessor_validation"]["source_closure_ref"]["sha256"],
                         "5f6ef77c6846b322001cc6e2a57b90d2866b94695165a7e987c81aa3ca3873c1")
        self.assertEqual(result["predecessor_validation"]["immutable_native_parent_ref"]["sha256"],
                         publisher.PARENT_BUILD_SHA256)
        self.assertEqual(result["predecessor_validation"]["closure_outer_members"], 153)
        self.assertEqual(result["predecessor_validation"]["closure_inherited_members"], 76)
        self.assertEqual(result["predecessor_validation"]["closure_remote_full_get_objects"], 6)
        self.assertEqual(result["predecessor_closure_ref"]["sha256"],
                         publisher.CANONICAL_PREDECESSOR_CLOSURE_SHA256)
        self.assertFalse(result["campaign_admission"])
        self.assertFalse(result["deployment_authorized"])
        self.assertFalse(result["dispatch_authorized"])
        self.assertFalse(result["query_invoked"])
        self.assertFalse(result["reserve_opened"])

    def test_changed_historical_refusal_is_fail_closed(self):
        manifest_rel = "Q/runtime99-cohort-observer-transition-v1/metadata-publisher-v2/actual-input-refs-v1.json"
        _, raw = publisher.file_ref(ROOT, manifest_rel, 128 * 1024)
        baseline = json.loads(raw)["baseline"]
        for name, expected_error in (
            ("canonical_build", "HISTORICAL_CANONICAL_REF"),
            ("source_closure", "HISTORICAL_CLOSURE_REF"),
            ("native_parent", "HISTORICAL_NATIVE_PARENT_REF"),
        ):
            changed = json.loads(json.dumps(baseline))
            changed[name]["sha256"] = "0" * 64
            with self.subTest(name=name), self.assertRaisesRegex(publisher.RekeyError, expected_error):
                publisher.validate_predecessor_chain(ROOT, changed, {})


if __name__ == "__main__":
    unittest.main(verbosity=2)
