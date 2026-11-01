"""Synthetic data only; no root ledger, validator, SDK or admission called."""
import copy,hashlib,importlib.util,json,unittest,tempfile
from pathlib import Path
s=importlib.util.spec_from_file_location('recovered',Path(__file__).with_name('resume_batch.py'));m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
class Recovered(unittest.TestCase):
 def fixture(self):
  aid='3af82a01-85e5-4f77-bb33-972a9ce63214';ids=['synthetic-'+str(i)for i in range(16)]+[aid];rows=[]
  for a in ids:
   rows.append({'record_type':'DISPATCH','attempt_id':a})
   rows.append({'record_type':'OUTCOME','attempt_id':a,'qualification':{'benchmark_eligible':True,'query_correct':True,'qualification_errors':[]}} if a!=aid else {'record_type':'RESOLUTION','attempt_id':a,'outcome':'PROVEN_NONEXECUTION_BEFORE_SEND','attempt_cap_refunded':False})
  rt={'resolution_sha256':hashlib.sha256((json.dumps(rows[-1],sort_keys=True,separators=(',',':'))+'\n').encode()).hexdigest()}
  return rows,{'status':'FAILED','ack_removed':True,'stop_request_unchanged':True,'new_attempt_ids':ids},rt,{'record_type':'OUTCOME','session_id':'ff8fa07b-fff4-4d53-b9ba-6d715c7fef7d','terminal_status':'PARTIAL'},aid
 def test_exact_typed_recovered_data(self):
  args=self.fixture();self.assertEqual(len(m.validate_recovered_records(*args)),17)
 def test_missing_duplicate_pending_wrong_resolution_fatal_auditor(self):
  for mode in ('missing','duplicate','pending','wrongtype','changedproof','fatal','auditor','cleanup'):
   a=list(self.fixture())
   if mode=='missing':a[0].pop(0)
   elif mode=='duplicate':a[0].append(copy.deepcopy(a[0][-1]))
   elif mode=='pending':a[0].pop()
   elif mode=='wrongtype':a[0][-1]['outcome']='UNKNOWN'
   elif mode=='changedproof':a[2]['resolution_sha256']='0'*64
   elif mode=='fatal':a[0][1]['qualification']['qualification_errors']=['fatal']
   elif mode=='auditor':a[3]['terminal_status']='RUNNING'
   else:a[1]['ack_removed']=False
   with self.subTest(mode=mode),self.assertRaises(ValueError):m.validate_recovered_records(*a)
 def test_v1_through_v4_crash_intent_blocks(self):
  for name in ('calibration-one-call','calibration-bounded-batch','calibration-bounded-batch-v2','calibration-bounded-batch-v3','calibration-bounded-batch-v5'):
   with self.subTest(name=name),tempfile.TemporaryDirectory() as t:
    root=Path(t);(root/'evidence/control'/name/'a').mkdir(parents=True)
    with self.assertRaisesRegex(ValueError,'UNFINISHED_INTENT'):m.require_clean(root)
 def test_limit_bool_negative_and_51_refuse(self):
  for n in (True,False,-1,0,51):
   with self.assertRaises(ValueError):m.reviewed_limit({'max_new_attempts':n})
  self.assertEqual(m.reviewed_limit({'max_new_attempts':50}),50)
if __name__=='__main__':unittest.main()
