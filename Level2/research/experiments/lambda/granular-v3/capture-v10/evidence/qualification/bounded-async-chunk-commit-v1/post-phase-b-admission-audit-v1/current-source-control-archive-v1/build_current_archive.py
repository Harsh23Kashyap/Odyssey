#!/usr/bin/env python3
"""Build and independently audit a deterministic archive of the current frozen source/control snapshot."""
from __future__ import annotations
import argparse, gzip, hashlib, io, json, os, shutil, stat, tarfile, time
from pathlib import Path, PurePosixPath

ROOT=Path(__file__).resolve().parents[5]
NS=Path(__file__).resolve().parent
FREEZE_REL="evidence/source/freeze.json"
BUILD_REL="evidence/build/manifest.json"
EXPECTED_FREEZE_SHA256="7b316c7d04ca2a7cc6ae1fe656ec9a4176aff6c481116c3e14ab06d883482e5d"
EXPECTED_BUILD_SHA256="4dcfc75e032868568a72e37f04247dacb9c52db8e90602a9c08f9483e6725f17"
EXPECTED_SOURCE_COUNT=45999
MAX_RAW_BYTES=4*1024**3
MAX_COMPRESSED_BYTES=1024**3
MIN_FREE_BYTES=1024**3
BLOCK=1024*1024
CONTROL_FREEZE="__closure_control__/evidence/source/freeze.json"
CONTROL_BUILD="__closure_control__/evidence/build/manifest.json"

class Refusal(RuntimeError): pass

def sha_bytes(data:bytes)->str:return hashlib.sha256(data).hexdigest()
def canonical(value)->bytes:return json.dumps(value,sort_keys=True,separators=(",",":"),ensure_ascii=False).encode("utf-8")

def safe_parts(rel):
 if not isinstance(rel,str) or not rel: raise Refusal("PATH_EMPTY")
 p=PurePosixPath(rel)
 if p.is_absolute() or any(part in ("",".","..") for part in p.parts): raise Refusal("PATH_UNSAFE")
 return p.parts

def safe_lstat(root:Path,rel:str):
 parts=safe_parts(rel); cur=root
 for i,part in enumerate(parts):
  cur=cur/part
  try: st=cur.lstat()
  except FileNotFoundError: raise Refusal("PATH_MISSING:"+rel) from None
  if stat.S_ISLNK(st.st_mode): raise Refusal("PATH_SYMLINK:"+rel)
  if i<len(parts)-1 and not stat.S_ISDIR(st.st_mode): raise Refusal("PATH_PARENT_NOT_DIRECTORY:"+rel)
 if not stat.S_ISREG(st.st_mode): raise Refusal("PATH_NOT_REGULAR:"+rel)
 return cur,st

def open_nofollow(path:Path):
 flags=os.O_RDONLY|getattr(os,"O_NOFOLLOW",0)
 fd=os.open(path,flags)
 return os.fdopen(fd,"rb")

class HashingReader:
 def __init__(self,fp,limit): self.fp=fp; self.h=hashlib.sha256(); self.n=0; self.limit=limit
 def read(self,n=-1):
  b=self.fp.read(n)
  self.n+=len(b)
  if self.n>self.limit: raise Refusal("INPUT_OVERLONG")
  self.h.update(b); return b

class CappedWriter:
 def __init__(self,fp,cap): self.fp=fp; self.cap=cap; self.n=0
 def write(self,b):
  if self.n+len(b)>self.cap: raise Refusal("COMPRESSED_ARCHIVE_CAP")
  n=self.fp.write(b); self.n+=n
  if n!=len(b): raise Refusal("SHORT_ARCHIVE_WRITE")
  return n
 def flush(self): return self.fp.flush()
 def tell(self): return self.n
 def writable(self): return True

def check_free(path:Path,floor:int):
 if shutil.disk_usage(path).free<floor: raise Refusal("DISK_FREE_FLOOR")

def verify_inputs(root:Path,freeze_raw:bytes,build_raw:bytes,expected_freeze_sha:str,expected_build_sha:str,
                  expected_count:int|None,max_raw:int):
 if sha_bytes(freeze_raw)!=expected_freeze_sha: raise Refusal("FREEZE_SHA_MISMATCH")
 if sha_bytes(build_raw)!=expected_build_sha: raise Refusal("BUILD_SHA_MISMATCH")
 try: freeze=json.loads(freeze_raw); build=json.loads(build_raw)
 except Exception: raise Refusal("IDENTITY_JSON_INVALID") from None
 if freeze.get("status")!="FROZEN" or freeze.get("schema_version")!=3: raise Refusal("FREEZE_STATUS_OR_SCHEMA")
 if build.get("source_freeze_sha256")!=expected_freeze_sha: raise Refusal("BUILD_FREEZE_BINDING")
 rows=freeze.get("artifacts")
 if not isinstance(rows,list) or (expected_count is not None and len(rows)!=expected_count): raise Refusal("FREEZE_ROW_COUNT")
 source=[]; seen=set(); total=0
 for r in rows:
  if not isinstance(r,dict): raise Refusal("FREEZE_ROW_TYPE")
  path=r.get("path"); obj=r.get("archived_path"); n=r.get("bytes"); h=r.get("sha256")
  safe_parts(path); safe_parts(obj)
  if path in seen or type(n) is not int or n<0 or not isinstance(h,str) or len(h)!=64: raise Refusal("FREEZE_ROW_IDENTITY")
  seen.add(path)
  src,st=safe_lstat(root,path)
  if st.st_size!=n: raise Refusal("SOURCE_SIZE_DRIFT:"+path)
  cas,cs=safe_lstat(root,obj)
  if cs.st_size!=n: raise Refusal("CAS_SIZE_DRIFT:"+path)
  mode=stat.S_IMODE(st.st_mode)
  source.append({"path":path,"archive_member":path,"type":"file","mode":mode,"bytes":n,"sha256":h,"archived_path":obj})
  total+=n
 source.sort(key=lambda x:x["path"])
 if total+len(freeze_raw)+len(build_raw)>max_raw: raise Refusal("RAW_ARCHIVE_CAP")
 if CONTROL_FREEZE in seen or CONTROL_BUILD in seen: raise Refusal("CONTROL_MEMBER_COLLISION")
 controls=[]
 for name,raw in ((CONTROL_FREEZE,freeze_raw),(CONTROL_BUILD,build_raw)):
  controls.append({"path":name,"archive_member":name,"type":"file","mode":0o644,"bytes":len(raw),"sha256":sha_bytes(raw),"archived_path":None})
 members=sorted(source+controls,key=lambda x:x["archive_member"])
 return freeze,build,source,controls,members,total

def tarinfo(row):
 info=tarfile.TarInfo(row["archive_member"]); info.type=tarfile.REGTYPE
 info.mode=row["mode"]; info.size=row["bytes"]; info.uid=0; info.gid=0
 info.uname=""; info.gname=""; info.mtime=0
 return info

def add_source_member(tar,row,root):
 path,st=safe_lstat(root,row["path"])
 if st.st_size!=row["bytes"] or stat.S_IMODE(st.st_mode)!=row["mode"]: raise Refusal("SOURCE_CHANGED_BEFORE_ARCHIVE:"+row["path"])
 cas,cs=safe_lstat(root,row["archived_path"])
 if cs.st_size!=row["bytes"]: raise Refusal("CAS_CHANGED_BEFORE_ARCHIVE:"+row["path"])
 with open_nofollow(cas) as fp:
  if not stat.S_ISREG(os.fstat(fp.fileno()).st_mode): raise Refusal("CAS_FD_NOT_REGULAR")
  reader=HashingReader(fp,row["bytes"])
  tar.addfile(tarinfo(row),reader)
 if reader.n!=row["bytes"] or reader.h.hexdigest()!=row["sha256"]: raise Refusal("CAS_CONTENT_SHA:"+row["path"])

def add_control_member(tar,row,raw):
 if len(raw)!=row["bytes"] or sha_bytes(raw)!=row["sha256"]: raise Refusal("CONTROL_MEMBER_SHA")
 tar.addfile(tarinfo(row),io.BytesIO(raw))

def write_json_exclusive(path:Path,value):
 raw=(json.dumps(value,sort_keys=True,indent=2,ensure_ascii=False)+"\n").encode()
 fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o644)
 with os.fdopen(fd,"wb") as fp: fp.write(raw);fp.flush();os.fsync(fp.fileno())
 return raw

def hash_file(path:Path,cap:int):
 h=hashlib.sha256();n=0
 with path.open("rb") as fp:
  while True:
   b=fp.read(BLOCK)
   if not b: break
   n+=len(b)
   if n>cap: raise Refusal("FILE_SIZE_CAP")
   h.update(b)
 return h.hexdigest(),n

def audit_archive(archive:Path,manifest:dict,manifest_sha:str,cap:int):
 expected={r["archive_member"]:r for r in manifest["members"]}
 seen=[]; seen_names=set(); expanded=0
 # stream-mode gzip/tar read; bounded to one member buffer
 with tarfile.open(archive,"r|gz") as tar:
  for info in tar:
   name=info.name
   if name in seen_names: raise Refusal("ARCHIVE_DUPLICATE_MEMBER")
   seen_names.add(name)
   row=expected.get(name)
   if row is None: raise Refusal("ARCHIVE_EXTRA_MEMBER")
   if not info.isfile() or info.issym() or info.islnk() or info.size!=row["bytes"] or stat.S_IMODE(info.mode)!=row["mode"]:
    raise Refusal("ARCHIVE_HEADER_MISMATCH:"+name)
   fp=tar.extractfile(info)
   if fp is None: raise Refusal("ARCHIVE_MEMBER_UNREADABLE")
   h=hashlib.sha256();n=0
   while True:
    b=fp.read(BLOCK)
    if not b: break
    n+=len(b);expanded+=len(b);h.update(b)
   if n!=row["bytes"] or h.hexdigest()!=row["sha256"]: raise Refusal("ARCHIVE_MEMBER_SHA:"+name)
   seen.append({"path":row["path"],"archive_member":name,"type":"file","mode":row["mode"],"bytes":n,"sha256":h.hexdigest(),"archived_path":row["archived_path"]})
 if seen_names!=set(expected): raise Refusal("ARCHIVE_MEMBER_SET_MISMATCH")
 seen.sort(key=lambda x:x["archive_member"])
 rows_sha=sha_bytes(canonical(seen))
 archive_sha,archive_bytes=hash_file(archive,cap)
 return {"schema":"current-source-control-local-member-audit-v1","status":"ALL_FROZEN_MEMBERS_AND_CONTROLS_VERIFIED",
  "archive_path":"current-source-control.tar.gz","archive_sha256":archive_sha,"archive_bytes":archive_bytes,
  "manifest_sha256":manifest_sha,"member_count":len(seen),"source_member_count":manifest["source_member_count"],
  "control_member_count":manifest["control_member_count"],"raw_member_bytes":expanded,
  "source_path_bytes":manifest["source_path_bytes"],"rows_sha256":rows_sha,
  "all_members_verified":True,"streaming_readback":True,"campaign_admission":False,"lambda_invoked":False,
  "members":seen}

def build(root:Path,output:Path,freeze_raw:bytes,build_raw:bytes,expected_freeze_sha:str,expected_build_sha:str,
          expected_count:int|None=EXPECTED_SOURCE_COUNT,max_raw:int=MAX_RAW_BYTES,max_compressed:int=MAX_COMPRESSED_BYTES,
          free_floor:int=MIN_FREE_BYTES):
 output.mkdir(parents=True,exist_ok=True)
 names=["current-source-control.tar.gz","manifest-v1.json","local-member-audit-v1.json","archive-descriptor-v1.json"]
 if any((output/n).exists() for n in names) or any((output/(n+".partial")).exists() for n in names): raise Refusal("OUTPUT_ALREADY_EXISTS")
 check_free(output,free_floor)
 freeze,build_doc,source,controls,members,source_bytes=verify_inputs(root,freeze_raw,build_raw,expected_freeze_sha,expected_build_sha,expected_count,max_raw)
 source_rows_sha=sha_bytes(canonical(source)); member_rows_sha=sha_bytes(canonical(members))
 raw_bytes=source_bytes+len(freeze_raw)+len(build_raw)
 manifest={"schema":"current-source-control-archive-manifest-v1","status":"CURRENT_FREEZE_AND_BUILD_MEMBERS_PINNED",
  "source_freeze":{"path":FREEZE_REL,"bytes":len(freeze_raw),"sha256":expected_freeze_sha},
  "build_manifest":{"path":BUILD_REL,"bytes":len(build_raw),"sha256":expected_build_sha},
  "source_freeze_sha256":expected_freeze_sha,"build_manifest_sha256":expected_build_sha,
  "source_member_count":len(source),"source_path_bytes":source_bytes,"source_rows_sha256":source_rows_sha,
  "control_member_count":len(controls),"archive_member_count":len(members),"raw_member_bytes":raw_bytes,
  "rows_sha256":member_rows_sha,"source_members":source,"control_members":controls,"members":members,
  "archive":{"path":"current-source-control.tar.gz","bytes":None,"sha256":None},
  "campaign_admission":False,"lambda_invoked":False}
 if raw_bytes>max_raw: raise Refusal("RAW_ARCHIVE_CAP")
 archive=output/names[0]; partial=output/(names[0]+".partial")
 try:
  with partial.open("xb") as rawfp:
   counted=CappedWriter(rawfp,max_compressed)
   with gzip.GzipFile(filename="",mode="wb",fileobj=counted,compresslevel=6,mtime=0) as gz:
    with tarfile.open(fileobj=gz,mode="w",format=tarfile.PAX_FORMAT) as tar:
     for row in source:
      check_free(output,free_floor);add_source_member(tar,row,root)
     add_control_member(tar,controls[0],freeze_raw)
     add_control_member(tar,controls[1],build_raw)
   rawfp.flush();os.fsync(rawfp.fileno())
  if partial.stat().st_size>max_compressed: raise Refusal("COMPRESSED_ARCHIVE_CAP")
  os.replace(partial,archive)
 except Exception:
  try: partial.unlink()
  except FileNotFoundError: pass
  raise
 manifest["archive"]["bytes"]=archive.stat().st_size
 manifest["archive"]["sha256"]=hash_file(archive,max_compressed)[0]
 manifest_raw=write_json_exclusive(output/"manifest-v1.json",manifest)
 manifest_sha=sha_bytes(manifest_raw)
 audit=audit_archive(archive,manifest,manifest_sha,max_compressed)
 audit_raw=write_json_exclusive(output/"local-member-audit-v1.json",audit)
 audit_sha=sha_bytes(audit_raw)
 def ref(rel,raw): return {"path":rel,"bytes":len(raw),"sha256":sha_bytes(raw)}
 archive_ref={"path":"current-source-control.tar.gz","bytes":archive.stat().st_size,"sha256":manifest["archive"]["sha256"]}
 descriptor={"schema":"current-source-control-archive-descriptor-v1","status":"LOCAL_FULL_ARCHIVE_AND_ALL_MEMBERS_VERIFIED_PENDING_REMOTE_GET",
  "source_freeze_sha256":expected_freeze_sha,"build_manifest_sha256":expected_build_sha,
  "source_freeze":ref(FREEZE_REL,freeze_raw),"build_manifest":ref(BUILD_REL,build_raw),
  "manifest":ref("manifest-v1.json",manifest_raw),"local_member_audit":ref("local-member-audit-v1.json",audit_raw),
  "archive":archive_ref,"member_count":len(members),"source_member_count":len(source),"control_member_count":len(controls),
  "source_path_bytes":source_bytes,"raw_member_bytes":raw_bytes,"rows_sha256":member_rows_sha,
  "local_member_audit_status":audit["status"],"local_all_members_verified":True,
  "remote_full_get":None,"campaign_admission":False,"lambda_invoked":False}
 desc_raw=write_json_exclusive(output/"archive-descriptor-v1.json",descriptor)
 return {"manifest_sha256":manifest_sha,"local_member_audit_sha256":audit_sha,
  "archive_sha256":archive_ref["sha256"],"archive_bytes":archive_ref["bytes"],
  "descriptor_sha256":sha_bytes(desc_raw),"member_count":len(members),"source_member_count":len(source),
  "source_path_bytes":source_bytes,"raw_member_bytes":raw_bytes,"rows_sha256":member_rows_sha}

def main():
 ap=argparse.ArgumentParser()
 ap.add_argument("--root",type=Path,default=ROOT)
 ap.add_argument("--output",type=Path,default=NS)
 ap.add_argument("--expected-source-count",type=int,default=EXPECTED_SOURCE_COUNT)
 args=ap.parse_args()
 try:
  freeze=(args.root/FREEZE_REL).read_bytes();build_raw=(args.root/BUILD_REL).read_bytes()
  result=build(args.root,args.output,freeze,build_raw,EXPECTED_FREEZE_SHA256,EXPECTED_BUILD_SHA256,args.expected_source_count)
 except Exception as e:
  print("current_source_control_archive:"+ (str(e) if isinstance(e,Refusal) else type(e).__name__))
  return 2
 print(json.dumps(result,sort_keys=True))
 return 0
if __name__=="__main__":raise SystemExit(main())
