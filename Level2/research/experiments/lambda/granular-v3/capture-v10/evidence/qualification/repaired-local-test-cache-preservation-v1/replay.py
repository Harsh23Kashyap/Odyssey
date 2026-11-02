import base64,hashlib,json,os
from pathlib import Path
import boto3
from botocore.config import Config
from regenerate import regenerate_and_verify
import sys
if "--execute-replay" not in sys.argv: raise SystemExit("PREPARED_ONLY; explicit review gate required")
R=Path.cwd().resolve();O=R/"evidence/qualification/repaired-local-test-cache-preservation-v1"; n=json.loads((O/"native-proof.json").read_text());c=json.loads((O/"complete-intent.json").read_text())
assert n["status"]=="S3_NATIVE_COPY_FULL_OBJECT_SHA256_VERIFIED" and n["checksum_type"]=="FULL_OBJECT" and n["service_computed"] and (n["bytes"],n["sha256"])==(c["bytes"],c["sha256"])
s=boto3.Session(profile_name="edinburgh-shyam",region_name="us-west-1");cfg=Config(connect_timeout=10,read_timeout=30,retries={"total_max_attempts":1});args=dict(Bucket=n["bucket"],Key=n["key"],Range="bytes=0-9",IfMatch=n["etag"],ExpectedBucketOwner="356764711652")
if n.get("version_id") is not None: args["VersionId"]=n["version_id"]
o=s.client("s3",config=cfg).get_object(**args)
assert o["ResponseMetadata"]["HTTPStatusCode"]==206 and o.get("ContentRange")==f"bytes 0-9/{n['bytes']}" and o.get("ETag")==n["etag"] and o.get("VersionId")==n.get("version_id")
hdr=o["Body"].read(11);o["Body"].close();assert len(hdr)==10
hp=O/"replay-header.json"
with hp.open("x") as f:json.dump(dict(header_hex=hdr.hex(),sha256=hashlib.sha256(hdr).hexdigest()),f);f.write("\n")
r=regenerate_and_verify(root=R,intent_path=O/"intent.json",completion_path=O/"complete-intent.json",header_path=hp);assert (r["bytes"],r["sha256"])==(n["bytes"],n["sha256"])
p=dict(status="NATIVE_S3_FULL_SHA_AND_LOCAL_IDENTICAL_ARCHIVE_MEMBERS_VERIFIED",archive=n,local_replay=r,single_full_get=False,deleted=False)
with (O/"combined-proof.json").open("x") as f:json.dump(p,f,indent=2);f.write("\n")
