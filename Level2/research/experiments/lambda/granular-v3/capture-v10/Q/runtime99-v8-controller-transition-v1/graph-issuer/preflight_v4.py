#!/usr/bin/env python3
"""Read-only, fail-closed preflight for the Runtime99 v8 graph issuer.

This module validates a root-issued input manifest only. It does not write
campaign evidence, publish metadata, activate a generation, call cloud APIs,
or invoke queries. Future artifacts must be supplied as exact CAP-relative
regular-file refs; no future digest is embedded in this module.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import stat
from pathlib import Path, PurePosixPath

SCHEMA = "runtime99-v8-controller-graph-issuer-input-manifest-v1"
CAMPAIGN_ID = "lambda-granular-v3-capture-r10"
CONTROLLER = {
    "source_freeze_ref": {"path": "evidence/source/freeze.json", "bytes": 15145652,
               "sha256": "c0c072092a217efc6bf4edbcf8cbc90fcc6d0f4d18358edf190321114ae66e4c"},
    "build_manifest_ref": {"path": "evidence/build/manifest.json", "bytes": 12278,
              "sha256": "38aa24566e350c42ff88837f3419070cc0ab6c65f3adaf0ad7af179b8534ed0a"},
}
CONTROLLER_SNAPSHOT = {
    "source_freeze_ref": {"path": "Q/current-output-role-pretransition-source-bytes-v1/evidence/source/freeze.json", "bytes": 15145652,
                          "sha256": "c0c072092a217efc6bf4edbcf8cbc90fcc6d0f4d18358edf190321114ae66e4c"},
    "build_manifest_ref": {"path": "Q/current-output-role-pretransition-source-bytes-v1/evidence/build/manifest.json", "bytes": 12278,
                            "sha256": "38aa24566e350c42ff88837f3419070cc0ab6c65f3adaf0ad7af179b8534ed0a"},
}
RUNTIME = {
    "freeze_sha256": "99a0fdc081f4435d23820418dc2d0b8ba85c9f2a2e208ce276e8dc2f0078b084",
    "build_sha256": "2731cf75f942e937a06d874f624c940b7031f5c4836ddde087cdb0d80fa04b3b",
    "index": {"path": "evidence/deployment/generations/99a0fdc081f4435d23820418dc2d0b8ba85c9f2a2e208ce276e8dc2f0078b084/2731cf75f942e937a06d874f624c940b7031f5c4836ddde087cdb0d80fa04b3b/index.json",
              "bytes": 13755, "sha256": "ee0745761bfaf68125cf4051736e0e11ea2b5455d81b5fc21cee3af650ef7fee"},
    "worker_sha256": "abb21034d154c6129e7dd73bfd63cc4e29f4f91759c0ac7245ac3daa375d1aad",
    "layer_sha256": "eba0ae73fd2ec7a82d466fab5e705ae3e3a6ec94d5fdda2e679349fffe00224a",
    "function_prefix": "harsh-lambda-granular-v3-r10-g99a0fdc081f4-2731cf75",
}
V8_CANDIDATE = {"path": "Q/t7-w-output-role-operator-map-integration-v8/source-candidate-v1.json",
                "bytes": 17416, "sha256": "3cccc61dce575b2717a3d29b42a254de802acadc383246916c439aab6035eb43"}
V8_REVIEW = {"path": "Q/t7-w-output-role-operator-map-integration-v8/root-independent-review-v1.json",
             "bytes": 1705, "sha256": "879159f68a02d9352568672083a207e13b53c8f9b610140eea64a9683062a4ef"}
NATIVE_PARENT_BUILD = {
    "path": "evidence/build/history/manifest.json.2731cf75f942e937a06d874f624c940b7031f5c4836ddde087cdb0d80fa04b3b.json",
    "bytes": 12278,
    "sha256": "2731cf75f942e937a06d874f624c940b7031f5c4836ddde087cdb0d80fa04b3b",
}
NATIVE_FIELDS = (
    "package_sha256", "telemetry_layer_sha256", "bootstrap_sha256", "extension_sha256",
    "launcher_sha256", "remote_trace_memory_identity", "build_toolchain", "architecture",
    "bootstrap_build_profile", "extension_build_profile", "extension_profile_override",
    "extension_payload_install_path", "launcher_rlimit_as_bytes",
)
GRAPH_OUTPUT_NAMESPACE = (
    "evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1/"
    "controller-runtime99-bridge-candidate-v2"
)

# All references whose actual content is produced later are required inputs.
FUTURE_REF_KEYS = (
    "source_contract_ref", "source_transition_candidate_ref",
    "source_transition_root_review_ref", "strict_source_result_ref",
    "successor_freeze_ref", "successor_build_candidate_ref",
    "source_closure_ref", "source_closure_root_review_ref",
    "metadata_publisher_input_manifest_ref", "metadata_publisher_source_ref",
    "metadata_publisher_root_review_ref", "metadata_preflight_result_ref",
    "metadata_publication_terminal_ref", "metadata_publication_result_ref",
    "metadata_target_generation_ref", "metadata_target_readback_ref",
    "native_continuity_contract_ref", "native_continuity_verifier_ref",
    "native_continuity_result_ref",
)


class PreflightError(ValueError):
    pass


EXACT_ORIGINS = {
    "source_contract_ref": "Q/runtime99-v8-controller-transition-v1/source-contract/source-contract-v1.json",
    "source_transition_candidate_ref": "evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1/controller-runtime99-bridge-candidate-v2/source-transition-candidate-v2.json",
    "source_transition_root_review_ref": "evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1/controller-runtime99-bridge-candidate-v2/source-transition-root-review-v2.json",
    "strict_source_result_ref": "Q/runtime99-controller-allowlist-v24/strict-source-transition-result-v1.json",
    "successor_freeze_ref": "evidence/source/freeze.json",
    "successor_build_candidate_ref": "Q/runtime99-controller-allowlist-v24/postfreeze-build-candidate-v1.json",
    "source_closure_ref": "Q/runtime99-source-delta-v1/composite-remote-closure-v7-candidate.json",
    "source_closure_root_review_ref": "Q/runtime99-source-delta-v1/package-v6-preservation-candidate/root-s3-preservation-review-v6.json",
    "metadata_publisher_input_manifest_ref": "Q/runtime99-v8-controller-transition-v1/metadata-publisher/actual-input-refs-v1.json",
    "metadata_publisher_source_ref": "Q/runtime99-v8-controller-transition-v1/metadata-publisher/publish_runtime99_build_rekey_v5_candidate.py",
    "metadata_publisher_root_review_ref": "Q/runtime99-v8-controller-transition-v1/metadata-publisher/root-publication-review-v1.json",
    "metadata_preflight_result_ref": "Q/runtime99-v8-controller-transition-v1/metadata-publisher/actual-publication-preflight-result-v1.json",
    "metadata_target_generation_ref": "evidence/build/manifest.json",
    "native_continuity_contract_ref": "evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1/runtime99-continuity-v1/contract.json",
    "native_continuity_verifier_ref": "evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1/candidate-v2/python/runtime99_readiness_continuity.py",
    "native_continuity_result_ref": "evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1/runtime99-continuity-v1/validation-result-v2.json",
}


def check_exact_origins(refs: dict) -> None:
    for key, expected_path in EXACT_ORIGINS.items():
        _need(isinstance(refs.get(key), dict) and refs[key].get("path") == expected_path,
              "REF_ORIGIN:" + key)


def _need(condition: bool, code: str) -> None:
    if not condition:
        raise PreflightError(code)


def _v8_review_deployment_provenance(review: dict) -> str:
    """Treat the historical source-only review's omitted field as non-authorizing."""
    if "deployment_authorized" not in review:
        return "ABSENT_NON_AUTHORIZING"
    _need(review["deployment_authorized"] is False,
          "V8_REVIEW_DEPLOYMENT_AUTHORITY")
    return "EXPLICIT_FALSE_NON_AUTHORIZING"


def _sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _actual_ref(root: Path, row: dict, maximum: int = 32 * 1024 * 1024) -> tuple[dict, bytes]:
    _need(isinstance(row, dict) and set(row) == {"path", "bytes", "sha256"}, "REF_SHAPE")
    rel = row["path"]
    _need(isinstance(rel, str) and rel, "REF_PATH_TYPE")
    pure = PurePosixPath(rel)
    _need(not pure.is_absolute() and pure.as_posix() == rel and "\\" not in rel
          and all(part not in ("", ".", "..") for part in pure.parts), "REF_PATH_INVALID")
    path = root
    for part in pure.parts:
        path = path / part
        _need(not path.is_symlink(), "REF_SYMLINK:" + rel)
    _need(path.is_file(), "REF_MISSING:" + rel)
    before = path.stat()
    _need(stat.S_ISREG(before.st_mode) and 0 < before.st_size <= maximum, "REF_TYPE_SIZE:" + rel)
    raw = path.read_bytes()
    after = path.stat()
    _need(len(raw) == before.st_size == after.st_size
          and (before.st_dev, before.st_ino, before.st_mtime_ns) ==
              (after.st_dev, after.st_ino, after.st_mtime_ns), "REF_CHANGED:" + rel)
    actual = {"path": rel, "bytes": len(raw), "sha256": _sha(raw)}
    _need(row == actual, "REF_IDENTITY_MISMATCH:" + rel)
    return actual, raw


def _fixed_ref(root: Path, supplied: dict, expected: dict, label: str) -> bytes:
    _need(supplied == expected, "FIXED_REF_CHANGED:" + label)
    _actual_ref(root, supplied)
    return (root / supplied["path"]).read_bytes()


def _json(raw: bytes, code: str) -> dict:
    try:
        value = json.loads(raw)
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise PreflightError(code) from exc
    _need(isinstance(value, dict), code)
    return value


def _safe_manifest_bytes(root: Path, rel: str, expected_sha: str) -> bytes:
    pure = PurePosixPath(rel)
    _need(isinstance(rel, str) and not pure.is_absolute() and pure.as_posix() == rel
          and "\\" not in rel and all(part not in ("", ".", "..") for part in pure.parts),
          "MANIFEST_PATH_INVALID")
    path = root
    for part in pure.parts:
        path = path / part
        _need(not path.is_symlink(), "MANIFEST_SYMLINK")
    _need(path.is_file(), "MANIFEST_MISSING")
    before = path.stat()
    _need(stat.S_ISREG(before.st_mode) and 0 < before.st_size <= 256 * 1024,
          "MANIFEST_TYPE_SIZE")
    raw = path.read_bytes()
    after = path.stat()
    _need(len(raw) == before.st_size == after.st_size
          and (before.st_dev, before.st_ino, before.st_mtime_ns) ==
              (after.st_dev, after.st_ino, after.st_mtime_ns), "MANIFEST_CHANGED")
    _need(_sha(raw) == expected_sha, "MANIFEST_SHA_MISMATCH")
    return raw


def _check_recorded_action_inputs(root: Path, action_id: str, required: list[dict]) -> dict:
    rel = f"evidence/actions/{action_id}/input-snapshots.json"
    _, raw = _actual_ref(root, {"path": rel, "bytes": (root / rel).stat().st_size,
                                "sha256": _sha((root / rel).read_bytes())}, 256 * 1024)
    try:
        snapshots = json.loads(raw)
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise PreflightError("PUBLISH_INPUT_SNAPSHOTS_JSON") from exc
    _need(isinstance(snapshots, list), "PUBLISH_INPUT_SNAPSHOTS_SHAPE")
    observed: dict[str, str] = {}
    for row in snapshots:
        _need(isinstance(row, dict) and isinstance(row.get("path"), str)
              and isinstance(row.get("sha256"), str), "PUBLISH_INPUT_SNAPSHOT_ROW")
        try:
            path = Path(row["path"]).resolve(strict=True)
            relpath = path.relative_to(root.resolve()).as_posix()
        except (OSError, ValueError) as exc:
            raise PreflightError("PUBLISH_INPUT_SNAPSHOT_ORIGIN") from exc
        _need(relpath not in observed, "PUBLISH_INPUT_SNAPSHOT_DUPLICATE")
        observed[relpath] = row["sha256"]
    for ref_row in required:
        _need(observed.get(ref_row["path"]) == ref_row["sha256"],
              "PUBLISH_INPUT_SNAPSHOT_MISSING_OR_DRIFT:" + ref_row["path"])
    return {"path": rel, "bytes": len(raw), "sha256": _sha(raw),
            "input_count": len(snapshots)}


def _check_publisher_chain(root: Path, refs: dict, contract: dict | None = None) -> dict:
    """Check a completed metadata rekey chain against its exact supplied refs."""
    terminal_ref, terminal_raw = _actual_ref(root, refs["metadata_publication_terminal_ref"], 2 * 1024 * 1024)
    result_ref, result_raw = _actual_ref(root, refs["metadata_publication_result_ref"], 4 * 1024 * 1024)
    target_ref, target_raw = _actual_ref(root, refs["metadata_target_generation_ref"], 2 * 1024 * 1024)
    terminal = _json(terminal_raw, "PUBLISH_TERMINAL_JSON")
    result = _json(result_raw, "PUBLISH_RESULT_JSON")
    target = _json(target_raw, "PUBLISH_TARGET_JSON")
    # V3 binds the real V5 publication preflight and its root review, rather
    # than accepting a candidate/preflight summary as proof of publication.
    preflight_ref, preflight_raw = _actual_ref(
        root, refs["metadata_preflight_result_ref"], 512 * 1024)
    preflight = _json(preflight_raw, "PUBLISH_PREFLIGHT_JSON")
    publisher_input_ref, publisher_input_raw = _actual_ref(
        root, refs["metadata_publisher_input_manifest_ref"], 256 * 1024)
    publisher_input = _json(publisher_input_raw, "PUBLISH_INPUT_MANIFEST_JSON")
    publisher_review_ref, publisher_review_raw = _actual_ref(
        root, refs["metadata_publisher_root_review_ref"], 512 * 1024)
    publisher_review = _json(publisher_review_raw, "PUBLISH_ROOT_REVIEW_JSON")
    publisher_source_ref, _ = _actual_ref(
        root, refs["metadata_publisher_source_ref"], 512 * 1024)
    _need(publisher_input.get("schema") == "runtime99-build-rekey-v4-input-ref-manifest-v1"
          and publisher_input.get("status") == "ROOT_REVIEWED_RUNTIME99_BUILD_REKEY_V4_INPUT_REFS"
          and publisher_input.get("reviewed_by") == "root",
          "PUBLISH_INPUT_MANIFEST_STATE")
    _need(publisher_review.get("schema") == "runtime99-native-preserving-build-rekey-publication-v4"
          and publisher_review.get("status") == "ROOT_REVIEWED_RUNTIME99_NATIVE_PRESERVING_BUILD_REKEY_WITH_V6_PREDECESSOR_CLOSURE"
          and publisher_review.get("reviewed_by") == "root"
          and publisher_review.get("input_manifest_ref") == publisher_input_ref
          and publisher_review.get("publisher_ref") == publisher_source_ref
          and publisher_review.get("actual_preflight_ref") == preflight_ref,
          "PUBLISH_ROOT_REVIEW_BINDING")
    _need(preflight.get("status") == "RUNTIME99_NATIVE_PRESERVING_BUILD_REKEY_READY_NOT_PUBLISHED"
          and preflight.get("input_manifest_ref") == publisher_input_ref
          and preflight.get("publisher_ref") == publisher_source_ref
          and preflight.get("source_contract_ref") == refs["source_contract_ref"]
          and preflight.get("source_candidate_ref") == refs["source_transition_candidate_ref"]
          and preflight.get("source_transition_review_ref") == refs["source_transition_root_review_ref"]
          and preflight.get("strict_source_result_ref") == refs["strict_source_result_ref"]
          and preflight.get("source_freeze_ref") == refs["successor_freeze_ref"]
          and preflight.get("build_candidate_ref") == refs["successor_build_candidate_ref"]
          and preflight.get("predecessor_closure_ref") == refs["source_closure_ref"]
          and preflight.get("fresh_native_build_performed") is False
          and preflight.get("campaign_admission") is False
          and preflight.get("deployment_authorized") is False
          and preflight.get("query_invoked") is False
          and preflight.get("reserve_opened") is False,
          "PUBLISH_PREFLIGHT_BINDING")
    _need(publisher_review.get("source_contract_ref") == refs["source_contract_ref"]
          and publisher_review.get("source_candidate_ref") == refs["source_transition_candidate_ref"]
          and publisher_review.get("source_transition_review_ref") == refs["source_transition_root_review_ref"]
          and publisher_review.get("strict_source_result_ref") == refs["strict_source_result_ref"]
          and publisher_review.get("build_candidate_ref") == refs["successor_build_candidate_ref"]
          and publisher_review.get("predecessor_closure_ref") == refs["source_closure_ref"],
          "PUBLISH_REVIEW_SUCCESSOR_BINDING")
    _need(terminal.get("status") == "SUCCEEDED" and terminal.get("exit_code") == 0,
          "PUBLISH_TERMINAL_NOT_SUCCESS")
    _need(isinstance(terminal.get("action_id"), str) and terminal["action_id"],
          "PUBLISH_TERMINAL_ACTION_ID")
    action_id = terminal["action_id"]
    _need(terminal_ref["path"] == f"evidence/actions/{action_id}/terminal.json"
          and result_ref["path"] ==
              f"evidence/actions/{action_id}/runtime99-native-build-rekey-publication.json",
          "PUBLISH_ACTION_PATH_BINDING")
    argv = terminal.get("argv")
    _need(isinstance(argv, list) and len(argv) >= 8
          and argv[1] == str((root / EXACT_ORIGINS["metadata_publisher_source_ref"]).resolve())
          and "--publish" in argv
          and "--input-ref-manifest" in argv
          and argv[argv.index("--input-ref-manifest") + 1] == refs["metadata_publisher_input_manifest_ref"]["path"]
          and "--input-ref-manifest-sha256" in argv
          and argv[argv.index("--input-ref-manifest-sha256") + 1] == refs["metadata_publisher_input_manifest_ref"]["sha256"]
          and "--decision" in argv
          and argv[argv.index("--decision") + 1] == refs["metadata_publisher_root_review_ref"]["path"],
          "PUBLISH_COMMAND_BINDING")
    action_inputs = [refs[key] for key in (
        "metadata_publisher_input_manifest_ref", "metadata_publisher_source_ref",
        "metadata_publisher_root_review_ref", "source_contract_ref",
        "source_transition_candidate_ref", "source_transition_root_review_ref",
        "strict_source_result_ref", "successor_freeze_ref",
        "successor_build_candidate_ref", "source_closure_ref",
    )]
    input_snapshot_ref = _check_recorded_action_inputs(root, action_id, action_inputs)
    # run_action's result must identify the same successful action. It may be
    # an outer result or the publisher's inner publication JSON, as declared
    # by the root-reviewed contract.
    contract = contract if contract is not None else refs.get("metadata_publication_contract")
    _need(isinstance(contract, dict), "PUBLISH_CONTRACT_MISSING")
    _need(result.get("status") == contract.get("result_status"), "PUBLISH_RESULT_STATUS")
    _need(terminal.get("operation") == contract.get("operation"), "PUBLISH_OPERATION")
    _need(result.get("action_id", terminal["action_id"]) == terminal["action_id"],
          "PUBLISH_ACTION_BINDING")
    build_ref, _ = _actual_ref(root, refs["successor_build_candidate_ref"], 2 * 1024 * 1024)
    freeze_ref, _ = _actual_ref(root, refs["successor_freeze_ref"], 32 * 1024 * 1024)
    parent_ref, parent_raw = _actual_ref(root, NATIVE_PARENT_BUILD, 2 * 1024 * 1024)
    native_parent = _json(parent_raw, "NATIVE_PARENT_BUILD_JSON")
    build_candidate = _json((root / build_ref["path"]).read_bytes(), "SUCCESSOR_BUILD_JSON")
    closure_ref, closure_raw = _actual_ref(root, refs["source_closure_ref"], 4 * 1024 * 1024)
    closure_review_ref, closure_review_raw = _actual_ref(root, refs["source_closure_root_review_ref"], 512 * 1024)
    closure = _json(closure_raw, "SOURCE_CLOSURE_JSON")
    closure_review = _json(closure_review_raw, "SOURCE_CLOSURE_REVIEW_JSON")
    _need(result.get("successor_build_ref") == build_ref, "PUBLISH_BUILD_REF_BINDING")
    source_transition = result.get("source_transition")
    binding = source_transition.get("binding") if isinstance(source_transition, dict) else None
    _need(isinstance(binding, dict)
          and binding.get("successor") == {
              "source_freeze_sha256": freeze_ref["sha256"],
              "build_manifest_sha256": build_ref["sha256"]}, "PUBLISH_FREEZE_BUILD_BINDING")
    _need(result.get("source_candidate_ref") == refs["source_transition_candidate_ref"],
          "PUBLISH_SOURCE_CANDIDATE_BINDING")
    _need(result.get("source_contract_ref") == refs["source_contract_ref"],
          "PUBLISH_SOURCE_CONTRACT_BINDING")
    _need(result.get("source_transition_review_ref") ==
          refs["source_transition_root_review_ref"], "PUBLISH_SOURCE_REVIEW_BINDING")
    _need(result.get("predecessor_closure_ref") == closure_ref
          and closure.get("schema") == "runtime99-source-package-v6-remote-closure-candidate-v1"
          and closure.get("status") == "V6_SOURCE_PACKAGE_AND_SIX_OBJECTS_FULL_GET_VERIFIED_NOT_FULL_QUALIFICATION"
          and closure.get("source_freeze_sha256") == CONTROLLER["source_freeze_ref"]["sha256"]
          and closure.get("build_manifest_sha256") == CONTROLLER["build_manifest_ref"]["sha256"]
          and closure.get("root_preservation_review_ref") == closure_review_ref,
          "PUBLISH_PREDECESSOR_CLOSURE_BINDING")
    _need(closure_review.get("schema") == "runtime99-source-package-v6-s3-preservation-review-v1"
          and closure_review.get("status") == "ROOT_APPROVED_RUNTIME99_V6_SOURCE_PACKAGE_S3_PRESERVATION_ONLY"
          and closure_review.get("campaign_admission") is False
          and closure_review.get("deployment_authorized") is False
          and closure_review.get("dispatch_authorized") is False
          and closure_review.get("query_invoked") is False
          and closure_review.get("reserve_access") is False,
          "PUBLISH_PREDECESSOR_CLOSURE_REVIEW")
    _need(binding.get("source_review_ref") == refs["source_transition_root_review_ref"],
          "PUBLISH_STRICT_REVIEW_BINDING")
    _need(result.get("campaign_admission") is False
          and result.get("deployment_authorized") is False
          and result.get("generation_index_created") is False
          and result.get("query_invoked") is False
          and result.get("reserve_opened") is False, "PUBLISH_AUTHORITY_FLAGS")
    _need(target == _json((root / build_ref["path"]).read_bytes(), "BUILD_JSON"),
          "PUBLISHED_TARGET_NOT_SUCCESSOR_BUILD")
    _need(refs["metadata_target_readback_ref"] == target_ref, "PUBLISH_READBACK_REF_MISMATCH")
    transition = build_candidate.get("controller_transition")
    _need(isinstance(transition, dict) and set(transition) == {"authority_sha256", "parent_build_sha256"}
          and isinstance(transition.get("authority_sha256"), str)
          and len(transition["authority_sha256"]) == 64
          and all(c in "0123456789abcdef" for c in transition["authority_sha256"])
          and transition.get("parent_build_sha256") == NATIVE_PARENT_BUILD["sha256"],
          "SUCCESSOR_CONTROLLER_TRANSITION_FIELDS")
    expected_build = dict(native_parent)
    expected_build["source_freeze_sha256"] = freeze_ref["sha256"]
    expected_build["previous_build_manifest_sha256"] = NATIVE_PARENT_BUILD["sha256"]
    expected_build["controller_transition"] = transition
    _need(build_candidate == expected_build
          and set(build_candidate) == set(native_parent) | {"previous_build_manifest_sha256", "controller_transition"},
          "SUCCESSOR_NOT_EXACT_NATIVE_REKEY")
    _need(all(build_candidate.get(field) == native_parent.get(field) for field in NATIVE_FIELDS),
          "SUCCESSOR_NATIVE_FIELD_CHANGED")
    _need(result.get("runtime_parent_build_ref") == parent_ref
          and result.get("native_artifact_fields_preserved") == list(NATIVE_FIELDS),
          "PUBLISH_NATIVE_PARENT_BINDING")
    artifact_specs = {
        "worker_package": (native_parent.get("worker_package_path"), native_parent.get("package_sha256")),
        "telemetry_layer": (native_parent.get("telemetry_layer_path"), native_parent.get("telemetry_layer_sha256")),
        "worker_elf": (native_parent.get("lambda_dir", "") + "/bootstrap/bootstrap", native_parent.get("bootstrap_sha256")),
        "helper_elf": (native_parent.get("lambda_dir", "") + "/telemetry-extension/bootstrap", native_parent.get("extension_sha256")),
        "launcher_elf": (str(PurePosixPath(native_parent.get("lambda_dir", "")).parent / "telemetry-limit-launcher"), native_parent.get("launcher_sha256")),
    }
    artifacts = result.get("actual_native_artifacts")
    _need(isinstance(artifacts, list) and len(artifacts) == 5
          and {row.get("role") for row in artifacts if isinstance(row, dict)} == set(artifact_specs),
          "PUBLISH_NATIVE_ARTIFACT_ROWS")
    for row in artifacts:
        expected_path, expected_sha = artifact_specs[row["role"]]
        _need(row.get("path") == expected_path and row.get("sha256") == expected_sha
              and isinstance(row.get("bytes"), int) and row["bytes"] > 0,
              "PUBLISH_NATIVE_ARTIFACT_IDENTITY:" + row["role"])
    predecessor = result.get("predecessor_history_ref")
    predecessor_path = "evidence/build/history/manifest.json." + CONTROLLER["build_manifest_ref"]["sha256"] + ".json"
    _need(isinstance(predecessor, dict)
          and predecessor.get("path") == predecessor_path
          and predecessor.get("bytes") == CONTROLLER["build_manifest_ref"]["bytes"]
          and predecessor.get("sha256") == CONTROLLER["build_manifest_ref"]["sha256"],
          "CONTROLLER_PREDECESSOR_HISTORY_BINDING")
    _actual_ref(root, predecessor, 2 * 1024 * 1024)
    return {"terminal_ref": terminal_ref, "result_ref": result_ref, "target_ref": target_ref,
            "input_snapshots_ref": input_snapshot_ref}


def _check_source_contract(root: Path, refs: dict, controller: dict, runtime: dict) -> dict:
    contract_ref, contract_raw = _actual_ref(root, refs["source_contract_ref"], 4 * 1024 * 1024)
    candidate_ref, candidate_raw = _actual_ref(root, refs["source_transition_candidate_ref"], 2 * 1024 * 1024)
    review_ref, review_raw = _actual_ref(root, refs["source_transition_root_review_ref"], 2 * 1024 * 1024)
    strict_ref, strict_raw = _actual_ref(root, refs["strict_source_result_ref"], 2 * 1024 * 1024)
    freeze_ref, _ = _actual_ref(root, refs["successor_freeze_ref"], 32 * 1024 * 1024)
    build_ref, _ = _actual_ref(root, refs["successor_build_candidate_ref"], 2 * 1024 * 1024)
    contract = _json(contract_raw, "SOURCE_CONTRACT_JSON")
    candidate = _json(candidate_raw, "SOURCE_CANDIDATE_JSON")
    review = _json(review_raw, "SOURCE_REVIEW_JSON")
    strict = _json(strict_raw, "STRICT_SOURCE_RESULT_JSON")
    _need(contract.get("schema") == "runtime99-v8-controller-source-contract-v1"
          and contract.get("status") == "CUMULATIVE_25_PARENT99_SOURCE_SCOPE_STAGED_NOT_INSTALLED",
          "SOURCE_CONTRACT_SCHEMA_STATUS")
    contract_controller = {"source_freeze_ref": controller.get("source_freeze_ref"),
                           "build_manifest_ref": controller.get("build_manifest_ref")}
    contract_runtime = {
        "source_freeze_sha256": runtime["source_freeze_sha256"],
        "build_manifest_sha256": runtime["build_manifest_sha256"],
        "deployment_index_sha256": runtime["deployment_index_ref"]["sha256"],
        "worker_package_sha256": runtime["worker_package_sha256"],
        "telemetry_layer_sha256": runtime["telemetry_layer_sha256"],
        "function_prefix": runtime["function_prefix"],
    }
    _need(contract.get("controller_source_parent") == contract_controller,
          "SOURCE_CONTRACT_CONTROLLER_PARENT")
    _need(contract.get("immutable_controller_source_parent_snapshots") == CONTROLLER_SNAPSHOT,
          "SOURCE_CONTRACT_CONTROLLER_SNAPSHOT_BINDING")
    _need(contract.get("parent_runtime") == contract_runtime, "SOURCE_CONTRACT_RUNTIME_PARENT")
    _need(contract.get("v8_candidate_ref") == V8_CANDIDATE
          and contract.get("v8_root_review_ref") == V8_REVIEW,
          "SOURCE_CONTRACT_V8_REVIEW_BINDING")
    allowed = contract.get("allowed_source_paths")
    files = contract.get("files")
    _need(isinstance(allowed, list) and len(allowed) == 25 and len(set(allowed)) == 25
          and allowed == sorted(allowed), "SOURCE_CONTRACT_ALLOWLIST")
    _need(isinstance(files, list) and len(files) == 25
          and len({row.get("path") for row in files if isinstance(row, dict)}) == 25
          and {row.get("path") for row in files if isinstance(row, dict)} == set(allowed),
          "SOURCE_CONTRACT_FILE_ROWS")
    source_patch_paths = contract.get("source_patch_paths")
    source_patch_map = contract.get("source_patch_map")
    _need(isinstance(source_patch_paths, list)
          and source_patch_paths == sorted(set(source_patch_paths))
          and set(source_patch_paths) <= set(allowed)
          and isinstance(source_patch_map, dict)
          and set(source_patch_map) == set(source_patch_paths),
          "SOURCE_CONTRACT_PATCH_MAP")
    for row in files:
        rel = row["path"]
        after = row.get("after")
        _need(isinstance(after, dict) and set(after) == {"bytes", "mode", "sha256"},
              "SOURCE_CONTRACT_AFTER_SHAPE:" + str(rel))
        pure = PurePosixPath(rel)
        _need(not pure.is_absolute() and pure.as_posix() == rel and "\\" not in rel
              and all(part not in ("", ".", "..") for part in pure.parts),
              "SOURCE_CONTRACT_FILE_PATH:" + str(rel))
        path = root
        for part in pure.parts:
            path = path / part
            _need(not path.is_symlink(), "SOURCE_FILE_SYMLINK:" + rel)
        _need(path.is_file(), "SOURCE_FILE_MISSING:" + rel)
        st = path.stat()
        raw = path.read_bytes()
        _need(stat.S_ISREG(st.st_mode) and len(raw) == after["bytes"]
              and _sha(raw) == after["sha256"] and stat.S_IMODE(st.st_mode) == after["mode"],
              "SOURCE_FILE_AFTER_MISMATCH:" + rel)
    _need(contract.get("campaign_admission") is False
          and contract.get("deployment_authorized") is False
          and contract.get("native_requalification_claimed") is False,
          "SOURCE_CONTRACT_AUTHORITY_FLAGS")
    _need(candidate.get("schema") == "runtime99-controller-source-transition-candidate-v2"
          and candidate.get("status") == "RUNTIME99_CONTROLLER_SOURCE_TRANSITION_CANDIDATE_V2_NOT_ADMISSION"
          and candidate.get("source_contract_ref") == contract_ref
          and candidate.get("source_patch_paths") == source_patch_paths
          and candidate.get("source_patch_map") == source_patch_map
          and candidate.get("runtime_parent") == contract.get("parent_runtime")
          and candidate.get("controller_source_parent") == contract.get("controller_source_parent")
          and candidate.get("successor_freeze_ref") == freeze_ref
          and candidate.get("successor_build_ref") == build_ref,
          "SOURCE_CANDIDATE_CONTRACT_BINDING")
    _need(review.get("schema") == "native-readiness-epoch-source-review-v2"
          and review.get("status") == "ROOT_REVIEWED_NATIVE_READINESS_SOURCE_TRANSITION_V2"
          and review.get("candidate_ref") == candidate_ref
          and review.get("source_contract_ref") == contract_ref
          and review.get("runtime_parent") == contract.get("parent_runtime")
          and review.get("controller_source_parent") == contract.get("controller_source_parent")
          and review.get("successor_freeze_ref") == freeze_ref
          and review.get("successor_build_ref") == build_ref,
          "SOURCE_REVIEW_BINDING")
    binding = strict.get("binding")
    _need(strict.get("status") == "QUALIFIED_NATIVE_RUNTIME99_CONTROLLER_SOURCE_TRANSITION"
          and isinstance(binding, dict)
          and binding.get("status") == "RUNTIME99_CONTROLLER_SOURCE_TRANSITION_VERIFIED_NOT_ADMISSION"
          and binding.get("source_contract_ref") == contract_ref
          and binding.get("source_candidate_ref") == candidate_ref
          and binding.get("source_review_ref") == review_ref
          and binding.get("successor") == {
              "source_freeze_sha256": freeze_ref["sha256"],
              "build_manifest_sha256": build_ref["sha256"]}
          and binding.get("source_patch_paths") == source_patch_paths,
          "STRICT_SOURCE_RESULT_BINDING")
    _need(strict.get("campaign_admission") is False
          and strict.get("deployment_authorized") is False
          and strict.get("scientific_qualification_reuse") is False,
          "STRICT_SOURCE_AUTHORITY_FLAGS")
    return {"source_contract_ref": contract_ref, "source_candidate_ref": candidate_ref,
            "source_review_ref": review_ref, "strict_result_ref": strict_ref,
            "source_freeze_ref": freeze_ref, "source_build_candidate_ref": build_ref}


def validate_manifest(root: Path, manifest: dict) -> dict:
    """Validate all actual refs; return a read-only summary or fail closed."""
    _need(manifest.get("schema") == "runtime99-v8-controller-graph-issuer-input-manifest-v1",
          "MANIFEST_SCHEMA")
    _need(manifest.get("campaign_id") == CAMPAIGN_ID, "CAMPAIGN_ID")
    flags = manifest.get("authority", {})
    for key in ("writes_performed", "cloud_calls_performed", "query_invoked",
                "deployment_authorized", "campaign_admission", "metadata_publication_authorized"):
        _need(flags.get(key) is False, "AUTHORITY_FLAG:" + key)
    controller = manifest.get("controller_source_parent", {})
    runtime = manifest.get("active_runtime_parent", {})
    _need(controller == CONTROLLER, "CONTROLLER_SOURCE_PARENT_HISTORICAL_BINDING")
    snapshots = manifest.get("controller_source_parent_snapshot")
    _need(snapshots == CONTROLLER_SNAPSHOT, "CONTROLLER_SOURCE_PARENT_SNAPSHOT_BINDING")
    _fixed_ref(root, snapshots.get("source_freeze_ref"), CONTROLLER_SNAPSHOT["source_freeze_ref"], "controller-freeze-snapshot")
    _fixed_ref(root, snapshots.get("build_manifest_ref"), CONTROLLER_SNAPSHOT["build_manifest_ref"], "controller-build-snapshot")
    _need(runtime.get("source_freeze_sha256") == RUNTIME["freeze_sha256"]
          and runtime.get("build_manifest_sha256") == RUNTIME["build_sha256"]
          and runtime.get("worker_package_sha256") == RUNTIME["worker_sha256"]
          and runtime.get("telemetry_layer_sha256") == RUNTIME["layer_sha256"]
          and runtime.get("function_prefix") == RUNTIME["function_prefix"], "RUNTIME_PARENT_IDENTITY")
    _fixed_ref(root, runtime.get("deployment_index_ref"), RUNTIME["index"], "runtime-index")
    refs = manifest.get("refs")
    _need(isinstance(refs, dict), "REFS_MISSING")
    _need(set(FUTURE_REF_KEYS) <= set(refs), "FUTURE_REF_KEYS_MISSING")
    missing = [key for key in FUTURE_REF_KEYS if refs.get(key) is None]
    _need(not missing, "FUTURE_REFS_NOT_ISSUED:" + ",".join(missing))
    for key in FUTURE_REF_KEYS:
        _actual_ref(root, refs[key])
    check_exact_origins(refs)
    action_status_id = refs["metadata_publication_terminal_ref"]["path"].split("/")[2]
    _need(refs["metadata_publication_terminal_ref"]["path"] ==
          f"evidence/actions/{action_status_id}/terminal.json"
          and refs["metadata_publication_result_ref"]["path"] ==
          f"evidence/actions/{action_status_id}/runtime99-native-build-rekey-publication.json",
          "PUBLICATION_ACTION_REF_ORIGIN")
    # Validate the two already-reviewed V8 source-candidate refs as well.
    v8_candidate_raw = _fixed_ref(root, manifest.get("v8_source_candidate_ref"),
                                  V8_CANDIDATE, "v8-source-candidate")
    v8_review_raw = _fixed_ref(root, manifest.get("v8_source_review_ref"),
                               V8_REVIEW, "v8-source-review")
    v8_candidate = _json(v8_candidate_raw, "V8_CANDIDATE_JSON")
    v8_review = _json(v8_review_raw, "V8_REVIEW_JSON")
    _need(v8_candidate.get("schema") == "t7-w-output-role-operator-map-controller-source-candidate-v8"
          and v8_candidate.get("status") == "ISOLATED_Q_SOURCE_CANDIDATE_AWAITING_ROOT_REVIEW",
          "V8_CANDIDATE_NOT_STAGED")
    v8_review_deployment_provenance = _v8_review_deployment_provenance(v8_review)
    _need(v8_review.get("schema") == "root-v8-controller-source-review-v1"
          and v8_review.get("status") ==
              "FOURTEEN_CANDIDATE_ROWS_AND_BOTH_117_TEST_SUITES_VERIFIED_NOT_INSTALLED"
          and v8_review.get("manifest") == V8_CANDIDATE
          and v8_review.get("campaign_admission") is False
          and v8_review_deployment_provenance in {
              "ABSENT_NON_AUTHORIZING", "EXPLICIT_FALSE_NON_AUTHORIZING"},
          "V8_REVIEW_BINDING")
    # Publication contract values are explicit reviewed input fields, not
    # hardcoded guesses. Exact source/build and actual target bytes are replayed.
    controller = manifest["controller_source_parent"]
    source_binding = _check_source_contract(root, refs, controller, runtime)
    _check_publisher_chain(root, refs, manifest.get("metadata_publication_contract"))
    _need(manifest.get("graph_output_namespace") == GRAPH_OUTPUT_NAMESPACE,
          "GRAPH_OUTPUT_NAMESPACE")
    return {"status": "READ_ONLY_V8_GRAPH_INPUTS_VERIFIED_NOT_ISSUED",
            "campaign_id": CAMPAIGN_ID, "future_ref_count": len(FUTURE_REF_KEYS),
            "controller_parent": controller, "active_runtime_parent": runtime,
            "source_binding": source_binding,
            "v8_source_review_deployment_authorization": v8_review_deployment_provenance,
            "graph_output_namespace": manifest.get("graph_output_namespace"),
            "graph_writes_performed": False, "query_invoked": False,
            "deployment_authorized": False, "campaign_admission": False}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[3])
    parser.add_argument("--manifest", required=True)
    parser.add_argument("--manifest-sha256", required=True)
    args = parser.parse_args()
    root = args.root.resolve(strict=True)
    _need(len(args.manifest_sha256) == 64
          and all(c in "0123456789abcdef" for c in args.manifest_sha256), "MANIFEST_SHA_FORMAT")
    raw = _safe_manifest_bytes(root, args.manifest, args.manifest_sha256)
    result = validate_manifest(root, _json(raw, "MANIFEST_JSON"))
    print(json.dumps({"manifest_ref": {"path": args.manifest, "bytes": len(raw),
                                       "sha256": _sha(raw)}, **result}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
