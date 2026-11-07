#!/usr/bin/env python3
"""Prepare the Q-only graph-issuer input manifest from completed V5 evidence.

The command refuses unless the caller names a successful V5 publication action,
the exact reviewed preflight and publication-review chain agree, all 19 refs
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
DRAFT_REL = "Q/runtime99-v8-controller-transition-v1/graph-issuer/input-contract-draft-v7.json"
PREFLIGHT_REL = "Q/runtime99-v8-controller-transition-v1/graph-issuer/preflight_v4.py"
PREFLIGHT_SHA256 = "3519c18d9e68e5625f7dfb85778d6944ad6e87b8e7eb024bab523a22eec54cf5"
PUBLISHER_INPUT_REL = "Q/runtime99-v8-controller-transition-v1/metadata-publisher/actual-input-refs-v1.json"
PUBLISHER_SOURCE_REL = "Q/runtime99-v8-controller-transition-v1/metadata-publisher/publish_runtime99_build_rekey_v5_candidate.py"
PUBLISHER_REVIEW_REL = "Q/runtime99-v8-controller-transition-v1/metadata-publisher/root-publication-review-v1.json"
PUBLISHER_PREFLIGHT_REL = "Q/runtime99-v8-controller-transition-v1/metadata-publisher/actual-publication-preflight-result-v1.json"
OUTPUT_REL = "Q/runtime99-v8-controller-transition-v1/graph-issuer/actual-input-manifest-v3.json"
OPERATION = "runtime99-native-build-rekey-v4"
RESULT_STATUS = "RUNTIME99_CONTROLLER_REKEY_PUBLISHED_NOT_FRESH_NATIVE_BUILD"
INPUT_KEYS = (
    "source_contract_ref", "source_transition_candidate_ref", "source_transition_root_review_ref",
    "strict_source_result_ref", "successor_freeze_ref", "successor_build_candidate_ref",
    "source_closure_ref", "source_closure_root_review_ref", "metadata_publisher_input_manifest_ref",
    "metadata_publisher_source_ref", "metadata_publisher_root_review_ref", "metadata_preflight_result_ref",
    "metadata_publication_terminal_ref", "metadata_publication_result_ref", "metadata_target_generation_ref",
    "metadata_target_readback_ref", "native_continuity_contract_ref", "native_continuity_verifier_ref",
    "native_continuity_result_ref",
)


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
    need(actual["sha256"] == PREFLIGHT_SHA256, "PREFLIGHT_V4_PIN")
    module = types.ModuleType("_graph_preflight_v3_exact_bytes")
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
    need(result.get("status") == RESULT_STATUS
         and result.get("source_contract_ref") == preflight.get("source_contract_ref")
         and result.get("source_candidate_ref") == preflight.get("source_candidate_ref")
         and result.get("source_transition_review_ref") == preflight.get("source_transition_review_ref")
         and result.get("successor_build_ref") == preflight.get("build_candidate_ref")
         and result.get("predecessor_closure_ref") == preflight.get("predecessor_closure_ref")
         and result.get("campaign_admission") is False
         and result.get("deployment_authorized") is False
         and result.get("generation_index_created") is False
         and result.get("query_invoked") is False and result.get("reserve_opened") is False,
         "PUBLICATION_RESULT_BINDING")
    need(review.get("schema") == "runtime99-native-preserving-build-rekey-publication-v4"
         and review.get("status") == "ROOT_REVIEWED_RUNTIME99_NATIVE_PRESERVING_BUILD_REKEY_WITH_V6_PREDECESSOR_CLOSURE"
         and review.get("reviewed_by") == "root"
         and review.get("input_manifest_ref") == input_ref
         and review.get("publisher_ref") == source_ref
         and review.get("actual_preflight_ref") == preflight_ref,
         "PUBLICATION_ROOT_REVIEW_MISMATCH")
    return terminal_ref, result_ref, preflight_ref, input_ref, review_ref


def build_manifest(root: Path, action_id: str) -> dict:
    _, _, _, _, _ = validate_publisher_action(root, action_id)
    draft_ref, draft_raw = file_ref(root, DRAFT_REL, 256 * 1024)
    draft = json.loads(draft_raw)
    need(draft.get("schema") == "runtime99-v8-controller-graph-issuer-input-contract-draft-v7"
         and draft.get("campaign_id") == "lambda-granular-v3-capture-r10", "INPUT_DRAFT_STATE")
    need(set(draft.get("required_runtime_refs", {})) == set(INPUT_KEYS)
         and all(draft["required_runtime_refs"][key] is None for key in INPUT_KEYS),
         "INPUT_DRAFT_REF_SET")

    terminal_ref, result_ref, actual_preflight_ref, publisher_input_ref, publisher_review_ref = \
        validate_publisher_action(root, action_id)
    actual_preflight = ref_json(root, actual_preflight_ref)
    preflight = actual_preflight
    refs = {
        "source_contract_ref": preflight["source_contract_ref"],
        "source_transition_candidate_ref": preflight["source_candidate_ref"],
        "source_transition_root_review_ref": preflight["source_transition_review_ref"],
        "strict_source_result_ref": preflight["strict_source_result_ref"],
        "successor_freeze_ref": preflight["source_freeze_ref"],
        "successor_build_candidate_ref": preflight["build_candidate_ref"],
        "source_closure_ref": preflight["predecessor_closure_ref"],
        "metadata_publisher_input_manifest_ref": publisher_input_ref,
        "metadata_publisher_source_ref": file_ref(root, PUBLISHER_SOURCE_REL, 512 * 1024)[0],
        "metadata_publisher_root_review_ref": publisher_review_ref,
        "metadata_preflight_result_ref": actual_preflight_ref,
        "metadata_publication_terminal_ref": terminal_ref,
        "metadata_publication_result_ref": result_ref,
    }
    closure = ref_json(root, refs["source_closure_ref"], 4 * 1024 * 1024)
    refs["source_closure_root_review_ref"] = closure.get("root_preservation_review_ref")
    continuity = preflight.get("strict_gate_binding", {}).get("runtime_continuity_ref")
    need(isinstance(continuity, dict), "CONTINUITY_REFS_MISSING")
    refs.update({
        "native_continuity_contract_ref": continuity.get("contract_ref"),
        "native_continuity_verifier_ref": continuity.get("verifier_ref"),
        "native_continuity_result_ref": continuity.get("result_ref"),
    })
    target_ref, target_raw = file_ref(root, "evidence/build/manifest.json", 2 * 1024 * 1024)
    need(sha(target_raw) == refs["successor_build_candidate_ref"]["sha256"],
         "PUBLISHED_CANONICAL_BUILD_MISMATCH")
    refs["metadata_target_generation_ref"] = target_ref
    refs["metadata_target_readback_ref"] = target_ref.copy()
    need(set(refs) == set(INPUT_KEYS) and all(isinstance(refs[k], dict) for k in INPUT_KEYS),
         "ISSUED_REF_SET_NOT_19")
    for key in INPUT_KEYS:
        actual_ref, _ = file_ref(root, refs[key]["path"], 32 * 1024 * 1024)
        need(actual_ref == refs[key], "ISSUED_REF_MISMATCH:" + key)
    manifest = dict(draft)
    manifest.pop("required_runtime_refs", None)
    manifest["refs"] = refs
    manifest["schema"] = "runtime99-v8-controller-graph-issuer-input-manifest-v1"
    manifest["status"] = "ACTUAL_V5_PUBLISHED_INPUTS_VERIFIED_NOT_GRAPH_ISSUED"
    manifest["publisher_action_id"] = action_id
    module = load_preflight(root)
    manifest["v8_source_candidate_ref"] = dict(module.V8_CANDIDATE)
    manifest["v8_source_review_ref"] = dict(module.V8_REVIEW)
    validation = module.validate_manifest(root, manifest)
    manifest["v8_source_review_deployment_authorization"] = \
        validation["v8_source_review_deployment_authorization"]
    # Binding to the emitted path is part of the summary used by the root review.
    issuer_path = "Q/runtime99-v8-controller-transition-v1/graph-issuer/issue_graph_input_manifest_v3.py"
    issuer_ref = file_ref(root, issuer_path, 512 * 1024)[0]
    manifest["issuer"] = issuer_ref
    need(draft_ref["bytes"] > 0, "DRAFT_IDENTITY")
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
