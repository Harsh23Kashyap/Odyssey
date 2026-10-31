import importlib.util,json,subprocess,sys,tempfile,types,unittest
from pathlib import Path
from unittest.mock import patch
H=Path(__file__).resolve().parent;s=importlib.util.spec_from_file_location('zero_renew',H/'renew_zero.py');m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
class Zero(unittest.TestCase):
 def test_help_has_no_effect(self):
  with tempfile.TemporaryDirectory() as d:
   r=subprocess.run([sys.executable,'-B',str(H/'renew_zero.py'),'--help'],cwd=d,capture_output=True,text=True);self.assertEqual(r.returncode,0);self.assertEqual(list(Path(d).iterdir()),[])
 def test_snapshot_counts_and_changed_identity(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/'ledger.jsonl';p.write_text(json.dumps({'record_type':'DISPATCH'})+'\n'+json.dumps({'record_type':'OUTCOME'})+'\n');before=m.snapshot({'query':p});self.assertEqual(before['query']['dispatches'],1)
   p.write_text(p.read_text()+json.dumps({'record_type':'SESSION_DISPATCH'})+'\n');after=m.snapshot({'query':p});self.assertNotEqual(before,after)
 def test_result_refuses_new_attempt_or_ledger_change(self):
  good={'state':'CAPTURE_COMPLETE','new_attempts':0,'completed_cells':40,'exhausted_cells':0}
  self.assertTrue(m.verified_result('readiness',good,{},{} )['zero_dispatch_guard']['query_and_auditor_ledgers_unchanged'])
  with self.assertRaisesRegex(ValueError,'LEDGER_CHANGED'):m.verified_result('readiness',good,{}, {'new':True})
  with self.assertRaisesRegex(ValueError,'ZERO_WORK_RESULT'):m.verified_result('readiness',dict(good,new_attempts=1),{}, {})
 def test_all_dispatch_guards_block_before_effect_and_restore(self):
  class FakeBaseClient:
   def __init__(self):self.meta=types.SimpleNamespace(service_model=types.SimpleNamespace(service_name='lambda'));self.calls=[]
   def _make_api_call(self,name,params):self.calls.append(name);return 'read-only'
  botocore=types.ModuleType('botocore');client=types.ModuleType('botocore.client');client.BaseClient=FakeBaseClient
  import archive_auditor_session
  original=m.controller.execute_attempt;original_start=archive_auditor_session.SessionClient._start_session
  with patch.dict(sys.modules,{'botocore':botocore,'botocore.client':client}):
   with m.runtime_guards():
    with self.assertRaisesRegex(RuntimeError,'EXECUTE_ATTEMPT'):m.controller.execute_attempt()
    with self.assertRaisesRegex(RuntimeError,'SESSION_START'):archive_auditor_session.SessionClient._start_session(None)
    with self.assertRaisesRegex(ValueError,'LEDGER_APPEND'):m.controller.append_jsonl('must-not-exist',{'record_type':'DISPATCH'})
    sdk=FakeBaseClient();self.assertEqual(sdk._make_api_call('GetFunctionConfiguration',{}),'read-only')
    for name in ('Invoke','InvokeAsync','InvokeWithResponseStream'):
     with self.assertRaisesRegex(RuntimeError,'LAMBDA_INVOKE'):sdk._make_api_call(name,{})
    self.assertEqual(sdk.calls,['GetFunctionConfiguration'])
  self.assertIs(m.controller.execute_attempt,original);self.assertIs(archive_auditor_session.SessionClient._start_session,original_start)
if __name__=='__main__':unittest.main()
