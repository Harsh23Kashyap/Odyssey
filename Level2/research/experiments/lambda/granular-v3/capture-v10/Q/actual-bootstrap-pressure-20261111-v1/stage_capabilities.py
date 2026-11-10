"""Issue short-lived read URLs and a conditional write URL for one hosted fixture."""

import datetime
import json
from pathlib import Path
import subprocess
import uuid

import boto3
from botocore.config import Config

here = Path(__file__).resolve().parent
session = boto3.Session(profile_name="edinburgh-shyam", region_name="us-west-1")
identity = session.client("sts").get_caller_identity()
if identity["Account"] != "356764711652" or not identity["Arn"].endswith(":user/harsh"):
    raise RuntimeError("unexpected Edinburgh principal")
s3 = session.client("s3", config=Config(signature_version="s3v4"))
bucket = "harsh-lambda-full-v1-356764711652"
now = datetime.datetime.now(datetime.timezone.utc)
expiry = now + datetime.timedelta(minutes=30)
credential_expiry = getattr(session.get_credentials(), "_expiry_time", None)
if credential_expiry is not None:
    expiry = min(expiry, credential_expiry)
if (expiry - now).total_seconds() < 600:
    raise RuntimeError("AWS session has less than ten minutes remaining")


def set_secret(name, value):
    result = subprocess.run(
        ["gh", "secret", "set", name, "--repo", "Harsh23Kashyap/Odyssey"],
        input=value.encode(), capture_output=True, timeout=30,
    )
    if result.returncode:
        raise RuntimeError("failed to install temporary capability " + name)


rows = json.loads((here / "download-inputs.json").read_text())["objects"]
for row in rows:
    observed = s3.head_object(Bucket=bucket, Key=row["key"])
    if observed["ContentLength"] != row["bytes"] or observed["ETag"] != row["etag"]:
        raise RuntimeError("archived fixture input differs: " + row["filename"])
key = f"campaigns/lambda-granular-v3-capture-r10/engineering/bootstrap-pressure/{uuid.uuid4()}/result.tar.gz"
locator = here / "hosted-result-locator.json"
with locator.open("x") as stream:
    json.dump({"bucket": bucket, "key": key, "expires_utc": expiry.isoformat(),
               "input_count": len(rows), "capability_values_recorded": False}, stream, indent=2)
    stream.write("\n")
for row in rows:
    set_secret(row["secret"], s3.generate_presigned_url(
        "get_object", Params={"Bucket": bucket, "Key": row["key"]}, ExpiresIn=1800,
    ))
set_secret("BOOTSTRAP_PRESSURE_EXPIRY_UTC", expiry.isoformat())
set_secret("BOOTSTRAP_PRESSURE_RESULT_WRITE", s3.generate_presigned_url(
    "put_object", Params={"Bucket": bucket, "Key": key, "ContentType": "application/gzip", "IfNoneMatch": "*"},
    ExpiresIn=1800,
))
print(json.dumps({"status": "SCOPED_CAPABILITIES_STAGED", "result_key": key,
                  "expires_utc": expiry.isoformat(), "input_count": len(rows)}))
