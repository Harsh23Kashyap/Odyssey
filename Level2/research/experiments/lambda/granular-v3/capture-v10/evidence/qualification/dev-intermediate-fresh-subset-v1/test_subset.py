import importlib.util,tempfile,unittest,json,hashlib
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace
s=importlib.util.spec_from_file_location('subset',Path(__file__).with_name('subset.py'));m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
class Subset(unittest.TestCase):
 def row(self,name,ino,nlink=1):return {'path':name,'sha256':'a'*64,'stat':[1,ino,5,10,20,33188,nlink]}
 def test_entire_touched_inode_group_excluded(self):
  rows=[self.row('old',3,2),self.row('alias',3,2),self.row('untouched',4),self.row('otherhardlink',5,2)];calls=[]
  def identity(row):calls.append(row['path']);return row['stat']
  self.assertEqual([r['path']for r in m.select(rows,1,identity)],['untouched']);self.assertNotIn('alias',calls)
 def test_no_fresh_drift_accepted(self):
  rows=[self.row('done',1),self.row('remaining',2)]
  for index in range(7):
   def identity(row):v=list(row['stat']);v[index]+=1;return v
   with self.assertRaises(ValueError):m.select(rows,1,identity)
 def test_empty_subset_not_fabricated(self):
  rows=[self.row('done',1,2),self.row('alias',1,2)];self.assertEqual(m.select(rows,1,lambda _:self.fail('touched queried')),[])
 def test_actual_pinned_helpers_and_no_active_apply(self):
  a,b=m.modules();self.assertEqual(a.sha(m.ROOT/m.OLD),m.OLD_SHA);self.assertEqual(b.COUNT,486);self.assertEqual(a.FIXED_INVENTORY_SHA,'2aa1fb0c3f9adf0395b739a8f0f3bc6643111305c10d13194f4eb4e11f0bf2dc')
 def test_genuine_format_recon_receipt_and_tamper(self):
  with tempfile.TemporaryDirectory()as t:
   root=Path(t);d=root/m.RECON;d.mkdir(parents=True);argv=['python',m.CHECK];result={'status':'READ_ONLY_PARTIAL_RECONCILIATION_CONSISTENT_NOT_RESUMED','done_count':486,'remaining_count':4893,'new_unlinks':0,'original_failure_preserved':True};(d/'command.stdout.log').write_text(json.dumps(result));(d/'command.stderr.log').write_text('');terminal={'status':'SUCCEEDED','argv':argv};(d/'terminal.json').write_text(json.dumps(terminal));(d/'command-started.json').write_text(json.dumps({'argv':argv}));(d/'command-exit.json').write_text(json.dumps({'argv':argv,'exit_code':0,'stdout_sha256':m.sha(d/'command.stdout.log'),'stderr_sha256':m.sha(d/'command.stderr.log')}));helper=SimpleNamespace(clean_path=lambda root,name:root/name,sha=m.sha)
   with patch.object(m,'ROOT',root),patch.object(m,'RECON_SHA',m.sha(d/'terminal.json')):
    self.assertEqual(m.recon_receipt(helper)['path'],m.RECON+'/terminal.json');terminal['argv']=['true'];(d/'terminal.json').write_text(json.dumps(terminal))
    with self.assertRaises(ValueError):m.recon_receipt(helper)
 def test_no_old_resume_or_namespace_exemption(self):
  source=Path(m.__file__).read_text();self.assertNotIn('resume=',source);self.assertNotIn('file.is_relative_to(HERE)',source);self.assertIn("'EXACT_NEW_ROOT_REVIEW_REQUIRED'",source);self.assertIn("'FINAL_NLINK1_REQUIRED'",source);self.assertIn("'dispatch_admitted':False",source)
if __name__=='__main__':unittest.main()
