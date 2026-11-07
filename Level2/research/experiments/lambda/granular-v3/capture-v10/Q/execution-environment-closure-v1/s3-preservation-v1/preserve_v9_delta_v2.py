"""One-object, root-reviewed S3 preservation for the V9 restoration delta.

Default mode verifies local inputs only. Network work requires --execute plus
the exact root-review SHA. It performs one conditional PUT and one full GET;
all AWS clients are configured for one total attempt. No deletion or Lambda call.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import stat
import uuid
from datetime import datetime, timezone
from pathlib import Path

CAP = Path(__file__).resolve().parents[3]
DELTA_REL = "Q/execution-environment-closure-v1/v9-restore-delta-v1.json"
DELTA_SHA = "b9a790408972e16f7ecc8e11dbe5d053a853cae30d01ad0e3dbbca318d48030c"
DELTA_BYTES = 45597
HERE_REL = "Q/execution-environment-closure-v1/s3-preservation-v1"
REVIEW_REL = HERE_REL + "/root-s3-preservation-review-v1.json"
RUNS_REL = HERE_REL + "/runs-v1"
ACCOUNT = "356764711652"
PRINCIPAL = "arn:aws:iam::356764711652:user/harsh"
PROFILE = "edinburgh-shyam"
REGION = "us-west-1"
BUCKET = "harsh-lambda-full-v1-356764711652"
KEY_PREFIX = "campaigns/lambda-granular-v3-capture-r10/qualification/environment-v9-cache-restore-v1"
MAX_OBJECT = 128 * 1024
MAX_FORECAST_USD = 0.01
AWS_SDK_VERSION = "1.43.103"


class Refusal(ValueError):
    pass


def digest(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def utc() -> str:
    return datetime.now(timezone.utc).isoformat()


def response_meta(response: dict, label: str) -> dict:
    meta = response.get("ResponseMetadata", {})
    status, request_id = meta.get("HTTPStatusCode"), meta.get("RequestId")
    if status != 200 or not isinstance(request_id, str) or not request_id.strip():
        raise Refusal(label + "_HTTP_OR_REQUEST_ID")
    return {"http_status": status, "request_id": request_id}


def write_new(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = (json.dumps(value, sort_keys=True, indent=2) + "\n").encode()
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(raw); f.flush(); os.fsync(f.fileno())
    dfd = os.open(path.parent, os.O_RDONLY)
    try: os.fsync(dfd)
    finally: os.close(dfd)


def read_checked(rel: str, expected_bytes: int, expected_sha: str, cap: int) -> bytes:
    p = CAP / rel
    if p.is_symlink() or not p.is_file() or not p.resolve().is_relative_to(CAP):
        raise Refusal("INPUT_PATH_TYPE")
    for parent in [p, *p.parents]:
        if parent == CAP.parent: break
        if parent.is_symlink(): raise Refusal("INPUT_SYMLINK_COMPONENT")
    st = p.stat()
    if not stat.S_ISREG(st.st_mode) or st.st_size != expected_bytes or st.st_size > cap:
        raise Refusal("INPUT_SIZE")
    raw = p.read_bytes()
    if len(raw) != expected_bytes or digest(raw) != expected_sha:
        raise Refusal("INPUT_SHA")
    return raw


def verify_delta(raw: bytes) -> dict:
    if len(raw) != DELTA_BYTES or len(raw) > MAX_OBJECT or digest(raw) != DELTA_SHA:
        raise Refusal("DELTA_IDENTITY")
    doc = json.loads(raw)
    if doc.get("schema") != "execution-environment-v9-restoration-delta-v1" or doc.get("status") != "V9_RESTORATION_DELTA_LOCAL_ONLY_PENDING_ROOT_REVIEW":
        raise Refusal("DELTA_SCHEMA_STATE")
    if doc.get("original_v9_archive_ref") != {
        "path": "Q/execution-environment-closure-v1/packet-v1/execution-environment-packet-v9.tar.gz",
        "bytes": 249764451,
        "sha256": "97789d277c4d1f6bdc9b5054676092ad43bcd744f39a0c2e77edae3672746d91",
    }:
        raise Refusal("V9_ARCHIVE_IDENTITY")
    if doc.get("v9_payloads_represented_exactly_in_v10") != 36 or len(doc.get("v9_payloads_missing_from_v10", [])) != 3:
        raise Refusal("DELTA_COVERAGE")
    expected_missing = {
        "Q/execution-environment-closure-v1/build_environment_packet.py": (8548, "3ed337e9fe6cee9e385a1f550e7caf84c35ab7de2fe4352ad12aad2d1d9902ab"),
        "Q/execution-environment-closure-v1/provenance-limitations.json": (1046, "3baf031b37bbcac9d6cbcc8c4a41053b78273b0d0d933b52fc44bd88935f0065"),
        "Q/execution-environment-closure-v1/additional-code-refs.json": (4115, "87a355e2822c2b5757897ebf4b32ea1e4e76613107ab992c067fe2fc6921a997"),
    }
    missing = doc["v9_payloads_missing_from_v10"]
    if {(r.get("path"), r.get("bytes"), r.get("sha256")) for r in missing} != {(p, n, h) for p, (n, h) in expected_missing.items()}:
        raise Refusal("DELTA_MISSING_ROWS")
    for row in missing:
        try: body = base64.b64decode(row["base64"], validate=True)
        except Exception: raise Refusal("DELTA_BODY_ENCODING") from None
        if len(body) != row["bytes"] or digest(body) != row["sha256"]: raise Refusal("DELTA_BODY_HASH")
    mref = doc.get("original_v9_manifest_ref", {})
    try: manifest = base64.b64decode(doc["original_v9_manifest_base64"], validate=True)
    except Exception: raise Refusal("V9_MANIFEST_ENCODING") from None
    if len(manifest) != mref.get("bytes") or digest(manifest) != mref.get("sha256"):
        raise Refusal("V9_MANIFEST_HASH")
    remote = doc.get("v10_remote_full_get", {})
    if (remote.get("bucket") != BUCKET
            or remote.get("key") != "campaigns/lambda-granular-v3-capture-r10/qualification/current-native-control-packet-v1/ad7169fd3225af17182674ed79d383edfe67dd5f9d9ffdaace2fc735fc586f36/execution-environment-packet-v10.tar.gz"
            or remote.get("bytes") != 249767532
            or remote.get("sha256") != "ad7169fd3225af17182674ed79d383edfe67dd5f9d9ffdaace2fc735fc586f36"
            or remote.get("all_members_verified") is not True
            or not isinstance(remote.get("etag"), str)):
        raise Refusal("V10_REMOTE_PROOF_IDENTITY")
    flags = doc.get("claims", {})
    for name in ("v10_alone_restores_v9", "delta_is_restoration_authority", "campaign_admission", "deployment_authorized", "dispatch_authorized", "lambda_invoked", "archive_restored"):
        if flags.get(name) is not False: raise Refusal("DELTA_CLAIM_FLAGS")
    return doc


def verify_review(raw: bytes, review_sha: str, delta_raw: bytes, uploader_raw: bytes) -> dict:
    if digest(raw) != review_sha: raise Refusal("REVIEW_SHA")
    doc = json.loads(raw)
    if doc.get("schema") != "execution-environment-v9-delta-root-review-v1" or doc.get("status") != "ROOT_REVIEWED_V9_RESTORATION_DELTA_S3_PRESERVATION_V1":
        raise Refusal("REVIEW_STATE")
    if doc.get("delta_ref") != {"path": DELTA_REL, "bytes": len(delta_raw), "sha256": digest(delta_raw)}:
        raise Refusal("REVIEW_DELTA_BINDING")
    if doc.get("uploader_ref") != {"path": str(Path(__file__).resolve().relative_to(CAP)), "bytes": len(uploader_raw), "sha256": digest(uploader_raw)}:
        raise Refusal("REVIEW_UPLOADER_BINDING")
    if (doc.get("bucket"), doc.get("profile"), doc.get("region"), doc.get("principal_arn")) != (BUCKET, PROFILE, REGION, PRINCIPAL):
        raise Refusal("REVIEW_DESTINATION")
    if doc.get("key_template") != KEY_PREFIX + "/" + DELTA_SHA + "/{uuid}/restore-delta.json":
        raise Refusal("REVIEW_KEY_TEMPLATE")
    if doc.get("max_object_bytes") != MAX_OBJECT or doc.get("max_object_count") != 1:
        raise Refusal("REVIEW_BOUNDS")
    forecast = doc.get("forecast_usd")
    if type(forecast) not in (int, float) or not 0 <= forecast <= MAX_FORECAST_USD:
        raise Refusal("REVIEW_COST_FORECAST")
    for flag in ("campaign_admission", "deployment_authorized", "dispatch_authorized", "lambda_invoked", "archive_eviction_authorized"):
        if doc.get(flag) is not False: raise Refusal("REVIEW_SCOPE_FLAGS")
    if type(doc.get("v10_head_check")) is not bool: raise Refusal("REVIEW_HEAD_POLICY")
    return doc


def local_plan() -> dict:
    raw = read_checked(DELTA_REL, DELTA_BYTES, DELTA_SHA, MAX_OBJECT)
    delta = verify_delta(raw)
    return {"status": "LOCAL_DELTA_VERIFIED_PENDING_ROOT_REVIEW", "delta_bytes": len(raw), "delta_sha256": digest(raw),
            "object_count": 1, "max_object_bytes": MAX_OBJECT, "forecast_usd_limit": MAX_FORECAST_USD,
            "v9_archive_sha256": delta["original_v9_archive_ref"]["sha256"], "network_used": False,
            "campaign_admission": False, "deployment_authorized": False, "archive_eviction_authorized": False}


def call_event(run_dir: Path, n: int, operation: str) -> None:
    write_new(run_dir / f"network-intent-{n:02d}.json", {"operation": operation, "attempt": 1, "started_utc": utc(), "retry_policy": "none", "query_invoked": operation not in ("sts:GetCallerIdentity", "s3:HeadObject", "s3:PutObject", "s3:GetObject")})


def execute(review_sha: str, *, session_factory=None, run_id: str | None = None) -> dict:
    delta_raw = read_checked(DELTA_REL, DELTA_BYTES, DELTA_SHA, MAX_OBJECT)
    verify_delta(delta_raw)
    uploader_path = CAP / Path(__file__).resolve().relative_to(CAP)
    uploader_raw = uploader_path.read_bytes()
    review_raw = read_checked(REVIEW_REL, (CAP / REVIEW_REL).stat().st_size, review_sha, 512 * 1024)
    review = verify_review(review_raw, review_sha, delta_raw, uploader_raw)
    rid = run_id or str(uuid.uuid4())
    try:
        if str(uuid.UUID(rid)) != rid.lower(): raise Refusal("RUN_ID")
    except (ValueError, AttributeError):
        raise Refusal("RUN_ID") from None
    run_dir = CAP / RUNS_REL / rid
    run_dir.mkdir(parents=True, exist_ok=False)
    started = {"schema": "v9-delta-preservation-run-v1", "status": "STARTED", "run_id": rid, "started_utc": utc(),
               "delta_ref": {"path": DELTA_REL, "bytes": len(delta_raw), "sha256": digest(delta_raw)}, "review_sha256": review_sha,
               "bucket": BUCKET, "key_prefix": KEY_PREFIX, "object_count": 1, "max_object_bytes": MAX_OBJECT,
               "campaign_admission": False, "deployment_authorized": False, "archive_eviction_authorized": False}
    write_new(run_dir / "started.json", started)
    calls = 0
    try:
        if session_factory is None:
            import boto3
            import botocore
            from botocore.config import Config
            if (boto3.__version__ != AWS_SDK_VERSION or botocore.__version__ != AWS_SDK_VERSION
                    or not Path(boto3.__file__).is_file() or not Path(botocore.__file__).is_file()):
                raise Refusal("AWS_SDK_VERSION_OR_INSTALL")
            session_factory = lambda: boto3.Session(profile_name=PROFILE, region_name=REGION)
            cfg = Config(connect_timeout=5, read_timeout=30, retries={"total_max_attempts": 1, "mode": "standard"})
        else:
            cfg = None
        session = session_factory()
        sts = session.client("sts", region_name=REGION, config=cfg)
        calls += 1; call_event(run_dir, calls, "sts:GetCallerIdentity")
        ident = sts.get_caller_identity()
        identity_meta = response_meta(ident, "STS")
        write_new(run_dir / "identity.json", {"account": ident.get("Account"), "arn": ident.get("Arn"), **identity_meta, "checked_utc": utc()})
        if ident.get("Account") != ACCOUNT or ident.get("Arn") != PRINCIPAL: raise Refusal("AWS_IDENTITY")
        s3 = session.client("s3", region_name=REGION, config=cfg, endpoint_url=f"https://s3.{REGION}.amazonaws.com")
        dest_key = f"{KEY_PREFIX}/{DELTA_SHA}/{rid}/restore-delta.json"
        if review["v10_head_check"]:
            d = json.loads(delta_raw); v = d["v10_remote_full_get"]
            calls += 1; call_event(run_dir, calls, "s3:HeadObject")
            head = s3.head_object(Bucket=BUCKET, Key=v["key"], ExpectedBucketOwner=ACCOUNT, IfMatch=v["etag"])
            head_meta = response_meta(head, "V10_HEAD")
            if head.get("ContentLength") != v["bytes"] or head.get("ETag") != v["etag"]: raise Refusal("V10_HEAD_MISMATCH")
            write_new(run_dir / "v10-head.json", {"bytes": head["ContentLength"], "etag": head["ETag"], **head_meta, "checked_utc": utc()})
        calls += 1; call_event(run_dir, calls, "s3:PutObject")
        put = s3.put_object(Bucket=BUCKET, Key=dest_key, Body=delta_raw, ContentLength=len(delta_raw), IfNoneMatch="*",
                            ExpectedBucketOwner=ACCOUNT, ChecksumSHA256=base64.b64encode(bytes.fromhex(DELTA_SHA)).decode("ascii"),
                            ContentType="application/json", Metadata={"sha256": DELTA_SHA})
        etag = put.get("ETag")
        version = put.get("VersionId")
        put_meta = response_meta(put, "PUT")
        if not etag: raise Refusal("PUT_ETAG_MISSING")
        write_new(run_dir / "put-result.json", {"key": dest_key, "etag": etag, "version_id": version, **put_meta, "bytes": len(delta_raw), "sha256": DELTA_SHA})
        calls += 1; call_event(run_dir, calls, "s3:GetObject")
        kwargs = {"Bucket": BUCKET, "Key": dest_key, "ExpectedBucketOwner": ACCOUNT, "IfMatch": etag}
        if version is not None: kwargs["VersionId"] = version
        response = s3.get_object(**kwargs)
        body = response["Body"]
        try:
            get_meta = response_meta(response, "GET")
            got = body.read(MAX_OBJECT + 1)
            if len(got) > MAX_OBJECT: raise Refusal("GET_BODY_CAP")
            if body.read(1): raise Refusal("GET_BODY_OVERRUN")
        finally: body.close()
        if len(got) != len(delta_raw) or digest(got) != DELTA_SHA or got != delta_raw: raise Refusal("GET_BODY_MISMATCH")
        if response.get("ETag") != etag or response.get("ContentLength") != len(delta_raw): raise Refusal("GET_METADATA_MISMATCH")
        if version is not None and response.get("VersionId") != version: raise Refusal("GET_VERSION_MISMATCH")
        proof = {"schema": "v9-delta-s3-full-readback-v1", "status": "DELTA_CONDITIONAL_PUT_AND_FULL_GET_VERIFIED",
                 "review_sha256": review_sha, "delta_ref": {"path": DELTA_REL, "bytes": len(delta_raw), "sha256": DELTA_SHA},
                 "bucket": BUCKET, "key": dest_key, "etag": etag, "version_id": response.get("VersionId", version),
                 "bytes": len(got), "sha256": digest(got), "put_request_id": put.get("ResponseMetadata", {}).get("RequestId"),
                 "caller_identity": {"account": ident["Account"], "arn": ident["Arn"]},
                 "sts_response": identity_meta, "put_response": put_meta, "get_response": get_meta,
                 "v10_head_response": head_meta if review["v10_head_check"] else None,
                 "network_call_count": calls,
                 "campaign_admission": False, "deployment_authorized": False, "archive_eviction_authorized": False,
                 "archive_restored": False, "lambda_invoked": False}
        write_new(run_dir / "final-proof.json", proof)
        return proof
    except Exception as exc:
        # Store only a stable error class/code, never SDK messages, URLs or credentials.
        fail = {"schema": "v9-delta-s3-preservation-failure-v1", "status": "FAILED_OR_PARTIAL_RETAINED_NO_RETRY",
                "error_code": getattr(exc, "code", type(exc).__name__), "network_calls_started": calls,
                "failed_utc": utc(), "partial_remote_object_may_exist": calls >= 3,
                "campaign_admission": False, "deployment_authorized": False, "archive_eviction_authorized": False}
        try: write_new(run_dir / "failure.json", fail)
        except FileExistsError: pass
        raise


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--verify-local", action="store_true")
    ap.add_argument("--execute", action="store_true")
    ap.add_argument("--review-sha256")
    args = ap.parse_args()
    if args.verify_local and args.execute: raise SystemExit("CONFLICTING_MODE_FLAGS")
    if args.execute:
        if not args.review_sha256: raise SystemExit("REVIEW_SHA_REQUIRED")
        print(json.dumps(execute(args.review_sha256), sort_keys=True))
    else:
        print(json.dumps(local_plan(), sort_keys=True))


if __name__ == "__main__": main()
