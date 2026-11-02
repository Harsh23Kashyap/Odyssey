import importlib.util,json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
H=Path(__file__).resolve().parent;s=importlib.util.spec_from_file_location('result_v4',H/'renew_zero.py');m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
class Evidence(unittest.TestCase):
 def test_pause_persisted_before_refusal_and_no_gate(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d).resolve();result={'state':'PAUSED_REMOTE_CACHE_CAPACITY','new_attempts':0,'cache':{'free_bytes':123,'paths':[Path('fixture')]}}
   with patch.object(m,'mark_gate') as gate:
    with self.assertRaisesRegex(ValueError,"NATIVE_ZERO_WORK_RESULT_REQUIRED:state='PAUSED_REMOTE_CACHE_CAPACITY';new_attempts=0"):m.persist_native_result(root,'readiness',result,{},{} )
    gate.assert_not_called()
   self.assertEqual(json.loads((root/'native-result.json').read_bytes()),{'state':'PAUSED_REMOTE_CACHE_CAPACITY','new_attempts':0,'cache':{'free_bytes':123,'paths':['fixture']}})
 def test_complete_result_same_validation_and_persisted(self):
  with tempfile.TemporaryDirectory() as d:
   result={'state':'CAPTURE_COMPLETE','new_attempts':0,'completed_cells':40,'exhausted_cells':0,'details':{'all':'retained'}}
   self.assertEqual(m.persist_native_result(Path(d),'readiness',result,{},{}),m.verified_result('readiness',result,{},{}));self.assertEqual(json.loads((Path(d)/'native-result.json').read_bytes()),result)
 def test_changed_ledgers_still_fail_with_result_retained(self):
  with tempfile.TemporaryDirectory() as d:
   result={'state':'CAPTURE_COMPLETE','new_attempts':0,'completed_cells':40,'exhausted_cells':0}
   with self.assertRaisesRegex(ValueError,'LEDGER_CHANGED'):m.persist_native_result(Path(d),'readiness',result,{}, {'changed':True})
   self.assertEqual(json.loads((Path(d)/'native-result.json').read_bytes()),result)
 def test_guard_order_persistence_before_check(self):
  observed=[]
  with patch.object(m,'atomic_create_json',side_effect=lambda *a:observed.append('persist')),patch.object(m,'verified_result',side_effect=lambda *a:observed.append('check')):
   m.persist_native_result(Path('/unused'),'readiness',{'state':'test'}, {},{})
  self.assertEqual(observed,['persist','check'])
if __name__=='__main__':unittest.main()
