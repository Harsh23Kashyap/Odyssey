import copy,importlib.util,os,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
s=importlib.util.spec_from_file_location('cow',Path(__file__).with_name('cow.py'));c=importlib.util.module_from_spec(s);s.loader.exec_module(c)
@unittest.skipUnless(sys.platform=='darwin','Actual clonefile requires Darwin; no fallback')
class Tests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.r=Path(self.tmp.name).resolve();self.source=self.r/'source';self.dest=self.r/'dest';self.source.write_bytes(b'original tiny payload');self.dest.write_bytes(self.source.read_bytes());os.utime(self.dest,ns=(1_500_000_000_000_000_000,1_500_000_001_000_000_000));self.pair={'source':'source','destination':'dest','bytes':self.source.stat().st_size,'sha256':c.digest(self.source)}
 def test_actual_clone_private_writes_distinct_inode_nlink(self):
  before=c.snapshot(self.source);stage=self.r/'clone';c.clone(self.source,stage);after=c.snapshot(self.source);self.assertTrue(c.source_identity(before,after));self.assertNotEqual(stage.stat().st_ino,self.source.stat().st_ino);self.assertEqual((stage.stat().st_nlink,self.source.stat().st_nlink),(1,1));stage.write_bytes(b'private clone write');self.assertEqual(self.source.read_bytes(),b'original tiny payload');self.source.write_bytes(b'private source write');self.assertEqual(stage.read_bytes(),b'private clone write')
 def test_actual_clone_source_nlink10_unchanged(self):
  for i in range(9):os.link(self.source,self.r/('source-alias'+str(i)))
  before=c.snapshot(self.source);stage=self.r/'clone';c.clone(self.source,stage);self.assertEqual(c.snapshot(self.source)['nlink'],10);self.assertTrue(c.source_identity(before,c.snapshot(self.source)));self.assertEqual(stage.stat().st_nlink,1);stage.write_bytes(b'private');self.assertEqual((self.r/'source-alias0').read_bytes(),b'original tiny payload')
 def test_actual_replace_preserves_dest_times_metadata_and_source(self):
  expected=c.checked_pair(self.r,self.pair);events=[];after=c.replace_pair(self.r,self.pair,expected,lambda name,value:events.append((name,value)));self.assertEqual([x[0]for x in events],['STARTED','DONE']);self.assertNotEqual(after['inode'],expected['destination']['inode']);self.assertEqual(after['atime_ns'],expected['preserve_destination_atime_ns']);self.assertEqual(after['mtime_ns'],expected['preserve_destination_mtime_ns']);self.assertTrue(c.source_identity(expected['source'],c.snapshot(self.source)));self.assertEqual(c.digest(self.dest),self.pair['sha256'])
 def test_failure_before_replace_leaves_original_and_source(self):
  expected=c.checked_pair(self.r,self.pair);inode=self.dest.stat().st_ino
  with patch.object(c.os,'replace',side_effect=OSError('fixture replacement failure')),self.assertRaises(OSError):c.replace_pair(self.r,self.pair,expected,lambda *x:None)
  self.assertEqual(self.dest.stat().st_ino,inode);self.assertEqual(c.digest(self.dest),self.pair['sha256']);self.assertEqual(c.digest(self.source),self.pair['sha256']);self.assertTrue(list(self.r.glob('.cow-stage-*')))
 def test_corrupt_stage_refuses_no_replace(self):
  expected=c.checked_pair(self.r,self.pair);inode=self.dest.stat().st_ino
  def corrupt(source,stage):c.clone(source,stage);stage.write_bytes(b'bad')
  with self.assertRaisesRegex(ValueError,'CLONE_SHA'):c.replace_pair(self.r,self.pair,expected,lambda *x:None,corrupt)
  self.assertEqual(self.dest.stat().st_ino,inode);self.assertEqual(c.digest(self.source),self.pair['sha256'])
 def test_symlink_and_existing_clone_destination_refuse(self):
  link=self.r/'link';link.symlink_to(self.source)
  with self.assertRaisesRegex(ValueError,'SYMLINK'):c.safe(self.r,'link')
  with self.assertRaises(OSError):c.clone(self.source,self.dest)
  with self.assertRaises(ValueError):c.safe(self.r,'../outside')
 def test_xattr_value_hashes_and_mismatch_refusal(self):
  import ctypes
  lib=ctypes.CDLL('/usr/lib/libSystem.B.dylib',use_errno=True);fn=lib.setxattr;fn.argtypes=[ctypes.c_char_p,ctypes.c_char_p,ctypes.c_void_p,ctypes.c_size_t,ctypes.c_uint32,ctypes.c_int];fn.restype=ctypes.c_int
  def setvalue(path,value):self.assertEqual(fn(os.fsencode(path),b'com.codex.cow-fixture',value,len(value),0,0x41),0)
  setvalue(self.source,b'same');setvalue(self.dest,b'same');expected=c.checked_pair(self.r,self.pair);events=[];after=c.replace_pair(self.r,self.pair,expected,lambda *x:events.append(x));self.assertEqual(after['xattrs'],expected['destination']['xattrs']);self.assertEqual(c.snapshot(self.source)['xattrs'],after['xattrs'])
  setvalue(self.dest,b'different');inode=self.dest.stat().st_ino
  with self.assertRaisesRegex(ValueError,'METADATA_WOULD_DIFFER'):c.checked_pair(self.r,self.pair)
  self.assertEqual(self.dest.stat().st_ino,inode)
 def test_actual_nonempty_acl_copied(self):
  import subprocess
  for path in (self.source,self.dest):
   result=subprocess.run(['/bin/chmod','+a','everyone allow read',str(path)],capture_output=True,text=True);self.assertEqual(result.returncode,0,result.stderr)
  self.addCleanup(lambda:[subprocess.run(['/bin/chmod','-N',str(p)],capture_output=True)for p in(self.source,self.dest)])
  expected=c.checked_pair(self.r,self.pair);self.assertTrue(expected['destination']['acl_entries']);after=c.replace_pair(self.r,self.pair,expected,lambda *x:None);self.assertEqual(after['acl_entries'],expected['destination']['acl_entries'])
 def test_fixed_census_and_root_scope_refuse(self):
  p=self.r/c.CENSUS;p.parent.mkdir(parents=True);p.write_bytes(b'{}')
  with self.assertRaisesRegex(ValueError,'EXACT_CENSUS'):c.authorities(self.r)
  with self.assertRaisesRegex(ValueError,'FIXED_CAPTURE'):c.roots(self.r)
 def test_index_current_and_recovered_source_declarations(self):
  a='a'*64;b='b'*64;index={'ledgers':[{'path':c.SOURCE_PREFIX+'/raw/discovery.jsonl','sha256':a}],'source_recovery':[{'current_preserved_path':c.SOURCE_PREFIX+'/source-objects/'+b,'current_sha256':b,'expected_sha256':a,'original_recovered':True}]};result=c.index_payloads(index);self.assertEqual(len(result),3);self.assertEqual(result[c.SOURCE_PREFIX+'/source-objects/'+a],a)
class RootRegression(unittest.TestCase):
 def test_actual_fixed_root_metadata_only(self):
  self.assertEqual(c.roots(c.CAPTURE),(c.CAPTURE,c.CAPTURE.parent))
  with self.assertRaisesRegex(ValueError,'FIXED_CAPTURE'):c.roots(c.CAPTURE/'..'/c.CAPTURE.name)
  with self.assertRaisesRegex(ValueError,'RELATIVE_SCOPE'):c.safe(c.CAPTURE,'.')
 def test_fixed_root_symlink_ancestry_refused(self):
  from unittest.mock import patch
  with tempfile.TemporaryDirectory()as raw:
   root=Path(raw).resolve();real=root/'real';real.mkdir();alias=root/'alias';alias.symlink_to(real,target_is_directory=True);cap=alias/'granular-v3'/'capture-v10';cap.mkdir(parents=True)
   with patch.object(c,'CAPTURE',cap):
    with self.assertRaisesRegex(ValueError,'CANONICAL_CAPTURE'):c.roots(cap)
 def test_actual_cli_noargs_reaches_argument_contract(self):
  import subprocess,sys
  r=subprocess.run([sys.executable,'-B',str(Path(c.__file__))],capture_output=True,text=True)
  self.assertNotEqual(r.returncode,0);self.assertIn('EXACT_PLAN_REVIEW_TRANSACTION',r.stderr);self.assertNotIn('RELATIVE_SCOPE',r.stderr)
if __name__=='__main__':unittest.main()
