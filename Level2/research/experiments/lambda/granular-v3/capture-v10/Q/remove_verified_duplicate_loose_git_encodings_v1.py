"""Remove only loose Git encodings whose complete packed contents were verified."""
from pathlib import Path
import hashlib,json,re,shlex,shutil,subprocess,sys
r=Path(__file__).resolve().parents[1];repo=r.parents[5];q=r/'Q/git-loose-object-storage-recovery-v1'
sys.path.insert(0,str(r/'python'));from actions import atomic_create_json
b=json.loads((q/'before.json').read_bytes());v=json.loads((q/'verified-pack.json').read_bytes())
assert v['status']=='ALL_ORIGINAL_OBJECTS_INDEPENDENTLY_DECODED_FROM_NEW_PACK_NO_PRUNING' and v['object_count']==len(b['objects'])
def sha(p):
 h=hashlib.sha256()
 with p.open('rb') as f:
  for x in iter(lambda:f.read(1024**2),b''):h.update(x)
 return h.hexdigest()
def out(*a):return subprocess.check_output(['git',*a],cwd=repo,text=True).strip()
def state():return {'head':out('rev-parse','HEAD'),'branch':out('symbolic-ref','HEAD'),'refs':out('for-each-ref','--format=%(refname) %(objectname)'),'index_sha256':sha(repo/'.git/index')}
assert state()==b['state']
for field in ('new_pack','new_index'):
 x=v[field];p=repo/x['path'];assert p.is_file() and p.stat().st_size==x['bytes'] and sha(p)==x['sha256']
planned={x['path'] for x in b['objects']};preview=out('prune-packed','--dry-run');observed=set()
for line in preview.splitlines():
 a=shlex.split(line);assert len(a)==3 and a[:2]==['rm','-f'];observed.add(a[2])
assert observed==planned,(len(observed),len(planned))
for x in b['objects']:
 p=repo/x['path'];assert p.is_file() and not p.is_symlink() and sha(p)==x['sha256_of_loose_encoding']
free=shutil.disk_usage(repo).free
atomic_create_json(q/'prune-started.json',{'schema':'verified-git-duplicate-encoding-removal-v1','campaign_id':'lambda-granular-v3-capture-r10','status':'STARTED','exact_object_count':len(planned),'all_objects_already_independently_verified_in_pack':True,'free_bytes_before':free,'logical_objects_deleted':False})
subprocess.run(['git','prune-packed','--quiet'],cwd=repo,check=True,timeout=300)
assert all(not (repo/x).exists() for x in planned)
assert state()==b['state']
check=subprocess.run(['git','cat-file','--batch-check'],cwd=repo,input=''.join(x['oid']+'\n' for x in b['objects']),text=True,stdout=subprocess.PIPE,check=True)
expected={x['oid']:(x['type'],x['object_bytes']) for x in b['objects']}
for line in check.stdout.splitlines():
 a=line.split();assert len(a)==3 and (a[1],int(a[2]))==expected[a[0]]
assert len(check.stdout.splitlines())==len(expected)
for field in ('new_pack','new_index'):assert sha(repo/v[field]['path'])==v[field]['sha256']
res={'schema':'verified-git-duplicate-encoding-removal-v1','campaign_id':'lambda-granular-v3-capture-r10','status':'ONLY_VERIFIED_DUPLICATE_LOOSE_ENCODINGS_REMOVED_ALL_OBJECTS_PRESERVED','object_count':len(expected),'loose_allocated_bytes_removed':sum(x['allocated_bytes'] for x in b['objects']),'free_bytes_before':free,'free_bytes_after':shutil.disk_usage(repo).free,'refs_head_index_unchanged':True,'logical_objects_deleted':False,'history_rewritten':False,'reflogs_expired':False,'working_files_changed':False,'query_invoked':False,'reserve_access':False}
atomic_create_json(q/'prune-terminal.json',res);print(json.dumps(res))
