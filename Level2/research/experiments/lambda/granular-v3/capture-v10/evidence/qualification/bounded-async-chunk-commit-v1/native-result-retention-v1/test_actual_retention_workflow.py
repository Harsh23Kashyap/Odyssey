import hashlib,importlib.util,json,subprocess,unittest,yaml
from pathlib import Path
HERE=Path(__file__).resolve().parent
s=importlib.util.spec_from_file_location("retention",HERE/"retain_native_result.py");m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
class ActualRetentionWorkflowTests(unittest.TestCase):
 def test_both_drafts_bind_exact_observed_artifacts_without_execution(self):
  meta=json.loads((HERE/"artifact-metadata-snapshot.json").read_bytes())
  for mode in ("build","native-tests"):
   c=json.loads((HERE/mode/"contract.json").read_bytes());a=next(a for a in meta["artifacts"] if a["name"]==c["artifact_name"])
   self.assertTrue(c["execution_authorized"]);review=json.loads((HERE/mode/"root-review.json").read_bytes());self.assertEqual(review["contract_sha256"],hashlib.sha256((HERE/mode/"contract.json").read_bytes()).hexdigest());self.assertEqual(review["runner_sha256"],m.sha(HERE/"retain_native_result.py")[0]);self.assertEqual(c["artifact_id"],a["id"]);self.assertEqual(c["artifact_sha256"],a["digest"].split(":",1)[1]);self.assertEqual(c["artifact_bytes"],a["size_in_bytes"]);self.assertEqual(c["head_sha"],a["workflow_run"]["head_sha"])
   permitted=dict(c);permitted["execution_authorized"]=True;m.validate_contract(permitted)
 def test_scoped_sequential_workflow_and_unique_metadata_outputs(self):
  text=(HERE/"workflow-candidate.yml").read_text();w=yaml.load(text,Loader=yaml.BaseLoader)
  self.assertEqual(w["on"]["push"],{"branches":["codex/lambda-granular-v3-r10"],"paths":[".github/workflows/edinburgh-granular-v3-native-result-retention.yml"]})
  self.assertEqual(w["permissions"],{"actions":"read","contents":"read"})
  job=w["jobs"]["retain"];self.assertEqual(job["if"],"$"+"{{ github.ref == 'refs/heads/codex/lambda-granular-v3-r10' }}");self.assertEqual(job["timeout-minutes"],"20");self.assertEqual(job["strategy"]["max-parallel"],"1")
  self.assertEqual([r["mode"] for r in job["strategy"]["matrix"]["include"]],["build","native-tests"])
  self.assertTrue(all(r["review_sha256"]==hashlib.sha256((HERE/r["mode"]/"root-review.json").read_bytes()).hexdigest() for r in job["strategy"]["matrix"]["include"]))
  checkout=job["steps"][0];self.assertEqual(checkout["with"]["sparse-checkout-cone-mode"],"false");self.assertEqual(len(checkout["with"]["sparse-checkout"].splitlines()),3)
  self.assertNotIn("AWS_ACCESS_KEY_ID",text);self.assertNotIn("AWS_SECRET_ACCESS_KEY",text)
  upload=job["steps"][-1];self.assertIn("$"+"{{ matrix.mode }}",upload["with"]["name"]);self.assertIn("native-result-metadata-",upload["with"]["path"]);self.assertNotIn("native-result.zip",upload["with"]["path"])
  for step in job["steps"]:
   if "run" in step:self.assertEqual(subprocess.run(["bash","-n"],input=step["run"],text=True,capture_output=True).returncode,0)
 def test_reused_implementations_still_exact_pinned_bytes(self):
  self.assertEqual(m.sha(m.TRANSPORT)[0],m.TRANSPORT_SHA);self.assertEqual(m.sha(m.DOWNLOADER)[0],m.DOWNLOADER_SHA)
if __name__=="__main__":unittest.main()
