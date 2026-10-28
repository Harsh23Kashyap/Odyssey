from __future__ import annotations

import importlib.util
from pathlib import Path
import unittest


SOURCE = Path(__file__).with_name("run_release_build.py")
spec = importlib.util.spec_from_file_location("run_release_build", SOURCE)
assert spec and spec.loader
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def valid_r2_result():
    return {
        "status": "NATIVE_TESTS_PASSED",
        "runner_sha256": module.EXPECTED_RESUME_RUNNER_SHA,
        "prior_r1_result_sha256": "r1-stop-result-pin",
        "candidate_manifest_sha256": module.EXPECTED_CANDIDATE_SHA,
        "candidate_file_count": 24479,
        "filter": "auxiliary::tests",
        "expected_pass_count": 14,
        "observed_pass_count": 14,
        "command": ["/Users/harshkashyap/.cargo/bin/cargo", "test", "--offline", "--locked",
                    "--features", "lambda", "--lib", "-j", "4", "auxiliary::tests", "--",
                    "--test-threads=1"],
        "returncode": 0,
        "stopped_for_disk_floor": False,
        "interrupted": False,
        "existing_cargo_target_dir": str(module.TARGET_DIR),
        "fresh_target_created": False,
        "r1_evidence_modified": False,
        "campaign_admission": False,
        "aws_calls": 0,
    }


class ReleaseBuildAdmissionTests(unittest.TestCase):
    def test_accepts_only_exactly_passing_pinned_r2_summary(self):
        module.validate_resume_result(valid_r2_result(), "r1-stop-result-pin")

    def test_rejects_wrong_runner_or_candidate(self):
        result = valid_r2_result()
        result["runner_sha256"] = "wrong"
        with self.assertRaisesRegex(module.Refusal, "NATIVE_TEST_R2_RESULT_INVALID"):
            module.validate_resume_result(result, "r1-stop-result-pin")
        result = valid_r2_result()
        result["candidate_manifest_sha256"] = "wrong"
        with self.assertRaisesRegex(module.Refusal, "NATIVE_TEST_R2_RESULT_INVALID"):
            module.validate_resume_result(result, "r1-stop-result-pin")

    def test_rejects_wrong_test_count_or_cache_replacement(self):
        result = valid_r2_result()
        result["observed_pass_count"] = 13
        with self.assertRaisesRegex(module.Refusal, "NATIVE_TEST_R2_RESULT_INVALID"):
            module.validate_resume_result(result, "r1-stop-result-pin")

    def test_elf_reader_requires_64_bit_little_endian_x86_64(self):
        import tempfile
        with tempfile.TemporaryDirectory(dir=module.HERE) as tmp:
            path = Path(tmp) / "synthetic-elf-header"
            header = bytearray(20)
            header[:4] = b"\x7fELF"
            header[4] = 2
            header[5] = 1
            header[18:20] = (62).to_bytes(2, "little")
            path.write_bytes(header)
            self.assertEqual(module.elf_architecture(path), "x86_64")
            header[18:20] = (183).to_bytes(2, "little")
            path.write_bytes(header)
            self.assertEqual(module.elf_architecture(path), "ELF_MACHINE_183")
        result = valid_r2_result()
        result["fresh_target_created"] = True
        with self.assertRaisesRegex(module.Refusal, "NATIVE_TEST_R2_RESULT_INVALID"):
            module.validate_resume_result(result, "r1-stop-result-pin")


if __name__ == "__main__":
    unittest.main()
