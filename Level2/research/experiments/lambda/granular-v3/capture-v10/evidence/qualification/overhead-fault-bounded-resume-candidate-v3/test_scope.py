"""Synthetic native-prefix and exact command scope; no real SDK or subjects."""
import ast,contextlib,hashlib,importlib.util,json,tempfile,types,unittest
from pathlib import Path
from unittest.mock import patch
import runner as r
ROOT=Path(__file__).resolve().parents[3]
class Scope(unittest.TestCase):
 def test_prefix_executes_native_checks_stops_before_clients_and_refuses_pause(self):
  source='''def run_block(root,config,block,limit=None):
    verify_sources(root)
    if config.get('pause'):return recorder_pause_result()
    if config.get('pending'):raise RuntimeError('UNRESOLVED_INVOCATION')
    generation='generic8e';cohort={'current':['a']};states={'a':'charged'};records=['original']
    session,client,s3,extra=session_clients(config)
    raise AssertionError('not reached')
''';calls=[];controller=types.SimpleNamespace(verify_sources=lambda root:calls.append('source'),session_clients=lambda cfg:(_ for _ in ()).throw(AssertionError('SDK')),recorder_pause_result=lambda:(_ for _ in ()).throw(AssertionError('side effect')))
  prefix=r.native_prefix(controller,source);self.assertEqual(prefix('/synthetic',{},'faults')[0],'generic8e');self.assertEqual(calls,['source'])
  with self.assertRaisesRegex(ValueError,'NATIVE_RECORDER_PAUSE'):prefix('/synthetic',{'pause':True},'faults')
  with self.assertRaisesRegex(RuntimeError,'UNRESOLVED'):prefix('/synthetic',{'pending':True},'overhead')
 def test_actual_c21_prefix_marker_and_fatal_checks_are_present(self):
  path=ROOT/'python/controller.py';self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(),r.CONTROLLER_SHA);tree=ast.parse(path.read_text());fn=next(n for n in tree.body if isinstance(n,ast.FunctionDef)and n.name=='run_block');marker=next(i for i,n in enumerate(fn.body)if isinstance(n,ast.Assign)and isinstance(n.value,ast.Call)and isinstance(n.value.func,ast.Name)and n.value.func.id=='session_clients');prefix=ast.unparse(ast.Module(body=fn.body[:marker],type_ignores=[]))
  for name in ('verify_sources','resolve_controller_generation','deployment_generation_cohort','UNRESOLVED_INVOCATION_REQUIRES_RECONCILIATION','BLOCK_CONTAINS_IDENTITY_OR_CORRECTNESS_FAILURE','unexpected_recorder_failure'):self.assertIn(name,prefix)
 def test_ledger_block_and_typed_limits_do_not_use_calibration(self):
  with tempfile.TemporaryDirectory()as tmp:
   root=Path(tmp).resolve();(root/'evidence/raw').mkdir(parents=True);(root/'evidence/raw/overhead.jsonl').write_text('{"record_type":"DISPATCH","attempt_id":"overhead-a"}\n');(root/'evidence/raw/faults.jsonl').write_text('{"record_type":"DISPATCH","attempt_id":"fault-a"}\n');self.assertEqual(r.snapshot(root,'overhead')[1],['overhead-a']);self.assertEqual(r.snapshot(root,'faults')[1],['fault-a'])
   with self.assertRaises(ValueError):r.snapshot(root,'calibration')
  for value in (True,False,0,-1,51,'50'):
   with self.assertRaises(ValueError):r.reviewed_limit({'max_new_attempts':value})
 def test_mismatched_command_or_block_rejected_before_guard_or_lock(self):
  for block,command in [('calibration',['calibration']),('faults',['overhead']),('overhead',['faults'])]:
   with self.assertRaisesRegex(ValueError,'EXACT_COMMAND_SCOPE'):r.execute(ROOT,{'block':block,'command':command,'max_new_attempts':1},{})
if __name__=='__main__':unittest.main()
