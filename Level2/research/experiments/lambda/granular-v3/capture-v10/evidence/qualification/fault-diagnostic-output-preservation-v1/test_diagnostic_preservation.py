import os,subprocess,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch

HERE=Path(__file__).resolve().parent
ROOT=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(HERE))
import prepare_diagnostic,preserve_diagnostic
from test_archive_core import FakeS3

class DiagnosticPreservationTests(unittest.TestCase):
 def test_both_fixed_fault_outputs_keep_successful_diagnostic_and_incomplete_trace(self):
  with tempfile.TemporaryDirectory() as td:
   for key,fault_type in [("trace_cap","TRACE_CAP"),("collector_sink_failure","COLLECTOR_SINK_FAILURE")]:
    out,manifest=prepare_diagnostic.prepare(ROOT,Path(td)/key,key)
    self.assertEqual(manifest["terminal"]["classification"],"PASSED_DIAGNOSTIC_ONLY_WITH_TYPED_INCOMPLETE_TRACE")
    self.assertEqual(manifest["terminal"]["trace_failure_type"],fault_type)
    self.assertTrue(manifest["terminal"]["trace_triggered"])
    self.assertFalse(manifest["terminal"]["worker_trace_complete"])
    self.assertEqual(manifest["independent_assessment"]["status"],"PASSED_DIAGNOSTIC_ONLY")
    self.assertEqual(manifest["independent_assessment"]["action_id"],prepare_diagnostic.config_for_run(manifest["run_id"])["assessor_action"])
    self.assertFalse(manifest["main_admission"]);self.assertFalse(manifest["archive_created"])
    self.assertFalse((out/"root-review.json").exists())
    self.assertGreater(manifest["selected_count"],4)
    self.assertEqual(manifest["selected_scope"],prepare_diagnostic.SELECTED_SCOPE)

 def test_wrong_typed_fault_is_rejected_for_each_fixed_output(self):
  for key in prepare_diagnostic.CONFIGS:
   cfg=dict(prepare_diagnostic.CONFIGS[key])
   cfg["failure_type"]="TRACE_CAP" if cfg["failure_type"]!="TRACE_CAP" else "COLLECTOR_SINK_FAILURE"
   with self.subTest(key=key):
    with self.assertRaisesRegex(prepare_diagnostic.PreparationError,"TYPED_FAILURE_TERMINAL"):
     prepare_diagnostic.verify_output(ROOT,ROOT/cfg["source_rel"],cfg)

 def test_archive_requires_independent_review_before_s3(self):
  s3=FakeS3()
  with tempfile.TemporaryDirectory() as td, patch.object(
    prepare_diagnostic,"verify_reviewed_inventory",side_effect=prepare_diagnostic.PreparationError("ROOT_REVIEW_BINDING")
  ):
   with self.assertRaisesRegex(prepare_diagnostic.PreparationError,"ROOT_REVIEW_BINDING"):
    preserve_diagnostic.archive_diagnostic(s3=s3,manifest_path=Path(td)/"manifest.json",
     review_path=Path(td)/"root-review.json",root=ROOT,run_dir=Path(td)/"run",
     headroom=lambda:10**12)
   self.assertEqual(s3.created,[])

 def test_writer_cli_imports_pinned_archive_core_without_pythonpath(self):
  env=os.environ.copy();env.pop("PYTHONPATH",None)
  result=subprocess.run([sys.executable,str(HERE/"preserve_diagnostic.py"),"--help"],
   cwd=ROOT,env=env,text=True,capture_output=True,timeout=10)
  self.assertEqual(result.returncode,0,result.stderr)
  self.assertIn("--execute-reviewed",result.stdout)

 def test_unknown_run_or_scenario_is_rejected(self):
  with self.assertRaisesRegex(prepare_diagnostic.PreparationError,"SCENARIO_NOT_IN_FIXED_FAULT_ALLOWLIST"):
   prepare_diagnostic.prepare(ROOT,ROOT/"unused-test-output","unknown")
  with self.assertRaisesRegex(prepare_diagnostic.PreparationError,"RUN_NOT_IN_FIXED_FAULT_ALLOWLIST"):
   prepare_diagnostic.config_for_run("other-run")

if __name__=="__main__":unittest.main()
