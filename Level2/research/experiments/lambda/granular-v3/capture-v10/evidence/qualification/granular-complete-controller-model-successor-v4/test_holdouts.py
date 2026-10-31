"""Synthetic discovery only: actual fit paths, no campaign observations."""
import copy,importlib.util,unittest
from pathlib import Path
from unittest.mock import patch
H=Path(__file__).resolve().parent;R=H.parents[2];C=H/'candidate/python/model_production_adapter/runtime'
def module(name,path):
 s=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
m=module('holdout_schema4',C/'schema4.py');c=m.c
fixtures=module('holdout_fixture',R/'evidence/qualification/operator-aware-model-integration-v2/test_core.py')
def fixture():
 rows,source=fixtures.fixture(20)
 for cell in source.cells.values():
  for node in cell['nodes']:
   for prefix in ('rows','bytes'):
    for suffix in ('available','inexact','unsupported'):node['features'][prefix+'_'+suffix]=0
 for i,row in enumerate(rows):
  memory=1769 if i<10 else 3072
  row.update(query='SYN_A'if i<10 else 'SYN_B',scale_factor=1 if i<10 else 2,memory_mb=memory)
  row['features']['memory_mb']=memory
  for node in row['nodes']:node['static_features']['memory_mb']=memory
  cell=source.cells[row['cell_id']];cell['preinvoke_features']['memory_mb']=memory
  for node in cell['nodes']:node['features']['memory_mb']=memory
 return rows,c.StaticStore(source.cells,c.digest(source.cells),source.source_sha)
class Holdouts(unittest.TestCase):
 @classmethod
 def setUpClass(cls):cls.old=module('final_closed_science',C.parent/'scientific_loader.py').load(R)
 def test_rich_actual_fit_held_target_perturbation_does_not_change_fit_or_predictions(self):
  rows,store=fixture();selected={'handler_ns':'C_R','query_collect_ns':'C_R'}
  before=c.dimension_holdouts(rows,store,self.old,selected,dimensions=('query',))
  changed=copy.deepcopy(rows)
  for row in changed[:10]:
   row['targets']={k:v*1000 for k,v in row['targets'].items()}
   for node in row['nodes']:node['targets_ns']['operator_work_ns']*=1000
  after=c.dimension_holdouts(changed,store,self.old,selected,dimensions=('query',))
  for objective in selected:
   a=before['objectives'][objective]['query']['folds'][0];b=after['objectives'][objective]['query']['folds'][0]
   self.assertEqual(a['status'],'EVALUATED');self.assertEqual(a['fitted_model_sha256'],b['fitted_model_sha256']);self.assertEqual(a['training_targets_sha256'],b['training_targets_sha256']);self.assertEqual(a['tuning_audit'],b['tuning_audit']);self.assertEqual([p['predicted_ns']for p in a['predictions']],[p['predicted_ns']for p in b['predictions']]);self.assertNotEqual(a['mape_percent'],b['mape_percent'])
   for grid in a['tuning_audit']:
    for fold in grid['folds']:
     self.assertFalse(set(a['held_cell_ids'])&set(fold['training_cells']+fold['held_cells']))
     for cross in fold['operator_crossfit']:self.assertFalse(set(a['held_cell_ids'])&set(cross['training_cells']+cross['held_cells']))
 def test_all_families_supported_and_deterministic(self):
  rows,store=fixture()
  for variant in c.ORDER:
   selected={'handler_ns':variant,'query_collect_ns':variant}
   a=c.dimension_holdouts(rows,store,self.old,selected,dimensions=('query',));b=c.dimension_holdouts(rows,store,self.old,selected,dimensions=('query',));self.assertEqual(a,b);self.assertTrue(all(f['status']=='EVALUATED'for report in a['objectives'].values()for f in report['query']['folds']))
 def test_dimension_auxiliary_exclusion_reaches_actual_rich_tuning(self):
  rows,store=fixture();aux=[]
  for i,related in enumerate((['SYN_A'],['SYN_B'],None,[])):
   row=copy.deepcopy(rows[i]);row.update(cell_id='T-fixture-'+str(i),block='auxiliary',related_query_ids=related,scale_factor=1 if i<2 else 3,memory_mb=1769);aux.append(row)
  seen=[];original=c.tune
  def tune(train,variant,st,old,safe,objective,aux_store):
   seen.append((set(r['query']for r in train),set(r['cell_id']for r in safe)));return original(train,variant,st,old,safe,objective,aux_store)
  with patch.object(c,'tune',side_effect=tune):d=c.dimension_holdouts(rows,store,self.old,{'handler_ns':'C_R','query_collect_ns':'C_R'},aux,dimensions=('query','scale_factor','memory_mb'))
  for objective in d['objectives'].values():
   query=objective['query']['folds'];self.assertEqual(query[0]['auxiliary_training_cell_ids'],['T-fixture-1','T-fixture-3']);self.assertEqual(query[1]['auxiliary_training_cell_ids'],['T-fixture-0','T-fixture-3']);self.assertEqual(objective['scale_factor']['folds'][0]['auxiliary_training_cell_ids'],['T-fixture-2','T-fixture-3'])
  self.assertTrue(seen)
  for objective in d['objectives'].values():
   self.assertEqual(objective['memory_mb']['folds'][0]['auxiliary_training_cell_ids'],[])
   self.assertEqual(objective['memory_mb']['folds'][1]['auxiliary_training_cell_ids'],['T-fixture-0','T-fixture-1','T-fixture-2','T-fixture-3'])
 def test_qualified_synthetic_rich_auxiliary_uses_grid_but_excluded_targets_cannot_leak(self):
  rows,main=fixture();aux=[];cells=copy.deepcopy(main.cells)
  for i in range(5):
   row=copy.deepcopy(rows[i]);cid='T-rich-'+str(i);row.update(cell_id=cid,block='auxiliary',related_query_ids=['SYN_A'],scale_factor=99,memory_mb=6144)
   row['features']['memory_mb']=6144
   for node in row['nodes']:node['static_features']['memory_mb']=6144
   cell=copy.deepcopy(main.cells[rows[i]['cell_id']]);cell['cell_id']=cid;cell['preinvoke_features']['memory_mb']=6144
   for node in cell['nodes']:node['features']['memory_mb']=6144
   cells[cid]=cell;aux.append(row)
  registry={'T':{'role':'auxiliary_t','target_qualified':True,'descriptor_sha256':'1'*64,'target_admission_sha256':'2'*64,'role_sha256':'3'*64,'catalog_sha256':'4'*64,'evidence_mode':'SYNTHETIC_ONLY','synthetic_fixture':True}}
  store=c.StaticStore(cells,c.digest(cells),main.source_sha,registry);selection={'handler_ns':'C_R','query_collect_ns':'C_R'}
  a=c.dimension_holdouts(rows,store,self.old,selection,aux,dimensions=('query',))
  changed=copy.deepcopy(aux)
  for row in changed:
   for node in row['nodes']:node['targets_ns']['operator_work_ns']*=100000
  b=c.dimension_holdouts(rows,store,self.old,selection,changed,dimensions=('query',))
  for objective in selection:
   left=a['objectives'][objective]['query']['folds'];right=b['objectives'][objective]['query']['folds']
   self.assertEqual(left[0]['auxiliary_training_cell_ids'],[]);self.assertEqual(left[0]['fitted_model_sha256'],right[0]['fitted_model_sha256'])
   self.assertEqual({g['lambda_aux']for g in left[1]['tuning_audit']},{0,.25,.5})
   self.assertTrue(any(g['lambda_aux']>0 for g in left[1]['tuning_audit']))
 def test_small_support_unavailable_no_fit_and_no_confirmation(self):
  rows,store=fixture()
  with patch.object(c,'tune',side_effect=AssertionError('MUST_NOT_FIT')):
   d=c.dimension_holdouts(rows[:10],store,self.old,{'handler_ns':'A','query_collect_ns':'A'})
  self.assertTrue(all(g['status']=='UNAVAILABLE'for obj in d['objectives'].values()for dim in obj.values()for g in dim['folds']))
  rows[0]['block']='confirmation_current'
  with self.assertRaisesRegex(ValueError,'DISCOVERY_ONLY'):c.dimension_holdouts(rows,store,self.old,{'handler_ns':'A','query_collect_ns':'A'})
 def test_unseen_operator_support_is_explicit_but_corruption_propagates(self):
  rows,store=fixture();selection={'handler_ns':'C_R','query_collect_ns':'C_R'}
  with patch.object(c,'tune',side_effect=ValueError('NO_SUPPORTED_PREDICTIONS')):
   result=c.dimension_holdouts(rows,store,self.old,selection,dimensions=('query',))
  self.assertTrue(all(g['status']=='UNAVAILABLE'and g['reason']=='NO_SUPPORTED_PREDICTIONS'for report in result['objectives'].values()for g in report['query']['folds']))
  with patch.object(c,'tune',side_effect=ValueError('STATIC_STORE_MUTATED')):
   with self.assertRaisesRegex(ValueError,'STATIC_STORE_MUTATED'):c.dimension_holdouts(rows,store,self.old,selection,dimensions=('query',))
 def test_freeze_integration_and_resigned_partition_tamper(self):
  rows,store=fixture();bundle=m.freeze(rows,store,self.old,variants=('C_R',));m.validate(bundle,self.old)
  self.assertEqual(bundle['dimension_holdout_diagnostics']['selected_candidates'],{k:v['selected']for k,v in bundle['objectives'].items()})
  bad=copy.deepcopy(bundle);group=bad['dimension_holdout_diagnostics']['objectives']['handler_ns']['query']['folds'][0];group['training_cell_ids'].append(group['held_cell_ids'][0]);bad=m.signed({k:v for k,v in bad.items()if k!='model_sha256'},'model_sha256')
  with self.assertRaisesRegex(ValueError,'DIMENSION_TRAIN_HELD'):m.validate(bad,self.old)
if __name__=='__main__':unittest.main()
