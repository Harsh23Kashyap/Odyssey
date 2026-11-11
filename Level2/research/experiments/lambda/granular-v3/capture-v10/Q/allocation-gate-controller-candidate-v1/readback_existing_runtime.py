"""Read back existing immutable Lambda versions without deployment or invocation."""

import base64
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "python"))

from actions import digest
from controller import (build_artifact_path, function_config, resolve_operation_generation,
                        session_clients, validate_function)
from deployment_generation import load_generation_index


def readback(root):
    config_path = root / "config/campaign.json"
    config = json.loads(config_path.read_text())
    config["_config_sha256"] = digest(config_path)
    config["_data_sha256"] = digest(root / "config/dataset-manifest.json")
    worker = build_artifact_path(root, "worker_package_path", "worker.zip")
    layer_package = build_artifact_path(root, "telemetry_layer_path", "telemetry-layer.zip")
    generation, bridge = resolve_operation_generation(root, config, worker, layer_package, purpose="overhead")
    if bridge is None:
        raise ValueError("Expected reviewed runtime bridge")
    index = load_generation_index(generation, config)
    _, client, _, _ = session_clients(config)
    layer = index["telemetry_layer"]
    live = client.get_layer_version(LayerName=layer["layer_name"], VersionNumber=layer["version"])
    code_hash = base64.b64encode(bytes.fromhex(layer["package_sha256"])).decode()
    if (live["LayerVersionArn"] != layer["arn"] or live["Version"] != layer["version"]
            or live["Description"] != layer["description"] or live["CompatibleArchitectures"] != ["x86_64"]
            or live["CompatibleRuntimes"] != ["provided.al2023"] or live["Content"]["CodeSha256"] != code_hash):
        raise ValueError("Deployed layer differs from archived identity")
    versions = []
    for row in index["functions"]:
        expected = function_config(config, row["memory_mb"], row["package_sha256"],
                                   row["telemetry_layer_arn"], row["telemetry_layer_sha256"],
                                   generation.function_prefix)
        actual = client.get_function_configuration(FunctionName=row["function_name"], Qualifier=row["version"])
        validate_function(actual, expected, row["package_sha256"])
        aws = config["aws"]
        arn = f"arn:aws:lambda:{aws['region']}:{aws['account']}:function:{row['function_name']}"
        tags = client.list_tags(Resource=arn)["Tags"]
        if tags.get("campaign") != config["campaign_id"] or tags.get("source_freeze") != generation.source_freeze_sha256:
            raise ValueError("Deployed function ownership differs from archived identity")
        versions.append({key: row[key] for key in ("function_name", "version", "memory_mb", "package_sha256")})
    return {"status": "IMMUTABLE_RUNTIME_LIVE_READBACK_MATCHED", "function_versions": versions,
            "layer_arn": layer["arn"], "layer_sha256": layer["package_sha256"],
            "deployment_index_sha256": bridge["runtime_deployment_index_sha256"], "campaign_admission": False}


if __name__ == "__main__":
    result = readback(ROOT)
    with Path(__file__).with_name("current-runtime-live-readback-v1.json").open("x") as stream:
        json.dump(result, stream, indent=2)
        stream.write("\n")
    print("Matched", len(result["function_versions"]), "immutable function versions and one telemetry layer")
