import ast,collections,sys,types,unittest
from pathlib import Path
from unittest.mock import patch
P=Path(__file__).parent/'candidate/python/platform_logs.py';env={'defaultdict':collections.defaultdict};tree=ast.parse(P.read_bytes());exec(compile(ast.Module(body=[x for x in tree.body if isinstance(x,ast.FunctionDef)and x.name in ('epoch_current_environment_status','join_reports')],type_ignores=[]),str(P),'exec'),env);scope=env['epoch_current_environment_status']
class Tests(unittest.TestCase):
 def test_executed_normal_coverage_unchanged(self):
  s=[{'environment_id':'env'}];self.assertEqual(scope({'a'},{'a':{'env'}},s,[{'attempt_id':'a','complete':True}],[{'attempt_id':'a','status':'JOINED'}]),s)
 def typed(self,status):
  t={'attempt_id':'a','status':status,'complete':True,'request_id':None};j={'attempt_id':'a','status':status,'request_id':None}
  if status.endswith('PRESEND'):t['nonexecution_proof']=j['nonexecution_proof']={'verified':True}
  return t,j
 def test_both_validated_nonexecution_statuses_need_no_invented_env(self):
  for status in ('NOT_APPLICABLE_PROVEN_PRESEND','NOT_APPLICABLE_DEFINITE_REJECTION'):
   t,j=self.typed(status);self.assertEqual(scope({'a'},{},[],[t],[j]),[])
 def test_unknown_missing_and_executed_environment_refuse(self):
  for row in ({'attempt_id':'a'},{'attempt_id':'a','status':'UNKNOWN'},{'attempt_id':'a','status':'JOINED'}):
   with self.assertRaisesRegex(ValueError,'IDENTITY_MISSING'):scope({'a'},{},[],[row],[{'attempt_id':'a'}])
 def test_typed_proof_and_integrity_conflicts_refuse(self):
  for attack in ('proof','complete','report','request'):
   t,j=self.typed('NOT_APPLICABLE_PROVEN_PRESEND')
   if attack=='proof':j['nonexecution_proof']={'tampered':True}
   elif attack=='complete':t['complete']=False
   elif attack=='report':j['status']='UNKNOWN'
   else:t['request_id']='fabricated'
   with self.assertRaises(ValueError):scope({'a'},{},[],[t],[j])
 def test_actual_join_function_calls_presend_validator_and_tamper_stops(self):
  a={'attempt_id':'a','record_type':'RESOLUTION','outcome':'PROVEN_NONEXECUTION_BEFORE_SEND'};calls=[]
  def valid(root,row):calls.append((root,row));return {'actual_proof_seam':True}
  with patch.dict(sys.modules,{'presend_resolution':types.SimpleNamespace(validate=valid)}):
   result=env['join_reports']([a],[],root=Path('.'));self.assertEqual(len(calls),1);j=result['joins'][0];t=dict(j,complete=True);self.assertEqual(scope({'a'},{},[],[t],[j]),[])
  def bad(*args):raise ValueError('GENUINE_PROOF_TAMPER_REFUSED')
  with patch.dict(sys.modules,{'presend_resolution':types.SimpleNamespace(validate=bad)}):
   with self.assertRaisesRegex(ValueError,'PROOF_TAMPER'):env['join_reports']([a],[],root=Path('.'))
 def test_mixed_scope_still_requires_executed_status(self):
  t,j=self.typed('NOT_APPLICABLE_DEFINITE_REJECTION');s=[{'environment_id':'env'}];self.assertEqual(scope({'a','b'},{'b':{'env'}},s,[t,{'attempt_id':'b'}],[j,{'attempt_id':'b','status':'JOINED'}]),s)
  with self.assertRaisesRegex(ValueError,'STATUS_MISSING'):scope({'a','b'},{'b':{'env'}},[],[t,{'attempt_id':'b'}],[j,{'attempt_id':'b'}])
if __name__=='__main__':unittest.main()
