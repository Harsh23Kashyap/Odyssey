#!/usr/bin/env python3
"""Preserve the exact approved Python overlay through bounded RAM and conditional S3 PUT."""
import argparse,base64,gzip,hashlib,io,json,os,re,stat,tarfile,time
from pathlib import Path,PurePosixPath
HERE=Path(__file__).resolve().parent
CAPTURE=HERE.parents[3]
SOURCE=CAPTURE/"evidence/qualification/platform-group-allocation-v1/al2023-analysis/images/python312-overlay-run001"
MANIFEST_SHA="44773d5ce97f8f5c015d5ba75a4b1f5d52fdb5796d092081c06f1ed97f02ca04"
MANIFEST_BYTES=156215
IMPLICIT=("bin","lib","lib/python3.12")
MAX_RAM=128*1024**2
BUCKET="harsh-lambda-full-v1-356764711652"
OWNER="356764711652"
REGION="us-west-1"
PREFIX="campaigns/lambda-granular-v3-capture-r10/qualification/phase-b-runtime-overlay-v1"
def canon(d):return (json.dumps(d,sort_keys=True,separators=(",",":"))+"\n").encode()
def digest(data):return hashlib.sha256(data).hexdigest()
def safe_rel(name):
 p=PurePosixPath(name)
 if not isinstance(name,str) or "\\" in name or p.is_absolute() or any(s in ("",".","..") for s in name.split("/")):raise ValueError("OVERLAY_PATH_UNSAFE")
 return p
def file_bytes(root,name):
 p=root
 for part in safe_rel(name).parts:
  p=p/part
  if p.is_symlink():raise ValueError("OVERLAY_SYMLINK")
 before=p.stat();data=p.read_bytes();after=p.stat()
 fields=lambda s:(s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns,stat.S_IMODE(s.st_mode))
 if fields(before)!=fields(after) or len(data)!=after.st_size or not stat.S_ISREG(after.st_mode):raise ValueError("OVERLAY_CHANGED_DURING_READ")
 return data,stat.S_IMODE(after.st_mode),fields(after)
def verify_tree(root=SOURCE):
 raw,manifest_mode,manifest_stat=file_bytes(root,"overlay-files.sha256.json")
 if (len(raw),digest(raw))!=(MANIFEST_BYTES,MANIFEST_SHA):raise ValueError("ORIGINAL_MANIFEST_IDENTITY")
 manifest=json.loads(raw);entries=manifest.get("entries")
 if not isinstance(entries,list) or len(entries)!=636:raise ValueError("ORIGINAL_MANIFEST_ENTRIES")
 rows=[];files=[];dirs=[];seen=set();identities=[]
 for r in entries:
  name=r["path"];safe_rel(name)
  if name in seen or not re.fullmatch(r"0o[0-7]{3,4}",r["mode"]):raise ValueError("OVERLAY_DUPLICATE_OR_MODE")
  seen.add(name);mode=int(r["mode"],8)
  if mode&~0o777:raise ValueError("OVERLAY_SPECIAL_MODE")
  p=root/name
  if p.is_symlink():raise ValueError("OVERLAY_SYMLINK")
  if r["type"]=="file":
   body,actual_mode,identity=file_bytes(root,name)
   if (len(body),digest(body),actual_mode)!=(r["bytes"],r["sha256"],mode):raise ValueError("OVERLAY_FILE_IDENTITY:"+name)
   row={"path":name,"type":"file","bytes":len(body),"sha256":digest(body),"mode":mode,"mode_octal":r["mode"],"provenance":"original_manifest_entry"};files.append(row);identities.append({"path":name,"identity":identity,"sha256":row["sha256"]})
  elif r["type"]=="directory":
   st=p.lstat()
   if not stat.S_ISDIR(st.st_mode) or stat.S_IMODE(st.st_mode)!=mode or r["bytes"]!=0 or r["sha256"] is not None:raise ValueError("OVERLAY_DIRECTORY_IDENTITY")
   row={"path":name,"type":"directory","bytes":0,"sha256":None,"mode":mode,"mode_octal":r["mode"],"provenance":"original_manifest_entry"};dirs.append(row)
  else:raise ValueError("OVERLAY_ENTRY_TYPE")
  rows.append(row)
 parents=set()
 for name in seen:
  parents.update(str(p) for p in PurePosixPath(name).parents if str(p)!=".")
 if parents-seen!=set(IMPLICIT):raise ValueError("IMPLICIT_PARENT_SET_DRIFT")
 for name in IMPLICIT:
  p=root/name;st=p.lstat()
  if p.is_symlink() or not stat.S_ISDIR(st.st_mode):raise ValueError("IMPLICIT_PARENT_TYPE")
  row={"path":name,"type":"directory","bytes":0,"sha256":None,"mode":stat.S_IMODE(st.st_mode),"mode_octal":oct(stat.S_IMODE(st.st_mode)),"provenance":"required_implicit_parent_root_packaging_approval"};rows.append(row);dirs.append(row)
 actual=set()
 for current,walkdirs,walkfiles in os.walk(root,followlinks=False):
  for name in walkdirs+walkfiles:
   p=Path(current)/name
   if p.is_symlink():raise ValueError("UNEXPECTED_OVERLAY_SYMLINK")
   actual.add(p.relative_to(root).as_posix())
 if actual!=seen|set(IMPLICIT)|{"overlay-files.sha256.json"}:raise ValueError("EXACT_OVERLAY_TREE_DRIFT")
 if len(files)!=599 or len(dirs)!=40 or sum(r["bytes"] for r in files)!=61195800:raise ValueError("OVERLAY_COUNTS")
 normalized={"schema":"normalized-python-overlay-files-v1","original_manifest_sha256":MANIFEST_SHA,"original_manifest_bytes":MANIFEST_BYTES,"files":sorted(files,key=lambda r:r["path"]),"directories":sorted(dirs,key=lambda r:r["path"]),"regular_file_count":599,"regular_file_bytes":61195800,"declared_directories":37,"derived_parent_directories":3,"archive_root_maps_to":"/var/lang"}
 return raw,manifest_mode,sorted(rows,key=lambda r:r["path"]),normalized,identities
class CappedRAM(io.BytesIO):
 def write(self,b):
  if self.tell()+len(b)>MAX_RAM:raise ValueError("OVERLAY_ARCHIVE_RAM_CAP")
  return super().write(b)
def build(root=SOURCE):
 raw,manifest_mode,rows,normalized,before=verify_tree(root);out=CappedRAM()
 with gzip.GzipFile(fileobj=out,mode="wb",filename="",mtime=0,compresslevel=6) as gz:
  with tarfile.open(fileobj=gz,mode="w|",format=tarfile.PAX_FORMAT) as tar:
   first=tarfile.TarInfo("overlay-files.sha256.json");first.size=len(raw);first.mode=manifest_mode;tar.addfile(first,io.BytesIO(raw))
   for row in rows:
    info=tarfile.TarInfo(row["path"]);info.mode=row["mode"];info.uid=info.gid=0;info.mtime=0
    if row["type"]=="directory":info.type=tarfile.DIRTYPE;tar.addfile(info)
    else:
     body,mode,_=file_bytes(root,row["path"])
     if (len(body),digest(body),mode)!=(row["bytes"],row["sha256"],row["mode"]):raise ValueError("OVERLAY_CHANGED_DURING_ARCHIVING")
     info.size=len(body);tar.addfile(info,io.BytesIO(body))
 _,_,after_rows,after_norm,after=verify_tree(root)
 if before!=after or rows!=after_rows or normalized!=after_norm:raise ValueError("OVERLAY_CHANGED_DURING_GENERATION")
 return out.getvalue(),raw,rows,normalized,{"before_file_identity_sha256":digest(canon(before)),"after_file_identity_sha256":digest(canon(after)),"source_unchanged":True}
def verify_archive(data,original,rows):
 if len(data)>MAX_RAM:raise ValueError("READBACK_RAM_CAP")
 with tarfile.open(fileobj=io.BytesIO(data),mode="r|gz") as tar:
  m=tar.next()
  if m is None or m.name!="overlay-files.sha256.json" or not m.isreg() or tar.extractfile(m).read()!=original:raise ValueError("ARCHIVED_ORIGINAL_MANIFEST")
  for row in rows:
   m=tar.next()
   if m is None or m.name.rstrip("/")!=row["path"] or stat.S_IMODE(m.mode)!=row["mode"]:raise ValueError("ARCHIVED_OVERLAY_METADATA")
   if row["type"]=="directory":
    if not m.isdir():raise ValueError("ARCHIVED_DIRECTORY_TYPE")
   else:
    if not m.isreg() or m.size!=row["bytes"]:raise ValueError("ARCHIVED_FILE_TYPE")
    f=tar.extractfile(m);h=hashlib.sha256();n=0
    for block in iter(lambda:f.read(1024**2),b""):h.update(block);n+=len(block)
    if (n,h.hexdigest())!=(row["bytes"],row["sha256"]):raise ValueError("ARCHIVED_FILE_IDENTITY")
  if tar.next() is not None:raise ValueError("ARCHIVED_EXTRA_ENTRY")
  extra=tar.fileobj.read(10241)
  if len(extra)>10240 or any(extra):raise ValueError("ARCHIVED_PADDING")
 return {"regular_files_verified":599,"regular_file_bytes_verified":61195800,"declared_directories_verified":37,"derived_parent_directories_verified":3,"original_manifest_sha256":digest(original),"archive_sha256":digest(data),"archive_bytes":len(data)}
def save(name,obj): (HERE/name).write_bytes(canon(obj))
def main():
 p=argparse.ArgumentParser();p.add_argument("--upload",action="store_true");a=p.parse_args()
 if a.upload and (HERE/"preservation-proof-v1.json").exists() and json.loads((HERE/"preservation-proof-v1.json").read_bytes()).get("status")!="LOCAL_VERIFIED_NOT_UPLOADED":raise ValueError("PRIOR_UPLOAD_REQUIRES_RECONCILIATION")
 data,original,rows,norm,identity=build()
 local=verify_archive(data,original,rows)
 (HERE/"overlay-files.original.json").write_bytes(original);save("normalized-files-v1.json",norm)
 key=PREFIX+"/"+MANIFEST_SHA+"/"+digest(data)+".tar.gz"
 receipt={"schema":"phase-b-runtime-overlay-preservation-v1","status":"LOCAL_VERIFIED_NOT_UPLOADED","source":str(SOURCE),"bucket":BUCKET,"key":key,"expected_bucket_owner":OWNER,"region":REGION,"verification":local,"identity":identity,"source_root_mutated":False,"lambda_invoked":False}
 save("preservation-proof-v1.json",receipt)
 if a.upload:
  import boto3,botocore
  from botocore.config import Config
  if boto3.__version__!="1.43.103" or botocore.__version__!="1.43.103":raise ValueError("PINNED_SDK_REQUIRED")
  config=Config(connect_timeout=5,read_timeout=60,retries={"mode":"standard","total_max_attempts":1})
  session=boto3.Session(profile_name="edinburgh-shyam",region_name=REGION)
  who=session.client("sts",config=config).get_caller_identity()
  if who.get("Account")!=OWNER:raise ValueError("AWS_ACCOUNT_MISMATCH")
  client=session.client("s3",config=config);receipt.update(status="PUT_STARTED",caller_arn=who.get("Arn"),boto3_version=boto3.__version__,botocore_version=botocore.__version__,sdk_total_max_attempts=1);save("preservation-proof-v1.json",receipt)
  try:
   put=client.put_object(Bucket=BUCKET,Key=key,Body=data,ContentLength=len(data),ContentType="application/gzip",IfNoneMatch="*",ExpectedBucketOwner=OWNER,ChecksumSHA256=base64.b64encode(bytes.fromhex(digest(data))).decode(),Metadata={"original-overlay-manifest-sha256":MANIFEST_SHA,"archive-sha256":digest(data)})
  except Exception:
   receipt["status"]="PUT_OUTCOME_UNKNOWN_RECONCILE_ONLY";save("preservation-proof-v1.json",receipt);raise RuntimeError("PUT_OUTCOME_UNKNOWN_RECONCILE_ONLY") from None
  receipt.update(status="PUT_ACKNOWLEDGED",etag=put.get("ETag"),version_id=put.get("VersionId"),put_request_id=put.get("ResponseMetadata",{}).get("RequestId"));save("preservation-proof-v1.json",receipt)
  if not receipt["etag"]:raise ValueError("PUT_ETAG_REQUIRED")
  args={"Bucket":BUCKET,"Key":key,"ExpectedBucketOwner":OWNER,"IfMatch":receipt["etag"]}
  if receipt["version_id"]:args["VersionId"]=receipt["version_id"]
  response=client.get_object(**args);body=response["Body"];readback=CappedRAM()
  try:
   for block in iter(lambda:body.read(1024**2),b""):
    if readback.tell()+len(block)>len(data):raise ValueError("REMOTE_READBACK_OVERLONG")
    readback.write(block)
  finally:body.close()
  rb=readback.getvalue()
  if response.get("ETag")!=receipt["etag"] or (receipt["version_id"] and response.get("VersionId")!=receipt["version_id"]) or (len(rb),digest(rb))!=(len(data),digest(data)):raise ValueError("REMOTE_FULL_GET_IDENTITY")
  remote=verify_archive(rb,original,rows)
  receipt.update(status="FULL_REMOTE_ARCHIVE_ALL_599_FILES_VERIFIED",full_get_verification=remote,get_request_id=response.get("ResponseMetadata",{}).get("RequestId"),archive_sha256=digest(data),archive_bytes=len(data));save("preservation-proof-v1.json",receipt)
 print(json.dumps({"status":receipt["status"],"archive_sha256":digest(data),"archive_bytes":len(data),"key":key,"etag":receipt.get("etag"),"manifest_sha256":MANIFEST_SHA}))
if __name__=="__main__":main()
