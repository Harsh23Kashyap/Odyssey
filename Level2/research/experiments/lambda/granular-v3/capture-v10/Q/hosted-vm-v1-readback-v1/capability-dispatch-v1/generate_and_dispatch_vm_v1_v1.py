#!/usr/bin/env python3
"""Generate one short-lived vm-v1 S3 GET capability and dispatch the reviewed workflow once.

Default mode is a local, network-free candidate check. --execute requires a separate
root-issued dispatch review and the exact reviewed readback-review SHA. This file never
prints or persists the presigned URL or AWS credential values.
"""
from __future__ import annotations

import argparse
import base64
import datetime as dt
import hashlib
import importlib.metadata
import importlib.util
import json
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys
import time
from typing import Any, Callable
import urllib.parse

CAP = Path(__file__).resolve().parents[3]
REPO = CAP.parents[5]
HERE = Path(__file__).resolve().parent
PLAN_REL = "Q/hosted-vm-v1-readback-v1/capability-dispatch-v1/dispatch-plan-v1.json"
DISPATCH_REVIEW_REL = "Q/hosted-vm-v1-readback-v1/capability-dispatch-v1/root-dispatch-review-v3.json"
SCRIPT_REL = "Q/hosted-vm-v1-readback-v1/capability-dispatch-v1/generate_and_dispatch_vm_v1_v1.py"
TEST_REL = "Q/hosted-vm-v1-readback-v1/capability-dispatch-v1/test_generate_and_dispatch_vm_v1.py"
READBACK_REVIEW_REL = "Q/hosted-vm-v1-readback-v1/root-review-v1.json"
READBACK_MANIFEST_REL = "Q/hosted-vm-v1-readback-v1/candidate-manifest-v1.json"
WORKFLOW_REL = ".github/workflows/edinburgh-granular-v3-native-package-retention.yml"
WORKFLOW_BODY_REL = "Q/hosted-vm-v1-readback-v1/workflow_hosted_vm_v1_readback_candidate.yml"
REPOSITORY = "Harsh23Kashyap/Odyssey"
BRANCH = "codex/lambda-granular-v3-r10"
WORKFLOW_ID = 408424526
ROOT_REVIEW_SHA = "a8e3d061568fb54788da8287348c5221fedcea9213fe955cbe0f8594a0e05d6e"
BUCKET = "harsh-lambda-full-v1-356764711652"
KEY = "campaigns/lambda-granular-v3-capture-r10/qualification-historical-failed-archive-v1/aac6d308030dbfd1f2535fb9f6da65518d61136630730ec12e0f4c305e56a9ca/vm-cache-blocks-v1.tar.gz"
OBJECT_BYTES = 1_106_058_866
OBJECT_SHA256 = "aac6d308030dbfd1f2535fb9f6da65518d61136630730ec12e0f4c305e56a9ca"
ETAG = '"747fe0d080fba2d13abf891e18175979"'
PUT_CHECKSUM_SHA256 = "qsbTCAMNv9HyU1+59tplUY1hE2Ywcw7BLg9MMF5Wqco="
BUCKET_NAME = "harsh-lambda-full-v1-356764711652"
OWNER = "356764711652"
REGION = "us-west-1"
PROFILE = "edinburgh-shyam"
ACCOUNT = "356764711652"
PRINCIPAL_ARN = "arn:aws:iam::356764711652:user/harsh"
SECRET_NAME = "VM_V1_PRESIGNED_GET_URL"
EXPECTED_HOST = "harsh-lambda-full-v1-356764711652.s3.us-west-1.amazonaws.com"
SDK_VERSIONS = {"boto3": "1.43.103", "botocore": "1.43.103"}
URL_MAX_AGE_SECONDS = 300
URL_EXPIRES_SECONDS = 900
STAGE_BUDGET_CHECK_SECONDS = 240
AWS_CONNECT_TIMEOUT_SECONDS = 10
AWS_READ_TIMEOUT_SECONDS = 30
GH_TIMEOUT_SECONDS = 20
MAX_LOCAL_PROOF_BYTES = 2 * 1024 * 1024

class CandidateFailure(RuntimeError):
    def __init__(self, code: str, *, step: str | None = None):
        super().__init__(code)
        self.code = code
        self.step = step


def need(condition: bool, code: str, *, step: str | None = None) -> None:
    if not condition:
        raise CandidateFailure(code, step=step)


def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def safe_bytes(root: Path, relative: str, max_bytes: int = MAX_LOCAL_PROOF_BYTES) -> bytes:
    rel = PurePosixPath(relative)
    need(bool(rel.parts) and not rel.is_absolute() and ".." not in rel.parts, "UNSAFE_LOCAL_PATH")
    base = root.resolve()
    path = base
    for part in rel.parts:
        path = path / part
        need(not path.is_symlink(), "SYMLINK_LOCAL_PATH")
    try:
        path.resolve(strict=True).relative_to(base)
    except (OSError, ValueError):
        raise CandidateFailure("LOCAL_FILE_MISSING_OR_ESCAPES") from None
    st = path.lstat()
    need(path.is_file() and st.st_size <= max_bytes, "LOCAL_FILE_TYPE_OR_SIZE")
    raw = path.read_bytes()
    need(len(raw) == st.st_size and len(raw) <= max_bytes, "LOCAL_FILE_CHANGED_OR_OVERSIZE")
    return raw


def json_object(raw: bytes, code: str) -> dict[str, Any]:
    try:
        value = json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise CandidateFailure(code) from None
    need(isinstance(value, dict), code)
    return value


def verify_file_ref(root: Path, ref: Any, expected_path: str) -> bytes:
    need(isinstance(ref, dict) and ref.get("path") == expected_path, "REVIEWED_PATH_MISMATCH")
    raw = safe_bytes(root, expected_path)
    need(ref.get("bytes") == len(raw) and ref.get("sha256") == sha(raw), "REVIEWED_FILE_HASH_MISMATCH")
    return raw


def readback_policy_module():
    path = CAP / "Q/hosted-vm-v1-readback-v1/stream_vm_v1_signed_get.py"
    spec = importlib.util.spec_from_file_location("vm_v1_readback_policy_for_dispatch", path)
    need(spec is not None and spec.loader is not None, "READBACK_POLICY_IMPORT")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    try:
        spec.loader.exec_module(module)
    except Exception:
        raise CandidateFailure("READBACK_POLICY_IMPORT") from None
    return module


def load_plan() -> tuple[dict[str, Any], bytes, dict[str, Any]]:
    raw = safe_bytes(CAP, PLAN_REL)
    plan = json_object(raw, "DISPATCH_PLAN_INVALID")
    need(plan.get("schema") == "vm-v1-capability-dispatch-plan-v1" and
         plan.get("schema_version") == 1 and
         plan.get("status") == "CANDIDATE_REQUIRES_ROOT_REVIEW_NOT_AUTHORIZED", "DISPATCH_PLAN_STATUS")
    need(plan.get("repository") == REPOSITORY and plan.get("branch") == BRANCH and
         plan.get("workflow_id") == WORKFLOW_ID and plan.get("campaign_id") == "lambda-granular-v3-capture-r10",
         "DISPATCH_PLAN_CAMPAIGN_BINDING")
    need(plan.get("aws") == {"profile":PROFILE,"account_id":ACCOUNT,"principal_arn":PRINCIPAL_ARN,
         "region":REGION,"expected_bucket_owner":OWNER,"sdk_versions":SDK_VERSIONS,"max_attempts_per_call":1},
         "DISPATCH_PLAN_AWS_BINDING")
    obj = plan.get("object", {})
    need(obj == {"object_id":"vm-v1","bucket":BUCKET_NAME,"key":KEY,"bytes":OBJECT_BYTES,
         "sha256":OBJECT_SHA256,"etag":ETAG,"version_id":None,"put_checksum_sha256":PUT_CHECKSUM_SHA256},
         "DISPATCH_PLAN_OBJECT_BINDING")
    presign = plan.get("presigned_get", {})
    need(presign.get("method")=="GET" and presign.get("host")==EXPECTED_HOST and
         presign.get("addressing_style")=="virtual" and presign.get("expires_seconds")==URL_EXPIRES_SECONDS and
         presign.get("maximum_age_at_dispatch_seconds")==URL_MAX_AGE_SECONDS and
         presign.get("required_signed_headers")==["host","if-match","x-amz-expected-bucket-owner"] and
         presign.get("response_content_encoding")=="identity", "DISPATCH_PLAN_PRESIGN_BINDING")
    limits=plan.get("limits",{})
    need(limits.get("sts_calls_max")==1 and limits.get("s3_head_calls_max")==1 and
         limits.get("presign_operations_max")==1 and limits.get("secret_set_attempts_max")==1 and
         limits.get("workflow_dispatch_attempts_max")==1 and limits.get("github_read_calls_max")==4 and
         limits.get("no_retry_on_uncertain_dispatch") is True and
         limits.get("stage_budget_check_seconds")==STAGE_BUDGET_CHECK_SECONDS and
         limits.get("url_printed_or_persisted") is False and limits.get("aws_secret_values_printed_or_persisted") is False and
         limits.get("put") is False and limits.get("get_object") is False and limits.get("head_only") is True and
         limits.get("delete") is False and limits.get("lambda_invocation") is False and
         limits.get("reserve_access") is False and limits.get("qualification_claim") is False,
         "DISPATCH_PLAN_SCOPE_OR_LIMITS")
    review_ref=plan.get("readback",{}).get("readback_review")
    need(review_ref=={"path":READBACK_REVIEW_REL,"bytes":review_ref.get("bytes") if isinstance(review_ref,dict) else None,
                      "sha256":ROOT_REVIEW_SHA}, "DISPATCH_PLAN_READBACK_REVIEW_REF")
    for name,path in (("manifest",READBACK_MANIFEST_REL),("registered_workflow",WORKFLOW_REL),
                      ("workflow_candidate_body",WORKFLOW_BODY_REL)):
        ref=plan.get("readback",{}).get(name)
        verify_file_ref(REPO if name=="registered_workflow" else CAP,ref,path)
    manifest_raw=verify_file_ref(CAP,plan["readback"]["manifest"],READBACK_MANIFEST_REL)
    manifest=json_object(manifest_raw,"READBACK_MANIFEST_INVALID")
    manifest_obj=manifest.get("object",{})
    need(manifest.get("workflow_id")==WORKFLOW_ID and
         all(manifest_obj.get(k)==obj.get(k) for k in ("object_id","bucket","key","bytes","sha256","etag","version_id","put_checksum_sha256")) and
         manifest_obj.get("expected_bucket_owner")==OWNER,
         "READBACK_MANIFEST_NOT_BOUND")
    review_raw=verify_file_ref(CAP,review_ref,READBACK_REVIEW_REL)
    need(sha(review_raw)==ROOT_REVIEW_SHA,"READBACK_REVIEW_PLAN_SHA_MISMATCH")
    review=json_object(review_raw,"READBACK_REVIEW_INVALID")
    need(review.get("status")=="ROOT_APPROVED_HOSTED_VM_V1_READBACK" and review.get("workflow_id")==WORKFLOW_ID and
         review.get("repository")==REPOSITORY and review.get("branch")==BRANCH and
         review.get("get_only_authorized") is True and review.get("put_authorized") is False and
         review.get("head_authorized") is False and review.get("delete_authorized") is False,
         "READBACK_REVIEW_NOT_APPROVED_OR_SCOPE")
    reviewed=review.get("reviewed_files",{})
    need(reviewed.get("workflow",{}).get("path")==WORKFLOW_REL and
         reviewed.get("workflow",{}).get("sha256")==plan["readback"]["registered_workflow"]["sha256"] and
         reviewed.get("candidate_workflow_body",{}).get("path")==WORKFLOW_BODY_REL and
         reviewed.get("candidate_workflow_body",{}).get("sha256")==plan["readback"]["workflow_candidate_body"]["sha256"],
         "READBACK_REVIEW_WORKFLOW_HASH_BINDING")
    need(plan["readback"]["registered_workflow"]["sha256"]==plan["readback"]["workflow_candidate_body"]["sha256"],
         "CANDIDATE_AND_REGISTERED_WORKFLOW_DIFFER")
    policy=readback_policy_module()
    try:
        verified, _ = policy.validate_review(ROOT_REVIEW_SHA)
    except Exception:
        raise CandidateFailure("READBACK_POLICY_VALIDATION") from None
    need(verified.get("status")=="ROOT_APPROVED_HOSTED_VM_V1_READBACK","READBACK_POLICY_NOT_APPROVED")
    return plan,raw,review


def validate_dispatch_review(review_sha256: str, plan_raw: bytes, readback_review: dict[str, Any]) -> dict[str, Any]:
    raw=safe_bytes(CAP,DISPATCH_REVIEW_REL)
    need(len(review_sha256)==64 and sha(raw)==review_sha256,"DISPATCH_REVIEW_SHA_MISMATCH")
    review=json_object(raw,"DISPATCH_REVIEW_INVALID")
    need(review.get("schema")=="vm-v1-capability-dispatch-root-review-v1" and
         review.get("status")=="ROOT_APPROVED_SINGLE_CAPABILITY_AND_DISPATCH","DISPATCH_REVIEW_NOT_APPROVED")
    need(review.get("repository")==REPOSITORY and review.get("branch")==BRANCH and
         review.get("workflow_id")==WORKFLOW_ID and review.get("readback_review_sha256")==ROOT_REVIEW_SHA,
         "DISPATCH_REVIEW_TARGET_BINDING")
    published=review.get("published_head_sha","")
    need(isinstance(published,str) and len(published)==40 and all(c in "0123456789abcdef" for c in published),
         "DISPATCH_REVIEW_PUBLISHED_HEAD")
    need(review.get("limits")=={"sts_calls_max":1,"s3_head_calls_max":1,"presign_operations_max":1,
         "github_read_calls_max":4,"secret_set_attempts_max":1,"workflow_dispatch_attempts_max":1,
         "stage_budget_check_seconds":240,"url_expires_seconds":900,"url_max_age_at_dispatch_seconds":300,
         "url_or_signature_persisted":False},"DISPATCH_REVIEW_LIMITS")
    need(review.get("authorization")=={"aws_identity_and_head":True,"set_repository_secret":True,
         "single_manual_dispatch":True,"retry_uncertain_dispatch":False,"local_archive_write":False,
         "put":False,"get_object":False,"delete":False,"lambda_invocation":False,
         "reserve_access":False,"campaign_qualification":False}, "DISPATCH_REVIEW_AUTHORIZATION_SCOPE")
    refs=review.get("reviewed_files",{})
    required=(("plan",CAP,PLAN_REL,plan_raw),
              ("script",CAP,SCRIPT_REL,safe_bytes(CAP,SCRIPT_REL)),
              ("tests",CAP,TEST_REL,safe_bytes(CAP,TEST_REL)),
              ("readback_review",CAP,READBACK_REVIEW_REL,safe_bytes(CAP,READBACK_REVIEW_REL)),
              ("manifest",CAP,READBACK_MANIFEST_REL,safe_bytes(CAP,READBACK_MANIFEST_REL)),
              ("workflow",REPO,WORKFLOW_REL,safe_bytes(REPO,WORKFLOW_REL)),
              ("workflow_candidate_body",CAP,WORKFLOW_BODY_REL,safe_bytes(CAP,WORKFLOW_BODY_REL)))
    for key,root,path,body in required:
        ref=refs.get(key)
        need(isinstance(ref,dict) and ref.get("path")==path and ref.get("bytes")==len(body) and
             ref.get("sha256")==sha(body),"DISPATCH_REVIEW_FILE_PIN_"+key.upper())
    need(readback_review.get("status")=="ROOT_APPROVED_HOSTED_VM_V1_READBACK","DISPATCH_REVIEW_READBACK_STATUS")
    return review


def validate_identity(identity: dict[str, Any]) -> None:
    need(identity.get("Account")==ACCOUNT and identity.get("Arn")==PRINCIPAL_ARN,
         "AWS_CALLER_IDENTITY_MISMATCH",step="sts")


def validate_head_response(head: dict[str, Any]) -> dict[str, Any]:
    meta=head.get("ResponseMetadata",{})
    need(meta.get("HTTPStatusCode")==200 and head.get("ContentLength")==OBJECT_BYTES and
         head.get("ETag")==ETAG and head.get("VersionId") in (None,"null"),
         "S3_HEAD_OBJECT_MISMATCH",step="s3_head")
    request_id=meta.get("RequestId")
    need(isinstance(request_id,str) and request_id,"S3_HEAD_REQUEST_ID_MISSING",step="s3_head")
    return {"http_status":meta["HTTPStatusCode"],"request_id":request_id,"etag":head["ETag"],
            "bytes":head["ContentLength"],"version_id":head.get("VersionId")}


def get_params() -> dict[str, Any]:
    return {"Bucket":BUCKET_NAME,"Key":KEY,"IfMatch":ETAG,"ExpectedBucketOwner":OWNER,
            "ResponseContentEncoding":"identity"}


def make_capability(s3: Any, head: dict[str, Any], *, now: dt.datetime | None = None) -> tuple[str, dict[str, Any]]:
    head_proof=validate_head_response(head)
    url=s3.generate_presigned_url("get_object",Params=get_params(),ExpiresIn=URL_EXPIRES_SECONDS,HttpMethod="GET")
    policy=readback_policy_module()
    try:
        scope=policy.validate_presigned_url(url,now=now)
    except Exception:
        raise CandidateFailure("PRESIGNED_CAPABILITY_SCOPE_OR_FRESHNESS") from None
    need(scope.get("host")==EXPECTED_HOST and scope.get("region")==REGION and
         scope.get("expires_seconds")==URL_EXPIRES_SECONDS and scope.get("age_seconds")<=URL_MAX_AGE_SECONDS and
         scope.get("signed_header_names")==["host","if-match","x-amz-expected-bucket-owner"],
         "PRESIGNED_CAPABILITY_CONTRACT")
    return url,{"head":head_proof,"url_scope":scope}


def gh_environment() -> dict[str, str]:
    env=os.environ.copy()
    env.pop("GH_DEBUG",None)
    env["GH_PROMPT_DISABLED"]="1"
    env["GH_NO_UPDATE_NOTIFIER"]="1"
    env["GH_PAGER"]="cat"
    return env


def gh_call(args: list[str], *, input_bytes: bytes | None = None,
            timeout: int = GH_TIMEOUT_SECONDS, runner: Callable[..., Any] = subprocess.run) -> Any:
    return runner(["gh",*args],input=input_bytes,capture_output=True,text=input_bytes is None,
                  timeout=timeout,check=False,env=gh_environment())


def secret_set_command() -> list[str]:
    return ["secret","set",SECRET_NAME,"--repo",REPOSITORY]


def set_secret_once(url: str, state: dict[str, Any], *, runner: Callable[..., Any] = subprocess.run,
                    on_attempt: Callable[[], None] | None = None) -> None:
    need(state["counts"]["secret_set_attempts"]==0,"SECRET_SET_ALREADY_ATTEMPTED")
    argv=["gh",*secret_set_command()]
    need(url.encode() not in " ".join(argv).encode(),"URL_IN_SECRET_SET_ARGV")
    state["counts"]["secret_set_attempts"]=1
    if on_attempt is not None: on_attempt()
    try:
        result=gh_call(secret_set_command(),input_bytes=url.encode("utf-8"),runner=runner)
    except subprocess.TimeoutExpired:
        state["github_secret_status"]="UNKNOWN_TIMEOUT"
        raise CandidateFailure("SECRET_SET_OUTCOME_UNKNOWN",step="github_secret") from None
    except Exception:
        state["github_secret_status"]="UNKNOWN_ERROR"
        raise CandidateFailure("SECRET_SET_OUTCOME_UNKNOWN",step="github_secret") from None
    if result.returncode!=0:
        state["github_secret_status"]="FAILED_OR_UNKNOWN"
        raise CandidateFailure("SECRET_SET_FAILED_OR_UNKNOWN",step="github_secret")
    state["github_secret_status"]="SET_ONCE"


def dispatch_command(readback_review_sha256: str) -> list[str]:
    endpoint=f"repos/{REPOSITORY}/actions/workflows/{WORKFLOW_ID}/dispatches"
    return ["api","--method","POST","--field",f"ref={BRANCH}","--field",
            f"inputs[root_review_sha256]={readback_review_sha256}",endpoint]


def dispatch_once(state: dict[str, Any], readback_review_sha256: str, *, runner: Callable[..., Any] = subprocess.run,
                  on_attempt: Callable[[], None] | None = None) -> None:
    need(state["counts"]["dispatch_attempts"]==0,"DISPATCH_ALREADY_ATTEMPTED")
    state["counts"]["dispatch_attempts"]=1
    if on_attempt is not None: on_attempt()
    try:
        result=gh_call(dispatch_command(readback_review_sha256),runner=runner)
    except subprocess.TimeoutExpired:
        state["dispatch_outcome"]="UNKNOWN_TIMEOUT_NO_RETRY"
        raise CandidateFailure("DISPATCH_OUTCOME_UNKNOWN_NO_RETRY",step="github_dispatch") from None
    except Exception:
        state["dispatch_outcome"]="UNKNOWN_ERROR_NO_RETRY"
        raise CandidateFailure("DISPATCH_OUTCOME_UNKNOWN_NO_RETRY",step="github_dispatch") from None
    if result.returncode!=0:
        state["dispatch_outcome"]="REJECTED_OR_UNKNOWN_NO_RETRY"
        raise CandidateFailure("DISPATCH_FAILED_OR_UNKNOWN_NO_RETRY",step="github_dispatch")
    state["dispatch_outcome"]="REQUEST_ACCEPTED_NOT_RUN_COMPLETION"


def github_read(runner: Callable[..., Any], endpoint: str, jq: str, on_attempt: Callable[[], None] | None = None) -> bytes:
    if on_attempt is not None: on_attempt()
    result=gh_call(["api","--jq",jq,endpoint],runner=runner)
    need(result.returncode==0,"GITHUB_READ_FAILED",step="github_read")
    raw=result.stdout if isinstance(result.stdout,bytes) else str(result.stdout).encode()
    need(0<len(raw)<=MAX_LOCAL_PROOF_BYTES,"GITHUB_READ_SIZE")
    return raw.strip()


def github_content(runner: Callable[..., Any], path: str, ref: str, on_attempt: Callable[[], None] | None = None) -> bytes:
    quoted_path="/".join(urllib.parse.quote(part,safe="") for part in path.split("/"))
    endpoint=f"repos/{REPOSITORY}/contents/{quoted_path}?ref={urllib.parse.quote(ref,safe='')}"
    encoded=github_read(runner,endpoint,".content",on_attempt)
    try:
        raw=base64.b64decode(encoded,validate=False)
    except Exception:
        raise CandidateFailure("GITHUB_CONTENT_BASE64_INVALID",step="github_read") from None
    need(len(raw)<=MAX_LOCAL_PROOF_BYTES,"GITHUB_CONTENT_SIZE")
    return raw


def verify_published_sources(review: dict[str, Any], root_review_raw: bytes,
                             workflow_raw: bytes, *, runner: Callable[..., Any] = subprocess.run,
                             on_attempt: Callable[[], None] | None = None) -> dict[str, Any]:
    expected=review["published_head_sha"]
    branch_ref=urllib.parse.quote(BRANCH,safe="")
    remote_head=github_read(runner,f"repos/{REPOSITORY}/commits/{branch_ref}",".sha",on_attempt).decode().strip().strip('"')
    need(remote_head==expected,"PUBLISHED_HEAD_MISMATCH",step="github_read")
    remote_workflow=github_content(runner,WORKFLOW_REL,expected,on_attempt)
    remote_review=github_content(runner,CAP.relative_to(REPO).as_posix()+"/"+READBACK_REVIEW_REL,expected,on_attempt)
    need(remote_workflow==workflow_raw,"PUBLISHED_WORKFLOW_BYTES_MISMATCH",step="github_read")
    need(remote_review==root_review_raw,"PUBLISHED_READBACK_REVIEW_BYTES_MISMATCH",step="github_read")
    return {"branch_head_sha":remote_head,"workflow_sha256":sha(remote_workflow),
            "readback_review_sha256":sha(remote_review),"dispatch_review_readback":"LOCAL_SHA_PINNED_REVIEW",
            "bytes_verified":True}


def local_checkout_head() -> dict[str, str]:
    branch=subprocess.run(["git","-C",str(REPO),"branch","--show-current"],capture_output=True,text=True,timeout=5,check=False)
    head=subprocess.run(["git","-C",str(REPO),"rev-parse","HEAD"],capture_output=True,text=True,timeout=5,check=False)
    need(branch.returncode==0 and branch.stdout.strip()==BRANCH,"LOCAL_BRANCH_MISMATCH",step="git_local")
    need(head.returncode==0 and re.fullmatch(r"[0-9a-f]{40}",head.stdout.strip()) is not None,
         "LOCAL_HEAD_INVALID",step="git_local")
    return {"branch":branch.stdout.strip(),"head_sha":head.stdout.strip()}


def sdk_versions() -> dict[str, str]:
    try:
        versions={name:importlib.metadata.version(name) for name in SDK_VERSIONS}
    except importlib.metadata.PackageNotFoundError:
        raise CandidateFailure("PINNED_AWS_SDK_MISSING",step="sdk") from None
    need(versions==SDK_VERSIONS,"PINNED_AWS_SDK_VERSION_MISMATCH",step="sdk")
    return versions


def aws_session_factory() -> tuple[Any, Any, Any, dict[str, str]]:
    versions=sdk_versions()
    try:
        import boto3
        from botocore.config import Config
        session=boto3.session.Session(profile_name=PROFILE,region_name=REGION)
        need(session.profile_name==PROFILE and session.region_name==REGION,"AWS_SESSION_PROFILE_REGION",step="sdk")
        cfg=Config(connect_timeout=AWS_CONNECT_TIMEOUT_SECONDS,read_timeout=AWS_READ_TIMEOUT_SECONDS,
                   retries={"total_max_attempts":1,"mode":"standard"})
        sts=session.client("sts",region_name=REGION,config=cfg)
        s3=session.client("s3",region_name=REGION,config=Config(connect_timeout=AWS_CONNECT_TIMEOUT_SECONDS,
                   read_timeout=AWS_READ_TIMEOUT_SECONDS,retries={"total_max_attempts":1,"mode":"standard"},
                   signature_version="s3v4",s3={"addressing_style":"virtual"}))
    except CandidateFailure:
        raise
    except Exception:
        raise CandidateFailure("AWS_SESSION_INITIALIZATION_FAILED",step="sdk") from None
    return session,sts,s3,versions


def aws_identity(sts: Any) -> dict[str, Any]:
    try:
        response=sts.get_caller_identity()
    except Exception:
        raise CandidateFailure("STS_CALL_FAILED",step="sts") from None
    validate_identity(response)
    meta=response.get("ResponseMetadata",{})
    need(meta.get("HTTPStatusCode")==200 and isinstance(meta.get("RequestId"),str) and meta.get("RequestId"),
         "STS_RESPONSE_METADATA_INVALID",step="sts")
    return {"account":response.get("Account"),"arn":response.get("Arn"),
            "request_id":meta.get("RequestId"),"http_status":meta.get("HTTPStatusCode")}


def s3_head(s3: Any) -> dict[str, Any]:
    try:
        response=s3.head_object(Bucket=BUCKET_NAME,Key=KEY,ExpectedBucketOwner=OWNER)
    except Exception:
        raise CandidateFailure("S3_HEAD_CALL_FAILED",step="s3_head") from None
    return validate_head_response(response)


def atomic_json(path: Path, value: dict[str, Any], *, exclusive: bool=False) -> None:
    raw=(json.dumps(value,sort_keys=True,indent=2)+"\n").encode()
    need(len(raw)<=MAX_LOCAL_PROOF_BYTES,"RECEIPT_SIZE_CAP")
    path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_name(path.name+".tmp")
    fd=os.open(tmp,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    try:
        with os.fdopen(fd,"wb") as f:
            f.write(raw);f.flush();os.fsync(f.fileno())
        if exclusive:
            need(not path.exists() and not path.is_symlink(),"RECEIPT_ALREADY_EXISTS")
        os.replace(tmp,path)
        try:
            dfd=os.open(path.parent,os.O_RDONLY)
            try: os.fsync(dfd)
            finally: os.close(dfd)
        except OSError: pass
    finally:
        try: tmp.unlink()
        except FileNotFoundError: pass


def receipt_dir(raw: str) -> Path:
    base=(CAP/"Q/hosted-vm-v1-readback-v1/capability-dispatch-v1/execution-v1").resolve()
    p=Path(raw); p=p if p.is_absolute() else CAP/p
    try: p.resolve().relative_to(base)
    except ValueError: raise CandidateFailure("RECEIPT_DIR_OUTSIDE_CANDIDATE") from None
    need(not p.is_symlink() and not p.exists(),"RECEIPT_DIR_EXISTS_OR_SYMLINK")
    p.mkdir(parents=True,mode=0o700)
    return p


def start_state(review_sha256: str, dispatch_review_sha256: str) -> dict[str, Any]:
    return {"schema":"vm-v1-capability-dispatch-execution-v1","campaign_id":"lambda-granular-v3-capture-r10",
            "status":"STARTED","repository":REPOSITORY,"branch":BRANCH,"workflow_id":WORKFLOW_ID,
            "readback_review_sha256":review_sha256,"dispatch_review_sha256":dispatch_review_sha256,
            "object":{"object_id":"vm-v1","bucket":BUCKET_NAME,"key":KEY,"bytes":OBJECT_BYTES,
                      "sha256":OBJECT_SHA256,"etag":ETAG,"expected_bucket_owner":OWNER},
            "counts":{"github_reads":0,"sts_calls":0,"s3_head_calls":0,"presign_operations":0,
                      "secret_set_attempts":0,"dispatch_attempts":0},
            "limits":{"url_or_signature_persisted":False,"aws_credentials_persisted":False,
                      "url_max_age_seconds":URL_MAX_AGE_SECONDS,"url_expires_seconds":URL_EXPIRES_SECONDS,
                      "stage_budget_check_seconds":STAGE_BUDGET_CHECK_SECONDS,"no_retry_on_uncertain_dispatch":True},
            "started_utc":dt.datetime.now(dt.timezone.utc).isoformat(),"started_monotonic_ns":time.monotonic_ns(),
            "monotonic_clock":{"implementation":time.get_clock_info("monotonic").implementation,
                                "domain":"process_local_only"}}


def check_stage_budget(budget_end: float, state: dict[str, Any], step: str) -> None:
    """Check a cumulative stage budget between calls; per-call socket/process timeouts bound calls."""
    if time.monotonic()>budget_end:
        state["stage_budget_exceeded_at_step"]=step
        raise CandidateFailure("STAGE_BUDGET_240S_EXCEEDED",step=step)


def execute(readback_review_sha256: str, dispatch_review_sha256: str, receipt: Path) -> dict[str, Any]:
    plan,plan_raw,readback_review=load_plan()
    need(readback_review_sha256==ROOT_REVIEW_SHA,"READBACK_REVIEW_INPUT_MISMATCH")
    dispatch_review=validate_dispatch_review(dispatch_review_sha256,plan_raw,readback_review)
    budget_end=time.monotonic()+STAGE_BUDGET_CHECK_SECONDS
    state=start_state(readback_review_sha256,dispatch_review_sha256)
    atomic_json(receipt/"STARTED.json",state,exclusive=True)
    atomic_json(receipt/"progress.json",state)
    try:
        local=local_checkout_head()
        need(local["head_sha"]==dispatch_review["published_head_sha"],"LOCAL_HEAD_NOT_REVIEWED_PUBLISHED_HEAD",step="git_local")
        workflow_raw=safe_bytes(REPO,WORKFLOW_REL)
        readback_raw=safe_bytes(CAP,READBACK_REVIEW_REL)
        need(sha(readback_raw)==readback_review_sha256,"READBACK_REVIEW_CHANGED")
        state["local_checkout"]=local
        state["steps"]={"local_identity":"VERIFIED"}
        atomic_json(receipt/"progress.json",state)
        check_stage_budget(budget_end,state,"github_published_read")
        def github_read_attempt() -> None:
            state["counts"]["github_reads"]+=1
            atomic_json(receipt/"progress.json",state)
        published=verify_published_sources(dispatch_review,readback_raw,workflow_raw,
                                            on_attempt=github_read_attempt)
        state["published"]=published;state["steps"]["published_files"]="EXACT_BYTES_VERIFIED"
        atomic_json(receipt/"progress.json",state)
        check_stage_budget(budget_end,state,"sdk_identity")
        versions=sdk_versions()
        _,sts,s3,_=aws_session_factory()
        state["counts"]["sts_calls"]=1
        atomic_json(receipt/"progress.json",state)
        identity=aws_identity(sts)
        state["aws_identity"]={**identity,"profile":PROFILE,"region":REGION,"sdk_versions":versions}
        state["steps"]["aws_identity"]="VERIFIED"
        atomic_json(receipt/"progress.json",state)
        check_stage_budget(budget_end,state,"s3_head")
        state["counts"]["s3_head_calls"]=1
        atomic_json(receipt/"progress.json",state)
        head=s3_head(s3)
        state["s3_head"]=head;state["steps"]["s3_head"]="EXPECTED_OWNER_SIZE_ETAG_VERIFIED"
        atomic_json(receipt/"progress.json",state)
        check_stage_budget(budget_end,state,"presign")
        state["counts"]["presign_operations"]=1
        atomic_json(receipt/"progress.json",state)
        url,capability=make_capability(s3,{"ContentLength":head["bytes"],"ETag":head["etag"],
            "VersionId":head["version_id"],"ResponseMetadata":{"HTTPStatusCode":head["http_status"],"RequestId":head["request_id"]}})
        state["capability"]={"status":"CREATED_IN_MEMORY_ONLY","expires_seconds":URL_EXPIRES_SECONDS,
            "url_scope":capability["url_scope"],"url_or_signature_persisted":False}
        atomic_json(receipt/"progress.json",state)
        check_stage_budget(budget_end,state,"github_secret_set")
        set_secret_once(url,state,on_attempt=lambda:atomic_json(receipt/"progress.json",state))
        atomic_json(receipt/"progress.json",state)
        # Recheck at the last possible moment; the workflow independently rejects a stale URL before GET.
        policy=readback_policy_module()
        try: scope=policy.validate_presigned_url(url)
        except Exception: raise CandidateFailure("PRESIGNED_CAPABILITY_STALE_BEFORE_DISPATCH",step="capability") from None
        need(scope.get("age_seconds")<=URL_MAX_AGE_SECONDS,"PRESIGNED_CAPABILITY_STALE_BEFORE_DISPATCH",step="capability")
        # Recheck the mutable branch head after secret update, immediately before the one dispatch attempt.
        check_stage_budget(budget_end,state,"github_final_head_check")
        final_head=github_read(subprocess.run,f"repos/{REPOSITORY}/commits/{urllib.parse.quote(BRANCH,safe='')}",".sha",github_read_attempt).decode().strip().strip('"')
        need(final_head==dispatch_review["published_head_sha"],"PUBLISHED_HEAD_MOVED_BEFORE_DISPATCH",step="github_read")
        state["published"]["final_head_check_sha"]=final_head
        # Validate again after the last network call, immediately before the one dispatch.
        try: final_scope=policy.validate_presigned_url(url)
        except Exception: raise CandidateFailure("PRESIGNED_CAPABILITY_STALE_BEFORE_DISPATCH",step="capability") from None
        need(final_scope.get("age_seconds")<=URL_MAX_AGE_SECONDS,"PRESIGNED_CAPABILITY_STALE_BEFORE_DISPATCH",step="capability")
        state["capability"]["age_seconds_before_dispatch"]=final_scope["age_seconds"]
        state["steps"]["secret_set"]="SET_ONCE"
        state["dispatch_intent"]={"method":"POST","workflow_id":WORKFLOW_ID,"ref":BRANCH,
            "input_name":"root_review_sha256","input_sha256":readback_review_sha256,"attempts_max":1}
        atomic_json(receipt/"progress.json",state)
        check_stage_budget(budget_end,state,"github_dispatch")
        dispatch_once(state,readback_review_sha256,on_attempt=lambda:atomic_json(receipt/"progress.json",state))
        state["status"]="DISPATCH_REQUEST_ACCEPTED"
        state["completed_utc"]=dt.datetime.now(dt.timezone.utc).isoformat()
        state["completed_monotonic_ns"]=time.monotonic_ns()
        state["workflow_run_completion_verified"]=False
        atomic_json(receipt/"progress.json",state)
        atomic_json(receipt/"terminal.json",state,exclusive=True)
        return state
    except CandidateFailure as exc:
        state["status"]="DISPATCH_OUTCOME_UNKNOWN" if exc.code.startswith("DISPATCH_OUTCOME_UNKNOWN") else "FAILED_OR_REFUSED"
        state["failure_code"]=exc.code
        state["failure_step"]=exc.step
        state["completed_utc"]=dt.datetime.now(dt.timezone.utc).isoformat()
        state["completed_monotonic_ns"]=time.monotonic_ns()
        atomic_json(receipt/"progress.json",state)
        atomic_json(receipt/"terminal.json",state,exclusive=not (receipt/"terminal.json").exists())
        raise
    except Exception as exc:
        state["status"]="FAILED_OR_REFUSED"
        state["failure_type"]=type(exc).__name__
        state["completed_utc"]=dt.datetime.now(dt.timezone.utc).isoformat()
        state["completed_monotonic_ns"]=time.monotonic_ns()
        atomic_json(receipt/"progress.json",state)
        atomic_json(receipt/"terminal.json",state,exclusive=not (receipt/"terminal.json").exists())
        raise CandidateFailure("UNEXPECTED_FAILURE_REDACTED") from None


def main(argv: list[str] | None = None) -> int:
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--execute",action="store_true",help="Perform the separately reviewed AWS and GitHub operation once")
    parser.add_argument("--readback-review-sha256",default=ROOT_REVIEW_SHA)
    parser.add_argument("--dispatch-review-sha256")
    parser.add_argument("--receipt-dir")
    args=parser.parse_args(argv)
    try:
        if not args.execute:
            plan,raw,_=load_plan()
            print(json.dumps({"status":"OFFLINE_CHECK_PASSED","plan_sha256":sha(raw),
                "workflow_id":plan["workflow_id"],"network_calls":0,"aws_credentials_read":False,
                "github_secret_set":False,"dispatch_attempts":0},sort_keys=True))
            return 0
        need(bool(args.dispatch_review_sha256) and bool(args.receipt_dir),"EXECUTION_REVIEW_AND_RECEIPT_REQUIRED")
        plan,plan_raw,review=load_plan()
        need(args.readback_review_sha256==ROOT_REVIEW_SHA,"READBACK_REVIEW_INPUT_MISMATCH")
        validate_dispatch_review(args.dispatch_review_sha256,plan_raw,review)
        receipt=receipt_dir(args.receipt_dir)
        state=execute(args.readback_review_sha256,args.dispatch_review_sha256,receipt)
        print(json.dumps({"status":state["status"],"workflow_id":WORKFLOW_ID,"dispatch_attempts":1,
            "url_or_signature_persisted":False,"workflow_run_completion_verified":False},sort_keys=True))
        return 0
    except CandidateFailure as exc:
        print(json.dumps({"status":"REFUSED_OR_FAILED","failure_code":exc.code,
                          "step":exc.step,"url_or_signature_persisted":False},sort_keys=True),file=sys.stderr)
        return 2

if __name__=="__main__":
    raise SystemExit(main())
