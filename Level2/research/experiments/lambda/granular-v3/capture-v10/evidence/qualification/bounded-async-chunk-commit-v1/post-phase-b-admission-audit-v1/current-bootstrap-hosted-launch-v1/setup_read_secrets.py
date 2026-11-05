#!/usr/bin/env python3
"""Set five pinned current-bootstrap S3 GET URL secrets after a fresh identity check.

This script has been prepared but not run. Running it refreshes AWS login
credentials and replaces the named GitHub Actions secrets.
"""
import datetime
import json
import subprocess
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
import boto3
from botocore.config import Config

HERE = Path(__file__).resolve().parent
RECEIPT = HERE / "read-secret-setup-v1.json"
ACCOUNT = "356764711652"
ARN = "arn:aws:iam::356764711652:user/harsh"
REGION = "us-west-1"
BUCKET = "harsh-lambda-full-v1-356764711652"
REPOSITORY = "Harsh23Kashyap/Odyssey"
URL_SECONDS = 3600
MIN_REMAINING_SECONDS = 600
EXPECTED = [{'secret': 'PHASE_B_NATIVE_RESULT_READ_URL', 'key': 'campaigns/lambda-granular-v3-capture-r10/qualification/native-results/run-42029882842/artifact-13417555770.zip', 'bytes': 111820620, 'etag': '"f3fb1c28dfc71996019b4534c997ccdf"', 'sha256': 'd4ca8ba0c46015091c524c84b89859d85eae32ffc6013d47b5ae98fa8f18f5bd'}, {'secret': 'PHASE_B_IMAGE_READ_URL', 'key': 'campaigns/lambda-granular-v3-capture-r10/qualification/hosted-x86-phase-a-v1/36074d65f9fc0e374385509d21ec732c3f56fe08aa38de5943e313ba32faf091/provided-al2023-linux-amd64-v1.tar', 'bytes': 120753664, 'etag': '"968c98bc504de51439e04259c930e37d"', 'sha256': '36074d65f9fc0e374385509d21ec732c3f56fe08aa38de5943e313ba32faf091'}, {'secret': 'PHASE_B_OVERLAY_ARCHIVE_READ_URL', 'key': 'campaigns/lambda-granular-v3-capture-r10/qualification/phase-b-runtime-overlay-v1/44773d5ce97f8f5c015d5ba75a4b1f5d52fdb5796d092081c06f1ed97f02ca04/8f44bf8e701f4b2a8c8352bae13165da3cb3d4a473e55ae6607c824c698cee12.tar.gz', 'bytes': 22739791, 'etag': '"9324e7139354f9d8f26cadcf6deb3081"', 'sha256': '8f44bf8e701f4b2a8c8352bae13165da3cb3d4a473e55ae6607c824c698cee12'}, {'secret': 'PHASE_B_NATIVE_PACKAGE_READ_URL', 'key': 'campaigns/lambda-granular-v3-capture-r10/qualification/native-packages/run-42070439729/artifact-13435447109.zip', 'bytes': 35681860, 'etag': '"e0908844a81b30d6b2fa1cdd2195f817"', 'sha256': '9541a66c4544baf483ab425689e56c96723953ef8673e84b60a1d6a107b65821'}, {'secret': 'PHASE_B_SF1_LINEITEM_READ_URL', 'key': 'inputs/378aa63a88b12a968e2ac336cd841928a449cc3e3bb9e2b8c53966417c3b296b/sf1/lineitem.parquet', 'bytes': 231669547, 'etag': '"4f5e695852ce75e3f104686752261beb-28"', 'sha256': 'fb17456ab8b1da1c2c6563f72b7253fac9aa9a5de226bd79b41a2c5fe782c151'}]

def fail(code):
    raise SystemExit(code)

def main():
    if RECEIPT.exists():
        fail("PRIOR_SETUP_RECEIPT_REQUIRES_RECONCILIATION")
    cfg = Config(connect_timeout=5, read_timeout=15,
                 retries={"total_max_attempts":1}, signature_version="s3v4",
                 s3={"addressing_style":"virtual"})
    session = boto3.Session(profile_name="edinburgh-shyam", region_name=REGION)
    credentials = session.get_credentials()
    fetcher = getattr(getattr(credentials, "_refresh_using", None), "__self__", None)
    if type(credentials).__name__ != "RefreshableCredentials" or type(fetcher).__name__ != "LoginCredentialFetcher":
        fail("UNSUPPORTED_LOGIN_REFRESH_PROVIDER")
    previous = fetcher._REFRESH_THRESHOLD
    try:
        fetcher._REFRESH_THRESHOLD = 900
        with credentials._refresh_lock:
            credentials._protected_refresh(is_mandatory=True)
    finally:
        fetcher._REFRESH_THRESHOLD = previous
    caller = session.client("sts", config=cfg).get_caller_identity()
    if caller.get("Account") != ACCOUNT or caller.get("Arn") != ARN:
        fail("AWS_IDENTITY_MISMATCH")
    s3 = session.client("s3", region_name=REGION,
        endpoint_url="https://s3.us-west-1.amazonaws.com", config=cfg)
    pending, rows = [], []
    for obj in EXPECTED:
        head = s3.head_object(Bucket=BUCKET, Key=obj["key"], ExpectedBucketOwner=ACCOUNT)
        if head.get("ContentLength") != obj["bytes"] or head.get("ETag") != obj["etag"] or head.get("VersionId") is not None:
            fail("PINNED_OBJECT_HEAD_MISMATCH")
        url = s3.generate_presigned_url("get_object",
            Params={"Bucket":BUCKET,"Key":obj["key"]}, ExpiresIn=URL_SECONDS)
        if urllib.parse.parse_qs(urllib.parse.urlsplit(url).query).get("X-Amz-SignedHeaders") != ["host"]:
            fail("UNSUPPORTED_PRESIGNED_HEADERS")
        try:
            request = urllib.request.Request(url, headers={"Range":"bytes=0-0","Accept-Encoding":"identity"})
            with urllib.request.urlopen(request, timeout=15) as response:
                body = response.read(2)
                if response.status != 206 or response.headers.get("Content-Range") != f"bytes 0-0/{obj['bytes']}" or response.headers.get("ETag") != obj["etag"] or len(body) != 1:
                    fail("PRESIGNED_RANGE_IDENTITY_MISMATCH")
        except urllib.error.HTTPError as exc:
            fail("PRESIGNED_RANGE_HTTP_" + str(exc.code))
        except (urllib.error.URLError, TimeoutError, OSError):
            fail("PRESIGNED_RANGE_REQUEST_FAILED")
        pending.append((obj["secret"],url))
        rows.append({k:obj[k] for k in ("secret","key","bytes","etag","sha256")} | {"range_status":206,"range_bytes":1})
    expiry = getattr(credentials, "_expiry_time", None)
    now = datetime.datetime.now(datetime.timezone.utc)
    if expiry is None or (expiry-now).total_seconds() < MIN_REMAINING_SECONDS:
        fail("CREDENTIAL_LIFETIME_UNDER_TEN_MINUTES")
    for name,value in pending:
        result = subprocess.run(["gh","secret","set",name,"--repo",REPOSITORY,"--app","actions"],
            input=value.encode("utf-8"),stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=30,check=False)
        if result.returncode:
            fail("GITHUB_SECRET_SET_FAILED")
    expiry_value=expiry.isoformat()
    variable=subprocess.run(["gh","variable","set","CURRENT_BOOTSTRAP_CREDENTIAL_EXPIRY_UTC",
        "--repo",REPOSITORY,"--body",expiry_value],stdout=subprocess.PIPE,stderr=subprocess.PIPE,
        timeout=30,check=False)
    if variable.returncode:
        fail("GITHUB_EXPIRY_VARIABLE_SET_FAILED")
    receipt = {"schema":"phase-b-read-secret-setup-v1",
        "status":"FIVE_FRESH_SIGV4_URLS_RANGE_TESTED_AND_CONFIGURED",
        "created_utc":now.isoformat(),"credential_expiry_utc":expiry.isoformat() if expiry else None,
        "credential_expiry_measurement":"MEASURED" if expiry else "UNAVAILABLE",
        "requested_url_seconds":URL_SECONDS,"minimum_credential_remaining_seconds":MIN_REMAINING_SECONDS,
        "credential_expiry_variable":"CURRENT_BOOTSTRAP_CREDENTIAL_EXPIRY_UTC",
        "objects":rows,"url_values_persisted":False,"aws_credentials_shared":False,
        "lambda_invoked":False,"execution_performed":False}
    RECEIPT.write_text(json.dumps(receipt,sort_keys=True,indent=2)+"\n",encoding="utf-8")
    print(receipt["status"])

if __name__ == "__main__":
    main()
