#!/usr/bin/env python3
"""Restore one of three exact indexed historical metrics paths from one verified local gzip sidecar."""
import argparse,gzip,hashlib,json,os,shutil,stat,sys,tempfile
from pathlib import Path

ROOT=Path.cwd().resolve()
TX=Path("evidence/qualification/historical-operator-metrics-compression-v1/transactions/metrics-1793670835164284000")
SIDECAR=Path("evidence/qualification/historical-operator-metrics-compression-v1/operator-metrics.jsonl.gz")
ARCHIVE_SHA="c6135c1096dfa598734dacf27e604b24b46da0511bb65542d3ab8239fd4678db"
ARCHIVE_BYTES=18550479
SOURCE_SHA="2f8c8f6acac027dc644d8426fd84fdd5d0e9f7623d0e5baacf9a7f33cc5f7965"
SOURCE_BYTES=764802755
FULL_PROOF_SHA="ed1623203d80fa7345377a20ff9cf6638792a6dc278b67f6c316e2d026b29a3a"
MAPS={
 "capture":{
  "source":"evidence/historical/v2/operator-metrics.jsonl","index":"evidence/historical/v2/index.json",
  "index_sha":"6ff5624a8685682c62fc6e3bd95fdd6b7ff143eb1dab168c921c565f50279344",
  "map_name":"RESTORE-MAP.json","map_sha":"4b71dedf50a290e2adbefabfdc4ddaa7763d1a42615b235d42c9e441634e2204",
  "started_name":"ROOT-OFFLOAD-STARTED.json","started_sha":"6e98a3dd81a65ad906d1c6d969ad097a4413741838e95404bed64f90afd772c7",
  "done_name":"ROOT-OFFLOAD-DONE.json","done_sha":"3ec9aff6464f626169bfe7cdbc2332ab0a747a727435df932b76eb01793c38f7",
  "start_status":"ROOT_REVIEWED_SINGLE_REDUNDANT_CACHE_OFFLOAD_STARTED","done_status":"SINGLE_REDUNDANT_UNCOMPRESSED_CACHE_OFFLOADED",
  "source_stat":{"dev":16777231,"ino":130766204,"size":764802755,"mode":420,"uid":501,"gid":20,"nlink":1,"mtime_ns":1792479918395778612},
  "receipt_name":"ROOT-OFFLOAD-RESTORED.json","map_style":"capture"
 },
 "historical-import":{
  "source":"../evidence/historical-import/v2/operator-metrics.jsonl","index":"../evidence/historical-import/v2/index.json",
  "index_sha":"6e5d90420d18fd37f8add3fe2f6455250078190d3b5698082acd42aeb7477336",
  "map_name":"DUPLICATE-RESTORE-MAP.json","map_sha":"9c9a4a7d6785a0c67ed96c61d6a1d4794c44bcf4ece6f3902d49ddd93bf9c7c8",
  "started_name":"ROOT-DUPLICATE-OFFLOAD-STARTED.json","started_sha":"9c9a4a7d6785a0c67ed96c61d6a1d4794c44bcf4ece6f3902d49ddd93bf9c7c8",
  "done_name":"ROOT-DUPLICATE-OFFLOAD-DONE.json","done_sha":"d3219e11b81a1072a9c549d63ae7009888915d635cc296185c194c3d101a654b",
  "start_status":"ROOT_REVIEWED_DUPLICATE_HISTORICAL_CACHE_OFFLOAD_STARTED","done_status":"DUPLICATE_UNCOMPRESSED_CACHE_OFFLOADED",
  "source_stat":{"dev":16777231,"ino":130766030,"size":764802755,"mode":420,"uid":501,"gid":20,"nlink":1,"mtime_ns":1792476659795569895},
  "receipt_name":"ROOT-DUPLICATE-RESTORED.json","map_style":"same_as_start"
 },
 "legacy-historical":{
  "source":"../evidence/historical/v2/operator-metrics.jsonl","index":"../evidence/historical/v2/index.json",
  "index_sha":"6ff5624a8685682c62fc6e3bd95fdd6b7ff143eb1dab168c921c565f50279344",
  "map_name":"LEGACY-RESTORE-MAP.json","map_sha":"ff781dba809e563efc9e096e76966a2f0471cd162582047caf5cb2ce0af2b274",
  "started_name":"ROOT-LEGACY-OFFLOAD-STARTED.json","started_sha":"ff781dba809e563efc9e096e76966a2f0471cd162582047caf5cb2ce0af2b274",
  "done_name":"ROOT-LEGACY-OFFLOAD-DONE.json","done_sha":"128e687ad5d6b08cce9dc227ada3ac6343b12fd8afcb2f7e5527bdf8238df13f",
  "start_status":"ROOT_REVIEWED_LEGACY_HISTORICAL_CACHE_OFFLOAD_STARTED","done_status":"LEGACY_UNCOMPRESSED_CACHE_OFFLOADED",
  "source_stat":{"dev":16777231,"ino":110627345,"size":764802755,"mode":420,"uid":501,"gid":20,"nlink":1,"mtime_ns":1792337502744466913},
  "receipt_name":"ROOT-LEGACY-RESTORED.json","map_style":"same_as_start"
 }
}
CHUNK=1024*1024
LIMIT=800*1024*1024
FLOOR=51539607552
def need(ok,code):
 if not ok:raise RuntimeError(code)
def digest(p):
 h=hashlib.sha256();n=0
 with p.open("rb") as f:
  while True:
   b=f.read(CHUNK)
   if not b:break
   n+=len(b);need(n<=LIMIT,"FILE_SIZE_CAP");h.update(b)
 return h.hexdigest(),n
def fsync_dir(p):
 fd=os.open(p,os.O_RDONLY)
 try:os.fsync(fd)
 finally:os.close(fd)
def write_json(p,obj):
 with p.open("xb") as f:
  f.write((json.dumps(obj,indent=2,sort_keys=True)+"\n").encode());f.flush();os.fsync(f.fileno())
 fsync_dir(p.parent)
def verify_sidecar():
 p=ROOT/SIDECAR
 need(digest(p)==(ARCHIVE_SHA,ARCHIVE_BYTES),"SIDECAR_HASH")
 h=hashlib.sha256();n=0
 with gzip.open(p,"rb") as f:
  while True:
   b=f.read(CHUNK)
   if not b:break
   n+=len(b);need(n<=LIMIT,"DECODE_LIMIT");h.update(b)
 need((h.hexdigest(),n)==(SOURCE_SHA,SOURCE_BYTES),"SIDECAR_DECODE_SHA_LENGTH")
 return {"sidecar_sha256":ARCHIVE_SHA,"sidecar_bytes":ARCHIVE_BYTES,"decoded_sha256":h.hexdigest(),"decoded_bytes":n}
def check_receipts(kind):
 c=MAPS[kind];tx=ROOT/TX
 pp=tx/"PROOF.json";tp=tx/"TERMINAL.json";mp=tx/c["map_name"]
 sp=tx/c["started_name"];dp=tx/c["done_name"]
 for p in (pp,tp,mp,sp,dp):need(p.is_file() and not p.is_symlink(),"OFFLOAD_EVIDENCE_MISSING")
 need(digest(pp)[0]==FULL_PROOF_SHA,"FULL_PROOF_SHA")
 proof=json.loads(pp.read_bytes());term=json.loads(tp.read_bytes())
 need(term.get("status")=="SIDECAR_VERIFIED_NO_SOURCE_REMOVAL" and term.get("source_retained") is True,"COMPRESSION_TERMINAL")
 need(proof.get("status")=="SIDECAR_FULL_DECODE_SHA_VERIFIED_SOURCE_RETAINED" and
      proof.get("decoded_sha256")==SOURCE_SHA and proof.get("decoded_bytes")==SOURCE_BYTES and
      proof.get("sidecar_sha256")==ARCHIVE_SHA,"FULL_GZIP_PROOF")
 need(digest(mp)[0]==c["map_sha"] and digest(sp)[0]==c["started_sha"] and digest(dp)[0]==c["done_sha"],"OFFLOAD_RECEIPT_SHA")
 m=json.loads(mp.read_bytes());start=json.loads(sp.read_bytes());done=json.loads(dp.read_bytes())
 expected_path=str((ROOT/Path(c["source"])).resolve())
 expected_index=str((ROOT/Path(c["index"])).resolve())
 need(start.get("status")==c["start_status"] and done.get("status")==c["done_status"],"OFFLOAD_STATUS")
 need(start.get("source_path")==expected_path and done.get("source_path")==expected_path,"OFFLOAD_SOURCE_PATH")
 for d in (start,done):
  need(d.get("source_sha256")==SOURCE_SHA and d.get("source_bytes")==SOURCE_BYTES,"OFFLOAD_SOURCE_HASH")
  if kind=="capture":
   need(d.get("index_unchanged") is True,"OFFLOAD_INDEX_UNCHANGED")
   need(d.get("proof_sha256")==FULL_PROOF_SHA and d.get("restore_map_sha256")==c["map_sha"],"CAPTURE_PROOF_BINDING")
   need(d.get("only_uncompressed_copy_removed") is True and d.get("raw_bytes_retained_losslessly_local") is True,"CAPTURE_CACHE_POLICY")
  else:
   need(d.get("historical_index_path")==expected_index and d.get("historical_index_sha256")==c["index_sha"],"OFFLOAD_INDEX_BINDING")
   need(d.get("full_decode_sha256")==SOURCE_SHA and d.get("full_decode_bytes")==SOURCE_BYTES,"OFFLOAD_FULL_DECODE")
  need(d.get("sidecar_sha256")==ARCHIVE_SHA,"OFFLOAD_SIDECAR_BINDING")
  if d is done:
   need(d.get("restore_required_before_historical_index_reliance") is True,"OFFLOAD_RESTORE_REQUIRED")
 need(done.get("source_path_present") is False,"SOURCE_NOT_OFFLOADED")
 def stat_matches(receipt):
  actual=receipt.get("source_stat")
  if actual is None:
   return kind=="capture"
  normalized={"dev":actual.get("dev"),"ino":actual.get("ino"),"size":actual.get("size",actual.get("bytes")),
    "mode":actual.get("mode"),"uid":actual.get("uid"),"gid":actual.get("gid"),
    "nlink":actual.get("nlink"),"mtime_ns":actual.get("mtime_ns")}
  return normalized==c["source_stat"]
 need(stat_matches(start) and stat_matches(done),"OFFLOAD_SOURCE_STAT")
 if c["map_style"]=="same_as_start":
  need(m==start,"RESTORE_MAP_START_BINDING")
 else:
  need(m.get("archive_sha256")==ARCHIVE_SHA and m.get("restore_sha256")==SOURCE_SHA and
       m.get("restore_bytes")==SOURCE_BYTES and m.get("restore_path")==Path(c["source"]).as_posix(),"RESTORE_MAP_BINDING")
 return c,m,start,done,proof
def restore_copy(kind):
 need(ROOT==Path.cwd().resolve(),"ROOT_CWD")
 c,m,start,done,proof=check_receipts(kind)
 archive_proof=verify_sidecar()
 source_rel=Path(c["source"]);index_rel=Path(c["index"])
 source=ROOT/source_rel;index=ROOT/index_rel
 need(digest(index)[0]==c["index_sha"],"INDEX_CHANGED")
 if source.exists():
  need(digest(source)==(SOURCE_SHA,SOURCE_BYTES),"RESTORE_PATH_OCCUPIED")
  return {"status":"RESTORE_ALREADY_PRESENT_BYTE_VERIFIED","copy":kind}
 need(source.parent.is_dir() and not source.parent.is_symlink(),"RESTORE_PARENT")
 need(shutil.disk_usage(ROOT).free>=FLOOR+SOURCE_BYTES,"RESTORE_HEADROOM")
 sys.path.insert(0,str(ROOT/"python"))
 from actions import campaign_lock
 with campaign_lock(ROOT):
  need(not source.exists(),"RESTORE_DESTINATION_RACE")
  fd,tmpname=tempfile.mkstemp(prefix=".operator-metrics-restore-",suffix=".partial",dir=source.parent)
  os.close(fd);tmp=Path(tmpname);tmp.unlink()
  try:
   with gzip.open(ROOT/SIDECAR,"rb") as inp,tmp.open("xb") as out:
    h=hashlib.sha256();n=0
    while True:
     b=inp.read(CHUNK)
     if not b:break
     n+=len(b);need(n<=LIMIT,"RESTORE_LIMIT");h.update(b);out.write(b)
    out.flush();os.fsync(out.fileno())
   need((h.hexdigest(),n)==(SOURCE_SHA,SOURCE_BYTES),"RESTORE_HASH_SIZE")
   st=c["source_stat"]
   os.chown(tmp,st["uid"],st["gid"]);os.chmod(tmp,st["mode"]);os.utime(tmp,ns=(st["mtime_ns"],st["mtime_ns"]))
   with tmp.open("rb") as f:os.fsync(f.fileno())
   need(digest(tmp)==(SOURCE_SHA,SOURCE_BYTES),"RESTORE_POST_METADATA_HASH")
   actual=tmp.lstat()
   want={"dev":st["dev"],"size":st["size"],"mode":st["mode"],"uid":st["uid"],"gid":st["gid"],"nlink":1,"mtime_ns":st["mtime_ns"]}
   got={"dev":actual.st_dev,"size":actual.st_size,"mode":stat.S_IMODE(actual.st_mode),"uid":actual.st_uid,
        "gid":actual.st_gid,"nlink":actual.st_nlink,"mtime_ns":actual.st_mtime_ns}
   need(got==want,"RESTORE_METADATA")
   need(not source.exists() and digest(index)[0]==c["index_sha"],"RESTORE_PATH_OR_INDEX_RACE")
   os.link(tmp,source);tmp.unlink();fsync_dir(source.parent)
   need(digest(source)==(SOURCE_SHA,SOURCE_BYTES) and digest(index)[0]==c["index_sha"],"RESTORE_POST_PUBLISH")
   receipt=tx/c["receipt_name"];need(not receipt.exists(),"RESTORED_RECEIPT_EXISTS")
   write_json(receipt,{"status":"EXACT_INDEXED_SOURCE_RESTORED","copy":kind,"source_path":str(source.resolve()),
     "source_sha256":SOURCE_SHA,"source_bytes":SOURCE_BYTES,"historical_index_path":str(index.resolve()),
     "historical_index_sha256":c["index_sha"],"sidecar_sha256":ARCHIVE_SHA,
     "offload_map_sha256":c["map_sha"],"offload_done_sha256":c["done_sha"],"archive_revalidated":archive_proof,
     "source_stat_after":{"dev":source.stat().st_dev,"ino":source.stat().st_ino,"nlink":source.stat().st_nlink,
       "mode":stat.S_IMODE(source.stat().st_mode),"uid":source.stat().st_uid,"gid":source.stat().st_gid,
       "mtime_ns":source.stat().st_mtime_ns}})
   return {"status":"EXACT_INDEXED_SOURCE_RESTORED","copy":kind,"source_path":str(source.resolve()),"sha256":SOURCE_SHA}
  except BaseException:
   try:tmp.unlink(missing_ok=True)
   except OSError:pass
   raise
def main():
 ap=argparse.ArgumentParser()
 ap.add_argument("--restore-copy",choices=tuple(MAPS),required=True)
 a=ap.parse_args()
 print(json.dumps(restore_copy(a.restore_copy),sort_keys=True))
if __name__=="__main__":main()
