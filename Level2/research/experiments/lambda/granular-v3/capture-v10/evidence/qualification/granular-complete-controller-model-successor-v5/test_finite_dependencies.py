import importlib.util,json,sys,tempfile,types,unittest
from pathlib import Path
from unittest.mock import patch
H=Path(__file__).resolve().parent;R=H.parents[2];sys.path[:0]=[str(H/'candidate/python'),str(R/'python')]
def load(n,p):
 s=importlib.util.spec_from_file_location(n,p);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
helper=load('presend_resolution',H/'candidate/python/presend_resolution.py');sys.modules['presend_resolution']=helper
admission=load('v5_admission',H/'candidate/python/calibration_epoch_admission.py');campaign=load('v5_campaign',H/'candidate/python/campaign.py')
class Dependencies(unittest.TestCase):
 def test_exact_eleven_dependencies_and_unchanged_worker_inputs_not_exempt(self):
  names=helper.dependency_paths(R);self.assertEqual(len(names),11);self.assertTrue(all(n.startswith('evidence/')for n in names));self.assertFalse(any(n.startswith(('src/','vendor/','config/'))for n in names));self.assertEqual(len(helper.source_paths(R)),11)
  fake=types.SimpleNamespace(controller_only_historical_paths=lambda r:names)
  with patch.dict(sys.modules,{'calibration_epoch_admission':fake}):
   for name in names:self.assertFalse(campaign.requires_worker_rebuild(R,R/name))
   for name in ['src/unrelated.rs','config/unrelated.json','vendor/new.rs','evidence/qualification/unreviewed.json']:self.assertTrue(campaign.requires_worker_rebuild(R,R/name))
 def test_dependency_union_includes_exact_paths_and_preserves_prior(self):
  with patch.object(admission,'review_dependency_paths',return_value=frozenset({'review'})),patch.object(admission,'runtime_dependency_paths',return_value=frozenset({'runtime'})),patch.object(admission,'prior_contract_dependency_paths',return_value=frozenset({'prior'})),patch.object(admission,'replay_dependency_paths',return_value=frozenset({'replay'})):
   result=admission.controller_dependency_union(R,frozenset({'historical'}));self.assertEqual(result,frozenset({'historical','review','runtime','prior','replay'})|helper.dependency_paths(R))
 def test_dependency_source_body_and_symlink_refused(self):
  with tempfile.TemporaryDirectory()as t:
   r=Path(t).resolve();p=r/'evidence/object';p.parent.mkdir();p.write_bytes(b'body');ref=dict(path='evidence/object',bytes=4,sha256=helper.sha(b'body'))
   with patch.object(helper,'DEPENDENCY_REFS',[ref]):
    self.assertEqual(helper.source_paths(r),[p]);p.write_bytes(b'bad!')
    with self.assertRaises(ValueError):helper.source_paths(r)
    p.unlink();outside=r/'original';outside.write_bytes(b'body');p.symlink_to(outside)
    with self.assertRaises(ValueError):helper.source_paths(r)
 def test_original_epoch_guard_precedes_presend_dependencies(self):
  archive=load('v5_archive',H/'candidate/python/archive.py')
  with tempfile.TemporaryDirectory()as t:
   r=Path(t).resolve();(r/'python').mkdir();(r/'python/calibration_epoch_binding.json').write_text('{}');(r/'python/presend_resolution.py').write_text('marker')
   def fail(root):raise ValueError('ORIGINAL_EPOCH_GUARD')
   with patch.dict(sys.modules,{'calibration_epoch_admission':types.SimpleNamespace(source_paths=fail)}),patch.object(helper,'source_paths',side_effect=AssertionError('must not run')):
    with self.assertRaisesRegex(ValueError,'ORIGINAL_EPOCH_GUARD'):archive.source_paths(r)
