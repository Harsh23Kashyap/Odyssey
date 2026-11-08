"""Independently decode every planned object using only the newly created pack."""
from pathlib import Path
import hashlib,json,os,re,shutil,subprocess,sys,time
r=Path(__file__).resolve().parents[1];repo=r.parents[5];q=r/'Q/git-loose-object-storage-recovery-v1';d=json.loads((q/'before.json').read_bytes());pid='8af2192a85e8b477c5b3f2f77767edbf6a3087e3'
sys.path.insert(0,str(r/'python'));from actions import atomic_create_json

def gitout(*a):return subprocess.check_output(['git',*a],cwd=repo,text=True).strip()
def sha(p):
 h=hashlib.sha256()
 with p.open('rb') as f:
  for x in iter(lambda:f.read(1024*1024),b''):h.update(x)
 return h.hexdigest()
def state():return {'head':gitout('rev-parse','HEAD'),'branch':gitout('symbolic-ref','HEAD'),'refs':gitout('for-each-ref','--format=%(refname) %(objectname)'),'index_sha256':sha(repo/'.git/index')}
assert state()==d['state']
pack=repo/'.git/objects/pack'/('pack-'+pid+'.pack');idx=pack.with_suffix('.idx')
subprocess.run(['git','index-pack','--verify','--strict',str(pack)],cwd=repo,check=True,timeout=1800)
view=q/'isolated-object-view';(view/'pack').mkdir(parents=True)
os.link(pack,view/'pack'/pack.name);os.link(idx,view/'pack'/idx.name)
env={**os.environ,'GIT_OBJECT_DIRECTORY':str(view),'GIT_ALTERNATE_OBJECT_DIRECTORIES':'','GIT_NO_LAZY_FETCH':'1'}
progress=q/'isolated-decode-progress.jsonl';start=time.monotonic_ns();total=0
with (q/'object-ids.txt').open('rb') as inp,(q/'isolated-decode.stderr.log').open('xb') as err:
 child=subprocess.Popen(['git','cat-file','--batch'],cwd=repo,env=env,stdin=inp,stdout=subprocess.PIPE,stderr=err)
 assert child.stdout
 for number,row in enumerate(d['objects'],1):
  header=child.stdout.readline();parts=header.rstrip(b'\n').split();assert len(parts)==3 and parts[0].decode()==row['oid']
  typ=parts[1].decode();size=int(parts[2]);assert typ==row['type'] and size==row['object_bytes']
  h=hashlib.sha1((typ+' '+str(size)+'\0').encode());remaining=size
  while remaining:
   chunk=child.stdout.read(min(1024**2,remaining));assert chunk,'SHORT_PACKED_OBJECT';h.update(chunk);remaining-=len(chunk)
  assert child.stdout.read(1)==b'\n' and h.hexdigest()==row['oid'],'PACKED_CONTENT_IDENTITY'
  total+=size
  if number%100==0:
   with progress.open('a') as f:f.write(json.dumps({'objects':number,'decoded_bytes':total,'elapsed_ns':time.monotonic_ns()-start})+'\n')
 assert child.stdout.read(1)==b'';assert child.wait(timeout=60)==0
for row in d['objects']:
 p=repo/row['path'];assert p.is_file() and p.stat().st_size==row['bytes'] and sha(p)==row['sha256_of_loose_encoding']
assert state()==d['state']
# Only the two temporary hardlinks are removed; the verified pack stays in Git.
shutil.rmtree(view)
preview=subprocess.check_output(['git','prune-packed','--dry-run'],cwd=repo,text=True)
(q/'prune-packed-preview.txt').write_text(preview)
result={'schema':'git-loose-object-isolated-pack-verification-v1','campaign_id':'lambda-granular-v3-capture-r10','status':'ALL_ORIGINAL_OBJECTS_INDEPENDENTLY_DECODED_FROM_NEW_PACK_NO_PRUNING','before_state':d['state'],'object_count':len(d['objects']),'decoded_bytes':total,'loose_allocated_bytes':sum(x['allocated_bytes'] for x in d['objects']),'new_pack':{'path':str(pack.relative_to(repo)),'bytes':pack.stat().st_size,'sha256':sha(pack)},'new_index':{'path':str(idx.relative_to(repo)),'bytes':idx.stat().st_size,'sha256':sha(idx)},'all_planned_content_ids_and_types_and_sizes_verified':True,'all_original_loose_encodings_retained_and_sha256_checked':True,'refs_head_index_unchanged':True,'temporary_isolated_view_removed':True,'pruning_performed':False,'history_rewritten':False,'reflogs_expired':False,'working_files_changed':False,'query_invoked':False,'reserve_access':False,'free_bytes':shutil.disk_usage(repo).free}
atomic_create_json(q/'verified-pack.json',result);print(json.dumps(result))
