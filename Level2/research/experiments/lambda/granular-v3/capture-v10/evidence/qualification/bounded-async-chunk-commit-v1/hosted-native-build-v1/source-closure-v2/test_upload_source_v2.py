import importlib.util,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location("source_upload",HERE/"upload_source_v2.py")
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
class UploadGuards(unittest.TestCase):
 def test_unknown_prior_state_is_preserved_before_any_sdk_call(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/"source";p.mkdir(); state=p/"upload-remote-proof-v2.json";raw=b'{"status":"PUT_OUTCOME_UNKNOWN_RECONCILE_KEY_ONLY"}';state.write_bytes(raw)
   with patch.object(m,"HERE",p),patch.object(m.boto3,"Session",side_effect=AssertionError("SDK called")):
    with self.assertRaisesRegex(RuntimeError,"PRIOR_SOURCE_UPLOAD_STATE_REQUIRES_RECONCILIATION"):m.main()
   self.assertEqual(state.read_bytes(),raw)
 def test_changed_policy_refuses_before_generation_or_sdk(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/"source";p.mkdir();policy=p.parent/"workflow-v1";policy.mkdir();(policy/"source_closure_v2_policy.py").write_bytes(b"changed policy")
   with patch.object(m,"HERE",p),patch.object(m.boto3,"Session",side_effect=AssertionError("SDK called")):
    with self.assertRaisesRegex(RuntimeError,"SOURCE_POLICY_PIN"):m.main()
   self.assertFalse((p/"upload-remote-proof-v2.json").exists())
if __name__=="__main__":unittest.main()
