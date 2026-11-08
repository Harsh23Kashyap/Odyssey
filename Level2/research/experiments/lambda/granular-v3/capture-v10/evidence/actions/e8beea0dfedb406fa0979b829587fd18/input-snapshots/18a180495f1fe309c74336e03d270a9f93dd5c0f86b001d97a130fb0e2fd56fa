"""Preserve every loose object in a fully decoded pack before dropping exact duplicate encodings."""
from pathlib import Path
import hashlib,json,os,re,shutil,subprocess,sys,time
r=Path(__file__).resolve().parents[1];repo=r.parents[5];q=r/'Q/git-loose-object-storage-recovery-v2';odb=repo/'.git/objects';pd=odb/'pack'
sys.path.insert(0,str(r/'python'));from actions import atomic_create_json

def git(*a,**kw):return subprocess.run(['git',*a],cwd=repo,check=True,**kw)
def out(*a):return git(*a,capture_output=True,text=True).stdout.strip()
def sha(p):
 h=hashlib.sha256()
 with p.open('rb') as f:
  for x in iter(lambda:f.read(1024**2),b''):h.update(x)
 return h.hexdigest()
def state():return {'head':out('rev-parse','HEAD'),'branch':out('symbolic-ref','HEAD'),'refs':out('for-each-ref','--format=%(refname) %(objectname)'),'index':hashlib.sha256(git('ls-files','--stage','-z',capture_output=True).stdout).hexdigest(),'reflogs':{str(p.relative_to(repo)):sha(p) for p in (repo/'.git/logs').rglob('*') if p.is_file()}}
def guards():
 assert not os.environ.get('GIT_ALTERNATE_OBJECT_DIRECTORIES') and not (odb/'info/alternates').exists()
 for p in [repo/'.git/index.lock',repo/'.git/gc.pid',pd/'multi-pack-index',pd/'multi-pack-index.d']:assert not p.exists(),str(p)
 assert not list(pd.glob('*.keep')) and not list(pd.glob('*.promisor'))
assert out('branch','--show-current')=='codex/lambda-granular-v3-r10';guards();q.mkdir();before=state();rows=[]
for d in odb.iterdir():
 if d.is_dir() and not d.is_symlink() and re.fullmatch('[0-9a-f]{2}',d.name):
  for p in d.iterdir():
   if re.fullmatch('[0-9a-f]{38}',p.name):
    s=p.stat();assert p.is_file() and not p.is_symlink() and s.st_nlink==1
    rows.append({'oid':d.name+p.name,'path':str(p.relative_to(repo)),'bytes':s.st_size,'allocated_bytes':s.st_blocks*512,'sha256':sha(p)})
assert 0<len(rows)<10000;rows.sort(key=lambda x:x['oid']);ids=''.join(x['oid']+'\n' for x in rows)
meta=git('cat-file','--batch-check',input=ids,capture_output=True,text=True).stdout.splitlines();assert len(meta)==len(rows)
for row,line in zip(rows,meta):
 a=line.split();assert len(a)==3 and a[0]==row['oid'];row.update(type=a[1],object_bytes=int(a[2]))
atomic_create_json(q/'before.json',{'state':before,'objects':rows,'free_bytes':shutil.disk_usage(repo).free});(q/'object-ids.txt').write_text(ids)
res=git('pack-objects','--threads=2','--window-memory=64m','--depth=50',str(pd/'pack'),input=ids,capture_output=True,text=True,timeout=1800);pid=res.stdout.strip();assert re.fullmatch('[0-9a-f]{40}',pid);pack=pd/('pack-'+pid+'.pack');idx=pack.with_suffix('.idx')
git('index-pack','--verify','--strict',str(pack),capture_output=True,timeout=1800)
view=q/'isolated-view';(view/'pack').mkdir(parents=True);os.link(pack,view/'pack'/pack.name);os.link(idx,view/'pack'/idx.name)
env={**os.environ,'GIT_OBJECT_DIRECTORY':str(view),'GIT_ALTERNATE_OBJECT_DIRECTORIES':'','GIT_NO_LAZY_FETCH':'1'}
with (q/'object-ids.txt').open('rb') as inp,(q/'decode.stderr.log').open('xb') as err:
 c=subprocess.Popen(['git','cat-file','--batch'],cwd=repo,env=env,stdin=inp,stdout=subprocess.PIPE,stderr=err)
 for row in rows:
  a=c.stdout.readline().split();assert len(a)==3 and a[0].decode()==row['oid'] and a[1].decode()==row['type'] and int(a[2])==row['object_bytes'];remaining=row['object_bytes'];h=hashlib.sha1((row['type']+' '+str(remaining)+'\0').encode())
  while remaining:
   b=c.stdout.read(min(1024**2,remaining));assert b;remaining-=len(b);h.update(b)
  assert c.stdout.read(1)==b'\n' and h.hexdigest()==row['oid']
 assert c.stdout.read(1)==b'' and c.wait(timeout=60)==0
shutil.rmtree(view)
def check_state():
 current=state()
 for k in ['head','branch','index','reflogs']:assert current[k]==before[k],k
 def refs(x):return {s for s in x.splitlines() if not s.startswith('refs/codex/turn-diffs/')}
 assert refs(current['refs'])==refs(before['refs'])
check_state();guards();new=[{'path':str(p.relative_to(repo)),'bytes':p.stat().st_size,'sha256':sha(p)} for p in [pack,idx]]
assert sum(x['bytes'] for x in new)<sum(x['allocated_bytes'] for x in rows),'NO_STORAGE_GAIN_ORIGINALS_RETAINED'
for x in rows:
 p=repo/x['path'];assert p.is_file() and not p.is_symlink() and p.stat().st_size==x['bytes'] and sha(p)==x['sha256']
atomic_create_json(q/'verified-before-removal.json',{'status':'ALL_LOOSE_OBJECTS_INDEPENDENTLY_DECODED','objects':rows,'new_encodings':new,'before_state':before,'logical_objects_deleted':False});free=shutil.disk_usage(repo).free
guards();check_state()
for x in rows:
 p=repo/x['path'];assert sha(p)==x['sha256'];p.unlink()
check_state()
for x in new:assert sha(repo/x['path'])==x['sha256']
after=git('cat-file','--batch-check',input=ids,capture_output=True,text=True).stdout.splitlines();assert after==meta
result={'status':'EXACT_VERIFIED_DUPLICATE_LOOSE_ENCODINGS_REMOVED','object_count':len(rows),'loose_allocated_bytes_removed':sum(x['allocated_bytes'] for x in rows),'new_pack_bytes':sum(x['bytes'] for x in new),'free_bytes_before_removal':free,'free_bytes_after':shutil.disk_usage(repo).free,'logical_objects_deleted':False,'user_refs_head_index_reflogs_unchanged':True,'codex_checkpoint_refs_may_advance':True,'query_invoked':False,'reserve_access':False};atomic_create_json(q/'result.json',result);print(json.dumps(result))
