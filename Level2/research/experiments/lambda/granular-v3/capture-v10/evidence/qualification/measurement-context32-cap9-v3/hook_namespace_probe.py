"""Fresh real campaign runpy namespace, synthetic verifier body and action boundary."""
import sys
sys.dont_write_bytecode=True
import contextlib,importlib.abc,json,runpy,tempfile,types
from pathlib import Path
from unittest.mock import patch
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[2];sys.path[:0]=[str(HERE),str(ROOT/'python')]
class NoAWS(importlib.abc.MetaPathFinder):
 def find_spec(self,fullname,path=None,target=None):
  if fullname.split('.')[0] in ('boto3','botocore'):raise AssertionError('SDK_IMPORT_FORBIDDEN')
sys.meta_path.insert(0,NoAWS())
import archive,campaign,controller,cap_policy,source_hook
before=[m.verify_sources for m in [archive,campaign,controller]];original_run=runpy.run_path;calls=[];loaded=[];events=[];fail='--fail-main'in sys.argv;oldargv=sys.argv[:]
def load(path,init_globals=None,run_name=None):
 value=original_run(path,init_globals=init_globals,run_name=run_name)
 if run_name=='measurement_cap_policy_loaded':
  g=value['main'].__globals__;loaded.append(g);g['telemetry_resource_contract']=lambda *a:None;g['campaign_lock']=lambda *a:contextlib.nullcontext()
  def dispatch(args,root,config,directory):
   assert g['verify_sources'] is archive.verify_sources is campaign.verify_sources is controller.verify_sources
   assert g['verify_sources'](root)=='SYNTHETIC_VERIFIED';assert config['blocks']['calibration']['approved_cell_caps']==cap_policy.OVERRIDES
   if fail:raise RuntimeError('SYNTHETIC_MAIN_FAILURE')
   return {'state':'PARTIAL'}
  g['dispatch']=dispatch;g['run_action']=lambda *a,**k:{'action_id':'synthetic','status':'SUCCEEDED','result':a[3](ROOT/'synthetic-no-write')}
 return value
runpy.run_path=load
try:
 with patch.object(source_hook.source_dedup_verifier,'build_verifier',return_value=lambda root:calls.append(root) or 'SYNTHETIC_VERIFIED'):
  sys.argv=[str(ROOT/'python/campaign.py'),'--root',str(ROOT),'calibration','--limit','32']
  try:
   if '--transport' in oldargv:
    # Exception-only stand-ins permit helper imports; no SDK session/client exists.
    botocore=types.ModuleType('botocore');botocore.__path__=[];exceptions=types.ModuleType('botocore.exceptions')
    for name in ['ReadTimeoutError','ConnectTimeoutError','ConnectionClosedError','ResponseStreamingError','EndpointConnectionError']:setattr(exceptions,name,type(name,(Exception,),{}))
    sys.modules['botocore']=botocore;sys.modules['botocore.exceptions']=exceptions
    import transport_entrypoint,postresponse_scope,actions
    def outer_action(root,operation,argv,execute,**kw):
     assert operation=='run-local-entrypoint-with-postresponse-fullget-retries'
     assert HERE/'source_hook.py' in kw['inputs'] and HERE/'source_dedup_verifier.py' in kw['inputs']
     return {'status':'SUCCEEDED','result':execute(ROOT/'synthetic-no-write')}
    with tempfile.TemporaryDirectory(dir=HERE) as td,patch.object(postresponse_scope,'_installed_original',lambda *a:contextlib.nullcontext()),patch.object(actions,'run_action',side_effect=outer_action):
     transport_entrypoint._run_target(ROOT/'python/campaign.py',['--root',str(ROOT),'calibration','--limit','32'],Path(td)/'dns-events.jsonl',ROOT)
   else:
    with cap_policy.installed_policy(ROOT,campaign,controller,events.append):runpy.run_path(str(ROOT/'python/campaign.py'),run_name='__main__')
  except RuntimeError as e:assert fail and str(e)=='SYNTHETIC_MAIN_FAILURE'
  else:assert not fail
 assert len(calls)==len(loaded)==1 and [m.verify_sources for m in [archive,campaign,controller]]==before
 assert runpy.run_path is load and source_hook._OWNED is None
 if '--transport' not in oldargv:assert any(e.get('adapter')==source_hook.reference() for e in events)
finally:runpy.run_path=original_run;sys.argv[:]=oldargv
print(json.dumps({'status':'REAL_CHILD_RUNPY_ALIAS_RESTORED','sdk_calls':0,'main_calls':1,'synthetic_verifier_calls':len(calls),'exception':fail}))
