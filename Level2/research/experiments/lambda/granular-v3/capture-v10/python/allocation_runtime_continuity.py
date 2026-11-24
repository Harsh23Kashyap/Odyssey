"""Validate the immutable deployment baseline for an allocation controller successor."""

from contextlib import contextmanager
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


PARENT_CLOSURE_REF = {
    "path": "Q/allocation-gate-controller-candidate-v1/runtime-parent-read-closure.json",
    "bytes": 25766,
    "sha256": "cae99bbae1a14d2ceff71c1ffd0c216830b1818e23d3b0c88e401fe9028a5db8",
}


READINESS_CLOSURE_REF = {
    "path": "Q/allocation-gate-controller-candidate-v1/readiness-parent-cap-read-closure.json",
    "bytes": 16472,
    "sha256": "8d3feb90fd95bfdb590c5b80dabb5acb01cf2ccc18e28a94918910463c1cd8cf",
}


@contextmanager
def archived_parent_view(root, references):
    """Create a temporary view of the exact immutable predecessor inputs."""
    import os
    import tempfile
    from combined_allocation_qualification import PARENT_INDEX_REF, source_rows

    root = Path(root).resolve()
    parent = read_ref(root, PARENT_INDEX_REF)["references"]
    frozen = source_rows(read_ref(root, parent["evidence/source/freeze.json"]))
    locations = {path: ref["path"] for path, ref in parent.items()}
    for path in ("python/campaign.py", "python/expected_fault_accounting.py",
                 "python/platform_logs.py",
                 "python/runtime99_controller_bridge.py", "python/controller.py",
                 "python/expected_failure_accounting.py",
                 "tests/test_readiness_budget_epoch_admission.py",
                 "tests/test_controller_current_generation_auditor.py",
                 "tests/test_controller_auditor_generation_bridge.py",
                 "python/fresh_qualification_budget_policy.py",
                 "tests/test_runtime99_controller_bridge.py",
                 "python/archive_auditor_session.py",
                 "python/current_generation_archive_auditor.py",
                 "python/current_generation_archive_auditor_policy.json"):
        locations[path] = frozen[path]["archived_path"]
    checked = []
    with tempfile.TemporaryDirectory(prefix="allocation-parent-runtime-") as tmp:
        mirror = Path(tmp).resolve()
        for ref in references:
            relative = ref["path"]
            actual = locations.get(relative, relative)
            archived = {**ref, "path": actual}
            require(file_ref(root, actual) == archived, "parent bridge input changed: " + relative)
            destination = mirror / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            os.link(root / actual, destination)
            checked.append(archived)
        yield mirror, checked


def replay_parent_runtime(root):
    """Validate the predecessor authority using its exact archived controller files."""
    import json
    from controller import build_artifact_path
    from runtime99_controller_bridge import resolve_runtime99

    root = Path(root).resolve()
    closure = read_ref(root, PARENT_CLOSURE_REF)
    with archived_parent_view(root, closure["refs"]) as (mirror, checked):
        config = json.loads((mirror / "config/campaign.json").read_text())
        worker = build_artifact_path(mirror, "worker_package_path", "worker.zip")
        layer = build_artifact_path(mirror, "telemetry_layer_path", "telemetry-layer.zip")
        generation, proof = resolve_runtime99(mirror, config, worker, layer, purpose="qualification")
        require(generation.function_prefix == closure["runtime_prefix"]
                and proof["campaign_admission"] is False,
                "parent bridge replay returned an unexpected runtime")
        return {"runtime_prefix": generation.function_prefix,
                "runtime_index_sha256": proof["runtime_deployment_index_sha256"],
                "consumed_refs": checked}


def replay_readiness_caps(root, config, prior_caps):
    """Recompute the exact owner-approved caps, without introducing new limits."""
    from budget_policy import approved_cell_caps
    from readiness_budget_epoch_admission import approved_absolute_cell_caps

    root = Path(root).resolve()
    closure = read_ref(root, READINESS_CLOSURE_REF)
    with archived_parent_view(root, closure["refs"]) as (mirror, checked):
        prior = approved_cell_caps(mirror, config)
        require(prior == prior_caps == closure["prior_caps"], "readiness prior cap authority changed")
        effective = approved_absolute_cell_caps(mirror, config, prior)
    require(effective == closure["effective_caps"], "readiness effective cap authority changed")
    return effective, checked


READINESS_TERMINAL_REF = {
    "path": "Q/allocation-gate-controller-candidate-v1/readiness-terminal-authority-read-closure.json",
    "bytes": 28914,
    "sha256": "39f502315ea3e06b04a9f6d8b19ee4acc593c831a9bb918ab0fe8661bc00b06f",
}


def replay_completed_readiness(root, config, order, records, runtime_provenance):
    """Recover only the completed readiness cohort through its original authority."""
    from controller import block_ledger_binding, deployment_generation_cohort, read_records
    import json

    root = Path(root).resolve()
    closure = read_ref(root, READINESS_TERMINAL_REF)
    from budget_policy import approved_cell_caps

    effective_caps, _ = replay_readiness_caps(root, config, approved_cell_caps(root, config))
    supplied_caps = config["blocks"]["readiness"].get("approved_cell_caps")
    require(supplied_caps is None or supplied_caps == effective_caps,
            "readiness caller cap overrides differ from approved authority")
    config = json.loads(json.dumps(config))
    config["blocks"]["readiness"]["approved_cell_caps"] = effective_caps
    with archived_parent_view(root, closure["refs"]) as (mirror, checked):
        binding = block_ledger_binding(mirror, config, "readiness")
        require(binding == closure["binding"] and binding["terminal_full_block"] is True,
                "completed readiness terminal binding changed")
        archived_order = json.loads((mirror / binding["order_path"]).read_text())
        archived_records = read_records(mirror / binding["ledger_path"])
        require(archived_order == order and archived_records == records,
                "readiness replay caller data differs from the terminal archive")
        cohort = deployment_generation_cohort(
            mirror, config, "readiness", archived_order, archived_records, require_restart_review=True)
    return {**cohort, "controller_generation_bridge": runtime_provenance}
