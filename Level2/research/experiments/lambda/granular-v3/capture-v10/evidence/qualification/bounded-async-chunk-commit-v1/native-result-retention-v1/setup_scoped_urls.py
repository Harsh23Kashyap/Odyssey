import base64,datetime,hashlib,importlib.util,json,subprocess,urllib.parse
from pathlib import Path
import boto3
from botocore.config import Config
from botocore.exceptions import ClientError
HERE=Path(__file__).resolve().parent
STATE=HERE/"scoped-url-setup-v1.json"
if STATE.exists():raise RuntimeError("PRIOR_URL_SETUP_REQUIRES_RECONCILIATION")
session=boto3.Session(profile_name="edinburgh-shyam",region_name="us-west-1")
credentials=session.get_credentials();fetcher=getattr(getattr(credentials,"_refresh_using",None),"__self__",None)
if type(credentials).__name__!="RefreshableCredentials" or type(fetcher).__name__!="LoginCredentialFetcher":raise RuntimeError("UNSUPPORTED_LOGIN_PROVIDER")
threshold=fetcher._REFRESH_THRESHOLD
try:
 fetcher._REFRESH_THRESHOLD=900
 with credentials._refresh_lock:credentials._protected_refresh(is_mandatory=True)
finally:fetcher._REFRESH_THRESHOLD=threshold
cfg=Config(connect_timeout=5,read_timeout=15,retries={"total_max_attempts":1},signature_version="s3v4",s3={"addressing_style":"virtual"})
who=session.client("sts",config=cfg).get_caller_identity()
if who["Account"]!="356764711652" or who["Arn"]!="arn:aws:iam::356764711652:user/harsh":raise RuntimeError("CALLER_IDENTITY")
client=session.client("s3",endpoint_url="https://s3.us-west-1.amazonaws.com",config=cfg)
rows=[];values=[]
for mode,tag in (("build","BUILD"),("native-tests","TESTS")):
 cp=HERE/mode/"contract.json";c=json.loads(cp.read_bytes());review=json.loads((HERE/mode/"root-review.json").read_bytes())
 if c["execution_authorized"] is not True or review["contract_sha256"]!=hashlib.sha256(cp.read_bytes()).hexdigest() or review["runner_sha256"]!=hashlib.sha256((HERE/"retain_native_result.py").read_bytes()).hexdigest():raise RuntimeError("REVIEW_BINDING")
 if c["s3_bucket"]!="harsh-lambda-full-v1-356764711652" or not c["s3_key"].startswith("campaigns/lambda-granular-v3-capture-r10/qualification/native-results/run-42029882842/"):raise RuntimeError("OBJECT_SCOPE")
 try:client.head_object(Bucket=c["s3_bucket"],Key=c["s3_key"],ExpectedBucketOwner="356764711652")
 except ClientError as e:
  if e.response.get("ResponseMetadata",{}).get("HTTPStatusCode")!=404:raise
 else:raise RuntimeError("EXISTING_RETENTION_OBJECT_RECONCILE_ONLY")
 common={"Bucket":c["s3_bucket"],"Key":c["s3_key"],"ExpectedBucketOwner":"356764711652"}
 put=client.generate_presigned_url("put_object",Params={**common,"ContentType":"application/zip","ContentLength":c["artifact_bytes"],"IfNoneMatch":"*","ChecksumSHA256":base64.b64encode(bytes.fromhex(c["artifact_sha256"])).decode()},ExpiresIn=3600)
 get=client.generate_presigned_url("get_object",Params=common,ExpiresIn=3600)
 for kind,url in (("PUT",put),("GET",get)):
  parsed=urllib.parse.urlsplit(url);headers=set(urllib.parse.parse_qs(parsed.query)["X-Amz-SignedHeaders"][0].split(";"))
  if parsed.hostname!="harsh-lambda-full-v1-356764711652.s3.us-west-1.amazonaws.com" or urllib.parse.unquote(parsed.path)!="/"+c["s3_key"]:raise RuntimeError("SIGNED_URL_SCOPE")
  allowed={"host","content-length","content-type","if-none-match","x-amz-checksum-sha256","x-amz-expected-bucket-owner"} if kind=="PUT" else {"host","x-amz-expected-bucket-owner"}
  if not headers<=allowed:raise RuntimeError("UNSUPPORTED_SIGNED_HEADERS")
  values.append(("NATIVE_RESULT_"+tag+"_"+kind+"_URL",url))
 rows.append({k:c[k] for k in ("mode","artifact_id","artifact_bytes","artifact_sha256","s3_bucket","s3_key")})
now=datetime.datetime.now(datetime.timezone.utc);expiry=credentials._expiry_time
if (expiry-now).total_seconds()<600:raise RuntimeError("INSUFFICIENT_CREDENTIAL_LIFETIME")
row={"status":"SCOPED_URLS_GENERATED_NOT_CONFIGURED","utc":now.isoformat(),"credential_expiry_utc":expiry.isoformat(),"requested_url_seconds":3600,"effective_lifetime_note":"Limited by underlying access-token expiry","objects":rows,"url_values_persisted":False,"aws_credentials_shared":False,"lambda_invoked":False}
def save():STATE.write_text(json.dumps(row,sort_keys=True,indent=2)+chr(10))
save()
for name,url in values:
 result=subprocess.run(["gh","secret","set",name,"--repo","Harsh23Kashyap/Odyssey","--app","actions"],input=url.encode(),capture_output=True,timeout=30)
 if result.returncode:raise RuntimeError("SECRET_SETUP_FAILED")
row["status"]="FOUR_SCOPED_NATIVE_RESULT_URLS_CONFIGURED_NOT_UPLOADED";save();print(row["status"],"credential_expiry_utc",row["credential_expiry_utc"])
