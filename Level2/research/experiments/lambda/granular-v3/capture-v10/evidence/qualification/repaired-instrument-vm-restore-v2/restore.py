"""Restore only two missing archived VM ancestors through pinned bounded S3 ranges."""
from __future__ import annotations
import hashlib,json,os,stat,subprocess,sys,time,tarfile,tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]
Q=ROOT/'evidence/qualification'; HERE=Q/'repaired-instrument-vm-restore-v2'
READER=Q/'ranged-archive-readback-v2'; sys.path.insert(0,str(READER))
from reader import OrderedRangeReader,validate_head_response
OWNER='356764711652'; FLOOR=51539607552; CHUNK=1024*1024; START_RESERVE=1024**3; WRITE_RESERVE=512*1024**2
PRESERVED=Q/'vm-ancestor-stable-object-offload-v1/reclaim-done.json'
INDEX=Q/'vm-three-body-preservation/after-v5-archive-2/index.json'
DERIVED='evidence/qualification/memory-probe/full-system-x86-v1/run-003/offline-run.qcow2'
DERIVED_SHA='5a0a0321726472b76b64b16ec20838cf5d7410a1fbcf863e8719bbfbb831c5d7'
SELECTED={
'evidence/qualification/memory-probe/full-system-x86-v1/run-003/guest.qcow2':('db9f11e98c04e0ed17066de0f43b59c5a0bc801122cac985d508f88cd875bfbb',1086193664),
'evidence/qualification/memory-probe/full-system-x86-v1/downloads-001/noble-server-cloudimg-amd64.img':('04e8f2461a16a44e78a370284471f29616cdd9baf1893df25807b71f985b6c94',621284352)}
def write_exclusive(p,value):
 p.parent.mkdir(parents=True,exist_ok=True)
 with p.open('x') as f: json.dump(value,f,indent=2,sort_keys=True);f.write('\n');f.flush();os.fsync(f.fileno())
 fd=os.open(p.parent,os.O_RDONLY);os.fsync(fd);os.close(fd)
def digest(p):
 h=hashlib.sha256()
 with p.open('rb') as f:
  for b in iter(lambda:f.read(CHUNK),b''):h.update(b)
 return h.hexdigest()
def guards(root, finals):
 for p in finals:
  if p.exists() or p.is_symlink(): raise RuntimeError('FINAL_PATH_EXISTS:'+str(p))
 ps=subprocess.run(['/bin/ps','-axo','comm='],capture_output=True,text=True)
 if ps.returncode or any('qemu-system' in x for x in ps.stdout.splitlines()): raise RuntimeError('QEMU_LIVE_OR_PROCESS_CHECK_FAILED')
 derived=root/DERIVED
 if not derived.is_file() or derived.is_symlink() or digest(derived)!=DERIVED_SHA: raise RuntimeError('DERIVED_OFFLINE_RUN_CHANGED')
 # lsof must report no open handles to protected finals or derived image.
 lp=subprocess.run(['/usr/sbin/lsof','-n','-P','-Fpn','--',str(derived)],capture_output=True,text=True)
 if lp.returncode not in (0,1) or lp.stdout.strip() or lp.stderr.strip(): raise RuntimeError('LSOF_PROTECTED_IMAGE_CHECK_FAILED')
def head_identity(h,archive):
 m=h.get('ResponseMetadata',{})
 if m.get('HTTPStatusCode')!=200 or not m.get('RequestId') or m.get('RetryAttempts',0)!=0: raise RuntimeError('HEAD_RESPONSE_INVALID')
 for k,v in [('ContentLength',archive['bytes']),('ETag',archive['etag']),('VersionId',archive.get('version_id'))]:
  if h.get(k)!=v: raise RuntimeError('ARCHIVE_HEAD_IDENTITY_MISMATCH:'+k)
 return {'bytes':h['ContentLength'],'etag':h['ETag'],'version_id':h.get('VersionId'),'last_modified':str(h.get('LastModified')),'request_id':m['RequestId']}
def head_object_identity(identity): return {k:v for k,v in identity.items() if k!='request_id'}
def write_all(f, data):
 view=memoryview(data); done=0
 while done<len(view):
  n=f.write(view[done:])
  if not isinstance(n,int) or n<=0: raise OSError('SHORT_WRITE_NO_PROGRESS')
  done+=n
 return done
def _restore_locked(root=ROOT, *, s3, output_dir=None, preserved_path=PRESERVED, index_path=INDEX, selected=SELECTED, expected_index_sha256='215d4adcab2c428a63af0c6964a2fea03546462bdb1b10f4d26871f4e67db472'):
 root=Path(root).resolve(); plan=json.loads(Path(preserved_path).read_text()); archive=plan['archive']; index_bytes=Path(index_path).read_bytes(); source_index=json.loads(index_bytes)
 if hashlib.sha256(index_bytes).hexdigest()!=expected_index_sha256: raise RuntimeError('CANONICAL_INDEX_HASH_CHANGED')
 rows={r['path']:r for r in source_index['rows']}
 for p,(sha,n) in selected.items():
  if p not in rows or (rows[p]['sha256'],rows[p]['bytes'])!=(sha,n): raise RuntimeError('INDEX_SELECTED_IDENTITY_MISMATCH')
 out=Path(output_dir) if output_dir else HERE
 if not out.is_absolute():out=root/out
 finals=[root/p for p in selected]; guards(root,finals)
 free=os.statvfs(root).f_bavail*os.statvfs(root).f_frsize; required=sum(n for _,n in selected.values())+START_RESERVE
 if free<FLOOR+required: raise RuntimeError('INITIAL_DISK_RESERVE_FAILED')
 started=out/'restore-started.json'; write_exclusive(started,{'status':'RESTORE_STARTED_NO_FINALS_PUBLISHED','archive':archive,'selected':list(selected),'initial_free_bytes':free,'query_invocations':0})
 staging={p:root/(p+'.restore-partial-'+str(os.getpid())) for p in selected}
 try:
  for p,tmp in staging.items():
   if tmp.exists() or tmp.is_symlink(): raise RuntimeError('STAGING_EXISTS:'+str(tmp))
   tmp.parent.mkdir(parents=True,exist_ok=True)
   fd=os.open(tmp,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600);os.close(fd)
  req={'Bucket':archive['bucket'],'Key':archive['key'],'ExpectedBucketOwner':OWNER,'IfMatch':archive['etag']}
  if archive.get('version_id') is not None:req['VersionId']=archive['version_id']
  before=head_identity(s3.head_object(**req),archive)
  cfg=getattr(getattr(getattr(s3,'meta',None),'config',None),'read_timeout',None)
  if cfg is None or cfg>30:raise RuntimeError('SDK_READ_TIMEOUT_MUST_BE_BOUNDED_TO_30S')
  reader=OrderedRangeReader(s3,archive['bucket'],archive['key'],OWNER,archive['bytes'],archive['etag'],version_id=archive.get('version_id'),workers=16,range_bytes=CHUNK)
  class ReadHash:
   def __init__(self):self.n=0;self.h=hashlib.sha256()
   def read(self,n=-1):
    if n<0:raise ValueError('UNBOUNDED_READ_REFUSED')
    b=reader.read(min(n,CHUNK));self.n+=len(b);self.h.update(b);return b
  stream=ReadHash(); seen={}; index_seen=False; completed={p:0 for p in selected}; remaining=sum(n for _,n in selected.values())
  try:
   with tarfile.open(fileobj=stream,mode='r|gz') as tf:
    for member in tf:
     if member.name=='index.json':
      if index_seen:raise RuntimeError('DUPLICATE_INDEX')
      if not member.isfile() or member.mode!=0o444 or member.size!=len(index_bytes):raise RuntimeError('ARCHIVE_INDEX_TYPE_MODE_SIZE_MISMATCH')
      f=tf.extractfile(member);raw=f.read(len(index_bytes)+1)
      if len(raw)!=len(index_bytes) or hashlib.sha256(raw).hexdigest()!=expected_index_sha256 or raw!=index_bytes:raise RuntimeError('ARCHIVE_INDEX_MISMATCH')
      index_seen=True;continue
     if not index_seen:raise RuntimeError('ARCHIVE_INDEX_NOT_FIRST')
     if not member.name.startswith('objects/') or member.name in seen or not member.isfile():raise RuntimeError('UNEXPECTED_ARCHIVE_MEMBER')
     sha=member.name.split('/',1)[1]; candidates=[p for p,r in rows.items() if r['sha256']==sha]
     if not candidates or member.size!=rows[candidates[0]]['bytes']:raise RuntimeError('OBJECT_INDEX_IDENTITY_MISMATCH')
     targets=[p for p in candidates if p in selected]
     h=hashlib.sha256(); n=0
     f=tf.extractfile(member)
     if targets:
      p=targets[0];outf=open(staging[p],'ab',buffering=0)
     else:outf=None
     try:
      while True:
       b=f.read(CHUNK)
       if not b:break
       n+=len(b);h.update(b)
       if outf:
        if os.statvfs(root).f_bavail*os.statvfs(root).f_frsize<FLOOR+(remaining-len(b))+WRITE_RESERVE:raise RuntimeError('PER_WRITE_DISK_RESERVE_FAILED')
        write_all(outf,b);os.fsync(outf.fileno());completed[p]+=len(b);remaining-=len(b)
     finally:
      if outf:outf.close()
     if n!=rows[candidates[0]]['bytes'] or h.hexdigest()!=sha:raise RuntimeError('ARCHIVE_OBJECT_HASH_MISMATCH')
     seen[member.name]=sha
   while stream.read(CHUNK):pass
   proof=reader.proof()
  finally:reader.close()
  if not index_seen or len(seen)!=len({r['sha256'] for r in source_index['rows']}) or stream.n!=archive['bytes'] or stream.h.hexdigest()!=archive['sha256']:raise RuntimeError('COMPRESSED_ARCHIVE_PROOF_MISMATCH')
  after=head_identity(s3.head_object(**req),archive)
  if head_object_identity(after)!=head_object_identity(before):raise RuntimeError('ARCHIVE_HEAD_CHANGED')
  for p,(sha,n) in selected.items():
   tmp=staging[p]; row=rows[p];
   if tmp.stat().st_size!=n or digest(tmp)!=sha:raise RuntimeError('STAGING_FINAL_HASH_MISMATCH:'+p)
   os.chmod(tmp,row['mode']);os.utime(tmp,ns=(row['original_stat']['mtime_ns'],row['original_stat']['mtime_ns']))
   with tmp.open('rb') as f:os.fsync(f.fileno())
  guards(root,finals)
  published=[]
  for p,tmp in staging.items():
   os.link(tmp,root/p);published.append(p)
   dfd=os.open((root/p).parent,os.O_RDONLY);os.fsync(dfd);os.close(dfd)
  for tmp in staging.values():tmp.unlink()
  receipt={'status':'TWO_VM_ANCESTORS_RESTORED_AND_VERIFIED','archive':archive,'before_head':before,'after_head':after,'range_proof':proof,'files':[{'path':p,'bytes':selected[p][1],'sha256':selected[p][0]} for p in published],'query_invocations':0,'offline_run_unchanged_sha256':DERIVED_SHA}
  write_exclusive(out/'restore-done.json',receipt);return receipt
 except BaseException as e:
  write_exclusive(out/'restore-failed.json',{'status':'RESTORE_FAILED_PARTIALS_PRESERVED','error_type':type(e).__name__,'message':str(e)[:2000],'last_durable_bytes':completed if 'completed' in locals() else {},'remaining_selected_bytes':remaining if 'remaining' in locals() else None,'published_finals':published if 'published' in locals() else [],'staging_paths':[str(p) for p in staging.values()],'range_request_attempts':getattr(reader,'_range_attempts',[]) if 'reader' in locals() else []})
  raise

def restore(root=ROOT, *, s3, output_dir=None):
 root=Path(root).resolve();sys.path.insert(0,str(root/'python'))
 from actions import campaign_lock
 with campaign_lock(root):
  return _restore_locked(root,s3=s3,output_dir=output_dir)
