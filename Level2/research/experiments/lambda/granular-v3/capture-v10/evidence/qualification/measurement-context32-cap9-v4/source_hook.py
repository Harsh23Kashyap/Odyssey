"""Owned verifier aliases only; every call still verifies current+archived bytes."""
import contextlib,hashlib,importlib,threading,sys,types,ast
from pathlib import Path
import source_dedup_verifier
HERE=Path(__file__).resolve().parent
VERIFIER_SHA='7920d227f7300d46622864529a6229b32c38519951b77e082404608845e8ae5e'
_OWNED=None

def need(v,c):
 if not v:raise ValueError(c)
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def reference():
 return {'scope':'PURE_SOURCE_VERIFICATION_NO_CACHE','adapter_path':str(HERE.relative_to(HERE.parents[2]))+'/source_hook.py','adapter_sha256':sha(HERE/'source_hook.py'),'verifier_sha256':VERIFIER_SHA,'current_and_archived_full_sha_each_call':True}
def assert_namespace(namespace):
 need(_OWNED is not None and _OWNED['thread']==threading.get_ident() and namespace.get('verify_sources') is _OWNED['wrapper'],'CHILD_VERIFIER_ALIAS_NOT_OWNED')
VIEW_CLASSES={'context_contract.py':'2ef89a50894d2caaf73acf7ce6e9ad88b87b965f9c8e53c2ebbee5c3a482407a','prepare_measurement_baseline.py':'a3e664b64f2d2c3bf87390d65ce31c29b416efde1eebd9581868817967ae6b38'}
def canonical_controller(value):
 """Unwrap only the exact two attested budget views; never mutate their counters."""
 seen=set()
 for depth in range(3):
  if isinstance(value,types.ModuleType):
   need(value is sys.modules.get('controller'),'FOREIGN_CONTROLLER_MODULE');return value
  need(id(value) not in seen,'CONTROLLER_VIEW_CYCLE');seen.add(id(value));cls=type(value)
  module=sys.modules.get(cls.__module__);need(module is not None and getattr(module,'ControllerView',None)is cls,'UNKNOWN_CONTROLLER_VIEW_CLASS')
  file=Path(module.__file__).absolute();need(file.parent==HERE and file.name in VIEW_CLASSES and cls.__name__=='ControllerView','UNKNOWN_CONTROLLER_VIEW_ORIGIN')
  need(not file.is_symlink(),'CONTROLLER_VIEW_SOURCE_SYMLINK');text=file.read_text();node=next((n for n in ast.parse(text).body if isinstance(n,ast.ClassDef)and n.name=='ControllerView'),None);need(node is not None,'CONTROLLER_VIEW_SOURCE_MISSING')
  body=ast.get_source_segment(text,node);need(hashlib.sha256(body.encode()).hexdigest()==VIEW_CLASSES[file.name],'CONTROLLER_VIEW_CLASS_SOURCE_CHANGED')
  class_code=next(c for c in compile(text,str(file),'exec',dont_inherit=True).co_consts if isinstance(c,types.CodeType)and c.co_name=='ControllerView');expected={c.co_name:c for c in class_code.co_consts if isinstance(c,types.CodeType)}
  need(set(expected)=={'__init__','__getattr__','shared_budget_summary'},'CONTROLLER_VIEW_METHOD_SET_CHANGED')
  for name,code in expected.items():
   fn=cls.__dict__.get(name);need(isinstance(fn,types.FunctionType)and fn.__code__==code and fn.__globals__ is module.__dict__ and fn.__closure__ is None,'CONTROLLER_VIEW_METHOD_CHANGED')
  data=object.__getattribute__(value,'__dict__');need(set(data)==({'original','counter'} if file.name=='context_contract.py' else {'original','budget'}),'CONTROLLER_VIEW_INSTANCE_CHANGED');value=data['original']
 raise ValueError('CONTROLLER_VIEW_DEPTH_EXCEEDED')
@contextlib.contextmanager
def installed(root,campaign,controller,journal=None):
 global _OWNED
 controller=canonical_controller(controller);root=Path(root).resolve();archive=importlib.import_module('archive');actions=importlib.import_module('actions');modules=(archive,campaign,controller)
 need(Path(source_dedup_verifier.__file__).resolve()==HERE/'source_dedup_verifier.py' and sha(HERE/'source_dedup_verifier.py')==VERIFIER_SHA,'VERIFIER_HELPER_CHANGED')
 for name,m in [('archive',archive),('campaign',campaign),('controller',controller),('actions',actions)]:need(Path(m.__file__).resolve()==root/'python'/(name+'.py'),'SOURCE_HOOK_MODULE_ORIGIN')
 if _OWNED is not None:
  need(_OWNED['root']==root and _OWNED['thread']==threading.get_ident() and _OWNED['modules']==modules and all(m.verify_sources is _OWNED['wrapper'] for m in modules),'FOREIGN_VERIFIER_OWNERSHIP')
  yield;return
 original=archive.verify_sources;need(all(m.verify_sources is original for m in modules),'FOREIGN_VERIFIER_ALIAS')
 verify=source_dedup_verifier.build_verifier(root,archive,campaign,actions)
 def wrapper(request_root):
  need(Path(request_root).resolve()==root and _OWNED is not None and _OWNED['thread']==threading.get_ident(),'VERIFIER_CALL_OUTSIDE_OWNERSHIP')
  need(all(m.verify_sources is wrapper for m in modules),'VERIFIER_ALIAS_CHANGED_DURING_SCOPE')
  result=verify(request_root)
  if journal is not None:journal({'event':'FULL_SOURCE_VERIFICATION_DEDUP','adapter':reference(),'return_freeze_sha256':result,'cache_used':False})
  return result
 state={'root':root,'thread':threading.get_ident(),'modules':modules,'wrapper':wrapper};_OWNED=state
 for m in modules:m.verify_sources=wrapper
 try:
  if journal is not None:journal({'event':'SOURCE_VERIFICATION_ADAPTER_INSTALLED','adapter':reference(),'cache_used':False})
  yield
 finally:
  foreign=any(m.verify_sources is not wrapper for m in modules)
  for m in modules:m.verify_sources=original
  _OWNED=None
  need(not foreign,'VERIFIER_OWNERSHIP_CHANGED_RESTORED_REFUSE')
