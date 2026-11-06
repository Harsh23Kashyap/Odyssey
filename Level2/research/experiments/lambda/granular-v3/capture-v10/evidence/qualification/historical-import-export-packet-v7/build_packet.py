#!/usr/bin/env python3
"""Build deterministic bounded packet preserving historical import evidence."""
import argparse,gzip,hashlib,io,json,os,pathlib,stat,tarfile,tempfile
ROOT=pathlib.Path(__file__).resolve().parents[3]
HERE=pathlib.Path(__file__).resolve().parent
EXPORT="evidence/historical-import/EXPORT-MANIFEST.json"
EXPORT_SHA="98b8adcc937890bbcabf219deef89ef63c96e77d2876b461c05c801bd6466368"
MAX_RAW=256*1024*1024
MAX_GZIP=64*1024*1024
EXTRAS=[
"evidence/historical-import/README.md",
"evidence/historical-import/CAMPAIGN-IDENTITY.json",
"evidence/historical-import/EXPORT-MANIFEST.json",
"evidence/historical-import/EXPORT-STARTED.json",
"evidence/historical-import/phase3-2-operator-audit-v4/audit.json",
"evidence/historical-import/phase3-2-operator-audit-v4/audit_historical_operator_import_v4.py",
"evidence/qualification/historical-import-export-v1/root-review-v1.json",
"evidence/qualification/historical-import-export-v1/export_bundle.py",
"evidence/qualification/historical-import-export-v1/test_export_bundle.py",
"evidence/qualification/historical-operator-metrics-compression-v1/transactions/metrics-1793670835164284000/PROOF.json",
"evidence/qualification/historical-operator-metrics-compression-v1/transactions/metrics-1793670835164284000/RESTORE-MAP.json",
"evidence/qualification/historical-operator-metrics-compression-v1/plan-v2.json",
"evidence/qualification/historical-operator-metrics-compression-v1/compress.py",
"evidence/qualification/historical-operator-metrics-compression-v1/test_compress.py",
"evidence/qualification/historical-operator-metrics-compression-v1/transactions/metrics-1793670835164284000/STARTED.json",
"evidence/qualification/historical-operator-metrics-compression-v1/transactions/metrics-1793670835164284000/TERMINAL.json",
"evidence/qualification/bounded-async-chunk-commit-v1/post-phase-b-admission-audit-v1/current-native-control-packet-v1/preserve_packet.py",
"evidence/qualification/bounded-async-chunk-commit-v1/post-phase-b-admission-audit-v1/current-native-control-packet-v1/test_preserve_packet.py",
"evidence/qualification/bounded-async-chunk-commit-v1/post-phase-b-admission-audit-v1/current-source-control-upload-v1/preserve.py",
"evidence/qualification/bounded-async-chunk-commit-v1/post-phase-b-admission-audit-v1/current-source-control-upload-v1/test_preserve.py",
"evidence/actions/a0452ee0a2d143aa906ba4104b3c99db/terminal.json",
"evidence/actions/c1f68f09f9794f409f96e3354fbb1be4/terminal.json",
"python/historical.py"]

def digest(path):
 h=hashlib.sha256()
 with open(path,"rb") as f:
  for b in iter(lambda:f.read(1024*1024),b""): h.update(b)
 return h.hexdigest()
def safe_path(rel):
 p=pathlib.PurePosixPath(rel)
 if not isinstance(rel,str) or not rel or p.is_absolute() or "\\" in rel or any(x in ("",".","..") for x in rel.split("/")): raise ValueError("UNSAFE_PATH")
 full=ROOT.joinpath(*p.parts); cur=ROOT
 for i,x in enumerate(p.parts):
  cur=cur/x; st=cur.lstat()
  if stat.S_ISLNK(st.st_mode) or (i<len(p.parts)-1 and not stat.S_ISDIR(st.st_mode)): raise ValueError("SYMLINK_OR_BAD_ANCESTOR")
 st=full.lstat()
 if not stat.S_ISREG(st.st_mode) or not full.resolve().is_relative_to(ROOT): raise ValueError("NOT_REGULAR")
 return full
def row(rel):
 p=safe_path(rel); a=p.stat(follow_symlinks=False); h=digest(p); b=p.stat(follow_symlinks=False)
 if (a.st_size,a.st_dev,a.st_ino,a.st_mtime_ns,a.st_mode)!=(b.st_size,b.st_dev,b.st_ino,b.st_mtime_ns,b.st_mode): raise ValueError("INPUT_CHANGED")
 return {"path":rel,"bytes":b.st_size,"mode":stat.S_IMODE(b.st_mode),"sha256":h}
def source_rows():
 mp=safe_path(EXPORT); raw=mp.read_bytes()
 if hashlib.sha256(raw).hexdigest()!=EXPORT_SHA: raise ValueError("EXPORT_MANIFEST_PIN")
 d=json.loads(raw); ms=d.get("members")
 if d.get("schema")!="historical-v2-export-manifest-v1" or d.get("status")!="EXACT_CONTENTS_AVAILABLE_WITH_GZIP_ENCODED_OPERATOR_TABLE" or d.get("member_count")!=48 or not isinstance(ms,list) or len(ms)!=48 or sum(x["bytes"] for x in ms)!=240899640: raise ValueError("EXPORT_MANIFEST_CONTRACT")
 out=[]; seen=set()
 for m in ms:
  name=m.get("export_path")
  if name in seen: raise ValueError("DUPLICATE_EXPORT")
  seen.add(name); r=row(name)
  if r["bytes"]!=m["bytes"] or r["sha256"]!=m["sha256"]: raise ValueError("EXPORT_MEMBER_DRIFT")
  out.append(r)
 return out
class Reader:
 def __init__(self,f): self.f=f; self.h=hashlib.sha256(); self.n=0
 def read(self,n=-1):
  b=self.f.read(n); self.h.update(b); self.n+=len(b); return b
def build():
 files=source_rows()
 if len(EXTRAS)!=len(set(EXTRAS)) or set(EXTRAS)&{x["path"] for x in files}: raise ValueError("DUPLICATE_FIXED_MEMBER")
 files += [row(p) for p in EXTRAS]
 raw=sum(x["bytes"] for x in files)
 if raw>MAX_RAW or len(files)>500: raise ValueError("RAW_OR_MEMBER_CAP")
 mb=(json.dumps({"schema":"current-native-control-packet-manifest-v7","status":"FROZEN_LOCAL_CONTROL_MEMBERS","root_relative":True,"package_role":"historical_import_export","files":files,"member_count":len(files),"raw_bytes":raw},sort_keys=True,separators=(",",":"))+"\n").encode()
 if len(mb)>8*1024*1024: raise ValueError("MANIFEST_CAP")
 paths=[HERE/"manifest-v7.json",HERE/"historical-import-control-packet-v7.tar.gz",HERE/"local-member-audit-v7.json",HERE/"packet-descriptor-v7.json"]
 if any(p.exists() for p in paths): raise FileExistsError("OUTPUT_EXISTS")
 fd,tmp=tempfile.mkstemp(prefix=".packet-v7-",dir=HERE); os.close(fd)
 try:
  with open(tmp,"wb") as rawf,gzip.GzipFile(fileobj=rawf,mode="wb",mtime=0,filename="") as gz,tarfile.open(fileobj=gz,mode="w|") as tf:
   entries=[("manifest-v7.json",mb,0o644,None)]
   entries += [("payload/"+r["path"],None,r["mode"],r) for r in files]
   for name,data,mode,r in entries:
    ti=tarfile.TarInfo(name); ti.mode=mode; ti.uid=ti.gid=0; ti.uname=ti.gname=""; ti.mtime=0
    if r is None:
     ti.size=len(data); tf.addfile(ti,io.BytesIO(data))
    else:
     p=safe_path(r["path"])
     if p.stat().st_size!=r["bytes"] or digest(p)!=r["sha256"]: raise ValueError("PREARCHIVE_DRIFT")
     ti.size=r["bytes"]
     with p.open("rb") as f:
      rd=Reader(f); tf.addfile(ti,rd)
     if rd.n!=r["bytes"] or rd.h.hexdigest()!=r["sha256"]: raise ValueError("MEMBER_CHANGED_DURING_ARCHIVE")
  size=os.path.getsize(tmp)
  if size>MAX_GZIP: raise ValueError("GZIP_CAP")
  os.replace(tmp,paths[1])
 except BaseException:
  try: os.unlink(tmp)
  except FileNotFoundError: pass
  raise
 ah=digest(paths[1]); audited=[]
 with tarfile.open(paths[1],"r:gz") as tf:
  ms=tf.getmembers(); expected={"manifest-v7.json"}|{"payload/"+r["path"] for r in files}
  if len(ms)!=len(expected) or {m.name for m in ms}!=expected or len({m.name for m in ms})!=len(ms): raise ValueError("ARCHIVE_SET")
  for m in ms:
   if not m.isfile(): raise ValueError("ARCHIVE_TYPE")
   f=tf.extractfile(m); h=hashlib.sha256(); n=0
   for b in iter(lambda:f.read(1024*1024),b""): n+=len(b); h.update(b)
   if n!=m.size: raise ValueError("ARCHIVE_SIZE")
   if m.name=="manifest-v7.json":
    if h.hexdigest()!=hashlib.sha256(mb).hexdigest() or m.mode!=0o644: raise ValueError("EMBEDDED_MANIFEST")
   else:
    r=next(x for x in files if m.name=="payload/"+x["path"])
    if n!=r["bytes"] or h.hexdigest()!=r["sha256"] or m.mode!=r["mode"]: raise ValueError("ARCHIVE_MEMBER_HASH")
   audited.append({"path":m.name,"bytes":n,"mode":m.mode,"sha256":h.hexdigest()})
 audit={"schema":"current-native-control-packet-local-audit-v7","status":"ALL_MEMBERS_VERIFIED","member_count":len(audited),"raw_bytes":sum(x["bytes"] for x in audited),"archive_bytes":size,"archive_sha256":ah,"manifest_sha256":hashlib.sha256(mb).hexdigest(),"members":audited}
 ab=(json.dumps(audit,sort_keys=True,indent=2)+"\n").encode()
 desc={"schema":"current-native-control-packet-descriptor-v7","status":"FROZEN_LOCAL_PACKET_PENDING_ROOT_REVIEW","package_role":"historical_import_export","manifest":{"path":str(paths[0].relative_to(ROOT)),"bytes":len(mb),"sha256":hashlib.sha256(mb).hexdigest()},"archive":{"path":str(paths[1].relative_to(ROOT)),"bytes":size,"sha256":ah},"local_member_audit":{"path":str(paths[2].relative_to(ROOT)),"bytes":len(ab),"sha256":hashlib.sha256(ab).hexdigest()},"member_count":len(files),"raw_bytes":raw,"authority_members_pending_upload_review":0}
 for p,b in ((paths[0],mb),(paths[2],ab),(paths[3],(json.dumps(desc,sort_keys=True,indent=2)+"\n").encode())):
  with p.open("xb") as f: f.write(b)
 return {"status":desc["status"],"member_count":len(files),"export_member_count":48,"raw_bytes":raw,"archive_bytes":size,"archive_sha256":ah,"manifest_sha256":hashlib.sha256(mb).hexdigest(),"descriptor":str(paths[3].relative_to(ROOT))}
def main():
 ap=argparse.ArgumentParser(); ap.add_argument("--prepare",action="store_true"); a=ap.parse_args()
 if not a.prepare: raise SystemExit("use --prepare")
 print(json.dumps(build(),sort_keys=True))
if __name__=="__main__": main()
