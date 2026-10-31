"""Source-only native activation API. No production entrypoint installs this module.

Opaque API is not permission to execute ambient controller code as frozen code.
"""
import contextlib, hashlib, json, os, re, sys, types
from pathlib import Path
from types import MappingProxyType
_KEY=object(); _LIVE={}; _CURRENT=None

def need(value,code):
 if not value: raise ValueError(code)
def sha(raw):return hashlib.sha256(raw).hexdigest()
def path(root,name):
 need(type(name)is str and name==str(Path(name)) and not Path(name).is_absolute() and '..'not in Path(name).parts,'AUTHORITY_PATH')
 p=Path(name);need(not any(x.casefold() in ('reserve','sealed-reserve','confirmation','sealed-confirmation')for x in p.parts)and p.name.casefold()not in ('reserve.jsonl','confirmation.jsonl'),'PROTECTED_DATA')
 out=root/p
 for ancestor in (out,*out.parents):need(not ancestor.is_symlink(),'AUTHORITY_SYMLINK')
 return out

def read_exact(root,ref):
 need(set(ref)=={'path','bytes','sha256'} and type(ref['bytes'])is int and 0<=ref['bytes']<=1024**3 and re.fullmatch('[a-f0-9]{64}',ref['sha256']) is not None,'AUTHORITY_REFERENCE')
 p=path(root,ref['path'])
 with p.open('rb')as stream:raw=stream.read(ref['bytes']+1)
 need(len(raw)==ref['bytes']and sha(raw)==ref['sha256'],'AUTHORITY_BODY_CHANGED');return raw

def fingerprint(value):
 if isinstance(value,types.FunctionType):return(id(value),id(value.__code__),repr(value.__defaults__),repr(value.__kwdefaults__))
 return id(value)

def module_state(module):return tuple((k,fingerprint(v))for k,v in sorted(vars(module).items())if k!='__builtins__')

class StaticHandle:
 def __init__(self,key,owner,raw):
  need(key is _KEY,'OPAQUE_STATIC_HANDLE');self._owner=owner;self._raw=raw

class Activation:
 def __init__(self,key,root,operation,limit,manager,lease,proof):
  need(key is _KEY,'OPAQUE_ACTIVATION');self.root=root;self.operation=operation;self.limit=limit;self._used=0;self._pid=os.getpid();self._manager=manager;self._lease=lease;self._active=True;self._initial=proof.pop('initial');self._immutable=MappingProxyType(proof['immutable']);self._dynamic=frozenset(proof['dynamic']);self._request_prefix=proof['request_prefix'];self._modules=proof['modules'];self._signatures={n:module_state(m)for n,m in self._modules.items()};self._sys_path=tuple(sys.path);self._meta=tuple(sys.meta_path);self._handles={}
 def _check(self):
  need(self._active and self._pid==os.getpid()and _LIVE.get(id(self))is self,'ACTIVATION_RELEASED_OR_FOREIGN_PROCESS');self._lease.check();need(tuple(sys.path)==self._sys_path and tuple(sys.meta_path)==self._meta,'ACTIVATION_IMPORT_PATH_CHANGED')
  for name,module in self._modules.items():need(sys.modules.get(name)is module and module_state(module)==self._signatures[name],'ACTIVATION_MODULE_CHANGED:'+name)
 def assert_operation(self,root,operation):
  self._check();need(Path(root).resolve()==self.root and operation==self.operation,'ACTIVATION_OPERATION_SCOPE')
 def read_immutable(self,ref):
  self._check();need(type(ref)is dict and 'path'in ref,'IMMUTABLE_REFERENCE');entry=self._immutable.get(ref['path']);need(entry is not None,'UNDECLARED_IMMUTABLE_REFERENCE');logical,physical=entry
  need(set(ref)<=set(logical)and all(logical[k]==v for k,v in ref.items()),'IMMUTABLE_REFERENCE_CONFLICT');return read_exact(self.root,physical)
 def read_dynamic(self,relative):
  self._check();p=path(self.root,relative);request=relative.startswith(self._request_prefix)and re.fullmatch(re.escape(self._request_prefix)+r'[A-Za-z0-9_-]+/[A-Za-z0-9_-]+/request.json',relative)is not None
  need(relative in self._dynamic or request,'UNDECLARED_DYNAMIC_REFERENCE');
  with p.open('rb')as stream:raw=stream.read(64*1024*1024+1)
  need(len(raw)<=64*1024*1024,'DYNAMIC_BODY_CAP');return raw
 def store_static(self,raw):
  self._check();need(type(raw)is bytes and len(raw)<=32*1024*1024,'STATIC_PAYLOAD_CAP');value=json.loads(raw);need((json.dumps(value,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n').encode()==raw,'STATIC_CANONICAL_JSON');h=StaticHandle(_KEY,self,raw);self._handles[id(h)]=h;return h
 def load_static(self,handle):
  self._check();need(type(handle)is StaticHandle and handle._owner is self and self._handles.get(id(handle))is handle,'STATIC_HANDLE_SCOPE');return handle._raw
 def consume_initial_epoch(self):
  self._check();need(self._initial is not None,'INITIAL_EPOCH_ALREADY_CONSUMED');value=self._initial;self._initial=None;return value
 def assert_capsule_entry(self,module,entry):
  self._check();raise ValueError('PRODUCTION_CAPSULE_EXECUTION_NOT_YET_INTEGRATED')
 def begin_projection(self):
  self._check();need(self._used<self.limit,'ACTIVATION_OPERATION_LIMIT');self._used+=1

 def dispatch_calibration(self,config,limit,directory):
  self._check()
  from frozen_native_capsule import Capsule
  capsule=getattr(self,'_capsule',None);need(type(capsule)is Capsule and capsule.a is self,'REGISTERED_NATIVE_CAPSULE_REQUIRED');return capsule.dispatch_calibration(config,limit,directory)

def require_activation(token):
 need(type(token)is Activation and _LIVE.get(id(token))is token,'OPAQUE_ACTIVATION_REQUIRED');token._check();return token

def _native_proof(root,lease):
 """Genuine complete native path; no caller-supplied success Boolean/callback."""
 from archive import verify_sources
 from calibration_epoch_admission import load_admitted_epoch,policy
 from controller import read_records,ledger_path
 lease.check();freeze_sha=verify_sources(root);freeze_raw=path(root,'evidence/source/freeze.json').read_bytes();need(sha(freeze_raw)==freeze_sha,'ACTIVATION_FREEZE_CHANGED');freeze=json.loads(freeze_raw);rows=freeze['artifacts'];immutable={}
 for row in rows:
  logical={k:row[k]for k in ('path','bytes','sha256')};physical=dict(logical,path=row['archived_path']);need(logical['path']not in immutable,'DUPLICATE_IMMUTABLE_PATH');immutable[logical['path']]=(logical,physical);immutable[physical['path']]=(physical,physical)
 # The full verifier has verified archived bodies; reads reverify consumed bodies.
 config=json.loads(path(root,'config/campaign.json').read_bytes());order=json.loads(path(root,'evidence/orders/calibration.json').read_bytes());records=read_records(ledger_path(root,'calibration'));view=load_admitted_epoch(root,config,order,records)
 for name in ('config/campaign.json','evidence/orders/calibration.json','evidence/source/freeze.json'):
  raw=path(root,name).read_bytes();ref=dict(path=name,bytes=len(raw),sha256=sha(raw));immutable[name]=(ref,ref)
 # Validate and bind every currently imported project module to actual frozen
 # source before granting an API token. No unchecked project-module aliases.
 modules={}
 for name,module in tuple(sys.modules.items()):
  filename=getattr(module,'__file__',None)
  if not filename:continue
  p=Path(filename).absolute()
  if p.is_relative_to(root/'python'):
   rel=str(p.relative_to(root));need(rel in immutable,'UNFROZEN_IMPORTED_PROJECT_MODULE:'+rel);logical,_=immutable[rel];read_exact(root,logical);modules[name]=module
 from calibration_epoch_runtime import load_context
 ctx=load_context(root);need(ctx is not None,'PINNED_RUNTIME_REQUIRED');directory=ctx.generation().directory;index=str((directory/'index.json').relative_to(root));dynamic={'config/campaign.json','evidence/orders/calibration.json',str(ledger_path(root,'calibration').relative_to(root)),index,'evidence/orders/readiness.json',str(ledger_path(root,'readiness').relative_to(root))}
 previous=policy(root)['previous_generation_index_ref'];read_exact(root,previous);dynamic.add(previous['path'])
 # All epoch policy references are finite frozen source rows; unknown paths fail.
 lease.check();return dict(initial=view,immutable=immutable,dynamic=dynamic,request_prefix='evidence/attempts/calibration/',modules=modules)

@contextlib.contextmanager
def native_operation(root,operation,limit):
 """Own genuine native lock; full static proof once; no dispatch/SDK here.

 Caller integration MUST execute an attested capsule, and separately retain all
 native fresh budgets/pending/fatal/stop/worker/trace controls. This API alone
 does not make ambient module execution a frozen execution authority.
 """
 global _CURRENT
 root=Path(root).resolve(strict=True);need(operation=='calibration'and type(limit)is int and 1<=limit<=50,'ACTIVATION_SCOPE');need(_CURRENT is None,'NESTED_ACTIVATION')
 # Explicit execution barrier while this staged candidate is unreviewed and not
 # installed. The source adapter is real, but root must not run it from packet.
 need(root!=Path('/Users/harshkashyap/Projects/Research/University of Edinburgh/Level2/research/experiments/lambda/granular-v3/capture-v10'),'STAGED_ACTUAL_ROOT_EXECUTION_FORBIDDEN')
 from actions import campaign_lock
 # Reuse reviewed genuine lock ownership implementation, not a caller Boolean.
 from operation_native_lease import NativeLease,_KEY as lease_key
 manager=campaign_lock(root);token=None
 with manager:
  lease=NativeLease(lease_key,root,manager);proof=_native_proof(root,lease);token=Activation(_KEY,root,operation,limit,manager,lease,proof);_LIVE[id(token)]=token;_CURRENT=token
  try:
   from frozen_native_capsule import Capsule
   token._capsule=Capsule(token).prepare(('controller','calibration_epoch_admission','calibration_epoch_runtime','deployment_generation','epoch_dynamic','epoch_static','campaign'))
   yield token
  finally:
   token._active=False;token._initial=None;token._handles.clear();_LIVE.pop(id(token),None);_CURRENT=None
