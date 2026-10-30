"""Staged exact-source specialization; no installed hook or persistent cache."""
import hashlib,json,types,pathlib,contextlib,ast
from pathlib import Path
PINS={'archive':'9aba9ab42299ff3bcdf19af7ee779e461caba8fc9666fc9a6bbe43234394a02f','campaign':'30ba3fcd299e83c31f0a5b86809ed56a48c3977bd0b456a872c0607bbd000252','actions':'256d959947b9c82ca0d4e314879b98b7b452cfff6a61b8bf72060fe3733e084b'}
DISCARDED="""identity = {'schema_version': 3, 'artifacts': [
        {'path': str(path.relative_to(root)), 'bytes': path.stat().st_size, 'sha256': digest(path)}
        for path in paths]}"""
def need(ok,code):
 if not ok:raise ValueError(code)
def _specialize(identity_source,verify_source,campaign_namespace,archive_namespace):
 need(identity_source.count(DISCARDED)==1,'IDENTITY_ARTIFACT_SEAM_CHANGED')
 need(verify_source.count('from campaign import source_identity')==1,'VERIFIER_IMPORT_SEAM_CHANGED')
 # Retain the first source_paths call and all pending-approval calculations.
 ns=dict(campaign_namespace)
 exec(compile(identity_source.replace(DISCARDED,"identity = {'schema_version': 3}",1),'<pinned-approval-state>','exec'),ns)
 approval_identity=ns['source_identity']
 ns=dict(archive_namespace);ns['_approval_identity']=approval_identity
 exec(compile(verify_source.replace('from campaign import source_identity','source_identity = _approval_identity',1),'<pinned-source-verifier-dedup>','exec'),ns)
 return ns['verify_sources']
def _module_sources(root,modules):
 compiled={};sources={}
 for name,module in modules.items():
  source=root/'python'/(name+'.py');current=root
  for part in source.relative_to(root).parts:
   current/=part;need(not current.is_symlink(),'MODULE_SOURCE_SYMLINK')
  need(Path(module.__file__).absolute()==source and module.__name__==name,'MODULE_ORIGIN_CHANGED')
  raw=source.read_bytes();need(hashlib.sha256(raw).hexdigest()==PINS[name],'ORIGINAL_SOURCE_CHANGED')
  code=compile(raw,str(source),'exec',dont_inherit=True)
  compiled[name]={c.co_name:c for c in code.co_consts if isinstance(c,types.CodeType)};sources[name]=raw.decode()
  expected_names={n.name for n in ast.parse(raw).body if isinstance(n,ast.FunctionDef)}
  for key in expected_names:
   fn=module.__dict__.get(key);need(isinstance(fn,types.FunctionType) and fn.__module__==name,'MODULE_CALLABLE_REPLACED:'+name+'.'+key)
   if hasattr(fn,'__wrapped__'):
    need(fn.__code__==contextlib.contextmanager(lambda:None).__code__ and fn.__closure__ is not None and len(fn.__closure__)==1 and fn.__closure__[0].cell_contents is fn.__wrapped__,'DECORATED_CALLABLE_CHANGED')
    fn=fn.__wrapped__
   need(key in compiled[name] and fn.__name__==key and fn.__code__==compiled[name][key] and fn.__globals__ is module.__dict__ and fn.__closure__ is None,'MODULE_CALLABLE_CODE_CHANGED:'+name+'.'+key)
 return compiled,sources
def build_verifier(root,archive,campaign,actions):
 """Attest callable code to freshly compiled pinned bytes, never inspect/linecache."""
 root=Path(root).resolve();modules={'archive':archive,'campaign':campaign,'actions':actions};compiled,sources=_module_sources(root,modules)
 for module,names in [(archive,['verify_sources','source_paths','contained']),(campaign,['source_identity']),(actions,['digest'])]:
  for name in names:
   fn=getattr(module,name);need(isinstance(fn,types.FunctionType) and fn.__module__==module.__name__ and fn.__code__==compiled[module.__name__][name] and fn.__globals__ is module.__dict__ and fn.__closure__ is None,'FUNCTION_CODE_CHANGED')
 need(archive.digest is actions.digest and campaign.digest is actions.digest and campaign.source_paths is archive.source_paths,'NAMESPACE_CALLABLE_ALIAS_CHANGED')
 need(archive.Path is campaign.Path is pathlib.Path and archive.json is campaign.json is json,'NAMESPACE_DEPENDENCY_CHANGED')
 # AST text is extracted from the just-hashed original bytes, independent of stale linecache.
 import ast
 def extract(module,name):
  text=sources[module];node=next(n for n in ast.parse(text).body if isinstance(n,ast.FunctionDef) and n.name==name)
  return ast.get_source_segment(text,node)+'\n'
 return _specialize(extract('campaign','source_identity'),extract('archive','verify_sources'),campaign.__dict__,archive.__dict__)
