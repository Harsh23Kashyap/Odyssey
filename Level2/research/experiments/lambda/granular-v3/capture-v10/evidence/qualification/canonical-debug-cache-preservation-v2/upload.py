"""Upload a prepared exact compiler-cache archive; no local deletion."""
import base64,hashlib,json,os
from pathlib import Path
import boto3
from botocore.config import Config
ROOT=Path.cwd().resolve()
OUT=ROOT/'evidence/qualification/canonical-debug-cache-preservation-v2'
def sha(p):
 h=hashlib.sha256()
 with p.open('rb') as f:
  for b in iter(lambda:f.read(1048576),b''):h.update(b)
 return h.hexdigest()
def write(name,x):
 with (OUT/name).open('x') as f:
  json.dump(x,f,indent=2,sort_keys=True);f.write('\n');f.flush();os.fsync(f.fileno())
prepared=json.loads((OUT/'prepared.json').read_text())
assert prepared['status']=='LOCAL_ARCHIVE_ALL_MEMBERS_VERIFIED'
archive=Path(prepared['archive'])
assert archive==OUT/'debug-cache.tar.gz'
size=archive.stat().st_size;digest=sha(archive)
assert size==prepared['bytes'] and digest==prepared['sha256'] and size<=512*1024**2
cfg=Config(connect_timeout=10,read_timeout=90,retries={'total_max_attempts':1})
s=boto3.Session(profile_name='edinburgh-shyam',region_name='us-west-1')
who=s.client('sts',config=cfg).get_caller_identity()
assert who['Account']=='356764711652' and who['Arn'].endswith(':user/harsh')
bucket='harsh-lambda-full-v1-356764711652'
key='campaigns/lambda-granular-v3-capture-r10/qualification/canonical-debug-cache/v1/'+digest+'/debug-cache.tar.gz'
write('upload-intent.json',dict(bucket=bucket,key=key,bytes=size,sha256=digest))
client=s.client('s3',config=cfg)
try:
 with archive.open('rb') as f:
  r=client.put_object(Bucket=bucket,Key=key,Body=f,ContentLength=size,IfNoneMatch='*',ExpectedBucketOwner='356764711652',ChecksumSHA256=base64.b64encode(bytes.fromhex(digest)).decode())
 write('put-result.json',dict(etag=r.get('ETag'),version_id=r.get('VersionId'),request_id=r['ResponseMetadata'].get('RequestId')))
except Exception as e:
 write('put-uncertainty.json',dict(error_type=type(e).__name__,message=str(e),blind_retry=False))
obj=client.get_object(Bucket=bucket,Key=key,ExpectedBucketOwner='356764711652')
assert obj['ContentLength']==size
h=hashlib.sha256();n=0
try:
 while b:=obj['Body'].read(1048576):
  n+=len(b);assert n<=size;h.update(b)
finally:obj['Body'].close()
assert n==size and h.hexdigest()==digest
write('remote-proof.json',dict(status='FULL_REMOTE_BODY_VERIFIED',bucket=bucket,key=key,bytes=n,sha256=digest,etag=obj.get('ETag'),version_id=obj.get('VersionId'),request_id=obj['ResponseMetadata'].get('RequestId'),deleted=False))
print('FULL_REMOTE_BODY_VERIFIED',n,digest)
