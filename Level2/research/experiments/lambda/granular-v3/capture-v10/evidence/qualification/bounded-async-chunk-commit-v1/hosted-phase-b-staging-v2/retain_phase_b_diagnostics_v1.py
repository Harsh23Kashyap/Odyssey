#!/usr/bin/env python3
"""Preserve one exact GitHub diagnostics ZIP with a conditional S3 PUT and full GET."""
import datetime,hashlib,json,subprocess,urllib.error,urllib.parse,urllib.request
from pathlib import Path
import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

RUN=42059218103
ARTIFACT=13429674931
SIZE=1046372
SHA="f7923e20f441ca27b86059a9b7b043f5908eea8f0acdc68fafcb18870af8f379"
REPO="Harsh23Kashyap/Odyssey"
BUCKET="harsh-lambda-full-v1-356764711652"
KEY="campaigns/lambda-granular-v3-capture-r10/qualification/phase-b-results/run-42059218103/artifact-13429674931.zip"
ACCOUNT="356764711652"
ARN="arn:aws:iam::356764711652:user/harsh"
REGION="us-west-1"
BASE=Path(__file__).resolve().parent/"run-42059218103"
IDENTITY=BASE/"diagnostic-artifact-identity.json"
OUT=BASE/"s3-preservation-proof-v1.json"
STARTED=BASE/"s3-preservation-started-v1.json"

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None

def stop(code):
    raise SystemExit(code)

def sha(b):
    return hashlib.sha256(b).hexdigest()

def read_limited(response, limit):
    data=bytearray()
    while True:
        chunk=response.read(min(65536,limit+1-len(data)))
        if not chunk:
            return bytes(data)
        data.extend(chunk)
        if len(data)>limit:
            stop("HTTP_BODY_EXCEEDS_PINNED_LIMIT")

def github_artifact():
    token_run=subprocess.run(["gh","auth","token","--hostname","github.com"],
        stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=15,check=False)
    token=token_run.stdout.strip().decode("ascii","strict")
    if token_run.returncode or not token or len(token)>4096:
        stop("GITHUB_AUTH_UNAVAILABLE")
    api=f"https://api.github.com/repos/{REPO}/actions/artifacts/{ARTIFACT}"
    headers={"Authorization":"Bearer "+token,"Accept":"application/vnd.github+json",
             "X-GitHub-Api-Version":"2022-11-28","User-Agent":"phase-b-artifact-retention"}
    try:
        req=urllib.request.Request(api,headers=headers)
        with urllib.request.urlopen(req,timeout=20) as response:
            meta=json.loads(read_limited(response,256*1024))
    except (urllib.error.URLError,urllib.error.HTTPError,TimeoutError,OSError,ValueError):
        stop("GITHUB_ARTIFACT_METADATA_REQUEST_FAILED")
    if (meta.get("id")!=ARTIFACT or meta.get("size_in_bytes")!=SIZE or
        meta.get("digest")!="sha256:"+SHA or meta.get("expired") is not False or
        meta.get("workflow_run",{}).get("id")!=RUN or meta.get("workflow_run",{}).get("head_sha")!="b2f0db37cf00151521250c5e73ba822df53a472a"):
        stop("GITHUB_ARTIFACT_METADATA_IDENTITY_MISMATCH")
    url=meta.get("archive_download_url")
    parsed=urllib.parse.urlsplit(url or "")
    if parsed.scheme!="https" or parsed.hostname!="api.github.com" or parsed.path!=f"/repos/{REPO}/actions/artifacts/{ARTIFACT}/zip":
        stop("GITHUB_ARTIFACT_DOWNLOAD_ENDPOINT_MISMATCH")
    opener=urllib.request.build_opener(NoRedirect())
    try:
        request=urllib.request.Request(url,headers=headers)
        try:
            response=opener.open(request,timeout=30)
        except urllib.error.HTTPError as exc:
            location=exc.headers.get("Location") if exc.code in (301,302,303,307,308) else None
            exc.close()
            if not location or len(location)>8192 or urllib.parse.urlsplit(location).scheme!="https":
                stop("GITHUB_ARTIFACT_REDIRECT_INVALID")
            # Never forward the GitHub token to the signed artifact host.
            response=opener.open(urllib.request.Request(location,headers={"Accept-Encoding":"identity","User-Agent":"phase-b-artifact-retention"}),timeout=60)
        with response:
            if response.status!=200:
                stop("GITHUB_ARTIFACT_DOWNLOAD_HTTP_STATUS")
            body=read_limited(response,SIZE)
    except (urllib.error.URLError,urllib.error.HTTPError,TimeoutError,OSError):
        stop("GITHUB_ARTIFACT_DOWNLOAD_FAILED")
    if len(body)!=SIZE or sha(body)!=SHA:
        stop("GITHUB_ARTIFACT_BYTES_OR_SHA_MISMATCH")
    return body,{"artifact_id":ARTIFACT,"run_id":RUN,"bytes":SIZE,"sha256":SHA,
                 "artifact_name":meta.get("name"),"digest":meta.get("digest"),
                 "head_sha":meta["workflow_run"]["head_sha"]}

def main():
    expected=json.loads(IDENTITY.read_bytes())
    if (expected.get("artifact_id"),expected.get("bytes"),expected.get("sha256"))!=(ARTIFACT,SIZE,SHA):
        stop("LOCAL_ARTIFACT_IDENTITY_RECEIPT_MISMATCH")
    if expected.get("lambda_invoked") is not False:
        stop("LAMBDA_FLAG_MISMATCH")
    if OUT.exists() or STARTED.exists():
        stop("PRIOR_PRESERVATION_STATE_REQUIRES_RECONCILIATION")
    body,gh=github_artifact()
    # Do not refresh credentials here. The parent confirmed these named-profile
    # login credentials remain valid through 16:05 UTC; this short transfer needs
    # only enough time for the single object PUT and full GET verification.
    session=boto3.Session(profile_name="edinburgh-shyam",region_name=REGION)
    creds=session.get_credentials()
    fetcher=getattr(getattr(creds,"_refresh_using",None),"__self__",None)
    if type(creds).__name__!="RefreshableCredentials" or type(fetcher).__name__!="LoginCredentialFetcher":
        stop("UNSUPPORTED_AWS_LOGIN_CREDENTIALS")
    old_threshold=fetcher._REFRESH_THRESHOLD
    try:
        # STS returned ExpiredToken on the first attempt, so a forced refresh is required.
        fetcher._REFRESH_THRESHOLD=900
        with creds._refresh_lock:
            creds._protected_refresh(is_mandatory=True)
    finally:
        fetcher._REFRESH_THRESHOLD=old_threshold
    expiry=getattr(creds,"_expiry_time",None)
    now=datetime.datetime.now(datetime.timezone.utc)
    if expiry is None or (expiry-now).total_seconds()<600:
        stop("AWS_CREDENTIAL_LIFETIME_UNDER_TEN_MINUTES")
    fetcher._REFRESH_THRESHOLD=0
    try:
        cfg=Config(connect_timeout=5,read_timeout=30,retries={"total_max_attempts":1},
                   signature_version="s3v4",s3={"addressing_style":"virtual"})
        who=session.client("sts",config=cfg).get_caller_identity()
        if who.get("Account")!=ACCOUNT or who.get("Arn")!=ARN:
            stop("AWS_CALLER_IDENTITY_MISMATCH")
        s3=session.client("s3",region_name=REGION,
                         endpoint_url="https://s3.us-west-1.amazonaws.com",config=cfg)
        intent={"schema":"phase-b-diagnostic-retention-started-v1",
            "status":"STARTED_BEFORE_S3_MUTATION","artifact_id":ARTIFACT,"run_id":RUN,
            "bucket":BUCKET,"key":KEY,"bytes":SIZE,"sha256":SHA,"caller_arn":ARN,
            "expected_bucket_owner":ACCOUNT,"conditional_put":"IfNoneMatch=*",
            "sdk_total_max_attempts":1,"urls_or_credentials_persisted":False}
        STARTED.write_text(json.dumps(intent,sort_keys=True,indent=2)+"\n")
        try:
            existing=s3.head_object(Bucket=BUCKET,Key=KEY,ExpectedBucketOwner=ACCOUNT)
        except ClientError as exc:
            code=exc.response.get("Error",{}).get("Code")
            if code not in ("404","NoSuchKey","NotFound"):
                stop("S3_DESTINATION_HEAD_FAILED")
            existing=None
        put=None
        if existing is None:
            try:
                import base64
                put=s3.put_object(Bucket=BUCKET,Key=KEY,ExpectedBucketOwner=ACCOUNT,
                    Body=body,ContentLength=SIZE,ContentType="application/zip",
                    IfNoneMatch="*",ChecksumSHA256=base64.b64encode(bytes.fromhex(SHA)).decode("ascii"),
                    Metadata={"campaign-id":"lambda-granular-v3-capture-r10",
                              "github-run-id":str(RUN),"github-artifact-id":str(ARTIFACT),
                              "sha256":SHA})
            except Exception:
                # Reconcile a possibly ambiguous PUT once by HEAD; never retry PUT.
                try:
                    existing=s3.head_object(Bucket=BUCKET,Key=KEY,ExpectedBucketOwner=ACCOUNT)
                except Exception:
                    stop("S3_PUT_FAILED_RECONCILIATION_REQUIRED")
                if existing is None or existing.get("ContentLength")!=SIZE:
                    stop("S3_PUT_FAILED_RECONCILIATION_REQUIRED")
        head=s3.head_object(Bucket=BUCKET,Key=KEY,ExpectedBucketOwner=ACCOUNT)
        if head.get("ContentLength")!=SIZE:
            stop("S3_HEAD_SIZE_MISMATCH")
        if put is not None and existing is None and put.get("ETag") and head.get("ETag")!=put["ETag"]:
            stop("S3_PUT_HEAD_ETAG_MISMATCH")
        get_args={"Bucket":BUCKET,"Key":KEY,"ExpectedBucketOwner":ACCOUNT,"IfMatch":head["ETag"]}
        if head.get("VersionId") is not None:
            get_args["VersionId"]=head["VersionId"]
        response=s3.get_object(**get_args)
        if response.get("ETag")!=head.get("ETag") or response.get("VersionId")!=head.get("VersionId"):
            response["Body"].close()
            stop("S3_GET_HEAD_IDENTITY_MISMATCH")
        h=hashlib.sha256();n=0
        try:
            while True:
                chunk=response["Body"].read(65536)
                if not chunk:
                    break
                n+=len(chunk)
                if n>SIZE:
                    stop("S3_GET_OVERLONG")
                h.update(chunk)
        finally:
            response["Body"].close()
        if n!=SIZE or h.hexdigest()!=SHA:
            stop("S3_FULL_GET_BYTES_OR_SHA_MISMATCH")
        proof={"schema":"phase-b-diagnostic-s3-preservation-v1",
            "status":"PRESERVED_AND_FULL_GET_VERIFIED","created_utc":now.isoformat(),
            "github":gh,"bucket":BUCKET,"key":KEY,"bytes":SIZE,"sha256":SHA,
            "put_etag":put.get("ETag") if put else None,"etag":head.get("ETag"),
            "version_id":head.get("VersionId"),"checksum_sha256":head.get("ChecksumSHA256"),
            "head_request_id":head.get("ResponseMetadata",{}).get("RequestId"),
            "put_request_id":put.get("ResponseMetadata",{}).get("RequestId") if put else None,
            "get_request_id":response.get("ResponseMetadata",{}).get("RequestId"),
            "get_bytes":n,"get_sha256":h.hexdigest(),"caller_arn":who["Arn"],
            "expected_bucket_owner":ACCOUNT,"sdk_total_max_attempts":1,
            "conditional_put":"IfNoneMatch=*","urls_or_credentials_persisted":False,
            "lambda_invoked":False,"campaign_admission":False}
        OUT.write_text(json.dumps(proof,sort_keys=True,indent=2)+"\n")
        STARTED.unlink()
    finally:
        if old_threshold is not None:
            fetcher._REFRESH_THRESHOLD=old_threshold
    print("PRESERVED_AND_FULL_GET_VERIFIED")

if __name__=="__main__":
    main()
