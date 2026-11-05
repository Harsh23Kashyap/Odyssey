import hashlib, importlib.util, json, tempfile, unittest
from pathlib import Path

HERE=Path(__file__).resolve().parent
SPEC=importlib.util.spec_from_file_location("verify_bundle",HERE/"verify_bundle.py")
verify=importlib.util.module_from_spec(SPEC); SPEC.loader.exec_module(verify)
BASE=HERE.parent  # hosted-native-build-v1
EVIDENCE=HERE/"native-test-supplement"
ARCHIVE=BASE/"native-test-supplement-v1"/"native-test-supplement.tar.gz"

class BundleVerifierTests(unittest.TestCase):
    def test_real_remote_verified_supplement_roundtrips(self):
        inputs=json.loads((HERE/"workflow-inputs.json").read_text())
        with tempfile.TemporaryDirectory() as td:
            td=Path(td)
            resp=td/"get.json"
            resp.write_text(json.dumps({"ETag":inputs["native_test_supplement"]["archive"]["etag"],
                "ContentLength":inputs["native_test_supplement"]["archive"]["bytes"],
                "VersionId":inputs["native_test_supplement"]["archive"]["version_id"]}))
            out=verify.validate_supplement(inputs,
                EVIDENCE/"test-supplement-manifest.json",
                EVIDENCE/"root-test-supplement-review-v1.json",
                EVIDENCE/"remote-proof-v1.json",
                ARCHIVE,resp,td/"extract")
            self.assertEqual(out["member_count"],3)
            manifest=json.loads((EVIDENCE/"test-supplement-manifest.json").read_text())
            for row in manifest["members"]:
                path=td/"extract"/row["path"]
                self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(),row["sha256"])
            self.assertTrue((td/"extract"/"python/trace_reader.py").is_file())

    def test_tampered_archive_bytes_refused(self):
        inputs=json.loads((HERE/"workflow-inputs.json").read_text())
        with tempfile.TemporaryDirectory() as td:
            td=Path(td); damaged=td/"damaged.tar.gz"
            damaged.write_bytes(ARCHIVE.read_bytes()[:-1]+bytes([ARCHIVE.read_bytes()[-1]^1]))
            resp=td/"get.json"
            resp.write_text(json.dumps({"ETag":inputs["native_test_supplement"]["archive"]["etag"],
                "ContentLength":inputs["native_test_supplement"]["archive"]["bytes"],
                "VersionId":inputs["native_test_supplement"]["archive"]["version_id"]}))
            with self.assertRaisesRegex(verify.BundleError,"TEST_ARCHIVE_IDENTITY"):
                verify.validate_supplement(inputs,EVIDENCE/"test-supplement-manifest.json",
                    EVIDENCE/"root-test-supplement-review-v1.json",
                    EVIDENCE/"remote-proof-v1.json",
                    damaged,resp,td/"extract")

    def test_source_authority_uses_fixed_inputs_and_approved_receipts(self):
        inputs=verify.validate_source_authority(HERE/"workflow-inputs.json",
            HERE/"root-build-source-input-review-v1.json",HERE/"independent-remote-member-audit-v1.json")
        self.assertFalse(inputs["workflow_policy"]["campaign_admission"])
        self.assertFalse(inputs["workflow_policy"]["lambda_invoked"])

    def test_workflow_inputs_are_fixed_digest(self):
        with self.assertRaisesRegex(verify.BundleError,"JSON_SHA256_MISMATCH"):
            verify.read_bounded_json(HERE/"workflow-inputs.json","0"*64)

if __name__=="__main__": unittest.main()
