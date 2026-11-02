#!/usr/bin/env python3
"""Restore only two required VM ancestors from one exact hash-verified archive."""
import gzip,hashlib,io,json,os,shutil,tarfile,time
from pathlib import Path
import boto3
from botocore.config import Config
ROOT=Path(__file__).resolve().parents[3];HERE=Path(__file__).resolve().parent
FLOOR=51539607552
class Hashed:
 def __init__(self,body):self.body=body;self.h=hashlib.sha256();self.n=0
 def read(self,n=-1):
  if n<0:raise ValueError('unbounded network read')
  raw=self.body.read(n);self.h.update(raw);self.n+=len(raw)
  if self.n>1481913275:raise ValueError('archive exceeds expected length')
  return raw
def main():
 out=HERE/'actual-1';out.mkdir(exist_ok=False)
 indexpath=ROOT/'evidence/qualification/vm-three-body-preservation/after-v5-archive-2/index.json'
 raw=indexpath.read_bytes();assert hashlib.sha256(raw).hexdigest()=='215d4adcab2c428a63af0c6964a2fea03546462bdb1b10f4d26871f4e67db472'
 rows=json.loads(raw)['rows'];wanted={r['sha256']:r for r in rows if '/run-003/' in r['path'] or r['path'].endswith('.img')}
 assert len(wanted)==2
 for r in wanted.values():assert not (ROOT/r['path']).exists() and not (ROOT/r['path']).is_symlink()
 assert shutil.disk_usage(ROOT).free>=FLOOR+sum(r['bytes'] for r in wanted.values())+268435456
 intent=json.loads((ROOT/'evidence/qualification/vm-three-body-preservation/after-v5-offload-1/upload-intent.json').read_text())
 assert intent['archive_ref']['sha256']=='89e69e7f5ed623e13468c075d33aa056d15e68995f9de922817ae491e7aa37db'
 (out/'intent.json').write_text(json.dumps({'status':'STARTED','bucket':intent['bucket'],'key':intent['key'],'selected':list(wanted.values()),'mode':'one GET stream, full compressed and all decoded hashes, no Lambda or retries'},indent=2)+'\n')
 session=boto3.Session(profile_name='edinburgh-shyam',region_name='us-west-1')
 cfg=Config(connect_timeout=10,read_timeout=60,retries={'total_max_attempts':1})
 identity=session.client('sts',config=cfg).get_caller_identity();assert identity['Account']=='356764711652' and identity['Arn'].endswith(':user/harsh')
 response=session.client('s3',config=cfg).get_object(Bucket=intent['bucket'],Key=intent['key'],IfMatch='"8199ce0d9588786e84e4c8537bd42f0c"')
 assert response['ContentLength']==1481913275
 (out/'response.json').write_text(json.dumps({k:response.get(k) for k in ['ContentLength','ETag','VersionId','ResponseMetadata']},indent=2,default=str)+'\n')
 stream=Hashed(response['Body']);decoded=[];seen=set();staged=[]
 try:
  with gzip.GzipFile(fileobj=stream,mode='rb') as gz:
   with tarfile.open(fileobj=gz,mode='r|') as archive:
    for member in archive:
     if not member.isfile() or member.name in seen:raise ValueError('Unexpected tar member')
     seen.add(member.name)
     f=archive.extractfile(member)
     if member.name=='index.json':
      data=f.read(4097);assert data==raw;continue
     expected=next((r for r in rows if member.name=='objects/'+r['sha256']),None)
     assert expected is not None and member.size==expected['bytes']
     digest=hashlib.sha256();count=0
     dst=out/(expected['sha256']+'.partial') if expected['sha256'] in wanted else None
     target=dst.open('xb') if dst else None
     try:
      while True:
       block=f.read(1048576)
       if not block:break
       digest.update(block);count+=len(block)
       if target:target.write(block)
       if shutil.disk_usage(ROOT).free<FLOOR:raise ValueError('Disk floor reached')
     finally:
      if target:target.flush();os.fsync(target.fileno());target.close()
     assert count==expected['bytes'] and digest.hexdigest()==expected['sha256']
     decoded.append({'path':expected['path'],'bytes':count,'sha256':digest.hexdigest()})
     if dst:staged.append((dst,ROOT/expected['path']))
   while gz.read(1048576):pass
  while stream.read(1048576):pass
  assert seen=={'index.json',*('objects/'+r['sha256'] for r in rows)}
  assert stream.n==1481913275 and stream.h.hexdigest()==intent['archive_ref']['sha256']
  assert len(decoded)==3 and len(staged)==2
  (out/'verified-before-promotion.json').write_text(json.dumps({'compressed_bytes':stream.n,'compressed_sha256':stream.h.hexdigest(),'decoded':decoded,'gzip_eof':True},indent=2)+'\n')
  for src,dst in staged:
   assert not dst.exists() and not dst.is_symlink()
   row=next(r for r in wanted.values() if ROOT/r['path']==dst)
   os.link(src,dst);src.unlink();dst.chmod(row['mode'])
   assert dst.stat().st_size==row['bytes'] and dst.stat().st_mode & 0o777==row['mode'] and dst.stat().st_nlink==1
   with dst.open('rb') as verified:assert hashlib.file_digest(verified,'sha256').hexdigest()==row['sha256']
  (out/'terminal.json').write_text(json.dumps({'status':'RESTORED_TWO_EXACT_ANCESTORS','files':list(wanted.values()),'free_bytes':shutil.disk_usage(ROOT).free,'query_invocations':0},indent=2)+'\n')
 finally:response['Body'].close()
if __name__=='__main__':main()
