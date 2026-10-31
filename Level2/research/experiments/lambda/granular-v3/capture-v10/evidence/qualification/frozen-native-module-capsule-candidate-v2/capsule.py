"""Finite verified-archive project module execution; no SDK or ambient fallback."""
import ast,builtins,contextlib,hashlib,importlib,os,sys,types
from pathlib import Path
from types import MappingProxyType
H=Path(__file__).resolve().parent
sys.path.insert(0,str(H.parent/'frozen-operation-authority-api-candidate-v1'))
import frozen_operation_authority as authority
from lease_authority import data_value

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
  self.a=authority.require_activation(activation);self.raw={};self.modules={};self.sigs={};self.codes=set();self.active_entry=None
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
  active=[True]
  def guard(event,args):
   if not active[0]:return
   if event=='exec':authority.need(args[0]in self.codes,'CAPSULE_EXEC_DENIED');return
   if event in ('compile','open','import','os.listdir','os.scandir')or event.startswith('socket.')or event in ('subprocess.Popen','os.system','os.posix_spawn','os.exec','os.fork','ctypes.dlopen','mmap.__new__')or event.startswith(('os.remove','os.rename','os.mkdir','os.rmdir','os.symlink','os.link','os.truncate')):raise ValueError('CAPSULE_UNDECLARED_IO:'+event)
  sys.addaudithook(guard)
  try:yield
  finally:active[0]=False
 def _import(self,name,globals=None,locals=None,fromlist=(),level=0):
  authority.need(level==0,'CAPSULE_RELATIVE_IMPORT_UNSUPPORTED')
  if name=='__future__':return importlib.import_module(name)
  if name in self.raw:return self._load(name)
  authority.need(name in self.stdlib,'CAPSULE_UNDECLARED_IMPORT:'+name);module=self.stdlib[name]
  return module if fromlist else self.stdlib.get(name.split('.')[0],sys.modules[name.split('.')[0]])
 def _load(self,name):
  if name in self.modules:return self.modules[name]
  authority.need(name in self.raw,'CAPSULE_MODULE_UNDECLARED');m=types.ModuleType(name);m.__file__='verified-archive:'+hashlib.sha256(self.raw[name]).hexdigest();m.__package__='';env=dict(vars(builtins));env['__import__']=self._import
  def denied(*a,**kw):raise ValueError('CAPSULE_DYNAMIC_IO_DENIED')
  for key in ('open','compile','eval','exec','input','breakpoint'):env[key]=denied
  m.__dict__['__builtins__']=env;self.modules[name]=m
  try:exec(self.compiled[name],m.__dict__)
  except BaseException:self.modules.pop(name,None);raise
  self.sigs[name]=module_fingerprint(m,self.raw);return m
 def prepare(self,entries=('controller','calibration_epoch_admission','calibration_epoch_runtime')):
  self.check();self.compiled=MappingProxyType({name:compile(raw,'verified-archive:'+hashlib.sha256(raw).hexdigest(),'exec')for name,raw in self.raw.items()});self.codes=frozenset(self.compiled.values())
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
