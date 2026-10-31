import importlib.util,json,sys,tempfile,types,unittest
from pathlib import Path
from unittest.mock import patch
HERE=Path(__file__).resolve().parent;TREE=HERE/'candidate';ROOT=HERE.parents[2]
sys.path[:0]=[str(TREE/'python'),str(ROOT/'python')]
def module(name,file):
 spec=importlib.util.spec_from_file_location(name,file);value=importlib.util.module_from_spec(spec);spec.loader.exec_module(value);return value
helper=module('scope_catalog',TREE/'python/output_fixture_contract.py');archive=module('scope_archive',TREE/'python/archive.py')
class Scope(unittest.TestCase):
 def declared(self,root):
  path=root/'python/calibration_epoch_auditor_contract.json';path.parent.mkdir(parents=True);path.write_bytes((TREE/'python/calibration_epoch_auditor_contract.json').read_bytes())
 def test_undeclared_minimal_root_preserves_baseline(self):
  with tempfile.TemporaryDirectory() as t,patch.dict(sys.modules,{'output_fixture_contract':helper}):
   root=Path(t).resolve();(root/'src').mkdir();(root/'src/one.rs').write_text('source');self.assertEqual(archive.source_paths(root),[root/'src/one.rs'])
 def test_actual_59_subject_declaration_forces_missing_catalog(self):
  with tempfile.TemporaryDirectory() as t,patch.dict(sys.modules,{'output_fixture_contract':helper}):
   root=Path(t).resolve();self.declared(root)
   with self.assertRaisesRegex(ValueError,'OUTPUT_FIXTURE_FILE_MISSING'):archive.source_paths(root)
 def test_declared_catalog_tamper_and_symlink_rejected(self):
  for kind in ('tamper','symlink'):
   with tempfile.TemporaryDirectory() as t,patch.dict(sys.modules,{'output_fixture_contract':helper}):
    root=Path(t).resolve();self.declared(root);catalog=root/helper.ARCHIVED_CATALOG_RELATIVE;catalog.parent.mkdir(parents=True)
    if kind=='tamper':catalog.write_bytes(b'wrong')
    else:catalog.symlink_to(ROOT/helper.ARCHIVED_CATALOG_RELATIVE)
    with self.assertRaisesRegex(ValueError,'CHANGED' if kind=='tamper' else 'SYMLINK'):archive.source_paths(root)
 def test_original_approval_guard_precedes_declared_catalog_missing(self):
  with tempfile.TemporaryDirectory() as t,patch.dict(sys.modules,{'output_fixture_contract':helper}):
   root=Path(t).resolve();self.declared(root);(root/'config').mkdir();(root/'config/campaign.json').write_text(json.dumps({'shared_budget_amendment':{'approval_path':'evidence/receipts/approvals/missing.json','approval_sha256':'0'*64}}))
   with self.assertRaisesRegex(ValueError,'SOURCE_APPROVAL_BYTES_MISSING:shared_budget_amendment'):archive.source_paths(root)
 def test_original_epoch_snapshot_guard_runs_before_catalog(self):
  with tempfile.TemporaryDirectory() as t:
   root=Path(t).resolve();self.declared(root);(root/'python/calibration_epoch_binding.json').write_text('{}')
   def rejected(root):raise ValueError('ORIGINAL_EPOCH_SNAPSHOT_MISSING')
   fake=types.SimpleNamespace(source_paths=rejected)
   with patch.dict(sys.modules,{'output_fixture_contract':helper,'calibration_epoch_admission':fake}),patch.object(helper,'archived_catalog_source_paths',side_effect=AssertionError('wrong order')):
    with self.assertRaisesRegex(ValueError,'ORIGINAL_EPOCH_SNAPSHOT_MISSING'):archive.source_paths(root)
if __name__=='__main__':unittest.main()
