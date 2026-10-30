import copy,importlib.util,unittest
from pathlib import Path
import numpy as np
H=Path(__file__).resolve().parent;R=H.parents[2]
s=importlib.util.spec_from_file_location('staged_discovery_core',H/'core.py');c=importlib.util.module_from_spec(s);s.loader.exec_module(c)
def fixture(n=15):
 rows=[];cells={}
 for i in range(n):
  cid='synthetic-'+str(i);features={k:float(i+1)for k in ('input_bytes','input_rows','object_count','memory_mb','target_partitions','scans','joins','sorts','aggregates','repartitions','projected_column_fraction')};features.update(memory_mb=1769,target_partitions=1)
  nf={k:(None if k in c.f.NULLABLE else 1)for k in c.f.NODE_FEATURES};nf.update(input_rows=i+1,input_bytes=i+1,memory_mb=1769,target_partitions=1,partition_count=1)
  node={'node_id':0,'name':'SyntheticScan','family':'scan','parent_ids':[],'features':nf}
  identities={'build':'synthetic','data':'synthetic','config':'synthetic'};plan='a'*64
  cells[cid]={'cell_id':cid,'identities':identities,'plan_sha256':plan,'nodes':[node],'preinvoke_features':copy.deepcopy(features)}
  observed={'node_id':0,'name':'SyntheticScan','family':'scan','model_supported':True,'target_status':'VALIDATED','feature_availability':'CATALOG','static_features':{k:nf[k]for k in ('input_rows','input_bytes','partition_count','memory_mb','target_partitions')},'partition_count':1,'targets_ns':{'operator_work_ns':i+2}}
  rows.append(dict(cell_id=cid,block='discovery',identities=identities,plan_sha256=plan,features=features,nodes=[observed],memory_mb=1769,target_partitions=1,scale_factor=i+1,query='SYNTHETIC',outer_stage_names=['fetch_ns','query_collect_ns','other_ns'],targets={'fetch_ns':2,'query_collect_ns':i+3,'other_ns':1,'handler_ns':i+6}))
 return rows,c.StaticStore(cells,c.digest(cells),'b'*64)
class Core(unittest.TestCase):
 @classmethod
 def setUpClass(cls):cls.old=c.legacy(R)
 def test_nested_rich_end_to_end_audits_and_common_population(self):
  rows,store=fixture();result=c.discover(rows,store,self.old,variants=('C_R',))
  self.assertTrue(result['not_deployable']);self.assertEqual(set(result['objectives']),{'handler_ns','query_collect_ns'})
  for objective,report in result['objectives'].items():
   self.assertEqual(report['results']['C_R']['evaluation_cell_ids'],sorted(r['cell_id']for r in rows))
   for outer in report['results']['C_R']['outer_folds']:
    held=set(outer['held_cells']);self.assertFalse(held&set(outer['training_cells']))
    for grid in outer['inner_grid']:
     self.assertEqual(grid['lambda_aux'],0)
     for inner in grid['folds']:
      self.assertFalse(held&set(inner['training_cells']+inner['held_cells']))
      for cross in inner['operator_crossfit']:self.assertFalse(set(cross['training_cells'])&set(cross['held_cells']))
 def test_held_targets_never_read_and_static_identity_required(self):
  rows,store=fixture();model=c.fit(rows[:10],'C_R',1,0,store,self.old)
  class Poison(dict):
   def __getitem__(self,k):
    if k in ('targets','nodes'):raise AssertionError('HELD_TARGET_READ')
    return super().__getitem__(k)
  held=Poison(rows[11]);self.assertGreater(c.predict(model,held,store,self.old)['handler_ns'],0)
  held=dict(held,identities={'build':'changed'})
  with self.assertRaisesRegex(ValueError,'PREINVOKE_IDENTITY'):c.predict(model,held,store,self.old)
  store.cells[rows[11]['cell_id']]['nodes'][0]['features']['memory_mb']=1
  with self.assertRaisesRegex(ValueError,'STATIC_STORE_MUTATED'):c.predict(model,rows[11],store,self.old)
 def test_baseline_fit_prediction_unchanged(self):
  rows,store=fixture()
  for variant in ('A','B','C'):
   original=self.old.fit_candidate(rows,variant,1);wrapped=c.fit(rows,variant,1,0,store,self.old);self.assertEqual(original,wrapped);self.assertEqual(self.old.predict_candidate(original,rows[0]),c.predict(wrapped,rows[0],store,self.old))
 def test_weighted_tuning_grid_and_forbidden_rich_aux(self):
  rows,store=fixture();model=c.tune(rows,'C_W',store,self.old);self.assertEqual(len(model['grid_validation']),5)
  with self.assertRaisesRegex(ValueError,'RICH_AUXILIARY_DESCRIPTOR_NOT_ADMITTED'):c.fit(rows,'C_R',1,.25,store,self.old)
  bad=copy.deepcopy(rows);bad[0]['block']='confirmation'
  with self.assertRaisesRegex(ValueError,'DISCOVERY_ONLY'):c.fit(bad,'C_R',1,0,store,self.old)
 def test_actual_static_store_no_measurements(self):
  store=c.verified_main_store(R);self.assertEqual(len(store.cells),160);cell=next(iter(store.cells.values()));row={'memory_mb':cell['preinvoke_features']['memory_mb'],'target_partitions':cell['preinvoke_features']['target_partitions'],'cell_id':cell['cell_id'],'identities':cell['identities'],'plan_sha256':cell['plan_sha256'],'features':cell['preinvoke_features']};self.assertEqual(store.lookup(row)['cell_id'],row['cell_id'])
  bad=copy.deepcopy(row);bad['features']['memory_mb']+=1
  with self.assertRaisesRegex(ValueError,'PREINVOKE_FEATURE_PARITY'):store.lookup(bad)
 def test_resource_aliases_and_cell_scoped_integrity(self):
  rows,store=fixture();bad=copy.deepcopy(rows[0]);bad['memory_mb']=99
  with self.assertRaisesRegex(ValueError,'RESOURCE_ALIAS_PARITY'):store.lookup(bad)
  bad=copy.deepcopy(rows[0]);bad['target_partitions']=True
  with self.assertRaisesRegex(ValueError,'RESOURCE_ALIAS_PARITY'):store.lookup(bad)
  bad=copy.deepcopy(rows[0]);bad['cell_id']='foreign'
  with self.assertRaisesRegex(ValueError,'STATIC_CELL_UNKNOWN'):store.lookup(bad)
  store.cells[rows[-1]['cell_id']]['nodes'][0]['features']['memory_mb']=99
  store.lookup(rows[0])
  with self.assertRaisesRegex(ValueError,'STATIC_STORE_MUTATED'):store.snapshot()
  with self.assertRaisesRegex(ValueError,'STATIC_STORE_MUTATED'):c.fit(rows[:10],'C_R',1,0,store,self.old)
 def test_eligible_auxiliary_retains_grid(self):
  rows,store=fixture();aux=copy.deepcopy(rows[-1]);aux['block']='auxiliary';aux['scale_factor']=1000
  model=c.tune(rows[:10],'C_W',store,self.old,[aux]);self.assertEqual(len(model['grid_validation']),15)
 def test_successor_math_matches_frozen_v1(self):
  spec=importlib.util.spec_from_file_location('preserved_core_v1',H.parent/'operator-aware-model-integration-v1/core.py');previous=importlib.util.module_from_spec(spec);spec.loader.exec_module(previous)
  rows,store=fixture();oldstore=previous.StaticStore(store.cells,store.sha,store.source_sha)
  for variant in ('C_W','C_R'):
   before=previous.fit(rows,variant,1,0,oldstore,self.old);after=c.fit(rows,variant,1,0,store,self.old);self.assertEqual(before,after);self.assertEqual(previous.predict(before,rows[0],oldstore,self.old),c.predict(after,rows[0],store,self.old))
 def test_fixed_candidate_selection(self):
  results={k:{'mape_percent':10,'complexity':5}for k in c.ORDER};self.assertEqual(c.choose(results),'A');results['C_R']['mape_percent']=9;self.assertEqual(c.choose(results),'A');self.assertEqual(c.choose(results,True),'C_R')
if __name__=='__main__':unittest.main()
