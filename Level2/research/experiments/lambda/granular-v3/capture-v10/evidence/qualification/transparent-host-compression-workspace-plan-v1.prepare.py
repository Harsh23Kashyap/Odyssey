"""Root-authorized read-only exact seven workspace-cache plan; no apply/SDK/lock."""
from pathlib import Path
import json,hashlib,importlib.util,os,stat
ROOT=Path(__file__).resolve().parents[2];Q=ROOT/'evidence/qualification';OUTPUT=Q/'transparent-host-compression-workspace-plan-v1';TOOL=Q/'transparent-host-cache-compression-candidate-v4/compress.py';SHA='8ab9e15ed02495fb8b62369d9259db30d9986b6e143e1fbad6a6c5dbcbd3ab9a'
assert hashlib.sha256(TOOL.read_bytes()).hexdigest()==SHA
spec=importlib.util.spec_from_file_location('exact_workspace_compression_v4',TOOL);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
assert not OUTPUT.exists();assert ROOT==ROOT.resolve()and tuple(ROOT.parts[-6:])==m.CAPTURE_SUFFIX;anchor=ROOT.parents[5]
context_path=Q/'transparent-host-compression-protected-context-v1/context.proposed.json';context=json.loads(context_path.read_bytes());entries=context['fixed_identity_refs']+context['canonical_subject_refs']+context['current_build_artifact_refs']+context['ordinary_and_audit_stop_index_state'];protected_paths=set();protected_inodes=set()
for row in entries:
 p=m.safe(ROOT,row['path']);protected_paths.add(p.resolve())
 if row.get('exists')is False:assert not p.exists();continue
 assert m.digest(p)==row['sha256'] and p.stat().st_size==row['bytes'];s=p.stat();protected_inodes.add((s.st_dev,s.st_ino))
freeze_path=ROOT/'evidence/source/freeze.json';freeze=json.loads(freeze_path.read_bytes());frozen={ROOT/x['path']for x in freeze['artifacts']};frozen.update(ROOT/x['archived_path']for x in freeze['artifacts']if x.get('archived_path'));paths=[];seenpaths=set();seenino=set();exclusions={};metadata_count=0
for scope in m.WORKSPACE_DEBUG_SCOPES:
 base=m.safe(anchor,scope)
 if not base.exists():continue
 for folder,dirs,files in os.walk(base,followlinks=False):
  dirs[:]=[d for d in dirs if d!='release'and not any(w in d.lower()for w in ('reserve','confirmation'))and not(Path(folder)/d).is_symlink()]
  for name in files:
   p=Path(folder)/name;s=p.lstat();metadata_count+=1
   if p.is_symlink()or not stat.S_ISREG(s.st_mode)or s.st_uid!=os.getuid()or s.st_nlink!=1 or getattr(s,'st_flags',0)!=0 or not(256*1024<=s.st_size<=256*1024**2):continue
   resolved=p.resolve();inode=(s.st_dev,s.st_ino)
   if resolved in protected_paths or resolved in frozen or inode in protected_inodes:exclusions[str(p.relative_to(anchor))]='PROTECTED_PATH_OR_INODE';continue
   if resolved in seenpaths or inode in seenino:continue
   loc={'kind':'WORKSPACE_DEBUG_CACHE_V1','relative_path':str(p.relative_to(anchor))};assert m.selected_path(ROOT,loc)==p;paths.append(loc);seenpaths.add(resolved);seenino.add(inode)
print(json.dumps({'status':'METADATA_SELECTION_ONLY','files':len(paths),'walked_leaf_metadata':metadata_count}),flush=True)
doc=m.plan(ROOT,paths);doc.update(tool_ref={'path':str(TOOL.relative_to(ROOT)),'bytes':TOOL.stat().st_size,'sha256':SHA},actual_plan_scope='READ_ONLY_SEVEN_TYPED_WORKSPACE_CACHE_PLAN_NOT_APPROVED',historical_stat_seal_admission='UNRESOLVED_REQUIRES_EXACT_ROOT_REVIEW_NO_HISTORY_REWRITE')
def rootstat(p):s=p.stat();return {'realpath':str(p.resolve()),'device':s.st_dev,'inode':s.st_ino}
ctx={'schema_version':1,'status':'READ_ONLY_WORKSPACE_PLAN_CONTEXT_NOT_APPLY_AUTHORITY','operational_capture_root':rootstat(ROOT),'workspace_anchor':rootstat(anchor),'source_freeze_ref':{'path':str(freeze_path.relative_to(ROOT)),'bytes':freeze_path.stat().st_size,'sha256':m.digest(freeze_path)},'protected_context_ref':{'path':str(context_path.relative_to(ROOT)),'bytes':context_path.stat().st_size,'sha256':m.digest(context_path)},'protected_entries_checked':len(entries),'metadata_leaves_checked':metadata_count,'protected_overlap_exclusions':exclusions,'exact_workspace_scopes':list(m.WORKSPACE_DEBUG_SCOPES),'historical_stat_seal_admission':'UNRESOLVED','no_compression_or_apply':True}
OUTPUT.mkdir();m.create(OUTPUT/'plan.json',doc);m.create(OUTPUT/'context.json',ctx)
print(json.dumps({'status':'READ_ONLY_PLAN_CREATED_NOT_APPROVAL','files':len(paths),'allocated_bytes':sum(x['allocated_bytes']for x in doc['rows']),'plan_path':str((OUTPUT/'plan.json').relative_to(ROOT)),'plan_sha256':m.digest(OUTPUT/'plan.json'),'context_sha256':m.digest(OUTPUT/'context.json')},sort_keys=True))
