"""Active corrected source selection and actual source authority integration tests."""
import hashlib,importlib.util,json,tempfile,unittest
from pathlib import Path
HERE=Path(__file__).resolve().parent
def module(name,path):
 spec=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
gate=module("corrected_workflow_gate",HERE/"workflow_gate_v2.py")
driver=module("corrected_native_driver",HERE/"build_native_driver_v3.py")
class CorrectedSourcePipelineTests(unittest.TestCase):
 def test_actual_corrected_source_authority_and_driver(self):
  inputs=gate.candidate();src=inputs["source"]
  self.assertEqual(src["candidate_manifest_sha256"],"54d22f729c00594b08b956d4d877e61ef49f65678bf9c38cccebf9d9a11f458a")
  self.assertEqual((src["expected_members"],src["expected_source_bytes"]),(24408,438547105))
  manifest=HERE/src["candidate_manifest_path"];review=HERE/src["root_input_review_path"]
  root=HERE.parents[4]
  result=driver.inspect_source(root,manifest,src["candidate_manifest_sha256"],review,src["root_input_review_sha256"])
  self.assertEqual(result["path_count"],24408);self.assertEqual(result["path_bytes"],438547105)
  self.assertFalse(inputs["workflow_policy"]["campaign_admission"]);self.assertFalse(inputs["workflow_policy"]["lambda_invoked"])
 def test_actual_v2_supplement_public_verification_and_install_no_overwrite(self):
  bundle=module("corrected_supplement_verifier",HERE/"verify_bundle_v2.py")
  installer=module("corrected_supplement_installer",HERE/"install_supplement.py")
  inputs=json.loads((HERE/"workflow-inputs-v2.json").read_bytes());supp=inputs["native_test_supplement"]
  with tempfile.TemporaryDirectory() as td:
   root=Path(td);response=root/"response.json"
   response.write_text(json.dumps({"ETag":supp["archive"]["etag"],"ContentLength":supp["archive"]["bytes"],"VersionId":supp["archive"]["version_id"]}))
   extracted=root/"extracted"
   bundle.validate_supplement(inputs,HERE/supp["manifest_path"],HERE/supp["review_path"],HERE/supp["remote_proof_path"],HERE/"native-test-supplement-v2/native-test-supplement.tar.gz",response,extracted)
   source=root/"source";source.mkdir()
   result=installer.install(source,extracted,HERE/supp["manifest_path"],supp["manifest_sha256"],root/"install.json")
   self.assertEqual(len(result["members"]),3)
   for row in result["members"]:self.assertEqual(hashlib.sha256((source/row["path"]).read_bytes()).hexdigest(),row["sha256"])
   with self.assertRaises(FileExistsError):installer.install(source,extracted,HERE/supp["manifest_path"],supp["manifest_sha256"],root/"second-install.json")
 def test_active_workflow_selects_corrected_entrypoints_and_bounded_matrix(self):
  import yaml
  text=(HERE/"workflows/native-build-candidate.yml").read_text();data=yaml.load(text,Loader=yaml.BaseLoader)
  self.assertEqual(data["on"]["push"],{"branches":["codex/lambda-granular-v3-r10"],"paths":[".github/workflows/edinburgh-granular-v3-native-build.yml"]})
  self.assertEqual(data["jobs"]["native"]["strategy"]["matrix"]["mode"],["build","native-tests"])
  self.assertEqual(data["jobs"]["native"]["strategy"]["max-parallel"],"2");self.assertEqual(data["jobs"]["native"]["timeout-minutes"],"120")
  for new in ("workflow_gate_v2.py","workflow-inputs-v2.json","verify_bundle_v2.py","build_native_driver_v3.py","source-closure-v2/candidate-manifest-v2.json","native-test-supplement-v2/test-supplement-manifest.json"):self.assertIn(new,text)
  for stale in ("--expected-bytes 70794994","--expected-bytes 14758","build_native_driver_v2.py","--source-manifest-sha256 076218"):self.assertNotIn(stale,text)
  self.assertIn("--finalization-reserve-seconds 600",text);self.assertIn("driver_timeout=5100",text);self.assertIn("driver_timeout=5400",text)
if __name__=="__main__":unittest.main()
