#!/usr/bin/env python3
"""Assemble a V2 nonauthoritative V8 source-package input draft from current refs.

This tool only reads and hashes already-issued source/build/publication/graph
evidence. It validates the exact V10 writer bytes supplied by SHA-256, invokes
its local-only V6/native/source validators, and can write one new Q draft file.
It does not assign root review, prepare the archive, call AWS, change canonical
metadata, deploy, admit, invoke Lambda, query, or access reserve paths.
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import os
import stat
import sys
import types
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath

CAP = Path(__file__).resolve().parents[2]
BASE = "Q/runtime99-source-delta-v1"
V10_WRITER_REL = BASE + "/prepare_runtime99_source_delta_v10_controller_candidate.py"
GRAPH_INPUT_REL = "Q/runtime99-v8-controller-transition-v1/graph-issuer/actual-input-manifest-v3.json"
GRAPH_DESCRIPTOR_REL = "Q/runtime99-v8-controller-transition-v1/graph-issuer/candidate-pack-v2/pack-descriptor-v1.json"
GRAPH_DECISION_REL = "Q/runtime99-v8-controller-transition-v1/graph-issuer/root-emission-decision-v1.json"
COST_FORECAST_REL = BASE + "/package-v8-preservation-candidate/cost-forecast-v1.json"
PRESERVER_TEST_REL = BASE + "/package-v8-preservation-candidate/test_preserve_runtime99_source_package_v8_candidate.py"
V8_PRESERVER_REL = BASE + "/package-v8-preservation-candidate/preserve_runtime99_source_package_v8_candidate.py"
V9_FINDINGS_REL = BASE + "/root-v9-writer-review-findings-v1.json"
OUTPUT_REL = BASE + "/package-v8-input-drafts/v10-actual-current-draft-v2.json"
CAMPAIGN = "lambda-granular-v3-capture-r10"
MAX_JSON = 4 * 1024 * 1024
MAX_SOURCE = 128 * 1024 * 1024
MAX_REF_COUNT = 512


class DraftError(ValueError):
    pass


def need(ok: bool, code: str) -> None:
    if not ok:
        raise DraftError(code)


def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def canonical(value: dict) -> bytes:
    return (json.dumps(value, sort_keys=True, indent=2, ensure_ascii=False) + "\n").encode()


def safe_rel(value: object) -> str:
    need(isinstance(value, str) and value and "\\" not in value and ":" not in value,
         "REF_PATH_TYPE")
    p = PurePosixPath(value)
    need(not p.is_absolute() and p.as_posix() == value
         and all(part not in ("", ".", "..") for part in p.parts), "REF_PATH_INVALID")
    need(not ({part.casefold() for part in p.parts}
              & {"reserve", "sealed", "sealed-reserve", "confirmation", "sealed-confirmation"}),
         "REF_PATH_RESERVED")
    return value


def read_ref(path: str, cap: int = MAX_SOURCE) -> tuple[dict, bytes, int]:
    path = safe_rel(path)
    target = CAP
    parts = PurePosixPath(path).parts
    for index, part in enumerate(parts):
        target = target / part
        st = target.lstat()
        need(not stat.S_ISLNK(st.st_mode)
             and (index == len(parts) - 1 or stat.S_ISDIR(st.st_mode)),
             "REF_PATH_SYMLINK_OR_TYPE:" + path)
    need(stat.S_ISREG(st.st_mode) and st.st_size <= cap, "REF_FILE_CAP_OR_TYPE:" + path)
    raw = target.read_bytes()
    after = target.stat()
    need(len(raw) == st.st_size and (st.st_dev, st.st_ino, st.st_mtime_ns)
         == (after.st_dev, after.st_ino, after.st_mtime_ns), "REF_FILE_CHANGED:" + path)
    return {"path": path, "bytes": len(raw), "sha256": sha(raw)}, raw, stat.S_IMODE(st.st_mode)


def checked_ref(ref: object, label: str, cap: int = MAX_SOURCE) -> tuple[dict, bytes, int]:
    need(isinstance(ref, dict) and set(ref) == {"path", "bytes", "sha256"}, "REF_SHAPE:" + label)
    actual, raw, mode = read_ref(ref["path"], cap)
    need(actual == ref, "REF_IDENTITY:" + label)
    return actual, raw, mode


def json_doc(raw: bytes, label: str) -> dict:
    try:
        value = json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise DraftError("JSON_INVALID:" + label) from None
    need(isinstance(value, dict), "JSON_NOT_OBJECT:" + label)
    return value


def load_exact_v10(writer_sha256: str) -> types.ModuleType:
    ref, raw, _ = read_ref(V10_WRITER_REL, 2 * 1024 * 1024)
    need(sha(raw) == writer_sha256, "V10_WRITER_PIN_MISMATCH")
    module = types.ModuleType("runtime99_v10_exact_bytes_for_draft_assembly")
    module.__file__ = str(CAP / V10_WRITER_REL)
    exec(compile(raw, module.__file__, "exec"), module.__dict__)
    need(module.INPUT_PREFIX == BASE + "/package-v8-inputs/"
         and module.CURRENT_WRITER_REL == V10_WRITER_REL, "V10_WRITER_INPUT_INTERFACE")
    return module


def recipe_rows(v10: types.ModuleType) -> list[dict]:
    need(isinstance(v10.REQUIRED_RECIPE_REFS, dict) and v10.REQUIRED_RECIPE_REFS,
         "V10_RECIPE_REF_CONTRACT")
    rows = []
    seen_paths, seen_members = set(), set()
    for role, path in sorted(v10.REQUIRED_RECIPE_REFS.items()):
        need(path not in seen_paths, "V10_RECIPE_PATH_DUPLICATE:" + role)
        ref, _, _ = read_ref(path, v10.MAX_FILE)
        member = ("proofs/v8-preservation/preserve_runtime99_source_package_v8_candidate.py"
                  if role == "v8_preserver" else f"proofs/recipes/{role}/{PurePosixPath(path).name}")
        need(member not in seen_members, "V10_RECIPE_MEMBER_DUPLICATE:" + role)
        rows.append({"archive_member": member, "ref": ref, "kind": "v10-required-recipe:" + role})
        seen_paths.add(path)
        seen_members.add(member)

    extra = (
        (PRESERVER_TEST_REL, "proofs/v8-preservation/test_preserve_runtime99_source_package_v8_candidate.py",
         "v8-preserver-regression-tests"),
        (COST_FORECAST_REL, "proofs/v8-preservation/cost-forecast-v1.json", "root-reviewed-bounded-cost-forecast"),
        (V9_FINDINGS_REL, "proofs/historical/root-v9-writer-review-findings-v1.json", "historical-writer-review-notes"),
    )
    for path, member, kind in extra:
        need(path not in seen_paths and member not in seen_members, "EXTRA_EVIDENCE_DUPLICATE:" + path)
        ref, _, _ = read_ref(path, v10.MAX_FILE)
        rows.append({"archive_member": member, "ref": ref, "kind": kind})
        seen_paths.add(path)
        seen_members.add(member)
    need(len(rows) <= MAX_REF_COUNT, "EVIDENCE_REF_COUNT")
    v10.validate_required_recipe_refs(rows)
    return rows


def make_draft(writer_sha256: str) -> tuple[dict, dict]:
    v10 = load_exact_v10(writer_sha256)
    # V10's exact local validator verifies the prior V6 archive, closure,
    # local sidecars, and nested source package without network calls.
    parent = v10.v6_parent()
    graph_input_ref, graph_input_raw, _ = read_ref(GRAPH_INPUT_REL, MAX_JSON)
    graph_input = json_doc(graph_input_raw, "graph-input-v3")
    need(graph_input.get("schema") == "runtime99-v8-controller-graph-issuer-input-manifest-v1"
         and graph_input.get("status") == "ACTUAL_V5_PUBLISHED_INPUTS_VERIFIED_NOT_GRAPH_ISSUED"
         and graph_input.get("campaign_id") == CAMPAIGN, "GRAPH_INPUT_STATE")
    refs = graph_input.get("refs")
    need(isinstance(refs, dict), "GRAPH_INPUT_REFS")

    contract_ref, contract_raw, _ = checked_ref(refs.get("source_contract_ref"), "source-contract", MAX_JSON)
    contract = json_doc(contract_raw, "source-contract")
    need(contract.get("schema") == "runtime99-v8-controller-source-contract-v1"
         and contract.get("status") == "CUMULATIVE_25_PARENT99_SOURCE_SCOPE_STAGED_NOT_INSTALLED",
         "SOURCE_CONTRACT_STATE")
    paths = contract.get("source_patch_paths")
    patch = contract.get("source_patch_map")
    need(isinstance(paths, list) and paths == sorted(set(paths)) and len(paths) == 25
         and isinstance(patch, dict) and sorted(patch) == paths, "SOURCE_CONTRACT_25_MAP")

    source_candidate_ref = refs.get("source_transition_candidate_ref")
    source_review_ref = refs.get("source_transition_root_review_ref")
    source_candidate_raw = checked_ref(source_candidate_ref, "source-candidate", MAX_JSON)[1]
    source_review_raw = checked_ref(source_review_ref, "source-review", MAX_JSON)[1]
    source_candidate = json_doc(source_candidate_raw, "source-candidate")
    source_review = json_doc(source_review_raw, "source-review")
    need(source_candidate.get("source_contract_ref") == contract_ref
         and source_review.get("source_contract_ref") == contract_ref
         and source_candidate.get("source_patch_paths") == paths
         and source_candidate.get("source_patch_map") == patch,
         "SOURCE_CANDIDATE_CONTRACT_JOIN")

    source_freeze_ref = refs.get("successor_freeze_ref")
    source_freeze_raw = checked_ref(source_freeze_ref, "source-freeze", MAX_JSON * 8)[1]
    freeze = json_doc(source_freeze_raw, "source-freeze")
    need(freeze.get("status") == "FROZEN" and sha(source_freeze_raw) == source_freeze_ref["sha256"],
         "SOURCE_FREEZE_STATE")
    freeze_rows = {}
    for item in freeze.get("artifacts", []):
        if isinstance(item, dict) and isinstance(item.get("path"), str):
            need(item["path"] not in freeze_rows, "SOURCE_FREEZE_DUPLICATE_PATH")
            freeze_rows[item["path"]] = {"bytes": item.get("bytes"), "sha256": item.get("sha256")}
    source_body_refs = []
    for path in paths:
        ref, body, mode = read_ref(path, MAX_SOURCE)
        after = patch[path].get("after", {})
        need({"bytes": len(body), "sha256": sha(body)} == after == freeze_rows.get(path),
             "SOURCE_BODY_NOT_FROZEN:" + path)
        source_body_refs.append({"path": path, "archive_member": "source-delta/v8/" + path, "ref": ref})

    strict_ref = refs.get("strict_source_result_ref")
    strict = json_doc(checked_ref(strict_ref, "strict-result", MAX_JSON)[1], "strict-result")
    binding = strict.get("binding", {})
    need(strict.get("status") == "QUALIFIED_NATIVE_RUNTIME99_CONTROLLER_SOURCE_TRANSITION"
         and binding.get("source_contract_ref") == contract_ref
         and binding.get("source_candidate_ref") == source_candidate_ref
         and binding.get("source_review_ref") == source_review_ref
         and binding.get("source_patch_paths") == paths
         and binding.get("successor", {}).get("source_freeze_sha256") == source_freeze_ref["sha256"],
         "STRICT_RESULT_JOIN")

    build_ref = refs.get("metadata_target_readback_ref")
    build_candidate_ref = refs.get("successor_build_candidate_ref")
    build_raw = checked_ref(build_ref, "canonical-build", MAX_JSON)[1]
    candidate_raw = checked_ref(build_candidate_ref, "build-candidate", MAX_JSON)[1]
    build = json_doc(build_raw, "canonical-build")
    need(build_raw == candidate_raw and build.get("source_freeze_sha256") == source_freeze_ref["sha256"]
         and binding.get("successor", {}).get("build_manifest_sha256") == build_candidate_ref["sha256"],
         "PUBLISHED_BUILD_JOIN")

    graph_runtime = graph_input.get("active_runtime_parent")
    runtime_parent = contract.get("parent_runtime")
    need(isinstance(graph_runtime, dict) and isinstance(runtime_parent, dict),
         "ACTIVE_RUNTIME_CONTRACT_PARENT_SHAPE")
    index_ref = graph_runtime.get("deployment_index_ref")
    normalized_runtime_parent = {k: v for k, v in graph_runtime.items() if k != "deployment_index_ref"}
    need(isinstance(index_ref, dict) and set(index_ref) == {"path", "bytes", "sha256"},
         "ACTIVE_RUNTIME_INDEX_REF_SHAPE")
    normalized_runtime_parent["deployment_index_sha256"] = index_ref.get("sha256")
    need(normalized_runtime_parent == runtime_parent, "ACTIVE_RUNTIME_CONTRACT_PARENT_JOIN")
    index = json_doc(checked_ref(index_ref, "active-runtime-index", MAX_JSON)[1], "active-runtime-index")
    need(index.get("generation", {}).get("source_freeze_sha256")
         == runtime_parent.get("source_freeze_sha256") and index.get("generation", {}).get("build_manifest_sha256")
         == runtime_parent.get("build_manifest_sha256") and index_ref.get("sha256")
         == runtime_parent.get("deployment_index_sha256"), "ACTIVE_RUNTIME_INDEX_JOIN")

    # Bind the actual emitted Q graph docs, their descriptor, and the reviewed
    # emission decision. The docs remain proposals; no canonical activation is
    # performed by this assembler.
    descriptor_ref, descriptor_raw, _ = read_ref(GRAPH_DESCRIPTOR_REL, MAX_JSON)
    descriptor = json_doc(descriptor_raw, "graph-pack-descriptor")
    decision_ref, decision_raw, _ = read_ref(GRAPH_DECISION_REL, MAX_JSON)
    decision = json_doc(decision_raw, "graph-pack-root-decision")
    need(descriptor.get("status") == "Q_ONLY_PLANNED_NOT_INSTALLED"
         and descriptor.get("root_decision_ref") == decision_ref
         and decision.get("status") == "ROOT_REVIEWED_Q_ONLY_GRAPH_PACK_EMISSION_V2"
         and decision.get("manifest_ref") == graph_input_ref
         and decision.get("candidate_pack_path") == "Q/runtime99-v8-controller-transition-v1/graph-issuer/candidate-pack-v2",
         "GRAPH_DECISION_JOIN")
    graph_pack_document_refs = []
    planned = descriptor.get("planned_targets", {})
    need(len(planned) == 6, "GRAPH_DOCUMENT_PLAN_COUNT")
    for role, target in sorted(planned.items()):
        canonical_path = target.get("canonical_path")
        package_member = target.get("package_member")
        need(isinstance(canonical_path, str) and isinstance(package_member, str), "GRAPH_DOCUMENT_TARGET:" + role)
        actual_ref, _, _ = read_ref(package_member, MAX_JSON)
        need(actual_ref["bytes"] == target.get("bytes") and actual_ref["sha256"] == target.get("sha256"),
             "GRAPH_DOCUMENT_BODY:" + role)
        graph_pack_document_refs.append({"canonical_target_path": canonical_path, "ref": actual_ref})

    # V10's recipe allowlist is parsed from the exact V10 source bytes. This
    # binds current writer/test, historical recipes, V24 helpers, V5 publisher,
    # and the latest graph preflight/emitter/issuer chain without stale pins.
    additional_evidence_refs = recipe_rows(v10)
    preserver_ref, _, _ = read_ref(V8_PRESERVER_REL, 2 * 1024 * 1024)
    need(any(row["ref"] == preserver_ref and row["archive_member"]
             == "proofs/v8-preservation/preserve_runtime99_source_package_v8_candidate.py"
             for row in additional_evidence_refs), "PRESERVER_SOURCE_RECIPE_JOIN")

    native_roles = v10.NATIVE_ARTIFACT_ROLES
    native_paths = v10.expected_native_paths(build)
    native_refs = []
    for role in native_roles:
        field_key, hash_field, member, max_bytes, _is_elf = v10.NATIVE_ARTIFACTS[role]
        path = native_paths[role]
        ref, body, mode = read_ref(path, max_bytes)
        need(ref["sha256"] == build.get(hash_field) == v10.EXPECTED_NATIVE_ARTIFACT_SHA256[hash_field],
             "NATIVE_BUILD_REF:" + role)
        if role in ("worker_elf", "helper_elf", "launcher_elf"):
            need(body[:6] == b"\x7fELF\x02\x01" and int.from_bytes(body[18:20], "little") == 62,
                 "NATIVE_ELF_ID:" + role)
        else:
            need(body[:4] == b"PK\x03\x04", "NATIVE_ZIP_ID:" + role)
        native_refs.append({"role": role, "archive_member": member, "ref": ref, "mode": mode})
    v10.verify_native_artifact_refs(CAP, build, native_refs)

    refs_out = {
        "controller_source_freeze_snapshot_ref": contract.get("immutable_controller_source_parent_snapshots", {}).get("source_freeze_ref"),
        "controller_source_build_snapshot_ref": contract.get("immutable_controller_source_parent_snapshots", {}).get("build_manifest_ref"),
        "active_runtime_index_ref": index_ref,
        "source_contract_ref": contract_ref,
        "source_candidate_ref": source_candidate_ref,
        "source_review_ref": source_review_ref,
        "strict_result_ref": strict_ref,
        "source_freeze_ref": source_freeze_ref,
        "build_candidate_ref": build_candidate_ref,
        "canonical_build_ref": build_ref,
        "publication_review_ref": refs.get("metadata_publisher_root_review_ref"),
        "publication_terminal_ref": refs.get("metadata_publication_terminal_ref"),
        "publication_result_ref": refs.get("metadata_publication_result_ref"),
        "publication_input_manifest_ref": refs.get("metadata_publisher_input_manifest_ref"),
        "publication_source_ref": refs.get("metadata_publisher_source_ref"),
        "publication_preflight_ref": refs.get("metadata_preflight_result_ref"),
        "graph_pack_descriptor_ref": descriptor_ref,
        "graph_pack_root_decision_ref": decision_ref,
    }
    for key, value in refs_out.items():
        checked_ref(value, key, MAX_JSON * 8 if key == "source_freeze_ref" else MAX_SOURCE)
    publication_result = json_doc(checked_ref(refs_out["publication_result_ref"], "publication-result", MAX_JSON)[1], "publication-result")
    terminal = json_doc(checked_ref(refs_out["publication_terminal_ref"], "publication-terminal", MAX_JSON)[1], "publication-terminal")
    publication_transition = publication_result.get("source_transition", {})
    publication_binding = publication_transition.get("binding", {})
    need(terminal.get("action_id") == graph_input.get("publisher_action_id")
         and terminal.get("status") == "SUCCEEDED" and terminal.get("exit_code") == 0
         and publication_result.get("status") == graph_input.get("metadata_publication_contract", {}).get("result_status")
         and publication_result.get("source_contract_ref") == contract_ref
         and publication_result.get("source_candidate_ref") == source_candidate_ref
         and publication_result.get("source_transition_review_ref") == source_review_ref
         and publication_result.get("successor_build_ref") == build_candidate_ref
         and publication_binding.get("successor", {}).get("source_freeze_sha256") == source_freeze_ref["sha256"]
         and publication_binding.get("successor", {}).get("build_manifest_sha256") == build_candidate_ref["sha256"],
         "ACTUAL_PUBLICATION_JOIN")

    parent_build_ref = contract.get("immutable_controller_source_parent_snapshots", {}).get("build_manifest_ref")
    parent_freeze_ref = contract.get("immutable_controller_source_parent_snapshots", {}).get("source_freeze_ref")
    draft = {
        "schema": "runtime99-source-delta-v8-input-manifest-v1",
        "schema_version": 1,
        "status": "DRAFT_NOT_ROOT_REVIEWED",
        "drafted_by": "Codex local assembler",
        "campaign_id": CAMPAIGN,
        "active_runtime_parent": runtime_parent,
        "controller_source_parent_snapshot": contract.get("controller_source_parent"),
        "parent_build_ref": parent_build_ref,
        "parent_freeze_ref": parent_freeze_ref,
        "source_contract_ref": contract_ref,
        "source_candidate_ref": source_candidate_ref,
        "source_review_ref": source_review_ref,
        "strict_result_ref": strict_ref,
        "source_freeze_ref": source_freeze_ref,
        "build_candidate_ref": build_candidate_ref,
        "canonical_build_ref": build_ref,
        "controller_source_freeze_snapshot_ref": refs_out["controller_source_freeze_snapshot_ref"],
        "controller_source_build_snapshot_ref": refs_out["controller_source_build_snapshot_ref"],
        "active_runtime_index_ref": index_ref,
        "publication_operation": graph_input.get("metadata_publication_contract", {}).get("operation"),
        "publication_result_status": graph_input.get("metadata_publication_contract", {}).get("result_status"),
        "publication_review_ref": refs_out["publication_review_ref"],
        "publication_terminal_ref": refs_out["publication_terminal_ref"],
        "publication_result_ref": refs_out["publication_result_ref"],
        "publication_input_manifest_ref": refs_out["publication_input_manifest_ref"],
        "publication_source_ref": refs_out["publication_source_ref"],
        "publication_preflight_ref": refs_out["publication_preflight_ref"],
        "graph_pack_descriptor_ref": descriptor_ref,
        "graph_pack_root_decision_ref": decision_ref,
        "graph_pack_document_refs": graph_pack_document_refs,
        "native_preserved_fields": graph_input.get("native_preserved_fields"),
        "source_body_refs": source_body_refs,
        "native_artifact_refs": native_refs,
        "additional_evidence_refs": additional_evidence_refs,
        "parent_v6_archive_ref": parent["archive_ref"],
        "parent_v6_closure_ref": parent["closure_ref"],
        "parent_v6_actual_audit_ref": parent["actual_audit_ref"],
        "campaign_admission": False,
        "deployment_authorized": False,
        "dispatch_authorized": False,
        "scientific_qualification_reuse": False,
        "full_qualification_claim": False,
        "query_invoked": False,
        "lambda_invoked": False,
        "reserve_access": False,
        "native_recompiled_by_archiver": False,
        "cloud_calls_performed": False,
        "draft_notes": [
            "Nonauthoritative Q-only draft; root must review and issue the production input manifest.",
            "No archive preparation, AWS request, canonical write, deployment, admission, query, or reserve access occurred.",
            "Draft binds the current actual graph pack and successful metadata publication; it does not itself authorize package preparation.",
        ],
    }
    need(len(draft["source_body_refs"]) == 25 and len(draft["native_artifact_refs"]) == 5
         and len(draft["graph_pack_document_refs"]) == 6, "DRAFT_SCOPE_COUNTS")
    summary = {"status": "V8_INPUT_DRAFT_VALIDATED_NOT_ROOT_REVIEWED", "draft_path": OUTPUT_REL,
               "v10_writer_ref": read_ref(V10_WRITER_REL, 2 * 1024 * 1024)[0],
               "source_body_count": 25, "native_artifact_count": 5, "graph_pack_document_count": 6,
               "additional_evidence_count": len(additional_evidence_refs),
               "parent_v6_archive_ref": parent["archive_ref"],
               "campaign_admission": False, "deployment_authorized": False,
               "query_invoked": False, "reserve_access": False, "cloud_calls_performed": False}
    return draft, summary


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--v10-writer-sha256", required=True)
    parser.add_argument("--write-draft", action="store_true")
    args = parser.parse_args()
    try:
        draft, summary = make_draft(args.v10_writer_sha256)
        raw = canonical(draft)
        summary["draft_ref"] = {"path": OUTPUT_REL, "bytes": len(raw), "sha256": sha(raw)}
        if args.write_draft:
            target = CAP / OUTPUT_REL
            need(not target.exists() and not target.is_symlink(), "DRAFT_EXISTS_REFUSE_OVERWRITE")
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("xb") as handle:
                view = memoryview(raw)
                while view:
                    written = handle.write(view)
                    need(written is not None and written > 0, "DRAFT_SHORT_WRITE")
                    view = view[written:]
                handle.flush()
                os.fsync(handle.fileno())
            descriptor = os.open(target.parent, os.O_RDONLY)
            try:
                os.fsync(descriptor)
            finally:
                os.close(descriptor)
            summary["draft_written"] = True
        else:
            summary["draft_written"] = False
        print(json.dumps(summary, sort_keys=True))
        return 0
    except (OSError, DraftError, ValueError, TypeError, KeyError, AttributeError) as exc:
        print(json.dumps({"status": "REFUSED", "reason": str(exc), "draft_written": False,
                          "network_used": False, "campaign_admission": False,
                          "deployment_authorized": False, "query_invoked": False,
                          "reserve_access": False}, sort_keys=True))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
