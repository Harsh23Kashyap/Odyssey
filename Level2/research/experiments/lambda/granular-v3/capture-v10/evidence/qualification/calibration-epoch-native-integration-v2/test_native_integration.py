import ast, hashlib, importlib.util, json, unittest
from collections import Counter
from pathlib import Path
H=Path(__file__).resolve().parent;ROOT=H.parents[2]
P=ROOT/'evidence/qualification/calibration-epoch-controller-candidate-v4/epoch_candidate.py'
spec=importlib.util.spec_from_file_location('staged_epoch_v3',P);adapter=importlib.util.module_from_spec(spec);spec.loader.exec_module(adapter)

def native_functions():
 names={'CellState','terminal_failure_requires_review','unexpected_recorder_failure','has_extension_terminal_error','cell_terminal_states','export_block','scientific_attempt_ids'}
 tree=ast.parse((H/'controller.py').read_bytes());nodes=[n for n in tree.body if isinstance(n,(ast.ClassDef,ast.FunctionDef)) and n.name in names]
 env={'Counter':Counter,'Path':Path,'json':json};exec(compile(ast.Module(body=nodes,type_ignores=[]),str(H/'controller.py'),'exec'),env);return env

class Integration(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  raw=(ROOT/adapter.BINDING_PATH).read_bytes();cls.binding=adapter.load_binding(ROOT,{'path':adapter.BINDING_PATH,'bytes':len(raw),'sha256':adapter.sha(raw)})
  cls.records=[json.loads(x) for x in (ROOT/'evidence/raw/calibration.jsonl').read_bytes().splitlines()]
  cls.order=json.loads((ROOT/'evidence/orders/calibration.json').read_bytes());cls.config=json.loads((ROOT/'config/campaign.json').read_bytes())
 def view(self,records=None,current_ids=()):
  return adapter.EpochView(self.binding, records or self.records,set(current_ids),self.config['blocks']['calibration'],native_functions(),old_runtime='old',new_runtime='new',order=self.order)
 def test_full_native_grid_and_charges(self):
  v=self.view();self.assertEqual(len(v.states),48);self.assertEqual(len(v.carried),37);self.assertEqual(len(v.charged),205)
  self.assertEqual(sum(v.complete(c['cell_id']) for c in self.order),37)
  self.assertTrue(all(s.retained==0 and s.conditioned==0 for s in v.states.values()))
 def test_native_terminal_separates_original_completion(self):
  v=self.view();env=native_functions();out=env['cell_terminal_states'](self.config['blocks']['calibration'],self.order,self.records,set(),epoch_view=v)
  self.assertEqual(sum(r['terminal_status']=='COMPLETE_CARRIED_ORIGINAL_PROOF' for r in out.values()),37)
  self.assertEqual(sum(r['attempts'] for r in out.values()),205)
  self.assertTrue(all(r['current_runtime_retained']==0 for r in out.values()))
 def test_current_native_fatal_and_no_old_warm_credit(self):
  cid=next(c['cell_id'] for c in self.order if c['cell_id'] not in self.binding['complete_cells'] and c['cell_id']=='Q6-sf1-m3072-n1')
  pair=[{'record_type':'DISPATCH','attempt_id':'test-new','cell_id':cid},{'record_type':'OUTCOME','attempt_id':'test-new','cell_id':cid,'cohort':'conditioning','observation':{'process_uuid':'test-new-process'},'qualification':{'benchmark_eligible':True}}]
  v=self.view(self.records+pair,['test-new']);self.assertEqual(v.states[cid].conditioned,1);self.assertEqual(v.states[cid].retained,0);self.assertEqual(len(v.charged),206)
  pair[-1]['observation']['controller_terminal_failure']=True
  with self.assertRaisesRegex(ValueError,'FATAL_CURRENT_RUNTIME'):self.view(self.records+pair,['test-new'])
 def test_native_export_keeps_historical_ineligible_and_scientific_separate(self):
  v=self.view();v.runtime_identity={};v.manifest_sha256='staged-test-only'
  env=native_functions();written={}
  env.update(ledger_path=lambda root,block:ROOT/'evidence/raw/calibration.jsonl',assert_readable=lambda *a,**k:None,
   digest=lambda path:hashlib.sha256(Path(path).read_bytes()).hexdigest(),read_records=lambda path:self.records,
   deployment_generation_cohort=lambda *a,**k:{'current_attempt_ids':set(),'identity':{'telemetry_layer_sha256':None},'restart_review_sha256':None},
   calibration_epoch_view=lambda *a,**k:v,atomic_create=lambda path,raw:written.update({str(path):raw}),
   atomic_create_json=lambda *a,**k:None,build_artifact_path=lambda *a:Path('fixture-worker.zip'),derivation_provenance=lambda *a:{})
  env['export_block'](ROOT,'calibration',Path('fixture-export.jsonl'))
  rows=[json.loads(x) for x in written['fixture-export.jsonl'].splitlines()]
  self.assertEqual(len(rows),205);self.assertTrue(all(r['benchmark_eligible'] is False for r in rows))
  self.assertEqual(sum(r['scientific_benchmark_eligible'] for r in rows),201)
  self.assertEqual(sum(r['dispatch_charge_preserved'] for r in rows),205)
 def test_new_state_objects_advance_completion_in_place(self):
  v=self.view();cid='Q6-sf1-m3072-n1';state=v.states[cid]
  for n in range(5):
   aid='new-'+str(n);state.consume({'record_type':'DISPATCH','attempt_id':aid,'cell_id':cid});state.eligible_attempt_ids.add(aid)
   obs={'process_uuid':'newprocess'};cohort=state.cohort(obs,True)
   state.consume({'record_type':'OUTCOME','attempt_id':aid,'cell_id':cid,'cohort':cohort,'observation':obs,'qualification':{'benchmark_eligible':True}})
  self.assertTrue(v.complete(cid));self.assertEqual(state.retained,3);self.assertEqual(len(state.dispatches),8)
 def test_explicit_deploy_scope_and_locked_admission(self):
  source=(H/'controller.py').read_text();tree=ast.parse(source)
  resolve=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='resolve_controller_generation')
  self.assertIn('purpose',[n.arg for n in resolve.args.kwonlyargs])
  self.assertIn('calibration_epoch_requested(root, purpose)',ast.unparse(resolve))
  attempt=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='execute_attempt')
  scopes=[n for n in ast.walk(attempt) if isinstance(n,ast.With) and any('shared_budget_lock' in ast.unparse(i.context_expr) for i in n.items)]
  self.assertEqual(len(scopes),1);text=ast.unparse(scopes[0]);self.assertLess(text.index('admit_dispatch'),text.index('append_jsonl'))
 def test_native_fatal_guard_source_unchanged(self):
  old=(H/'original-controller.py').read_text();new=(H/'controller.py').read_text()
  a=old[old.index('    for record in records:\n        if (current_attempt_ids',old.index('def run_block(')):old.index('    session, client, s3, _ = session_clients(config)',old.index('def run_block('))]
  b=new[new.index('    for record in records:\n        if (current_attempt_ids',new.index('def run_block(')):new.index('    session, client, s3, _ = session_clients(config)',new.index('def run_block('))]
  self.assertEqual(a,b)
if __name__=='__main__':unittest.main()
