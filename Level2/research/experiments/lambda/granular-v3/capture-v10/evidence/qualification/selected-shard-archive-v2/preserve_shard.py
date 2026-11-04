"""Explicitly reviewed selected-shard S3 archive writer; never offloads or deletes source."""
from __future__ import annotations
import argparse,hashlib,importlib.util,json,shutil,subprocess,sys,uuid
from pathlib import Path
import boto3,botocore
from botocore.config import Config

HERE=Path(__file__).resolve().parent
ROOT=Path(__file__).resolve().parents[3]
PACKAGE="selected-shard-archive-v2"
BASE_CORE_SHA256="76bc393495a24ff64cbeadf1d9977de4508672be316937d47d82dd2854cefa6f"
CAMPAIGN_LOCK_SHA256="6bdaad17db405d4195b3b068fd8e8de2f2d855501f75f0c19a800f224408a575"
SDK_VERSION="1.43.103"
ACCOUNT="356764711652"
PROFILE="edinburgh-shyam"
REGION="us-west-1"
BUCKET="harsh-lambda-full-v1-356764711652"
PREFIX="campaigns/lambda-granular-v3-capture-r10/qualification/selected-shard-archive-v2"
FLOOR=51539607552
HEADROOM=64*1024**2
MAX_JSON=64*1024**2

def sha(path):
 h=hashlib.sha256()
 with Path(path).open("rb") as f:
  for block in iter(lambda:f.read(1024*1024),b""):h.update(block)
 return h.hexdigest()
def read_json(path):
 p=Path(path)
 if p.is_symlink() or not p.is_file() or p.stat().st_size>MAX_JSON:
  raise ValueError("REVIEW_JSON_UNSAFE_OR_OVERSIZE")
 return json.loads(p.read_text())
def load_exact_module(name,path):
 p=Path(path)
 if p.is_symlink() or not p.is_file() or p.resolve(strict=True)!=p:
  raise RuntimeError("PINNED_MODULE_PATH")
 spec=importlib.util.spec_from_file_location(name,p)
 if spec is None or spec.loader is None:raise RuntimeError("PINNED_MODULE_SPEC")
 module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
 return module
def _load_core():
 p=HERE/"archive_core_shard.py"
 module=load_exact_module("_codex_selected_shard_core",p)
 original=ROOT/"evidence/qualification/warm-output-preservation-template-v1/archive_core.py"
 if original.is_symlink() or not original.is_file() or sha(original)!=BASE_CORE_SHA256:
  raise RuntimeError("PINNED_BASE_ARCHIVE_CORE_CHANGED")
 if getattr(module,"BASE_ARCHIVE_CORE_SHA256",None)!=BASE_CORE_SHA256:
  raise RuntimeError("SELECTED_CORE_BASE_PIN_MISMATCH")
 return module
def _load_validator():
 return load_exact_module("_codex_selected_shard_manifest_validator",HERE/"shard_manifest.py")
archive_core=_load_core()
shard_manifest=_load_validator()
CORE_SHA256=sha(HERE/"archive_core_shard.py")
VALIDATOR_SHA256=sha(HERE/"shard_manifest.py")
WRITER_SHA256=sha(Path(__file__).resolve())
if boto3.__version__!=SDK_VERSION or botocore.__version__!=SDK_VERSION:
 raise RuntimeError("PINNED_BOTO3_BOTOCORE_VERSION")

def validate_reviewed_inputs(manifest_path,review_path,shard_index,root=ROOT,control_part=None):
 root=Path(root).resolve(strict=True);manifest_path=Path(manifest_path);review_path=Path(review_path)
 if not manifest_path.is_absolute():manifest_path=root/manifest_path
 if not review_path.is_absolute():review_path=root/review_path
 try:review_rel=review_path.relative_to(root).as_posix()
 except Exception as e:raise ValueError("ROOT_REVIEW_OUTSIDE_CAPTURE") from e
 if control_part is not None:
  if shard_index is not None:raise ValueError("CONTROL_SHARD_INDEX_MUST_BE_NULL")
  context=shard_manifest.selected_control_shard(root,manifest_path,control_part)
  expected_review_rel=shard_manifest.CONTROL_PARTS[control_part]["root_review_path"]
 else:
  if shard_index is None:raise ValueError("SOURCE_BUILD_SHARD_INDEX_REQUIRED")
  context=shard_manifest.selected_global_shard(root,manifest_path,shard_index)
  if not 0<=shard_index<36:raise ValueError("SOURCE_BUILD_SHARD_INDEX_RANGE")
  expected_review_rel=f"evidence/qualification/selected-shard-archive-v2/reviews/source-build-shards/shard-{shard_index:03d}/root-review.json"
 if review_rel!=expected_review_rel:raise ValueError("ROOT_REVIEW_PATH_PIN")
 review_path,_=shard_manifest._lstat_path(root,review_rel,expect_file=True)
 review=read_json(review_path)
 bucket=review.get("destination_bucket");key=review.get("destination_key")
 if bucket!=BUCKET or not isinstance(key,str) or not key.startswith(PREFIX+"/v2/"):
  raise ValueError("DESTINATION_NOT_APPROVED_NAMESPACE")
 key_parts=key.split("/")
 if any(x in ("",".","..") or x.casefold() in {"reserve","sealed-reserve"} for x in key_parts):
  raise ValueError("DESTINATION_KEY_PATH")
 expected=shard_manifest.review_payload(context,writer_sha256=WRITER_SHA256,
  validator_sha256=VALIDATOR_SHA256,core_sha256=CORE_SHA256,
  base_core_sha256=BASE_CORE_SHA256,campaign_lock_sha256=CAMPAIGN_LOCK_SHA256,
  destination_bucket=BUCKET,destination_key=key)
 shard_manifest.validate_review(review,expected)
 if control_part is not None:
  part=context["control_index"]["parts"]
  match=[x for x in part if x.get("part_id")==context["shard_id"]]
  if len(match)!=1 or (match[0].get("destination_bucket"),match[0].get("destination_key"))!=(bucket,key):
   raise ValueError("CONTROL_INDEX_DESTINATION_BINDING")
 rows=context["rows"]
 if not rows or len(rows)>archive_core.MAX_FILES:raise ValueError("SELECTED_ROW_COUNT")
 source_bytes=sum(r["bytes"] for r in rows)
 if source_bytes>archive_core.MAX_RAW_SHARD_BYTES:raise ValueError("RAW_SHARD_BYTE_CAP")
 return {"context":context,"review":review,"source":context["source"],
  "rows":rows,"source_identity":context["source_identity"],
  "destination_bucket":BUCKET,"destination_key":key,
  "manifest_file_sha256":context["authority"]["manifest_file_sha256"],
  "manifest_sha256":context["authority"]["manifest_sha256"],
  "review_file_sha256":sha(review_path),"writer_sha256":WRITER_SHA256,
  "validator_sha256":VALIDATOR_SHA256,"core_sha256":CORE_SHA256,
  "base_core_sha256":BASE_CORE_SHA256}

def require_headroom(root=ROOT):
 free=shutil.disk_usage(root).free
 if free<=FLOOR+HEADROOM:raise ValueError("HARD_FREE_FLOOR_OR_ARCHIVE_HEADROOM")
 return free
def require_no_selected_users(source,rows):
 paths=[str(Path(source)/r["path"]) for r in rows]
 result=subprocess.run(["/usr/sbin/lsof","-nP","-t",*paths],
  capture_output=True,text=True,timeout=30)
 if result.returncode!=1 or result.stdout.strip() or result.stderr.strip():
  raise ValueError("SELECTED_SOURCE_FILES_IN_USE_OR_LSOF_FAILED")

def caller_identity(session):
 ident=session.client("sts",config=Config(connect_timeout=10,read_timeout=30,
  retries={"total_max_attempts":1})).get_caller_identity()
 if ident.get("Account")!=ACCOUNT or not ident.get("Arn","").endswith(":user/harsh"):
  raise ValueError("AWS_IDENTITY")
 return {"account":ACCOUNT,"arn_suffix":"user/harsh"}

def archive_reviewed_shard(*,s3,manifest_path,review_path,shard_index,root=ROOT,
  control_part=None,run_dir=None,headroom=require_headroom,check_open_files=True):
 approved=validate_reviewed_inputs(manifest_path,review_path,shard_index,root,control_part)
 if check_open_files:require_no_selected_users(approved["source"],approved["rows"])
 free_before=headroom(root)
 ctx=approved["context"];shard=ctx["shard"]
 if run_dir is None:run_dir=HERE/"runs"/ctx["shard_id"]/uuid.uuid4().hex
 run_dir=Path(run_dir);run_dir.mkdir(parents=True,mode=0o700,exist_ok=False)
 proof_metadata={"namespace":PACKAGE,"shard_id":ctx["shard_id"],
  "shard_index":ctx["shard_index"],"global_manifest_path":ctx["authority"]["global_manifest_path"],
  "global_manifest_sha256":ctx["authority"]["global_manifest_sha256"],
  "global_manifest_file_sha256":ctx["authority"]["global_manifest_file_sha256"],
  "global_manifest_canonical_sha256":ctx["authority"]["global_manifest_canonical_sha256"],
  "manifest_file_sha256":ctx["authority"]["manifest_file_sha256"],
  "manifest_sha256":ctx["authority"]["manifest_sha256"],
  "shard_manifest_sha256":shard["shard_manifest_sha256"],
  "shard_manifest_bytes":shard["shard_manifest_bytes"],
  "rows_sha256":ctx["rows_sha256"],"file_count":ctx["file_count"],
  "source_bytes":ctx["source_bytes"],"source_root":ctx["authority"]["source_root"],
  "selected_manifest_path":ctx["authority"]["manifest_path"],
  "selected_manifest_file_sha256":ctx["authority"]["manifest_file_sha256"],
  "selected_manifest_sha256":ctx["authority"]["manifest_sha256"],
  "source_identity_sha256":ctx["authority"]["source_identity_sha256"],
  "source_freeze_sha256":ctx["authority"]["source_freeze_sha256"],
  "build_manifest_sha256":ctx["authority"]["build_manifest_sha256"],
  "artifacts_sha256":ctx["authority"]["artifacts_sha256"],
  "artifacts_count":ctx["authority"]["artifacts_count"],
  "source_mappings_sha256":ctx["authority"]["source_mappings_sha256"],
  "source_mapping_count":ctx["authority"]["source_mapping_count"],
  "writer_sha256":approved["writer_sha256"],"validator_sha256":approved["validator_sha256"],
  "archive_core_sha256":approved["core_sha256"],
  "base_archive_core_sha256":approved["base_core_sha256"],
  "campaign_lock_sha256":CAMPAIGN_LOCK_SHA256,
  "destination_bucket":approved["destination_bucket"],"destination_key":approved["destination_key"],
  "device_transition_receipt_path":ctx["authority"]["device_transition"]["path"],
  "device_transition_receipt_sha256":ctx["authority"]["device_transition"]["sha256"],
  "root_rederivation_review_sha256":ctx["authority"]["device_transition"]["root_rederivation_review_sha256"],
  "device_transition_review_path":ctx["authority"]["device_transition"]["device_transition_review_path"],
  "device_transition_review_sha256":ctx["authority"]["device_transition"]["device_transition_review_sha256"],
  "control_index_path":ctx["authority"].get("control_index_path"),
  "control_index_sha256":ctx["authority"].get("control_index_sha256"),
  "control_part_id":ctx["authority"].get("control_part_id"),
  "control_review_index_path":ctx["authority"].get("control_review_index_path")}
 result=archive_core.archive_output(s3=s3,source=approved["source"],rows=approved["rows"],
  source_identity=approved["source_identity"],bucket=approved["destination_bucket"],
  key=approved["destination_key"],expected_owner=ACCOUNT,run_dir=run_dir,
  manifest_sha256=approved["manifest_sha256"],manifest_file_sha256=approved["manifest_file_sha256"],
  root_review_sha256=approved["review_file_sha256"],scenario_id=ctx["shard_id"],
  run_id=(f"control-shard-{ctx['shard_id']}" if control_part is not None else f"source-build-shard-{ctx['shard_index']:03d}"),selected_scope="root-reviewed-shard-rows",
  selected_count=ctx["file_count"],selected_bytes=ctx["source_bytes"],
  identity={"account":ACCOUNT,"arn_suffix":"user/harsh"},
  max_bytes=archive_core.MAX_ARCHIVE_BYTES,headroom=lambda:headroom(root),
  proof_metadata=proof_metadata)
 proof_path=run_dir/"remote-proof.json"
 result.update({"manifest_path":str(manifest_path),"review_path":str(review_path),
  "selected_shard":proof_metadata,"qualification_status":"SOURCE_BUILD_ARCHIVE_ONLY",
  "source_retained":True,"local_offload":False,"reclaim_authorized":False,
  "free_before":free_before,"remote_proof_path":str(proof_path),
  "remote_proof_sha256":sha(proof_path)})
 archive_core.write_receipt(run_dir,"preservation-result.json",result)
 return result

def main():
 parser=argparse.ArgumentParser()
 group=parser.add_mutually_exclusive_group(required=True)
 group.add_argument("--manifest",type=Path)
 group.add_argument("--control-part",choices=("a","b"))
 parser.add_argument("--review",required=True,type=Path)
 parser.add_argument("--shard-index",type=int)
 parser.add_argument("--execute-reviewed",action="store_true")
 args=parser.parse_args()
 if not args.execute_reviewed:parser.error("requires --execute-reviewed")
 actions_path=ROOT/"python/actions.py"
 if actions_path.is_symlink() or not actions_path.is_file() or sha(actions_path)!=CAMPAIGN_LOCK_SHA256:
  raise RuntimeError("PINNED_CAMPAIGN_LOCK_SOURCE_CHANGED")
 actions=load_exact_module("_selected_shard_campaign_actions",actions_path)
 # Complete local review/source validation before any AWS identity request.
 control_part=args.control_part
 manifest_path=(ROOT/shard_manifest.CONTROL_PARTS[control_part]["manifest_path"] if control_part is not None else args.manifest)
 approved=validate_reviewed_inputs(manifest_path,args.review,args.shard_index,ROOT,control_part)
 require_no_selected_users(approved["source"],approved["rows"])
 require_headroom(ROOT)
 with actions.campaign_lock(ROOT):
  session=boto3.Session(profile_name=PROFILE,region_name=REGION)
  identity=caller_identity(session)
  if identity!={"account":ACCOUNT,"arn_suffix":"user/harsh"}:raise ValueError("AWS_IDENTITY")
  s3=session.client("s3",config=Config(connect_timeout=10,read_timeout=90,
   retries={"total_max_attempts":1}))
  run_dir=HERE/"runs"/approved["context"]["shard_id"]/uuid.uuid4().hex
  result=archive_reviewed_shard(s3=s3,manifest_path=manifest_path,review_path=args.review,
   shard_index=args.shard_index,control_part=control_part,root=ROOT,run_dir=run_dir,headroom=require_headroom,
   check_open_files=False)
  print(json.dumps({"status":result["status"],"shard_id":result["scenario_id"],
   "shard_index":args.shard_index,"bucket":result["bucket"],"key":result["key"],
   "archive_bytes":result["bytes"],"archive_sha256":result["sha256"],
   "member_count":result["member_count"],"source_retained":True,
   "local_offload":False,"reclaim_authorized":False},sort_keys=True))
if __name__=="__main__":main()
