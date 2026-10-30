"""Owned verifier aliases only; every call still verifies current+archived bytes."""
import contextlib,hashlib,importlib,threading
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
@contextlib.contextmanager
def installed(root,campaign,controller,journal=None):
 global _OWNED
 root=Path(root).resolve();archive=importlib.import_module('archive');actions=importlib.import_module('actions');modules=(archive,campaign,controller)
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
