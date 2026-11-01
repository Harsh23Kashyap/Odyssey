import importlib.util,tempfile,unittest,os,json,hashlib
from pathlib import Path
s=importlib.util.spec_from_file_location('cache_selection',Path(__file__).with_name('select_cache.py'));m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
class Test(unittest.TestCase):
 def test_exact_nonexec_host_scope_and_bound_proof_exclusion(self):
  with tempfile.TemporaryDirectory()as t:
   r=Path(t);d=r/'target/debug/deps';d.mkdir(parents=True);(d/'a.rlib').write_bytes(b'compiler');(d/'b.rmeta').write_bytes(b'other');(d/'keep.so').write_bytes(b'library');h=d/'test-123';h.write_bytes(bytes.fromhex('cffaedfe')+b'tinyfixture');h.chmod(0o700)
   rows=m.discover(r,{'target/debug/deps/test-123'});self.assertEqual(len(rows),3);e=r/'evidence/actions/a';e.mkdir(parents=True);(e/'proof.json').write_text(json.dumps({'artifact_path':'target/debug/deps/a.rlib','sha256':hashlib.sha256(b'compiler').hexdigest()}));ex,refs,n=m.census(r,rows);self.assertIn('target/debug/deps/a.rlib',ex);self.assertNotIn('target/debug/deps/b.rmeta',ex);self.assertTrue(all((r/x['path']).exists()for x in rows))
 def test_symlink_refused_and_unrecognized_executable_not_selected(self):
  with tempfile.TemporaryDirectory()as t:
   r=Path(t);d=r/'target/debug';d.mkdir(parents=True);a=d/'a.rlib';a.write_bytes(b'x');a.chmod(0o700);self.assertEqual(m.discover(r,set()),[]);(d/'alias.rmeta').symlink_to(a)
   with self.assertRaisesRegex(ValueError,'SYMLINK'):m.discover(r,set())
 def test_same_basename_exact_path_reference_both_orders(self):
  for reverse in (False,True):
   with self.subTest(reverse=reverse),tempfile.TemporaryDirectory()as t:
    r=Path(t);a=r/'target/debug/deps/a.rlib';b=r/'target/debug/incremental/a.rlib'
    for p,body in ((a,b'first'),(b,b'second')):p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(body)
    rows=m.discover(r,set());rows.sort(key=lambda x:x['path'],reverse=reverse);proof=r/'evidence/proof.json';proof.parent.mkdir();proof.write_text(json.dumps({'artifact_path':'target/debug/deps/a.rlib'}));ex,_,_=m.census(r,rows);self.assertIn('target/debug/deps/a.rlib',ex);self.assertNotIn('target/debug/incremental/a.rlib',ex)
if __name__=='__main__':unittest.main()

