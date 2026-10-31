import importlib.util,json,os,subprocess,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
H=Path(__file__).resolve().parent;P=H/'candidate/python';spec=importlib.util.spec_from_file_location('candidate_actions',P/'actions.py');a=importlib.util.module_from_spec(spec);spec.loader.exec_module(a)
SECRET='PRIVATE_DURATION_BILLING_MODEL_ERROR_SENTINEL'
def public(root):return b'\n'.join(p.read_bytes()for p in(root/'evidence/actions').rglob('*')if p.is_file())+(root/'ENGINEERING-JOURNAL.md').read_bytes()
class Sealing(unittest.TestCase):
 def assert_sealed(self,root):
  a.render_journal(root);raw=public(root);self.assertNotIn(SECRET.encode(),raw)
  for key in (b'elapsed_ns',b'completed_utc_ns',b'started_utc_ns',b'stdout',b'stderr',b'mean_duration'):self.assertNotIn(key,raw)
  for p in(root/'evidence/actions').rglob('*'):
   if p.is_file():self.assertIn(p.name,('started.json','terminal.json'))
 def test_direct_platform_explicit_and_nested_cannot_downgrade(self):
  for op,argv,explicit in [('reserve',['python','campaign.py','reserve'],False),('platform',['python','campaign.py','platform','--block','reserve'],False),('outer',['opaque'],True)]:
   with self.subTest(op=op),tempfile.TemporaryDirectory()as t:
    root=Path(t).resolve()
    def f(directory):
     self.assertIn('sealed-reserve',directory.parts);a.run_action(root,'nested',['ordinary'],lambda d:{'mean_duration':SECRET},sealed_reserve=False);return {'state':'CAPTURE_COMPLETE','mean_duration':SECRET}
    r=a.run_action(root,op,argv,f,sealed_reserve=explicit);self.assertNotIn('elapsed_ns',r);self.assert_sealed(root);self.assertTrue(any(SECRET in p.read_text()for p in(root/'evidence/sealed-reserve').rglob('terminal.json')))
 def test_real_outer_record_command_and_child_scope(self):
  with tempfile.TemporaryDirectory()as t:
   root=Path(t).resolve();(root/'python').mkdir()
   for name in('actions.py','record_command.py'):(root/'python'/name).write_bytes((P/name).read_bytes())
   (root/'python/campaign.py').write_text("import os,sys\nsys.path.insert(0,'python')\nfrom actions import run_action\nprint("+repr(SECRET)+")\nassert os.environ['GRANULAR_EVIDENCE_SENSITIVITY']=='SEALED_RESERVE'\nrun_action('.', 'nested', ['no-scope'], lambda d:{'model_error':"+repr(SECRET)+"})\n")
   c=subprocess.run([sys.executable,'-B','python/record_command.py','--why','synthetic','--',sys.executable,'-B','python/campaign.py','reserve'],cwd=root,capture_output=True);self.assertEqual(c.returncode,0,c.stderr);self.assertNotIn(SECRET.encode(),c.stdout+c.stderr);self.assert_sealed(root);self.assertTrue(any(SECRET.encode()in p.read_bytes()for p in(root/'evidence/sealed-reserve').rglob('*.log')))
 def test_failed_private_exception_and_subprocess(self):
  with tempfile.TemporaryDirectory()as t:
   root=Path(t).resolve()
   def f(d):raise ValueError(SECRET)
   with self.assertRaisesRegex(RuntimeError,'DETAILS_SEALED'):a.run_action(root,'reserve',['reserve'],f)
   self.assert_sealed(root)
   with self.assertRaisesRegex(RuntimeError,'DETAILS_SEALED'):a.subprocess_checked([sys.executable,'-c','import sys;print('+repr(SECRET)+');sys.exit(1)'],root,root/'evidence/actions/ordinary',env={**os.environ,a.SEALED_SCOPE_ENV:'SEALED_RESERVE'})
 def test_started_partial_is_public_integrity_only_and_env_restored(self):
  with tempfile.TemporaryDirectory()as t:
   root=Path(t).resolve();old=a.atomic_create_json
   def crash(path,value):
    if 'sealed-reserve'in path.parts:raise KeyboardInterrupt()
    return old(path,value)
   with patch.object(a,'atomic_create_json',crash),self.assertRaises(KeyboardInterrupt):a.run_action(root,'reserve',['reserve'],lambda d:{})
   self.assertNotIn(a.SEALED_SCOPE_ENV,os.environ);self.assert_sealed(root)
 def test_real_sigkill_retains_only_redacted_public_start(self):
  import time
  with tempfile.TemporaryDirectory()as t:
   root=Path(t).resolve();code="import sys,time;sys.path.insert(0,sys.argv[1]);from actions import run_action;run_action(sys.argv[2],'reserve',['reserve'],lambda d:time.sleep(30))";child=subprocess.Popen([sys.executable,'-B','-c',code,str(P),str(root)])
   try:
    deadline=time.monotonic()+5
    while not list((root/'evidence/actions').glob('*/started.json'))and time.monotonic()<deadline:time.sleep(.01)
    self.assertTrue(list((root/'evidence/actions').glob('*/started.json')));child.kill();child.wait(timeout=5);self.assert_sealed(root)
   finally:
    if child.poll()is None:child.kill();child.wait()
 def test_normal_behavior_unchanged(self):
  with tempfile.TemporaryDirectory()as t:
   root=Path(t).resolve();r=a.run_action(root,'ordinary',['ordinary'],lambda d:{'normal':True});self.assertIn('elapsed_ns',r);self.assertIn('started_utc_ns',r);self.assertTrue(r['result']['normal']);self.assertFalse((root/'evidence/sealed-reserve').exists())
if __name__=='__main__':unittest.main()

class ClosedPublication(unittest.TestCase):
 def test_known_equals_abbreviations_and_false_filename(self):
  for args in (['python','campaign.py','platform','--block=reserve'],['python','campaign.py','platform','--blo=reserve'],['python','campaign.py','run','--until=reserve'],['python','campaign.py','run','--unt=reserve'],['python','campaign.py','run','--unt','reserve']):self.assertTrue(a.reserve_scope('engineering-command',args))
  self.assertFalse(a.reserve_scope('engineering-command',['python','test_reserve.py']))
  self.assertFalse(a.reserve_scope('engineering-command',['python','other.py','--unt=reserve']))
 def test_closed_result_values_and_private_prefix(self):
  with tempfile.TemporaryDirectory()as t:
   root=Path(t).resolve();malformed={k:{'duration':SECRET}for k in('block','collection_complete','platform_complete','platform_gate_eligible')};malformed['state']=SECRET
   r=a.run_action(root,'reserve',['reserve'],lambda d:malformed);a.render_journal(root);self.assertNotIn(SECRET.encode(),public(root));self.assertEqual(r['result'],{'integrity_only':True,'status':'SUCCEEDED'})
   with a.inherited_reserve_scope(True):a.subprocess_checked([sys.executable,'-c','print('+repr(SECRET)+')'],root,root/'evidence/actions/ordinary/sealed-reserve')
   self.assertFalse((root/'evidence/actions/ordinary').exists());self.assertNotIn(SECRET.encode(),public(root))
 def test_canonical_private_symlink_refused_before_publication(self):
  with tempfile.TemporaryDirectory()as t:
   root=Path(t).resolve();(root/'evidence').mkdir();(root/'public').mkdir();(root/'evidence/sealed-reserve').symlink_to(root/'public',target_is_directory=True)
   with self.assertRaisesRegex(ValueError,'SEALED_DIRECTORY_SYMLINK'):a.run_action(root,'reserve',['reserve'],lambda d:{})
   self.assertFalse((root/'evidence/actions').exists());self.assertEqual(list((root/'public').iterdir()),[])
 def test_real_outer_equals_cli_keeps_raw_child_private(self):
  with tempfile.TemporaryDirectory()as t:
   root=Path(t).resolve();(root/'python').mkdir()
   for name in('actions.py','record_command.py'):(root/'python'/name).write_bytes((P/name).read_bytes())
   (root/'python/campaign.py').write_text('import os;assert os.environ["GRANULAR_EVIDENCE_SENSITIVITY"]=="SEALED_RESERVE";print('+repr(SECRET)+')')
   c=subprocess.run([sys.executable,'-B','python/record_command.py','--why','fixture','--',sys.executable,'-B','python/campaign.py','platform','--blo=reserve'],cwd=root,capture_output=True);self.assertEqual(c.returncode,0,c.stderr);self.assertNotIn(SECRET.encode(),c.stdout+c.stderr);self.assertNotIn(SECRET.encode(),public(root))
