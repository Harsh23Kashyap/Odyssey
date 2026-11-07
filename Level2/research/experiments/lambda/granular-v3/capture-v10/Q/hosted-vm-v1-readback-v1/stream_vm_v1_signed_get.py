#!/usr/bin/env python3
"""Stream and SHA-verify the exact retained vm-v1 object via one presigned S3 GET capability."""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import http.client
import json
import os
from pathlib import Path, PurePosixPath
import signal
import ssl
import stat
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Callable

CAP = Path(__file__).resolve().parents[2]
REPO = CAP.parents[5]
HERE = Path(__file__).resolve().parent
MANIFEST_REL = "Q/hosted-vm-v1-readback-v1/candidate-manifest-v1.json"
REVIEW_REL = "Q/hosted-vm-v1-readback-v1/root-review-v1.json"
SCRIPT_REL = "Q/hosted-vm-v1-readback-v1/stream_vm_v1_signed_get.py"
TEST_REL = "Q/hosted-vm-v1-readback-v1/test_stream_vm_v1_signed_get.py"
WORKFLOW_REL = ".github/workflows/edinburgh-granular-v3-native-package-retention.yml"
WORKFLOW_BODY_REL = "Q/hosted-vm-v1-readback-v1/workflow_hosted_vm_v1_readback_candidate.yml"
WORKFLOW_ID = 408424526
MAX_URL_AGE_SECONDS = 300
EXPECTED_REPOSITORY = "Harsh23Kashyap/Odyssey"
EXPECTED_BRANCH = "codex/lambda-granular-v3-r10"
CAMPAIGN_ID = "lambda-granular-v3-capture-r10"
OBJECT_ID = "vm-v1"
OBJECT_BYTES = 1_106_058_866
OBJECT_SHA256 = "aac6d308030dbfd1f2535fb9f6da65518d61136630730ec12e0f4c305e56a9ca"
BUCKET = "harsh-lambda-full-v1-356764711652"
KEY = "campaigns/lambda-granular-v3-capture-r10/qualification-historical-failed-archive-v1/aac6d308030dbfd1f2535fb9f6da65518d61136630730ec12e0f4c305e56a9ca/vm-cache-blocks-v1.tar.gz"
ETAG = '"747fe0d080fba2d13abf891e18175979"'
OWNER = "356764711652"
REGION = "us-west-1"
PRESIGNED_HOST = "harsh-lambda-full-v1-356764711652.s3.us-west-1.amazonaws.com"
PUT_CHECKSUM_SHA256 = "qsbTCAMNv9HyU1+59tplUY1hE2Ywcw7BLg9MMF5Wqco="
CHUNK_BYTES = 1 * 1024 * 1024
MAX_GET_ATTEMPTS = 2
MAX_TRANSFER_BYTES = OBJECT_BYTES * MAX_GET_ATTEMPTS
SOCKET_TIMEOUT_SECONDS = 60
HARD_DEADLINE_SECONDS = 1200
MAX_URL_CHARS = 8192
MAX_REVIEW_BYTES = 1024 * 1024
MAX_MANIFEST_BYTES = 256 * 1024
MAX_PROOF_BYTES = 8 * 1024 * 1024
PROGRESS_INTERVAL_BYTES = 16 * 1024 * 1024

class SafeFailure(RuntimeError):
    def __init__(self, code: str, *, status: int | None = None,
                 request_id: str | None = None, etag: str | None = None,
                 bytes_received: int = 0, prefix_sha256: str | None = None,
                 retryable: bool = False):
        super().__init__(code)
        self.code = code
        self.status = status
        self.request_id = request_id
        self.etag = etag
        self.bytes_received = bytes_received
        self.prefix_sha256 = prefix_sha256
        self.retryable = retryable

class HardDeadline(Exception):
    pass

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None

ACTIVE_STATE: dict[str, Any] | None = None
ACTIVE_OUTPUT: Path | None = None


def need(ok: bool, code: str) -> None:
    if not ok:
        raise SafeFailure(code)


def sha_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def safe_file(root: Path, relative: str, *, max_bytes: int) -> tuple[Path, bytes]:
    rel = PurePosixPath(relative)
    need(bool(rel.parts) and not rel.is_absolute() and ".." not in rel.parts, "UNSAFE_REPO_PATH")
    base = root.resolve()
    path = base
    for part in rel.parts:
        path = path / part
        need(not path.is_symlink(), "SYMLINK_REPO_PATH")
    try:
        path.resolve(strict=True).relative_to(base)
    except (OSError, ValueError):
        raise SafeFailure("REPO_FILE_MISSING_OR_ESCAPES") from None
    info = path.lstat()
    need(stat.S_ISREG(info.st_mode) and info.st_size <= max_bytes, "REPO_FILE_TYPE_OR_SIZE")
    raw = path.read_bytes()
    need(len(raw) == info.st_size and len(raw) <= max_bytes, "REPO_FILE_CHANGED_OR_OVERSIZE")
    return path, raw


def file_ref(root: Path, ref: Any, expected_path: str) -> bytes:
    need(isinstance(ref, dict) and ref.get("path") == expected_path, "REVIEW_FILE_REF_PATH")
    path, raw = safe_file(root, expected_path, max_bytes=MAX_REVIEW_BYTES)
    need(ref.get("bytes") == len(raw) and ref.get("sha256") == sha_bytes(raw), "REVIEW_FILE_REF_HASH")
    return raw


def read_json(raw: bytes, code: str) -> dict[str, Any]:
    try:
        value = json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise SafeFailure(code) from None
    need(isinstance(value, dict), code)
    return value


def validate_prior_execution(refs: Any) -> dict[str, Any]:
    need(isinstance(refs, dict) and refs.get("status")=="FAILED" and
         refs.get("failure_type")=="ConnectionClosedError", "PRIOR_EXECUTION_PLAN")
    docs: dict[str, dict[str, Any]] = {}
    for name in ("started", "progress", "terminal"):
        ref=refs.get(name)
        need(isinstance(ref, dict), "PRIOR_EXECUTION_REF_MISSING")
        path,raw=safe_file(CAP,ref.get("path",""),max_bytes=MAX_REVIEW_BYTES)
        need(len(raw)==ref.get("bytes") and sha_bytes(raw)==ref.get("sha256"),"PRIOR_EXECUTION_HASH_MISMATCH")
        docs[name]=read_json(raw,"PRIOR_EXECUTION_JSON_INVALID")
    started,progress,terminal=docs["started"],docs["progress"],docs["terminal"]
    for doc in docs.values():
        obj=doc.get("object",{})
        need(obj.get("object_id")==OBJECT_ID and obj.get("bytes")==OBJECT_BYTES and
             obj.get("sha256")==OBJECT_SHA256 and obj.get("bucket")==BUCKET and obj.get("key")==KEY,
             "PRIOR_EXECUTION_OBJECT_MISMATCH")
    need(started.get("status")=="STARTED" and progress.get("status")=="RANGED_READBACK_IN_PROGRESS" and
         terminal.get("status")=="FAILED" and terminal.get("failure",{}).get("error_type")=="ConnectionClosedError",
         "PRIOR_EXECUTION_STATUS_MISMATCH")
    c=terminal.get("counts",{}); put=terminal.get("put",{})
    need(terminal.get("network_calls_attempted")==14 and
         c.get("put_attempted")==1 and c.get("put_result_received")==1 and
         c.get("range_get_attempted")==12 and c.get("range_get_result_received")==8 and
         c.get("range_get_bytes")==67108864 and c.get("head_attempted")==0 and
         put.get("put_http_status")==200 and put.get("put_request_id")=="FM21MEY9ZMMX6MMG" and
         put.get("etag")==ETAG and put.get("checksum_sha256")==PUT_CHECKSUM_SHA256 and
         put.get("version_id") is None, "PRIOR_EXECUTION_COUNTS_OR_PUT_MISMATCH")
    proofs=terminal.get("range_proofs")
    need(isinstance(proofs,list) and len(proofs)==8,"PRIOR_RANGE_PROOFS_MISSING")
    ids=[]
    for ordinal,proof in enumerate(proofs):
        start=ordinal*8*1024*1024; end=min(start+8*1024*1024,OBJECT_BYTES)-1
        need(proof.get("ordinal")==ordinal and proof.get("start")==start and proof.get("end")==end and
             proof.get("etag")==ETAG and proof.get("http_status")==206 and
             proof.get("content_length")==end-start+1 and
             proof.get("content_range")==f"bytes {start}-{end}/{OBJECT_BYTES}","PRIOR_RANGE_PROOF_INVALID")
        ids.append(proof.get("request_id"))
    need(all(isinstance(x,str) and x for x in ids) and len(set(ids))==len(ids),"PRIOR_RANGE_REQUEST_IDS")
    expected={k:refs.get(k) for k in ("path","status","failure_type","prior_network_calls_attempted",
       "prior_put_attempts","prior_put_result_received","prior_put_http_status","prior_put_request_id",
       "prior_get_attempts","prior_get_successes","prior_get_verified_bytes","prior_head_attempts",
       "prior_lambda_invocations","started","progress","terminal")}
    expected["prior_range_request_ids"]=ids
    # Manifest permits the exact request ID list to be absent; return actual pinned receipt details either way.
    if "prior_range_request_ids" in refs:
        need(refs["prior_range_request_ids"]==ids,"PRIOR_RANGE_REQUEST_ID_PLAN")
        expected["prior_range_request_ids"]=refs["prior_range_request_ids"]
    need(refs.get("prior_network_calls_attempted")==14 and refs.get("prior_put_attempts")==1 and
         refs.get("prior_put_result_received")==1 and refs.get("prior_put_http_status")==200 and
         refs.get("prior_put_request_id")==put["put_request_id"] and refs.get("prior_get_attempts")==12 and
         refs.get("prior_get_successes")==8 and refs.get("prior_get_verified_bytes")==67108864 and
         refs.get("prior_head_attempts")==0 and refs.get("prior_lambda_invocations")==0,
         "PRIOR_EXECUTION_PLAN_COUNTS")
    return expected


def load_manifest() -> tuple[dict[str, Any], bytes]:
    _, raw = safe_file(CAP, MANIFEST_REL, max_bytes=MAX_MANIFEST_BYTES)
    m = read_json(raw, "CANDIDATE_MANIFEST_INVALID")
    need(m.get("schema") == "hosted-vm-v1-readback-plan-v1" and
         m.get("status") == "CANDIDATE_REQUIRES_ROOT_REVIEW_NOT_PUBLISHED", "CANDIDATE_MANIFEST_STATUS")
    obj = {"object_id": OBJECT_ID, "path": "evidence/qualification/vm-cache-block-archive-v1/vm-cache-blocks-v1.tar.gz",
           "bytes": OBJECT_BYTES, "sha256": OBJECT_SHA256, "bucket": BUCKET, "key": KEY,
           "etag": ETAG, "version_id": None, "put_checksum_sha256": PUT_CHECKSUM_SHA256,
           "expected_bucket_owner": OWNER}
    need(m.get("campaign_id") == CAMPAIGN_ID and m.get("object") == obj, "CANDIDATE_OBJECT_BINDING")
    need(m.get("workflow_id") == WORKFLOW_ID and m.get("candidate_files",{}).get("workflow") == WORKFLOW_REL and
         m.get("candidate_workflow_body") == WORKFLOW_BODY_REL, "CANDIDATE_REGISTERED_WORKFLOW_BINDING")
    need(m.get("presigned_url",{}).get("max_expiry_seconds") == 900 and
         m.get("presigned_url",{}).get("max_age_seconds") == MAX_URL_AGE_SECONDS, "CANDIDATE_URL_FRESHNESS_BINDING")
    prior_summary=validate_prior_execution(m.get("prior_execution"))
    need(m.get("repository") == EXPECTED_REPOSITORY and m.get("branch") == EXPECTED_BRANCH,
         "CANDIDATE_REPOSITORY_BINDING")
    need(m.get("presigned_get_secret_name") == "VM_V1_PRESIGNED_GET_URL", "CANDIDATE_SECRET_NAME")
    limits = m.get("limits", {})
    need(limits.get("get_attempts_max") == MAX_GET_ATTEMPTS and
         limits.get("max_transfer_bytes") == MAX_TRANSFER_BYTES and
         limits.get("stream_chunk_bytes") == CHUNK_BYTES and
         limits.get("hard_deadline_seconds") == HARD_DEADLINE_SECONDS and
         limits.get("redirects_followed") is False and limits.get("local_archive_written") is False and
         limits.get("aws_credentials_used") is False and limits.get("put") is False and
         limits.get("head") is False and limits.get("delete") is False and
         limits.get("lambda_invocation") is False and limits.get("reserve_access") is False,
         "CANDIDATE_LIMITS_OR_SCOPE")
    m["prior_execution_verified"] = prior_summary
    return m, raw


def validate_presigned_url(url: str, *, now: dt.datetime | None = None) -> dict[str, Any]:
    """Validate URL scope/expiry only; S3 validates the SigV4 signature on the GET."""
    need(isinstance(url, str) and 0 < len(url) <= MAX_URL_CHARS and "\n" not in url and "\r" not in url,
         "PRESIGNED_URL_MISSING_OR_SIZE")
    try:
        parts = urllib.parse.urlsplit(url)
        port = parts.port
        query = urllib.parse.parse_qs(parts.query, keep_blank_values=True, strict_parsing=True)
    except Exception:
        raise SafeFailure("PRESIGNED_URL_PARSE") from None
    need(parts.scheme == "https" and parts.hostname == PRESIGNED_HOST and
         port in (None, 443) and parts.username is None and parts.password is None and
         parts.path == "/" + KEY and parts.fragment == "", "PRESIGNED_URL_HOST_PATH_OR_SCHEME")
    need(len(query) <= 24 and all(len(v) == 1 for v in query.values()), "PRESIGNED_URL_QUERY_DUPLICATE_OR_COMPLEX")
    def one(name: str) -> str:
        values = query.get(name)
        need(isinstance(values, list) and len(values) == 1 and values[0] != "", "PRESIGNED_URL_QUERY_FIELD")
        return values[0]
    need(one("X-Amz-Algorithm") == "AWS4-HMAC-SHA256", "PRESIGNED_URL_ALGORITHM")
    credential = one("X-Amz-Credential").split("/")
    date_text = one("X-Amz-Date")
    need(len(credential) == 5 and credential[1] == date_text[:8] and credential[2] == REGION and
         credential[3] == "s3" and credential[4] == "aws4_request", "PRESIGNED_URL_CREDENTIAL_SCOPE")
    need(len(credential[0]) <= 128 and credential[0].startswith("ASIA"), "PRESIGNED_URL_ACCESS_KEY_SHAPE")
    try:
        signed_at = dt.datetime.strptime(date_text, "%Y%m%dT%H%M%SZ").replace(tzinfo=dt.timezone.utc)
        expires = int(one("X-Amz-Expires"))
    except (ValueError, OverflowError):
        raise SafeFailure("PRESIGNED_URL_DATE_OR_EXPIRY") from None
    need(1 <= expires <= 900, "PRESIGNED_URL_EXPIRY_CAP")
    signature = one("X-Amz-Signature")
    need(len(signature) == 64 and all(c in "0123456789abcdefABCDEF" for c in signature), "PRESIGNED_URL_SIGNATURE_SHAPE")
    signed_headers = one("X-Amz-SignedHeaders").lower().split(";")
    need(signed_headers == ["host", "if-match", "x-amz-expected-bucket-owner"], "PRESIGNED_URL_SIGNED_HEADERS")
    need(one("response-content-encoding") == "identity", "PRESIGNED_URL_CONTENT_ENCODING")
    now = now or dt.datetime.now(dt.timezone.utc)
    age = (now - signed_at).total_seconds()
    need(-30 <= age <= expires, "PRESIGNED_URL_EXPIRED_OR_FUTURE")
    need(age <= MAX_URL_AGE_SECONDS, "PRESIGNED_URL_AGE_CAP")
    # Return no credential, signature, URL, or query values.
    return {"host": PRESIGNED_HOST, "path_matches": True, "region": REGION,
            "signed_header_names": signed_headers, "expires_seconds": expires,
            "age_seconds": int(max(0, age)), "signature_checked_by": "S3_ON_GET"}


def validate_review(review_sha256: str) -> tuple[dict[str, Any], dict[str, Any]]:
    _, raw = safe_file(CAP, REVIEW_REL, max_bytes=MAX_REVIEW_BYTES)
    need(len(review_sha256) == 64 and sha_bytes(raw) == review_sha256, "ROOT_REVIEW_SHA_MISMATCH")
    review = read_json(raw, "ROOT_REVIEW_INVALID")
    need(review.get("schema") == "hosted-vm-v1-readback-root-review-v1" and
         review.get("status") == "ROOT_APPROVED_HOSTED_VM_V1_READBACK", "ROOT_REVIEW_NOT_APPROVED")
    manifest, manifest_raw = load_manifest()
    obj = manifest["object"]
    limits = manifest["limits"]
    need(review.get("object") == obj and review.get("limits") == limits, "ROOT_REVIEW_OBJECT_OR_LIMITS")
    need(review.get("prior_execution") == manifest.get("prior_execution"), "ROOT_REVIEW_PRIOR_EXECUTION")
    files = review.get("reviewed_files")
    need(isinstance(files, dict), "ROOT_REVIEW_FILE_REFS")
    file_ref(CAP, files.get("candidate_manifest"), MANIFEST_REL)
    file_ref(CAP, files.get("stream_script"), SCRIPT_REL)
    file_ref(CAP, files.get("fake_tests"), TEST_REL)
    file_ref(REPO, files.get("workflow"), WORKFLOW_REL)
    need(files["candidate_manifest"]["sha256"] == sha_bytes(manifest_raw), "ROOT_REVIEW_MANIFEST_STALE")
    body = file_ref(CAP, files.get("candidate_workflow_body"), WORKFLOW_BODY_REL)
    registered = file_ref(REPO, files.get("workflow"), WORKFLOW_REL)
    need(body == registered, "REGISTERED_WORKFLOW_BODY_MISMATCH")
    need(review.get("workflow_id") == WORKFLOW_ID and review.get("repository") == EXPECTED_REPOSITORY and
         review.get("branch") == EXPECTED_BRANCH, "ROOT_REVIEW_REPOSITORY_OR_WORKFLOW")
    need(review.get("get_only_authorized") is True and review.get("put_authorized") is False and
         review.get("head_authorized") is False and review.get("delete_authorized") is False and
         review.get("local_archive_written") is False and review.get("reserve_access") is False and
         review.get("lambda_invocation") is False and review.get("campaign_qualification") is False,
         "ROOT_REVIEW_SCOPE")
    need(review.get("presigned_get_secret_name") == "VM_V1_PRESIGNED_GET_URL" and
         review.get("presigned_url_max_age_seconds") == MAX_URL_AGE_SECONDS, "ROOT_REVIEW_SECRET_OR_FRESHNESS")
    return review, manifest


def git_head_epoch(repo: Path) -> int:
    try:
        cp = subprocess.run(["git", "-C", str(repo), "show", "-s", "--format=%ct", "HEAD"],
                            capture_output=True, text=True, timeout=5, check=False)
    except (OSError, subprocess.TimeoutExpired):
        raise SafeFailure("HEAD_TIMESTAMP_UNAVAILABLE") from None
    need(cp.returncode == 0 and cp.stdout.strip().isdigit(), "HEAD_TIMESTAMP_INVALID")
    return int(cp.stdout.strip())


def validate_runner_context() -> dict[str, Any]:
    env = os.environ
    need(env.get("GITHUB_EVENT_NAME") == "workflow_dispatch", "WORKFLOW_NOT_MANUAL_DISPATCH")
    need(env.get("GITHUB_REPOSITORY") == EXPECTED_REPOSITORY, "RUN_REPOSITORY_MISMATCH")
    need(env.get("GITHUB_REF") == "refs/heads/" + EXPECTED_BRANCH, "RUN_BRANCH_MISMATCH")
    expected_workflow_ref = f"{EXPECTED_REPOSITORY}/{WORKFLOW_REL}@refs/heads/{EXPECTED_BRANCH}"
    need(env.get("GITHUB_WORKFLOW_REF") == expected_workflow_ref, "RUN_WORKFLOW_REF_MISMATCH")
    head_sha = env.get("GITHUB_SHA", "")
    need(len(head_sha) == 40 and all(c in "0123456789abcdef" for c in head_sha), "RUN_HEAD_SHA_INVALID")
    try:
        cp = subprocess.run(["git", "-C", str(REPO), "rev-parse", "HEAD"], capture_output=True,
                            text=True, timeout=5, check=False)
    except (OSError, subprocess.TimeoutExpired):
        raise SafeFailure("CHECKOUT_HEAD_UNAVAILABLE") from None
    need(cp.returncode == 0 and cp.stdout.strip() == head_sha, "CHECKOUT_HEAD_MISMATCH")
    created = git_head_epoch(REPO)
    now_epoch = int(time.time())
    age = now_epoch - created
    run_id = env.get("GITHUB_RUN_ID", "")
    need(run_id.isdigit(), "RUN_ID_INVALID")
    return {"repository": EXPECTED_REPOSITORY, "ref": env["GITHUB_REF"],
            "event_name": env["GITHUB_EVENT_NAME"], "workflow_id": WORKFLOW_ID,
            "workflow_ref": expected_workflow_ref, "head_sha": head_sha,
            "head_commit_age_seconds": age, "head_commit_timestamp_utc": dt.datetime.fromtimestamp(created,dt.timezone.utc).isoformat(),
            "run_id": run_id, "run_attempt": env.get("GITHUB_RUN_ATTEMPT", "1")}


def atomic_json(path: Path, value: dict[str, Any], *, exclusive: bool = False) -> None:
    raw = (json.dumps(value, sort_keys=True, indent=2) + "\n").encode()
    need(len(raw) <= MAX_PROOF_BYTES, "PROOF_SIZE_CAP")
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    fd = os.open(tmp, flags, 0o600)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(raw); f.flush(); os.fsync(f.fileno())
        if exclusive:
            need(not path.exists() and not path.is_symlink(), "PROOF_ALREADY_EXISTS")
        os.replace(tmp, path)
        try:
            dfd = os.open(path.parent, os.O_RDONLY)
            try: os.fsync(dfd)
            finally: os.close(dfd)
        except OSError:
            pass
    finally:
        try: tmp.unlink()
        except FileNotFoundError: pass


def output_directory(raw: str, *, create: bool) -> Path:
    need(bool(raw), "OUTPUT_DIR_REQUIRED")
    root_raw = os.environ.get("RUNNER_TEMP")
    need(root_raw, "RUNNER_TEMP_REQUIRED")
    root = Path(root_raw).resolve()
    candidate = Path(raw)
    if not candidate.is_absolute(): candidate = root / candidate
    try: candidate.resolve().relative_to(root)
    except ValueError: raise SafeFailure("OUTPUT_DIR_OUTSIDE_RUNNER_TEMP") from None
    need(not candidate.is_symlink(), "OUTPUT_DIR_SYMLINK")
    if create:
        candidate.mkdir(mode=0o700, parents=True, exist_ok=True)
    need(candidate.is_dir(), "OUTPUT_DIR_MISSING")
    return candidate


def preflight(review_sha256: str, output: Path) -> dict[str, Any]:
    started = dt.datetime.now(dt.timezone.utc).isoformat()
    result: dict[str, Any] = {"schema":"hosted-vm-v1-readback-preflight-v1","status":"STARTED",
        "campaign_id":CAMPAIGN_ID,"object":{"object_id":OBJECT_ID,"bytes":OBJECT_BYTES,
        "sha256":OBJECT_SHA256,"bucket":BUCKET,"key":KEY,"etag":ETAG,"version_id":None,
        "expected_bucket_owner":OWNER},"review_sha256":review_sha256,
        "url_or_signature_persisted":False,"aws_credentials_used":False,"network_calls":0,
        "started_utc":started}
    try:
        context=validate_runner_context()
        review,manifest=validate_review(review_sha256)
        workflow_path=REPO/WORKFLOW_REL
        _,workflow_raw=safe_file(REPO,WORKFLOW_REL,max_bytes=MAX_REVIEW_BYTES)
        result.update({"status":"PREFLIGHT_PASSED","runner":context,
            "candidate_manifest_sha256":sha_bytes((CAP/MANIFEST_REL).read_bytes()),
            "workflow_sha256":sha_bytes(workflow_raw),"script_sha256":sha_bytes(Path(__file__).read_bytes()),
            "review_status":review["status"],"prior_execution":manifest["prior_execution_verified"],
            "max_get_attempts":manifest["limits"]["get_attempts_max"],
            "get_only":True,"presigned_url_secret_read":False,"preflight_utc":dt.datetime.now(dt.timezone.utc).isoformat(),
            "monotonic_clock":{"implementation":time.get_clock_info("monotonic").implementation,
                "resolution_seconds":time.get_clock_info("monotonic").resolution,"domain":"process_local_only"}})
    except SafeFailure as exc:
        result.update({"status":"PREFLIGHT_REFUSED","failure_code":exc.code,
            "preflight_utc":dt.datetime.now(dt.timezone.utc).isoformat()})
        atomic_json(output/"preflight.json",result)
        raise
    except Exception as exc:
        result.update({"status":"PREFLIGHT_FAILED","failure_type":type(exc).__name__,
            "preflight_utc":dt.datetime.now(dt.timezone.utc).isoformat()})
        atomic_json(output/"preflight.json",result)
        raise SafeFailure("PREFLIGHT_INTERNAL_ERROR") from None
    atomic_json(output/"preflight.json",result)
    return result


def header(response: Any, name: str) -> str | None:
    try:
        value=response.headers.get(name)
    except Exception:
        try: value=response.getheader(name)
        except Exception: value=None
    return value if isinstance(value,str) else None


def make_opener() -> urllib.request.OpenerDirector:
    # Use the runner trust store directly and block proxy/redirect substitution.
    return urllib.request.build_opener(urllib.request.ProxyHandler({}),
        urllib.request.HTTPSHandler(context=ssl.create_default_context()),NoRedirect())


def download_attempt(url: str, *, opener: Any | None = None,
                     expected_bytes: int = OBJECT_BYTES, expected_sha256: str = OBJECT_SHA256,
                     expected_etag: str = ETAG, expected_owner: str = OWNER,
                     timeout: int = SOCKET_TIMEOUT_SECONDS,
                     on_progress: Callable[[int,str],None] | None = None) -> dict[str, Any]:
    scope=validate_presigned_url(url)
    request=urllib.request.Request(url,method="GET",headers={
        "If-Match":expected_etag,"x-amz-expected-bucket-owner":expected_owner,"Accept-Encoding":"identity"})
    opener=opener or make_opener()
    response=None; h=hashlib.sha256(); received=0; status=None; request_id=None; response_etag=None
    try:
        response=opener.open(request,timeout=timeout)
        status=getattr(response,"status",None) or response.getcode()
        request_id=header(response,"x-amz-request-id")
        response_etag=header(response,"ETag")
        if status != 200:
            raise SafeFailure("HTTP_STATUS_NOT_200",status=status,request_id=request_id,etag=response_etag,
                              retryable=status in (408,429,500,502,503,504))
        if response_etag != expected_etag:
            raise SafeFailure("ETAG_MISMATCH",status=status,request_id=request_id,etag=response_etag)
        length=header(response,"Content-Length")
        if length is None or not length.isdigit() or int(length)!=expected_bytes:
            raise SafeFailure("CONTENT_LENGTH_MISMATCH",status=status,request_id=request_id,etag=response_etag)
        encoding=header(response,"Content-Encoding")
        if encoding not in (None,"","identity"):
            raise SafeFailure("CONTENT_ENCODING_MISMATCH",status=status,request_id=request_id,etag=response_etag)
        last_persisted=0
        while received < expected_bytes:
            try:
                chunk=response.read(min(CHUNK_BYTES,expected_bytes-received))
            except http.client.IncompleteRead as exc:
                partial=exc.partial or b""
                if partial:
                    received+=len(partial); h.update(partial)
                    if on_progress: on_progress(received,h.hexdigest())
                raise SafeFailure("TRUNCATED_BODY",status=status,request_id=request_id,etag=response_etag,
                    bytes_received=received,prefix_sha256=h.hexdigest(),retryable=True) from None
            if not chunk:
                raise SafeFailure("TRUNCATED_BODY",status=status,request_id=request_id,etag=response_etag,
                    bytes_received=received,prefix_sha256=h.hexdigest(),retryable=True)
            if len(chunk)>CHUNK_BYTES or received+len(chunk)>expected_bytes:
                raise SafeFailure("BODY_OVERSIZE",status=status,request_id=request_id,etag=response_etag,
                    bytes_received=received,prefix_sha256=h.hexdigest())
            received+=len(chunk); h.update(chunk)
            del chunk
            if on_progress and (received-last_persisted)>=PROGRESS_INTERVAL_BYTES:
                on_progress(received,h.hexdigest()); last_persisted=received
        if response.read(1):
            raise SafeFailure("BODY_OVERSIZE_AFTER_EXPECTED_LENGTH",status=status,request_id=request_id,
                etag=response_etag,bytes_received=received,prefix_sha256=h.hexdigest())
        actual=h.hexdigest()
        if actual!=expected_sha256:
            raise SafeFailure("WHOLE_SHA256_MISMATCH",status=status,request_id=request_id,etag=response_etag,
                bytes_received=received,prefix_sha256=actual,retryable=True)
        return {"status":"FULL_SHA256_VERIFIED","http_status":status,"request_id":request_id,
                "etag":response_etag,"bytes_received":received,"sha256":actual,
                "version_id":header(response,"x-amz-version-id"),"url_or_query_signature_persisted":False,
                "url_scope":scope}
    except urllib.error.HTTPError as exc:
        status=exc.code; hs=exc.headers
        try: request_id=hs.get("x-amz-request-id")
        except Exception: request_id=None
        try: response_etag=hs.get("ETag")
        except Exception: response_etag=None
        raise SafeFailure("HTTP_ERROR_NO_BODY_LOGGED",status=status,request_id=request_id,etag=response_etag,
                          retryable=status in (408,429,500,502,503,504)) from None
    except HardDeadline:
        raise
    except SafeFailure:
        raise
    except Exception as exc:
        # Deliberately discard exception text; urllib exceptions can contain the signed URL.
        raise SafeFailure("TRANSPORT_ERROR",status=status,request_id=request_id,etag=response_etag,
                          bytes_received=received,prefix_sha256=h.hexdigest(),retryable=True) from None
    finally:
        if response is not None:
            try: response.close()
            except Exception: pass


def bounded_get_attempts(fetch: Callable[[int], dict[str, Any]], *,
                         max_attempts: int = MAX_GET_ATTEMPTS) -> dict[str, Any]:
    """Apply the actual two-GET cap; retries happen only for explicitly retryable failures."""
    need(max_attempts == MAX_GET_ATTEMPTS, "GET_ATTEMPT_CAP_CHANGED")
    for attempt in range(1, max_attempts + 1):
        try:
            return fetch(attempt)
        except SafeFailure as exc:
            if not exc.retryable or attempt == max_attempts:
                raise
    raise SafeFailure("GET_ATTEMPT_LOOP_UNREACHABLE")


def persist_progress(state: dict[str, Any], output: Path, name: str="progress.json") -> None:
    state["updated_utc"]=dt.datetime.now(dt.timezone.utc).isoformat()
    state["updated_monotonic_ns"]=time.monotonic_ns()
    atomic_json(output/name,state)


def execute(review_sha256: str, output: Path) -> dict[str, Any]:
    global ACTIVE_STATE, ACTIVE_OUTPUT
    pre=read_json((output/"preflight.json").read_bytes(),"PREFLIGHT_PROOF_INVALID")
    need(pre.get("status")=="PREFLIGHT_PASSED" and pre.get("review_sha256")==review_sha256,
         "PREFLIGHT_NOT_PASSED_FOR_REVIEW")
    review,manifest=validate_review(review_sha256)
    url=os.environ.get("VM_V1_PRESIGNED_GET_URL","")
    # Validate capability before any HTTP request and before recording details of it.
    url_scope=validate_presigned_url(url)
    state={"schema":"hosted-vm-v1-readback-progress-v1","status":"STARTED",
        "campaign_id":CAMPAIGN_ID,"review_sha256":review_sha256,"review_status":review["status"],
        "candidate_manifest_sha256":sha_bytes((CAP/MANIFEST_REL).read_bytes()),
        "script_sha256":sha_bytes(Path(__file__).read_bytes()),"workflow_sha256":pre["workflow_sha256"],
        "runner":pre["runner"],"prior_execution":pre["prior_execution"],
        "limits":{"max_get_attempts":MAX_GET_ATTEMPTS,"max_transfer_bytes":MAX_TRANSFER_BYTES,
            "stream_chunk_bytes":CHUNK_BYTES,"socket_timeout_seconds":SOCKET_TIMEOUT_SECONDS,
            "hard_deadline_seconds":HARD_DEADLINE_SECONDS,"redirects_followed":False},
        "object":{"object_id":OBJECT_ID,"bytes":OBJECT_BYTES,"sha256":OBJECT_SHA256,
            "bucket":BUCKET,"key":KEY,"etag":ETAG,"version_id":None,"expected_bucket_owner":OWNER,
            "put_checksum_sha256":PUT_CHECKSUM_SHA256},
        "url_scope":url_scope,"url_or_query_signature_persisted":False,
        "counts":{"get_attempts":0,"get_bytes_received":0,"put_attempts":0,"head_attempts":0,
            "delete_attempts":0,"lambda_invocations":0},"attempts":[],"archive_file_written":False,
        "aws_credentials_used":False,"reserve_access":False,"campaign_qualification":False,
        "started_utc":dt.datetime.now(dt.timezone.utc).isoformat(),"started_monotonic_ns":time.monotonic_ns(),
        "monotonic_clock":{"implementation":time.get_clock_info("monotonic").implementation,
            "resolution_seconds":time.get_clock_info("monotonic").resolution,"domain":"process_local_only"}}
    ACTIVE_STATE=state; ACTIVE_OUTPUT=output
    atomic_json(output/"STARTED.json",state,exclusive=True)
    atomic_json(output/"progress.json",state)
    deadline=time.monotonic()+HARD_DEADLINE_SECONDS
    try:
        def fetch_one(number: int) -> dict[str, Any]:
            if time.monotonic()>=deadline: raise HardDeadline()
            # Recheck a short-lived capability before a possible second GET.
            validate_presigned_url(url)
            attempt={"attempt_number":number,"status":"STARTED",
                "started_utc":dt.datetime.now(dt.timezone.utc).isoformat(),
                "started_monotonic_ns":time.monotonic_ns(),"request_method":"GET",
                "request_range":None,"if_match":ETAG,"expected_bucket_owner":OWNER,
                "request_id":None,"http_status":None,"etag":None,"bytes_received":0,
                "prefix_sha256":None,"retryable":False,"url_or_query_signature_persisted":False}
            state["counts"]["get_attempts"]=number
            state["attempts"].append(attempt); persist_progress(state,output)
            def progress(n:int,digest:str)->None:
                attempt["bytes_received"]=n; attempt["prefix_sha256"]=digest
                state["counts"]["get_bytes_received"]=sum(int(a.get("bytes_received",0)) for a in state["attempts"])
                state["attempts_total_bytes_cap"]=MAX_TRANSFER_BYTES
                if state["counts"]["get_bytes_received"]>MAX_TRANSFER_BYTES:
                    raise SafeFailure("TOTAL_TRANSFER_CAP")
                persist_progress(state,output)
                if time.monotonic()>=deadline: raise HardDeadline()
            try:
                result=download_attempt(url,on_progress=progress)
            except HardDeadline:
                raise
            except SafeFailure as exc:
                attempt.update({"status":"FAILED","failure_code":exc.code,"http_status":exc.status,
                    "request_id":exc.request_id,"etag":exc.etag,"bytes_received":exc.bytes_received,
                    "prefix_sha256":exc.prefix_sha256,"retryable":exc.retryable,
                    "completed_utc":dt.datetime.now(dt.timezone.utc).isoformat(),
                    "completed_monotonic_ns":time.monotonic_ns()})
                state["counts"]["get_bytes_received"]=sum(int(a.get("bytes_received",0)) for a in state["attempts"])
                persist_progress(state,output)
                raise
            attempt.update({"status":"SUCCEEDED","http_status":result["http_status"],
                "request_id":result["request_id"],"etag":result["etag"],
                "bytes_received":result["bytes_received"],"sha256":result["sha256"],
                "version_id":result["version_id"],"completed_utc":dt.datetime.now(dt.timezone.utc).isoformat(),
                "completed_monotonic_ns":time.monotonic_ns()})
            state["counts"]["get_bytes_received"]=sum(int(a.get("bytes_received",0)) for a in state["attempts"])
            if state["counts"]["get_bytes_received"]>MAX_TRANSFER_BYTES:
                raise SafeFailure("TOTAL_TRANSFER_CAP")
            return result

        result=bounded_get_attempts(fetch_one)
        state["status"]="FULL_SHA256_VERIFIED"
        state["full_readback"]={"bytes":result["bytes_received"],"sha256":result["sha256"],
            "http_status":result["http_status"],"etag":result["etag"],"version_id":result["version_id"],
            "request_id":result["request_id"],"attempt_number":state["counts"]["get_attempts"]}
        persist_progress(state,output)
        atomic_json(output/"terminal.json",state,exclusive=True)
        return state
    except HardDeadline:
        state["status"]="FAILED_HARD_DEADLINE"
        state["failure_code"]="HARD_DEADLINE_1200S"
        state["completed_utc"]=dt.datetime.now(dt.timezone.utc).isoformat()
        state["completed_monotonic_ns"]=time.monotonic_ns()
        if not (output/"terminal.json").exists(): atomic_json(output/"terminal.json",state)
        raise SafeFailure("HARD_DEADLINE_1200S") from None
    except SafeFailure as exc:
        state["status"]="FAILED"
        state["failure_code"]=exc.code
        state["completed_utc"]=dt.datetime.now(dt.timezone.utc).isoformat()
        state["completed_monotonic_ns"]=time.monotonic_ns()
        if not (output/"terminal.json").exists(): atomic_json(output/"terminal.json",state)
        raise
    finally:
        ACTIVE_STATE=None; ACTIVE_OUTPUT=None


def hard_deadline_handler(signum: int, frame: Any) -> None:
    if ACTIVE_STATE is not None and ACTIVE_STATE.get("status")=="FULL_SHA256_VERIFIED":
        return
    if ACTIVE_STATE is not None and ACTIVE_OUTPUT is not None:
        ACTIVE_STATE["status"]="FAILED_HARD_DEADLINE"
        ACTIVE_STATE["failure_code"]="HARD_DEADLINE_1200S"
        ACTIVE_STATE["completed_utc"]=dt.datetime.now(dt.timezone.utc).isoformat()
        ACTIVE_STATE["completed_monotonic_ns"]=time.monotonic_ns()
        try:
            atomic_json(ACTIVE_OUTPUT/"terminal.json",ACTIVE_STATE,exclusive=not (ACTIVE_OUTPUT/"terminal.json").exists())
        except Exception:
            pass
    raise HardDeadline()


def main() -> int:
    parser=argparse.ArgumentParser(description=__doc__)
    mode=parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--preflight",action="store_true")
    mode.add_argument("--execute",action="store_true")
    parser.add_argument("--review-sha256",required=True)
    parser.add_argument("--output-dir",required=True)
    args=parser.parse_args()
    out=output_directory(args.output_dir,create=args.preflight)
    if args.preflight:
        result=preflight(args.review_sha256,out)
        print(json.dumps({"status":result["status"],"review_sha256":args.review_sha256,
                          "network_calls":0,"secret_read":False},sort_keys=True))
        return 0
    need((out/"preflight.json").is_file() and not (out/"preflight.json").is_symlink(),"PREFLIGHT_PROOF_MISSING")
    old=signal.signal(signal.SIGALRM,hard_deadline_handler)
    signal.alarm(HARD_DEADLINE_SECONDS)
    try:
        state=execute(args.review_sha256,out)
    finally:
        signal.alarm(0); signal.signal(signal.SIGALRM,old)
    print(json.dumps({"status":state["status"],"object_id":OBJECT_ID,
        "bytes":state.get("full_readback",{}).get("bytes"),"sha256":state.get("full_readback",{}).get("sha256"),
        "get_attempts":state["counts"]["get_attempts"],"get_bytes_received":state["counts"]["get_bytes_received"],
        "url_or_query_signature_persisted":False},sort_keys=True))
    return 0 if state["status"]=="FULL_SHA256_VERIFIED" else 2

if __name__=="__main__":
    try:
        raise SystemExit(main())
    except SafeFailure as exc:
        proof={"schema":"hosted-vm-v1-readback-refusal-v1","status":"REFUSED_OR_FAILED",
               "failure_code":exc.code,"url_or_query_signature_persisted":False,
               "put_attempts":0,"head_attempts":0,"delete_attempts":0,"lambda_invocations":0,
               "archive_file_written":False,"aws_credentials_used":False,"reserve_access":False}
        out_raw=os.environ.get("OUTPUT_DIR")
        if out_raw:
            try:
                out=output_directory(out_raw,create=True)
                if not (out/"refusal.json").exists(): atomic_json(out/"refusal.json",proof)
            except Exception: pass
        print(json.dumps(proof,sort_keys=True),file=sys.stderr)
        raise SystemExit(2)
    except Exception as exc:
        # Never print exception text or traceback: URL-bearing HTTP exceptions must stay secret.
        proof={"schema":"hosted-vm-v1-readback-refusal-v1","status":"FAILED",
               "failure_type":type(exc).__name__,"url_or_query_signature_persisted":False,
               "put_attempts":0,"head_attempts":0,"delete_attempts":0,"lambda_invocations":0,
               "archive_file_written":False,"aws_credentials_used":False,"reserve_access":False}
        out_raw=os.environ.get("OUTPUT_DIR")
        if out_raw:
            try:
                out=output_directory(out_raw,create=True)
                if not (out/"refusal.json").exists(): atomic_json(out/"refusal.json",proof)
            except Exception: pass
        print(json.dumps(proof,sort_keys=True),file=sys.stderr)
        raise SystemExit(1)
