from pathlib import Path
import importlib.util,json,shutil,tempfile,unittest
from unittest.mock import patch
HERE=Path(__file__).resolve().parent;ROOT=next(p for p in HERE.parents if (p/'python/controller.py').is_file())
S=importlib.util.spec_from_file_location('v10_finalization_tested',HERE/'prepare_finalization.py');m=importlib.util.module_from_spec(S);S.loader.exec_module(m)
class FinalizeTests(unittest.TestCase):
 def test_assignment_patch_is_exact_and_nonexistent_rejected(self):
  source='import os\nSTART = {"x": None}\nOTHER = "untouched"\n'
  patched=m.replace_assignment(source,'START',{'x':123});self.assertEqual(patched,"import os\nSTART = {'x': 123}\nOTHER = \"untouched\"\n")
  self.assertEqual(m.replace_assignment(source,'START',{'b':2,'a':1}),m.replace_assignment(source,'START',{'a':1,'b':2}))
  with self.assertRaises(m.FinalizeError):m.replace_assignment(source,'MISSING',1)
 def test_prepare_stops_on_unsettled_actual_snapshot_before_proof_or_output(self):
  with tempfile.TemporaryDirectory() as temp:
   root=Path(temp).resolve()
   for rel in (m.DRIVER,'evidence/source/freeze.json','evidence/build/manifest.json','evidence/qualification/telemetry-allocation-x86.json'):
    target=root/rel;target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(ROOT/rel,target)
   before=(root/m.DRIVER).read_bytes()
   with patch.object(m,'settled_snapshot',side_effect=m.FinalizeError('PENDING_ANALYSIS')),self.assertRaisesRegex(m.FinalizeError,'PENDING_ANALYSIS'):m.prepare(root,'missing-proof.json','0'*64,'evidence/qualification/v10-finalization-v1/future')
   self.assertEqual((root/m.DRIVER).read_bytes(),before);self.assertFalse((root/'evidence/qualification/v10-finalization-v1/future').exists())
 def test_apply_rejects_active_source_target_and_output_scope(self):
  with tempfile.TemporaryDirectory() as temp:
   root=Path(temp);path=root/'evidence/qualification/v10-finalization-v1/forged/plan.json';path.parent.mkdir(parents=True);path.write_text(json.dumps({'status':'V10_FINALIZATION_PREPARED_NOT_APPLIED','applied':False,'driver_path':'python/controller.py','test_path':m.TEST,'pending_driver_sha256':m.DRIVER_SHA}))
   with self.assertRaisesRegex(m.FinalizeError,'TARGET_SCOPE'):m.apply(root,str(path.relative_to(root)))
   with self.assertRaisesRegex(m.FinalizeError,'PLAN_SCOPE'):m.apply(root,'config/plan.json')
if __name__=='__main__':unittest.main()
