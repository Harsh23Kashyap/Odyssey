import importlib.util
import json
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

SCRIPT = Path(__file__).with_name("assemble.py")
spec = importlib.util.spec_from_file_location("archive_identity_assembler", SCRIPT)
assembler = importlib.util.module_from_spec(spec)
spec.loader.exec_module(assembler)


class ArchiveAssemblerTests(unittest.TestCase):

    def test_assemble_emits_verified_global_identity_and_refuses_candidate_mismatch(self):
        source_sha = "a"*64
        build_sha = "b"*64
        global_doc = {"source_freeze":{"sha256":source_sha},"build_manifest":{"sha256":build_sha}}
        global_row = {"path":assembler.GLOBAL_MANIFEST_REL,"bytes":1,"sha256":"23c9602f9eaaba93b33e8f5b2186acba50234de6ca045e3e5ed75f30da5df961"}
        class FakeValidator:
            def __init__(self): self.seen = None
            def validate(self, manifest, fixture_mode=False):
                self.seen = manifest
                return {"candidate_status":"PENDING_EVIDENCE_OR_VALIDATION",
                    "canonical_receipt_written":False,"main_campaign_admitted":False}
        def invoke(root, candidate, output_rel, validator):
            namespace = root/"assembler-namespace"
            namespace.mkdir(exist_ok=True)
            candidate_rel = "candidate-fixture.json"
            def json_reader(_root, rel):
                if rel == candidate_rel: return candidate
                if rel == assembler.GLOBAL_MANIFEST_REL: return global_doc
                raise AssertionError("unexpected fixture JSON path: "+rel)
            with patch.object(assembler,"HERE",namespace), \
                 patch.object(assembler,"_raw_plan_metadata",return_value=None), \
                 patch.object(assembler,"_load_validator",return_value=validator), \
                 patch.object(assembler,"_json",side_effect=json_reader), \
                 patch.object(assembler,"_row",return_value=global_row), \
                 patch.object(assembler,"_selected_shards",return_value=[{"shard_index":i} for i in range(36)]), \
                 patch.object(assembler,"_control_descriptors",return_value=({"index":global_row,"index_doc":{}},[{"part":0},{"part":1}])), \
                 patch.object(assembler,"_raw_archives",return_value=[{"archive_id":str(i)} for i in range(10)]):
                return assembler.assemble(root,candidate_rel,output_rel)
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            good = {"schema":"current-local-candidate-input-v1",
                "identity":{"source_freeze_sha256":source_sha,"build_manifest_sha256":build_sha},
                "categories":{"archive_identity":{"reports":[]}}}
            validator = FakeValidator()
            result = invoke(root,good,"assembler-namespace/success",validator)
            closure_path = root/result["closure_path"]
            closure = json.loads(closure_path.read_text())
            self.assertEqual(closure["source_freeze_sha256"],source_sha)
            self.assertEqual(closure["build_manifest_sha256"],build_sha)
            row = validator.seen["categories"]["archive_identity"]["reports"][0]
            self.assertEqual(row["path"],result["closure_path"])
            self.assertEqual(row["sha256"],assembler._sha(closure_path))
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            wrong = {"schema":"current-local-candidate-input-v1",
                "identity":{"source_freeze_sha256":source_sha,"build_manifest_sha256":"d"*64},
                "categories":{"archive_identity":{"reports":[]}}}
            with self.assertRaisesRegex(assembler.Refusal,"CANDIDATE_GLOBAL_ARTIFACT_IDENTITY_MISMATCH"):
                invoke(root,wrong,"assembler-namespace/mismatch",FakeValidator())
            self.assertFalse((root/"assembler-namespace"/"mismatch").exists())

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


    def test_control_destination_uses_selected_shard_v2_prefix_once(self):
        def fixture(root, duplicate_v2):
            expected = {
                "candidate-v2-control-metadata-part-a": (
                    "evidence/qualification/filesystem-device-rebind-v1/control-closure-v4/manifest-part-a.json",
                    "evidence/qualification/selected-shard-archive-v2/reviews/control-v4-part-a/index.json",
                    "evidence/qualification/selected-shard-archive-v2/reviews/control-v4-part-a/root-review.json"),
                "candidate-v2-control-metadata-part-b": (
                    "evidence/qualification/filesystem-device-rebind-v1/control-closure-v4/manifest-part-b.json",
                    "evidence/qualification/selected-shard-archive-v2/reviews/control-v4-part-b/index.json",
                    "evidence/qualification/selected-shard-archive-v2/reviews/control-v4-part-b/root-review.json")}
            rows = []
            for part_id, (manifest_rel, review_index_rel, review_rel) in expected.items():
                manifest_path = root / manifest_rel
                manifest_path.parent.mkdir(parents=True, exist_ok=True)
                manifest_path.write_text(json.dumps({"schema":"fixture-part","rows":[]}))
                manifest_sha = assembler._sha(manifest_path)
                prefix = assembler.SELECTED_PREFIX + ("/v2/" if duplicate_v2 else "/")
                destination_key = prefix + "control/" + part_id + "/" + "a" * 64 + ".tar.gz"
                rows.append({"part_id":part_id,"manifest_path":manifest_rel,
                    "review_index_path":review_index_rel,"destination_bucket":assembler.EXPECTED_ACCOUNT_BUCKET,
                    "destination_key":destination_key,"manifest_sha256":manifest_sha,
                    "file_count":0,"source_bytes":0})
            index = {"schema":"filesystem-device-rebind-control-v4-index-v1",
                "status":"LOCAL_TWO_PART_CONTROL_CLOSURE_NOT_ARCHIVED","main_campaign_admitted":False,
                "cloud_called":False,"transition_receipt":{"path":"evidence/qualification/filesystem-device-rebind-v1/device-transition-receipt-v1.json",
                "sha256":"1a23fc11ecb1a606483e23e7494c7f73ac60a76f8c69dc8c73d0d946a2c4ec93"},
                "parts":rows}
            index_path = root / assembler.CONTROL_MANIFEST_REL
            index_path.parent.mkdir(parents=True, exist_ok=True)
            index_path.write_text(json.dumps(index))
            index_sha = assembler._sha(index_path)
            for row in rows:
                review_rel = expected[row["part_id"]][2]
                review_path = root / review_rel
                review_path.parent.mkdir(parents=True, exist_ok=True)
                review = {"status":"ROOT_APPROVED_SELECTED_SHARD_ARCHIVE_V2",
                    "shard_id":row["part_id"],"control_index_path":assembler.CONTROL_MANIFEST_REL,
                    "control_index_sha256":index_sha,"control_part_id":row["part_id"],
                    "control_review_index_path":row["review_index_path"],
                    "destination_bucket":row["destination_bucket"],"destination_key":row["destination_key"]}
                review_path.write_text(json.dumps(review))
                review_sha = assembler._sha(review_path)
                review_index_path = root / row["review_index_path"]
                review_index_path.parent.mkdir(parents=True, exist_ok=True)
                review_index = {"schema":"filesystem-device-rebind-control-v4-part-review-index-v1",
                    "status":"ROOT_REVIEWED_CONTROL_V4_PART_NOT_UPLOADED","part_id":row["part_id"],
                    "manifest_path":row["manifest_path"],"manifest_sha256":row["manifest_sha256"],
                    "root_review_path":review_rel,"root_review_sha256":review_sha,
                    "control_index_path":assembler.CONTROL_MANIFEST_REL,"control_index_sha256":index_sha,
                    "destination_bucket":row["destination_bucket"],"destination_key":row["destination_key"],
                    "file_count":row["file_count"],"source_bytes":row["source_bytes"],
                    "cloud_called":False,"main_campaign_admitted":False}
                review_index_path.write_text(json.dumps(review_index))
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            fixture(root, duplicate_v2=False)
            _, states = assembler._control_descriptors(root, require_proofs=False)
            self.assertEqual([x["proof_state"] for x in states], ["MISSING","MISSING"])
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            fixture(root, duplicate_v2=True)
            with self.assertRaisesRegex(assembler.Refusal, "CONTROL_INDEX_PATH_OR_DESTINATION_MISMATCH"):
                assembler._control_descriptors(root, require_proofs=False)



if __name__ == "__main__":
    unittest.main()
