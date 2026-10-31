import ast,copy,hashlib,json,sys,unittest
from pathlib import Path
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
sys.path.insert(0,str(ROOT/'python'))
import controller as native

def extract(name,env):
 node=next(n for n in ast.parse((HERE/'candidate/controller.py').read_text()).body if getattr(n,'name',None)==name)
 exec(compile(ast.Module(body=[node],type_ignores=[]),'staged/controller.py','exec'),env)
 return env[name]

class Merge(unittest.TestCase):
 def test_main_five_requests_equal_actual_native(self):
  env=dict(native.__dict__); build=extract('build_request',env)
  config=json.loads((ROOT/'config/campaign.json').read_text()); config['_config_sha256']=native.digest(ROOT/'config/campaign.json')
  cells=json.loads((ROOT/'evidence/orders/readiness.json').read_text())
  for query in ('Q1','Q3','Q6','Q9','Q18'):
   cell=next(c for c in cells if c['query']==query and c['scale_factor']==1)
   self.assertEqual(build(ROOT,config,'readiness',cell,'synthetic-local-only'),native.build_request(ROOT,config,'readiness',cell,'synthetic-local-only'))
 def test_auxiliary_never_falls_back_before_files_or_attempt_creation(self):
  for name in ('build_request','execute_attempt'):
   f=extract(name,dict(native.__dict__))
   with self.assertRaisesRegex(ValueError,'AUXILIARY_ROLE_NOT_QUALIFIED'):
    if name=='build_request': f(Path('/nonexistent'),{},'auxiliary',{},'x')
    else:f(Path('/nonexistent'),{},'auxiliary',{},None,None,None,None)
 def test_main_cannot_receive_auxiliary_worker(self):
  f=extract('build_request',dict(native.__dict__))
  with self.assertRaisesRegex(ValueError,'AUXILIARY_ROLE_OUTSIDE'):
   f(Path('/nonexistent'),{},'discovery',{},'x',{'role':'output'})
 def test_epoch_admission_is_inside_lock_before_dispatch(self):
  s=(HERE/'candidate/controller.py').read_text();part=s[s.index('def execute_attempt'):s.index('def run_block')]
  self.assertLess(part.index('with shared_budget_lock'),part.index("timed_call('calibration_epoch_dispatch_admission'"))
  self.assertLess(part.index("timed_call('calibration_epoch_dispatch_admission'"),part.index("timed_call('dispatch_ledger_fsync'"))
  for token in ('states = epoch.states',"epoch.complete(cell['cell_id'])",'terminal_failure_requires_review','query_correct'):
   self.assertIn(token,s)
class Routing(unittest.TestCase):
 def test_all112_operator12_output_and_five_main_routes(self):
  import importlib.util
  spec=importlib.util.spec_from_file_location('staged_aux_roles',HERE/'candidate/auxiliary_roles.py');roles=importlib.util.module_from_spec(spec);spec.loader.exec_module(roles)
  w=json.loads((ROOT/'config/workloads.json').read_text())
  rows={m:{'memory_mb':m,'package_sha256':'separate-output'} for m in (1769,10240)}
  out={'functions':rows}; t={'functions':rows,'cells':{c['cell_id']:{'exact':c['cell_id']} for c in w['operator_cells']},'manifest':{'shared_worker_identity':{'package_sha256':'separate-output','source_freeze_sha256':'s','build_manifest_sha256':'b'}},'manifest_sha256':'t-manifest'}
  main={1769:{'package_sha256':'main'}}
  def strict_original(cell,workloads,main_by_memory,output):
   if cell.get('auxiliary_kind')=='output':
    self.assertIn(cell['cell_id'],{c['cell_id'] for c in workloads['output_cells']});self.assertIs(output,out)
    return {'role':'output','deployment':rows[cell['memory_mb']]}
   return {'role':'main','deployment':main_by_memory[cell['memory_mb']]}
  self.assertEqual(len(w['operator_cells']),112);self.assertEqual(len(w['output_cells']),12)
  for c in w['operator_cells']:
   selected=roles.select_auxiliary_role('auxiliary',c,w,main,out,t,strict_original)
   self.assertEqual(selected['role'],'auxiliary_t');self.assertEqual(selected['deployment']['package_sha256'],'separate-output')
  for original in w['output_cells']:
   c=dict(original,auxiliary_kind='output')
   selected=roles.select_auxiliary_role('auxiliary',c,w,main,out,t,strict_original);self.assertEqual(selected['role'],'output')
  for q in ('Q1','Q3','Q6','Q9','Q18'):
   selected=roles.select_auxiliary_role('discovery',{'query':q,'memory_mb':1769},w,main,out,t,strict_original);self.assertEqual(selected['role'],'main')
if __name__=='__main__': unittest.main()
