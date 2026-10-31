"""Staged real caller functions; authority/capsule and SDK are explicit temp seams."""
import ast,contextlib,hashlib,importlib.util,json,sys,tempfile,types,unittest
from pathlib import Path
from unittest.mock import patch,Mock
H=Path(__file__).resolve().parent;R=H.parents[2];sys.path[:0]=[str(H/'candidate/python'),str(R/'python')]
import epoch_dynamic,epoch_static as split
s=importlib.util.spec_from_file_location('old_split_cases',R/'evidence/qualification/epoch-static-dynamic-split-candidate-v1/test_split.py');old=importlib.util.module_from_spec(s);s.loader.exec_module(old)
class SplitSuccessor(old.Split):
 @contextlib.contextmanager
 def prepared(self,r):
  a,c,o,i,rs,legacy,full,ctx,pr,module=self.fixture(r);manifest=dict(ctx.manifest,generation=i['generation']);manifest_raw=split.encoded(manifest);manifest_ref={'path':'snapshot/epoch.json','bytes':len(manifest_raw),'sha256':hashlib.sha256(manifest_raw).hexdigest()};a.static[manifest_ref['path']]=manifest_raw;mapping=[{'original':ref,'snapshot':ref}for ref in [*ctx.manifest.values(),manifest_ref]];a.static['python/calibration_epoch_runtime_binding.json']=split.encoded({'reference_map':mapping,'original_epoch_manifest_ref':manifest_ref});a.static['python/calibration_epoch_binding.json']=split.encoded({'previous_generation_index_ref':pr});loader=Mock(side_effect=full);initial=[loader()]
  def consume():
   if not initial:raise ValueError('INITIAL_EPOCH_ALREADY_CONSUMED')
   return initial.pop()
  a.consume_initial_epoch=consume;a.assert_capsule_entry=lambda module,entry:a.calls.append(('FIXTURE_CAPSULE_ENTRY_ONLY',module,entry));a.begin_projection=Mock()
  with patch.dict(sys.modules,{'frozen_operation_authority':module}):
   handle=split.prepare_epoch_static(r,a);self.assertEqual(loader.call_count,1);self.assertFalse(initial);yield a,handle,c,o,i,rs,legacy,loader

def function(path,name,env):
 tree=ast.parse(path.read_text());node=next(x for x in tree.body if isinstance(x,ast.FunctionDef)and x.name==name);exec(compile(ast.Module(body=[node],type_ignores=[]),str(path),'exec'),env);return env[name]
class CallerWiring(unittest.TestCase):
 def test_unchanged_native_functions_payload_and_all_staticlegacy_guards_retained(self):
  base=R/'evidence/qualification/granular-complete-controller-model-successor-v5/candidate/python'
  for filename,allowed in [('controller.py',{'run_block','execute_attempt'}),('calibration_epoch_admission.py',{'admit_dispatch'})]:
   def funcs(p):return {x.name:ast.dump(x,include_attributes=False)for x in ast.parse(p.read_text()).body if isinstance(x,(ast.FunctionDef,ast.ClassDef))}
   a,b=funcs(base/filename),funcs(H/'candidate/python'/filename);self.assertEqual(set(a),set(b))
   for name in a:
    if name not in allowed:self.assertEqual(a[name],b[name],name)
  self.assertEqual(funcs(base/'controller.py')['build_request'],funcs(H/'candidate/python/controller.py')['build_request'])
 def test_actual_admit_function_legacy_and_optin_dynamic_guards_budget(self):
  with tempfile.TemporaryDirectory()as t:
   r=Path(t).resolve();(r/'evidence/orders').mkdir(parents=True);(r/'evidence/orders/calibration.json').write_text('[]');calls=[];cell={'cell_id':'cell','memory_mb':3072};dep={'memory_mb':3072,'version':'1'};view=types.SimpleNamespace(carried={},states={'cell':types.SimpleNamespace(can_dispatch=lambda:True)},deployment_index={'functions':[dep]});env={'Path':Path,'json':json,'need':split.need,'load_admitted_epoch':lambda *a:calls.append('FULL_LEGACY')or view};fn=function(H/'candidate/python/calibration_epoch_admission.py','admit_dispatch',env);actor=types.SimpleNamespace(assert_capsule_entry=lambda *x:calls.append('FIXTURE_CAPSULE_ENTRY'),begin_projection=lambda:calls.append('FRESH_BOUNDED_ADMISSION'),load_static=lambda h:split.encoded({'config':{}}));fakecontroller=types.SimpleNamespace(read_records=lambda p:[],ledger_path=lambda *x:r/'ledger',assert_dispatch_budget=lambda *x:calls.append('FRESH_BUDGET')or{'remaining':1},build_artifact_path=lambda *x:r/'artifact',resolve_controller_generation=lambda *a,**k:('gen',None));fakedeploy=types.SimpleNamespace(resolve_generation=None,load_generation_index=lambda *x:{'functions':[dep]});fakesplit=types.SimpleNamespace(authority=lambda *x:actor,project_epoch_records=lambda *x:calls.append('FRESH_DYNAMIC')or view)
   with patch.dict(sys.modules,{'controller':fakecontroller,'deployment_generation':fakedeploy,'epoch_static':fakesplit}):
    fn(r,{},cell,dep);self.assertEqual(calls,['FULL_LEGACY','FRESH_BUDGET']);calls.clear();fn(r,{},cell,dep,operation_authority=actor,epoch_static_handle=object());self.assertEqual(calls,['FIXTURE_CAPSULE_ENTRY','FRESH_BOUNDED_ADMISSION','FRESH_DYNAMIC','FRESH_BUDGET']);calls.clear()
    with self.assertRaisesRegex(ValueError,'DEPLOYMENT'):fn(r,{},cell,dict(dep,version='2'),operation_authority=actor,epoch_static_handle=object())
    self.assertNotIn('FRESH_BUDGET',calls);view.carried={'cell':{}}
    with self.assertRaisesRegex(ValueError,'CARRIED'):fn(r,{},cell,dep,operation_authority=actor,epoch_static_handle=object())
 def test_dispatch_order_and_worker_payload_unchanged_under_optin(self):
  payloads=[]
  for enabled in (False,True):
   with tempfile.TemporaryDirectory()as t:
    r=Path(t).resolve();events=[];locked=[False];authority=object();handle=object()
    @contextlib.contextmanager
    def budgetlock(*a):locked[0]=True;events.append('LOCK');yield;locked[0]=False
    class Timer:
     def __init__(self,base,aid):self.directory=base/'timings'
     @contextlib.contextmanager
     def activate(self):yield
     @contextlib.contextmanager
     def measure(self,*a):yield
    class Client:
     def invoke(self,**kw):events.append('SDK_FIXTURE_NO_NETWORK');payloads.append(kw['Payload']);raise RuntimeError('NO_SDK_FIXTURE')
    state=types.SimpleNamespace(eligible_attempt_ids=None,pending=set(),consume=lambda d:events.append('STATE_CONSUME'))
    def admit(*args,**kw):
     self.assertTrue(locked[0]);events.append('ADMIT_OPT'if kw else'ADMIT_LEGACY')
     if enabled:self.assertIs(kw['operation_authority'],authority);self.assertIs(kw['epoch_static_handle'],handle)
    actor=types.SimpleNamespace(assert_capsule_entry=lambda *x:events.append('FIXTURE_CAPSULE_ENTRY'))
    env={'Path':Path,'json':json,'uuid':types.SimpleNamespace(uuid4=lambda:'attempt'),'time':types.SimpleNamespace(time_ns=lambda:1,monotonic_ns=lambda:2),'shutil':types.SimpleNamespace(disk_usage=lambda p:types.SimpleNamespace(free=100*1024**3)),'ControllerTimings':Timer,'timed_call':lambda name,fn,*args,**kw:fn(*args,**kw),'build_request':lambda *x:{'trace_enabled':False,'unchanged_worker_value':'same'},'atomic_create_json':lambda *x:None,'digest':lambda p:'a'*64,'ledger_path':lambda *x:r/'ledger','shared_budget_lock':budgetlock,'calibration_epoch_requested':lambda *x:True,'assert_dispatch_budget':lambda *x:events.append('BUDGET'),'append_jsonl':lambda *x:events.append('DISPATCH_FSYNC')};fn=function(H/'candidate/python/controller.py','execute_attempt',env)
    with patch.dict(sys.modules,{'remote_archive':types.SimpleNamespace(enforce_cache=lambda *x:None),'calibration_epoch_admission':types.SimpleNamespace(admit_dispatch=admit),'epoch_static':types.SimpleNamespace(authority=lambda *x:actor)}),self.assertRaisesRegex(RuntimeError,'NO_SDK_FIXTURE'):
     fn(r,{},'calibration',{'cell_id':'cell'},state,Client(),None,{'function_name':'name','version':'1','package_sha256':'b'*64},**({'operation_authority':authority,'epoch_static_handle':handle}if enabled else{}))
    self.assertLess(events.index('BUDGET'),events.index('DISPATCH_FSYNC'));self.assertLess(events.index('DISPATCH_FSYNC'),events.index('SDK_FIXTURE_NO_NETWORK'));self.assertLess(events.index('STATE_CONSUME'),events.index('SDK_FIXTURE_NO_NETWORK'))
  self.assertEqual(payloads[0],payloads[1]);self.assertNotIn(b'authority',payloads[1])
