#!/usr/bin/env python3
"""Read-only verifier for a future runtime99 controller build rekey.

This versioned candidate binds a root-reviewed CLI reference manifest to the
already preserved c0/38aa source package and immutable native parent. It does
not write a publication decision, alter canonical files, call AWS/GitHub, or
publish a build. The successor freeze, source candidate/review, strict result,
and build-candidate hashes must come from actual reviewed inputs.

Required input manifest contract (all refs are root-relative objects with
path/bytes/sha256):

  schema = runtime99-build-rekey-v4-input-ref-manifest-v1
  status = ROOT_REVIEWED_RUNTIME99_BUILD_REKEY_V4_INPUT_REFS
  reviewed_by = root
  baseline = {canonical_build, source_closure, native_parent}
  successor = {source_freeze, source_candidate, source_review,
               strict_source_result, build_candidate}

The baseline refs are checked against fixed known identities. The successor
refs are explicit parameters in that reviewed manifest, not guessed constants.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import stat
import sys
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[3]
HERE = Path(__file__).resolve().parent

PARENT_SOURCE_FREEZE = "c0c072092a217efc6bf4edbcf8cbc90fcc6d0f4d18358edf190321114ae66e4c"
PARENT_CANONICAL_BUILD = "38aa24566e350c42ff88837f3419070cc0ab6c65f3adaf0ad7af179b8534ed0a"
PARENT_REMOTE_CLOSURE = "5f6ef77c6846b322001cc6e2a57b90d2866b94695165a7e987c81aa3ca3873c1"
NATIVE_PARENT_BUILD = "2731cf75f942e937a06d874f624c940b7031f5c4836ddde087cdb0d80fa04b3b"
CANONICAL_BUILD_REL = "evidence/build/manifest.json"
PARENT_CLOSURE_REL = "Q/runtime99-source-delta-v1/composite-remote-closure-v7-candidate.json"
NATIVE_PARENT_REL = "evidence/build/history/manifest.json." + NATIVE_PARENT_BUILD + ".json"
MAX_REFS_BYTES = 128 * 1024
MAX_FREEZE_BYTES = 32 * 1024 * 1024
MAX_JSON_BYTES = 2 * 1024 * 1024
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")

NATIVE_FIELDS = (
    "package_sha256", "telemetry_layer_sha256", "bootstrap_sha256",
    "extension_sha256", "launcher_sha256", "remote_trace_memory_identity",
    "build_toolchain", "architecture", "bootstrap_build_profile",
    "extension_build_profile", "extension_profile_override",
    "extension_payload_install_path", "launcher_rlimit_as_bytes",
)
EXPECTED_NATIVE_ARTIFACTS = {
    "package_sha256": "abb21034d154c6129e7dd73bfd63cc4e29f4f91759c0ac7245ac3daa375d1aad",
    "telemetry_layer_sha256": "eba0ae73fd2ec7a82d466fab5e705ae3e3a6ec94d5fdda2e679349fffe00224a",
    "bootstrap_sha256": "52069d3bb97e1eaca3722fbbcf03eac34f348957a03b76ac2199fa6c20807ccf",
    "extension_sha256": "180feaee2d1a6281c99b9fc7b3c1fb70f69eba0ae54220e0c84d263548703430",
    "launcher_sha256": "171b69ce291245c2585ee45546f4e2e77bdbced1dd27a58ad0c16190d269989b",
}


class VerifyError(ValueError):
    pass


def require(condition: bool, code: str) -> None:
    if not condition:
        raise VerifyError(code)


def digest(raw: bytes) -> str:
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
    st = path.lstat()
    require(stat.S_ISREG(st.st_mode) and st.st_size <= maximum, "REF_TYPE_OR_SIZE:" + rel)
    raw = path.read_bytes()
    after = path.lstat()
    require(len(raw) == st.st_size == after.st_size
            and (st.st_dev, st.st_ino, st.st_mtime_ns, st.st_ctime_ns)
            == (after.st_dev, after.st_ino, after.st_mtime_ns, after.st_ctime_ns),
            "REF_CHANGED_DURING_READ:" + rel)
    return {"path": rel, "bytes": len(raw), "sha256": digest(raw)}, raw


def hash_file_bounded(root: Path, rel: str, maximum: int) -> tuple[dict, bytes]:
    rel = safe_relpath(rel)
    path = root
    for part in PurePosixPath(rel).parts:
        path = path / part
        require(not path.is_symlink(), "ARTIFACT_SYMLINK:" + rel)
    before = path.lstat()
    require(stat.S_ISREG(before.st_mode) and before.st_size <= maximum,
            "ARTIFACT_TYPE_OR_SIZE:" + rel)
    hasher, prefix, count = hashlib.sha256(), bytearray(), 0
    with path.open("rb") as stream:
        while True:
            block = stream.read(1024 * 1024)
            if not block:
                break
            if len(prefix) < 20:
                prefix.extend(block[:20 - len(prefix)])
            count += len(block)
            hasher.update(block)
    after = path.lstat()
    identity_before = (before.st_dev, before.st_ino, before.st_mode, before.st_size,
                       before.st_mtime_ns, before.st_ctime_ns)
    identity_after = (after.st_dev, after.st_ino, after.st_mode, after.st_size,
                      after.st_mtime_ns, after.st_ctime_ns)
    require(count == before.st_size and identity_before == identity_after,
            "ARTIFACT_CHANGED_DURING_HASH:" + rel)
    return {"path": rel, "bytes": count, "sha256": hasher.hexdigest(),
            "mode": stat.S_IMODE(before.st_mode)}, bytes(prefix)


def verify_actual_native_artifacts(root: Path, parent: dict) -> list[dict]:
    lambda_dir = parent.get("lambda_dir")
    require(isinstance(lambda_dir, str) and lambda_dir, "NATIVE_ARTIFACT_ROOT_MISSING")
    specs = (
        ("worker_package", parent.get("worker_package_path"), "package_sha256", 64 * 1024 * 1024, False),
        ("telemetry_layer", parent.get("telemetry_layer_path"), "telemetry_layer_sha256", 64 * 1024 * 1024, False),
        ("worker_elf", lambda_dir + "/bootstrap/bootstrap", "bootstrap_sha256", 256 * 1024 * 1024, True),
        ("helper_elf", lambda_dir + "/telemetry-extension/bootstrap", "extension_sha256", 256 * 1024 * 1024, True),
        ("launcher_elf", (PurePosixPath(lambda_dir).parent / "telemetry-limit-launcher").as_posix(),
         "launcher_sha256", 64 * 1024 * 1024, True),
    )
    rows = []
    for role, rel, field, cap, is_elf in specs:
        require(isinstance(rel, str) and rel, "NATIVE_ARTIFACT_PATH_MISSING:" + role)
        ref, prefix = hash_file_bounded(root, rel, cap)
        require(ref["sha256"] == parent.get(field) == EXPECTED_NATIVE_ARTIFACTS.get(field),
                "NATIVE_ARTIFACT_BODY_IDENTITY:" + role)
        row = {"role": role, **ref}
        if is_elf:
            require(prefix[:6] == b"\x7fELF\x02\x01"
                    and int.from_bytes(prefix[18:20], "little") == 62,
                    "NATIVE_ELF_IDENTITY:" + role)
            row.update({"elf_class": 64, "elf_endianness": "little", "elf_machine": 62})
        rows.append(row)
    return rows


def require_ref_shape(value: object, label: str) -> dict:
    require(isinstance(value, dict) and set(value) == {"path", "bytes", "sha256"},
            "REF_SCHEMA:" + label)
    safe_relpath(value.get("path"))
    require(type(value.get("bytes")) is int and value["bytes"] > 0
            and isinstance(value.get("sha256"), str) and SHA256_RE.fullmatch(value["sha256"]) is not None,
            "REF_IDENTITY_SCHEMA:" + label)
    return value


def check_ref(root: Path, expected: object, label: str, maximum: int) -> tuple[dict, bytes]:
    ref = require_ref_shape(expected, label)
    actual, raw = read_bounded(root, ref["path"], maximum)
    require(actual == ref, "REF_IDENTITY_MISMATCH:" + label)
    return actual, raw


def require_successor_path_allowlist(name: str, path: str) -> None:
    path = safe_relpath(path)
    if name == "source_freeze":
        require(path == "evidence/source/freeze.json", "SUCCESSOR_FREEZE_PATH_ALLOWLIST")
    elif name == "source_contract":
        require(path == "Q/runtime99-v8-controller-transition-v1/source-contract/source-contract-v1.json",
                "SUCCESSOR_SOURCE_CONTRACT_PATH")
    elif name in ("source_candidate", "source_review"):
        prefix = ("evidence/qualification/readiness-budget-epoch-v1/"
                  "cell-cap-extension-three-cells-v1/controller-runtime99-bridge-candidate-v")
        require(path.startswith(prefix) and re.fullmatch(
            re.escape(prefix) + r"[1-9][0-9]*/[A-Za-z0-9_.-]+\.json", path) is not None,
            "SUCCESSOR_SOURCE_TRANSITION_PATH_ALLOWLIST:" + name)
    elif name == "strict_source_result":
        require(re.fullmatch(
            r"Q/runtime99-controller-allowlist-v[1-9][0-9]*/strict-source-transition-result-v[1-9][0-9]*\.json",
            path) is not None, "SUCCESSOR_STRICT_RESULT_PATH_ALLOWLIST")
    elif name == "build_candidate":
        require(re.fullmatch(
            r"Q/runtime99-controller-allowlist-v[1-9][0-9]*/postfreeze-build-candidate-v[1-9][0-9]*\.json",
            path) is not None, "SUCCESSOR_BUILD_PATH_ALLOWLIST")
    else:
        raise VerifyError("SUCCESSOR_REF_NAME_UNKNOWN")


def closure_is_complete(closure: dict) -> None:
    require(closure.get("schema") == "runtime99-source-package-v6-remote-closure-candidate-v1"
            and closure.get("schema_version") == 6
            and closure.get("status") == "V6_SOURCE_PACKAGE_AND_SIX_OBJECTS_FULL_GET_VERIFIED_NOT_FULL_QUALIFICATION"
            and closure.get("campaign_id") == "lambda-granular-v3-capture-r10"
            and closure.get("source_freeze_sha256") == PARENT_SOURCE_FREEZE
            and closure.get("build_manifest_sha256") == PARENT_CANONICAL_BUILD,
            "PARENT_CLOSURE_BINDING")
    require(closure.get("aws_identity") == {
        "account": "356764711652",
        "arn": "arn:aws:iam::356764711652:user/harsh",
        "profile": "edinburgh-shyam",
        "region": "us-west-1",
    }, "PARENT_CLOSURE_AWS_IDENTITY")
    for flag in ("campaign_admission", "deployment_authorized", "dispatch_authorized",
                 "full_qualification_claim", "lambda_invoked", "query_invoked",
                 "reserve_access", "native_recompiled_by_archiver", "scientific_qualification_reuse"):
        require(closure.get(flag) is False, "PARENT_CLOSURE_FLAG:" + flag)
    objects = closure.get("objects")
    require(isinstance(objects, list) and len(objects) == 6, "PARENT_CLOSURE_OBJECT_COUNT")
    for i, obj in enumerate(objects):
        require(isinstance(obj, dict) and obj.get("status") == "FULL_GET_SHA256_VERIFIED",
                "PARENT_CLOSURE_OBJECT_STATUS:" + str(i))
        get = obj.get("get")
        require(isinstance(get, dict) and get.get("http_status") == 200
                and get.get("body_bytes") == obj.get("bytes")
                and get.get("body_sha256") == obj.get("sha256"),
                "PARENT_CLOSURE_OBJECT_GET:" + str(i))
    require(closure.get("request_counts") == {
        "object_count": 6, "conditional_put_attempts": 6, "complete_get_attempts": 6},
        "PARENT_CLOSURE_REQUEST_COUNTS")
    archive = closure.get("source_archive")
    require(isinstance(archive, dict) and archive.get("full_get_sha256_verified") is True
            and archive.get("sha256") == "6e5244224d2098e22964dc06b8fb4c443f9a99faa15a9596cf1ec3062a8a617b"
            and archive.get("bytes") == 32092753 and archive.get("member_count") == 153
            and archive.get("bucket") == "harsh-lambda-full-v1-356764711652"
            and archive.get("key") == (
                "campaigns/lambda-granular-v3-capture-r10/qualification/runtime99-source-delta-v1/v6/"
                "6e5244224d2098e22964dc06b8fb4c443f9a99faa15a9596cf1ec3062a8a617b/"
                "runtime99-source-delta-v6-candidate.tar.gz"),
            "PARENT_SOURCE_ARCHIVE_BINDING")
    outer = archive.get("member_audit", {})
    require(outer.get("member_count") == 153 and isinstance(outer.get("members"), list)
            and len(outer["members"]) == 153
            and all(row.get("verified") is True for row in outer["members"]),
            "PARENT_OUTER_MEMBER_AUDIT")
    require(closure.get("member_count") == 153 and closure.get("raw_bytes") == 53753994
            and closure.get("request_counts") == {
                "object_count": 6, "conditional_put_attempts": 6, "complete_get_attempts": 6},
            "PARENT_CLOSURE_MEMBER_OR_REQUEST_COUNTS")
    archive_ref = closure.get("source_archive")
    for key, refkey in (("source_local_audit_ref", "source_local_audit_ref"),
                        ("source_manifest_ref", "source_manifest_ref"),
                        ("source_descriptor_ref", "source_descriptor_ref"),
                        ("root_preservation_review_ref", "root_preservation_review_ref")):
        ref = closure.get(refkey)
        require(isinstance(ref, dict) and isinstance(ref.get("path"), str)
                and type(ref.get("bytes")) is int and isinstance(ref.get("sha256"), str),
                "PARENT_CLOSURE_REF:" + key)
    require(archive_ref.get("full_get_sha256_verified") is True
            and archive_ref.get("member_audit", {}).get("members", [])[1].get("sha256") == PARENT_SOURCE_FREEZE,
            "PARENT_FREEZE_MEMBER_NOT_VERIFIED")


def verify_parent_freeze_member(root: Path, closure: dict) -> None:
    """Bind c0 freeze through the full-readback V6 source package sidecar."""
    audit_ref = closure.get("source_local_audit_ref")
    actual_ref, raw = check_ref(root, audit_ref, "parent_source_local_audit", MAX_JSON_BYTES)
    obj = next((row for row in closure["objects"]
                if row.get("path") == actual_ref["path"]
                and row.get("bytes") == actual_ref["bytes"]
                and row.get("sha256") == actual_ref["sha256"]), None)
    require(obj is not None and obj.get("status") == "FULL_GET_SHA256_VERIFIED",
            "PARENT_LOCAL_AUDIT_NOT_REMOTE_VERIFIED")
    try:
        audit = json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise VerifyError("PARENT_LOCAL_AUDIT_INVALID") from None
    rows = audit.get("members")
    freeze_rows = [row for row in rows if row.get("source_path") == "evidence/source/freeze.json"] \
        if isinstance(rows, list) else []
    require(len(freeze_rows) == 1 and freeze_rows[0].get("bytes") == 15145652
            and freeze_rows[0].get("sha256") == PARENT_SOURCE_FREEZE,
            "PARENT_FREEZE_MEMBER_NOT_VERIFIED")
    archive_rows = closure["source_archive"]["member_audit"].get("members")
    archive_freeze_rows = [row for row in archive_rows
                           if row.get("archive_member") == "controls/evidence/source/freeze.json"] \
        if isinstance(archive_rows, list) else []
    require(len(archive_freeze_rows) == 1 and archive_freeze_rows[0].get("bytes") == 15145652
            and archive_freeze_rows[0].get("sha256") == PARENT_SOURCE_FREEZE
            and archive_freeze_rows[0].get("verified") is True,
            "PARENT_FREEZE_ARCHIVE_MEMBER_NOT_VERIFIED")


def verify_parent_baseline(root: Path, baseline: dict | None = None,
                           require_current_freeze: bool = False) -> dict:
    """Check pinned c0/38aa/v7/2731 ancestry and actual native bodies."""
    expected = {
        "canonical_build": {"path": CANONICAL_BUILD_REL, "bytes": 12278,
                            "sha256": PARENT_CANONICAL_BUILD},
        "source_closure": {"path": PARENT_CLOSURE_REL, "bytes": 94497,
                           "sha256": PARENT_REMOTE_CLOSURE},
        "native_parent": {"path": NATIVE_PARENT_REL, "bytes": 12278,
                          "sha256": NATIVE_PARENT_BUILD},
    }
    if baseline is not None:
        require(isinstance(baseline, dict) and set(baseline) == set(expected),
                "BASELINE_REF_KEYS")
        refs = {}
        raws = {}
        for name, fixed in expected.items():
            ref, raw = check_ref(root, baseline.get(name), name, MAX_JSON_BYTES)
            require(ref == fixed, "BASELINE_PARENT_PIN:" + name)
            refs[name], raws[name] = ref, raw
    else:
        refs, raws = {}, {}
        for name, fixed in expected.items():
            ref, raw = read_bounded(root, fixed["path"], MAX_JSON_BYTES)
            require(ref == fixed, "BASELINE_PARENT_PIN:" + name)
            refs[name], raws[name] = ref, raw
    try:
        canonical_build = json.loads(raws["canonical_build"])
        closure = json.loads(raws["source_closure"])
        native_parent = json.loads(raws["native_parent"])
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise VerifyError("BASELINE_JSON_INVALID") from None
    require(canonical_build.get("source_freeze_sha256") == PARENT_SOURCE_FREEZE
            and canonical_build.get("previous_build_manifest_sha256") == NATIVE_PARENT_BUILD
            and canonical_build.get("controller_transition", {}).get("parent_build_sha256") == NATIVE_PARENT_BUILD,
            "CANONICAL_PREDECESSOR_LINEAGE")
    for key, value in EXPECTED_NATIVE_ARTIFACTS.items():
        require(native_parent.get(key) == value, "NATIVE_PARENT_ARTIFACT_IDENTITY:" + key)
        require(canonical_build.get(key) == value, "CANONICAL_NATIVE_ARTIFACT_IDENTITY:" + key)
    for field in NATIVE_FIELDS:
        require(canonical_build.get(field) == native_parent.get(field),
                "PARENT_NATIVE_FIELD_DIVERGED:" + field)
    require(canonical_build.get("lambda_dir") == native_parent.get("lambda_dir")
            and canonical_build.get("worker_package_path") == native_parent.get("worker_package_path")
            and canonical_build.get("telemetry_layer_path") == native_parent.get("telemetry_layer_path"),
            "PARENT_NATIVE_ARTIFACT_PATH_DIVERGED")
    closure_is_complete(closure)
    verify_parent_freeze_member(root, closure)
    actual_artifacts = verify_actual_native_artifacts(root, canonical_build)
    freeze_ref = {"archive_member": "controls/evidence/source/freeze.json",
                  "bytes": 15145652, "sha256": PARENT_SOURCE_FREEZE}
    if require_current_freeze:
        current_freeze_ref, current_freeze_raw = read_bounded(root, "evidence/source/freeze.json", MAX_FREEZE_BYTES)
        require(current_freeze_ref["bytes"] == 15145652
                and current_freeze_ref["sha256"] == PARENT_SOURCE_FREEZE,
                "CURRENT_PARENT_FREEZE_NOT_C0")
        current_freeze = json.loads(current_freeze_raw)
        gate_path = "python/current_native_qualification_transition.py"
        gate_ref, _gate_raw = read_bounded(root, gate_path, MAX_JSON_BYTES)
        require(any(row.get("path") == gate_path and row.get("bytes") == gate_ref["bytes"]
                    and row.get("sha256") == gate_ref["sha256"]
                    for row in current_freeze.get("artifacts", [])),
                "CURRENT_PARENT_GATE_NOT_FROZEN")
        freeze_ref = current_freeze_ref
    return {
        "canonical_build_ref": refs["canonical_build"],
        "source_closure_ref": refs["source_closure"],
        "immutable_native_parent_ref": refs["native_parent"],
        "source_freeze_ref": freeze_ref,
        "actual_native_artifacts": actual_artifacts,
        "closure_outer_members": 153,
        "closure_inherited_members": 76,
        "closure_remote_full_get_objects": 6,
    }


def verify(root: Path, manifest_rel: str, expected_manifest_sha256: str) -> dict:
    root = root.resolve(strict=True)
    require(SHA256_RE.fullmatch(expected_manifest_sha256) is not None, "INPUT_MANIFEST_SHA_SCHEMA")
    require(manifest_rel.startswith("Q/runtime99-v8-controller-transition-v1/metadata-publisher/"), "INPUT_MANIFEST_PATH_ALLOWLIST")
    manifest_ref, manifest_raw = read_bounded(root, manifest_rel, MAX_REFS_BYTES)
    require(manifest_ref["sha256"] == expected_manifest_sha256, "INPUT_MANIFEST_SHA_MISMATCH")
    try:
        manifest = json.loads(manifest_raw)
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise VerifyError("INPUT_MANIFEST_INVALID_JSON") from None
    require(isinstance(manifest, dict)
            and manifest.get("schema") == "runtime99-build-rekey-v4-input-ref-manifest-v1"
            and manifest.get("status") == "ROOT_REVIEWED_RUNTIME99_BUILD_REKEY_V4_INPUT_REFS"
            and manifest.get("reviewed_by") == "root",
            "INPUT_MANIFEST_NOT_ROOT_REVIEWED")
    require(manifest.get("campaign_id") == "lambda-granular-v3-capture-r10"
            and manifest.get("schema_version") == 1,
            "INPUT_MANIFEST_CAMPAIGN_OR_VERSION")
    for flag in ("campaign_admission", "deployment_authorized", "dispatch_authorized",
                 "query_invoked", "reserve_opened"):
        require(manifest.get(flag) is False, "INPUT_MANIFEST_FLAG:" + flag)

    baseline = manifest.get("baseline")
    successor = manifest.get("successor")
    require(isinstance(baseline, dict) and isinstance(successor, dict), "INPUT_MANIFEST_SECTIONS")
    base = verify_parent_baseline(root, baseline, require_current_freeze=False)
    canon_ref = base["canonical_build_ref"]
    closure_ref = base["source_closure_ref"]
    native_ref = base["immutable_native_parent_ref"]
    canon_ref, canonical_build_raw = check_ref(root, canon_ref, "canonical_build_recheck", MAX_JSON_BYTES)
    canonical_build = json.loads(canonical_build_raw)
    native_ref, native_parent_raw = check_ref(root, native_ref, "native_parent_recheck", MAX_JSON_BYTES)
    native_parent = json.loads(native_parent_raw)

    expected_keys = {"source_freeze", "source_contract", "source_candidate", "source_review",
                     "strict_source_result", "build_candidate"}
    require(set(successor) == expected_keys, "SUCCESSOR_REF_KEYS")
    max_by_key = {"source_freeze": MAX_FREEZE_BYTES, "source_contract": MAX_JSON_BYTES,
                  "source_candidate": MAX_JSON_BYTES,
                  "source_review": MAX_JSON_BYTES, "strict_source_result": MAX_JSON_BYTES,
                  "build_candidate": MAX_JSON_BYTES}
    successor_refs, successor_values = {}, {}
    for name in sorted(expected_keys):
        require(isinstance(successor[name], dict), "SUCCESSOR_REF_NOT_OBJECT:" + name)
        require_successor_path_allowlist(name, successor[name].get("path"))
        ref, raw = check_ref(root, successor[name], name, max_by_key[name])
        successor_refs[name] = ref
        if name != "source_freeze":
            try:
                successor_values[name] = json.loads(raw)
            except (UnicodeDecodeError, json.JSONDecodeError):
                raise VerifyError("SUCCESSOR_JSON_INVALID:" + name) from None

    freeze_id = successor_refs["source_freeze"]
    source_candidate_ref = successor_refs["source_candidate"]
    source_review_ref = successor_refs["source_review"]
    strict = successor_values["strict_source_result"]
    source_contract = successor_values["source_contract"]
    candidate = successor_values["source_candidate"]
    review = successor_values["source_review"]
    build = successor_values["build_candidate"]
    freeze_sha = freeze_id["sha256"]
    build_ref = successor_refs["build_candidate"]
    source_contract_ref = successor_refs["source_contract"]
    runtime_parent = {
        "source_freeze_sha256": "99a0fdc081f4435d23820418dc2d0b8ba85c9f2a2e208ce276e8dc2f0078b084",
        "build_manifest_sha256": NATIVE_PARENT_BUILD,
        "deployment_index_sha256": "ee0745761bfaf68125cf4051736e0e11ea2b5455d81b5fc21cee3af650ef7fee",
        "worker_package_sha256": "abb21034d154c6129e7dd73bfd63cc4e29f4f91759c0ac7245ac3daa375d1aad",
        "telemetry_layer_sha256": "eba0ae73fd2ec7a82d466fab5e705ae3e3a6ec94d5fdda2e679349fffe00224a",
        "function_prefix": "harsh-lambda-granular-v3-r10-g99a0fdc081f4-2731cf75",
    }
    require(source_contract.get("schema") == "runtime99-v8-controller-source-contract-v1"
            and source_contract.get("status") == "CUMULATIVE_25_PARENT99_SOURCE_SCOPE_STAGED_NOT_INSTALLED"
            and source_contract.get("parent_runtime") == runtime_parent,
            "V8_SOURCE_CONTRACT_PARENT_OR_STATUS")
    source_parent = source_contract.get("controller_source_parent")
    require(source_parent == {
        "source_freeze_ref": {"path": "evidence/source/freeze.json", "bytes": 15145652,
                              "sha256": PARENT_SOURCE_FREEZE},
        "build_manifest_ref": {"path": CANONICAL_BUILD_REL, "bytes": 12278,
                                "sha256": PARENT_CANONICAL_BUILD},
    }, "V8_SOURCE_CONTRACT_CONTROLLER_PARENT")
    allowed_paths = source_contract.get("allowed_source_paths")
    patch_paths = source_contract.get("source_patch_paths")
    patch_map = source_contract.get("source_patch_map")
    files = source_contract.get("files")
    require(isinstance(allowed_paths, list) and len(allowed_paths) == 25
            and allowed_paths == sorted(set(allowed_paths))
            and isinstance(patch_paths, list) and patch_paths == sorted(set(patch_paths))
            and isinstance(patch_map, dict) and set(patch_map) == set(patch_paths)
            and set(patch_paths).issubset(set(allowed_paths))
            and isinstance(files, list) and len(files) == 25
            and {row.get("path") for row in files if isinstance(row, dict)} == set(allowed_paths),
            "V8_SOURCE_CONTRACT_PATH_MAP")
    for field in ("v8_candidate_ref", "v8_root_review_ref", "v23_stage_manifest_ref",
                  "v23_preflight_metadata_ref"):
        ref = source_contract.get(field)
        require(isinstance(ref, dict) and set(ref) == {"path", "bytes", "sha256"},
                "V8_SOURCE_CONTRACT_REF_SHAPE:" + field)
        check_ref(root, ref, "source_contract_" + field, MAX_JSON_BYTES)
    for path in patch_paths:
        row = patch_map[path]
        require(isinstance(row, dict) and set(row) == {"before", "after"}
                and (row["before"] is None or (isinstance(row["before"], dict)
                    and set(row["before"]) == {"bytes", "sha256"}
                    and type(row["before"]["bytes"]) is int and row["before"]["bytes"] > 0))
                and isinstance(row["after"], dict)
                and set(row["after"]) == {"bytes", "sha256"}
                and type(row["after"]["bytes"]) is int and row["after"]["bytes"] > 0,
                "V8_SOURCE_CONTRACT_PATCH_ROW:" + path)
    require(candidate.get("source_contract_ref") == source_contract_ref
            and candidate.get("runtime_parent") == runtime_parent
            and candidate.get("controller_source_parent") == source_parent
            and candidate.get("source_patch_paths") == patch_paths
            and candidate.get("source_patch_map") == patch_map,
            "SOURCE_CANDIDATE_CONTRACT_BINDING")
    require(candidate.get("schema") == "runtime99-controller-source-transition-candidate-v2"
            and candidate.get("status") == "RUNTIME99_CONTROLLER_SOURCE_TRANSITION_CANDIDATE_V2_NOT_ADMISSION",
            "SOURCE_CANDIDATE_SCHEMA")
    require(candidate.get("successor_freeze_ref") == freeze_id
            and candidate.get("successor_build_ref") == build_ref,
            "SOURCE_CANDIDATE_SUCCESSOR_REFS")
    require(review.get("schema") == "native-readiness-epoch-source-review-v2"
            and review.get("status") == "ROOT_REVIEWED_NATIVE_READINESS_SOURCE_TRANSITION_V2"
            and review.get("candidate_ref") == source_candidate_ref
            and review.get("successor_build_ref") == build_ref
            and review.get("source_contract_ref") == source_contract_ref
            and review.get("runtime_parent") == runtime_parent
            and review.get("controller_source_parent") == source_parent
            and review.get("source_patch_paths") == patch_paths
            and review.get("source_patch_map") == patch_map,
            "SOURCE_REVIEW_BINDING")
    binding = strict.get("binding")
    require(strict.get("status") == "QUALIFIED_NATIVE_RUNTIME99_CONTROLLER_SOURCE_TRANSITION"
            and isinstance(binding, dict)
            and binding.get("status") == "RUNTIME99_CONTROLLER_SOURCE_TRANSITION_VERIFIED_NOT_ADMISSION"
            and binding.get("source_review_ref") == source_review_ref
            and binding.get("successor") == {"source_freeze_sha256": freeze_sha,
                                               "build_manifest_sha256": build_ref["sha256"]},
            "STRICT_SOURCE_RESULT_BINDING")
    for flag in ("campaign_admission", "deployment_authorized", "scientific_qualification_reuse"):
        require(strict.get(flag) is False, "STRICT_SOURCE_RESULT_FLAG:" + flag)
    require(build.get("source_freeze_sha256") == freeze_sha, "BUILD_CANDIDATE_FREEZE_BINDING")
    for field in NATIVE_FIELDS:
        require(build.get(field) == native_parent.get(field) == canonical_build.get(field),
                "BUILD_CANDIDATE_NATIVE_FIELD_CHANGED:" + field)
    require(build.get("lambda_dir") == native_parent.get("lambda_dir")
            and build.get("worker_package_path") == native_parent.get("worker_package_path")
            and build.get("telemetry_layer_path") == native_parent.get("telemetry_layer_path"),
            "BUILD_CANDIDATE_NATIVE_PATH_CHANGED")

    return {
        "schema": "runtime99-build-rekey-v4-read-only-verification-v1",
        "status": "SUCCESSOR_SOURCE_BUILD_REFS_VERIFIED_NOT_PUBLISHED",
        "input_manifest_ref": manifest_ref,
        "parent_bindings": {
            "source_freeze_sha256": PARENT_SOURCE_FREEZE,
            "canonical_predecessor_build_ref": canon_ref,
            "source_package_closure_ref": closure_ref,
            "immutable_native_parent_build_ref": native_ref,
            "native_artifact_sha256": EXPECTED_NATIVE_ARTIFACTS,
            "inherited_source_member_count": 76,
            "current_outer_archive_member_count": 153,
            "remote_full_get_object_count": 6,
            "actual_native_artifacts": base["actual_native_artifacts"],
        },
        "successor_bindings": successor_refs,
        "campaign_admission": False,
        "deployment_authorized": False,
        "publication_performed": False,
        "generation_index_created": False,
        "query_invoked": False,
        "reserve_opened": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--baseline-only", action="store_true",
                       help="verify only the fixed current parent closure/build/native bodies; no successor refs required")
    mode.add_argument("--input-ref-manifest",
                        help="root-reviewed JSON reference manifest under Q/runtime99-v8-controller-transition-v1/metadata-publisher/")
    parser.add_argument("--input-ref-manifest-sha256",
                        help="actual SHA-256 of that manifest")
    args = parser.parse_args()
    try:
        if args.baseline_only:
            require(args.input_ref_manifest_sha256 is None, "BASELINE_ONLY_MANIFEST_SHA_NOT_ALLOWED")
            baseline = verify_parent_baseline(args.root, require_current_freeze=True)
            result = {
                "schema": "runtime99-build-rekey-v4-read-only-verification-v1",
                "status": "FIXED_PARENT_BASELINE_VERIFIED_NOT_PUBLISHED",
                "parent_bindings": baseline,
                "campaign_admission": False,
                "deployment_authorized": False,
                "publication_performed": False,
                "generation_index_created": False,
                "query_invoked": False,
                "reserve_opened": False,
            }
        else:
            require(args.input_ref_manifest_sha256 is not None, "INPUT_MANIFEST_SHA_REQUIRED")
            result = verify(args.root, args.input_ref_manifest, args.input_ref_manifest_sha256)
    except (OSError, VerifyError) as exc:
        print(json.dumps({"status": "REFUSED", "reason": str(exc)}, sort_keys=True), file=sys.stderr)
        return 2
    print(json.dumps(result, sort_keys=True, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
