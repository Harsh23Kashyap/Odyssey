"""Reviewed full-archive writer for the two fixed diagnostic fault outputs."""
from __future__ import annotations
import argparse,hashlib,json,shutil,subprocess,sys,uuid
from pathlib import Path
import boto3
from botocore.config import Config

HERE=Path(__file__).resolve().parent
ROOT=Path(__file__).resolve().parents[3]
TEMPLATE=HERE.parent/"warm-output-preservation-template-v1"
ARCHIVE_CORE_SHA256="76bc393495a24ff64cbeadf1d9977de4508672be316937d47d82dd2854cefa6f"
if TEMPLATE.is_symlink() or not TEMPLATE.is_dir():raise RuntimeError("PINNED_ARCHIVE_CORE_DIRECTORY")
_core=TEMPLATE/"archive_core.py"
if _core.is_symlink() or not _core.is_file() or hashlib.sha256(_core.read_bytes()).hexdigest()!=ARCHIVE_CORE_SHA256:
 raise RuntimeError("PINNED_ARCHIVE_CORE_SHA")
sys.path.insert(0,str(TEMPLATE))
import archive_core,prepare_diagnostic

ACCOUNT="356764711652"
PROFILE="edinburgh-shyam"
REGION="us-west-1"
BUCKET="harsh-lambda-full-v1-356764711652"
PREFIX="campaigns/lambda-granular-v3-capture-r10/qualification/fault-diagnostic-output-preservation-v1"
FLOOR=51539607552
HEADROOM=64*1024**2

def sha(path):
 h=hashlib.sha256()
 with Path(path).open("rb") as f:
  for block in iter(lambda:f.read(1024*1024),b""):h.update(block)
 return h.hexdigest()
def read_json(path):
 p=Path(path)
 if p.is_symlink() or not p.is_file() or p.stat().st_size>32*1024**2:raise ValueError("REVIEW_RECEIPT_UNSAFE")
 return json.loads(p.read_text())
def require_headroom():
 free=shutil.disk_usage(ROOT).free
 if free<=FLOOR+HEADROOM:raise ValueError("HARD_FREE_FLOOR_OR_ARCHIVE_HEADROOM")
 return free
def require_no_users(source):
 r=subprocess.run(["/usr/sbin/lsof","-nP","-t","+D",str(source)],capture_output=True,text=True)
 if r.returncode!=1 or r.stdout.strip() or r.stderr.strip():raise ValueError("SOURCE_IN_USE_OR_LSOF_FAILED")
def caller_identity(session):
 d=session.client("sts",config=Config(connect_timeout=10,read_timeout=30,
  retries={"total_max_attempts":1})).get_caller_identity()
 if d.get("Account")!=ACCOUNT or not d.get("Arn","").endswith(":user/harsh"):raise ValueError("AWS_IDENTITY")
 return {"account":ACCOUNT,"arn_suffix":"user/harsh"}

def archive_diagnostic(*,s3,manifest_path,review_path,root,run_dir,headroom=require_headroom):
 root=Path(root).resolve(strict=True);manifest_path=Path(manifest_path);review_path=Path(review_path)
 verified=prepare_diagnostic.verify_reviewed_inventory(manifest_path,review_path,root)
 if verified.get("terminal_classification")!="PASSED_DIAGNOSTIC_ONLY_WITH_TYPED_INCOMPLETE_TRACE":
  raise ValueError("DIAGNOSTIC_TERMINAL_REQUIRED")
 manifest=read_json(manifest_path);review=read_json(review_path)
 cfg=prepare_diagnostic.config_for_run(manifest["run_id"])
 source=root/cfg["source_rel"]
 if source.is_symlink() or not source.is_dir():raise ValueError("SOURCE_PATH_CHANGED")
 require_no_users(source);free_before=headroom()
 rows=manifest["files"];selected=prepare_diagnostic.select_members(rows,source,cfg)
 run_dir=Path(run_dir);run_dir.mkdir(parents=True,mode=0o700,exist_ok=False)
 manifest_file_sha=sha(manifest_path);review_file_sha=sha(review_path)
 key=f"{PREFIX}/v1/{cfg['scenario_id']}/{cfg['run_id']}/{uuid.uuid4().hex}/{manifest_file_sha}/output.tar.gz"
 result=archive_core.archive_output(s3=s3,source=source,rows=rows,
  source_identity={"dev":manifest["source_dev"],"inode":manifest["source_inode"],
   "mode":manifest["source_mode"],"mtime_ns":manifest["source_mtime_ns"]},
  bucket=BUCKET,key=key,expected_owner=ACCOUNT,run_dir=run_dir,
  manifest_sha256=review["manifest_sha256"],manifest_file_sha256=manifest_file_sha,
  root_review_sha256=review_file_sha,scenario_id=cfg["scenario_id"],run_id=cfg["run_id"],
  selected_scope=manifest["selected_scope"],selected_count=len(selected),
  selected_bytes=sum(x["bytes"] for x in selected),
  identity={"account":ACCOUNT,"arn_suffix":"user/harsh"},headroom=headroom)
 result.update({"manifest_path":str(manifest_path),"review_path":str(review_path),
  "qualification_status":"PASSED_DIAGNOSTIC_ONLY_NOT_QUALIFICATION",
  "terminal_classification":"PASSED_DIAGNOSTIC_ONLY_WITH_TYPED_INCOMPLETE_TRACE",
  "workload_trace_complete":False,"fault_type":cfg["failure_type"],"fault_triggered":True,
  "attempted_events":cfg["attempted_events"],"written_events":cfg["written_events"],
  "main_admission":False,"source_retained":True,"local_offload":False,"reclaim_authorized":False,
  "independent_assessment_action":cfg["assessor_action"],"free_before":free_before})
 archive_core.write_receipt(run_dir,"preservation-result.json",result)
 return result

def main():
 p=argparse.ArgumentParser()
 p.add_argument("--manifest",required=True,type=Path);p.add_argument("--review",required=True,type=Path)
 p.add_argument("--execute-reviewed",action="store_true");a=p.parse_args()
 if not a.execute_reviewed:p.error("requires --execute-reviewed")
 sys.path.insert(0,str(ROOT/"python"))
 from actions import campaign_lock
 with campaign_lock(ROOT):
  session=boto3.Session(profile_name=PROFILE,region_name=REGION);caller_identity(session)
  s3=session.client("s3",config=Config(connect_timeout=10,read_timeout=90,
   retries={"total_max_attempts":1}))
  manifest=read_json(a.manifest);cfg=prepare_diagnostic.config_for_run(manifest["run_id"])
  run_dir=HERE/"runs"/cfg["run_id"]/uuid.uuid4().hex
  result=archive_diagnostic(s3=s3,manifest_path=a.manifest,review_path=a.review,
   root=ROOT,run_dir=run_dir)
  print(json.dumps({"status":result["status"],"qualification_status":result["qualification_status"],
   "terminal_classification":result["terminal_classification"],"workload_trace_complete":False,
   "fault_type":result["fault_type"],"scenario_id":result["scenario_id"],"run_id":result["run_id"],
   "bucket":result["bucket"],"key":result["key"],"archive_bytes":result["bytes"],
   "archive_sha256":result["sha256"],"source_retained":True,"local_offload":False,
   "reclaim_authorized":False},sort_keys=True))
if __name__=="__main__":main()
