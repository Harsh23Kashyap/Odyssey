"""Fresh full-byte conditional ranged retrieval; no upload, retry or deletion."""
import concurrent.futures,hashlib,json,os,threading,time
from pathlib import Path
WORKERS=8;RANGE=32*1024**2;READ=1024**2;FILE_CAP=2*1024**3;TOTAL_CAP=4*1024**3;META=160*1024**2;RECEIPT_CAP=4*1024**2

def need(ok,code):
 if not ok:raise ValueError(code)
def encoded(v):return (json.dumps(v,sort_keys=True,indent=2,default=str)+'\n').encode()
def publish(path,value):
 raw=encoded(value);need(len(raw)<=64*1024,'RECEIPT_FILE_CAP')
 with Path(path).open('xb')as f:f.write(raw);f.flush();os.fsync(f.fileno())
 fd=os.open(Path(path).parent,os.O_RDONLY)
 try:os.fsync(fd)
 finally:os.close(fd)
def stable(st):return tuple(getattr(st,k)for k in ('st_dev','st_ino','st_size','st_mtime_ns','st_ctime_ns','st_mode','st_nlink'))
def digest(path):
 h=hashlib.sha256()
 with Path(path).open('rb')as f:
  for b in iter(lambda:f.read(READ),b''):h.update(b)
 return h.hexdigest()
def head_identity(h,expected):
 meta=h.get('ResponseMetadata',{});need(meta.get('HTTPStatusCode')==200 and bool(meta.get('RequestId'))and meta.get('RetryAttempts',0)==0,'HEAD_HTTP_IDENTITY')
 need(h.get('ContentLength')==expected['bytes']and h.get('Metadata',{}).get('sha256')==expected['sha256'],'HEAD_SIZE_METADATA_CHANGED');etag=h.get('ETag');need(isinstance(etag,str)and etag.startswith('"')and etag.endswith('"')and len(etag)<=256,'HEAD_ETAG_REQUIRED')
 return json.loads(json.dumps({k:h.get(k)for k in ['ContentLength','ETag','VersionId','LastModified','Metadata','ChecksumType','ChecksumCRC32','ChecksumCRC32C','ChecksumSHA1','ChecksumSHA256']},default=str))
def verify(client,request,expected,out,free,prior_spools,expected_head):
 """request has exact Bucket/Key; caller supplies reviewed native scope/lock."""
 out=Path(out);need(not out.exists()and not out.is_symlink(),'NEW_OUTPUT_REQUIRED');need(type(expected['bytes'])is int and 0<expected['bytes']<=FILE_CAP,'FILE_CAP');need(len(prior_spools)==2 and all(type(x)is int and 0<=x<=FILE_CAP for x in prior_spools)and sum(prior_spools)+expected['bytes']<=TOTAL_CAP,'THREE_SPOOL_CAP');need(free()>=META+RECEIPT_CAP+expected['bytes'],'FRESH_FULLFILE_PHYSICAL_RESERVE')
 out.mkdir(mode=0o700);stop=threading.Event();write_lock=threading.Lock();proofs={};errors=[];fd=None;metadata_used=0
 def emit(path,value):
  nonlocal metadata_used
  n=len(encoded(value))
  with write_lock:
   need(metadata_used+n<=RECEIPT_CAP and free()>=META+n,'RECEIPT_CAP_OR_PHYSICAL_RESERVE');publish(path,value);metadata_used+=n
 try:
  before=client.head_object(**request,ChecksumMode='ENABLED');emit(out/'head-before.json',before);identity=head_identity(before,expected);need(identity==expected_head,'RECONCILED_HEAD_CHANGED');kwargs=dict(request)
  version=identity['VersionId']
  if version is not None:kwargs['VersionId']=version
  etag=identity['ETag'];specs=[(i,s,min(s+RANGE,expected['bytes'])-1)for i,s in enumerate(range(0,expected['bytes'],RANGE))];emit(out/'intent.json',{'status':'FRESH_RANGE_READ_STARTED_NOT_UPLOAD_OR_UNLINK','request':kwargs,'expected':expected,'head_identity':identity,'ranges':[list(x)for x in specs],'workers':WORKERS,'range_bytes':RANGE,'read_bytes':READ,'prior_spool_bytes':prior_spools,'total_spool_cap':TOTAL_CAP,'metadata_reserve':META,'single_full_get':False})
  path=out/'fresh-object.tar.gz';fd=os.open(path,os.O_RDWR|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600);os.ftruncate(fd,expected['bytes']);file_identity=os.fstat(fd)
  def fetch(spec):
   i,start,end=spec
   if stop.is_set():return None
   args={**kwargs,'IfMatch':etag,'Range':f'bytes={start}-{end}'};emit(out/f'range-{i:04d}-started.json',{'request':args,'started_utc_ns':time.time_ns()});body=None;count=0;h=hashlib.sha256()
   try:
    response=client.get_object(**args);body=response['Body'];metadata=response.get('ResponseMetadata',{});headers={k:response.get(k)for k in ['ContentLength','ContentRange','ETag','VersionId']};headers['ResponseMetadata']=metadata;emit(out/f'range-{i:04d}-response.json',headers)
    need(metadata.get('HTTPStatusCode')==206 and bool(metadata.get('RequestId'))and metadata.get('RetryAttempts',0)==0,'RANGE_HTTP_STATUS');need(response.get('ContentRange')==f'bytes {start}-{end}/{expected["bytes"]}','RANGE_CONTENT_RANGE');need(response.get('ContentLength')==end-start+1,'RANGE_CONTENT_LENGTH');need(response.get('ETag')==etag and response.get('VersionId')==version,'RANGE_ETAG_VERSION')
    while count<end-start+1:
     need(not stop.is_set(),'PEER_RANGE_FAILED');buf=body.read(min(READ,end-start+1-count));need(isinstance(buf,bytes)and buf,'RANGE_TRUNCATED');need(len(buf)<=min(READ,end-start+1-count),'RANGE_OVERFLOW')
     with write_lock:
      need(free()>=META+RECEIPT_CAP+len(buf),'PHYSICAL_METADATA_RESERVE');n=os.pwrite(fd,buf,start+count);need(n==len(buf),'SHORT_POSITIONAL_WRITE')
     h.update(buf);count+=len(buf)
    need(body.read(1)==b'','RANGE_EXTRA_BODY');body.close();body=None;os.fsync(fd);row={'index':i,'start':start,'end':end,'bytes':count,'sha256':h.hexdigest(),'etag':response['ETag'],'version_id':response.get('VersionId'),'request_id':metadata['RequestId'],'http_status':206,'content_range':response['ContentRange'],'completed_utc_ns':time.time_ns()};emit(out/f'range-{i:04d}-finished.json',row);return row
   except BaseException as e:
    stop.set();emit(out/f'range-{i:04d}-failure.json',{'status':'FAILED_RANGE_NOT_RETRIED','index':i,'completed_prefix_bytes':count,'type':type(e).__name__,'message':str(e)[:2048]});raise
   finally:
    if body is not None:body.close()
  # All started workers finish/close before terminal failure. No automatic retry.
  with concurrent.futures.ThreadPoolExecutor(max_workers=WORKERS)as pool:
   futures={pool.submit(fetch,s):s[0]for s in specs}
   for future in concurrent.futures.as_completed(futures):
    try:
     row=future.result()
     if row is not None:proofs[row['index']]=row
    except BaseException as e:errors.append(e);stop.set()
  if errors:raise errors[0]
  ordered=[proofs[i]for i,_,_ in specs];need([(x['index'],x['start'],x['end'])for x in ordered]==specs and sum(x['bytes']for x in ordered)==expected['bytes'],'EXACT_RANGE_COVERAGE');os.fsync(fd);state=os.fstat(fd);need((state.st_dev,state.st_ino,state.st_size)==(file_identity.st_dev,file_identity.st_ino,expected['bytes']),'ASSEMBLY_FILE_CHANGED');os.close(fd);fd=None
  actual=path.stat();need((actual.st_dev,actual.st_ino,actual.st_size)==(state.st_dev,state.st_ino,state.st_size)and actual.st_nlink==1 and not path.is_symlink(),'ASSEMBLY_PATH_CHANGED');need(digest(path)==expected['sha256']and stable(path.stat())==stable(actual),'WHOLE_FRESH_OBJECT_SHA');after=client.head_object(**request,ChecksumMode='ENABLED');emit(out/'head-after.json',after);need(head_identity(after,expected)==identity,'FINAL_HEAD_CHANGED');need(free()>=META+RECEIPT_CAP,'FINAL_METADATA_RESERVE');need(sum(p.stat().st_size for p in out.iterdir()if p.name!='fresh-object.tar.gz')<=RECEIPT_CAP,'METADATA_TOTAL_CAP')
  proof={'status':'FRESH_RANGE_ASSEMBLED_FULL_OBJECT_SHA_VERIFIED_NOT_SINGLE_GET','request':kwargs,'bytes':expected['bytes'],'sha256':expected['sha256'],'head_identity':identity,'ranges':ordered,'fresh_every_byte':True,'single_full_get':False,'prior_partial_reused':False,'automatic_retries':0};emit(out/'range-proof.json',proof);return proof
 except BaseException as e:
  stop.set();emit(out/'failure.json',{'status':'FAILED_FRESH_RANGE_RECOVERY_NO_SUCCESS_OR_UNLINK','type':type(e).__name__,'message':str(e)[:2048],'finished_range_ids':sorted(proofs)});raise
 finally:
  if fd is not None:os.close(fd)
