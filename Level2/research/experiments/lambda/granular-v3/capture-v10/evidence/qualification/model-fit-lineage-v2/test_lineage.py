from pathlib import Path
import copy,importlib.util,sys,unittest,contextlib
from unittest.mock import patch
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[2];sys.path.insert(0,str(ROOT/'python'))
def load(name,path):
 spec=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
m=load('exact_weighted_trainer',HERE.with_name('analysis-generation-v1')/'source/python/models.py');audit=load('fit_lineage_candidate',HERE/'fit_lineage.py');SOURCE=HERE.with_name('analysis-generation-v1')/'source'
def row(i,aux=False):
 features={name:float(i+1) for name in m.BASE};features.update(memory_mb=float(1769 if i%2==0 else 3072),target_partitions=1.);nodes=[{'node_id':j,'name':'ScanExec','family':'scan','model_supported':True,'target_status':'VALIDATED','feature_availability':'PREINVOKE','static_features':{name:float(i+j+1) for name in m.NODE_FEATURES},'targets_ns':{'operator_work_ns':1000.+i*40+j*10}} for j in range(1+i%3)]
 return {'cell_id':('aux-'if aux else'main-')+str(i),'query':'Q'+str(i%3),'scale_factor':i%3+1,'memory_mb':1769 if i%2==0 else 3072,'target_partitions':1,'related_query_ids':['Q'+str(i%5)],'nodes':nodes,'features':features,'outer_stage_names':['fetch_ns','query_collect_ns','other_ns'],'targets':{'fetch_ns':1000.+i*10,'query_collect_ns':2000.+i*20,'other_ns':100.+i,'handler_ns':3100.+i*31}}
class Lineage(unittest.TestCase):
 def test_nested_audit_preserves_coefficients_selection_and_deterministic_model_bytes(self):
  rows=[row(i) for i in range(15)];aux=[row(i,True) for i in range(15)]+[row(100,True)];kw={'analysis_source_root':SOURCE,'created_utc':'2000-01-01T00:00:00+00:00'};original={n:getattr(m,n)for n in ('folds','fit_candidate','select_alpha','fit_operators','ridge_fit','operator_summary')}
  with contextlib.nullcontext():
   expected=m.freeze(copy.deepcopy(rows),copy.deepcopy(aux),**kw);actual,receipt=audit.audited_freeze(m,copy.deepcopy(rows),copy.deepcopy(aux),**kw);again,replayed=audit.audited_freeze(m,copy.deepcopy(rows),copy.deepcopy(aux),**kw)
  self.assertEqual(expected,actual);self.assertEqual(actual,again);self.assertEqual(receipt,replayed);self.assertEqual(receipt['model_sha256'],expected['model_sha256']);self.assertTrue(all(getattr(m,n)is f for n,f in original.items()));kinds={e['kind']for e in receipt['events']};self.assertTrue({'fold','alpha_selection','candidate_fit','ridge_fit','component_fit','component_prediction'}<=kinds);self.assertTrue(any(e['kind']=='ridge_fit' and len(e['fit_path'])>=4 for e in receipt['events']))
  for e in receipt['events']:
   if e['kind']=='ridge_fit' and e['target']=='operator_work_ns':self.assertTrue(all(abs(w-1.)<1e-10 for w in e['component_cell_mass'].values()))
  self.assertEqual(set(actual['candidates']),{'A','B','C'});self.assertEqual(set(actual['secondary_candidates']),{'A','B','C'});self.assertTrue(all(e['alpha_grid']==[.01,.1,1.,10.,100.]for e in receipt['events']if e['kind']=='selection_settings'));m.validate_bundle(actual)
 def test_fold_leak_and_related_aux_leak_stop_and_restore_all_methods(self):
  rows=[row(i) for i in range(15)];aux=[row(i,True) for i in range(15)];original_folds=m.folds;original_filter=m.filter_auxiliary
  def bad_folds(data,count=5):
   splits=original_folds(data,count);train,held=splits[0];return [(train+[held[0]],held),*splits[1:]]
  recorder=audit.Recorder(m,rows,aux)
  with patch.object(m,'folds',bad_folds):
   with self.assertRaisesRegex(audit.LineageError,'FOLD_GROUP_LEAKAGE'),recorder.installed():list(m.folds(rows))
  self.assertIs(m.folds,original_folds)
  with patch.object(m,'filter_auxiliary',side_effect=lambda data,held,dimension=None:list(data)),patch.object(m,'ALPHAS',(1.,)):
   with self.assertRaisesRegex(audit.LineageError,'RELATED_AUXILIARY_HELD_TUPLE_IN_TRAINING'):audit.audited_freeze(m,rows,aux,analysis_source_root=SOURCE,created_utc='fixed')
  self.assertIs(m.filter_auxiliary,original_filter)
 def test_static_prediction_boundary_denies_realized_target_access(self):
  rows=[row(i) for i in range(6)];model=m.fit_operators(rows,1.);recorder=audit.Recorder(m,rows,[])
  with patch.object(m,'operator_summary',side_effect=lambda fitted,r:r['targets']['query_collect_ns']):
   with self.assertRaises(KeyError),recorder.installed():m.operator_summary(model,rows[0])
 def test_unknown_feature_and_duplicate_cells_refused(self):
  rows=[row(i)for i in range(6)]
  with self.assertRaisesRegex(audit.LineageError,'UNIQUE_DISJOINT'):audit.Recorder(m,rows+[rows[0]],[])
  recorder=audit.Recorder(m,rows,[])
  with self.assertRaisesRegex(audit.LineageError,'POSTEXECUTION_OR_UNDECLARED'),recorder.installed():m.ridge_fit(rows,['actual_join_ns'],'handler_ns',1.)
 def test_real_C_diagnostics_outer_dimensions_equal_and_related_aux_guarded(self):
  rows=[row(i) for i in range(15)];aux=[row(i,True) for i in range(15)];original=m.stress_diagnostics
  with patch.object(m,'ALPHAS',(1.,)):
   expected=original(rows,'C',aux);recorder=audit.Recorder(m,rows,aux)
   with recorder.installed():actual=m.stress_diagnostics(rows,'C',aux)
  self.assertEqual(actual,expected);self.assertIs(m.stress_diagnostics,original);events=[e for e in recorder.events if e['kind']=='diagnostic_outer'];self.assertEqual({e['dimension']for e in events},{'query','scale_factor','memory_mb'});self.assertEqual(len(events),8)
  for event in events:self.assertTrue(set(event['training_cell_ids']).isdisjoint(event['held_cell_ids']))
  source_filter=m.filter_auxiliary
  with patch.object(m,'filter_auxiliary',side_effect=lambda a,h,dimension=None:source_filter(a,h,dimension) if dimension is None else list(a)),patch.object(m,'ALPHAS',(1.,)):
   recorder=audit.Recorder(m,rows,aux)
   with self.assertRaisesRegex(audit.LineageError,'DIAGNOSTIC_RELATED_AUXILIARY'),recorder.installed():m.stress_diagnostics(rows,'C',aux)
  self.assertIs(m.stress_diagnostics,original)
if __name__=='__main__':unittest.main()
