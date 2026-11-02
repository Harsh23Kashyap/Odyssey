"""Bounded conditional ranged fetch with verified prior finished-range reuse."""
import concurrent.futures,hashlib,json,os,threading,time
from pathlib import Path
WORKERS=8;RANGE=32*1024**2;READ=1024**2;FILE_CAP=2*1024**3;TOTAL_CAP=4*1024**3;META=160*1024**2;RECEIPT_CAP=4*1024**2;ATTEMPTS=3

class RetryableTransportError(Exception): pass
class PeerStopped(Exception): pass
def need(ok,code):
 if not ok: raise ValueError(code)
def encoded(v): return (json.dumps(v,sort_keys=True,indent=2,default=str)+'\n').encode()
def publish(path,value):
 raw=encoded(value);need(len(raw)<=64*1024,'RECEIPT_FILE_CAP')
 with Path(path).open('xb') as f:f.write(raw);f.flush();os.fsync(f.fileno())
 fd=os.open(Path(path).parent,os.O_RDONLY)
 try:os.fsync(fd)
 finally:os.close(fd)
def stable(st):return tuple(getattr(st,k)for k in ('st_dev','st_ino','st_size','st_mtime_ns','st_ctime_ns','st_mode','st_nlink','st_uid'))
def digest(path):
 h=hashlib.sha256()
 with Path(path).open('rb') as f:
  for b in iter(lambda:f.read(READ),b''):h.update(b)
 return h.hexdigest()
def head_identity(h,expected):
 meta=h.get('ResponseMetadata',{});need(meta.get('HTTPStatusCode')==200 and bool(meta.get('RequestId'))and meta.get('RetryAttempts',0)==0,'HEAD_HTTP_IDENTITY')
 need(h.get('ContentLength')==expected['bytes']and h.get('Metadata',{}).get('sha256')==expected['sha256'],'HEAD_SIZE_METADATA_CHANGED')
 etag=h.get('ETag');need(isinstance(etag,str)and etag.startswith('"')and etag.endswith('"')and len(etag)<=256,'HEAD_ETAG_REQUIRED')
 return json.loads(json.dumps({k:h.get(k)for k in ['ContentLength','ETag','VersionId','LastModified','Metadata','ChecksumType','ChecksumCRC32','ChecksumCRC32C','ChecksumSHA1','ChecksumSHA256']},default=str))
def transport_error(exc):
 names={type(exc).__name__}
 cause=exc.__cause__ or exc.__context__
 while cause is not None:
  names.add(type(cause).__name__);cause=cause.__cause__ or cause.__context__
 return bool(names & {'ConnectionClosedError','ReadTimeoutError','ConnectTimeoutError','EndpointConnectionError','ResponseStreamingError','ProtocolError','IncompleteRead','TimeoutError','ConnectionError','RetryableTransportError'})
def _range_hash(fd,start,length):
 h=hashlib.sha256();pos=0
 while pos<length:
  b=os.pread(fd,min(READ,length-pos),start+pos)
  need(isinstance(b,bytes)and b,'PRIOR_RANGE_TRUNCATED')
  h.update(b);pos+=len(b)
 return h.hexdigest()
def load_verified_prior(prior_dir,specs,expected,etag,version):
 if prior_dir is None:return {},None
 root=Path(prior_dir);need(not root.is_symlink()and root.is_dir(),'PRIOR_DIR_INVALID')
 path=root/'fresh-object.tar.gz';need(not path.is_symlink()and path.is_file(),'PRIOR_SPOOL_INVALID')
 fd=os.open(path,os.O_RDONLY|getattr(os,'O_NOFOLLOW',0));st=os.fstat(fd);need(st.st_size==expected['bytes']and st.st_nlink==1 and st.st_uid==os.getuid() and (st.st_mode&0o777)==0o600,'PRIOR_SPOOL_IDENTITY')
 before=stable(st);rows={};receipt_hashes={}
 try:
  for i,start,end in specs:
   receipt=root/f'range-{i:04d}-finished.json'
   if receipt.is_symlink()or not receipt.is_file():continue
   try:
    rst=receipt.lstat();need(rst.st_size<=64*1024,'PRIOR_RECEIPT_CAP');rb=receipt.read_bytes();r=json.loads(rb)
    valid=(r.get('index')==i and r.get('start')==start and r.get('end')==end and r.get('bytes')==end-start+1 and r.get('etag')==etag and r.get('version_id')==version and r.get('http_status')==206 and r.get('content_range')==f'bytes {start}-{end}/{expected["bytes"]}' and isinstance(r.get('request_id'),str) and bool(r['request_id']))
    if not valid:continue
    h=_range_hash(fd,start,end-start+1)
    if h!=r.get('sha256'):continue
    rows[i]={**r,'reused_prior':True};receipt_hashes[i]=hashlib.sha256(rb).hexdigest()
   except (OSError,ValueError,TypeError,json.JSONDecodeError):continue
  need(stable(os.fstat(fd))==before and stable(path.lstat())==before,'PRIOR_SPOOL_CHANGED')
 finally:os.close(fd)
 return rows,{'path':str(path),'identity':{'device':st.st_dev,'inode':st.st_ino,'size':st.st_size,'mode':st.st_mode,'nlink':st.st_nlink},'finished_receipt_sha256':receipt_hashes,'reused_range_ids':sorted(rows)}
def verify(client,request,expected,out,free,prior_spools,expected_head,prior_dir=None):
 """No hidden retries; failed prior bytes are excluded unless receipt and bytes rehash."""
 out=Path(out);need(not out.exists()and not out.is_symlink(),'NEW_OUTPUT_REQUIRED')
 need(type(expected['bytes'])is int and 0<expected['bytes']<=FILE_CAP,'FILE_CAP')
 need(len(prior_spools)==2 and all(type(x)is int and 0<=x<=FILE_CAP for x in prior_spools)and sum(prior_spools)+expected['bytes']<=TOTAL_CAP,'THREE_SPOOL_CAP')
 need(free()>=META+RECEIPT_CAP+expected['bytes'],'FRESH_FULLFILE_PHYSICAL_RESERVE')
 out.mkdir(mode=0o700);stop=threading.Event();write_lock=threading.Lock();proofs={};errors=[];fd=None;metadata_used=0
 def emit(path,value):
  nonlocal metadata_used
  n=len(encoded(value))
  with write_lock:
   need(metadata_used+n<=RECEIPT_CAP and free()>=META+n,'RECEIPT_CAP_OR_PHYSICAL_RESERVE')
   publish(path,value);metadata_used+=n
 try:
  before=client.head_object(**request,ChecksumMode='ENABLED');emit(out/'head-before.json',before)
  identity=head_identity(before,expected);need(identity==expected_head,'RECONCILED_HEAD_CHANGED')
  kwargs=dict(request);version=identity['VersionId'];etag=identity['ETag']
  if version is not None:kwargs['VersionId']=version
  specs=[(i,s,min(s+RANGE,expected['bytes'])-1)for i,s in enumerate(range(0,expected['bytes'],RANGE))]
  reused,prior_meta=load_verified_prior(prior_dir,specs,expected,etag,version)
  emit(out/'intent.json',{'status':'RANGED_GET_STARTED','request':kwargs,'expected':expected,'head_identity':identity,'ranges':[list(x)for x in specs],'workers':WORKERS,'range_bytes':RANGE,'read_bytes':READ,'attempts_per_missing_range':ATTEMPTS,'prior_spool_bytes':prior_spools,'verified_prior':prior_meta,'total_spool_cap':TOTAL_CAP,'metadata_reserve':META,'single_full_get':False})
  path=out/'fresh-object.tar.gz';fd=os.open(path,os.O_RDWR|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600);os.ftruncate(fd,expected['bytes']);file_identity=os.fstat(fd)
  # Copy only receipt-bound ranges after a second byte-by-byte digest check; never alter prior spool.
  if reused:
   src=Path(prior_meta['path']);pfd=os.open(src,os.O_RDONLY|getattr(os,'O_NOFOLLOW',0));pstate=os.fstat(pfd);prior_before=stable(pstate)
   try:
    for i in sorted(reused):
     _,start,end=specs[i];count=0;h=hashlib.sha256()
     while count<end-start+1:
      b=os.pread(pfd,min(READ,end-start+1-count),start+count);need(b,'PRIOR_RANGE_TRUNCATED');need(free()>=META+RECEIPT_CAP+len(b),'PHYSICAL_METADATA_RESERVE')
      h.update(b);n=os.pwrite(fd,b,start+count);need(n==len(b),'SHORT_PRIOR_COPY');count+=len(b)
     need(h.hexdigest()==reused[i]['sha256'],'PRIOR_RANGE_CHANGED_DURING_COPY')
     row={**reused[i],'source_receipt_sha256':prior_meta['finished_receipt_sha256'][i]};proofs[i]=row
     emit(out/f'range-{i:04d}-reused.json',row)
    need(stable(os.fstat(pfd))==prior_before and stable(src.lstat())==prior_before,'PRIOR_SPOOL_CHANGED_DURING_COPY')
   finally:os.close(pfd)
  def fetch(spec):
   i,start,end=spec
   if i in reused:return reused[i]
   if stop.is_set():return None
   emit(out/f'range-{i:04d}-started.json',{'index':i,'start':start,'end':end,'started_utc_ns':time.time_ns(),'max_attempts':ATTEMPTS})
   length=end-start+1
   for attempt in range(1,ATTEMPTS+1):
    if stop.is_set():return None
    args={**kwargs,'IfMatch':etag,'Range':f'bytes={start}-{end}'};body=None;count=0;h=hashlib.sha256()
    emit(out/f'range-{i:04d}-attempt-{attempt}-started.json',{'attempt':attempt,'request':args,'started_utc_ns':time.time_ns()})
    try:
     response=client.get_object(**args);body=response['Body'];metadata=response.get('ResponseMetadata',{})
     headers={k:response.get(k)for k in ['ContentLength','ContentRange','ETag','VersionId']};headers['ResponseMetadata']=metadata
     emit(out/f'range-{i:04d}-attempt-{attempt}-response.json',headers)
     need(metadata.get('HTTPStatusCode')==206 and bool(metadata.get('RequestId'))and metadata.get('RetryAttempts',0)==0,'RANGE_HTTP_STATUS')
     need(response.get('ContentRange')==f'bytes {start}-{end}/{expected["bytes"]}','RANGE_CONTENT_RANGE')
     need(response.get('ContentLength')==length,'RANGE_CONTENT_LENGTH')
     need(response.get('ETag')==etag and response.get('VersionId')==version,'RANGE_ETAG_VERSION')
     while count<length:
      need(not stop.is_set(),'PEER_RANGE_FAILED')
      try:b=body.read(min(READ,length-count))
      except BaseException as exc:
       if transport_error(exc):raise RetryableTransportError(type(exc).__name__) from exc
       raise
      if not isinstance(b,bytes):raise ValueError('RANGE_NONBYTES')
      if not b:raise RetryableTransportError('RANGE_TRUNCATED')
      need(len(b)<=min(READ,length-count),'RANGE_OVERFLOW')
      with write_lock:
       need(free()>=META+RECEIPT_CAP+len(b),'PHYSICAL_METADATA_RESERVE')
       n=os.pwrite(fd,b,start+count);need(n==len(b),'SHORT_POSITIONAL_WRITE')
      h.update(b);count+=len(b)
     try:extra=body.read(1)
     except BaseException as exc:
      if transport_error(exc):raise RetryableTransportError(type(exc).__name__) from exc
      raise
     need(extra==b'','RANGE_EXTRA_BODY')
     body.close();body=None;os.fsync(fd)
     row={'index':i,'start':start,'end':end,'bytes':count,'sha256':h.hexdigest(),'etag':etag,'version_id':version,'request_id':metadata['RequestId'],'http_status':206,'content_range':response['ContentRange'],'completed_utc_ns':time.time_ns(),'attempts_used':attempt}
     emit(out/f'range-{i:04d}-attempt-{attempt}-done.json',row);emit(out/f'range-{i:04d}-finished.json',row)
     return row
    except BaseException as exc:
     retry=transport_error(exc)
     failure={'status':'RETRYABLE_TRANSPORT_FAILURE'if retry else'NONRETRYABLE_RANGE_FAILURE','index':i,'attempt':attempt,'completed_prefix_bytes':count,'prefix_sha256':h.hexdigest(),'type':type(exc).__name__,'message':str(exc)[:1024],'retryable':retry,'utc_ns':time.time_ns()}
     emit(out/f'range-{i:04d}-attempt-{attempt}-failure.json',failure)
     if not retry:
      stop.set();raise
     if attempt==ATTEMPTS:
      stop.set();raise
    finally:
     if body is not None:
      try:body.close()
      except BaseException:pass
   return None
  missing=[s for s in specs if s[0] not in reused]
  with concurrent.futures.ThreadPoolExecutor(max_workers=WORKERS)as pool:
   futures={pool.submit(fetch,s):s[0]for s in missing}
   for future in concurrent.futures.as_completed(futures):
    try:
     row=future.result()
     if row is not None:proofs[row['index']]=row
    except BaseException as exc:errors.append(exc);stop.set()
  if errors:raise errors[0]
  ordered=[proofs[i]for i,_,_ in specs]
  need([(x['index'],x['start'],x['end'])for x in ordered]==specs and sum(x['bytes']for x in ordered)==expected['bytes'],'EXACT_RANGE_COVERAGE')
  os.fsync(fd);state=os.fstat(fd);need((state.st_dev,state.st_ino,state.st_size)==(file_identity.st_dev,file_identity.st_ino,expected['bytes']),'ASSEMBLY_FILE_CHANGED');os.close(fd);fd=None
  actual=path.stat();need((actual.st_dev,actual.st_ino,actual.st_size)==(state.st_dev,state.st_ino,state.st_size)and actual.st_nlink==1 and not path.is_symlink(),'ASSEMBLY_PATH_CHANGED')
  need(digest(path)==expected['sha256']and stable(path.lstat())==stable(actual),'WHOLE_FRESH_OBJECT_SHA')
  after=client.head_object(**request,ChecksumMode='ENABLED');emit(out/'head-after.json',after);need(head_identity(after,expected)==identity,'FINAL_HEAD_CHANGED')
  need(free()>=META+RECEIPT_CAP,'FINAL_METADATA_RESERVE');need(sum(p.stat().st_size for p in out.iterdir()if p.name!='fresh-object.tar.gz')<=RECEIPT_CAP,'METADATA_TOTAL_CAP')
  proof={'status':'RANGED_ASSEMBLY_FULL_OBJECT_SHA_VERIFIED_NOT_SINGLE_GET','request':kwargs,'bytes':expected['bytes'],'sha256':expected['sha256'],'head_identity':identity,'ranges':ordered,'fresh_ranges':len(specs)-len(reused),'verified_prior_ranges':sorted(reused),'prior_spool_reused':bool(reused),'fresh_every_byte_bound_to_etag':True,'single_full_get':False,'attempts_per_missing_range_max':ATTEMPTS,'automatic_retries':0};emit(out/'range-proof.json',proof);return proof
 except BaseException as exc:
  stop.set();emit(out/'failure.json',{'status':'FAILED_RANGED_RECOVERY_NO_SUCCESS_OR_UNLINK','type':type(exc).__name__,'message':str(exc)[:2048],'finished_range_ids':sorted(proofs)});raise
 finally:
  if fd is not None:os.close(fd)
