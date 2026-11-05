#!/usr/bin/env python3
"""Single-attempt conditional upload and complete GET verification for approved supplement v2."""
import base64,datetime,hashlib,json,os,time
from pathlib import Path
import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

HERE=Path(__file__).resolve().parent
ROOT=Path.cwd().resolve()
BUCKET="harsh-lambda-full-v1-356764711652"; OWNER="356764711652"; ACCOUNT="356764711652"
ARN="arn:aws:iam::356764711652:user/harsh"; REGION="us-west-1"
CANDIDATE_SHA="54d22f729c00594b08b956d4d877e61ef49f65678bf9c38cccebf9d9a11f458a"
MANIFEST=HERE/"test-supplement-manifest.json"; MANIFEST_SHA="047f22d0cde7054073f1075a1a74ee35fe78762e1f688f46f539df25c9bcc111"
ARCHIVE=HERE/"native-test-supplement.tar.gz"; ARCHIVE_SHA="be68b6964bca9711ff8a988aad1220dd8c7acf3a57ac2dec55792d8f289701e8"
REVIEW=HERE/"root-test-supplement-review-v2.json"; REVIEW_SHA="0d740b4c49ddc3216061802d6837895a0344691b2c35bb3c862cace9f7629e3f"
REBIND=HERE/"local-rebind-proof-v2.json"; REBIND_SHA="da4fa2537c3c0d298037f9c06353a4ecf1dbeccda0cd7f14af5225211fbbce31"
INTENT=HERE/"upload-intent-v2.json"; EVENTS=HERE/"upload-events-v2.jsonl"; PROOF=HERE/"remote-proof-v2.json"
KEYBASE="campaigns/lambda-granular-v3-capture-r10/qualification/hosted-native-build-v1/native-test-supplement-v2/"+CANDIDATE_SHA
EXPECTED_MEMBERS=[
 {"path":"tests/execute_result_allocator_ownership.rs","bytes":6950,"mode":420,"sha256":"7c447b36f5c5f87b4a0552084084ecf50612b08ba1dccab63d91b56a7efd5137"},
 {"path":"tests/rust_instrumentation_fixture.rs","bytes":35983,"mode":420,"sha256":"797b5986d29b1b2d58f56e2a198d9cecd5c0f05ca11842a0d6216feafe948a2c"},
 {"path":"python/trace_reader.py","bytes":13395,"mode":420,"sha256":"8f2bef1fd2d20572a6d5d3e1ece985d55d09e364bad3fc0df4ecf9488e2d3501"}]
def digest(raw): return hashlib.sha256(raw).hexdigest()
def verified(path,expected,size=None):
 st=path.lstat()
 if not path.is_file() or path.is_symlink(): raise RuntimeError("LOCAL_TYPE:"+path.name)
 raw=path.read_bytes()
 if size is not None and len(raw)!=size: raise RuntimeError("LOCAL_SIZE:"+path.name)
 if digest(raw)!=expected: raise RuntimeError("LOCAL_SHA:"+path.name)
 return raw
def durable_new(path,raw):
 fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
 with os.fdopen(fd,"wb") as f: f.write(raw); f.flush(); os.fsync(f.fileno())
 fd=os.open(path.parent,os.O_RDONLY)
 try: os.fsync(fd)
 finally: os.close(fd)
def event(row):
 fd=os.open(EVENTS,os.O_WRONLY|os.O_CREAT|os.O_APPEND,0o600)
 with os.fdopen(fd,"ab") as f:
  f.write((json.dumps(row,sort_keys=True,separators=(",",":"))+"\n").encode()); f.flush(); os.fsync(f.fileno())
def main():
 for p in (INTENT,EVENTS,PROOF):
  if p.exists() or p.is_symlink(): raise RuntimeError("PRIOR_UPLOAD_STATE_RECONCILE_ONLY:"+p.name)
 archive=verified(ARCHIVE,ARCHIVE_SHA,14847)
 manifest_raw=verified(MANIFEST,MANIFEST_SHA,941)
 rebind_raw=verified(REBIND,REBIND_SHA)
 review_raw=verified(REVIEW,REVIEW_SHA)
 manifest=json.loads(manifest_raw); rebind=json.loads(rebind_raw); review=json.loads(review_raw)
 if rebind.get("status")!="FULL_LOCAL_ARCHIVE_AND_ORIGINAL_THREE_FILES_VERIFIED" or rebind.get("root_review_pending") is not False or rebind.get("members")!=EXPECTED_MEMBERS: raise RuntimeError("LOCAL_REBIND_PROOF")
 if (manifest.get("status"),manifest.get("candidate_manifest_sha256"),manifest.get("members"),manifest.get("source_bytes"))!=("ROOT_APPROVED_HOSTED_NATIVE_TEST_SOURCE",CANDIDATE_SHA,EXPECTED_MEMBERS,56328): raise RuntimeError("MANIFEST_AUTHORITY")
 if (review.get("schema"),review.get("status"),review.get("supplement_sha256"),review.get("candidate_manifest_sha256"),review.get("members"),review.get("member_count"),review.get("source_bytes"),review.get("campaign_admission"))!=("hosted-native-test-source-supplement-review-v1","ROOT_APPROVED_HOSTED_NATIVE_TEST_SOURCE",MANIFEST_SHA,CANDIDATE_SHA,EXPECTED_MEMBERS,3,56328,False): raise RuntimeError("REVIEW_AUTHORITY")
 items=[
  ("native-test-supplement.tar.gz",ARCHIVE,ARCHIVE_SHA,len(archive),archive,"application/gzip"),
  ("test-supplement-manifest.json",MANIFEST,MANIFEST_SHA,len(manifest_raw),manifest_raw,"application/json"),
  ("root-test-supplement-review-v2.json",REVIEW,REVIEW_SHA,len(review_raw),review_raw,"application/json")]
 session=boto3.Session(profile_name="edinburgh-shyam",region_name=REGION)
 config=Config(connect_timeout=10,read_timeout=60,retries={"total_max_attempts":1,"mode":"standard"},max_pool_connections=1)
 caller=session.client("sts",config=config).get_caller_identity()
 if (caller.get("Account"),caller.get("Arn"))!=(ACCOUNT,ARN): raise RuntimeError("CALLER_IDENTITY")
 s3=session.client("s3",config=config); objs=[]
 for name,path,sha,n,raw,ctype in items:
  key=f"{KEYBASE}/{sha}/{name}"
  obj={"name":name,"bucket":BUCKET,"key":key,"bytes":n,"sha256":sha}
  try: h=s3.head_object(Bucket=BUCKET,Key=key,ExpectedBucketOwner=OWNER)
  except ClientError as e:
   meta=e.response.get("ResponseMetadata",{}); code=e.response.get("Error",{}).get("Code")
   if meta.get("HTTPStatusCode")!=404 and code not in ("404","NoSuchKey","NotFound"): raise
   obj["preflight"]="ABSENT";obj["preflight_request_id"]=meta.get("RequestId")
  else: raise RuntimeError("FRESH_KEY_ALREADY_EXISTS:"+name)
  objs.append(obj)
 intent={"schema":"native-test-supplement-v2-upload-intent-v1","status":"PREPARED_CONDITIONAL_UPLOADS_NOT_STARTED","created_utc":datetime.datetime.now(datetime.timezone.utc).isoformat(),"account":ACCOUNT,"caller_arn":ARN,"region":REGION,"candidate_manifest_sha256":CANDIDATE_SHA,"manifest_sha256":MANIFEST_SHA,"review_sha256":REVIEW_SHA,"local_rebind_proof_sha256":REBIND_SHA,"objects":objs,"if_none_match":"*","expected_bucket_owner":OWNER,"sdk_total_attempts":1,"full_get_required":True,"native_tests_executed":False,"campaign_admission":False,"lambda_invoked":False}
 durable_new(INTENT,(json.dumps(intent,sort_keys=True,indent=2)+"\n").encode())
 event({"status":"ALL_KEYS_ABSENT_CONDITIONAL_UPLOAD_READY","caller_arn":ARN,"utc":datetime.datetime.now(datetime.timezone.utc).isoformat()})
 deadline=time.monotonic()+600
 for obj,(name,path,sha,n,raw,ctype) in zip(objs,items):
  if time.monotonic()>deadline: raise RuntimeError("TOTAL_DEADLINE")
  event({"status":"PUT_STARTED","name":name,"key":obj["key"]})
  try:
   put=s3.put_object(Bucket=BUCKET,Key=obj["key"],ExpectedBucketOwner=OWNER,Body=raw,ContentLength=n,ContentType=ctype,IfNoneMatch="*",ChecksumSHA256=base64.b64encode(bytes.fromhex(sha)).decode("ascii"),Metadata={"campaign-id":"lambda-granular-v3-capture-r10","candidate-manifest-sha256":CANDIDATE_SHA,"sha256":sha})
  except Exception as e:
   event({"status":"PUT_OUTCOME_UNKNOWN_RECONCILE_ONLY","name":name,"key":obj["key"],"error_type":type(e).__name__})
   raise RuntimeError("PUT_OUTCOME_UNKNOWN_RECONCILE_ONLY:"+name) from None
  obj.update({"etag":put.get("ETag"),"version_id":put.get("VersionId"),"put_request_id":put.get("ResponseMetadata",{}).get("RequestId"),"status":"PUT_ACKNOWLEDGED"})
  event({"status":"PUT_ACKNOWLEDGED","name":name,"key":obj["key"],"etag":obj["etag"],"version_id":obj["version_id"],"request_id":obj["put_request_id"]})
 for obj in objs:
  if time.monotonic()>deadline: raise RuntimeError("TOTAL_DEADLINE")
  head=s3.head_object(Bucket=BUCKET,Key=obj["key"],ExpectedBucketOwner=OWNER)
  if head.get("ContentLength")!=obj["bytes"] or (obj.get("etag") and head.get("ETag")!=obj["etag"]) or (obj.get("version_id") and head.get("VersionId")!=obj["version_id"]): raise RuntimeError("HEAD_IDENTITY:"+obj["name"])
  args={"Bucket":BUCKET,"Key":obj["key"],"ExpectedBucketOwner":OWNER,"IfMatch":head["ETag"]}
  if head.get("VersionId"): args["VersionId"]=head["VersionId"]
  response=s3.get_object(**args); body=response["Body"]; h=hashlib.sha256();n=0
  try:
   while True:
    if time.monotonic()>deadline: raise RuntimeError("TOTAL_DEADLINE")
    block=body.read(65536)
    if not block: break
    n+=len(block)
    if n>obj["bytes"]: raise RuntimeError("GET_OVERSIZE:"+obj["name"])
    h.update(block)
  finally: body.close()
  got=h.hexdigest()
  if (n,got,response.get("ETag"),response.get("VersionId"))!=(obj["bytes"],obj["sha256"],head.get("ETag"),head.get("VersionId")): raise RuntimeError("FULL_GET_MISMATCH:"+obj["name"])
  obj.update({"etag":response.get("ETag"),"version_id":response.get("VersionId"),"get_request_id":response.get("ResponseMetadata",{}).get("RequestId"),"checksum_sha256":head.get("ChecksumSHA256"),"status":"FULL_GET_BYTES_VERIFIED"})
  event({"status":"FULL_GET_BYTES_VERIFIED","name":obj["name"],"key":obj["key"],"bytes":n,"sha256":got,"etag":obj["etag"],"version_id":obj["version_id"],"request_id":obj["get_request_id"]})
 proof={"schema":"native-test-supplement-v2-remote-proof-v1","campaign_id":"lambda-granular-v3-capture-r10","status":"ALL_THREE_SUPPLEMENT_OBJECTS_FULL_READBACK_VERIFIED","utc":datetime.datetime.now(datetime.timezone.utc).isoformat(),"candidate_manifest_sha256":CANDIDATE_SHA,"manifest_sha256":MANIFEST_SHA,"review_path":str(REVIEW.relative_to(ROOT)),"review_sha256":REVIEW_SHA,"local_rebind_proof_path":str(REBIND.relative_to(ROOT)),"local_rebind_proof_sha256":REBIND_SHA,"objects":objs,"caller_arn":ARN,"native_tests_executed":False,"campaign_admission":False,"lambda_invoked":False}
 durable_new(PROOF,(json.dumps(proof,sort_keys=True,indent=2)+"\n").encode())
 event({"status":"REMOTE_PROOF_WRITTEN","proof_sha256":digest(PROOF.read_bytes())})
 print(json.dumps(proof,sort_keys=True))
if __name__=="__main__":main()
