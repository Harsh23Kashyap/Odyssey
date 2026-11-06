import sys,json,hashlib,os
from pathlib import Path
import boto3
from botocore.config import Config
r=Path.cwd();sys.path.insert(0,str(r/'python'))
from actions import run_action,atomic_create_json,campaign_lock
rel='evidence/qualification/source-byte-pass-clone-recovery-v1/clone.tar.gz';p=r/rel
bucket='harsh-lambda-full-v1-356764711652';region='us-west-1'
def digest(stream):
 h=hashlib.sha256();n=0
 while True:
  b=stream.read(65536)
  if not b:break
  h.update(b);n+=len(b)
 return n,h.hexdigest()
def work(d):
 with campaign_lock(r):
  assert p.is_file() and not p.is_symlink() and p.stat().st_nlink==1
  st=p.stat()
  with p.open('rb')as f:n,h=digest(f)
  assert n==488829173 and p.stat()==st
  session=boto3.Session(profile_name='edinburgh-shyam',region_name=region);cfg=Config(connect_timeout=10,read_timeout=60,retries={'max_attempts':2})
  identity=session.client('sts',config=cfg).get_caller_identity();assert identity['Account']=='356764711652' and identity['Arn']=='arn:aws:iam::356764711652:user/harsh'
  s3=session.client('s3',config=cfg);key=f'campaigns/lambda-granular-v3-capture-r10/qualification/cache-recovery-content-v1/{h}/clone.tar.gz'
  intent=d/'preserve-intent.json';atomic_create_json(intent,{'status':'STARTED_REMOTE_PRESERVATION_NO_EVICTION_YET','local_path':rel,'bytes':n,'sha256':h,'bucket':bucket,'key':key,'mode':st.st_mode&0o777,'mtime_ns':st.st_mtime_ns,'restore':'GET exact key/version, verify bytes and SHA, then restore original mode and mtime','user_authorization':'Approved S3 primary archive and bounded local cache; only exact archived cache body may be evicted after full GET verification.'})
  try:
   with p.open('rb')as f:put=s3.put_object(Bucket=bucket,Key=key,Body=f,ContentLength=n,IfNoneMatch='*',Metadata={'sha256':h})
   put_performed=True
  except s3.exceptions.ClientError as e:
   if e.response.get('ResponseMetadata',{}).get('HTTPStatusCode')!=412:raise
   put={};put_performed=False
  version=put.get('VersionId');args={'Bucket':bucket,'Key':key}
  if version:args['VersionId']=version
  get=s3.get_object(**args);body=get['Body']
  try:got=digest(body)
  finally:body.close()
  assert got==(n,h) and get['ContentLength']==n
  with p.open('rb')as f:assert digest(f)==(n,h)
  assert p.stat()==st
  proof=d/'remote-full-readback.json';atomic_create_json(proof,{'status':'FULL_REMOTE_CACHE_BODY_VERIFIED','local_path':rel,'bytes':n,'sha256':h,'bucket':bucket,'key':key,'version_id':get.get('VersionId'),'get_request_id':get['ResponseMetadata']['RequestId'],'put_performed':put_performed,'full_get':{'bytes':got[0],'sha256':got[1]},'lambda_invoked':False})
  atomic_create_json(d/'eviction-intent.json',{'status':'EXACT_VERIFIED_CACHE_ARCHIVE_EVICTION_REVIEWED','path':rel,'sha256':h,'bytes':n,'remote_proof_path':str(proof.relative_to(r)),'scope':'Only duplicate packed local clone archive, primary S3 bytes retained; source manifests and recovery scripts stay local. No raw result, ledger, active source, binary or reserve affected.'})
  p.unlink();fd=os.open(p.parent,os.O_RDONLY);os.fsync(fd);os.close(fd)
  out=d/'eviction-result.json';atomic_create_json(out,{'status':'VERIFIED_CACHE_ARCHIVE_EVICTED_RESTORABLE_FROM_S3','path':rel,'bytes':n,'sha256':h,'free_bytes_after':os.statvfs(r).f_bavail*os.statvfs(r).f_frsize,'floor_bytes':48*1024**3,'lambda_invoked':False})
  return{'artifact_paths':[intent,proof,d/'eviction-intent.json',out]}
x=run_action(r,'preserve-exact-clone-cache-before-eviction',[sys.executable,__file__],work,inputs=[Path(__file__)],why='Restore approved disk floor by streaming exact local clone archive to S3, verifying full GET and local CAS before evicting that single bounded-cache copy; preserve all unique bytes remotely')
print(x['action_id'],x['status'])
