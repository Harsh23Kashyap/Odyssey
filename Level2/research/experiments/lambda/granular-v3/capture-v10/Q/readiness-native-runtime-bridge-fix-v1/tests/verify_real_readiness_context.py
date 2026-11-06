#!/usr/bin/env python3
"""Read-only actual-input exercise for the isolated readiness adapter candidate."""
from __future__ import annotations

import dataclasses
import importlib.util
import json
import sys
from pathlib import Path

from controller import build_artifact_path, resolve_operation_generation
from deployment_generation import load_generation_index


def load_candidate(root: Path):
    path = root / "Q/readiness-native-runtime-bridge-fix-v1/candidate/python/readiness_budget_epoch_admission.py"
    spec = importlib.util.spec_from_file_location("candidate_readiness_budget_epoch_admission", path)
    if spec is None or spec.loader is None:
        raise RuntimeError("CANDIDATE_ADMISSION_IMPORT_FAILED")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def main() -> int:
    root = Path(__file__).resolve().parents[3]
    config = json.loads((root / "config/campaign.json").read_bytes())
    worker = build_artifact_path(root, "worker_package_path", "worker.zip")
    layer = build_artifact_path(root, "telemetry_layer_path", "telemetry-layer.zip")
    generation, bridge = resolve_operation_generation(root, config, worker, layer, purpose="readiness")
    index = load_generation_index(generation, config)
    deployment = next(row for row in index["functions"] if row.get("memory_mb") == 10240)
    module = load_candidate(root)

    freeze_ref, build_ref, archived_freeze, archived_build = module._runtime99_parent_source_refs(
        root, generation, index, deployment, bridge)
    module._active_build_identity(root, generation, build_ref)
    if (freeze_ref["sha256"] != generation.source_freeze_sha256
            or build_ref["sha256"] != generation.build_manifest_sha256
            or archived_build.get("source_freeze_sha256") != freeze_ref["sha256"]):
        raise AssertionError("RUNTIME99_ARCHIVED_IDENTITY_JOIN")

    bad_generation = dataclasses.replace(generation, source_freeze_sha256="0" * 64)
    try:
        module._runtime99_parent_source_refs(root, bad_generation, index, deployment, bridge)
    except ValueError as exc:
        if str(exc) != "READINESS_NATIVE_EPOCH_RUNTIME99_BRIDGE_IDENTITY_MISMATCH":
            raise
    else:
        raise AssertionError("ALTERED_RUNTIME_GENERATION_ACCEPTED")

    # Exercise the live strict source gate too; this rechecks the controller
    # successor/bridge against its current frozen source without a query.
    allocation = json.loads((root / "config/telemetry-allocation-contract-v2.json").read_bytes())
    from current_native_qualification_transition import verify
    source_result = verify(root, allocation)
    if (source_result.get("campaign_admission") is not False
            or source_result.get("deployment_authorized") is not False):
        raise AssertionError("SOURCE_GATE_AUTHORITY_FLAGS")

    try:
        context = module.prepare_readiness_context(root, config, generation, index, deployment)
        module._check_locked_context(root, context, generation, index, deployment)
    except ValueError as exc:
        if str(exc) == "READINESS_NATIVE_EPOCH_REVIEWED_CONTROLLER_GATE_REF_MISMATCH":
            print(json.dumps({
                "status": "REAL_ARCHIVED_PARENT_AND_SOURCE_GATE_PASS_SUCCESSOR_READINESS_DOCS_PENDING",
                "runtime_freeze": freeze_ref,
                "runtime_build": build_ref,
                "runtime_deployment_index_sha256": bridge["runtime_deployment_index_sha256"],
                "current_controller_freeze_sha256": bridge["controller_source_freeze_sha256"],
                "current_controller_build_sha256": bridge["controller_build_manifest_sha256"],
                "current_gate_sha256": __import__("hashlib").sha256(
                    (root / "python/current_native_qualification_transition.py").read_bytes()).hexdigest(),
                "required_successor_document_binding": "native_transition_gate_ref must bind the exact live current gate under a separately root-reviewed candidate/review/activation successor",
                "query_invoked": False,
                "campaign_admission": False,
            }, sort_keys=True))
            return 0
        raise
    print(json.dumps({
        "status": "REAL_PREPARE_AND_LOCKED_CONTEXT_PASS",
        "runtime_freeze": freeze_ref,
        "runtime_build": build_ref,
        "runtime_deployment_index_sha256": bridge["runtime_deployment_index_sha256"],
        "controller_freeze_sha256": bridge["controller_source_freeze_sha256"],
        "controller_build_sha256": bridge["controller_build_manifest_sha256"],
        "restart_review_sha256": context.restart_review_sha256,
        "dispatch_count": len(context.ledger_state.dispatches),
        "runtime_build_manifest_ref": context.runtime_build_manifest_ref,
        "query_invoked": False,
        "campaign_admission": False,
    }, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
