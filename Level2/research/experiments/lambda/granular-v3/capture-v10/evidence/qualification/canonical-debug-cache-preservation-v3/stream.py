"""Stream exact debug compiler outputs to S3; bounded buffers, no deletion or disk archive."""
import hashlib,json,os,shutil,tarfile,time,uuid
from pathlib import Path
import boto3
from botocore.config import Config
ROOT=Path.cwd().resolve()
OUT=ROOT/'evidence/qualification/canonical-debug-cache-preservation-v3'
TARGET=ROOT/'target/debug'
FLOOR=51539607552
PART=8*1024**2
MAX=4*1024**3
def sha(p):
 h=hashlib.sha256()
 with p.open('rb') as f:
  for b in iter(lambda:f.read(1048576),b''):h.update(b)
 return h.hexdigest()
def write(name,x):
 with (OUT/name).open('x') as f:
  json.dump(x,f,indent=2,sort_keys=True);f.write('\n');f.flush();os.fsync(f.fileno())
def headroom():
 assert shutil.disk_usage(ROOT).free>FLOOR+64*1024**2
intent=json.loads((ROOT/'evidence/qualification/canonical-debug-cache-preservation-v2/intent.json').read_text())
rows=intent['files'];expected={r['path']:r for r in rows}
assert str(TARGET)==intent['source'] and not TARGET.is_symlink()
def unchanged():
 st=TARGET.stat();assert (st.st_dev,st.st_ino)==(intent['dev'],intent['inode'])
 allpaths=list(TARGET.rglob('*'));assert not any(p.is_symlink() for p in allpaths)
 assert {str(p.relative_to(TARGET)) for p in allpaths if p.is_file()}==set(expected)
 for r in rows:
  p=TARGET/r['path'];assert '..' not in Path(r['path']).parts
  assert p.is_file() and p.stat().st_size==r['bytes'] and sha(p)==r['sha256']
headroom();unchanged()
session=boto3.Session(profile_name='edinburgh-shyam',region_name='us-west-1')
cfg=Config(connect_timeout=10,read_timeout=90,retries={'total_max_attempts':1})
who=session.client('sts',config=cfg).get_caller_identity()
assert who['Account']=='356764711652' and who['Arn'].endswith(':user/harsh')
s3=session.client('s3',config=cfg);bucket='harsh-lambda-full-v1-356764711652'
key='campaigns/lambda-granular-v3-capture-r10/qualification/canonical-debug-cache/v3/'+str(uuid.uuid4())+'/debug-cache.tar.gz'
write('intent.json',dict(source=intent,bucket=bucket,key=key,local_originals_retained=True,buffer_bytes=PART,max_compressed_bytes=MAX))
u=s3.create_multipart_upload(Bucket=bucket,Key=key,ExpectedBucketOwner='356764711652')
upload=u['UploadId'];write('multipart-started.json',dict(upload_id=upload,request_id=u['ResponseMetadata'].get('RequestId')))
parts=[]
class Stream:
 def __init__(self):self.buf=bytearray();self.h=hashlib.sha256();self.n=0
 def write(self,b):
  headroom();assert self.n+len(b)<=MAX
  self.h.update(b);self.n+=len(b);self.buf.extend(b)
  while len(self.buf)>=PART:
   data=bytes(self.buf[:PART]);del self.buf[:PART];self.send(data)
  return len(b)
 def tell(self):return self.n
 def flush(self):pass
 def send(self,data):
  n=len(parts)+1;assert n<=512
  r=s3.upload_part(Bucket=bucket,Key=key,UploadId=upload,PartNumber=n,Body=data,ExpectedBucketOwner='356764711652')
  parts.append(dict(PartNumber=n,ETag=r['ETag']))
  with (OUT/'parts.jsonl').open('a') as f:
   f.write(json.dumps(dict(part=n,bytes=len(data),etag=r['ETag']))+'\n');f.flush();os.fsync(f.fileno())
sink=Stream();completed=False
try:
 with tarfile.open(fileobj=sink,mode='w|gz',compresslevel=6,format=tarfile.PAX_FORMAT) as t:
  for r in rows:t.add(TARGET/r['path'],arcname=r['path'],recursive=False)
 if sink.buf:sink.send(bytes(sink.buf));sink.buf.clear()
 unchanged()
 write('complete-intent.json',dict(bytes=sink.n,sha256=sink.h.hexdigest(),parts=parts))
 try:
  r=s3.complete_multipart_upload(Bucket=bucket,Key=key,UploadId=upload,MultipartUpload={'Parts':parts},ExpectedBucketOwner='356764711652',IfNoneMatch='*')
  completed=True;write('complete-result.json',dict(etag=r.get('ETag'),version_id=r.get('VersionId'),request_id=r['ResponseMetadata'].get('RequestId')))
 except Exception as e:
  write('complete-uncertainty.json',dict(error_type=type(e).__name__,message=str(e),blind_retry=False))
 # Read only after a possibly ambiguous completion; never repeat completion/upload.
 obj=s3.get_object(Bucket=bucket,Key=key,ExpectedBucketOwner='356764711652')
 assert obj['ContentLength']==sink.n
 class ReadHash:
  def __init__(self,body):self.body=body;self.h=hashlib.sha256();self.n=0
  def read(self,size=-1):
   if size<0:size=1048576
   b=self.body.read(min(size,1048576));self.n+=len(b);assert self.n<=sink.n;self.h.update(b);return b
 reader=ReadHash(obj['Body']);seen={}
 try:
  with tarfile.open(fileobj=reader,mode='r|gz') as t:
   for m in t:
    assert m.name in expected and m.name not in seen
    r=expected[m.name]
    if m.islnk():
     assert m.linkname in seen and seen[m.linkname]==(r['bytes'],r['sha256'])
    else:
     assert m.isfile() and m.size==r['bytes']
     h=hashlib.sha256();n=0
     with t.extractfile(m) as f:
      for b in iter(lambda:f.read(1048576),b''):n+=len(b);h.update(b)
     assert (n,h.hexdigest())==(r['bytes'],r['sha256'])
    seen[m.name]=(r['bytes'],r['sha256'])
  while reader.read(1048576):pass
 finally:obj['Body'].close()
 assert set(seen)==set(expected)
 assert reader.n==sink.n and reader.h.hexdigest()==sink.h.hexdigest()
 unchanged();headroom()
 write('remote-proof.json',dict(status='REMOTE_ARCHIVE_ALL_MEMBERS_AND_COMPRESSED_SHA_VERIFIED',bucket=bucket,key=key,bytes=reader.n,sha256=reader.h.hexdigest(),etag=obj.get('ETag'),version_id=obj.get('VersionId'),request_id=obj['ResponseMetadata'].get('RequestId'),files=len(rows),source_logical_bytes=intent['source_bytes'],local_originals_retained=True,deleted=False))
 print('REMOTE_ARCHIVE_ALL_MEMBERS_AND_COMPRESSED_SHA_VERIFIED',len(rows),reader.n,reader.h.hexdigest())
except BaseException as e:
 write('failed.json',dict(error_type=type(e).__name__,message=str(e),local_originals_retained=True,upload_id=upload,bucket=bucket,key=key,completion_confirmed=completed))
 if not completed:
  try:
   s3.abort_multipart_upload(Bucket=bucket,Key=key,UploadId=upload,ExpectedBucketOwner='356764711652')
   write('abort-result.json',dict(status='ABORT_REQUEST_SUCCEEDED'))
  except Exception as abort:write('abort-failed.json',dict(error_type=type(abort).__name__,message=str(abort)))
 raise
