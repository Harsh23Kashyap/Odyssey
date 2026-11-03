"""Bounded-memory tar.gz multipart archive writer with full remote member readback."""
from __future__ import annotations
import base64, hashlib, json, os, stat, tarfile
from pathlib import Path

PART_BYTES=8*1024*1024
BLOCK_BYTES=1024*1024
MAX_ARCHIVE_BYTES=512*1024*1024

class ArchiveError(RuntimeError): pass

def need(condition,code):
 if not condition: raise ArchiveError(code)

def sha(path):
 h=hashlib.sha256()
 with Path(path).open("rb") as f:
  for block in iter(lambda:f.read(BLOCK_BYTES),b""):h.update(block)
 return h.hexdigest()

def write_receipt(run_dir,name,value):
 path=Path(run_dir)/name
 raw=(json.dumps(value,indent=2,sort_keys=True)+"\n").encode()
 fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
 with os.fdopen(fd,"wb") as f:f.write(raw);f.flush();os.fsync(f.fileno())
 dfd=os.open(Path(run_dir),os.O_RDONLY)
 try:os.fsync(dfd)
 finally:os.close(dfd)

def append_jsonl(path,value):
 raw=(json.dumps(value,sort_keys=True,separators=(",",":"))+"\n").encode()
 fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_APPEND,0o600)
 try:
  view=memoryview(raw)
  while view:
   n=os.write(fd,view)
   if n<=0:raise OSError("ARCHIVE_JOURNAL_NO_PROGRESS")
   view=view[n:]
  os.fsync(fd)
 finally:os.close(fd)

def verify_source(source,rows,source_identity):
 source=Path(source);st=source.lstat()
 need(stat.S_ISDIR(st.st_mode) and
  (st.st_dev,st.st_ino,st.st_mode&0o777,st.st_mtime_ns)==
  (source_identity["dev"],source_identity["inode"],source_identity["mode"],source_identity["mtime_ns"]),
  "SOURCE_DIRECTORY_IDENTITY")
 paths=list(source.rglob("*"))
 need(not any(p.is_symlink() for p in paths),"SOURCE_TREE_SYMLINK")
 actual={p.relative_to(source).as_posix() for p in paths if p.is_file()}
 expected={row["path"] for row in rows}
 need(actual==expected,"SOURCE_FILE_SET")
 for row in rows:
  path=source/row["path"]
  try:st=path.lstat()
  except OSError as error:raise ArchiveError("SOURCE_MEMBER_MISSING:"+row["path"]) from error
  need(stat.S_ISREG(st.st_mode) and st.st_nlink==1 and
   (st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns,st.st_mode&0o777)==
   (row["dev"],row["inode"],row["bytes"],row["mtime_ns"],row["mode"]) and
   sha(path)==row["sha256"],"SOURCE_MEMBER_IDENTITY_OR_SHA:"+row["path"])

class _ArchiveSink:
 def __init__(self,s3,bucket,key,upload_id,run_dir,expected_owner,max_bytes):
  self.s3=s3;self.bucket=bucket;self.key=key;self.upload_id=upload_id;self.run_dir=Path(run_dir)
  self.expected_owner=expected_owner;self.max_bytes=max_bytes
  self.buffer=bytearray();self.digest=hashlib.sha256();self.bytes=0;self.parts=[]
 def write(self,data):
  self.bytes+=len(data);need(self.bytes<=self.max_bytes,"COMPRESSED_ARCHIVE_CAP")
  self.digest.update(data);self.buffer.extend(data)
  while len(self.buffer)>=PART_BYTES:
   block=bytes(self.buffer[:PART_BYTES]);del self.buffer[:PART_BYTES];self._upload(block)
  return len(data)
 def tell(self):return self.bytes
 def flush(self):pass
 def _upload(self,block):
  number=len(self.parts)+1;need(number<=64,"PART_COUNT_CAP")
  checksum=base64.b64encode(hashlib.sha256(block).digest()).decode("ascii")
  result=self.s3.upload_part(Bucket=self.bucket,Key=self.key,UploadId=self.upload_id,
   PartNumber=number,Body=block,ContentLength=len(block),ChecksumSHA256=checksum,
   ExpectedBucketOwner=self.expected_owner)
  etag=result.get("ETag")
  need(etag and result.get("ChecksumSHA256")==checksum,"PART_CHECKSUM_RESPONSE")
  item={"PartNumber":number,"ETag":etag,"ChecksumSHA256":checksum}
  self.parts.append(item)
  append_jsonl(self.run_dir/"parts.jsonl",{"part":number,"bytes":len(block),
   "etag":etag,"checksum_sha256":checksum,
   "request_id":result.get("ResponseMetadata",{}).get("RequestId")})

class _RemoteReader:
 def __init__(self,body,cap):
  self.body=body;self.cap=cap;self.bytes=0;self.digest=hashlib.sha256()
 def read(self,size=-1):
  if size<0:size=BLOCK_BYTES
  block=self.body.read(min(size,BLOCK_BYTES));self.bytes+=len(block)
  need(self.bytes<=self.cap,"REMOTE_ARCHIVE_OVERRUN")
  self.digest.update(block);return block

def archive_output(*,s3,source,rows,source_identity,bucket,key,expected_owner,
                   run_dir,manifest_sha256,manifest_file_sha256,root_review_sha256,scenario_id,run_id,
                   selected_scope,selected_count,selected_bytes,identity,max_bytes=MAX_ARCHIVE_BYTES,headroom=lambda:None):
 """Archive exact verified rows; caller holds campaign lock and performs source review."""
 source=Path(source);run_dir=Path(run_dir)
 need(run_dir.is_dir() and not run_dir.is_symlink(),"RUN_DIRECTORY")
 need(isinstance(rows,list) and 0<len(rows)<=600,"ROW_COUNT")
 source_bytes=sum(r["bytes"] for r in rows)
 need(source_bytes<=512*1024*1024,"SOURCE_BYTE_CAP")
 headroom();verify_source(source,rows,source_identity)
 result={"status":"STARTED","source":str(source),"source_bytes":source_bytes,
  "file_count":len(rows),"bucket":bucket,"key":key,"manifest_sha256":manifest_sha256,
  "manifest_file_sha256":manifest_file_sha256,"inventory_sha256":manifest_file_sha256,
  "root_review_sha256":root_review_sha256,
  "selected_scope":selected_scope,"selected_count":selected_count,"selected_bytes":selected_bytes,
  "scenario_id":scenario_id,"run_id":run_id,"expected_owner":expected_owner,
  "buffer_bytes":PART_BYTES,"max_archive_bytes":max_bytes,"identity":identity,
  "source_retained":True,"archive_created":False}
 write_receipt(run_dir,"stream-intent.json",result)
 upload_id=None;completion_attempted=False;complete_confirmed=False
 try:
  created=s3.create_multipart_upload(Bucket=bucket,Key=key,ContentType="application/gzip",
   ChecksumAlgorithm="SHA256",ChecksumType="COMPOSITE",ExpectedBucketOwner=expected_owner,
   Metadata={"manifest-sha256":manifest_sha256,"source-bytes":str(source_bytes),
    "scenario-id":scenario_id,"run-id":run_id})
  upload_id=created["UploadId"]
  write_receipt(run_dir,"multipart-started.json",{"upload_id":upload_id,"key":key,
   "request_id":created.get("ResponseMetadata",{}).get("RequestId"),"expected_owner":expected_owner})
  sink=_ArchiveSink(s3,bucket,key,upload_id,run_dir,expected_owner,max_bytes)
  with tarfile.open(fileobj=sink,mode="w|gz",compresslevel=6,format=tarfile.PAX_FORMAT) as archive:
   for row in rows:archive.add(source/row["path"],arcname=row["path"],recursive=False)
  if sink.buffer:sink._upload(bytes(sink.buffer));sink.buffer.clear()
  headroom();verify_source(source,rows,source_identity)
  write_receipt(run_dir,"complete-intent.json",{"bytes":sink.bytes,
   "sha256":sink.digest.hexdigest(),"parts":sink.parts,"part_count":len(sink.parts)})
  completion_attempted=True
  try:
   completed=s3.complete_multipart_upload(Bucket=bucket,Key=key,UploadId=upload_id,
    MultipartUpload={"Parts":sink.parts},IfNoneMatch="*",ChecksumType="COMPOSITE",
    ExpectedBucketOwner=expected_owner)
   complete_confirmed=True
   write_receipt(run_dir,"complete-result.json",{"request_id":completed.get("ResponseMetadata",{}).get("RequestId"),
    "etag":completed.get("ETag"),"version_id":completed.get("VersionId")})
  except Exception as error:
   write_receipt(run_dir,"complete-uncertainty.json",{"error_type":type(error).__name__,
    "message":str(error),"blind_retry":False,"upload_id":upload_id,"key":key})
  remote=s3.get_object(Bucket=bucket,Key=key,ExpectedBucketOwner=expected_owner)
  need(remote["ContentLength"]==sink.bytes,"REMOTE_CONTENT_LENGTH")
  reader=_RemoteReader(remote["Body"],sink.bytes);seen={}
  try:
   with tarfile.open(fileobj=reader,mode="r|gz") as archive:
    for member in archive:
     need(member.name in {r["path"] for r in rows} and member.name not in seen,"REMOTE_MEMBER_PATH")
     row=next(r for r in rows if r["path"]==member.name)
     need(member.isfile() and member.size==row["bytes"],"REMOTE_MEMBER_TYPE_OR_SIZE")
     digest=hashlib.sha256();size=0
     with archive.extractfile(member) as stream:
      for block in iter(lambda:stream.read(BLOCK_BYTES),b""):size+=len(block);digest.update(block)
     need((size,digest.hexdigest())==(row["bytes"],row["sha256"]),"REMOTE_MEMBER_SHA:"+member.name)
     seen[member.name]=(size,digest.hexdigest())
   while reader.read(BLOCK_BYTES):pass
  finally:remote["Body"].close()
  need(set(seen)=={r["path"] for r in rows},"REMOTE_MEMBER_COVERAGE")
  need(reader.bytes==sink.bytes and reader.digest.hexdigest()==sink.digest.hexdigest(),"REMOTE_COMPRESSED_SHA")
  verify_source(source,rows,source_identity);headroom()
  proof={"status":"REMOTE_ARCHIVE_ALL_MEMBERS_AND_COMPRESSED_SHA_VERIFIED",
   "range":"FULL_GET","single_full_get":True,"bucket":bucket,"key":key,
   "bytes":reader.bytes,"sha256":reader.digest.hexdigest(),"etag":remote.get("ETag"),
   "version_id":remote.get("VersionId"),"request_id":remote.get("ResponseMetadata",{}).get("RequestId"),
   "file_count":len(rows),"source_bytes":source_bytes,"manifest_sha256":manifest_sha256,
   "manifest_file_sha256":manifest_file_sha256,"inventory_sha256":manifest_file_sha256,
   "root_review_sha256":root_review_sha256,
   "selected_scope":selected_scope,"selected_count":selected_count,"selected_bytes":selected_bytes,
   "scenario_id":scenario_id,"run_id":run_id,"identity":identity,
   "source_retained":True,"offload_performed":False}
  write_receipt(run_dir,"remote-proof.json",proof)
  return proof
 except BaseException as error:
  write_receipt(run_dir,"failed.json",{"error_type":type(error).__name__,"message":str(error),
   "upload_id":upload_id,"completion_attempted":completion_attempted,
   "complete_confirmed":complete_confirmed,"reconciliation_required":completion_attempted,
   "source_retained":True,"bucket":bucket,"key":key})
  if upload_id and not completion_attempted:
   try:
    response=s3.abort_multipart_upload(Bucket=bucket,Key=key,UploadId=upload_id,
     ExpectedBucketOwner=expected_owner)
    write_receipt(run_dir,"abort-result.json",{"status":"ABORT_SUCCEEDED",
     "request_id":response.get("ResponseMetadata",{}).get("RequestId")})
   except Exception as abort_error:
    write_receipt(run_dir,"abort-failed.json",{"error_type":type(abort_error).__name__,
     "message":str(abort_error),"upload_id":upload_id})
  raise
