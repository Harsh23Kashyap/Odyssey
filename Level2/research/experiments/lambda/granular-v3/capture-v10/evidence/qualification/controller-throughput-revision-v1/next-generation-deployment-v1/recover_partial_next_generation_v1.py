#!/usr/bin/env python3
"""Reconcile a partially created immutable Lambda generation without re-publishing its layer.

Default mode is --inspect and performs AWS GET/list operations only. --apply must
be reviewed separately. A missing $LATEST and empty version listing are required
before any new function is created. Any transport ambiguity stops the run so the
next run can inspect live AWS state before taking another action.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import sys
import time
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
GENERATION = ROOT / "evidence/deployment/generations/8e9c080bdedb0feed15c9400cd94d2e94f19cda382f839e90c15acccd2489f4f/223b10ea12568c382b55c5ee08c471abd0ba25364c66916b037688c1d6cf90f8"
PLAN_PATH = HERE / "next-generation-plan.json"
PREP_PATH = HERE / "plan-preparation-receipt.json"
PLAN_SHA = "d1e32b5eaa2261f532afd62722d54836af1fbc653b752d0e85b41279bb1d119e"
PREP_SHA = "6c72f955d574d9314e1613791b9255be1e8ffd3435f3ef27223e36714d9c1f02"
FREEZE_SHA = "8e9c080bdedb0feed15c9400cd94d2e94f19cda382f839e90c15acccd2489f4f"
BUILD_SHA = "223b10ea12568c382b55c5ee08c471abd0ba25364c66916b037688c1d6cf90f8"
WORKER_SHA = "8c5f42192fa57cb3315b9f027ca2a239bd6ae3eaf01c09c0f9ad3b2a2f6a20ea"
LAYER_SHA = "613d82e995075e5712363269d3f56a577908a34fa0ee6edb7a8dbbe7faa29db7"
QUALIFICATION_SHA = "85b57466c14e80beb116f90c424342a8d3ea2b43c0af403fe4ca6c594c697d52"
FAILED_ACTION = ROOT / "evidence/actions/806d1d3366d643bf9423a679d0ae8baf"
FAILED_TERMINAL_SHA = "886442f8ac893a08de8f3cef5fe63673f555efc3b4b005a7a90dfe381e3dfc68"
FAILED_3072_REQUEST_SHA = "14640216f995d104d6a3d8513b70401aa643418d335e4d6dab2abe3bc9da53d3"
FAILED_3072_RESPONSE_SHA = "5c292b3a482c9a2c327b4b8ebf58186f6004f5ddec3dc93e49d7fde828530d8f"
READONLY_PROBE = ROOT / "evidence/actions/221ff77512f445df8d1cb8f32a460d51"
READONLY_PROBE_TERMINAL_SHA = "f77c3fd6365f64dd4d8f3e469c2079402a6fec74ab0fe7d336f5fe982dff58c5"
READONLY_PROBE_OUTPUT_SHA = "b1f0f3d6bea198d87242d170c0810c7b349a8c729468431f7b4e915cb9528205"
WORKER_RECEIPT_SHA = "193e8c647ab6312583ff6314cfa82bdd705bd6896c0f18b6f8695c155f3f081e"
LAYER_RECEIPT_SHA = "c18d828dd5cce4833a6d324ffb7e8b95f60a646a30b8bef999e285f3506bc948"
LAYER_RECORD_SHA = "6c9301371a96fea51bcb98838a660710a3c1b905ab89564fe7190af4174a721c"
EXISTING_1769_ROW_SHA = "0dde0e1a83dffb62a9e18976b52538efeee92668607743d0873a69e8b5b6a28c"
OWNER = "356764711652"
REVIEWED_ARN_PREFIX = "arn:aws:iam::356764711652:user/harsh"


def require(ok: bool, code: str) -> None:
    if not ok:
        raise RuntimeError(code)


def sha_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha_file(path: Path) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def load(path: Path, code: str) -> Any:
    try:
        return json.loads(path.read_text())
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise RuntimeError(code) from exc


def aws_config():
    from botocore.config import Config
    # One bounded request attempt per client. A failed write is reconciled by
    # the next invocation's unqualified GET and version listing, never retried.
    return Config(connect_timeout=10, read_timeout=25,
                  retries={"total_max_attempts": 1}, max_pool_connections=2,
                  tcp_keepalive=True, s3={"addressing_style": "path"})


def new_client(session, service: str):
    return session.client(service, config=aws_config())


def verify_s3_object(session, receipt: dict[str, Any], expected_sha: str, expected_size: int,
                     expected_key: str, bucket: str) -> dict[str, Any]:
    require(receipt.get("key") == expected_key
            and receipt.get("sha256") == expected_sha
            and receipt.get("bytes") == expected_size
            and receipt.get("full_get_sha256_verified") is True
            and isinstance(receipt.get("etag"), str)
            and bool(receipt.get("etag")), "PINNED_S3_FULL_GET_RECEIPT_INVALID")
    client = new_client(session, "s3")
    args = {"Bucket": bucket, "Key": expected_key, "ExpectedBucketOwner": OWNER,
            "ChecksumMode": "ENABLED"}
    if receipt.get("version_id"):
        args["VersionId"] = receipt["version_id"]
    head = client.head_object(**args)
    checksum = base64.b64encode(bytes.fromhex(expected_sha)).decode("ascii")
    require(head.get("ContentLength") == expected_size
            and head.get("Metadata", {}).get("sha256") == expected_sha
            and head.get("ChecksumSHA256") == checksum
            and head.get("ETag") == receipt.get("etag")
            and (not receipt.get("version_id") or head.get("VersionId") == receipt["version_id"])
            and (not receipt.get("head_version_id") or head.get("VersionId") == receipt["head_version_id"]),
            "REMOTE_S3_HEAD_NO_LONGER_MATCHES_FULL_GET_RECEIPT")
    return {"key": expected_key, "sha256": expected_sha, "bytes": expected_size,
            "etag": head["ETag"], "version_id": head.get("VersionId"),
            "full_get_receipt_sha256": sha_bytes(json.dumps(receipt, sort_keys=True).encode())}


def tags_for(session, function_arn: str) -> dict[str, str]:
    base_arn = (function_arn.rsplit(":", 1)[0]
                if len(function_arn.split(":")) == 8 else function_arn)
    return new_client(session, "lambda").list_tags(Resource=base_arn).get("Tags", {})


def get_published_one(session, function_name: str) -> dict[str, Any] | None:
    client = new_client(session, "lambda")
    try:
        return client.get_function_configuration(FunctionName=function_name, Qualifier="1")
    except client.exceptions.ResourceNotFoundException:
        return None


def get_latest(session, function_name: str) -> dict[str, Any] | None:
    client = new_client(session, "lambda")
    try:
        return client.get_function_configuration(FunctionName=function_name)
    except client.exceptions.ResourceNotFoundException:
        require(get_published_one(session, function_name) is None,
                "LATEST_MISSING_BUT_PUBLISHED_VERSION_1_EXISTS_RECONCILE")
        return None


def wait_active(session, function_name: str, qualifier: str | None) -> dict[str, Any]:
    for attempt in range(20):
        client = new_client(session, "lambda")
        request = {"FunctionName": function_name}
        if qualifier:
            request["Qualifier"] = qualifier
        try:
            actual = client.get_function_configuration(**request)
        except client.exceptions.ResourceNotFoundException:
            actual = None
        if actual and actual.get("State") == "Active" and actual.get("LastUpdateStatus") in (None, "Successful"):
            return actual
        if actual and actual.get("State") not in ("Pending", "Active"):
            raise RuntimeError("LAMBDA_FUNCTION_STATE_NOT_RECOVERABLE:" + str(actual.get("State")))
        if attempt < 19:
            time.sleep(3)
    raise RuntimeError("BOUNDED_WAIT_FOR_ACTIVE_FUNCTION_EXPIRED:" + function_name + ":" + str(qualifier))


def verify_exact_function(session, function_name: str, expected: dict[str, Any], package_sha: str,
                          source_sha: str) -> tuple[dict[str, Any] | None, dict[str, Any] | None, str]:
    """Unqualified $LATEST GET first; never infer absence from qualifier 1 alone."""
    latest = get_latest(session, function_name)
    if latest is None:
        require(get_published_one(session, function_name) is None,
                "FUNCTION_ABSENCE_NOT_ESTABLISHED_BY_LATEST_AND_VERSION_1_GET")
        return None, None, "CONFIRMED_ABSENT"

    latest = wait_active(session, function_name, None)
    from controller import validate_function
    validate_function(latest, expected, package_sha)
    tags = tags_for(session, latest["FunctionArn"])
    require(tags.get("campaign") == expected["Environment"]["Variables"]["CAMPAIGN_ID"]
            and tags.get("source_freeze") == source_sha,
            "LATEST_FUNCTION_OWNERSHIP_TAG_MISMATCH")

    version = None
    for attempt in range(20):
        version = get_published_one(session, function_name)
        if version is not None and version.get("State") == "Active":
            break
        if attempt < 19:
            time.sleep(3)
    require(version is not None, "PUBLISHED_VERSION_1_NOT_VISIBLE_AFTER_BOUNDED_WAIT")
    version = wait_active(session, function_name, "1")
    validate_function(version, expected, package_sha)
    version_tags = tags_for(session, version["FunctionArn"])
    require(version_tags.get("campaign") == expected["Environment"]["Variables"]["CAMPAIGN_ID"]
            and version_tags.get("source_freeze") == source_sha,
            "PUBLISHED_FUNCTION_OWNERSHIP_TAG_MISMATCH")
    return latest, version, "PUBLISHED_VERSION_1_MATCHES"


def main() -> None:
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--inspect", action="store_true",
                       help="read AWS state and print exact reconcile/create actions; this is the default")
    mode.add_argument("--apply", action="store_true",
                       help="recover an accepted create and create only exact names proven absent")
    args = parser.parse_args()
    sys.path.insert(0, str(ROOT / "python"))
    from actions import atomic_create_json, run_action
    from archive import verify_sources
    from campaign import campaign_lock, configuration, launch_preconditions
    from controller import (build_artifact_path, function_config, platform_capture_mode)
    from deployment_generation import (generation_index_path, resolve_generation,
                                       validate_generation_index)

    config = configuration(ROOT)
    launch_preconditions(ROOT)
    require(verify_sources(ROOT) == FREEZE_SHA, "ACTIVE_SOURCE_FREEZE_CHANGED")
    require(sha_file(ROOT / "evidence/source/freeze.json") == FREEZE_SHA
            and sha_file(ROOT / "evidence/build/manifest.json") == BUILD_SHA
            and sha_file(ROOT / "evidence/qualification/telemetry-allocation-x86.json") == QUALIFICATION_SHA,
            "QUALIFIED_GENERATION_OR_LOCAL_RECEIPT_CHANGED")
    plan = load(PLAN_PATH, "NEXT_GENERATION_PLAN_MISSING")
    prep = load(PREP_PATH, "NEXT_GENERATION_PLAN_PREPARATION_RECEIPT_MISSING")
    require(sha_file(PLAN_PATH) == PLAN_SHA and sha_file(PREP_PATH) == PREP_SHA
            and sha_file(PLAN_PATH) == prep.get("plan_sha256")
            and plan.get("status") == "PREPARED_LOCAL_ONLY_NOT_DEPLOYED"
            and plan.get("aws_calls_made") is False,
            "PREPARED_GENERATION_PLAN_CHANGED")
    package = build_artifact_path(ROOT, "worker_package_path", "worker.zip")
    layer_package = build_artifact_path(ROOT, "telemetry_layer_path", "telemetry-layer.zip")
    generation = resolve_generation(ROOT, config, package, layer_package)
    require((generation.source_freeze_sha256, generation.build_manifest_sha256,
             generation.worker_package_sha256, generation.telemetry_layer_sha256)
            == (FREEZE_SHA, BUILD_SHA, WORKER_SHA, LAYER_SHA), "GENERATION_IDENTITY_CHANGED")
    require(str(generation.directory.resolve()) == str(GENERATION.resolve()), "GENERATION_DIRECTORY_CHANGED")
    require(platform_capture_mode(config) == "telemetry_api", "CAPTURE_MODE_CHANGED")
    require((config["aws"]["account"], config["aws"]["region"], config["aws"]["profile"], config["aws"]["bucket"])
            == (OWNER, "us-west-1", "edinburgh-shyam", "harsh-lambda-full-v1-356764711652"),
            "DEPLOYMENT_AWS_TARGET_CHANGED")

    worker_receipt_path = GENERATION / "s3-worker-package.json"
    layer_receipt_path = GENERATION / "s3-telemetry-layer-package.json"
    layer_record_path = GENERATION / "telemetry-layer.json"
    worker_receipt = load(worker_receipt_path, "WORKER_S3_RECEIPT_MISSING")
    layer_receipt = load(layer_receipt_path, "LAYER_S3_RECEIPT_MISSING")
    layer_record = load(layer_record_path, "PUBLISHED_LAYER_RECORD_MISSING")
    require(sha_file(worker_receipt_path) == WORKER_RECEIPT_SHA
            and sha_file(layer_receipt_path) == LAYER_RECEIPT_SHA
            and sha_file(layer_record_path) == LAYER_RECORD_SHA,
            "PRESERVED_S3_OR_LAYER_RECEIPT_BYTES_CHANGED")
    require(sha_file(GENERATION / "1769.json") == EXISTING_1769_ROW_SHA,
            "EXISTING_1769_ROW_CHANGED")
    require(sha_file(FAILED_ACTION / "terminal.json") == FAILED_TERMINAL_SHA
            and sha_file(FAILED_ACTION / "3072-create-started.json") == FAILED_3072_REQUEST_SHA
            and sha_file(FAILED_ACTION / "3072-create-response.json") == FAILED_3072_RESPONSE_SHA,
            "FAILED_3072_CREATE_REQUEST_RESPONSE_PROOF_CHANGED")
    require(sha_file(READONLY_PROBE / "terminal.json") == READONLY_PROBE_TERMINAL_SHA
            and sha_file(READONLY_PROBE / "command.stdout.log") == READONLY_PROBE_OUTPUT_SHA,
            "READONLY_AWS_PROBE_PROOF_CHANGED")
    failed = load(FAILED_ACTION / "terminal.json", "FAILED_ACTION_RECEIPT_INVALID")
    require(failed.get("status") == "FAILED"
            and failed.get("error", {}).get("type") == "ConnectionClosedError",
            "FAILED_CREATE_TRANSPORT_RECEIPT_NOT_AMBIGUOUS")
    failed_request = load(FAILED_ACTION / "3072-create-started.json", "FAILED_3072_CREATE_REQUEST_INVALID")
    failed_response = load(FAILED_ACTION / "3072-create-response.json", "FAILED_3072_CREATE_RESPONSE_INVALID")
    require(failed_request.get("function_config", {}).get("FunctionName", "").endswith("-m3072")
            and failed_request.get("publish") is True
            and failed_response.get("Version") == "1"
            and failed_response.get("CodeSha256") == base64.b64encode(bytes.fromhex(WORKER_SHA)).decode(),
            "AMBIGUOUS_3072_CREATE_RESPONSE_ARTIFACT_MISMATCH")

    from botocore.exceptions import BotoCoreError, ClientError
    import boto3
    session = boto3.Session(profile_name=config["aws"]["profile"], region_name=config["aws"]["region"])
    identity = new_client(session, "sts").get_caller_identity()
    require(identity.get("Account") == OWNER
            and str(identity.get("Arn", "")).startswith(REVIEWED_ARN_PREFIX),
            "AWS_CALLER_ACCOUNT_OR_REVIEWED_IAM_HARSH_IDENTITY_MISMATCH")

    s3_proofs = {
        "worker": verify_s3_object(session, worker_receipt, WORKER_SHA,
                                   package.stat().st_size, worker_receipt["key"], config["aws"]["bucket"]),
        "layer": verify_s3_object(session, layer_receipt, LAYER_SHA,
                                  layer_package.stat().st_size, layer_receipt["key"], config["aws"]["bucket"]),
    }
    require(layer_record.get("source_freeze_sha256") == FREEZE_SHA
            and layer_record.get("build_manifest_sha256") == BUILD_SHA
            and layer_record.get("package_sha256") == LAYER_SHA
            and layer_record.get("fresh_get_verified") is True,
            "PUBLISHED_LAYER_RECORD_IDENTITY_MISMATCH")
    layer_name = layer_record["layer_name"]
    layer_version = layer_record["version"]
    actual_layer = new_client(session, "lambda").get_layer_version(
        LayerName=layer_name, VersionNumber=layer_version)
    require(actual_layer.get("LayerVersionArn") == layer_record.get("arn")
            and actual_layer.get("Version") == layer_version
            and actual_layer.get("Description") == layer_record.get("description")
            and actual_layer.get("Content", {}).get("CodeSha256") == base64.b64encode(bytes.fromhex(LAYER_SHA)).decode()
            and actual_layer.get("CompatibleArchitectures") == ["x86_64"]
            and actual_layer.get("CompatibleRuntimes") == ["provided.al2023"],
            "PUBLISHED_LAYER_GET_MISMATCH_NO_REPUBLISH")

    memory_values = list(config["matrix"]["memory_mb"])
    require(memory_values == [1769, 3072, 6144, 10240], "EXPECTED_FUNCTION_MEMORY_SET_CHANGED")
    expected_by_memory = {
        memory: function_config(config, memory, WORKER_SHA, layer_record["arn"], LAYER_SHA,
                                generation.function_prefix)
        for memory in memory_values
    }

    def inspect_all() -> dict[int, dict[str, Any]]:
        states = {}
        for memory in memory_values:
            name = expected_by_memory[memory]["FunctionName"]
            latest, version, state = verify_exact_function(session, name, expected_by_memory[memory],
                                                           WORKER_SHA, FREEZE_SHA)
            if memory == 1769:
                require(version is not None and state == "PUBLISHED_VERSION_1_MATCHES",
                        "1769_EXISTING_FUNCTION_NOT_VERIFIED")
                existing_row = load(GENERATION / "1769.json", "1769_GENERATION_ROW_MISSING")
                require(existing_row.get("function_name") == name and existing_row.get("version") == "1"
                        and existing_row.get("configuration", {}).get("CodeSha256") == version.get("CodeSha256")
                        and existing_row.get("source_freeze_sha256") == FREEZE_SHA
                        and existing_row.get("build_manifest_sha256") == BUILD_SHA,
                        "1769_EXISTING_ROW_DOES_NOT_MATCH_LIVE_FUNCTION")
            if memory == 3072:
                require(version is not None and state == "PUBLISHED_VERSION_1_MATCHES",
                        "ACCEPTED_3072_CREATE_NOT_LIVE; NEVER_RECREATE_THIS_NAME")
            states[memory] = {"function_name": name, "status": state,
                              "latest_state": latest.get("State") if latest else None,
                              "published_version": version.get("Version") if version else None,
                              "memory_mb": memory,
                              "code_sha256_matches": bool(version and version.get("CodeSha256") == base64.b64encode(bytes.fromhex(WORKER_SHA)).decode())}
        return states

    inputs = [Path(__file__).resolve(), PLAN_PATH, PREP_PATH,
              ROOT / "evidence/source/freeze.json", ROOT / "evidence/build/manifest.json",
              ROOT / "evidence/qualification/telemetry-allocation-x86.json",
              worker_receipt_path, layer_receipt_path, layer_record_path,
              GENERATION / "1769.json", FAILED_ACTION / "terminal.json",
              FAILED_ACTION / "3072-create-started.json", FAILED_ACTION / "3072-create-response.json",
              READONLY_PROBE / "terminal.json", READONLY_PROBE / "command.stdout.log",
              ROOT / "config/campaign.json"]
    for receipt_path in (worker_receipt_path, layer_receipt_path):
        require(receipt_path.is_file(), "S3_RECEIPT_NOT_FOUND")

    with campaign_lock(ROOT):
        from actions import digest
        def action(action_dir: Path) -> dict[str, Any]:
            before_1769 = (GENERATION / "1769.json").read_bytes()
            states = inspect_all()  # all names are read before any create
            absent = [memory for memory in memory_values if states[memory]["status"] == "CONFIRMED_ABSENT"]
            if not args.apply:
                return {"status": "INSPECTED_NO_LAMBDA_MUTATIONS",
                        "states": list(states.values()), "would_create_absent": absent,
                        "would_recover_existing_rows": [memory for memory in memory_values
                            if states[memory]["status"] == "PUBLISHED_VERSION_1_MATCHES"
                            and not (GENERATION / (str(memory) + ".json")).exists()],
                        "s3_full_get_receipts_preserved": True, "layer_republished": False,
                        "invoked": False}

            rows = []
            for memory in memory_values:
                name = expected_by_memory[memory]["FunctionName"]
                row_path = GENERATION / (str(memory) + ".json")
                latest, version, state = verify_exact_function(session, name, expected_by_memory[memory],
                                                               WORKER_SHA, FREEZE_SHA)
                if version is None and state == "CONFIRMED_ABSENT":
                    # A fresh unqualified GET and an empty published-version list
                    # are required immediately before the create. Any connection
                    # failure exits and leaves the next run to reconcile live state.
                    atomic_create_json(action_dir / (str(memory) + "-recovery-create-started.json"),
                                       {"function_config": expected_by_memory[memory],
                                        "code": {"S3Bucket": config["aws"]["bucket"],
                                                 "S3Key": worker_receipt["key"],
                                                 **({"S3ObjectVersion": worker_receipt["version_id"]}
                                                    if worker_receipt.get("version_id") else {})},
                                        "publish": True,
                                        "tags": {"campaign": config["campaign_id"], "source_freeze": FREEZE_SHA},
                                        "precreate_absence_proof": "UNQUALIFIED_FUNCTION_AND_PUBLISHED_VERSION_1_GET_BOTH_NOT_FOUND"})
                    client = new_client(session, "lambda")
                    response = client.create_function(**expected_by_memory[memory],
                        Code={"S3Bucket": config["aws"]["bucket"], "S3Key": worker_receipt["key"],
                              **({"S3ObjectVersion": worker_receipt["version_id"]}
                                 if worker_receipt.get("version_id") else {})},
                        Publish=True, Tags={"campaign": config["campaign_id"], "source_freeze": FREEZE_SHA})
                    require(response.get("FunctionName") == name and response.get("Version") == "1"
                            and response.get("CodeSha256") == base64.b64encode(bytes.fromhex(WORKER_SHA)).decode(),
                            "CREATE_RESPONSE_DOES_NOT_MATCH_EXPECTED_FUNCTION:" + name)
                    atomic_create_json(action_dir / (str(memory) + "-recovery-create-response.json"), response)
                    latest, version, state = verify_exact_function(session, name, expected_by_memory[memory],
                                                                   WORKER_SHA, FREEZE_SHA)
                    require(version is not None, "CREATED_FUNCTION_VERSION_NOT_VERIFIED:" + name)

                require(version is not None, "FUNCTION_NOT_RECONCILED:" + name)
                if row_path.exists():
                    existing = load(row_path, "EXISTING_GENERATION_ROW_INVALID")
                    require(existing.get("function_name") == name and existing.get("version") == "1"
                            and existing.get("source_freeze_sha256") == FREEZE_SHA
                            and existing.get("build_manifest_sha256") == BUILD_SHA
                            and existing.get("package_sha256") == WORKER_SHA
                            and existing.get("configuration", {}).get("CodeSha256") == version.get("CodeSha256"),
                            "EXISTING_FUNCTION_ROW_CONFLICT_NO_OVERWRITE:" + name)
                    row = existing
                elif memory == 3072:
                    row = {"function_name": name, "version": "1", "memory_mb": memory,
                           "telemetry_layer_arn": layer_record["arn"], "telemetry_layer_sha256": LAYER_SHA,
                           "platform_capture_mode": platform_capture_mode(config),
                           "telemetry_extension_status": "DEPLOYED", "package_sha256": WORKER_SHA,
                           "configuration": version, "source_freeze_sha256": FREEZE_SHA,
                           "build_manifest_sha256": BUILD_SHA,
                           "create_request_sha256": FAILED_3072_REQUEST_SHA,
                           "create_response_sha256": FAILED_3072_RESPONSE_SHA,
                           "recovered_from_accepted_create": True,
                           "post_create_verification_transport_failure": True,
                           "reconciliation_evidence": {
                               "basis": "FRESH_UNQUALIFIED_LATEST_GET_AND_PUBLISHED_VERSION_1_GET_WITH_CODE_CONFIG_LAYER_AND_TAG_MATCHES",
                               "live_latest_state": latest.get("State"),
                               "live_published_version": version.get("Version"),
                               "live_code_sha256": version.get("CodeSha256"),
                               "ownership_tags_verified": True,
                               "telemetry_layer_get_verified": True,
                               "preserved_successful_create_response_sha256": FAILED_3072_RESPONSE_SHA,
                               "failed_create_request_sha256": FAILED_3072_REQUEST_SHA,
                           }}
                    atomic_create_json(row_path, row)
                else:
                    response_path = action_dir / (str(memory) + "-recovery-create-response.json")
                    request_path = action_dir / (str(memory) + "-recovery-create-started.json")
                    row = {"function_name": name, "version": "1", "memory_mb": memory,
                           "telemetry_layer_arn": layer_record["arn"], "telemetry_layer_sha256": LAYER_SHA,
                           "platform_capture_mode": platform_capture_mode(config),
                           "telemetry_extension_status": "DEPLOYED", "package_sha256": WORKER_SHA,
                           "configuration": version, "source_freeze_sha256": FREEZE_SHA,
                           "build_manifest_sha256": BUILD_SHA,
                           "create_request_sha256": sha_file(request_path) if request_path.is_file() else None,
                           "create_response_sha256": sha_file(response_path) if response_path.is_file() else None,
                           "recovered_from_accepted_create": False}
                    atomic_create_json(row_path, row)
                rows.append(row)

            require((GENERATION / "1769.json").read_bytes() == before_1769,
                    "1769_ROW_BYTES_CHANGED_DURING_RECOVERY")
            index = {"schema_version": 1, "account": OWNER,
                     "generation": {"source_freeze_sha256": FREEZE_SHA,
                                    "build_manifest_sha256": BUILD_SHA,
                                    "worker_package_sha256": WORKER_SHA,
                                    "telemetry_layer_sha256": LAYER_SHA,
                                    "function_prefix": generation.function_prefix},
                     "functions": rows, "telemetry_layer": layer_record,
                     "platform_capture_mode": platform_capture_mode(config),
                     "telemetry_extension_status": "DEPLOYED",
                     "deployment_method": "RECOVERED_S3_GENERATION_AFTER_POST_CREATE_TRANSPORT_FAILURE",
                     "invoked": False}
            validate_generation_index(index, generation, config)
            index_path = generation_index_path(generation)
            if index_path.exists():
                require(not index_path.is_symlink() and index_path.is_file(),
                        "EXISTING_GENERATION_INDEX_PATH_UNSAFE")
                previous_index = load(index_path, "EXISTING_GENERATION_INDEX_INVALID")
                validate_generation_index(previous_index, generation, config)
                require(previous_index == index, "EXISTING_GENERATION_INDEX_CONFLICT_NO_OVERWRITE")
            else:
                atomic_create_json(index_path, index)
            require((GENERATION / "1769.json").read_bytes() == before_1769,
                    "1769_ROW_BYTES_CHANGED_AFTER_INDEX")
            return {"status": "PARTIAL_GENERATION_RECOVERED_NOT_INVOKED",
                    "generation_index": str(index_path.relative_to(ROOT)),
                    "generation_index_sha256": sha_file(index_path),
                    "function_count": len(rows), "s3_full_get_receipts_preserved": True,
                    "layer_republished": False, "invoked": False,
                    "main_campaign_admitted": False,
                    "artifact_paths": [index_path, *(GENERATION / (str(m) + ".json") for m in memory_values)]}

        receipt = run_action(ROOT,
            "inspect-partial-next-generation" if not args.apply else "recover-partial-next-generation",
            sys.argv, action, inputs=inputs,
            why=("Inspect exact-derived Lambda names through unqualified $LATEST GETs and published-version GETs. Default mode is read-only. Apply mode recovers accepted version 1 without recreate, creates only names proven absent, never republishes the layer, and never invokes a function."))
    print(json.dumps({"action_id": receipt["action_id"], "status": receipt["status"],
                      "result": receipt.get("result")}, sort_keys=True, default=str))


if __name__ == "__main__":
    main()
