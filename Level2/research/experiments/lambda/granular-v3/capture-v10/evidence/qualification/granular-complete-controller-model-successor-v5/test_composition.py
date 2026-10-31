"""Exact composed source identities and non-clobber contracts, no active writes."""
import ast,hashlib,importlib.util,json,sys,unittest
from pathlib import Path
H=Path(__file__).resolve().parent;R=H.parents[2];C=H/'candidate';Q=H.parent
class Composition(unittest.TestCase):
 def sha(self,p):return hashlib.sha256(p.read_bytes()).hexdigest()
 def functions(self,p):return {n.name:ast.dump(n,include_attributes=False)for n in ast.parse(p.read_text()).body if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef))}
 def test_all64_candidates_beforeimages_61contract_and_model_pins(self):
  plan=json.loads((H/'composition.json').read_bytes());self.assertEqual(plan['managed_subject_count'],64);self.assertEqual(plan['complete_candidate_files'],78);self.assertEqual(len(plan['changed_paths']),23)
  for row in plan['source_files']:
   self.assertEqual(self.sha(R/row['candidate_ref']['path']),row['candidate_ref']['sha256'])
   if row['before_ref']:
    self.assertEqual(self.sha(R/row['before_ref']['path']),row['before_ref']['sha256']);self.assertEqual((R/row['before_snapshot_ref']['path']).read_bytes(),(R/row['before_ref']['path']).read_bytes())
  contract=json.loads((C/'python/calibration_epoch_auditor_contract.json').read_bytes());self.assertEqual(len(contract['managed_source_hashes']),64)
  for name,h in contract['managed_source_hashes'].items():self.assertEqual(self.sha(C/name),h)
  for name in ('issuer-pins.json','runtime/adapter-pins.json'):
   pins=json.loads((C/'python/model_production_adapter'/name).read_bytes())
   for n,h in pins.items():self.assertEqual(self.sha(C/n if(C/n).is_file()else R/n),h)
  self.assertFalse((C/'python/calibration_epoch_auditor_review.json').exists())
 def test_controller_disjoint_changes_not_clobbered(self):
  active=self.functions(R/'python/controller.py');current=self.functions(C/'python/controller.py');aux=self.functions(Q/'auxiliary-complete-source-composition-v2/candidate/python/controller.py');shared=self.functions(Q/'calibration-epoch-view-sharing-v1/candidate/python/controller.py')
  self.assertEqual(current['build_request'],aux['build_request'])
  for n in ('run_block','deployment_generation_cohort','_cohort_from_validated_calibration_epoch'):self.assertEqual(current[n],shared[n])
  for n in active:
   if n not in ('run_block','deployment_generation_cohort','build_request'):self.assertEqual(current[n],active[n])
 def test_exact_holdouts_rich_and_population_fixes_preserved(self):
  for n in ('core.py','schema4.py'):self.assertEqual((C/'python/model_production_adapter/runtime'/n).read_bytes(),(Q/'model-holdouts-rich-composed-v1/candidate/python/model_production_adapter/runtime'/n).read_bytes())
  self.assertEqual((C/'python/model_production_adapter/auxiliary.py').read_bytes(),(Q/'native-model-population-assembler-candidate-v2/candidate/python/model_production_adapter/auxiliary.py').read_bytes())
  actual=self.functions(C/'python/model_production_adapter/pipeline.py');population=self.functions(Q/'native-model-population-assembler-candidate-v2/candidate/python/model_production_adapter/pipeline.py')
  for n in population:
   if n!='production_source_pins':self.assertEqual(actual[n],population[n],n)
  self.assertEqual((C/'python/model_production_adapter/population_assembler.py').read_bytes(),(Q/'native-model-population-assembler-candidate-v2/assembler.py').read_bytes())
 def test_exact_finite61_parser_set_and_producer_sourcepin_members(self):
  source=ast.parse((C/'python/archive_auditor_session.py').read_text());fn=next(n for n in source.body if isinstance(n,ast.FunctionDef)and n.name=='validate_calibration_epoch_source_contract');extension=next(n.value for n in fn.body if isinstance(n,ast.Assign)and any(isinstance(t,ast.Name)and t.id=='extension'for t in n.targets));values=ast.literal_eval(extension)
  self.assertTrue({'python/model_production_adapter/population.py','python/model_production_adapter/population_assembler.py'}<=values)
  pipeline=ast.parse((C/'python/model_production_adapter/pipeline.py').read_text());fn=next(n for n in pipeline.body if isinstance(n,ast.FunctionDef)and n.name=='production_source_pins');strings={n.value for n in ast.walk(fn)if isinstance(n,ast.Constant)and isinstance(n.value,str)};self.assertTrue({'population.py','population_assembler.py'}<=strings)
if __name__=='__main__':unittest.main()
