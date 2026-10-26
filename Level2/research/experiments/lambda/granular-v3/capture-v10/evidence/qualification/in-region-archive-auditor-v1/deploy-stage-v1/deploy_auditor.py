#!/usr/bin/env python3
"""Inspect or create one new, immutable in-region archive-auditor Lambda.

Default is read-only --inspect. --apply is intentionally review-receipt gated.
This script never updates or deletes an existing function and never invokes it.
"""
from __future__ import annotations

import argparse
import base64
from botocore.config import Config
from botocore.exceptions import ClientError
import hashlib
import json
import os
from pathlib import Path
import sys
import time

HERE = Path(__file__).resolve().parent
PACKAGE_DIR = HERE / "package"
EXPECTED_ACCOUNT = "356764711652"
EXPECTED_REGION = "us-west-1"
EXPECTED_PROFILE = "edinburgh-shyam"
EXPECTED_BUCKET = "harsh-lambda-full-v1-356764711652"
EXPECTED_ROLE = "arn:aws:iam::356764711652:role/LambdaBasicExecutionRole-harsh"
CAMPAIGN_PREFIX = "campaigns/lambda-granular-v3-capture-r10"
AWS_CONFIG = Config(connect_timeout=5, read_timeout=30,
                    retries={"mode": "standard", "total_max_attempts": 1})


def canonical(value: object) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=True, allow_nan=False).encode("utf-8")


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def file_sha(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while block := stream.read(1024 * 1024):
            digest.update(block)
    return digest.hexdigest()


def load_package() -> dict:
    paths = {name: PACKAGE_DIR / name for name in
             ("auditor.zip", "source-manifest.json", "dependency-lock.json",
              "deployment-config.json", "build-receipt.json")}
    for name, path in paths.items():
        if not path.is_file() or path.is_symlink():
            raise ValueError(f"PACKAGE_INPUT_MISSING_OR_SYMLINK:{name}")
    package_sha = file_sha(paths["auditor.zip"])
    manifest_sha = file_sha(paths["source-manifest.json"])
    dependency_lock_sha = file_sha(paths["dependency-lock.json"])
    config_raw = paths["deployment-config.json"].read_bytes()
    config = json.loads(config_raw)
    receipt_raw = paths["build-receipt.json"].read_bytes()
    receipt = json.loads(receipt_raw)
    expected_scripts = {
        "package_builder.py": file_sha(HERE / "package_builder.py"),
        "deploy_auditor.py": file_sha(Path(__file__).resolve()),
        "admission.py": file_sha(HERE / "admission.py"),
        "test_deploy_recipe.py": file_sha(HERE / "test_deploy_recipe.py"),
    }
    if (receipt.get("package_sha256") != package_sha
            or receipt.get("source_manifest_sha256") != manifest_sha
            or receipt.get("dependency_lock_sha256") != dependency_lock_sha
            or receipt.get("deployment_config_sha256") != sha(config_raw)
            or config.get("auditor_code_sha256") != package_sha
            or config.get("source_manifest_sha256") != manifest_sha
            or config.get("campaign_config_sha256") != receipt.get("campaign_config_sha256")
            or receipt.get("mock_tests", {}).get("status") != "PASS"
            or receipt.get("deployment_mock_tests", {}).get("status") != "PASS"
            or receipt.get("package_import", {}).get("status") != "PASS"
            or receipt.get("workflow_scripts") != expected_scripts
            or receipt.get("reproducibility") != "two consecutive independently assembled ZIP byte streams matched"):
        raise ValueError("PACKAGE_RECEIPT_OR_SELF_PIN_MISMATCH")
    if (config.get("bucket") != EXPECTED_BUCKET or config.get("region") != EXPECTED_REGION
            or config.get("campaign_id") != "lambda-granular-v3-capture-r10"
            or config.get("function", {}).get("role_arn") != EXPECTED_ROLE):
        raise ValueError("DEPLOYMENT_CONFIG_IDENTITY_MISMATCH")
    code_sha_b64 = base64.b64encode(bytes.fromhex(package_sha)).decode("ascii")
    source_prefix = package_sha[:12]
    function_name = f"harsh-lambda-granular-v3-r10-analysis-{source_prefix}"
    function_arn = f"arn:aws:lambda:{EXPECTED_REGION}:{EXPECTED_ACCOUNT}:function:{function_name}"
    object_key = f"{CAMPAIGN_PREFIX}/auditor-packages/{manifest_sha[:16]}/{package_sha}.zip"
    return {
        **paths,
        "config": config,
        "receipt": receipt,
        "package_sha256": package_sha,
        "package_sha256_b64": code_sha_b64,
        "source_manifest_sha256": manifest_sha,
        "dependency_lock_sha256": dependency_lock_sha,
        "deployment_config_sha256": sha(config_raw),
        "build_receipt_sha256": sha(receipt_raw),
        "function_name": function_name,
        "function_arn": function_arn,
        "object_key": object_key,
        "zip_bytes": paths["auditor.zip"].stat().st_size,
        "env": {
            "AUDITOR_SESSION_CONFIG": canonical(config).decode("utf-8"),
            "AUDITOR_CODE_SHA256": package_sha,
        },
    }


def _not_found(error: BaseException) -> bool:
    if isinstance(error, ClientError):
        response = error.response
        return (response.get("Error", {}).get("Code") in {"ResourceNotFoundException", "404", "NoSuchKey"}
                or response.get("ResponseMetadata", {}).get("HTTPStatusCode") == 404)
    return False


def identity_and_clients():
    import boto3
    session = boto3.Session(profile_name=EXPECTED_PROFILE, region_name=EXPECTED_REGION)
    sts = session.client("sts", config=AWS_CONFIG)
    identity = sts.get_caller_identity()
    if identity.get("Account") != EXPECTED_ACCOUNT:
        raise ValueError("AWS_CALLER_ACCOUNT_MISMATCH")
    return identity, session.client("s3", config=AWS_CONFIG), session.client("lambda", config=AWS_CONFIG)


def verify_s3_package(s3, spec: dict, *, allow_absent: bool) -> dict:
    try:
        head = s3.head_object(Bucket=EXPECTED_BUCKET, Key=spec["object_key"], ChecksumMode="ENABLED")
    except ClientError as error:
        if _not_found(error) and allow_absent:
            return {"state": "ABSENT"}
        raise
    expected_len = spec["zip_bytes"]
    if head.get("ContentLength") != expected_len:
        raise ValueError("REMOTE_PACKAGE_LENGTH_MISMATCH")
    if head.get("Metadata", {}).get("sha256") != spec["package_sha256"]:
        raise ValueError("REMOTE_PACKAGE_METADATA_SHA_MISMATCH")
    if head.get("Metadata", {}).get("source-manifest-sha256") != spec["source_manifest_sha256"]:
        raise ValueError("REMOTE_PACKAGE_SOURCE_MANIFEST_METADATA_MISMATCH")
    params = {"Bucket": EXPECTED_BUCKET, "Key": spec["object_key"]}
    if head.get("VersionId"):
        params["VersionId"] = head["VersionId"]
    elif head.get("ETag"):
        params["IfMatch"] = head["ETag"]
    response = s3.get_object(**params)
    digest = hashlib.sha256()
    length = 0
    body = response.get("Body")
    if body is None:
        raise ValueError("REMOTE_PACKAGE_BODY_MISSING")
    try:
        while block := body.read(1024 * 1024):
            digest.update(block)
            length += len(block)
    finally:
        body.close()
    if length != expected_len or digest.hexdigest() != spec["package_sha256"]:
        raise ValueError("REMOTE_PACKAGE_FULL_GET_MISMATCH")
    return {"state": "VERIFIED", "version_id": head.get("VersionId"),
            "etag": head.get("ETag"), "bytes": length, "sha256": digest.hexdigest()}


def validate_function_config(actual: dict, spec: dict, qualifier: str, *, allow_pending: bool = False) -> dict:
    config = spec["config"]["function"]
    expected = {
        "FunctionName": spec["function_name"],
        "Version": qualifier,
        "Runtime": "python3.13",
        "Architectures": ["x86_64"],
        "Handler": "session_handler.lambda_handler",
        "Role": EXPECTED_ROLE,
        "MemorySize": 3072,
        "Timeout": 900,
        "EphemeralStorage": {"Size": 10240},
        "CodeSha256": spec["package_sha256_b64"],
        "Environment": {"Variables": spec["env"]},
    }
    differences = [key for key, value in expected.items() if actual.get(key) != value]
    if differences:
        raise ValueError("FUNCTION_CONFIG_MISMATCH:" + ",".join(differences))
    allowed_states = {"Active", "Pending"} if allow_pending else {"Active"}
    if actual.get("State") not in allowed_states:
        raise ValueError("FUNCTION_STATE_NOT_ACTIVE:" + str(actual.get("State")))
    return {"function_name": spec["function_name"], "version": qualifier,
            "runtime": actual.get("Runtime"), "architecture": actual.get("Architectures"),
            "role": actual.get("Role"), "memory_mb": actual.get("MemorySize"),
            "timeout_seconds": actual.get("Timeout"),
            "ephemeral_storage_mb": actual.get("EphemeralStorage", {}).get("Size"),
            "code_sha256_base64": actual.get("CodeSha256"), "state": actual.get("State")}


def inspect(spec: dict) -> dict:
    identity, s3, lam = identity_and_clients()
    remote = verify_s3_package(s3, spec, allow_absent=True)
    try:
        latest = lam.get_function_configuration(FunctionName=spec["function_name"])
    except ClientError as error:
        if not _not_found(error):
            raise
        latest = None
    if latest is None:
        function = {"state": "ABSENT"}
    else:
        function = {"state": "EXISTS", "function_name": latest.get("FunctionName"),
                    "version": latest.get("Version"), "runtime": latest.get("Runtime"),
                    "role": latest.get("Role"), "code_sha256_base64": latest.get("CodeSha256"),
                    "config_matches": latest.get("Runtime") == "python3.13"
                    and latest.get("CodeSha256") == spec["package_sha256_b64"]
                    and latest.get("Handler") == "session_handler.lambda_handler"}
        try:
            published = lam.get_function_configuration(FunctionName=spec["function_name"], Qualifier="1")
        except ClientError as error:
            if not _not_found(error):
                raise
            published = None
        function["published_version_1"] = (
            validate_function_config(published, spec, "1", allow_pending=True)
            if published is not None else {"state": "ABSENT"})
    return {"mode": "inspect", "account": identity.get("Account"), "caller_arn": identity.get("Arn"),
            "region": EXPECTED_REGION, "bucket": EXPECTED_BUCKET,
            "package_sha256": spec["package_sha256"],
            "source_manifest_sha256": spec["source_manifest_sha256"],
            "deployment_config_sha256": spec["deployment_config_sha256"],
            "s3_package": remote, "function": function,
            "mutations": 0, "lambda_invocations": 0}


def _review_gate(path: Path, expected_sha: str, spec: dict) -> dict:
    if not path.is_file() or path.is_symlink():
        raise ValueError("ROOT_REVIEW_RECEIPT_MISSING_OR_SYMLINK")
    raw = path.read_bytes()
    if sha(raw) != expected_sha:
        raise ValueError("ROOT_REVIEW_RECEIPT_SHA_MISMATCH")
    review = json.loads(raw)
    expected = {
        "status": "APPROVED",
        "action": "CREATE_ARCHIVE_AUDITOR",
        "package_sha256": spec["package_sha256"],
        "source_manifest_sha256": spec["source_manifest_sha256"],
        "dependency_lock_sha256": spec["dependency_lock_sha256"],
        "deployment_config_sha256": spec["deployment_config_sha256"],
        "build_receipt_sha256": spec["build_receipt_sha256"],
        "function_name": spec["function_name"],
        "s3_object_key": spec["object_key"],
        "workflow_scripts": spec["receipt"]["workflow_scripts"],
    }
    if any(review.get(key) != value for key, value in expected.items()):
        raise ValueError("ROOT_REVIEW_RECEIPT_SCOPE_MISMATCH")
    return review


def _upload_immutable(s3, spec: dict) -> dict:
    raw = spec["auditor.zip"].read_bytes()
    if len(raw) != spec["zip_bytes"] or sha(raw) != spec["package_sha256"]:
        raise ValueError("LOCAL_PACKAGE_CHANGED_BEFORE_UPLOAD")
    try:
        s3.put_object(Bucket=EXPECTED_BUCKET, Key=spec["object_key"], Body=raw,
                      ContentType="application/zip", Metadata={"sha256": spec["package_sha256"],
                      "source-manifest-sha256": spec["source_manifest_sha256"]},
                      ChecksumSHA256=base64.b64encode(bytes.fromhex(spec["package_sha256"])).decode("ascii"),
                      IfNoneMatch="*")
    except ClientError as error:
        if error.response.get("Error", {}).get("Code") not in {"PreconditionFailed", "ConditionalRequestConflict", "412"}:
            raise
    remote = verify_s3_package(s3, spec, allow_absent=False)
    return remote


def _persist_action_record(action_dir: Path, name: str, value: dict) -> str:
    action_dir.mkdir(parents=True, exist_ok=True)
    path = action_dir / name
    if path.exists() or path.is_symlink():
        raise ValueError("ACTION_EVIDENCE_PATH_ALREADY_EXISTS:" + name)
    payload = canonical(value) + b"\n"
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "wb", closefd=False) as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
    finally:
        os.close(fd)
    directory_fd = os.open(action_dir, os.O_RDONLY)
    try:
        os.fsync(directory_fd)
    finally:
        os.close(directory_fd)
    return file_sha(path)


def apply_deployment(spec: dict, review_path: Path, review_sha: str, action_dir: Path) -> dict:
    _review_gate(review_path, review_sha, spec)
    action_dir = action_dir.resolve()
    if action_dir.exists() or action_dir.is_symlink():
        raise ValueError("ACTION_DIRECTORY_MUST_BE_FRESH")
    action_dir.mkdir(parents=True, exist_ok=False)
    identity, s3, lam = identity_and_clients()
    try:
        lam.get_function_configuration(FunctionName=spec["function_name"])
    except ClientError as error:
        if not _not_found(error):
            raise
    else:
        raise ValueError("FUNCTION_NAME_ALREADY_EXISTS; inspect and reconcile, never update or overwrite")
    remote = _upload_immutable(s3, spec)
    configuration = spec["config"]["function"]
    create = {
        "FunctionName": spec["function_name"],
        "Runtime": "python3.13",
        "Role": EXPECTED_ROLE,
        "Handler": "session_handler.lambda_handler",
        "Code": {"S3Bucket": EXPECTED_BUCKET, "S3Key": spec["object_key"]},
        "Description": "Posthoc in-region archive auditor; separate from capture worker",
        "Timeout": 900,
        "MemorySize": 3072,
        "Publish": True,
        "PackageType": "Zip",
        "Architectures": ["x86_64"],
        "EphemeralStorage": {"Size": 10240},
        "Environment": {"Variables": spec["env"]},
        "Tags": {"Name": spec["function_name"], "Project": "lambda-granular-v3-capture-r10",
                 "Owner": "harshkashyap", "Purpose": "ArchiveAuditor", "Campaign": "lambda-granular-v3-capture-r10",
                 "SourceManifestSHA256": spec["source_manifest_sha256"],
                 "PackageSHA256": spec["package_sha256"]},
    }
    if remote.get("version_id") not in (None, "", "null"):
        create["Code"]["S3ObjectVersion"] = remote["version_id"]
    if configuration["memory_mb"] != create["MemorySize"]:
        raise ValueError("PACKAGE_CONFIG_MEMORY_MISMATCH")
    _persist_action_record(action_dir, "create-request.json", {
        "record_type": "CREATE_REQUEST", "function_name": spec["function_name"],
        "function_config": create,
        "package_sha256": spec["package_sha256"],
        "source_manifest_sha256": spec["source_manifest_sha256"],
        "deployment_config_sha256": spec["deployment_config_sha256"],
        "review_sha256": review_sha,
    })
    try:
        created = lam.create_function(**create)
    except BaseException as error:
        _persist_action_record(action_dir, "create-transport-error.json", {
            "record_type": "CREATE_TRANSPORT_ERROR", "function_name": spec["function_name"],
            "error_type": type(error).__name__, "error": str(error)[:2048],
        })
        # A lost response may follow successful creation. Reconcile once; never issue
        # another create or update from this error path.
        try:
            latest = lam.get_function_configuration(FunctionName=spec["function_name"])
        except BaseException:
            latest = None
        version_one = None
        if latest is not None:
            try:
                version_one = lam.get_function_configuration(
                    FunctionName=spec["function_name"], Qualifier="1")
            except BaseException:
                version_one = None
        v1_check = None
        if version_one is not None:
            try:
                v1_check = validate_function_config(version_one, spec, "1")
            except ValueError as mismatch:
                v1_check = {"state": "MISMATCH", "reason": str(mismatch)}
        return {"status": "AMBIGUOUS_CREATE_RESPONSE", "error_type": type(error).__name__,
                "latest_exists": latest is not None,
                "latest_code_sha256": latest.get("CodeSha256") if latest else None,
                "published_version_1": v1_check,
                "action_dir": str(action_dir),
                "instruction": "preserve evidence and run --inspect; do not retry create"}
    try:
        create_response_sha = _persist_action_record(action_dir, "create-response.json", {
            "record_type": "CREATE_RESPONSE", "function_name": spec["function_name"],
            "response": created,
        })
    except BaseException as error:
        # Creation is known to have returned, but its exact acknowledgement was
        # not durably captured. Never treat this as a transport ambiguity or retry.
        return {"status": "CREATE_ACK_NOT_DURABLE", "error_type": type(error).__name__,
                "version": created.get("Version"), "code_sha256": created.get("CodeSha256"),
                "action_dir": str(action_dir),
                "instruction": "preserve this process output and reconcile with read-only GETs"}
    version = created.get("Version")
    if not isinstance(version, str) or not version.isdigit():
        raise ValueError("CREATE_RESPONSE_VERSION_MISSING")
    if created.get("CodeSha256") != spec["package_sha256_b64"]:
        raise ValueError("CREATE_RESPONSE_CODE_SHA_MISMATCH")
    deadline = time.monotonic() + 180
    actual = None
    while time.monotonic() < deadline:
        actual = lam.get_function_configuration(FunctionName=spec["function_name"], Qualifier=version)
        if actual.get("State") == "Active" and actual.get("LastUpdateStatus") in (None, "Successful"):
            break
        time.sleep(5)
    if actual is None:
        raise ValueError("PUBLISHED_VERSION_GET_FAILED")
    if actual.get("State") != "Active":
        return {"status": "PENDING_VERIFICATION_TIMEOUT", "version": version,
                "state": actual.get("State"), "last_update_status": actual.get("LastUpdateStatus"),
                "create_response_sha256": create_response_sha, "action_dir": str(action_dir),
                "instruction": "preserve evidence; inspect and reconcile, do not create again"}
    verified = validate_function_config(actual, spec, version)
    return {"status": "CREATED_AND_VERIFIED", "account": identity["Account"],
            "function": verified, "function_arn": spec["function_arn"] + ":" + version,
            "s3_package": remote, "create_response_sha256": create_response_sha,
            "action_dir": str(action_dir),
            "lambda_invocations": 0, "query_invocations": 0}


def main() -> int:
    ap = argparse.ArgumentParser()
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--inspect", action="store_true", help="read-only fresh account/S3/function GET checks (default)")
    mode.add_argument("--apply", action="store_true", help="conditional package upload and create a new versioned function")
    ap.add_argument("--review-receipt", type=Path)
    ap.add_argument("--review-sha256")
    ap.add_argument("--action-dir", type=Path,
                    help="fresh directory for fsynced create response/error and deployment evidence")
    args = ap.parse_args()
    spec = load_package()
    if not args.apply:
        result = inspect(spec)
    else:
        if not args.review_receipt or not args.review_sha256:
            raise SystemExit("--apply requires a root-reviewed receipt path and exact SHA-256")
        if args.action_dir is None:
            raise SystemExit("--apply requires --action-dir")
        result = apply_deployment(spec, args.review_receipt, args.review_sha256, args.action_dir)
    print(json.dumps(result, sort_keys=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
