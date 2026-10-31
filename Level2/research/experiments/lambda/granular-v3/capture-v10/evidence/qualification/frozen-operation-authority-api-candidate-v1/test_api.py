"""Synthetic API fixtures; never actual campaign admission."""
import contextlib,hashlib,importlib.util,json,os,sys,tempfile,unittest
from pathlib import Path
H=Path(__file__).resolve().parent
sys.path.insert(0,str(H));import frozen_operation_authority as api
sys.path.insert(0,str(H.parent/'frozen-operation-authority-primitive-v2'));from authority import NativeLease,_KEY
sys.path.insert(0,str(H.parents[2]/'python'));from actions import campaign_lock
class API(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name).resolve();(self.root/'config').mkdir();(self.root/'config/campaign.json').write_bytes(b'{}');self.ref={'path':'config/campaign.json','bytes':2,'sha256':hashlib.sha256(b'{}').hexdigest()}
 def tearDown(self):self.tmp.cleanup()
 @contextlib.contextmanager
 def token(self):
  manager=campaign_lock(self.root)
  with manager:
   lease=NativeLease(_KEY,self.root,manager);proof=dict(initial=object(),immutable={self.ref['path']:(self.ref,self.ref)},dynamic={'config/campaign.json'},request_prefix='evidence/attempts/calibration/',modules={});a=api.Activation(api._KEY,self.root,'calibration',1,manager,lease,proof);api._LIVE[id(a)]=a
   try:yield a
   finally:a._active=False;api._LIVE.pop(id(a),None)
 def test_reads_handles_scope(self):
  with self.token()as a:
   self.assertIs(api.require_activation(a),a);self.assertEqual(a.read_immutable({'path':self.ref['path']}),b'{}');self.assertEqual(a.read_dynamic(self.ref['path']),b'{}');h=a.store_static(b'{"a":1}\n');self.assertEqual(a.load_static(h),b'{"a":1}\n');a.consume_initial_epoch()
   with self.assertRaisesRegex(ValueError,'ALREADY_CONSUMED'):a.consume_initial_epoch()
   a.begin_projection()
   with self.assertRaisesRegex(ValueError,'LIMIT'):a.begin_projection()
   with self.assertRaisesRegex(ValueError,'NOT_YET_INTEGRATED'):a.assert_capsule_entry('controller','run_block')
  with self.assertRaises(ValueError):api.require_activation(a)
 def test_mutation_symlink_and_unknown(self):
  with self.token()as a:
   (self.root/self.ref['path']).write_bytes(b'[]')
   with self.assertRaisesRegex(ValueError,'BODY_CHANGED'):a.read_immutable(self.ref)
   with self.assertRaises(ValueError):a.read_dynamic('evidence/ledgers/reserve.jsonl')
   with self.assertRaises(ValueError):a.read_dynamic('../outside')
   (self.root/self.ref['path']).unlink();(self.root/self.ref['path']).symlink_to('/does-not-exist')
   with self.assertRaisesRegex(ValueError,'SYMLINK'):a.read_dynamic(self.ref['path'])
 def test_foreign_handles_and_boolean(self):
  with self.token()as a:
   h=api.StaticHandle(api._KEY,object(),b'{}')
   with self.assertRaises(ValueError):a.load_static(h)
   with self.assertRaises(ValueError):api.require_activation(True)
   with self.assertRaises(ValueError):a.assert_operation(self.root,'discovery')
 def test_pid_alias_and_lease(self):
  with self.token()as a:
   a._pid=-1
   with self.assertRaises(ValueError):a.read_dynamic(self.ref['path'])
   a._pid=os.getpid();a._lease.file.close()
   with self.assertRaises(ValueError):a.read_dynamic(self.ref['path'])
 def test_native_adapter_no_success_callback(self):
  import inspect
  self.assertEqual(list(inspect.signature(api.native_operation).parameters),['root','operation','limit']);s=inspect.getsource(api._native_proof);self.assertIn('view=load_admitted_epoch(',s);self.assertIn('freeze_sha=verify_sources(root)',s)
 def test_actual_root_refuses_before_import(self):
  with self.assertRaisesRegex(ValueError,'ACTUAL_ROOT_EXECUTION_FORBIDDEN'):
   with api.native_operation(H.parents[2],'calibration',1):pass
if __name__=='__main__':unittest.main()
