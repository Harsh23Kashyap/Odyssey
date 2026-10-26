#!/usr/bin/env python3
"""Revalidate the normal deploy gate for the exact prepared generation.

Intentionally not run during recipe preparation. Run only after local gates,
qualification, S3 full-GET verification, and the immutable deployment index exist.
"""
from __future__ import annotations
import hashlib, json, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
PLAN_PATH = HERE / "next-generation-plan.json"
PREP_PATH = HERE / "plan-preparation-receipt.json"


def sha(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def main():
    sys.path.insert(0, str(ROOT / "python"))
    from actions import run_action
    from campaign import campaign_lock, configuration, launch_preconditions, mark_gate, require_gate
    from controller import build_artifact_path, deploy, platform_capture_mode
    from deployment_generation import generation_index_path, load_generation_index, resolve_generation

    plan = json.loads(PLAN_PATH.read_text())
    prep = json.loads(PREP_PATH.read_text())
    if (sha(PLAN_PATH) != prep.get("plan_sha256")
            or prep.get("status") != "PREPARATION_COMPLETE_NO_AWS"
            or plan.get("status") != "PREPARED_LOCAL_ONLY_NOT_DEPLOYED"):
        raise RuntimeError("NEXT_GENERATION_PLAN_CHANGED_OR_INVALID")
    config = configuration(ROOT)
    launch_preconditions(ROOT)
    qualification_path = ROOT / "evidence/qualification/telemetry-allocation-x86.json"
    if (sha(qualification_path) != plan.get("qualification", {}).get("sha256")
            or sha(qualification_path) != prep.get("qualification_sha256")):
        raise RuntimeError("LOCAL_QUALIFICATION_RECEIPT_CHANGED_SINCE_PLAN")
    package = build_artifact_path(ROOT, "worker_package_path", "worker.zip")
    layer = None if platform_capture_mode(config) in ("cloudwatch_only", "telemetry_api_internal") else build_artifact_path(ROOT, "telemetry_layer_path", "telemetry-layer.zip")
    generation = resolve_generation(ROOT, config, package, layer)
    planned = plan.get("generation", {})
    actual = (generation.source_freeze_sha256, generation.build_manifest_sha256,
              generation.worker_package_sha256, generation.telemetry_layer_sha256,
              generation.function_prefix)
    expected = (planned.get("source_freeze_sha256"), planned.get("build_manifest_sha256"),
                planned.get("worker_package_sha256"), planned.get("telemetry_layer_sha256"),
                planned.get("function_prefix"))
    if actual != expected:
        raise RuntimeError("CURRENT_GENERATION_DIFFERS_FROM_REVIEWED_PLAN")
    index_path = generation_index_path(generation)
    index = load_generation_index(generation, config)
    if index.get("invoked") is not False or len(index.get("functions", [])) != len(config["matrix"]["memory_mb"]):
        raise RuntimeError("GENERATION_INDEX_NOT_COMPLETE_OR_ALREADY_INVOKED")
    with campaign_lock(ROOT):
        action = run_action(
            ROOT, "revalidate-next-generation-deploy-gate", sys.argv,
            lambda _directory: deploy(ROOT, config),
            inputs=[Path(__file__).resolve(), PLAN_PATH, PREP_PATH,
                    ROOT / "config/campaign.json", ROOT / "evidence/source/freeze.json",
                    ROOT / "evidence/build/manifest.json", index_path,
                    ROOT / "evidence/qualification/telemetry-allocation-x86.json"],
            why="Revalidate the exact prepared generation through the normal deploy controller after the S3-backed deployment index exists. Require all function versions and layer to match; perform no invocation and make no readiness dispatch.")
        mark_gate(ROOT, "deploy", action)
        require_gate(ROOT, "deploy")
    print(json.dumps({"action_id": action["action_id"], "status": action["status"],
                      "generation_index": str(index_path.relative_to(ROOT)),
                      "generation_index_sha256": sha(index_path),
                      "functions": len(index["functions"]), "invoked": False}, sort_keys=True))


if __name__ == "__main__":
    main()
