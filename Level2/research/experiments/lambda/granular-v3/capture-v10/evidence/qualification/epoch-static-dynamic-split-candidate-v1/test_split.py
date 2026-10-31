"""Real dynamic/native index logic; static admission and authority are explicit fixtures."""
import base64,contextlib,copy,hashlib,importlib.util,json,sys,tempfile,types,unittest
from pathlib import Path
from unittest.mock import patch
H=Path(__file__).resolve().parent;R=H.parents[2];sys.path[:0]=[str(H/'candidate/python'),str(R/'python')]
import epoch_dynamic as dynamic,epoch_static as split,controller,deployment_generation as dg,calibration_epoch_admission as admission,calibration_epoch_runtime as runtime
spec=importlib.util.spec_from_file_location('original_v5_dynamic',R/'evidence/qualification/calibration-epoch-controller-candidate-v5/epoch_candidate.py');original=importlib.util.module_from_spec(spec);spec.loader.exec_module(original)
class FixtureAuthority:
 """NOT production authority/capsule. Exact object registration seam only."""
 def __init__(self,root):self.root=root;self.static={};self.handles={};self.calls=[]
 def assert_operation(self,root,purpose):
  if root!=self.root or purpose!='calibration':raise ValueError('FIXTURE_SCOPE')
 def read_immutable(self,ref):
  self.calls.append(('immutable',ref['path']));raw=self.static[ref['path']]
  if ref.get('sha256')and hashlib.sha256(raw).hexdigest()!=ref['sha256']:raise ValueError('FIXTURE_IMMUTABLE_REF')
  return raw
 def read_dynamic(self,relative):
  self.calls.append(('dynamic',relative));p=Path(relative)
  if p.is_absolute()or '..'in p.parts:raise ValueError('FIXTURE_DYNAMIC_SCOPE')
  for q in [self.root/p,*(self.root/p).parents]:
   if q==self.root.parent:break
   if q.is_symlink():raise ValueError('FIXTURE_DYNAMIC_SYMLINK')
  return(self.root/p).read_bytes()
 def store_static(self,raw):token=object();self.handles[token]=bytes(raw);return token
 def load_static(self,token):return self.handles[token]
class Split(unittest.TestCase):
 def fixture(self,r):
  a=FixtureAuthority(r)
  def put(name,value):
   raw=value if isinstance(value,bytes)else split.encoded(value);p=r/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(raw);a.static[name]=raw;return dict(path=name,bytes=len(raw),sha256=hashlib.sha256(raw).hexdigest())
  config={'campaign_id':'SYNTHETIC_ONLY','platform_capture':{'mode':'telemetry_api'},'aws':{'account':'123456789012','region':'us-west-1'},'matrix':{'memory_mb':[1769,3072,6144,10240]},'blocks':{'calibration':{'cap':8,'cells':48,'conditioning':2,'retained':3,'seed':3103}}};cr=put('config/campaign.json',config);fr=put('snapshot/freeze.json',{'artifacts':[]});br=put('snapshot/build.json',{'source_freeze_sha256':fr['sha256'],'package_sha256':'c'*64,'telemetry_layer_sha256':'d'*64});identity=dict(source_freeze_sha256=fr['sha256'],build_manifest_sha256=br['sha256'],worker_package_sha256='c'*64,telemetry_layer_sha256='d'*64,function_prefix='harsh-synthetic-new');gen=split.generation_from_identity(r,identity);layerarn='arn:aws:lambda:us-west-1:123456789012:layer:harsh-synthetic-new-telemetry:1';functions=[]
  for memory in config['matrix']['memory_mb']:
   name=identity['function_prefix']+'-m'+str(memory);functions.append(dict(memory_mb=memory,function_name=name,version='1',source_freeze_sha256=fr['sha256'],build_manifest_sha256=br['sha256'],package_sha256='c'*64,telemetry_layer_sha256='d'*64,telemetry_layer_arn=layerarn,configuration={'FunctionName':name,'CodeSha256':base64.b64encode(bytes.fromhex('c'*64)).decode(),'Layers':[{'Arn':layerarn}]}))
  index=dict(schema_version=1,generation=identity,account=config['aws']['account'],functions=functions,telemetry_layer=dict(layer_name='harsh-synthetic-new-telemetry',source_freeze_sha256=fr['sha256'],build_manifest_sha256=br['sha256'],package_sha256='d'*64,version=1,arn=layerarn));put(str((gen.directory/'index.json').relative_to(r)),index);dg.validate_generation_index(index,gen,config)
  order=[dict(cell_id=f'{query}-sf{sf}-m{memory}-n1',query=query,scale_factor=sf,memory_mb=memory,target_partitions=1)for query in ('Q1','Q3','Q6','Q9')for sf in (1,2,5)for memory in config['matrix']['memory_mb']];put('evidence/orders/calibration.json',order);records=[dict(record_type='DISPATCH',block='calibration',cell_id=order[0]['cell_id'],attempt_id='historic',deployment_identity={'function_name':'old','version':'1','package_sha256':'e'*64}),dict(record_type='RESOLUTION',block='calibration',cell_id=order[0]['cell_id'],attempt_id='historic',qualification={'benchmark_eligible':False})];put('evidence/raw/calibration.jsonl',b''.join(split.encoded(x)for x in records));binding={'charged_attempt_ids':['historic'],'complete_cells':[{'cell_id':order[0]['cell_id'],'eligible_attempt_ids':[]}]};old={'generation':{'function_prefix':'old'}};pr=put('snapshot/old-index.json',old);native_raw=(R/split.ORIGINAL_NATIVE['path']).read_bytes();a.static[split.ORIGINAL_NATIVE['path']]=native_raw;native=original.native_subset(native_raw)
  def legacy(*args,**kw):return original.view_from_native_identity(binding,controller.read_records(r/'evidence/raw/calibration.jsonl'),dg.load_generation_index(gen,config),order,config['blocks']['calibration'],native,old_runtime=old,new_runtime=index,root=r,config_ref=cr,freeze_ref=fr,build_ref=br)
  def full(*args,**kw):v=legacy();v.runtime_identity=identity;v.manifest_sha256='f'*64;return v
  ctx=types.SimpleNamespace(manifest={'config_ref':cr,'source_freeze_ref':fr,'build_manifest_ref':br},mapped=lambda ref:ref)
  module=types.SimpleNamespace(require_activation=lambda token:a if token is a else (_ for _ in()).throw(ValueError('OPAQUE_REQUIRED')))
  return a,config,order,index,records,legacy,full,ctx,pr,module
 @contextlib.contextmanager
 def prepared(self,r):
  a,c,o,i,rs,legacy,full,ctx,pr,module=self.fixture(r)
  with patch.dict(sys.modules,{'frozen_operation_authority':module}),patch.object(admission,'load_admitted_epoch',side_effect=full)as loader,patch.object(admission,'policy',return_value={'previous_generation_index_ref':pr}),patch.object(runtime,'load_context',return_value=ctx):
   handle=split.prepare_epoch_static(r,a);self.assertEqual(loader.call_count,1);yield a,handle,c,o,i,rs,legacy,loader
 def append(self,r,c,o,i,rs,n=0,kind='conditioning',process='new',cell_index=1):
  cell=o[cell_index];aid='synth-'+str(n);request={'campaign_id':c['campaign_id'],'block':'calibration','attempt_id':aid,'cell_id':cell['cell_id'],'mode':'fetch_only','spec':{k:cell[k]for k in ('memory_mb','query','scale_factor','target_partitions')},'expected_identities':{'config':hashlib.sha256(split.encoded(c)).hexdigest(),'build':'c'*64,'telemetry':'d'*64}};path=r/f'evidence/attempts/calibration/{cell["cell_id"]}/{aid}/request.json';path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(split.encoded(request));f=next(x for x in i['functions']if x['memory_mb']==cell['memory_mb']);d=dict(record_type='DISPATCH',block='calibration',attempt_id=aid,cell_id=cell['cell_id'],request_path=str(path.relative_to(r)),request_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),deployment_identity={k:f[k]for k in ('function_name','version','package_sha256')});rs.append(d)
  if kind!='pending':rs.append(dict(record_type='RESOLUTION'if kind=='resolution'else'OUTCOME',block='calibration',attempt_id=aid,cell_id=cell['cell_id'],cohort=kind,observation={}if kind=='resolution'else{'process_uuid':process},qualification={'benchmark_eligible':kind!='resolution'},**({'outcome':'PROVEN_NONEXECUTION_BEFORE_SEND','attempt_cap_refunded':False}if kind=='resolution'else{})))
  (r/'evidence/raw/calibration.jsonl').write_bytes(b''.join(split.encoded(x)for x in rs))
 def comparable(self,v):return dict(carried=v.carried,current=v.current_ids,charged=set(v.charged),states={k:(len(s.dispatches),s.conditioned,s.retained,s.pending,s.complete)for k,s in v.states.items()})
 def test_actual_old_new_dynamic_parity_every_new_record_and_resolution(self):
  with tempfile.TemporaryDirectory()as t:
   r=Path(t).resolve()
   with self.prepared(r)as(a,h,c,o,i,rs,legacy,loader):
    self.assertEqual(self.comparable(split.project_epoch_records(r,a,h)),self.comparable(legacy()))
    for n in range(3):self.append(r,c,o,i,rs,n,kind='resolution'if n==2 else'conditioning',process='p'if n==0 else'q');self.assertEqual(self.comparable(split.project_epoch_records(r,a,h)),self.comparable(legacy()))
    self.assertEqual(loader.call_count,1);v=split.project_epoch_records(r,a,h);self.assertEqual(v.states[o[1]['cell_id']].conditioned,0);self.assertEqual(len(v.charged),4)
 def test_pending_fatal_caps_config_order_index_drift_and_foreign_handle(self):
  for kind in ('pending','fatal','caps','config','order','index','foreign'):
   with self.subTest(kind=kind),tempfile.TemporaryDirectory()as t:
    r=Path(t).resolve()
    with self.prepared(r)as(a,h,c,o,i,rs,legacy,loader):
     if kind=='pending':self.append(r,c,o,i,rs,kind='pending')
     elif kind=='fatal':
      self.append(r,c,o,i,rs);rs[-1]['observation']['query_success']=True;rs[-1]['qualification']['query_correct']=False;(r/'evidence/raw/calibration.jsonl').write_bytes(b''.join(split.encoded(x)for x in rs))
     elif kind=='caps':
      for n in range(9):self.append(r,c,o,i,rs,n,kind='resolution')
     elif kind=='config':(r/'config/campaign.json').write_bytes(split.encoded(c)+b' ')
     elif kind=='order':(r/'evidence/orders/calibration.json').write_bytes(split.encoded(o)+b' ')
     elif kind=='index':
      gen=split.generation_from_identity(r,i['generation']);p=gen.directory/'index.json';p.write_bytes(p.read_bytes()+b' ')
     else:h=object()
     with self.assertRaises((ValueError,RuntimeError,KeyError)):split.project_epoch_records(r,a,h)
 def test_no_real_authority_fails_closed(self):
  with patch.dict(sys.modules,{'frozen_operation_authority':None}),self.assertRaises(ModuleNotFoundError):split.authority(Path('/nonactual'),True)

 def test_current_warm_completion_and_carried_dispatch_refusal(self):
  with tempfile.TemporaryDirectory()as t:
   r=Path(t).resolve()
   with self.prepared(r)as(a,h,c,o,i,rs,legacy,loader):
    first=split.project_epoch_records(r,a,h);self.assertTrue(first.complete(o[0]['cell_id']));self.assertEqual(first.states[o[1]['cell_id']].conditioned,0)
    for n in range(5):self.append(r,c,o,i,rs,n,kind='conditioning'if n<2 else'retained',process='same');self.assertEqual(self.comparable(split.project_epoch_records(r,a,h)),self.comparable(legacy()))
    self.assertTrue(split.project_epoch_records(r,a,h).complete(o[1]['cell_id']));self.append(r,c,o,i,rs,6,kind='resolution',cell_index=0)
    with self.assertRaisesRegex(ValueError,'CARRIED'):split.project_epoch_records(r,a,h)
 def test_full_native_terminal_fatal_guard_recomputed(self):
  with tempfile.TemporaryDirectory()as t:
   r=Path(t).resolve()
   with self.prepared(r)as(a,h,c,o,i,rs,legacy,loader):
    split.project_epoch_records(r,a,h);self.append(r,c,o,i,rs);rs[-1]['observation'].update(controller_terminal_failure=True,failure={'category':'RUNTIME_FAILURE_UNCLASSIFIED'});(r/'evidence/raw/calibration.jsonl').write_bytes(b''.join(split.encoded(x)for x in rs))
    with self.assertRaises((ValueError,RuntimeError)):split.project_epoch_records(r,a,h)

 def test_request_tamper_and_protected_request_refused_fresh(self):
  for kind in ('body','protected'):
   with self.subTest(kind=kind),tempfile.TemporaryDirectory()as t:
    r=Path(t).resolve()
    with self.prepared(r)as(a,h,c,o,i,rs,legacy,loader):
     self.append(r,c,o,i,rs);d=rs[-2]
     if kind=='body':(r/d['request_path']).write_bytes(b'{}')
     else:d['request_path']='evidence/raw/reserve.jsonl';(r/'evidence/raw/calibration.jsonl').write_bytes(b''.join(split.encoded(x)for x in rs))
     with self.assertRaises(ValueError):split.project_epoch_records(r,a,h)
 def test_exact_native_projection_algorithms_preserved(self):
  import ast
  old=ast.parse((R/'evidence/qualification/calibration-epoch-controller-candidate-v5/epoch_candidate.py').read_text());new=ast.parse((H/'candidate/python/epoch_dynamic.py').read_text());pick=lambda tree,name:next(x for x in tree.body if isinstance(x,(ast.FunctionDef,ast.ClassDef))and x.name==name)
  for name in ('EpochView','derive_current_ids','native_subset','need','sha','read'):self.assertEqual(ast.dump(pick(old,name),include_attributes=False),ast.dump(pick(new,name),include_attributes=False))
