import hashlib
import importlib.util
import json
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[4]
HERE = Path(__file__).resolve().parent
FIXED = "152287c6900f2f83cfe1113a3524a2895edfda0bc880a30f1d6a152e6d2338fc"
BUNDLE = HERE / "input-bundle-faultfix-v1"
MANIFEST = "867b2e6aab9df1205fbb0f9edaba358629f2ca8d40efa0e2888b727c848dea25"
class FaultRecoveryBindings(unittest.TestCase):
 def test_fixed_bundle_and_original_immutable(self):
  m=json.loads((BUNDLE/"input-manifest.json").read_text())
  self.assertEqual(hashlib.sha256((BUNDLE/"input-manifest.json").read_bytes()).hexdigest(),MANIFEST)
  self.assertEqual(m["fault_harness_source_sha256"],FIXED)
  original=ROOT/"evidence/qualification/repaired-instrument-warm-protocol-v2/input-bundle-actual-v7/input-manifest.json"
  self.assertEqual(hashlib.sha256(original.read_bytes()).hexdigest(),"12d6c206f1206f8b7399ce7d4672373724e65013b3570acba6f6c79a43eae11d")
 def test_run_matrix_faults_are_one_round_fresh(self):
  spec=importlib.util.spec_from_file_location("fault_run_matrix",BUNDLE/"run_matrix.py")
  module=importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
  scenarios={s["id"]:s for s in module.scenarios()}
  for name in ("failure-trace_cap","failure-collector_sink_failure"):
   self.assertEqual(scenarios[name]["rounds"],1)
   self.assertIs(scenarios[name]["fresh_process"],True)
   self.assertEqual(scenarios[name]["trace_mode"],"on")
 def test_recipes_bind_run_ids_and_fixed_bundle(self):
  for name in ("prepare-failure-trace_cap-run002-faultfix-v1.py","prepare-failure-collector_sink_failure-run001-faultfix-v1.py"):
   text=(HERE/name).read_text()
   self.assertIn("input-bundle-faultfix-v1",text)
   self.assertIn(MANIFEST,text)
   self.assertIn(FIXED,text)
   self.assertIn("fresh_process=True",text)
  self.assertIn("failure-trace_cap-run002-work",(HERE/"prepare-failure-trace_cap-run002-faultfix-v1.py").read_text())
  self.assertIn("failure-collector_sink_failure-run001-work",(HERE/"prepare-failure-collector_sink_failure-run001-faultfix-v1.py").read_text())
 def test_isolated_assessor_accepts_exact_fixture_and_retains_sink_gate(self):
  path=HERE/"assess_warm_run_faultfix_v1.py"
  text=path.read_text()
  self.assertIn(FIXED,text)
  self.assertIn("failure-collector_sink_failure",text)
  self.assertIn('report.get("fixture_sha256") in {CURRENT_V4_FIXTURE, FAULTFIX_V1_FIXTURE} and report.get("fault_case") == "collector_sink_failure"',text)
  self.assertIn("WARM = HERE.parents[3]",text)
  self.assertIn('failure_reasons.append("HELPER_MEMORY_CAP_EVIDENCE_INCOMPLETE")',text)
if __name__ == "__main__": unittest.main()
