import argparse,base64,gzip,hashlib,json,os,subprocess,sys,time,uuid,zlib
from urllib.parse import quote
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]; HERE=Path(__file__).resolve().parent
SRC=Path("evidence/qualification/repaired-instrument-linux-qualification-v1/actual-bootstrap-al2023-run003-work/fresh-overlay.qcow2")
PARENT=Path("evidence/qualification/memory-probe/full-system-x86-v1/run-003/offline-run.qcow2")
PARENT_SHA="5a0a0321726472b76b64b16ec20838cf5d7410a1fbcf863e8719bbfbb831c5d7"
BUCKET="harsh-lambda-full-v1-356764711652"; ACCOUNT="356764711652"; PROFILE="edinburgh-shyam"; REGION="us-west-1"
PREFIX="campaigns/lambda-granular-v3-capture-r10/qualification/closed-vm-run003-gzip-archive-v1"
PART=8*1024*1024; DECODE=1024*1024; MAX_SRC=2*1024**3; MAX_ENC=4*1024**3
class ArchiveError(RuntimeError): pass
class PartUploadFailure(ArchiveError): pass
class CompleteAmbiguous(ArchiveError): pass
class RemoteProofError(ArchiveError): pass
def need(x,code):
 if not x: raise ArchiveError(code)
def digest(p):
 h=hashlib.sha256(); n=0
 with Path(p).open("rb") as f:
  for b in iter(lambda:f.read(1024*1024),b""): n+=len(b);h.update(b)
 return n,h.hexdigest()
def json_safe(v):
 if hasattr(v,"isoformat"):return v.isoformat()
 if isinstance(v,dict):return {str(k):json_safe(x) for k,x in v.items()}
 if isinstance(v,(list,tuple)):return [json_safe(x) for x in v]
 if v is None or isinstance(v,(str,int,float,bool)):return v
 return str(v)
def durable(p,obj):
 p=Path(p); fd=os.open(p,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
 with os.fdopen(fd,"w") as f: json.dump(json_safe(obj),f,sort_keys=True,indent=2);f.write("\n");f.flush();os.fsync(f.fileno())
 d=os.open(p.parent,os.O_RDONLY);os.fsync(d);os.close(d)
def append_durable(p,obj):
 p=Path(p);raw=(json.dumps(json_safe(obj),sort_keys=True,separators=(",",":"))+"\n").encode();fd=os.open(p,os.O_WRONLY|os.O_CREAT|os.O_APPEND,0o600)
 try:
  view=memoryview(raw)
  while view:
   written=os.write(fd,view)
   if written<=0:raise OSError("receipt write made no progress")
   view=view[written:]
  os.fsync(fd)
 finally:os.close(fd)
 d=os.open(p.parent,os.O_RDONLY);os.fsync(d);os.close(d)
class Sink:
 def __init__(self,s3,uid,bucket,key,n,sha,progress=None):
  self.s3=s3;self.uid=uid;self.bucket=bucket;self.key=key;self.expected_n=n;self.expected_sha=sha
  self.dec=zlib.decompressobj(31);self.eh=hashlib.sha256();self.dh=hashlib.sha256()
  self.en=0;self.dn=0;self.pending=bytearray();self.parts=[];self.closed=False;self.progress=progress
 def write(self,data):
  if self.closed: raise ArchiveError("SINK_CLOSED")
  v=memoryview(data)
  for off in range(0,len(v),1024*1024):
   b=bytes(v[off:off+1024*1024]);self.en+=len(b);need(self.en<=MAX_ENC,"ENCODED_LIMIT");self.eh.update(b)
   tail=b
   while tail:
    old_len=len(tail);out=self.dec.decompress(tail,DECODE);new_tail=self.dec.unconsumed_tail
    if out:self.dn+=len(out);need(self.dn<=MAX_SRC,"DECODED_LIMIT");self.dh.update(out)
    if new_tail and len(new_tail)==old_len and not out:raise ArchiveError("DECODE_NO_PROGRESS")
    tail=new_tail
   self.pending.extend(b)
   while len(self.pending)>=PART:self._send(bytes(self.pending[:PART]));del self.pending[:PART]
  return len(data)
 def _send(self,b):
  pn=len(self.parts)+1;c=base64.b64encode(hashlib.sha256(b).digest()).decode()
  try:r=self.s3.upload_part(Bucket=self.bucket,Key=self.key,UploadId=self.uid,PartNumber=pn,Body=b,ContentLength=len(b),ChecksumSHA256=c,ExpectedBucketOwner=ACCOUNT)
  except BaseException as e:raise PartUploadFailure("UPLOAD_PART_FAILED_PRESERVE_SOURCE_AND_UPLOAD") from e
  entry={"PartNumber":pn,"ETag":r.get("ETag"),"ChecksumSHA256":r.get("ChecksumSHA256"),"expected_checksum_sha256":c,"bytes":len(b),"request_id":r.get("ResponseMetadata",{}).get("RequestId")}
  if self.progress:self.progress(entry)
  need(entry["ETag"] and entry["ChecksumSHA256"]==c and entry["request_id"],"PART_RESPONSE_INVALID_PRESERVE_STATE")
  self.parts.append({"PartNumber":pn,"ETag":entry["ETag"],"ChecksumSHA256":c,"bytes":len(b),"request_id":entry["request_id"]})
 def finish(self):
  if self.pending:self._send(bytes(self.pending));self.pending.clear()
  self.closed=True
  need(self.dec.eof and not self.dec.unused_data and not self.dec.unconsumed_tail,"GZIP_EOF_OR_TRAILING")
  need((self.dn,self.dh.hexdigest())==(self.expected_n,self.expected_sha),"DECODED_SOURCE_MISMATCH")
  return {"encoded_bytes":self.en,"encoded_sha256":self.eh.hexdigest(),"decoded_bytes":self.dn,"decoded_sha256":self.dh.hexdigest(),"gzip_eof":self.dec.eof,"parts":self.parts}
def stream_upload(source,s3,bucket,key,before,run=None):
 c=s3.create_multipart_upload(Bucket=bucket,Key=key,ContentType="application/vnd.vm.qcow2+gzip",ChecksumAlgorithm="SHA256",ChecksumType="COMPOSITE",ExpectedBucketOwner=ACCOUNT,Metadata={"source-sha256":before[1],"source-bytes":str(before[0])})
 uid=c.get("UploadId");need(uid,"NO_UPLOAD_ID")
 if run:durable(Path(run)/"multipart-created.json",{"upload_id":uid,"bucket":bucket,"key":key,"status":"MULTIPART_CREATED_PARTS_MAY_FOLLOW"})
 sink=Sink(s3,uid,bucket,key,*before,progress=(lambda x:append_durable(Path(run)/"part-receipts.jsonl",x)) if run else None)
 raw=Path(source).open("rb");gz=gzip.GzipFile(fileobj=sink,mode="wb",filename="",mtime=int(Path(source).stat().st_mtime),compresslevel=1)
 try:
  for b in iter(lambda:raw.read(PART),b""):gz.write(b)
  gz.close()
 except BaseException:
  sink.closed=True
  gz.fileobj=None
  raise
 finally:raw.close()
 result=sink.finish();need(digest(source)==before,"SOURCE_CHANGED_DURING_STREAM")
 result["upload_id"]=uid
 # Errors after this call are ambiguous; never retry or abort multipart state.
 parts=[{k:x[k] for k in ("PartNumber","ETag","ChecksumSHA256")} for x in sink.parts]
 if run:durable(Path(run)/"complete-started.json",{"status":"COMPLETE_MULTIPART_STARTED_AMBIGUOUS_ON_FAILURE","upload_id":uid,"key":key,"part_count":len(parts),"parts":parts})
 try:result["complete_response"]=s3.complete_multipart_upload(Bucket=bucket,Key=key,UploadId=uid,MultipartUpload={"Parts":parts},IfNoneMatch="*",ChecksumType="COMPOSITE",ExpectedBucketOwner=ACCOUNT)
 except BaseException as e:raise CompleteAmbiguous("MULTIPART_COMPLETE_AMBIGUOUS_PRESERVE_SOURCE_AND_PARTS_NO_RETRY") from e
 return result
def copy_proof(s3,stage,final,a):
 h=s3.head_object(Bucket=BUCKET,Key=stage,ChecksumMode="ENABLED",ExpectedBucketOwner=ACCOUNT)
 need(h.get("ContentLength")==a["encoded_bytes"] and h.get("ETag"),"STAGING_HEAD")
 need(h.get("Metadata",{}).get("source-sha256")==a["decoded_sha256"] and h.get("Metadata",{}).get("source-bytes")==str(a["decoded_bytes"]),"STAGING_SOURCE_METADATA")
 cs="/"+BUCKET+"/"+quote(stage,safe="/")+("?versionId="+quote(h["VersionId"],safe="") if h.get("VersionId") else "")
 r=s3.copy_object(Bucket=BUCKET,Key=final,CopySource=cs,CopySourceIfMatch=h["ETag"],IfNoneMatch="*",ChecksumAlgorithm="SHA256",MetadataDirective="REPLACE",Metadata={"sha256":a["encoded_sha256"],"source_sha256":a["decoded_sha256"],"source_bytes":str(a["decoded_bytes"])},ExpectedBucketOwner=ACCOUNT)
 cr=r.get("CopyObjectResult",{});need(base64.b64decode(cr.get("ChecksumSHA256",""),validate=True).hex()==a["encoded_sha256"],"COPY_RESPONSE_SHA")
 f=s3.head_object(Bucket=BUCKET,Key=final,ChecksumMode="ENABLED",ExpectedBucketOwner=ACCOUNT)
 need(f.get("ContentLength")==a["encoded_bytes"] and f.get("ChecksumType")=="FULL_OBJECT" and base64.b64decode(f.get("ChecksumSHA256",""),validate=True).hex()==a["encoded_sha256"],"FINAL_HEAD_SHA")
 return {"source_head":{"etag":h["ETag"],"version_id":h.get("VersionId"),"bytes":h["ContentLength"],"checksum_type":h.get("ChecksumType"),"checksum_sha256":h.get("ChecksumSHA256")},"copy_response":{"etag":cr.get("ETag"),"version_id":r.get("VersionId"),"checksum_type":cr.get("ChecksumType"),"checksum_sha256":cr.get("ChecksumSHA256"),"request_id":r.get("ResponseMetadata",{}).get("RequestId")},"final_head":{"etag":f["ETag"],"version_id":f.get("VersionId"),"bytes":f["ContentLength"],"checksum_type":f["ChecksumType"],"checksum_sha256":f["ChecksumSHA256"]}}
def guards(root,src):
 need(src==root/SRC and not src.is_symlink(),"SOURCE_PATH")
 st=src.stat();need(src.is_file() and st.st_nlink==1 and st.st_size<=MAX_SRC,"SOURCE_SHAPE")
 ps=subprocess.run(["/bin/ps","-axo","comm="],capture_output=True,text=True);need(ps.returncode==0,"PS_FAILED")
 need(not any(Path(x.strip()).name.startswith(("qemu-system","qemu-kvm")) for x in ps.stdout.splitlines() if x.strip()),"QEMU_ACTIVE")
 l=subprocess.run(["/usr/sbin/lsof","-nP","-t","--",str(src)],capture_output=True,text=True)
 need(l.returncode==1 and not l.stdout.strip() and not l.stderr.strip(),"SOURCE_OPEN_OR_LSOF_FAILED")
 return st
def main():
 p=argparse.ArgumentParser();p.add_argument("--execute-reviewed",action="store_true");p.add_argument("--review",default=str(HERE/"root-review.json"));a=p.parse_args()
 need(a.execute_reviewed,"EXPLICIT_REVIEWED_EXECUTION_REQUIRED")
 sys.path.insert(0,str(ROOT/"python"));from actions import campaign_lock
 src=ROOT/SRC;parent=ROOT/PARENT;review=json.loads(Path(a.review).read_text())
 need(review.get("status")=="ROOT_APPROVED_EXACT_RUN003_VM_LEAF_GZIP_ARCHIVE" and review.get("source_path")==SRC.as_posix() and review.get("source_bytes")==1270087680 and review.get("source_sha256")=="f1d126a3718aae65a34ed90f20ede68be0dcc38256980e94334dad6023266b98" and review.get("parent_sha256")==PARENT_SHA and review.get("workflow_sha256")==digest(HERE/"archive.py")[1],"ROOT_REVIEW_SCOPE_OR_WORKFLOW_CHANGED")
 with campaign_lock(ROOT):
  st=guards(ROOT,src);before=digest(src);need(before[0]==st.st_size,"SOURCE_RACE")
  need(before[0]==review["source_bytes"] and before[1]==review["source_sha256"],"REVIEWED_SOURCE_IDENTITY_CHANGED")
  pst=parent.stat();need(digest(parent)[1]==PARENT_SHA,"PARENT_CHANGED")
  sid=uuid.uuid4().hex;runs=HERE/"runs";runs.mkdir(exist_ok=True,mode=0o700);run=runs/sid;run.mkdir(mode=0o700)
  d=os.open(runs,os.O_RDONLY);os.fsync(d);os.close(d)
  intent={"status":"STARTED_VM_LEAF_GZIP_ARCHIVE","source_path":SRC.as_posix(),"source_bytes":before[0],"source_sha256":before[1],"source_dev":st.st_dev,"source_inode":st.st_ino,"source_mtime_ns":st.st_mtime_ns,"source_mode":st.st_mode,"source_uid":st.st_uid,"source_gid":st.st_gid,"source_nlink":st.st_nlink,"parent_bytes":pst.st_size,"parent_sha256":PARENT_SHA,"bucket":BUCKET,"region":REGION,"staging_key":PREFIX+"/"+sid+"/stage.qcow2.gz","final_key":PREFIX+"/"+sid+"/"+before[1]+".qcow2.gz","created_utc":time.strftime("%Y-%m-%dT%H:%M:%SZ",time.gmtime())}
  durable(run/"intent.json",intent);durable(run/"upload-started.json",dict(intent,cloud_calls_started=True))
  try:
   import boto3
   from botocore.config import Config
   session=boto3.Session(profile_name=PROFILE,region_name=REGION);cfg=Config(connect_timeout=10,read_timeout=60,retries={"total_max_attempts":1})
   who=session.client("sts",config=cfg).get_caller_identity();need(who.get("Account")==ACCOUNT and who.get("Arn","").endswith(":user/harsh"),"AWS_IDENTITY")
   s3=session.client("s3",config=cfg);arch=stream_upload(src,s3,BUCKET,intent["staging_key"],before,run)
   proof=copy_proof(s3,intent["staging_key"],intent["final_key"],arch)
   need(digest(src)==before and digest(parent)[1]==PARENT_SHA,"PROTECTED_SOURCE_CHANGED")
   durable(run/"complete.json",{"status":"VM_LEAF_GZIP_ARCHIVE_FULL_OBJECT_SHA_VERIFIED","source_path":SRC.as_posix(),"source_bytes":before[0],"source_sha256":before[1],"archive":arch,"copy_proof":proof,"bucket":BUCKET,"final_key":intent["final_key"],"source_retained":True})
  except BaseException as e:
   durable(run/"failed.json",{"status":"ARCHIVE_FAILED_SOURCE_AND_MULTIPART_PRESERVED","failure_type":type(e).__name__,"failure":str(e),"source_retained":True,"upload_state_may_be_incomplete_or_ambiguous":True})
   raise
  print(json.dumps({"status":"VM_LEAF_GZIP_ARCHIVE_FULL_OBJECT_SHA_VERIFIED","bytes":arch["encoded_bytes"],"sha256":arch["encoded_sha256"],"key":intent["final_key"]},sort_keys=True))
if __name__=="__main__":main()
