import copy,hashlib,importlib.util,json,os,subprocess,tempfile,unittest,yaml
from pathlib import Path
HERE=Path(__file__).resolve().parent;W=HERE.parent
s=importlib.util.spec_from_file_location("successor_verifier",HERE/"verify_bundle_v3_candidate.py");v=importlib.util.module_from_spec(s);s.loader.exec_module(v)
class HardeningTests(unittest.TestCase):
 def validate(self,mutate=None):
  inputs=json.loads((W/"workflow-inputs-v2.json").read_bytes());supp=inputs["native_test_supplement"]
  proof=json.loads((W/supp["remote_proof_path"]).read_bytes())
  if mutate:mutate(proof)
  with tempfile.TemporaryDirectory() as td:
   root=Path(td);p=root/"proof.json";p.write_text(json.dumps(proof))
   supp["remote_proof_sha256"]=hashlib.sha256(p.read_bytes()).hexdigest()
   response=root/"response.json";response.write_text(json.dumps({"ETag":supp["archive"]["etag"],"ContentLength":supp["archive"]["bytes"],"VersionId":supp["archive"]["version_id"]}))
   return v.validate_supplement(inputs,W/supp["manifest_path"],W/supp["review_path"],p,W/"native-test-supplement-v2/native-test-supplement.tar.gz",response,root/"out")
 def test_all_three_actual_proof_rows_pass(self):self.assertEqual(self.validate()["member_count"],3)
 def test_manifest_row_hash_refused_even_with_rebound_proof_pin(self):
  def mutate(p):p["objects"][1]["sha256"]="0"*64
  with self.assertRaisesRegex(v.BundleError,"TEST_REMOTE_LOCAL_JSON_BINDING"):self.validate(mutate)
 def test_review_row_size_refused_even_with_rebound_proof_pin(self):
  def mutate(p):p["objects"][2]["bytes"]+=1
  with self.assertRaisesRegex(v.BundleError,"TEST_REMOTE_LOCAL_JSON_BINDING"):self.validate(mutate)
 def test_missing_or_duplicate_proof_object_refused(self):
  with self.assertRaisesRegex(v.BundleError,"TEST_REMOTE_PROOF_OBJECT_SET"):self.validate(lambda p:p["objects"].pop())
  with self.assertRaisesRegex(v.BundleError,"TEST_REMOTE_PROOF_OBJECT_SET"):self.validate(lambda p:p["objects"].__setitem__(2,copy.deepcopy(p["objects"][1])))
 def test_policy_sha_refused_before_execution(self):
  with tempfile.TemporaryDirectory() as td:
   root=Path(td);p=root/"changed.py";sentinel=root/"executed"
   p.write_text("from pathlib import Path;Path("+repr(str(sentinel))+").write_text('bad')")
   with self.assertRaisesRegex(v.BundleError,"SOURCE_POLICY_SHA"):v.load_pinned_source_policy(p)
   self.assertFalse(sentinel.exists())
  self.assertTrue(callable(v.load_pinned_source_policy().checksum_coverage))
 def test_branch_guard_denies_other_refs_and_mismatched_variable(self):
  workflow=yaml.load((HERE/"native-workflow-successor-candidate.yml").read_text(),Loader=yaml.BaseLoader)
  guard=next(s for s in workflow["jobs"]["native"]["steps"] if s.get("name")=="Require approved branch and ref before source or secret use")
  def run(ref,branch=""):
   env={**os.environ,"ACTUAL_REF":ref,"CONFIGURED_BRANCH":branch}
   return subprocess.run(["bash","-e","-c",guard["run"]],env=env,stdout=subprocess.PIPE,stderr=subprocess.PIPE).returncode
  self.assertEqual(run("refs/heads/codex/lambda-granular-v3-r10"),0)
  self.assertNotEqual(run("refs/heads/main"),0);self.assertNotEqual(run("refs/tags/codex/lambda-granular-v3-r10"),0)
  self.assertNotEqual(run("refs/heads/codex/lambda-granular-v3-r10","other"),0)
 def test_exact_transfer_caps_and_unmodified_active_controls(self):
  text=(HERE/"native-workflow-successor-candidate.yml").read_text()
  self.assertIn("--max-filesize 70805521 --max-time 1800",text);self.assertIn("--max-filesize 14847 --max-time 300",text)
  self.assertIn("successor-hardening-v1/verify_bundle_v3_candidate.py",text)
  meta=json.loads((HERE/"candidate.json").read_bytes())
  repo=Path.cwd().parents[5]
  self.assertEqual(hashlib.sha256((repo/".github/workflows/edinburgh-granular-v3-native-build.yml").read_bytes()).hexdigest(),meta["active_workflow_sha256"])
  self.assertEqual(hashlib.sha256((W/"verify_bundle_v2.py").read_bytes()).hexdigest(),meta["active_verifier_sha256"])
if __name__=="__main__":unittest.main()
