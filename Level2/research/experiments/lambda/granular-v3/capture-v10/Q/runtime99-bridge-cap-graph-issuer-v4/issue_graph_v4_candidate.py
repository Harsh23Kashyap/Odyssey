#!/usr/bin/env python3
"""Fail-closed local issuer candidate for the runtime99 bridge/cap graph v3.

Default invocation is read-only: it validates pinned inputs and prints a plan.
The six fixed graph documents and their cap-candidate beforeimage are written only with
--apply-root-reviewed-graph and an independently pinned root decision. This
candidate never touches source/config/build/index/deployment data, never calls
cloud APIs, and never dispatches a query.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import stat
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
ISSUER_REL = "Q/runtime99-bridge-cap-graph-issuer-v3/issue_graph_v3_candidate.py"
INPUT_MANIFEST_REL = "Q/runtime99-bridge-cap-graph-issuer-v3/issuer-input-manifest-draft-v1.json"
REVIEWED_INPUT_MANIFEST_REL = "Q/runtime99-bridge-cap-graph-issuer-v3/issuer-input-manifest-v1.json"
ROOT_DECISION_REL = "Q/runtime99-bridge-cap-graph-issuer-v3/root-decision-v1.json"

TRI = "evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1"
BRIDGE_DIR = TRI + "/controller-runtime99-bridge-candidate-v1"
BRIDGE_CANDIDATE_REL = BRIDGE_DIR + "/bridge-candidate-v1.json"
BRIDGE_REVIEW_REL = BRIDGE_DIR + "/root-review-v1.json"
BRIDGE_ACTIVATION_REL = BRIDGE_DIR + "/activation-v1.json"
SOURCE_CANDIDATE_REL = BRIDGE_DIR + "/source-transition-candidate-v1.json"
SOURCE_REVIEW_REL = BRIDGE_DIR + "/source-transition-root-review-v1.json"
SOURCE_GATE_REL = "Q/runtime99-controller-allowlist-v22/strict-source-transition-result-v1.json"
BUILD_REKEY_TERMINAL_REL = "evidence/actions/cf0d886456224fce83aa7df337985b9e/terminal.json"
BUILD_REKEY_TERMINAL_BYTES = 18900
BUILD_REKEY_TERMINAL_SHA = "82d6db6701fac72638ba5baa88dab9b4ae8df914868d3933ef483c8c5330d73e"
BUILD_REKEY_RESULT_REL = "evidence/actions/cf0d886456224fce83aa7df337985b9e/runtime99-native-build-rekey-publication.json"
BUILD_REKEY_RESULT_BYTES = 24374
BUILD_REKEY_RESULT_SHA = "6663f212b6d7afab42f4e6e617d91a274e213258194ecf56be60c5b6cf7662f8"
FREEZE_REL = "evidence/source/freeze.json"
BUILD_REL = "evidence/build/manifest.json"
PARENT_FREEZE = "99a0fdc081f4435d23820418dc2d0b8ba85c9f2a2e208ce276e8dc2f0078b084"
PARENT_BUILD = "2731cf75f942e937a06d874f624c940b7031f5c4836ddde087cdb0d80fa04b3b"
PARENT_INDEX = "ee0745761bfaf68125cf4051736e0e11ea2b5455d81b5fc21cee3af650ef7fee"
PARENT_PACKAGE = "abb21034d154c6129e7dd73bfd63cc4e29f4f91759c0ac7245ac3daa375d1aad"
PARENT_LAYER = "eba0ae73fd2ec7a82d466fab5e705ae3e3a6ec94d5fdda2e679349fffe00224a"
PARENT_PREFIX = "harsh-lambda-granular-v3-r10-g99a0fdc081f4-2731cf75"
SUCCESSOR_FREEZE = "e6be8f2f3ce1e73fa1928bd407ef0ad751ac559b328a0a1da520f5f0b24fb7e1"
SUCCESSOR_BUILD = "ad368d561a38fcb5b78212fb6c65758ce329f2f37dd880b74705fe189d1b9504"
SUCCESSOR_BUILD_CANDIDATE_REL = "Q/runtime99-controller-allowlist-v22/postfreeze-build-candidate-v1.json"
CONTINUITY_REL = TRI + "/runtime99-continuity-v1/validation-result-v2.json"
CONTINUITY_CONTRACT_REL = TRI + "/runtime99-continuity-v1/contract.json"
CONTINUITY_VERIFIER_REL = TRI + "/candidate-v2/python/runtime99_readiness_continuity.py"
OWNER_REL = TRI + "/owner-consent-v1.json"
CAP_CANDIDATE_REL = TRI + "/candidate-v4.json"
CAP_REVIEW_REL = TRI + "/root-review-v4.json"
CAP_ACTIVATION_REL = TRI + "/activation-v4.json"
PARENT_INDEX_REL = ("evidence/deployment/generations/" + PARENT_FREEZE + "/" +
                    PARENT_BUILD + "/index.json")
HISTORY_REL = ("Q/runtime99-bridge-cap-graph-issuer-v3/history/" +
               "candidate-v4-before-f5e10e7022a899bcae45e8ee942f2d61b090b484f2e32cbd87b9a81f0abbe4d8.json")
RUNS_REL = "Q/runtime99-bridge-cap-graph-issuer-v3/runs"

SOURCE_FREEZE_BYTES = 15145652
SOURCE_BUILD_BYTES = 12278
SOURCE_GATE_BYTES = 18920
OWNER_BYTES = 1383
OWNER_SHA = "108ef096a82761318484006ab09373f22a603780c4d4a22b9d1822c716c2dc85"
CAP_V4_BYTES = 9243
CAP_V4_SHA = "f5e10e7022a899bcae45e8ee942f2d61b090b484f2e32cbd87b9a81f0abbe4d8"
CONTINUITY_BYTES = 59716
CONTINUITY_SHA = "13cf3eb13e7bcd7596acaf95200edcadbf7ff5b3aa37db48359d94790e5293f2"
CONTINUITY_CONTRACT_SHA = "5dc30b8c3103a95ee06ddf44038e6f45e33eff54dd7c1364aca39362f3294f5f"
CONTINUITY_VERIFIER_SHA = "3f5bec9dce404f9c39b13009f05e08ff095c33b5c0b4a5bc8657b67fd7b6938a"
CAP_PRODUCTION_PATHS = (
    "python/current_native_qualification_transition.py",
    "python/readiness_cell_cap_extension.py",
    "python/runtime99_controller_bridge.py",
    "python/runtime99_readiness_continuity.py",
)

class IssuerError(RuntimeError):
    pass


WRITE_STARTED = False


def require(ok: bool, code: str) -> None:
    if not ok:
        raise IssuerError(code)


def digest(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def canonical(value: object) -> bytes:
    return (json.dumps(value, sort_keys=True, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def safe_path(rel: str) -> Path:
    q = PurePosixPath(rel)
    require(isinstance(rel, str) and rel and not q.is_absolute() and q.as_posix() == rel
            and "\\" not in rel and all(part not in ("", ".", "..") for part in q.parts),
            "PATH_INVALID:" + str(rel))
    reserved_parts = {"reserve", "sealed", "sealed-reserve", "confirmation", "sealed-confirmation"}
    require(not any(part.lower() in reserved_parts for part in q.parts),
            "PATH_RESERVED_SCOPE:" + rel)
    p = ROOT
    for part in q.parts:
        p = p / part
        require(not p.is_symlink(), "PATH_SYMLINK:" + rel)
    return p


def read_bytes(rel: str, maximum: int = 32 * 1024 * 1024) -> bytes:
    p = safe_path(rel)
    require(p.is_file(), "PATH_MISSING:" + rel)
    before = p.stat()
    require(stat.S_ISREG(before.st_mode) and before.st_size <= maximum, "PATH_TYPE_SIZE:" + rel)
    data = p.read_bytes()
    after = p.stat()
    require(len(data) == before.st_size == after.st_size
            and (before.st_dev, before.st_ino, before.st_mtime_ns) ==
                (after.st_dev, after.st_ino, after.st_mtime_ns), "PATH_CHANGED:" + rel)
    return data


def read_json(rel: str, maximum: int = 32 * 1024 * 1024) -> dict:
    try:
        result = json.loads(read_bytes(rel, maximum))
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise IssuerError("JSON_INVALID:" + rel) from exc
    require(isinstance(result, dict), "JSON_NOT_OBJECT:" + rel)
    return result


def ref(rel: str, raw: bytes) -> dict:
    return {"path": rel, "bytes": len(raw), "sha256": digest(raw)}


def check_ref(rel: str, expected: dict, maximum: int = 32 * 1024 * 1024) -> bytes:
    raw = read_bytes(rel, maximum)
    require(expected == ref(rel, raw), "REF_DRIFT:" + rel)
    return raw


def load_input_manifest(path: str, expected_sha: str | None = None) -> tuple[dict, dict]:
    """Validate the parameter manifest and require its separate source closure.

    The checked-in draft intentionally has no closure. It is a schema/input
    contract only and must never yield an issuable graph. A future manifest can
    proceed only after its exact closure and closure review are pinned there.
    """
    require(path in (INPUT_MANIFEST_REL, REVIEWED_INPUT_MANIFEST_REL), "INPUT_MANIFEST_PATH")
    raw = read_bytes(path, 256 * 1024)
    actual_ref = ref(path, raw)
    if expected_sha is not None:
        require(digest(raw) == expected_sha, "INPUT_MANIFEST_SHA_MISMATCH")
    manifest = json.loads(raw)
    require(manifest.get("schema") == "runtime99-bridge-cap-graph-issuer-input-manifest-v3",
            "INPUT_MANIFEST_SCHEMA")
    require(manifest.get("writes_performed") is False
            and manifest.get("campaign_admission") is False
            and manifest.get("deployment_authorized") is False
            and manifest.get("query_invoked") is False,
            "INPUT_MANIFEST_AUTHORITY_FLAGS")
    require(manifest.get("issuer_candidate") == {"path": ISSUER_REL, "version": 3},
            "INPUT_MANIFEST_ISSUER_BINDING")
    scope = manifest.get("approved_cap_scope", {})
    require(scope.get("admission_module_ref") == {
                "path": "python/readiness_budget_epoch_admission.py", "bytes": 67992,
                "sha256": "90f785a27f53ee58f4b45e534a6431e60ceca67b6d645570cc2720eb0b014499"}
            and scope.get("cap_module_ref") == {
                "path": "python/readiness_cell_cap_extension.py", "bytes": 39502,
                "sha256": "dcc57c03d1dd84f6ad9d19e188d842c4ceacf7909763620509e3582f01715c2a"}
            and scope.get("owner_consent_ref") == {
                "path": OWNER_REL, "bytes": OWNER_BYTES, "sha256": OWNER_SHA}
            and scope.get("pending_cap_candidate_ref") == {
                "path": CAP_CANDIDATE_REL, "bytes": CAP_V4_BYTES,
                "sha256": CAP_V4_SHA},
            "INPUT_MANIFEST_CAP_SOURCE_REFS")
    require(scope.get("cell_count") == 40
            and scope.get("target_absolute_caps") == {
                "Q1-sf5-m10240-n1": 7, "Q3-sf2-m10240-n1": 9,
                "Q6-sf2-m10240-n1": 7, "Q6-sf5-m10240-n2": 6}
            and scope.get("additional_attempts_max") == 6
            and scope.get("shared_readiness_ceiling") == 231
            and scope.get("global_attempt_ceiling") == 15584
            and scope.get("all_previous_dispatches_remain_charged") is True
            and scope.get("all_other_cells_unchanged") is True
            and scope.get("dispatch_refunds") is False,
            "INPUT_MANIFEST_CAP_SCOPE")
    predecessor = manifest.get("predecessor_runtime", {})
    require(predecessor.get("source_freeze_sha256") == PARENT_FREEZE
            and predecessor.get("build_manifest_sha256") == PARENT_BUILD
            and predecessor.get("deployment_index_sha256") == PARENT_INDEX
            and predecessor.get("worker_package_sha256") == PARENT_PACKAGE
            and predecessor.get("telemetry_layer_sha256") == PARENT_LAYER
            and predecessor.get("function_prefix") == PARENT_PREFIX,
            "INPUT_MANIFEST_PARENT_RUNTIME")
    successor = manifest.get("successor_source_transition", {})
    expected_successor_refs = {
        "freeze_ref": (FREEZE_REL, SOURCE_FREEZE_BYTES, SUCCESSOR_FREEZE),
        "build_manifest_ref": (BUILD_REL, SOURCE_BUILD_BYTES, SUCCESSOR_BUILD),
        "build_candidate_ref": (SUCCESSOR_BUILD_CANDIDATE_REL, SOURCE_BUILD_BYTES, SUCCESSOR_BUILD),
        "strict_gate_result_ref": (SOURCE_GATE_REL, SOURCE_GATE_BYTES,
                                    "6d1a63d3cba1ab1c5f58d02798480ba1295831bbc5004b95fc1323ff0a8fa8fa"),
        "publication_terminal_ref": (BUILD_REKEY_TERMINAL_REL, BUILD_REKEY_TERMINAL_BYTES,
                                     BUILD_REKEY_TERMINAL_SHA),
        "publication_result_ref": (BUILD_REKEY_RESULT_REL, BUILD_REKEY_RESULT_BYTES,
                                    BUILD_REKEY_RESULT_SHA),
        "source_candidate_ref": (SOURCE_CANDIDATE_REL, 16957,
                                 "73bdd2f990be93582f47e6bb7cbfa0fab1c76ecedb4a730186b57e6432b7d093"),
        "source_root_review_ref": (SOURCE_REVIEW_REL, 13067,
                                   "37a96fc60af0cb51a9a7a9c73c95921f2c5ebccd76228b36720d6741555f784c"),
    }
    for name, (expected_path, expected_bytes, expected_sha) in expected_successor_refs.items():
        row = successor.get(name)
        require(row == {"path": expected_path, "bytes": expected_bytes, "sha256": expected_sha},
                "INPUT_MANIFEST_SUCCESSOR_REF:" + name)
        check_ref(expected_path, row, 32 * 1024 * 1024)
    continuity = manifest.get("preserved_runtime_continuity", {})
    require(continuity.get("contract_ref") == {
                "path": CONTINUITY_CONTRACT_REL, "bytes": 3642,
                "sha256": CONTINUITY_CONTRACT_SHA}
            and continuity.get("verifier_ref") == {
                "path": CONTINUITY_VERIFIER_REL, "bytes": 30706,
                "sha256": CONTINUITY_VERIFIER_SHA}
            and continuity.get("result_ref") == {
                "path": CONTINUITY_REL, "bytes": CONTINUITY_BYTES,
                "sha256": CONTINUITY_SHA},
            "INPUT_MANIFEST_CONTINUITY_REFS")
    require(continuity.get("required_current_dispatches") == 37
            and continuity.get("required_current_settled") == 37
            and continuity.get("required_current_eligible") == 37
            and continuity.get("new_native_qualification_claimed") is False
            and continuity.get("trace_reaudit_performed") is False
            and continuity.get("query_invoked") is False,
            "INPUT_MANIFEST_CONTINUITY_SCOPE")
    closure = manifest.get("source_package_closure", {})
    require(manifest.get("status") == "V5_SOURCE_PACKAGE_CLOSURE_VERIFIED_NOT_ADMISSION"
            and closure.get("status") == "V5_SOURCE_PACKAGE_CLOSURE_VERIFIED_NOT_ADMISSION"
            and isinstance(closure.get("closure_ref"), dict)
            and isinstance(closure.get("root_review_ref"), dict),
            "SOURCE_PACKAGE_CLOSURE_PENDING")
    closure_ref = closure["closure_ref"]
    closure_review_ref = closure["root_review_ref"]
    for label, item in (("closure", closure_ref), ("closure_review", closure_review_ref)):
        require(set(item) == {"path", "bytes", "sha256"}
                and isinstance(item["path"], str) and item["bytes"] > 0
                and len(item["sha256"]) == 64,
                "SOURCE_PACKAGE_CLOSURE_REF:" + label)
        raw_item = check_ref(item["path"], item, 4 * 1024 * 1024)
        parsed = json.loads(raw_item)
        if label == "closure":
            require(parsed.get("source_freeze_sha256") == SUCCESSOR_FREEZE
                    and parsed.get("build_manifest_sha256") == SUCCESSOR_BUILD,
                    "SOURCE_PACKAGE_CLOSURE_IDENTITY:" + label)
            archive = parsed.get("source_archive", {})
            objects = parsed.get("objects")
            members = parsed.get("members")
            counts = parsed.get("request_counts", {})
            require(parsed.get("schema") == "runtime99-source-package-v5-remote-closure-candidate-v1"
                    and parsed.get("status") ==
                        "V5_SOURCE_PACKAGE_AND_SIX_OBJECTS_FULL_GET_VERIFIED_NOT_FULL_QUALIFICATION"
                    and parsed.get("schema_version") == 5
                    and parsed.get("member_count") == 76
                    and archive.get("bytes") == 27230756
                    and archive.get("sha256") ==
                        "ed066900429dfe43da844c24f31451da18626d441071b4598589b3fc4b32fb00"
                    and archive.get("full_get_sha256_verified") is True
                    and archive.get("member_count") == 76
                    and isinstance(archive.get("key"), str) and archive.get("key")
                    and isinstance(archive.get("bucket"), str) and archive.get("bucket")
                    and isinstance(objects, list) and len(objects) == 6
                    and all(isinstance(obj, dict)
                            and obj.get("status") == "FULL_GET_SHA256_VERIFIED"
                            and isinstance(obj.get("get"), dict)
                            and obj["get"].get("http_status") == 200
                            and obj["get"].get("body_bytes") == obj.get("bytes")
                            and obj["get"].get("content_length") == obj.get("bytes")
                            and obj["get"].get("body_sha256") == obj.get("sha256")
                            and isinstance(obj["get"].get("request_id"), str)
                            and obj["get"].get("request_id")
                            for obj in objects)
                    and any(obj.get("sha256") == archive.get("sha256")
                            and obj.get("bytes") == archive.get("bytes") for obj in objects)
                    and counts.get("object_count") == 6
                    and counts.get("complete_get_attempts") == 6
                    and isinstance(members, list) and len(members) == 76
                    and len({row.get("archive_member") for row in members
                             if isinstance(row, dict)}) == 76
                    and all(isinstance(row, dict) and row.get("verified") is True
                            and isinstance(row.get("sha256"), str)
                            and isinstance(row.get("bytes"), int) and row["bytes"] >= 0
                            for row in members)
                    and parsed.get("campaign_admission") is False
                    and parsed.get("deployment_authorized") is False
                    and parsed.get("dispatch_authorized") is False
                    and parsed.get("full_qualification_claim") is False
                    and parsed.get("query_invoked") is False
                    and parsed.get("lambda_invoked") is False
                    and parsed.get("reserve_access") is False,
                    "SOURCE_PACKAGE_CLOSURE_NOT_FULL_GET")
        else:
            require(parsed.get("schema") == "runtime99-source-package-v5-s3-preservation-review-v1"
                    and parsed.get("status") ==
                        "ROOT_APPROVED_RUNTIME99_V5_SOURCE_PACKAGE_S3_PRESERVATION_ONLY"
                    and parsed.get("campaign_admission") is False
                    and parsed.get("deployment_authorized") is False
                    and parsed.get("dispatch_authorized") is False
                    and parsed.get("full_qualification_claim") is False
                    and parsed.get("query_invoked") is False
                    and parsed.get("lambda_invoked") is False
                    and parsed.get("reserve_access") is False,
                    "SOURCE_PACKAGE_CLOSURE_REVIEW_STATE")
    closure_value = json.loads(check_ref(closure_ref["path"], closure_ref, 4 * 1024 * 1024))
    require(closure_value.get("root_preservation_review_ref") == closure_review_ref,
            "SOURCE_PACKAGE_ROOT_REVIEW_BINDING")
    closure_review = json.loads(read_bytes(closure_review_ref["path"], 512 * 1024))
    approved_objects = [
        {key: obj[key] for key in ("path", "bytes", "sha256", "object_name")}
        for obj in closure_value["objects"]
        if obj.get("path") != closure_review_ref["path"]
    ]
    require(closure_review.get("descriptor_ref") == closure_value.get("source_descriptor_ref")
            and closure_review.get("uploader_ref") == closure_value.get("uploader_ref")
            and closure_review.get("approved_object_refs") == approved_objects,
            "SOURCE_PACKAGE_ROOT_REVIEW_OBJECT_BINDING")
    return manifest, actual_ref


def derive_graph(input_manifest: dict, input_manifest_ref: dict) -> dict:
    # Successful local publication is required; a candidate build alone is not
    # accepted as canonical successor state.
    terminal_raw = read_bytes(BUILD_REKEY_TERMINAL_REL, 2 * 1024 * 1024)
    terminal = json.loads(terminal_raw)
    require(len(terminal_raw) == BUILD_REKEY_TERMINAL_BYTES
            and digest(terminal_raw) == BUILD_REKEY_TERMINAL_SHA
            and terminal.get("operation") == "runtime99-native-build-rekey-v3"
            and terminal.get("status") == "SUCCEEDED" and terminal.get("exit_code") == 0,
            "SUCCESSOR_BUILD_PUBLICATION_NOT_SUCCEEDED")
    build_rekey_terminal_ref = ref(BUILD_REKEY_TERMINAL_REL, terminal_raw)
    publication_raw = read_bytes(BUILD_REKEY_RESULT_REL, 2 * 1024 * 1024)
    publication = json.loads(publication_raw)
    publication_binding = publication.get("source_transition", {}).get("binding", {})
    require(len(publication_raw) == BUILD_REKEY_RESULT_BYTES
            and digest(publication_raw) == BUILD_REKEY_RESULT_SHA
            and publication.get("status") == "RUNTIME99_CONTROLLER_REKEY_PUBLISHED_NOT_FRESH_NATIVE_BUILD"
            and publication.get("successor_build_ref") ==
                ref(SUCCESSOR_BUILD_CANDIDATE_REL,
                    read_bytes(SUCCESSOR_BUILD_CANDIDATE_REL, 2 * 1024 * 1024))
            and publication_binding.get("successor") == {
                "source_freeze_sha256": SUCCESSOR_FREEZE,
                "build_manifest_sha256": SUCCESSOR_BUILD}
            and publication.get("source_candidate_ref") == {
                "path": SOURCE_CANDIDATE_REL, "bytes": 16957,
                "sha256": "73bdd2f990be93582f47e6bb7cbfa0fab1c76ecedb4a730186b57e6432b7d093"}
            and publication.get("source_transition_review_ref") == {
                "path": SOURCE_REVIEW_REL, "bytes": 13067,
                "sha256": "37a96fc60af0cb51a9a7a9c73c95921f2c5ebccd76228b36720d6741555f784c"}
            and publication.get("campaign_admission") is False
            and publication.get("deployment_authorized") is False
            and publication.get("query_invoked") is False
            and publication.get("reserve_opened") is False,
            "SUCCESSOR_BUILD_PUBLICATION_RESULT_NOT_BOUND")

    freeze_raw = read_bytes(FREEZE_REL, 32 * 1024 * 1024)
    build_raw = read_bytes(BUILD_REL, 2 * 1024 * 1024)
    require(len(freeze_raw) == SOURCE_FREEZE_BYTES and digest(freeze_raw) == SUCCESSOR_FREEZE,
            "SUCCESSOR_FREEZE_MISMATCH")
    require(len(build_raw) == SOURCE_BUILD_BYTES and digest(build_raw) == SUCCESSOR_BUILD,
            "SUCCESSOR_BUILD_MISMATCH")
    build = json.loads(build_raw)
    require(build.get("source_freeze_sha256") == SUCCESSOR_FREEZE,
            "SUCCESSOR_BUILD_FREEZE_BINDING")

    source_raw = read_bytes(SOURCE_CANDIDATE_REL, 2 * 1024 * 1024)
    source = json.loads(source_raw)
    source_review_raw = read_bytes(SOURCE_REVIEW_REL, 2 * 1024 * 1024)
    source_review = json.loads(source_review_raw)
    gate_raw = read_bytes(SOURCE_GATE_REL, 2 * 1024 * 1024)
    gate = json.loads(gate_raw)
    binding = gate.get("binding", {})
    require(len(gate_raw) == SOURCE_GATE_BYTES
            and gate.get("status") == "QUALIFIED_NATIVE_RUNTIME99_CONTROLLER_SOURCE_TRANSITION"
            and binding.get("status") == "RUNTIME99_CONTROLLER_SOURCE_TRANSITION_VERIFIED_NOT_ADMISSION"
            and digest(gate_raw) == "6d1a63d3cba1ab1c5f58d02798480ba1295831bbc5004b95fc1323ff0a8fa8fa"
            and binding.get("successor") == {"source_freeze_sha256": SUCCESSOR_FREEZE,
                                               "build_manifest_sha256": SUCCESSOR_BUILD},
            "STRICT_SOURCE_GATE_NOT_CURRENT_SUCCESSOR")
    require(source_review.get("candidate_ref") == ref(SOURCE_CANDIDATE_REL, source_raw)
            and source_review.get("status") == "ROOT_REVIEWED_NATIVE_READINESS_SOURCE_TRANSITION"
            and source.get("status") == "RUNTIME99_CONTROLLER_SOURCE_TRANSITION_CANDIDATE_NOT_ADMISSION",
            "SOURCE_TRANSITION_REVIEW_BINDING")
    require(source.get("successor_freeze_ref") == ref(FREEZE_REL, freeze_raw)
            and source.get("successor_build_ref") == ref(SUCCESSOR_BUILD_CANDIDATE_REL, build_raw),
            "SOURCE_TRANSITION_SUCCESSOR_BINDING")
    require(binding.get("changed_paths") == source.get("source_patch_paths"),
            "SOURCE_PATCH_PATH_SET")
    require(binding.get("campaign_admission") is False
            and binding.get("deployment_authorized") is False
            and binding.get("scientific_qualification_reuse") is False,
            "SOURCE_GATE_AUTHORITY_FLAGS")

    owner_raw = read_bytes(OWNER_REL, 64 * 1024)
    owner = json.loads(owner_raw)
    require(len(owner_raw) == OWNER_BYTES and digest(owner_raw) == OWNER_SHA
            and owner.get("schema") == "readiness-three-cell-owner-consent-v1"
            and owner.get("status") == "OWNER_APPROVED_NOT_ACTIVATED"
            and owner.get("activation_issued") is False
            and owner.get("lambda_invocation_authorized_by_this_receipt_alone") is False,
            "OWNER_CONSENT_NOT_EXACT_PENDING")
    expected_cells = [
        {"cell_id": "Q6-sf2-m10240-n1", "old_absolute_cap": 5, "new_absolute_cap": 7,
         "additional_attempts_max": 2},
        {"cell_id": "Q1-sf5-m10240-n1", "old_absolute_cap": 5, "new_absolute_cap": 7,
         "additional_attempts_max": 2},
        {"cell_id": "Q6-sf5-m10240-n2", "old_absolute_cap": 4, "new_absolute_cap": 6,
         "additional_attempts_max": 2},
    ]
    require(owner.get("cells") == expected_cells and owner.get("maximum_additional_attempts") == 6
            and owner.get("shared_readiness_ceiling") == 231
            and owner.get("global_attempt_ceiling") == 15584
            and owner.get("all_previous_dispatches_remain_charged") is True
            and owner.get("all_other_cells_unchanged") is True
            and owner.get("dispatch_refunds") is False,
            "OWNER_SCOPE_MISMATCH")

    continuity_raw = read_bytes(CONTINUITY_REL, 2 * 1024 * 1024)
    continuity = json.loads(continuity_raw)
    contract_raw = read_bytes(CONTINUITY_CONTRACT_REL, 128 * 1024)
    verifier_raw = read_bytes(CONTINUITY_VERIFIER_REL, 512 * 1024)
    require(len(continuity_raw) == CONTINUITY_BYTES and digest(continuity_raw) == CONTINUITY_SHA
            and continuity.get("schema") == "readiness-runtime99-continuity-result-v1"
            and continuity.get("status") == "SAME_RUNTIME_37_ELIGIBLE_ROWS_BOUND_NOT_NEW_QUALIFICATION"
            and continuity.get("source_freeze_sha256") == PARENT_FREEZE
            and continuity.get("build_manifest_sha256") == PARENT_BUILD
            and continuity.get("deployment_index_sha256") == PARENT_INDEX
            and continuity.get("current_dispatches") == continuity.get("current_settled") ==
                continuity.get("current_eligible") == 37
            and continuity.get("new_native_qualification_claimed") is False
            and continuity.get("query_invoked") is False
            and continuity.get("trace_reaudit_performed") is False
            and continuity.get("reserve_opened") is False
            and continuity.get("campaign_admission") is False
            and continuity.get("deployment_authorized") is False,
            "CONTINUITY_RESULT_NOT_EXACT_37")
    preserved = continuity.get("preserved_attempts")
    require(isinstance(preserved, list) and len(preserved) == 37
            and len({row.get("attempt_id") for row in preserved if isinstance(row, dict)}) == 37
            and len({row.get("cell_id") for row in preserved if isinstance(row, dict)}) == 37
            and len({row.get("request_static_sha256") for row in preserved if isinstance(row, dict)}) == 37,
            "CONTINUITY_37_ROW_IDENTITIES")
    require(digest(contract_raw) == "5dc30b8c3103a95ee06ddf44038e6f45e33eff54dd7c1364aca39362f3294f5f"
            and digest(verifier_raw) == "3f5bec9dce404f9c39b13009f05e08ff095c33b5c0b4a5bc8657b67fd7b6938a",
            "CONTINUITY_CODE_DRIFT")

    index_raw = read_bytes(PARENT_INDEX_REL, 4 * 1024 * 1024)
    index = json.loads(index_raw)
    require(digest(index_raw) == PARENT_INDEX
            and index.get("generation") == {
                "source_freeze_sha256": PARENT_FREEZE,
                "build_manifest_sha256": PARENT_BUILD,
                "worker_package_sha256": PARENT_PACKAGE,
                "telemetry_layer_sha256": PARENT_LAYER,
                "function_prefix": PARENT_PREFIX,
            }, "PARENT_RUNTIME_INDEX_CHANGED")
    require(build.get("package_sha256") == PARENT_PACKAGE
            and build.get("telemetry_layer_sha256") == PARENT_LAYER,
            "NATIVE_PACKAGE_LAYER_NOT_PRESERVED")
    native_fields = ("bootstrap_sha256", "extension_sha256", "launcher_sha256",
                     "remote_trace_memory_identity", "build_toolchain", "architecture",
                     "bootstrap_build_profile", "extension_build_profile",
                     "extension_profile_override", "extension_payload_install_path",
                     "launcher_rlimit_as_bytes")
    parent_build_raw = read_bytes("evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1/candidate-v1/runtime99-parent-v1/build-manifest.json", 2 * 1024 * 1024)
    parent_build = json.loads(parent_build_raw)
    require(all(parent_build.get(key) == build.get(key) for key in native_fields),
            "NATIVE_BUILD_FIELDS_CHANGED")

    source_ref = ref(SOURCE_CANDIDATE_REL, source_raw)
    source_review_ref = ref(SOURCE_REVIEW_REL, source_review_raw)
    successor_freeze_ref = ref(FREEZE_REL, freeze_raw)
    successor_build_ref = ref(SUCCESSOR_BUILD_CANDIDATE_REL, build_raw)
    owner_ref = ref(OWNER_REL, owner_raw)
    continuity_refs = {
        "contract_ref": ref(CONTINUITY_CONTRACT_REL, contract_raw),
        "verifier_ref": ref(CONTINUITY_VERIFIER_REL, verifier_raw),
        "result_ref": ref(CONTINUITY_REL, continuity_raw),
    }
    parent_refs = source.get("parent_refs", {})
    require(set(parent_refs) == {"freeze", "build", "index"}, "SOURCE_PARENT_REFS")
    for key, expected in (("freeze", PARENT_FREEZE), ("build", PARENT_BUILD), ("index", PARENT_INDEX)):
        require(parent_refs[key].get("sha256") == expected, "SOURCE_PARENT_REF:" + key)
        check_ref(parent_refs[key]["path"], parent_refs[key])

    closure = input_manifest["source_package_closure"]
    closure_ref = closure["closure_ref"]
    closure_review_ref = closure["root_review_ref"]
    bridge_candidate = {
        "schema": "runtime99-controller-bridge-candidate-v1",
        "status": "RUNTIME99_CONTROLLER_SUCCESSOR_BRIDGE_CANDIDATE_NOT_ACTIVE",
        "parent_runtime": {
            "source_freeze_sha256": PARENT_FREEZE,
            "build_manifest_sha256": PARENT_BUILD,
            "deployment_index_sha256": PARENT_INDEX,
            "worker_package_sha256": PARENT_PACKAGE,
            "telemetry_layer_sha256": PARENT_LAYER,
            "function_prefix": PARENT_PREFIX,
        },
        "parent_freeze_ref": parent_refs["freeze"],
        "parent_build_ref": parent_refs["build"],
        "parent_index_ref": parent_refs["index"],
        "owner_consent_ref": owner_ref,
        "runtime_continuity": continuity_refs,
        "source_transition_candidate_ref": source_ref,
        "source_transition_review_ref": source_review_ref,
        "source_package_closure_ref": closure_ref,
        "source_package_closure_review_ref": closure_review_ref,
        "issuer_input_manifest_ref": input_manifest_ref,
        "successor_freeze_ref": successor_freeze_ref,
        "successor_build_ref": successor_build_ref,
        "controller_patch_paths": binding["changed_paths"],
        "current_runtime_identity_unchanged": True,
        "predecessor_551_rows_eligible": False,
        "new_measurements_claimed": False,
        "campaign_admission": False,
        "deployment_authorized": False,
        "scientific_qualification_reuse": False,
    }
    bridge_candidate_raw = canonical(bridge_candidate)
    bridge_candidate_ref = ref(BRIDGE_CANDIDATE_REL, bridge_candidate_raw)

    cap_before_raw = read_bytes(CAP_CANDIDATE_REL, 512 * 1024)
    require(len(cap_before_raw) == CAP_V4_BYTES and digest(cap_before_raw) == CAP_V4_SHA,
            "CAP_CANDIDATE_V4_BEFOREIMAGE_NOT_PINNED")
    return {
        "source": {"candidate_ref": source_ref, "review_ref": source_review_ref,
                   "strict_gate_ref": ref(SOURCE_GATE_REL, gate_raw)},
        "successor": {"freeze_ref": successor_freeze_ref, "build_ref": successor_build_ref},
        "publication": {"build_rekey_terminal_ref": build_rekey_terminal_ref,
                        "build_rekey_result_ref": ref(BUILD_REKEY_RESULT_REL, publication_raw)},
        "parent_runtime": {"freeze_sha256": PARENT_FREEZE, "build_sha256": PARENT_BUILD,
                           "index_ref": ref(PARENT_INDEX_REL, index_raw),
                           "worker_package_sha256": PARENT_PACKAGE,
                           "telemetry_layer_sha256": PARENT_LAYER,
                           "function_prefix": PARENT_PREFIX},
        "owner": owner_ref,
        "continuity": continuity_refs,
        "issuer_input_manifest_ref": input_manifest_ref,
        "source_package_closure_ref": closure_ref,
        "source_package_closure_review_ref": closure_review_ref,
        "bridge_candidate": bridge_candidate,
        "bridge_candidate_raw": bridge_candidate_raw,
        "bridge_candidate_ref": bridge_candidate_ref,
        "cap_candidate_original_ref": ref(CAP_CANDIDATE_REL, cap_before_raw),
        "cap_candidate_original_raw": cap_before_raw,
    }


def parse_iso_utc(value: object) -> str:
    require(isinstance(value, str), "ROOT_DECISION_TIMESTAMP_MISSING")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise IssuerError("ROOT_DECISION_TIMESTAMP_INVALID") from exc
    require(parsed.tzinfo is not None and parsed.utcoffset() == timezone.utc.utcoffset(parsed),
            "ROOT_DECISION_TIMESTAMP_NOT_UTC")
    return parsed.isoformat()


def expected_write_paths() -> list[str]:
    return sorted((BRIDGE_CANDIDATE_REL, BRIDGE_REVIEW_REL, BRIDGE_ACTIVATION_REL,
                   CAP_CANDIDATE_REL, CAP_REVIEW_REL, CAP_ACTIVATION_REL, HISTORY_REL))


def validate_root_decision(path: str, expected_sha: str, graph: dict) -> tuple[dict, dict]:
    require(path == ROOT_DECISION_REL, "ROOT_DECISION_PATH")
    raw = read_bytes(path, 256 * 1024)
    require(digest(raw) == expected_sha, "ROOT_DECISION_SHA_MISMATCH")
    decision = json.loads(raw)
    require(decision.get("schema") == "runtime99-bridge-cap-graph-issuer-root-decision-v3"
            and decision.get("status") == "ROOT_APPROVED_LOCAL_BRIDGE_CAP_GRAPH_WRITES_ONLY_V3",
            "ROOT_DECISION_STATE")
    require(decision.get("mode") == "LOCAL_GRAPH_ISSUANCE_ONLY"
            and decision.get("issuer_ref") == ref(ISSUER_REL, read_bytes(ISSUER_REL, 2 * 1024 * 1024)),
            "ROOT_DECISION_ISSUER_OR_MODE")
    require(decision.get("issuer_input_manifest_ref") == graph["issuer_input_manifest_ref"],
            "ROOT_DECISION_INPUT_MANIFEST_REF")
    require(decision.get("source_package_closure_ref") == graph["source_package_closure_ref"]
            and decision.get("source_package_closure_review_ref") ==
                graph["source_package_closure_review_ref"],
            "ROOT_DECISION_SOURCE_PACKAGE_CLOSURE_REFS")
    expected_core = {
        "source_freeze_ref": graph["successor"]["freeze_ref"],
        "successor_build_ref": graph["successor"]["build_ref"],
        "build_rekey_terminal_ref": graph["publication"]["build_rekey_terminal_ref"],
        "build_rekey_result_ref": graph["publication"]["build_rekey_result_ref"],
        "strict_source_gate_ref": graph["source"]["strict_gate_ref"],
        "source_candidate_ref": graph["source"]["candidate_ref"],
        "source_review_ref": graph["source"]["review_ref"],
        "runtime_parent": graph["parent_runtime"],
        "owner_consent_ref": graph["owner"],
        "runtime_continuity_result_ref": graph["continuity"]["result_ref"],
        "owner_scope": {
            "cells": [
                {"cell_id": "Q6-sf2-m10240-n1", "old_absolute_cap": 5,
                 "new_absolute_cap": 7, "additional_attempts_max": 2},
                {"cell_id": "Q1-sf5-m10240-n1", "old_absolute_cap": 5,
                 "new_absolute_cap": 7, "additional_attempts_max": 2},
                {"cell_id": "Q6-sf5-m10240-n2", "old_absolute_cap": 4,
                 "new_absolute_cap": 6, "additional_attempts_max": 2},
            ],
            "maximum_additional_attempts": 6,
            "shared_readiness_ceiling": 231,
            "global_attempt_ceiling": 15584,
            "all_previous_dispatches_remain_charged": True,
            "all_other_cells_unchanged": True,
            "dispatch_refunds": False,
        },
        "allowed_write_paths": expected_write_paths(),
        "execution_receipt_root": RUNS_REL,
        "pre_cap_candidate_ref": graph["cap_candidate_original_ref"],
    }
    for key, value in expected_core.items():
        require(decision.get(key) == value, "ROOT_DECISION_SCOPE:" + key)
    for flag in ("campaign_admission", "deployment_authorized", "query_invoked",
                 "scientific_qualification_reuse", "cloud_calls_authorized"):
        require(decision.get(flag) is False, "ROOT_DECISION_FLAG:" + flag)
    review_time = parse_iso_utc(decision.get("reviewed_utc"))
    require(decision.get("reviewed_by") == "root", "ROOT_DECISION_REVIEWER")
    return decision, {"ref": ref(path, raw), "reviewed_utc": review_time}


def build_docs(graph: dict, decision: dict, decision_ref: dict, issued_utc: str) -> dict[str, bytes]:
    candidate = graph["bridge_candidate"]
    candidate_ref = graph["bridge_candidate_ref"]
    owner_ref = graph["owner"]
    continuity = graph["continuity"]
    source_candidate_ref = graph["source"]["candidate_ref"]
    source_review_ref = graph["source"]["review_ref"]
    successor_freeze_ref = graph["successor"]["freeze_ref"]
    successor_build_ref = graph["successor"]["build_ref"]
    patches = candidate["controller_patch_paths"]
    review_time = decision_ref["reviewed_utc"]

    bridge_review = {
        "schema": "runtime99-controller-bridge-root-review-v1",
        "status": "ROOT_REVIEWED_RUNTIME99_CONTROLLER_SUCCESSOR_BRIDGE",
        "candidate_ref": candidate_ref,
        "owner_consent_ref": owner_ref,
        "runtime_continuity_result_ref": continuity["result_ref"],
        "source_transition_candidate_ref": source_candidate_ref,
        "source_transition_review_ref": source_review_ref,
        "source_package_closure_ref": graph["source_package_closure_ref"],
        "source_package_closure_review_ref": graph["source_package_closure_review_ref"],
        "issuer_input_manifest_ref": graph["issuer_input_manifest_ref"],
        "successor_freeze_ref": successor_freeze_ref,
        "successor_build_ref": successor_build_ref,
        "controller_patch_paths": patches,
        "reviewed_by": "root",
        "reviewed_utc": review_time,
        "root_decision_ref": decision_ref["ref"],
        "campaign_admission": False,
        "deployment_authorized": False,
        "scientific_qualification_reuse": False,
    }
    bridge_review_raw = canonical(bridge_review)
    bridge_review_ref = ref(BRIDGE_REVIEW_REL, bridge_review_raw)

    bridge_activation = {
        "schema": "runtime99-controller-bridge-activation-v1",
        "status": "ACTIVE_RUNTIME99_CONTROLLER_SUCCESSOR_BRIDGE",
        "candidate_ref": candidate_ref,
        "root_review_ref": bridge_review_ref,
        "owner_consent_ref": owner_ref,
        "runtime_continuity_result_ref": continuity["result_ref"],
        "source_transition_candidate_ref": source_candidate_ref,
        "source_transition_review_ref": source_review_ref,
        "source_package_closure_ref": graph["source_package_closure_ref"],
        "source_package_closure_review_ref": graph["source_package_closure_review_ref"],
        "issuer_input_manifest_ref": graph["issuer_input_manifest_ref"],
        "successor_freeze_ref": successor_freeze_ref,
        "successor_build_ref": successor_build_ref,
        "issued_by": "root",
        "issued_utc": issued_utc,
        "root_decision_ref": decision_ref["ref"],
        "campaign_admission": False,
        "deployment_authorized": False,
        "scientific_qualification_reuse": False,
    }
    bridge_activation_raw = canonical(bridge_activation)
    bridge_activation_ref = ref(BRIDGE_ACTIVATION_REL, bridge_activation_raw)
    bridge_refs = {"candidate_ref": candidate_ref,
                   "root_review_ref": bridge_review_ref,
                   "activation_ref": bridge_activation_ref}

    cap_original_raw = read_bytes(CAP_CANDIDATE_REL, 512 * 1024)
    cap_candidate = json.loads(cap_original_raw)
    require(ref(CAP_CANDIDATE_REL, cap_original_raw) == graph["cap_candidate_original_ref"],
            "CAP_CANDIDATE_CHANGED_AFTER_PREVIEW")
    require(cap_candidate.get("schema") == "readiness-cell-cap-extension-three-cell-candidate-v4"
            and cap_candidate.get("status") == "OWNER_APPROVED_ROOT_REVIEW_PENDING",
            "CAP_CANDIDATE_V4_STATE")
    cap_candidate["runtime99_bridge_refs"] = bridge_refs
    cap_candidate["issuer_input_manifest_ref"] = graph["issuer_input_manifest_ref"]
    cap_candidate["source_package_closure_ref"] = graph["source_package_closure_ref"]
    cap_candidate["source_package_closure_review_ref"] = graph["source_package_closure_review_ref"]
    cap_candidate_raw = canonical(cap_candidate)
    cap_candidate_ref = ref(CAP_CANDIDATE_REL, cap_candidate_raw)

    owner = json.loads(read_bytes(OWNER_REL, 64 * 1024))
    approval_call_id = owner.get("approval_source", {}).get("call_id")
    require(isinstance(approval_call_id, str) and approval_call_id,
            "OWNER_APPROVAL_CALL_ID_MISSING")
    scope_sha = digest(json.dumps(cap_candidate["scope"], sort_keys=True,
                                 separators=(",", ":")).encode())
    source_candidate = json.loads(read_bytes(SOURCE_CANDIDATE_REL, 2 * 1024 * 1024))
    production_patch = [
        {"path": path, **source_candidate["source_patch_map"][path]["after"]}
        for path in sorted(CAP_PRODUCTION_PATHS)
    ]
    require({row["path"] for row in production_patch} == set(CAP_PRODUCTION_PATHS),
            "CAP_PATCH_BINDING_INCOMPLETE")
    cap_review = {
        "schema": "readiness-cell-cap-extension-three-cell-root-review-v4",
        "status": "ROOT_REVIEWED_READINESS_THREE_CELL_CAP_EXTENSION_V4",
        "candidate_ref": cap_candidate_ref,
        "owner_consent_ref": owner_ref,
        "scope_sha256": scope_sha,
        "owner_approval_call_id": approval_call_id,
        "runtime99_bridge_refs": bridge_refs,
        "issuer_input_manifest_ref": graph["issuer_input_manifest_ref"],
        "source_package_closure_ref": graph["source_package_closure_ref"],
        "source_package_closure_review_ref": graph["source_package_closure_review_ref"],
        "runtime_continuity": {
            "contract_ref": continuity["contract_ref"],
            "verifier_ref": continuity["verifier_ref"],
            "result_ref": continuity["result_ref"],
        },
        "production_patch": production_patch,
        "reviewed_by": "root",
        "reviewed_utc": review_time,
        "root_decision_ref": decision_ref["ref"],
        "campaign_admission": False,
        "deployment_authorized": False,
    }
    cap_review_raw = canonical(cap_review)
    cap_review_ref = ref(CAP_REVIEW_REL, cap_review_raw)
    cap_activation = {
        "schema": "readiness-cell-cap-extension-three-cell-activation-v4",
        "status": "ACTIVE_FOR_THREE_CELL_CAP_EXTENSION_V4",
        "candidate_ref": cap_candidate_ref,
        "owner_consent_ref": owner_ref,
        "root_review_ref": cap_review_ref,
        "owner_approval_call_id": approval_call_id,
        "scope_sha256": scope_sha,
        "runtime_continuity_result_ref": continuity["result_ref"],
        "runtime99_bridge_refs": bridge_refs,
        "issuer_input_manifest_ref": graph["issuer_input_manifest_ref"],
        "source_package_closure_ref": graph["source_package_closure_ref"],
        "source_package_closure_review_ref": graph["source_package_closure_review_ref"],
        "production_patch": production_patch,
        "issued_by": "root",
        "issued_utc": issued_utc,
        "root_decision_ref": decision_ref["ref"],
        "campaign_admission": False,
        "deployment_authorized": False,
        "dispatch_refunds": False,
    }
    cap_activation_raw = canonical(cap_activation)

    return {
        BRIDGE_CANDIDATE_REL: canonical(candidate),
        BRIDGE_REVIEW_REL: bridge_review_raw,
        BRIDGE_ACTIVATION_REL: bridge_activation_raw,
        CAP_CANDIDATE_REL: cap_candidate_raw,
        CAP_REVIEW_REL: cap_review_raw,
        CAP_ACTIVATION_REL: cap_activation_raw,
    }


def write_new_exclusive(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
    try:
        with os.fdopen(fd, "wb", closefd=False) as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
    finally:
        os.close(fd)
    os.chmod(path, 0o644)
    dfd = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(dfd)
    finally:
        os.close(dfd)


def write_atomic_replace(path: Path, data: bytes) -> None:
    # Used only for the cap candidate after its exact before image has been
    # preserved. Fixed evidence paths must be regular non-symlink files.
    require(not path.is_symlink() and path.is_file(), "CAP_CANDIDATE_TARGET_UNSAFE")
    temp = path.with_name(path.name + ".issuer-tmp-" + uuid.uuid4().hex)
    write_new_exclusive(temp, data)
    os.replace(temp, path)
    dfd = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(dfd)
    finally:
        os.close(dfd)


def validate_postwrite() -> dict:
    sys.path.insert(0, str(ROOT / "python"))
    import runtime99_controller_bridge
    import readiness_cell_cap_extension

    provenance = runtime99_controller_bridge.validate_active_bridge_authority(ROOT)
    config = json.loads(read_bytes("config/campaign.json", 2 * 1024 * 1024))
    epoch = json.loads(read_bytes("python/readiness_budget_epoch_contract.json", 2 * 1024 * 1024))
    baseline = epoch["scope"]["baseline_current_campaign_dispatches"]
    base_caps = {cell: count + 2 for cell, count in baseline.items()}
    amendment = json.loads(read_bytes("python/readiness_cell_cap_amendment.json", 128 * 1024))
    prior_caps = {row["cell_id"]: row["new_cell_cap"] for row in amendment.get("cells", [])}
    caps = readiness_cell_cap_extension.apply_readiness_cell_cap_extension(
        ROOT, config, base_caps, prior_caps)
    expected_targets = {
        "Q3-sf2-m10240-n1": 9,
        "Q6-sf2-m10240-n1": 7,
        "Q1-sf5-m10240-n1": 7,
        "Q6-sf5-m10240-n2": 6,
    }
    for cell, value in expected_targets.items():
        require(caps.get(cell) == value, "POSTWRITE_CAP_TARGET:" + cell)
    require(len(caps) == 40 and config.get("attempt_ceiling") == 15584,
            "POSTWRITE_BUDGET_ENVELOPE")
    return {"bridge_status": provenance.get("status"),
            "runtime_index_sha256": provenance.get("runtime_deployment_index_sha256"),
            "caps_count": len(caps), "target_caps": expected_targets,
            "shared_readiness_ceiling": 231, "global_attempt_ceiling": 15584,
            "campaign_admission": False, "deployment_authorized": False,
            "query_invoked": False}


def run_readonly_plan(input_manifest_path: str, input_manifest_sha: str | None) -> dict:
    input_manifest, input_manifest_ref = load_input_manifest(input_manifest_path, input_manifest_sha)
    graph = derive_graph(input_manifest, input_manifest_ref)
    plan = {
        "schema": "runtime99-bridge-cap-graph-issuer-plan-v3",
        "status": "READ_ONLY_PLAN_ROOT_DECISION_REQUIRED",
        "issuer_ref": ref(ISSUER_REL, read_bytes(ISSUER_REL, 2 * 1024 * 1024)),
        "issuer_input_manifest_ref": graph["issuer_input_manifest_ref"],
        "source_package_closure_ref": graph["source_package_closure_ref"],
        "source_package_closure_review_ref": graph["source_package_closure_review_ref"],
        "source": graph["source"],
        "successor": graph["successor"],
        "publication": graph["publication"],
        "runtime_parent": graph["parent_runtime"],
        "owner_consent_ref": graph["owner"],
        "owner_scope": {
            "cells": [
                {"cell_id": "Q6-sf2-m10240-n1", "old_absolute_cap": 5,
                 "new_absolute_cap": 7, "additional_attempts_max": 2},
                {"cell_id": "Q1-sf5-m10240-n1", "old_absolute_cap": 5,
                 "new_absolute_cap": 7, "additional_attempts_max": 2},
                {"cell_id": "Q6-sf5-m10240-n2", "old_absolute_cap": 4,
                 "new_absolute_cap": 6, "additional_attempts_max": 2},
            ],
            "maximum_additional_attempts": 6,
            "shared_readiness_ceiling": 231,
            "global_attempt_ceiling": 15584,
            "all_previous_dispatches_remain_charged": True,
            "all_other_cells_unchanged": True,
            "dispatch_refunds": False,
        },
        "runtime_continuity_refs": graph["continuity"],
        "bridge_candidate_ref_if_materialized": graph["bridge_candidate_ref"],
        "pre_cap_candidate_ref": graph["cap_candidate_original_ref"],
        "allowed_write_paths": expected_write_paths(),
        "execution_receipt_root": RUNS_REL,
        "required_root_decision": {
            "path": ROOT_DECISION_REL,
            "schema": "runtime99-bridge-cap-graph-issuer-root-decision-v3",
            "status": "ROOT_APPROVED_LOCAL_BRIDGE_CAP_GRAPH_WRITES_ONLY_V3",
            "mode": "LOCAL_GRAPH_ISSUANCE_ONLY",
            "must_bind_issuer_input_manifest_source_package_closure_and_review_source_build_gate_runtime_parent_owner_scope_write_paths_pre_cap_candidate": True,
            "campaign_admission": False,
            "deployment_authorized": False,
            "query_invoked": False,
            "cloud_calls_authorized": False,
        },
        "writes_performed": False,
        "campaign_admission": False,
        "deployment_authorized": False,
        "query_invoked": False,
    }
    return plan


def _apply_root_reviewed_graph_locked(decision_path: str, decision_sha: str,
                                      input_manifest_path: str, input_manifest_sha: str) -> dict:
    global WRITE_STARTED
    input_manifest, input_manifest_ref = load_input_manifest(input_manifest_path, input_manifest_sha)
    graph = derive_graph(input_manifest, input_manifest_ref)
    decision, decision_meta = validate_root_decision(decision_path, decision_sha, graph)
    paths = expected_write_paths()
    require(decision.get("allowed_write_paths") == paths, "ROOT_DECISION_WRITE_PATHS")

    # All six target preconditions are checked before any write. Bridge docs and
    # cap review/activation must be absent. The cap candidate must still be the
    # exact pending v4 body; it is the only existing target we replace.
    for rel in (BRIDGE_CANDIDATE_REL, BRIDGE_REVIEW_REL, BRIDGE_ACTIVATION_REL,
                CAP_REVIEW_REL, CAP_ACTIVATION_REL):
        require(not safe_path(rel).exists(), "TARGET_ALREADY_EXISTS:" + rel)
    cap_target = safe_path(CAP_CANDIDATE_REL)
    cap_before = read_bytes(CAP_CANDIDATE_REL, 512 * 1024)
    require(ref(CAP_CANDIDATE_REL, cap_before) == graph["cap_candidate_original_ref"],
            "CAP_CANDIDATE_V4_BEFOREIMAGE_CHANGED")
    history_target = safe_path(HISTORY_REL)
    require(not history_target.exists(), "HISTORY_PATH_ALREADY_EXISTS")

    run_id = uuid.uuid4().hex
    run_rel = RUNS_REL + "/" + run_id
    run_dir = safe_path(run_rel)
    WRITE_STARTED = True
    run_dir.mkdir(parents=True, exist_ok=False)
    now = datetime.now(timezone.utc).isoformat()
    issued_utc = now
    docs = build_docs(graph, decision, decision_meta, issued_utc)
    plan_hash = digest(b"".join(path.encode() + b"\0" + digest(data).encode() + b"\n"
                                 for path, data in sorted(docs.items())))
    started = {
        "schema": "runtime99-bridge-cap-graph-issuer-started-v1",
        "status": "STARTED_BEFORE_GRAPH_WRITES",
        "run_id": run_id,
        "started_utc": now,
        "root_decision_ref": decision_meta["ref"],
        "issuer_input_manifest_ref": graph["issuer_input_manifest_ref"],
        "source_package_closure_ref": graph["source_package_closure_ref"],
        "source_package_closure_review_ref": graph["source_package_closure_review_ref"],
        "issuer_ref": ref(ISSUER_REL, read_bytes(ISSUER_REL, 2 * 1024 * 1024)),
        "planned_graph_sha256": plan_hash,
        "planned_document_refs": [ref(path, data) for path, data in sorted(docs.items())],
        "cap_candidate_before_ref": graph["cap_candidate_original_ref"],
        "cap_candidate_history_path": HISTORY_REL,
        "campaign_admission": False,
        "deployment_authorized": False,
        "query_invoked": False,
        "cloud_calls_performed": False,
    }
    started_path = run_dir / "started.json"
    write_new_exclusive(started_path, canonical(started))

    # Preserve exact old cap candidate bytes before replacing its fixed path.
    write_new_exclusive(history_target, cap_before)
    history_raw = read_bytes(HISTORY_REL, 512 * 1024)
    require(history_raw == cap_before and digest(history_raw) == CAP_V4_SHA,
            "CAP_BEFOREIMAGE_HISTORY_VERIFY")

    # No auto-rollback: any interruption leaves a STARTED receipt and a partial
    # graph, which the active validators reject until repaired under review.
    write_new_exclusive(safe_path(BRIDGE_CANDIDATE_REL), docs[BRIDGE_CANDIDATE_REL])
    write_new_exclusive(safe_path(BRIDGE_REVIEW_REL), docs[BRIDGE_REVIEW_REL])
    write_new_exclusive(safe_path(BRIDGE_ACTIVATION_REL), docs[BRIDGE_ACTIVATION_REL])
    write_atomic_replace(cap_target, docs[CAP_CANDIDATE_REL])
    write_new_exclusive(safe_path(CAP_REVIEW_REL), docs[CAP_REVIEW_REL])
    write_new_exclusive(safe_path(CAP_ACTIVATION_REL), docs[CAP_ACTIVATION_REL])

    validation = validate_postwrite()
    terminal = {
        "schema": "runtime99-bridge-cap-graph-issuer-terminal-v1",
        "status": "LOCAL_BRIDGE_CAP_GRAPH_VALIDATED_NOT_CAMPAIGN_ADMISSION",
        "run_id": run_id,
        "started_ref": ref((run_rel + "/started.json"), started_path.read_bytes()),
        "root_decision_ref": decision_meta["ref"],
        "issuer_input_manifest_ref": graph["issuer_input_manifest_ref"],
        "source_package_closure_ref": graph["source_package_closure_ref"],
        "source_package_closure_review_ref": graph["source_package_closure_review_ref"],
        "written_refs": [ref(path, read_bytes(path, 2 * 1024 * 1024))
                         for path in sorted(docs)],
        "cap_candidate_before_ref": graph["cap_candidate_original_ref"],
        "cap_candidate_history_ref": ref(HISTORY_REL, history_raw),
        "postwrite_validation": validation,
        "campaign_admission": False,
        "deployment_authorized": False,
        "query_invoked": False,
        "cloud_calls_performed": False,
        "completed_utc": datetime.now(timezone.utc).isoformat(),
    }
    terminal_path = run_dir / "terminal.json"
    write_new_exclusive(terminal_path, canonical(terminal))
    return {"run_id": run_id, "terminal": str(terminal_path),
            "validation": validation, "status": terminal["status"]}


def apply_root_reviewed_graph(decision_path: str, decision_sha: str,
                              input_manifest_path: str, input_manifest_sha: str) -> dict:
    """Serialize the seven local graph writes with the campaign-wide lock."""
    sys.path.insert(0, str(ROOT / "python"))
    import campaign

    with campaign.campaign_lock(ROOT):
        return _apply_root_reviewed_graph_locked(decision_path, decision_sha,
                                                 input_manifest_path, input_manifest_sha)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply-root-reviewed-graph", action="store_true",
                        help="write only the seven fixed local graph/history paths after validating a pinned root decision")
    parser.add_argument("--root-decision")
    parser.add_argument("--root-decision-sha256")
    parser.add_argument("--input-manifest", default=INPUT_MANIFEST_REL)
    parser.add_argument("--input-manifest-sha256")
    args = parser.parse_args()
    try:
        if not args.apply_root_reviewed_graph:
            if args.root_decision or args.root_decision_sha256:
                raise IssuerError("ROOT_DECISION_ARGS_REQUIRE_APPLY_FLAG")
            print(json.dumps(run_readonly_plan(args.input_manifest,
                                               args.input_manifest_sha256), sort_keys=True, indent=2))
            return 0
        require(args.root_decision is not None and args.root_decision_sha256 is not None,
                "ROOT_DECISION_PATH_AND_SHA_REQUIRED")
        require(args.input_manifest_sha256 is not None, "INPUT_MANIFEST_SHA_REQUIRED_FOR_APPLY")
        result = apply_root_reviewed_graph(args.root_decision, args.root_decision_sha256,
                                           args.input_manifest, args.input_manifest_sha256)
        print(json.dumps(result, sort_keys=True, indent=2))
        return 0
    except (IssuerError, OSError, ValueError, KeyError, TypeError) as exc:
        print(json.dumps({"status": "REFUSED", "reason": str(exc),
                          "writes_performed": "unknown_after_start" if WRITE_STARTED else False,
                          "campaign_admission": False, "deployment_authorized": False,
                          "query_invoked": False}, sort_keys=True), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
