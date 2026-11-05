#!/usr/bin/env python3
"""Preserve the preverified Phase B diagnostics ZIP from bounded local cache."""
import datetime,hashlib,json,os
from pathlib import Path
import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

RUN=42061050312
ARTIFACT=13431508582
SIZE=27941954
SHA="575b6ea927112a05363108a2fc75e5fe3d932f72de05b8e3055ae7b943cf0723"
BUCKET="harsh-lambda-full-v1-356764711652"
KEY="campaigns/lambda-granular-v3-capture-r10/qualification/phase-b-results/run-42061050312/attempt-2/artifact-13431508582.zip"
ACCOUNT="356764711652"
ARN="arn:aws:iam::356764711652:user/harsh"
REGION="us-west-1"
BASE=Path(__file__).resolve().parent/"run-42061050312/attempt-2"
CACHE=BASE/"fixture-artifact-13431508582.zip"
CACHE_RECEIPT=BASE/"artifact-cache-proof-v1.json"
OUT=BASE/"s3-preservation-proof-v1.json"
STARTED=BASE/"s3-preservation-started-v1.json"

def stop(code):
    raise SystemExit(code)

def main():
    if OUT.exists() or STARTED.exists():
        stop("PRIOR_PRESERVATION_STATE_REQUIRES_RECONCILIATION")
    cached=json.loads(CACHE_RECEIPT.read_bytes())
    if (cached.get("artifact_id"),cached.get("bytes"),cached.get("sha256"),cached.get("lambda_invoked")) != (ARTIFACT,SIZE,SHA,False) or cached.get("cache_path") != "evidence/qualification/bounded-async-chunk-commit-v1/hosted-phase-b-staging-v2/run-42061050312/attempt-2/fixture-artifact-13431508582.zip":
        stop("LOCAL_CACHE_RECEIPT_MISMATCH")
    st=CACHE.stat(follow_symlinks=False)
    if not CACHE.is_file() or CACHE.is_symlink() or st.st_size!=SIZE:
        stop("LOCAL_CACHE_FILE_SHAPE_MISMATCH")
    raw=CACHE.read_bytes()
    if len(raw)!=SIZE or hashlib.sha256(raw).hexdigest()!=SHA:
        stop("LOCAL_CACHE_SHA_MISMATCH")

    session=boto3.Session(profile_name="edinburgh-shyam",region_name=REGION)
    creds=session.get_credentials()
    fetcher=getattr(getattr(creds,"_refresh_using",None),"__self__",None)
    if type(creds).__name__!="RefreshableCredentials" or type(fetcher).__name__!="LoginCredentialFetcher":
        stop("AWS_CREDENTIAL_PROVIDER_MISMATCH")
    expiry=getattr(creds,"_expiry_time",None)
    now=datetime.datetime.now(datetime.timezone.utc)
    if expiry is None or (expiry-now).total_seconds()<120:
        stop("AWS_CREDENTIAL_LIFETIME_TOO_SHORT")
    # Prevent an implicit refresh during this single bounded operation.
    threshold=fetcher._REFRESH_THRESHOLD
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
            "bucket":BUCKET,"key":KEY,"bytes":SIZE,"sha256":SHA,
            "caller_arn":ARN,"expected_bucket_owner":ACCOUNT,
            "if_none_match":"*","sdk_total_max_attempts":1,
            "source":"verified_bounded_local_cache","urls_or_credentials_persisted":False}
        STARTED.write_text(json.dumps(intent,sort_keys=True,indent=2)+"\n",encoding="utf-8")
        try:
            head_before=s3.head_object(Bucket=BUCKET,Key=KEY,ExpectedBucketOwner=ACCOUNT)
            existed=True
        except ClientError as exc:
            code=exc.response.get("Error",{}).get("Code")
            if code not in ("404","NoSuchKey","NotFound"):
                stop("S3_DESTINATION_HEAD_FAILED")
            head_before=None
            existed=False
        put=None
        if not existed:
            try:
                import base64
                put=s3.put_object(Bucket=BUCKET,Key=KEY,ExpectedBucketOwner=ACCOUNT,
                    Body=raw,ContentLength=SIZE,ContentType="application/zip",
                    IfNoneMatch="*",ChecksumSHA256=base64.b64encode(bytes.fromhex(SHA)).decode("ascii"),
                    Metadata={"campaign-id":"lambda-granular-v3-capture-r10",
                        "github-run-id":str(RUN),"github-artifact-id":str(ARTIFACT),"sha256":SHA})
            except Exception:
                # Conditional PUT is never retried. Reconcile ambiguous completion with HEAD only.
                try:
                    head_before=s3.head_object(Bucket=BUCKET,Key=KEY,ExpectedBucketOwner=ACCOUNT)
                except Exception:
                    stop("S3_PUT_AMBIGUOUS_REQUIRES_RECONCILIATION")
                if head_before.get("ContentLength")!=SIZE:
                    stop("S3_PUT_AMBIGUOUS_REQUIRES_RECONCILIATION")
                existed=True
        head=s3.head_object(Bucket=BUCKET,Key=KEY,ExpectedBucketOwner=ACCOUNT)
        if head.get("ContentLength")!=SIZE:
            stop("S3_HEAD_SIZE_MISMATCH")
        if put is not None and put.get("ETag") and head.get("ETag")!=put["ETag"]:
            stop("S3_PUT_HEAD_ETAG_MISMATCH")
        get_args={"Bucket":BUCKET,"Key":KEY,"ExpectedBucketOwner":ACCOUNT,"IfMatch":head["ETag"]}
        if head.get("VersionId") is not None:
            get_args["VersionId"]=head["VersionId"]
        response=s3.get_object(**get_args)
        if response.get("ETag")!=head.get("ETag") or response.get("VersionId")!=head.get("VersionId"):
            response["Body"].close()
            stop("S3_GET_HEAD_IDENTITY_MISMATCH")
        digest=hashlib.sha256()
        count=0
        try:
            while True:
                block=response["Body"].read(65536)
                if not block:
                    break
                count+=len(block)
                if count>SIZE:
                    stop("S3_GET_OVERLONG")
                digest.update(block)
        finally:
            response["Body"].close()
        actual=digest.hexdigest()
        if count!=SIZE or actual!=SHA:
            stop("S3_FULL_GET_BYTES_OR_SHA_MISMATCH")
        proof={"schema":"phase-b-diagnostic-s3-preservation-v1",
            "status":"EXISTING_OBJECT_RECONCILED_FULL_GET_VERIFIED" if existed else "PRESERVED_AND_FULL_GET_VERIFIED",
            "created_utc":now.isoformat(),"github_artifact_id":ARTIFACT,"github_run_id":RUN,
            "github_artifact_sha256":SHA,"bucket":BUCKET,"key":KEY,"bytes":SIZE,
            "sha256":SHA,"cache_path":CACHE.name,"cache_receipt_sha256":hashlib.sha256(CACHE_RECEIPT.read_bytes()).hexdigest(),
            "etag":head.get("ETag"),"version_id":head.get("VersionId"),
            "checksum_sha256":head.get("ChecksumSHA256"),
            "put_etag":put.get("ETag") if put else None,
            "put_request_id":put.get("ResponseMetadata",{}).get("RequestId") if put else None,
            "head_request_id":head.get("ResponseMetadata",{}).get("RequestId"),
            "get_request_id":response.get("ResponseMetadata",{}).get("RequestId"),
            "get_bytes":count,"get_sha256":actual,"caller_arn":who["Arn"],
            "expected_bucket_owner":ACCOUNT,"sdk_total_max_attempts":1,
            "if_none_match":"*" if put else None,"source":"verified_bounded_local_cache",
            "urls_or_credentials_persisted":False,"lambda_invoked":False,"campaign_admission":False}
        OUT.write_text(json.dumps(proof,sort_keys=True,indent=2)+"\n",encoding="utf-8")
        STARTED.unlink()
    finally:
        fetcher._REFRESH_THRESHOLD=threshold
    print(proof["status"])

if __name__=="__main__":
    main()
