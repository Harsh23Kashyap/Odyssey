from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location("graph_input_issuer_v3_tested",
                                               HERE / "issue_graph_input_manifest_v3.py")
assert SPEC and SPEC.loader
issuer = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(issuer)


class ActualPublicationReadOnlyTest(unittest.TestCase):
    def test_actual_published_v5_chain_builds_full_manifest_without_writing(self) -> None:
        action_id = "3ff4a3516b0647cfbb4b32ca55f9077a"
        output = issuer.CAP / issuer.OUTPUT_REL
        self.assertFalse(output.exists())
        manifest = issuer.build_manifest(issuer.CAP, action_id)
        self.assertEqual(set(manifest["refs"]), set(issuer.INPUT_KEYS))
        self.assertEqual(len(manifest["refs"]), 19)
        self.assertEqual(manifest["publisher_action_id"], action_id)
        self.assertEqual(manifest["v8_source_candidate_ref"], {
            "path": "Q/t7-w-output-role-operator-map-integration-v8/source-candidate-v1.json",
            "bytes": 17416,
            "sha256": "3cccc61dce575b2717a3d29b42a254de802acadc383246916c439aab6035eb43",
        })
        self.assertEqual(manifest["v8_source_review_ref"], {
            "path": "Q/t7-w-output-role-operator-map-integration-v8/root-independent-review-v1.json",
            "bytes": 1705,
            "sha256": "879159f68a02d9352568672083a207e13b53c8f9b610140eea64a9683062a4ef",
        })
        self.assertEqual(manifest["refs"]["metadata_publisher_source_ref"]["path"],
                         issuer.PUBLISHER_SOURCE_REL)
        self.assertEqual(manifest["v8_source_review_deployment_authorization"],
                         "ABSENT_NON_AUTHORIZING")
        self.assertFalse(output.exists())


if __name__ == "__main__":
    unittest.main()
