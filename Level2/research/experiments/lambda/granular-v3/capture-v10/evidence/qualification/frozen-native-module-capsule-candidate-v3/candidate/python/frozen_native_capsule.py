"""Finite verified-archive project module execution; no SDK or ambient fallback."""
import ast,builtins,contextlib,hashlib,importlib,json,os,sys,types
from pathlib import Path
from types import MappingProxyType
import frozen_operation_authority as authority
from operation_native_lease import data_value

def graph_fingerprint(value,project,memo=None):
 memo={}if memo is None else memo
 if value is None or type(value)in(bool,int,float,str,bytes):return(type(value).__name__,repr(value))
 identity=id(value)
 if identity in memo:return('cycle',memo[identity])
 memo[identity]=len(memo)
 if isinstance(value,types.FunctionType)and value.__module__ in project:
  return('function',identity,id(value.__code__),graph_fingerprint(value.__defaults__,project,memo),graph_fingerprint(value.__kwdefaults__,project,memo),graph_fingerprint(value.__annotations__,project,memo),graph_fingerprint(value.__dict__,project,memo),tuple(graph_fingerprint(c.cell_contents,project,memo)for c in(value.__closure__ or ())))
 if isinstance(value,type)and value.__module__ in project:return('class',identity,tuple((k,graph_fingerprint(v,project,memo))for k,v in sorted(vars(value).items())))
 if isinstance(value,(staticmethod,classmethod)):return(type(value).__name__,graph_fingerprint(value.__func__,project,memo))
 if isinstance(value,property):return('property',graph_fingerprint(value.fget,project,memo),graph_fingerprint(value.fset,project,memo))
 if isinstance(value,dict):return('dict',tuple((repr(k),graph_fingerprint(v,project,memo))for k,v in sorted(value.items(),key=lambda kv:repr(kv[0]))))
 if type(value)in(tuple,list,set,frozenset):return(type(value).__name__,tuple(graph_fingerprint(v,project,memo)for v in(sorted(value,key=repr)if type(value)in(set,frozenset)else value)))
 return(type(value).__name__,identity)
def module_fingerprint(module,project):return tuple((k,graph_fingerprint(v,project))for k,v in sorted(vars(module).items())if k!='__builtins__')

class Capsule:
 def __init__(self,activation):
  self.a=authority.require_activation(activation);self.raw={};self.modules={};self.sigs={};self.codes=set();self.active_entry=None;self._audit_enabled=True;self._boundary_depth=0
  # Complete finite Python module namespace from the verified current freeze.
  for name,(logical,physical)in self.a._immutable.items():
   if name.startswith('python/')and name.endswith('.py')and name.count('/')==1:
    module=Path(name).stem
    if module.isidentifier():self.raw[module]=self.a.read_immutable(logical)
  self.raw=MappingProxyType(dict(self.raw))
  authority.need({'controller','calibration_epoch_admission','calibration_epoch_runtime'}<=self.raw.keys(),'NATIVE_CAPSULE_CLOSURE_REQUIRED')
  self.stdlib={};self.pending=set();self._path=tuple(sys.path);self._meta=tuple(sys.meta_path)
  # Preload finite standard-library imports before the no-I/O boundary. Never
  # preload third-party/SDK names from untrusted source declarations.
  roots=set()
  for raw in self.raw.values():
   for node in ast.walk(ast.parse(raw)):
    names=[x.name for x in node.names]if isinstance(node,ast.Import)else [node.module]if isinstance(node,ast.ImportFrom)and node.module else []
    for name in names:
     if name.split('.')[0]in sys.stdlib_module_names:roots.add(name)
  for name in sorted(roots):
   if name=='__future__':
    self.stdlib[name]=importlib.import_module(name);continue
   
   try:self.stdlib[name]=importlib.import_module(name)
   except ImportError:continue
  for raw in self.raw.values():
   for node in ast.walk(ast.parse(raw)):
    if isinstance(node,ast.ImportFrom)and node.module in self.stdlib:
     for item in node.names:
      if item.name!='*':getattr(self.stdlib[node.module],item.name,None)
  self.std_sigs={name:tuple((k,authority.fingerprint(v))for k,v in sorted(vars(m).items()))for name,m in self.stdlib.items()};self.aliases={name:sys.modules.get(name)for name in self.raw};self._path=tuple(sys.path);self._meta=tuple(sys.meta_path)
 def check(self):
  self.a._check();authority.need(tuple(sys.path)==self._path and tuple(sys.meta_path)==self._meta,'CAPSULE_IMPORT_PATH_CHANGED')
  for n,m in self.modules.items():authority.need(module_fingerprint(m,self.raw)==self.sigs[n],'CAPSULE_MODULE_CHANGED:'+n)
  for n,m in self.stdlib.items():authority.need(tuple((k,authority.fingerprint(v))for k,v in sorted(vars(m).items()))==self.std_sigs[n],'CAPSULE_STDLIB_CHANGED:'+n)
  for n,m in self.aliases.items():authority.need(sys.modules.get(n)is m,'CAPSULE_AMBIENT_ALIAS_CHANGED:'+n)
 @contextlib.contextmanager
 def boundary(self):
  active=[True];self._boundary_depth+=1
  def guard(event,args):
   if not active[0]or not self._audit_enabled:return
   if event=='compile'and args[0]==getattr(self,'_native_raw',None):
    frame=sys._getframe(1);expected=self.modules.get('epoch_dynamic')
    while frame is not None:
     if expected is not None and frame.f_code is expected.native_subset.__code__:return
     frame=frame.f_back
   if event=='exec':authority.need(args[0]in self.codes,'CAPSULE_EXEC_DENIED');return
   if event in ('compile','open','import','os.listdir','os.scandir')or event.startswith('socket.')or event in ('subprocess.Popen','os.system','os.posix_spawn','os.exec','os.fork','ctypes.dlopen','mmap.__new__')or event.startswith(('os.remove','os.rename','os.mkdir','os.rmdir','os.symlink','os.link','os.truncate')):raise ValueError('CAPSULE_UNDECLARED_IO:'+event)
  sys.addaudithook(guard)
  try:yield
  finally:active[0]=False;self._boundary_depth-=1
 def _import(self,name,globals=None,locals=None,fromlist=(),level=0):
  authority.need(level==0,'CAPSULE_RELATIVE_IMPORT_UNSUPPORTED')
  if name=='dataclasses':return types.SimpleNamespace(dataclass=self._trusted_dataclass)
  if name=='frozen_operation_authority':return self._service
  if name=='__future__':return importlib.import_module(name)
  if name in self.raw:return self._load(name)
  authority.need(name in self.stdlib,'CAPSULE_UNDECLARED_IMPORT:'+name);module=self.stdlib[name]
  return module if fromlist else self.stdlib.get(name.split('.')[0],sys.modules[name.split('.')[0]])
 def _load(self,name):
  if name in self.modules:return self.modules[name]
  authority.need(name in self.raw,'CAPSULE_MODULE_UNDECLARED');m=types.ModuleType(name);m.__file__=str(self.a.root/'python'/(name+'.py'));m.__package__='';env=dict(vars(builtins));env['__import__']=self._import
  def denied(*a,**kw):raise ValueError('CAPSULE_DYNAMIC_IO_DENIED')
  for key in ('open','compile','eval','exec','input','breakpoint'):env[key]=denied
  env['compile']=self._compile_native;env['exec']=self._exec_native
  m.__dict__['__builtins__']=env;self.modules[name]=m
  previous=sys.modules.get(name);sys.modules[name]=m
  try:exec(self.compiled[name],m.__dict__)
  except BaseException:self.modules.pop(name,None);raise
  finally:
   if previous is None:sys.modules.pop(name,None)
   else:sys.modules[name]=previous
  self.sigs[name]=module_fingerprint(m,self.raw);return m
 def prepare(self,entries=('controller','calibration_epoch_admission','calibration_epoch_runtime')):
  self.check();ref={'path':'evidence/qualification/calibration-epoch-controller-candidate-v3/original-controller.py'};self._native_raw=self.a.read_immutable(ref)if ref['path']in self.a._immutable else None;self._service=types.SimpleNamespace(require_activation=self._require_service);self.compiled=MappingProxyType({name:compile(raw,'verified-archive:'+hashlib.sha256(raw).hexdigest(),'exec')for name,raw in self.raw.items()});self.codes=frozenset(self.compiled.values())
  with self.boundary():
   for name in entries:self._load(name)
  self.check();return self
 def call(self,module,entry,*args,**kwargs):
  args=data_value(args);kwargs=data_value(kwargs);self.check();authority.need(module in self.modules,'CAPSULE_ENTRY_MODULE_NOT_PREPARED');fn=getattr(self.modules[module],entry);authority.need(type(fn)is types.FunctionType,'CAPSULE_FUNCTION_ENTRY_REQUIRED')
  with self.boundary():
   self.active_entry=(module,entry)
   try:value=fn(*args,**kwargs)
   finally:self.active_entry=None
  self.check();return data_value(value)
 def can_dispatch(self,definition,records,eligible=None,cell_id=None):
  self.check();definition=data_value(definition);records=data_value(records);eligible=data_value(eligible)
  with self.boundary():
   cls=self.modules['controller'].CellState;state=cls(definition,records,eligible_attempt_ids=eligible,cell_id=cell_id);value=state.can_dispatch()
  self.check();return value

 def project_ledger(self,relative):
  """Fresh bounded provider, then unchanged native complete-JSONL parser."""
  self.check();authority.need(relative in self.a._dynamic,'UNDECLARED_DYNAMIC_REFERENCE');p=authority.path(self.a.root,relative)
  with p.open('rb')as stream:raw=stream.read(64*1024*1024+1)
  authority.need(len(raw)<=64*1024*1024,'DYNAMIC_BODY_CAP')
  return self.call('controller','read_records_from_bytes',raw)

 @contextlib.contextmanager
 def provider_scope(self):
  previous=self._audit_enabled;self._audit_enabled=False
  try:yield
  finally:self._audit_enabled=previous
 def _require_service(self,token):
  authority.need(self._boundary_depth==1,'CAPSULE_EXECUTION_BOUNDARY_REQUIRED');authority.need(token is self.a or(type(token)is Service and token.c is self),'CAPSULE_FOREIGN_ACTIVATION')
  with self.provider_scope():authority.require_activation(token)
  return Service(self)
 def _compile_native(self,tree,filename,mode):
  caller=sys._getframe(1);expected=self.modules.get('epoch_dynamic');authority.need(expected is not None and caller.f_code is expected.native_subset.__code__ and filename=='<original-native-controller>'and mode=='exec','CAPSULE_COMPILE_CALLER')
  reference={'path':'evidence/qualification/calibration-epoch-controller-candidate-v3/original-controller.py'}
  with self.provider_scope():raw=self.a.read_immutable(reference)
  with self.provider_scope():
   names={'CellState','unexpected_recorder_failure','terminal_failure_requires_review','has_extension_terminal_error'};nodes=[n for n in ast.parse(raw).body if isinstance(n,(ast.ClassDef,ast.FunctionDef))and n.name in names];approved=ast.Module(body=nodes,type_ignores=[]);authority.need(ast.dump(tree)==ast.dump(approved),'CAPSULE_NATIVE_AST_CHANGED')
  with self.provider_scope():code=compile(tree,filename,mode)
  self.codes=frozenset((*self.codes,code));return code
 def _exec_native(self,code,env):
  caller=sys._getframe(1);expected=self.modules.get('epoch_dynamic');authority.need(expected is not None and caller.f_code is expected.native_subset.__code__ and code in self.codes and code.co_filename=='<original-native-controller>','CAPSULE_EXEC_CALLER');exec(code,env)
 def call_epoch_prepare(self,root):
  self.check()
  with self.boundary():
   self.active_entry=('epoch_static','prepare_epoch_static')
   try:handle=self.modules['epoch_static'].prepare_epoch_static(str(root),self.a)
   finally:self.active_entry=None
  self.check();return handle

 def project_epoch(self,root,handle):
  self.check()
  with self.boundary():
   self.active_entry=('epoch_static','project_epoch_records')
   try:view=self.modules['epoch_static'].project_epoch_records(str(root),self.a,handle)
   finally:self.active_entry=None
  self.check();return {'charged':sorted(view.charged),'current':sorted(view.current_ids),'carried':sorted(view.carried),'states':{cid:{'charged':len(st.dispatches),'conditioned':st.conditioned,'retained':st.retained,'pending':st.pending,'complete':st.complete}for cid,st in view.states.items()}}

 def admit_epoch(self,root,config,cell,deployment,handle):
  """Execute actual staged admission; no budget callback/substitution allowed."""
  self.check();config=data_value(config);cell=data_value(cell);deployment=data_value(deployment)
  with self.boundary():
   self.active_entry=('calibration_epoch_admission','admit_dispatch')
   try:result=self.modules['calibration_epoch_admission'].admit_dispatch(str(root),config,cell,deployment,operation_authority=self.a,epoch_static_handle=handle)
   finally:self.active_entry=None
  self.check();return data_value(result)

 def dispatch_calibration(self,config,limit,directory):
  self.check();authority.need(type(limit)is int and limit==self.a.limit and 1<=limit<=50,'CAPSULE_DISPATCH_LIMIT');config=data_value(config);relative=str(Path(directory).relative_to(self.a.root));authority.need(len(Path(relative).parts)==3 and Path(relative).parts[:2]==('evidence','actions')and len(Path(relative).name)==32 and all(x in '0123456789abcdef'for x in Path(relative).name),'CAPSULE_ACTION_DIRECTORY');authority.path(self.a.root,relative)
  with self.boundary():
   self.active_entry=('campaign','dispatch')
   try:
    args=self.stdlib['argparse'].Namespace(command='calibration',limit=limit)
    result=self.modules['campaign'].dispatch(args,self.a.root,config,Path(directory),operation_authority=self.a)
   finally:self.active_entry=None
  self.check();return data_value(result)

 def _trusted_dataclass(self,**options):
  authority.need(options=={'frozen':True},'CAPSULE_DATACLASS_OPTIONS')
  def decorate(cls):
   authority.need(cls.__name__=='DeploymentGeneration'and cls.__module__=='deployment_generation'and tuple(cls.__annotations__)==('source_freeze_sha256','build_manifest_sha256','worker_package_sha256','telemetry_layer_sha256','function_prefix','directory'),'CAPSULE_DATACLASS_SCOPE')
   with self.provider_scope():return self.stdlib['dataclasses'].dataclass(**options)(cls)
  return decorate

class Service:
 """Finite trusted service methods; never passes a caller callback to provider."""
 def __init__(self,capsule):self.c=capsule
 def assert_operation(self,root,operation):
  with self.c.provider_scope():self.c.a.assert_operation(root,operation)
 def assert_capsule_entry(self,module,entry):
  authority.need(self.c._boundary_depth==1,'CAPSULE_EXECUTION_BOUNDARY_REQUIRED');frame=sys._getframe(1);m=self.c.modules.get(module);fn=getattr(m,entry,None)if m else None;authority.need(fn is not None and frame.f_code is fn.__code__ and frame.f_globals is vars(m),'CAPSULE_ENTRY_FRAME_REQUIRED')
 def read_immutable(self,ref):
  with self.c.provider_scope():return self.c.a.read_immutable(ref)
 def read_dynamic(self,relative):
  with self.c.provider_scope():
   self.c.a._check();allowed=relative in self.c.a._dynamic
   if not allowed and relative.startswith(self.c.a._request_prefix):
    ledger=authority.path(self.c.a.root,'evidence/raw/calibration.jsonl')
    with ledger.open('rb')as stream:ledger_raw=stream.read(64*1024*1024+1)
    authority.need(len(ledger_raw)<=64*1024*1024,'DYNAMIC_BODY_CAP');rows=[json.loads(line)for line in ledger_raw.splitlines()if line];allowed=any(r.get('record_type')=='DISPATCH'and r.get('request_path')==relative for r in rows)
   authority.need(allowed,'UNDECLARED_DYNAMIC_REFERENCE');p=authority.path(self.c.a.root,relative)
   with p.open('rb')as stream:raw=stream.read(64*1024*1024+1)
   authority.need(len(raw)<=64*1024*1024,'DYNAMIC_BODY_CAP');return raw
 def consume_initial_epoch(self):
  with self.c.provider_scope():return self.c.a.consume_initial_epoch()
 def store_static(self,raw):
  with self.c.provider_scope():return self.c.a.store_static(raw)
 def load_static(self,handle):
  with self.c.provider_scope():return self.c.a.load_static(handle)
 def begin_projection(self):
  with self.c.provider_scope():return self.c.a.begin_projection()

