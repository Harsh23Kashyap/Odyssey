import importlib.util,tempfile,json,os,unittest
from pathlib import Path
s=importlib.util.spec_from_file_location('partial',Path(__file__).with_name('check.py'));m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
class Partial(unittest.TestCase):
 def fixture(self,root):
  a=root/'a.rmeta';b=root/'b.rmeta';a.write_bytes(b'compilerfixture');os.link(a,b)
  def row(p):
   t=p.stat();return {'path':p.name,'sha256':m.sha(p),'stat':[t.st_dev,t.st_ino,t.st_size,t.st_mtime_ns,t.st_ctime_ns,t.st_mode,t.st_nlink]}
  rows=[row(a),row(b)];tx=root/'tx';tx.mkdir();(tx/'intent.json').write_text('{}');(tx/'failure.json').write_text('{}');(tx/'00000-started.json').write_text(json.dumps(rows[0]));a.unlink();(tx/'00000-done.json').write_text(json.dumps({'path':a.name,'sha256':rows[0]['sha256']}));return rows,tx,b
 def test_known_self_alias_passes_no_new_unlink(self):
  with tempfile.TemporaryDirectory()as t:
   root=Path(t);rows,tx,b=self.fixture(root);result=m.reconcile_files(root,tx,rows,1);self.assertEqual(result['remaining_count'],1);self.assertEqual(result['remaining_known_self_aliases'][0]['current_nlink'],1);self.assertTrue(b.exists())
 def test_body_change_refuses(self):
  with tempfile.TemporaryDirectory()as t:
   root=Path(t);rows,tx,b=self.fixture(root);b.write_bytes(b'changed')
   with self.assertRaises(ValueError):m.reconcile_files(root,tx,rows,1)
 def test_unknown_alias_change_refuses(self):
  with tempfile.TemporaryDirectory()as t:
   root=Path(t);rows,tx,b=self.fixture(root);os.link(b,root/'unknown.rmeta')
   with self.assertRaises(ValueError):m.reconcile_files(root,tx,rows,1)
 def test_ctime_change_after_recorded_unlink_refuses(self):
  with tempfile.TemporaryDirectory()as t:
   root=Path(t);rows,tx,b=self.fixture(root);os.chmod(b,0o644)
   with self.assertRaises(ValueError):m.reconcile_files(root,tx,rows,1)
 def test_progress_and_absence_refuse(self):
  for mode in ['done','started','reappeared','extra']:
   with self.subTest(mode=mode),tempfile.TemporaryDirectory()as t:
    root=Path(t);rows,tx,b=self.fixture(root)
    if mode=='done':(tx/'00000-done.json').write_text('{}')
    elif mode=='started':(tx/'00000-started.json').write_text('{}')
    elif mode=='reappeared':(root/'a.rmeta').write_bytes(b'compilerfixture')
    else:(tx/'other.json').write_text('{}')
    with self.assertRaises(ValueError):m.reconcile_files(root,tx,rows,1)
if __name__=='__main__':unittest.main()
