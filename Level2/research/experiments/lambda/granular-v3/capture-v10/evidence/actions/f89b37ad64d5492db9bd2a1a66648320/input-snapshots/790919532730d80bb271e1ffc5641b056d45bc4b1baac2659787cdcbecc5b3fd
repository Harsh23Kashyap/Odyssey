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

def storage_guards():
 assert not os.environ.get('GIT_ALTERNATE_OBJECT_DIRECTORIES') and not (odb/'info/alternates').exists()
 for p in (repo/'.git/index.lock',repo/'.git/gc.pid',pd/'multi-pack-index',pd/'multi-pack-index.d'):assert not p.exists(),str(p)
 assert not list(pd.glob('*.keep')) and not list(pd.glob('*.promisor'))
storage_guards()

original=q
q=r/'Q/git-full-pack-storage-recovery-continuation-v2';q.mkdir()
b=json.loads((original/'before.json').read_text());before=b['state'];old=b['old_encodings']
catalog=(original/'object-catalog.txt').read_text();rows={}
for line in catalog.splitlines():
 a=line.split();rows[a[0]]={'oid':a[0],'type':a[1],'object_bytes':int(a[2])}
ordered=[rows[k] for k in sorted(rows)]
(q/'object-ids.txt').write_bytes((original/'object-ids.txt').read_bytes())
pid='20691f9443decc58bfabbaaa779b77b781fd21be';pack=pd/('pack-'+pid+'.pack');idx=pack.with_suffix('.idx');start=time.monotonic_ns()
def verified_state():
 current=state()
 for key in ('head','branch','index_staged_catalog_sha256','reflog_sha256'):assert current[key]==before[key],key
 def user_refs(x):return {line for line in x.splitlines() if not line.startswith('refs/codex/turn-diffs/')}
 assert user_refs(current['refs'])==user_refs(before['refs']),'NON_CODEX_REFS_CHANGED'
 return current
atomic_create_json(q/'started-context.json',{'original_before':b,'current_state':verified_state(),'allowed_change':'Only Codex app turn-diff checkpoint refs may change; preserve all newly created loose objects and current refs.'})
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
shutil.rmtree(view);verified_state()
new_files=[x for x in pd.glob('pack-'+pid+'.*') if x.suffix in ('.pack','.idx','.rev','.bitmap','.mtimes')]
new=[{'path':str(x.relative_to(repo)),'bytes':x.stat().st_size,'sha256':sha(x)} for x in new_files]
obsolete=[x for x in old if x['path'] not in {n['path'] for n in new}]
assert sum(x['bytes'] for x in new)<sum(x['bytes'] for x in obsolete),'NO_STORAGE_GAIN_KEEP_ALL_ORIGINALS'
for x in old:
 path=repo/x['path'];assert path.is_file() and path.stat().st_size==x['bytes'] and sha(path)==x['sha256']
verified={'schema':'git-full-pack-storage-verified-v1','campaign_id':'lambda-granular-v3-capture-r10','status':'EVERY_KNOWN_OBJECT_INDEPENDENTLY_DECODED_BEFORE_DUPLICATE_REMOVAL','before_state':before,'object_count':len(rows),'decoded_bytes':total,'new_encodings':new,'obsolete_exact_encodings':obsolete,'logical_objects_deleted':False,'history_rewritten':False,'reflogs_expired':False,'query_invoked':False,'reserve_access':False}
atomic_create_json(q/'verified-before-removal.json',verified)
# Only the exact old encodings are removed after full independent object decoding.
storage_guards()
free_before=shutil.disk_usage(repo).free
atomic_create_json(q/'removal-started.json',{'status':'STARTED','files':obsolete,'all_object_contents_independently_verified':True})
for x in obsolete:
 path=repo/x['path'];assert path.is_file() and sha(path)==x['sha256'];path.unlink()
fd=os.open(pd,os.O_RDONLY);os.fsync(fd);os.close(fd)
run('update-server-info',stdout=subprocess.PIPE,stderr=subprocess.PIPE)
verified_state()
for x in new:assert (repo/x['path']).is_file() and sha(repo/x['path'])==x['sha256']
after=run('cat-file','--batch-all-objects','--batch-check','--unordered',stdout=subprocess.PIPE,text=True).stdout
assert set(catalog.splitlines()).issubset(set(after.splitlines())),'ORIGINAL_OBJECT_CATALOG_LOST'
result={'schema':'git-full-pack-storage-recovery-result-v1','campaign_id':'lambda-granular-v3-capture-r10','status':'ALL_GIT_OBJECTS_PRESERVED_AND_DUPLICATE_PACK_ENCODINGS_REMOVED','object_count':len(rows),'decoded_bytes':total,'old_encoding_bytes':sum(x['bytes'] for x in obsolete),'new_encoding_bytes':sum(x['bytes'] for x in new),'encoding_bytes_saved':sum(x['bytes'] for x in obsolete)-sum(x['bytes'] for x in new),'free_bytes_before_removal':free_before,'free_bytes_after':shutil.disk_usage(repo).free,'user_refs_head_staged_index_reflogs_unchanged':True,'codex_turn_diff_refs_may_advance':True,'logical_objects_deleted':False,'working_files_modified':False,'history_rewritten':False,'reflogs_expired':False,'query_invoked':False,'reserve_access':False}
atomic_create_json(q/'result.json',result);print(json.dumps(result))
