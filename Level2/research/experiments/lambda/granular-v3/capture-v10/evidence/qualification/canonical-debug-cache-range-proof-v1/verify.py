"""Verify the complete cache archive using conditional ordered bounded S3 ranges."""
import hashlib,json,os,sys,time,tarfile
from pathlib import Path
import boto3
from botocore.config import Config
ROOT=Path.cwd().resolve()
MODULE=ROOT/'evidence/qualification/ranged-archive-readback-v1'
sys.path.insert(0,str(MODULE))
from reader import OrderedRangeReader,validate_head_response
OUT=ROOT/'evidence/qualification/canonical-debug-cache-range-proof-v1'
ORIGINAL=ROOT/'evidence/qualification/canonical-debug-cache-preservation-v3'
def sha(p):
 h=hashlib.sha256()
 with p.open('rb') as f:
  for b in iter(lambda:f.read(1048576),b''):h.update(b)
 return h.hexdigest()
def write(name,value):
 with (OUT/name).open('x') as f:json.dump(value,f,indent=2,default=str);f.write('\n');f.flush();os.fsync(f.fileno())
policy=json.loads((OUT/'source-policy.json').read_text())
assert sha(MODULE/'reader.py')==policy['reader_sha256']
i=json.loads((ORIGINAL/'intent.json').read_text());completion=json.loads((ORIGINAL/'complete-intent.json').read_text());put=json.loads((ORIGINAL/'complete-result.json').read_text())
assert 0<completion['bytes']<=4*1024**3
expected={r['path']:r for r in i['source']['files']}
assert len(expected)==len(i['source']['files'])
s=boto3.Session(profile_name='edinburgh-shyam',region_name='us-west-1')
cfg=Config(connect_timeout=10,read_timeout=30,retries={'total_max_attempts':1},max_pool_connections=8)
who=s.client('sts',config=cfg).get_caller_identity()
assert who['Account']=='356764711652' and who['Arn'].endswith(':user/harsh')
client=s.client('s3',config=cfg);owner='356764711652'
args=dict(Bucket=i['bucket'],Key=i['key'],ExpectedBucketOwner=owner,IfMatch=put['etag'])
if put.get('version_id') is not None:args['VersionId']=put['version_id']
before=client.head_object(**args)
headproof=validate_head_response(before,bucket=i['bucket'],key=i['key'],owner=owner,expected_bytes=completion['bytes'],expected_etag=put['etag'],version_id=put.get('version_id'))
write('intent.json',dict(status='STARTED_RANGE_COMPLETE_ARCHIVE_VERIFICATION',bucket=i['bucket'],key=i['key'],expected_bytes=completion['bytes'],expected_sha256=completion['sha256'],head_before=headproof,workers=8,range_bytes=1048576,reader_sha256=policy['reader_sha256'],single_full_get=False,local_source_retained=True))
reader=OrderedRangeReader(client,i['bucket'],i['key'],owner,completion['bytes'],put['etag'],version_id=put.get('version_id'),workers=8,range_bytes=1048576)
class Hashed:
 def __init__(self):self.n=0;self.h=hashlib.sha256();self.next_report=8*1024**2;self.start=time.monotonic()
 def read(self,size=1048576):
  b=reader.read(size);self.n+=len(b);self.h.update(b)
  if self.n>=self.next_report:
   with (OUT/'progress.jsonl').open('a') as f:f.write(json.dumps(dict(bytes=self.n,elapsed_seconds=time.monotonic()-self.start))+'\n');f.flush()
   self.next_report=self.n+8*1024**2
  return b
stream=Hashed();seen={}
try:
 with tarfile.open(fileobj=stream,mode='r|gz') as t:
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
 while stream.read(1048576):pass
 rangeproof=reader.proof()
 assert stream.n==completion['bytes'] and stream.h.hexdigest()==completion['sha256'] and set(seen)==set(expected)
 after=client.head_object(**args)
 afterproof=validate_head_response(after,bucket=i['bucket'],key=i['key'],owner=owner,expected_bytes=completion['bytes'],expected_etag=put['etag'],version_id=put.get('version_id'))
 assert after['LastModified']==before['LastModified'] and after.get('Metadata')==before.get('Metadata')
 target=ROOT/'target/debug';st=target.stat()
 assert (st.st_dev,st.st_ino)==(i['source']['dev'],i['source']['inode'])
 assert not any(p.is_symlink() for p in target.rglob('*'))
 assert {str(p.relative_to(target)) for p in target.rglob('*') if p.is_file()}==set(expected)
 for r in expected.values():
  p=target/r['path'];assert p.stat().st_size==r['bytes'] and sha(p)==r['sha256']
 write('range-accounting.json',rangeproof)
 write('remote-proof.json',dict(status='RANGE_ARCHIVE_ALL_MEMBERS_AND_COMPRESSED_SHA_VERIFIED',bucket=i['bucket'],key=i['key'],bytes=stream.n,sha256=stream.h.hexdigest(),etag=put['etag'],version_id=put.get('version_id'),files=len(seen),source_logical_bytes=i['source']['source_bytes'],head_before=headproof,head_after=afterproof,range_count=rangeproof['range_count'],single_full_get=False,local_originals_retained=True,deleted=False,elapsed_seconds=time.monotonic()-stream.start))
 print('RANGE_ARCHIVE_ALL_MEMBERS_AND_COMPRESSED_SHA_VERIFIED',stream.n,stream.h.hexdigest())
except BaseException as e:
 write('failed.json',dict(error_type=type(e).__name__,message=str(e),consumed_bytes=stream.n,complete_proof=False,local_originals_retained=True))
 raise
finally:reader.close()
