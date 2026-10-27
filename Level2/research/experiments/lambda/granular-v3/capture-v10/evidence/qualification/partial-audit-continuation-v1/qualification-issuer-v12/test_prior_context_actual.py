from pathlib import Path
import importlib.util,json,unittest
p=Path(__file__).with_name('prepare_renewal.py');spec=importlib.util.spec_from_file_location('renewal_actual_prior',p);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
class PriorContextTests(unittest.TestCase):
 def test_actual_saved_v11_context_preserved(self):
  original=json.loads((m.ROOT/'evidence/qualification/history/telemetry-allocation-x86.json.05d51069f0fc79113a3f14bdc41b7115af14ea1cbb4ad2dfbb50728c1ffbfe51.json').read_text());before=json.dumps(original,sort_keys=True);rebind,proof=m.verify_prior_rebind(original)
  self.assertEqual(len(rebind['accepted_readiness_attempt_ids']),18)
  self.assertIsInstance(rebind['previous_runtime_generation'],dict)
  self.assertEqual(rebind['accepted_readiness_attempt_ids'],json.loads(m.V11_RECEIPT.read_text())['accepted_readiness_attempt_ids'])
  self.assertEqual(json.dumps(original,sort_keys=True),before)
if __name__=='__main__':unittest.main()
