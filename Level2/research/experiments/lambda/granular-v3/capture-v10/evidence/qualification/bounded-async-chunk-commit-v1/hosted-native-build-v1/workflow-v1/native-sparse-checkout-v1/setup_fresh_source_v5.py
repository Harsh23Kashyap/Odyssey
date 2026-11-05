import boto3,json,subprocess,datetime,urllib.request,urllib.parse,urllib.error
from botocore.config import Config
from pathlib import Path
w=Path("evidence/qualification/bounded-async-chunk-commit-v1/hosted-native-build-v1/workflow-v1");d=json.loads((w/"workflow-inputs-v2.json").read_text())
out=w/"native-sparse-checkout-v1/source-read-secret-setup-v5.json"
if out.exists():raise SystemExit("PRIOR_SECRET_SETUP_REQUIRES_RECONCILIATION")
session=boto3.Session(profile_name="edinburgh-shyam",region_name="us-west-1");cfg=Config(connect_timeout=5,read_timeout=15,retries={"total_max_attempts":1},signature_version="s3v4",s3={"addressing_style":"virtual"})
credentials=session.get_credentials()
fetcher=getattr(getattr(credentials,"_refresh_using",None),"__self__",None)
if type(credentials).__name__!="RefreshableCredentials" or type(fetcher).__name__!="LoginCredentialFetcher":raise SystemExit("UNSUPPORTED_LOGIN_REFRESH_PROVIDER")
original_threshold=fetcher._REFRESH_THRESHOLD
try:
 fetcher._REFRESH_THRESHOLD=900
 with credentials._refresh_lock:credentials._protected_refresh(is_mandatory=True)
finally:fetcher._REFRESH_THRESHOLD=original_threshold
who=session.client("sts",config=cfg).get_caller_identity()
if who["Account"]!="356764711652" or who["Arn"]!="arn:aws:iam::356764711652:user/harsh":raise SystemExit("IDENTITY_MISMATCH")
s3=session.client("s3",endpoint_url="https://s3.us-west-1.amazonaws.com",config=cfg); rows=[]; values=[]
for name,obj in [("HOSTED_NATIVE_SOURCE_READ_URL",d["source"]["source_archive"]),("HOSTED_NATIVE_TEST_SUPPLEMENT_READ_URL",d["native_test_supplement"]["archive"])]:
 h=s3.head_object(Bucket=obj["bucket"],Key=obj["key"],ExpectedBucketOwner="356764711652")
 if h["ContentLength"]!=obj["bytes"] or h["ETag"]!=obj["etag"] or h.get("VersionId")!=obj.get("version_id"):raise SystemExit("OBJECT_HEAD_MISMATCH")
 url=s3.generate_presigned_url("get_object",Params={"Bucket":obj["bucket"],"Key":obj["key"]},ExpiresIn=3600)
 query=urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)
 if query.get("X-Amz-SignedHeaders")!=["host"]:raise SystemExit("UNSUPPORTED_REQUIRED_SIGNED_HEADERS")
 try:
  with urllib.request.urlopen(urllib.request.Request(url,headers={"Range":"bytes=0-0","Accept-Encoding":"identity"}),timeout=15) as r:
   if r.status!=206 or r.headers.get("Content-Range")!="bytes 0-0/"+str(obj["bytes"]) or r.headers.get("ETag")!=obj["etag"] or len(r.read(2))!=1:raise SystemExit("PRESIGNED_RANGE_IDENTITY_FAILED")
 except urllib.error.HTTPError as e:raise SystemExit("PRESIGNED_RANGE_HTTP_"+str(e.code)) from None
 values.append((name,url));rows.append({"name":name,"bucket":obj["bucket"],"key":obj["key"],"bytes":obj["bytes"],"etag":h["ETag"],"sha256":obj["sha256"],"range_probe_status":206,"range_probe_bytes":1})
creds=session.get_credentials();expiry=getattr(creds,"_expiry_time",None); now=datetime.datetime.now(datetime.timezone.utc)
if expiry is not None and (expiry-now).total_seconds()<600:raise SystemExit("CREDENTIAL_LIFETIME_UNDER_TEN_MINUTES")
for name,url in values:
 p=subprocess.run(["gh","secret","set",name,"--repo","Harsh23Kashyap/Odyssey","--app","actions"],input=url.encode(),stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=30)
 if p.returncode:raise SystemExit("SECRET_SET_FAILED")
r={"status":"BOTH_FRESH_SIGV4_URLS_RANGE_TESTED_AND_CONFIGURED","utc":now.isoformat(),"credential_expiry_utc":expiry.isoformat() if expiry else None,"expiry_availability":"MEASURED" if expiry else "UNSUPPORTED","requested_url_seconds":3600,"effective_lifetime_note":"Bounded by credential expiry as well as requested URL expiry","objects":rows,"url_values_persisted":False,"aws_credentials_shared":False}
(w/"native-sparse-checkout-v1/source-read-secret-setup-v5.json").write_text(json.dumps(r,indent=2)+"\n");print(r["status"]);print("credential_expiry_utc",r["credential_expiry_utc"])
