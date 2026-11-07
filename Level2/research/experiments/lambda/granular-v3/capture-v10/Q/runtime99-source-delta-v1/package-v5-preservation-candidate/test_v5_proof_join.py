from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent


def import_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError("MODULE_IMPORT")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


finalizer = import_module(
    "runtime99_v5_finalizer_tested",
    HERE / "finalize_runtime99_source_package_v6_candidate.py")
uploader = import_module(
    "runtime99_v5_uploader_tested",
    HERE / "preserve_runtime99_source_package_v5_candidate.py")


class V5ProofJoinTests(unittest.TestCase):
    def test_progress_proof_contains_every_false_scope_flag_and_actual_member_counts(self):
        uploader_path = Path(uploader.__file__).resolve().relative_to(uploader.ROOT).as_posix()
        rows = [
            {"path": uploader.REVIEW_REL, "bytes": 10, "sha256": "a" * 64},
            {"path": uploader_path, "bytes": 20, "sha256": "b" * 64},
        ]
        local = {
            "descriptor_ref": {"sha256": "c" * 64},
            "manifest_ref": {"sha256": "d" * 64},
            "audit_ref": {"sha256": "e" * 64},
            "archive_ref": {"sha256": "f" * 64, "bytes": 27_230_756},
            "source_freeze_sha256": "1" * 64,
            "build_manifest_sha256": "2" * 64,
            "member_count": 76,
            "parent_v4_member_count": 80,
            "raw_bytes": 41_578_237,
            "proof_coverage": {"parent_v4_closure_ref": {"sha256": "3" * 64}},
        }
        proof = uploader.make_state("4" * 64, local, rows)
        review = {flag: False for flag in finalizer.FALSE_FLAGS}
        finalizer.verify_non_admission_flags(review, proof)
        self.assertEqual(proof["local_member_count"], 76)
        self.assertEqual(proof["parent_v4_member_count"], 80)
        self.assertEqual(proof["max_script_seconds"], 1800)

    def test_missing_or_true_scope_flag_fails_finalizer_join(self):
        for flag in finalizer.FALSE_FLAGS:
            with self.subTest(missing_proof=flag):
                review = {key: False for key in finalizer.FALSE_FLAGS}
                proof = {key: False for key in finalizer.FALSE_FLAGS}
                proof.pop(flag)
                with self.assertRaisesRegex(ValueError, "NON_ADMISSION_FLAG"):
                    finalizer.verify_non_admission_flags(review, proof)
            with self.subTest(true_review=flag):
                review = {key: False for key in finalizer.FALSE_FLAGS}
                proof = {key: False for key in finalizer.FALSE_FLAGS}
                review[flag] = True
                with self.assertRaisesRegex(ValueError, "NON_ADMISSION_FLAG"):
                    finalizer.verify_non_admission_flags(review, proof)


if __name__ == "__main__":
    unittest.main()
