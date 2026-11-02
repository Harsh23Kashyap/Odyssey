import base64,json,os,sys,uuid
from pathlib import Path
import boto3
from botocore.config import Config
R=Path.cwd().resolve();O=R/"evidence/qualification/repaired-local-test-cache-preservation-v1"
if "--execute-native-copy" not in sys.argv: raise SystemExit("PREPARED_ONLY; require explicit review gate")
i=json.loads((O/"upload-intent.json").read_text()); old=json.loads((O/"source-head.json").read_text()); c=json.loads((O/"complete-intent.json").read_text())
assert old["status"]=="SOURCE_OBJECT_HEAD_CONFIRMED" and (old["bytes"],old["compressed_sha256"])==(c["bytes"],c["sha256"])
b=old["bucket"]; k="campaigns/lambda-granular-v3-capture-r10/qualification/canonical-debug-cache/repaired-local-test-cache-preservation-v1/native/"+uuid.uuid4().hex+"/debug-cache.tar.gz"
s=boto3.Session(profile_name="edinburgh-shyam",region_name="us-west-1");cfg=Config(connect_timeout=10,read_timeout=90,retries={"total_max_attempts":1});who=s.client("sts",config=cfg).get_caller_identity();assert who["Account"]=="356764711652" and who["Arn"].endswith(":user/harsh")
headsrc=s.client("s3",config=cfg).head_object(Bucket=b,Key=old["key"],IfMatch=old["etag"],ExpectedBucketOwner="356764711652");assert headsrc["ContentLength"]==c["bytes"] and headsrc["ETag"]==old["etag"]
r=s.client("s3",config=cfg).copy_object(Bucket=b,Key=k,CopySource={"Bucket":b,"Key":old["key"]},CopySourceIfMatch=old["etag"],IfNoneMatch="*",ChecksumAlgorithm="SHA256",ExpectedBucketOwner="356764711652")
h=s.client("s3",config=cfg).head_object(Bucket=b,Key=k,ChecksumMode="ENABLED",ExpectedBucketOwner="356764711652");assert h["ChecksumType"]=="FULL_OBJECT" and base64.b64decode(h["ChecksumSHA256"],validate=True).hex()==c["sha256"] and h["ContentLength"]==c["bytes"]
assert r["ResponseMetadata"]["HTTPStatusCode"]==200 and r["ResponseMetadata"].get("RetryAttempts",0)==0
proof=dict(status="S3_NATIVE_COPY_FULL_OBJECT_SHA256_VERIFIED",bucket=b,key=k,bytes=h["ContentLength"],sha256=c["sha256"],etag=h["ETag"],version_id=h.get("VersionId"),checksum_type=h["ChecksumType"],checksum_sha256_base64=h["ChecksumSHA256"],service_computed=True,user_metadata_digest=False,copy_request_id=r["ResponseMetadata"].get("RequestId"),head_request_id=h["ResponseMetadata"].get("RequestId"),local_originals_retained=True)
with (O/"native-proof.json").open("x") as f:json.dump(proof,f,indent=2);f.write("\n")
