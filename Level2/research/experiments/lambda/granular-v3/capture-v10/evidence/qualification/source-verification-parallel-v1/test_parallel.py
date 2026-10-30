import sys
sys.dont_write_bytecode=True
import ast,hashlib,json,tempfile,threading,time,unittest
from pathlib import Path
from unittest.mock import patch
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[2];sys.path.insert(0,str(HERE));import parallel_verifier as p

def function(path,name):
 text=path.read_text();node=next(n for n in ast.parse(text).body if isinstance(n,ast.FunctionDef)and n.name==name);return ast.get_source_segment(text,node)+'\n'
IDENTITY=function(ROOT/'python/campaign.py','source_identity');VERIFY=function(ROOT/'python/archive.py','verify_sources')
class Tests(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.root=Path(self.temp.name).resolve();self.main=threading.get_ident();self.containment_threads=[];self.digest_threads=[];self.completed=[];self.failures={};self.paths_calls=0
  for rel,data in [('src/native.rs',b'abcd'),('src/vendor.rs',b'efgh'),('objects/native',b'abcd'),('objects/vendor',b'efgh'),('config/campaign.json',b'{}')]:
   f=self.root/rel;f.parent.mkdir(parents=True,exist_ok=True);f.write_bytes(data)
  self.freeze=self.root/'evidence/source/freeze.json';self.freeze.parent.mkdir(parents=True);self.record={'artifacts':[{'path':'src/native.rs','archived_path':'objects/native','bytes':4,'sha256':hashlib.sha256(b'abcd').hexdigest()},{'path':'src/vendor.rs','archived_path':'objects/vendor','bytes':4,'sha256':hashlib.sha256(b'efgh').hexdigest()}]};self.write()
  def paths(root,allow_pending_approvals=False):self.assertEqual(threading.get_ident(),self.main);self.paths_calls+=1;return sorted((Path(root)/'src').iterdir())
  def digest(path):
   rel=str(Path(path).relative_to(self.root));self.digest_threads.append((rel,threading.get_ident()))
   try:
    if rel=='src/native.rs':time.sleep(.01)
    if rel in self.failures:raise self.failures[rel]
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()
   finally:self.completed.append(rel)
  ns={'Path':Path};exec(function(ROOT/'python/archive.py','contained'),ns);original=ns['contained']
  def contained(root,rel):self.containment_threads.append(threading.get_ident());self.assertEqual(threading.get_ident(),self.main);return original(root,rel)
  self.digest=digest;self.contained=contained;c={'Path':Path,'json':json,'digest':digest,'source_paths':paths};exec(IDENTITY,c);a={'Path':Path,'json':json,'digest':digest,'source_paths':paths,'contained':contained};self.sequential=p.pinned_sequential._specialize(IDENTITY,VERIFY,c,a)
  self.stats={};source=VERIFY.replace('from campaign import source_identity','source_identity = _approval_identity').replace(p.LOOP,'_digest_loop(root, record, contained, digest, _workers, _window, _stats)');ns=dict(self.sequential.__globals__);ns.update(_digest_loop=p.digest_loop,_workers=4,_window=8,_stats=self.stats);exec(source,ns);self.parallel=ns['verify_sources']
 def write(self):self.freeze.write_text(json.dumps(self.record))
 def outcome(self,fn):
  try:return ('OK',fn(self.root))
  except BaseException as e:return(type(e).__name__,str(e))
 def same(self):self.assertEqual(self.outcome(self.sequential),self.outcome(self.parallel))
 def test_full_reads_only_digest_workers_final_freeze_main(self):
  self.same();self.digest_threads=[];self.paths_calls=0;self.parallel(self.root);self.assertEqual(self.paths_calls,2);self.assertEqual(len(self.digest_threads),5);self.assertTrue(all(t!=self.main for rel,t in self.digest_threads if rel!='evidence/source/freeze.json'));self.assertEqual(self.digest_threads[-1],('evidence/source/freeze.json',self.main));self.assertEqual(self.stats['submitted'],self.stats['consumed']);self.assertEqual(self.stats['active_digest_at_exit'],0);self.assertLessEqual(self.stats['peak_active_digest'],4);self.assertLessEqual(self.stats['peak_pending'],8)
 def test_same_size_native_current_archive_changes_and_repeat(self):
  for rel in ['src/native.rs','objects/native','src/vendor.rs','objects/vendor']:
   f=self.root/rel;old=f.read_bytes();f.write_bytes(b'xxxx');self.same();self.assertNotEqual(self.outcome(self.parallel)[0],'OK');f.write_bytes(old)
  self.assertEqual(self.outcome(self.parallel)[0],'OK');(self.root/'objects/native').write_bytes(b'xxxx');self.assertNotEqual(self.outcome(self.parallel)[0],'OK')
 def test_missing_symlink_size_add_delete_and_freeze_errors(self):
  f=self.root/'objects/native';f.unlink();self.same();f.symlink_to(self.root/'src/native.rs');self.same();f.unlink();f.write_bytes(b'bad');self.same();f.write_bytes(b'abcd');extra=self.root/'src/new.rs';extra.write_bytes(b'x');self.same();extra.unlink();(self.root/'src/native.rs').unlink();self.same();self.freeze.write_text('invalid');self.same()
 def test_deterministic_failure_order_and_all_submitted_consumed(self):
  (self.root/'objects/native').write_bytes(b'zzzz');(self.root/'src/vendor.rs').write_bytes(b'yyyy');self.failures['objects/vendor']=OSError('last digest failure');self.same();self.assertEqual(self.outcome(self.parallel),('ValueError','FROZEN_SOURCE_CHANGED: objects/native'));self.assertEqual(self.stats['submitted'],self.stats['consumed']);self.assertEqual(self.stats['digest_failures'],3);self.assertEqual(self.stats['active_digest_at_exit'],0)
 def test_first_digest_failure_beats_later_path_failure(self):
  self.failures['src/native.rs']=OSError('first digest failure');(self.root/'objects/native').unlink();self.same();self.assertEqual(self.outcome(self.parallel),('OSError','first digest failure'));self.assertGreater(self.stats['precheck_failures'],0);self.assertEqual(self.stats['submitted'],self.stats['consumed'])
 def test_bounds_and_bounded_failure_summary(self):
  for workers,window in [(0,2),(5,8),(True,2),(4,9),(4,2)]:
   with self.assertRaises(ValueError):p.digest_loop(self.root,self.record,self.contained,self.digest,workers,window)
  rows=self.record['artifacts']*20;stats={};bad=dict(artifacts=rows);self.failures.update({'src/native.rs':OSError('bad'),'src/vendor.rs':OSError('bad'),'objects/native':OSError('bad'),'objects/vendor':OSError('bad')})
  with self.assertRaises(OSError):p.digest_loop(self.root,bad,self.contained,self.digest,2,4,stats)
  self.assertEqual(stats['submitted'],80);self.assertEqual(stats['consumed'],80);self.assertLessEqual(stats['peak_pending'],4);self.assertLessEqual(len(stats['failure_samples']),8)
 def test_binary_native_artifact_and_missing_hash_exception_order(self):
  binary=b'\x7fELF\x00\xff\xfe\x00';(self.root/'src/bootstrap').write_bytes(binary);(self.root/'objects/bootstrap').write_bytes(binary);self.record['artifacts'].append({'path':'src/bootstrap','archived_path':'objects/bootstrap','bytes':len(binary),'sha256':hashlib.sha256(binary).hexdigest()});self.write();self.same();self.assertEqual(self.outcome(self.parallel)[0],'OK');(self.root/'objects/bootstrap').write_bytes(b'X'+binary[1:]);self.same();self.assertNotEqual(self.outcome(self.parallel)[0],'OK')
  del self.record['artifacts'][0]['sha256'];self.write();self.failures['src/native.rs']=OSError('digest before absent hash');self.same();self.assertEqual(self.outcome(self.parallel),('OSError','digest before absent hash'))
 def test_pending_benchmark_no_campaign_inputs(self):
  import benchmark
  with patch.object(sys,'argv',['benchmark.py']):benchmark.main()
 def test_actual_constructor_only_no_real_closure(self):
  old=sys.path[:]
  try:
   sys.path.insert(0,str(ROOT/'python'));import archive,campaign,actions
   fn=p.build_verifier(ROOT,archive,campaign,actions);self.assertTrue(callable(fn));errors=[]
   def background():
    try:fn(ROOT)
    except BaseException as e:errors.append((type(e).__name__,str(e)))
   t=threading.Thread(target=background);t.start();t.join();self.assertEqual(errors,[('ValueError','SERIAL_MAIN_CONTROL_THREAD_REQUIRED')])
  finally:sys.path[:]=old
if __name__=='__main__':unittest.main()
