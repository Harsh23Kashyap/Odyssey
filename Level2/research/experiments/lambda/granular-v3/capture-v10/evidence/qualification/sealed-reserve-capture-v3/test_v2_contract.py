from pathlib import Path
import ast,contextlib,hashlib,io,json,os,sys,tempfile,types,unittest
from unittest.mock import patch
import test_sealed_capture as f
s=f.s
class Contract(unittest.TestCase):
 def fixture(self,root):return f.SealedTests().fixture(root)
 def test_nonreserve_exact_confirmation_coverage_and_pending_refusal(self):
  for fault in ('missing-map','pending'):
   with self.subTest(fault=fault),tempfile.TemporaryDirectory() as d:
    root=Path(d).resolve();cfg,v,c,api,meta,dns,runtime,mp=self.fixture(root);cfg['blocks']['confirmation']={'cells':1,'cap':24};rel='evidence/raw/confirmation.jsonl';target=root/rel;target.parent.mkdir(parents=True);target.write_bytes(s.raw_json({'record_type':'DISPATCH','attempt_id':'unresolved'}));v['nonreserve_ledgers']={} if fault=='missing-map' else {rel:{'exists':True,'sha256':s.sha(target)}};api.main=lambda *a:self.fail('pending other worker must block')
    with patch.dict(sys.modules,{'models':runtime}):result=s.run(root,mp,v,api,c,meta,dns)
    self.assertEqual(result['status'],'FAIL');self.assertFalse((root/'evidence/control/stop-resumed.json').exists())
 def test_foreign_cached_modules_fail_and_main_restores_path(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d).resolve();mp=root/'review.json';mp.write_bytes(b'{}');before=sys.path[:];foreign=types.SimpleNamespace(__file__='/foreign/campaign.py')
   with patch.object(s,'admission',return_value=(root,mp,{})),patch.dict(sys.modules,{'campaign':foreign,'controller':foreign}),patch.object(sys,'argv',['sealed','--root',str(root),'--admission',str(mp),'--admission-sha','hash','--apply']),contextlib.redirect_stdout(io.StringIO()) as out:code=s.main()
   self.assertEqual(code,1);self.assertEqual(sys.path,before);self.assertEqual(json.loads(out.getvalue())['status'],'FAIL');self.assertFalse((root/'evidence').exists())
 def test_complete_owned_ack_retires_after_postwrite_fsync_error(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d).resolve();cfg,v,c,api,meta,dns,runtime,mp=self.fixture(root);api.main=lambda *a:self.fail('failed ACK must block query');ack=root/'evidence/control/stop-resumed.json';original=s.os.fsync
   def fsync(fd):
    if ack.exists() and os.fstat(fd).st_ino==ack.stat().st_ino:raise OSError('synthetic fsync error')
    return original(fd)
   with patch.object(s.os,'fsync',side_effect=fsync),patch.dict(sys.modules,{'models':runtime}):result=s.run(root,mp,v,api,c,meta,dns)
   self.assertEqual(result['status'],'FAIL');self.assertTrue(result['owned_ack_retired']);self.assertFalse(ack.exists())
 def test_raw_reserve_alias_pin_rejected_without_reading(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d).resolve();target=root/'evidence/raw/reserve.jsonl';target.parent.mkdir(parents=True);target.write_bytes(b'NEVER_READ')
   tree=ast.parse(Path(s.__file__).read_text());function=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='admission');assignment=next(n for n in function.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='required' for t in n.targets));required=eval(compile(ast.Expression(assignment.value),'<synthetic required source>','eval'),s.__dict__)
   value={'schema_version':1,'status':'ROOT_REVIEWED_FINAL_SEALED_RESERVE_CAPTURE','reviewer':'synthetic','mode':'MACHINE_INTEGRITY_ONLY','unseal':False,'consumes_independence':False,'operation':'capture','gates':list(s.GATES),'policy':s.POLICY,'max_new_attempts':1,'max_new_sessions':1,'pins':{'evidence/raw/reserve.jsonl':'0'*64,**{rel:'0'*64 for rel in required}}};mp=root/'review.json';mp.write_bytes(s.raw_json(value));h=s.sha(mp);read=Path.read_bytes
   def guarded(p):
    if p==target:raise AssertionError('reserved alias was read')
    return read(p)
   with patch.object(Path,'read_bytes',guarded),self.assertRaisesRegex(ValueError,'PIN_SCOPE'):s.admission(root,mp,h)
 def test_source_or_admission_mutation_after_operation_cannot_pass(self):
  for fault in ('source','admission'):
   with self.subTest(fault=fault),tempfile.TemporaryDirectory() as d:
    root=Path(d).resolve();cfg,v,c,api,meta,dns,runtime,mp=self.fixture(root)
    def main(argv):
     s.append(root/s.LEDGER,{'record_type':'DISPATCH','attempt_id':'x','cell_id':'cell-0'});s.append(root/s.LEDGER,{'record_type':'OUTCOME','attempt_id':'x','cell_id':'cell-0','observation':{},'qualification':{}});api.dispatch(types.SimpleNamespace(command='reserve'))
     (root/'python/controller.py' if fault=='source' else mp).write_bytes(b'changed')
    api.main=main
    with patch.dict(sys.modules,{'models':runtime}):result=s.run(root,mp,v,api,c,meta,dns)
    self.assertEqual(result['status'],'FAIL');self.assertTrue(result['owned_ack_retired'])
if __name__=='__main__':unittest.main()
