from __future__ import annotations

import importlib.util
from pathlib import Path
import unittest
from unittest import mock


SOURCE = Path(__file__).with_name("run_native_tests_resume.py")
spec = importlib.util.spec_from_file_location("run_native_tests_resume", SOURCE)
assert spec and spec.loader
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class ResumeRunnerTests(unittest.TestCase):
    def test_actual_r1_receipt_is_only_a_disk_stop_without_test_summary(self):
        result, result_sha = module.validate_prior_stop()
        self.assertEqual(result_sha, module.R1_RESULT_SHA)
        self.assertTrue(result["stopped_for_disk_floor"])
        self.assertIsNone(result["tests"][0]["observed_pass_count"])
        self.assertEqual(result["tests"][0]["returncode"], -2)

    def test_r2_is_distinct_and_uses_the_existing_r1_candidate_attempt(self):
        self.assertEqual(module.R2_DIR.parent, module.ATTEMPT_ROOT)
        self.assertEqual(module.TARGET_DIR.parent, module.ATTEMPT_ROOT)
        self.assertIn("native-tests-r2", str(module.R2_DIR))
        self.assertIn("cargo-target", str(module.TARGET_DIR))
        self.assertNotEqual(module.R2_DIR, module.R1_RESULT.parent)

    def test_unpinned_native_runner_is_rejected_before_import(self):
        with mock.patch.object(module, "NATIVE_RUNNER_SHA", "0" * 64):
            with self.assertRaisesRegex(module.Refusal, "NATIVE_RUNNER_PIN_MISMATCH_BEFORE_IMPORT"):
                module.load_native_module()


if __name__ == "__main__":
    unittest.main()
