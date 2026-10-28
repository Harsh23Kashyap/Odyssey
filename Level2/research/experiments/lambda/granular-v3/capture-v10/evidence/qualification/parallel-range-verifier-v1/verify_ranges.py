"""Read-only bounded S3 ranged assembly with explicit full-object provenance."""
import argparse,concurrent.futures,hashlib,json,os,re,tempfile
from pathlib import Path

CHUNK=8*1024**2

def need(ok,code):
 if not ok:raise ValueError(code)
def create(path,value):
 with Path(path).open('x') as f:json.dump(value,f,sort_keys=True,indent=2);f.flush();os.fsync(f.fileno())
def local_identity(path):
 h=hashlib.sha256();size=0
 with Path(path).open('rb') as f:
  for b in iter(lambda:f.read(1048576),b''):h.update(b);size+=len(b)
 return size,h.hexdigest()
def verify(client,bucket,key,expected_bytes,expected_sha,output,version_id=None,chunk=CHUNK,workers=8):
 need(expected_bytes>0 and re.fullmatch('[0-9a-f]{64}',expected_sha),'EXPECTED_IDENTITY_INVALID');need(1<=workers<=8 and 1<=chunk<=CHUNK,'BOUNDS_INVALID')
 need(not any(word in key.lower() for word in ('reserve','confirmation')), 'PROTECTED_KEY')
 output=Path(output);need(not any(any(word in part.lower() for word in ('reserve','confirmation')) for part in output.parts),'PROTECTED_PATH');need(not output.exists() and not output.is_symlink(),'OUTPUT_EXISTS');output.mkdir(parents=False)
 kwargs={'Bucket':bucket,'Key':key}
 if version_id is not None:need(version_id!='null','NULL_IS_NOT_VERSION');kwargs['VersionId']=version_id
 try:
  head=client.head_object(**kwargs);etag=head.get('ETag');actual_version=head.get('VersionId')
  need(head['ResponseMetadata']['HTTPStatusCode']==200 and head.get('ContentLength')==expected_bytes and isinstance(etag,str) and bool(etag),'HEAD_IDENTITY_INVALID')
  if version_id is not None:need(actual_version==version_id,'HEAD_VERSION_CHANGED')
  elif actual_version not in (None,'null'):kwargs['VersionId']=actual_version
  create(output/'head.json',{'bucket':bucket,'key':key,'bytes':expected_bytes,'etag':etag,'version_id':actual_version,'request_id':head['ResponseMetadata'].get('RequestId')})
 except BaseException as error:
  create(output/'failure.json',{'status':'INCOMPLETE_RANGE_VERIFICATION','stage':'HEAD','error_class':type(error).__name__,'message':str(error),'successful_ranges':[]});raise
 ranges=[(i,start,min(expected_bytes-1,start+chunk-1)) for i,start in enumerate(range(0,expected_bytes,chunk))]
 def fetch(spec):
  i,start,end=spec;response=client.get_object(**kwargs,IfMatch=etag,Range=f'bytes={start}-{end}');body=response['Body'];h=hashlib.sha256();count=0
  try:
   need(response['ResponseMetadata']['HTTPStatusCode']==206,'RANGE_HTTP_STATUS');need(response.get('ContentRange')==f'bytes {start}-{end}/{expected_bytes}','CONTENT_RANGE_INVALID');need(response.get('ContentLength')==end-start+1,'RANGE_LENGTH_INVALID');need(response.get('ETag')==etag,'RANGE_ETAG_CHANGED')
   if kwargs.get('VersionId') is not None:need(response.get('VersionId')==kwargs['VersionId'],'RANGE_VERSION_CHANGED')
   else:need(response.get('VersionId') in (None,'null'),'RANGE_VERSION_CHANGED')
   with (output/f'range-{i:06}.bin').open('xb') as f:
    while True:
     b=body.read(min(1048576,end-start+2-count))
     if not b:break
     count+=len(b);need(count<=end-start+1,'RANGE_BODY_TOO_LONG');h.update(b);f.write(b)
    f.flush();os.fsync(f.fileno())
   need(count==end-start+1,'RANGE_BODY_TRUNCATED')
   proof={'index':i,'start':start,'end':end,'bytes':count,'sha256':h.hexdigest(),'etag':etag,'version_id':response.get('VersionId'),'request_id':response['ResponseMetadata'].get('RequestId'),'content_range':response['ContentRange'],'http_status':206};create(output/f'range-{i:06}.json',proof);return proof
  finally:body.close()
 proofs=[]
 try:
  with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
   futures=[pool.submit(fetch,spec) for spec in ranges]
   for future in concurrent.futures.as_completed(futures):proofs.append(future.result())
  ordered=sorted(proofs,key=lambda p:p['index']);need([(p['index'],p['start'],p['end']) for p in ordered]==ranges,'RANGE_COVERAGE_INVALID');h=hashlib.sha256();total=0
  for proof in ordered:
   size,digest=local_identity(output/f"range-{proof['index']:06}.bin");need(size==proof['bytes'] and digest==proof['sha256'],'LOCAL_RANGE_CHANGED')
   with (output/f"range-{proof['index']:06}.bin").open('rb') as f:
    for b in iter(lambda:f.read(1048576),b''):h.update(b);total+=len(b)
  need(total==expected_bytes and h.hexdigest()==expected_sha,'WHOLE_OBJECT_SHA_MISMATCH')
  result={'status':'RANGE_ASSEMBLED_FULL_OBJECT','bucket':bucket,'key':key,'bytes':total,'sha256':h.hexdigest(),'etag':etag,'version_id':kwargs.get('VersionId'),'ranges':ordered,'workers':workers,'chunk_bytes':chunk,'single_full_get':False,'lambda_invocations':0,'ledger_writes':0};create(output/'proof.json',result);return result
 except BaseException as error:
  create(output/'failure.json',{'status':'INCOMPLETE_RANGE_VERIFICATION','error_class':type(error).__name__,'message':str(error),'successful_ranges':sorted(p['index'] for p in proofs)});raise

def scoped_path(root,value,output=False):
 p=Path(value);need('..' not in p.parts,'PATH_TRAVERSAL');p=p if p.is_absolute() else root/p
 need(not any(any(word in part.lower() for word in ('reserve','confirmation')) for part in p.parts),'PROTECTED_PATH')
 current=Path(p.anchor)
 for part in p.parts[1:]:current/=part;need(not current.is_symlink(),'PATH_SYMLINK')
 need(p.is_relative_to(root/'evidence/qualification') or p.is_relative_to(root/'evidence/build'),'LOCAL_SCOPE')
 if output:need(p.parent==root/'evidence/qualification/parallel-range-verifier-v1','OUTPUT_SCOPE')
 return p

def main():
 p=argparse.ArgumentParser();p.add_argument('--root',type=Path,required=True);p.add_argument('--key',required=True);p.add_argument('--local',type=Path,required=True);p.add_argument('--output',type=Path,required=True);p.add_argument('--version-id');a=p.parse_args();root=a.root.absolute();cursor=Path(root.anchor)
 for part in root.parts[1:]:cursor/=part;need(not cursor.is_symlink(),'ROOT_SYMLINK')
 config=json.loads((root/'config/campaign.json').read_bytes());aws=config['aws'];need(a.key.startswith(aws['artifact_prefix'].rstrip('/')+'/') and not any(x in a.key.lower() for x in ('reserve','confirmation')), 'KEY_SCOPE');out=scoped_path(root,a.output,output=True);local=scoped_path(root,a.local);size,digest=local_identity(local)
 import boto3
 from botocore.config import Config
 session=boto3.Session(profile_name=aws['profile'],region_name=aws['region']);sdk=Config(connect_timeout=10,read_timeout=120,retries={'total_max_attempts':1});need(session.client('sts',config=sdk).get_caller_identity()['Account']==aws['account'],'ACCOUNT_MISMATCH');client=session.client('s3',config=sdk);print(json.dumps(verify(client,aws['bucket'],a.key,size,digest,out,a.version_id),sort_keys=True))
if __name__=='__main__':main()
