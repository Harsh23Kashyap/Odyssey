import importlib.util,json,tempfile,unittest,hashlib
from pathlib import Path
from unittest.mock import patch
HERE=Path(__file__).resolve().parent
s=importlib.util.spec_from_file_location("integration",HERE/"hosted_campaign_integration_candidate.py");m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
a=m.module("hosted_native_adoption_candidate")
class IntegrationTests(unittest.TestCase):
 def ref(self,root,name,obj):
  p=root/name;p.write_text(json.dumps(obj));return {"path":name,"bytes":p.stat().st_size,"sha256":a.digest(p)}
 def test_missing_final_phase_b_refuses(self):
  with tempfile.TemporaryDirectory() as d:
   r=Path(d);ref=self.ref(r,"contract",{"execution_allowed":False,"references":{}})
   with self.assertRaisesRegex(a.Refused,"FINAL_PHASE_B_FULL_ARTIFACT_PROOF_REQUIRED"):
    with patch.object(m,"module",return_value=a):m.reviewed_plan(r,ref,"build")
 def test_partial_phase_b_and_review_mismatch_refuse(self):
  with tempfile.TemporaryDirectory() as d:
   r=Path(d);proof=self.ref(r,"proof",{"full_get_verified":True,"phase_b_complete":False})
   review=self.ref(r,"review",{})
   ref=self.ref(r,"contract",{"execution_allowed":False,"references":{"phase_b_full_artifact_proof":proof,"root_phase_b_review":review}})
   with patch.object(m,"module",return_value=a):
    with self.assertRaisesRegex(a.Refused,"PHASE_B_NOT_COMPLETE"):m.reviewed_plan(r,ref,"verify-local")
   proof=self.ref(r,"proof",{"full_get_verified":True,"phase_b_complete":True})
   ref=self.ref(r,"contract",{"execution_allowed":False,"references":{"phase_b_full_artifact_proof":proof,"root_phase_b_review":review}})
   with patch.object(m,"module",return_value=a):
    with self.assertRaisesRegex(a.Refused,"PHASE_B_ROOT_REVIEW_BINDING"):m.reviewed_plan(r,ref,"build")
 def test_wrong_command_and_inactive_activation(self):
  with patch.object(m,"module",return_value=a):
   with self.assertRaisesRegex(a.Refused,"HOSTED_OPT_IN_COMMAND"):m.reviewed_plan(HERE,{},"deploy")
   with self.assertRaisesRegex(a.Refused,"INACTIVE_HOSTED_ADOPTION_PATCH_NOT_ACTIVATED"):m.refuse_activation(HERE,None,"build")
 def test_patch_is_opt_in_and_active_campaign_unchanged(self):
  diff=(HERE/"campaign-hosted-adoption-inactive-v1.patch").read_text()
  self.assertIn("if getattr(args, 'hosted_native_evidence', None):",diff)
  self.assertIn("HOSTED_ADOPTION_AND_HISTORICAL_REUSE_MUTUALLY_EXCLUSIVE",diff)
  self.assertIn("--hosted-native-evidence",diff)
  self.assertNotIn("-def build(",diff)
  base=json.loads((HERE/"campaign-patch-base-v1.json").read_text())
  self.assertEqual(a.digest(HERE.parents[3]/"python/campaign.py"),base["campaign_sha256"])
if __name__=="__main__":unittest.main()
