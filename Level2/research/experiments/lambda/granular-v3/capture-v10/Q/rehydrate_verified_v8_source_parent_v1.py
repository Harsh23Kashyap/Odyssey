"""Restore one immutable verified source-archive encoding; no execution or deletion."""
import hashlib,json,os,shutil,time
from pathlib import Path
import boto3
from botocore.config import Config
root=Path(__file__).resolve().parents[1]
proof=root/'Q/runtime99-source-delta-v1/package-v8-preservation-candidate/remote-closure-v8-candidate.json'
raw=proof.read_bytes();assert hashlib.sha256(raw).hexdigest()=='416fb627863202a8e40e0427d0d8b999d14a3fd6179d70a80b34263098188b62'
v=json.loads(raw);a=v['source_archive'];expected='f9b1a2614e57a2375648fdfceb603a872dceaa4d49162e4885d03da24aa235a0'
assert a['sha256']==expected and a['bytes']==105896037 and a['full_get_sha256_verified'] is True
out=root/'Q/runtime99-cohort-observer-transition-v1/parent-archive-rehydration-v1';out.mkdir(exist_ok=False)
assert shutil.disk_usage(root).free>=48*1024**3+a['bytes']+64*1024**2
(out/'forecast.json').write_text(json.dumps({'max_get_requests':1,'max_download_bytes':a['bytes'],'max_elapsed_seconds':1200,'cost_usd_upper_forecast':0.03,'not_actual_invoiced_cost':True,'lambda_calls':0,'source_proof_sha256':hashlib.sha256(raw).hexdigest()},indent=2)+'\n')
s=boto3.Session(profile_name='edinburgh-shyam',region_name='us-west-1')
c=s.client('s3',config=Config(connect_timeout=5,read_timeout=30,retries={'max_attempts':0}))
start=time.monotonic_ns();resp=c.get_object(Bucket=a['bucket'],Key=a['key'],IfMatch=a['etag'],ChecksumMode='ENABLED')
assert resp['ContentLength']==a['bytes'] and resp['ETag']==a['etag']
h=hashlib.sha256();n=0;body=resp['Body'];temp=out/'source-parent.tar.gz.partial'
try:
 with temp.open('xb') as f:
  while True:
   if time.monotonic_ns()-start>1200*10**9:raise TimeoutError('BOUNDED_SOURCE_ARCHIVE_GET_EXPIRED')
   chunk=body.read(min(1024**2,a['bytes']-n+1))
   if not chunk:break
   n+=len(chunk);assert n<=a['bytes'];h.update(chunk);f.write(chunk)
  f.flush();os.fsync(f.fileno())
finally:body.close()
assert n==a['bytes'] and h.hexdigest()==expected
final=out/'runtime99-source-delta-v8-parent.tar.gz';os.rename(temp,final)
r={'status':'EXACT_PARENT_SOURCE_ARCHIVE_REHYDRATED_FULL_GET_VERIFIED','path':str(final.relative_to(root)),'bytes':n,'sha256':h.hexdigest(),'bucket':a['bucket'],'key':a['key'],'etag':resp['ETag'],'version_id':resp.get('VersionId'),'get_request_id':resp['ResponseMetadata'].get('RequestId'),'elapsed_ns':time.monotonic_ns()-start,'get_requests':1,'lambda_calls':0,'source_or_gate_mutation':False,'reserve_access':False}
(out/'result.json').write_text(json.dumps(r,indent=2)+'\n');print(json.dumps(r))
