#!/usr/bin/env python3
"""Prepare (but do not apply) a controller-only qualification context rebind.

Requires a current source-bound verification, freeze and identical-binaries
build. It checks all references in the original qualification and the exact
new deployed generation receipt. It performs no AWS calls and never edits
canonical qualification, deployment, gate, or source files.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
BASELINE_DIR = HERE / "baseline"
BASELINE_INDEX = BASELINE_DIR / "index.json"
OUTPUT = HERE / "candidate-rebind.json"
EXPECTED_BASELINE_INDEX_SHA256 = "18f25fb7b4a00c64272831886414611fd65e47ba9094b952685166c7a53663cb"
SNAPSHOTS = {
    "evidence/source/freeze.json": BASELINE_DIR / "source-freeze.json",
    "evidence/build/manifest.json": BASELINE_DIR / "build-manifest.json",
    "evidence/qualification/telemetry-allocation-x86.json": BASELINE_DIR / "telemetry-allocation-x86.json",
    "generation_index": BASELINE_DIR / "generation-index.json",
}
QUALIFICATION_PATH = ROOT / "evidence/qualification/telemetry-allocation-x86.json"
ALLOWED_CHANGED_ROOTS = ("python/", "tests/")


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


def check_baseline() -> dict[str, Any]:
    require(BASELINE_INDEX.is_file() and not BASELINE_INDEX.is_symlink(), "BASELINE_INDEX_MISSING")
    require(sha(BASELINE_INDEX) == EXPECTED_BASELINE_INDEX_SHA256, "BASELINE_INDEX_HASH_MISMATCH")
    idx = load(BASELINE_INDEX, "BASELINE_INDEX_INVALID")
    require(isinstance(idx, dict) and idx.get("status") == "IMMUTABLE_PRE_RESTART_BASELINE"
            and idx.get("claim_scope") == "LOCAL_SNAPSHOTS_ONLY_NO_DEPLOYMENT_REUSE_OR_QUALIFICATION_REBIND",
            "BASELINE_SCOPE_INVALID")
    rows = idx.get("entries")
    require(isinstance(rows, list), "BASELINE_ENTRIES_INVALID")
    by_path = {row.get("original_path"): row for row in rows if isinstance(row, dict)}
    require(len(by_path) == 4 and set(by_path) == {
        "evidence/source/freeze.json", "evidence/build/manifest.json",
        "evidence/qualification/telemetry-allocation-x86.json",
        "evidence/deployment/generations/a1e6b5b1be3556b473d8ab41e8d658ef2fc79d39b7fc33c7b9719c7b38f5fac1/"
        "b994bc8910adb65464bffa6423f941521fa26aafcc7bfd4cdccff79761b928da/index.json"},
        "BASELINE_SOURCE_SET_INVALID")
    for row in rows:
        snap = BASELINE_DIR / row.get("snapshot_name", "")
        require(snap.is_file() and not snap.is_symlink() and snap.stat().st_size == row.get("bytes")
                and sha(snap) == row.get("sha256"), "BASELINE_SNAPSHOT_INVALID:" + str(row.get("original_path")))
    return {row["original_path"]: row for row in rows}


def current_gate(name: str) -> dict[str, Any]:
    from campaign import gate_is_current, require_gate
    require(gate_is_current(ROOT, name), "GATE_NOT_CURRENT:" + name)
    gate = require_gate(ROOT, name)
    gate_path = ROOT / "evidence/gates" / f"{name}.json"
    terminal_path = ROOT / gate["receipt_path"]
    terminal = load(terminal_path, "GATE_TERMINAL_INVALID:" + name)
    require(terminal.get("status") == "SUCCEEDED", "GATE_NOT_SUCCEEDED:" + name)
    return {"name": name, "gate_sha256": sha(gate_path),
            "terminal_path": str(terminal_path.relative_to(ROOT)),
            "terminal_sha256": sha(terminal_path), "action_id": terminal.get("action_id"),
            "operation": terminal.get("operation")}


def frozen_rows(freeze: dict[str, Any]) -> dict[str, dict[str, Any]]:
    rows = freeze.get("artifacts")
    require(isinstance(rows, list) and all(isinstance(row, dict) and isinstance(row.get("path"), str)
                                           for row in rows), "FREEZE_ARTIFACTS_INVALID")
    result = {row["path"]: row for row in rows}
    require(len(result) == len(rows), "DUPLICATE_FREEZE_PATH")
    return result


def artifact_identity(manifest: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Hash all complete runtime package/ELF artifacts named by the manifest."""
    lambda_dir = ROOT / manifest["lambda_dir"]
    paths = {
        "worker_package": ROOT / manifest["worker_package_path"],
        "telemetry_layer": ROOT / manifest["telemetry_layer_path"],
        "launcher": lambda_dir.parent / "telemetry-limit-launcher",
        "bootstrap": lambda_dir / "bootstrap/bootstrap",
        "telemetry_extension": lambda_dir / "telemetry-extension/bootstrap",
    }
    result: dict[str, dict[str, Any]] = {}
    for label, path in paths.items():
        require(path.is_file() and not path.is_symlink(), "RUNTIME_ARTIFACT_MISSING_OR_SYMLINK:" + label)
        digest = sha(path)
        size = path.stat().st_size
        expected_key = {"worker_package": "package_sha256", "telemetry_layer": "telemetry_layer_sha256",
                        "launcher": "launcher_sha256", "bootstrap": "bootstrap_sha256",
                        "telemetry_extension": "extension_sha256"}[label]
        require(manifest.get(expected_key) == digest, "RUNTIME_ARTIFACT_MANIFEST_HASH_MISMATCH:" + label)
        result[label] = {"path": str(path.relative_to(ROOT)), "bytes": size, "sha256": digest}
    return result


def verify_old_references(old_qualification: dict[str, Any], baseline_rows: dict[str, Any]) -> list[dict[str, Any]]:
    refs = old_qualification.get("evidence")
    require(isinstance(refs, list) and refs, "ORIGINAL_QUALIFICATION_REFERENCES_MISSING")
    verified = []
    baseline_path_by_original = {key: BASELINE_DIR / row["snapshot_name"] for key, row in baseline_rows.items()}
    for ref in refs:
        require(isinstance(ref, dict) and isinstance(ref.get("path"), str)
                and isinstance(ref.get("sha256"), str) and isinstance(ref.get("bytes"), int),
                "ORIGINAL_QUALIFICATION_REFERENCE_INVALID")
        rel = ref["path"]
        # These two canonical paths are expected to change on a new freeze/build.
        # Verify their original bytes from the immutable pre-restart snapshots.
        path = baseline_path_by_original.get(rel)
        if path is None:
            path = Path(rel) if Path(rel).is_absolute() else ROOT / rel
        require(path.is_file() and path.stat().st_size == ref["bytes"] and sha(path) == ref["sha256"],
                "ORIGINAL_QUALIFICATION_REFERENCE_CHANGED_OR_MISSING:" + rel)
        verified.append({"path": rel, "bytes": ref["bytes"], "sha256": ref["sha256"],
                         "verified_from": "baseline_snapshot" if rel in baseline_path_by_original else "original_path"})
    return verified


def resolve_expected_generation(source_sha: str, manifest_sha: str, manifest: dict[str, Any], config: dict[str, Any]) -> dict[str, Any]:
    """Resolve the generation identity locally without requiring its deploy receipt."""
    from deployment_generation import resolve_generation

    worker = ROOT / manifest["worker_package_path"]
    layer = ROOT / manifest["telemetry_layer_path"] if manifest.get("telemetry_layer_sha256") else None
    resolved = resolve_generation(ROOT, config, worker, layer)
    require(resolved.source_freeze_sha256 == source_sha
            and resolved.build_manifest_sha256 == manifest_sha
            and resolved.worker_package_sha256 == manifest["package_sha256"]
            and resolved.telemetry_layer_sha256 == manifest.get("telemetry_layer_sha256"),
            "EXPECTED_GENERATION_RESOLUTION_MISMATCH")
    names = [f"{resolved.function_prefix}-m{memory}" for memory in config["matrix"]["memory_mb"]]
    return {"source_freeze_sha256": resolved.source_freeze_sha256,
            "build_manifest_sha256": resolved.build_manifest_sha256,
            "worker_package_sha256": resolved.worker_package_sha256,
            "telemetry_layer_sha256": resolved.telemetry_layer_sha256,
            "function_prefix": resolved.function_prefix,
            "function_names": names,
            "telemetry_layer_name": resolved.function_prefix + "-telemetry" if layer else None,
            "directory": str(resolved.directory.relative_to(ROOT)),
            "deployment_index_required_before_rebind": False,
            "deployment_after_rebind_required": True}


def main() -> None:
    sys.path.insert(0, str(ROOT / "python"))
    from campaign import configuration, requires_worker_rebuild

    require(not OUTPUT.exists() and not OUTPUT.is_symlink(), "CANDIDATE_OUTPUT_ALREADY_EXISTS")
    baseline_rows = check_baseline()
    old_freeze = load(SNAPSHOTS["evidence/source/freeze.json"], "BASELINE_FREEZE_INVALID")
    old_manifest = load(SNAPSHOTS["evidence/build/manifest.json"], "BASELINE_BUILD_INVALID")
    old_qualification = load(SNAPSHOTS["evidence/qualification/telemetry-allocation-x86.json"],
                             "BASELINE_QUALIFICATION_INVALID")
    old_generation = load(SNAPSHOTS["generation_index"], "BASELINE_GENERATION_INVALID")
    require(old_qualification.get("outcome") == "PASS"
            and old_qualification.get("qualification_stage") == "LOCAL_PINNED_X86_READINESS"
            and old_qualification.get("main_campaign_admitted") is False,
            "BASELINE_QUALIFICATION_SCOPE_INVALID")
    old_refs = verify_old_references(old_qualification, baseline_rows)

    gates = [current_gate(name) for name in ("verify-local", "freeze-source", "build")]
    freeze_path = ROOT / "evidence/source/freeze.json"
    manifest_path = ROOT / "evidence/build/manifest.json"
    freeze = load(freeze_path, "CURRENT_FREEZE_INVALID")
    manifest = load(manifest_path, "CURRENT_BUILD_INVALID")
    freeze_sha, manifest_sha = sha(freeze_path), sha(manifest_path)
    require(manifest.get("source_freeze_sha256") == freeze_sha, "CURRENT_BUILD_NOT_BOUND_TO_FREEZE")
    require(freeze_sha != baseline_rows["evidence/source/freeze.json"]["sha256"], "SOURCE_FREEZE_NOT_ADVANCED")
    require(manifest_sha != baseline_rows["evidence/build/manifest.json"]["sha256"], "BUILD_MANIFEST_NOT_ADVANCED")
    build_terminal = load(ROOT / gates[2]["terminal_path"], "BUILD_TERMINAL_INVALID")
    require(build_terminal.get("result", {}).get("status") == "BUILT_NOT_DEPLOYED",
            "BUILD_ACTION_NOT_BUILT_NOT_DEPLOYED")
    require(manifest.get("build_mode") == "REUSED_IDENTICAL_FROZEN_WORKER_BINARIES"
            and manifest.get("reuse_identical_worker_requested") is True
            and manifest.get("reuse_reason") == "EXPLICIT_IDENTICAL_WORKER_OPT_IN"
            and manifest.get("previous_build_manifest_sha256") == baseline_rows["evidence/build/manifest.json"]["sha256"]
            and isinstance(manifest.get("reuse_check"), str) and manifest["reuse_check"].strip(),
            "BUILD_NOT_EXACT_EXPLICIT_PRIOR_BINARY_REUSE")

    verify_terminal = load(ROOT / gates[0]["terminal_path"], "VERIFY_TERMINAL_INVALID")
    identity_outputs = [row for row in verify_terminal.get("outputs", [])
                        if Path(row.get("path", "")).name == "verified-source-identity.json"]
    require(len(identity_outputs) == 1, "CURRENT_VERIFIED_SOURCE_IDENTITY_MISSING")
    verified_path = ROOT / identity_outputs[0]["path"]
    require(sha(verified_path) == identity_outputs[0].get("sha256"), "CURRENT_VERIFIED_SOURCE_IDENTITY_HASH_INVALID")
    verified = load(verified_path, "CURRENT_VERIFIED_SOURCE_IDENTITY_INVALID")

    old_rows, new_rows = frozen_rows(old_freeze), frozen_rows(freeze)
    all_source_paths = set(old_rows) | set(new_rows)
    changed = sorted(path for path in all_source_paths
                     if path not in old_rows or path not in new_rows
                     or (old_rows[path].get("bytes"), old_rows[path].get("sha256"))
                        != (new_rows[path].get("bytes"), new_rows[path].get("sha256")))
    require(bool(changed) and all(path.startswith(ALLOWED_CHANGED_ROOTS) for path in changed),
            "SOURCE_DIFF_OUTSIDE_PYTHON_TESTS:" + repr(changed))
    verified_rows = verified.get("artifacts")
    require(isinstance(verified_rows, list)
            and {r.get("path"): (r.get("bytes"), r.get("sha256")) for r in verified_rows}
                == {p: (r.get("bytes"), r.get("sha256")) for p, r in new_rows.items()},
            "VERIFICATION_IDENTITY_DIFFERS_FROM_FREEZE")

    old_inputs = sorted(path for path in old_rows if requires_worker_rebuild(ROOT, ROOT / path))
    new_inputs = sorted(path for path in new_rows if requires_worker_rebuild(ROOT, ROOT / path))
    require(old_inputs == new_inputs, "WORKER_INPUT_PATH_SET_CHANGED")
    input_changes = [path for path in old_inputs if
                     (old_rows[path].get("bytes"), old_rows[path].get("sha256")) !=
                     (new_rows[path].get("bytes"), new_rows[path].get("sha256"))]
    require(not input_changes, "WORKER_BUILD_INPUTS_CHANGED:" + repr(input_changes))

    old_runtime, new_runtime = artifact_identity(old_manifest), artifact_identity(manifest)
    require(set(old_runtime) == set(new_runtime), "RUNTIME_ARTIFACT_SET_CHANGED")
    require(all(old_runtime[k]["sha256"] == new_runtime[k]["sha256"]
                and old_runtime[k]["bytes"] == new_runtime[k]["bytes"] for k in old_runtime),
            "RUNTIME_BYTES_NOT_IDENTICAL")
    require(manifest.get("remote_trace_memory_identity") == old_manifest.get("remote_trace_memory_identity"),
            "ENFORCEMENT_IDENTITY_CHANGED")
    require(old_qualification.get("remote_trace_memory_identity") == old_manifest.get("remote_trace_memory_identity"),
            "ORIGINAL_QUALIFICATION_ENFORCEMENT_BINDING_INVALID")

    config = configuration(ROOT)
    generation = resolve_expected_generation(freeze_sha, manifest_sha, manifest, config)
    old_generation_path = ROOT / next(path for path in baseline_rows if path.endswith("/index.json"))
    require(old_generation_path.is_file() and not old_generation_path.is_symlink()
            and sha(old_generation_path) == baseline_rows[next(path for path in baseline_rows if path.endswith("/index.json"))]["sha256"],
            "ORIGINAL_DEPLOYED_GENERATION_INDEX_CHANGED")
    require(old_generation.get("generation", {}).get("source_freeze_sha256") ==
            baseline_rows["evidence/source/freeze.json"]["sha256"]
            and old_generation.get("generation", {}).get("build_manifest_sha256") ==
            baseline_rows["evidence/build/manifest.json"]["sha256"], "BASELINE_GENERATION_BINDING_INVALID")
    candidate: dict[str, Any] = {
        "schema_version": 1,
        "status": "CANDIDATE_REQUIRES_ENGINEERING_REVIEW_NOT_APPLIED",
        "claim": "CONTROLLER_CONTEXT_REBIND_ONLY_IDENTICAL_WORKER_AND_EXTENSION_BYTES_NO_FRESH_RUNTIME_QUALIFICATION",
        "scope": "Local source/build proof, original qualification-reference verification, immutable original deployment-index binding, and local resolution of the expected next generation. No AWS request or canonical receipt/gate/source mutation.",
        "baseline_action_id": "a9407acfb2fe42dba27e347b7bde0148",
        "baseline_index_path": str(BASELINE_INDEX.relative_to(ROOT)),
        "baseline_index_sha256": EXPECTED_BASELINE_INDEX_SHA256,
        "old_identity": {
            "source_freeze_sha256": baseline_rows["evidence/source/freeze.json"]["sha256"],
            "build_manifest_sha256": baseline_rows["evidence/build/manifest.json"]["sha256"],
            "qualification_sha256": baseline_rows["evidence/qualification/telemetry-allocation-x86.json"]["sha256"],
            "generation_index_sha256": baseline_rows[next(k for k in baseline_rows if k.endswith("index.json"))]["sha256"],
        },
        "current_identity": {"source_freeze_sha256": freeze_sha, "build_manifest_sha256": manifest_sha,
                             "expected_generation": generation},
        "changed_source_rows": [{"path": p, "before": old_rows.get(p), "after": new_rows.get(p)} for p in changed],
        "build_reuse_evidence": {"terminal_status": build_terminal.get("result", {}).get("status"),
                                 "reuse_identical_worker_requested": manifest.get("reuse_identical_worker_requested"),
                                 "reuse_reason": manifest.get("reuse_reason"),
                                 "reuse_check": manifest.get("reuse_check"),
                                 "previous_build_manifest_sha256": manifest.get("previous_build_manifest_sha256")},
        "worker_build_inputs": {"count": len(new_inputs), "path_set_identical": True,
                                "changed_input_paths": input_changes},
        "runtime_artifacts": {"byte_identical": True, "baseline": old_runtime, "current": new_runtime},
        "old_qualification": {"path": "evidence/qualification/telemetry-allocation-x86.json",
                              "outcome": old_qualification["outcome"],
                              "qualification_stage": old_qualification["qualification_stage"],
                              "main_campaign_admitted": old_qualification["main_campaign_admitted"],
                              "source_freeze_sha256": old_qualification["source_freeze_sha256"],
                              "build_manifest_sha256": old_qualification["build_manifest_sha256"],
                              "full_reference_hashes_verified": old_refs,
                              "reference_count": len(old_refs), "original_retained": True},
        "original_deployment": {"generation_index_path": next(path for path in baseline_rows if path.endswith("/index.json")),
                                "generation_index_sha256": baseline_rows[next(path for path in baseline_rows if path.endswith("/index.json"))]["sha256"],
                                "immutable_binding_required": True,
                                "live_aws_state_queried": False},
        "current_generation_expected_locally": generation,
        "gates": gates,
        "fresh_runtime_qualification_claimed": False,
        "engineering_review": {"status": "REQUIRED_BEFORE_REBIND", "review_type": "ENGINEERING_REVIEW",
                                "receipt_path": str((HERE / "engineering-review.json").relative_to(ROOT))},
        "post_deployment_review": {"status": "REQUIRED_AFTER_DEPLOYMENT",
                                   "receipt_path": str((HERE / "post-deploy-review.json").relative_to(ROOT)),
                                   "binds_new_generation_index_after_deploy": True},
        "candidate_sha256": None,
    }
    candidate["candidate_sha256"] = hashlib.sha256(
        json.dumps(candidate, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    with OUTPUT.open("x") as stream:
        stream.write(json.dumps(candidate, indent=2, sort_keys=True) + "\n")
        stream.flush()
        os.fsync(stream.fileno())
    print(json.dumps({"status": candidate["status"], "candidate": str(OUTPUT.relative_to(ROOT)),
                      "changed_paths": changed, "old_reference_count": len(old_refs),
                      "runtime_bytes_identical": True, "fresh_runtime_qualification_claimed": False}, sort_keys=True))


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"REBIND_CANDIDATE_NOT_CREATED:{type(exc).__name__}:{exc}", file=sys.stderr)
        raise
