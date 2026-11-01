import json, os, stat, hashlib, datetime
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]
Q=ROOT/'evidence/qualification'
TARGET=Path('evidence/build/output-role-candidate/a796dff3405a03e1bb96571604716621f306135f97da89aa98d93b5a7c4b1482/attempt-1/cargo-target')
MAX_TOTAL=1024**3
MAX_OBJECT=256*1024**2

def ref_meta(p):
 s=p.stat(); h=hashlib.sha256()
 with p.open('rb') as f:
  for b in iter(lambda:f.read(1024*1024),b''): h.update(b)
 return {'path':str(p.relative_to(ROOT)),'bytes':s.st_size,'sha256':h.hexdigest()}
def add_path(paths, p):
 if not p:return
 p=Path(p)
 if not p.is_absolute():p=ROOT/p
 paths.add(os.path.normpath(str(p)))
def ident(p):
 try:s=p.lstat();return(s.st_dev,s.st_ino)
 except FileNotFoundError:return None
def safe_target(p):
 try:
  if p.is_symlink() or not p.resolve(strict=True).is_relative_to(ROOT):return False
  cur=p
  while cur!=ROOT:
   if cur.is_symlink():return False
   cur=cur.parent
  return True
 except (FileNotFoundError,PermissionError):return False

started=datetime.datetime.now(datetime.timezone.utc).isoformat()
path_ex=set();inode_ex=set();sources=[];build_texts=[]
# Approved population and prior removals, using frozen metadata only.
main=json.load(open(Q/'compiler-cache-s3-actual-plan-v2/plan.json'))
for r in main['rows']:
 add_path(path_ex,r['path']); st=r.get('stat',{}); 
 if st.get('dev') is not None and st.get('inode') is not None:inode_ex.add((st['dev'],st['inode']))
prior147=json.load(open(Q/'historical-additional-intermediate-eligibility-v1/manifest.json'))
for r in prior147['selection']:
 add_path(path_ex,r['path']); st=r.get('stat',{});
 if st.get('dev') is not None and st.get('inode') is not None:inode_ex.add((st['dev'],st['inode']))
prior8p=Q/'historical-eight-intermediate-eligibility-v1/manifest.json'; prior8=json.load(open(prior8p))
for r in prior8['selection']:
 add_path(path_ex,r['path']); st=r.get('stat',{});
 if st.get('dev') is not None and st.get('inode') is not None:inode_ex.add((st['dev'],st['inode']))
# Same current/retained source and protected context maps as the prior eligibility producer.
rt=json.load(open(ROOT/'python/calibration_epoch_runtime_binding.json')); bind=json.load(open(ROOT/'python/calibration_epoch_binding.json'))
mapped={x['original']['path']:x['snapshot'] for x in rt['reference_map']}
freeze_refs=[{'path':'evidence/source/freeze.json'},mapped['evidence/source/freeze.json'],bind['previous_source_freeze_ref']]
build_refs=[{'path':'evidence/build/manifest.json'},mapped['evidence/build/manifest.json'],bind['previous_build_manifest_ref']]
for rr in freeze_refs:
 p=ROOT/rr['path']; sources.append(ref_meta(p)); fz=json.load(open(p))
 for a in fz.get('artifacts',[]):
  for n in (a.get('path'),a.get('archived_path')):add_path(path_ex,n)
for rr in build_refs:
 p=ROOT/rr['path']; sources.append(ref_meta(p)); raw=p.read_text();build_texts.append(raw)
# Protected 111 path/inode identities.
protectedp=Q/'transparent-closed-text-fallback-plan-v7/root-review.json'; protected=json.load(open(protectedp))['protected_refs']; sources.append(ref_meta(protectedp))
for r in protected:
 add_path(path_ex,r['path']); p=ROOT/r['path']; x=ident(p)
 if x:inode_ex.add(x)
# Active ordinary gate artifacts: refs, receipts, inputs, outputs and existing inode identities.
for gp in sorted((ROOT/'evidence/gates').glob('*.json')):
 if any(w in gp.name.lower() for w in ('reserve','confirmation')):continue
 try:g=json.load(open(gp))
 except Exception:continue
 add_path(path_ex,gp.relative_to(ROOT)); sources.append(ref_meta(gp))
 rp=g.get('receipt_path')
 if not rp:continue
 if any(z in Path(rp).parts for z in ('reserve','confirmation','sealed-reserve')):continue
 rpath=ROOT/rp; add_path(path_ex,rp); sources.append(ref_meta(rpath))
 try:receipt=json.load(open(rpath))
 except Exception:continue
 for item in receipt.get('inputs',[])+receipt.get('outputs',[]):
  add_path(path_ex,item.get('path')); x=ident(Path(item['path']) if Path(item['path']).is_absolute() else ROOT/item['path'])
  if x:inode_ex.add(x)
# Explicit plan/eligibility source and review artifacts are not candidates.
for f in (Q/'compiler-cache-s3-actual-plan-v2/plan.json', Q/'historical-additional-intermediate-eligibility-v1/manifest.json', prior8p, Q/'transparent-closed-text-fallback-plan-v7/root-review.json'):
 add_path(path_ex,f.relative_to(ROOT))
# Capture metadata only from the exact old attempt-1 Cargo target.
target=ROOT/TARGET
if not target.is_dir() or not safe_target(target):raise SystemExit('TARGET_MISSING_OR_UNSAFE')
scope_meta={'regular_files':0,'bytes':0,'allocated_bytes':0,'symlink_files_or_dirs':0}
for base,dirs,files in os.walk(target,followlinks=False):
 bp=Path(base)
 for d in list(dirs):
  if (bp/d).is_symlink():scope_meta['symlink_files_or_dirs']+=1;dirs.remove(d)
 for name in files:
  p=bp/name
  try:
   st=p.lstat()
   if stat.S_ISLNK(st.st_mode):scope_meta['symlink_files_or_dirs']+=1;continue
   if stat.S_ISREG(st.st_mode):scope_meta['regular_files']+=1;scope_meta['bytes']+=st.st_size;scope_meta['allocated_bytes']+=st.st_blocks*512
  except OSError:scope_meta['symlink_files_or_dirs']+=1
rows=[];skip={'path_or_inode_excluded':0,'wrong_suffix':0,'not_regular_or_not_owned':0,'linked_or_executable_or_flags':0,'oversize_or_empty':0,'symlink_or_unsafe':0,'build_ref_text':0}
for base,dirs,files in os.walk(target,followlinks=False):
 bp=Path(base); dirs[:]=[d for d in dirs if not (bp/d).is_symlink()]
 for name in files:
  p=bp/name; rel=str(p.relative_to(ROOT))
  if p.suffix not in ('.rlib','.rmeta','.o'):
   skip['wrong_suffix']+=1; continue
  if not safe_target(p):skip['symlink_or_unsafe']+=1;continue
  try:s=p.lstat()
  except OSError:skip['symlink_or_unsafe']+=1;continue
  inode=(s.st_dev,s.st_ino)
  if rel in path_ex or inode in inode_ex:skip['path_or_inode_excluded']+=1;continue
  if not stat.S_ISREG(s.st_mode) or s.st_uid!=os.getuid():skip['not_regular_or_not_owned']+=1;continue
  if s.st_nlink!=1 or s.st_mode&0o111 or getattr(s,'st_flags',0)!=0:skip['linked_or_executable_or_flags']+=1;continue
  if not 0<s.st_size<=MAX_OBJECT:skip['oversize_or_empty']+=1;continue
  if any(rel in t for t in build_texts):skip['build_ref_text']+=1;continue
  rows.append({'path':rel,'stat':{'dev':s.st_dev,'inode':s.st_ino,'bytes':s.st_size,'allocated_bytes':s.st_blocks*512,'mode':s.st_mode,'uid':s.st_uid,'gid':s.st_gid,'nlink':s.st_nlink,'mtime_ns':s.st_mtime_ns,'ctime_ns':s.st_ctime_ns,'flags':getattr(s,'st_flags',0)}})
rows.sort(key=lambda r:(-r['stat']['allocated_bytes'],r['path']))
selected=[];total=0
for r in rows:
 a=r['stat']['allocated_bytes']
 if a<=0 or total+a>MAX_TOTAL:continue
 selected.append(r);total+=a
# Metadata stability check only; never open selected payloads.
for r in selected:
 p=ROOT/r['path'];s=p.lstat();x=r['stat']
 if (s.st_dev,s.st_ino,s.st_size,s.st_mode,s.st_uid,s.st_gid,s.st_nlink,s.st_mtime_ns,s.st_ctime_ns,getattr(s,'st_flags',0))!=(x['dev'],x['inode'],x['bytes'],x['mode'],x['uid'],x['gid'],x['nlink'],x['mtime_ns'],x['ctime_ns'],x['flags']):raise SystemExit('SELECTED_METADATA_CHANGED')
ended=datetime.datetime.now(datetime.timezone.utc).isoformat()
result={'status':'METADATA_ONLY_STANDBY_CANDIDATES_NOT_APPROVAL_OR_ARCHIVE','capture_utc':{'start':started,'end':ended},'scope':TARGET.as_posix(),'scope_metadata':scope_meta,'selection_cap_allocated_bytes':MAX_TOTAL,'max_object_bytes':MAX_OBJECT,'candidate_count_after_exclusions':len(rows),'selected_count':len(selected),'selected_allocated_bytes':total,'selection':selected,'excluded_counts':skip,'excluded_population_refs':[ref_meta(Q/'compiler-cache-s3-actual-plan-v2/plan.json'),ref_meta(Q/'historical-additional-intermediate-eligibility-v1/manifest.json'),ref_meta(prior8p),ref_meta(protectedp)],'source_build_gate_metadata_refs':sources,'method':'lstat/stat metadata only for candidate bodies; no selected body open, content hash, liveness probe, SDK, lease or delete. Exact path/inode exclusions; same target/suffix/owner/single-link/non-executable/flags/size criteria as historical additional eligibility producer.','limits':['This is standby only if fresh measured free space after approved main reclaim remains below required floor.','Allocated bytes are observed gauges, not guaranteed reclaim/free-space gain.','Liveness and full content identity/hash were not checked; future preservation/reclaim requires fresh separately reviewed validation and approvals.','No preservation/archive proof, no root approval, no unlink authority.']}
out=ROOT/'evidence/qualification/standby-historical-target-metadata-scan-v1'
(out/'candidates.json').write_text(json.dumps(result,indent=2)+'\n')
summary=f"""# Standby compiler-intermediate metadata scan\n\n- Capture UTC: {started} to {ended}\n- Scope: `{TARGET.as_posix()}` only\n- Target metadata population: {scope_meta['regular_files']} regular files; {scope_meta['bytes']:,} logical bytes; {scope_meta['allocated_bytes']:,} allocated bytes.\n- Eligible after path/inode/source/gate/protected exclusions: {len(rows)}\n- Selected within {MAX_TOTAL//1024**3} GiB allocated cap: {len(selected)} files, {total:,} allocated bytes\n- Candidate suffixes: `.rlib`, `.rmeta`, `.o`; regular, current-user-owned, non-executable, nlink=1, flags=0, 0<size<=256 MiB\n- Excluded counts: `{json.dumps(skip,sort_keys=True)}`\n\nMetadata-only standby list: [candidates.json](candidates.json). Selected payloads were not opened or hashed; no liveness check, SDK, lock, delete, preservation or approval occurred. Allocated bytes do not guarantee reclaimed space. Use only if a fresh post-main-reclaim free-space measurement still misses the guard, and only after fresh independent source/liveness/capacity review. This list is neither an archive closure nor reclaim authority.\n"""
(out/'SUMMARY.md').write_text(summary)
for name in ('candidates.json','SUMMARY.md','scan_metadata.py'):
 p=out/name
 if p.exists():
  h=hashlib.sha256(p.read_bytes()).hexdigest();print(name,p.stat().st_size,h)
print('COUNT',len(rows),len(selected),total,skip)
