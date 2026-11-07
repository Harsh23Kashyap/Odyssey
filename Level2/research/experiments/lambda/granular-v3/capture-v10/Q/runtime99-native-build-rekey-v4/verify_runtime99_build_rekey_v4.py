#!/usr/bin/env python3
"""Read-only verifier for a future runtime99 source/build rekey from e6be/ad368.

The current baseline is pinned to the V5 full-readback source package and the
immutable native build parent 2731. Successor freeze, source candidate/review,
strict result, gate module, and build-candidate refs are parameters only in a
root-reviewed input manifest. Nothing is written by this verifier.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import re
import stat
import sys
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
V3_VERIFIER_REL = "Q/runtime99-native-build-rekey-v3/prepare_runtime99_build_rekey_v3.py"
INPUT_PREFIX = "Q/runtime99-native-build-rekey-v4/"
DEFAULT_INPUT_REL = INPUT_PREFIX + "root-reviewed-input-refs-v1.json"
INPUT_PROPOSAL_STATUS = "PREPARED_FOR_ROOT_REVIEW_NOT_APPROVED"
INPUT_REVIEWED_STATUS = "ROOT_REVIEWED_RUNTIME99_BUILD_REKEY_V4_INPUT_REFS"

CANONICAL_SOURCE_FREEZE_REL = "evidence/source/freeze.json"
ARCHIVED_BASELINE_SOURCE_FREEZE_REL = (
    "evidence/source/history/freeze.json."
    "e6be8f2f3ce1e73fa1928bd407ef0ad751ac559b328a0a1da520f5f0b24fb7e1.json"
)
CANONICAL_BUILD_REL = "evidence/build/manifest.json"
CURRENT_CLOSURE_REL = "Q/runtime99-source-delta-v1/composite-remote-closure-v6-candidate.json"
NATIVE_PARENT_BUILD_REL = (
    "evidence/build/history/manifest.json.2731cf75f942e937a06d874f624c940b7031f5c4836ddde087cdb0d80fa04b3b.json"
)
CURRENT_FREEZE_SHA = "e6be8f2f3ce1e73fa1928bd407ef0ad751ac559b328a0a1da520f5f0b24fb7e1"
CURRENT_BUILD_SHA = "ad368d561a38fcb5b78212fb6c65758ce329f2f37dd880b74705fe189d1b9504"
CURRENT_CLOSURE_SHA = "4015d1d07dd2d9e268a596985e293d787c5f0f4bab455017fec5d31fb451b828"
NATIVE_PARENT_BUILD_SHA = "2731cf75f942e937a06d874f624c940b7031f5c4836ddde087cdb0d80fa04b3b"
PARENT_SOURCE_FREEZE_SHA = "99a0fdc081f4435d23820418dc2d0b8ba85c9f2a2e208ce276e8dc2f0078b084"
PARENT_INDEX_SHA = "ee0745761bfaf68125cf4051736e0e11ea2b5455d81b5fc21cee3af650ef7fee"
PARENT_WORKER_SHA = "abb21034d154c6129e7dd73bfd63cc4e29f4f91759c0ac7245ac3daa375d1aad"
PARENT_LAYER_SHA = "eba0ae73fd2ec7a82d466fab5e705ae3e3a6ec94d5fdda2e679349fffe00224a"
PARENT_PREFIX = "harsh-lambda-granular-v3-r10-g99a0fdc081f4-2731cf75"
PARENT_INDEX_REL = (
    "evidence/deployment/generations/" + PARENT_SOURCE_FREEZE_SHA + "/" +
    NATIVE_PARENT_BUILD_SHA + "/index.json"
)
V4_CLOSURE_ARCHIVE_SHA = "ed066900429dfe43da844c24f31451da18626d441071b4598589b3fc4b32fb00"
V4_CLOSURE_ARCHIVE_BYTES = 27230756
V4_CLOSURE_MEMBERS = 76
V4_LOCAL_AUDIT_SHA = "28953a0e737123faac67c40d5b5c0f23b1d1cd683afa44b21ed3eeb6a810da9c"
V4_LOCAL_AUDIT_BYTES = 24324
V4_REMOTE_REVIEW_SHA = "d4367466c79c787433343ff9b38e2941098442eaf877df034a09d7af46b959ab"
V4_REMOTE_REVIEW_BYTES = 41518
V4_NESTED_CLOSURE_SHA = "d279a9146af94dd4ff7344ee1f974e9d9998b951919dd9d07a85529fb46f1c03"
V4_NESTED_CLOSURE_BYTES = 47051
MAX_JSON = 4 * 1024 * 1024
MAX_FREEZE = 32 * 1024 * 1024
SHA_RE = re.compile(r"^[0-9a-f]{64}$")


class VerifyError(ValueError):
    pass


def require(condition: bool, reason: str) -> None:
    if not condition:
        raise VerifyError(reason)


def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def safe_relpath(value: object) -> str:
    require(isinstance(value, str) and value, "REF_PATH_TYPE")
    path = PurePosixPath(value)
    require(not path.is_absolute() and path.as_posix() == value and "\\" not in value
            and all(part not in ("", ".", "..") for part in path.parts), "REF_PATH_INVALID")
    require(not ({part.casefold() for part in path.parts}
                 & {"reserve", "sealed", "sealed-reserve", "confirmation", "sealed-confirmation"}),
            "REF_RESERVED_PATH")
    return value


def read_bounded(root: Path, rel: str, maximum: int) -> tuple[dict, bytes]:
    rel = safe_relpath(rel)
    path = root
    for part in PurePosixPath(rel).parts:
        path = path / part
        require(not path.is_symlink(), "REF_SYMLINK:" + rel)
    before = path.lstat()
    require(stat.S_ISREG(before.st_mode) and before.st_size <= maximum, "REF_TYPE_OR_SIZE:" + rel)
    raw = path.read_bytes()
    after = path.lstat()
    require(len(raw) == before.st_size == after.st_size
            and (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns, before.st_ctime_ns)
            == (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns, after.st_ctime_ns),
            "REF_CHANGED_DURING_READ:" + rel)
    return {"path": rel, "bytes": len(raw), "sha256": sha(raw)}, raw


def require_ref_shape(value: object, label: str) -> dict:
    require(isinstance(value, dict) and set(value) == {"path", "bytes", "sha256"},
            "REF_SCHEMA:" + label)
    safe_relpath(value.get("path"))
    require(type(value.get("bytes")) is int and value["bytes"] > 0
            and isinstance(value.get("sha256"), str) and SHA_RE.fullmatch(value["sha256"]) is not None,
            "REF_IDENTITY_SCHEMA:" + label)
    return value


def check_ref(root: Path, expected: object, label: str, maximum: int) -> tuple[dict, bytes]:
    ref = require_ref_shape(expected, label)
    actual, raw = read_bounded(root, ref["path"], maximum)
    require(actual == ref, "REF_IDENTITY_MISMATCH:" + label)
    return actual, raw


def baseline_freeze_rel(root: Path) -> str:
    """Resolve e6be from its immutable history after the mutable pointer advances."""
    archived = root / ARCHIVED_BASELINE_SOURCE_FREEZE_REL
    if archived.exists() or archived.is_symlink():
        return ARCHIVED_BASELINE_SOURCE_FREEZE_REL
    return CANONICAL_SOURCE_FREEZE_REL


def load_v3(root: Path):
    path, _ = read_bounded(root, V3_VERIFIER_REL, 2 * 1024 * 1024)
    spec = importlib.util.spec_from_file_location("runtime99_rekey_v3_parent", root / V3_VERIFIER_REL)
    require(spec is not None and spec.loader is not None, "V3_PARENT_VERIFIER_IMPORT")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _validate_v5_closure(root: Path, closure_ref: dict, closure_raw: bytes) -> dict:
    try:
        closure = json.loads(closure_raw)
    except (UnicodeError, json.JSONDecodeError):
        raise VerifyError("CURRENT_V5_CLOSURE_JSON") from None
    require(closure.get("schema") == "runtime99-source-package-v5-remote-closure-candidate-v1"
            and closure.get("status") == "V5_SOURCE_PACKAGE_AND_SIX_OBJECTS_FULL_GET_VERIFIED_NOT_FULL_QUALIFICATION"
            and closure.get("schema_version") == 5
            and closure.get("campaign_id") == "lambda-granular-v3-capture-r10"
            and closure.get("source_freeze_sha256") == CURRENT_FREEZE_SHA
            and closure.get("build_manifest_sha256") == CURRENT_BUILD_SHA
            and closure.get("member_count") == V4_CLOSURE_MEMBERS
            and closure.get("raw_bytes") == 41578237,
            "CURRENT_V5_CLOSURE_IDENTITY")
    for flag in ("campaign_admission", "deployment_authorized", "dispatch_authorized",
                 "full_qualification_claim", "query_invoked", "lambda_invoked",
                 "reserve_access", "native_recompiled_by_archiver", "scientific_qualification_reuse"):
        require(closure.get(flag) is False, "CURRENT_V5_CLOSURE_FLAG:" + flag)
    archive = closure.get("source_archive", {})
    require(archive.get("bytes") == V4_CLOSURE_ARCHIVE_BYTES
            and archive.get("sha256") == V4_CLOSURE_ARCHIVE_SHA
            and archive.get("full_get_sha256_verified") is True
            and archive.get("member_count") == V4_CLOSURE_MEMBERS
            and archive.get("bucket") == "harsh-lambda-full-v1-356764711652"
            and isinstance(archive.get("key"), str) and archive.get("key"),
            "CURRENT_V5_ARCHIVE_FULL_GET")
    objects = closure.get("objects")
    counts = closure.get("request_counts", {})
    require(isinstance(objects, list) and len(objects) == 6
            and counts == {"object_count": 6, "conditional_put_attempts": 6,
                           "complete_get_attempts": 6}, "CURRENT_V5_OBJECT_COUNTS")
    require(all(isinstance(obj, dict) and obj.get("status") == "FULL_GET_SHA256_VERIFIED"
                and type(obj.get("bytes")) is int and obj["bytes"] > 0
                and isinstance(obj.get("sha256"), str)
                and isinstance(obj.get("get"), dict)
                and obj["get"].get("http_status") == 200
                and obj["get"].get("body_bytes") == obj["bytes"]
                and obj["get"].get("content_length") == obj["bytes"]
                and obj["get"].get("body_sha256") == obj["sha256"]
                and isinstance(obj["get"].get("request_id"), str)
                for obj in objects), "CURRENT_V5_OBJECT_GET_PROOF")
    require(any(obj.get("sha256") == archive.get("sha256")
                and obj.get("bytes") == archive.get("bytes") for obj in objects),
            "CURRENT_V5_ARCHIVE_OBJECT_MISSING")
    members = closure.get("members")
    audit = archive.get("member_audit", {})
    require(isinstance(members, list) and len(members) == V4_CLOSURE_MEMBERS
            and audit.get("status") == "ALL_V5_ARCHIVE_MEMBERS_VERIFIED"
            and audit.get("member_count") == V4_CLOSURE_MEMBERS
            and audit.get("raw_bytes") == 41578237
            and audit.get("members") == members
            and len({row.get("archive_member") for row in members if isinstance(row, dict)}) == V4_CLOSURE_MEMBERS
            and all(isinstance(row, dict) and row.get("verified") is True
                    and type(row.get("bytes")) is int and row["bytes"] >= 0
                    and isinstance(row.get("sha256"), str) for row in members),
            "CURRENT_V5_MEMBER_AUDIT")
    freeze_members = [m for m in members if m.get("archive_member") == "controls/evidence/source/freeze.json"]
    build_members = [m for m in members if m.get("archive_member") == "controls/evidence/build/manifest.json"]
    require(freeze_members == [{"archive_member": "controls/evidence/source/freeze.json",
                                "bytes": 15145652, "mode": 420,
                                "sha256": CURRENT_FREEZE_SHA, "verified": True}]
            and build_members == [{"archive_member": "controls/evidence/build/manifest.json",
                                  "bytes": 12278, "mode": 420,
                                  "sha256": CURRENT_BUILD_SHA, "verified": True}],
            "CURRENT_V5_SOURCE_BUILD_ARCHIVE_MEMBERS")

    review_ref = closure.get("root_preservation_review_ref")
    review_actual, review_raw = check_ref(root, review_ref, "current_v5_root_review", 512 * 1024)
    require(review_actual["bytes"] == V4_REMOTE_REVIEW_BYTES
            and review_actual["sha256"] == V4_REMOTE_REVIEW_SHA,
            "CURRENT_V5_ROOT_REVIEW_PIN")
    review = json.loads(review_raw)
    require(review.get("schema") == "runtime99-source-package-v5-s3-preservation-review-v1"
            and review.get("status") == "ROOT_APPROVED_RUNTIME99_V5_SOURCE_PACKAGE_S3_PRESERVATION_ONLY"
            and review.get("campaign_id") == "lambda-granular-v3-capture-r10"
            and review.get("schema_version") == 5,
            "CURRENT_V5_ROOT_REVIEW_STATE")
    for flag in ("campaign_admission", "deployment_authorized", "dispatch_authorized",
                 "full_qualification_claim", "query_invoked", "lambda_invoked", "reserve_access"):
        require(review.get(flag) is False, "CURRENT_V5_ROOT_REVIEW_FLAG:" + flag)
    approved = [{k: obj[k] for k in ("path", "bytes", "sha256", "object_name")}
                for obj in objects if obj.get("path") != review_ref.get("path")]
    require(review.get("approved_object_refs") == approved
            and review.get("descriptor_ref") == closure.get("source_descriptor_ref")
            and review.get("uploader_ref") == closure.get("uploader_ref"),
            "CURRENT_V5_ROOT_REVIEW_OBJECT_BINDING")

    audit_ref, audit_raw = check_ref(root, closure.get("source_local_audit_ref"),
                                     "current_v5_local_audit", MAX_JSON)
    require(audit_ref["bytes"] == V4_LOCAL_AUDIT_BYTES
            and audit_ref["sha256"] == V4_LOCAL_AUDIT_SHA
            and any(o.get("path") == audit_ref["path"] and o.get("bytes") == audit_ref["bytes"]
                    and o.get("sha256") == audit_ref["sha256"]
                    and o.get("status") == "FULL_GET_SHA256_VERIFIED" for o in objects),
            "CURRENT_V5_LOCAL_AUDIT_REMOTE_BINDING")
    audit_doc = json.loads(audit_raw)
    audit_rows = audit_doc.get("members")
    require(isinstance(audit_rows, list)
            and any(row.get("source_path") == CANONICAL_SOURCE_FREEZE_REL
                    and row.get("bytes") == 15145652 and row.get("sha256") == CURRENT_FREEZE_SHA
                    for row in audit_rows)
            and any(row.get("source_path") == CANONICAL_BUILD_REL
                    and row.get("bytes") == 12278 and row.get("sha256") == CURRENT_BUILD_SHA
                    for row in audit_rows), "CURRENT_V5_LOCAL_AUDIT_SOURCE_BUILD")

    parent_ref = closure.get("proof_coverage", {}).get("parent_v4_closure_ref")
    require(parent_ref == {"path": "Q/runtime99-source-delta-v1/composite-remote-closure-v5-candidate.json",
                           "bytes": V4_NESTED_CLOSURE_BYTES,
                           "sha256": V4_NESTED_CLOSURE_SHA}, "CURRENT_V5_PARENT_V4_CLOSURE_REF")
    inherited_row = [m for m in members if m.get("archive_member") == "proofs/v4-base/remote-closure-v5.json"]
    require(inherited_row == [{"archive_member": "proofs/v4-base/remote-closure-v5.json",
                               "bytes": V4_NESTED_CLOSURE_BYTES,
                               "mode": 420, "sha256": V4_NESTED_CLOSURE_SHA,
                               "verified": True}], "CURRENT_V5_NESTED_CLOSURE_MEMBER")
    return {"closure_ref": closure_ref, "root_review_ref": review_actual,
            "local_audit_ref": audit_ref, "member_count": V4_CLOSURE_MEMBERS,
            "remote_get_count": 6, "nested_v4_closure_ref": parent_ref}


def verify_current_baseline(root: Path) -> dict:
    v3 = load_v3(root)
    # The prior f693/8f/d279 lineage remains immutable evidence nested inside
    # the current V5 package. Replay those proofs separately from the live
    # e6be/ad368 canonical baseline.
    old_closure_ref, old_closure_raw = read_bounded(
        root, "Q/runtime99-source-delta-v1/composite-remote-closure-v5-candidate.json", MAX_JSON)
    old_closure = json.loads(old_closure_raw)
    require(old_closure_ref["bytes"] == V4_NESTED_CLOSURE_BYTES
            and old_closure_ref["sha256"] == V4_NESTED_CLOSURE_SHA,
            "NESTED_V4_CLOSURE_BEFOREIMAGE")
    v3.closure_is_complete(old_closure)
    v3.verify_parent_freeze_member(root, old_closure)

    # A completed successor freeze supersedes the mutable pointer. Preserve
    # the V5/ad368 baseline by reading its content-addressed history entry;
    # before that supersession, the exact same baseline may still be canonical.
    baseline_freeze_ref, current_freeze_raw = read_bounded(
        root, baseline_freeze_rel(root), MAX_FREEZE)
    require(baseline_freeze_ref["bytes"] == 15145652
            and baseline_freeze_ref["sha256"] == CURRENT_FREEZE_SHA,
            "E6BE_BASELINE_FREEZE_BEFOREIMAGE")
    current_build_ref, current_build_raw = read_bounded(root, CANONICAL_BUILD_REL, MAX_JSON)
    closure_ref, closure_raw = read_bounded(root, CURRENT_CLOSURE_REL, MAX_JSON)
    require(current_build_ref == {"path": CANONICAL_BUILD_REL,
                                      "bytes": 12278, "sha256": CURRENT_BUILD_SHA}
            and closure_ref == {"path": CURRENT_CLOSURE_REL,
                                "bytes": 50847, "sha256": CURRENT_CLOSURE_SHA},
            "CURRENT_BASELINE_REF_DRIFT")
    closure_info = _validate_v5_closure(root, closure_ref, closure_raw)
    current_build = json.loads(current_build_raw)
    native_parent_ref, native_parent_raw = read_bounded(root, NATIVE_PARENT_BUILD_REL, MAX_JSON)
    require(native_parent_ref == {"path": NATIVE_PARENT_BUILD_REL,
                                  "bytes": 12278, "sha256": NATIVE_PARENT_BUILD_SHA},
            "NATIVE_PARENT_BUILD_REF")
    native_parent = json.loads(native_parent_raw)
    require(current_build.get("source_freeze_sha256") == CURRENT_FREEZE_SHA
            and current_build.get("previous_build_manifest_sha256") == NATIVE_PARENT_BUILD_SHA
            and current_build.get("controller_transition", {}).get("parent_build_sha256") == NATIVE_PARENT_BUILD_SHA,
            "CURRENT_BUILD_LINEAGE")
    for field in v3.NATIVE_FIELDS:
        require(current_build.get(field) == native_parent.get(field),
                "CURRENT_BUILD_NATIVE_FIELD_DIVERGED:" + field)
    for key, value in v3.EXPECTED_NATIVE_ARTIFACTS.items():
        require(current_build.get(key) == native_parent.get(key) == value,
                "CURRENT_NATIVE_ARTIFACT_IDENTITY:" + key)
    require(current_build.get("lambda_dir") == native_parent.get("lambda_dir")
            and current_build.get("worker_package_path") == native_parent.get("worker_package_path")
            and current_build.get("telemetry_layer_path") == native_parent.get("telemetry_layer_path"),
            "CURRENT_BUILD_NATIVE_PATH_DIVERGED")
    actual_native = v3.verify_actual_native_artifacts(root, native_parent)
    index_ref, index_raw = read_bounded(root, PARENT_INDEX_REL, MAX_JSON)
    index = json.loads(index_raw)
    require(index_ref["sha256"] == PARENT_INDEX_SHA
            and index.get("generation") == {
                "source_freeze_sha256": PARENT_SOURCE_FREEZE_SHA,
                "build_manifest_sha256": NATIVE_PARENT_BUILD_SHA,
                "worker_package_sha256": PARENT_WORKER_SHA,
                "telemetry_layer_sha256": PARENT_LAYER_SHA,
                "function_prefix": PARENT_PREFIX},
            "RUNTIME99_NATIVE_PARENT_INDEX")
    return {"current_source_freeze_ref": baseline_freeze_ref,
            "canonical_build_ref": current_build_ref,
            "source_package_closure": closure_info,
            "native_parent_build_ref": native_parent_ref,
            "active_runtime_parent_index_ref": index_ref,
            "native_artifacts": actual_native,
            "campaign_admission": False, "deployment_authorized": False,
            "query_invoked": False, "reserve_opened": False}


def allowlisted_successor_path(name: str, rel: object) -> str:
    rel = safe_relpath(rel)
    if name == "source_freeze":
        require(rel == CANONICAL_SOURCE_FREEZE_REL, "SUCCESSOR_FREEZE_PATH")
    elif name in ("source_candidate", "source_review"):
        prefix = "evidence/qualification/readiness-budget-epoch-v1/"
        require(rel.startswith(prefix) and re.fullmatch(
            re.escape(prefix) + r"[A-Za-z0-9_./-]+/(?:source-transition-candidate|source-transition-root-review)-v[1-9][0-9]*\.json",
            rel) is not None and ".." not in PurePosixPath(rel).parts,
            "SUCCESSOR_SOURCE_REVIEW_PATH:" + name)
    elif name == "strict_source_result":
        require(re.fullmatch(r"Q/runtime99-controller-allowlist-v[1-9][0-9]*/strict-source-transition-result-v[1-9][0-9]*\.json", rel)
                is not None, "SUCCESSOR_STRICT_RESULT_PATH")
    elif name == "build_candidate":
        require(re.fullmatch(r"Q/runtime99-controller-allowlist-v[1-9][0-9]*/postfreeze-build-candidate-v[1-9][0-9]*\.json", rel)
                is not None, "SUCCESSOR_BUILD_CANDIDATE_PATH")
    elif name == "strict_gate_module":
        require(rel == "python/current_native_qualification_transition.py", "STRICT_GATE_MODULE_PATH")
    else:
        raise VerifyError("SUCCESSOR_REF_NAME_UNKNOWN:" + name)
    return rel


def verify(root: Path, manifest_rel: str, manifest_sha: str, *,
           expected_input_status: str = INPUT_REVIEWED_STATUS) -> dict:
    root = root.resolve(strict=True)
    require(SHA_RE.fullmatch(manifest_sha) is not None, "INPUT_MANIFEST_SHA_SCHEMA")
    require(manifest_rel.startswith(INPUT_PREFIX), "INPUT_MANIFEST_PATH_ALLOWLIST")
    manifest_ref, manifest_raw = read_bounded(root, manifest_rel, 128 * 1024)
    require(manifest_ref["sha256"] == manifest_sha, "INPUT_MANIFEST_SHA_MISMATCH")
    manifest = json.loads(manifest_raw)
    require(expected_input_status in (INPUT_PROPOSAL_STATUS, INPUT_REVIEWED_STATUS),
            "INPUT_MANIFEST_EXPECTED_STATUS")
    require(manifest.get("schema") == "runtime99-build-rekey-v4-input-ref-manifest-v1"
            and manifest.get("status") == expected_input_status
            and (manifest.get("reviewed_by") == "root" if expected_input_status == INPUT_REVIEWED_STATUS
                 else manifest.get("reviewed_by") is None)
            and manifest.get("campaign_id") == "lambda-granular-v3-capture-r10"
            and manifest.get("schema_version") == 1,
            "INPUT_MANIFEST_NOT_ROOT_REVIEWED")
    if expected_input_status == INPUT_PROPOSAL_STATUS:
        require("reviewed_by" not in manifest, "PROPOSAL_HAS_REVIEWER")
    for flag in ("campaign_admission", "deployment_authorized", "dispatch_authorized",
                 "query_invoked", "reserve_opened", "publication_performed"):
        require(manifest.get(flag) is False, "INPUT_MANIFEST_FLAG:" + flag)

    baseline = manifest.get("baseline")
    require(isinstance(baseline, dict) and set(baseline) == {
        "canonical_build", "source_freeze", "source_closure", "native_parent"},
        "BASELINE_REF_KEYS")
    base = verify_current_baseline(root)
    expected_baseline = {
        "canonical_build": {"path": CANONICAL_BUILD_REL, "bytes": 12278, "sha256": CURRENT_BUILD_SHA},
        "source_freeze": base["current_source_freeze_ref"],
        "source_closure": {"path": CURRENT_CLOSURE_REL, "bytes": 50847, "sha256": CURRENT_CLOSURE_SHA},
        "native_parent": {"path": NATIVE_PARENT_BUILD_REL, "bytes": 12278,
                          "sha256": NATIVE_PARENT_BUILD_SHA},
    }
    require(baseline == expected_baseline, "BASELINE_REF_SET_NOT_EXACT")

    successor = manifest.get("successor")
    expected_keys = {"source_freeze", "source_candidate", "source_review",
                     "strict_source_result", "strict_gate_module", "build_candidate"}
    require(isinstance(successor, dict) and set(successor) == expected_keys,
            "SUCCESSOR_REF_KEYS")
    max_sizes = {"source_freeze": MAX_FREEZE, "source_candidate": MAX_JSON,
                 "source_review": MAX_JSON, "strict_source_result": MAX_JSON,
                 "strict_gate_module": MAX_JSON, "build_candidate": MAX_JSON}
    refs, docs = {}, {}
    for key in sorted(expected_keys):
        item = require_ref_shape(successor[key], "successor:" + key)
        allowlisted_successor_path(key, item["path"])
        refs[key], raw = check_ref(root, item, "successor:" + key, max_sizes[key])
        if key != "source_freeze" and key != "strict_gate_module":
            docs[key] = json.loads(raw)
    require(manifest.get("successor_build_manifest_sha256")
            == refs["build_candidate"]["sha256"],
            "SUCCESSOR_BUILD_MANIFEST_SHA_BINDING")

    freeze_ref = refs["source_freeze"]
    freeze = json.loads(read_bounded(root, freeze_ref["path"], MAX_FREEZE)[1])
    rows = {row.get("path"): {"bytes": row.get("bytes"), "sha256": row.get("sha256")}
            for row in freeze.get("artifacts", []) if isinstance(row, dict)}
    gate_ref = refs["strict_gate_module"]
    require(rows.get(gate_ref["path"]) == {"bytes": gate_ref["bytes"], "sha256": gate_ref["sha256"]},
            "STRICT_GATE_MODULE_NOT_IN_SUCCESSOR_FREEZE")

    candidate = docs["source_candidate"]
    review = docs["source_review"]
    strict_saved = docs["strict_source_result"]
    build_candidate = docs["build_candidate"]
    require(candidate.get("schema") == "runtime99-controller-source-transition-candidate-v1"
            and candidate.get("status") == "RUNTIME99_CONTROLLER_SOURCE_TRANSITION_CANDIDATE_NOT_ADMISSION",
            "SOURCE_CANDIDATE_STATE")
    require(review.get("schema") == "native-readiness-epoch-source-review-v1"
            and review.get("status") == "ROOT_REVIEWED_NATIVE_READINESS_SOURCE_TRANSITION"
            and review.get("candidate_ref") == refs["source_candidate"],
            "SOURCE_REVIEW_STATE")
    require(candidate.get("successor_freeze_ref") == freeze_ref
            and candidate.get("successor_build_ref") == refs["build_candidate"]
            and review.get("successor_freeze_ref") == freeze_ref
            and review.get("successor_build_ref") == refs["build_candidate"],
            "SOURCE_CANDIDATE_REVIEW_SUCCESSOR_REFS")
    for flag in ("scientific_qualification_reuse", "campaign_admission", "deployment_authorized"):
        require(candidate.get(flag) is False and review.get(flag) is False,
                "SOURCE_TRANSITION_FLAG:" + flag)

    import campaign
    campaign.require_verified_sources(root)
    require(campaign.gate_is_current(root, "verify-local"), "VERIFY_LOCAL_NOT_CURRENT")
    require(campaign.gate_is_current(root, "freeze-source"), "SOURCE_FREEZE_NOT_CURRENT")
    gate_path = root / gate_ref["path"]
    spec = importlib.util.spec_from_file_location("runtime99_build_rekey_v4_current_gate", gate_path)
    require(spec is not None and spec.loader is not None, "STRICT_GATE_IMPORT")
    gate = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = gate
    spec.loader.exec_module(gate)
    allocation = json.loads((root / "config/telemetry-allocation-contract-v2.json").read_bytes())
    strict = gate.verify(root, allocation)
    require(strict == strict_saved, "STRICT_SOURCE_RESULT_REPLAY_MISMATCH")
    binding = strict.get("binding")
    require(strict.get("status") == "QUALIFIED_NATIVE_RUNTIME99_CONTROLLER_SOURCE_TRANSITION"
            and isinstance(binding, dict)
            and binding.get("status") == "RUNTIME99_CONTROLLER_SOURCE_TRANSITION_VERIFIED_NOT_ADMISSION"
            and binding.get("source_review_ref") == refs["source_review"]
            and binding.get("successor") == {
                "source_freeze_sha256": freeze_ref["sha256"],
                "build_manifest_sha256": refs["build_candidate"]["sha256"]},
            "STRICT_GATE_SOURCE_REVIEW_SUCCESSOR_BINDING")
    for flag in ("campaign_admission", "deployment_authorized", "scientific_qualification_reuse"):
        require(strict.get(flag) is False, "STRICT_GATE_FLAG:" + flag)
    require(binding.get("deployment_authorized") is False,
            "STRICT_GATE_BINDING_FLAG:deployment_authorized")
    runtime_parent = binding.get("active_current")
    require(runtime_parent == {
        "source_freeze_sha256": PARENT_SOURCE_FREEZE_SHA,
        "build_manifest_sha256": NATIVE_PARENT_BUILD_SHA,
        "deployment_index_sha256": PARENT_INDEX_SHA,
        "worker_package_sha256": PARENT_WORKER_SHA,
        "telemetry_layer_sha256": PARENT_LAYER_SHA,
        "function_prefix": PARENT_PREFIX,
    }, "STRICT_GATE_RUNTIME_PARENT")
    require(candidate.get("runtime_parent") == runtime_parent
            and review.get("runtime_parent") == runtime_parent,
            "SOURCE_TRANSITION_RUNTIME_PARENT")

    v3 = load_v3(root)
    native_parent_raw = read_bounded(root, NATIVE_PARENT_BUILD_REL, MAX_JSON)[1]
    native_parent = json.loads(native_parent_raw)
    expected = dict(native_parent)
    expected["source_freeze_sha256"] = freeze_ref["sha256"]
    expected["previous_build_manifest_sha256"] = NATIVE_PARENT_BUILD_SHA
    expected["controller_transition"] = {
        "authority_sha256": gate.RUNTIME99_SOURCE_AUTHORITY_SHA256,
        "parent_build_sha256": NATIVE_PARENT_BUILD_SHA,
    }
    require(build_candidate == expected
            and set(build_candidate) == set(native_parent) | {
                "previous_build_manifest_sha256", "controller_transition"},
            "BUILD_NOT_EXACT_NATIVE_PRESERVING_REKEY")
    for field in v3.NATIVE_FIELDS:
        require(build_candidate.get(field) == native_parent.get(field), "BUILD_NATIVE_FIELD_CHANGED:" + field)
    native_actual = v3.verify_actual_native_artifacts(root, native_parent)
    return {
        "schema": "runtime99-build-rekey-v4-read-only-verification-v1",
        "status": "SUCCESSOR_SOURCE_BUILD_REFS_VERIFIED_NOT_PUBLISHED",
        "input_manifest_ref": manifest_ref,
        "successor_build_manifest_sha256": refs["build_candidate"]["sha256"],
        "root_reviewed_input_manifest": expected_input_status == INPUT_REVIEWED_STATUS,
        "writes_performed": False,
        "publication_performed": False,
        "baseline": base,
        "successor_bindings": refs,
        "strict_gate_status": strict["status"],
        "strict_gate_binding": binding,
        "native_artifact_fields_preserved": list(v3.NATIVE_FIELDS),
        "actual_native_artifacts": native_actual,
        "fresh_native_build_performed": False,
        "deployment_authorized": False,
        "generation_index_created": False,
        "campaign_admission": False,
        "dispatch_authorized": False,
        "query_invoked": False,
        "reserve_opened": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--input-ref-manifest", default=None)
    parser.add_argument("--input-ref-manifest-sha256", default=None)
    args = parser.parse_args()
    root = args.root.resolve(strict=True)
    try:
        if args.input_ref_manifest is None:
            require(args.input_ref_manifest_sha256 is None, "MANIFEST_SHA_WITHOUT_PATH")
            result = verify_current_baseline(root)
            result.update({"schema": "runtime99-build-rekey-v4-read-only-verification-v1",
                           "status": "CURRENT_BASELINE_VERIFIED_SUCCESSOR_INPUT_REQUIRED",
                           "input_manifest_required": True,
                           "successor_refs_validated": False,
                           "publication_performed": False})
        else:
            require(args.input_ref_manifest_sha256 is not None, "INPUT_MANIFEST_SHA_REQUIRED")
            result = verify(root, args.input_ref_manifest, args.input_ref_manifest_sha256)
    except (OSError, VerifyError, ValueError, KeyError, TypeError) as exc:
        print(json.dumps({"status": "REFUSED", "reason": str(exc),
                          "writes_performed": False, "publication_performed": False,
                          "campaign_admission": False, "deployment_authorized": False,
                          "query_invoked": False}, sort_keys=True), file=sys.stderr)
        return 2
    print(json.dumps(result, sort_keys=True, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
