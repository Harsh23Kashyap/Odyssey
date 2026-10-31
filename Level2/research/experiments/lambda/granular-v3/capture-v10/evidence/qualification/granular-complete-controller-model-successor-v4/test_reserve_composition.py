import ast,hashlib,json,unittest
from pathlib import Path
H=Path(__file__).resolve().parent;Q=H.parent;C=H/'candidate';OLD=Q/'granular-complete-controller-model-successor-v3/candidate';V=Q/'reserve-publication-source-candidate-v2/candidate'
class ReserveComposition(unittest.TestCase):
 def test_exact_reserve_sources_and_only_six_composed_differences(self):
  for name in ('python/actions.py','python/record_command.py'):self.assertEqual((C/name).read_bytes(),(V/name).read_bytes())
  changed={str(p.relative_to(C))for p in C.rglob('*')if p.is_file()and(not(OLD/p.relative_to(C)).exists()or p.read_bytes()!=(OLD/p.relative_to(C)).read_bytes())}
  self.assertEqual(changed,{'python/actions.py','python/record_command.py','python/archive_auditor_session.py','python/calibration_epoch_auditor_contract.json','python/model_production_adapter/issuer-pins.json','python/model_production_adapter/runtime/adapter-pins.json'})
 def test_finite_extension_and_frozen_scientific_actions(self):
  tree=ast.parse((C/'python/archive_auditor_session.py').read_text());fn=next(x for x in tree.body if isinstance(x,ast.FunctionDef)and x.name=='validate_calibration_epoch_source_contract');ext=next(ast.literal_eval(x.value)for x in fn.body if isinstance(x,ast.Assign)and any(isinstance(y,ast.Name)and y.id=='extension'for y in x.targets));self.assertTrue({'python/actions.py','python/record_command.py'}<=ext)
  n='python/model_production_adapter/runtime/legacy/actions.py';self.assertEqual((C/n).read_bytes(),(OLD/n).read_bytes());self.assertNotEqual((C/n).read_bytes(),(C/'python/actions.py').read_bytes())
