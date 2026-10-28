from __future__ import annotations

import importlib.util
from pathlib import Path
import tempfile
import unittest


SOURCE = Path(__file__).with_name("prepare_source_candidate.py")
spec = importlib.util.spec_from_file_location("prepare_source_candidate", SOURCE)
assert spec and spec.loader
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class CandidateRecipeTests(unittest.TestCase):
    def test_test_commands_target_library_and_exact_filters(self):
        commands = module.focused_native_test_commands("pinned-cargo")
        self.assertEqual(len(commands), 1)
        for command in commands:
            self.assertIn("--lib", command)
            self.assertNotIn("--bin", command)
            self.assertIn("--offline", command)
            self.assertIn("--locked", command)
            self.assertEqual(command[-2:], ["--", "--test-threads=1"])
        self.assertIn("auxiliary::tests", commands[0])

    def test_copy_verifier_allows_only_explicitly_regenerated_identity_files(self):
        with tempfile.TemporaryDirectory(dir=module.HERE) as tmp:
            source = Path(tmp) / "base"
            dest = Path(tmp) / "candidate"
            source.mkdir()
            dest.mkdir()
            (source / "aux.rs").write_bytes(b"candidate source")
            (source / "identity.json").write_bytes(b"base identity")
            (dest / "aux.rs").write_bytes(b"candidate source")
            (dest / "identity.json").write_bytes(b"new identity")
            rows = {
                "aux.rs": {"bytes": 15, "sha256": module.sha_file(source / "aux.rs")},
                "identity.json": {"bytes": 13, "sha256": module.sha_file(source / "identity.json")},
            }
            module.verify_unchanged_source_files(source, dest, rows, {"aux.rs", "identity.json"})
            with self.assertRaisesRegex(module.Refusal, "UNEXPECTED_SOURCE_DIFF:identity.json"):
                module.verify_unchanged_source_files(source, dest, rows, {"aux.rs"})


if __name__ == "__main__":
    unittest.main()
