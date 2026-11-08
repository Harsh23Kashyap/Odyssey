#!/usr/bin/env python3
"""Read-only, fail-closed preflight for the Runtime99 cohort-observer graph issuer.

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
import tarfile
from pathlib import Path, PurePosixPath

SCHEMA = "runtime99-cohort-observer-graph-issuer-input-manifest-v1"
CAMPAIGN_ID = "lambda-granular-v3-capture-r10"
CONTROLLER = {
    "source_freeze_ref": {"path": "evidence/source/freeze.json", "bytes": 15147700,
               "sha256": "75d130aaabf943daea8c538c73a16621614b09708033547e886d8322f39df8c5"},
    "build_manifest_ref": {"path": "evidence/build/manifest.json", "bytes": 12278,
              "sha256": "60f33b3f881838e0a48f7b49b16196ee9ad334c72b77cdc113451d7af16d0648"},
}
CONTROLLER_SNAPSHOT = {
    "source_freeze_ref": {"path": "Q/runtime99-cohort-observer-transition-v1/pretransition-snapshots-v1/evidence/source/freeze.json", "bytes": 15147700,
                          "sha256": "75d130aaabf943daea8c538c73a16621614b09708033547e886d8322f39df8c5"},
    "build_manifest_ref": {"path": "Q/runtime99-cohort-observer-transition-v1/pretransition-snapshots-v1/evidence/build/manifest.json", "bytes": 12278,
                            "sha256": "60f33b3f881838e0a48f7b49b16196ee9ad334c72b77cdc113451d7af16d0648"},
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
V8_BASE_CONTRACT = {"path": "Q/runtime99-v8-controller-transition-v1/source-contract/source-contract-v1.json",
                    "bytes": 25139, "sha256": "c19927bf5282b89f2421b85cec8ebca0bfea84108135234410a6137ecf73a59e"}
V8_ARCHIVE = {"path": "Q/runtime99-cohort-observer-transition-v1/parent-archive-rehydration-v1/runtime99-source-delta-v8-parent.tar.gz",
              "bytes": 105896037, "sha256": "f9b1a2614e57a2375648fdfceb603a872dceaa4d49162e4885d03da24aa235a0"}
V8_ARCHIVE_MEMBER = {"path": "runtime99-source-delta-v8-candidate.tar.gz",
                      "bytes": 105896037, "sha256": "f9b1a2614e57a2375648fdfceb603a872dceaa4d49162e4885d03da24aa235a0"}
V8_APPROVED_ARCHIVE_PATH = "Q/runtime99-source-delta-v1/package-v8-candidate/runtime99-source-delta-v8-candidate.tar.gz"
V8_REHYDRATION_RESULT = {"path": "Q/runtime99-cohort-observer-transition-v1/parent-archive-rehydration-v1/result.json",
                         "bytes": 839, "sha256": "acb421051db8bfd95ae8e8e03438e2066b6977a94ba4a32c3f85a03b73f67acf"}
V8_MANIFEST = {"path": "Q/runtime99-source-delta-v1/package-v8-candidate/manifest-v8-candidate.json",
               "bytes": 6060, "sha256": "fc5cc88e1b77b1779e4a16a2745fce6e2a348cae52c77fd36997c26aaf69c632"}
V8_LOCAL_AUDIT = {"path": "Q/runtime99-source-delta-v1/package-v8-candidate/local-audit-v8-candidate.json",
                 "bytes": 29618, "sha256": "75a10c47ce1a6a4f976514312cf5b7074c219c0855f9e9dd25159e8e8bc6f140"}
V8_DESCRIPTOR = {"path": "Q/runtime99-source-delta-v1/package-v8-candidate/descriptor-v8-candidate.json",
                 "bytes": 1109, "sha256": "5dd27d099f729c26cbc43d3308cf067281e4ecb22dd5bccb1d7926c2d0cab632"}
V8_INPUT_MANIFEST = {"path": "Q/runtime99-source-delta-v1/package-v8-inputs/root-reviewed-input-manifest-v1.json",
                     "bytes": 35976, "sha256": "f34a372233d6de19aa19e258e2b58bb7a9c0fe6f5e4d01c8f3a70875b40b58b9"}
V8_CLOSURE = {"path": "Q/runtime99-source-delta-v1/package-v8-preservation-candidate/remote-closure-v8-candidate.json",
              "bytes": 64984, "sha256": "416fb627863202a8e40e0427d0d8b999d14a3fd6179d70a80b34263098188b62"}
V8_PRESERVATION_REVIEW = {"path": "Q/runtime99-source-delta-v1/package-v8-preservation-candidate/root-s3-preservation-review-v8.json",
                          "bytes": 3940, "sha256": "80cecbd8d735ad82783359fa374574342c85773283bd261d2e00ed650dd3dfa4"}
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
    "controller-runtime99-bridge-candidate-v3"
)

# All references whose actual content is produced later are required inputs.
FUTURE_REF_KEYS = (
    "source_contract_ref", "source_transition_candidate_ref",
    "source_transition_root_review_ref", "strict_source_result_ref",
    "successor_freeze_ref", "successor_build_candidate_ref", "cap_bootstrap_candidate_ref",
    "parent_v8_archive_ref", "parent_v8_manifest_ref", "parent_v8_local_audit_ref",
    "parent_v8_descriptor_ref", "parent_v8_input_manifest_ref",
    "parent_v8_closure_ref", "parent_v8_root_review_ref",
    "t01_source_freeze_snapshot_ref", "t01_pretransition_snapshot_receipt_ref",
    "source_package_input_manifest_ref", "source_package_archive_ref",
    "source_package_manifest_ref", "source_package_descriptor_ref",
    "source_package_local_audit_ref", "source_package_root_review_ref",
    "source_closure_ref", "source_closure_root_review_ref",
    "metadata_publisher_input_manifest_ref", "metadata_publisher_source_ref",
    "metadata_publication_protocol_ref",
    "metadata_publisher_root_review_ref", "metadata_preflight_result_ref",
    "metadata_publication_terminal_ref", "metadata_publication_result_ref",
    "metadata_target_generation_ref", "metadata_target_readback_ref",
    "native_continuity_contract_ref", "native_continuity_verifier_ref",
    "native_continuity_result_ref",
)


class PreflightError(ValueError):
    pass


EXACT_ORIGINS = {
    "source_contract_ref": "Q/runtime99-cohort-observer-transition-v1/source-contract-candidate-v8/source-contract-candidate-v1.json",
    "source_transition_candidate_ref": "evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1/controller-runtime99-cohort-observer-v1/source-transition-candidate-v3.json",
    "source_transition_root_review_ref": "evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1/controller-runtime99-cohort-observer-v1/source-transition-root-review-v3.json",
    "strict_source_result_ref": "Q/runtime99-cohort-observer-transition-v1/strict-source-transition-result-v1.json",
    "successor_freeze_ref": "evidence/source/freeze.json",
    "successor_build_candidate_ref": "Q/runtime99-cohort-observer-transition-v1/postfreeze-build-candidate-v1.json",
    "cap_bootstrap_candidate_ref": "Q/runtime99-cohort-observer-transition-v1/cap-bootstrap-v1/candidate-v6.json",
    "parent_v8_archive_ref": "Q/runtime99-cohort-observer-transition-v1/parent-archive-rehydration-v1/runtime99-source-delta-v8-parent.tar.gz",
    "parent_v8_manifest_ref": "Q/runtime99-source-delta-v1/package-v8-candidate/manifest-v8-candidate.json",
    "parent_v8_local_audit_ref": "Q/runtime99-source-delta-v1/package-v8-candidate/local-audit-v8-candidate.json",
    "parent_v8_descriptor_ref": "Q/runtime99-source-delta-v1/package-v8-candidate/descriptor-v8-candidate.json",
    "parent_v8_input_manifest_ref": "Q/runtime99-source-delta-v1/package-v8-inputs/root-reviewed-input-manifest-v1.json",
    "parent_v8_closure_ref": "Q/runtime99-source-delta-v1/package-v8-preservation-candidate/remote-closure-v8-candidate.json",
    "parent_v8_root_review_ref": "Q/runtime99-source-delta-v1/package-v8-preservation-candidate/root-s3-preservation-review-v8.json",
    "t01_source_freeze_snapshot_ref": "Q/current-output-role-pretransition-source-bytes-v1/evidence/source/freeze.json",
    "t01_pretransition_snapshot_receipt_ref": "Q/current-output-role-pretransition-source-bytes-v1/receipt-v1.json",
    "source_package_input_manifest_ref": "Q/runtime99-cohort-observer-transition-v1/source-package-v1/package-input-manifest-v1.json",
    "source_package_archive_ref": "Q/runtime99-cohort-observer-transition-v1/source-package-v1/runtime99-source-delta-v9-candidate.tar.gz",
    "source_package_manifest_ref": "Q/runtime99-cohort-observer-transition-v1/source-package-v1/manifest-v9-candidate.json",
    "source_package_descriptor_ref": "Q/runtime99-cohort-observer-transition-v1/source-package-v1/descriptor-v9-candidate.json",
    "source_package_local_audit_ref": "Q/runtime99-cohort-observer-transition-v1/source-package-v1/local-audit-v9-candidate.json",
    "source_package_root_review_ref": "Q/runtime99-cohort-observer-transition-v1/source-package-v1/root-preservation-review-v1.json",
    "source_closure_ref": "Q/runtime99-cohort-observer-transition-v1/source-package-v1/remote-closure-v9-candidate.json",
    "source_closure_root_review_ref": "Q/runtime99-cohort-observer-transition-v1/source-package-v1/root-preservation-review-v1.json",
    "metadata_publisher_input_manifest_ref": "Q/runtime99-cohort-observer-transition-v1/metadata-publisher-v2/actual-input-refs-v1.json",
    "metadata_publisher_source_ref": "Q/runtime99-cohort-observer-transition-v1/metadata-publisher-v2/publish_runtime99_build_rekey_v8_candidate.py",
    "metadata_publication_protocol_ref": "Q/runtime99-cohort-observer-transition-v1/metadata-publisher-v1/publication-protocol-v2.json",
    "metadata_publisher_root_review_ref": "Q/runtime99-cohort-observer-transition-v1/metadata-publisher-v2/root-publication-review-v1.json",
    "metadata_preflight_result_ref": "Q/runtime99-cohort-observer-transition-v1/metadata-publisher-v2/actual-publication-preflight-result-v2.json",
    "metadata_publication_terminal_ref": "evidence/actions/9c16ef3071364fbeb57a8a7c9045dbf4/terminal.json",
    "metadata_publication_result_ref": "evidence/actions/9c16ef3071364fbeb57a8a7c9045dbf4/runtime99-native-build-rekey-publication.json",
    "metadata_target_generation_ref": "evidence/build/manifest.json",
    "metadata_target_readback_ref": "evidence/build/manifest.json",
    "native_continuity_contract_ref": "evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1/runtime99-continuity-v1/contract.json",
    "native_continuity_verifier_ref": "evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1/candidate-v2/python/runtime99_readiness_continuity.py",
    "native_continuity_result_ref": "evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1/runtime99-continuity-v1/validation-result-v2.json",
}

TEST_REF_ORIGIN_PREFIX = "Q/runtime99-cohort-observer-transition-v1/source-contract-candidate-v8/"
REVIEWED_TEST_ORIGIN_PREFIXES = (
    "Q/run-until-qualification-backend-candidate-v4/production-tests/",
    "evidence/qualification/platform-current-cohort-scope-v1/candidate/tests/",
)
CAMPAIGN_SOURCE_ORIGIN = "Q/run-until-qualification-backend-candidate-v4/python/campaign.py"
CAMPAIGN_REVIEW_ORIGIN = "Q/run-until-qualification-backend-candidate-v4/root-review-v1/review.json"
PLATFORM_LOGS_SOURCE_ORIGIN = "evidence/qualification/platform-current-cohort-scope-v1/candidate/python/platform_logs.py"
PLATFORM_LOGS_REVIEW_ORIGIN = "evidence/qualification/platform-current-cohort-scope-v1/root-review-v1/review.json"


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


def _contract_ref(root: Path, supplied: dict, maximum: int) -> tuple[dict, bytes]:
    _need(isinstance(supplied, dict) and set(supplied) in
          ({"path", "bytes", "sha256"}, {"path", "bytes", "sha256", "mode"}), "CONTRACT_REF_SHAPE")
    identity = {field: supplied[field] for field in ("path", "bytes", "sha256")}
    actual, raw = _actual_ref(root, identity, maximum)
    if "mode" in supplied:
        _need(type(supplied["mode"]) is int and supplied["mode"] ==
              stat.S_IMODE((root / identity["path"]).stat().st_mode), "CONTRACT_REF_MODE")
    return actual, raw


def _fixed_ref(root: Path, supplied: dict, expected: dict, label: str,
               maximum: int = 32 * 1024 * 1024) -> bytes:
    _need(supplied == expected, "FIXED_REF_CHANGED:" + label)
    _actual_ref(root, supplied, maximum)
    return (root / supplied["path"]).read_bytes()


def _json(raw: bytes, code: str) -> dict:
    try:
        value = json.loads(raw)
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise PreflightError(code) from exc
    _need(isinstance(value, dict), code)
    return value


def _validate_component_review(candidate_key: str, source_ref: dict,
                               review: dict) -> None:
    """Validate the two reviewed source components using their actual wire shapes."""
    if candidate_key == "campaign_candidate_ref":
        candidate_binding = review.get("candidate_ref")
        _need(isinstance(candidate_binding, dict)
              and candidate_binding == source_ref,
              "COMPONENT_REVIEW_CANDIDATE_REF:campaign")
        _need(review.get("status") ==
              "SOURCE_REVIEWED_FOR_MERGED_OFFLINE_QUALIFICATION_NOT_ADMISSION"
              and review.get("installation") is False
              and review.get("gate_written") is False
              and review.get("deployment_or_dispatch_authorized") is False,
              "COMPONENT_REVIEW_STATE:campaign")
        return
    candidate_binding = review.get("candidate_sha256")
    _need(candidate_binding == source_ref["sha256"],
          "COMPONENT_REVIEW_CANDIDATE_SHA:platform_logs")
    _need(review.get("status") ==
          "ISOLATED_SCOPE_CANDIDATE_REVIEWED_FOR_INTEGRATION_NOT_ADMISSION"
          and review.get("installation") is False
          and review.get("cloud_or_worker_calls") is False
          and review.get("gate_written") is False
          and all(key not in review or review[key] is False
                  for key in ("campaign_admission", "deployment_authorized",
                              "dispatch_authorized")),
          "COMPONENT_REVIEW_STATE:platform_logs")


def _validate_publication_transition(wrapper: object, strict_binding: object,
                                     freeze_ref: dict, build_ref: dict) -> None:
    """Join the publication result's actual source-transition wrapper to strict proof."""
    _need(isinstance(wrapper, dict)
          and wrapper.get("status") == "QUALIFIED_NATIVE_RUNTIME99_CONTROLLER_SOURCE_TRANSITION"
          and wrapper.get("campaign_admission") is False
          and wrapper.get("deployment_authorized") is False
          and wrapper.get("scientific_qualification_reuse") is False
          and wrapper.get("binding") == strict_binding,
          "PUBLISH_FREEZE_BUILD_BINDING")
    successor = strict_binding.get("successor") if isinstance(strict_binding, dict) else None
    _need(successor == {"source_freeze_sha256": freeze_ref["sha256"],
                        "build_manifest_sha256": build_ref["sha256"]},
          "PUBLISH_FREEZE_BUILD_BINDING")


def _validate_publication_predecessor(result: dict, v8_closure_ref: dict,
                                      v8_closure: dict) -> None:
    """The build rekey consumes the already-preserved V8 package closure.

    The V9 package closure is a separate graph input produced from the new
    source archive; using it as the publisher predecessor would create a
    future-closure dependency in the publication chain.
    """
    _need(v8_closure_ref == V8_CLOSURE
          and v8_closure.get("schema") == "runtime99-source-package-v8-remote-closure-candidate-v1"
          and v8_closure.get("status") == "V8_SOURCE_PACKAGE_AND_SIX_OBJECTS_FULL_GET_VERIFIED_NOT_FULL_QUALIFICATION"
          and v8_closure.get("source_freeze_sha256") == CONTROLLER["source_freeze_ref"]["sha256"]
          and v8_closure.get("build_manifest_sha256") == CONTROLLER["build_manifest_ref"]["sha256"]
          and result.get("predecessor_closure_ref") == v8_closure_ref,
          "PUBLISH_V8_PREDECESSOR_CLOSURE_BINDING")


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
    contract = contract if contract is not None else refs.get("metadata_publication_contract")
    _need(isinstance(contract, dict), "PUBLISH_CONTRACT_MISSING")
    protocol_ref, protocol_raw = _actual_ref(root, refs["metadata_publication_protocol_ref"], 64 * 1024)
    protocol = _json(protocol_raw, "PUBLICATION_PROTOCOL_JSON")
    _need(protocol.get("schema") == "runtime99-cohort-observer-publication-protocol-v2"
          and protocol.get("schema_version") == 2
          and protocol.get("status") == "WIRE_INTERFACE_DEFINED_NO_PUBLICATION"
          and protocol.get("campaign_id") == CAMPAIGN_ID
          and protocol.get("publication_performed") is False
          and protocol.get("native_recompile_authorized") is False
          and protocol.get("query_invocation_authorized") is False
          and protocol.get("source_or_gate_mutation") is False,
          "PUBLISH_PROTOCOL_STATE")
    expected_protocol = {
        "input_schema": protocol.get("input_manifest_schema"),
        "input_status": protocol.get("input_manifest_status"),
        "review_schema": protocol.get("root_review_schema"),
        "review_status": protocol.get("root_review_status"),
        "preflight_status": protocol.get("preflight_status"),
        "operation": protocol.get("publication_operation"),
        "result_status": protocol.get("publication_result_status"),
        "protocol_ref": protocol_ref,
    }
    _need(contract == expected_protocol, "PUBLISH_CONTRACT_PROTOCOL")
    terminal_ref, terminal_raw = _actual_ref(root, refs["metadata_publication_terminal_ref"], 2 * 1024 * 1024)
    result_ref, result_raw = _actual_ref(root, refs["metadata_publication_result_ref"], 4 * 1024 * 1024)
    target_ref, target_raw = _actual_ref(root, refs["metadata_target_generation_ref"], 2 * 1024 * 1024)
    terminal = _json(terminal_raw, "PUBLISH_TERMINAL_JSON")
    result = _json(result_raw, "PUBLISH_RESULT_JSON")
    target = _json(target_raw, "PUBLISH_TARGET_JSON")
    target_output = output_by_path.get(target_ref["path"])
    _need(isinstance(target_output, dict)
          and target_output.get("bytes") == target_ref["bytes"]
          and target_output.get("sha256") == target_ref["sha256"],
          "PUBLISH_TERMINAL_BUILD_OUTPUT_BINDING")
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
    _need(publisher_input.get("schema") == contract.get("input_schema")
          and publisher_input.get("status") == contract.get("input_status")
          and publisher_input.get("reviewed_by") == "root",
          "PUBLISH_INPUT_MANIFEST_STATE")
    _need(publisher_review.get("schema") == contract.get("review_schema")
          and publisher_review.get("status") == contract.get("review_status")
          and publisher_review.get("reviewed_by") == "root"
          and publisher_review.get("input_manifest_ref") == publisher_input_ref
          and publisher_review.get("publisher_ref") == publisher_source_ref
          and publisher_review.get("actual_preflight_ref") == preflight_ref,
          "PUBLISH_ROOT_REVIEW_BINDING")
    _need(preflight.get("status") == contract.get("preflight_status")
          and preflight.get("input_manifest_ref") == publisher_input_ref
          and preflight.get("publisher_ref") == publisher_source_ref
          and preflight.get("source_contract_ref") == refs["source_contract_ref"]
          and preflight.get("source_candidate_ref") == refs["source_transition_candidate_ref"]
          and preflight.get("source_transition_review_ref") == refs["source_transition_root_review_ref"]
          and preflight.get("strict_source_result_ref") == refs["strict_source_result_ref"]
          and preflight.get("source_freeze_ref") == refs["successor_freeze_ref"]
          and preflight.get("build_candidate_ref") == refs["successor_build_candidate_ref"]
          and preflight.get("predecessor_closure_ref") == refs["parent_v8_closure_ref"]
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
          and publisher_review.get("predecessor_closure_ref") == refs["parent_v8_closure_ref"],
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
    output_rows = terminal.get("outputs")
    _need(isinstance(output_rows, list), "PUBLISH_TERMINAL_OUTPUTS")
    output_by_path = {row.get("path"): row for row in output_rows if isinstance(row, dict)}
    _need(len(output_by_path) == len(output_rows)
          and output_by_path.get(result_ref["path"], {}).get("bytes") == result_ref["bytes"]
          and output_by_path.get(result_ref["path"], {}).get("sha256") == result_ref["sha256"],
          "PUBLISH_TERMINAL_RESULT_OUTPUT_BINDING")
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
        "successor_build_candidate_ref", "parent_v8_closure_ref",
    )]
    input_snapshot_ref = _check_recorded_action_inputs(root, action_id, action_inputs)
    # run_action's result must identify the same successful action. It may be
    # an outer result or the publisher's inner publication JSON, as declared
    # by the root-reviewed contract.
    _need(result.get("status") == contract.get("result_status"), "PUBLISH_RESULT_STATUS")
    _need(terminal.get("operation") == contract.get("operation"), "PUBLISH_OPERATION")
    _need(result.get("action_id", terminal["action_id"]) == terminal["action_id"],
          "PUBLISH_ACTION_BINDING")
    _need(result.get("input_manifest_ref") == publisher_input_ref
          and result.get("publisher_ref") == publisher_source_ref,
          "PUBLISH_RESULT_INPUT_AND_SOURCE_BINDING")
    build_ref, _ = _actual_ref(root, refs["successor_build_candidate_ref"], 2 * 1024 * 1024)
    freeze_ref, _ = _actual_ref(root, refs["successor_freeze_ref"], 32 * 1024 * 1024)
    parent_ref, parent_raw = _actual_ref(root, NATIVE_PARENT_BUILD, 2 * 1024 * 1024)
    native_parent = _json(parent_raw, "NATIVE_PARENT_BUILD_JSON")
    build_candidate = _json((root / build_ref["path"]).read_bytes(), "SUCCESSOR_BUILD_JSON")
    _need(result.get("successor_build_ref") == build_ref, "PUBLISH_BUILD_REF_BINDING")
    source_transition = result.get("source_transition")
    strict_ref, strict_raw = _actual_ref(root, refs["strict_source_result_ref"], 2 * 1024 * 1024)
    strict_source = _json(strict_raw, "PUBLISH_STRICT_SOURCE_RESULT_JSON")
    binding = strict_source.get("binding")
    _need(isinstance(binding, dict), "PUBLISH_STRICT_BINDING_SHAPE")
    _validate_publication_transition(source_transition, binding, freeze_ref, build_ref)
    _need(result.get("source_candidate_ref") == refs["source_transition_candidate_ref"],
          "PUBLISH_SOURCE_CANDIDATE_BINDING")
    _need(result.get("source_contract_ref") == refs["source_contract_ref"],
          "PUBLISH_SOURCE_CONTRACT_BINDING")
    _need(result.get("source_transition_review_ref") ==
          refs["source_transition_root_review_ref"], "PUBLISH_SOURCE_REVIEW_BINDING")
    v8_closure_ref = V8_CLOSURE
    v8_closure_raw = _fixed_ref(
        root, refs["parent_v8_closure_ref"], V8_CLOSURE,
        "publication-v8-predecessor-closure", 2 * 1024 * 1024)
    v8_closure = _json(v8_closure_raw, "PUBLISH_V8_PREDECESSOR_JSON")
    _validate_publication_predecessor(result, v8_closure_ref, v8_closure)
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
    _need(result.get("superseded_canonical_predecessor_ref") == controller["build_manifest_ref"],
          "PUBLISH_CANONICAL_PREDECESSOR_BINDING")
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
        actual_artifact, _ = _actual_ref(
            root, {"path": expected_path, "bytes": row["bytes"], "sha256": expected_sha},
            256 * 1024 * 1024)
        _need(actual_artifact["bytes"] == row["bytes"],
              "PUBLISH_NATIVE_ARTIFACT_BYTES:" + row["role"])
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
    """Join the reviewed cumulative source contract to its actual bytes.

    The parent native generation remains 99/2731.  The controller preimage is
    independently bound to 75d/60f snapshots and is not confused with that
    native parent.  Candidate/test bytes must be present under the staged tree.
    """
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
    _need(contract.get("schema") == "runtime99-cohort-observer-source-contract-candidate-v1"
          and contract.get("status") == "COHORT_OBSERVER_SOURCE_CONTRACT_CANDIDATE_NOT_INSTALLED",
          "SOURCE_CONTRACT_SCHEMA_STATUS")
    _need(contract_ref["path"] == EXACT_ORIGINS["source_contract_ref"],
          "SOURCE_CONTRACT_REF_ORIGIN")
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
    _need(contract.get("parent_runtime") == contract_runtime
          and contract.get("active_runtime_index_ref") == runtime["deployment_index_ref"],
          "SOURCE_CONTRACT_RUNTIME_PARENT")
    for key, exact in (("base_source_contract_ref", V8_BASE_CONTRACT),
                       ("v8_candidate_ref", V8_CANDIDATE), ("v8_root_review_ref", V8_REVIEW)):
        supplied = contract.get(key)
        _need(isinstance(supplied, dict) and set(supplied) in
              ({"path", "bytes", "sha256"}, {"path", "bytes", "sha256", "mode"}),
              "SOURCE_CONTRACT_V8_LINEAGE_REF_SHAPE:" + key)
        content_ref = {field: supplied[field] for field in ("path", "bytes", "sha256")}
        _fixed_ref(root, content_ref, exact, "contract-" + key, 32 * 1024 * 1024)
        if "mode" in supplied:
            _need(type(supplied["mode"]) is int and supplied["mode"] ==
                  stat.S_IMODE((root / exact["path"]).stat().st_mode),
                  "SOURCE_CONTRACT_V8_LINEAGE_MODE:" + key)

    # The two component candidates and their reviews are exact refs carried by
    # the source contract.  Reviews must bind the source bytes and remain
    # non-installing/non-admitting; their hashes are checked from disk.
    component_refs: dict[str, dict] = {}
    for candidate_key, review_key in (("campaign_candidate_ref", "campaign_candidate_review_ref"),
                                      ("platform_logs_candidate_ref", "platform_logs_candidate_review_ref")):
        source_ref, source_raw = _contract_ref(root, contract.get(candidate_key), 2 * 1024 * 1024)
        component_review_ref, component_review_raw = _contract_ref(root, contract.get(review_key), 512 * 1024)
        component_review = _json(component_review_raw, "COMPONENT_REVIEW_JSON:" + review_key)
        expected_source_path, expected_review_path = (
            (CAMPAIGN_SOURCE_ORIGIN, CAMPAIGN_REVIEW_ORIGIN)
            if candidate_key == "campaign_candidate_ref"
            else (PLATFORM_LOGS_SOURCE_ORIGIN, PLATFORM_LOGS_REVIEW_ORIGIN))
        _need(source_ref["path"] == expected_source_path
              and component_review_ref["path"] == expected_review_path,
              "COMPONENT_REF_ORIGIN:" + candidate_key)
        _validate_component_review(candidate_key, source_ref, component_review)
        component_refs[candidate_key] = source_ref
        component_refs[review_key] = component_review_ref
        del source_raw

    regression_refs = contract.get("reviewed_regression_test_refs")
    _need(isinstance(regression_refs, list) and regression_refs
          and all(isinstance(row, dict) for row in regression_refs)
          and len({row.get("path") for row in regression_refs}) == len(regression_refs),
          "SOURCE_CONTRACT_REGRESSION_REFS")
    stage_root = root / PurePosixPath(contract_ref["path"]).parent / "staged"
    regression_identities = []
    for row in regression_refs:
        actual, _ = _actual_ref(root, row, 2 * 1024 * 1024)
        _need(row["path"].endswith(".py") and any(segment in "/" + row["path"] for segment in ("/tests/", "/production-tests/")), "REGRESSION_REF_OUTSIDE_TESTS")
        staged_prefix = stage_root.as_posix() + "/"
        if row["path"].startswith(staged_prefix):
            rel_path = row["path"][len(staged_prefix):]
            matching = [item for item in contract.get("files", []) if item.get("path") == rel_path]
            _need(len(matching) == 1
                  and matching[0].get("after", {}).get("bytes") == actual["bytes"]
                  and matching[0].get("after", {}).get("sha256") == actual["sha256"],
                  "REGRESSION_REF_NOT_CONTRACT_AFTER")
        else:
            _need(any(row["path"].startswith(prefix) for prefix in REVIEWED_TEST_ORIGIN_PREFIXES),
                  "REGRESSION_REF_ORIGIN")
        regression_identities.append(actual)

    allowed = contract.get("allowed_source_paths")
    files = contract.get("files")
    _need(isinstance(allowed, list) and len(allowed) == 29 and len(set(allowed)) == 29
          and allowed == sorted(allowed), "SOURCE_CONTRACT_ALLOWLIST")
    _need(isinstance(files, list) and len(files) == len(allowed)
          and len({row.get("path") for row in files if isinstance(row, dict)}) == len(allowed)
          and {row.get("path") for row in files if isinstance(row, dict)} == set(allowed),
          "SOURCE_CONTRACT_FILE_ROWS")
    source_patch_paths = contract.get("source_patch_paths")
    source_patch_map = contract.get("source_patch_map")
    _need(isinstance(source_patch_paths, list)
          and source_patch_paths == sorted(set(source_patch_paths))
          and set(source_patch_paths) <= set(allowed)
          and isinstance(source_patch_map, dict)
          and set(source_patch_map) == set(source_patch_paths), "SOURCE_CONTRACT_PATCH_MAP")
    for row in files:
        rel = row["path"]
        after = row.get("after")
        _need(isinstance(after, dict) and set(after) == {"bytes", "mode", "sha256"},
              "SOURCE_CONTRACT_AFTER_SHAPE:" + str(rel))
        pure = PurePosixPath(rel)
        _need(not pure.is_absolute() and pure.as_posix() == rel and "\\" not in rel
              and all(part not in ("", ".", "..") for part in pure.parts),
              "SOURCE_CONTRACT_FILE_PATH:" + str(rel))
        path = stage_root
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
          and contract.get("dispatch_authorized") is False
          and contract.get("native_requalification_claimed") is False
          and contract.get("canonical_changed") is False
          and contract.get("cloud_calls_performed") is False,
          "SOURCE_CONTRACT_AUTHORITY_FLAGS")
    _need(candidate.get("schema") == "runtime99-controller-source-transition-candidate-v3"
          and candidate.get("status") == "RUNTIME99_CONTROLLER_SOURCE_TRANSITION_CANDIDATE_V3_NOT_ADMISSION"
          and candidate.get("source_contract_ref") == contract_ref
          and candidate.get("source_patch_paths") == source_patch_paths
          and candidate.get("source_patch_map") == source_patch_map
          and candidate.get("runtime_parent") == contract.get("parent_runtime")
          and candidate.get("controller_source_parent") == contract.get("controller_source_parent")
          and candidate.get("successor_freeze_ref") == freeze_ref
          and candidate.get("successor_build_ref") == build_ref,
          "SOURCE_CANDIDATE_CONTRACT_BINDING")
    _need(review.get("schema") == "native-readiness-epoch-source-review-v3"
          and review.get("status") == "ROOT_REVIEWED_NATIVE_READINESS_SOURCE_TRANSITION_V3"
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
            "source_freeze_ref": freeze_ref, "source_build_candidate_ref": build_ref,
            "component_refs": component_refs, "reviewed_regression_test_refs": regression_identities}


def _contains_ref(value: object, expected: dict) -> bool:
    if value == expected:
        return True
    if isinstance(value, dict):
        return any(_contains_ref(item, expected) for item in value.values())
    if isinstance(value, list):
        return any(_contains_ref(item, expected) for item in value)
    return False


def _verify_archive_members(archive_path: Path, audit: dict, remote_audit: list) -> dict:
    """Stream the exact gzip TAR and compare every file to local and GET audits."""
    members = audit.get("members")
    remote_members = remote_audit
    _need(isinstance(members, list) and members
          and isinstance(remote_members, list)
          and len(members) == len(remote_members), "ARCHIVE_MEMBER_AUDIT_SHAPE")
    _need(members == remote_members, "ARCHIVE_LOCAL_REMOTE_MEMBER_AUDIT_MISMATCH")
    expected = {}
    for row in members:
        _need(isinstance(row, dict) and row.get("verified") is True
              and isinstance(row.get("archive_member"), str)
              and type(row.get("bytes")) is int and row["bytes"] >= 0
              and isinstance(row.get("sha256"), str) and len(row["sha256"]) == 64
              and type(row.get("mode")) is int, "ARCHIVE_MEMBER_ROW")
        name = row["archive_member"]
        pure = PurePosixPath(name)
        _need(not pure.is_absolute() and pure.as_posix() == name and "\\" not in name
              and all(part not in ("", ".", "..") for part in pure.parts)
              and name not in expected, "ARCHIVE_MEMBER_NAME")
        expected[name] = row
    seen: set[str] = set()
    total = 0
    try:
        with tarfile.open(archive_path, mode="r:gz") as archive:
            for member in archive:
                name = member.name
                _need(member.isfile(), "ARCHIVE_NONREGULAR_MEMBER:" + name)
                _need(name in expected and name not in seen,
                      "ARCHIVE_UNEXPECTED_OR_DUPLICATE_MEMBER:" + name)
                stream = archive.extractfile(member)
                _need(stream is not None, "ARCHIVE_MEMBER_READ:" + name)
                digest = hashlib.sha256()
                size = 0
                with stream:
                    while True:
                        chunk = stream.read(1024 * 1024)
                        if not chunk:
                            break
                        size += len(chunk)
                        digest.update(chunk)
                row = expected[name]
                _need(size == row["bytes"] and digest.hexdigest() == row["sha256"]
                      and stat.S_IMODE(member.mode) == row["mode"],
                      "ARCHIVE_MEMBER_CONTENT_MISMATCH:" + name)
                seen.add(name)
                total += size
    except (OSError, tarfile.TarError, EOFError) as exc:
        raise PreflightError("ARCHIVE_STREAM_INVALID") from exc
    _need(seen == set(expected), "ARCHIVE_MEMBER_SET_MISMATCH")
    return {"member_count": len(seen), "raw_bytes": total,
            "archive_member_names_sha256": _sha("\n".join(sorted(seen)).encode())}


T01_PRETRANSITION_REFS = {
    "t01_source_freeze_snapshot_ref": {
        "path": "Q/current-output-role-pretransition-source-bytes-v1/evidence/source/freeze.json",
        "bytes": 15145652,
        "sha256": "c0c072092a217efc6bf4edbcf8cbc90fcc6d0f4d18358edf190321114ae66e4c",
    },
    "t01_pretransition_snapshot_receipt_ref": {
        "path": "Q/current-output-role-pretransition-source-bytes-v1/receipt-v1.json",
        "bytes": 1502,
        "sha256": "f2cd45994d73bf7cb0e5c98b2a7aedebeb71091e725bbf18a2e99b5a46aebe3b",
    },
}
T01_PRETRANSITION_ARCHIVE_MEMBERS = {
    "t01_source_freeze_snapshot_ref": "proofs/t01-pretransition/source-freeze.json",
    "t01_pretransition_snapshot_receipt_ref": "proofs/t01-pretransition/receipt.json",
}


def _verify_t01_pretransition_package_refs(root: Path, refs: dict,
                                           package_input: dict,
                                           member_by_name: dict) -> dict:
    supplied_refs = package_input.get("refs")
    if supplied_refs is None:
        supplied_refs = package_input
    _need(isinstance(supplied_refs, dict), "T01_INPUT_REFS")
    result = {}
    for key, expected in T01_PRETRANSITION_REFS.items():
        _fixed_ref(root, refs.get(key), expected, key, 32 * 1024 * 1024)
        _need(supplied_refs.get(key) == expected, "T01_PACKAGE_INPUT_REF:" + key)
        member = member_by_name.get(T01_PRETRANSITION_ARCHIVE_MEMBERS[key])
        _need(isinstance(member, dict)
              and member.get("bytes") == expected["bytes"]
              and member.get("sha256") == expected["sha256"]
              and member.get("verified") is True,
              "T01_PACKAGE_ARCHIVE_MEMBER:" + key)
        result[key] = expected
    return result


def _check_source_package(root: Path, refs: dict, contract: dict) -> dict:
    """Validate V9 full-GET closure and exact nested V8 full-GET predecessor."""
    v8_archive_ref = V8_ARCHIVE
    _fixed_ref(root, refs["parent_v8_archive_ref"], V8_ARCHIVE,
               "v8-parent-archive", 128 * 1024 * 1024)
    v8_manifest_ref = V8_MANIFEST
    v8_manifest_raw = _fixed_ref(root, refs["parent_v8_manifest_ref"], V8_MANIFEST,
                                 "v8-parent-manifest")
    v8_audit_ref = V8_LOCAL_AUDIT
    v8_audit_raw = _fixed_ref(root, refs["parent_v8_local_audit_ref"], V8_LOCAL_AUDIT,
                              "v8-parent-audit")
    v8_descriptor_ref = V8_DESCRIPTOR
    v8_descriptor_raw = _fixed_ref(root, refs["parent_v8_descriptor_ref"], V8_DESCRIPTOR,
                                   "v8-parent-descriptor")
    v8_input_ref = V8_INPUT_MANIFEST
    v8_input_raw = _fixed_ref(root, refs["parent_v8_input_manifest_ref"], V8_INPUT_MANIFEST,
                              "v8-parent-input")
    v8_closure_ref = V8_CLOSURE
    v8_closure_raw = _fixed_ref(root, refs["parent_v8_closure_ref"], V8_CLOSURE,
                                "v8-parent-closure")
    v8_review_ref = V8_PRESERVATION_REVIEW
    v8_review_raw = _fixed_ref(root, refs["parent_v8_root_review_ref"],
                               V8_PRESERVATION_REVIEW, "v8-parent-review")
    v8_manifest = _json(v8_manifest_raw, "V8_PARENT_MANIFEST_JSON")
    v8_audit = _json(v8_audit_raw, "V8_PARENT_AUDIT_JSON")
    v8_descriptor = _json(v8_descriptor_raw, "V8_PARENT_DESCRIPTOR_JSON")
    v8_input = _json(v8_input_raw, "V8_PARENT_INPUT_JSON")
    v8_closure = _json(v8_closure_raw, "V8_PARENT_CLOSURE_JSON")
    v8_review = _json(v8_review_raw, "V8_PARENT_REVIEW_JSON")
    _need(v8_manifest.get("schema") == "runtime99-source-delta-v8-manifest-v1"
          and v8_manifest.get("status") == "LOCAL_ONLY_UNPUBLISHED_CANDIDATE_NOT_ADMISSION"
          and v8_manifest.get("archive") == V8_ARCHIVE_MEMBER,
          "V8_PREDECESSOR_MANIFEST")
    _need(v8_audit.get("archive") == V8_ARCHIVE_MEMBER
          and v8_audit.get("member_count") == v8_manifest.get("member_count")
          and v8_audit.get("raw_bytes") == v8_manifest.get("raw_bytes")
          and v8_descriptor.get("archive") == V8_ARCHIVE_MEMBER,
          "V8_PREDECESSOR_AUDIT_DESCRIPTOR")
    _need(v8_input.get("schema") == "runtime99-source-delta-v8-input-manifest-v1"
          and v8_input.get("status") == "ROOT_REVIEWED_SOURCE_PACKAGE_INPUTS_V8_NOT_ADMISSION",
          "V8_PREDECESSOR_INPUT_STATE")
    _need(v8_closure.get("schema") == "runtime99-source-package-v8-remote-closure-candidate-v1"
          and v8_closure.get("status") == "V8_SOURCE_PACKAGE_AND_SIX_OBJECTS_FULL_GET_VERIFIED_NOT_FULL_QUALIFICATION"
          and v8_closure.get("source_archive", {}).get("sha256") == v8_archive_ref["sha256"]
          and v8_closure.get("source_archive", {}).get("full_get_sha256_verified") is True
          and v8_closure.get("source_manifest_ref") == v8_manifest_ref
          and v8_closure.get("source_local_audit_ref") == v8_audit_ref
          and v8_closure.get("source_descriptor_ref") == v8_descriptor_ref
          and v8_closure.get("input_manifest_ref") == v8_input_ref
          and v8_closure.get("source_freeze_sha256") == CONTROLLER["source_freeze_ref"]["sha256"]
          and v8_closure.get("build_manifest_sha256") == CONTROLLER["build_manifest_ref"]["sha256"]
          and v8_closure.get("root_preservation_review_ref") == v8_review_ref,
          "V8_PREDECESSOR_CLOSURE_BINDING")
    _need(v8_review.get("schema") == "runtime99-source-package-v8-s3-preservation-review-v1"
          and v8_review.get("status") == "ROOT_APPROVED_RUNTIME99_V8_SOURCE_PACKAGE_S3_PRESERVATION_ONLY"
          and v8_review.get("campaign_admission") is False
          and v8_review.get("deployment_authorized") is False
          and v8_review.get("dispatch_authorized") is False
          and v8_review.get("query_invoked") is False
          and v8_review.get("reserve_access") is False,
          "V8_PREDECESSOR_REVIEW_AUTHORITY")
    v8_approved = v8_review.get("approved_object_refs")
    v8_uploader = v8_review.get("uploader_ref")
    v8_required_paths = {V8_APPROVED_ARCHIVE_PATH, v8_manifest_ref["path"], v8_audit_ref["path"],
                         v8_descriptor_ref["path"]}
    _need(isinstance(v8_approved, list) and len(v8_approved) == 5
          and isinstance(v8_uploader, dict)
          and {row.get("path") for row in v8_approved if isinstance(row, dict)} ==
              v8_required_paths | {v8_uploader.get("path")},
          "V8_PREDECESSOR_REVIEW_OBJECT_SET")
    v8_archive_approved = [row for row in v8_approved
                           if isinstance(row, dict) and row.get("path") == V8_APPROVED_ARCHIVE_PATH]
    _need(len(v8_archive_approved) == 1
          and v8_archive_approved[0] == {
              "path": V8_APPROVED_ARCHIVE_PATH,
              "bytes": V8_ARCHIVE_MEMBER["bytes"],
              "sha256": V8_ARCHIVE_MEMBER["sha256"],
              "object_name": "runtime99-source-delta-v8-candidate.tar.gz"},
          "V8_PREDECESSOR_ARCHIVE_APPROVED_IDENTITY")
    rehydration_raw = _fixed_ref(root, V8_REHYDRATION_RESULT, V8_REHYDRATION_RESULT,
                                 "v8-parent-archive-rehydration-receipt", 64 * 1024)
    rehydration = _json(rehydration_raw, "V8_REHYDRATION_RECEIPT_JSON")
    _need(rehydration.get("status") == "EXACT_PARENT_SOURCE_ARCHIVE_REHYDRATED_FULL_GET_VERIFIED"
          and rehydration.get("path") == v8_archive_ref["path"]
          and rehydration.get("bytes") == v8_archive_ref["bytes"]
          and rehydration.get("sha256") == v8_archive_ref["sha256"]
          and rehydration.get("get_requests") == 1
          and isinstance(rehydration.get("get_request_id"), str)
          and rehydration.get("lambda_calls") == 0
          and rehydration.get("source_or_gate_mutation") is False
          and rehydration.get("reserve_access") is False,
          "V8_REHYDRATION_RECEIPT_BINDING")
    for row in v8_approved:
        if row["path"] == V8_APPROVED_ARCHIVE_PATH:
            continue
        _actual_ref(root, {key: row.get(key) for key in ("path", "bytes", "sha256")},
                    2 * 1024 * 1024)

    package_input_ref, input_raw = _actual_ref(root, refs["source_package_input_manifest_ref"], 2 * 1024 * 1024)
    archive_ref, _ = _actual_ref(root, refs["source_package_archive_ref"], 512 * 1024 * 1024)
    package_manifest_ref, package_manifest_raw = _actual_ref(
        root, refs["source_package_manifest_ref"], 2 * 1024 * 1024)
    descriptor_ref, descriptor_raw = _actual_ref(root, refs["source_package_descriptor_ref"], 2 * 1024 * 1024)
    audit_ref, audit_raw = _actual_ref(root, refs["source_package_local_audit_ref"], 4 * 1024 * 1024)
    review_ref, review_raw = _actual_ref(root, refs["source_package_root_review_ref"], 2 * 1024 * 1024)
    closure_ref, closure_raw = _actual_ref(root, refs["source_closure_ref"], 4 * 1024 * 1024)
    closure_review_ref, closure_review_raw = _actual_ref(
        root, refs["source_closure_root_review_ref"], 2 * 1024 * 1024)
    package_input = _json(input_raw, "SOURCE_PACKAGE_INPUT_JSON")
    package_manifest = _json(package_manifest_raw, "SOURCE_PACKAGE_MANIFEST_JSON")
    descriptor = _json(descriptor_raw, "SOURCE_PACKAGE_DESCRIPTOR_JSON")
    audit = _json(audit_raw, "SOURCE_PACKAGE_AUDIT_JSON")
    package_review = _json(review_raw, "SOURCE_PACKAGE_REVIEW_JSON")
    closure = _json(closure_raw, "SOURCE_PACKAGE_CLOSURE_JSON")
    closure_review = _json(closure_review_raw, "SOURCE_PACKAGE_CLOSURE_REVIEW_JSON")
    expected_predecessors = {
        "parent_v8_archive_ref": v8_archive_ref,
        "parent_v8_manifest_ref": v8_manifest_ref,
        "parent_v8_local_audit_ref": v8_audit_ref,
        "parent_v8_descriptor_ref": v8_descriptor_ref,
        "parent_v8_input_manifest_ref": v8_input_ref,
        "parent_v8_closure_ref": v8_closure_ref,
        "parent_v8_root_review_ref": v8_review_ref,
    }
    for role, value in (("input", package_input), ("manifest", package_manifest)):
        for key, predecessor in expected_predecessors.items():
            _need(value.get(key) == predecessor, "SOURCE_PACKAGE_V8_LINEAGE:" + role + ":" + key)
    _need(package_manifest.get("schema") == "runtime99-source-delta-v9-manifest-v1"
          and package_manifest.get("status") == "LOCAL_ONLY_UNPUBLISHED_CANDIDATE_NOT_ADMISSION"
          and package_manifest.get("archive") == archive_ref
          and package_manifest.get("input_manifest_ref") == package_input_ref
          and package_manifest.get("successor_source_freeze_ref") == refs["successor_freeze_ref"]
          and package_manifest.get("successor_build_candidate_ref") == refs["successor_build_candidate_ref"]
          and package_manifest.get("source_patch_paths") == contract.get("source_patch_paths")
          and package_manifest.get("source_body_count") == len(contract.get("source_patch_paths", [])),
          "SOURCE_PACKAGE_MANIFEST_BINDING")
    _need(package_input.get("schema") == "runtime99-source-delta-v9-input-manifest-v1"
          and package_input.get("status") == "ROOT_REVIEWED_SOURCE_PACKAGE_INPUTS_V9_NOT_ADMISSION"
          and package_input.get("campaign_admission") is False
          and package_input.get("deployment_authorized") is False
          and package_input.get("query_invoked") is False
          and package_input.get("reserve_opened") is False,
          "SOURCE_PACKAGE_INPUT_BINDING")
    _need(package_manifest.get("campaign_admission") is False
          and package_manifest.get("deployment_authorized") is False
          and package_manifest.get("dispatch_authorized") is False
          and package_manifest.get("query_invoked") is False
          and package_manifest.get("reserve_access") is False,
          "SOURCE_PACKAGE_MANIFEST_AUTHORITY")
    _need(package_manifest.get("local_audit_sha256") == audit_ref["sha256"]
          and audit.get("archive") == archive_ref
          and descriptor.get("archive") == archive_ref,
          "SOURCE_PACKAGE_LOCAL_AUDIT_DESCRIPTOR_BINDING")
    _need(package_review.get("schema") == "runtime99-source-package-v9-s3-preservation-review-v1"
          and package_review.get("status") == "ROOT_APPROVED_RUNTIME99_V9_SOURCE_PACKAGE_S3_PRESERVATION_ONLY"
          and package_review.get("package_input_manifest_ref") == package_input_ref
          and package_review.get("descriptor_ref") == descriptor_ref
          and package_review.get("campaign_admission") is False
          and package_review.get("deployment_authorized") is False
          and package_review.get("query_invoked") is False
          and package_review.get("reserve_access") is False,
          "SOURCE_PACKAGE_REVIEW_BINDING")
    uploader_ref = package_review.get("uploader_ref")
    approved_objects = package_review.get("approved_object_refs")
    expected_approved_paths = {
        archive_ref["path"], package_manifest_ref["path"], audit_ref["path"],
        descriptor_ref["path"],
    }
    _need(isinstance(uploader_ref, dict) and isinstance(approved_objects, list)
          and len(approved_objects) == 5
          and package_review.get("descriptor_ref") == descriptor_ref,
          "SOURCE_PACKAGE_REVIEW_OBJECTS_SHAPE")
    approved_paths = {row.get("path") for row in approved_objects if isinstance(row, dict)}
    _need(len(approved_paths) == 5 and expected_approved_paths <= approved_paths
          and uploader_ref.get("path") in approved_paths,
          "SOURCE_PACKAGE_REVIEW_OBJECT_SET")
    for row in approved_objects:
        _actual_ref(root, {key: row.get(key) for key in ("path", "bytes", "sha256")},
                    512 * 1024 * 1024 if row.get("path") == archive_ref["path"] else 2 * 1024 * 1024)
    _need(closure.get("schema") == "runtime99-source-package-v9-remote-closure-candidate-v1"
          and closure.get("status") == "V9_SOURCE_PACKAGE_AND_OBJECTS_FULL_GET_VERIFIED_NOT_FULL_QUALIFICATION"
          and closure.get("source_manifest_ref") == package_manifest_ref
          and closure.get("source_local_audit_ref") == audit_ref
          and closure.get("source_descriptor_ref") == descriptor_ref
          and closure.get("input_manifest_ref") == package_input_ref
          and closure.get("root_preservation_review_ref") == closure_review_ref
          and closure.get("source_freeze_sha256") == refs["successor_freeze_ref"]["sha256"]
          and closure.get("build_manifest_sha256") == refs["successor_build_candidate_ref"]["sha256"]
          and closure.get("query_invoked") is False
          and closure.get("lambda_invoked") is False
          and closure.get("reserve_access") is False
          and closure.get("full_qualification_claim") is False
          and closure.get("campaign_admission") is False,
          "SOURCE_PACKAGE_CLOSURE_BINDING")
    _need(closure_review.get("schema") == "runtime99-source-package-v9-s3-preservation-review-v1"
          and closure_review.get("status") == "ROOT_APPROVED_RUNTIME99_V9_SOURCE_PACKAGE_S3_PRESERVATION_ONLY"
          and closure_review.get("package_input_manifest_ref") == package_input_ref
          and closure_review.get("descriptor_ref") == descriptor_ref
          and closure_review.get("campaign_admission") is False
          and closure_review.get("deployment_authorized") is False
          and closure_review.get("query_invoked") is False
          and closure_review.get("reserve_access") is False,
          "SOURCE_PACKAGE_CLOSURE_REVIEW")
    remote_audit = closure.get("source_archive", {}).get("member_audit")
    archive_summary = _verify_archive_members(root / archive_ref["path"], audit, remote_audit)
    member_rows = audit["members"]
    member_by_name = {row["archive_member"]: row for row in member_rows}
    _verify_t01_pretransition_package_refs(root, refs, package_input, member_by_name)
    publisher_source_ref, _ = _actual_ref(root, refs["metadata_publisher_source_ref"], 512 * 1024)
    additional_evidence = package_input.get("additional_evidence_refs")
    _need(isinstance(additional_evidence, list), "SOURCE_PACKAGE_ADDITIONAL_EVIDENCE")
    publisher_rows = [row for row in additional_evidence
                      if isinstance(row, dict) and row.get("ref") == publisher_source_ref]
    _need(len(publisher_rows) == 1, "V8_PUBLISHER_SOURCE_PACKAGE_INPUT_REF")
    publisher_member = publisher_rows[0].get("archive_member")
    archived_publisher = member_by_name.get(publisher_member)
    _need(isinstance(publisher_member, str) and isinstance(archived_publisher, dict)
          and archived_publisher.get("bytes") == publisher_source_ref["bytes"]
          and archived_publisher.get("sha256") == publisher_source_ref["sha256"]
          and archived_publisher.get("verified") is True,
          "V8_PUBLISHER_SOURCE_ARCHIVE_MEMBER")
    for key, predecessor in expected_predecessors.items():
        _need(sum(row["bytes"] == predecessor["bytes"] and row["sha256"] == predecessor["sha256"]
                  for row in member_rows) == 1,
              "SOURCE_PACKAGE_NESTED_V8_MEMBER:" + key)
    native_parent = _json(_fixed_ref(root, NATIVE_PARENT_BUILD, NATIVE_PARENT_BUILD,
                                     "immutable-native-parent-build", 2 * 1024 * 1024),
                          "NATIVE_PARENT_BUILD_JSON")
    lambda_dir = native_parent.get("lambda_dir")
    _need(isinstance(lambda_dir, str) and lambda_dir, "NATIVE_PARENT_LAMBDA_DIR")
    expected_native = {
        "worker_package": (native_parent.get("worker_package_path"), "native/worker-package.zip", native_parent.get("package_sha256")),
        "telemetry_layer": (native_parent.get("telemetry_layer_path"), "native/telemetry-layer.zip", native_parent.get("telemetry_layer_sha256")),
        "worker_elf": (str(PurePosixPath(lambda_dir) / "bootstrap/bootstrap"), "native/bootstrap/bootstrap", native_parent.get("bootstrap_sha256")),
        "helper_elf": (str(PurePosixPath(lambda_dir) / "telemetry-extension/bootstrap"), "native/telemetry-extension/bootstrap", native_parent.get("extension_sha256")),
        "launcher_elf": (str(PurePosixPath(lambda_dir).parent / "telemetry-limit-launcher"), "native/telemetry-limit-launcher", native_parent.get("launcher_sha256")),
    }
    native_rows = package_manifest.get("native_artifact_refs")
    _need(isinstance(native_rows, list) and len(native_rows) == 5
          and {row.get("role") for row in native_rows if isinstance(row, dict)} == set(expected_native),
          "SOURCE_PACKAGE_NATIVE_REF_ROWS")
    for native_row in native_rows:
        role = native_row["role"]
        expected_path, archive_member, expected_sha = expected_native[role]
        disk_ref = {"path": expected_path, "bytes": native_row.get("ref", {}).get("bytes"),
                    "sha256": expected_sha}
        actual_native, _ = _actual_ref(root, disk_ref, 256 * 1024 * 1024)
        expected_row = {"role": role, "archive_member": archive_member,
                        "mode": stat.S_IMODE((root / expected_path).stat().st_mode),
                        "ref": actual_native}
        _need(native_row == expected_row, "SOURCE_PACKAGE_NATIVE_REF:" + role)
        archived = member_by_name.get(archive_member)
        _need(isinstance(archived, dict) and archived.get("bytes") == actual_native["bytes"]
              and archived.get("sha256") == expected_sha
              and archived.get("mode") == expected_row["mode"],
              "SOURCE_PACKAGE_NATIVE_MEMBER:" + role)
    files = contract.get("files")
    patch_paths = package_manifest.get("source_patch_paths")
    _need(isinstance(files, list) and isinstance(patch_paths, list)
          and len(patch_paths) == len(set(patch_paths)), "SOURCE_PACKAGE_SOURCE_ROWS")
    source_rows = {row.get("path"): row for row in files if isinstance(row, dict)}
    for rel in patch_paths:
        row = source_rows.get(rel)
        after = row.get("after") if isinstance(row, dict) else None
        archive_member = "source-delta/v9/" + rel
        archived = member_by_name.get(archive_member)
        _need(isinstance(after, dict) and isinstance(archived, dict)
              and archived.get("bytes") == after.get("bytes")
              and archived.get("sha256") == after.get("sha256")
              and archived.get("mode") == after.get("mode"),
              "SOURCE_PACKAGE_SOURCE_MEMBER:" + rel)
    _need(package_manifest.get("member_count") == archive_summary["member_count"]
          and package_manifest.get("raw_bytes") == archive_summary["raw_bytes"]
          and audit.get("member_count") == archive_summary["member_count"]
          and audit.get("raw_bytes") == archive_summary["raw_bytes"]
          and closure.get("member_count") == archive_summary["member_count"]
          and closure.get("raw_bytes") == archive_summary["raw_bytes"],
          "SOURCE_PACKAGE_ARCHIVE_TOTALS")
    remote_archive = closure.get("source_archive", {})
    _need(remote_archive.get("sha256") == archive_ref["sha256"]
          and remote_archive.get("bytes") == archive_ref["bytes"]
          and remote_archive.get("full_get_sha256_verified") is True,
          "SOURCE_PACKAGE_ARCHIVE_FULL_GET")
    return {"input_manifest_ref": package_input_ref, "archive_ref": archive_ref,
            "manifest_ref": package_manifest_ref, "descriptor_ref": descriptor_ref,
            "local_audit_ref": audit_ref, "review_ref": review_ref,
            "closure_ref": closure_ref, "closure_review_ref": closure_review_ref}


def validate_manifest(root: Path, manifest: dict) -> dict:
    """Validate all actual refs; return a read-only summary or fail closed."""
    _need(manifest.get("schema") == SCHEMA,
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
        maximum = 512 * 1024 * 1024 if key == "source_package_archive_ref" else 128 * 1024 * 1024 if key == "parent_v8_archive_ref" else 32 * 1024 * 1024
        _actual_ref(root, refs[key], maximum)
    check_exact_origins(refs)
    # Publication contract values are explicit reviewed input fields, not
    # hardcoded guesses. Exact source/build and actual target bytes are replayed.
    controller = manifest["controller_source_parent"]
    source_binding = _check_source_contract(root, refs, controller, runtime)
    package_binding = _check_source_package(root, refs, json.loads(
        _actual_ref(root, refs["source_contract_ref"], 4 * 1024 * 1024)[1]))
    _check_publisher_chain(root, refs, manifest.get("metadata_publication_contract"))
    _need(manifest.get("graph_output_namespace") == GRAPH_OUTPUT_NAMESPACE,
          "GRAPH_OUTPUT_NAMESPACE")
    return {"status": "READ_ONLY_COHORT_OBSERVER_GRAPH_INPUTS_VERIFIED_NOT_ISSUED",
            "campaign_id": CAMPAIGN_ID, "future_ref_count": len(FUTURE_REF_KEYS),
            "controller_parent": controller, "active_runtime_parent": runtime,
            "source_binding": source_binding, "source_package_binding": package_binding,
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
