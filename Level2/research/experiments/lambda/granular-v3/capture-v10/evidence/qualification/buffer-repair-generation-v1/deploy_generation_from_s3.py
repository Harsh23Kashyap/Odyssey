#!/usr/bin/env python3
"""Prepared S3-backed deployment for the current immutable generation.

This recovery path avoids sending the ~30 MB worker ZIP inline to Lambda.
It is intentionally create-only: it fails if any target function already
exists, preserving ambiguous/partial AWS state for a separately reviewed
reconciliation. It performs no invocation and claims no new qualification.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import importlib.util
import json
import sys
import tempfile
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
EXPECTED_FREEZE = "4b8ed54372a49ae885e5f874b388a488590bc465dba52b5cf0f8b6abb6b1c6f0"
EXPECTED_BUILD = "7705b0dde56eb805a37f8e07c9014cabbb58e10dce1ff9ea263bf2c59465f99a"
UTILITY = ROOT / "evidence/qualification/memory-probe/full-bootstrap-sf1-q9-v2b/archive-v1/archive-q9-v2b-success.py"
UTILITY_SHA256 = "8efa3d88f4e608eeb7e8b147ffc9e7ffda11778e5eece713baf6b0f7ff4ba578"
BUCKET = "harsh-lambda-full-v1-356764711652"
OWNER = "356764711652"
REGION = "us-west-1"
PROFILE = "edinburgh-shyam"


def require(condition: bool, code: str) -> None:
    if not condition:
        raise RuntimeError(code)


def sha(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load(path: Path, code: str) -> Any:
    try:
        return json.loads(path.read_text())
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise RuntimeError(code) from exc


def get_s3_code(receipt: dict[str, Any]) -> dict[str, str]:
    code = {"S3Bucket": BUCKET, "S3Key": receipt["key"]}
    if receipt.get("version_id"):
        code["S3ObjectVersion"] = receipt["version_id"]
    return code


def execute(apply: bool, action_dir: Path) -> dict[str, Any]:
    sys.path.insert(0, str(ROOT / "python"))
    from actions import atomic_create_json, digest, run_action
    from campaign import (campaign_lock, configuration, launch_preconditions,
                          require_gate)
    from controller import (build_artifact_path, function_config,
                            platform_capture_mode, session_clients,
                            validate_function)
    from deployment_generation import (generation_index_path, resolve_generation,
                                       validate_generation_index)
    from archive import verify_sources

    config = configuration(ROOT)
    launch_preconditions(ROOT)
    require(verify_sources(ROOT) == EXPECTED_FREEZE, "CURRENT_SOURCE_BYTES_CHANGED")
    require(platform_capture_mode(config) == "telemetry_api", "UNEXPECTED_CAPTURE_MODE")

    freeze_path = ROOT / "evidence/source/freeze.json"
    build_path = ROOT / "evidence/build/manifest.json"
    qualification_path = ROOT / "evidence/qualification/telemetry-allocation-x86.json"
    require(sha(freeze_path) == EXPECTED_FREEZE, "SOURCE_FREEZE_CHANGED")
    require(sha(build_path) == EXPECTED_BUILD, "BUILD_MANIFEST_CHANGED")
    qualification = load(qualification_path, "QUALIFICATION_RECEIPT_INVALID")
    require(qualification.get("outcome") == "PASS"
            and qualification.get("main_campaign_admitted") is False,
            "CURRENT_LOCAL_QUALIFICATION_NOT_PASS_OR_SCOPE_INVALID")
    require(sha(qualification_path) == "629444ca6720f3bd5a3340987f5ea7eb36d9bd8407ee99a69f4d97d0d637c310", "REVIEWED_CURRENT_QUALIFICATION_CHANGED")
    from campaign import require_telemetry_allocation_qualification
    allocation = load(ROOT / "config/telemetry-allocation-contract-v2.json", "ALLOCATION_CONTRACT_INVALID")
    require_telemetry_allocation_qualification(ROOT, allocation)
    evidence = qualification.get("evidence")
    require(isinstance(evidence, list) and bool(evidence), "QUALIFICATION_EVIDENCE_MISSING")
    for ref in evidence:
        path = Path(ref["path"])
        path = path if path.is_absolute() else ROOT / path
        require(path.is_file() and not path.is_symlink()
                and path.stat().st_size == ref["bytes"] and sha(path) == ref["sha256"],
                "QUALIFICATION_EVIDENCE_BYTES_CHANGED:" + str(path))


    package = build_artifact_path(ROOT, "worker_package_path", "worker.zip")
    layer_package = build_artifact_path(ROOT, "telemetry_layer_path", "telemetry-layer.zip")
    generation = resolve_generation(ROOT, config, package, layer_package)
    require((generation.source_freeze_sha256, generation.build_manifest_sha256)
            == (EXPECTED_FREEZE, EXPECTED_BUILD), "GENERATION_IDENTITY_CHANGED")
    if not apply:
        return {"status": "INSPECTED_NO_AWS_MUTATIONS", "generation": str(generation.directory.relative_to(ROOT)),
                "function_prefix": generation.function_prefix, "functions": len(config["matrix"]["memory_mb"]),
                "invoked": False}

    require(not generation.directory.exists(), "GENERATION_DIRECTORY_ALREADY_EXISTS_RECONCILE_FIRST")
    require(not generation.directory.is_symlink(), "GENERATION_DIRECTORY_SYMLINK")
    generation.directory.mkdir(parents=True, exist_ok=False)

    require(UTILITY.is_file() and not UTILITY.is_symlink() and sha(UTILITY) == UTILITY_SHA256,
            "REVIEWED_S3_UTILITY_CHANGED")
    spec = importlib.util.spec_from_file_location("reviewed_s3_put_get", UTILITY)
    require(spec is not None and spec.loader is not None, "REVIEWED_S3_UTILITY_LOAD_FAILED")
    utility = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(utility)
    require((utility.BUCKET, utility.OWNER, utility.REGION, utility.PROFILE)
            == (BUCKET, OWNER, REGION, PROFILE), "S3_UTILITY_DESTINATION_MISMATCH")
    require((config["aws"]["bucket"], config["aws"]["account"], config["aws"]["region"],
             config["aws"]["profile"]) == (BUCKET, OWNER, REGION, PROFILE), "CONFIG_AWS_IDENTITY_MISMATCH")

    _, client, _, identity = session_clients(config)
    require(identity.get("Account") == OWNER, "AWS_CALLER_ACCOUNT_MISMATCH")
    prefix = (f"campaigns/{config['campaign_id']}/deployment/{EXPECTED_FREEZE}/"
              f"{EXPECTED_BUILD}/{generation.worker_package_sha256}")
    worker_key = prefix + "/worker.zip"
    layer_key = prefix + "/telemetry-layer.zip"
    worker_receipt_path = generation.directory / "s3-worker-package.json"
    layer_receipt_path = generation.directory / "s3-telemetry-layer-package.json"
    layer_start_path = action_dir / "telemetry-layer-publish-started.json"
    layer_response_path = action_dir / "telemetry-layer-publish-response.json"
    layer_record_path = generation.directory / "telemetry-layer.json"

    with tempfile.TemporaryDirectory(prefix="generation-s3-full-get-") as scratch_dir:
        scratch = Path(scratch_dir)
        worker_receipt = utility.put_get(package, worker_key, generation.worker_package_sha256,
                                         package.stat().st_size, scratch)
        require(worker_receipt.get("key") == worker_key
                and worker_receipt.get("sha256") == generation.worker_package_sha256
                and worker_receipt.get("bytes") == package.stat().st_size
                and worker_receipt.get("full_get_sha256_verified") is True,
                "WORKER_S3_FULL_GET_RECEIPT_MISMATCH")
        atomic_create_json(worker_receipt_path, worker_receipt)
        layer_receipt = utility.put_get(layer_package, layer_key, generation.telemetry_layer_sha256,
                                        layer_package.stat().st_size, scratch)
        require(layer_receipt.get("key") == layer_key
                and layer_receipt.get("sha256") == generation.telemetry_layer_sha256
                and layer_receipt.get("bytes") == layer_package.stat().st_size
                and layer_receipt.get("full_get_sha256_verified") is True,
                "LAYER_S3_FULL_GET_RECEIPT_MISMATCH")
        atomic_create_json(layer_receipt_path, layer_receipt)

    description = (f"campaign={config['campaign_id']};source={EXPECTED_FREEZE};"
                   f"sha256={generation.telemetry_layer_sha256}")
    layer_name = generation.function_prefix + "-telemetry"
    layer_start = {"layer_name": layer_name, "description": description,
                   "package_sha256": generation.telemetry_layer_sha256,
                   "build_manifest_sha256": EXPECTED_BUILD,
                   "content": get_s3_code(layer_receipt), "status": "PUBLISH_STARTED"}
    atomic_create_json(layer_start_path, layer_start)
    layer_response = client.publish_layer_version(
        LayerName=layer_name, Description=description,
        Content=get_s3_code(layer_receipt), CompatibleRuntimes=["provided.al2023"],
        CompatibleArchitectures=["x86_64"])
    # The presigned download URL is not required for reproducibility and can
    # contain short-lived credential material. Preserve the content identity.
    if isinstance(layer_response.get("Content"), dict):
        layer_response["Content"] = {key: value for key, value in layer_response["Content"].items()
                                     if key != "Location"}
    atomic_create_json(layer_response_path, layer_response)
    version = layer_response.get("Version")
    require(isinstance(version, int) and not isinstance(version, bool) and version > 0,
            "LAYER_PUBLISH_VERSION_INVALID")
    actual_layer = client.get_layer_version(LayerName=layer_name, VersionNumber=version)
    expected_code_sha = base64.b64encode(bytes.fromhex(generation.telemetry_layer_sha256)).decode()
    require(actual_layer.get("LayerVersionArn") == layer_response.get("LayerVersionArn")
            and actual_layer.get("Version") == version
            and actual_layer.get("Description") == description
            and actual_layer.get("CompatibleArchitectures") == ["x86_64"]
            and actual_layer.get("CompatibleRuntimes") == ["provided.al2023"]
            and actual_layer.get("Content", {}).get("CodeSha256") == expected_code_sha,
            "PUBLISHED_LAYER_GET_IDENTITY_MISMATCH")
    layer_record = {"layer_name": layer_name, "version": version,
                    "arn": actual_layer["LayerVersionArn"],
                    "package_sha256": generation.telemetry_layer_sha256,
                    "source_freeze_sha256": EXPECTED_FREEZE,
                    "build_manifest_sha256": EXPECTED_BUILD,
                    "description": description,
                    "content": {key: value for key, value in actual_layer.get("Content", {}).items()
                                if key != "Location"},
                    "publish_response_sha256": hashlib.sha256(
                        json.dumps(layer_response, sort_keys=True, default=str).encode()).hexdigest(),
                    "fresh_get_verified": True}
    atomic_create_json(layer_record_path, layer_record)

    rows = []
    for memory in config["matrix"]["memory_mb"]:
        expected = function_config(config, memory, generation.worker_package_sha256,
                                   layer_record["arn"], generation.telemetry_layer_sha256,
                                   generation.function_prefix)
        function_name = expected["FunctionName"]
        try:
            client.get_function_configuration(FunctionName=function_name)
        except client.exceptions.ResourceNotFoundException:
            pass
        else:
            raise RuntimeError("TARGET_FUNCTION_ALREADY_EXISTS_RECONCILE_BEFORE_CREATE:" + function_name)
        start_path = action_dir / (str(memory) + "-create-started.json")
        response_path = action_dir / (str(memory) + "-create-response.json")
        row_path = generation.directory / (str(memory) + ".json")
        request = {"function_config": expected, "code": get_s3_code(worker_receipt),
                   "publish": True, "tags": {"campaign": config["campaign_id"],
                                                "source_freeze": EXPECTED_FREEZE}}
        atomic_create_json(start_path, request)
        response = client.create_function(**expected, Code=get_s3_code(worker_receipt), Publish=True,
                                          Tags=request["tags"])
        atomic_create_json(response_path, response)
        function_version = response.get("Version")
        require(isinstance(function_version, str) and function_version.isdigit()
                and int(function_version) > 0 and response.get("FunctionName") == function_name,
                "CREATE_FUNCTION_RESPONSE_IDENTITY_INVALID:" + function_name)
        client.get_waiter("function_active_v2").wait(FunctionName=function_name)
        actual = client.get_function_configuration(FunctionName=function_name, Qualifier=function_version)
        validate_function(actual, expected, generation.worker_package_sha256)
        tags = client.list_tags(Resource=actual["FunctionArn"].rsplit(":", 1)[0]).get("Tags", {})
        require(tags.get("campaign") == config["campaign_id"]
                and tags.get("source_freeze") == EXPECTED_FREEZE,
                "CREATED_FUNCTION_OWNERSHIP_MISMATCH:" + function_name)
        row = {"function_name": function_name, "version": function_version,
               "memory_mb": memory, "telemetry_layer_arn": layer_record["arn"],
               "telemetry_layer_sha256": generation.telemetry_layer_sha256,
               "platform_capture_mode": platform_capture_mode(config),
               "telemetry_extension_status": "DEPLOYED",
               "package_sha256": generation.worker_package_sha256,
               "configuration": actual, "source_freeze_sha256": EXPECTED_FREEZE,
               "build_manifest_sha256": EXPECTED_BUILD,
               "create_response_sha256": sha(response_path),
               "create_request_sha256": sha(start_path)}
        atomic_create_json(row_path, row)
        rows.append(row)

    index = {"schema_version": 1, "account": identity["Account"],
             "generation": {"source_freeze_sha256": generation.source_freeze_sha256,
                            "build_manifest_sha256": generation.build_manifest_sha256,
                            "worker_package_sha256": generation.worker_package_sha256,
                            "telemetry_layer_sha256": generation.telemetry_layer_sha256,
                            "function_prefix": generation.function_prefix},
             "functions": rows, "telemetry_layer": layer_record,
             "platform_capture_mode": platform_capture_mode(config),
             "telemetry_extension_status": "DEPLOYED",
             "deployment_method": "S3_OBJECT_VERSIONED_CREATE_FUNCTION",
             "invoked": False}
    validate_generation_index(index, generation, config)
    index_path = generation_index_path(generation)
    atomic_create_json(index_path, index)
    action_artifacts = [worker_receipt_path, layer_receipt_path, layer_start_path,
                        layer_response_path, layer_record_path, index_path]
    action_artifacts.extend(generation.directory / (str(memory) + ".json")
                            for memory in config["matrix"]["memory_mb"])
    for memory in config["matrix"]["memory_mb"]:
        action_artifacts.extend([action_dir / (str(memory) + "-create-started.json"),
                                 action_dir / (str(memory) + "-create-response.json")])
    return {"status": "EXACT_S3_GENERATION_DEPLOYED_NOT_INVOKED",
            "generation_index": str(index_path.relative_to(ROOT)),
            "generation_index_sha256": sha(index_path), "functions": len(rows),
            "telemetry_extension_status": "DEPLOYED", "invoked": False,
            "runtime_requalification_claimed": False,
            "artifact_paths": action_artifacts}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true",
                        help="perform the reviewed S3-backed Lambda layer/function creation")
    args = parser.parse_args()
    sys.path.insert(0, str(ROOT / "python"))
    from actions import run_action
    from campaign import campaign_lock

    with campaign_lock(ROOT):
        result = run_action(
            ROOT,
            "deploy-current-generation-from-full-get-verified-s3" if args.apply
            else "inspect-current-generation-s3-deployment",
            sys.argv,
            lambda action_dir: execute(args.apply, action_dir),
            inputs=[Path(__file__).resolve(), ROOT / "evidence/source/freeze.json",
                    ROOT / "evidence/build/manifest.json",
                    ROOT / "evidence/qualification/telemetry-allocation-x86.json", UTILITY],
            why=("Deploy the exact locally qualified source/build generation using conditional-put, full-GET-verified S3 objects to avoid inline worker ZIP upload. Create only absent generation resources, verify published layer/function identities and record immutable generation receipts. No invocation or new runtime qualification is claimed."))
    print(json.dumps({"action_id": result["action_id"], "status": result["status"],
                      "result": result["result"]}, default=str))


if __name__ == "__main__":
    main()
