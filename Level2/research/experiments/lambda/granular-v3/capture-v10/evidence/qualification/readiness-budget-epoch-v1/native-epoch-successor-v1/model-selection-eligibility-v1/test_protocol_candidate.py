import ast,hashlib,importlib.util,json,types,unittest
from pathlib import Path
H=Path(__file__).resolve().parent;S=H/'complete-staged-v1';R=H.parents[5]
def load(path):
 sp=importlib.util.spec_from_file_location('selection_candidate_schema4',path);m=importlib.util.module_from_spec(sp);sp.loader.exec_module(m);return m
class ProtocolTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):cls.m=load(S/'python/model_production_adapter/runtime/schema4.py')
 def test_protocol_literal_binds_exact_amended_bytes(self):
  self.assertEqual(self.m.PROTOCOL,hashlib.sha256((S/'python/model_production_adapter/analysis/model-protocol.json').read_bytes()).hexdigest())
  for rel in ('config/model-protocol.json','python/model_production_adapter/analysis/model-protocol.json'):
   d=json.loads((S/rel).read_bytes());self.assertEqual(d['selection_eligibility']['comparison_only'],['C']);self.assertEqual(d['selection_eligibility']['operational_schema4'],['A','B','C_W','C_R'])
 def test_actual_imported_both_objectives_ignore_best_legacy(self):
  scores={'A':{'mape_percent':5,'complexity':2},'C':{'mape_percent':0,'complexity':1},'C_W':{'mape_percent':4,'complexity':3}}
  self.assertEqual(self.m.c.choose(scores),'A');self.assertEqual(self.m.c.choose(scores,True),'C_W');self.assertIn('C',scores)
 def test_pin_sets_bind_staged_or_current_exact_source(self):
  root=next(p for p in H.parents if (p/'python/record_command.py').is_file())
  for rel in ('python/model_production_adapter/runtime/adapter-pins.json','python/model_production_adapter/issuer-pins.json'):
   for name,digest in json.loads((S/rel).read_bytes()).items():
    p=S/name if (S/name).is_file()else root/name;self.assertEqual(hashlib.sha256(p.read_bytes()).hexdigest(),digest,name)
 def test_runtime_changed_source_refuses_before_data(self):
  b=self.m.signed({'schema_version':4,'status':'STAGED_FROZEN_FROM_DISCOVERY','not_deployable':True,'scientific_source_closure_sha256':None,'protocol_sha256':self.m.PROTOCOL,'source_sha256':{**self.m.source_pins(),'core.py':'0'*64}},'model_sha256')
  with self.assertRaisesRegex(ValueError,'PROTOCOL_OR_SOURCE_DRIFT'):self.m.validate(b,types.SimpleNamespace())
 def test_historical_schema3_replay_loader_and_closed_science_unchanged(self):
  root=next(p for p in H.parents if (p/'python/record_command.py').is_file())
  def fn(p,name):return ast.dump(next(n for n in ast.parse(p.read_text()).body if isinstance(n,ast.FunctionDef)and n.name==name))
  self.assertEqual(fn(S/'python/models.py','validate_bundle'),fn(root/'python/models.py','validate_bundle'))
  for p in (root/'python/model_production_adapter/runtime/legacy').rglob('*'):
   if p.is_file()and '__pycache__'not in p.parts:self.assertEqual((S/p.relative_to(root)).read_bytes(),p.read_bytes())
  self.assertEqual(fn(S/'python/model_production_adapter/runtime/schema4.py','issue_schema3'),fn(root/'python/model_production_adapter/runtime/schema4.py','issue_schema3'))
if __name__=='__main__':unittest.main()
