import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).with_name("assemble.py")
spec = importlib.util.spec_from_file_location("archive_identity_assembler", SCRIPT)
assembler = importlib.util.module_from_spec(spec)
spec.loader.exec_module(assembler)


class ArchiveAssemblerTests(unittest.TestCase):
    def test_archive_key_must_bind_exact_namespace_scenario_run_and_manifest(self):
        prefix = "campaigns/lambda-granular-v3-capture-r10/qualification/warm-output-preservation-template-v1"
        key = prefix + "/v1/on-fresh1/on-fresh1-run001/" + "a" * 32 + "/" + "b" * 64 + "/output.tar.gz"
        self.assertTrue(assembler._archive_key_ok(key, prefix, "on-fresh1", "on-fresh1-run001", "b" * 64))
        self.assertFalse(assembler._archive_key_ok(key, prefix, "off-fresh1", "on-fresh1-run001", "b" * 64))
        self.assertFalse(assembler._archive_key_ok(key, prefix, "on-fresh1", "on-fresh1-run001", "c" * 64))
        self.assertFalse(assembler._archive_key_ok(key.replace("warm-output-preservation-template-v1", "arbitrary"), prefix, "on-fresh1", "on-fresh1-run001", "b" * 64))

    def test_proof_discovery_requires_one_full_get_match(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            attempt = root / "runs" / "job" / "a1"
            attempt.mkdir(parents=True)
            proof = {"status": "REMOTE_ARCHIVE_ALL_MEMBERS_AND_COMPRESSED_SHA_VERIFIED",
                     "range": "FULL_GET", "single_full_get": True, "bucket": "b", "key": "k",
                     "manifest_file_sha256": "m" * 64, "root_review_sha256": "r" * 64,
                     "scenario_id": "on-fresh1", "run_id": "job", "source_retained": True}
            (attempt / "remote-proof.json").write_text(json.dumps(proof))
            found = assembler._find_one_proof(root, "runs/job", bucket="b", key="k",
                manifest_file_sha="m" * 64, review_sha="r" * 64, scenario="on-fresh1", run_id="job")
            self.assertEqual(found, "runs/job/a1/remote-proof.json")
            proof["range"] = "RANGE_GET"
            (attempt / "remote-proof.json").write_text(json.dumps(proof))
            with self.assertRaisesRegex(assembler.Refusal, "PROOF_CANDIDATE_COUNT:.*:0"):
                assembler._find_one_proof(root, "runs/job", bucket="b", key="k",
                    manifest_file_sha="m" * 64, review_sha="r" * 64, scenario="on-fresh1", run_id="job")

    def test_directory_walk_rejects_reserved_and_symlink_ancestors(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "ns").mkdir()
            self.assertEqual(assembler._new_output_path(root, "ns", "ns/run-001"), root.resolve() / "ns" / "run-001")
            with self.assertRaisesRegex(assembler.Refusal, "OUTPUT_DIRECTORY_OUTSIDE_ASSEMBLER_NAMESPACE"):
                assembler._new_output_path(root, "ns", "ns/sealed-reserve/run-002")
            outside = Path(td) / "outside"
            outside.mkdir()
            (root / "ns" / "linked").symlink_to(outside, target_is_directory=True)
            with self.assertRaisesRegex(assembler.Refusal, "DIRECTORY_COMPONENT_UNSAFE"):
                assembler._new_output_path(root, "ns", "ns/linked/run-003")

    def test_duplicate_matching_run_proofs_are_ambiguous(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            proof = {"status": "REMOTE_ARCHIVE_ALL_MEMBERS_AND_COMPRESSED_SHA_VERIFIED",
                     "range": "FULL_GET", "single_full_get": True, "bucket": "b", "key": "k",
                     "source_retained": True}
            for name in ("run-a", "run-b"):
                attempt = root / "runs" / "job" / name
                attempt.mkdir(parents=True)
                (attempt / "remote-proof.json").write_text(json.dumps(proof))
            with self.assertRaisesRegex(assembler.Refusal, "PROOF_CANDIDATE_COUNT:.*:2"):
                assembler._find_one_proof(root, "runs/job", bucket="b", key="k")

    def test_expected_raw_archive_set_is_exactly_ten(self):
        self.assertEqual(len(assembler.REQUIRED_RAW_ARCHIVE_IDS), 10)
        self.assertIn("q6-actual-bootstrap-run003", assembler.REQUIRED_RAW_ARCHIVE_IDS)
        self.assertIn("collector-sink-run001", assembler.REQUIRED_RAW_ARCHIVE_IDS)
        self.assertEqual(assembler.REQUIRED_RAW_ARCHIVE_IDS - {"q6-actual-bootstrap-run003", "on-warm20-run007"}, {
            "off-warm20-run001", "on-fresh1-run001", "on-fresh2-run001", "off-fresh1-run001",
            "off-fresh2-run001", "failed-tracecap-run001", "tracecap-run002", "collector-sink-run001"})
        self.assertEqual(assembler.RAW_PLAN_RUN_IDS["failed-tracecap-run001"], "failure-trace_cap-run001")
        self.assertEqual(assembler.RAW_PLAN_RUN_IDS["tracecap-run002"], "failure-trace_cap-run002")
        self.assertEqual(assembler.RAW_PLAN_RUN_IDS["collector-sink-run001"], "failure-collector_sink_failure-run001")

    def test_fault_archive_key_uses_manifest_file_digest_when_review_digest_differs(self):
        prefix = "campaigns/lambda-granular-v3-capture-r10/qualification/fault-diagnostic-output-preservation-v1"
        raw_sha = "a" * 64
        review_sha = "b" * 64
        key = prefix + "/v1/failure-trace_cap/tracecap-run002/" + "c" * 32 + "/" + raw_sha + "/output.tar.gz"
        self.assertTrue(assembler._archive_key_ok(key, prefix, "failure-trace_cap", "tracecap-run002", raw_sha))
        self.assertFalse(assembler._archive_key_ok(key, prefix, "failure-trace_cap", "tracecap-run002", review_sha))


if __name__ == "__main__":
    unittest.main()
