"""Actual unchanged project source bytes, synthetic native-lock activation seam."""
import contextlib,hashlib,json,sys,tempfile,unittest
from pathlib import Path
H=Path(__file__).resolve().parent;ROOT=H.parents[2]
sys.path.insert(0,str(H));from capsule import Capsule,authority
sys.path.insert(0,str(ROOT/'python'));from actions import campaign_lock
from operation_native_lease import NativeLease,_KEY
FREEZE_SHA='c21aaa1358968f7fb157b80b29542f6ea0eba583986fa99032870df3710e464d'
def archived_baseline():
 raw=(ROOT/'evidence/source/freeze.json').read_bytes();assert hashlib.sha256(raw).hexdigest()==FREEZE_SHA
 return {r['path']:r for r in json.loads(raw)['artifacts']}
MODULES=('controller','actions','archive','qualification','operations','budget_policy','calibration_epoch_admission','calibration_epoch_runtime','calibration_epoch_reference_map')
class NativeCapsule(unittest.TestCase):
 @contextlib.contextmanager
 def fixture(self):
  with tempfile.TemporaryDirectory()as tmp:
   root=Path(tmp).resolve();(root/'objects').mkdir();refs={};baseline=archived_baseline()
   for name in MODULES:
    row=baseline['python/'+name+'.py'];raw=(ROOT/row['archived_path']).read_bytes();digest=hashlib.sha256(raw).hexdigest();assert digest==row['sha256'] and len(raw)==row['bytes'];(root/'objects'/digest).write_bytes(raw);logical=dict(path='python/'+name+'.py',bytes=len(raw),sha256=digest);refs[logical['path']]=(logical,dict(logical,path='objects/'+digest))
   manager=campaign_lock(root)
   with manager:
    lease=NativeLease(_KEY,root,manager);proof=dict(initial=None,immutable=refs,dynamic={'evidence/ledgers/calibration.jsonl'},request_prefix='evidence/attempts/calibration/',modules={});token=authority.Activation(authority._KEY,root,'calibration',2,manager,lease,proof);authority._LIVE[id(token)]=token
    try:yield Capsule(token).prepare(),root
    finally:token._active=False;authority._LIVE.pop(id(token),None)
 def test_real_full_modules_and_native_cell(self):
  with self.fixture()as(c,root):
   self.assertEqual(c.modules['controller'].CellState.can_dispatch.__code__.co_filename[:17],'verified-archive:');self.assertNotEqual(c.modules['controller'],sys.modules.get('controller'));self.assertTrue(c.can_dispatch(dict(cap=2,conditioning=2,retained=3),[]));self.assertFalse(c.can_dispatch(dict(cap=0,conditioning=2,retained=3),[]));self.assertIn('calibration_epoch_admission',c.modules);self.assertIn('calibration_epoch_runtime',c.modules)
 def test_pending_retains_native_refusal(self):
  with self.fixture()as(c,root):
   with self.assertRaisesRegex(RuntimeError,'UNRESOLVED_INVOCATION'):c.can_dispatch(dict(cap=8,conditioning=2,retained=3),[dict(record_type='DISPATCH',attempt_id='x')])
 def test_ambient_source_and_code_not_adopted(self):
  with self.fixture()as(c,root):
   (root/'python').mkdir();(root/'python/controller.py').write_text('raise Exception("draft")');self.assertTrue(c.can_dispatch(dict(cap=8,conditioning=2,retained=3),[]));c.modules['controller'].CellState.can_dispatch=lambda self:False
   with self.assertRaisesRegex(ValueError,'MODULE_CHANGED'):c.can_dispatch(dict(cap=8,conditioning=2,retained=3),[])
 def test_real_read_records_no_ambient_io(self):
  with self.fixture()as(c,root):
   p=root/'ordinary.jsonl';p.write_text('{}\n')
   with self.assertRaisesRegex(ValueError,'UNDECLARED_IO'):c.call('controller','read_records',str(p))
 def test_fresh_dynamic_native_parser(self):
  with self.fixture()as(c,root):
   p=root/'evidence/ledgers/calibration.jsonl';p.parent.mkdir();p.write_bytes(b'{"attempt_id":"one"}\n');self.assertEqual(c.project_ledger('evidence/ledgers/calibration.jsonl'),[{'attempt_id':'one'}]);p.write_bytes(b'{"attempt_id":"two"}\n');self.assertEqual(c.project_ledger('evidence/ledgers/calibration.jsonl'),[{'attempt_id':'two'}]);p.write_bytes(b'{}')
   with self.assertRaisesRegex(ValueError,'LEDGER_TORN_RECORD'):c.project_ledger('evidence/ledgers/calibration.jsonl')
   p.unlink();p.symlink_to('/does-not-exist')
   with self.assertRaisesRegex(ValueError,'SYMLINK'):c.project_ledger('evidence/ledgers/calibration.jsonl')
 def test_import_and_network_denied(self):
  with self.fixture()as(c,root):
   with self.assertRaisesRegex(ValueError,'UNDECLARED_IMPORT'):c._import('boto3')
   with self.assertRaisesRegex(ValueError,'UNDECLARED_IO'):
    with c.boundary():__import__('socket').socket()
 def test_stdlib_function_code_tamper(self):
  with self.fixture()as(c,root):
   fn=c.stdlib['json'].loads;old=fn.__code__
   try:
    fn.__code__=(lambda *a,**kw:None).__code__
    with self.assertRaisesRegex(ValueError,'STDLIB_CHANGED'):c.can_dispatch(dict(cap=8,conditioning=2,retained=3),[])
   finally:fn.__code__=old
 def test_descriptor_and_annotation_fingerprint(self):
  from capsule import graph_fingerprint
  def f(x):return x
  f.__module__='controller'
  class Holder:pass
  Holder.__module__='controller';Holder.static=staticmethod(f);before=graph_fingerprint(Holder,{'controller'})
  f.__code__=(lambda x:None).__code__;self.assertNotEqual(before,graph_fingerprint(Holder,{'controller'}));before=graph_fingerprint(Holder,{'controller'});f.__annotations__={'x':'mutated'};self.assertNotEqual(before,graph_fingerprint(Holder,{'controller'}));Holder.method=classmethod(f);before=graph_fingerprint(Holder,{'controller'});f.__code__=(lambda x:1).__code__;self.assertNotEqual(before,graph_fingerprint(Holder,{'controller'}))
 def test_actual_artifact_mirror_staticmethod_tamper(self):
  with self.fixture()as(c,root):
   fn=vars(c.modules['controller'].ArtifactMirrorSession)['_identity'].__func__;fn.__code__=(lambda reference:('tampered',)).__code__
   with self.assertRaisesRegex(ValueError,'MODULE_CHANGED'):c.check()
if __name__=='__main__':unittest.main()
