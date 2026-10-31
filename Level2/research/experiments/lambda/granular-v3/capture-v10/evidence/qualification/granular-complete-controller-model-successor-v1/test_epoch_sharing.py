"""Finite synthetic pre-SDK control-flow tests, not a native admission proof."""
import ast,copy,hashlib,importlib.util,json,os,sys,tempfile,types,unittest
from pathlib import Path
from unittest.mock import patch
H=Path(__file__).resolve().parent;ROOT=H.parents[2];sys.path.insert(0,str(ROOT/'python'))
def load(name,path):
 s=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
before=load('sharing_before',H/'before/python/controller.py');after=load('sharing_after',H/'candidate/python/controller.py')
def prefix(module,env):
 node=next(n for n in ast.parse(Path(module.__file__).read_text()).body if isinstance(n,ast.FunctionDef)and n.name=='run_block')
 boundary=next(i for i,n in enumerate(node.body)if isinstance(n,ast.Assign)and isinstance(n.value,ast.Call)and isinstance(n.value.func,ast.Name)and n.value.func.id=='session_clients')
 node.body=node.body[:boundary]+[ast.parse("return {'cohort':cohort,'states':states,'epoch':epoch}").body[0]]
 tree=ast.fix_missing_locations(ast.Module(body=[node],type_ignores=[]));scope=dict(module.__dict__);scope.update(env)
 scope['deployment_generation_cohort']=types.FunctionType(module.deployment_generation_cohort.__code__,scope,argdefs=module.deployment_generation_cohort.__defaults__)
 exec(compile(tree,'EXACT_NATIVE_RUN_BLOCK_PREFIX_WITH_PRE_SDK_RETURN','exec'),scope);return scope['run_block']
class Sharing(unittest.TestCase):
 def fixture(self,root,module):
  files={}
  for name in ('source','binding','runtime','package','ledger'):
   p=root/(name+'.bytes');p.write_bytes(('synthetic-'+name).encode());files[p]=hashlib.sha256(p.read_bytes()).hexdigest()
  order=[{'cell_id':'cell-'+str(i)}for i in range(48)];path=root/'evidence/orders/calibration.json';path.parent.mkdir(parents=True);path.write_text(json.dumps(order))
  records=[]
  for i in range(206):
   records.extend([{'record_type':'DISPATCH','attempt_id':str(i),'cell_id':order[i%48]['cell_id']},{'record_type':'OUTCOME','attempt_id':str(i),'cell_id':order[i%48]['cell_id'],'qualification':{},'observation':{}}])
  cfg={'blocks':{'calibration':{'conditioning':2,'retained':3,'cap':8}}};generation=types.SimpleNamespace(source_freeze_sha256='a'*64);counts={'source':0,'generation_full':0,'epoch_full':0,'sdk':0}
  def full():
   for p,expected in files.items():
    cursor=p
    while cursor!=root.parent:
     if cursor.is_symlink():raise ValueError('FINITE_VALIDATOR_SYMLINK')
     cursor=cursor.parent
    if hashlib.sha256(p.read_bytes()).hexdigest()!=expected:raise ValueError('FINITE_VALIDATOR_BYTES_CHANGED')
  def source(r):counts['source']+=1;full()
  def resolve(*a,**kw):counts['generation_full']+=1;full();return generation,None
  view=types.SimpleNamespace(runtime_identity={'source':'runtime'},current_ids={'205'},charged={str(i)for i in range(206)},manifest_sha256='b'*64,states={row['cell_id']:module.CellState(cfg['blocks']['calibration'],[v for v in records if v['cell_id']==row['cell_id']],{'205'},row['cell_id'])for row in order},carried={row['cell_id']for row in order[:37]})
  view.scientific_attempt_ids=lambda:set(str(i)for i in range(111))|{'205'}
  def epoch(*a):counts['epoch_full']+=1;full();return view
  def sdk(*a):counts['sdk']+=1;raise AssertionError('SDK_FORBIDDEN')
  env=dict(verify_sources=source,read_records=lambda p:copy.deepcopy(records),build_artifact_path=lambda *a:root/'package.bytes',platform_capture_mode=lambda cfg:'cloudwatch_only',resolve_controller_generation=resolve,calibration_epoch_view=epoch,unexpected_recorder_failure=lambda *a:None,terminal_failure_requires_review=lambda *a:False,is_partial_audit_incomplete_outcome=lambda *a:False,session_clients=sdk)
  return cfg,env,view,counts,files,full
 def run_prefix(self,module,root,cfg,env):
  import deployment_generation
  with patch.object(deployment_generation,'load_generation_index',return_value={'functions':[]}):return prefix(module,env)(root,cfg,'calibration')
 def test_exact_same_cohort_states_charges_48cells_37carried_newsuffix_and_count(self):
  with tempfile.TemporaryDirectory()as t:
   root=Path(t).resolve();cfg,env,view,count,files,_=self.fixture(root,before);old=self.run_prefix(before,root,cfg,env);self.assertEqual(count['epoch_full'],2)
   count.update(epoch_full=0,generation_full=0);new=self.run_prefix(after,root,cfg,env)
   self.assertEqual(old,new);self.assertEqual(count['epoch_full'],1);self.assertEqual(count['generation_full'],1);self.assertEqual(count['sdk'],0);self.assertIs(new['states'],view.states);self.assertEqual(len(view.states),48);self.assertEqual(len(view.carried),37);self.assertEqual(len(view.charged),206);self.assertIn('205',new['cohort']['current_attempt_ids'])
 def test_default_cohort_call_still_validates_each_time(self):
  with tempfile.TemporaryDirectory()as t:
   root=Path(t).resolve();cfg,env,view,count,files,_=self.fixture(root,after)
   with patch.object(after,'calibration_epoch_view',side_effect=env['calibration_epoch_view']):
    a=after.deployment_generation_cohort(root,cfg,'calibration',[],[]);b=after.deployment_generation_cohort(root,cfg,'calibration',[],[])
   self.assertEqual(a,b);self.assertEqual(count['epoch_full'],2)
 def test_mutation_after_generation_before_epoch_refused_for_all_finite_inputs(self):
  for name in ('source','binding','runtime','package','ledger'):
   with self.subTest(name=name),tempfile.TemporaryDirectory()as t:
    root=Path(t).resolve();cfg,env,view,count,files,_=self.fixture(root,after);resolve=env['resolve_controller_generation'];p=root/(name+'.bytes')
    def mutated(*a,**kw):
     result=resolve(*a,**kw);stamp=p.stat();raw=p.read_bytes();p.write_bytes(bytes([raw[0]^1])+raw[1:]);os.utime(p,ns=(stamp.st_atime_ns,stamp.st_mtime_ns));return result
    env['resolve_controller_generation']=mutated
    with self.assertRaisesRegex(ValueError,'BYTES_CHANGED'):self.run_prefix(after,root,cfg,env)
    self.assertEqual(count['sdk'],0)
 def test_new_operation_does_fresh_fullcheck_and_symlink_refuses(self):
  with tempfile.TemporaryDirectory()as t:
   root=Path(t).resolve();cfg,env,view,count,files,_=self.fixture(root,after);self.run_prefix(after,root,cfg,env);self.run_prefix(after,root,cfg,env);self.assertEqual(count['epoch_full'],2)
   p=root/'binding.bytes';p.rename(root/'saved');p.symlink_to(root/'saved')
   with self.assertRaisesRegex(ValueError,'SYMLINK'):self.run_prefix(after,root,cfg,env)
 def test_pending_and_current_fatal_guards_remain(self):
  with tempfile.TemporaryDirectory()as t:
   root=Path(t).resolve();cfg,env,view,count,files,_=self.fixture(root,after)
   records=env['read_records'](None);records.append({'record_type':'DISPATCH','attempt_id':'pending','cell_id':'cell-0'});env['read_records']=lambda p:records
   with self.assertRaisesRegex(RuntimeError,'UNRESOLVED_INVOCATION'):self.run_prefix(after,root,cfg,env)
  with tempfile.TemporaryDirectory()as t:
   root=Path(t).resolve();cfg,env,view,count,files,_=self.fixture(root,after);env['terminal_failure_requires_review']=lambda obs:True
   with self.assertRaisesRegex(RuntimeError,'IDENTITY_OR_CORRECTNESS_FAILURE'):self.run_prefix(after,root,cfg,env)
 def test_projection_is_pure_and_recorder_failure_still_stops(self):
  with tempfile.TemporaryDirectory()as t:
   root=Path(t).resolve();cfg,env,view,count,files,_=self.fixture(root,after)
   with patch('builtins.open',side_effect=AssertionError('PROJECTION_IO_FORBIDDEN')),patch('os.open',side_effect=AssertionError('PROJECTION_IO_FORBIDDEN')):
    projected=after._cohort_from_validated_calibration_epoch(view)
   self.assertEqual(projected['scientific_attempt_ids'],view.scientific_attempt_ids())
   env['unexpected_recorder_failure']=lambda block,record:{'failure':'synthetic_recorder_loss'}
   result=self.run_prefix(after,root,cfg,env);self.assertEqual(result['state'],'PAUSED_RECORDER_FAILURE');self.assertEqual(count['sdk'],0)
 def test_remainder_dispatch_stop_caps_and_runtime_resolver_unchanged(self):
  def nodes(module):return {n.name:n for n in ast.parse(Path(module.__file__).read_text()).body if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef,ast.ClassDef))}
  old,new=nodes(before),nodes(after)
  for name in old:
   if name not in ('run_block','deployment_generation_cohort','build_request'):self.assertEqual(ast.dump(old[name]),ast.dump(new[name]),name)
  def after_boundary(node):
   i=next(i for i,n in enumerate(node.body)if isinstance(n,ast.Assign)and isinstance(n.value,ast.Call)and isinstance(n.value.func,ast.Name)and n.value.func.id=='session_clients');return [ast.dump(n)for n in node.body[i:]]
  self.assertEqual(after_boundary(old['run_block']),after_boundary(new['run_block']))
  helper=new['_cohort_from_validated_calibration_epoch'];self.assertEqual(len(helper.body),2);self.assertIsInstance(helper.body[-1],ast.Return)
if __name__=='__main__':unittest.main()
