"""Stream and remotely verify a hash-bound archive of all run006 output files.

This script preserves source files. Upload is disabled unless --execute-reviewed is
explicitly supplied after source review. It never removes or renames local inputs.
"""
from __future__ import annotations
import argparse, base64, hashlib, json, os, shutil, tarfile, time, uuid, stat
from pathlib import Path
import boto3
from botocore.config import Config
from completion_policy import completion_failure_action

ROOT=Path(__file__).resolve().parents[3]
HERE=Path(__file__).resolve().parent
SOURCE=ROOT/"evidence/qualification/repaired-instrument-warm-protocol-v2/on-warm20-run006-output"
INVENTORY=HERE/"inventory.json"
FLOOR=51539607552
HEADROOM=64*1024**2
PART=8*1024**2
MAX_COMPRESSED=512*1024**2
MAX_SOURCE=256*1024**2
BUCKET="harsh-lambda-full-v1-356764711652"
ACCOUNT="356764711652"
PROFILE="edinburgh-shyam"
REGION="us-west-1"
PREFIX="campaigns/lambda-granular-v3-capture-r10/qualification/warm-run006-output-preservation-v1"

class PreservationError(RuntimeError): pass

def need(condition,code):
 if not condition: raise PreservationError(code)

def sha(path):
 h=hashlib.sha256()
 with Path(path).open("rb") as f:
  for block in iter(lambda:f.read(1024*1024),b""): h.update(block)
 return h.hexdigest()

def write(run,name,value):
 path=Path(run)/name
 raw=(json.dumps(value,indent=2,sort_keys=True)+"\n").encode()
 fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
 with os.fdopen(fd,"wb") as f: f.write(raw);f.flush();os.fsync(f.fileno())
 dfd=os.open(Path(run),os.O_RDONLY)
 try: os.fsync(dfd)
 finally: os.close(dfd)

def headroom():
 free=shutil.disk_usage(ROOT).free
 need(free>FLOOR+HEADROOM,"FREE_SPACE_FLOOR_OR_HEADROOM")
 return free

def load_inventory():
 if INVENTORY.is_symlink() or not INVENTORY.is_file(): raise PreservationError("INVENTORY_MISSING_OR_UNSAFE")
 inv=json.loads(INVENTORY.read_text())
 need(inv.get("status")=="RUN006_ALL_OUTPUT_MEMBERS_HASHED_SOURCE_RETAINED","INVENTORY_STATUS")
 need(inv.get("source")==str(SOURCE) and SOURCE.is_dir() and not SOURCE.is_symlink(),"SOURCE_BINDING")
 rows=inv.get("files")
 need(isinstance(rows,list) and len(rows)==432 and inv.get("file_count")==432,"INVENTORY_FILE_COUNT")
 paths=set();total=0
 for row in rows:
  rel=row.get("path"); p=Path(rel or "")
  need(isinstance(rel,str) and rel not in paths and not p.is_absolute() and ".." not in p.parts and p.as_posix()==rel,"INVENTORY_PATH")
  need(isinstance(row.get("bytes"),int) and row["bytes"]>=0 and len(row.get("sha256",""))==64
   and all(isinstance(row.get(k),int) and row[k]>=0 for k in ("dev","inode","mtime_ns","mode")),"INVENTORY_ROW")
  paths.add(rel);total+=row["bytes"]
 need(total==inv.get("source_bytes") and total<=MAX_SOURCE,"INVENTORY_BYTE_TOTAL")
 return inv,rows,{r["path"]:r for r in rows}

def unchanged(inv,rows,expected):
 st=SOURCE.lstat()
 need(stat.S_ISDIR(st.st_mode) and (st.st_dev,st.st_ino,st.st_mtime_ns,st.st_mode&0o777)==
  (inv.get("dev"),inv.get("inode"),inv.get("source_mtime_ns"),inv.get("source_mode")),"SOURCE_DIRECTORY_IDENTITY")
 allpaths=list(SOURCE.rglob("*"))
 need(not any(p.is_symlink() for p in allpaths),"SOURCE_SYMLINK")
 actual={p.relative_to(SOURCE).as_posix() for p in allpaths if p.is_file()}
 need(actual==set(expected),"SOURCE_PATH_SET_CHANGED")
 for row in rows:
  rel=row["path"];p=SOURCE/rel
  try: fst=p.lstat()
  except OSError as error: raise PreservationError("SOURCE_MEMBER_MISSING:"+rel) from error
  need(stat.S_ISREG(fst.st_mode) and fst.st_nlink==1
       and (fst.st_dev,fst.st_ino,fst.st_size,fst.st_mtime_ns,fst.st_mode&0o777)==
           (row["dev"],row["inode"],row["bytes"],row["mtime_ns"],row["mode"])
       and sha(p)==row["sha256"],"SOURCE_MEMBER_CHANGED:"+rel)

def check_identity(session):
 identity=session.client("sts",config=Config(connect_timeout=10,read_timeout=30,
  retries={"total_max_attempts":1})).get_caller_identity()
 need(identity.get("Account")==ACCOUNT and identity.get("Arn","").endswith(":user/harsh"),"AWS_IDENTITY")
 return {"account":identity["Account"],"arn_suffix":"user/harsh"}

def main():
 parser=argparse.ArgumentParser()
 parser.add_argument("--execute-reviewed",action="store_true",
  help="perform S3 multipart archive after code and inventory review")
 args=parser.parse_args()
 need(args.execute_reviewed,"EXPLICIT_REVIEWED_EXECUTION_REQUIRED")
 sys_path=ROOT/"python"
 import sys
 sys.path.insert(0,str(sys_path))
 from actions import campaign_lock
 with campaign_lock(ROOT):
  headroom()
  inv,rows,expected=load_inventory()
  unchanged(inv,rows,expected)
  sid=uuid.uuid4().hex
  runs=HERE/"runs";runs.mkdir(mode=0o700,exist_ok=True)
  run=runs/sid;run.mkdir(mode=0o700)
  dfd=os.open(runs,os.O_RDONLY)
  try: os.fsync(dfd)
  finally: os.close(dfd)
  key=f"{PREFIX}/v1/{sid}/{inv['run006_integrity_sha256']}/run006-output.tar.gz"
  write(run,"stream-intent.json",{"status":"STARTED_SOURCE_RETAINED","run_id":sid,
   "source":str(SOURCE),"source_bytes":inv["source_bytes"],"file_count":len(rows),
   "inventory_sha256":sha(INVENTORY),"bucket":BUCKET,"key":key,
   "profile":PROFILE,"region":REGION,"buffer_bytes":PART,
   "max_compressed_bytes":MAX_COMPRESSED,"source_retained":True})
  upload_id=None;s3=None;completed=False;completion_attempted=False
  try:
   session=boto3.Session(profile_name=PROFILE,region_name=REGION)
   identity=check_identity(session)
   s3=session.client("s3",config=Config(connect_timeout=10,read_timeout=90,
    retries={"total_max_attempts":1}))
   created=s3.create_multipart_upload(Bucket=BUCKET,Key=key,
    ContentType="application/gzip",ChecksumAlgorithm="SHA256",ChecksumType="COMPOSITE",
    ExpectedBucketOwner=ACCOUNT,
    Metadata={"source-sha256":inv["run006_integrity_sha256"],
              "source-bytes":str(inv["source_bytes"]),
              "inventory-sha256":sha(INVENTORY)})
   upload_id=created["UploadId"]
   write(run,"multipart-started.json",{"upload_id":upload_id,
    "request_id":created["ResponseMetadata"].get("RequestId"),"key":key,
    "expected_owner":ACCOUNT})
   parts=[]
   class Sink:
    def __init__(self): self.buf=bytearray();self.h=hashlib.sha256();self.n=0
    def write(self,data):
     headroom()
     self.n+=len(data);need(self.n<=MAX_COMPRESSED,"COMPRESSED_ARCHIVE_CAP")
     self.h.update(data);self.buf.extend(data)
     while len(self.buf)>=PART: self.send(bytes(self.buf[:PART]));del self.buf[:PART]
     return len(data)
    def tell(self): return self.n
    def flush(self): pass
    def send(self,block):
     number=len(parts)+1;need(number<=64,"PART_COUNT_CAP")
     checksum=base64.b64encode(hashlib.sha256(block).digest()).decode()
     result=s3.upload_part(Bucket=BUCKET,Key=key,UploadId=upload_id,
      PartNumber=number,Body=block,ContentLength=len(block),
      ChecksumSHA256=checksum,ExpectedBucketOwner=ACCOUNT)
     part={"PartNumber":number,"ETag":result.get("ETag"),
      "ChecksumSHA256":result.get("ChecksumSHA256")}
     need(part["ETag"] and part["ChecksumSHA256"]==checksum,"PART_RESPONSE_CHECKSUM")
     parts.append(part)
     with (run/"parts.jsonl").open("ab") as f:
      f.write((json.dumps({"part":number,"bytes":len(block),"etag":part["ETag"],
       "checksum_sha256":checksum,"request_id":result.get("ResponseMetadata",{}).get("RequestId")},
       sort_keys=True)+"\n").encode());f.flush();os.fsync(f.fileno())
   sink=Sink()
   with tarfile.open(fileobj=sink,mode="w|gz",compresslevel=6,format=tarfile.PAX_FORMAT) as archive:
    for row in rows:
     archive.add(SOURCE/row["path"],arcname=row["path"],recursive=False)
   if sink.buf: sink.send(bytes(sink.buf));sink.buf.clear()
   unchanged(inv,rows,expected);headroom()
   write(run,"complete-intent.json",{"bytes":sink.n,"sha256":sink.h.hexdigest(),
     "parts":parts,"part_count":len(parts)})
   try:
    completion_attempted=True
    completion=s3.complete_multipart_upload(Bucket=BUCKET,Key=key,
     UploadId=upload_id,MultipartUpload={"Parts":parts},IfNoneMatch="*",
     ChecksumType="COMPOSITE",ExpectedBucketOwner=ACCOUNT)
    completed=True
    write(run,"complete-result.json",{"request_id":completion.get("ResponseMetadata",{}).get("RequestId"),
     "etag":completion.get("ETag"),"version_id":completion.get("VersionId")})
   except Exception as error:
    write(run,"complete-uncertainty.json",{"error_type":type(error).__name__,
     "message":str(error),"blind_retry":False,"key":key})
   obj=s3.get_object(Bucket=BUCKET,Key=key,ExpectedBucketOwner=ACCOUNT)
   need(obj["ContentLength"]==sink.n,"REMOTE_CONTENT_LENGTH")
   class Reader:
    def __init__(self,body): self.body=body;self.h=hashlib.sha256();self.n=0
    def read(self,size=-1):
     if size<0:size=1024*1024
     block=self.body.read(min(size,1024*1024));self.n+=len(block)
     need(self.n<=sink.n,"REMOTE_OVERRUN");self.h.update(block);return block
   reader=Reader(obj["Body"]);seen={}
   try:
    with tarfile.open(fileobj=reader,mode="r|gz") as archive:
     for member in archive:
      need(member.name in expected and member.name not in seen,"REMOTE_MEMBER_SET")
      row=expected[member.name]
      need(member.isfile() and member.size==row["bytes"],"REMOTE_MEMBER_TYPE_OR_SIZE")
      h=hashlib.sha256();n=0
      with archive.extractfile(member) as stream:
       for block in iter(lambda:stream.read(1024*1024),b""):n+=len(block);h.update(block)
      need((n,h.hexdigest())==(row["bytes"],row["sha256"]),"REMOTE_MEMBER_SHA:"+member.name)
      seen[member.name]=(n,h.hexdigest())
    while reader.read(1024*1024): pass
   finally: obj["Body"].close()
   need(set(seen)==set(expected),"REMOTE_MEMBER_COVERAGE")
   need(reader.n==sink.n and reader.h.hexdigest()==sink.h.hexdigest(),"REMOTE_COMPRESSED_SHA")
   unchanged(inv,rows,expected);headroom()
   write(run,"remote-proof.json",{"status":"REMOTE_ARCHIVE_ALL_MEMBERS_AND_COMPRESSED_SHA_VERIFIED",
    "range":"FULL_GET","single_full_get":True,"bucket":BUCKET,"key":key,
    "bytes":reader.n,"sha256":reader.h.hexdigest(),"etag":obj.get("ETag"),
    "version_id":obj.get("VersionId"),"request_id":obj["ResponseMetadata"].get("RequestId"),
    "file_count":len(rows),"source_bytes":inv["source_bytes"],
    "inventory_sha256":sha(INVENTORY),"identity":identity,
    "source_retained":True,"offload_performed":False})
   print(json.dumps({"status":"REMOTE_ARCHIVE_ALL_MEMBERS_AND_COMPRESSED_SHA_VERIFIED",
     "files":len(rows),"archive_bytes":reader.n,"archive_sha256":reader.h.hexdigest(),
     "source_retained":True},sort_keys=True))
  except BaseException as error:
   disposition=completion_failure_action(upload_id,completion_attempted)
   write(run,"failed.json",{"error_type":type(error).__name__,"message":str(error),
     "source_retained":True,"key":key,"upload_id":upload_id,
     "complete_confirmed":completed,"completion_attempted":completion_attempted,
     "failure_cleanup_disposition":disposition,"reconciliation_required":completion_attempted})
   if disposition=="SAFE_TO_ABORT_PRE_COMPLETION":
    try:
     result=s3.abort_multipart_upload(Bucket=BUCKET,Key=key,UploadId=upload_id,
      ExpectedBucketOwner=ACCOUNT)
     write(run,"abort-result.json",{"status":"ABORT_REQUESTED",
      "request_id":result.get("ResponseMetadata",{}).get("RequestId")})
    except Exception as abort_error:
     write(run,"abort-failed.json",{"error_type":type(abort_error).__name__,
      "message":str(abort_error),"upload_id":upload_id})
   raise

if __name__=="__main__": main()
