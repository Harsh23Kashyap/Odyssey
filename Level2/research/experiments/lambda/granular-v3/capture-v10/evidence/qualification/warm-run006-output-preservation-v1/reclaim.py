"""Reviewed-only selective reclaim of run006 uploaded-object .body files.

The full run006 archive remains the recovery source. This script requires a
separate root-review receipt bound to the actual completed full-GET proof.
"""
from __future__ import annotations
import argparse, hashlib, json, os, shutil, stat, subprocess, sys, time, uuid
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]
HERE=Path(__file__).resolve().parent
SOURCE=ROOT/"evidence/qualification/repaired-instrument-warm-protocol-v2/on-warm20-run006-output"
INVENTORY=HERE/"inventory.json"
STREAM_RUN_ID="96fe3d0278684c7eaebc40dc6f41cf17"
STREAM_RUN=HERE/"runs"/STREAM_RUN_ID
BUCKET="harsh-lambda-full-v1-356764711652"
ACCOUNT="356764711652"
FLOOR=51539607552
MAX_JOURNAL_BYTES=2*1024*1024
REVIEW_STATUS="ROOT_APPROVED_RUN006_EXACT_UPLOADED_BODY_RECLAIM"

class ReclaimError(RuntimeError): pass

def need(condition,code):
 if not condition: raise ReclaimError(code)

def sha(path):
 h=hashlib.sha256()
 with Path(path).open("rb") as f:
  for block in iter(lambda:f.read(1024*1024),b""):h.update(block)
 return h.hexdigest()

def read_json(path):
 p=Path(path)
 need(not p.is_symlink() and p.is_file() and p.stat().st_size<=MAX_JOURNAL_BYTES,"UNSAFE_OR_OVERSIZE_RECEIPT:"+str(p))
 return json.loads(p.read_text())

def durable(path,value,exclusive=True):
 p=Path(path);flags=os.O_WRONLY|os.O_CREAT|(os.O_EXCL if exclusive else os.O_TRUNC)
 fd=os.open(p,flags,0o600)
 with os.fdopen(fd,"w") as f:
  json.dump(value,f,indent=2,sort_keys=True);f.write("\n");f.flush();os.fsync(f.fileno())
 dfd=os.open(p.parent,os.O_RDONLY)
 try:os.fsync(dfd)
 finally:os.close(dfd)

def append_event(path,value):
 p=Path(path);raw=(json.dumps(value,sort_keys=True,separators=(",",":"))+"\n").encode()
 fd=os.open(p,os.O_WRONLY|os.O_CREAT|os.O_APPEND,0o600)
 try:
  view=memoryview(raw)
  while view:
   n=os.write(fd,view)
   if n<=0:raise OSError("JOURNAL_NO_PROGRESS")
   view=view[n:]
  os.fsync(fd)
 finally:os.close(fd)
 dfd=os.open(p.parent,os.O_RDONLY)
 try:os.fsync(dfd)
 finally:os.close(dfd)

def load_events(path):
 p=Path(path)
 if p.is_symlink(): raise ReclaimError("JOURNAL_SYMLINK")
 if not p.exists():return []
 need(not p.is_symlink() and p.is_file() and p.stat().st_size<=MAX_JOURNAL_BYTES,"JOURNAL_UNSAFE_OR_OVERSIZE")
 events=[]
 for line in p.read_text().splitlines():
  events.append(json.loads(line))
 return events

def verify_proof(review_path):
 inv=read_json(INVENTORY)
 complete=read_json(STREAM_RUN/"complete-intent.json")
 result=read_json(STREAM_RUN/"complete-result.json")
 proof=read_json(STREAM_RUN/"remote-proof.json")
 stream_intent=read_json(STREAM_RUN/"stream-intent.json")
 review=read_json(review_path)
 inventory_sha=sha(INVENTORY)
 proof_sha=sha(STREAM_RUN/"remote-proof.json")
 complete_sha=sha(STREAM_RUN/"complete-intent.json")
 result_sha=sha(STREAM_RUN/"complete-result.json")
 stream_sha=sha(STREAM_RUN/"stream-intent.json")
 need(inv.get("status")=="RUN006_ALL_OUTPUT_MEMBERS_HASHED_SOURCE_RETAINED","INVENTORY_STATUS")
 need(stream_intent.get("run_id")==STREAM_RUN_ID and stream_intent.get("source")==str(SOURCE),"STREAM_SCOPE")
 need(stream_intent.get("bucket")==BUCKET and stream_intent.get("key","").startswith(
  "campaigns/lambda-granular-v3-capture-r10/qualification/warm-run006-output-preservation-v1/v1/"+STREAM_RUN_ID+"/"),"STREAM_KEY_SCOPE")
 need(proof.get("status")=="REMOTE_ARCHIVE_ALL_MEMBERS_AND_COMPRESSED_SHA_VERIFIED"
  and proof.get("range")=="FULL_GET" and proof.get("single_full_get") is True,"REMOTE_PROOF_STATUS")
 need(proof.get("bucket")==BUCKET and proof.get("key")==stream_intent.get("key"),"REMOTE_PROOF_KEY")
 need(proof.get("bytes")==complete.get("bytes") and proof.get("sha256")==complete.get("sha256"),"REMOTE_ARCHIVE_SHA_BINDING")
 need(proof.get("source_bytes")==inv.get("source_bytes") and proof.get("file_count")==inv.get("file_count"),"REMOTE_SOURCE_BINDING")
 need(proof.get("inventory_sha256")==inventory_sha and stream_intent.get("inventory_sha256")==inventory_sha,"REMOTE_INVENTORY_BINDING")
 need(proof.get("source_retained") is True and proof.get("offload_performed") is False,"REMOTE_SOURCE_PRESERVATION")
 need(proof.get("identity",{}).get("account")==ACCOUNT and proof.get("identity",{}).get("arn_suffix")=="user/harsh","REMOTE_IDENTITY")
 need(result.get("etag") and isinstance(result.get("request_id"),str),"COMPLETE_RESULT_MISSING")
 rows=inv.get("files")
 need(isinstance(rows,list) and len(rows)==432,"INVENTORY_ROWS")
 from reclaim_policy import selected_inventory_rows
 selected=selected_inventory_rows(rows)
 selected_bytes=sum(row["bytes"] for row in selected)
 expected={
  "status":REVIEW_STATUS,"source":str(SOURCE),"source_bytes":inv["source_bytes"],
  "source_dev":inv["dev"],"source_inode":inv["inode"],
  "inventory_sha256":inventory_sha,"stream_run_id":STREAM_RUN_ID,
  "stream_intent_sha256":stream_sha,"complete_intent_sha256":complete_sha,
  "complete_result_sha256":result_sha,"remote_proof_sha256":proof_sha,
  "bucket":BUCKET,"key":proof["key"],"archive_bytes":proof["bytes"],
  "archive_sha256":proof["sha256"],"selected_count":len(selected),
  "selected_bytes":selected_bytes,"selected_scope":"scenario/on-warm20/capture/uploaded-objects/*.body"}
 for k,v in expected.items():need(review.get(k)==v,"ROOT_REVIEW_BINDING:"+k)
 return inv,rows,selected,proof,review,sha(review_path),expected

def lsof_check():
 directory=SOURCE/"scenario/on-warm20/capture/uploaded-objects"
 need(not directory.is_symlink() and directory.is_dir(),"SELECTED_DIRECTORY")
 check=subprocess.run(["/usr/sbin/lsof","-nP","-t","+D",str(directory)],
   capture_output=True,text=True)
 need(check.returncode==1 and not check.stdout.strip() and not check.stderr.strip(),"SELECTED_FILES_IN_USE")

def member_matches(path,row):
 try:st=Path(path).lstat()
 except OSError:return False
 return (stat.S_ISREG(st.st_mode) and st.st_nlink==1
  and (st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns,st.st_mode&0o777)==
      (row["dev"],row["inode"],row["bytes"],row["mtime_ns"],row["mode"])
  and sha(path)==row["sha256"])

def verify_tree(inv,rows,selected,events,archive_key):
 from reclaim_policy import classify_journal
 rootst=SOURCE.lstat()
 need(stat.S_ISDIR(rootst.st_mode) and (rootst.st_dev,rootst.st_ino)==(inv["dev"],inv["inode"]),"SOURCE_DIRECTORY_IDENTITY")
 allpaths=list(SOURCE.rglob("*"))
 need(not any(p.is_symlink() for p in allpaths),"SOURCE_TREE_SYMLINK")
 actual={p.relative_to(SOURCE).as_posix() for p in allpaths if p.is_file()}
 actual_dirs={p.relative_to(SOURCE).as_posix() for p in allpaths if p.is_dir()}
 expected={r["path"] for r in rows}
 expected_dirs={parent.as_posix() for rel in expected for parent in Path(rel).parents if parent.as_posix()!="."}
 need(actual_dirs==expected_dirs,"SOURCE_DIRECTORY_CLOSURE")
 by_path={r["path"]:r for r in rows}
 selection={r["path"] for r in selected}
 state=classify_journal(selected,events,actual,archive_key)
 done=state["done"]
 need(actual==expected-done,"SOURCE_TREE_CLOSURE")
 for row in rows:
  rel=row["path"]
  if rel in selection and rel in done:continue
  need(member_matches(SOURCE/rel,row),"SOURCE_MEMBER_IDENTITY_OR_HASH:"+rel)
 return state

def run_reclaim(review_path,resume_id=None):
 sys.path.insert(0,str(ROOT/"python"))
 from actions import campaign_lock
 with campaign_lock(ROOT):
  need(shutil.disk_usage(ROOT).free>FLOOR,"HARD_FREE_SPACE_FLOOR")
  inv,rows,selected,proof,review,review_sha,proof_bindings=verify_proof(review_path)
  runs=HERE/"reclaim-runs";runs.mkdir(mode=0o700,exist_ok=True)
  need(runs.is_dir() and not runs.is_symlink(),"RECLAIM_RUNS_DIRECTORY")
  if resume_id:
   need(resume_id.isalnum() and len(resume_id)==32,"RESUME_ID")
   run=runs/resume_id
   need(run.is_dir() and not run.is_symlink(),"RESUME_RUN_MISSING")
   intent=read_json(run/"reclaim-intent.json")
   expected_members=[{"path":r["path"],"archive_member_path":r["path"],"bytes":r["bytes"],"sha256":r["sha256"],"mode":r["mode"],"mtime_ns":r["mtime_ns"],"dev":r["dev"],"inode":r["inode"]} for r in selected]
   need(intent.get("status")=="STARTED_EXACT_RUN006_BODY_RECLAIM" and intent.get("root_review_sha256")==review_sha
    and intent.get("remote_proof_sha256")==proof_bindings["remote_proof_sha256"]
    and intent.get("source")==str(SOURCE) and intent.get("source_dev")==inv["dev"]
    and intent.get("source_inode")==inv["inode"] and intent.get("selected_paths")==expected_members
    and intent.get("selected_count")==len(selected) and intent.get("selected_bytes")==sum(r["bytes"] for r in selected),"RESUME_INTENT_BINDING")
   restore=read_json(run/"restore-map.json")
   need(restore.get("status")=="RESTORE_MAP_FOR_EXACT_REMOVED_MEMBERS"
    and restore.get("archive_bucket")==proof["bucket"] and restore.get("archive_key")==proof["key"]
    and restore.get("archive_bytes")==proof["bytes"] and restore.get("archive_sha256")==proof["sha256"]
    and restore.get("inventory_sha256")==proof_bindings["inventory_sha256"]
    and restore.get("remote_proof_sha256")==proof_bindings["remote_proof_sha256"]
    and restore.get("members")==expected_members,"RESTORE_MAP_BINDING")
  else:
   run_id=uuid.uuid4().hex;run=runs/run_id;run.mkdir(mode=0o700)
   rfd=os.open(runs,os.O_RDONLY)
   try:os.fsync(rfd)
   finally:os.close(rfd)
   body_dir=SOURCE/"scenario/on-warm20/capture/uploaded-objects"
   bstat=body_dir.lstat()
   need(stat.S_ISDIR(bstat.st_mode),"SELECTED_DIRECTORY_TYPE")
   selected_records=[{"path":r["path"],"archive_member_path":r["path"],
    "bytes":r["bytes"],"sha256":r["sha256"],"mode":r["mode"],
    "mtime_ns":r["mtime_ns"],"dev":r["dev"],"inode":r["inode"]} for r in selected]
   intent={"status":"STARTED_EXACT_RUN006_BODY_RECLAIM","run_id":run_id,
    "source":str(SOURCE),"source_dev":inv["dev"],"source_inode":inv["inode"],
    "selected_directory":str(body_dir),"selected_directory_dev":bstat.st_dev,
    "selected_directory_inode":bstat.st_ino,"selected_directory_mode":bstat.st_mode&0o777,
    "selected_count":len(selected),"selected_bytes":sum(r["bytes"] for r in selected),
    "selected_paths":selected_records,"archive_bucket":proof["bucket"],
    "archive_key":proof["key"],"archive_bytes":proof["bytes"],
    "archive_sha256":proof["sha256"],"inventory_sha256":proof_bindings["inventory_sha256"],
    "remote_proof_sha256":proof_bindings["remote_proof_sha256"],
    "root_review_sha256":review_sha,"source_retained_until_individual_unlink":True}
   durable(run/"reclaim-intent.json",intent)
   durable(run/"restore-map.json",{"status":"RESTORE_MAP_FOR_EXACT_REMOVED_MEMBERS",
    "archive_bucket":proof["bucket"],"archive_key":proof["key"],
    "archive_bytes":proof["bytes"],"archive_sha256":proof["sha256"],
    "remote_proof_sha256":proof_bindings["remote_proof_sha256"],
    "inventory_sha256":proof_bindings["inventory_sha256"],
    "members":selected_records})
  journal=run/"journal.jsonl"
  events=load_events(journal)
  state=verify_tree(inv,rows,selected,events,proof["key"])
  if resume_id:
   bstat=(SOURCE/"scenario/on-warm20/capture/uploaded-objects").lstat()
   need((bstat.st_dev,bstat.st_ino,bstat.st_mode&0o777)==
    (intent["selected_directory_dev"],intent["selected_directory_inode"],intent["selected_directory_mode"]),"SELECTED_DIRECTORY_IDENTITY")
  body_dir=SOURCE/"scenario/on-warm20/capture/uploaded-objects"
  bstat=body_dir.lstat()
  need(stat.S_ISDIR(bstat.st_mode) and (bstat.st_dev,bstat.st_ino,bstat.st_mode&0o777)==
   (intent["selected_directory_dev"],intent["selected_directory_inode"],intent["selected_directory_mode"]),"SELECTED_DIRECTORY_IDENTITY")
  lsof_check()
  need(shutil.disk_usage(ROOT).free>FLOOR,"HARD_FREE_SPACE_FLOOR")
  rows_by_path={r["path"]:r for r in selected}
  for rel in sorted(state["pending"]):
   row=rows_by_path[rel];target=SOURCE/rel
   events=load_events(journal);state=verify_tree(inv,rows,selected,events,proof["key"])
   need(rel in state["pending"] and member_matches(target,row),"SELECTED_MEMBER_CHANGED:"+rel)
   lsof_check()
   bstat=body_dir.lstat()
   need(stat.S_ISDIR(bstat.st_mode) and (bstat.st_dev,bstat.st_ino,bstat.st_mode&0o777)==
    (intent["selected_directory_dev"],intent["selected_directory_inode"],intent["selected_directory_mode"]),"SELECTED_DIRECTORY_IDENTITY")
   need(shutil.disk_usage(ROOT).free>FLOOR,"HARD_FREE_SPACE_FLOOR")
   if not any(e.get("path")==rel for e in events):
    append_event(journal,{"event":"STARTED","path":rel,"bytes":row["bytes"],
     "sha256":row["sha256"],"dev":row["dev"],"inode":row["inode"],
     "mtime_ns":row["mtime_ns"],"archive_key":proof["key"],
     "archive_member_path":rel,"utc_ns":time.time_ns()})
   need(member_matches(target,row),"SELECTED_MEMBER_CHANGED_BEFORE_UNLINK:"+rel)
   target.unlink()
   dfd=os.open(target.parent,os.O_RDONLY)
   try:os.fsync(dfd)
   finally:os.close(dfd)
   append_event(journal,{"event":"DONE","path":rel,"bytes":row["bytes"],
    "sha256":row["sha256"],"dev":row["dev"],"inode":row["inode"],
    "mtime_ns":row["mtime_ns"],"archive_key":proof["key"],
    "archive_member_path":rel,"utc_ns":time.time_ns()})
   need(shutil.disk_usage(ROOT).free>FLOOR,"HARD_FREE_SPACE_FLOOR")
  events=load_events(journal);state=verify_tree(inv,rows,selected,events,proof["key"])
  need(not state["pending"],"SELECTED_RECLAIM_INCOMPLETE")
  durable(run/"reclaim-done.json",{"status":"EXACT_RUN006_BODY_MEMBERS_RECLAIMED",
   "source":str(SOURCE),"removed_file_count":len(selected),
   "removed_logical_bytes":sum(r["bytes"] for r in selected),
   "archive_bucket":proof["bucket"],"archive_key":proof["key"],
   "archive_sha256":proof["sha256"],"remote_proof_sha256":proof_bindings["remote_proof_sha256"],
   "inventory_sha256":proof_bindings["inventory_sha256"],
   "remaining_nonselected_files_verified":True,"hard_free_space_after":shutil.disk_usage(ROOT).free,
   "build_admission":False})
  print(json.dumps({"status":"EXACT_RUN006_BODY_MEMBERS_RECLAIMED",
   "removed_file_count":len(selected),"removed_logical_bytes":sum(r["bytes"] for r in selected),
   "hard_free_space_after":shutil.disk_usage(ROOT).free,"build_admission":False},sort_keys=True))

def main():
 parser=argparse.ArgumentParser()
 parser.add_argument("--review",required=True,type=Path)
 parser.add_argument("--execute-reviewed",action="store_true")
 parser.add_argument("--resume-run",type=str)
 args=parser.parse_args()
 need(args.execute_reviewed,"EXPLICIT_REVIEWED_EXECUTION_REQUIRED")
 run_reclaim(args.review,args.resume_run)

if __name__=="__main__":main()
