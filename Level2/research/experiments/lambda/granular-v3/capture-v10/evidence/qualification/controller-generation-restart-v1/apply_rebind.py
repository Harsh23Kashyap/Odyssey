#!/usr/bin/env python3
"""Apply a reviewed, hash-pinned controller-context rebind.

This is a prepared recipe and is intentionally not run. It changes only the
canonical qualification context and preserves the prior receipt in history;
it does not modify deployment records, gates, source, or cloud resources.
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
BASELINE = HERE / "baseline"
BASELINE_INDEX = BASELINE / "index.json"
CANDIDATE_PATH = HERE / "candidate-rebind.json"
REVIEW_PATH = HERE / "engineering-review.json"
QUALIFICATION = ROOT / "evidence/qualification/telemetry-allocation-x86.json"
EXPECTED_BASELINE_INDEX_SHA256 = "18f25fb7b4a00c64272831886414611fd65e47ba9094b952685166c7a53663cb"


def require(ok: bool, code: str) -> None:
    if not ok:
        raise RuntimeError(code)


def sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def load(path: Path, code: str) -> Any:
    try:
        return json.loads(path.read_text())
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise RuntimeError(code) from exc


def main() -> None:
    sys.path.insert(0, str(ROOT / "python"))
    from actions import supersede_json
    from campaign import configuration, gate_is_current, require_gate
    from deployment_generation import resolve_generation

    require(BASELINE_INDEX.is_file() and not BASELINE_INDEX.is_symlink()
            and sha(BASELINE_INDEX) == EXPECTED_BASELINE_INDEX_SHA256,
            "BASELINE_INDEX_HASH_MISMATCH")
    baseline = load(BASELINE_INDEX, "BASELINE_INDEX_INVALID")
    rows = {row["original_path"]: row for row in baseline["entries"]}
    require(sha(BASELINE / "source-freeze.json") == rows["evidence/source/freeze.json"]["sha256"]
            and sha(BASELINE / "build-manifest.json") == rows["evidence/build/manifest.json"]["sha256"]
            and sha(BASELINE / "telemetry-allocation-x86.json") ==
                rows["evidence/qualification/telemetry-allocation-x86.json"]["sha256"],
            "BASELINE_SNAPSHOT_HASH_MISMATCH")

    candidate = load(CANDIDATE_PATH, "CANDIDATE_MISSING_OR_INVALID")
    require(candidate.get("status") == "CANDIDATE_REQUIRES_ENGINEERING_REVIEW_NOT_APPLIED"
            and candidate.get("fresh_runtime_qualification_claimed") is False,
            "CANDIDATE_SCOPE_INVALID")
    embedded = dict(candidate)
    claimed = embedded.get("candidate_sha256")
    embedded["candidate_sha256"] = None
    actual = hashlib.sha256(json.dumps(embedded, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    require(claimed == actual, "CANDIDATE_SELF_HASH_MISMATCH")
    review = load(REVIEW_PATH, "ENGINEERING_REVIEW_RECEIPT_MISSING_OR_INVALID")
    require(review.get("review_type") == "ENGINEERING_REVIEW"
            and review.get("decision") == "APPROVED_FOR_QUALIFICATION_CONTEXT_REBIND"
            and review.get("candidate_sha256") == claimed
            and isinstance(review.get("reviewer"), str) and review["reviewer"].strip(),
            "ENGINEERING_REVIEW_NOT_APPROVED_FOR_EXACT_CANDIDATE")

    old_sha = rows["evidence/qualification/telemetry-allocation-x86.json"]["sha256"]
    require(QUALIFICATION.is_file() and sha(QUALIFICATION) == old_sha,
            "CANONICAL_QUALIFICATION_CHANGED_SINCE_BASELINE")
    freeze_path = ROOT / "evidence/source/freeze.json"
    manifest_path = ROOT / "evidence/build/manifest.json"
    require(sha(freeze_path) == candidate["current_identity"]["source_freeze_sha256"]
            and sha(manifest_path) == candidate["current_identity"]["build_manifest_sha256"],
            "CURRENT_SOURCE_BUILD_CHANGED_SINCE_CANDIDATE")
    # Deployment is deliberately downstream of the qualification context
    # rebind. Validate the locally resolved expected identity only; do not
    # require a new generation index before deploy is permitted.
    manifest = load(manifest_path, "CURRENT_BUILD_MANIFEST_INVALID")
    config = configuration(ROOT)
    worker = ROOT / manifest["worker_package_path"]
    layer = ROOT / manifest["telemetry_layer_path"] if manifest.get("telemetry_layer_sha256") else None
    resolved = resolve_generation(ROOT, config, worker, layer)
    expected = candidate["current_identity"]["expected_generation"]
    require(resolved.source_freeze_sha256 == expected.get("source_freeze_sha256")
            and resolved.build_manifest_sha256 == expected.get("build_manifest_sha256")
            and resolved.worker_package_sha256 == expected.get("worker_package_sha256")
            and resolved.telemetry_layer_sha256 == expected.get("telemetry_layer_sha256")
            and resolved.function_prefix == expected.get("function_prefix")
            and str(resolved.directory.relative_to(ROOT)) == expected.get("directory"),
            "EXPECTED_GENERATION_CHANGED_SINCE_CANDIDATE")
    old_generation_path = ROOT / candidate["original_deployment"]["generation_index_path"]
    require(old_generation_path.is_file() and not old_generation_path.is_symlink()
            and sha(old_generation_path) == candidate["original_deployment"]["generation_index_sha256"],
            "ORIGINAL_DEPLOYMENT_INDEX_CHANGED_SINCE_CANDIDATE")
    for gate in candidate.get("gates", []):
        name = gate.get("name")
        require(isinstance(name, str) and gate_is_current(ROOT, name), "CANDIDATE_GATE_NO_LONGER_CURRENT")
        current_gate = require_gate(ROOT, name)
        gate_path = ROOT / "evidence/gates" / f"{name}.json"
        terminal_path = ROOT / current_gate["receipt_path"]
        require(sha(gate_path) == gate.get("gate_sha256")
                and sha(terminal_path) == gate.get("terminal_sha256")
                and current_gate.get("receipt_path") == gate.get("terminal_path"),
                "CANDIDATE_GATE_RECEIPT_CHANGED:" + name)
    for label in ("baseline", "current"):
        artifacts = candidate.get("runtime_artifacts", {}).get(label)
        require(isinstance(artifacts, dict) and artifacts, "CANDIDATE_RUNTIME_ARTIFACT_SET_INVALID")
        for item in artifacts.values():
            artifact_path = ROOT / item["path"]
            require(artifact_path.is_file() and not artifact_path.is_symlink()
                    and artifact_path.stat().st_size == item["bytes"]
                    and sha(artifact_path) == item["sha256"],
                    "RUNTIME_ARTIFACT_CHANGED_SINCE_CANDIDATE:" + item["path"])
    applied_receipt = HERE / "applied.json"
    require(not applied_receipt.exists() and not applied_receipt.is_symlink(), "REBIND_ALREADY_APPLIED_OR_RECEIPT_EXISTS")
    current_qualification = load(QUALIFICATION, "CANONICAL_QUALIFICATION_INVALID")
    require(current_qualification.get("source_freeze_sha256") == rows["evidence/source/freeze.json"]["sha256"]
            and current_qualification.get("build_manifest_sha256") == rows["evidence/build/manifest.json"]["sha256"],
            "ORIGINAL_QUALIFICATION_CONTEXT_MISMATCH")

    # Recheck every prior qualification reference immediately before mutation.
    # The two canonical paths have advanced, so their original bytes come from
    # immutable baseline snapshots; all remaining references must still match.
    baseline_by_path = {row["original_path"]: BASELINE / row["snapshot_name"]
                        for row in baseline["entries"]}
    stored_refs = candidate.get("old_qualification", {}).get("full_reference_hashes_verified")
    require(isinstance(stored_refs, list) and stored_refs
            and len(stored_refs) == candidate.get("old_qualification", {}).get("reference_count"),
            "CANDIDATE_OLD_REFERENCE_SET_INVALID")
    for ref in stored_refs:
        rel = ref.get("path")
        path = baseline_by_path.get(rel)
        if path is None:
            path = Path(rel) if Path(rel).is_absolute() else ROOT / rel
        require(isinstance(rel, str) and path.is_file() and path.stat().st_size == ref.get("bytes")
                and sha(path) == ref.get("sha256"), "OLD_QUALIFICATION_REFERENCE_CHANGED:" + str(rel))

    evidence = current_qualification.get("evidence")
    require(isinstance(evidence, list)
            and sum(ref.get("path") == "evidence/source/freeze.json" for ref in evidence if isinstance(ref, dict)) == 1
            and sum(ref.get("path") == "evidence/build/manifest.json" for ref in evidence if isinstance(ref, dict)) == 1,
            "ORIGINAL_CANONICAL_REFERENCE_SET_INVALID")
    require(len(evidence) == len(stored_refs)
            and {(r.get("path"), r.get("bytes"), r.get("sha256")) for r in evidence if isinstance(r, dict)}
                == {(r.get("path"), r.get("bytes"), r.get("sha256")) for r in stored_refs},
            "CANONICAL_QUALIFICATION_REFERENCES_DIFFER_FROM_CANDIDATE")
    updated = dict(current_qualification)
    updated["source_freeze_sha256"] = candidate["current_identity"]["source_freeze_sha256"]
    updated["build_manifest_sha256"] = candidate["current_identity"]["build_manifest_sha256"]
    updated["evidence"] = [
        {"path": ref["path"], "bytes": freeze_path.stat().st_size, "sha256": sha(freeze_path)}
        if ref.get("path") == "evidence/source/freeze.json" else
        {"path": ref["path"], "bytes": manifest_path.stat().st_size, "sha256": sha(manifest_path)}
        if ref.get("path") == "evidence/build/manifest.json" else ref
        for ref in current_qualification["evidence"]
    ]
    updated["controller_context_rebind"] = {
        "candidate_path": str(CANDIDATE_PATH.relative_to(ROOT)),
        "candidate_sha256": claimed,
        "engineering_review_path": str(REVIEW_PATH.relative_to(ROOT)),
        "engineering_review_sha256": sha(REVIEW_PATH),
        "original_qualification_sha256": old_sha,
        "original_runtime_source_freeze_sha256": rows["evidence/source/freeze.json"]["sha256"],
        "original_runtime_build_manifest_sha256": rows["evidence/build/manifest.json"]["sha256"],
        "current_source_freeze_sha256": candidate["current_identity"]["source_freeze_sha256"],
        "current_build_manifest_sha256": candidate["current_identity"]["build_manifest_sha256"],
        "expected_new_generation": candidate["current_identity"]["expected_generation"],
        "new_generation_index_pending_deployment": True,
        "original_deployment_index_path": candidate["original_deployment"]["generation_index_path"],
        "original_deployment_index_sha256": candidate["original_deployment"]["generation_index_sha256"],
        "runtime_evidence_unchanged": True,
        "worker_build_inputs_unchanged": True,
        "binary_bytes_identical": True,
        "full_original_reference_hashes_verified": True,
        "fresh_runtime_qualification_claimed": False,
        "engineering_review_required_and_recorded": True,
        "meaning": "Controller-only source context rebound after exact runtime-byte identity proof, current source-bound gates, local next-generation identity resolution, and immutable original-deployment-index validation. The new generation is not deployed by this step. Original runtime evidence remains unchanged; no fresh runtime qualification is claimed.",
    }
    supersede_json(QUALIFICATION, updated, ROOT / "evidence/qualification/history")
    result = {"status": "CONTROLLER_CONTEXT_REBOUND_IDENTICAL_RUNTIME_BYTES",
              "candidate_sha256": claimed, "engineering_review_sha256": sha(REVIEW_PATH),
              "qualification_sha256": sha(QUALIFICATION), "deployment_changed": False,
              "new_generation_deployed": False, "post_deployment_review_required": True,
              "fresh_runtime_qualification": False}
    output = HERE / "applied.json"
    with output.open("x") as stream:
        stream.write(json.dumps(result, indent=2, sort_keys=True) + "\n")
        stream.flush()
        os.fsync(stream.fileno())
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
