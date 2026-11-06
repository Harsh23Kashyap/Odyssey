"""Deploy only the exact archived 551bea/e2a178 telemetry layer; never invoke Lambda."""
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path.cwd().resolve()
sys.path.insert(0, str(ROOT / "python"))
from actions import atomic_create_json, campaign_lock, run_action
import campaign
import controller

SOURCE = "551bea9dfff1b32bdbfe7fe1531cb9009a4797bcb40563885949c106c588a4b0"
BUILD = "e2a178a23c76b881cfd607a17c5a8d742ef9e7222ff8b79c5bbd5b83d15e0cfb"
CLOSURE = ROOT / "Q/source-delta-archive-v3/composite-remote-closure-v3.json"
CLOSURE_SHA = "0f2b58ac2858ef4bc5861fbe4601003ce93265cdcc2c7ef585215946725bddf4"


def deploy(directory):
    with campaign_lock(ROOT):
        raw = CLOSURE.read_bytes()
        if hashlib.sha256(raw).hexdigest() != CLOSURE_SHA:
            raise ValueError("REVIEWED_SOURCE_CLOSURE_CHANGED")
        if json.loads(raw)["status"] != "CURRENT_SOURCE_BUILD_BYTES_PRESERVED_AND_VERIFIED_NOT_CAMPAIGN_ADMISSION":
            raise ValueError("SOURCE_ARCHIVE_NOT_VERIFIED")
        config = campaign.configuration(ROOT)
        campaign.launch_preconditions(ROOT)
        session, client, _s3, identity = controller.session_clients(config)
        if identity["Account"] != "356764711652" or identity["Arn"] != "arn:aws:iam::356764711652:user/harsh":
            raise ValueError("EXPECTED_EDINBURGH_PRINCIPAL_REQUIRED")
        worker = controller.build_artifact_path(ROOT, "worker_package_path", "worker.zip")
        layer = controller.build_artifact_path(ROOT, "telemetry_layer_path", "telemetry-layer.zip")
        generation, bridge = controller.resolve_operation_generation(ROOT, config, worker, layer, purpose=None)
        if bridge is not None or generation.source_freeze_sha256 != SOURCE or generation.build_manifest_sha256 != BUILD:
            raise ValueError("EXACT_NEW_GENERATION_REQUIRED")
        record = controller.deploy_layer(ROOT, config, client, SOURCE, generation)
        output = directory / "verified-layer.json"
        atomic_create_json(output, {
            "status": "NEW_GENERATION_LAYER_PUBLISHED_AND_VERIFIED",
            "record": record,
            "identity": {"Account": identity["Account"], "Arn": identity["Arn"]},
            "lambda_invoked": False,
            "query_dispatched": False,
        })
        return {"artifact_paths": [output, generation.directory / "telemetry-layer.json"]}


if __name__ == "__main__":
    receipt = run_action(
        ROOT, "new-qualified-generation-telemetry-layer-deployment",
        [sys.executable, str(Path(__file__).resolve())], deploy,
        inputs=[Path(__file__).resolve(), CLOSURE],
        why="Publish only the exact archived and qualified telemetry layer with one-attempt Lambda SDK; no query dispatch.",
    )
    print(receipt["action_id"], receipt["status"])
