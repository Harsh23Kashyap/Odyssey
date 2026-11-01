"""Finite structural tests; no actual sourceclosure/native-equality/admission run."""
import ast,copy,hashlib,importlib.util,json,tempfile,types,unittest,sys
from pathlib import Path
from unittest.mock import patch
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[2]
s=importlib.util.spec_from_file_location('transition_admission',HERE/'candidate/python/calibration_epoch_admission.py');admission=importlib.util.module_from_spec(s);s.loader.exec_module(admission)
plan=json.loads((HERE/'transition.json').read_bytes())
class Transition(unittest.TestCase):
 def test_exact64_and_only_two_managed_hashes_change_no_pin_entries(self):
  old=json.loads((ROOT/'python/calibration_epoch_auditor_contract.json').read_bytes());new=json.loads((HERE/'candidate/python/calibration_epoch_auditor_contract.json').read_bytes())
  self.assertEqual(set(old['managed_source_hashes']),set(new['managed_source_hashes']));self.assertEqual(len(new['managed_source_hashes']),64)
  self.assertEqual({n for n in old['managed_source_hashes']if old['managed_source_hashes'][n]!=new['managed_source_hashes'][n]},{'python/worker_roles.py','python/calibration_epoch_admission.py'})
  for name in ('preserved_original_contract_refs','original_declared_delta','original_receipt_canonical_sha256','static_epoch_policy_ref'):self.assertEqual(old[name],new[name])
  for name,pin in plan['pin_maps'].items():self.assertFalse(set(new['managed_source_hashes'])&{r['target']for r in plan['proposed_existing_source_operations']} & set(json.loads((ROOT/name).read_bytes())))
 def test_old_review_exact_frozen68bf_row_and_bytes(self):
  r=plan['historical_review_ref'];row=plan['historical_review_frozen_source_row'];self.assertEqual(r['sha256'],row['sha256']);self.assertEqual(r['bytes'],row['bytes']);self.assertEqual(hashlib.sha256((ROOT/r['path']).read_bytes()).hexdigest(),r['sha256'])
  seen=[]
  with tempfile.TemporaryDirectory()as t,patch.object(admission,'read',side_effect=lambda root,r:seen.append(r)):
   paths=admission.prior_contract_dependency_paths(Path(t));self.assertEqual(len(paths),4);self.assertIn(r['path'],paths);self.assertIn(r,seen)
 def test_exact_classifier_history_exception_not_rust_or_neighbor(self):
  tree=ast.parse((ROOT/'python/campaign.py').read_text());f=next(x for x in tree.body if isinstance(x,ast.FunctionDef)and x.name=='requires_worker_rebuild')
  env={'Path':Path};exec(compile(ast.fix_missing_locations(ast.Module(body=[copy.deepcopy(f)],type_ignores=[])),'<exact-native-classifier-fixture>','exec'),env)
  with tempfile.TemporaryDirectory()as t:
   root=Path(t).resolve();(root/'python').mkdir();(root/'python/calibration_epoch_binding.json').write_text('{}')
   catalog=types.SimpleNamespace(ARCHIVED_CATALOG_RELATIVE='never-catalog');fake=types.SimpleNamespace(controller_only_historical_paths=lambda r:{plan['historical_review_ref']['path']})
   with patch.dict(sys.modules,{'output_fixture_contract':catalog,'calibration_epoch_admission':fake}):
    self.assertFalse(env['requires_worker_rebuild'](root,root/plan['historical_review_ref']['path']))
    for name in ('src/lib.rs','vendor/pkg/lib.rs','config/workloads.json','Cargo.toml','evidence/build/toolchain/new','evidence/qualification/foreign-review.json'):self.assertTrue(env['requires_worker_rebuild'](root,root/name))
if __name__=='__main__':unittest.main()
