#!/usr/bin/env python3
"""Exact-path, source-retaining gzip sidecar preparation; deletion is not implemented."""
from __future__ import annotations
import argparse, gzip, hashlib, json, os, stat, subprocess, sys, tempfile, time
from pathlib import Path

ROOT_REL = Path("evidence/historical/v2/operator-metrics.jsonl")
PLAN_REL = Path("evidence/qualification/historical-operator-metrics-compression-v1/plan-v2.json")
SIDECAR_REL = Path("evidence/qualification/historical-operator-metrics-compression-v1/operator-metrics.jsonl.gz")
TX_REL = Path("evidence/qualification/historical-operator-metrics-compression-v1/transactions")
MAX_SOURCE_BYTES = 800 * 1024 * 1024
CHUNK = 1024 * 1024
EXPECTED_SHA256 = "2f8c8f6acac027dc644d8426fd84fdd5d0e9f7623d0e5baacf9a7f33cc5f7965"
EXPECTED_BYTES = 764802755
EXPECTED_STAT = {
    "dev": 16777231,
    "ino": 130766204,
    "size": 764802755,
    "mode": 0o644,
    "uid": 501,
    "gid": 20,
    "nlink": 1,
    "mtime_ns": 1792479918395778612,
}

def need(ok: bool, code: str) -> None:
    if not ok:
        raise RuntimeError(code)

def digest(path: Path) -> tuple[str, int]:
    h = hashlib.sha256(); total = 0
    with path.open("rb") as f:
        while True:
            block = f.read(CHUNK)
            if not block: break
            total += len(block)
            need(total <= MAX_SOURCE_BYTES, "SOURCE_BYTES_CAP")
            h.update(block)
    return h.hexdigest(), total

def source_stat(path: Path) -> dict:
    s = path.lstat()
    need(stat.S_ISREG(s.st_mode) and not path.is_symlink(), "SOURCE_NOT_REGULAR")
    return {"dev":s.st_dev,"ino":s.st_ino,"size":s.st_size,
            "mode":stat.S_IMODE(s.st_mode),"uid":s.st_uid,"gid":s.st_gid,
            "nlink":s.st_nlink,"mtime_ns":s.st_mtime_ns}

def no_open_handles(path: Path) -> None:
    result = subprocess.run(["/usr/sbin/lsof","-t","--",str(path)],
                            capture_output=True,text=True,timeout=10)
    need(result.returncode in (0,1), "LSOF_FAILED")
    need(not result.stdout.strip(), "SOURCE_HAS_OPEN_HANDLES")

def fsync_dir(path: Path) -> None:
    fd=os.open(path,os.O_RDONLY)
    try: os.fsync(fd)
    finally: os.close(fd)

def stream_gzip(source: Path, destination: Path, expected_stat: dict,
                expected_sha256: str, expected_bytes: int) -> dict:
    need(source_stat(source)==expected_stat, "SOURCE_STAT_CHANGED_BEFORE")
    no_open_handles(source)
    got_sha,got_bytes=digest(source)
    need((got_sha,got_bytes)==(expected_sha256,expected_bytes),"SOURCE_HASH_OR_SIZE_CHANGED")
    need(not destination.exists() and not destination.is_symlink(),"SIDECAR_EXISTS")
    destination.parent.mkdir(parents=True,exist_ok=True)
    fd,tmp_name=tempfile.mkstemp(prefix=".operator-metrics.",suffix=".partial",dir=destination.parent)
    tmp=Path(tmp_name)
    try:
        with os.fdopen(fd,"wb") as raw:
            with gzip.GzipFile(filename="",mode="wb",fileobj=raw,compresslevel=6,mtime=0) as gz, source.open("rb") as inp:
                while True:
                    block=inp.read(CHUNK)
                    if not block: break
                    gz.write(block)
            raw.flush();os.fsync(raw.fileno())
        # Full decode and SHA/length proof, with bounded buffers and no restore spool.
        rh=hashlib.sha256();decoded=0
        with gzip.open(tmp,"rb") as inp:
            while True:
                block=inp.read(CHUNK)
                if not block: break
                decoded+=len(block);need(decoded<=MAX_SOURCE_BYTES,"DECODED_BYTES_CAP");rh.update(block)
        need((rh.hexdigest(),decoded)==(expected_sha256,expected_bytes),"ROUNDTRIP_HASH_OR_SIZE_MISMATCH")
        need(source_stat(source)==expected_stat,"SOURCE_STAT_CHANGED_AFTER")
        no_open_handles(source)
        os.replace(tmp,destination);fsync_dir(destination.parent)
        compressed_sha,compressed_bytes=digest(destination)
        after=source_stat(source)
        need(after==expected_stat,"SOURCE_CHANGED_AFTER_PUBLISH")
        no_open_handles(source)
        need(source_stat(source)==expected_stat,"SOURCE_STAT_CHANGED_AFTER_HANDLE_CHECK")
        return {"status":"SIDECAR_FULL_DECODE_SHA_VERIFIED_SOURCE_RETAINED",
                "source_path":str(source),"source_sha256":expected_sha256,"source_bytes":expected_bytes,
                "source_stat":after,"sidecar_path":str(destination),"sidecar_sha256":compressed_sha,
                "sidecar_bytes":compressed_bytes,"decoded_sha256":rh.hexdigest(),
                "decoded_bytes":decoded,"source_retained":True,"source_path_still_present":True,
                "created_utc_ns":time.time_ns()}
    except BaseException:
        try: tmp.unlink(missing_ok=True)
        except OSError: pass
        raise

def execute(root: Path, review_path: Path, review_sha: str) -> dict:
    root=root.resolve();need(root==Path.cwd().resolve(),"ROOT_MUST_BE_CWD")
    plan_path=root/PLAN_REL;source=root/ROOT_REL;destination=root/SIDECAR_REL
    review_bytes=review_path.read_bytes()
    need(hashlib.sha256(review_bytes).hexdigest()==review_sha,"REVIEW_SHA_MISMATCH")
    review=json.loads(review_bytes)
    plan_bytes=plan_path.read_bytes();plan=json.loads(plan_bytes)
    plan_sha=hashlib.sha256(plan_bytes).hexdigest()
    index_path=root/Path("evidence/historical/v2/index.json")
    index_sha,index_bytes=digest(index_path)
    need(index_sha==plan.get("historical_index_sha256"),"HISTORICAL_INDEX_CHANGED")
    tool_sha,_=digest(Path(__file__))
    need(review.get("status")=="ROOT_APPROVED_EXACT_SIDECAR_COMPRESSION","ROOT_REVIEW_REQUIRED")
    need(review.get("plan_sha256")==plan_sha and review.get("tool_sha256")==tool_sha,"REVIEW_BINDING_MISMATCH")
    need(plan.get("source_path")==ROOT_REL.as_posix() and plan.get("source_sha256")==EXPECTED_SHA256,"PLAN_SOURCE_MISMATCH")
    sys.path.insert(0,str(root/"python"))
    from actions import campaign_lock
    txroot=root/TX_REL
    with campaign_lock(root):
        txroot.mkdir(parents=True,exist_ok=True)
        fsync_dir(txroot.parent)
        tx=txroot/("metrics-"+str(time.time_ns()))
        tx.mkdir()
        fsync_dir(txroot)
        intent={"status":"SIDECAR_COMPRESSION_STARTED_SOURCE_RETAINED","plan_sha256":plan_sha,
                "tool_sha256":tool_sha,"review_sha256":review_sha,"source_path":ROOT_REL.as_posix(),
                "source_sha256":EXPECTED_SHA256,"source_bytes":EXPECTED_BYTES,
                "restore_path":ROOT_REL.as_posix(),"restore_mode":plan["source_stat"]["mode"],
                "restore_mtime_ns":plan["source_stat"]["mtime_ns"]}
        create_json(tx/"STARTED.json",intent)
        proof=stream_gzip(source,destination,plan["source_stat"],EXPECTED_SHA256,EXPECTED_BYTES)
        proof["plan_sha256"]=plan_sha;proof["tool_sha256"]=tool_sha
        proof["historical_index_sha256"]=index_sha;proof["historical_index_bytes"]=index_bytes
        need(digest(index_path)[0]==index_sha,"HISTORICAL_INDEX_CHANGED_AFTER_COMPRESSION")
        create_json(tx/"PROOF.json",proof)
        restore={"status":"RESTORE_MAP_READY_SOURCE_STILL_PRESENT",
                 "archive_path":SIDECAR_REL.as_posix(),"archive_sha256":proof["sidecar_sha256"],
                 "archive_bytes":proof["sidecar_bytes"],"restore_path":ROOT_REL.as_posix(),
                 "restore_bytes":EXPECTED_BYTES,"restore_sha256":EXPECTED_SHA256,
                 "restore_mode":plan["source_stat"]["mode"],"restore_uid":plan["source_stat"]["uid"],
                 "restore_gid":plan["source_stat"]["gid"],"restore_mtime_ns":plan["source_stat"]["mtime_ns"],
                 "restore_required_before_historical_index_reliance":True}
        create_json(tx/"RESTORE-MAP.json",restore)
        create_json(tx/"TERMINAL.json",{"status":"SIDECAR_VERIFIED_NO_SOURCE_REMOVAL",
                   "source_retained":True,"source_path_still_present":source.is_file(),
                   "sidecar_sha256":proof["sidecar_sha256"],"sidecar_bytes":proof["sidecar_bytes"]})
        return {"transaction":str(tx.relative_to(root)),"proof":proof,"restore_map":restore}

def create_json(path: Path, value: dict) -> None:
    body=(json.dumps(value,indent=2,sort_keys=True)+"\n").encode()
    with path.open("xb") as f:f.write(body);f.flush();os.fsync(f.fileno())
    fsync_dir(path.parent)

def main() -> int:
    ap=argparse.ArgumentParser()
    ap.add_argument("--execute-reviewed",action="store_true")
    ap.add_argument("--review",type=Path)
    ap.add_argument("--review-sha256")
    args=ap.parse_args()
    if not args.execute_reviewed:
        print(json.dumps({"status":"SOURCE_ONLY_NOT_EXECUTED","plan":PLAN_REL.as_posix(),
                          "source_retained":True,"deletion_implemented":False},sort_keys=True))
        return 0
    if args.review is None or args.review_sha256 is None: ap.error("review and SHA required")
    print(json.dumps(execute(Path.cwd(),args.review,args.review_sha256),sort_keys=True))
    return 0

if __name__=="__main__": raise SystemExit(main())
