"""Synthetic delta/assessment fixtures, no actual subject/approval/capture."""
import ast,contextlib,importlib.util,json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from test_transaction import tool,fixture,add,campaign_lock
HERE=Path(__file__).resolve().parent
class Fifty(unittest.TestCase):
 def test_bounds_are_strict_and50_dispatches_remain_one_native_call(self):
  for x in (True,False,-1,0,51,'50',50.0):
   with self.assertRaises(ValueError):tool.reviewed_limit({'max_new_attempts':x})
  for x in (1,5,50):self.assertEqual(tool.reviewed_limit({'max_new_attempts':x}),x)
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp).resolve();subject=fixture(root);subject['max_new_attempts']=50;calls=[]
   result=tool.transaction(root,subject,lambda:(calls.append(1),add(root,50)),lambda:None,campaign_lock)
   self.assertEqual(len(calls),1);self.assertEqual(len(result['new_attempt_ids']),50);self.assertFalse((root/'evidence/control/stop-resumed.json').exists())
 def test51_dispatches_exceeds_review_but_ack_is_removed(self):
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp).resolve();subject=fixture(root);subject['max_new_attempts']=50
   with self.assertRaisesRegex(ValueError,'DISPATCH_LIMIT'):tool.transaction(root,subject,lambda:add(root,51),lambda:None,campaign_lock)
   self.assertFalse((root/'evidence/control/stop-resumed.json').exists())
 def test_preflight_execute_and_builder_capture_ast_preserved(self):
  old=HERE.with_name('calibration-bounded-batch-resume-v2')/'resume_batch.py'
  def function(path,name):return ast.dump(next(n for n in ast.parse(path.read_text()).body if isinstance(n,ast.FunctionDef) and n.name==name),include_attributes=False)
  for name in ('native_preflight','execute','runtime_metadata'):self.assertEqual(function(old,name),function(HERE/'resume_batch.py',name))
  builder=HERE.with_name('calibration-bounded-batch-subject-builder-v3')/'prepare_subject.py';prior=HERE.with_name('calibration-bounded-batch-subject-builder-v2')/'prepare_subject.py';self.assertEqual(function(builder,'capture_preflight'),function(prior,'capture_preflight'))
 def test_previous_actual_closure_shape_latest_and_caps_required(self):
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp).resolve()
   def put(name,value):
    path=root/name;path.parent.mkdir(parents=True,exist_ok=True);raw=tool.encoded(value);path.write_bytes(raw);return {'path':name,'bytes':len(raw),'sha256':tool.digest(raw)}
   history=put('history.json',{'synthetic':True});conditions={'batch4_assessment_ref':history,'batch4_independent_ref':history};cr=put(tool.CONDITIONS,conditions)
   terminal=put('evidence/control/calibration-bounded-batch-v2/run/terminal.json',{'status':'COMPLETED','ack_removed':True,'stop_request_unchanged':True,'new_attempt_ids':['a'],'completed_utc_ns':1})
   ar=put('assessment.json',{'next_batch_authorized':False,'terminal_path':terminal['path'],'terminal_sha256':terminal['sha256'],'counts':{'DISPATCH':1},'cell_charged_attempts':8,'outcomes':[{'attempt_id':'a','qualification':{'benchmark_eligible':True,'qualification_errors':[],'query_correct':True}}]})
   ir=put('independent.json',{'status':'INDEPENDENTLY_VERIFIED_BOUNDED_BATCH_COMPLETE_CELL_EXHAUSTED_INCOMPLETE','next_batch_authorized':False,'ack_removed':True,'original_stop_preserved':True,'counts':{'DISPATCH':1},'cell_charged_attempts':8,'evidence_refs':[terminal]});subject={'previous_batch_assessment_ref':ar,'previous_batch_independent_ref':ir}
   with patch.object(tool,'CONDITIONS_SHA',cr['sha256']):
    tool.check_previous_batch(root,subject)
    put('evidence/control/calibration-bounded-batch-v2/newer/terminal.json',{'completed_utc_ns':2})
    with self.assertRaisesRegex(ValueError,'LATEST_CLOSED'):tool.check_previous_batch(root,subject)
if __name__=='__main__':unittest.main()
