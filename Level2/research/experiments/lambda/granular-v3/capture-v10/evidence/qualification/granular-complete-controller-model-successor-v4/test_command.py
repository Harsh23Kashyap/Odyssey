import ast,contextlib,hashlib,importlib.util,json,sys,tempfile,types,unittest
from pathlib import Path
from unittest.mock import patch
H=Path(__file__).resolve().parent;P=H/'candidate/python/model_production_adapter'
def load(name,file):
 s=importlib.util.spec_from_file_location(name,file);m=importlib.util.module_from_spec(s);sys.modules[name]=m;s.loader.exec_module(m);return m
pkg=types.ModuleType('final_population_command');pkg.__path__=[str(P)];sys.modules[pkg.__name__]=pkg
m=load(pkg.__name__+'.population',P/'population.py')
class Command(unittest.TestCase):
 def fixture(self,root):
  f=root/'bound.json';f.write_text('{}');ref=m.reference(root,f)
  return dict(schema='NATIVE_MODEL_POPULATION_BINDING_V1',evidence_mode='NATIVE_CAPTURE',block='discovery',artifacts={'ledger':ref},catalog_sha256='catalog',campaign_id='campaign',target_boundary='handler',repetitions=1,attempt_inputs={},output='new/manifest.json')
 def fake(self,root):
  c=root/'config';c.mkdir(exist_ok=True);(c/'preinvoke-catalog.json').write_text('{"cells":{}}')
  return types.SimpleNamespace(c=types.SimpleNamespace(verified_main_store=lambda root:types.SimpleNamespace(source_sha='catalog')),scoped=lambda root,path:root/path)
 def run_spec(self,root,spec,producer=None):
  fake=self.fake(root);gates=[];proofs=[]
  with patch.dict(sys.modules,{pkg.__name__+'.pipeline':fake}),patch.object(m,'_native_assemble_locked',producer or (lambda *a,**k:{'manifest_sha256':'result'})):
   result=m.execute_binding_spec(root,spec,{'campaign_id':'campaign'},lambda r,g:gates.append(g),lambda r:proofs.append(r))
  return result,gates,proofs
 def test_route_requires_all_gates_and_two_source_boundaries_no_lock_reentry(self):
  with tempfile.TemporaryDirectory()as t:
   r=Path(t).resolve();spec=self.fixture(r);result,gates,proofs=self.run_spec(r,spec)
   self.assertEqual(gates,['freeze-source','build','qualification','operator-mapping','discovery','platform-discovery']);self.assertEqual(len(proofs),2);self.assertEqual(result['worker_invocations'],0)
 def test_reject_protected_synthetic_missing_roles_wrong_campaign_and_output(self):
  for field,value in [('block','confirmation'),('block','reserve'),('evidence_mode','SYNTHETIC_ONLY'),('campaign_id','other'),('output','reserve/new.json')]:
   with self.subTest(field=field,value=value),tempfile.TemporaryDirectory()as t:
    r=Path(t).resolve();s=self.fixture(r);s[field]=value
    with self.assertRaises(ValueError):self.run_spec(r,s)
 def test_exact_reference_mutation_before_and_during_refused(self):
  for when in ('before','during'):
   with self.subTest(when=when),tempfile.TemporaryDirectory()as t:
    r=Path(t).resolve();s=self.fixture(r)
    def produce(*a,**k):(r/'bound.json').write_text('changed');return {'manifest_sha256':'x'}
    if when=='before':(r/'bound.json').write_text('changed')
    with self.assertRaisesRegex(ValueError,'BOUND_SPEC_REFERENCE_CHANGED'):self.run_spec(r,s,produce if when=='during'else None)
 def test_public_api_owns_one_lock_private_does_not_reenter(self):
  events=[]
  @contextlib.contextmanager
  def lock(root):events.append('enter');yield;events.append('exit')
  with patch.dict(sys.modules,{'actions':types.SimpleNamespace(campaign_lock=lock)}),patch.object(m,'_native_assemble_locked',lambda *a,**k:events.append('produce')):m.native_assemble(Path('/unused'))
  self.assertEqual(events,['enter','produce','exit'])
 def test_campaign_parser_dispatch_and_no_new_gate(self):
  tree=ast.parse((H/'candidate/python/campaign.py').read_text());functions={n.name:n for n in tree.body if isinstance(n,ast.FunctionDef)}
  self.assertIn('model-inputs4',ast.get_source_segment((H/'candidate/python/campaign.py').read_text(),functions['dispatch']))
  main=ast.get_source_segment((H/'candidate/python/campaign.py').read_text(),functions['main']);self.assertIn("'model-inputs4'",main)
  assignment=next(n for n in ast.walk(functions['main'])if isinstance(n,ast.Assign)and any(isinstance(x,ast.Name)and x.id=='unconditionally_gated'for x in n.targets));self.assertNotIn('model-inputs4',ast.literal_eval(assignment.value))
 def test_binding_spec_symlink_refused_before_producer(self):
  with tempfile.TemporaryDirectory()as t:
   r=Path(t).resolve();s=self.fixture(r);f=r/'real-spec.json';f.write_text(json.dumps(s));(r/'spec.json').symlink_to(f)
   fake=types.SimpleNamespace(f=types.SimpleNamespace(need=m.need),scoped=lambda root,path:root/path)
   with patch.dict(sys.modules,{pkg.__name__+'.pipeline':fake}):
    hook=load(pkg.__name__+'.operations_hook',P/'operations_hook.py')
    with patch.object(m,'execute_binding_spec')as call:
     with self.assertRaisesRegex(ValueError,'SYMLINK_REFERENCE'):hook.execute(types.SimpleNamespace(command='model-inputs4',manifest=Path('spec.json')),r,{},r,None,None)
     call.assert_not_called()
 def test_operations_routes_binding_spec_without_legacy_fit(self):
  with tempfile.TemporaryDirectory()as t:
   r=Path(t).resolve();s=self.fixture(r);f=r/'spec.json';f.write_text(json.dumps(s));fake=types.SimpleNamespace(f=types.SimpleNamespace(need=m.need),scoped=lambda root,path:root/path)
   with patch.dict(sys.modules,{pkg.__name__+'.pipeline':fake}):
    hook=load(pkg.__name__+'.operations_hook',P/'operations_hook.py')
    with patch.object(m,'execute_binding_spec',return_value={'artifact_paths':[],'worker_invocations':0})as call:
     out=hook.execute(types.SimpleNamespace(command='model-inputs4',manifest=Path('spec.json')),r,{},r,None,None)
     self.assertEqual(call.call_count,1);self.assertIn(f,out['artifact_paths'])
if __name__=='__main__':unittest.main()
