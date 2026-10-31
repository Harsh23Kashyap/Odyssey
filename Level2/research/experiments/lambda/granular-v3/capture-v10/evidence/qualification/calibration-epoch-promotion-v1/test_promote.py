import importlib.util,json,subprocess,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
H=Path(__file__).resolve().parent;ROOT=H.parents[2];sys.path.insert(0,str(ROOT/'python'))
s=importlib.util.spec_from_file_location('promotion',H/'promote.py');m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
class Promotion(unittest.TestCase):
 def fixture(self,root):
  (root/'python').mkdir();(root/'sources').mkdir()
  for name,raw in [('old.py',b'original'),('new.py',b'updated'),('module.py',b'newmodule')]: (root/'sources'/name).write_bytes(raw)
  (root/'python/active.py').write_bytes(b'original')
  rows=[{'source':m.reference(root,'sources/module.py'),'destination':'python/newmodule.py','before':None,'after':m.reference(root,'sources/module.py')},
    {'source':m.reference(root,'sources/new.py'),'destination':'python/active.py','before':m.reference(root,'sources/old.py'),'after':m.reference(root,'sources/new.py')}]
  return {'schema_version':1,'review':{'fixture_only':True},'writes':rows,'cloud_admission':False}
 def test_help_no_writes(self):
  with tempfile.TemporaryDirectory() as d:
   out=subprocess.run([sys.executable,'-B',str(H/'promote.py'),'--help'],cwd=d,capture_output=True,text=True)
   self.assertEqual(out.returncode,0);self.assertIn('--dry-run',out.stdout);self.assertEqual(list(Path(d).iterdir()),[])
 def test_state_only_exact_before_after(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);plan=self.fixture(root);row=plan['writes'][1]
   self.assertEqual(m.current_state(root,row),'BEFORE');(root/'python/active.py').write_bytes(b'other');self.assertEqual(m.current_state(root,row),'INVALID')
 def test_install_preserves_and_resumes_exact_images(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);plan=self.fixture(root);real_replace=m.os.replace;calls=[]
   def interrupted(a,b):
    calls.append(str(b))
    if len(calls)==2:raise RuntimeError('fixture interruption')
    return real_replace(a,b)
   with patch.object(m,'plan',return_value=plan),patch.object(m.os,'replace',side_effect=interrupted):
    with self.assertRaisesRegex(RuntimeError,'interruption'):m.install(root)
   intent=root/m.HERE/'promotion-intent.json';self.assertTrue(intent.exists());self.assertEqual((root/'python/newmodule.py').read_bytes(),b'newmodule');self.assertEqual((root/'python/active.py').read_bytes(),b'original')
   before=root/m.HERE/'beforeimages'/plan['writes'][1]['before']['sha256'];self.assertEqual(before.read_bytes(),b'original')
   with patch.object(m,'plan',return_value=plan):
    result=m.install(root);self.assertFalse(result['invoke_allowed']);self.assertEqual((root/'python/active.py').read_bytes(),b'updated');self.assertEqual(m.install(root),result)
 def test_resume_rejects_changed_active(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);plan=self.fixture(root)
   m.exclusive(root,m.HERE+'promotion-intent.json',m.encoded(plan));(root/'python/active.py').write_bytes(b'foreign')
   with patch.object(m,'plan',return_value=plan):
    with self.assertRaisesRegex(ValueError,'UNREVIEWED_ACTIVE_BYTES'):m.install(root)
if __name__=='__main__':unittest.main()
