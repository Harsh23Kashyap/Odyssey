import importlib.util,unittest
from pathlib import Path
s=importlib.util.spec_from_file_location("r",Path(__file__).with_name("rollover_stale_activation.py"));r=importlib.util.module_from_spec(s);s.loader.exec_module(r)
class Test(unittest.TestCase):
 def state(self):return {"other_cell_dispatch_ids":[],"first_cell_dispatch_ids":[],"eligible_seed_records":[]}
 def test_stale_activation_requires_existing_local_bootstrap(self):
  out=r.eligibility({"current_generation":{"id":"old"}},{"id":"current"},self.state());self.assertEqual(out["mode"],"LOCAL_FULL_GET_BOOTSTRAP");self.assertEqual(out["remaining_dispatches"],2)
 def test_current_activation_cannot_be_retired(self):
  with self.assertRaisesRegex(ValueError,"NOT_STALE"):r.eligibility({"current_generation":{"id":"current"}},{"id":"current"},self.state())
 def test_cap_and_other_cell_and_seed_refused(self):
  for k,v,reason in (("first_cell_dispatch_ids",["a","b"],"CAP_EXHAUSTED"),("other_cell_dispatch_ids",["x"],"OTHER_CURRENT"),("eligible_seed_records",[{"attempt_id":"actual"}],"SEED_ALREADY")):
   state=self.state();state[k]=v
   with self.assertRaisesRegex(ValueError,reason):r.eligibility({"current_generation":{"id":"old"}},{"id":"current"},state)
 def test_one_failed_attempt_does_not_reset_limit(self):
  state=self.state();state["first_cell_dispatch_ids"]=["chargedfailure"]
  self.assertEqual(r.eligibility({"current_generation":{"id":"old"}},{"id":"current"},state)["remaining_dispatches"],1)
