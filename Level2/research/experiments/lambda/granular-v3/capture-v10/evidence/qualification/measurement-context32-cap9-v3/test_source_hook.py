import sys
sys.dont_write_bytecode=True
import json,subprocess,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[2];sys.path[:0]=[str(HERE),str(ROOT/'python')]
import source_hook,archive,campaign,controller
class HookTests(unittest.TestCase):
 def test_actual_aliases_nested_restore_and_current_archive_mutation_no_cache(self):
  before=[m.verify_sources for m in [archive,campaign,controller]]
  with tempfile.TemporaryDirectory() as td:
   current=Path(td)/'current';stored=Path(td)/'archive';current.write_bytes(b'ab');stored.write_bytes(b'ab');calls=[]
   def full(root):
    calls.append(root)
    if current.read_bytes()!=b'ab'or stored.read_bytes()!=b'ab':raise ValueError('SYNTHETIC_FULL_SHA_MISMATCH')
    return 'same'
   with patch.object(source_hook.source_dedup_verifier,'build_verifier',return_value=full):
    with source_hook.installed(ROOT,campaign,controller):
     self.assertIs(archive.verify_sources,campaign.verify_sources);self.assertIs(controller.verify_sources,archive.verify_sources)
     for module in [archive,campaign,controller]:self.assertEqual(module.verify_sources(ROOT),'same')
     with source_hook.installed(ROOT,campaign,controller):self.assertEqual(controller.verify_sources(ROOT),'same')
     current.write_bytes(b'xx')
     with self.assertRaises(ValueError):archive.verify_sources(ROOT)
     current.write_bytes(b'ab');stored.write_bytes(b'xx')
     with self.assertRaises(ValueError):campaign.verify_sources(ROOT)
   self.assertEqual(len(calls),6);self.assertEqual([m.verify_sources for m in [archive,campaign,controller]],before)
 def test_foreign_alias_refused_normal_and_error_restore(self):
  original=controller.verify_sources
  with patch.object(controller,'verify_sources',lambda root:None):
   with self.assertRaisesRegex(ValueError,'FOREIGN_VERIFIER_ALIAS'):
    with source_hook.installed(ROOT,campaign,controller):pass
  with patch.object(source_hook.source_dedup_verifier,'build_verifier',return_value=lambda root:None):
   with self.assertRaisesRegex(RuntimeError,'failure'):
    with source_hook.installed(ROOT,campaign,controller):raise RuntimeError('failure')
  self.assertIs(controller.verify_sources,original);self.assertIsNone(source_hook._OWNED)
  with patch.object(source_hook.source_dedup_verifier,'build_verifier',return_value=lambda root:None):
   with self.assertRaisesRegex(ValueError,'OWNERSHIP_CHANGED'):
    with source_hook.installed(ROOT,campaign,controller):controller.verify_sources=lambda root:None
  self.assertIs(controller.verify_sources,original);self.assertIsNone(source_hook._OWNED)
 def test_fresh_real_child_entry_normal_exception(self):
  for args in [[],['--fail-main'],['--transport'],['--transport','--fail-main']]:
   p=subprocess.run([sys.executable,'-I',str(HERE/'hook_namespace_probe.py'),*args],capture_output=True,text=True)
   self.assertEqual(p.returncode,0,p.stderr);self.assertEqual(json.loads(p.stdout.splitlines()[-1])['status'],'REAL_CHILD_RUNPY_ALIAS_RESTORED')
if __name__=='__main__':unittest.main()

class ConstructorTests(unittest.TestCase):
 def test_original_constructor_and_same_filename_replacement_refusal(self):
  import actions,source_dedup_verifier as v,types
  self.assertTrue(callable(v.build_verifier(ROOT,archive,campaign,actions)))
  with tempfile.TemporaryDirectory() as td:
   root=Path(td).resolve();(root/'python').mkdir();(root/'python/archive.py').symlink_to(ROOT/'python/archive.py');foreign=types.SimpleNamespace(__file__=str(root/'python/archive.py'),__name__='archive')
   with self.assertRaisesRegex(ValueError,'MODULE_SOURCE_SYMLINK'):v.build_verifier(root,foreign,campaign,actions)
  replacement=types.FunctionType(compile('def verify_sources(root): return "FORGED"',str(ROOT/'python/archive.py'),'exec').co_consts[0],archive.__dict__,'verify_sources');replacement.__module__='archive'
  with patch.object(archive,'verify_sources',replacement):
   with self.assertRaisesRegex(ValueError,'CODE_CHANGED'):v.build_verifier(ROOT,archive,campaign,actions)
 def test_stale_linecache_not_used_and_foreign_dependency_refused(self):
  import actions,source_dedup_verifier as v,linecache
  with patch.object(linecache,'getlines',side_effect=AssertionError('LINECACHE_FORBIDDEN')):
   self.assertTrue(callable(v.build_verifier(ROOT,archive,campaign,actions)))
  with patch.object(campaign,'source_paths',lambda *a:[]):
   with self.assertRaisesRegex(ValueError,'ALIAS_CHANGED'):v.build_verifier(ROOT,archive,campaign,actions)
