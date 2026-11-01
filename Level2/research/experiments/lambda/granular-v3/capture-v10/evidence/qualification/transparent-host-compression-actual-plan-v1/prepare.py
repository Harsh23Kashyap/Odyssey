"""Read-only exact five-scope compression plan producer; no apply authority."""
from pathlib import Path
import importlib.util,json,os,stat,hashlib
ROOT=Path(__file__).resolve().parents[3]
HERE=Path(__file__).resolve().parent
TOOL=ROOT/'evidence/qualification/transparent-host-cache-compression-candidate-v2/compress.py'
needsha='33e6ccdee337a51f70338abb14d15a56f4be161b8eb060895c6dd7a4e53c946a'
assert hashlib.sha256(TOOL.read_bytes()).hexdigest()==needsha,'TOOL_CHANGED'
spec=importlib.util.spec_from_file_location('exact_compression_v2',TOOL);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
paths=[];skipped={};seen=set()
for scope in m.SCOPES:
 base=m.safe(ROOT,scope)
 if not base.exists():continue
 for folder,dirs,files in os.walk(base,followlinks=False):
  dirs[:]=[d for d in dirs if d!='release' and not (Path(folder)/d).is_symlink()]
  for name in files:
   p=Path(folder)/name;s=p.lstat();rel=str(p.relative_to(ROOT))
   if not stat.S_ISREG(s.st_mode) or s.st_uid!=os.getuid() or s.st_nlink!=1 or getattr(s,'st_flags',0)!=0 or not 256*1024<=s.st_size<=256*1024**2 or not m.scoped(rel):continue
   m.safe(ROOT,rel)
   if rel not in seen:paths.append(rel);seen.add(rel)
print(json.dumps({'status':'METADATA_SELECTION_ONLY','files':len(paths)},sort_keys=True),flush=True)
document=m.plan(ROOT,paths)
document.update(actual_plan_scope='READ_ONLY_NOT_ROOT_PROTECTED_REFS_OR_APPLY_APPROVAL',tool_ref={'path':str(TOOL.relative_to(ROOT)),'bytes':TOOL.stat().st_size,'sha256':needsha},selector_scopes=list(m.SCOPES))
m.create(HERE/'plan.json',document)
print(json.dumps({'status':'READ_ONLY_PLAN_CREATED_NOT_APPROVAL','path':str((HERE/'plan.json').relative_to(ROOT)),'sha256':m.digest(HERE/'plan.json'),'files':len(paths),'allocated_bytes':sum(r['allocated_bytes']for r in document['rows'])},sort_keys=True),flush=True)
