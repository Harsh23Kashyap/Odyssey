import hashlib,importlib.util,json,os,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
H=Path(__file__).resolve().parent;s=importlib.util.spec_from_file_location('reclaim',H/'reclaim.py');m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
class Reclaim(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name).resolve();self.target=self.root/'project/target/debug/incremental';self.target.mkdir(parents=True)
  self.freeze=self.root/'project/evidence/source/freeze.json';self.freeze.parent.mkdir(parents=True);self.freeze.write_text('{"artifacts": []}')
  self.rows=[]
  for n,name in enumerate(('query-cache.bin','dep-graph.bin','work-products.bin')):
   p=self.target/('session'+str(n))/name;p.parent.mkdir();p.write_bytes((name*10).encode());st=p.stat();self.rows.append(dict(path=str(p),sha256=hashlib.sha256(p.read_bytes()).hexdigest(),**m.fingerprint(st)))
  self.keep=self.target/'session0/session.lock';self.keep.write_text('keep');self.output=self.root/'project/target/debug/bootstrap';self.output.write_text('binary retained')
  self.plan={'target':str(self.target),'rows':self.rows,'selected_files':3,'source_freeze_ref':m.reference(self.freeze),'required_future_build_guard_bytes':1}
  self.inventory=self.root/'inventory.json';self.inventory.write_bytes(m.encoded(self.plan));self.iref=m.reference(self.inventory);self.tref=m.reference(H/'reclaim.py')
  self.review=self.root/'review.json';self.review.write_bytes(m.encoded({'status':'BOUNDED_GO_FOR_EXACT_COMPILER_INCREMENTAL_CACHE_RECLAMATION','inventory_ref':self.iref,'tool_ref':self.tref,'apply_authorized':True,'cloud_admission':False}));self.rref=m.reference(self.review);self.directory=self.root/'transactions/one'
 def tearDown(self):self.tmp.cleanup()
 def run_tx(self,apply=False,**kw):return m.transaction(self.plan,self.iref,self.tref,self.rref,self.directory,apply=apply,process_check=lambda:None,**kw)
 def test_dry_run_no_mutation(self):
  m.validate_plan(self.plan,self.target,3);r=self.run_tx();self.assertEqual(r['unlink_count'],0);self.assertFalse(self.directory.exists());self.assertTrue(all(Path(x['path']).exists()for x in self.rows))
 def test_exact_apply_retains_lock_binary_and_progress(self):
  r=self.run_tx(True);self.assertEqual(r['removed_this_run'],3);self.assertTrue(self.keep.exists()and self.output.exists());self.assertTrue((self.directory/'intent.json').is_file());self.assertEqual(len(list(self.directory.glob('*-done.json'))),3)
  r=self.run_tx(True);self.assertTrue(r['already_complete'])
 def test_interrupted_after_unlink_resumes_only_same_per_file_intent(self):
  def interrupt(i):raise KeyboardInterrupt('test interruption after unlink')
  with self.assertRaises(KeyboardInterrupt):self.run_tx(True,after_unlink=interrupt)
  self.assertFalse(Path(self.rows[0]['path']).exists());self.assertFalse((self.directory/'0000-done.json').exists());self.assertTrue((self.directory/'0000-started.json').exists());self.assertTrue(list(self.directory.glob('failed-*.json')))
  r=self.run_tx(True);self.assertEqual(r['absent_after_intent_this_run'],1);self.assertEqual(r['removed_this_run'],2)
 def test_missing_without_per_file_intent_refused(self):
  Path(self.rows[0]['path']).unlink()
  with self.assertRaisesRegex(ValueError,'MISSING_WITHOUT'):self.run_tx(True)
  self.assertFalse(self.directory.exists())
 def test_wrong_review_prevents_intent_and_unlink(self):
  self.review.write_text('{}');self.rref=m.reference(self.review)
  with self.assertRaisesRegex(ValueError,'BOUNDED_REVIEW'):self.run_tx(True)
  self.assertFalse(self.directory.exists());self.assertTrue(all(Path(x['path']).exists()for x in self.rows))
 def test_changed_source_or_cache_refused(self):
  p=Path(self.rows[-1]['path']);p.write_text('changed')
  with self.assertRaisesRegex(ValueError,'IDENTITY_CHANGED'):self.run_tx(True)
  self.assertTrue(Path(self.rows[0]['path']).exists())
 def test_ancestor_symlink_and_foreign_filename_refused(self):
  self.plan['rows'][0]['path']=str(self.target/'session0/foreign.bin')
  with self.assertRaisesRegex(ValueError,'PATH_SCOPE'):m.validate_plan(self.plan,self.target,3)
  link=self.root/'alias';link.symlink_to(self.target,target_is_directory=True)
  with self.assertRaisesRegex(ValueError,'SYMLINK'):m.no_links(link/'session0/query-cache.bin')
 def test_process_check_immediately_before_unlink(self):
  calls=[]
  def checker():
   calls.append(1)
   if len(calls)==3:raise ValueError('LIVE_COMPILER_OR_LINKER')
  with self.assertRaisesRegex(ValueError,'LIVE_COMPILER'):m.transaction(self.plan,self.iref,self.tref,self.rref,self.directory,apply=True,process_check=checker)
  self.assertTrue(all(Path(x['path']).exists()for x in self.rows));self.assertTrue((self.directory/'0000-started.json').exists())
 def test_tampered_resume_per_file_intent_refused(self):
  with self.assertRaises(KeyboardInterrupt):self.run_tx(True,after_unlink=lambda i:(_ for _ in ()).throw(KeyboardInterrupt()))
  p=self.directory/'0000-started.json';os.chmod(p,0o644);v=json.loads(p.read_text());v['row_sha256']='bad';p.write_bytes(m.encoded(v))
  with self.assertRaisesRegex(ValueError,'PER_FILE_INTENT_CHANGED'):self.run_tx(True)
 def test_inode_replacement_or_reappeared_path_refused(self):
  self.run_tx(True);Path(self.rows[0]['path']).write_text('new cache')
  with self.assertRaisesRegex(ValueError,'REAPPEARED'):self.run_tx(True)
 def test_changed_source_freeze_refused_without_unlink(self):
  self.freeze.write_text('{"artifacts": ["changed"]}')
  with self.assertRaisesRegex(ValueError,'REFERENCE_CHANGED'):self.run_tx(True)
  self.assertFalse(self.directory.exists());self.assertTrue(all(Path(x['path']).exists()for x in self.rows))
 def test_live_process_names_detected(self):
  with patch.object(m.subprocess,'check_output',return_value='123 /bin/rustc\n'):
   with self.assertRaisesRegex(ValueError,'LIVE_COMPILER_OR_LINKER'):m.no_compilers()
if __name__=='__main__':unittest.main()
