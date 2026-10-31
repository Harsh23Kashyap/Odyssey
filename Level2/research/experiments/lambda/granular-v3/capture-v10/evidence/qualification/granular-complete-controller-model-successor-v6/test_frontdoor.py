import argparse,ast,contextlib,hashlib,io,json,sys,tempfile,types,unittest
from pathlib import Path
from unittest.mock import patch
H=Path(__file__).resolve().parent;R=H.parents[2];C=H/'candidate/python'
def functions(path,names,env):
 tree=ast.parse(path.read_text());nodes=[x for x in tree.body if isinstance(x,(ast.FunctionDef,ast.Assign))and (isinstance(x,ast.FunctionDef)and x.name in names or isinstance(x,ast.Assign)and any(isinstance(t,ast.Name)and t.id in names for t in x.targets))];exec(compile(ast.Module(body=nodes,type_ignores=[]),str(path),'exec'),env)
cli={'Path':Path,'json':json};functions(C/'model_production_adapter/cli.py',{'frontdoor_document','frontdoor_plan','bounded_frontdoor_bytes','model_document_capacity','MODEL_MANIFEST_CAP','MODEL_RUNBOOK_CAP','MODEL_ATTEMPT_ROWS','MODEL_REFERENCE_COUNT'},cli)
ops={};functions(R/'python/operations.py',{'COMMAND_ALIASES','RUN_UNTIL','resolve_command_alias'},ops)
def sha(b):return hashlib.sha256(b).hexdigest()
class Frontdoor(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory();self.r=Path(self.temp.name).resolve();(self.r/'config').mkdir();(self.r/'python').mkdir();(self.r/'config/campaign.json').write_text('{"campaign_id":"fixture"}');(self.r/'python/calibration_epoch_auditor_contract.json').write_bytes(b'contract');self.dir=self.r/'evidence/qualification/input';self.dir.mkdir(parents=True)
  docs={'discovery':{'schema':'STAGED_MODEL_INPUT_CLOSURE_V1','block':'discovery'},'qualified_T':{'block':'auxiliary','scope':'T_OPERATOR_TARGETS_ONLY'},'evaluation':{'schema':'STAGED_EVALUATION_AUTHORITY_V1','block':'confirmation_current','operation':'EVALUATE_FROZEN_ONCE_NO_TUNING'},'replay':{'schema':'STAGED_EVALUATION_AUTHORITY_V1','block':'confirmation_current','operation':'EVALUATE_FROZEN_ONCE_NO_TUNING','report_path':'results/report.json'}};self.refs={}
  for k,d in docs.items():
   d['campaign_id']='fixture';f=self.dir/(k+'.json');f.write_text(json.dumps(d));b=f.read_bytes();self.refs[k]={'path':str(f.relative_to(self.r)),'bytes':len(b),'sha256':sha(b)}
  self.doc={'schema':'EXPLICIT_SCHEMA4_RUNBOOK_V1','model_schema_version':4,'campaign_id':'fixture','source_contract_sha256':sha(b'contract'),'manifests':self.refs};self.write()
 def tearDown(self):self.temp.cleanup()
 def write(self):
  self.book=self.dir/'runbook.json';self.book.write_text(json.dumps(self.doc));self.flags=['--model-runbook',str(self.book.relative_to(self.r)),'--model-runbook-sha256',sha(self.book.read_bytes())]
 def plan(self,args):return cli['frontdoor_plan'](args,self.r,ops['resolve_command_alias'])
 def test_all_strict_routes_and_existing_aliases(self):
  for args,command in [(['freeze-model'],'model-freeze4'),(['report'],'model-report4'),(['replay','--offline'],'model-replay4')]:self.assertEqual(self.plan(args+self.flags)[0][0],command)
  self.assertEqual(self.plan(['inspect']),[['status']]);self.assertEqual(self.plan(['run','--until','readiness']),[['readiness'],['platform','--block','readiness']])
 def test_missing_binding_no_guessed_fallback_and_explicit_legacy(self):
  for args in [['freeze-model'],['report'],['replay','--offline'],['run','--until','confirmation']]:
   with self.assertRaisesRegex(ValueError,'EXPLICIT_SCHEMA4'):self.plan(args)
  self.assertEqual(self.plan(['freeze-model','--legacy-model-schema3']),[['freeze','--legacy-model-schema3']])
  with self.assertRaisesRegex(ValueError,'CONFLICT'):self.plan(['report','--legacy-model-schema3']+self.flags)
 def test_cumulative_schema4_gate_sequence_and_sealed_reserve(self):
  commands=self.plan(['run','--until','confirmation']+self.flags);names=[x[0]for x in commands];self.assertIn('model-freeze4',names);self.assertEqual(names[-1],'model-report4');self.assertNotIn('freeze',names);self.assertNotIn('report',names)
  with self.assertRaisesRegex(ValueError,'OUTER_SEALED'):self.plan(['run','--until','reserve']+self.flags)
  commands=self.plan(['run','--until','reserve','--sealed-reserve']+self.flags);self.assertTrue(all('--sealed-reserve'in x for x in commands));self.assertEqual(commands[-1][0],'platform')
 def test_hash_role_identity_and_manifest_override_refuse(self):
  (self.r/self.refs['discovery']['path']).write_text('{}')
  with self.assertRaisesRegex(ValueError,'REFERENCE_CHANGED'):self.plan(['freeze-model']+self.flags)
 def test_role_swap_source_contract_and_missing_future_authority(self):
  self.doc['manifests']={'discovery':self.refs['qualified_T'],'qualified_T':self.refs['discovery']};self.write()
  with self.assertRaisesRegex(ValueError,'DISCOVERY_ROLE'):self.plan(['freeze-model']+self.flags)
  self.doc['manifests']={'discovery':self.refs['discovery'],'qualified_T':self.refs['qualified_T']};self.write()
  with self.assertRaisesRegex(ValueError,'REQUIRED_ROLE_MISSING'):self.plan(['run','--until','confirmation']+self.flags)
  (self.r/'python/calibration_epoch_auditor_contract.json').write_text('new')
  with self.assertRaisesRegex(ValueError,'IDENTITY'):self.plan(['freeze-model']+self.flags)
 def test_symlink_protected_and_root_escape(self):
  f=self.r/self.refs['discovery']['path'];raw=f.read_bytes();f.unlink();other=self.r/'ordinary';other.write_bytes(raw);f.symlink_to(other)
  with self.assertRaisesRegex(ValueError,'SYMLINK'):self.plan(['freeze-model']+self.flags)
  self.doc['manifests']['discovery']={'path':'evidence/raw/reserve.jsonl','bytes':0,'sha256':sha(b'')};self.write()
  with self.assertRaisesRegex(ValueError,'PROTECTED'):self.plan(['freeze-model']+self.flags)
 def campaign(self):
  called=[];gates=[];seal=[];ns={'Path':Path,'json':json,'argparse':argparse,'sys':sys,'ROOT':self.r,'__file__':str(C/'campaign.py'),'configuration':lambda r:{'campaign_id':'fixture'},'campaign_lock':lambda r:contextlib.nullcontext(),'gate_path':lambda r,n:r/'gates'/n,'gate_is_current':lambda r,n:False,'require_gate':lambda r,n:gates.append(n),'mark_gate':lambda r,n,receipt:gates.append(n),'digest':lambda p:sha(p.read_bytes()),'current_status':lambda r,c:{'status':'fixture'}}
  def run(root,op,argv,fn,inputs=(),why='',sealed_reserve=False):seal.append(sealed_reserve);return {'action_id':'fixture','status':'SUCCEEDED','result':fn(root/'temp-action')}
  ns['run_action']=run
  functions(C/'campaign.py',{'main','dispatch'},ns)
  cm=types.ModuleType('model_production_adapter.cli');cm.frontdoor_plan=cli['frontdoor_plan'];cm.frontdoor_document=cli['frontdoor_document'];hook=types.ModuleType('model_production_adapter.operations_hook');hook.execute=lambda args,*rest:called.append((args.command,str(args.manifest)))or{'schema_version':4,'worker_invocations':0};ns['verify_sources']=lambda r:None
  om=types.ModuleType('operations');om.resolve_command_alias=ops['resolve_command_alias'];modules={'operations':om,'model_production_adapter.cli':cm,'model_production_adapter.operations_hook':hook}
  return ns,called,gates,seal,modules
 def test_real_staged_parser_dispatch_three_model_routes_no_fit_or_sdk(self):
  for args,want in [(['freeze-model'],'model-freeze4'),(['report'],'model-report4'),(['replay','--offline'],'model-replay4')]:
   ns,called,gates,seal,modules=self.campaign()
   with patch.dict(sys.modules,modules),contextlib.redirect_stdout(io.StringIO()):ns['main'](args+self.flags)
   self.assertEqual(called[0][0],want);self.assertTrue(any(x in gates for x in ('freeze','report','model-replay4')))
 def test_actual_parser_cross_root_refusal(self):
  ns,called,gates,seal,modules=self.campaign()
  ns['ROOT']=self.r/'different-controller'
  with patch.dict(sys.modules,modules),self.assertRaisesRegex(ValueError,'CONTROLLER_ROOT_MISMATCH'):ns['main'](['report','--root',str(self.r)]+self.flags)
  self.assertFalse(called)
 def test_model_gate_stale_legacy_schema_refused(self):
  ns,called,gates,seal,modules=self.campaign();(self.r/'gates').mkdir();(self.r/'evidence/models').mkdir();(self.r/'evidence/models/frozen.json').write_text('{"schema_version":3}');(self.r/'prior.json').write_text('{"argv":["freeze"]}');(self.r/'gates/freeze').write_text('{"receipt_path":"prior.json"}')
  with patch.dict(sys.modules,modules),self.assertRaisesRegex(ValueError,'MODEL_GATE_SCHEMA'):ns['main'](['freeze-model']+self.flags)
  self.assertFalse(called)
 def test_real_main_cumulative_gate_aliases_and_sealed_propagation_harmless_dispatch(self):
  ns,called,gates,seal,modules=self.campaign();ns['dispatch']=lambda args,*rest:called.append(args.command)or{'state':'CAPTURE_COMPLETE','platform_gate_eligible':True}
  with patch.dict(sys.modules,modules),contextlib.redirect_stdout(io.StringIO()):ns['main'](['run','--until','reserve','--sealed-reserve']+self.flags)
  self.assertIn('model-freeze4',called);self.assertIn('model-report4',called);self.assertNotIn('model-freeze4',gates);self.assertIn('freeze',gates);self.assertTrue(all(seal));self.assertEqual(called[-1],'platform')
 def test_explicit_manifest_override_and_direct_dispatch_mismatch_refuse(self):
  with self.assertRaisesRegex(ValueError,'OVERRIDE'):self.plan(['report','--manifest','foreign.json']+self.flags)
  ns,called,gates,seal,modules=self.campaign()
  with patch.dict(sys.modules,modules),self.assertRaisesRegex(ValueError,'DISPATCH_MANIFEST_MISMATCH'):ns['main'](['model-report4','--manifest',self.refs['replay']['path']]+self.flags)
  self.assertFalse(called)
 def test_fresh_underlock_manifest_recheck_and_wrong_campaign(self):
  ns,called,gates,seal,modules=self.campaign()
  @contextlib.contextmanager
  def mutate(root):
   (root/self.refs['evaluation']['path']).write_text('{}');yield
  ns['campaign_lock']=mutate
  with patch.dict(sys.modules,modules),self.assertRaisesRegex(ValueError,'REFERENCE_CHANGED'):ns['main'](['report']+self.flags)
  self.assertFalse(called)
 def test_bound_schema4_gate_reuses_same_roles_across_later_runbook_not_different_roles(self):
  ns,called,gates,seal,modules=self.campaign();(self.r/'gates').mkdir();(self.r/'evidence/models').mkdir();(self.r/'evidence/models/frozen.json').write_text('{"schema_version":4}');prior={'argv':['python','campaign.py','model-freeze4'],'inputs':[{'path':str((self.r/ref['path']).resolve()),'sha256':ref['sha256']}for key,ref in self.refs.items()if key in ('discovery','qualified_T')]};(self.r/'prior.json').write_text(json.dumps(prior));(self.r/'gates/freeze').write_text('{"receipt_path":"prior.json"}');ns['gate_is_current']=lambda r,n:True
  with patch.dict(sys.modules,modules),contextlib.redirect_stdout(io.StringIO()):ns['main'](['freeze-model']+self.flags)
  self.assertFalse(called)
  prior['inputs'][0]['sha256']='0'*64;(self.r/'prior.json').write_text(json.dumps(prior))
  with patch.dict(sys.modules,modules),self.assertRaisesRegex(ValueError,'DIFFERENT_FRONTDOOR_INPUTS'):ns['main'](['freeze-model']+self.flags)
if __name__=='__main__':unittest.main()
