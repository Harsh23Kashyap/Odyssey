#!/usr/bin/env python3
"""Restore the exact historical operator-metrics path from its locally verified gzip sidecar."""
import argparse,gzip,hashlib,json,os,shutil,stat,tempfile
from pathlib import Path
ROOT=Path.cwd().resolve()
SOURCE=Path("evidence/historical/v2/operator-metrics.jsonl")
INDEX=Path("evidence/historical/v2/index.json")
SIDECAR=Path("evidence/qualification/historical-operator-metrics-compression-v1/operator-metrics.jsonl.gz")
COMP_TX=Path("evidence/qualification/historical-operator-metrics-compression-v1/transactions/metrics-1793670835164284000")
PROOF_SHA="ed1623203d80fa7345377a20ff9cf6638792a6dc278b67f6c316e2d026b29a3a"
MAP_SHA="4b71dedf50a290e2adbefabfdc4ddaa7763d1a42615b235d42c9e441634e2204"
TERM_SHA="08631b4b5dc8a4906a160762f76b2ee947ece1da881cbda2c731287afe7d8b86"
ROOT_OFFLOAD_STARTED_SHA="6e98a3dd81a65ad906d1c6d969ad097a4413741838e95404bed64f90afd772c7"
ROOT_OFFLOAD_DONE_SHA="3ec9aff6464f626169bfe7cdbc2332ab0a747a727435df932b76eb01793c38f7"
ARCHIVE_SHA="c6135c1096dfa598734dacf27e604b24b46da0511bb65542d3ab8239fd4678db"
SOURCE_SHA="2f8c8f6acac027dc644d8426fd84fdd5d0e9f7623d0e5baacf9a7f33cc5f7965"
INDEX_SHA="6ff5624a8685682c62fc6e3bd95fdd6b7ff143eb1dab168c921c565f50279344"
SOURCE_BYTES=764802755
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
   n+=len(b);need(n<=LIMIT,"SIZE_CAP");h.update(b)
 return h.hexdigest(),n
def fsync_dir(p):
 fd=os.open(p,os.O_RDONLY)
 try:os.fsync(fd)
 finally:os.close(fd)
def write_json(p,obj):
 with p.open("xb") as f:
  f.write((json.dumps(obj,indent=2,sort_keys=True)+"\n").encode());f.flush();os.fsync(f.fileno())
 fsync_dir(p.parent)
def check_root_offload_records(start,done):
 expected_source=str(ROOT/SOURCE)
 need(start.get("status")=="ROOT_REVIEWED_SINGLE_REDUNDANT_CACHE_OFFLOAD_STARTED","ROOT_OFFLOAD_START_STATUS")
 need(done.get("status")=="SINGLE_REDUNDANT_UNCOMPRESSED_CACHE_OFFLOADED","ROOT_OFFLOAD_DONE_STATUS")
 for doc in (start,done):
  need(doc.get("source_path")==expected_source and doc.get("source_sha256")==SOURCE_SHA
       and doc.get("source_bytes")==SOURCE_BYTES,"ROOT_OFFLOAD_SOURCE_BINDING")
  need(doc.get("index_unchanged") is True and doc.get("only_uncompressed_copy_removed") is True
       and doc.get("raw_bytes_retained_losslessly_local") is True,"ROOT_OFFLOAD_POLICY_BINDING")
  need(doc.get("proof_sha256")==PROOF_SHA and doc.get("restore_map_sha256")==MAP_SHA
       and doc.get("sidecar_sha256")==ARCHIVE_SHA,"ROOT_OFFLOAD_ARTIFACT_BINDING")
 need(done.get("sidecar_retained") is True and done.get("source_path_present") is False
      and done.get("restore_required_before_historical_index_reliance") is True,"ROOT_OFFLOAD_TERMINAL")
 return True

def verify():
 pp=ROOT/COMP_TX/"PROOF.json";mp=ROOT/COMP_TX/"RESTORE-MAP.json";tp=ROOT/COMP_TX/"TERMINAL.json"
 rosp=ROOT/COMP_TX/"ROOT-OFFLOAD-STARTED.json";rodp=ROOT/COMP_TX/"ROOT-OFFLOAD-DONE.json"
 for p in (pp,mp,tp,rosp,rodp):need(p.is_file() and not p.is_symlink(),"PROOF_MISSING")
 need(digest(pp)[0]==PROOF_SHA and digest(mp)[0]==MAP_SHA and digest(tp)[0]==TERM_SHA,"PROOF_HASH")
 need(digest(rosp)[0]==ROOT_OFFLOAD_STARTED_SHA and digest(rodp)[0]==ROOT_OFFLOAD_DONE_SHA,"ROOT_OFFLOAD_RECORD_HASH")
 proof=json.loads(pp.read_bytes());rm=json.loads(mp.read_bytes());term=json.loads(tp.read_bytes())
 need(term.get("status")=="SIDECAR_VERIFIED_NO_SOURCE_REMOVAL","SIDECAR_TERMINAL")
 need(proof.get("status")=="SIDECAR_FULL_DECODE_SHA_VERIFIED_SOURCE_RETAINED","PROOF_STATUS")
 need(proof.get("decoded_sha256")==SOURCE_SHA and proof.get("decoded_bytes")==SOURCE_BYTES and
      proof.get("historical_index_sha256")==INDEX_SHA,"PROOF_BINDING")
 need(rm.get("archive_path")==SIDECAR.as_posix() and rm.get("archive_sha256")==ARCHIVE_SHA and
      rm.get("restore_path")==SOURCE.as_posix() and rm.get("restore_sha256")==SOURCE_SHA and
      rm.get("restore_bytes")==SOURCE_BYTES,"RESTORE_MAP_BINDING")
 check_root_offload_records(json.loads(rosp.read_bytes()),json.loads(rodp.read_bytes()))
 sidecar=ROOT/SIDECAR
 need(digest(sidecar)==(ARCHIVE_SHA,18550479),"SIDECAR_SHA")
 need(digest(ROOT/INDEX)[0]==INDEX_SHA,"INDEX_SHA")
 return proof,rm
def decode_verified(src,dst,expected_sha,expected_bytes,mode,uid,gid,mtime_ns):
 h=hashlib.sha256();n=0
 with gzip.open(src,"rb") as inp,dst.open("xb") as out:
  while True:
   b=inp.read(CHUNK)
   if not b:break
   n+=len(b);need(n<=LIMIT,"DECODE_LIMIT");h.update(b);out.write(b)
  out.flush();os.fsync(out.fileno())
 need((h.hexdigest(),n)==(expected_sha,expected_bytes),"DECODE_SHA_OR_SIZE")
 os.chown(dst,uid,gid);os.chmod(dst,mode);os.utime(dst,ns=(mtime_ns,mtime_ns))
 with dst.open("rb") as f:os.fsync(f.fileno())
 need(digest(dst)==(expected_sha,expected_bytes),"POST_METADATA_SHA")
 return n
def restore_current():
 need(ROOT==Path.cwd().resolve(),"ROOT_CWD")
 proof,rm=verify();src=ROOT/SOURCE
 if src.exists():
  need(digest(src)==(SOURCE_SHA,SOURCE_BYTES),"RESTORE_DESTINATION_OCCUPIED")
  return {"status":"RESTORE_ALREADY_PRESENT_BYTE_VERIFIED","source_path":SOURCE.as_posix()}
 need(src.parent.is_dir() and not src.parent.is_symlink(),"RESTORE_PARENT")
 tx=ROOT/COMP_TX
 need(tx.is_dir() and (tx/"ROOT-OFFLOAD-STARTED.json").is_file() and (tx/"ROOT-OFFLOAD-DONE.json").is_file(),"ROOT_OFFLOAD_RECORD_MISSING")
 need(not (tx/"ROOT-OFFLOAD-RESTORED.json").exists(),"RESTORE_ALREADY_RECORDED")
 need(shutil.disk_usage(ROOT).free>=FLOOR+SOURCE_BYTES,"RESTORE_HEADROOM")
 from sys import path as sys_path
 sys_path.insert(0,str(ROOT/"python"))
 from actions import campaign_lock
 with campaign_lock(ROOT):
  need(not src.exists(),"RESTORE_DESTINATION_RACE")
  fd,tmpname=tempfile.mkstemp(prefix=".operator-metrics-restore-",suffix=".partial",dir=src.parent)
  os.close(fd);tmp=Path(tmpname);tmp.unlink()
  try:
   decode_verified(ROOT/SIDECAR,tmp,SOURCE_SHA,SOURCE_BYTES,rm["restore_mode"],rm["restore_uid"],rm["restore_gid"],rm["restore_mtime_ns"])
   st=proof["source_stat"];actual=tmp.lstat()
   expected={"dev":st["dev"],"size":st["size"],"mode":st["mode"],"uid":st["uid"],"gid":st["gid"],"nlink":1,"mtime_ns":st["mtime_ns"]}
   got={"dev":actual.st_dev,"size":actual.st_size,"mode":stat.S_IMODE(actual.st_mode),"uid":actual.st_uid,
        "gid":actual.st_gid,"nlink":actual.st_nlink,"mtime_ns":actual.st_mtime_ns}
   need(got==expected,"RESTORE_METADATA_MISMATCH")
   need(not src.exists(),"RESTORE_DESTINATION_RACE")
   os.link(tmp,src);tmp.unlink();fsync_dir(src.parent)
   need(digest(src)==(SOURCE_SHA,SOURCE_BYTES) and digest(ROOT/INDEX)[0]==INDEX_SHA,"RESTORE_PUBLISHED_CHECK")
   write_json(tx/"ROOT-OFFLOAD-RESTORED.json",{"status":"EXACT_SOURCE_RESTORED","source_path":SOURCE.as_posix(),
     "source_sha256":SOURCE_SHA,"source_bytes":SOURCE_BYTES,"historical_index_sha256":INDEX_SHA,
     "source_stat_after":{"dev":src.stat().st_dev,"ino":src.stat().st_ino,"nlink":src.stat().st_nlink,
       "mode":stat.S_IMODE(src.stat().st_mode),"uid":src.stat().st_uid,"gid":src.stat().st_gid,
       "mtime_ns":src.stat().st_mtime_ns}})
   return {"status":"EXACT_SOURCE_RESTORED","source_path":SOURCE.as_posix(),"source_sha256":SOURCE_SHA}
  except BaseException:
   try:tmp.unlink(missing_ok=True)
   except OSError:pass
   raise
def main():
 ap=argparse.ArgumentParser();ap.add_argument("--restore",action="store_true",required=True)
 a=ap.parse_args()
 print(json.dumps(restore_current(),sort_keys=True))
if __name__=="__main__":main()
