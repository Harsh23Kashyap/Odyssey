#!/usr/bin/env python3
"""Inactive candidate: preserve all eight failed pressure-matrix GitHub ZIPs to exact S3 keys."""
import argparse, hashlib, importlib.util, json, os, platform, shutil, sys, time
from pathlib import Path

HERE=Path(__file__).resolve().parent
BASE=HERE.parents[2]
REPO="Harsh23Kashyap/Odyssey"
RUN_ID=42098828063
HEAD_SHA="bb1fcc14037a81c059129bb47a1f5edcf5853730"
BUCKET="harsh-lambda-full-v1-356764711652"
OWNER="356764711652"
KEY_PREFIX="campaigns/lambda-granular-v3-capture-r10/qualification/current-native-pressure-results/run-42098828063"
MAX_ZIP=256*1024**2
MAX_TOTAL=673506665
MAX_SELECTED_PER_ARTIFACT=2*1024**2
MAX_SELECTED_TOTAL=16*1024**2
OVERALL_SECONDS=1500
DOWNLOADER=BASE/"toolchain-hosted-archive-audit-v1/hosted_audit.py"
DOWNLOADER_SHA="0ef18331a62bb97824d5e89c643ff927b7187e13539f5e6cdfef48d9d16828d7"
TRANSPORT=BASE/"toolchain-hosted-archive-audit-v1/preserve_verified_zip.py"
TRANSPORT_SHA="391197d9e8472469cc1ca7b4182a4602c0cfd5707c659468558725b6c6acdc34"
ZIP_INSPECTOR=BASE/"current-bootstrap-raw-retention-v1/retain_current_bootstrap_zip.py"
ZIP_INSPECTOR_SHA="34c031e7f321c6785f140e67fdf2d68ea1a4f11f2e5a99ed749971d2bd0e8019"
PINS=HERE/"artifact-pins-v2.json"

class Refusal(Exception): pass

def sha_file(path,cap=MAX_ZIP):
 h=hashlib.sha256();n=0
 with Path(path).open("rb") as f:
  for block in iter(lambda:f.read(1024*1024),b""):
   n+=len(block)
   if n>cap:raise Refusal("ZIP_SIZE_CAP")
   h.update(block)
 return h.hexdigest(),n

def import_pinned(name,path,digest):
 if sha_file(path,32*1024*1024)[0]!=digest:raise Refusal("PINNED_HELPER_SHA_MISMATCH")
 spec=importlib.util.spec_from_file_location(name,path)
 if spec is None or spec.loader is None:raise Refusal("PINNED_HELPER_IMPORT_FAILED")
 mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod);return mod

def expected_key(artifact_id):return KEY_PREFIX+"/artifact-"+str(artifact_id)+".zip"

def read_secret_map(name,ids):
 raw=os.environ.get(name)
 if not raw:raise Refusal("URL_MAP_SECRET_MISSING")
 try:obj=json.loads(raw)
 except Exception:raise Refusal("URL_MAP_SECRET_INVALID") from None
 if not isinstance(obj,dict) or set(obj)!={str(i) for i in ids} or not all(isinstance(v,str) and v for v in obj.values()):
  raise Refusal("URL_MAP_SECRET_KEYS")
 return obj

def validate_pinned_api_snapshots(pins_path,pins):
 for field,cap in (("run_response",1024*1024),("artifacts_response",1024*1024)):
  ref=pins.get(field)
  if not isinstance(ref,dict) or not isinstance(ref.get("path"),str):raise Refusal("PINNED_API_RESPONSE_REF")
  rel=Path(ref["path"])
  if rel.is_absolute() or ".." in rel.parts:raise Refusal("PINNED_API_RESPONSE_PATH")
  p=pins_path.parent/rel
  if p.is_symlink() or not p.is_file() or p.stat().st_size>cap:raise Refusal("PINNED_API_RESPONSE_SIZE")
  raw=p.read_bytes()
  if len(raw)!=ref.get("bytes") or hashlib.sha256(raw).hexdigest()!=ref.get("sha256"):raise Refusal("PINNED_API_RESPONSE_SHA")
  try:doc=json.loads(raw)
  except Exception:raise Refusal("PINNED_API_RESPONSE_JSON") from None
  if field=="run_response":
   r=pins.get("run",{})
   if doc.get("id")!=r.get("id") or doc.get("head_sha")!=r.get("head_sha") or doc.get("status")!="completed" or doc.get("conclusion")!="failure":
    raise Refusal("PINNED_RUN_RESPONSE_BINDING")
  else:validate_artifacts(doc,pins)

def validate_run(run,pins):
 r=pins["run"]
 if run.get("id")!=RUN_ID or run.get("status")!="completed" or run.get("conclusion")!="failure" or run.get("head_sha")!=HEAD_SHA:
  raise Refusal("GITHUB_RUN_BINDING")
 if any(run.get(k)!=r.get(k) for k in ("id","head_sha","run_number","run_attempt","status","conclusion")):
  raise Refusal("GITHUB_RUN_METADATA_DRIFT")

def validate_one_artifact(a,p):
 if a.get("id")!=p.get("id") or a.get("name")!=p.get("name") or a.get("size_in_bytes")!=p.get("size_in_bytes") or a.get("digest")!=p.get("digest"):
  raise Refusal("GITHUB_ARTIFACT_IDENTITY")
 if a.get("expired") is not False or a.get("workflow_run",{}).get("id")!=RUN_ID:raise Refusal("GITHUB_ARTIFACT_EXPIRED_OR_RUN")

def validate_artifacts(artdoc,pins):
 rows=artdoc.get("artifacts")
 expected={int(x["id"]):x for x in pins["artifacts"]}
 if not isinstance(rows,list) or len(rows)!=8 or len(expected)!=8:raise Refusal("GITHUB_ARTIFACT_COUNT")
 observed={}
 for a in rows:
  aid=a.get("id");p=expected.get(aid)
  if p is None or aid in observed:raise Refusal("GITHUB_ARTIFACT_ID_SET")
  validate_one_artifact(a,p)
  observed[aid]=a
 if set(observed)!=set(expected):raise Refusal("GITHUB_ARTIFACT_SET_DRIFT")
 return [expected[i] for i in sorted(expected)]

def validate_review(raw,expected_sha,pins_sha,runner_sha):
 if len(raw)>65536 or hashlib.sha256(raw).hexdigest()!=expected_sha:raise Refusal("ROOT_REVIEW_SHA")
 try:r=json.loads(raw)
 except Exception:raise Refusal("ROOT_REVIEW_JSON") from None
 expected={"schema":"current-native-pressure-raw-retention-review-v2","status":"ROOT_APPROVED_CURRENT_PRESSURE_RAW_RETENTION_V2",
  "run_id":RUN_ID,"head_sha":HEAD_SHA,"artifact_pins_sha256":pins_sha,"runner_sha256":runner_sha,
  "bucket":BUCKET,"key_prefix":KEY_PREFIX,"campaign_admission":False,"lambda_invoked":False}
 if any(r.get(k)!=v for k,v in expected.items()):raise Refusal("ROOT_REVIEW_BINDING")
 return r

def verify_pre_preserved(review,pins,output):
 rows=review.get("pre_preserved_artifacts",[])
 if not isinstance(rows,list):raise Refusal("PREEXISTING_PROOF_LIST")
 expected={int(x["id"]):x for x in pins["artifacts"]}
 seen={}
 for row in rows:
  if not isinstance(row,dict):raise Refusal("PREEXISTING_PROOF_ROW")
  aid=row.get("artifact_id")
  if aid not in expected or aid in seen:raise Refusal("PREEXISTING_PROOF_ID")
  artifact=expected[aid];key=expected_key(aid);digest=artifact["digest"].removeprefix("sha256:");nbytes=artifact["size_in_bytes"]
  if row.get("status")!="PRESERVED_FULL_GET_VERIFIED" or row.get("s3_key")!=key or row.get("artifact_sha256")!=digest or row.get("artifact_bytes")!=nbytes:
   raise Refusal("PREEXISTING_PROOF_PIN_BINDING")
  rel=Path(row.get("proof_path",""))
  if not str(rel) or rel.is_absolute() or ".." in rel.parts:raise Refusal("PREEXISTING_PROOF_PATH")
  proof_path=Path.cwd()/rel
  if proof_path.is_symlink() or not proof_path.is_file() or proof_path.stat().st_size>256*1024:raise Refusal("PREEXISTING_PROOF_SIZE")
  proof_raw=proof_path.read_bytes()
  if hashlib.sha256(proof_raw).hexdigest()!=row.get("proof_sha256"):raise Refusal("PREEXISTING_PROOF_SHA")
  try:proof=json.loads(proof_raw)
  except Exception:raise Refusal("PREEXISTING_PROOF_JSON") from None
  full=proof.get("full_get")
  if (proof.get("status")!="PRESERVED_FULL_GET_VERIFIED" or proof.get("artifact_id")!=aid or proof.get("artifact_bytes")!=nbytes
      or proof.get("artifact_sha256")!=digest or proof.get("bucket")!=BUCKET or proof.get("s3_key",proof.get("key"))!=key
      or not isinstance(full,dict) or full.get("bytes")!=nbytes or full.get("sha256")!=digest):
   raise Refusal("PREEXISTING_FULL_GET_IDENTITY")
  original_rel=Path(proof.get("original_proof_path",""))
  if not str(original_rel) or original_rel.is_absolute() or ".." in original_rel.parts:raise Refusal("ORIGINAL_PROOF_PATH")
  original_path=Path.cwd()/original_rel
  if original_path.is_symlink() or not original_path.is_file() or original_path.stat().st_size>256*1024:raise Refusal("ORIGINAL_PROOF_SIZE")
  original_raw=original_path.read_bytes()
  if hashlib.sha256(original_raw).hexdigest()!=proof.get("original_proof_sha256"):raise Refusal("ORIGINAL_PROOF_SHA")
  dest=output/("artifact-"+str(aid));dest.mkdir()
  shutil.copyfile(proof_path,dest/"root-full-get-proof.json")
  shutil.copyfile(original_path,dest/"s3-full-readback-proof.json")
  seen[aid]={"artifact_id":aid,"s3_key":key,"artifact_sha256":digest,"artifact_bytes":nbytes,
             "proof_path":str((dest/"root-full-get-proof.json").relative_to(output)),"proof_sha256":hashlib.sha256((dest/"root-full-get-proof.json").read_bytes()).hexdigest()}
 return seen

def execute(args):
 if sys.platform!="linux" or platform.machine() not in ("x86_64","amd64") or os.environ.get("GITHUB_ACTIONS")!="true":
  raise Refusal("HOSTED_LINUX_X86_ONLY")
 if args.temp.exists() or args.output.exists():raise Refusal("OUTPUT_ALREADY_EXISTS")
 pins_path=PINS
 pins_raw=pins_path.read_bytes()
 if len(pins_raw)>1024*1024:raise Refusal("PINS_SIZE_CAP")
 pins=json.loads(pins_raw);pins_sha=hashlib.sha256(pins_raw).hexdigest()
 validate_pinned_api_snapshots(pins_path,pins)
 if pins.get("status")!="TERMINAL_FAILED_ARTIFACTS_PINNED" or pins.get("run",{}).get("id")!=RUN_ID or pins.get("run",{}).get("conclusion")!="failure" or pins.get("artifact_count")!=8:
  raise Refusal("PINS_INVALID")
 artifacts=validate_artifacts({"artifacts":pins["artifacts"]},pins)
 ids=[int(a["id"]) for a in artifacts]
 if sum(a["size_in_bytes"] for a in artifacts)>MAX_TOTAL or any(not 0<int(a["size_in_bytes"])<=MAX_ZIP for a in artifacts):
  raise Refusal("TOTAL_OR_MEMBER_SIZE_CAP")
 runner_sha=sha_file(__file__,2*1024*1024)[0]
 review_raw=args.review.read_bytes()
 review=validate_review(review_raw,args.review_sha256,pins_sha,runner_sha)
 if review.get("pre_preserved_artifacts",[]):raise Refusal("V2_HAS_NO_PREEXISTING_SKIP")
 deadline=time.monotonic()+OVERALL_SECONDS
 args.temp.mkdir(parents=True);args.output.mkdir(parents=True)
 pre_preserved=verify_pre_preserved(review,pins,args.output)
 transfer_ids=[i for i in ids if i not in pre_preserved]
 # Secret map may include a root-prepreserved ID for setup simplicity; that URL is never read or sent.
 put_urls=read_secret_map("CURRENT_PRESSURE_RAW_V2_PUT_URLS_JSON",ids)
 get_urls=read_secret_map("CURRENT_PRESSURE_RAW_V2_GET_URLS_JSON",ids)
 downloader=import_pinned("bounded_pressure_gh",DOWNLOADER,DOWNLOADER_SHA)
 transport=import_pinned("bounded_pressure_s3_transport",TRANSPORT,TRANSPORT_SHA)
 inspector=import_pinned("bounded_pressure_zip_inspector",ZIP_INSPECTOR,ZIP_INSPECTOR_SHA)
 run_path=args.temp/"run.json"; list_path=args.temp/"artifacts.json"
 downloader.bounded_gh(["repos/"+REPO+"/actions/runs/"+str(RUN_ID)],run_path,1024*1024,30,deadline)
 downloader.bounded_gh(["repos/"+REPO+"/actions/runs/"+str(RUN_ID)+"/artifacts?per_page=100"],list_path,1024*1024,30,deadline)
 run=json.loads(run_path.read_bytes());artdoc=json.loads(list_path.read_bytes())
 validate_run(run,pins)
 artifacts=validate_artifacts(artdoc,pins)
 result_rows=[];selected_total=0
 for a in artifacts:
  aid=int(a["id"])
  if aid in pre_preserved:
   result_rows.append({"artifact_id":aid,"status":"ROOT_PROOF_FULL_GET_VERIFIED","proof_path":pre_preserved[aid]["proof_path"],"proof_sha256":pre_preserved[aid]["proof_sha256"],"s3_key":pre_preserved[aid]["s3_key"],"artifact_sha256":pre_preserved[aid]["artifact_sha256"],"artifact_bytes":pre_preserved[aid]["artifact_bytes"]})
   continue
  if time.monotonic()>=deadline:raise Refusal("OVERALL_DEADLINE")
  digest=a["digest"].removeprefix("sha256:");nbytes=a["size_in_bytes"];key=expected_key(aid)
  pertemp=args.temp/("artifact-"+str(aid));perout=args.output/("artifact-"+str(aid))
  pertemp.mkdir();perout.mkdir()
  one_meta=pertemp/"github-artifact.json"
  downloader.bounded_gh(["repos/"+REPO+"/actions/artifacts/"+str(aid)],one_meta,1024*1024,30,deadline)
  art=json.loads(one_meta.read_bytes())
  validate_one_artifact(art,a)
  zip_path=pertemp/"artifact.zip"
  downloader.bounded_gh(["repos/"+REPO+"/actions/artifacts/"+str(aid)+"/zip"],zip_path,nbytes,300,deadline)
  actual_sha,actual_bytes=sha_file(zip_path)
  if (actual_sha,actual_bytes)!=(digest,nbytes):raise Refusal("DOWNLOADED_ZIP_IDENTITY")
  transport.EXPECTED_BYTES=nbytes;transport.EXPECTED_SHA256=digest
  transport.EXPECTED_BUCKET_OWNER=OWNER;transport.EXPECTED_S3_HOST=BUCKET+".s3.us-west-1.amazonaws.com";transport.EXPECTED_S3_PATH="/"+key
  receipt=perout/"s3-retention.json"
  state={"schema":"current-native-pressure-raw-retention-receipt-v2","status":"PUT_STARTED","run_id":RUN_ID,
   "head_sha":HEAD_SHA,"artifact_id":aid,"artifact_name":a["name"],"artifact_sha256":digest,"artifact_bytes":nbytes,
   "bucket":BUCKET,"key":key,"campaign_admission":False,"lambda_invoked":False,"urls_or_tokens_persisted":False}
  transport.write_receipt(receipt,state)
  try:
   put=transport.put_archive(zip_path,put_urls[str(aid)],deadline)
   state.update(status="PUT_ACKNOWLEDGED",put=put);transport.write_receipt(receipt,state,replace=True)
   get=transport.verify_get(get_urls[str(aid)],put,deadline)
   state.update(status="PRESERVED_FULL_GET_VERIFIED",get=get);transport.write_receipt(receipt,state,replace=True)
  except transport.PreserveError as exc:
   state.update(status="PUT_OR_GET_FAILED_RECONCILE_ONLY",error_code=exc.code)
   transport.write_receipt(receipt,state,replace=True)
   result_rows.append({"artifact_id":aid,"status":state["status"],"receipt_path":str(receipt.relative_to(args.output))})
   continue
  # Full raw ZIP has already passed conditional PUT and independent full GET before inspection.
  try:
   inspected=inspector.inspect_zip(zip_path,perout,deadline)
   saved=[m for m in inspected["members"] if m.get("selection")=="SAVED"]
   selected_total+=inspected["selected_bytes"]
   if selected_total>MAX_SELECTED_TOTAL:raise Refusal("TOTAL_SELECTED_METADATA_CAP")
   summary={k:inspected[k] for k in ("member_count","selected_bytes","expanded_bytes")}
   summary["selected_members"]=saved
   metadata={"schema":"current-native-pressure-raw-retention-metadata-v2","status":"RAW_ZIP_PRESERVED_AND_FULL_GET_VERIFIED",
    "run_id":RUN_ID,"head_sha":HEAD_SHA,"artifact_id":aid,"artifact_name":a["name"],"artifact_sha256":digest,"artifact_bytes":nbytes,
    "s3_bucket":BUCKET,"s3_key":key,"s3_etag":get.get("etag"),"s3_version_id":get.get("version_id"),"archive_inspection":summary,
    "campaign_admission":False,"lambda_invoked":False}
   data=(json.dumps(metadata,sort_keys=True,indent=2)+"\n").encode()
   if len(data)>512*1024:raise Refusal("METADATA_OUTPUT_CAP")
   (perout/"metadata.json").write_bytes(data)
   result_rows.append({"artifact_id":aid,"status":"PRESERVED_FULL_GET_VERIFIED","receipt_path":str(receipt.relative_to(args.output)),"metadata_path":str((perout/"metadata.json").relative_to(args.output))})
  except Exception as exc:
   # Raw object remains preserved even if optional bounded inspection is unavailable.
   code=exc.code if hasattr(exc,"code") else (str(exc) if isinstance(exc,Refusal) else type(exc).__name__)
   state.update(inspection_status="FAILED",inspection_error_code=code)
   transport.write_receipt(receipt,state,replace=True)
   result_rows.append({"artifact_id":aid,"status":"PRESERVED_FULL_GET_VERIFIED_INSPECTION_FAILED","receipt_path":str(receipt.relative_to(args.output)),"error_code":code})
  finally:
   try:zip_path.unlink()
   except FileNotFoundError:pass
 final={"schema":"current-native-pressure-raw-retention-result-v2",
  "status":"ALL_EIGHT_PRESERVED_FULL_GET_VERIFIED" if len(result_rows)==8 and all(x["status"] in ("PRESERVED_FULL_GET_VERIFIED","ROOT_PROOF_FULL_GET_VERIFIED") for x in result_rows) else "PARTIAL_OR_INSPECTION_RECONCILIATION_REQUIRED",
  "run_id":RUN_ID,"head_sha":HEAD_SHA,"artifact_count":len(result_rows),"artifacts":result_rows,
  "selected_bytes_total":selected_total,"campaign_admission":False,"lambda_invoked":False}
 raw=(json.dumps(final,sort_keys=True,indent=2)+"\n").encode()
 if len(raw)>256*1024:raise Refusal("FINAL_RECEIPT_CAP")
 (args.output/"retention-result.json").write_bytes(raw)
 print(final["status"])

def main():
 ap=argparse.ArgumentParser()
 ap.add_argument("--review",type=Path,required=True)
 ap.add_argument("--review-sha256",required=True)
 ap.add_argument("--temp",type=Path,required=True)
 ap.add_argument("--output",type=Path,required=True)
 args=ap.parse_args()
 try:execute(args)
 except Exception as exc:
  code=exc.code if hasattr(exc,"code") else (str(exc) if isinstance(exc,Refusal) else type(exc).__name__)
  print("pressure_raw_retention:"+code,file=sys.stderr);return 2
 return 0
if __name__=="__main__":raise SystemExit(main())
