import ast,types,unittest
from pathlib import Path
H=Path(__file__).resolve().parent
def function(path,name,env):
 tree=ast.parse((H/'candidate'/path).read_text());node=next(n for n in tree.body if isinstance(n,ast.FunctionDef)and n.name==name);exec(compile(ast.Module(body=[node],type_ignores=[]),path,'exec'),env);return env[name]
class SelectionTests(unittest.TestCase):
 def setUp(self):
  def need(ok,msg):
   if not ok:raise ValueError(msg)
  self.choose=function('python/model_production_adapter/runtime/core.py','choose',{'f':types.SimpleNamespace(need=need),'ORDER':('A','B','C','C_W','C_R')})
  self.results={'A':{'mape_percent':10,'complexity':5},'B':{'mape_percent':9.5,'complexity':8},'C':{'mape_percent':0,'complexity':1},'C_W':{'mape_percent':9,'complexity':10},'C_R':{'mape_percent':8.9,'complexity':11}}
 def test_legacy_best_cannot_win_primary_and_does_not_set_threshold(self):
  self.assertEqual(self.choose(self.results),'B');self.assertIn('C',self.results)
 def test_legacy_best_cannot_win_secondary(self):self.assertEqual(self.choose(self.results,True),'C_R')
 def test_weighted_family_eligible_and_ties_deterministic(self):
  r={k:{'mape_percent':1,'complexity':2}for k in ('C_W','C_R')};self.assertEqual(self.choose(r),'C_W');self.assertEqual(self.choose(r,True),'C_W')
 def test_only_unweighted_comparison_refuses(self):
  with self.assertRaisesRegex(ValueError,'NO_EQUAL_CELL'):self.choose({'C':self.results['C']})
 def test_direct_schema3_primary_excludes_c(self):
  choose=function('python/models.py','select_primary_candidate',{'Unavailable':ValueError});self.assertEqual(choose(self.results),'A')
  with self.assertRaises(ValueError):choose({'C':self.results['C']})
 def test_direct_schema3_secondary_filter_and_comparison_preservation(self):
  tree=ast.parse((H/'candidate/python/models.py').read_text());freeze=next(n for n in tree.body if isinstance(n,ast.FunctionDef)and n.name=='freeze');statement=next(n for n in freeze.body if isinstance(n,ast.Assign)and any(isinstance(t,ast.Name)and t.id=='secondary'for t in n.targets));env={'secondary_candidates':{k:{}for k in ('A','B','C')},'secondary_results':{k:{'query_mape_percent':v['mape_percent'],'complexity':v['complexity']}for k,v in self.results.items()}};exec(compile(ast.Module(body=[statement],type_ignores=[]),'secondary','exec'),env);self.assertEqual(env['secondary'],'B');self.assertIn('C',env['secondary_candidates'])
if __name__=='__main__':unittest.main()
