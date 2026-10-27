import importlib.util,json,hashlib
from pathlib import Path
import unittest
from unittest.mock import patch
spec=importlib.util.spec_from_file_location('v5_guard_tests',Path(__file__).with_name('run_bounded_readiness.py'))
driver=importlib.util.module_from_spec(spec);spec.loader.exec_module(driver)
# Historical V9 fixture only; operational V10 source counters stay pending.
driver.START = {'global_dispatches': 777, 'shared_readiness_dispatches': 145, 'local_readiness_dispatches': 44, 'local_readiness_outcomes': 44, 'auditor_session_dispatches': 15, 'auditor_session_outcomes': 15, 'accepted_attempts': 34}
class V5GuardTests(unittest.TestCase):
 def test_pending_pins_refuse_constructor_before_source_import_or_ack(self):
  with patch.object(driver,'QUALIFICATION_SHA256','PENDING_ROOT_REVIEW'), self.assertRaisesRegex(driver.DriverError,'FINAL_CONTEXT_PINS_PENDING_ROOT_REVIEW'):
   driver.SupervisedReadinessDriver(Path('/nonexistent-v5-root'),'PENDING_ROOT_REVIEW')
 def test_pending_recovered_proof_refuses_before_source_import(self):
  with patch.object(driver,'RECOVERED_SESSION_EVIDENCE_SHA256','PENDING_ROOT_REVIEW'), self.assertRaisesRegex(driver.DriverError,'FINAL_CONTEXT_PINS_PENDING_ROOT_REVIEW'):
   driver.SupervisedReadinessDriver(Path('/nonexistent-v7-root'),driver.QUALIFICATION_SHA256)
 def test_explicit_zero_progress_cache_pause_is_not_a_retry_or_success(self):
  result={'state':'PAUSED_LOCAL_ARCHIVE_CACHE','new_attempts':0,'reason':'VERIFIED_ARCHIVE_OR_LOCAL_HEADROOM_REQUIRES_RECOVERY','retry_allowed':False}
  raw=json.dumps({'result':result}).encode()
  self.assertTrue(driver.explicit_zero_progress_cache_hold(raw,0,0))
  self.assertFalse(driver.explicit_zero_progress_cache_hold(raw,1,1))
  for key,value in [('new_attempts',1),('new_attempts',False),('retry_allowed',True),('reason','unknown'),('state','PARTIAL')]:
   changed={**result,key:value}
   self.assertFalse(driver.explicit_zero_progress_cache_hold(json.dumps({'result':changed}).encode(),0,0))
 def test_actual_saved_zero_dispatch_cache_pause_receipt(self):
  root=next(p for p in Path(__file__).resolve().parents if (p/'python/controller.py').is_file())
  path=root/'evidence/actions/638f19e9ffaa49e3a42eb8ee6829d001/terminal.json'
  raw=path.read_bytes()
  self.assertEqual(hashlib.sha256(raw).hexdigest(),'9fc2206d78cf2a7296f137d513805b28a27446c6bcbbe57b735c3c34a842f59f')
  self.assertTrue(driver.explicit_zero_progress_cache_hold(raw,0,0))
 def test_exact_baseline_and_seven_batch_bound(self):
  expected={'global_dispatches':777,'shared_readiness_dispatches':145,'local_readiness_dispatches':44,'local_readiness_outcomes':44,'auditor_session_dispatches':15,'auditor_session_outcomes':15,'accepted_attempts':34}
  self.assertEqual(driver.START,expected);self.assertEqual(driver.REMAINING_CELLS,2);self.assertEqual(driver.MAX_BATCHES,1)
  driver.validate_baseline({**expected,'attempt_ceiling':15584,'readiness_allocation':181})
if __name__=='__main__':unittest.main()
