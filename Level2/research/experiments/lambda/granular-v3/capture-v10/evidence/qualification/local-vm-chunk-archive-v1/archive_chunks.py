"""Fixed03/04 immutable chunks; service SHA proofs, never a remote whole-archive SHA claim."""
import argparse,base64,concurrent.futures,hashlib,json,os,tempfile
from pathlib import Path
HERE=Path(__file__).resolve().parent
CAPTURE=HERE.parents[2]
STORE=CAPTURE/'evidence/build/inactive-vm-local-archives-r1'
BUCKET='harsh-lambda-full-v1-356764711652'
PREFIX='campaigns/lambda-granular-v3-capture-r10/local-cache/vm-chunks/'
PART=8*1024**2
FIXED={'output-03.qcow2.zst':(590585493,'8b204228102543f7d43756508240230eb00f47d0c624ee3884a416e7a133f4ed'),'output-04.qcow2.zst':(573291385,'85604c4a9524ea77f727f0dffefe1b459f2b653599ae2b58e110a6b4f24920a2')}
def need(ok,code):
 if not ok:raise ValueError(code)
def sha(p):
 h=hashlib.sha256()
 with Path(p).open('rb') as f:
  for b in iter(lambda:f.read(1048576),b''):h.update(b)
 return h.hexdigest()
def save(p,v):
 need(not p.is_symlink(),'RECEIPT_SYMLINK')
 if p.exists():
  previous=p.read_bytes();history=p.with_name(p.name+'.history-'+hashlib.sha256(previous).hexdigest())
  if not history.exists():
   with history.open('xb') as f:f.write(previous);f.flush();os.fsync(f.fileno())
 fd,tmp=tempfile.mkstemp(dir=p.parent,prefix='.receipt-')
 try:
  with os.fdopen(fd,'w') as f:json.dump(v,f,sort_keys=True,indent=2);f.flush();os.fsync(f.fileno())
  os.replace(tmp,p)
 finally:
  if os.path.exists(tmp):os.unlink(tmp)
def code(error):
 response=getattr(error,'response',None);return str(response.get('Error',{}).get('Code')) if isinstance(response,dict) else None
def lexical(p):
 p=Path(p).absolute();need('..' not in p.parts,'PATH_TRAVERSAL');q=Path(p.anchor)
 for part in p.parts[1:]:q/=part;need(not q.is_symlink(),'PATH_SYMLINK')
 return p
def head_verified(s3,key,digest,size):
 try:h=s3.head_object(Bucket=BUCKET,Key=key,ChecksumMode='ENABLED')
 except Exception as error:
  if code(error) in ('404','NoSuchKey','NotFound'):return None
  raise
 need(h.get('ResponseMetadata',{}).get('HTTPStatusCode')==200 and bool(h.get('ETag')) and bool(h.get('ResponseMetadata',{}).get('RequestId')),'HEAD_RESPONSE_IDENTITY')
 need(h.get('ChecksumSHA256')==base64.b64encode(bytes.fromhex(digest)).decode() and h.get('ChecksumType')=='FULL_OBJECT' and h.get('ContentLength')==size,'SERVICE_CHUNK_SHA_OR_SIZE_MISMATCH')
 return {'key':key,'sha256':digest,'bytes':size,'etag':h.get('ETag'),'version_id':h.get('VersionId'),'checksum_type':'FULL_OBJECT','service_sha256_base64':h['ChecksumSHA256'],'head_request_id':h.get('ResponseMetadata',{}).get('RequestId')}
def publish(s3,data,key,events):
 from botocore.exceptions import ConnectionClosedError,ReadTimeoutError,ConnectTimeoutError,EndpointConnectionError
 digest=hashlib.sha256(data).hexdigest();size=len(data)
 for attempt in range(1,3):
  proof=head_verified(s3,key,digest,size)
  if proof is not None:return proof
  try:
   s3.put_object(Bucket=BUCKET,Key=key,Body=data,ContentLength=size,ChecksumAlgorithm='SHA256',ChecksumSHA256=base64.b64encode(bytes.fromhex(digest)).decode(),IfNoneMatch='*')
   events.append({'attempt':attempt,'outcome':'PUT_ACKNOWLEDGED'})
  except Exception as error:
   ambiguous=isinstance(error,(ConnectionClosedError,ReadTimeoutError,ConnectTimeoutError,EndpointConnectionError));conflict=code(error) in ('412','PreconditionFailed')
   events.append({'attempt':attempt,'outcome':'CONDITIONAL_CONFLICT' if conflict else 'TRANSPORT_ACK_UNKNOWN' if ambiguous else 'DEFINITE_PUT_FAILURE','error_class':type(error).__name__,'error_code':code(error)})
   if not(ambiguous or conflict):raise
  # A retry is permitted only after service HEAD establishes exact absence.
  proof=head_verified(s3,key,digest,size)
  if proof is not None:return proof
 raise ValueError('PART_NOT_SERVICE_VERIFIED_AFTER_TWO_CONDITIONAL_PUTS')
def archive(s3,path,size,digest,output,part=PART):
 path=lexical(path);output=lexical(output);need(1<=part<=PART,'PART_BOUND');need(path.stat().st_size==size and sha(path)==digest,'LOCAL_ARCHIVE_CHANGED_BEFORE');need(not output.is_symlink(),'OUTPUT_SYMLINK');output.mkdir(exist_ok=True)
 def task(spec):
  index,start,count=spec;events=[];receipt=output/f'part-{index:05}.json'
  try:
   with path.open('rb') as f:f.seek(start);data=f.read(count)
   need(len(data)==count,'LOCAL_PART_TRUNCATED');h=hashlib.sha256(data).hexdigest();proof=publish(s3,data,PREFIX+h,events);row={'index':index,'offset':start,**proof};save(receipt,{'status':'PART_SERVICE_VERIFIED','part':row,'put_events':events});return row
  except BaseException as error:save(receipt,{'status':'PART_INCOMPLETE','index':index,'offset':start,'error_class':type(error).__name__,'error_code':code(error),'put_events':events});raise
 specs=[(i,start,min(part,size-start)) for i,start in enumerate(range(0,size,part))]
 with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:rows=list(pool.map(task,specs))
 need([(r['index'],r['offset'],r['bytes']) for r in rows]==specs and sum(r['bytes'] for r in rows)==size,'PART_COVERAGE_INVALID');need(path.stat().st_size==size and sha(path)==digest,'LOCAL_ARCHIVE_CHANGED_AFTER')
 # Request IDs change on a resumed HEAD; retain them in per-part receipts,
 # but keep the reconstruction index stable across verified retries.
 stable_rows=[{k:v for k,v in row.items() if k!='head_request_id'} for row in rows]
 index={'schema_version':1,'status':'CHUNKED_ARCHIVE_RECONSTRUCTION_INDEX','original_archive_sha256':digest,'original_archive_bytes':size,'parts':stable_rows,'reconstruction':'Concatenate part bytes in index order; verify original archive SHA256 and length before decompression.','whole_remote_archive_sha256_verified':False}
 raw=(json.dumps(index,sort_keys=True,separators=(',',':'))+'\n').encode();index_path=output/'index.json'
 if index_path.exists():need(not index_path.is_symlink() and index_path.read_bytes()==raw,'EXISTING_INDEX_CHANGED')
 else:
  with index_path.open('xb') as f:f.write(raw);f.flush();os.fsync(f.fileno())
 events=[];proof=publish(s3,raw,PREFIX+'indices/'+hashlib.sha256(raw).hexdigest(),events)
 need(path.stat().st_size==size and sha(path)==digest,'LOCAL_ARCHIVE_CHANGED_BEFORE_RECEIPT');result={'status':'CHUNKED_ARCHIVE_PARTS_AND_INDEX_SERVICE_SHA256_VERIFIED','original_archive_sha256':digest,'original_archive_bytes':size,'parts':len(rows),'index_service_proof':proof,'index_put_events':events,'whole_remote_archive_sha256_verified':False,'independent_download_verification':False,'local_archive_retained':True};save(output/'receipt.json',result);return result

def main():
 p=argparse.ArgumentParser();p.add_argument('--execute',action='store_true');a=p.parse_args();paths=[]
 for name,(size,digest) in FIXED.items():
  path=lexical(STORE/name);need(not path.is_symlink() and path.is_file(),'FIXED_ARCHIVE_INVALID');need(path.stat().st_size==size and sha(path)==digest,'FIXED_ARCHIVE_CHANGED');paths.append((path,size,digest))
 if not a.execute:print(json.dumps({'status':'FIXED_TWO_ARCHIVE_PREFLIGHT','files':2,'aws_calls':0}));return
 import boto3
 from botocore.config import Config
 session=boto3.Session(profile_name='edinburgh-shyam',region_name='us-west-1');cfg=Config(connect_timeout=10,read_timeout=120,retries={'total_max_attempts':1});identity=session.client('sts',config=cfg).get_caller_identity();need(identity['Account']=='356764711652' and identity['Arn'].endswith(':user/harsh'),'AWS_IDENTITY');s3=session.client('s3',config=cfg)
 for path,size,digest in paths:print(json.dumps(archive(s3,path,size,digest,HERE/('parts-'+digest)),sort_keys=True),flush=True)
if __name__=='__main__':main()
