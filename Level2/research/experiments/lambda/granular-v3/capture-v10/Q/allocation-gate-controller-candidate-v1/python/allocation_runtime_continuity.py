"""Validate the immutable deployment baseline for an allocation controller successor."""

from pathlib import Path

from combined_allocation_qualification import (
    file_ref,
    qualify_controller_successor,
    read_ref,
    require,
)
from deployment_generation import DeploymentGeneration, validate_generation_index


BASELINE_REF = {
    "path": "Q/allocation-gate-controller-candidate-v1/parent-runtime-baseline.json",
    "bytes": 3563,
    "sha256": "3f573da6e9c009f9f3b7a4783b0c432a4c37df9e8e49beeeea717eb6fc013685",
}


def validated_runtime_baseline(root, config, worker, layer, allocation_evidence):
    root = Path(root).resolve()
    require(config["campaign_id"] == "lambda-granular-v3-capture-r10",
            "deployment baseline campaign differs")
    baseline = read_ref(root, BASELINE_REF)
    require(baseline["status"] == "CURRENT_DEPLOYMENT_RUNTIME_CONTINUITY_BASELINE_VERIFIED",
            "deployment baseline is not verified")
    require(baseline["controller"] == {
        "source_freeze_sha256": allocation_evidence["parent_source_freeze_sha256"],
        "build_manifest_sha256": allocation_evidence["parent_build_manifest_sha256"],
    }, "allocation evidence has a different controller parent")
    provenance = baseline["bridge_provenance"]
    for name in ("candidate_ref", "root_review_ref", "activation_ref"):
        read_ref(root, provenance[name])
    runtime = baseline["runtime"]
    for artifact, field in ((worker, "worker_package_sha256"), (layer, "telemetry_layer_sha256")):
        relative = Path(artifact).absolute().relative_to(root).as_posix()
        require(file_ref(root, relative)["sha256"] == runtime[field] == allocation_evidence[field],
                "deployment baseline native package differs: " + field)
    directory = root / "evidence/deployment/generations" / runtime["source_freeze_sha256"] / runtime["build_manifest_sha256"]
    index_ref = baseline["deployment_index"]
    require(index_ref["path"] == (directory / "index.json").relative_to(root).as_posix(),
            "deployment index path differs from runtime identity")
    generation = DeploymentGeneration(**runtime, directory=directory)
    index = read_ref(root, index_ref)
    validate_generation_index(index, generation, config)
    keys = ("memory_mb", "function_name", "version", "package_sha256")
    versions = [{key: row[key] for key in keys} for row in index["functions"]]
    require(versions == baseline["qualified_function_versions"],
            "deployment index qualified versions differ from the baseline")
    return generation


def validate_successor_runtime(root, config, worker, layer, review_ref):
    evidence = qualify_controller_successor(root, review_ref)
    return validated_runtime_baseline(root, config, worker, layer, evidence)
