from __future__ import annotations

import importlib.util
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
VERIFY_PATH = HERE / "verify_runtime99_build_rekey_v4.py"
PUBLISH_PATH = HERE / "publish_runtime99_build_rekey_v4_candidate.py"


def load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError("module load failed")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class V4RekeySafetyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.verify = load_module("test_v4_verify", VERIFY_PATH)
        cls.publish = load_module("test_v4_publish", PUBLISH_PATH)

    def test_archived_e6be_freeze_selected_after_live_pointer_moves(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "evidence/source/history").mkdir(parents=True)
            archived = root / self.verify.ARCHIVED_BASELINE_SOURCE_FREEZE_REL
            archived.write_bytes(b"archived e6be")
            (root / self.verify.CANONICAL_SOURCE_FREEZE_REL).parent.mkdir(parents=True, exist_ok=True)
            (root / self.verify.CANONICAL_SOURCE_FREEZE_REL).write_bytes(b"successor freeze")
            self.assertEqual(self.verify.baseline_freeze_rel(root),
                             self.verify.ARCHIVED_BASELINE_SOURCE_FREEZE_REL)

    def test_canonical_e6be_fallback_before_supersession(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            canonical = root / self.verify.CANONICAL_SOURCE_FREEZE_REL
            canonical.parent.mkdir(parents=True)
            canonical.write_bytes(b"e6be remains current")
            self.assertEqual(self.verify.baseline_freeze_rel(root),
                             self.verify.CANONICAL_SOURCE_FREEZE_REL)

    def test_canonical_destination_matches_candidate_by_content_not_path(self):
        expected = {"path": "Q/candidate.json", "bytes": 12, "sha256": "a" * 64}
        actual = {"path": "evidence/build/manifest.json", "bytes": 12, "sha256": "a" * 64}
        self.assertTrue(self.publish.same_content_identity(actual, expected))
        self.assertFalse(self.publish.same_content_identity(actual, {**expected, "sha256": "b" * 64}))
        self.assertFalse(self.publish.same_content_identity(actual, {**expected, "bytes": 13}))

    def test_publisher_constants_resolve_all_runtime_names(self):
        self.assertEqual(self.publish.MAX_JSON, 4 * 1024 * 1024)
        self.assertEqual(self.publish.PARENT_INDEX_REL,
                         "evidence/deployment/generations/"
                         "99a0fdc081f4435d23820418dc2d0b8ba85c9f2a2e208ce276e8dc2f0078b084/"
                         "2731cf75f942e937a06d874f624c940b7031f5c4836ddde087cdb0d80fa04b3b/index.json")


if __name__ == "__main__":
    unittest.main()
