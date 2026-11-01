import importlib.util,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
spec=importlib.util.spec_from_file_location('compression_candidate',Path(__file__).with_name('compress.py'));c=importlib.util.module_from_spec(spec);spec.loader.exec_module(c)
class Cases(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name).resolve();self.rel='target/debug/deps/fixture.rlib';self.p=self.root/self.rel;self.p.parent.mkdir(parents=True);self.p.write_bytes(b'fixture-compression-test\n'*(16384));self.p.chmod(0o640);self.row=c.snapshot(self.root,self.rel);self.tx=self.root/'tx';self.tx.mkdir()
 def run_one(self,run=None):
  with patch.object(c,'no_writers'),patch.object(c,'closed'),patch.object(c,'space'):
   if run:
    with patch.object(c.subprocess,'run',side_effect=run):return c.one(self.root,self.row,self.tx,0)
   return c.one(self.root,self.row,self.tx,0)
 def test_real_ditto_fixture_same_bytes(self):
  before=self.p.read_bytes();result=self.run_one();self.assertEqual(self.p.read_bytes(),before);self.assertEqual(result['status'],'SAME_BYTES_PATH_COMPRESSED');self.assertLess(result['after']['allocated_bytes'],self.row['allocated_bytes']);self.assertTrue((self.tx/'0.DONE.json').exists())
 def test_failed_copy_no_replace(self):
  inode=self.p.stat().st_ino
  class R:returncode=1
  with self.assertRaisesRegex(RuntimeError,'DITTO_FAILED'):self.run_one(lambda *a,**k:R())
  self.assertEqual(self.p.stat().st_ino,inode)
 def test_copy_mismatch_no_replace(self):
  original=c.subprocess.run;inode=self.p.stat().st_ino
  def corrupt(argv,**kw):
   r=original(argv,**kw);Path(argv[-1]).write_bytes(b'wrong');return r
  with self.assertRaises(RuntimeError):self.run_one(corrupt)
  self.assertEqual(self.p.stat().st_ino,inode);self.assertEqual(c.digest(self.p),self.row['sha256'])
 def test_changed_source_no_replace(self):
  self.p.write_bytes(b'changed'*65536)
  with self.assertRaisesRegex(RuntimeError,'SOURCE_DRIFT'):self.run_one()
  self.assertEqual(self.p.read_bytes(),b'changed'*65536)
 def test_foreign_release_symlink_hardlink(self):
  for p in ['src/lib.rs','target/release/worker','evidence/build/output-role-candidate/a796dff3405a03e1bb96571604716621f306135f97da89aa98d93b5a7c4b1482/attempt-1/cargo-target/release/worker']:
   with self.assertRaisesRegex(RuntimeError,'FOREIGN_SCOPE'):c.snapshot(self.root,p)
  link=self.p.parent/'alias';link.symlink_to(self.p)
  with self.assertRaisesRegex(RuntimeError,'SYMLINK'):c.snapshot(self.root,str(link.relative_to(self.root)))
  import os
  os.link(self.p,self.p.parent/'hard')
  with self.assertRaisesRegex(RuntimeError,'SINGLE_LINK'):c.snapshot(self.root,self.rel)
 def test_existing_start_refuses(self):
  c.create(self.tx/'0.STARTED.json',{})
  with self.assertRaises(FileExistsError):self.run_one()
 def test_low_space_before_intent(self):
  with patch.object(c,'no_writers'),patch.object(c,'closed'),patch.object(c,'space',side_effect=RuntimeError('FREE_SPACE_GUARD')):
   with self.assertRaisesRegex(RuntimeError,'FREE_SPACE'):c.one(self.root,self.row,self.tx,0)
  self.assertFalse((self.tx/'0.STARTED.json').exists())
if __name__=='__main__':unittest.main()

class NativeLockFixture(unittest.TestCase):
 def test_actual_native_campaign_lock_temp(self):
  import sys
  project=Path(__file__).resolve().parents[3]
  sys.path.insert(0,str(project/'python'))
  from actions import campaign_lock
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);(root/'evidence/locks').mkdir(parents=True)
   with campaign_lock(root):self.assertTrue((root/'evidence/locks/campaign.lock').exists())

class FullApplyFixture(unittest.TestCase):
 def setUp(self):
  import sys
  project=Path(__file__).resolve().parents[3];sys.path.insert(0,str(project/'python'))
  from actions import run_action
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name).resolve()
  self.p=self.root/'target/debug/deps/generated.rlib';self.p.parent.mkdir(parents=True);self.p.write_bytes(b'fixture-only-native-receipt\n'*16384);self.p.chmod(0o640)
  self.protected=self.root/'protected-fixture.txt';self.protected.write_text('synthetic protected bytes')
  self.argv=['python3','evidence/qualification/current-debug-cache-selection-v4/select_cache.py','--build-action','a'*32,'--output','evidence/qualification/current-debug-cache-selection-v4/proposal.json']
  # Genuine native serialization; callback is synthetic, NOT actual census evidence.
  receipt=run_action(self.root,'engineering-command',self.argv,lambda directory:{'fixture_only':True})
  terminal=self.root/'evidence/actions'/receipt['action_id']/'terminal.json'
  self.doc={'schema':'FINITE_HOST_COMPRESSION_PLAN_V1','rows':[c.snapshot(self.root,str(self.p.relative_to(self.root)))]}
  self.refs=[{'path':'protected-fixture.txt','sha256':c.digest(self.protected)}]
  self.review={'status':'ROOT_APPROVED_EXACT_HOST_COMPRESSION','plan_sha256':c.hashlib.sha256(c.encoded(self.doc)).hexdigest(),'tool_sha256':c.digest(Path(c.__file__)),'protected_refs':self.refs,'ack_relative':'ACK.json','census_v4_terminal_ref':{'path':str(terminal.relative_to(self.root)),'sha256':c.digest(terminal)},'census_v4_argv':self.argv,'restoration_space_policy':{'allow_restoration_below_dispatch_floor':True,'dispatch_floor_unchanged':51539607552,'min_operation_reserve':1024**3}}
 def perform(self):
  class V:f_bavail=2*1024**3;f_frsize=1
  with patch.object(c,'no_writers'),patch.object(c,'closed'),patch.object(c.os,'statvfs',return_value=V()):
   c.apply(self.root,self.doc,self.review,'evidence/qualification/transparent-host-compression-transactions/fixture',self.refs)
 def test_genuine_schema3_native_lock_full_apply_below_dispatch_floor(self):
  original=self.p.read_bytes();self.perform();self.assertEqual(self.p.read_bytes(),original)
  terminal=self.root/'evidence/qualification/transparent-host-compression-transactions/fixture/TERMINAL.json';self.assertEqual(c.json.loads(terminal.read_bytes())['status'],'COMPLETE_SAME_BYTES_AND_PATHS');self.assertEqual(self.protected.read_text(),'synthetic protected bytes')
 def test_missing_below_floor_allowance_refuses_before_tx(self):
  self.review.pop('restoration_space_policy')
  with self.assertRaisesRegex(RuntimeError,'RESTORATION_ALLOWANCE'):self.perform()
  self.assertFalse((self.root/'evidence/qualification/transparent-host-compression-transactions').exists())
 def test_wrong_operation_and_argv_refuse(self):
  self.review['census_v4_argv']=['python3','other.py']
  with self.assertRaisesRegex(RuntimeError,'CENSUS_ARGV'):self.perform()
 def test_native_interrupted_receipt_accepted_not_fake_cancelled(self):
  from actions import run_action
  def stop(directory):raise KeyboardInterrupt('synthetic explicit cancellation')
  with self.assertRaises(KeyboardInterrupt):run_action(self.root,'engineering-command',self.argv,stop)
  paths=list((self.root/'evidence/actions').glob('*/terminal.json'))
  path=next(p for p in paths if c.json.loads(p.read_bytes())['status']=='INTERRUPTED')
  self.review['census_v4_terminal_ref']={'path':str(path.relative_to(self.root)),'sha256':c.digest(path)}
  self.assertEqual(c.census_terminal(self.root,self.review)['status'],'INTERRUPTED')
 def test_reserve_and_dispatch_floor_are_explicit_and_bounded(self):
  for policy in ({'allow_restoration_below_dispatch_floor':False,'dispatch_floor_unchanged':c.MIN_FREE,'min_operation_reserve':1024**3},{'allow_restoration_below_dispatch_floor':True,'dispatch_floor_unchanged':1,'min_operation_reserve':1024**3},{'allow_restoration_below_dispatch_floor':True,'dispatch_floor_unchanged':c.MIN_FREE,'min_operation_reserve':True}):
   with self.assertRaises(RuntimeError):c.space(self.root,0,policy)

class SkipAndContinue(FullApplyFixture):
 def test_verified_no_reduction_stage_skip_then_next_file_compressed(self):
  import types
  second=self.root/'target/debug/deps/second.rlib';second.write_bytes(b'second compressible fixture\n'*20000);second.chmod(0o640);row2=c.snapshot(self.root,str(second.relative_to(self.root)));self.doc['rows'].append(row2);self.review['plan_sha256']=c.hashlib.sha256(c.encoded(self.doc)).hexdigest();original_inode=self.p.stat().st_ino;original_bytes=self.p.read_bytes();real=Path.lstat
  def same_allocation(path,*args,**kwargs):
   st=real(path,*args,**kwargs)
   if path.name=='0.compressed':
    fields={n:getattr(st,n)for n in dir(st)if n.startswith('st_')};fields['st_blocks']=self.doc['rows'][0]['allocated_bytes']//512;return types.SimpleNamespace(**fields)
   return st
  with patch.object(Path,'lstat',same_allocation):self.perform()
  tx=self.root/'evidence/qualification/transparent-host-compression-transactions/fixture';skip=c.json.loads((tx/'0.SKIPPED.json').read_bytes());self.assertEqual(skip['status'],'SKIPPED_NO_REDUCTION');self.assertFalse(skip['original_replaced']);self.assertEqual(self.p.stat().st_ino,original_inode);self.assertEqual(self.p.read_bytes(),original_bytes);self.assertTrue((tx/'0.compressed').exists());self.assertFalse((tx/'0.DONE.json').exists());self.assertTrue((tx/'1.DONE.json').exists());terminal=c.json.loads((tx/'TERMINAL.json').read_bytes());self.assertEqual(terminal['compressed_files'],1);self.assertEqual(terminal['skipped_no_reduction_files'],1)

class WorkspaceLocators(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.anchor=Path(self.tmp.name).resolve();self.root=self.anchor.joinpath(*c.CAPTURE_SUFFIX);self.root.mkdir(parents=True)
 def locator(self,scope=0):return {'kind':'WORKSPACE_DEBUG_CACHE_V1','relative_path':c.WORKSPACE_DEBUG_SCOPES[scope]+'/deps/fixture.rlib'}
 def body(self,loc):
  p=self.anchor/loc['relative_path'];p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(b'workspace fixture\n'*20000);p.chmod(0o640);return p
 def test_all_seven_exact_allowed_and_old_safe_not_widened(self):
  for i in range(7):
   loc=self.locator(i);p=self.body(loc);self.assertEqual(c.selected_path(self.root,loc),p);self.assertEqual(c.snapshot(self.root,loc)['path'],loc)
  with self.assertRaises(RuntimeError):c.safe(self.root,'../tpch-benchmark/target/debug/a.rlib')
 def test_foreign_absolute_parent_release_and_wrong_capture_refused(self):
  for name in ('../outside','/tmp/outside','Level2/other/target/debug/a.rlib',c.WORKSPACE_DEBUG_SCOPES[0]+'/release/a.rlib'):
   with self.assertRaises(RuntimeError):c.selected_path(self.root,{'kind':'WORKSPACE_DEBUG_CACHE_V1','relative_path':name})
  with self.assertRaisesRegex(RuntimeError,'CAPTURE_ROOT'):c.selected_path(self.anchor,self.locator())
 def test_workspace_symlink_hardlink_and_wrong_kind_refused(self):
  import os
  loc=self.locator();p=self.body(loc);alias=p.parent/'alias.rlib';alias.symlink_to(p)
  with self.assertRaisesRegex(RuntimeError,'SYMLINK'):c.selected_path(self.root,dict(loc,relative_path=str(alias.relative_to(self.anchor))))
  os.link(p,p.parent/'hard')
  with self.assertRaisesRegex(RuntimeError,'SINGLE_LINK'):c.snapshot(self.root,loc)
  with self.assertRaisesRegex(RuntimeError,'LOCATOR'):c.selected_path(self.root,dict(loc,kind='GENERIC'))
 def test_selected_and_staging_filesystem_mismatch_refuse(self):
  import types
  loc=self.locator();p=self.body(loc);real=Path.lstat
  def foreign(path,*args,**kwargs):
   s=real(path,*args,**kwargs)
   if path==p:
    vals={k:getattr(s,k)for k in dir(s)if k.startswith('st_')};vals['st_dev']=s.st_dev+1;return types.SimpleNamespace(**vals)
   return s
  with patch.object(Path,'lstat',foreign):
   with self.assertRaisesRegex(RuntimeError,'FILESYSTEM'):c.selected_path(self.root,loc)
  row=c.snapshot(self.root,loc);tx=self.root/'transaction';tx.mkdir();realstat=Path.stat
  def otherstage(path,*args,**kwargs):
   st=realstat(path,*args,**kwargs)
   if path==tx:return types.SimpleNamespace(st_dev=st.st_dev+1)
   return st
  with patch.object(Path,'stat',otherstage),patch.object(c,'no_writers'),patch.object(c,'closed'),patch.object(c,'space'):
   with self.assertRaisesRegex(RuntimeError,'STAGING_FILESYSTEM'):c.one(self.root,row,tx,0)
  self.assertFalse((tx/'0.STARTED.json').exists())
 def test_workspace_actual_ditto_samebytes_and_source_mode(self):
  loc=self.locator();p=self.body(loc);row=c.snapshot(self.root,loc);tx=self.root/'evidence/qualification/tmp';tx.mkdir(parents=True)
  with patch.object(c,'no_writers'),patch.object(c,'closed'),patch.object(c,'space'):result=c.one(self.root,row,tx,0)
  self.assertEqual(result['status'],'SAME_BYTES_PATH_COMPRESSED');self.assertEqual(c.digest(p),row['sha256']);self.assertEqual(p.stat().st_mode&0o777,row['mode'])
