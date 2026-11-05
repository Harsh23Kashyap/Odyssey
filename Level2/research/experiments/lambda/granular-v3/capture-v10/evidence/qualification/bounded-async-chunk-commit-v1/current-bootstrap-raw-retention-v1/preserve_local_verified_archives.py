"""Conditionally preserve two exact bounded local artifacts and fully read back S3."""
import base64,datetime,hashlib,json,time
from pathlib import Path
import boto3
from botocore.config import Config
from botocore.exceptions import ClientError
BASE=Path(__file__).resolve().parents[1]/"post-phase-b-admission-audit-v1/current-bootstrap-hosted-launch-v1"
ACCOUNT="356764711652";BUCKET="harsh-lambda-full-v1-356764711652"
ROWS=[(42086433347,13442692526,32439403,"ace2c6c175e455a66920687e9c492fd1d90031c3bcac24a990bc08f23dab20ed"),
(42088200661,13443632220,32600348,"9f9f24d565fc2c77c686b351bc2e3d75ae41289046e3fcb0b0d32a678f3df23e")]
def digest(path):
 h=hashlib.sha256()
 with path.open("rb") as f:
  for b in iter(lambda:f.read(1024**2),b""):h.update(b)
 return h.hexdigest()
def main():
 session=boto3.Session(profile_name="edinburgh-shyam",region_name="us-west-1")
 cfg=Config(connect_timeout=5,read_timeout=30,retries={"total_max_attempts":1},signature_version="s3v4",s3={"addressing_style":"virtual"})
 who=session.client("sts",config=cfg).get_caller_identity()
 if who.get("Account")!=ACCOUNT or who.get("Arn")!="arn:aws:iam::356764711652:user/harsh":raise ValueError("AWS_IDENTITY_MISMATCH")
 s3=session.client("s3",region_name="us-west-1",endpoint_url="https://s3.us-west-1.amazonaws.com",config=cfg)
 for run,artifact,n,expected in ROWS:
  parent=BASE/("run-"+str(run));path=parent/("artifact-"+str(artifact)+".zip")
  proof=parent/"s3-full-readback-proof-v1.json"
  if proof.exists():raise ValueError("EXISTING_PROOF_REQUIRES_RECONCILIATION")
  if path.is_symlink() or path.stat().st_size!=n or digest(path)!=expected:raise ValueError("LOCAL_ARTIFACT_IDENTITY")
  before=path.stat();key=f"campaigns/lambda-granular-v3-capture-r10/qualification/current-bootstrap-results/run-{run}/artifact-{artifact}.zip"
  put=None
  try:head=s3.head_object(Bucket=BUCKET,Key=key,ExpectedBucketOwner=ACCOUNT)
  except ClientError as error:
   if error.response.get("ResponseMetadata",{}).get("HTTPStatusCode")!=404:raise
   with path.open("rb") as body:
    put=s3.put_object(Bucket=BUCKET,Key=key,ExpectedBucketOwner=ACCOUNT,Body=body,ContentLength=n,
     IfNoneMatch="*",ContentType="application/zip",Metadata={"sha256":expected,"campaign":"lambda-granular-v3-capture-r10","artifact-id":str(artifact)},
     ChecksumSHA256=base64.b64encode(bytes.fromhex(expected)).decode())
   head=s3.head_object(Bucket=BUCKET,Key=key,ExpectedBucketOwner=ACCOUNT)
  if head.get("ContentLength")!=n or head.get("Metadata",{}).get("sha256") not in (None,expected):raise ValueError("REMOTE_HEAD_IDENTITY")
  params={"Bucket":BUCKET,"Key":key,"ExpectedBucketOwner":ACCOUNT}
  if head.get("VersionId") is not None:params["VersionId"]=head["VersionId"]
  start=time.monotonic_ns();response=s3.get_object(**params);headers=time.monotonic_ns();h=hashlib.sha256();count=0
  try:
   for b in iter(lambda:response["Body"].read(1024**2),b""):
    count+=len(b)
    if count>n:raise ValueError("REMOTE_BODY_OVER_SIZE")
    h.update(b)
  finally:response["Body"].close()
  end=time.monotonic_ns()
  if count!=n or h.hexdigest()!=expected or response.get("ETag")!=head.get("ETag"):raise ValueError("FULL_REMOTE_READBACK_FAILED")
  after=path.stat()
  if (before.st_dev,before.st_ino,before.st_size,before.st_mtime_ns)!=(after.st_dev,after.st_ino,after.st_size,after.st_mtime_ns) or digest(path)!=expected:raise ValueError("LOCAL_ARTIFACT_CHANGED")
  record={"schema":"current-bootstrap-raw-full-s3-readback-v1","status":"FULL_REMOTE_RAW_ARTIFACT_VERIFIED","utc":datetime.datetime.now(datetime.timezone.utc).isoformat(),
   "source_script_sha256":digest(Path(__file__)),"artifact_cache_proof_sha256":digest(parent/"cache-proof.json"),"run_conclusion":("failure" if run==42086433347 else "success"),"run_id":run,"artifact_id":artifact,"bucket":BUCKET,"key":key,"bytes":n,"sha256":expected,"etag":head.get("ETag"),"version_id":head.get("VersionId"),
   "put_performed":put is not None,"put_request_id":put.get("ResponseMetadata",{}).get("RequestId") if put else None,
   "get_request_id":response.get("ResponseMetadata",{}).get("RequestId"),"get_elapsed_ns":end-start,"get_headers_elapsed_ns":headers-start,"get_body_elapsed_ns":end-headers,
   "full_get":{"bytes":count,"sha256":h.hexdigest()},"source_unchanged":True,"campaign_admission":False,"lambda_invoked":False}
  proof.write_text(json.dumps(record,indent=2,sort_keys=True)+"\n")
  print(run,record["status"])
if __name__=="__main__":main()
