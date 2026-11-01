"""Synthetic namespaces across related roots; never opens actual protected data."""
import importlib.util,os,tempfile,unittest
from pathlib import Path
s=importlib.util.spec_from_file_location('protected_diagnostic',Path(__file__).with_name('diagnose.py'));m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
class Protected(unittest.TestCase):
 def test_exact_namespaces_absolute_relative_and_sibling(self):
  with tempfile.TemporaryDirectory()as t:
   root=Path(t).resolve();paths=[]
   for campaign in ('current','sibling'):
    for name in ('evidence/raw/reserve.jsonl','evidence/raw/confirmation.jsonl','evidence/raw/confirmation_current.jsonl','evidence/sealed-reserve/cell.json','evidence/sealed-confirmation/cell.json','evidence/attempts/reserve/cell/artifact.json','evidence/attempts/confirmation/cell/artifact.json'):
     p=root/campaign/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(b'synthetic');paths.append(p)
   ordinary=root/'current/evidence/qualification/reserve-publication-source-candidate-v2/descriptor.json';ordinary.parent.mkdir(parents=True);ordinary.write_bytes(b'ordinarymetadata')
   source=root/'current/src/sealed.rs';source.parent.mkdir();source.write_bytes(b'ordinarysource')
   cwd=Path.cwd()
   try:
    os.chdir(root)
    with m.readonly_barrier():
     for p in paths:
      for spelling in (p,p.relative_to(root)):
       with self.assertRaisesRegex(RuntimeError,'PROTECTED'):spelling.read_bytes()
     self.assertEqual(ordinary.read_bytes(),b'ordinarymetadata');self.assertEqual(source.read_bytes(),b'ordinarysource')
   finally:os.chdir(cwd)
 def test_symlink_alias_file_and_ancestor_refuse(self):
  with tempfile.TemporaryDirectory()as t:
   root=Path(t).resolve();p=root/'evidence/attempts/reserve/cell/artifact.json';p.parent.mkdir(parents=True);p.write_bytes(b'synthetic');(root/'alias-file').symlink_to(p);(root/'alias-dir').symlink_to(p.parent,target_is_directory=True)
   ordinary=root/'ordinary';ordinary.write_bytes(b'ordinary');(root/'ordinary-alias').symlink_to(ordinary)
   with m.readonly_barrier():
    for alias in (root/'alias-file',root/'alias-dir/artifact.json',root/'ordinary-alias'):
     with self.assertRaisesRegex(RuntimeError,'PROTECTED|SYMLINK'):alias.read_bytes()
 def test_metadata_mutation_refused_without_mtime_change(self):
  with tempfile.TemporaryDirectory()as t:
   p=Path(t).resolve()/'source.py';p.write_bytes(b'synthetic');before=p.stat()
   with m.readonly_barrier():
    for fn in (lambda:os.utime(p,ns=(1,1)),lambda:os.chmod(p,0o777),lambda:sys_audit_chown(p)):
     with self.assertRaisesRegex(RuntimeError,'WRITE_DENIED'):fn()
   self.assertEqual(p.stat().st_mtime_ns,before.st_mtime_ns);self.assertEqual(p.read_bytes(),b'synthetic')
def sys_audit_chown(path):
 import sys;sys.audit('os.chown',path,0,0,-1)
if __name__=='__main__':unittest.main()
