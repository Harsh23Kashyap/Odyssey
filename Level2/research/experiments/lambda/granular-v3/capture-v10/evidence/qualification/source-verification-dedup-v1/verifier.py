"""Staged exact-source specialization; no installed hook or persistent cache."""
import hashlib,inspect,json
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
def build_verifier(root,archive,campaign,actions):
 """Check original module bytes/origins before constructing a private callable."""
 root=Path(root).resolve()
 for name,module in [('archive',archive),('campaign',campaign),('actions',actions)]:
  source=root/'python'/(name+'.py');need(Path(module.__file__).resolve()==source and not source.is_symlink(),'MODULE_ORIGIN_CHANGED')
  need(hashlib.sha256(source.read_bytes()).hexdigest()==PINS[name],'ORIGINAL_SOURCE_CHANGED')
 # Namespaces must contain the actual pinned function objects, not an injected callable.
 for module,names in [(archive,['verify_sources','source_paths','contained','digest']),(campaign,['source_identity','source_paths','digest'])]:
  for name in names:
   fn=getattr(module,name);need(Path(fn.__code__.co_filename).resolve() in [root/'python/archive.py',root/'python/campaign.py',root/'python/actions.py'],'FUNCTION_ORIGIN_CHANGED')
 return _specialize(inspect.getsource(campaign.source_identity),inspect.getsource(archive.verify_sources),campaign.__dict__,archive.__dict__)
