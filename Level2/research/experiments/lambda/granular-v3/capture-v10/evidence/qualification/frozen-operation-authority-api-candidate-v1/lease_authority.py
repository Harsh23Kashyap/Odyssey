"""Isolated frozen-artifact authority primitive; production activation unsupported."""
import builtins,contextlib,contextvars,fcntl,hashlib,importlib,json,os,re,sys,types
from pathlib import Path
from types import MappingProxyType
H=Path(__file__).resolve().parent;ACTUAL=H.parents[2]
sys.path.insert(0,str(ACTUAL/'python'))
from actions import campaign_lock
from archive import verify_sources
_LOCK=campaign_lock;_VERIFY=verify_sources;_LOCK_CODE=_LOCK.__code__;_LOCK_BODY=_LOCK.__wrapped__.__code__;_VERIFY_CODE=_VERIFY.__code__;_KEY=object()
STDLIB=frozenset(('hashlib','json','re','math','copy','difflib'))
def need(ok,code):
 if not ok:raise ValueError(code)
def digest(b):return hashlib.sha256(b).hexdigest()
def safe(root,name):
 p=Path(name);need(isinstance(name,str)and name==str(p)and not p.is_absolute()and '..'not in p.parts,'DECLARED_PATH')
 need(not any(x.casefold()in ('reserve','sealed-reserve','confirmation','sealed-confirmation')for x in p.parts)and p.name.casefold()not in ('reserve.jsonl','confirmation.jsonl'),'PROTECTED_DATA')
 out=root/p
 for x in(out,*out.parents):need(not x.is_symlink(),'SYMLINK_PATH')
 return out
_IO_CAP=contextvars.ContextVar('isolated_verified_io',default=None)
_IO_OWNER=contextvars.ContextVar('isolated_io_owner',default=None)
_IO_KEY=object()
@contextlib.contextmanager
def io_capability(paths=(),*,write=False,flock_fds=(),compile_body=None,mkdir_existing=()):
    caller=sys._getframe(1).f_back;need(caller is not None and caller.f_code in _TRUSTED_IO_CALLERS,'CAPSULE_IO_CAPABILITY_ISSUER_DENIED')
    cap={'_key':_IO_KEY,'owner':_IO_OWNER.get(),'paths':frozenset(str(p)for p in paths),'write':write,'flock_fds':frozenset(flock_fds),'compile_body':compile_body,'code':None,'mkdir_existing':frozenset(str(p)for p in mkdir_existing)};token=_IO_CAP.set(cap)
    try:yield cap
    finally:_IO_CAP.reset(token)
class DeniedStream:
    def __getattr__(self,name):raise ValueError('CAPSULE_STDIO_UNSUPPORTED')
    def read(self,*a,**k):raise ValueError('CAPSULE_STDIO_UNSUPPORTED')
    def write(self,*a,**k):raise ValueError('CAPSULE_STDIO_UNSUPPORTED')
    def flush(self):return None
@contextlib.contextmanager
def capsule_io_boundary(owner):
    need(type(owner)is Authority,'OPAQUE_IO_OWNER_REQUIRED');owner_token=_IO_OWNER.set(owner);active=[True]
    def guard(event,args):
        if not active[0]:return
        cap=_IO_CAP.get()
        if cap is not None:need(cap.get('_key')is _IO_KEY and cap.get('owner')is owner,'CAPSULE_FOREIGN_IO_CAPABILITY')
        if event.startswith('socket.')or event in ('subprocess.Popen','os.system','os.posix_spawn','os.exec','os.fork','os.forkpty','ctypes.dlopen','mmap.__new__'):raise ValueError('CAPSULE_EXTERNAL_IO_DENIED')
        if event=='os.mkdir' and cap is not None and os.path.abspath(os.fsdecode(args[0]))in cap['mkdir_existing']:
            need(os.path.isdir(args[0])and not os.path.islink(args[0]),'NATIVE_LOCK_DIRECTORY_MISSING');return
        if event in ('os.remove','os.rmdir','os.mkdir','os.rename','os.link','os.symlink','os.chmod','os.truncate','os.utime'):raise ValueError('CAPSULE_FILESYSTEM_MUTATION_DENIED')
        if event=='import':raise ValueError('CAPSULE_AMBIENT_IMPORT_DENIED')
        if event=='open':
            need(not isinstance(args[0],int),'CAPSULE_FD_OPEN_DENIED');name=os.path.abspath(os.fsdecode(os.fspath(args[0])));need(cap is not None and name in cap['paths'],'CAPSULE_UNDECLARED_OPEN_DENIED');mode,flags=args[1:3];writing=isinstance(mode,str)and any(x in mode for x in 'wax+')or bool(flags&(os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_TRUNC));need(not writing or cap['write'],'CAPSULE_WRITE_DENIED')
        if event=='fcntl.flock':
            allowed=cap is not None and args[0]in cap['flock_fds']
            if cap is not None and cap['write']:
                st=os.fstat(args[0]);allowed=allowed or any((os.stat(p).st_dev,os.stat(p).st_ino)==(st.st_dev,st.st_ino)for p in cap['paths'])
            need(allowed,'CAPSULE_LOCK_MUTATION_DENIED')
        if event=='compile':need(cap is not None and cap['compile_body']is not None and args[0]==cap['compile_body'],'CAPSULE_DYNAMIC_COMPILE_DENIED')
        if event=='exec':need(cap is not None and args[0]is cap['code'],'CAPSULE_DYNAMIC_EXEC_DENIED')
    sys.addaudithook(guard);originals={name:getattr(os,name)for name in ('read','readinto','pread','readv','preadv','sendfile','copy_file_range','splice')if hasattr(os,name)};streams={n:getattr(sys,n)for n in ('stdin','stdout','stderr','__stdin__','__stdout__','__stderr__')}
    def deny_fd(*a,**k):raise ValueError('CAPSULE_FD_READ_DENIED')
    for name in originals:setattr(os,name,deny_fd)
    for name in streams:setattr(sys,name,DeniedStream())
    try:yield
    finally:
        active[0]=False;_IO_OWNER.reset(owner_token)
        for name,value in originals.items():setattr(os,name,value)
        for name,value in streams.items():setattr(sys,name,value)

def data_value(value,depth=0):
    need(depth<=16,'CAPSULE_DATA_DEPTH')
    if value is None or type(value)in(bool,int,float,str,bytes):return value
    if type(value)in(tuple,list):return type(value)(data_value(v,depth+1)for v in value)
    if type(value)is dict:return {data_value(k,depth+1):data_value(v,depth+1)for k,v in value.items()}
    raise ValueError('CAPSULE_NON_DATA_ARGUMENT_OR_RESULT')

def body(root,ref):
 owner=_IO_OWNER.get()
 if owner is not None:
  allowed=[owner._sources[path]for path in owner._modules.values()]+[owner._sources[item['path']]for item in owner._data.values()]+[dict(owner._sources[item['path']],path=item['path'])for item in owner._data.values()if item['mode']=='FRESH_BODY'];need(root==owner._root and any(dict(r)==dict(ref)for r in allowed),'CAPSULE_UNDECLARED_BODY_CAPABILITY')
 path=safe(root,ref['path'])
 with io_capability((path,)):raw=path.read_bytes()
 need(type(ref['bytes'])is int and len(raw)==ref['bytes']and digest(raw)==ref['sha256'],'DECLARED_BODY_CHANGED');return raw
def assert_native_lock(root):
 try:
  with io_capability((root/'evidence/locks/campaign.lock',),write=True,mkdir_existing=(root/'evidence/locks',)):
   with _LOCK(root):pass
 except RuntimeError as error:
  need(str(error)=='ANOTHER_OPERATION_IS_ACTIVE','NATIVE_LOCK_PROBE_ERROR');return
 raise ValueError('NATIVE_OWNED_LOCK_REQUIRED')
class NativeLease:
    def __init__(self,key,root,manager):
        need(key is _KEY,'OPAQUE_NATIVE_LEASE');frame=getattr(getattr(manager,'gen',None),'gi_frame',None);need(frame is not None and frame.f_code is _LOCK_BODY,'GENUINE_NATIVE_LOCK_FRAME_REQUIRED');self.manager=manager;self.root=root;self.file=frame.f_locals['lock'];self.fd=self.file.fileno();st=os.fstat(self.fd);self.identity=(st.st_dev,st.st_ino);self.pid=os.getpid()
    def check(self):
        frame=getattr(self.manager.gen,'gi_frame',None);need(os.getpid()==self.pid and frame is not None and frame.f_code is _LOCK_BODY and frame.f_locals.get('lock')is self.file and not self.file.closed,'NATIVE_LEASE_RELEASED')
        st=os.fstat(self.fd);need((st.st_dev,st.st_ino)==self.identity,'NATIVE_LEASE_FD_CHANGED');assert_native_lock(self.root)
        # If a different owner acquired the lock after an unsupported manual
        # unlock, the original descriptor cannot silently borrow that ownership.
        try:
            with io_capability(flock_fds=(self.fd,)):fcntl.flock(self.fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:raise ValueError('NATIVE_LEASE_NOT_OWNER') from None

def fixture_static_adapter(root,lease):
 """Real native complete source verification on isolated roots, not campaign admission."""
 need(isinstance(lease,NativeLease)and lease.root==root,'GENUINE_NATIVE_LEASE_REQUIRED');lease.check();need(json.loads(safe(root,'config/campaign.json').read_bytes())=={'campaign_id':'synthetic'},'FIXTURE_POLICY_ONLY_PRODUCTION_UNIMPLEMENTED');need(not safe(root,'config/build-toolchain.json').exists()and not safe(root,'python/calibration_epoch_binding.json').exists(),'FIXTURE_EXTERNAL_POLICY_UNSUPPORTED');declared=json.loads(safe(root,'evidence/source/freeze.json').read_bytes())
 for row in declared['artifacts']:
  safe(root,row['path']);safe(root,row['archived_path'])
 need(_VERIFY is verify_sources and _LOCK is campaign_lock and _VERIFY.__code__ is _VERIFY_CODE and _LOCK.__code__ is _LOCK_CODE and _LOCK.__wrapped__.__code__ is _LOCK_BODY,'STATIC_ADAPTER_CALLABLE_CHANGED')
 sha=_VERIFY(root);freeze=(root/'evidence/source/freeze.json').read_bytes();need(digest(freeze)==sha,'STATIC_FREEZE_CHANGED');rows=json.loads(freeze)['artifacts'];need(len({r['path']for r in rows})==len(rows),'DUPLICATE_STATIC_SOURCE');return sha,{r['path']:dict(path=r['archived_path'],bytes=r['bytes'],sha256=r['sha256'])for r in rows}
def fingerprint(v,depth=0):
 need(depth<=16,'GLOBAL_STRUCTURE_BOUND')
 if v is None or type(v)in(bool,int,float,str,bytes):return(type(v).__name__,repr(v))
 if isinstance(v,types.FunctionType):return('function',id(v),id(v.__code__),fingerprint(v.__defaults__,depth+1),fingerprint(v.__kwdefaults__,depth+1),fingerprint(v.__annotations__,depth+1),fingerprint(v.__dict__,depth+1),tuple(fingerprint(c.cell_contents,depth+1)for c in(v.__closure__ or ())))
 if isinstance(v,types.ModuleType):return('module',id(v))
 if isinstance(v,type):return('class',id(v),tuple((k,fingerprint(x,depth+1))for k,x in sorted(v.__dict__.items())if not k.startswith('__')))
 if isinstance(v,dict):return('dict',tuple(sorted((repr(k),fingerprint(x,depth+1))for k,x in v.items())))
 if isinstance(v,(tuple,list,set,frozenset)):return(type(v).__name__,tuple(sorted((fingerprint(x,depth+1)for x in v),key=repr))if isinstance(v,(set,frozenset))else tuple(fingerprint(x,depth+1)for x in v))
 # Builtin/native runtime dependencies are identity-bound, not source-attested here.
 return(type(v).__name__,id(v))
def module_fingerprint(module):return tuple((k,fingerprint(v))for k,v in sorted(module.__dict__.items())if k not in ('__builtins__',))
class Authority:
 def __init__(self,key,root,operation,limit,modules,data,entries,initial,lease=None):
  need(key is _KEY,'OPAQUE_AUTHORITY_CONSTRUCTOR');self._root=root;self._lease=lease;self._freeze_sha,self._sources=fixture_static_adapter(root,lease);self._pid=os.getpid();self._operation=operation;self._limit=limit;self._used=0;self._active=True;self._sources=MappingProxyType({k:MappingProxyType(dict(v))for k,v in self._sources.items()});self._modules=MappingProxyType(dict(modules));self._data=MappingProxyType({k:MappingProxyType(dict(v))for k,v in data.items()});self._entries=MappingProxyType({k:tuple(v)for k,v in entries.items()});self._loaded={};self._loading=set();self._signatures={};self._frozen={};self._path=tuple(sys.path);self._meta=tuple(sys.meta_path);self._aliases={n:sys.modules.get(n)for n in modules};self._stdlib={n:importlib.import_module(n)for n in STDLIB};self._stdsig={n:tuple((k,fingerprint(v)if isinstance(v,types.FunctionType)else id(v))for k,v in sorted(m.__dict__.items()))for n,m in self._stdlib.items()}
  for name,path in self._modules.items():need(re.fullmatch(r'[A-Za-z_]\w*',name)is not None and path=='python/'+name+'.py'and path in self._sources,'FINITE_PROJECT_MODULE_REQUIRED')
  for name,item in self._data.items():
   need(set(item)=={'path','mode'}and item['mode']in ('FROZEN_BYTES','FRESH_BODY')and item['path']in self._sources,'FINITE_CONSUMED_DATA_REQUIRED')
   if item['mode']=='FROZEN_BYTES':self._frozen[name]=body(root,self._sources[item['path']])
  with capsule_io_boundary(self):
   for name in initial:self._load(name)
 def _check(self):
  need(self._active and os.getpid()==self._pid,'AUTHORITY_PROCESS_OR_RELEASED');need(_LOCK is campaign_lock and _LOCK.__code__ is _LOCK_CODE and _LOCK.__wrapped__.__code__ is _LOCK_BODY and _VERIFY is verify_sources and _VERIFY.__code__ is _VERIFY_CODE,'STATIC_ADAPTER_CALLABLE_CHANGED');self._lease.check();need(tuple(sys.path)==self._path and tuple(sys.meta_path)==self._meta,'IMPORT_PATH_CHANGED');need(all(sys.modules.get(n)is old for n,old in self._aliases.items()),'AMBIENT_MODULE_ALIAS_CHANGED')
  for n,m in self._stdlib.items():need(tuple((k,fingerprint(v)if isinstance(v,types.FunctionType)else id(v))for k,v in sorted(m.__dict__.items()))==self._stdsig[n],'STDLIB_ALIAS_CHANGED')
  for n,m in self._loaded.items():need(module_fingerprint(m)==self._signatures[n],'CAPSULE_CODE_OR_GLOBAL_CHANGED')
 def _import(self,name,globals=None,locals=None,fromlist=(),level=0):
  self._check();need(level==0,'RELATIVE_IMPORT_UNSUPPORTED')
  if name in self._modules:return self._load(name)
  need(name in self._stdlib,'UNDECLARED_IMPORT');return self._stdlib[name]
 def _load(self,name):
  need(name in self._modules,'UNDECLARED_PROJECT_MODULE')
  if name in self._loaded:return self._loaded[name]
  self._check();need(name not in self._loading,'CYCLIC_PROJECT_IMPORT_UNSUPPORTED');raw=body(self._root,self._sources[self._modules[name]]);m=types.ModuleType(name);m.__file__='verified-archive:'+self._sources[self._modules[name]]['sha256'];env=dict(vars(builtins));env['__import__']=self._import
  def forbidden(*a,**k):raise ValueError('CAPSULE_DYNAMIC_IO_OR_CODE_UNSUPPORTED')
  for key in ('open','eval','exec','compile','input','breakpoint'):env[key]=forbidden
  m.__dict__.update(__builtins__=MappingProxyType(env),read_data=self.read_data)
  # Do not publish partially initialized module: cyclic imports unsupported.
  self._loading.add(name)
  try:
   with io_capability(compile_body=raw)as capability:
    code=compile(raw,m.__file__,'exec');capability['code']=code;exec(code,m.__dict__)
  finally:self._loading.remove(name)
  self._loaded[name]=m;self._signatures[name]=module_fingerprint(m);return m
 def read_data(self,name):
  self._check();need(name in self._data,'UNDECLARED_DATA_READ');item=self._data[name]
  if item['mode']=='FROZEN_BYTES':return self._frozen[name]
  reference=dict(self._sources[item['path']],path=item['path']);return body(self._root,reference)
 def call(self,operation,module,entry,*args,**kwargs):
  args=data_value(args);kwargs=data_value(kwargs)
  with capsule_io_boundary(self):
   self._check();need(operation==self._operation,'CROSS_OPERATION_AUTHORITY');need(self._used<self._limit,'BOUNDED_OPERATION_EXHAUSTED');need(module in self._entries and entry in self._entries[module],'FINITE_ENTRYPOINT_REQUIRED');m=self._load(module);function=getattr(m,entry);need(isinstance(function,types.FunctionType),'PROJECT_FUNCTION_REQUIRED');self._used+=1
   value=function(*args,**kwargs);self._check();return data_value(value)
 def describe(self):
  self._check();return {'scope':'ISOLATED_FROZEN_ARTIFACT_NOT_NATIVE_ADMISSION','source_freeze_sha256':self._freeze_sha,'operation':self._operation,'limit':self._limit,'used':self._used,'unused_workspace_drafts_are_not_active_authority':True,'dynamic_admission_integrated':False,'native_admission':False,'required_integration_seams':['genuine_full_native_static_admission','fresh_global_shared_cell_auditor_budget','pending_fatal_and_exact_resolution','stop_ack_scope_and_resource_guards','qualified_worker_config_request_response_identities','fresh_S3_FULL_GET_and_trace_archive_platform_validation']}
@contextlib.contextmanager
def isolated_operation(root,operation,limit,modules,data,entries,*,initial=()):
 root=Path(root).resolve();need(root!=ACTUAL,'ACTUAL_CAMPAIGN_ACTIVATION_NOT_IMPLEMENTED');need(json.loads(safe(root,'fixture-scope.json').read_bytes())=={'scope':'SYNTHETIC_OPERATION_AUTHORITY_ONLY'},'ISOLATED_ROOT_REQUIRED');need(isinstance(operation,str)and operation and type(limit)is int and 1<=limit<=50,'BOUNDED_OPERATION_REQUIRED');need(0<len(modules)<=64 and len(data)<=64 and set(entries)<=set(modules)and set(initial)<=set(modules),'FINITE_CAPSULE_BOUNDS');token=None
 manager=_LOCK(root)
 with manager:
  lease=NativeLease(_KEY,root,manager)
  try:token=Authority(_KEY,root,operation,limit,modules,data,entries,initial,lease);yield token
  finally:
   if token is not None:token._active=False

_TRUSTED_IO_CALLERS=frozenset((body.__code__,assert_native_lock.__code__,NativeLease.check.__code__,Authority._load.__code__))
