#!/usr/bin/env python3
"""Build a tiny provenance closure for the separately preserved historical v7 packet."""
import argparse,gzip,hashlib,io,json,os,pathlib,stat,tarfile,tempfile
ROOT=pathlib.Path(__file__).resolve().parents[3]
HERE=pathlib.Path(__file__).resolve().parent
MAX_RAW=4*1024*1024
MAX_GZIP=2*1024*1024
V7="evidence/qualification/historical-import-export-packet-v7/"
PINS={
"packet-descriptor-v7.json":"df9432f583cc80f05272cbbc4a84e8aa0100ad1c9cc5f5a1427d8ecf3157ad8f",
"manifest-v7.json":"0253103c57b6e0cbe5dbdfcfe0fd54e57c2b2aa881682046f6e5e167e6bc6f5a",
"local-member-audit-v7.json":"b8d2c9fb7f130af7bcf34acdaf54c924530e0dd23f3157b3a8d370631db3d04e",
"build_packet.py":"a4c5bec6972d0dac2baf40b48a8e5b4ee7deb40e316824051fd3045df2ff6da5",
"test_build_packet.py":"f4bc5bee4769393dd0117773aa66fb95b668e58625f4e58e5fc6d2723eea38e6",
"s3-full-readback-packet-descriptor-v7.json":"9fb4fcd2b1a9442534c106ff7ae163fa9a6325563433d132a1b18d0ed90e45ae"}
PROOF_PATH=V7+"s3-full-readback-packet-descriptor-v7.json"
FILES=[
"evidence/historical-import/README.md","evidence/historical-import/CAMPAIGN-IDENTITY.json",
V7+"build_packet.py",V7+"test_build_packet.py",V7+"manifest-v7.json",
V7+"local-member-audit-v7.json",V7+"packet-descriptor-v7.json",PROOF_PATH,
"evidence/qualification/historical-import-export-v1/export_bundle.py",
"evidence/qualification/historical-import-export-v1/test_export_bundle.py",
"evidence/qualification/historical-import-export-v1/root-review-v1.json",
"evidence/qualification/bounded-async-chunk-commit-v1/post-phase-b-admission-audit-v1/current-native-control-packet-v1/preserve_packet.py",
"evidence/qualification/bounded-async-chunk-commit-v1/post-phase-b-admission-audit-v1/current-native-control-packet-v1/test_preserve_packet.py",
"evidence/qualification/bounded-async-chunk-commit-v1/post-phase-b-admission-audit-v1/current-source-control-upload-v1/preserve.py",
"evidence/actions/45ef2546031647ff9b353ab2419eed75/terminal.json",
"evidence/actions/ef3f8c894e93411296ced38ece7cb2a1/terminal.json",
"evidence/actions/ef3f8c894e93411296ced38ece7cb2a1/command.stdout.log",
"evidence/actions/268827a11bf54e38baeb3acf48d38ca1/terminal.json",
"evidence/actions/35e5cf68808941e58e6979a8a904c260/terminal.json",
"evidence/actions/35e5cf68808941e58e6979a8a904c260/command.stdout.log"]
def sha_bytes(b): return hashlib.sha256(b).hexdigest()
def sha_file(p):
 h=hashlib.sha256()
 with p.open("rb") as f:
  for b in iter(lambda:f.read(1024*1024),b""): h.update(b)
 return h.hexdigest()
def checked(rel):
 p=pathlib.PurePosixPath(rel)
 if not rel or p.is_absolute() or "\\" in rel or any(x in ("",".","..") for x in rel.split("/")): raise ValueError("UNSAFE_PATH")
 f=ROOT.joinpath(*p.parts); cur=ROOT
 for i,x in enumerate(p.parts):
  cur=cur/x; st=cur.lstat()
  if stat.S_ISLNK(st.st_mode) or (i<len(p.parts)-1 and not stat.S_ISDIR(st.st_mode)): raise ValueError("BAD_PATH_COMPONENT")
 st=f.lstat()
 if not stat.S_ISREG(st.st_mode) or not f.resolve().is_relative_to(ROOT): raise ValueError("NOT_REGULAR")
 return f
def read_pinned(rel,expected):
 b=checked(rel).read_bytes()
 if sha_bytes(b)!=expected: raise ValueError("PIN_MISMATCH:"+rel)
 return json.loads(b)
def validate_v7():
 base=V7
 d=read_pinned(base+"packet-descriptor-v7.json",PINS["packet-descriptor-v7.json"])
 m=read_pinned(base+"manifest-v7.json",PINS["manifest-v7.json"])
 a=read_pinned(base+"local-member-audit-v7.json",PINS["local-member-audit-v7.json"])
 p=read_pinned(PROOF_PATH,PINS["s3-full-readback-packet-descriptor-v7.json"])
 for name in ("build_packet.py","test_build_packet.py"): 
  if sha_file(checked(base+name))!=PINS[name]: raise ValueError("PIN_MISMATCH:"+name)
 if d.get("status")!="FROZEN_LOCAL_PACKET_PENDING_ROOT_REVIEW" or d.get("package_role")!="historical_import_export": raise ValueError("V7_DESCRIPTOR_STATE")
 if d["archive"]["bytes"]!=38230610 or d["archive"]["sha256"]!="cdc4079205f59114b45bdd4c691b8e799be028b27a15712eb24b398bd69d7eac": raise ValueError("V7_ARCHIVE_IDENTITY")
 if m.get("package_role")!="historical_import_export" or m.get("member_count")!=71 or m.get("raw_bytes")!=241090830: raise ValueError("V7_MANIFEST_STATE")
 if a.get("status")!="ALL_MEMBERS_VERIFIED" or a.get("member_count")!=72 or a.get("raw_bytes")!=241105428 or a.get("archive_sha256")!=d["archive"]["sha256"] or a.get("manifest_sha256")!=d["manifest"]["sha256"]: raise ValueError("V7_LOCAL_AUDIT")
 if p.get("schema")!="current-native-control-packet-full-s3-readback-v1" or p.get("status")!="FULL_REMOTE_CONTROL_PACKET_AND_ALL_MEMBERS_VERIFIED" or p.get("full_get")!={"bytes":d["archive"]["bytes"],"sha256":d["archive"]["sha256"]} or p.get("manifest_sha256")!=d["manifest"]["sha256"] or p.get("descriptor_sha256")!=PINS["packet-descriptor-v7.json"] or p.get("member_audit",{}).get("member_count")!=72 or p.get("member_audit",{}).get("all_members_verified") is not True: raise ValueError("V7_REMOTE_PROOF")
 if d["archive"]["path"] in [r["path"] for r in m["files"]]: raise ValueError("RECURSIVE_ARCHIVE_MEMBER")
 return d,m,a,p
def make_rows():
 validate_v7()
 rows=[]
 for rel in FILES:
  p=checked(rel); st=p.stat(follow_symlinks=False)
  rows.append({"path":rel,"bytes":st.st_size,"mode":stat.S_IMODE(st.st_mode),"sha256":sha_file(p)})
 if len(rows)!=len(set(r["path"] for r in rows)): raise ValueError("DUPLICATE_PATH")
 if sum(r["bytes"] for r in rows)>MAX_RAW: raise ValueError("RAW_CAP")
 return rows
class Reader:
 def __init__(self,f): self.f=f; self.h=hashlib.sha256(); self.n=0
 def read(self,n=-1):
  b=self.f.read(n); self.h.update(b); self.n+=len(b); return b
def build():
 rows=make_rows()
 mb=(json.dumps({"schema":"current-native-control-packet-manifest-v8","status":"FROZEN_LOCAL_CONTROL_MEMBERS","root_relative":True,"package_role":"historical_import_export_closure","files":rows,"member_count":len(rows),"raw_bytes":sum(r["bytes"] for r in rows)},sort_keys=True,separators=(",",":"))+"\n").encode()
 outs=[HERE/"manifest-v8.json",HERE/"historical-import-closure-v8.tar.gz",HERE/"local-member-audit-v8.json",HERE/"packet-descriptor-v8.json"]
 if any(x.exists() for x in outs): raise FileExistsError("OUTPUT_EXISTS")
 fd,tmp=tempfile.mkstemp(prefix=".closure-v8-",dir=HERE); os.close(fd)
 try:
  with open(tmp,"wb") as raw,gzip.GzipFile(fileobj=raw,mode="wb",mtime=0,filename="") as gz,tarfile.open(fileobj=gz,mode="w|") as tf:
   allrows=[("manifest-v8.json",mb,0o644,None)]+[("payload/"+r["path"],None,r["mode"],r) for r in rows]
   for name,data,mode,r in allrows:
    ti=tarfile.TarInfo(name); ti.mode=mode; ti.uid=ti.gid=0; ti.uname=ti.gname=""; ti.mtime=0
    if r is None: ti.size=len(data); tf.addfile(ti,io.BytesIO(data))
    else:
     p=checked(r["path"])
     if p.stat().st_size!=r["bytes"] or sha_file(p)!=r["sha256"]: raise ValueError("SOURCE_DRIFT")
     ti.size=r["bytes"]
     with p.open("rb") as f:
      rd=Reader(f); tf.addfile(ti,rd)
     if rd.n!=r["bytes"] or rd.h.hexdigest()!=r["sha256"]: raise ValueError("SOURCE_CHANGED_DURING_ARCHIVE")
  size=os.path.getsize(tmp)
  if size>MAX_GZIP: raise ValueError("GZIP_CAP")
  os.replace(tmp,outs[1])
 except BaseException:
  try: os.unlink(tmp)
  except FileNotFoundError: pass
  raise
 ah=sha_file(outs[1]); auditrows=[]
 with tarfile.open(outs[1],"r:gz") as tf:
  ms=tf.getmembers(); expected={"manifest-v8.json"}|{"payload/"+r["path"] for r in rows}
  if len(ms)!=len(expected) or {x.name for x in ms}!=expected: raise ValueError("ARCHIVE_SET")
  for x in ms:
   if not x.isfile(): raise ValueError("ARCHIVE_TYPE")
   f=tf.extractfile(x); h=hashlib.sha256(); n=0
   for b in iter(lambda:f.read(1024*1024),b""): h.update(b); n+=len(b)
   if n!=x.size: raise ValueError("ARCHIVE_SIZE")
   if x.name=="manifest-v8.json":
    if h.hexdigest()!=sha_bytes(mb): raise ValueError("EMBEDDED_MANIFEST")
   else:
    r=next(r for r in rows if x.name=="payload/"+r["path"])
    if (n,h.hexdigest(),x.mode)!=(r["bytes"],r["sha256"],r["mode"]): raise ValueError("PAYLOAD_HASH")
   auditrows.append({"path":x.name,"bytes":n,"mode":x.mode,"sha256":h.hexdigest()})
 audit={"schema":"current-native-control-packet-local-audit-v8","status":"ALL_MEMBERS_VERIFIED","member_count":len(auditrows),"raw_bytes":sum(r["bytes"] for r in auditrows),"archive_bytes":size,"archive_sha256":ah,"manifest_sha256":sha_bytes(mb),"members":auditrows}
 ab=(json.dumps(audit,sort_keys=True,indent=2)+"\n").encode()
 d={"schema":"current-native-control-packet-descriptor-v8","status":"FROZEN_LOCAL_PACKET_PENDING_ROOT_REVIEW","package_role":"historical_import_export_closure","manifest":{"path":str(outs[0].relative_to(ROOT)),"bytes":len(mb),"sha256":sha_bytes(mb)},"archive":{"path":str(outs[1].relative_to(ROOT)),"bytes":size,"sha256":ah},"local_member_audit":{"path":str(outs[2].relative_to(ROOT)),"bytes":len(ab),"sha256":sha_bytes(ab)},"member_count":len(rows),"raw_bytes":sum(r["bytes"] for r in rows),"authority_members_pending_upload_review":0}
 for p,b in ((outs[0],mb),(outs[2],ab),(outs[3],(json.dumps(d,sort_keys=True,indent=2)+"\n").encode())):
  with p.open("xb") as f:f.write(b)
 return {"status":d["status"],"member_count":len(rows),"raw_bytes":d["raw_bytes"],"archive_bytes":size,"archive_sha256":ah,"descriptor":str(outs[3].relative_to(ROOT))}
def main():
 ap=argparse.ArgumentParser(); ap.add_argument("--prepare",action="store_true"); ap.parse_args()
 print(json.dumps(build(),sort_keys=True))
if __name__=="__main__":main()
