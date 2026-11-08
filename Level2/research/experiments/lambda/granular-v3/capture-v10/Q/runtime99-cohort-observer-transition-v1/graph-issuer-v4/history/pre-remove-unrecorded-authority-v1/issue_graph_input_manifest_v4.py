#!/usr/bin/env python3
"""Prepare the Q-only graph-issuer input manifest from completed V9 evidence.

The command refuses unless the caller names a successful V5 publication action,
the exact reviewed preflight and publication-review chain agree, all required refs
are actual regular files, and the versioned preflight v3 accepts the result.
It creates one new Q-only manifest exclusively. It never writes canonical
source/build/qualification files, issues a root decision, emits the graph pack,
calls cloud services, or dispatches work.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import stat
import sys
import types
from pathlib import Path, PurePosixPath

HERE = Path(__file__).resolve().parent
CAP = HERE.parents[2]
PREFLIGHT_REL = "Q/runtime99-cohort-observer-transition-v1/graph-issuer-v4/preflight_v4.py"
PREFLIGHT_SHA256 = "7e2d896e9451f79bfb4b1038fa85be8c1e58a0cbed99bd9b7ffba460a61c1de0"
PUBLISHER_INPUT_REL = "Q/runtime99-cohort-observer-transition-v1/metadata-publisher-v2/actual-input-refs-v1.json"
PUBLISHER_SOURCE_REL = "Q/runtime99-cohort-observer-transition-v1/metadata-publisher-v2/publish_runtime99_build_rekey_v8_candidate.py"
PUBLISHER_REVIEW_REL = "Q/runtime99-cohort-observer-transition-v1/metadata-publisher-v2/root-publication-review-v1.json"
PUBLISHER_PREFLIGHT_REL = "Q/runtime99-cohort-observer-transition-v1/metadata-publisher-v2/actual-publication-preflight-result-v2.json"
OUTPUT_REL = "Q/runtime99-cohort-observer-transition-v1/graph-issuer-v4/actual-input-manifest-v1.json"
OPERATION = "runtime99-native-build-rekey-v4"
RESULT_STATUS = "RUNTIME99_CONTROLLER_REKEY_PUBLISHED_NOT_FRESH_NATIVE_BUILD"
V9_CLOSURE_REL = "Q/runtime99-cohort-observer-transition-v1/source-package-v1/remote-closure-v9-candidate.json"
PARENT_V8_REFS = {
    "parent_v8_archive_ref": {"path": "Q/runtime99-cohort-observer-transition-v1/parent-archive-rehydration-v1/runtime99-source-delta-v8-parent.tar.gz", "bytes": 105896037, "sha256": "f9b1a2614e57a2375648fdfceb603a872dceaa4d49162e4885d03da24aa235a0"},
    "parent_v8_manifest_ref": {"path": "Q/runtime99-source-delta-v1/package-v8-candidate/manifest-v8-candidate.json", "bytes": 6060, "sha256": "fc5cc88e1b77b1779e4a16a2745fce6e2a348cae52c77fd36997c26aaf69c632"},
    "parent_v8_local_audit_ref": {"path": "Q/runtime99-source-delta-v1/package-v8-candidate/local-audit-v8-candidate.json", "bytes": 29618, "sha256": "75a10c47ce1a6a4f976514312cf5b7074c219c0855f9e9dd25159e8e8bc6f140"},
    "parent_v8_descriptor_ref": {"path": "Q/runtime99-source-delta-v1/package-v8-candidate/descriptor-v8-candidate.json", "bytes": 1109, "sha256": "5dd27d099f729c26cbc43d3308cf067281e4ecb22dd5bccb1d7926c2d0cab632"},
    "parent_v8_input_manifest_ref": {"path": "Q/runtime99-source-delta-v1/package-v8-inputs/root-reviewed-input-manifest-v1.json", "bytes": 35976, "sha256": "f34a372233d6de19aa19e258e2b58bb7a9c0fe6f5e4d01c8f3a70875b40b58b9"},
    "parent_v8_closure_ref": {"path": "Q/runtime99-source-delta-v1/package-v8-preservation-candidate/remote-closure-v8-candidate.json", "bytes": 64984, "sha256": "416fb627863202a8e40e0427d0d8b999d14a3fd6179d70a80b34263098188b62"},
    "parent_v8_root_review_ref": {"path": "Q/runtime99-source-delta-v1/package-v8-preservation-candidate/root-s3-preservation-review-v8.json", "bytes": 3940, "sha256": "80cecbd8d735ad82783359fa374574342c85773283bd261d2e00ed650dd3dfa4"},
}
INPUT_KEYS = tuple(preflight_key for preflight_key in (
    "source_contract_ref", "source_transition_candidate_ref", "source_transition_root_review_ref",
    "strict_source_result_ref", "successor_freeze_ref", "successor_build_candidate_ref",
    "cap_bootstrap_candidate_ref", "parent_v8_archive_ref", "parent_v8_manifest_ref",
    "parent_v8_local_audit_ref", "parent_v8_descriptor_ref", "parent_v8_input_manifest_ref",
    "parent_v8_closure_ref", "parent_v8_root_review_ref",
    "t01_source_freeze_snapshot_ref", "t01_pretransition_snapshot_receipt_ref",
    "source_package_input_manifest_ref",
    "source_package_archive_ref", "source_package_manifest_ref", "source_package_descriptor_ref",
    "source_package_local_audit_ref", "source_package_root_review_ref", "source_closure_ref",
    "source_closure_root_review_ref", "metadata_publication_protocol_ref", "metadata_publisher_input_manifest_ref",
    "metadata_publisher_source_ref", "metadata_publisher_root_review_ref", "metadata_preflight_result_ref",
    "metadata_publication_terminal_ref", "metadata_publication_result_ref", "metadata_target_generation_ref",
    "metadata_target_readback_ref", "native_continuity_contract_ref", "native_continuity_verifier_ref",
    "native_continuity_result_ref",
))


class Refusal(ValueError):
    pass


def need(condition: bool, code: str) -> None:
    if not condition:
        raise Refusal(code)


def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def canon(value: object) -> bytes:
    return (json.dumps(value, sort_keys=True, indent=2, ensure_ascii=False) + "\n").encode()


def safe_path(root: Path, rel: str) -> Path:
    pure = PurePosixPath(rel)
    need(isinstance(rel, str) and rel and not pure.is_absolute() and pure.as_posix() == rel
         and "\\" not in rel and all(part not in ("", ".", "..") for part in pure.parts),
         "PATH_INVALID:" + str(rel))
    path = root
    for part in pure.parts:
        path = path / part
        need(not path.is_symlink(), "PATH_SYMLINK:" + rel)
    return path


def file_ref(root: Path, rel: str, maximum: int = 32 * 1024 * 1024) -> tuple[dict, bytes]:
    path = safe_path(root, rel)
    need(path.is_file(), "FILE_MISSING:" + rel)
    before = path.stat()
    need(stat.S_ISREG(before.st_mode) and 0 < before.st_size <= maximum, "FILE_SIZE_TYPE:" + rel)
    raw = path.read_bytes()
    after = path.stat()
    need(len(raw) == before.st_size == after.st_size
         and (before.st_dev, before.st_ino, before.st_mtime_ns) ==
             (after.st_dev, after.st_ino, after.st_mtime_ns), "FILE_CHANGED:" + rel)
    return {"path": rel, "bytes": len(raw), "sha256": sha(raw)}, raw


def ref_json(root: Path, row: dict, maximum: int = 32 * 1024 * 1024) -> dict:
    need(isinstance(row, dict) and set(row) == {"path", "bytes", "sha256"}, "REF_SHAPE")
    actual, raw = file_ref(root, row["path"], maximum)
    need(actual == row, "REF_MISMATCH:" + row["path"])
    try:
        value = json.loads(raw)
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise Refusal("JSON_INVALID:" + row["path"]) from exc
    need(isinstance(value, dict), "JSON_OBJECT_REQUIRED:" + row["path"])
    return value


def load_preflight(root: Path):
    actual, raw = file_ref(root, PREFLIGHT_REL, 512 * 1024)
    need(actual["sha256"] == PREFLIGHT_SHA256, "PREFLIGHT_V2_PIN")
    module = types.ModuleType("_cohort_observer_preflight_v3_exact_bytes")
    exec(compile(raw, str(root / PREFLIGHT_REL), "exec"), module.__dict__)
    return module


def validate_publisher_action(root: Path, action_id: str) -> tuple[dict, dict, dict, dict, dict]:
    need(re.fullmatch(r"[0-9a-f]{32}", action_id) is not None, "PUBLICATION_ACTION_ID_FORMAT")
    terminal_rel = f"evidence/actions/{action_id}/terminal.json"
    result_rel = f"evidence/actions/{action_id}/runtime99-native-build-rekey-publication.json"
    terminal_ref, terminal_raw = file_ref(root, terminal_rel, 2 * 1024 * 1024)
    result_ref, result_raw = file_ref(root, result_rel, 4 * 1024 * 1024)
    terminal = json.loads(terminal_raw)
    result = json.loads(result_raw)
    input_ref, _ = file_ref(root, PUBLISHER_INPUT_REL, 256 * 1024)
    source_ref, _ = file_ref(root, PUBLISHER_SOURCE_REL, 512 * 1024)
    review_ref, review_raw = file_ref(root, PUBLISHER_REVIEW_REL, 512 * 1024)
    review = json.loads(review_raw)
    preflight_ref, preflight_raw = file_ref(root, PUBLISHER_PREFLIGHT_REL, 512 * 1024)
    preflight = json.loads(preflight_raw)
    need(terminal.get("action_id") == action_id and terminal.get("status") == "SUCCEEDED"
         and terminal.get("exit_code") == 0 and terminal.get("operation") == OPERATION,
         "PUBLICATION_TERMINAL_NOT_SUCCESS")
    publisher_input = json.loads(file_ref(root, PUBLISHER_INPUT_REL, 256 * 1024)[1])
    need(publisher_input.get("reviewed_by") == "root"
         and publisher_input.get("campaign_admission") is False
         and publisher_input.get("deployment_authorized") is False
         and publisher_input.get("dispatch_authorized") is False
         and publisher_input.get("query_invoked") is False
         and publisher_input.get("reserve_opened") is False,
         "PUBLICATION_INPUT_AUTHORITY")
    argv = terminal.get("argv")
    need(isinstance(argv, list) and len(argv) >= 8
         and argv[1] == str((root / PUBLISHER_SOURCE_REL).resolve())
         and "--publish" in argv
         and "--input-ref-manifest" in argv
         and argv[argv.index("--input-ref-manifest") + 1] == PUBLISHER_INPUT_REL
         and "--input-ref-manifest-sha256" in argv
         and argv[argv.index("--input-ref-manifest-sha256") + 1] == input_ref["sha256"]
         and "--decision" in argv and argv[argv.index("--decision") + 1] == PUBLISHER_REVIEW_REL,
         "PUBLICATION_COMMAND_MISMATCH")
    strict_result = ref_json(root, preflight.get("strict_source_result_ref"), 2 * 1024 * 1024)
    need(result.get("status") == RESULT_STATUS
         and result.get("input_manifest_ref") == input_ref
         and result.get("publisher_ref") == source_ref
         and result.get("source_contract_ref") == preflight.get("source_contract_ref")
         and result.get("source_candidate_ref") == preflight.get("source_candidate_ref")
         and result.get("source_transition_review_ref") == preflight.get("source_transition_review_ref")
         and result.get("successor_build_ref") == preflight.get("build_candidate_ref")
         and result.get("predecessor_closure_ref") == preflight.get("predecessor_closure_ref")
         and isinstance(result.get("source_transition"), dict)
         and result["source_transition"].get("status") == "QUALIFIED_NATIVE_RUNTIME99_CONTROLLER_SOURCE_TRANSITION"
         and result["source_transition"].get("binding") == strict_result.get("binding")
         and result["source_transition"].get("campaign_admission") is False
         and result["source_transition"].get("deployment_authorized") is False
         and result["source_transition"].get("scientific_qualification_reuse") is False
         and result.get("campaign_admission") is False
         and result.get("deployment_authorized") is False
         and result.get("generation_index_created") is False
         and result.get("query_invoked") is False and result.get("reserve_opened") is False,
         "PUBLICATION_RESULT_BINDING")
    need(review.get("reviewed_by") == "root"
         and review.get("input_manifest_ref") == input_ref
         and review.get("publisher_ref") == source_ref
         and review.get("actual_preflight_ref") == preflight_ref
         and review.get("source_contract_ref") == preflight.get("source_contract_ref")
         and review.get("source_candidate_ref") == preflight.get("source_candidate_ref")
         and review.get("source_transition_review_ref") == preflight.get("source_transition_review_ref")
         and review.get("strict_source_result_ref") == preflight.get("strict_source_result_ref")
         and review.get("build_candidate_ref") == preflight.get("build_candidate_ref")
         and review.get("predecessor_closure_ref") == preflight.get("predecessor_closure_ref"),
         "PUBLICATION_ROOT_REVIEW_MISMATCH")
    return terminal_ref, result_ref, preflight_ref, input_ref, review_ref


def build_manifest(root: Path, action_id: str) -> dict:
    terminal_ref, result_ref, actual_preflight_ref, publisher_input_ref, publisher_review_ref = \
        validate_publisher_action(root, action_id)
    preflight = ref_json(root, actual_preflight_ref)
    publisher_input_ref, _ = file_ref(root, PUBLISHER_INPUT_REL, 256 * 1024)
    publisher_review_ref, _ = file_ref(root, PUBLISHER_REVIEW_REL, 512 * 1024)
    publisher_source_ref, _ = file_ref(root, PUBLISHER_SOURCE_REL, 512 * 1024)
    closure_ref, _ = file_ref(root, V9_CLOSURE_REL, 4 * 1024 * 1024)
    closure = ref_json(root, closure_ref, 4 * 1024 * 1024)
    need(closure.get("schema") == "runtime99-source-package-v9-remote-closure-candidate-v1"
         and closure.get("status") == "V9_SOURCE_PACKAGE_AND_OBJECTS_FULL_GET_VERIFIED_NOT_FULL_QUALIFICATION"
         and closure.get("source_freeze_sha256") == preflight.get("source_freeze_ref", {}).get("sha256")
         and closure.get("build_manifest_sha256") == preflight.get("build_candidate_ref", {}).get("sha256")
         and closure.get("campaign_admission") is False
         and closure.get("query_invoked") is False
         and closure.get("lambda_invoked") is False
         and closure.get("reserve_access") is False,
         "V9_SOURCE_CLOSURE_STATE")
    package_input_ref = closure.get("input_manifest_ref")
    package_manifest_ref = closure.get("source_manifest_ref")
    package_audit_ref = closure.get("source_local_audit_ref")
    package_descriptor_ref = closure.get("source_descriptor_ref")
    source_archive = closure.get("source_archive", {})
    package_manifest = ref_json(root, package_manifest_ref, 2 * 1024 * 1024) if isinstance(package_manifest_ref, dict) else {}
    source_package_archive_ref = package_manifest.get("archive")
    source_package_input = ref_json(root, package_input_ref, 2 * 1024 * 1024)
    source_package_refs = source_package_input.get("refs")
    if source_package_refs is None:
        source_package_refs = source_package_input
    need(isinstance(source_package_refs, dict), "SOURCE_PACKAGE_INPUT_REFS")
    need(isinstance(package_input_ref, dict) and isinstance(package_manifest_ref, dict)
         and isinstance(package_audit_ref, dict) and isinstance(package_descriptor_ref, dict)
         and isinstance(source_package_archive_ref, dict), "SOURCE_PACKAGE_CLOSURE_REFS_MISSING")
    source_contract_ref = preflight.get("source_contract_ref")
    source_candidate_ref = preflight.get("source_candidate_ref")
    source_review_ref = preflight.get("source_transition_review_ref")
    strict_ref = preflight.get("strict_source_result_ref")
    freeze_ref = preflight.get("source_freeze_ref")
    build_ref = preflight.get("build_candidate_ref")
    continuity = preflight.get("strict_gate_binding", {}).get("runtime_continuity_ref")
    need(isinstance(continuity, dict), "CONTINUITY_REFS_MISSING")
    refs = {
        "source_contract_ref": source_contract_ref,
        "source_transition_candidate_ref": source_candidate_ref,
        "source_transition_root_review_ref": source_review_ref,
        "strict_source_result_ref": strict_ref,
        "successor_freeze_ref": freeze_ref,
        "successor_build_candidate_ref": build_ref,
        "cap_bootstrap_candidate_ref": file_ref(root,
            "Q/runtime99-cohort-observer-transition-v1/cap-bootstrap-v1/candidate-v6.json", 512 * 1024)[0],
        **PARENT_V8_REFS,
        "source_package_input_manifest_ref": package_input_ref,
        "source_package_archive_ref": source_package_archive_ref,
        "source_package_manifest_ref": package_manifest_ref,
        "source_package_descriptor_ref": package_descriptor_ref,
        "source_package_local_audit_ref": package_audit_ref,
        "source_package_root_review_ref": closure.get("root_preservation_review_ref"),
        "source_closure_ref": closure_ref,
        "source_closure_root_review_ref": closure.get("root_preservation_review_ref"),
        "metadata_publisher_input_manifest_ref": publisher_input_ref,
        "metadata_publisher_source_ref": publisher_source_ref,
            "t01_source_freeze_snapshot_ref": source_package_refs.get("t01_source_freeze_snapshot_ref"),
        "t01_pretransition_snapshot_receipt_ref": source_package_refs.get("t01_pretransition_snapshot_receipt_ref"),
        "metadata_publication_protocol_ref": file_ref(root,
            "Q/runtime99-cohort-observer-transition-v1/metadata-publisher-v1/publication-protocol-v2.json", 64 * 1024)[0],
        "metadata_publisher_root_review_ref": publisher_review_ref,
        "metadata_preflight_result_ref": actual_preflight_ref,
        "metadata_publication_terminal_ref": terminal_ref,
        "metadata_publication_result_ref": result_ref,
        "metadata_target_generation_ref": file_ref(root, "evidence/build/manifest.json", 2 * 1024 * 1024)[0],
        "metadata_target_readback_ref": file_ref(root, "evidence/build/manifest.json", 2 * 1024 * 1024)[0],
        "native_continuity_contract_ref": continuity.get("contract_ref"),
        "native_continuity_verifier_ref": continuity.get("verifier_ref"),
        "native_continuity_result_ref": continuity.get("result_ref"),
    }
    need(set(refs) == set(INPUT_KEYS) and all(isinstance(refs[k], dict) for k in INPUT_KEYS),
         "ISSUED_REF_SET_MISMATCH")
    terminal = ref_json(root, terminal_ref, 2 * 1024 * 1024)
    result = ref_json(root, result_ref, 4 * 1024 * 1024)
    publisher_input = ref_json(root, publisher_input_ref, 256 * 1024)
    publisher_review = ref_json(root, publisher_review_ref, 512 * 1024)
    need(terminal.get("operation") == OPERATION and result.get("status") == RESULT_STATUS,
         "PUBLICATION_TERMINAL_OR_RESULT_STATE")
    target_ref = refs["metadata_target_generation_ref"]
    need(target_ref == refs["metadata_target_readback_ref"]
         and target_ref["sha256"] == build_ref["sha256"], "PUBLISHED_CANONICAL_BUILD_MISMATCH")
    for key in INPUT_KEYS:
        actual_ref, _ = file_ref(root, refs[key]["path"],
                                 512 * 1024 * 1024 if key == "source_package_archive_ref" else
                                 128 * 1024 * 1024 if key == "parent_v8_archive_ref" else
                                 32 * 1024 * 1024)
        need(actual_ref == refs[key], "ISSUED_REF_MISMATCH:" + key)
    module = load_preflight(root)
    manifest = {
        "schema": "runtime99-cohort-observer-graph-issuer-input-manifest-v1",
        "status": "ACTUAL_V9_PUBLISHED_INPUTS_VERIFIED_NOT_GRAPH_ISSUED",
        "campaign_id": "lambda-granular-v3-capture-r10",
        "controller_source_parent": dict(module.CONTROLLER),
        "controller_source_parent_snapshot": dict(module.CONTROLLER_SNAPSHOT),
        "active_runtime_parent": {"source_freeze_sha256": module.RUNTIME["freeze_sha256"],
                                  "build_manifest_sha256": module.RUNTIME["build_sha256"],
                                  "deployment_index_ref": module.RUNTIME["index"],
                                  "worker_package_sha256": module.RUNTIME["worker_sha256"],
                                  "telemetry_layer_sha256": module.RUNTIME["layer_sha256"],
                                  "function_prefix": module.RUNTIME["function_prefix"]},
        "graph_output_namespace": "evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1/controller-runtime99-bridge-candidate-v3",
        "authority": {key: False for key in ("writes_performed", "cloud_calls_performed", "query_invoked",
                                               "deployment_authorized", "campaign_admission", "metadata_publication_authorized")},
        "refs": refs,
        "metadata_publication_contract": {
            "input_schema": "runtime99-build-rekey-v4-input-ref-manifest-v1",
            "input_status": "ROOT_REVIEWED_RUNTIME99_BUILD_REKEY_V4_INPUT_REFS",
            "review_schema": "runtime99-native-preserving-build-rekey-publication-v4",
            "review_status": "ROOT_REVIEWED_RUNTIME99_NATIVE_PRESERVING_BUILD_REKEY_WITH_V8_PREDECESSOR_CLOSURE",
            "preflight_status": "RUNTIME99_NATIVE_PRESERVING_BUILD_REKEY_READY_NOT_PUBLISHED",
            "operation": OPERATION,
            "result_status": RESULT_STATUS,
            "protocol_ref": refs["metadata_publication_protocol_ref"],
        },
        "publisher_action_id": action_id,
    }
    validation = module.validate_manifest(root, manifest)
    manifest["v8_source_review_deployment_authorization"] = ref_json(root, module.V8_REVIEW)["deployment_authorized"]
    manifest["issuer"] = file_ref(root,
        "Q/runtime99-cohort-observer-transition-v1/graph-issuer-v4/issue_graph_input_manifest_v4.py", 512 * 1024)[0]
    manifest["validation_summary"] = validation
    return manifest


def write_exclusive(root: Path, rel: str, raw: bytes) -> None:
    path = safe_path(root, rel)
    path.parent.mkdir(parents=True, exist_ok=True)
    need(not path.exists(), "OUTPUT_ALREADY_EXISTS")
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    dirfd = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(dirfd)
    finally:
        os.close(dirfd)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=CAP)
    parser.add_argument("--publication-action-id", required=True)
    parser.add_argument("--issue", action="store_true", help="write one new Q-only input manifest after full validation")
    args = parser.parse_args()
    root = args.root.resolve(strict=True)
    manifest = build_manifest(root, args.publication_action_id)
    raw = canon(manifest)
    if args.issue:
        write_exclusive(root, OUTPUT_REL, raw)
    print(json.dumps({"status": "Q_ONLY_INPUT_MANIFEST_PREPARED_NOT_GRAPH_ISSUED" if args.issue else "VALIDATED_NO_WRITE",
                      "manifest_ref": {"path": OUTPUT_REL, "bytes": len(raw), "sha256": sha(raw)},
                      "publication_action_id": args.publication_action_id,
                      "ref_count": len(manifest["refs"]), "canonical_writes_performed": False,
                      "v8_source_review_deployment_authorization":
                          manifest["v8_source_review_deployment_authorization"],
                      "graph_pack_emitted": False, "root_decision_issued": False,
                      "deployment_authorized": False, "campaign_admission": False,
                      "query_invoked": False, "reserve_opened": False}, sort_keys=True))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Refusal as exc:
        print(json.dumps({"status": "REFUSED", "reason": str(exc),
                          "canonical_writes_performed": False, "graph_pack_emitted": False,
                          "root_decision_issued": False, "deployment_authorized": False,
                          "campaign_admission": False, "query_invoked": False,
                          "reserve_opened": False}, sort_keys=True), file=sys.stderr)
        raise SystemExit(2)
