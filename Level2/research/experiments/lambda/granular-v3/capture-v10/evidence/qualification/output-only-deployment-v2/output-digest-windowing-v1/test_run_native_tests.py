from __future__ import annotations

import importlib.util
from pathlib import Path
import unittest


SOURCE = Path(__file__).with_name("run_native_tests.py")
spec = importlib.util.spec_from_file_location("run_native_tests", SOURCE)
assert spec and spec.loader
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class NativeTestRunnerTests(unittest.TestCase):
    def test_expected_filters_include_digest_and_edge_contracts(self):
        self.assertEqual(module.TESTS, (("auxiliary::tests", 14),))

    def test_pass_count_parser_rejects_missing_or_nonpassing_summary(self):
        self.assertEqual(module.parse_passes("test result: ok. 14 passed; 0 failed;"), 14)
        self.assertEqual(module.parse_passes("noise only"), None)
        self.assertEqual(module.parse_passes("test result: FAILED. 13 passed; 1 failed;"), None)

    def test_external_target_and_lambda_paths_share_candidate_attempt(self):
        attempt, logs, target, lambda_dir = module.output_paths("a" * 64)
        self.assertEqual(target.parent, attempt)
        self.assertEqual(logs.parent, attempt)
        self.assertEqual(lambda_dir.parent, attempt)
        self.assertEqual(attempt.parts[-2:], ("a" * 64, "attempt-1"))
        self.assertNotEqual(target, module.CAPTURE / "target")


if __name__ == "__main__":
    unittest.main()
