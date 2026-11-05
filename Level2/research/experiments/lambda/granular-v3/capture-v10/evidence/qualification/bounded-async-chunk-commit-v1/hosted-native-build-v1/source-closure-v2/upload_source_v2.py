#!/usr/bin/env python3
"""Upload one reviewed corrected source archive from bounded RAM and verify all remote bytes."""
import base64,datetime,hashlib,importlib.util,io,json,time
from pathlib import Path
import boto3
from botocore.config import Config
from botocore.exceptions import ClientError
HERE=Path(__file__).resolve().parent
MANIFEST_SHA="54d22f729c00594b08b956d4d877e61ef49f65678bf9c38cccebf9d9a11f458a"
GENERATOR_SHA="fa0baf150046f7f8e009ac6a46e4c2cecd7f7897450fa2c5b58551d92d92481d"
ARCHIVE_SHA="d3434bbb9e8254e725235d39fc2652cf6dfd68771e4d577a666564d58757b026"
POLICY_SHA="3bdbb60f62288fe6ec878cabfb6dcaf85f92c68b1d9cc80063f2feab09dfb48d"
ARCHIVE_BYTES=70805521
BUCKET="harsh-lambda-full-v1-356764711652"
OWNER="356764711652"
KEY="campaigns/lambda-granular-v3-capture-r10/qualification/hosted-native-build-v1/source-closure-v2/"+MANIFEST_SHA+"/"+ARCHIVE_SHA+".tar.gz"
class CappedBuffer(io.BytesIO):
 def write(self,b):
  if self.tell()+len(b)>128*1024**2:raise RuntimeError("SOURCE_ARCHIVE_RAM_CAP")
  return super().write(b)
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def save(row):
 (HERE/"upload-remote-proof-v2.json").write_text(json.dumps(row,sort_keys=True,indent=2)+"\n")
def main():
 if (HERE/"upload-remote-proof-v2.json").exists():raise RuntimeError("PRIOR_SOURCE_UPLOAD_STATE_REQUIRES_RECONCILIATION")
 policy_path=HERE.parent/"workflow-v1/source_closure_v2_policy.py"
 if sha(policy_path)!=POLICY_SHA:raise RuntimeError("SOURCE_POLICY_PIN")
 deadline=time.monotonic()+900
 generator=HERE/"stream_source_bundle_v2.py"; manifest_path=HERE/"candidate-manifest-v2.json"; review_path=HERE/"root-upload-review-v2.json"
 if sha(generator)!=GENERATOR_SHA or sha(manifest_path)!=MANIFEST_SHA:raise RuntimeError("SOURCE_CODE_OR_MANIFEST_PIN")
 review=json.loads(review_path.read_text())
 if review.get("status")!="ROOT_APPROVED_BOUNDED_RAM_SOURCE_V2_UPLOAD" or review.get("uploader_sha256")!=sha(Path(__file__)) or review.get("candidate_manifest_sha256")!=MANIFEST_SHA or review.get("archive_sha256")!=ARCHIVE_SHA or review.get("key")!=KEY or review.get("policy_sha256")!=POLICY_SHA:raise RuntimeError("ROOT_UPLOAD_REVIEW_BINDING")
 spec=importlib.util.spec_from_file_location("reviewed_source_v2",generator);mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
 m=json.loads(manifest_path.read_bytes()); buf=CappedBuffer(); mod.write_tar(Path.cwd(),m,buf)
 if buf.tell()!=ARCHIVE_BYTES or hashlib.sha256(buf.getbuffer()).hexdigest()!=ARCHIVE_SHA:raise RuntimeError("GENERATED_ARCHIVE_IDENTITY")
 buf.seek(0); local=mod.verify_archive_stream(buf,m)
 if local["member_count"]!=24408 or local["status"]!="ALL_ARCHIVE_MEMBERS_AND_CARGO_CHECKSUM_MAPS_VERIFIED":raise RuntimeError("LOCAL_COMPLETE_SOURCE_PROOF")
 session=boto3.Session(profile_name="edinburgh-shyam",region_name="us-west-1")
 config=Config(connect_timeout=5,read_timeout=30,retries={"total_max_attempts":1})
 caller=session.client("sts",config=config).get_caller_identity()
 if caller["Account"]!=OWNER or caller["Arn"]!="arn:aws:iam::356764711652:user/harsh":raise RuntimeError("CALLER_IDENTITY")
 client=session.client("s3",config=config)
 row={"schema":"corrected-source-v2-upload-proof-v1","campaign_id":"lambda-granular-v3-capture-r10","status":"PREPARED_NO_UPLOAD","utc":datetime.datetime.now(datetime.timezone.utc).isoformat(),"bucket":BUCKET,"key":KEY,"candidate_manifest_sha256":MANIFEST_SHA,"archive_sha256":ARCHIVE_SHA,"archive_bytes":ARCHIVE_BYTES,"caller_arn":caller["Arn"],"local_verification":local,"lambda_invoked":False,"campaign_admission":False}
 save(row)
 try:head=client.head_object(Bucket=BUCKET,Key=KEY,ExpectedBucketOwner=OWNER)
 except ClientError as e:
  if e.response.get("ResponseMetadata",{}).get("HTTPStatusCode")!=404:raise
  if time.monotonic()>deadline:raise RuntimeError("UPLOAD_DEADLINE")
  row["status"]="CONDITIONAL_PUT_STARTED";save(row);buf.seek(0)
  try:
   put=client.put_object(Bucket=BUCKET,Key=KEY,ExpectedBucketOwner=OWNER,Body=buf,ContentLength=ARCHIVE_BYTES,ContentType="application/gzip",IfNoneMatch="*",ChecksumSHA256=base64.b64encode(bytes.fromhex(ARCHIVE_SHA)).decode(),Metadata={"campaign-id":"lambda-granular-v3-capture-r10","source-manifest-sha256":MANIFEST_SHA})
  except Exception:
   row["status"]="PUT_OUTCOME_UNKNOWN_RECONCILE_KEY_ONLY";save(row);raise RuntimeError("SOURCE_PUT_UNKNOWN") from None
  row["put_request_id"]=put["ResponseMetadata"]["RequestId"];row["status"]="PUT_ACKNOWLEDGED";save(row)
  head=client.head_object(Bucket=BUCKET,Key=KEY,ExpectedBucketOwner=OWNER)
 if head["ContentLength"]!=ARCHIVE_BYTES:raise RuntimeError("REMOTE_LENGTH")
 args={"Bucket":BUCKET,"Key":KEY,"ExpectedBucketOwner":OWNER,"IfMatch":head["ETag"]}
 if head.get("VersionId"):args["VersionId"]=head["VersionId"]
 if time.monotonic()>deadline:raise RuntimeError("GET_DEADLINE")
 response=client.get_object(**args);h=hashlib.sha256();count=0
 class HashReader:
  def read(self,n=-1):
   nonlocal count
   if time.monotonic()>deadline:raise RuntimeError("READBACK_DEADLINE")
   if n<0:n=1048576
   data=response["Body"].read(n);h.update(data);count+=len(data)
   if count>ARCHIVE_BYTES:raise RuntimeError("READBACK_OVERSIZE")
   return data
 reader=HashReader()
 try:
  remote=mod.verify_archive_stream(reader,m)
  while reader.read(1048576):pass
 finally:response["Body"].close()
 if count!=ARCHIVE_BYTES or h.hexdigest()!=ARCHIVE_SHA or response["ETag"]!=head["ETag"] or response.get("VersionId")!=head.get("VersionId"):raise RuntimeError("REMOTE_FULL_IDENTITY")
 row.update(status="FULL_REMOTE_ARCHIVE_AND_ALL_CARGO_CHECKSUM_MEMBERS_VERIFIED",remote_verification=remote,compressed_bytes_read=count,compressed_sha256=h.hexdigest(),etag=response["ETag"],version_id=response.get("VersionId"),get_request_id=response["ResponseMetadata"]["RequestId"],completed_utc=datetime.datetime.now(datetime.timezone.utc).isoformat())
 save(row);print(row["status"])
if __name__=="__main__":main()
