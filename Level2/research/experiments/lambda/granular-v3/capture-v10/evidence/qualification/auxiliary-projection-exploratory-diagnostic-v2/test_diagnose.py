"""Synthetic root/modules; no actual project validation or SDK."""
import hashlib,importlib.util,json,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
s=importlib.util.spec_from_file_location('diagnostic',Path(__file__).with_name('diagnose.py'));m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
class Diagnostic(unittest.TestCase):
 def fixture(self,root,fail=False):
  names=(m.CANDIDATE,m.DRIVER,'python/worker_roles.py','python/auxiliary_roles.py','python/output_fixture_contract.py','python/controller.py','python/campaign.py','config/campaign.json','config/workloads.json','config/dataset-manifest.json','evidence/source/freeze.json','evidence/build/manifest.json','evidence/qualification/auxiliary-archived-role-pair-v1/output-role.candidate.json','evidence/qualification/auxiliary-archived-role-pair-v1/auxiliary-t-role.candidate.json')
  for name in names:
   p=root/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_text('{}'if name.endswith('.json')else'')
  (root/'python/worker_roles.py').write_text("def load_output_role():raise AssertionError('old predicate')\n")
  (root/'python/controller.py').write_text("def session_clients():raise AssertionError('SDK')\n")
  (root/m.CANDIDATE).write_text("def load_output_role():return {'catalog':{'W':{}}}\n")
  driver="import worker_roles\ndef load_pair(root):\n"
  if fail:driver+=" raise ValueError('NEXT_REAL_FIXTURE_BLOCKER')\n"
  else:driver+=" return worker_roles.load_output_role(),{'cells':{'T':{}}},{},{},{}\n"
  (root/m.DRIVER).write_text(driver)
 def run_it(self,root):
  with patch.object(m,'CANDIDATE_SHA',hashlib.sha256((root/m.CANDIDATE).read_bytes()).hexdigest()),patch.object(m,'DRIVER_SHA',hashlib.sha256((root/m.DRIVER).read_bytes()).hexdigest()),patch.dict(sys.modules):
   sys.modules.pop('worker_roles',None);sys.modules.pop('controller',None);result=m.diagnose(root);sys.modules.pop('worker_roles',None);sys.modules.pop('controller',None);return result
 def test_route_patch_exact_function_restore_no_claim(self):
  with tempfile.TemporaryDirectory()as t:
   root=Path(t).resolve();self.fixture(root);r=self.run_it(root);self.assertEqual(r['status'],m.STATUS);self.assertTrue(r['candidate_loader_completed']);self.assertFalse(r['admission']);self.assertTrue(r['inputs_unchanged']);self.assertIn('old predicate',(root/'python/worker_roles.py').read_text())
 def test_next_failure_saved_not_green(self):
  with tempfile.TemporaryDirectory()as t:
   root=Path(t).resolve();self.fixture(root,True);r=self.run_it(root);self.assertFalse(r['candidate_loader_completed']);self.assertEqual(r['error']['message'],'NEXT_REAL_FIXTURE_BLOCKER')
 def test_barrier_blocks_writes_process_and_protected_data(self):
  with tempfile.TemporaryDirectory()as t:
   root=Path(t).resolve()
   with m.readonly_barrier():
    with self.assertRaisesRegex(RuntimeError,'WRITE_DENIED'): (root/'new').write_text('bad')
    with self.assertRaisesRegex(RuntimeError,'PROTECTED'): (root/'evidence/raw/reserve.jsonl').read_bytes()
    with self.assertRaisesRegex(RuntimeError,'NETWORK_PROCESS'):sys.audit('socket.connect',None,None)
   self.assertFalse((root/'new').exists())
if __name__=='__main__':unittest.main()
