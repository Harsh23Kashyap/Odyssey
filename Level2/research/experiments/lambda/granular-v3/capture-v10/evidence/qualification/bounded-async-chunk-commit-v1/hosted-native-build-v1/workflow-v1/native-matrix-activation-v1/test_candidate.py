import importlib.util,re,unittest,yaml
from pathlib import Path
HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location("matrix_candidate",HERE/"prepare_candidate.py");m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
class Tests(unittest.TestCase):
 def setUp(self):
  self.before=m.SOURCE.read_text();self.after=m.transform(self.before);self.a=yaml.load(self.before,Loader=yaml.BaseLoader);self.b=yaml.load(self.after,Loader=yaml.BaseLoader)
 def test_scope_and_bound(self):
  self.assertEqual(self.b["on"]["push"],{"branches":["codex/lambda-granular-v3-r10"],"paths":[m.CANONICAL]});self.assertEqual(set(self.b["on"]),{"push","workflow_dispatch"})
  self.assertEqual(self.b["jobs"]["native"]["strategy"],{"fail-fast":"false","max-parallel":"2","matrix":{"mode":["build","native-tests"]}})
  self.assertEqual(self.b["jobs"]["native"]["timeout-minutes"],"120");self.assertEqual(self.b["concurrency"]["cancel-in-progress"],"false")
 def test_pins_and_permissions_preserved(self):
  self.assertEqual(self.a["permissions"],self.b["permissions"])
  self.assertEqual(re.findall(r"uses: (.+)",self.before),re.findall(r"uses: (.+)",self.after))
  self.assertNotIn("AWS_ACCESS_KEY_ID",self.after);self.assertNotIn("AWS_SECRET_ACCESS_KEY",self.after)
 def test_steps_and_commands_preserved(self):
  aa=self.a["jobs"]["native"]["steps"];bb=self.b["jobs"]["native"]["steps"]
  self.assertEqual(len(aa),len(bb))
  for old,new in zip(aa,bb):
   self.assertEqual(old.get("name"),new.get("name"))
   expected=old.get("run")
   if expected and old.get("name")=="Validate the selected prior run identifier":
    expected=expected.replace('assert re.fullmatch(r"[0-9]{1,20}",os.environ["TOOLCHAIN_RUN_ID"]), "INVALID_TOOLCHAIN_RUN_ID"','assert os.environ["TOOLCHAIN_RUN_ID"]=="'+m.RUN+'", "INVALID_TOOLCHAIN_RUN_ID"')
   self.assertEqual(expected,new.get("run"))
  self.assertIn("--job-limit-seconds 7200 --finalization-reserve-seconds 600",self.after)
 def test_fixed_artifact_and_unique_output(self):
  self.assertNotIn("${{ inputs.",self.after)
  self.assertIn("name: hosted-native-toolchain-"+m.RUN,self.after);self.assertIn('run-id: "'+m.RUN+'"',self.after)
  self.assertIn("name: hosted-native-result-${{ github.run_id }}-${{ matrix.mode }}",self.after)
 def test_deterministic_candidate(self):
  self.assertEqual((HERE/"native-build-matrix-candidate.yml").read_text(),self.after)
if __name__=="__main__":unittest.main()
