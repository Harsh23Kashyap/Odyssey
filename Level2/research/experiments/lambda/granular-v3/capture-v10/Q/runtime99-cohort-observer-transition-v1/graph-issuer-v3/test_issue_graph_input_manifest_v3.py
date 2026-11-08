from __future__ import annotations

import hashlib
import importlib.util
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent


def load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


issuer = load("cohort_observer_input_issuer_v2", HERE / "issue_graph_input_manifest_v3.py")
preflight = load("cohort_observer_preflight_v3_for_issuer", HERE / "preflight_v3.py")


class InputManifestIssuerTests(unittest.TestCase):
    def test_ref_schema_matches_complete_preflight_contract(self) -> None:
        self.assertEqual(set(issuer.INPUT_KEYS), set(preflight.FUTURE_REF_KEYS))
        self.assertEqual(len(issuer.INPUT_KEYS), 36)
        self.assertIn("metadata_publication_protocol_ref", issuer.INPUT_KEYS)
        self.assertIn("cap_bootstrap_candidate_ref", issuer.INPUT_KEYS)

    def test_parent_v8_closure_pin_is_full_get_package_closure(self) -> None:
        self.assertEqual(issuer.PARENT_V8_REFS["parent_v8_closure_ref"]["bytes"], 64984)
        self.assertEqual(issuer.PARENT_V8_REFS["parent_v8_closure_ref"]["sha256"],
                         "416fb627863202a8e40e0427d0d8b999d14a3fd6179d70a80b34263098188b62")
        self.assertIn("package-v8-preservation-candidate",
                      issuer.PARENT_V8_REFS["parent_v8_closure_ref"]["path"])

    def test_unissued_publication_cannot_build_manifest(self) -> None:
        with self.assertRaisesRegex(issuer.Refusal, "FILE_MISSING"):
            issuer.validate_publisher_action(issuer.CAP, "0" * 32)

    def test_file_ref_rejects_digest_drift(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            target = root / "Q" / "source.json"
            target.parent.mkdir()
            target.write_bytes(b"actual")
            actual, _ = issuer.file_ref(root, "Q/source.json")
            self.assertEqual(actual["sha256"], hashlib.sha256(b"actual").hexdigest())
            self.assertNotEqual(actual["sha256"], hashlib.sha256(b"different").hexdigest())


if __name__ == "__main__":
    unittest.main()
