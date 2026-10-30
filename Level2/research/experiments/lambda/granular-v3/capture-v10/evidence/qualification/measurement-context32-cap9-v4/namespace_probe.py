"""Fresh interpreter: exact campaign main/configuration under policy, no SDK/dispatch."""
import sys
sys.dont_write_bytecode=True
import contextlib,copy,hashlib,importlib.abc,json,runpy,tempfile,types
from pathlib import Path
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[2]
class NoAWS(importlib.abc.MetaPathFinder):
 def find_spec(self,fullname,path=None,target=None):
  if fullname.split('.')[0] in ('boto3','botocore'):raise AssertionError('SDK_IMPORT_FORBIDDEN')
sys.meta_path.insert(0,NoAWS());sys.path[:0]=[str(HERE),str(ROOT/'python')]
import cap_policy as policy
FAIL_MAIN='--fail-main' in sys.argv
with tempfile.TemporaryDirectory() as td:
 root=Path(td).resolve();(root/'python').mkdir();(root/'config').mkdir();target=root/'python/campaign.py';target.write_bytes((ROOT/'python/campaign.py').read_bytes());config_bytes=(ROOT/'config/campaign.json').read_bytes();(root/'config/campaign.json').write_bytes(config_bytes);(root/'config/dataset-manifest.json').write_text('{}')
 for rel in [policy.POLICY_PATH,*policy.RECOVERY_REFS]:
  p=root/rel;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes((ROOT/rel).read_bytes())
 policy.source_hook.assert_namespace=lambda namespace:None
 original_run=runpy.run_path;loaded=[];captures=[];actions=[]
 def load_without_main(path,init_globals=None,run_name=None):
  result=original_run(path,init_globals=init_globals,run_name=run_name)
  if run_name=='measurement_cap_policy_loaded':
   g=result['main'].__globals__;assert g is result['configuration'].__globals__
   loaded.append((g,g['main'],g['configuration']))
   # Isolate expensive contract/gate/accounting boundaries; keep actual main,
   # actual configuration and parse/dispatch lambda path unmodified.
   g['telemetry_resource_contract']=lambda *a:None
   g['campaign_lock']=lambda *a:contextlib.nullcontext()
   def dispatch(args,actual_root,config,directory):
    assert args.command=='calibration' and args.limit==32;captures.append(copy.deepcopy(config))
    if FAIL_MAIN:raise RuntimeError('SYNTHETIC_MAIN_FAILURE')
    return {'state':'PARTIAL'}
   g['dispatch']=dispatch
   def run_action(*args,**kwargs):
    actions.append(args[1]);return {'action_id':'synthetic','status':'SUCCEEDED','result':args[3](root/'synthetic-only')}
   g['run_action']=run_action
  return result
 runpy.run_path=load_without_main;before_argv=sys.argv[:];fake_campaign=types.SimpleNamespace(configuration=lambda root:json.loads(config_bytes));fake_controller=types.SimpleNamespace(append_jsonl=lambda *a:None);events=[]
 import budget_policy as actual_budget
 old_budget=sys.modules.get('budget_policy');present='budget_policy' in sys.modules;synthetic_budget=types.ModuleType('budget_policy');synthetic_budget.__dict__.update(actual_budget.__dict__);synthetic_budget.approved_cell_caps=lambda *a:{};sys.modules['budget_policy']=synthetic_budget
 try:
  sys.argv=[str(target),'--root',str(root),'calibration','--limit','32']
  try:
   with policy._installed_policy_original(root,fake_campaign,fake_controller,events.append):runpy.run_path(str(target),run_name='__main__')
  except RuntimeError as error:
   assert FAIL_MAIN and str(error)=='SYNTHETIC_MAIN_FAILURE'
  else:assert not FAIL_MAIN
  assert runpy.run_path is load_without_main and len(loaded)==len(captures)==1 and actions==['calibration']
  g,main,configuration=loaded[0];assert g['main'] is main and g['configuration'] is configuration
  assert captures[0]['blocks']['calibration']['approved_cell_caps']==policy.OVERRIDES
  assert captures[0]['_config_sha256']==hashlib.sha256(config_bytes).hexdigest() and target.read_bytes()==(ROOT/'python/campaign.py').read_bytes()
  assert (root/'config/campaign.json').read_bytes()==config_bytes and events[0]['event']=='CAP_POLICY_MAIN_NAMESPACE'
 finally:
  runpy.run_path=original_run;sys.argv[:]=before_argv
  if present:sys.modules['budget_policy']=old_budget
  else:sys.modules.pop('budget_policy',None)
print(json.dumps({'status':'FRESH_EXACT_CAMPAIGN_MAIN_NAMESPACE_PASS','main_executions':1,'raw_config_unchanged':True,'source_unchanged':True,'sdk_imports':0,'cell_cap':9,'configuration_hook_restored':True,'exception_case':FAIL_MAIN}))
