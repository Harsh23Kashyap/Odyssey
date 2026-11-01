import importlib.util,tempfile,unittest,json,hashlib,ast
from pathlib import Path
s=importlib.util.spec_from_file_location('restore_only',Path(__file__).with_name('reclaim.py'));m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
class Restore(unittest.TestCase):
 def test_floor_unchanged_default_and_explicit_metadata_bound(self):
  with self.assertRaises(ValueError):m.restore_space_guard(m.MIN_FREE-1,False)
  m.restore_space_guard(m.MIN_FREE,False)
  m.restore_space_guard(m.RESTORE_METADATA_RESERVE,True)
  with self.assertRaises(ValueError):m.restore_space_guard(m.RESTORE_METADATA_RESERVE-1,True)
 def test_fixed_selection_actual_readonly_identity(self):
  v=m.fixed_inventory(m.ROOT,m.ROOT/m.FIXED_INVENTORY_REL);self.assertEqual(len(v['eligible_files']),5379)
  with tempfile.TemporaryDirectory()as t:
   p=Path(t)/'copy.json';p.write_text('{}')
   with self.assertRaises(ValueError):m.fixed_inventory(m.ROOT,p)
 def test_original_selection_bytes_and_all_guards_preserved(self):
  original=m.ROOT/'evidence/qualification/future-dev-intermediate-reclaim-v1/reclaim.py'
  def fs(p):return {n.name:ast.dump(n,include_attributes=False)for n in ast.parse(p.read_text()).body if isinstance(n,ast.FunctionDef)}
  a,b=fs(original),fs(Path(m.__file__))
  for name in ['clean_path','identity','live_compile','tracked','validate_row','current_protected','durable']:self.assertEqual(a[name],b[name],name)
 def test_review_and_no_dispatch_claim_source(self):
  s=Path(m.__file__).read_text();self.assertIn("review.get('restore_headroom_only')is True",s);self.assertIn("review.get('metadata_reserve_bytes')==RESTORE_METADATA_RESERVE",s);self.assertIn("'INCOMPLETE_HEADROOM_REQUIRES_REVIEW'",s);self.assertIn("'worker_dispatch_admitted':False",s);self.assertIn("ORIGINAL_SELECTION_METADATA_CHANGED",s)
class ApplyFixture(unittest.TestCase):
 def test_actual_transaction_belowfloor_only_temp_nonexec_files(self):
  from unittest.mock import patch
  from types import SimpleNamespace
  import sys
  sys.path.insert(0,str(m.ROOT/'python'))
  import actions
  with tempfile.TemporaryDirectory()as t:
   repo=Path(t).resolve();root=repo/'capture';root.mkdir();here=root/'packet';here.mkdir();target=repo/'Level2/research/experiments/lambda/granular-v3/crates/granular-trace/target/debug/cache.rmeta';target.parent.mkdir(parents=True);target.write_bytes(b'fixture compiler intermediate');row={'path':str(target.relative_to(repo)),'stat':m.identity(target),'sha256':m.sha(target)};inventory={'eligible_files':[row]};ip=here/'inventory.json';ip.write_text(json.dumps(inventory));review={'status':'ROOT_APPROVED_EXACT_DEV_INTERMEDIATE_UNLINK','inventory_sha256':m.sha(ip),'tool_sha256':m.sha(Path(m.__file__)),'restore_headroom_only':True,'worker_dispatch_floor_bytes':m.MIN_FREE,'metadata_reserve_bytes':m.RESTORE_METADATA_RESERVE};rp=here/'review.json';rp.write_text(json.dumps(review));beforefree=m.RESTORE_METADATA_RESERVE+1
   def free(_):return SimpleNamespace(free=beforefree if target.exists()else m.MIN_FREE+1)
   with patch.object(m,'HERE',here),patch.object(m,'fixed_inventory',return_value=inventory),patch.object(m,'live_compile'),patch.object(m,'tracked',return_value=set()),patch.object(m,'refuse_current_proof_references'),patch.object(m,'current_protected',return_value={'synthetic':'unchanged'}),patch.object(m.shutil,'disk_usage',side_effect=free):
    result=m.apply(repo,root,ip,rp,restore=True)
   self.assertFalse(target.exists());self.assertEqual(result['status'],'COMPLETE');tx=Path(result['transaction']);intent=json.loads((tx/'intent.json').read_bytes());terminal=json.loads((tx/'terminal.json').read_bytes());self.assertTrue(intent['restore_headroom_only']);self.assertFalse(terminal['worker_dispatch_admitted']);self.assertTrue((tx/'00000-started.json').exists());self.assertTrue((tx/'00000-done.json').exists())
if __name__=='__main__':unittest.main()
