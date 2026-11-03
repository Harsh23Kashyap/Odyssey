#!/usr/bin/env python3
"""Write-once inventory of current frozen source/build files for reviewed sharding."""
import argparse, hashlib, json, os, stat
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[4]
BASE = Path(__file__).resolve().parent
OUT = BASE / "selected-source-build-manifest-v2"
FREEZE_SHA = "0f600b9cf95860030e78cbe7e6185b48375ae82c8960982322393a0e19f6c039"
BUILD_SHA = "0e6407e2ea1166faad0e02eae50fda4177fc3460cc875f6a9ec7d57e12c01715"
FIXED = [
 ("source-freeze","evidence/source/freeze.json",15135346,FREEZE_SHA),
 ("build-manifest","evidence/build/manifest.json",7218,BUILD_SHA),
 ("worker-package-zip",f"evidence/build/artifacts/{FREEZE_SHA}/worker.zip",29796288,"20a7d986c6f94d6704402bd7a7e91727300aa224d523934917f3137cac5c6b8c"),
 ("telemetry-layer-zip",f"evidence/build/artifacts/{FREEZE_SHA}/telemetry-layer.zip",5843080,"f9058d855509641c22fe3e85373b807c0f6520cc7addd6ef2ffe5f903b42bac8"),
 ("launcher",f"evidence/build/artifacts/{FREEZE_SHA}/telemetry-limit-launcher",23632,"171b69ce291245c2585ee45546f4e2e77bdbced1dd27a58ad0c16190d269989b"),
 ("worker-elf",f"evidence/build/artifacts/{FREEZE_SHA}/lambda/bootstrap/bootstrap",86305192,"6d958f2a5d10b19ae850653b6e1381c52d714dfeadbddd5b3ac63d20a71f4bc3"),
 ("helper-elf",f"evidence/build/artifacts/{FREEZE_SHA}/lambda/telemetry-extension/bootstrap",14495640,"8fbd1ad2b3e62b2ce728d6b416e423027529eacc7b89f10786154b59305bd1e9"),
]
MAX_FILES, MAX_BYTES = 600, 384*1024*1024
RESERVED = {"reserve","sealed-reserve","sealed_reserve"}

def canonical(x):
 return json.dumps(x,sort_keys=True,separators=(",",":"),ensure_ascii=False).encode()
def digest_bytes(b): return hashlib.sha256(b).hexdigest()
def relpath(value):
 if not isinstance(value,str) or not value or "\\" in value: raise ValueError(f"invalid path {value!r}")
 p=PurePosixPath(value)
 if p.is_absolute() or any(x in ("",".","..") for x in p.parts): raise ValueError(f"unsafe path {value!r}")
 if any(x.lower() in RESERVED for x in p.parts): raise ValueError(f"reserved path {value!r}")
 return p.as_posix()
def file_stat(rel):
 p=relpath(rel); q=ROOT
 for part in PurePosixPath(p).parts:
  q=q/part; st=q.lstat()
  if stat.S_ISLNK(st.st_mode): raise ValueError(f"symlink component {p}")
 if not stat.S_ISREG(st.st_mode): raise ValueError(f"not regular {p}")
 return q,st
def hashrow(rel, n=None, expected=None):
 q,before=file_stat(rel)
 if n is not None and before.st_size!=n: raise ValueError(f"size mismatch {rel}")
 fd=os.open(q,os.O_RDONLY|getattr(os,"O_NOFOLLOW",0))
 h=hashlib.sha256(); total=0
 try:
  opened=os.fstat(fd)
  if (opened.st_dev,opened.st_ino,opened.st_size)!=(before.st_dev,before.st_ino,before.st_size): raise ValueError(f"identity changed at open {rel}")
  with os.fdopen(fd,"rb",closefd=False) as f:
   while True:
    block=f.read(1024*1024)
    if not block: break
    h.update(block); total+=len(block)
  opened_after=os.fstat(fd)
 finally: os.close(fd)
 after=q.lstat(); sha=h.hexdigest()
 if (after.st_dev,after.st_ino,after.st_size,after.st_mtime_ns,after.st_ctime_ns)!=(before.st_dev,before.st_ino,before.st_size,before.st_mtime_ns,before.st_ctime_ns): raise ValueError(f"source changed while hashing {rel}")
 if (opened_after.st_dev,opened_after.st_ino,opened_after.st_size)!=(before.st_dev,before.st_ino,before.st_size) or total!=before.st_size: raise ValueError(f"unstable read {rel}")
 if expected and sha!=expected: raise ValueError(f"SHA mismatch {rel}: {sha}")
 return {"path":rel,"bytes":total,"sha256":sha,"mode":stat.S_IMODE(after.st_mode),"dev":after.st_dev,"inode":after.st_ino,"mtime_ns":after.st_mtime_ns,"ctime_ns":after.st_ctime_ns,"nlink":after.st_nlink,"kind":"regular"}
def root_stat():
 s=ROOT.lstat()
 if stat.S_ISLNK(s.st_mode) or not stat.S_ISDIR(s.st_mode): raise ValueError("root is not a plain directory")
 return {"path":".","dev":s.st_dev,"inode":s.st_ino,"mode":stat.S_IMODE(s.st_mode),"mtime_ns":s.st_mtime_ns}
def durable_new(path,data):
 path.parent.mkdir(parents=True,exist_ok=True)
 fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
 try:
  with os.fdopen(fd,"wb",closefd=False) as f: f.write(data); f.flush(); os.fsync(fd)
 finally: os.close(fd)

def prepare():
 root_before=root_stat()
 fr=(ROOT/"evidence/source/freeze.json").read_bytes()
 br=(ROOT/"evidence/build/manifest.json").read_bytes()
 if digest_bytes(fr)!=FREEZE_SHA or digest_bytes(br)!=BUILD_SHA: raise ValueError("freeze/build identity changed")
 freeze=json.loads(fr); build=json.loads(br)
 if build.get("source_freeze_sha256")!=FREEZE_SHA or build.get("architecture")!="x86_64" or build.get("reuse_identical_worker_requested") is not False: raise ValueError("build identity/profile mismatch")
 objects={}; mappings=[]
 for x in freeze.get("artifacts",[]):
  source=relpath(x["path"]); archived=relpath(x["archived_path"]); sha=x["sha256"]; n=x["bytes"]
  if archived!=f"evidence/source/objects/{sha}": raise ValueError(f"bad content address {archived}")
  if source.startswith(("evidence/historical/","evidence/historical-import/")): raise ValueError(f"historical source unexpectedly frozen: {source}")
  mappings.append({"source_path":source,"archived_path":archived,"sha256":sha,"bytes":n})
  old=objects.get(archived)
  if old and (old["sha256"],old["bytes"])!=(sha,n): raise ValueError(f"conflicting rows for {archived}")
  objects.setdefault(archived,{"sha256":sha,"bytes":n})
 if len(mappings)!=45971 or len(objects)!=21213: raise ValueError(f"freeze inventory changed rows={len(mappings)} objects={len(objects)}")
 roles=[]
 for role,path,n,sha in FIXED:
  row=hashrow(path,n,sha); objects[path]={"sha256":sha,"bytes":n}; roles.append({"role":role,"path":path,"bytes":n,"sha256":sha})
 allfiles=[hashrow(p,x["bytes"],x["sha256"]) for p,x in sorted(objects.items())]
 if len(allfiles)!=21220 or sum(x["bytes"] for x in allfiles)!=943123850: raise ValueError("selected source/build totals changed")
 shards=[]; batch=[]; used=0
 def finish():
  nonlocal batch,used
  if batch:
   idx=len(shards); shards.append({"shard_index":idx,"source_rel":f"shards/shard-{idx:03d}.json","rows_sha256":digest_bytes(canonical(batch)),"file_count":len(batch),"source_bytes":used,"files":batch}); batch=[]; used=0
 for row in allfiles:
  if row["bytes"]>MAX_BYTES: raise ValueError(f"oversized file {row['path']}")
  if batch and (len(batch)>=MAX_FILES or used+row["bytes"]>MAX_BYTES): finish()
  batch.append(row); used+=row["bytes"]
 finish()
 shard_data={}
 for s in shards:
  d={"schema":"selected-source-build-archive-shard-v2","source_root":root_before,"source_freeze_sha256":FREEZE_SHA,"build_manifest_sha256":BUILD_SHA,"shard_index":s["shard_index"],"rows_sha256":s["rows_sha256"],"file_count":s["file_count"],"source_bytes":s["source_bytes"],"files":s["files"]}
  raw=json.dumps(d,sort_keys=True,indent=2,ensure_ascii=False).encode()+b"\n"
  s["shard_manifest_sha256"]=digest_bytes(raw); s["shard_manifest_bytes"]=len(raw); shard_data[s["shard_index"]]=raw
 content={"schema":"selected-source-build-archive-manifest-v1","status":"LOCAL_SOURCE_BUILD_SHARD_INVENTORY_ONLY_NOT_ARCHIVED","source_root":root_before,"source_freeze":{"path":"evidence/source/freeze.json","sha256":FREEZE_SHA,"bytes":len(fr)},"build_manifest":{"path":"evidence/build/manifest.json","sha256":BUILD_SHA,"bytes":len(br)},"artifacts":roles,"source_mappings":mappings,"source_mapping_count":len(mappings),"source_mapping_sha256":digest_bytes(canonical(mappings)),"source_mappings_sha256":digest_bytes(canonical(mappings)),"artifacts_count":len(roles),"artifacts_sha256":digest_bytes(canonical(roles)),"unique_object_count":21213,"selected_file_count":len(allfiles),"selected_source_bytes":sum(x["bytes"] for x in allfiles),"max_shard_files":MAX_FILES,"max_shard_bytes":MAX_BYTES,"shards":shards}
 content["content_sha256"]=digest_bytes(canonical(content))
 if root_stat()!=root_before: raise ValueError("source root identity changed")
 OUT.mkdir(mode=0o700)
 durable_new(OUT/"manifest.json",json.dumps(content,sort_keys=True,indent=2,ensure_ascii=False).encode()+b"\n")
 for s in shards:
  durable_new(OUT/s["source_rel"],shard_data[s["shard_index"]])
 print(json.dumps({"status":content["status"],"manifest":str((OUT/"manifest.json").relative_to(ROOT)),"manifest_content_sha256":content["content_sha256"],"source_root":root_before,"source_freeze_sha256":FREEZE_SHA,"build_manifest_sha256":BUILD_SHA,"source_mapping_count":len(mappings),"source_mapping_sha256":content["source_mapping_sha256"],"selected_file_count":len(allfiles),"selected_source_bytes":content["selected_source_bytes"],"shard_count":len(shards),"shards":[{"index":s["shard_index"],"files":s["file_count"],"bytes":s["source_bytes"],"rows_sha256":s["rows_sha256"]} for s in shards]},sort_keys=True))
if __name__=="__main__":
 p=argparse.ArgumentParser(); p.add_argument("--prepare",action="store_true"); a=p.parse_args()
 if not a.prepare: p.error("pass --prepare to create the immutable inventory")
 prepare()
