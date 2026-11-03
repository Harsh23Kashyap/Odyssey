"""Reviewed-only exact body-cache reclaim for approved WARM output trees.
No AWS access. Requires a separate root review bound to the full remote archive proof.
"""
from __future__ import annotations
import argparse, hashlib, json, os, shutil, stat, subprocess, sys, time, uuid
from pathlib import Path
import scope

ROOT=Path(__file__).resolve().parents[3]
HERE=Path(__file__).resolve().parent
FLOOR=48*1024**3
MAX_RECEIPT=4*1024*1024
MAX_JOURNAL=2*1024*1024
REMOTE_STATUS="REMOTE_ARCHIVE_ALL_MEMBERS_AND_COMPRESSED_SHA_VERIFIED"
RECLAIM_REVIEW_STATUS="ROOT_APPROVED_EXACT_WARM_BODY_RECLAIM"

class ReclaimError(RuntimeError): pass

def need(ok, code):
    if not ok: raise ReclaimError(code)

def sha_file(path):
    h=hashlib.sha256()
    with Path(path).open("rb") as f:
        for block in iter(lambda:f.read(1024*1024),b""): h.update(block)
    return h.hexdigest()

def read_json(path, cap=MAX_RECEIPT):
    p=Path(path)
    need(not p.is_symlink() and p.is_file() and p.stat().st_size<=cap,"UNSAFE_OR_OVERSIZE_JSON")
    try: return json.loads(p.read_text())
    except Exception as e: raise ReclaimError("INVALID_JSON") from e

def read_json_hashed(path,cap=MAX_RECEIPT):
    p=Path(path); before=p.lstat()
    need(stat.S_ISREG(before.st_mode) and before.st_size<=cap,"UNSAFE_OR_OVERSIZE_JSON")
    flags=os.O_RDONLY|getattr(os,"O_NOFOLLOW",0)
    fd=os.open(p,flags)
    try:
        current=os.fstat(fd)
        need((current.st_dev,current.st_ino,current.st_size)==(before.st_dev,before.st_ino,before.st_size),
          "JSON_RECEIPT_IDENTITY_RACE")
        chunks=[]; total=0
        while True:
            block=os.read(fd,min(65536,cap+1-total))
            if not block:break
            total+=len(block);need(total<=cap,"JSON_RECEIPT_OVERSIZE")
            chunks.append(block)
        after=os.fstat(fd)
        need((after.st_dev,after.st_ino,after.st_size,after.st_mtime_ns)==
          (current.st_dev,current.st_ino,current.st_size,current.st_mtime_ns),"JSON_RECEIPT_CHANGED_DURING_READ")
    finally:os.close(fd)
    raw=b"".join(chunks)
    try:return json.loads(raw),hashlib.sha256(raw).hexdigest()
    except Exception as e:raise ReclaimError("INVALID_JSON") from e

def durable(path, value):
    p=Path(path); raw=(json.dumps(value,sort_keys=True,indent=2)+"\n").encode()
    fd=os.open(p,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    with os.fdopen(fd,"wb") as f: f.write(raw); f.flush(); os.fsync(f.fileno())
    d=os.open(p.parent,os.O_RDONLY)
    try: os.fsync(d)
    finally: os.close(d)

def append_event(path, value):
    raw=(json.dumps(value,sort_keys=True,separators=(",",":"))+"\n").encode()
    fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_APPEND|getattr(os,"O_NOFOLLOW",0),0o600)
    try:
        view=memoryview(raw)
        while view:
            n=os.write(fd,view)
            if n<=0: raise OSError("JOURNAL_WRITE_NO_PROGRESS")
            view=view[n:]
        os.fsync(fd)
    finally: os.close(fd)
    d=os.open(Path(path).parent,os.O_RDONLY)
    try: os.fsync(d)
    finally: os.close(d)

def load_events(path):
    p=Path(path)
    if not p.exists(): return []
    need(not p.is_symlink() and p.is_file() and p.stat().st_size<=MAX_JOURNAL,"JOURNAL_UNSAFE")
    try: return [json.loads(x) for x in p.read_text().splitlines()]
    except Exception as e: raise ReclaimError("JOURNAL_INVALID") from e

def member_matches(path,row):
    try: st=Path(path).lstat()
    except OSError: return False
    return (stat.S_ISREG(st.st_mode) and st.st_nlink==1 and
      (st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns,st.st_mode&0o777)==
      (row["dev"],row["inode"],row["bytes"],row["mtime_ns"],row["mode"]) and
      sha_file(path)==row["sha256"])

def classify(selected,events,present,key):
    by={r["path"]:r for r in selected}; state={}
    for e in events:
        p=e.get("path"); need(p in by,"JOURNAL_PATH_OUT_OF_SCOPE"); row=by[p]
        bind={"bytes":row["bytes"],"sha256":row["sha256"],"dev":row["dev"],
          "inode":row["inode"],"mtime_ns":row["mtime_ns"],"archive_key":key,
          "archive_member_path":p}
        need(all(e.get(k)==v for k,v in bind.items()),"JOURNAL_BINDING")
        if e.get("event")=="STARTED":
            need(p not in state,"JOURNAL_DUPLICATE_START"); state[p]="STARTED"
        elif e.get("event")=="DONE":
            need(state.get(p)=="STARTED","JOURNAL_DONE_WITHOUT_START"); state[p]="DONE"
        else: raise ReclaimError("JOURNAL_EVENT_KIND")
    done={p for p,v in state.items() if v=="DONE"}
    for r in selected:
        p=r["path"]
        if p in done: need(p not in present,"DONE_PATH_REAPPEARED")
        elif p in state: need(p in present,"STARTED_PATH_MISSING")
        else: need(p in present,"UNJOURNALED_PATH_MISSING")
    return {"done":done,"pending":set(by)-done}

def verify_tree(source,manifest,rows,selected,events,key,root_identity):
    st=source.lstat()
    need(stat.S_ISDIR(st.st_mode) and (st.st_dev,st.st_ino)==root_identity,"SOURCE_DIRECTORY_IDENTITY")
    paths=list(source.rglob("*")); need(not any(p.is_symlink() for p in paths),"SOURCE_SYMLINK")
    present={p.relative_to(source).as_posix() for p in paths if p.is_file()}
    dirs={p.relative_to(source).as_posix() for p in paths if p.is_dir()}
    expected={r["path"] for r in rows}
    expected_dirs={q.as_posix() for x in expected for q in Path(x).parents if q.as_posix()!="."}
    need(dirs==expected_dirs,"SOURCE_DIRECTORY_CLOSURE")
    state=classify(selected,events,present,key)
    need(present==expected-state["done"],"SOURCE_FILE_CLOSURE")
    selected_paths={r["path"] for r in selected}
    by={r["path"]:r for r in rows}
    for rel in expected-state["done"]:
        need(member_matches(source/rel,by[rel]),"SOURCE_MEMBER_IDENTITY_OR_HASH:"+rel)
    return state

def validate_archive_binding(proof,manifest,manifest_file_sha,source_review_sha,selected):
    canonical_manifest_sha=scope.review_payload(manifest)["manifest_sha256"]
    inv=proof.get("inventory_sha256",manifest_file_sha)
    need(proof.get("status")==REMOTE_STATUS and proof.get("range")=="FULL_GET"
      and proof.get("single_full_get") is True,"REMOTE_PROOF_NOT_FULL_VERIFIED")
    need(proof.get("source_retained") is True and proof.get("offload_performed") is False,"REMOTE_SOURCE_PRESERVATION")
    need(proof.get("source_bytes")==manifest["source_bytes"] and proof.get("file_count")==manifest["file_count"]
      and inv==manifest_file_sha and proof.get("manifest_file_sha256")==manifest_file_sha
      and proof.get("manifest_sha256")==canonical_manifest_sha and proof.get("root_review_sha256")==source_review_sha
      and proof.get("scenario_id")==manifest["scenario_id"] and proof.get("run_id")==manifest["run_id"]
      and proof.get("selected_scope")==manifest["selected_scope"]
      and proof.get("selected_count")==len(selected)
      and proof.get("selected_bytes")==sum(x["bytes"] for x in selected),"REMOTE_MANIFEST_BINDING")
    need(isinstance(proof.get("bucket"),str) and proof["bucket"] and isinstance(proof.get("key"),str) and proof["key"]
      and isinstance(proof.get("bytes"),int) and proof["bytes"]>0 and isinstance(proof.get("sha256"),str)
      and len(proof["sha256"])==64 and proof.get("request_id"),"REMOTE_ARCHIVE_IDENTITY")
    return canonical_manifest_sha

def authority(manifest_path,source_review_path,proof_path,reclaim_review_path,verify_source_tree=True):
    manifest,inv_sha=read_json_hashed(manifest_path)
    source_review,source_review_sha=read_json_hashed(source_review_path)
    proof,proof_sha=read_json_hashed(proof_path)
    review,reclaim_review_sha=read_json_hashed(reclaim_review_path)
    source,rows=scope.validate_manifest_shape(manifest,ROOT)
    scenario=manifest["scenario_id"]; selected=scope.selected_members(rows,manifest.get("selected_scope","none"),scenario)
    need(selected and manifest.get("selected_scope") in (
      f"scenario/{scenario}/capture/uploaded-objects/*.body",
      "uploaded-bodies-and-verified-copies"),"EMPTY_OR_UNAPPROVED_SCOPE")
    # The source review is always bound to the original manifest. On a new run,
    # verify every source byte; on resume, journal-aware verification below permits
    # only previously DONE selected members to be absent.
    expected_source_review=scope.review_payload(manifest)
    need(all(source_review.get(k)==v for k,v in expected_source_review.items()),"ROOT_SOURCE_REVIEW_BINDING")
    if verify_source_tree:
        source,rows=scope.verify_reviewed_tree(ROOT,manifest,source_review)
        scope.verify_selected_content(source,rows,manifest["selected_scope"],scenario)
    canonical_manifest_sha=scope.review_payload(manifest)["manifest_sha256"]
    canonical_manifest_sha=validate_archive_binding(proof,manifest,inv_sha,source_review_sha,selected)
    expected={"status":RECLAIM_REVIEW_STATUS,"source":str(source),"source_dev":manifest["source_dev"],
      "source_inode":manifest["source_inode"],"scenario_id":scenario,"run_id":manifest["run_id"],
      "inventory_sha256":inv_sha,"manifest_sha256":canonical_manifest_sha,
      "root_review_sha256":source_review_sha,"remote_proof_sha256":proof_sha,"bucket":proof["bucket"],"key":proof["key"],
      "archive_bytes":proof["bytes"],"archive_sha256":proof["sha256"],"selected_count":len(selected),
      "selected_bytes":sum(x["bytes"] for x in selected),"selected_scope":manifest["selected_scope"]}
    need(all(review.get(k)==v for k,v in expected.items()),"ROOT_RECLAIM_REVIEW_BINDING")
    return source,manifest,rows,selected,proof,review,proof_sha,reclaim_review_sha,expected

def lsof_check(source,scenario):
    d=source/"scenario"/scenario/"capture"
    need(not d.is_symlink() and d.is_dir(),"CAPTURE_DIRECTORY")
    cp=subprocess.run(["/usr/sbin/lsof","-nP","-t","+D",str(d)],capture_output=True,text=True)
    need(cp.returncode==1 and not cp.stdout.strip() and not cp.stderr.strip(),"SELECTED_FILES_OPEN")

def run(manifest_path,source_review_path,proof_path,reclaim_review_path,resume_id=None):
    sys.path.insert(0,str(ROOT/"python"))
    from actions import campaign_lock
    with campaign_lock(ROOT):
        need(shutil.disk_usage(ROOT).free>FLOOR,"HARD_FREE_SPACE_FLOOR")
        source,manifest,rows,selected,proof,review,proof_sha,review_sha,bindings=authority(
          manifest_path,source_review_path,proof_path,reclaim_review_path,verify_source_tree=not bool(resume_id))
        rootst=source.lstat(); root_identity=(rootst.st_dev,rootst.st_ino)
        capture_dir=source/"scenario"/manifest["scenario_id"]/"capture"
        capture_stat=capture_dir.lstat()
        need(stat.S_ISDIR(capture_stat.st_mode),"CAPTURE_DIRECTORY_TYPE")
        selected_dir=capture_dir/"uploaded-objects"
        ds=selected_dir.lstat()
        runroot=HERE/"reclaim-runs"; runroot.mkdir(mode=0o700,exist_ok=True)
        rst=runroot.lstat()
        need(stat.S_ISDIR(rst.st_mode) and (rst.st_mode&0o777)==0o700,"RUN_ROOT_IDENTITY_OR_MODE")
        if resume_id:
            need(isinstance(resume_id,str) and len(resume_id)==32 and all(c in "0123456789abcdef" for c in resume_id),"RESUME_ID")
            run_dir=runroot/resume_id
            need(not run_dir.is_symlink() and run_dir.is_dir() and (run_dir.stat().st_mode&0o777)==0o700,"RESUME_RUN_MISSING_OR_UNSAFE")
            intent=read_json(run_dir/"reclaim-intent.json")
            need(intent.get("manifest_sha256")==bindings["inventory_sha256"] and intent.get("remote_proof_sha256")==proof_sha
              and intent.get("reclaim_review_sha256")==review_sha and intent.get("scenario_id")==manifest["scenario_id"]
              and intent.get("selected_scope")==manifest["selected_scope"],"RESUME_INTENT_BINDING")
            restore=read_json(run_dir/"restore-map.json")
            need(restore.get("members")==intent.get("selected_members") and restore.get("archive_key")==proof["key"]
              and restore.get("archive_sha256")==proof["sha256"],"RESTORE_MAP_BINDING")
        else:
            rid=uuid.uuid4().hex; run_dir=runroot/rid; run_dir.mkdir(mode=0o700)
            fd=os.open(runroot,os.O_RDONLY); os.fsync(fd); os.close(fd)
            members=[{k:r[k] for k in ("path","bytes","sha256","mode","mtime_ns","dev","inode")} for r in selected]
            intent={"status":"STARTED_EXACT_REVIEWED_WARM_CACHE_RECLAIM","run_id":rid,"source":str(source),
              "source_dev":rootst.st_dev,"source_inode":rootst.st_ino,"scenario_id":manifest["scenario_id"],
              "selected_scope":manifest["selected_scope"],"selected_directory":str(selected_dir),
              "selected_directory_dev":ds.st_dev,"selected_directory_inode":ds.st_ino,"selected_directory_mode":ds.st_mode&0o777,
              "capture_directory_dev":capture_stat.st_dev,"capture_directory_inode":capture_stat.st_ino,
              "capture_directory_mode":capture_stat.st_mode&0o777,
              "selected_members":members,"selected_count":len(members),"selected_bytes":sum(x["bytes"] for x in selected),
              "archive_bucket":proof["bucket"],"archive_key":proof["key"],"archive_bytes":proof["bytes"],
              "archive_sha256":proof["sha256"],"inventory_sha256":bindings["inventory_sha256"],
              "remote_proof_sha256":proof_sha,"reclaim_review_sha256":review_sha}
            durable(run_dir/"reclaim-intent.json",intent)
            durable(run_dir/"restore-map.json",{"status":"RESTORE_MAP_FOR_EXACT_RECLAIMED_MEMBERS",
              "archive_bucket":proof["bucket"],"archive_key":proof["key"],"archive_bytes":proof["bytes"],
              "archive_sha256":proof["sha256"],"inventory_sha256":bindings["inventory_sha256"],
              "remote_proof_sha256":proof_sha,"members":members})
        journal=run_dir/"journal.jsonl"; events=load_events(journal)
        state=verify_tree(source,manifest,rows,selected,events,proof["key"],root_identity)
        need((ds.st_dev,ds.st_ino,ds.st_mode&0o777)==(intent["selected_directory_dev"],intent["selected_directory_inode"],intent["selected_directory_mode"]),"SELECTED_DIRECTORY_IDENTITY")
        lsof_check(source,manifest["scenario_id"])
        by={r["path"]:r for r in selected}
        for rel in sorted(state["pending"]):
            row=by[rel]; path=source/rel; events=load_events(journal)
            state=verify_tree(source,manifest,rows,selected,events,proof["key"],root_identity)
            need(rel in state["pending"] and member_matches(path,row),"SELECTED_MEMBER_CHANGED")
            lsof_check(source,manifest["scenario_id"])
            cst=capture_dir.lstat()
            need((cst.st_dev,cst.st_ino,cst.st_mode&0o777)==(intent["capture_directory_dev"],intent["capture_directory_inode"],intent["capture_directory_mode"]),"CAPTURE_DIRECTORY_IDENTITY")
            ds=selected_dir.lstat()
            need((ds.st_dev,ds.st_ino,ds.st_mode&0o777)==(intent["selected_directory_dev"],intent["selected_directory_inode"],intent["selected_directory_mode"]),"SELECTED_DIRECTORY_IDENTITY")
            need(shutil.disk_usage(ROOT).free>FLOOR,"HARD_FREE_SPACE_FLOOR")
            if not any(e.get("path")==rel for e in events):
                append_event(journal,{"event":"STARTED","path":rel,"bytes":row["bytes"],"sha256":row["sha256"],
                  "dev":row["dev"],"inode":row["inode"],"mtime_ns":row["mtime_ns"],"archive_key":proof["key"],
                  "archive_member_path":rel,"utc_ns":time.time_ns()})
            need(member_matches(path,row),"MEMBER_CHANGED_BEFORE_UNLINK")
            path.unlink()
            fd=os.open(path.parent,os.O_RDONLY); os.fsync(fd); os.close(fd)
            append_event(journal,{"event":"DONE","path":rel,"bytes":row["bytes"],"sha256":row["sha256"],
              "dev":row["dev"],"inode":row["inode"],"mtime_ns":row["mtime_ns"],"archive_key":proof["key"],
              "archive_member_path":rel,"utc_ns":time.time_ns()})
            need(shutil.disk_usage(ROOT).free>FLOOR,"HARD_FREE_SPACE_FLOOR")
        events=load_events(journal); state=verify_tree(source,manifest,rows,selected,events,proof["key"],root_identity)
        need(not state["pending"],"RECLAIM_INCOMPLETE")
        final_capture=capture_dir.lstat()
        need((final_capture.st_dev,final_capture.st_ino,final_capture.st_mode&0o777)==
          (intent["capture_directory_dev"],intent["capture_directory_inode"],intent["capture_directory_mode"]),
          "CAPTURE_DIRECTORY_IDENTITY")
        lsof_check(source,manifest["scenario_id"])
        durable(run_dir/"reclaim-done.json",{"status":"EXACT_REVIEWED_WARM_CACHE_MEMBERS_RECLAIMED",
          "source":str(source),"run_id":manifest["run_id"],"scenario_id":manifest["scenario_id"],
          "removed_file_count":len(selected),"removed_logical_bytes":sum(x["bytes"] for x in selected),
          "archive_bucket":proof["bucket"],"archive_key":proof["key"],"archive_sha256":proof["sha256"],
          "remote_proof_sha256":proof_sha,"inventory_sha256":bindings["inventory_sha256"],
          "remaining_nonselected_files_verified":True,"hard_free_space_after":shutil.disk_usage(ROOT).free,
          "build_admission":False})
        print(json.dumps({"status":"EXACT_REVIEWED_WARM_CACHE_MEMBERS_RECLAIMED","scenario_id":manifest["scenario_id"],
          "removed_file_count":len(selected),"removed_logical_bytes":sum(x["bytes"] for x in selected),
          "build_admission":False},sort_keys=True))

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--manifest",required=True,type=Path); p.add_argument("--source-review",required=True,type=Path)
    p.add_argument("--remote-proof",required=True,type=Path); p.add_argument("--reclaim-review",required=True,type=Path)
    p.add_argument("--execute-reviewed",action="store_true"); p.add_argument("--resume-run")
    a=p.parse_args(); need(a.execute_reviewed,"EXPLICIT_REVIEWED_EXECUTION_REQUIRED")
    run(a.manifest,a.source_review,a.remote_proof,a.reclaim_review,a.resume_run)
if __name__=="__main__": main()
