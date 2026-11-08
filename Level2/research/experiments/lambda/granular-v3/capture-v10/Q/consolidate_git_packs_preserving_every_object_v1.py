"""Consolidate Git storage while retaining every known object, including unreachable ones."""
from pathlib import Path
import hashlib,json,os,re,shutil,subprocess,sys,time
r=Path(__file__).resolve().parents[1];repo=r.parents[5];q=r/'Q/git-full-pack-storage-recovery-v1';odb=repo/'.git/objects';pd=odb/'pack'
sys.path.insert(0,str(r/'python'));from actions import atomic_create_json

def run(*a,**kw):return subprocess.run(['git',*a],cwd=repo,check=True,**kw)
def out(*a):return run(*a,stdout=subprocess.PIPE,text=True).stdout.strip()
def sha(p):
 h=hashlib.sha256()
 with p.open('rb') as f:
  for x in iter(lambda:f.read(1024**2),b''):h.update(x)
 return h.hexdigest()
def state():
 staged=run('ls-files','--stage','-z',stdout=subprocess.PIPE).stdout
 logs={str(p.relative_to(repo)):sha(p) for p in (repo/'.git/logs').rglob('*') if p.is_file()}
 return {'head':out('rev-parse','HEAD'),'branch':out('symbolic-ref','HEAD'),'refs':out('for-each-ref','--format=%(refname) %(objectname)'),'index_staged_catalog_sha256':hashlib.sha256(staged).hexdigest(),'reflog_sha256':logs}
assert Path(out('rev-parse','--absolute-git-dir'))==repo/'.git'
assert out('branch','--show-current')=='codex/lambda-granular-v3-r10'
assert not os.environ.get('GIT_ALTERNATE_OBJECT_DIRECTORIES') and not (odb/'info/alternates').exists()
for p in (repo/'.git/index.lock',repo/'.git/gc.pid',pd/'multi-pack-index',pd/'multi-pack-index.d'):assert not p.exists(),str(p)
assert not list(pd.glob('*.keep')) and not list(pd.glob('*.promisor'))
q.mkdir();before=state();old=[]
for p in sorted(pd.iterdir()):
 if re.fullmatch(r'pack-[0-9a-f]{40}\.(pack|idx|rev|bitmap|mtimes)',p.name):
  assert p.is_file() and not p.is_symlink();s=p.stat();old.append({'path':str(p.relative_to(repo)),'bytes':s.st_size,'allocated_bytes':s.st_blocks*512,'sha256':sha(p)})
assert 0<len(old)<100 and sum(x['bytes'] for x in old)<24*1024**3
assert shutil.disk_usage(repo).free>sum(x['bytes'] for x in old)+128*1024**2
catalog=run('cat-file','--batch-all-objects','--batch-check','--unordered',stdout=subprocess.PIPE,text=True).stdout
rows={}
for line in catalog.splitlines():
 a=line.split();assert len(a)==3 and re.fullmatch('[0-9a-f]{40}',a[0]);assert a[0] not in rows
 rows[a[0]]={'oid':a[0],'type':a[1],'object_bytes':int(a[2])}
assert 0<len(rows)<500000
ordered=[rows[k] for k in sorted(rows)];ids=''.join(x['oid']+'\n' for x in ordered)
(q/'object-catalog.txt').write_text(catalog);(q/'object-ids.txt').write_text(ids)
atomic_create_json(q/'before.json',{'schema':'git-full-pack-storage-before-v1','campaign_id':'lambda-granular-v3-capture-r10','state':before,'index_raw_sha256':sha(repo/'.git/index'),'old_encodings':old,'object_count':len(rows),'expanded_bytes':sum(x['object_bytes'] for x in ordered),'free_bytes':shutil.disk_usage(repo).free,'all_known_objects_including_unreachable':True})
start=time.monotonic_ns()
p=run('pack-objects','--threads=2','--window=50','--window-memory=512m','--depth=50','--max-pack-size=32g',str(pd/'pack'),input=ids,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,timeout=3600)
(q/'pack.stderr.log').write_text(p.stderr);packids=p.stdout.split();assert len(packids)==1 and re.fullmatch('[0-9a-f]{40}',packids[0]);pid=packids[0]
pack=pd/('pack-'+pid+'.pack');idx=pack.with_suffix('.idx');assert pack.is_file() and idx.is_file()
strict=run('index-pack','--verify','--strict',str(pack),stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,timeout=3600)
(q/'strict-index.stdout.log').write_text(strict.stdout);(q/'strict-index.stderr.log').write_text(strict.stderr)
view=q/'isolated-object-view';(view/'pack').mkdir(parents=True);os.link(pack,view/'pack'/pack.name);os.link(idx,view/'pack'/idx.name)
env={**os.environ,'GIT_OBJECT_DIRECTORY':str(view),'GIT_ALTERNATE_OBJECT_DIRECTORIES':'','GIT_NO_LAZY_FETCH':'1'};total=0
with (q/'object-ids.txt').open('rb') as inp,(q/'isolated-decode.stderr.log').open('xb') as err:
 child=subprocess.Popen(['git','cat-file','--batch'],cwd=repo,env=env,stdin=inp,stdout=subprocess.PIPE,stderr=err);assert child.stdout
 for number,row in enumerate(ordered,1):
  a=child.stdout.readline().rstrip(b'\n').split();assert len(a)==3 and a[0].decode()==row['oid'] and a[1].decode()==row['type'] and int(a[2])==row['object_bytes']
  h=hashlib.sha1((row['type']+' '+str(row['object_bytes'])+'\0').encode());remaining=row['object_bytes']
  while remaining:
   chunk=child.stdout.read(min(1024**2,remaining));assert chunk;h.update(chunk);remaining-=len(chunk)
  assert child.stdout.read(1)==b'\n' and h.hexdigest()==row['oid'];total+=row['object_bytes']
  if number%5000==0:
   with (q/'decode-progress.jsonl').open('a') as f:f.write(json.dumps({'objects':number,'decoded_bytes':total,'elapsed_ns':time.monotonic_ns()-start})+'\n')
 assert child.stdout.read(1)==b'' and child.wait(timeout=60)==0
shutil.rmtree(view);assert state()==before
new_files=[x for x in pd.glob('pack-'+pid+'.*') if x.suffix in ('.pack','.idx','.rev','.bitmap','.mtimes')]
new=[{'path':str(x.relative_to(repo)),'bytes':x.stat().st_size,'sha256':sha(x)} for x in new_files]
obsolete=[x for x in old if x['path'] not in {n['path'] for n in new}]
assert sum(x['bytes'] for x in new)<sum(x['bytes'] for x in obsolete),'NO_STORAGE_GAIN_KEEP_ALL_ORIGINALS'
for x in old:
 path=repo/x['path'];assert path.is_file() and path.stat().st_size==x['bytes'] and sha(path)==x['sha256']
verified={'schema':'git-full-pack-storage-verified-v1','campaign_id':'lambda-granular-v3-capture-r10','status':'EVERY_KNOWN_OBJECT_INDEPENDENTLY_DECODED_BEFORE_DUPLICATE_REMOVAL','before_state':before,'object_count':len(rows),'decoded_bytes':total,'new_encodings':new,'obsolete_exact_encodings':obsolete,'logical_objects_deleted':False,'history_rewritten':False,'reflogs_expired':False,'query_invoked':False,'reserve_access':False}
atomic_create_json(q/'verified-before-removal.json',verified)
# Only the exact old encodings are removed after full independent object decoding.
free_before=shutil.disk_usage(repo).free
atomic_create_json(q/'removal-started.json',{'status':'STARTED','files':obsolete,'all_object_contents_independently_verified':True})
for x in obsolete:
 path=repo/x['path'];assert path.is_file() and sha(path)==x['sha256'];path.unlink()
fd=os.open(pd,os.O_RDONLY);os.fsync(fd);os.close(fd)
run('update-server-info',stdout=subprocess.PIPE,stderr=subprocess.PIPE)
assert state()==before
for x in new:assert (repo/x['path']).is_file() and sha(repo/x['path'])==x['sha256']
after=run('cat-file','--batch-all-objects','--batch-check','--unordered',stdout=subprocess.PIPE,text=True).stdout
assert set(after.splitlines())==set(catalog.splitlines()),'FINAL_OBJECT_CATALOG_CHANGED'
result={'schema':'git-full-pack-storage-recovery-result-v1','campaign_id':'lambda-granular-v3-capture-r10','status':'ALL_GIT_OBJECTS_PRESERVED_AND_DUPLICATE_PACK_ENCODINGS_REMOVED','object_count':len(rows),'decoded_bytes':total,'old_encoding_bytes':sum(x['bytes'] for x in obsolete),'new_encoding_bytes':sum(x['bytes'] for x in new),'encoding_bytes_saved':sum(x['bytes'] for x in obsolete)-sum(x['bytes'] for x in new),'free_bytes_before_removal':free_before,'free_bytes_after':shutil.disk_usage(repo).free,'refs_head_staged_index_reflogs_unchanged':True,'logical_objects_deleted':False,'working_files_modified':False,'history_rewritten':False,'reflogs_expired':False,'query_invoked':False,'reserve_access':False}
atomic_create_json(q/'result.json',result);print(json.dumps(result))
