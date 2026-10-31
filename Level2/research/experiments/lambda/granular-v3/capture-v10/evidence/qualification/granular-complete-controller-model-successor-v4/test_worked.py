"""Synthetic frozen coefficients only; no fit, real discovery or heldout data."""
import ast,copy,hashlib,importlib.util,json,math,unittest,sys
from pathlib import Path
from unittest.mock import patch
H=Path(__file__).resolve().parent;ROOT=H.parents[2];C=H/'candidate/python/model_production_adapter/runtime'
def module(name,path):
 s=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
sys.path.insert(0,str(ROOT/'python/model_production_adapter/runtime/legacy'));sys.path.insert(0,str(ROOT/'python'))
m=module('worked_candidate',C/'schema4.py');old=module('worked_legacy',ROOT/'python/model_production_adapter/runtime/legacy/legacy_science.py')
def stage(intercept,coef=0.4):return {'features':['input_bytes','memory_mb'],'mean':[1.,1000.],'std':[2.,500.],'coefficients':[coef,-0.2],'intercept':intercept,'target_transform':'log1p_ns'}
def rich(variant,offset):return {'candidate':variant,'stages':{'fetch_ns':stage(offset),'verify_ns':stage(-2.,0.)},'operators':{},'weighted_query_wall':{'preprocessor':{'features':['predicted_sum_work_ns','predicted_path_work_ns','memory_mb'],'log1p':['predicted_sum_work_ns','predicted_path_work_ns'],'nullable':['predicted_path_work_ns'],'imputation':[0.,1.5,0.],'mean':[1.,0.5,1000.],'std':[2.,2.,500.]},'coefficients':[0.7,-0.1,0.25],'intercept':offset+1.}}
class Store:
 def lookup(self,row):return {'nodes':[]}
def recompute_legacy(s,features):
 xs=[math.log1p(features[n])if n.endswith(('bytes','rows','_work_ns'))else float(features[n])for n in s['features']];z=[(x-a)/b for x,a,b in zip(xs,s['mean'],s['std'])];score=s['intercept']+sum(v*c for v,c in zip(z,s['coefficients']));return max(0.,math.expm1(min(700.,max(-20.,score))))
def recompute_wall(model,features):
 p=model['preprocessor'];z=[]
 for i,n in enumerate(p['features']):
  x=features[n];x=(math.log1p(x)if n in p['log1p']else float(x))if x is not None else p['imputation'][i];z.append((x-p['mean'][i])/p['std'][i])
 score=model['intercept']+sum(x*b for x,b in zip(z,model['coefficients']));return max(0.,math.expm1(min(700.,max(-20.,score))))
class Worked(unittest.TestCase):
 def fixture(self):
  models={'handler_ns':rich('C_W',3.),'query_collect_ns':rich('C_R',5.)};bundle={'objectives':{objective:{'selected':v['candidate'],'models':{v['candidate']:v}}for objective,v in models.items()}};row={'cell_id':'SYNTHETIC','features':{'input_bytes':99.,'memory_mb':1769.},'memory_mb':1769,'target_partitions':1};summary={'predicted_sum_work_ns':80.,'predicted_path_work_ns':None,'memory_mb':1769.};return models,bundle,row,summary
 def test_disjoint_sum_and_separate_objectives_recomputed_independently(self):
  models,bundle,row,summary=self.fixture();before=copy.deepcopy(bundle)
  with patch.object(m,'validate',return_value=Store()),patch.object(m.c,'summary',return_value=summary):result=m.explanation(bundle,row,old)
  self.assertEqual(bundle,before)
  for objective,model in models.items():
   expected={name:recompute_legacy(s,row['features'])for name,s in model['stages'].items()};expected['query_collect_ns']=recompute_wall(model['weighted_query_wall'],summary);out=result[objective]
   for name,v in expected.items():self.assertAlmostEqual(out['stages'][name]['predicted_ns'],v,places=10)
   self.assertEqual(out['predicted_handler_ns'],sum(out['handler_sum_terms_ns'].values()));self.assertAlmostEqual(out['predicted_handler_ns'],sum(expected.values()),places=10);self.assertEqual(out['objective_prediction_ns'],out['predicted_handler_ns']if objective=='handler_ns'else out['query_prediction_ns']);self.assertEqual(out['output_unit'],'ns')
   self.assertEqual(out['stages']['query_collect_ns']['features'][1]['raw'],None);self.assertTrue(out['stages']['query_collect_ns']['features'][1]['imputed']);self.assertEqual(out['stages']['query_collect_ns']['features'][1]['transformed'],1.5)
  self.assertNotEqual(result['handler_ns']['query_prediction_ns'],result['query_collect_ns']['query_prediction_ns'])
 def test_full_terms_and_clamps(self):
  models,bundle,row,summary=self.fixture();ridge=models['handler_ns']['weighted_query_wall']
  for score in (-100.,1000.):
   r=copy.deepcopy(ridge);r['coefficients']=[0.,0.,0.];r['intercept']=score;out=m.rich_ridge_arithmetic(r,summary);self.assertEqual(out['log_duration_score'],score);self.assertTrue(out['score_clip_applied']);self.assertEqual(out['clipped_score'],max(-20,min(700,score)));self.assertEqual(out['predicted_ns'],max(0,math.expm1(out['clipped_score'])));self.assertEqual(out['nonnegative_clamp_applied'],score<0)
  out=m.rich_ridge_arithmetic(ridge,summary)
  for term in out['features']:self.assertEqual(term['weighted_term'],term['standardized']*term['coefficient']);self.assertAlmostEqual(term['standardized'],(term['transformed']-term['training_mean'])/term['training_std'])
 def test_legacy_candidates_delegate_unchanged(self):
  for variant in ('A','B','C'):
   model={'candidate':variant};bundle={'objectives':{'handler_ns':{'selected':variant,'models':{variant:model}}}};row={'cell_id':'SYNTHETIC','features':{},'nodes':[]}
   with patch.object(m,'validate',return_value=Store()),patch.object(m,'predict',return_value={}),patch.object(old,'explain_prediction',return_value={'sentinel':variant}) as explain:
    self.assertEqual(m.explanation(bundle,row,old),{'handler_ns':{'sentinel':variant}});self.assertEqual(explain.call_args.args[0],model)
 def test_no_fit_or_prediction_code_change(self):
  baseline=ast.parse((ROOT/'python/model_production_adapter/runtime/schema4.py').read_text());candidate=ast.parse((C/'schema4.py').read_text());a={n.name:ast.dump(n)for n in baseline.body if isinstance(n,ast.FunctionDef)};b={n.name:ast.dump(n)for n in candidate.body if isinstance(n,ast.FunctionDef)}
  self.assertEqual(set(b)-set(a),{'rich_ridge_arithmetic','validate_dimension_holdouts'})
  for name in a:
   if name not in ('explanation','validate'):self.assertEqual(a[name],b[name],name)
if __name__=='__main__':unittest.main()
