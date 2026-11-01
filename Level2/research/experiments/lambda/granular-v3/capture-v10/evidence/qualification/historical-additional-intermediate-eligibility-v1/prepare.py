"""Authorized finite old a796 compiler-intermediate eligibility, read-only originals."""
from pathlib import Path
import hashlib,importlib.util,json,os,stat,time
HERE=Path(__file__).resolve().parent;R=HERE.parents[2];Q=R/'evidence/qualification';PREFIX='evidence/build/output-role-candidate/a796dff3405a03e1bb96571604716621f306135f97da89aa98d93b5a7c4b1482/attempt-1/cargo-target';TARGET=1024**3
BASE=Q/'compiler-cache-s3-preservation-candidate-v3/cache_s3.py';GZIP=Q/'compiler-cache-gzip-s3-preservation-candidate-v3/gzip_cache.py'
def need(v,c):
 if not v:raise RuntimeError(c)
def digest(p):
 h=hashlib.sha256()
 with p.open('rb')as f:
  while b:=f.read(1024**2):h.update(b)
 return h.hexdigest()
def ref(p):return {'path':str(p.relative_to(R)),'bytes':p.stat().st_size,'sha256':digest(p)}
def safe(rel):
 p=Path(rel);need(not p.is_absolute()and '..'not in p.parts,'RELATIVE_PATH');p=R/p
 for a in [p,*p.parents]:need(not a.is_symlink(),'NO_SYMLINK')
 need(p.is_relative_to(R),'ROOT_SCOPE');return p
 def_unused=0
def state(p):
 s=p.lstat();return {'dev':s.st_dev,'inode':s.st_ino,'bytes':s.st_size,'allocated_bytes':s.st_blocks*512,'mode':s.st_mode,'uid':s.st_uid,'gid':s.st_gid,'nlink':s.st_nlink,'mtime_ns':s.st_mtime_ns,'ctime_ns':s.st_ctime_ns,'flags':getattr(s,'st_flags',0)}
def write(name,v):
 p=HERE/name
 with p.open('x')as f:json.dump(v,f,sort_keys=True,indent=2);f.write('\n');f.flush();os.fsync(f.fileno())
 return ref(p)
def load(p,name):s=importlib.util.spec_from_file_location(name,p);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
need(digest(BASE)=='f208a9fad9c9410d207e1a649ad895d3cddf31cbffedd933c5d073c4d03fca01'and digest(GZIP)=='3457956a55993642e443ecf59bf96400d8c07d8cf9562baeeccec4fc599e6ede','PINNED_GUARDS');m=load(BASE,'base_guards');g=load(GZIP,'batched_guards');oldp=Q/'historical-eight-intermediate-eligibility-v1/manifest.json';need(digest(oldp)=='a6468f13a3a0f6179549feeeacf6945deb4f5c51f813057a9a66c70c846088a1','OLD8_PIN');removed={x['path']for x in json.loads(oldp.read_bytes())['selection']}
runtime=json.loads(safe('python/calibration_epoch_runtime_binding.json').read_bytes());binding=json.loads(safe('python/calibration_epoch_binding.json').read_bytes());mapped={x['original']['path']:x['snapshot']for x in runtime['reference_map']};freeze_refs=[ref(safe('evidence/source/freeze.json')),mapped['evidence/source/freeze.json'],binding['previous_source_freeze_ref']];build_refs=[ref(safe('evidence/build/manifest.json')),mapped['evidence/build/manifest.json'],binding['previous_build_manifest_ref']]
for fr in freeze_refs+build_refs:need(ref(safe(fr['path']))==fr,'BOUND_CONTEXT_REFERENCE_CHANGED')
freezes=[json.loads(safe(fr['path']).read_bytes())for fr in freeze_refs];build_text=[safe(br['path']).read_text()for br in build_refs];protected_review=Q/'transparent-closed-text-fallback-plan-v7/root-review.json';protected=json.loads(protected_review.read_bytes())['protected_refs'];need(len(protected)==111,'PROTECTED111');protected_paths=set();protected_shas=set();protected_ids=set()
for pr in protected:
 p=safe(pr['path']);need(ref(p)==pr,'PROTECTED_BODY_CHANGED');s=p.lstat();protected_paths.add(str(p));protected_shas.add(pr['sha256']);protected_ids.add((s.st_dev,s.st_ino))
gates=[];gate_paths=set();gate_shas=set();gate_ids=set()
for p in sorted((R/'evidence/gates').glob('*.json')):
 if any(w in p.name.lower()for w in ('reserve','confirmation')):continue
 gate=json.loads(safe(str(p.relative_to(R))).read_bytes());receipt_path=gate.get('receipt_path')
 if not receipt_path:continue
 need(not any(part in ('reserve','confirmation','sealed-reserve')for part in Path(receipt_path).parts),'PROTECTED_GATE_RECEIPT');terminal=safe(receipt_path);need(digest(terminal)==gate['receipt_sha256'],'GATE_RECEIPT_CHANGED');receipt=json.loads(terminal.read_bytes());need(not receipt.get('sealed_receipt')and receipt.get('sensitivity')!='SEALED_RESERVE','SEALED_RECEIPT_REFUSED')
 for item in receipt.get('inputs',[])+receipt.get('outputs',[]):
  path=Path(item['path']);path=path if path.is_absolute()else R/path;gate_paths.add(str(path));gate_shas.add(item['sha256'])
  if path.exists():s=path.lstat();gate_ids.add((s.st_dev,s.st_ino))
 gates.append({'gate_ref':ref(p),'receipt_ref':ref(terminal)})
freeze_paths=set();freeze_shas=set();freeze_ids=set()
for freeze in freezes:
 for a in freeze['artifacts']:
  freeze_shas.add(a['sha256'])
  for name in [a['path'],a.get('archived_path')]:
   if not name:continue
   p=Path(name);p=p if p.is_absolute()else R/p;freeze_paths.add(str(p))
   # Stat only bodies already enumerated in genuine ordinary source manifests.
   if p.exists():s=p.lstat();freeze_ids.add((s.st_dev,s.st_ino))
rows=[];excluded=[]
for directory,dirs,files in os.walk(safe(PREFIX),followlinks=False):
 for name in dirs:need(not(Path(directory)/name).is_symlink(),'TARGET_DIRECTORY_SYMLINK')
 for name in files:
  p=Path(directory)/name;rel=str(p.relative_to(R))
  if p.suffix not in('.rlib','.rmeta','.o'):continue
  if rel in removed or name=='libsqlparser-2db30e10802f9fb4.rlib':excluded.append({'path':rel,'reason':'PRIOR8_OR_HASH_BOUND_PROBE'});continue
  before=state(p)
  if not(stat.S_ISREG(before['mode'])and not before['mode']&0o111 and before['uid']==os.getuid()and before['nlink']==1 and before['flags']==0 and 0<before['bytes']<=256*1024**2):continue
  safe(rel);identity=(before['dev'],before['inode'])
  if str(p)in freeze_paths|protected_paths|gate_paths or identity in freeze_ids|protected_ids|gate_ids or any(rel in text for text in build_text):excluded.append({'path':rel,'reason':'CURRENT_RETAINED_SOURCE_BUILD_GATE_OR_PROTECTED_PATH_INODE'});continue
  rows.append({'path':rel,'stat':before})
rows.sort(key=lambda r:(-r['stat']['allocated_bytes'],r['path']));top={str(n):{'files':min(n,len(rows)),'cumulative_allocated_bytes':sum(r['stat']['allocated_bytes']for r in rows[:n])}for n in (32,64,128,256)};selection=[];total=0
for row in rows[:256]:
 selection.append(row);total+=row['stat']['allocated_bytes']
 if total>=TARGET:break
sizing={'status':'METADATA_ONLY_CAPACITY_SIZING_NOT_RECLAIM_AUTHORITY','candidate_count':len(rows),'top_capacity':top,'selected_count':len(selection),'selected_allocated_bytes':total,'target_bytes':TARGET,'target_reached':total>=TARGET,'selection':selection,'exclusions':excluded,'prior8_manifest_ref':ref(oldp),'notes':['Exact old a796 target only; no source/qualified executable/dataset/cache policy change.','Allocation is a current observed gauge, not immutable file identity.']};sizing_ref=write('sizing.json',sizing)
need(total>=TARGET,'TARGET_NOT_REACHED_WITHIN_256_METADATA_REPORT_RETAINED');g.quiet_batched([safe(row['path'])for row in selection]);result=[];hashes=freeze_shas|protected_shas|gate_shas
for row in selection:
 p=safe(row['path']);before=state(p);need({k:v for k,v in before.items()if k!='allocated_bytes'}=={k:v for k,v in row['stat'].items()if k!='allocated_bytes'},'IDENTITY_DRIFT_BEFORE_HASH');sha=digest(p);after=state(p);need({k:v for k,v in before.items()if k!='allocated_bytes'}=={k:v for k,v in after.items()if k!='allocated_bytes'},'IDENTITY_DRIFT_AFTER_HASH');need(sha not in hashes and not any(sha in text for text in build_text),'SOURCE_BUILD_GATE_PROTECTED_HASH_OVERLAP');result.append({'path':row['path'],'sha256':sha,'stat':after,'lsof_closed_in_initial_batch_check':True,'observed_allocation_before_hash':before['allocated_bytes']})
g.quiet_batched([safe(row['path'])for row in result])
for row in result:need({k:v for k,v in state(safe(row['path'])).items()if k!='allocated_bytes'}=={k:v for k,v in row['stat'].items()if k!='allocated_bytes'},'FINAL_IDENTITY_DRIFT')
for fr in freeze_refs+build_refs:need(ref(safe(fr['path']))==fr,'FINAL_CONTEXT_REFERENCE_CHANGED')
for pr in protected:need(ref(safe(pr['path']))==pr,'FINAL_PROTECTED_CHANGED')
for gr in gates:
 for k in ('gate_ref','receipt_ref'):need(ref(safe(gr[k]['path']))==gr[k],'FINAL_GATE_CHANGED')
value={'schema_version':1,'status':'ADDITIONAL_FINITE_OLD_COMPILER_SUBSET_ELIGIBLE_NOT_PRESERVATION_OR_RECLAIM_AUTHORITY','selection':result,'files':len(result),'gross_allocated_bytes':sum(x['stat']['allocated_bytes']for x in result),'sizing_ref':sizing_ref,'source_freeze_checks':[{'ref':fr,'artifact_count':len(f['artifacts']),'selected_path_inode_or_sha_overlaps':0}for fr,f in zip(freeze_refs,freezes)],'build_refs':build_refs,'protected_review_ref':ref(protected_review),'protected_refs_checked':111,'active_gate_checks':gates,'prior8_excluded_ref':ref(oldp),'all_originals_retained':True,'remote_preservation':'NOT_PERFORMED; lossless S3 preservation and actual fresh full-read SHA/restore proof required before any future separately root-reviewed reclaim','limits':['No global historical absence claim; immutable historical references remain restoration obligations.','No source validators, SDK, lease, deletion, dataset access or scope beyond this historical Cargo target.','Fresh preservation/reclaim requires full source/protected/liveness/identity checks and separate reviews; no future tool or approval is minted.']};manifest_ref=write('manifest.json',value);print(json.dumps({'status':value['status'],'manifest_ref':manifest_ref,'sizing_ref':sizing_ref,'files':len(result),'allocated_bytes':value['gross_allocated_bytes'],'top_capacity':top}))
