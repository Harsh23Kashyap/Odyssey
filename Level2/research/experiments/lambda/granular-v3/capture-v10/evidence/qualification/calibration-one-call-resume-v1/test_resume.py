import hashlib,importlib.util,json,os,signal,subprocess,sys,tempfile,time,unittest
from pathlib import Path
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[2]
spec=importlib.util.spec_from_file_location('resume_once',HERE/'resume_once.py');tool=importlib.util.module_from_spec(spec);spec.loader.exec_module(tool)
sys.path.insert(0,str(ROOT/'python'));from actions import campaign_lock

def fixture(root):
 p=root/'evidence/control/stop-request.json';p.parent.mkdir(parents=True);raw=b'{"stop":"synthetic-isolated"}\n';p.write_bytes(raw)
 return {'run_id':'a'*32,'stop_request_ref':{'path':str(p.relative_to(root)),'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()},'generation':{'synthetic':'only'}}

def add(root,count=1):
 p=root/'evidence/raw/calibration.jsonl';p.parent.mkdir(parents=True,exist_ok=True)
 with p.open('ab') as f:
  for i in range(count):f.write(json.dumps({'record_type':'DISPATCH','attempt_id':str(i)}).encode()+b'\n')

class Transaction(unittest.TestCase):
 def test_genuine_native_lock_and_one_call_cleanup(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d).resolve();s=fixture(root);calls=[]
   def invoke():
    calls.append(1)
    with self.assertRaisesRegex(RuntimeError,'ANOTHER_OPERATION'): 
     with campaign_lock(root):pass
    self.assertTrue((root/'evidence/control/stop-resumed.json').exists());self.assertTrue((root/'evidence/control/calibration-one-call'/s['run_id']/'intent.json').is_file());add(root)
   result=tool.transaction(root,s,invoke,lambda:None,campaign_lock)
   self.assertEqual(len(calls),1);self.assertEqual(result['new_attempt_ids'],['0']);self.assertFalse((root/'evidence/control/stop-resumed.json').exists());self.assertTrue((root/'evidence/control/calibration-one-call'/s['run_id']/'ack-observed.json').is_file())
 def test_cli_exception_archives_ack_and_leaves_stop_exact(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d).resolve();s=fixture(root);old=(root/'evidence/control/stop-request.json').read_bytes()
   def fail():raise RuntimeError('ordinary CLI failed')
   with self.assertRaisesRegex(RuntimeError,'ordinary CLI'):tool.transaction(root,s,fail,lambda:None,campaign_lock)
   self.assertFalse((root/'evidence/control/stop-resumed.json').exists());self.assertEqual((root/'evidence/control/stop-request.json').read_bytes(),old)
   terminal=json.loads((root/'evidence/control/calibration-one-call'/s['run_id']/'terminal.json').read_bytes());self.assertEqual(terminal['status'],'FAILED')
 def test_pending_ack_and_unfinished_intent_fail_before_validate(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d).resolve();s=fixture(root);p=root/'evidence/control/stop-resumed.json';p.write_text('{}')
   with self.assertRaisesRegex(ValueError,'LEFTOVER_ACK'):tool.transaction(root,s,lambda:None,lambda:self.fail('validation must not run'),campaign_lock)
   p.unlink();folder=root/'evidence/control/calibration-one-call/unfinished';folder.mkdir(parents=True);(folder/'intent.json').write_text('{}')
   with self.assertRaisesRegex(ValueError,'UNFINISHED_INTENT'):tool.transaction(root,s,lambda:None,lambda:self.fail('validation must not run'),campaign_lock)
 def test_ack_tamper_preserved_and_two_dispatches_refused(self):
  for mode in ('ack','dispatches','stop'):
   with self.subTest(mode=mode),tempfile.TemporaryDirectory() as d:
    root=Path(d).resolve();s=fixture(root)
    def mutate():
     if mode=='ack':(root/'evidence/control/stop-resumed.json').write_text('{"changed":true}')
     elif mode=='stop':(root/'evidence/control/stop-request.json').write_text('{"changed":true}')
     else:add(root,2)
    with self.assertRaises(ValueError):tool.transaction(root,s,mutate,lambda:None,campaign_lock)
    folder=root/'evidence/control/calibration-one-call'/s['run_id'];self.assertFalse((folder/'terminal.json').exists())
    if mode=='ack':self.assertTrue((root/'evidence/control/stop-resumed.json').exists());self.assertEqual((folder/'ack-observed.json').read_bytes(),b'{"changed":true}')
 def test_killed_process_leaves_fail_closed_ack_and_releases_real_lock(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d).resolve();s=fixture(root);subject=root/'subject.json';subject.write_text(json.dumps(s))
   code="import sys,json,importlib.util,time;from pathlib import Path;sys.path.insert(0,sys.argv[3]);from actions import campaign_lock;s=importlib.util.spec_from_file_location('r',sys.argv[1]);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);root=Path(sys.argv[2]);m.transaction(root,json.loads((root/'subject.json').read_text()),lambda:time.sleep(60),lambda:None,campaign_lock)"
   process=subprocess.Popen([sys.executable,'-B','-c',code,str(HERE/'resume_once.py'),str(root),str(ROOT/'python')])
   try:
    deadline=time.monotonic()+10
    while not (root/'evidence/control/stop-resumed.json').exists() and time.monotonic()<deadline:time.sleep(.02)
    self.assertTrue((root/'evidence/control/stop-resumed.json').exists());process.kill();process.wait(timeout=5)
    with self.assertRaisesRegex(ValueError,'LEFTOVER_ACK'):tool.transaction(root,s,lambda:None,lambda:None,campaign_lock)
   finally:
    if process.poll() is None:process.kill();process.wait()
 def test_failed_preflight_creates_no_intent_or_ack(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d).resolve();s=fixture(root)
   def fail():raise ValueError('future state changed')
   with self.assertRaisesRegex(ValueError,'future state changed'):tool.transaction(root,s,lambda:self.fail('no call'),fail,campaign_lock)
   self.assertFalse((root/'evidence/control/stop-resumed.json').exists());self.assertFalse((root/'evidence/control/calibration-one-call').exists())
 def test_pinned_current_native_fatal_guards_remain_exact_source(self):
  conditions=json.loads((ROOT/tool.CONDITIONS).read_bytes());reference=conditions['controller_ref'];raw=(ROOT/reference['path']).read_bytes()
  self.assertEqual(len(raw),reference['bytes']);self.assertEqual(hashlib.sha256(raw).hexdigest(),reference['sha256'])
  text=raw.decode()
  for guard in ('UNRESOLVED_INVOCATION_REQUIRES_RECONCILIATION','BLOCK_CONTAINS_IDENTITY_OR_CORRECTNESS_FAILURE','unexpected_recorder_failure','calibration_epoch_dispatch_admission'):
   self.assertIn(guard,text)
  runner=(HERE/'resume_once.py').read_text();self.assertNotIn("patch.object(controller,'execute_attempt'",runner);self.assertNotIn("patch.object(controller,'run_block'",runner)
if __name__=='__main__':unittest.main()
