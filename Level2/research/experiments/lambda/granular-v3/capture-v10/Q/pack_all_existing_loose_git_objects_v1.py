"""Create and verify a compact copy of every existing loose Git object; no pruning."""
from pathlib import Path
import hashlib,json,os,re,shutil,subprocess,sys,time
r=Path(__file__).resolve().parents[1];repo=r.parents[5];q=r/'Q/git-loose-object-storage-recovery-v1'
sys.path.insert(0,str(r/'python'));from actions import atomic_create_json

def git(*a,**kw):return subprocess.run(['git',*a],cwd=repo,check=True,**kw)
def output(*a):return git(*a,stdout=subprocess.PIPE,text=True).stdout.strip()
def sha(path):
 h=hashlib.sha256()
 with path.open('rb') as f:
  for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
 return h.hexdigest()
def state():
 p=repo/'.git/index';return {'head':output('rev-parse','HEAD'),'branch':output('symbolic-ref','HEAD'),'refs':output('for-each-ref','--format=%(refname) %(objectname)'),'index_sha256':sha(p) if p.exists() else None}
assert Path(output('rev-parse','--absolute-git-dir'))==repo/'.git'
assert output('branch','--show-current')=='codex/lambda-granular-v3-r10'
for path in (repo/'.git/index.lock',repo/'.git/gc.pid'):assert not path.exists(),str(path)
q.mkdir();before=state();rows=[];objects=repo/'.git/objects'
for folder in sorted(objects.iterdir()):
 if folder.is_dir() and not folder.is_symlink() and re.fullmatch('[0-9a-f]{2}',folder.name):
  for p in sorted(folder.iterdir()):
   if re.fullmatch('[0-9a-f]{38}',p.name):
    s=p.stat();assert p.is_file() and not p.is_symlink() and s.st_nlink==1
    rows.append({'oid':folder.name+p.name,'path':str(p.relative_to(repo)),'bytes':s.st_size,'allocated_bytes':s.st_blocks*512,'sha256_of_loose_encoding':sha(p)})
assert 0<len(rows)<10000
ids=''.join(x['oid']+'\n' for x in rows)
meta=git('cat-file','--batch-check',input=ids,stdout=subprocess.PIPE,text=True).stdout
known={}
for line in meta.splitlines():
 a=line.split();assert len(a)==3 and a[1]!='missing';known[a[0]]={'type':a[1],'object_bytes':int(a[2])}
assert set(known)=={x['oid'] for x in rows}
for row in rows:row.update(known[row['oid']])
atomic_create_json(q/'before.json',{'schema':'git-loose-storage-before-v1','campaign_id':'lambda-granular-v3-capture-r10','state':before,'objects':rows,'free_bytes':shutil.disk_usage(repo).free,'count_objects':output('count-objects','-v')})
(q/'object-ids.txt').write_text(ids)
(q/'object-metadata.txt').write_text(meta)
# Explicit IDs include unreachable objects. No --revs, GC, expiry or deletion.
result=git('pack-objects','--threads=2','--window-memory=64m','--depth=50',str(objects/'pack/pack'),input=ids,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,timeout=1800)
(q/'pack.stderr.log').write_text(result.stderr);pack_sha=result.stdout.strip();assert re.fullmatch('[0-9a-f]{40}',pack_sha)
pack=objects/'pack'/f'pack-{pack_sha}.pack';idx=pack.with_suffix('.idx');assert pack.is_file() and idx.is_file()
verify=git('index-pack','--verify','--strict',str(pack),stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,timeout=1800)
(q/'index-verify.stdout.log').write_text(verify.stdout);(q/'index-verify.stderr.log').write_text(verify.stderr)
catalog=git('verify-pack','-v',str(idx),stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,timeout=1800)
(q/'pack-catalog.txt').write_text(catalog.stdout);(q/'pack-catalog.stderr.log').write_text(catalog.stderr)
packed={}
for line in catalog.stdout.splitlines():
 a=line.split()
 if len(a)>=5 and re.fullmatch('[0-9a-f]{40}',a[0]):packed[a[0]]={'type':a[1],'object_bytes':int(a[2])}
assert all(packed.get(oid)==data for oid,data in known.items()),'PACK_OBJECT_COVERAGE'
for row in rows:
 p=repo/row['path'];assert p.is_file() and p.stat().st_size==row['bytes'] and sha(p)==row['sha256_of_loose_encoding']
assert state()==before,'REFS_HEAD_OR_INDEX_CHANGED'
dry=git('prune-packed','--dry-run',stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
(q/'prune-packed-preview.txt').write_text(dry.stdout);(q/'prune-packed-preview.stderr.log').write_text(dry.stderr)
result={'schema':'git-loose-object-pack-verification-v1','campaign_id':'lambda-granular-v3-capture-r10','status':'ALL_ORIGINAL_OBJECTS_VERIFIED_IN_NEW_PACK_NO_PRUNING','before_state':before,'object_count':len(rows),'loose_allocated_bytes':sum(x['allocated_bytes'] for x in rows),'new_pack':{'path':str(pack.relative_to(repo)),'bytes':pack.stat().st_size,'sha256':sha(pack)},'new_index':{'path':str(idx.relative_to(repo)),'bytes':idx.stat().st_size,'sha256':sha(idx)},'new_pack_catalog_object_count':len(packed),'all_planned_objects_present':True,'all_original_loose_files_retained':True,'refs_head_index_unchanged':True,'reflogs_expired':False,'history_rewritten':False,'working_files_modified':False,'pruning_performed':False,'query_invoked':False,'reserve_access':False,'free_bytes_after_pack_creation':shutil.disk_usage(repo).free}
atomic_create_json(q/'verified-pack.json',result);print(json.dumps(result))
