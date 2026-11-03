"""Reviewed-only WARM output uploader; performs no local offload."""
from __future__ import annotations
import argparse, hashlib, json, shutil, subprocess, sys, uuid
from pathlib import Path
import boto3
from botocore.config import Config
import archive_core, scope

ROOT=Path(__file__).resolve().parents[3]
HERE=Path(__file__).resolve().parent
ACCOUNT="356764711652"
PROFILE="edinburgh-shyam"
REGION="us-west-1"
BUCKET="harsh-lambda-full-v1-356764711652"
PREFIX="campaigns/lambda-granular-v3-capture-r10/qualification/warm-output-preservation-template-v1"
FLOOR=51539607552
HEADROOM=64*1024**2
MAX_JSON=16*1024**2

def read_json(path):
 path=Path(path)
 if path.is_symlink() or not path.is_file() or path.stat().st_size>MAX_JSON:
  raise ValueError("REVIEW_RECEIPT_UNSAFE_OR_OVERSIZE")
 return json.loads(path.read_text())

def sha(path):
 h=hashlib.sha256()
 with Path(path).open("rb") as f:
  for block in iter(lambda:f.read(1024*1024),b""):h.update(block)
 return h.hexdigest()

def require_headroom():
 free=shutil.disk_usage(ROOT).free
 if free<=FLOOR+HEADROOM:raise ValueError("HARD_FREE_FLOOR_OR_ARCHIVE_HEADROOM")
 return free

def require_no_users(source):
 result=subprocess.run(["/usr/sbin/lsof","-nP","-t","+D",str(source)],capture_output=True,text=True)
 if result.returncode!=1 or result.stdout.strip() or result.stderr.strip():
  raise ValueError("SOURCE_FILES_IN_USE_OR_LSOF_FAILED")

def caller_identity(session):
 identity=session.client("sts",config=Config(connect_timeout=10,read_timeout=30,
  retries={"total_max_attempts":1})).get_caller_identity()
 if identity.get("Account")!=ACCOUNT or not identity.get("Arn","").endswith(":user/harsh"):
  raise ValueError("AWS_IDENTITY")
 return {"account":ACCOUNT,"arn_suffix":"user/harsh"}

def preserve(manifest_path,review_path):
 manifest=read_json(manifest_path);review=read_json(review_path)
 source,rows=scope.verify_reviewed_tree(ROOT,manifest,review)
 require_no_users(source);free_before=require_headroom()
 manifest_sha=review["manifest_sha256"]
 manifest_file_sha=sha(manifest_path)
 review_file_sha=sha(review_path)
 selected=scope.selected_members(rows,manifest.get("selected_scope","none"),manifest["scenario_id"])
 run_uuid=uuid.uuid4().hex
 run_id=manifest["run_id"];scenario=manifest["scenario_id"]
 key=f"{PREFIX}/v1/{scenario}/{run_id}/{run_uuid}/{manifest_sha}/output.tar.gz"
 run_dir=HERE/"runs"/run_id/run_uuid
 run_dir.mkdir(parents=True,mode=0o700)
 session=boto3.Session(profile_name=PROFILE,region_name=REGION)
 identity=caller_identity(session)
 s3=session.client("s3",config=Config(connect_timeout=10,read_timeout=90,
  retries={"total_max_attempts":1}))
 result=archive_core.archive_output(s3=s3,source=source,rows=rows,
  source_identity={"dev":manifest["source_dev"],"inode":manifest["source_inode"],
   "mode":manifest["source_mode"],"mtime_ns":manifest["source_mtime_ns"]},
  bucket=BUCKET,key=key,expected_owner=ACCOUNT,run_dir=run_dir,
  manifest_sha256=manifest_sha,manifest_file_sha256=manifest_file_sha,
  root_review_sha256=review_file_sha,scenario_id=scenario,run_id=run_id,
  selected_scope=manifest.get("selected_scope","none"),selected_count=len(selected),
  selected_bytes=sum(r["bytes"] for r in selected),identity=identity,headroom=require_headroom)
 result.update({"manifest_path":str(manifest_path),"review_path":str(review_path),
  "root_review_sha256":review_file_sha,"manifest_file_sha256":manifest_file_sha,
  "free_before":free_before,
  "local_offload":False})
 # archive_core writes its proof before this wrapper's enrichment; keep a separate durable terminal.
 archive_core.write_receipt(run_dir,"preservation-result.json",result)
 return result

def main():
 parser=argparse.ArgumentParser()
 parser.add_argument("--manifest",required=True,type=Path)
 parser.add_argument("--review",required=True,type=Path)
 parser.add_argument("--execute-reviewed",action="store_true")
 args=parser.parse_args()
 if not args.execute_reviewed:parser.error("requires --execute-reviewed")
 sys.path.insert(0,str(ROOT/"python"))
 from actions import campaign_lock
 with campaign_lock(ROOT):
  result=preserve(args.manifest,args.review)
  print(json.dumps({"status":result["status"],"scenario_id":result["scenario_id"],
   "run_id":result["run_id"],"bucket":result["bucket"],"key":result["key"],
   "archive_bytes":result["bytes"],"archive_sha256":result["sha256"],
   "source_retained":True,"local_offload":False},sort_keys=True))

if __name__=="__main__":main()
