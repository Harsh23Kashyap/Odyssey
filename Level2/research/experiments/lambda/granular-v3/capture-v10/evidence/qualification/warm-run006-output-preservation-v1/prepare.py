"""Prepare a hash-bound inventory for the complete preserved warm run006 output."""
from __future__ import annotations
import argparse, hashlib, json, os, shutil, stat
from pathlib import Path

ROOT=Path(__file__).resolve().parents[3]
OUT=Path(__file__).resolve().parent
SOURCE=ROOT/"evidence/qualification/repaired-instrument-warm-protocol-v2/on-warm20-run006-output"
SUMMARY=ROOT/"evidence/qualification/repaired-instrument-warm-protocol-v2/run006-integrity-v1.json"
LEGACY=SOURCE/"artifact-hashes.tsv"
EXPECTED_ACTION="fce11522e6f041a4a04400d17c72b88d"
EXPECTED_FIXTURE="663d931c152737d6a39f07eafd5a0ecd38dd0bd14969f80beb61e4f3e0484ce4"
EXPECTED_FILES=430
EXPECTED_BYTES=211100367
MAX_FILES=500
MAX_SOURCE_BYTES=256*1024**2

def sha(path):
 h=hashlib.sha256()
 with Path(path).open("rb") as f:
  for block in iter(lambda:f.read(1024*1024),b""):h.update(block)
 return h.hexdigest()

def member_identity_matches(path, row):
 try: st=Path(path).lstat()
 except OSError: return False
 return (stat.S_ISREG(st.st_mode) and st.st_nlink==1
  and st.st_dev==row.get("dev") and st.st_ino==row.get("inode")
  and st.st_size==row.get("bytes") and st.st_mtime_ns==row.get("mtime_ns")
  and (st.st_mode&0o777)==row.get("mode"))

def parse_legacy_manifest(raw):
 if len(raw)>2*1024**2: raise ValueError("LEGACY_MANIFEST_TOO_LARGE")
 rows={}
 for line in raw.decode("utf-8").splitlines():
  parts=line.split("  ",1)
  if len(parts)!=2 or len(parts[0])!=64 or any(c not in "0123456789abcdef" for c in parts[0]):
   raise ValueError("LEGACY_MANIFEST_ROW")
  name=parts[1]
  if not name.startswith("./") or name=="./" or name in rows:
   raise ValueError("LEGACY_MANIFEST_PATH")
  rel=name[2:]
  p=Path(rel)
  if p.is_absolute() or ".." in p.parts or str(p)!=rel:
   raise ValueError("LEGACY_MANIFEST_TRAVERSAL")
  rows[rel]=parts[0]
 if len(rows)!=EXPECTED_FILES: raise ValueError("LEGACY_MANIFEST_COUNT")
 return rows

def validate_path_set(actual, legacy):
 expected=set(legacy)|{"artifact-hashes.tsv","results-copy-status.json"}
 if set(actual)!=expected: raise ValueError("SOURCE_PATH_SET")
 return True

def make_inventory(source=SOURCE, summary_path=SUMMARY):
 source=Path(source)
 if source!=SOURCE or source.is_symlink() or not source.is_dir():
  raise ValueError("SOURCE_PATH_OR_TYPE")
 summary=json.loads(Path(summary_path).read_text())
 if (summary.get("host_action")!=EXPECTED_ACTION or summary.get("files")!=EXPECTED_FILES
     or summary.get("bytes")!=EXPECTED_BYTES or summary.get("fixture_sha256")!=EXPECTED_FIXTURE
     or summary.get("main_admission") is not False or summary.get("complete") is not False):
  raise ValueError("RUN006_INTEGRITY_BINDING")
 raw=LEGACY.read_bytes()
 old=parse_legacy_manifest(raw)
 paths=list(source.rglob("*"))
 if any(p.is_symlink() for p in paths): raise ValueError("SOURCE_SYMLINK")
 files=sorted((p for p in paths if p.is_file()),key=lambda p:p.relative_to(source).as_posix())
 names={p.relative_to(source).as_posix() for p in files}
 if len(files)!=EXPECTED_FILES+2: raise ValueError("SOURCE_PATH_SET")
 validate_path_set(names,old)
 st=source.stat()
 rows=[];legacy_total=0;total=0
 for p in files:
  rel=p.relative_to(source).as_posix(); fst=p.stat()
  if not p.is_file() or p.is_symlink() or fst.st_nlink!=1:
   raise ValueError("SOURCE_MEMBER_TYPE_OR_NLINK:"+rel)
  before={"dev":fst.st_dev,"inode":fst.st_ino,"mtime_ns":fst.st_mtime_ns,"bytes":fst.st_size,"mode":fst.st_mode&0o777}
  digest=sha(p); after=p.lstat()
  if not member_identity_matches(p,before) or (after.st_dev,after.st_ino,after.st_size,after.st_mtime_ns,after.st_mode&0o777)!=(fst.st_dev,fst.st_ino,fst.st_size,fst.st_mtime_ns,fst.st_mode&0o777):
   raise ValueError("SOURCE_CHANGED_WHILE_HASHING:"+rel)
  size=fst.st_size
  if rel in old:
   if digest!=old[rel]: raise ValueError("LEGACY_MEMBER_SHA_MISMATCH:"+rel)
   legacy_total+=size
  rows.append({"path":rel,"bytes":size,"sha256":digest,"mode":fst.st_mode & 0o777,"dev":fst.st_dev,"inode":fst.st_ino,"mtime_ns":fst.st_mtime_ns})
  total+=size
 if legacy_total!=EXPECTED_BYTES: raise ValueError("LEGACY_MEMBER_BYTE_TOTAL")
 if total>MAX_SOURCE_BYTES: raise ValueError("SOURCE_TOTAL_CAP")
 return {"status":"RUN006_ALL_OUTPUT_MEMBERS_HASHED_SOURCE_RETAINED",
  "source":str(source),"dev":st.st_dev,"inode":st.st_ino,"source_mode":st.st_mode & 0o777,
  "source_mtime_ns":st.st_mtime_ns,"files":rows,"file_count":len(rows),
  "source_bytes":total,"legacy_manifest_path":str(LEGACY),
  "legacy_manifest_bytes":len(raw),"legacy_manifest_sha256":hashlib.sha256(raw).hexdigest(),
  "legacy_file_count":EXPECTED_FILES,"legacy_file_bytes":legacy_total,
  "run006_integrity_sha256":sha(summary_path),"fixture_sha256":EXPECTED_FIXTURE,
  "source_retained":True,"archive_created":False,"offload_performed":False}

def main():
 parser=argparse.ArgumentParser()
 parser.add_argument("--prepare",action="store_true")
 args=parser.parse_args()
 if not args.prepare: parser.error("requires --prepare")
 sys_path=ROOT/"python"
 import sys
 sys.path.insert(0,str(sys_path))
 from actions import campaign_lock
 with campaign_lock(ROOT):
  result=make_inventory()
  destination=OUT/"inventory.json"
  if destination.exists() or destination.is_symlink(): raise ValueError("INVENTORY_ALREADY_EXISTS")
  fd=os.open(destination,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
  with os.fdopen(fd,"w") as f:
   json.dump(result,f,indent=2,sort_keys=True);f.write("\n");f.flush();os.fsync(f.fileno())
  dfd=os.open(OUT,os.O_RDONLY)
  try: os.fsync(dfd)
  finally: os.close(dfd)
  print(json.dumps({"status":result["status"],"files":result["file_count"],"source_bytes":result["source_bytes"],"source_retained":True},sort_keys=True))

if __name__=="__main__": main()
