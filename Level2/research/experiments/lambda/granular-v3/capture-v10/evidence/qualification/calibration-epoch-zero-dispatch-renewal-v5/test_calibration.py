"""Synthetic epoch-state seams; no actual admission, SDK, cache or lock."""
import importlib.util,types,unittest,tempfile,json
from pathlib import Path
from unittest.mock import patch
p=Path(__file__).with_name('renew_zero.py');s=importlib.util.spec_from_file_location('zero_cal',p);m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
class Tests(unittest.TestCase):
 def fixture(self):
  exhausted='Q6-sf1-m3072-n1';names=[f'cell{i}'for i in range(47)]+[exhausted];states={k:types.SimpleNamespace(pending=False,definition={'cap':8},dispatches=list(range(8 if k==exhausted else 5)),retained=2 if k==exhausted else 3,can_dispatch=lambda:False)for k in names};complete=set(names)-{exhausted};epoch=types.SimpleNamespace(states=states,carried={k:{}for k in names[:37]},current_ids=set(),runtime_identity={'source':'fixture'},complete=lambda cid:cid in complete);rows=[{'record_type':kind,'attempt_id':str(i)}for kind,n in [('DISPATCH',265),('OUTCOME',263),('RESOLUTION',2)] for i in range(n)];return epoch,rows,exhausted
 def test_native_epoch_seam_zero_work(self):
  epoch,rows,_=self.fixture()
  with patch.object(m.controller,'calibration_epoch_view',return_value=epoch):cfg,result=m.inspect_calibration({},[],rows)
  self.assertEqual(result['completed_cells'],47);self.assertEqual(result['carried_complete_cells'],37);self.assertEqual(result['would_dispatch'],0)
 def test_pending_availablework_cap_retention_and_count_refuse(self):
  for attack in ('pending','available','cap','retained','count'):
   epoch,rows,cid=self.fixture();st=epoch.states[cid]
   if attack=='pending':st.pending=True
   if attack=='available':st.can_dispatch=lambda:True
   if attack=='cap':st.definition['cap']=9
   if attack=='retained':st.retained=3
   if attack=='count':rows.pop()
   with self.subTest(attack=attack),patch.object(m.controller,'calibration_epoch_view',return_value=epoch),self.assertRaises(ValueError):m.inspect_calibration({},[],rows)
 def test_fatal_current_refused(self):
  epoch,rows,cid=self.fixture();epoch.current_ids={'0'}
  with patch.object(m.controller,'calibration_epoch_view',return_value=epoch),patch.object(m.controller,'unexpected_recorder_failure',return_value='fatal'),self.assertRaisesRegex(ValueError,'RECORDER_FATAL'):m.inspect_calibration({},[],rows)
 def test_result_saved_before_invalid_count_or_newdispatch_refused(self):
  good={'block':'calibration','state':'CAPTURE_COMPLETE','new_attempts':0,'completed_cells':47,'carried_complete_cells':37,'exhausted_cells':1,'archive_audit_closure':{'state':'CLOSED'}}
  self.assertEqual(m.verified_result('calibration',good,{},{} )['new_attempts'],0)
  for key,value in [('new_attempts',1),('completed_cells',48),('carried_complete_cells',36),('exhausted_cells',0),('archive_audit_closure',{'state':'PENDING'})]:
   bad=dict(good,**{key:value})
   with tempfile.TemporaryDirectory()as t,self.assertRaises(ValueError):
    try:m.persist_native_result(Path(t),'calibration',bad,{}, {})
    finally:self.assertEqual(json.loads((Path(t)/'native-result.json').read_bytes()),bad)
 def test_guard_denies_dispatch_entry_and_append(self):
  self.assertRaises(RuntimeError,m.deny_execute);self.assertRaises(RuntimeError,m.deny_start);called=[];append=m.guard_append(lambda *a:called.append(a));self.assertRaises(ValueError,append,Path('fixture'),{'record_type':'DISPATCH'});self.assertEqual(called,[])
if __name__=='__main__':unittest.main()
