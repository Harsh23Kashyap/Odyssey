"""Temporarily offload two exact archived VM ancestors after fresh full remote decode."""
import hashlib,json,os,stat,sys,subprocess,shutil,tarfile
from pathlib import Path
import boto3
from botocore.config import Config
ROOT=Path.cwd().resolve()
sys.path.insert(0,str(ROOT/'python'))
from actions import campaign_lock
OUT=ROOT/'evidence/qualification/build-scratch-vm-ancestor-offload-v2'
INDEX=ROOT/'evidence/qualification/vm-three-body-preservation/after-v5-archive-2/index.json'
INDEX_SHA='215d4adcab2c428a63af0c6964a2fea03546462bdb1b10f4d26871f4e67db472'
ARCHIVE_SHA='89e69e7f5ed623e13468c075d33aa056d15e68995f9de922817ae491e7aa37db'
ARCHIVE_BYTES=1481913275
BUCKET='harsh-lambda-full-v1-356764711652'
KEY='campaigns/lambda-granular-v3-capture-r10/qualification-host/full-system-x86-v1/vm-originals-preservation-v1/92d2b4ee0548bc1df0a32800ac07796ee1d41d30de20521b330ee1ffa23a5c59/'+ARCHIVE_SHA+'/archive.tar.gz'
SELECTED=('evidence/qualification/memory-probe/full-system-x86-v1/run-003/guest.qcow2','evidence/qualification/memory-probe/full-system-x86-v1/downloads-001/noble-server-cloudimg-amd64.img')
FLOOR=51539607552
def sha(p):
 h=hashlib.sha256()
 with p.open('rb') as f:
  for b in iter(lambda:f.read(1048576),b''):h.update(b)
 return h.hexdigest()
def write(name,x):
 with (OUT/name).open('x') as f:json.dump(x,f,indent=2,sort_keys=True);f.write('\n');f.flush();os.fsync(f.fileno())
 directory_fd=os.open(OUT,os.O_RDONLY)
 try:os.fsync(directory_fd)
 finally:os.close(directory_fd)
def no_vm_users():
 names={Path(s.strip()).name for s in subprocess.check_output(['ps','-axo','comm='],text=True).splitlines()}
 assert not any(n.startswith('qemu-system') for n in names)
 r=subprocess.run(['/usr/sbin/lsof','-t','--',*[str(ROOT/p) for p in SELECTED]],capture_output=True,text=True)
 assert r.returncode==1 and not r.stdout.strip(),r.stdout
with campaign_lock(ROOT):
 assert sha(INDEX)==INDEX_SHA
 rows=json.loads(INDEX.read_text())['rows'];expected={r['path']:r for r in rows}
 assert len(rows)==3 and set(SELECTED).issubset(expected)
 no_vm_users();local=[]
 for path in SELECTED:
  p=ROOT/path;r=expected[path];st=p.stat()
  assert not p.is_symlink() and stat.S_ISREG(st.st_mode)
  assert st.st_size==r['bytes'] and sha(p)==r['sha256']
  local.append(dict(path=path,bytes=st.st_size,sha256=r['sha256'],dev=st.st_dev,inode=st.st_ino,mode=stat.S_IMODE(st.st_mode)))
 assert shutil.disk_usage(ROOT).free>FLOOR+64*1024**2
 write('intent.json',dict(selected=local,index_sha256=INDEX_SHA,bucket=BUCKET,key=KEY,archive_bytes=ARCHIVE_BYTES,archive_sha256=ARCHIVE_SHA,restore_required_before_vm_use=True,restore_order=[SELECTED[1],SELECTED[0]],derived_offline_run_preserved=True))
 cfg=Config(connect_timeout=10,read_timeout=90,retries={'total_max_attempts':1})
 session=boto3.Session(profile_name='edinburgh-shyam',region_name='us-west-1')
 who=session.client('sts',config=cfg).get_caller_identity()
 assert who['Account']=='356764711652' and who['Arn'].endswith(':user/harsh')
 obj=session.client('s3',config=cfg).get_object(Bucket=BUCKET,Key=KEY,ExpectedBucketOwner='356764711652')
 assert obj['ContentLength']==ARCHIVE_BYTES
 class Reader:
  def __init__(self,body):self.body=body;self.h=hashlib.sha256();self.n=0
  def read(self,size=-1):
   b=self.body.read(min(size if size>=0 else 1048576,1048576))
   self.n+=len(b);assert self.n<=ARCHIVE_BYTES;self.h.update(b);return b
 stream=Reader(obj['Body']);seen=set();index_seen=False
 objects={'objects/'+r['sha256']:r for r in rows}
 assert len(objects)==3
 try:
  with tarfile.open(fileobj=stream,mode='r|gz') as t:
   for m in t:
    assert m.isfile() and m.mode==0o444
    if m.name=='index.json':
     assert not index_seen and not seen and m.size==INDEX.stat().st_size
     with t.extractfile(m) as f:raw=f.read(m.size+1)
     assert len(raw)==m.size and hashlib.sha256(raw).hexdigest()==INDEX_SHA
     index_seen=True
     continue
    assert index_seen and m.name in objects and m.name not in seen
    r=objects[m.name];assert m.size==r['bytes'];h=hashlib.sha256();n=0
    with t.extractfile(m) as f:
     for b in iter(lambda:f.read(1048576),b''):h.update(b);n+=len(b)
    assert (n,h.hexdigest())==(r['bytes'],r['sha256']);seen.add(m.name)
  while stream.read(1048576):pass
 finally:obj['Body'].close()
 assert index_seen and seen==set(objects) and stream.n==ARCHIVE_BYTES and stream.h.hexdigest()==ARCHIVE_SHA
 write('fresh-remote-proof.json',dict(status='ALL_THREE_ORIGINAL_MEMBERS_AND_ARCHIVE_SHA_VERIFIED',bytes=stream.n,sha256=stream.h.hexdigest(),request_id=obj['ResponseMetadata'].get('RequestId'),members=len(seen)))
 no_vm_users()
 for r in local:
  p=ROOT/r['path'];st=p.stat()
  assert (st.st_dev,st.st_ino,st.st_size)==(r['dev'],r['inode'],r['bytes'])
  assert not p.is_symlink() and sha(p)==r['sha256']
 write('reclaim-started.json',dict(status='STARTED',files=local,free_before=shutil.disk_usage(ROOT).free))
 for r in local:
  p=ROOT/r['path'];st=p.stat()
  assert (st.st_dev,st.st_ino)==(r['dev'],r['inode'])
  p.unlink()
 assert all(not (ROOT/r['path']).exists() for r in local)
 write('reclaim-done.json',dict(status='TWO_EXACT_S3_PROVEN_VM_ANCESTORS_OFFLOADED',files=local,free_after=shutil.disk_usage(ROOT).free,restore_required_before_vm_use=True,derived_offline_run_preserved=True,build_admission=False))
 print('TWO_EXACT_S3_PROVEN_VM_ANCESTORS_OFFLOADED',shutil.disk_usage(ROOT).free)
