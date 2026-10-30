from pathlib import Path
import copy,importlib.util,math,unittest
import numpy as np
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[2]
spec=importlib.util.spec_from_file_location('staged_operator_foundation',HERE/'foundation.py');m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
def row(cell,node,kind='main',family='scan'):
 return dict(cell_id=cell,node_id=node,source_kind=kind,family=family,eligible=True)
class Foundation(unittest.TestCase):
 def test_actual_static_catalog_join_no_timing_targets(self):
  data=m.load_verified_static(ROOT);self.assertEqual(len(data),160);self.assertEqual(sum(len(c['nodes'])for c in data.values()),2984);first=next(iter(data.values()));self.assertEqual(len(first['nodes'][0]['features']),16)
 def test_exact_zero_absent_unsupported_and_mismatch(self):
  n={'precision':{'estimated_rows':{'status':'EXACT','value':0}},'static_features':{'estimated_rows':0},'numeric_comparison':{'estimated_rows':'MATCH'}};v=m.estimate_features(n,'estimated_rows','rows');self.assertEqual(v['node_est_output_rows'],0);self.assertEqual(v['rows_available'],1)
  for status in ('ABSENT','UNSUPPORTED'):
   q=copy.deepcopy(n);q['precision']['estimated_rows']={'status':status,'value':None};q['numeric_comparison']['estimated_rows']='NOT_COMPARABLE';q['static_features']['estimated_rows']=None;v=m.estimate_features(q,'estimated_rows','rows');self.assertIsNone(v['node_est_output_rows']);self.assertEqual(v['rows_unsupported'],int(status=='UNSUPPORTED'))
  n['numeric_comparison']['estimated_rows']='MISMATCH'
  with self.assertRaises(ValueError):m.estimate_features(n,'estimated_rows','rows')
 def test_cell_and_family_mass_not_node_count(self):
  rows=[row('a',0),*[row('b',i)for i in range(3)],row('u',0,'auxiliary'),row('v',0,'auxiliary')];weighted,receipt=m.component_weights(rows,.25);totals=receipt['cell_weight_totals'];self.assertAlmostEqual(totals['main:a'],.8);self.assertAlmostEqual(totals['main:b'],.8);self.assertAlmostEqual(totals['auxiliary:u'],.2);self.assertAlmostEqual(sum(w for _,w in weighted),2)
  family_rows=[*[row(str(c),0,family='scan')for c in range(5)],row('other',0,family='join')];_,r=m.component_weights(family_rows,.5,'scan');self.assertTrue(r['family_eligible']);self.assertEqual(r['main_cells'],5)
  _,r=m.component_weights(family_rows,0,'join');self.assertFalse(r['family_eligible'])
  with self.assertRaises(ValueError):m.component_weights([row('u',0,'auxiliary')],.5)
 def test_zero_auxiliary_rows_excluded_before_target_access(self):
  class Poison(dict):
   def __getitem__(self,k):
    if k=='target_ns':raise AssertionError('ZERO_WEIGHT_TARGET_READ')
    return super().__getitem__(k)
  rows=[row('a',0),Poison(row('u',0,'auxiliary'))];weighted,receipt=m.component_weights(rows,0);self.assertEqual([r['cell_id']for r,_ in weighted],['a']);self.assertEqual(receipt['effective_auxiliary_mass'],0)
 def test_component_fit_excludes_zero_mass_poison_and_rejects_zero_target(self):
  class Poison(dict):
   def __getitem__(self,k):
    if k in ('target_ns','features'):raise AssertionError('ZERO_WEIGHT_DATA_READ')
    return super().__getitem__(k)
  features={name:(None if name in m.NULLABLE else 1) for name in m.NODE_FEATURES}
  main=dict(row('a',0),features=features,target_ns=10)
  model,receipt=m.fit_component([main,Poison(row('aux',0,'auxiliary'))],0,1)
  self.assertGreaterEqual(m.predict(model,features),0)
  with self.assertRaisesRegex(ValueError,'COMPONENT_MEASURED_POSITIVE_TARGET'):m.fit_component([dict(main,target_ns=0)],0,1)
 def test_invalid_numeric_training_inputs_refused(self):
  for weight in (True,0,-1,float('inf'),float('nan')):
   with self.assertRaises(ValueError):m.fit_preprocessor([{'x':1}],['x'],[weight])
  for value in (True,float('inf'),float('nan')):
   with self.assertRaises(ValueError):m.fit_preprocessor([{'x':value}],['x'],[1])
  with self.assertRaisesRegex(ValueError,'UNDECLARED_MISSING_FEATURE'):m.fit_preprocessor([{'x':None}],['x'],[1])
 def test_weighted_training_only_imputation_mean_std_and_intercept(self):
  features=[{'x':1,'path':None},{'x':3,'path':8}];p=m.fit_preprocessor(features,['x','path'],[1,3],nullable={'path'});self.assertAlmostEqual(p['mean'][0],2.5);self.assertAlmostEqual(p['std'][0],math.sqrt(.75));self.assertEqual(p['imputation'][1],8);before=copy.deepcopy(p);m.transform(p,{'x':1000000,'path':None});self.assertEqual(p,before)
  model=m.fit_ridge(features,[1,7],[1,3],['x','path'],1,nullable={'path'});self.assertAlmostEqual(model['intercept'],(math.log(2)+3*math.log(8))/4)
  allmissing=m.fit_preprocessor([{'x':None},{'x':None}],['x'],[1,1],nullable={'x'});self.assertEqual(allmissing['all_missing'],[True]);self.assertEqual(allmissing['std'],[1])
 def test_weighted_ridge_normal_equations_and_duplicate_cell_invariance(self):
  f=[{'x':1},{'x':2},{'x':4}];y=[2,5,8];w=[.25,.75,1];model=m.fit_ridge(f,y,w,['x'],.1);z=np.array([m.transform(model['preprocessor'],x)for x in f]);wy=np.log1p(y)-model['intercept'];expected=np.linalg.solve(z.T@(np.array(w)[:,None]*z)+.1*np.eye(1),z.T@(np.array(w)*wy));np.testing.assert_allclose(model['coefficients'],expected)
  a=m.fit_ridge([{'x':1},{'x':4}],[2,8],[1,1],['x'],1);b=m.fit_ridge([{'x':1},{'x':4},{'x':4}],[2,8,8],[1,.5,.5],['x'],1);np.testing.assert_allclose(a['coefficients'],b['coefficients']);self.assertEqual(a['preprocessor']['mean'],b['preprocessor']['mean'])
 def test_graph_shared_node_path_and_missing_work_are_not_wall_time(self):
  nodes=[dict(node_id=0,parent_ids=[],name='root',family='join'),dict(node_id=1,parent_ids=[0],name='left',family='scan'),dict(node_id=2,parent_ids=[0],name='right',family='scan'),dict(node_id=3,parent_ids=[1,2],name='shared',family='projection')];s=m.query_summaries(nodes,{0:5,1:2,2:4,3:1},{'root','left','right','shared'},memory_mb=1769,target_partitions=2);self.assertEqual(s['predicted_path_work_ns'],10);self.assertEqual(s['predicted_sum_work_ns'],12);self.assertEqual(s['plan_shared_node_count'],1);self.assertEqual(len(s),28)
  s=m.query_summaries(nodes,{0:5,1:2,2:4},{'root','left','right'},memory_mb=1769,target_partitions=2);self.assertIsNone(s['predicted_path_work_ns']);self.assertEqual(s['path_proxy_available'],0)
  nodes[0]['parent_ids']=[3]
  with self.assertRaisesRegex(ValueError,'CYCLE'):m.graph(nodes)
 def test_prediction_bad_model_state_refuses_instead_of_manufacturing_zero(self):
  model=m.fit_ridge([{'x':1},{'x':2}],[1,2],[1,1],['x'],1)
  for key,value in [('coefficients',[float('nan')]),('coefficients',[float('inf')]),('coefficients',[]),('intercept',float('nan'))]:
   bad=copy.deepcopy(model);bad[key]=value
   with self.assertRaises(ValueError):m.predict(bad,{'x':1})
  for key,value in [('std',[0]),('std',[-1]),('std',[float('nan')]),('mean',[]),('imputation',[True])]:
   bad=copy.deepcopy(model);bad['preprocessor'][key]=value
   with self.assertRaises(ValueError):m.predict(bad,{'x':1})
 def test_finite_overflow_refuses_but_finite_clipping_remains(self):
  p=m.fit_preprocessor([{'x':0}],['x'],[1]);p['mean']=[-1e308]
  with self.assertRaisesRegex(ValueError,'NONFINITE_STANDARDIZED_FEATURE'):m.transform(p,{'x':1e308})
  p['mean']=[0];model={'preprocessor':p,'intercept':0,'coefficients':[1e308]}
  with self.assertRaisesRegex(ValueError,'NONFINITE_PREDICTION_SCORE'):m.predict(model,{'x':1e308})
  model['coefficients']=[1];self.assertEqual(m.predict(model,{'x':-100}),0);self.assertEqual(m.predict(model,{'x':1000}),math.expm1(700))
 def test_main_wall_missing_path_train_only_and_auxiliary_rejection(self):
  rows=[{'cell_id':'a','source_kind':'main','features':{'predicted_path_work_ns':None,'path_proxy_available':0},'target_ns':0},{'cell_id':'b','source_kind':'main','features':{'predicted_path_work_ns':9,'path_proxy_available':1},'target_ns':10}];model=m.fit_main_wall(rows,['predicted_path_work_ns','path_proxy_available'],1);self.assertAlmostEqual(model['preprocessor']['imputation'][0],math.log(10));before=copy.deepcopy(model);self.assertGreaterEqual(m.predict(model,{'predicted_path_work_ns':None,'path_proxy_available':0}),0);self.assertEqual(model,before)
  rows[0]['source_kind']='auxiliary'
  with self.assertRaises(ValueError):m.fit_main_wall(rows,['predicted_path_work_ns'],1)
if __name__=='__main__':unittest.main()
