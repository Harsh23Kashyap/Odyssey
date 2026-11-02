import hashlib,json,tarfile,base64,shutil
from pathlib import Path
import boto3
from botocore.config import Config
ROOT=Path.cwd()
Q=ROOT/'evidence/qualification'
OUT=Q/'warm-off-run003-preservation-v1'
OUT.mkdir(mode=0o700,exist_ok=True)
SOURCE=Q/'warm-off-vm-preparer-v4/warm-off-run003-output/warm-off-run003'
def sha(p):
 h=hashlib.sha256()
 with p.open('rb') as f:
  for b in iter(lambda:f.read(1048576),b''):h.update(b)
 return h.hexdigest()
def write(name,d):
 p=OUT/name
 if p.exists():raise ValueError('Refuse existing receipt '+name)
 p.write_text(json.dumps(d,indent=2,sort_keys=True)+'\n')
assert SOURCE.is_dir()
assert not any(p.is_symlink() for p in SOURCE.rglob('*'))
files=sorted(p for p in SOURCE.rglob('*') if p.is_file())
assert len(files)<1000
assert sum(p.stat().st_size for p in files)<64*1024*1024
assert not any('private-key' in p.name or p.suffix=='.key' for p in files)
assert shutil.disk_usage(ROOT).free>51539607552+128*1024*1024
rows=[{'path':str(p.relative_to(SOURCE)),'bytes':p.stat().st_size,'sha256':sha(p)} for p in files]
write('intent.json',{'status':'STARTED','source':str(SOURCE.relative_to(ROOT)),'files':rows,'no_query_invocation':True})
archive=OUT/'diagnostic.tar.gz'
assert not archive.exists()
with tarfile.open(archive,'w:gz') as t:
 for p in files:t.add(p,arcname=str(p.relative_to(SOURCE)),recursive=False)
digest=sha(archive);size=archive.stat().st_size
session=boto3.Session(profile_name='edinburgh-shyam',region_name='us-west-1')
cfg=Config(connect_timeout=10,read_timeout=45,retries={'total_max_attempts':1})
sts=session.client('sts',config=cfg)
identity=sts.get_caller_identity()
assert identity['Account']=='356764711652' and identity['Arn'].endswith(':user/harsh')
s3=session.client('s3',config=cfg)
bucket='harsh-lambda-full-v1-356764711652'
key='campaigns/lambda-granular-v3-capture-r10/qualification-host/warm-off-diagnostic-run003/v1/'+digest+'/diagnostic.tar.gz'
write('upload-intent.json',{'bucket':bucket,'key':key,'bytes':size,'sha256':digest,'account':identity['Account']})
with archive.open('rb') as f:
 response=s3.put_object(Bucket=bucket,Key=key,Body=f,ContentLength=size,IfNoneMatch='*',ExpectedBucketOwner='356764711652',ChecksumSHA256=base64.b64encode(bytes.fromhex(digest)).decode())
write('put-result.json',{'etag':response.get('ETag'),'version_id':response.get('VersionId'),'request_id':response['ResponseMetadata'].get('RequestId')})
obj=s3.get_object(Bucket=bucket,Key=key,ExpectedBucketOwner='356764711652',IfMatch=response['ETag'])
h=hashlib.sha256();n=0
try:
 while True:
  b=obj['Body'].read(1048576)
  if not b:break
  n+=len(b);assert n<=size;h.update(b)
finally:obj['Body'].close()
assert n==size and h.hexdigest()==digest
assert all(sha(SOURCE/r['path'])==r['sha256'] for r in rows)
write('terminal.json',{'status':'FULL_REMOTE_GET_HASH_VERIFIED','bucket':bucket,'key':key,'bytes':size,'sha256':digest,'source_files':len(rows),'source_bytes':sum(r['bytes'] for r in rows),'local_source_unchanged':True,'local_source_evicted':False,'no_query_invocation':True})
print('FULL_REMOTE_GET_HASH_VERIFIED',len(rows),size,digest)
