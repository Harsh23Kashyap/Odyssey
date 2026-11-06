#!/usr/bin/env python3
"""Set six pinned isolated current-W S3 GET URL secrets after a fresh identity check.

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

HERE = Path(__file__).resolve().parent
RECEIPT = HERE / "read-secret-setup-v1.json"
ACCOUNT = "356764711652"
ARN = "arn:aws:iam::356764711652:user/harsh"
REGION = "us-west-1"
BUCKET = "harsh-lambda-full-v1-356764711652"
REPOSITORY = "Harsh23Kashyap/Odyssey"
URL_SECONDS = 3600
MIN_REMAINING_SECONDS = 1200
EXPECTED = [{'secret': 'OUTPUT_W_W1000_READ_URL', 'key': 'campaigns/lambda-granular-v3-capture-r10/output-fixtures/sha256/2278caf30d8d84a392aac46d52e40319c2a6a6a37e6c9c05c642ba30723d222d', 'bytes': 49970, 'etag': '"f6096ec2beed80685bd3da902a32ccae"', 'sha256': '2278caf30d8d84a392aac46d52e40319c2a6a6a37e6c9c05c642ba30723d222d'}, {'secret': 'OUTPUT_W_W10000_READ_URL', 'key': 'campaigns/lambda-granular-v3-capture-r10/output-fixtures/sha256/ae02f288d11bee2304c6c54632a3f381e0de49256401ef2bdf4923f1f1f984f2', 'bytes': 488074, 'etag': '"363d4c12677524fe397357a918c390ab"', 'sha256': 'ae02f288d11bee2304c6c54632a3f381e0de49256401ef2bdf4923f1f1f984f2'}, {'secret': 'OUTPUT_W_W100000_READ_URL', 'key': 'campaigns/lambda-granular-v3-capture-r10/output-fixtures/sha256/654e93c5986d8c5f306a8d4a1192cdcd9bb59a9348c5319221f578bb3fd11e29', 'bytes': 4868882, 'etag': '"7589f6c7b13ee9983138543cc581d553"', 'sha256': '654e93c5986d8c5f306a8d4a1192cdcd9bb59a9348c5319221f578bb3fd11e29'}, {'secret': 'OUTPUT_W_IMAGE_READ_URL', 'key': 'campaigns/lambda-granular-v3-capture-r10/qualification/hosted-x86-phase-a-v1/36074d65f9fc0e374385509d21ec732c3f56fe08aa38de5943e313ba32faf091/provided-al2023-linux-amd64-v1.tar', 'bytes': 120753664, 'etag': '"968c98bc504de51439e04259c930e37d"', 'sha256': '36074d65f9fc0e374385509d21ec732c3f56fe08aa38de5943e313ba32faf091'}, {'secret': 'OUTPUT_W_PYTHON_OVERLAY_READ_URL', 'key': 'campaigns/lambda-granular-v3-capture-r10/qualification/phase-b-runtime-overlay-v1/44773d5ce97f8f5c015d5ba75a4b1f5d52fdb5796d092081c06f1ed97f02ca04/8f44bf8e701f4b2a8c8352bae13165da3cb3d4a473e55ae6607c824c698cee12.tar.gz', 'bytes': 22739791, 'etag': '"9324e7139354f9d8f26cadcf6deb3081"', 'sha256': '8f44bf8e701f4b2a8c8352bae13165da3cb3d4a473e55ae6607c824c698cee12'}, {'secret': 'OUTPUT_W_SOURCE_READ_URL', 'key': 'campaigns/lambda-granular-v3-capture-r10/qualification/hosted-native-build-v1/source-closure-v2/54d22f729c00594b08b956d4d877e61ef49f65678bf9c38cccebf9d9a11f458a/d3434bbb9e8254e725235d39fc2652cf6dfd68771e4d577a666564d58757b026.tar.gz', 'bytes': 70805521, 'etag': '"970c76b48cbddae72e709de49cd34425"', 'sha256': 'd3434bbb9e8254e725235d39fc2652cf6dfd68771e4d577a666564d58757b026'}]

def fail(code):
    raise SystemExit(code)

def effective_expiry(credential_expiry, urls):
    if credential_expiry is None or credential_expiry.tzinfo is None or not urls:
        fail("MEASURED_CREDENTIAL_AND_URL_EXPIRIES_REQUIRED")
    expiries=[]
    for url in urls:
        query=urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)
        if set(("X-Amz-Date","X-Amz-Expires"))-set(query) or len(query["X-Amz-Date"])!=1 or query["X-Amz-Expires"]!=[str(URL_SECONDS)]:
            fail("EXACT_PRESIGNED_URL_TTL_REQUIRED")
        signed=datetime.datetime.strptime(query["X-Amz-Date"][0],"%Y%m%dT%H%M%SZ").replace(tzinfo=datetime.timezone.utc)
        expiries.append(signed+datetime.timedelta(seconds=URL_SECONDS))
    earliest=min(expiries)
    return min(credential_expiry,earliest),earliest

def validate_expected_contract(contract):
    rows=[{k:obj[k] for k in ("secret","key","bytes","etag","sha256")} for obj in contract["objects"].values() if not obj.get("github_artifact")]
    if len(rows)!=6 or len({x["secret"]for x in rows})!=6 or sorted(rows,key=lambda x:x["secret"])!=sorted(EXPECTED,key=lambda x:x["secret"]):
        fail("EXACT_SIX_CONTRACT_OBJECTS_REQUIRED")

def main():
    validate_expected_contract(json.loads((HERE/"inputs-v1.json").read_bytes()))
    from importlib.metadata import version
    if version("boto3")!="1.43.103" or version("botocore")!="1.43.103":
        fail("EXACT_REVIEWED_SDK_VERSIONS_REQUIRED")
    import boto3
    from botocore.config import Config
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
    effective,earliest_url_expiry=effective_expiry(expiry,[value for name,value in pending])
    if (effective-now).total_seconds() < MIN_REMAINING_SECONDS:
        fail("EFFECTIVE_READ_LIFETIME_UNDER_TWENTY_MINUTES")
    for name,value in pending:
        result = subprocess.run(["gh","secret","set",name,"--repo",REPOSITORY,"--app","actions"],
            input=value.encode("utf-8"),stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=30,check=False)
        if result.returncode:
            fail("GITHUB_SECRET_SET_FAILED")
    expiry_value=effective.isoformat()
    variable=subprocess.run(["gh","variable","set","OUTPUT_W_READ_EXPIRY_UTC",
        "--repo",REPOSITORY,"--body",expiry_value],stdout=subprocess.PIPE,stderr=subprocess.PIPE,
        timeout=30,check=False)
    if variable.returncode:
        fail("GITHUB_EXPIRY_VARIABLE_SET_FAILED")
    receipt = {"schema":"current-output-w-read-secret-setup-v1",
        "status":"SIX_FRESH_SIGV4_URLS_RANGE_TESTED_AND_CONFIGURED",
        "created_utc":now.isoformat(),"credential_expiry_utc":expiry.isoformat() if expiry else None,
        "earliest_presigned_url_expiry_utc":earliest_url_expiry.isoformat(),
        "effective_read_expiry_utc":effective.isoformat(),
        "expiry_variable_semantics":"MINIMUM_OF_ACTUAL_CREDENTIAL_AND_ALL_URL_TTLS",
        "credential_expiry_measurement":"MEASURED" if expiry else "UNAVAILABLE",
        "requested_url_seconds":URL_SECONDS,"minimum_credential_remaining_seconds":MIN_REMAINING_SECONDS,
        "credential_expiry_variable":"OUTPUT_W_READ_EXPIRY_UTC",
        "objects":rows,"url_values_persisted":False,"aws_credentials_shared":False,
        "lambda_invoked":False,"execution_performed":False}
    RECEIPT.write_text(json.dumps(receipt,sort_keys=True,indent=2)+"\n",encoding="utf-8")
    print(receipt["status"])

if __name__ == "__main__":
    import argparse,hashlib
    parser=argparse.ArgumentParser();parser.add_argument('--execute',action='store_true');parser.add_argument('--review',type=Path);parser.add_argument('--review-sha256');args=parser.parse_args()
    if not args.execute:
        print(json.dumps({'status':'SIX_SCOPED_READ_SECRET_SETUP_PLAN_ONLY','repository':REPOSITORY,'objects':EXPECTED,'minimum_credential_remaining_seconds':MIN_REMAINING_SECONDS,'aws_called':False,'github_secrets_set':False},sort_keys=True,indent=2))
    else:
        if not args.review or not args.review_sha256 or hashlib.sha256(args.review.read_bytes()).hexdigest()!=args.review_sha256:fail('PINNED_ROOT_REVIEW_REQUIRED')
        review=json.loads(args.review.read_bytes())
        if review.get('status')!='ROOT_APPROVED_ISOLATED_CURRENT_OUTPUT_W_HOSTED_BUILD_AND_FUNCTIONAL_TESTS' or review.get('secret_setup_allowed') is not True or review.get('secret_setup_sha256')!=hashlib.sha256(Path(__file__).read_bytes()).hexdigest() or review.get('contract_sha256')!=hashlib.sha256((HERE/'inputs-v1.json').read_bytes()).hexdigest() or review.get('aws_invocation_authorized') is not False:fail('ROOT_SECRET_SETUP_SCOPE')
        main()
