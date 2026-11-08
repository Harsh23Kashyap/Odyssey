#!/usr/bin/env python3
"""Create a Q-only V9 package-input proposal from completed publication refs.

The result is deliberately not accepted by the archive writer: root must review
and issue the final ROOT_REVIEWED input manifest at its fixed INPUT_REL first.
This preparer refuses until the source transition, strict result, metadata
publication review, terminal, and result all exist and agree.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import stat
from pathlib import Path, PurePosixPath

CAP = Path(__file__).resolve().parents[3]
DIR = "Q/runtime99-cohort-observer-transition-v1/source-package-v1"
WRITER_REL = DIR + "/prepare_runtime99_source_package_v9_candidate.py"
UPLOADER_REL = DIR + "/preserve_runtime99_source_package_v9_candidate.py"
FINALIZER_REL = DIR + "/finalize_runtime99_source_package_v9_candidate.py"
OUTPUT_REL = DIR + "/package-input-drafts/v9-package-input-proposal-v1.json"
SOURCE_CONTRACT_REL = "Q/runtime99-cohort-observer-transition-v1/source-contract-candidate-v8/source-contract-candidate-v1.json"
SOURCE_CANDIDATE_REL = "evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1/controller-runtime99-cohort-observer-v1/source-transition-candidate-v3.json"
SOURCE_REVIEW_REL = "evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1/controller-runtime99-cohort-observer-v1/source-transition-root-review-v3.json"
STRICT_REL = "Q/runtime99-cohort-observer-transition-v1/strict-source-transition-result-v1.json"
FREEZE_REL = "evidence/source/freeze.json"
BUILD_CANDIDATE_REL = "Q/runtime99-cohort-observer-transition-v1/postfreeze-build-candidate-v1.json"
CANONICAL_BUILD_REL = "evidence/build/manifest.json"
ACTIVE_INDEX_REL = "evidence/deployment/generations/99a0fdc081f4435d23820418dc2d0b8ba85c9f2a2e208ce276e8dc2f0078b084/2731cf75f942e937a06d874f624c940b7031f5c4836ddde087cdb0d80fa04b3b/index.json"
V8_ARCHIVE_REL = "Q/runtime99-cohort-observer-transition-v1/parent-archive-rehydration-v1/runtime99-source-delta-v8-parent.tar.gz"
V8_MANIFEST_REL = "Q/runtime99-source-delta-v1/package-v8-candidate/manifest-v8-candidate.json"
V8_AUDIT_REL = "Q/runtime99-source-delta-v1/package-v8-candidate/local-audit-v8-candidate.json"
V8_DESCRIPTOR_REL = "Q/runtime99-source-delta-v1/package-v8-candidate/descriptor-v8-candidate.json"
V8_INPUT_REL = "Q/runtime99-source-delta-v1/package-v8-inputs/root-reviewed-input-manifest-v1.json"
V8_CLOSURE_REL = "Q/runtime99-source-delta-v1/package-v8-preservation-candidate/remote-closure-v8-candidate.json"
V8_REVIEW_REL = "Q/runtime99-source-delta-v1/package-v8-preservation-candidate/root-s3-preservation-review-v8.json"
V8_REF_BYTES = {
    V8_ARCHIVE_REL: (105896037, "f9b1a2614e57a2375648fdfceb603a872dceaa4d49162e4885d03da24aa235a0"),
    V8_MANIFEST_REL: (6060, "fc5cc88e1b77b1779e4a16a2745fce6e2a348cae52c77fd36997c26aaf69c632"),
    V8_AUDIT_REL: (29618, "75a10c47ce1a6a4f976514312cf5b7074c219c0855f9e9dd25159e8e8bc6f140"),
    V8_DESCRIPTOR_REL: (1109, "5dd27d099f729c26cbc43d3308cf067281e4ecb22dd5bccb1d7926c2d0cab632"),
    V8_INPUT_REL: (35976, "f34a372233d6de19aa19e258e2b58bb7a9c0fe6f5e4d01c8f3a70875b40b58b9"),
    V8_CLOSURE_REL: (64984, "416fb627863202a8e40e0427d0d8b999d14a3fd6179d70a80b34263098188b62"),
    V8_REVIEW_REL: (3940, "80cecbd8d735ad82783359fa374574342c85773283bd261d2e00ed650dd3dfa4"),
}
T01_FREEZE_REL = "Q/current-output-role-pretransition-source-bytes-v1/evidence/source/freeze.json"
T01_RECEIPT_REL = "Q/current-output-role-pretransition-source-bytes-v1/receipt-v1.json"
T01_REFS = {
    T01_FREEZE_REL: (15145652, "c0c072092a217efc6bf4edbcf8cbc90fcc6d0f4d18358edf190321114ae66e4c"),
    T01_RECEIPT_REL: (1502, "f2cd45994d73bf7cb0e5c98b2a7aedebeb71091e725bbf18a2e99b5a46aebe3b"),
}
PUBLISHER_DIR = "Q/runtime99-cohort-observer-transition-v1/metadata-publisher-v2"
PUBLISHER_INPUT_REL = PUBLISHER_DIR + "/actual-input-refs-v1.json"
PUBLISHER_SOURCE_REL = PUBLISHER_DIR + "/publish_runtime99_build_rekey_v8_candidate.py"
PUBLISHER_HELPER_REL = PUBLISHER_DIR + "/historical_predecessor_replay_v1.py"
PUBLISHER_REVIEW_REL = PUBLISHER_DIR + "/root-publication-review-v1.json"
PUBLISHER_PREFLIGHT_REL = PUBLISHER_DIR + "/actual-publication-preflight-result-v2.json"
PROTOCOL_REL = "Q/runtime99-cohort-observer-transition-v1/metadata-publisher-v1/publication-protocol-v2.json"
ACTION_RESULT_NAME = "runtime99-native-build-rekey-publication.json"
CAMPAIGN = "lambda-granular-v3-capture-r10"
FALSE_FLAGS = ("campaign_admission", "deployment_authorized", "dispatch_authorized",
               "query_invoked", "reserve_opened", "lambda_invoked", "full_qualification_claim")


class ProposalError(ValueError):
    pass


def need(ok: bool, code: str) -> None:
    if not ok:
        raise ProposalError(code)


def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def canon(value: object) -> bytes:
    return (json.dumps(value, sort_keys=True, indent=2, ensure_ascii=False) + "\n").encode()


def read_ref(root: Path, rel: str, cap: int = 32 * 1024 * 1024) -> tuple[dict, bytes, int]:
    p = PurePosixPath(rel)
    need(not p.is_absolute() and p.as_posix() == rel and ".." not in p.parts
         and "\\" not in rel and ":" not in rel
         and not ({part.casefold() for part in p.parts} &
                  {"reserve", "sealed", "sealed-reserve", "confirmation", "sealed-confirmation"}),
         "UNSAFE_PATH:" + rel)
    path = root
    for i, part in enumerate(p.parts):
        path = path / part
        st = path.lstat()
        need(not stat.S_ISLNK(st.st_mode), "SYMLINK:" + rel)
        if i < len(p.parts) - 1:
            need(stat.S_ISDIR(st.st_mode), "PARENT_TYPE:" + rel)
    need(stat.S_ISREG(st.st_mode) and st.st_size <= cap, "FILE_CAP_OR_TYPE:" + rel)
    raw = path.read_bytes()
    after = path.lstat()
    need(len(raw) == st.st_size and (st.st_dev, st.st_ino, st.st_mtime_ns) ==
         (after.st_dev, after.st_ino, after.st_mtime_ns), "FILE_CHANGED:" + rel)
    return {"path": rel, "bytes": len(raw), "sha256": sha(raw)}, raw, stat.S_IMODE(st.st_mode)


def json_obj(raw: bytes, label: str) -> dict:
    try:
        value = json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise ProposalError("INVALID_JSON:" + label) from None
    need(isinstance(value, dict), "JSON_OBJECT:" + label)
    return value


def _fixed(root: Path, rel: str, expected: tuple[int, str]) -> dict:
    actual, _, _ = read_ref(root, rel, max(expected[0], 1))
    need((actual["bytes"], actual["sha256"]) == expected, "FIXED_REF_DRIFT:" + rel)
    return actual


def _member(name: str, ref: dict, kind: str = "reviewed-source-package-provenance") -> dict:
    return {"archive_member": name, "ref": ref, "kind": kind}


def collect(root: Path, publication_action_id: str) -> dict:
    need(re.fullmatch(r"[0-9a-f]{32}", publication_action_id) is not None, "ACTION_ID_FORMAT")
    contract_ref, contract_raw, _ = read_ref(root, SOURCE_CONTRACT_REL, 4 * 1024 * 1024)
    contract = json_obj(contract_raw, "source-contract")
    need(contract.get("schema") == "runtime99-cohort-observer-source-contract-candidate-v1"
         and contract.get("status") == "COHORT_OBSERVER_SOURCE_CONTRACT_CANDIDATE_NOT_INSTALLED"
         and len(contract.get("files", [])) == 29, "SOURCE_CONTRACT_STATE")
    candidate_ref, candidate_raw, _ = read_ref(root, SOURCE_CANDIDATE_REL, 2 * 1024 * 1024)
    review_ref, review_raw, _ = read_ref(root, SOURCE_REVIEW_REL, 2 * 1024 * 1024)
    strict_ref, strict_raw, _ = read_ref(root, STRICT_REL, 2 * 1024 * 1024)
    freeze_ref, freeze_raw, _ = read_ref(root, FREEZE_REL, 32 * 1024 * 1024)
    build_ref, build_raw, _ = read_ref(root, BUILD_CANDIDATE_REL, 2 * 1024 * 1024)
    canonical_build_ref, canonical_build_raw, _ = read_ref(root, CANONICAL_BUILD_REL, 2 * 1024 * 1024)
    candidate, source_review = json_obj(candidate_raw, "source-candidate"), json_obj(review_raw, "source-review")
    strict, build_doc = json_obj(strict_raw, "strict-result"), json_obj(build_raw, "build-candidate")
    need(candidate.get("source_contract_ref") == contract_ref
         and candidate.get("schema") == "runtime99-controller-source-transition-candidate-v3"
         and candidate.get("status") == "RUNTIME99_CONTROLLER_SOURCE_TRANSITION_CANDIDATE_V3_NOT_ADMISSION"
         and source_review.get("schema") == "native-readiness-epoch-source-review-v3"
         and source_review.get("status") == "ROOT_REVIEWED_NATIVE_READINESS_SOURCE_TRANSITION_V3"
         and source_review.get("candidate_ref") == candidate_ref
         and source_review.get("source_contract_ref") == contract_ref
         and strict.get("binding", {}).get("source_contract_ref") == contract_ref
         and strict.get("binding", {}).get("source_candidate_ref") == candidate_ref
         and strict.get("binding", {}).get("source_review_ref") == review_ref,
         "SOURCE_TRANSITION_BINDING")
    need(strict.get("status") == "QUALIFIED_NATIVE_RUNTIME99_CONTROLLER_SOURCE_TRANSITION"
         and strict.get("binding", {}).get("successor") == {
             "source_freeze_sha256": freeze_ref["sha256"], "build_manifest_sha256": build_ref["sha256"]},
         "STRICT_RESULT_BINDING")
    # Metadata publication is a hard precondition. The current canonical build must
    # already be the exact candidate produced from the native-parent 3-field rekey.
    need(all(canonical_build_ref[k] == build_ref[k] for k in ("bytes", "sha256")) and canonical_build_raw == build_raw,
         "POST_PUBLICATION_CANONICAL_BUILD_NOT_CURRENT")
    publisher_input_ref, publisher_input_raw, _ = read_ref(root, PUBLISHER_INPUT_REL, 512 * 1024)
    publisher_review_ref, publisher_review_raw, _ = read_ref(root, PUBLISHER_REVIEW_REL, 512 * 1024)
    publisher_preflight_ref, publisher_preflight_raw, _ = read_ref(root, PUBLISHER_PREFLIGHT_REL, 512 * 1024)
    protocol_ref, protocol_raw, _ = read_ref(root, PROTOCOL_REL, 128 * 1024)
    publisher_preflight = json_obj(publisher_preflight_raw, "publisher-preflight")
    publisher_input = json_obj(publisher_input_raw, "publisher-input")
    publisher_review = json_obj(publisher_review_raw, "publisher-review")
    preflight = json_obj(publisher_preflight_raw, "publisher-preflight")
    protocol = json_obj(protocol_raw, "protocol")
    need(protocol.get("schema") == "runtime99-cohort-observer-publication-protocol-v2"
         and protocol.get("status") == "WIRE_INTERFACE_DEFINED_NO_PUBLICATION"
         and protocol.get("publication_operation") == "runtime99-native-build-rekey-v4",
         "PUBLICATION_PROTOCOL")
    need(publisher_input.get("schema") == protocol.get("input_manifest_schema")
         and publisher_input.get("status") == protocol.get("input_manifest_status")
         and publisher_input.get("reviewed_by") == "root", "PUBLICATION_INPUT_STATE")
    for flag in FALSE_FLAGS:
        if flag in publisher_input:
            need(publisher_input[flag] is False, "PUBLICATION_INPUT_FLAG:" + flag)
    publisher_source_ref = publisher_review.get("publisher_ref")
    need(publisher_review.get("schema") == protocol.get("root_review_schema")
         and publisher_review.get("status") == protocol.get("root_review_status")
         and publisher_preflight.get("status") == protocol.get("preflight_status"),
         "PUBLICATION_REVIEW_PREFLIGHT_STATE")
    need(publisher_review.get("input_manifest_ref") == publisher_input_ref
         and isinstance(publisher_source_ref, dict)
         and publisher_review.get("actual_preflight_ref") == publisher_preflight_ref
         and publisher_review.get("strict_source_result_ref") == strict_ref
         and publisher_review.get("build_candidate_ref") == build_ref
         and publisher_review.get("campaign_admission") is False
         and publisher_review.get("query_invoked") is False,
         "PUBLICATION_ROOT_REVIEW_BINDING")
    need(isinstance(publisher_source_ref, dict)
         and publisher_source_ref.get("path") == PUBLISHER_SOURCE_REL, "PUBLISHER_SOURCE_REF")
    source_actual, _, _ = read_ref(root, publisher_source_ref["path"], 2 * 1024 * 1024)
    need(source_actual == publisher_source_ref, "PUBLISHER_SOURCE_REF_BYTES")
    terminal_rel = f"evidence/actions/{publication_action_id}/terminal.json"
    result_rel = f"evidence/actions/{publication_action_id}/{ACTION_RESULT_NAME}"
    terminal_ref, terminal_raw, _ = read_ref(root, terminal_rel, 2 * 1024 * 1024)
    result_ref, result_raw, _ = read_ref(root, result_rel, 4 * 1024 * 1024)
    terminal, result = json_obj(terminal_raw, "publication-terminal"), json_obj(result_raw, "publication-result")
    need(terminal.get("action_id") == publication_action_id and terminal.get("status") == "SUCCEEDED"
         and terminal.get("exit_code") == 0 and terminal.get("operation") == protocol.get("publication_operation"),
         "PUBLICATION_TERMINAL")
    argv = terminal.get("argv")
    need(isinstance(argv, list) and "--publish" in argv
         and "--input-ref-manifest" in argv and argv[argv.index("--input-ref-manifest") + 1] == publisher_input_ref["path"]
         and "--input-ref-manifest-sha256" in argv
         and argv[argv.index("--input-ref-manifest-sha256") + 1] == publisher_input_ref["sha256"],
         "PUBLICATION_TERMINAL_ARGV")
    need("--decision" in argv and argv[argv.index("--decision") + 1] == PUBLISHER_REVIEW_REL,
         "PUBLICATION_DECISION_ARGV")
    need(result.get("status") == protocol.get("publication_result_status")
         and result.get("input_manifest_ref") == publisher_input_ref
         and result.get("publisher_ref") == publisher_source_ref
         and result.get("source_contract_ref") == contract_ref
         and result.get("source_candidate_ref") == candidate_ref
         and result.get("source_transition_review_ref") == review_ref
         and result.get("successor_build_ref") == build_ref
         and result.get("source_transition", {}).get("binding") == strict.get("binding")
         and result.get("query_invoked") is False and result.get("campaign_admission") is False,
         "PUBLICATION_RESULT")
    need(preflight.get("source_contract_ref") == contract_ref
         and preflight.get("source_candidate_ref") == candidate_ref
         and preflight.get("source_transition_review_ref") == review_ref
         and preflight.get("strict_source_result_ref") == strict_ref
         and preflight.get("source_freeze_ref") == freeze_ref
         and preflight.get("build_candidate_ref") == build_ref,
         "PUBLICATION_PREFLIGHT")
    terminal_outputs = terminal.get("outputs")
    need(isinstance(terminal_outputs, list)
         and any(isinstance(row, dict) and row.get("path") == result_rel
                 and row.get("sha256") == result_ref["sha256"] for row in terminal_outputs)
         and any(isinstance(row, dict) and row.get("path") == CANONICAL_BUILD_REL
                 and row.get("sha256") == canonical_build_ref["sha256"] for row in terminal_outputs),
         "PUBLICATION_TERMINAL_OUTPUTS")

    refs = {
        "source_contract_ref": contract_ref,
        "source_transition_candidate_ref": candidate_ref,
        "source_transition_root_review_ref": review_ref,
        "strict_source_result_ref": strict_ref,
        "successor_source_freeze_ref": freeze_ref,
        "successor_build_candidate_ref": build_ref,
        "parent_v8_archive_ref": _fixed(root, V8_ARCHIVE_REL, V8_REF_BYTES[V8_ARCHIVE_REL]),
        "parent_v8_manifest_ref": _fixed(root, V8_MANIFEST_REL, V8_REF_BYTES[V8_MANIFEST_REL]),
        "parent_v8_local_audit_ref": _fixed(root, V8_AUDIT_REL, V8_REF_BYTES[V8_AUDIT_REL]),
        "parent_v8_descriptor_ref": _fixed(root, V8_DESCRIPTOR_REL, V8_REF_BYTES[V8_DESCRIPTOR_REL]),
        "parent_v8_input_manifest_ref": _fixed(root, V8_INPUT_REL, V8_REF_BYTES[V8_INPUT_REL]),
        "parent_v8_closure_ref": _fixed(root, V8_CLOSURE_REL, V8_REF_BYTES[V8_CLOSURE_REL]),
        "parent_v8_root_review_ref": _fixed(root, V8_REVIEW_REL, V8_REF_BYTES[V8_REVIEW_REL]),
        "t01_source_freeze_snapshot_ref": _fixed(root, T01_FREEZE_REL, T01_REFS[T01_FREEZE_REL]),
        "t01_pretransition_snapshot_receipt_ref": _fixed(root, T01_RECEIPT_REL, T01_REFS[T01_RECEIPT_REL]),
        "active_runtime_index_ref": contract["active_runtime_index_ref"],
        "canonical_build_ref": canonical_build_ref,
        "controller_source_build_snapshot_ref": contract["immutable_controller_source_parent_snapshots"]["build_manifest_ref"],
        "controller_source_freeze_snapshot_ref": contract["immutable_controller_source_parent_snapshots"]["source_freeze_ref"],
        "metadata_publication_protocol_ref": protocol_ref,
        "metadata_publisher_input_manifest_ref": publisher_input_ref,
        "metadata_publisher_source_ref": publisher_source_ref,
        "metadata_publisher_root_review_ref": publisher_review_ref,
        "metadata_preflight_result_ref": publisher_preflight_ref,
        "metadata_publication_terminal_ref": terminal_ref,
        "metadata_publication_result_ref": result_ref,
    }
    for key in ("active_runtime_index_ref", "controller_source_build_snapshot_ref",
                "controller_source_freeze_snapshot_ref"):
        actual, _, _ = read_ref(root, refs[key]["path"], 32 * 1024 * 1024)
        need(actual == refs[key], "PARENT_PROOF_REF_DRIFT:" + key)
    # The fixed graph output is downstream of this package closure, so no graph-pack
    # descriptor/decision refs are demanded here.
    source_body_refs = []
    for row in sorted(contract["files"], key=lambda x: x["path"]):
        path = row["path"]
        after = row["after"]
        actual, _, mode = read_ref(root, path, max(after["bytes"], 1))
        need(actual["bytes"] == after["bytes"] and actual["sha256"] == after["sha256"]
             and mode == after["mode"], "SOURCE_BODY_NOT_CURRENT:" + path)
        source_body_refs.append({"path": path, "archive_member": "source-delta/v9/" + path, "ref": actual})
    build_doc = json_obj(build_raw, "canonical-build")
    lambda_dir = build_doc["lambda_dir"]
    native_specs = (
        ("worker_package", build_doc["worker_package_path"], "native/worker-package.zip", "package_sha256"),
        ("telemetry_layer", build_doc["telemetry_layer_path"], "native/telemetry-layer.zip", "telemetry_layer_sha256"),
        ("worker_elf", lambda_dir + "/bootstrap/bootstrap", "native/bootstrap/bootstrap", "bootstrap_sha256"),
        ("helper_elf", lambda_dir + "/telemetry-extension/bootstrap", "native/telemetry-extension/bootstrap", "extension_sha256"),
        ("launcher_elf", str(PurePosixPath(lambda_dir).parent / "telemetry-limit-launcher"), "native/telemetry-limit-launcher", "launcher_sha256"),
    )
    native_rows = []
    for role, path, member, hash_field in native_specs:
        native_ref, _, mode = read_ref(root, path, 256 * 1024 * 1024)
        need(native_ref["sha256"] == build_doc[hash_field], "NATIVE_BODY_HASH:" + role)
        native_rows.append({"role": role, "archive_member": member, "ref": native_ref, "mode": mode})

    evidence_refs = []
    def add_evidence(rel: str, member: str, kind: str) -> None:
        ref, _, _ = read_ref(root, rel, 32 * 1024 * 1024)
        evidence_refs.append(_member(member, ref))
    # Tool and test provenance: exact bytes that produced/checked this package and
    # the V9 graph inputs are in the resulting archive, independently of references.
    controls = [
        (WRITER_REL, "controls/source-package/prepare-runtime99-source-package-v9.py", "package-writer"),
        (UPLOADER_REL, "proofs/v9-preservation/preserve_runtime99_source_package_v9_candidate.py", "package-uploader"),
        (FINALIZER_REL, "controls/source-package/finalize-runtime99-source-package-v9.py", "package-finalizer"),
        (DIR + "/test_source_package_v9_candidate.py", "controls/source-package/test-source-package-v9.py", "package-writer-test"),
        (DIR + "/test_preserve_runtime99_source_package_v9_candidate.py", "controls/source-package/test-preservation-v9.py", "package-preservation-test"),
        (DIR + "/prepare_v9_package_input_proposal.py", "controls/source-package/prepare-input-proposal-v1.py", "package-input-generator"),
        ("Q/runtime99-cohort-observer-transition-v1/graph-issuer-v3/preflight_v3.py", "controls/graph-issuer/preflight-v3.py", "graph-preflight"),
        ("Q/runtime99-cohort-observer-transition-v1/graph-issuer-v3/issue_graph_input_manifest_v3.py", "controls/graph-issuer/issue-input-v3.py", "graph-input-issuer"),
        ("Q/runtime99-cohort-observer-transition-v1/graph-issuer-v3/emit_graph_pack_v3.py", "controls/graph-issuer/emit-pack-v3.py", "graph-pack-emitter"),
        ("Q/runtime99-cohort-observer-transition-v1/graph-issuer-v3/test_preflight_v3.py", "controls/graph-issuer/test-preflight-v3.py", "graph-preflight-test"),
        ("Q/runtime99-cohort-observer-transition-v1/graph-issuer-v3/test_issue_graph_input_manifest_v3.py", "controls/graph-issuer/test-input-v3.py", "graph-issuer-test"),
        ("Q/runtime99-cohort-observer-transition-v1/graph-issuer-v3/test_emit_graph_pack_v3.py", "controls/graph-issuer/test-emitter-v3.py", "graph-emitter-test"),
        (PUBLISHER_SOURCE_REL, "controls/metadata-publisher/publish-runtime99-build-rekey-v8.py", "metadata-publisher-v8"),
        (PUBLISHER_HELPER_REL, "controls/metadata-publisher/historical-predecessor-replay-v1.py", "historical-v8-replay-helper"),
    ]
    for row in controls:
        add_evidence(*row)
    component_refs = [
        (contract.get("campaign_candidate_ref"), "proofs/source-transition/campaign-candidate.py", "campaign-source"),
        (contract.get("campaign_candidate_review_ref"), "proofs/source-transition/campaign-review.json", "campaign-review"),
        (contract.get("platform_logs_candidate_ref"), "proofs/source-transition/platform-logs-candidate.py", "platform-logs-source"),
        (contract.get("platform_logs_candidate_review_ref"), "proofs/source-transition/platform-logs-review.json", "platform-logs-review"),
        (contract.get("v8_candidate_ref"), "proofs/source-transition/v8-output-role-candidate.json", "v8-lineage-candidate"),
        (contract.get("v8_root_review_ref"), "proofs/source-transition/v8-output-role-review.json", "v8-lineage-review"),
    ]
    for row_ref, member, kind in component_refs:
        need(isinstance(row_ref, dict), "SOURCE_CONTRACT_COMPONENT_REF:" + kind)
        actual, _, mode = read_ref(root, row_ref.get("path"), 4 * 1024 * 1024)
        need(actual == {k: row_ref[k] for k in ("path", "bytes", "sha256")} and ("mode" not in row_ref or mode == row_ref["mode"]), "SOURCE_CONTRACT_COMPONENT_IDENTITY:" + kind)
        evidence_refs.append(_member(member, actual, kind))
    regression_refs = contract.get("reviewed_regression_test_refs")
    need(isinstance(regression_refs, list) and regression_refs, "SOURCE_CONTRACT_REGRESSION_REFS")
    for index, row_ref in enumerate(regression_refs):
        need(isinstance(row_ref, dict) and set(row_ref) == {"path", "bytes", "sha256"},
             "REGRESSION_REF_SHAPE")
        actual, _, _ = read_ref(root, row_ref["path"], 4 * 1024 * 1024)
        need(actual == row_ref, "REGRESSION_REF_IDENTITY")
        evidence_refs.append(_member(f"proofs/source-transition/reviewed-regression-{index:02d}.py",
                                     actual, "reviewed-regression-test"))
    # Preserve immutable refs declared by the source contract as actual package
    # members; V8 and T01 are separately nested/verified by the writer.
    for key, rel in (("source contract", SOURCE_CONTRACT_REL),
                     ("source candidate", SOURCE_CANDIDATE_REL),
                     ("source review", SOURCE_REVIEW_REL), ("strict source result", STRICT_REL),
                     ("successor source freeze", FREEZE_REL), ("successor build", BUILD_CANDIDATE_REL),
                     ("canonical build after publication", CANONICAL_BUILD_REL),
                     ("native active deployment index", ACTIVE_INDEX_REL),
                     ("controller pretransition freeze", contract["immutable_controller_source_parent_snapshots"]["source_freeze_ref"]["path"]),
                     ("controller pretransition build", contract["immutable_controller_source_parent_snapshots"]["build_manifest_ref"]["path"])):
        add_evidence(rel, "proofs/source-transition/" + key.replace(" ", "-") + ".json", "transition-proof")

    proof_refs = []
    proof_items = [
        ("source_contract_ref", "source-contract.json"),
        ("source_transition_candidate_ref", "source-transition-candidate.json"),
        ("source_transition_root_review_ref", "source-transition-root-review.json"),
        ("strict_source_result_ref", "strict-source-result.json"),
        ("successor_source_freeze_ref", "successor-source-freeze.json"),
        ("successor_build_candidate_ref", "successor-build-candidate.json"),
        ("metadata_publication_protocol_ref", "publication-protocol.json"),
        ("metadata_publisher_input_manifest_ref", "publication-input-manifest.json"),
        ("metadata_publisher_source_ref", "metadata-publisher-source.py"),
        ("metadata_publisher_root_review_ref", "publication-root-review.json"),
        ("metadata_preflight_result_ref", "publication-preflight.json"),
        ("metadata_publication_terminal_ref", "publication-terminal.json"),
        ("metadata_publication_result_ref", "publication-result.json"),
        ("canonical_build_ref", "canonical-build-after-publication.json"),
        ("active_runtime_index_ref", "native-active-runtime-index.json"),
        ("controller_source_freeze_snapshot_ref", "controller-parent-freeze-snapshot.json"),
        ("controller_source_build_snapshot_ref", "controller-parent-build-snapshot.json"),
    ]
    for key, name in proof_items:
        proof_refs.append(_member("proofs/publication/" + name, refs[key]))
    native_parent_ref = {"path": "evidence/build/history/manifest.json.2731cf75f942e937a06d874f624c940b7031f5c4836ddde087cdb0d80fa04b3b.json",
        "bytes": 12278, "sha256": "2731cf75f942e937a06d874f624c940b7031f5c4836ddde087cdb0d80fa04b3b"}
    native_parent_actual, _, _ = read_ref(root, native_parent_ref["path"], 2 * 1024 * 1024)
    need(native_parent_actual == native_parent_ref, "NATIVE_PARENT_REF_IDENTITY")
    proof_refs.append(_member("proofs/native/immutable-native-parent-build.json", native_parent_ref))

    proposal = {
        "schema": "runtime99-source-delta-v9-input-manifest-v1",
        "status": "DRAFT_PACKAGE_INPUT_PROPOSAL_PENDING_ROOT_REVIEW_NOT_ADMISSION",
        "campaign_id": CAMPAIGN, "schema_version": 9, "reviewed_by": None,
        "refs": refs,
        **{key: refs[key] for key in ("parent_v8_archive_ref", "parent_v8_manifest_ref",
            "parent_v8_local_audit_ref", "parent_v8_descriptor_ref", "parent_v8_input_manifest_ref",
            "parent_v8_closure_ref", "parent_v8_root_review_ref")},
        "source_body_refs": source_body_refs, "native_artifact_refs": native_rows,
        "additional_evidence_refs": evidence_refs, "proof_refs": proof_refs,
        "publication_action_id": publication_action_id,
        "publication_result_ref": result_ref, "publication_terminal_ref": terminal_ref,
        "campaign_admission": False, "deployment_authorized": False, "dispatch_authorized": False,
        "query_invoked": False, "reserve_opened": False, "lambda_invoked": False,
        "full_qualification_claim": False,
    }
    return proposal


def write_proposal(root: Path, action_id: str) -> dict:
    proposal = collect(root, action_id)
    output = root / OUTPUT_REL
    need(not output.exists() and not output.is_symlink(), "OUTPUT_EXISTS_RECONCILE_MANUALLY")
    raw = canon(proposal)
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("xb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    dfd = os.open(output.parent, os.O_RDONLY)
    try:
        os.fsync(dfd)
    finally:
        os.close(dfd)
    return {"status": proposal["status"], "path": OUTPUT_REL, "bytes": len(raw), "sha256": sha(raw),
            "files_written": True, "network_used": False, "campaign_admission": False}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--publication-action-id", required=True)
    parser.add_argument("--root", type=Path, default=CAP)
    args = parser.parse_args()
    try:
        result = write_proposal(args.root.resolve(strict=True), args.publication_action_id)
    except (OSError, KeyError, TypeError, ValueError) as exc:
        print(json.dumps({"status": "REFUSED", "reason": str(exc), "files_written": False,
                          "network_used": False, "campaign_admission": False}, sort_keys=True))
        return 2
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
