import copy,importlib.util,json,socket,tempfile,time,unittest
from pathlib import Path
H=Path(__file__).resolve().parent;R=H.parents[2]
def module(name,path):
 spec=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
m=module('staged_schema4',H/'schema4.py');fixtures=module('synthetic_core_fixtures',H.parent/'operator-aware-model-integration-v2/test_core.py')
class Schema4(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.old=m.c.legacy(R);cls.rows,cls.store=fixtures.fixture();cls.bundle=m.freeze(cls.rows,cls.store,cls.old,variants=m.c.ORDER)
 def test_strict_bundle_and_nonfinite_tamper(self):
  m.validate(self.bundle,self.old)
  for mutation in ('nan','std','identity','audit','source'):
   b=copy.deepcopy(self.bundle);model=b['objectives']['handler_ns']['models']['C_R']
   if mutation=='nan':model['weighted_query_wall']['coefficients'][0]=float('nan')
   if mutation=='std':model['stages']['fetch_ns']['std'][0]=0
   if mutation=='identity':model['static_sha256']='f'*64
   if mutation=='audit':b['objectives']['handler_ns']['results']['C_R']['outer_folds'][0]['held_cells']=['foreign']
   if mutation=='source':b['source_sha256']['core.py']='f'*64
   if mutation=='nan':
    with self.assertRaises(ValueError):m.signed({k:v for k,v in b.items()if k!='model_sha256'},'model_sha256')
    continue
   b=m.signed({k:v for k,v in b.items()if k!='model_sha256'},'model_sha256')
   with self.assertRaises(ValueError):m.validate(b,self.old)
 def test_durable_receipt_dispatch_evaluation_and_network_disabled_replay(self):
  row=copy.deepcopy(self.rows[0]);row.pop('targets');row['nodes']=[];snapshot={'campaign_id':'synthetic','block':'confirmation_current','attempt_id':'fake-a','cell_id':row['cell_id'],'row':row};request={'attempt_id':'fake-a','cell_id':row['cell_id'],'payload':'synthetic-only','campaign_id':'synthetic','block':'confirmation_current','identities':row['identities']}
  with tempfile.TemporaryDirectory()as tmp:
   path=Path(tmp)/'original.json';receipt=m.issue(self.bundle,snapshot,request,path,self.old);dispatch=time.time_ns();self.assertTrue(path.is_file());self.assertLessEqual(receipt['issued_utc_ns'],dispatch)
   with self.assertRaises(ValueError):m.issue(self.bundle,snapshot,request,path,self.old)
   old=socket.socket
   try:
    socket.socket=lambda *a,**k:(_ for _ in ()).throw(AssertionError('NETWORK_FORBIDDEN'));replayed=m.replay(self.bundle,json.loads(path.read_bytes()),self.old)
   finally:socket.socket=old
   self.assertEqual(replayed['original_issued_utc_ns'],receipt['issued_utc_ns'])
   plan_module=__import__('plan_diff');features=row['features'];text='SyntheticPlan';original={'values':features,'nodes':[{'node_id':0,'name':'DataSourceExec','parent_ids':[],'properties':'PlanProperties { partitioning: UnknownPartitioning(1) }','schema':'Schema { fields: [], metadata: {} }'}],'canonical_physical_plan':text,'plan_fingerprint':{'version':self.old.PLAN_CANONICALIZATION,'sha256':self.old.digest(text.encode())}};comp=plan_module.compare_plan_snapshots(original,copy.deepcopy(original));parity={'status':comp['status'],'parity_evidence':plan_module.parity_evidence(comp)}
   record=dict(schema_version=3,campaign_id='synthetic',block='confirmation_current',cell_id=row['cell_id'],attempt_id='fake-a',cohort='RETAINED',spec={k:row[k]for k in ('query','scale_factor','memory_mb','target_partitions')},identities=row['identities'],query_success=True,correctness_success=True,trace_complete=True,archive_complete=True,benchmark_eligible=True,feature_snapshots={'preinvoke':{'available_at':'PREINVOKE','values':features}},stages_ns={k:v for k,v in self.rows[0]['targets'].items()if k!='other_ns'},nodes=[],plan_parity_status='MATCH',plan_comparison=parity,prediction_receipt_sha256=receipt['receipt_sha256'],dispatch_started_utc_ns=dispatch,request_sha256=receipt['request_sha256'])
   result=m.evaluate(self.bundle,[record],[receipt],self.old,repetitions=1);self.assertEqual(result['schema_version'],4);self.assertIn('EVALUATED_ORIGINAL_RECEIPTS',result['status']);self.assertIn('billed_lambda_cost_regret',result)
   for variant in m.c.ORDER:
    single=copy.deepcopy(self.bundle)
    for report in single['objectives'].values():report.update(models={variant:report['models'][variant]},results={variant:report['results'][variant]},selected=variant)
    single=m.signed({k:v for k,v in single.items()if k!='model_sha256'},'model_sha256');original=m.issue(single,snapshot,request,Path(tmp)/(variant+'.json'),self.old);observed=copy.deepcopy(record);observed.update(prediction_receipt_sha256=original['receipt_sha256'],dispatch_started_utc_ns=time.time_ns());result=m.evaluate(single,[observed],[original],self.old,1);self.assertIn('EVALUATED_ORIGINAL_RECEIPTS',result['status']);self.assertEqual(m.replay(single,original,self.old)['original_issued_utc_ns'],original['issued_utc_ns'])
   bad=copy.deepcopy(record);bad['dispatch_started_utc_ns']=receipt['issued_utc_ns']-1
   with self.assertRaisesRegex(ValueError,'prior-to-dispatch'):m.evaluate(self.bundle,[bad],[receipt],self.old,1)
 def test_legacy_schema3_route_and_finite_overflow_refusal(self):
  model=self.old.fit_candidate(self.rows,'A',1);model['selection_objective']='handler_ns';secondary=copy.deepcopy(model);secondary['selection_objective']='query_collect_ns';bundle={'schema_version':3,'status':'FROZEN_FROM_DISCOVERY','selected_candidate':'A','secondary_query_candidate':'A','candidates':{'A':model},'secondary_candidates':{'A':secondary}};bundle=m.signed(bundle,'model_sha256');before=copy.deepcopy(bundle);self.assertIsNone(m.validate(bundle,self.old));self.assertEqual(bundle,before)
  stage=copy.deepcopy(model['stages']['fetch_ns']);stage['mean']=[-1e308]*len(stage['features']);stage['coefficients']=[1e308]*len(stage['features']);stage['std']=[1e-300]*len(stage['features'])
  with self.assertRaisesRegex(ValueError,'NONFINITE_LEGACY_PREDICTION'):m.safe_legacy_ridge(stage,self.rows[0]['features'],self.old)
 def test_snapshot_targets_context_and_immutable_requests(self):
  row=copy.deepcopy(self.rows[0]);snapshot={'campaign_id':'synthetic','block':'confirmation_current','attempt_id':'a','cell_id':row['cell_id'],'row':row};request={'campaign_id':'synthetic','block':'confirmation_current','attempt_id':'a','cell_id':row['cell_id'],'identities':row['identities']}
  with tempfile.TemporaryDirectory()as tmp:
   with self.assertRaisesRegex(ValueError,'POSTEXECUTION_SNAPSHOT_FORBIDDEN'):m.issue(self.bundle,snapshot,request,Path(tmp)/'receipt.json',self.old)
   row.pop('targets');row['nodes']=[];request['cell_id']='wrong'
   with self.assertRaisesRegex(ValueError,'REQUEST_IDENTITY'):m.issue(self.bundle,snapshot,request,Path(tmp)/'receipt.json',self.old)
 def test_all_candidates_and_resigned_grid_stage_winner_tamper(self):
  self.assertEqual(set(self.bundle['objectives']['handler_ns']['models']),set(m.c.ORDER));store=m.validate(self.bundle,self.old)
  for model in self.bundle['objectives']['handler_ns']['models'].values():
   row=copy.deepcopy(self.rows[0]);row['nodes']=[];prediction=m.safe_model_prediction(model,row,store,self.old);self.assertGreater(prediction['handler_ns'],0)
  for kind in ('empty_grid','duplicate_grid','missing_alpha','dropped_stage','wrong_winner'):
   b=copy.deepcopy(self.bundle);report=b['objectives']['handler_ns'];result=report['results']['C_R'];model=report['models']['C_R']
   if kind=='empty_grid':result['outer_folds'][0]['inner_grid']=[]
   if kind=='duplicate_grid':result['outer_folds'][0]['inner_grid'].append(copy.deepcopy(result['outer_folds'][0]['inner_grid'][0]))
   if kind=='missing_alpha':result['outer_folds'][0]['inner_grid'].pop()
   if kind=='dropped_stage':del model['stages']['fetch_ns']
   if kind=='wrong_winner':result['outer_folds'][0]['selected_alpha']=999
   b=m.signed({k:v for k,v in b.items()if k!='model_sha256'},'model_sha256')
   with self.assertRaises(ValueError):m.validate(b,self.old)
 def test_path_guard_and_original_request_integrity(self):
  with tempfile.TemporaryDirectory()as tmp:
   p=Path(tmp);(p/'reserve').mkdir();(p/'reserve/x').write_text('{}');(p/'alias').symlink_to(p/'reserve/x')
   with self.assertRaises(ValueError):m.load(p/'alias',self.old)
  row=self.rows[0];bad=copy.deepcopy(row);bad['memory_mb']=1
  with self.assertRaisesRegex(ValueError,'RESOURCE_ALIAS_PARITY'):m.predict(self.bundle,bad,self.old)
if __name__=='__main__':unittest.main()
