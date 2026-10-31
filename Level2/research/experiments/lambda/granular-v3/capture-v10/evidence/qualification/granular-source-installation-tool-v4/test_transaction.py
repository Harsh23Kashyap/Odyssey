"""Isolated temp-tree transaction tests. No actual source install or approval."""
import hashlib,importlib.util,json,os,stat,subprocess,sys,tempfile,time,unittest
from pathlib import Path
HERE=Path(__file__).resolve().parent
s=importlib.util.spec_from_file_location('source_install',HERE/'transaction_core.py');tool=importlib.util.module_from_spec(s);s.loader.exec_module(tool)

def fixture(root):
 paths={}
 for name,data in [('calibration',b'synthetic-ledger\n'),('stop',b'synthetic-stop')]:
  p=root/'invariants'/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(data);paths[name]=p
 a=root/'python/a.py';a.parent.mkdir();a.write_bytes(b'old-a');os.chmod(a,0o600)
 rows=[]
 for target,data in [('python/a.py',b'new-a'),('python/newpkg/b.py',b'new-b')]:
  p=root/'packet'/target;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(data);current=root/target
  rows.append({'target':target,'before_expected':tool.reference(root,current) if current.exists() else None,'after_candidate_ref':tool.reference(root,p),'operation':'REPLACE' if current.exists() else 'CREATE'})
 return rows,paths,{'synthetic_test_only':True}

def call(root,rows,paths,authorization,**kwargs):
 with tool.campaign_lock(root):return tool.transaction(root,rows,paths,authorization,**kwargs)

def killed(root,rows,paths,authorization,phase):
 config=root/'fixture.json';config.write_text(json.dumps({'rows':rows,'paths':{k:str(v) for k,v in paths.items()},'authorization':authorization,'phase':phase}))
 code="""import importlib.util,json,sys,time
from pathlib import Path
s=importlib.util.spec_from_file_location('i',sys.argv[1]);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);r=Path(sys.argv[2]);c=json.loads((r/'fixture.json').read_text());original=m.create
def create(path,raw):
 original(path,raw)
 if c['phase']=='backup' and path.name=='0.bin':(r/'ready').write_text('yes');time.sleep(60)
def apply(root,target,raw,mode):
 m.atomic_replace(root,target,raw,mode)
 if c['phase']=='apply' and target==c['rows'][0]['target']:(r/'ready').write_text('yes');time.sleep(60)
m.create=create
with m.campaign_lock(r):m.transaction(r,c['rows'],{k:Path(v) for k,v in c['paths'].items()},c['authorization'],apply_step=apply)
"""
 process=subprocess.Popen([sys.executable,'-B','-c',code,str(HERE/'transaction_core.py'),str(root)])
 try:
  deadline=time.monotonic()+10
  while not (root/'ready').exists() and time.monotonic()<deadline:time.sleep(.01)
  if not (root/'ready').exists():raise AssertionError('child never reached crash checkpoint')
  process.kill();process.wait(timeout=5)
 finally:
  if process.poll() is None:process.kill();process.wait()
 return next((root/'evidence/qualification/calibration-source-installations').iterdir())

class Install(unittest.TestCase):
 def test_two_exact_new_files_removed_on_rollback_but_foreign_bytes_preserved(self):
  for foreign in (False,True):
   with self.subTest(foreign=foreign),tempfile.TemporaryDirectory()as d:
    root=Path(d).resolve();rows,paths,auth=fixture(root);f=root/'packet/c.py';f.write_bytes(b'new-c');rows.append({'target':'python/newpkg/c.py','before_expected':None,'after_candidate_ref':tool.reference(root,f),'operation':'CREATE'})
    def fail(root,target,raw,mode):
     tool.atomic_replace(root,target,raw,mode)
     if target.endswith('c.py'):
      if foreign:(root/target).write_bytes(b'foreign')
      raise RuntimeError('after second create')
    with self.assertRaises(RuntimeError):call(root,rows,paths,auth,apply_step=fail)
    self.assertEqual((root/'python/a.py').read_bytes(),b'old-a');self.assertFalse((root/'python/newpkg/b.py').exists())
    if foreign:self.assertEqual((root/'python/newpkg/c.py').read_bytes(),b'foreign')
    else:self.assertFalse((root/'python/newpkg/c.py').exists())
 def test_success_and_completed_resume_refused_without_rollback(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d).resolve();rows,paths,auth=fixture(root);result=call(root,rows,paths,auth);directory=root/result['transaction'];terminal=(directory/'terminal.json').read_bytes()
   with self.assertRaisesRegex(ValueError,'TERMINAL_TRANSACTION_CANNOT_RESUME'):call(root,rows,paths,auth,resume=directory.name)
   self.assertEqual((root/'python/a.py').read_bytes(),b'new-a');self.assertEqual((root/'python/newpkg/b.py').read_bytes(),b'new-b');self.assertEqual((directory/'terminal.json').read_bytes(),terminal)
 def test_rollback_restores_bytes_modes_and_created_directories(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d).resolve();rows,paths,auth=fixture(root)
   def fail(root,target,raw,mode):
    tool.atomic_replace(root,target,raw,mode)
    if target.endswith('b.py'):raise RuntimeError('injected write failure')
   with self.assertRaisesRegex(RuntimeError,'injected'):call(root,rows,paths,auth,apply_step=fail)
   self.assertEqual((root/'python/a.py').read_bytes(),b'old-a');self.assertEqual(stat.S_IMODE((root/'python/a.py').stat().st_mode),0o600);self.assertFalse((root/'python/newpkg').exists())
   terminal=next((root/'evidence/qualification/calibration-source-installations').glob('*/terminal.json'));self.assertEqual(json.loads(terminal.read_bytes())['status'],'ROLLED_BACK')
 def test_sigkill_during_backup_recovers_without_using_afterimage_as_before(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d).resolve();rows,paths,auth=fixture(root);directory=killed(root,rows,paths,auth,'backup');self.assertFalse((directory/'beforeimages.json').exists());self.assertEqual((root/'python/a.py').read_bytes(),b'old-a')
   result=call(root,rows,paths,auth,resume=directory.name);self.assertEqual(result['status'],'INSTALLED_SOURCE_BYTES_ONLY_NOT_GATE_ADMISSION');self.assertEqual((directory/'beforeimages/0.bin').read_bytes(),b'old-a')
 def test_sigkill_after_partial_apply_resumes_exact_before_after_states(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d).resolve();rows,paths,auth=fixture(root);directory=killed(root,rows,paths,auth,'apply');self.assertEqual((root/'python/a.py').read_bytes(),b'new-a');self.assertFalse((root/'python/newpkg/b.py').exists())
   call(root,rows,paths,auth,resume=directory.name);self.assertEqual((root/'python/newpkg/b.py').read_bytes(),b'new-b')
 def test_manifest_count_target_existence_mode_and_hash_tamper_fail_before_resume(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d).resolve();rows,paths,auth=fixture(root);directory=killed(root,rows,paths,auth,'apply');original=json.loads((directory/'beforeimages.json').read_bytes());seal=json.loads((directory/'beforeimages-ready.json').read_bytes())
   variants=[[],[dict(original[0],target='python/other.py'),original[1]],[dict(original[0],existed=False),original[1]],[dict(original[0],mode=0o777),original[1]],[dict(original[0],ref=dict(original[0]['ref'],sha256='0'*64)),original[1]]]
   for altered in variants:
    (directory/'beforeimages.json').write_bytes(tool.encoded(altered));changed=dict(seal,manifest_ref=tool.reference(root,directory/'beforeimages.json'));(directory/'beforeimages-ready.json').write_bytes(tool.encoded(changed))
    with self.assertRaises(ValueError):call(root,rows,paths,auth,resume=directory.name)
    self.assertEqual((root/'python/a.py').read_bytes(),b'new-a');self.assertFalse((root/'python/newpkg/b.py').exists())
 def test_unreviewed_source_bytes_and_bad_resume_path_fail_closed(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d).resolve();rows,paths,auth=fixture(root)
   for resume in ('../escape','a'*31,'a'*33,'G'*32):
    with self.assertRaisesRegex(ValueError,'RESUME_ID'):call(root,rows,paths,auth,resume=resume)
   self.assertFalse((root/'evidence/qualification/calibration-source-installations').exists());(root/'python/a.py').write_bytes(b'unknown')
   with self.assertRaisesRegex(ValueError,'UNREVIEWED_TARGET_BYTES'):call(root,rows,paths,auth)
 def test_ledger_or_ack_change_rolls_sources_back_and_blocks_next_transaction(self):
  for kind in ('ledger','ack'):
   with self.subTest(kind=kind),tempfile.TemporaryDirectory() as d:
    root=Path(d).resolve();rows,paths,auth=fixture(root)
    def mutate(root,target,raw,mode):
     tool.atomic_replace(root,target,raw,mode)
     if target==rows[0]['target']:
      if kind=='ledger':paths['calibration'].write_bytes(b'external-change')
      else:
       p=root/'evidence/control/stop-resumed.json';p.parent.mkdir(parents=True,exist_ok=True);p.write_text('external-ack')
    with self.assertRaises(ValueError):call(root,rows,paths,auth,apply_step=mutate)
    self.assertEqual((root/'python/a.py').read_bytes(),b'old-a')
    terminal=next((root/'evidence/qualification/calibration-source-installations').glob('*/terminal.json'));self.assertEqual(json.loads(terminal.read_bytes())['status'],'ROLLBACK_FAILED_REQUIRES_MANUAL_RECOVERY')
    with self.assertRaisesRegex(ValueError,'PREVIOUS_MANUAL_RECOVERY_REQUIRED'):call(root,rows,paths,auth)
if __name__=='__main__':unittest.main()
