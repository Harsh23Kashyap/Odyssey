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


def locked_runtime_provenance(root, allocation_evidence):
    """Bind the existing locked checker to successor and inherited proof files."""
    from runtime99_controller_bridge import _stat_identity

    root = Path(root).resolve()
    baseline = read_ref(root, BASELINE_REF)
    old = baseline["bridge_provenance"]
    freeze = file_ref(root, "evidence/source/freeze.json")
    build = file_ref(root, "evidence/build/manifest.json")
    require(freeze["sha256"] == allocation_evidence["source_freeze_sha256"]
            and build["sha256"] == allocation_evidence["build_manifest_sha256"],
            "active controller files differ from allocation evidence")
    references = [
        BASELINE_REF, freeze, build, baseline["deployment_index"],
        *(old[key] for key in ("candidate_ref", "root_review_ref", "activation_ref")),
        *allocation_evidence["consumed_refs"],
    ]
    stats = {}
    for ref in references:
        path = root / ref["path"]
        before = _stat_identity(path)
        require(file_ref(root, ref["path"]) == ref and _stat_identity(path) == before,
                "locked runtime proof changed: " + ref["path"])
        stats[ref["path"]] = before
    return {
        **old,
        "status": "RUNTIME99_CONTROLLER_SUCCESSOR_BRIDGE_VERIFIED",
        "controller_source_freeze_sha256": freeze["sha256"],
        "controller_build_manifest_sha256": build["sha256"],
        "locked_proof_stats": stats,
        "campaign_admission": False,
        "scientific_qualification_reuse": False,
    }
