import importlib.util,unittest
from pathlib import Path
spec=importlib.util.spec_from_file_location("a",Path(__file__).with_name("prepare_authority_draft.py"));a=importlib.util.module_from_spec(spec);spec.loader.exec_module(a)
class Test(unittest.TestCase):
 def maps(self):
  paths=("python/readiness_budget_epoch_policy.py","python/readiness_budget_epoch_admission.py","python/current_native_qualification_transition.py")
  parent={"python/campaign.py":{"bytes":1,"sha256":"old"}};active={"python/campaign.py":{"bytes":2,"sha256":"new"}}
  for p in paths:active[p]={"bytes":1,"sha256":"before"}
  staged={p:b"newsource" for p in paths};return parent,active,staged
 def test_exact3_delta_and_cumulative4_no_cycle(self):
  delta,cumulative=a.patch_tables(*self.maps(),"normalized")
  self.assertEqual(len(delta),3);self.assertEqual(len(cumulative),4)
  gate=delta["python/current_native_qualification_transition.py"]["after"]
  self.assertEqual(gate,{"bytes":len(b"newsource")+62,"normalized_sha256":"normalized"});self.assertNotIn("sha256",gate)
 def test_policy_bytes_hash_exact(self):
  delta,_=a.patch_tables(*self.maps(),"norm");self.assertEqual(delta["python/readiness_budget_epoch_policy.py"]["after"]["sha256"],a.digest(b"newsource"))
 def test_extra_path_refused(self):
  p,c,s=self.maps();s["python/unreviewed.py"]=b"x"
  with self.assertRaisesRegex(ValueError,"EXACT_THREE"):a.patch_tables(p,c,s,"norm")
