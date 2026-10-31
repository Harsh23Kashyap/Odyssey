import contextlib,hashlib,importlib.util,json,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
H=Path(__file__).resolve().parent;R=H.parents[2];sys.path.insert(0,str(R/'python'));import controller
s=importlib.util.spec_from_file_location('presend',H/'recover.py');m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
@contextlib.contextmanager
def lock(root):yield
class Recovery(unittest.TestCase):
 def fixture(self,r):
  req=dict(attempt_id=m.ATTEMPT,cell_id=m.CELL,block='calibration');(r/'attempt').mkdir();p=r/'attempt/request.json';p.write_bytes(m.encoded(req));d=dict(record_type='DISPATCH',attempt_id=m.ATTEMPT,cell_id=m.CELL,block='calibration',request_path='attempt/request.json',request_sha256=m.sha(p.read_bytes()));ledger=r/'ledger.jsonl';ledger.write_bytes(m.encoded(d))
  def ref(p):return dict(path=str(p.relative_to(r)),bytes=p.stat().st_size,sha256=m.sha(p.read_bytes()))
  t=r/'trace';t.write_text('endpoint.py", line 198\nrequest = self.create_request(request_dict, operation_model)\ncredentials.py", line 2643\nraise LoginRefreshRequired() from e\ncontroller.py", line 2303\nCreateOAuth2Token operation: The refresh token has expired.');e=r/'error';e.write_bytes(m.encoded(dict(attempt_id=m.ATTEMPT,type='LoginRefreshRequired',pending=True)))
  sub=dict(attempt_id=m.ATTEMPT,cell_id=m.CELL,refs=[ref(t),ref(e)],trace_ref=ref(t),error_ref=ref(e),ledger_ref=ref(ledger),request_sha256=d['request_sha256'],attempt_directory='attempt',attempt_namespace=m.namespace(r,'attempt'));review=dict(status='ROOT_APPROVED_EXACT_LOCAL_PRESEND_RESOLUTION',subject_sha256=m.sha(m.encoded(sub)),tool_sha256=m.sha((H/'recover.py').read_bytes()));return sub,review,d
 def test_native_pending_and_cap_preserved_and_completed_refused(self):
  with tempfile.TemporaryDirectory()as t:
   r=Path(t);s,v,d=self.fixture(r);before=controller.CellState({'cap':1,'conditioning':2,'retained':3},[d]);self.assertEqual(before.pending,[m.ATTEMPT]);m.transact(r,s,v,'tx',lock);rows=[json.loads(x)for x in(r/'ledger.jsonl').read_bytes().splitlines()];after=controller.CellState({'cap':1,'conditioning':2,'retained':3},rows);self.assertEqual(after.pending,[]);self.assertEqual(len(after.dispatches),1);self.assertFalse(after.can_dispatch());self.assertEqual(after.retained,0);self.assertNotIn('observation',rows[-1]);self.assertEqual(rows[-1]['outcome'],'PROVEN_NONEXECUTION_BEFORE_SEND')
   with self.assertRaisesRegex(ValueError,'TERMINAL'):m.transact(r,s,v,'tx',lock)
 def test_tamper_review_trace_request_and_foreign_suffix(self):
  for kind in ('review','trace','request','suffix'):
   with self.subTest(kind=kind),tempfile.TemporaryDirectory()as t:
    r=Path(t);s,v,d=self.fixture(r)
    if kind=='review':v['tool_sha256']='0'*64
    elif kind=='trace':(r/'trace').write_text('changed')
    elif kind=='request':(r/'attempt/request.json').write_text('{}')
    else:
     with(r/'ledger.jsonl').open('ab')as f:f.write(b'{}\n')
    with self.assertRaises(ValueError):m.transact(r,s,v,'tx',lock)
    self.assertFalse((r/'tx/terminal.json').exists())
 def test_crash_after_append_resumes_without_second_append(self):
  with tempfile.TemporaryDirectory()as t:
   r=Path(t);s,v,d=self.fixture(r);orig=m.create
   def crash(p,b):
    if p.name=='terminal.json':raise KeyboardInterrupt()
    return orig(p,b)
   with patch.object(m,'create',crash),self.assertRaises(KeyboardInterrupt):m.transact(r,s,v,'tx',lock)
   raw=(r/'ledger.jsonl').read_bytes();m.transact(r,s,v,'tx',lock);self.assertEqual((r/'ledger.jsonl').read_bytes(),raw)
 def test_symlink_and_protected_and_external_refused(self):
  import socket
  with tempfile.TemporaryDirectory()as t:
   r=Path(t);s,v,d=self.fixture(r);(r/'link').symlink_to(r/'ledger.jsonl')
   with self.assertRaisesRegex(ValueError,'SYMLINK'):m.safe(r,'link')
   with m.barriers():
    with self.assertRaisesRegex(RuntimeError,'EXTERNAL'):socket.getaddrinfo('example.invalid',443)
    with self.assertRaisesRegex(ValueError,'PROTECTED'):(r/'evidence/sealed-reserve/never').open('rb')
 def test_durable_intent_then_evidence_change_refused(self):
  with tempfile.TemporaryDirectory()as t:
   r=Path(t);s,v,d=self.fixture(r);orig=m.create
   def crash(p,b):
    result=orig(p,b)
    if p.name=='intent.json':raise KeyboardInterrupt()
    return result
   with patch.object(m,'create',crash),self.assertRaises(KeyboardInterrupt):m.transact(r,s,v,'tx',lock)
   raw=(r/'ledger.jsonl').read_bytes();(r/'trace').write_text('foreign')
   with self.assertRaisesRegex(ValueError,'REF_CHANGED'):m.transact(r,s,v,'tx',lock)
   self.assertEqual((r/'ledger.jsonl').read_bytes(),raw)

 def test_new_final_evidence_and_nested_namespace_refused_before_intent(self):
  for name in ('invoke-response.bin','observation.json','artifact-index.json','new/completion.json'):
   with self.subTest(name=name),tempfile.TemporaryDirectory()as t:
    r=Path(t);s,v,d=self.fixture(r);p=r/'attempt'/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(b'contradiction')
    with self.assertRaisesRegex(ValueError,'ATTEMPT_NAMESPACE'):m.transact(r,s,v,'tx',lock)
    self.assertFalse((r/'tx/intent.json').exists())
 def test_new_final_evidence_after_intent_refuses_resume(self):
  with tempfile.TemporaryDirectory()as t:
   r=Path(t);s,v,d=self.fixture(r);orig=m.create
   def crash(p,b):
    result=orig(p,b)
    if p.name=='intent.json':raise KeyboardInterrupt()
    return result
   with patch.object(m,'create',crash),self.assertRaises(KeyboardInterrupt):m.transact(r,s,v,'tx',lock)
   before=(r/'ledger.jsonl').read_bytes();(r/'attempt/invoke-response.bin').write_bytes(b'new')
   with self.assertRaisesRegex(ValueError,'ATTEMPT_NAMESPACE'):m.transact(r,s,v,'tx',lock)
   self.assertEqual((r/'ledger.jsonl').read_bytes(),before)
