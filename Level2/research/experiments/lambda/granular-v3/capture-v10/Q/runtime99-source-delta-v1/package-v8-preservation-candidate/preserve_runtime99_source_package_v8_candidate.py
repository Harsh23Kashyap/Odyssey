#!/usr/bin/env python3
"""Preserve one root-reviewed V8 source package as six bounded S3 objects.

Default mode verifies the local package only. Cloud execution requires the
exact root review SHA. It performs conditional PUTs and full GET verification
for the archive, manifest, audit, descriptor, review, and this uploader. It
never invokes Lambda, changes canonical metadata, or deletes local inputs.
"""
from __future__ import annotations

import argparse
import base64
import gzip
import hashlib
import io
import json
import os
import signal
import stat
import tarfile
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath

CAP = Path(__file__).resolve().parents[3]
BASE = "Q/runtime99-source-delta-v1"
PACKAGE_REL = BASE + "/package-v8-candidate"
INPUT_REL = BASE + "/package-v8-inputs/root-reviewed-input-manifest-v1.json"
TOOLS_REL = BASE + "/package-v8-preservation-candidate"
ARCHIVE_NAME = "runtime99-source-delta-v8-candidate.tar.gz"
ARCHIVE_REL = PACKAGE_REL + "/" + ARCHIVE_NAME
MANIFEST_REL = PACKAGE_REL + "/manifest-v8-candidate.json"
AUDIT_REL = PACKAGE_REL + "/local-audit-v8-candidate.json"
DESCRIPTOR_REL = PACKAGE_REL + "/descriptor-v8-candidate.json"
REVIEW_REL = TOOLS_REL + "/root-s3-preservation-review-v8.json"
PROOF_REL = TOOLS_REL + "/s3-preservation-proof-v8-candidate.json"
UPLOADER_REL = TOOLS_REL + "/preserve_runtime99_source_package_v8_candidate.py"
UPLOADER_ARCHIVE_MEMBER = "proofs/v8-preservation/preserve_runtime99_source_package_v8_candidate.py"
V6_ARCHIVE_MEMBER = "proofs/v6-base/runtime99-source-delta-v6.tar.gz"
V6_CLOSURE_MEMBER = "proofs/v6-base/remote-closure.json"
V6_ARCHIVE_BYTES = 32_092_753
V6_ARCHIVE_SHA = "6e5244224d2098e22964dc06b8fb4c443f9a99faa15a9596cf1ec3062a8a617b"

ACCOUNT = "356764711652"
ARN = "arn:aws:iam::356764711652:user/harsh"
PROFILE = "edinburgh-shyam"
REGION = "us-west-1"
BUCKET = "harsh-lambda-full-v1-356764711652"
KEY_ROOT = "campaigns/lambda-granular-v3-capture-r10/qualification/runtime99-source-delta-v1/v8"

MAX_ARCHIVE = 128 * 1024 * 1024
MAX_METADATA = 4 * 1024 * 1024
MAX_SOURCE_FREEZE = 32 * 1024 * 1024
MAX_REVIEW = 1024 * 1024
MAX_UPLOADER = 2 * 1024 * 1024
MAX_OBJECTS = 6
MAX_TOTAL_BYTES = 140 * 1024 * 1024
MAX_RAW_BYTES = 256 * 1024 * 1024
MAX_MEMBER_COUNT = 256
MAX_MEMBER_BYTES = 128 * 1024 * 1024
MAX_SCRIPT_SECONDS = 1800

FALSE_FLAGS = (
    "campaign_admission", "deployment_authorized", "dispatch_authorized",
    "scientific_qualification_reuse", "full_qualification_claim",
    "query_invoked", "lambda_invoked", "reserve_access",
    "native_recompiled_by_archiver",
)
NATIVE_ROLES = ("worker_package", "telemetry_layer", "worker_elf", "helper_elf", "launcher_elf")
NATIVE_EXPECTED = {
    "worker_package": ("native/worker-package.zip", "abb21034d154c6129e7dd73bfd63cc4e29f4f91759c0ac7245ac3daa375d1aad", False),
    "telemetry_layer": ("native/telemetry-layer.zip", "eba0ae73fd2ec7a82d466fab5e705ae3e3a6ec94d5fdda2e679349fffe00224a", False),
    "worker_elf": ("native/bootstrap/bootstrap", "52069d3bb97e1eaca3722fbbcf03eac34f348957a03b76ac2199fa6c20807ccf", True),
    "helper_elf": ("native/telemetry-extension/bootstrap", "180feaee2d1a6281c99b9fc7b3c1fb70f69eba0ae54220e0c84d263548703430", True),
    "launcher_elf": ("native/telemetry-limit-launcher", "171b69ce291245c2585ee45546f4e2e77bdbced1dd27a58ad0c16190d269989b", True),
}
NETWORK_API_ATTEMPTED = False


class PreserveError(Exception):
    def __init__(self, code: str, error_class: str | None = None):
        super().__init__(code)
        self.code = code
        self.error_class = error_class


class StreamFailure(PreserveError):
    def __init__(self, code: str, partial_bytes: int, partial_sha256: str, error_class: str):
        super().__init__(code, error_class)
        self.partial_bytes = partial_bytes
        self.partial_sha256 = partial_sha256


def need(ok: bool, code: str) -> None:
    if not ok:
        raise PreserveError(code)


def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def safe_rel(value: object) -> str:
    need(isinstance(value, str) and value and "\\" not in value and ":" not in value, "PATH_TYPE")
    p = PurePosixPath(value)
    need(not p.is_absolute() and p.as_posix() == value and all(x not in ("", ".", "..") for x in p.parts), "PATH_INVALID")
    need(not ({x.casefold() for x in p.parts} & {"reserve", "sealed", "sealed-reserve", "confirmation", "sealed-confirmation"}), "PATH_RESERVED")
    return value


def read_local(root: Path, rel: str, cap: int) -> bytes:
    safe_rel(rel)
    at = root
    parts = PurePosixPath(rel).parts
    for i, part in enumerate(parts):
        at = at / part
        st = at.lstat()
        need(not stat.S_ISLNK(st.st_mode) and (i == len(parts) - 1 or stat.S_ISDIR(st.st_mode)), "PATH_SYMLINK_OR_TYPE:" + rel)
    need(stat.S_ISREG(st.st_mode) and st.st_size <= cap, "FILE_CAP_OR_TYPE:" + rel)
    body = at.read_bytes()
    after = at.stat()
    need(len(body) == st.st_size and (st.st_dev, st.st_ino, st.st_mtime_ns) == (after.st_dev, after.st_ino, after.st_mtime_ns), "FILE_CHANGED:" + rel)
    return body


def local_ref(root: Path, rel: str, cap: int) -> tuple[dict, bytes]:
    body = read_local(root, rel, cap)
    return {"path": rel, "bytes": len(body), "sha256": sha(body)}, body


def verify_archive(archive: bytes, rows: list[dict], max_raw: int) -> tuple[list[dict], int]:
    need(len(archive) <= MAX_ARCHIVE, "ARCHIVE_COMPRESSED_CAP")
    expected = {}
    for row in rows:
        name = safe_rel(row.get("archive_member"))
        need(name not in expected and type(row.get("bytes")) is int and 0 <= row["bytes"] <= MAX_MEMBER_BYTES
             and type(row.get("mode")) is int and 0 <= row["mode"] <= 0o777
             and isinstance(row.get("sha256"), str) and len(row["sha256"]) == 64, "AUDIT_MEMBER_ROW")
        expected[name] = row
    need(0 < len(expected) <= MAX_MEMBER_COUNT, "AUDIT_MEMBER_COUNT")
    actual, seen, raw_total = [], set(), 0
    try:
        with tarfile.open(fileobj=io.BytesIO(archive), mode="r:gz") as tf:
            infos = tf.getmembers()
            need(len(infos) == len(expected), "TAR_MEMBER_COUNT")
            for info in infos:
                name = safe_rel(info.name)
                need(name not in seen and info.isfile() and not info.issym() and not info.islnk() and not info.isdev(), "TAR_MEMBER_TYPE_OR_DUP")
                seen.add(name)
                row = expected.get(name)
                need(row is not None and info.size == row["bytes"] and info.mode == row["mode"], "TAR_MEMBER_METADATA")
                stream = tf.extractfile(info)
                need(stream is not None, "TAR_MEMBER_STREAM")
                digest, count = hashlib.sha256(), 0
                while True:
                    chunk = stream.read(64 * 1024)
                    if not chunk:
                        break
                    count += len(chunk)
                    raw_total += len(chunk)
                    need(count <= row["bytes"] and raw_total <= max_raw, "TAR_RAW_CAP")
                    digest.update(chunk)
                need(count == row["bytes"] and digest.hexdigest() == row["sha256"], "TAR_MEMBER_BODY")
                actual.append({"archive_member": name, "bytes": count, "mode": info.mode,
                               "sha256": digest.hexdigest(), "verified": True})
    except tarfile.TarError as exc:
        raise PreserveError("TAR_INVALID", type(exc).__name__) from None
    need(seen == set(expected), "TAR_MEMBER_SET")
    actual.sort(key=lambda r: r["archive_member"])
    return actual, raw_total


def json_object(body: bytes, label: str) -> dict:
    try:
        value = json.loads(body)
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise PreserveError("JSON_INVALID:" + label) from None
    need(isinstance(value, dict), "JSON_NOT_OBJECT:" + label)
    return value


def validate_v8_package_states(manifest: dict, descriptor: dict, input_doc: dict) -> None:
    campaign = "lambda-granular-v3-capture-r10"
    need(manifest.get("schema") == "runtime99-source-delta-v8-manifest-v1"
         and manifest.get("status") == "LOCAL_ONLY_UNPUBLISHED_CANDIDATE_NOT_ADMISSION"
         and manifest.get("schema_version") == 8
         and manifest.get("campaign_id") == campaign, "V8_MANIFEST_STATE")
    need(descriptor.get("schema") == "runtime99-source-delta-v8-descriptor-v1"
         and descriptor.get("status") == "LOCAL_ONLY_UNPUBLISHED_CANDIDATE_NOT_ADMISSION"
         and descriptor.get("schema_version") == 8
         and descriptor.get("campaign_id") == campaign, "V8_DESCRIPTOR_STATE")
    need(input_doc.get("schema") == "runtime99-source-delta-v8-input-manifest-v1"
         and input_doc.get("status") == "ROOT_REVIEWED_RUNTIME99_SOURCE_DELTA_V8_INPUTS"
         and input_doc.get("reviewed_by") == "root"
         and input_doc.get("campaign_id") == campaign, "V8_INPUT_STATE")
    for label, doc in (("manifest", manifest), ("descriptor", descriptor), ("input", input_doc)):
        for flag in FALSE_FLAGS:
            if flag in doc:
                need(doc[flag] is False, f"AUTHORITY_FLAG:{label}:{flag}")


def validate_native_role_rows(native_rows: object, input_native: object) -> tuple[dict, dict]:
    need(isinstance(native_rows, list) and len(native_rows) == 5
         and isinstance(input_native, list) and len(input_native) == 5, "V8_NATIVE_ROW_COUNT")
    native_by_role = {r.get("role"): r for r in native_rows if isinstance(r, dict)}
    input_native_by_role = {r.get("role"): r for r in input_native if isinstance(r, dict)}
    need(len(native_by_role) == 5 and len(input_native_by_role) == 5
         and set(native_by_role) == set(NATIVE_ROLES)
         and set(input_native_by_role) == set(NATIVE_ROLES), "V8_NATIVE_ROLE_SET")
    return native_by_role, input_native_by_role


def verify_source_body_refs(root: Path, input_doc: dict, manifest: dict, by_member: dict,
                            contract: dict, freeze: dict) -> dict:
    paths = contract.get("source_patch_paths")
    patch = contract.get("source_patch_map")
    source_rows = input_doc.get("source_body_refs")
    need(isinstance(paths, list) and paths == sorted(set(paths)) and len(paths) == 25
         and isinstance(patch, dict) and sorted(patch) == paths, "V8_SOURCE_CONTRACT_MAP")
    need(isinstance(source_rows, list) and len(source_rows) == 25
         and manifest.get("source_patch_paths") == paths
         and manifest.get("source_body_count") == len(paths), "V8_SOURCE_BODY_SET")
    freeze_rows = {}
    for item in freeze.get("artifacts", []):
        if isinstance(item, dict) and isinstance(item.get("path"), str):
            need(item["path"] not in freeze_rows, "V8_FREEZE_DUPLICATE_PATH")
            freeze_rows[item["path"]] = {"bytes": item.get("bytes"), "sha256": item.get("sha256")}
    seen = set()
    for index, row in enumerate(source_rows):
        need(isinstance(row, dict) and set(row) == {"path", "archive_member", "ref"},
             "V8_SOURCE_BODY_ROW:" + str(index))
        path = safe_rel(row.get("path"))
        member = "source-delta/v8/" + path
        need(path in patch and path not in seen and row.get("archive_member") == member,
             "V8_SOURCE_BODY_PATH:" + path)
        ref = row.get("ref")
        need(isinstance(ref, dict) and set(ref) == {"path", "bytes", "sha256"}
             and ref.get("path") == path, "V8_SOURCE_BODY_REF:" + path)
        actual_ref, body = local_ref(root, path, MAX_MEMBER_BYTES)
        need(actual_ref == ref, "V8_SOURCE_BODY_LOCAL_IDENTITY:" + path)
        after = patch[path].get("after") if isinstance(patch[path], dict) else None
        need(isinstance(after, dict) and after == {"bytes": len(body), "sha256": sha(body)},
             "V8_SOURCE_BODY_PATCH_JOIN:" + path)
        need(freeze_rows.get(path) == after, "V8_SOURCE_BODY_FREEZE_JOIN:" + path)
        archived = by_member.get(member)
        need(archived is not None and archived.get("bytes") == len(body)
             and archived.get("sha256") == sha(body), "V8_SOURCE_BODY_ARCHIVE_JOIN:" + path)
        seen.add(path)
    need(seen == set(paths), "V8_SOURCE_BODY_SET")
    return {"source_body_count": len(seen), "source_patch_paths": paths,
            "source_freeze_sha256": input_doc.get("source_freeze_ref", {}).get("sha256")}


def verify_embedded_ref(root: Path, input_doc: dict, by_member: dict, field: str,
                        archive_member: str, expected_path: str | None = None,
                        max_bytes: int = MAX_METADATA) -> tuple[dict, bytes]:
    ref = input_doc.get(field)
    need(isinstance(ref, dict) and set(ref) == {"path", "bytes", "sha256"}
         and (expected_path is None or ref.get("path") == expected_path), "V8_INPUT_REF:" + field)
    actual_ref, body = local_ref(root, ref["path"], max_bytes)
    need(actual_ref == ref, "V8_INPUT_REF_BYTES:" + field)
    member = by_member.get(archive_member)
    need(member is not None and member.get("bytes") == ref["bytes"]
         and member.get("sha256") == ref["sha256"], "V8_INPUT_REF_ARCHIVE_JOIN:" + field)
    return ref, body


def validate_archive_sidecar_refs(manifest: dict, audit: dict, descriptor: dict,
                                  local_archive_ref: dict) -> dict:
    wire_ref = {"path": ARCHIVE_NAME, "bytes": local_archive_ref["bytes"],
                "sha256": local_archive_ref["sha256"]}
    need(manifest.get("archive") == wire_ref and audit.get("archive") == wire_ref
         and descriptor.get("archive") == wire_ref, "ARCHIVE_SIDECAR_JOIN")
    return wire_ref


def validate_native_binding(role: str, row: dict, input_row: dict, expected_path: str,
                            expected_member: str, expected_sha: str, hash_field: str, build: dict) -> dict:
    ref = row.get("ref")
    need(isinstance(ref, dict) and set(ref) == {"path", "bytes", "sha256"}
         and ref.get("path") == expected_path
         and row.get("archive_member") == expected_member
         and row.get("ref") == input_row.get("ref")
         and row.get("mode") == input_row.get("mode"), "V8_NATIVE_SOURCE_JOIN:" + role)
    need(isinstance(ref.get("bytes"), int) and ref["bytes"] >= 0
         and ref.get("sha256") == expected_sha == build.get(hash_field), "V8_NATIVE_BUILD_HASH:" + role)
    return ref


def verify_local_package(root: Path = CAP) -> dict:
    archive_ref, archive = local_ref(root, ARCHIVE_REL, MAX_ARCHIVE)
    manifest_ref, manifest_raw = local_ref(root, MANIFEST_REL, MAX_METADATA)
    audit_ref, audit_raw = local_ref(root, AUDIT_REL, MAX_METADATA)
    descriptor_ref, descriptor_raw = local_ref(root, DESCRIPTOR_REL, MAX_METADATA)
    input_ref, input_raw = local_ref(root, INPUT_REL, MAX_METADATA)
    manifest = json_object(manifest_raw, "manifest")
    audit = json_object(audit_raw, "audit")
    descriptor = json_object(descriptor_raw, "descriptor")
    input_doc = json_object(input_raw, "input-manifest")

    validate_v8_package_states(manifest, descriptor, input_doc)
    need(descriptor.get("campaign_id") == manifest.get("campaign_id") == input_doc.get("campaign_id"),
         "V8_CAMPAIGN_JOIN")

    need(manifest.get("input_manifest_ref") == input_ref, "INPUT_MANIFEST_REF")
    wire_archive_ref = validate_archive_sidecar_refs(manifest, audit, descriptor, archive_ref)
    need(descriptor.get("manifest") == {"path": Path(MANIFEST_REL).name, "bytes": len(manifest_raw), "sha256": sha(manifest_raw)}
         and descriptor.get("local_audit") == {"path": Path(AUDIT_REL).name, "bytes": len(audit_raw), "sha256": sha(audit_raw)}
         and manifest.get("local_audit_sha256") == sha(audit_raw), "DESCRIPTOR_SIDECAR_JOIN")
    members = audit.get("members")
    count, raw_total = audit.get("member_count"), audit.get("raw_bytes")
    need(audit.get("schema") == "runtime99-source-delta-v8-local-audit-v1"
         and audit.get("status") == "ALL_V8_OUTER_MEMBERS_HASHED_MODE_AND_TYPE_VERIFIED"
         and type(count) is int and 0 < count <= MAX_MEMBER_COUNT and isinstance(members, list) and len(members) == count
         and type(raw_total) is int and 0 <= raw_total <= MAX_RAW_BYTES, "V8_LOCAL_AUDIT_STATE")
    need(manifest.get("member_count") == count and manifest.get("raw_bytes") == raw_total, "V8_MEMBER_TOTAL_JOIN")
    actual_members, verified_raw = verify_archive(archive, members, MAX_RAW_BYTES)
    need(verified_raw == raw_total, "V8_ARCHIVE_RAW_TOTAL")
    by_member = {row["archive_member"]: row for row in actual_members}
    need(len(by_member) == count, "V8_MEMBER_DUPLICATES")

    # Bind the root-reviewed input manifest bytes inside the source archive.
    input_member = by_member.get("controls/package-input-manifest.json")
    need(input_member is not None and input_member["bytes"] == input_ref["bytes"]
         and input_member["sha256"] == input_ref["sha256"], "V8_EMBEDDED_INPUT_MANIFEST")

    # Exact five native artifacts: source body, build-manifest identity, and tar member.
    native_by_role, input_native_by_role = validate_native_role_rows(
        manifest.get("native_artifact_refs"), input_doc.get("native_artifact_refs"))
    source_freeze_ref, source_freeze_raw = verify_embedded_ref(
        root, input_doc, by_member, "source_freeze_ref", "controls/evidence/source/freeze.json",
        "evidence/source/freeze.json", MAX_SOURCE_FREEZE)
    source_contract_ref, source_contract_raw = verify_embedded_ref(
        root, input_doc, by_member, "source_contract_ref", "proofs/successor/source-contract.json")
    build_candidate_ref, build_candidate_raw = verify_embedded_ref(
        root, input_doc, by_member, "build_candidate_ref", "controls/published-build-candidate.json")
    canonical_build_ref, build_raw = verify_embedded_ref(
        root, input_doc, by_member, "canonical_build_ref", "controls/evidence/build/manifest.json",
        "evidence/build/manifest.json")
    need(source_freeze_ref == manifest.get("successor_source_freeze_ref")
         and build_candidate_ref == manifest.get("successor_build_candidate_ref"), "V8_SUCCESSOR_IDENTITY_JOIN")
    need(build_raw == build_candidate_raw, "V8_CANONICAL_BUILD_CANDIDATE_BYTES")
    contract = json_object(source_contract_raw, "source-contract")
    freeze = json_object(source_freeze_raw, "successor-freeze")
    build = json_object(build_raw, "canonical-build")
    build_candidate = json_object(build_candidate_raw, "build-candidate")
    need(build == build_candidate and build.get("source_freeze_sha256") == source_freeze_ref["sha256"],
         "V8_BUILD_PUBLICATION_BINDING")
    source_body_result = verify_source_body_refs(root, input_doc, manifest, by_member, contract, freeze)
    need(source_body_result["source_freeze_sha256"] == source_freeze_ref["sha256"], "V8_SOURCE_FREEZE_REF_JOIN")
    lambda_dir = build.get("lambda_dir")
    need(isinstance(lambda_dir, str) and lambda_dir, "V8_BUILD_LAMBDA_DIR")
    expected_native_paths = {
        "worker_package": build.get("worker_package_path"),
        "telemetry_layer": build.get("telemetry_layer_path"),
        "worker_elf": lambda_dir + "/bootstrap/bootstrap",
        "helper_elf": lambda_dir + "/telemetry-extension/bootstrap",
        "launcher_elf": str(PurePosixPath(lambda_dir).parent / "telemetry-limit-launcher"),
    }
    hash_fields = {"worker_package": "package_sha256", "telemetry_layer": "telemetry_layer_sha256",
                   "worker_elf": "bootstrap_sha256", "helper_elf": "extension_sha256", "launcher_elf": "launcher_sha256"}
    for role in NATIVE_ROLES:
        row = native_by_role[role]
        inp_row = input_native_by_role[role]
        expected_member, expected_sha, is_elf = NATIVE_EXPECTED[role]
        ref = validate_native_binding(role, row, inp_row, expected_native_paths[role],
                                      expected_member, expected_sha, hash_fields[role], build)
        body = read_local(root, ref["path"], MAX_MEMBER_BYTES)
        st = (root / ref["path"]).stat()
        need(len(body) == ref["bytes"] and sha(body) == ref["sha256"]
             and stat.S_IMODE(st.st_mode) == row["mode"], "V8_NATIVE_SOURCE_BODY:" + role)
        if is_elf:
            need(body[:6] == b"\x7fELF\x02\x01" and int.from_bytes(body[18:20], "little") == 62,
                 "V8_NATIVE_ELF_ID:" + role)
        else:
            need(body[:4] == b"PK\x03\x04", "V8_NATIVE_ZIP_ID:" + role)
        arch_row = by_member.get(expected_member)
        need(arch_row is not None and arch_row["bytes"] == ref["bytes"]
             and arch_row["sha256"] == ref["sha256"] and arch_row["mode"] == row["mode"],
             "V8_NATIVE_ARCHIVE_MEMBER:" + role)

    # Preserve the complete six-object V6 parent proof in the nested V8 package.
    parent_archive_ref = input_doc.get("parent_v6_archive_ref")
    parent_closure_ref = input_doc.get("parent_v6_closure_ref")
    need(isinstance(parent_archive_ref, dict) and parent_archive_ref.get("bytes") == V6_ARCHIVE_BYTES
         and parent_archive_ref.get("sha256") == V6_ARCHIVE_SHA, "V6_PARENT_ARCHIVE_REF")
    nested_archive = by_member.get(V6_ARCHIVE_MEMBER)
    need(nested_archive is not None and nested_archive["bytes"] == V6_ARCHIVE_BYTES
         and nested_archive["sha256"] == V6_ARCHIVE_SHA, "V6_PARENT_ARCHIVE_MEMBER")
    closure_row = by_member.get(V6_CLOSURE_MEMBER)
    need(isinstance(parent_closure_ref, dict) and closure_row is not None
         and closure_row["bytes"] == parent_closure_ref.get("bytes")
         and closure_row["sha256"] == parent_closure_ref.get("sha256"), "V6_PARENT_CLOSURE_MEMBER")
    with tarfile.open(fileobj=io.BytesIO(archive), mode="r:gz") as tf:
        closure_stream = tf.extractfile(V6_CLOSURE_MEMBER)
        need(closure_stream is not None, "V6_PARENT_CLOSURE_STREAM")
        closure = json_object(closure_stream.read(MAX_METADATA + 1), "v6-closure")
    need(closure.get("schema") == "runtime99-source-package-v6-remote-closure-candidate-v1"
         and closure.get("status") == "V6_SOURCE_PACKAGE_AND_SIX_OBJECTS_FULL_GET_VERIFIED_NOT_FULL_QUALIFICATION",
         "V6_PARENT_CLOSURE_STATE")
    v6source = closure.get("source_archive", {})
    need(v6source.get("full_get_sha256_verified") is True and v6source.get("sha256") == V6_ARCHIVE_SHA
         and v6source.get("bytes") == V6_ARCHIVE_BYTES, "V6_PARENT_FULL_GET")
    v6objects = closure.get("objects")
    need(isinstance(v6objects, list) and len(v6objects) == 6
         and all(o.get("status") == "FULL_GET_SHA256_VERIFIED"
                 and o.get("get", {}).get("http_status") == 200
                 and o.get("get", {}).get("body_sha256") == o.get("sha256")
                 and o.get("get", {}).get("body_bytes") == o.get("bytes") for o in v6objects),
         "V6_PARENT_SIX_OBJECT_CLOSURE")

    # Require this exact uploader to be in the archive and in root-reviewed evidence refs.
    uploader_ref, uploader_body = local_ref(root, UPLOADER_REL, MAX_UPLOADER)
    evidence = input_doc.get("additional_evidence_refs")
    need(isinstance(evidence, list), "V8_ADDITIONAL_EVIDENCE_LIST")
    uploader_rows = [r for r in evidence if isinstance(r, dict) and r.get("ref") == uploader_ref
                     and r.get("archive_member") == UPLOADER_ARCHIVE_MEMBER]
    need(len(uploader_rows) == 1, "V8_UPLOADER_EVIDENCE_REF")
    uploader_member = by_member.get(UPLOADER_ARCHIVE_MEMBER)
    need(uploader_member is not None and uploader_member["bytes"] == len(uploader_body)
         and uploader_member["sha256"] == sha(uploader_body), "V8_UPLOADER_ARCHIVE_MEMBER")
    for row in evidence:
        need(isinstance(row, dict) and isinstance(row.get("ref"), dict), "V8_EVIDENCE_ROW")
        embedded = by_member.get(row.get("archive_member"))
        need(embedded is not None and embedded["bytes"] == row["ref"].get("bytes")
             and embedded["sha256"] == row["ref"].get("sha256"), "V8_EVIDENCE_ARCHIVE_JOIN")

    need(count <= MAX_MEMBER_COUNT and raw_total <= MAX_RAW_BYTES and len(archive) <= MAX_ARCHIVE,
         "V8_PACKAGE_BOUNDS")
    return {
        "status": "LOCAL_V8_SOURCE_PACKAGE_AND_ALL_MEMBERS_VERIFIED",
        "campaign_id": manifest["campaign_id"], "schema_version": 8,
        "source_freeze_sha256": manifest.get("successor_source_freeze_ref", {}).get("sha256"),
        "build_manifest_sha256": manifest.get("successor_build_candidate_ref", {}).get("sha256"),
        "input_manifest_ref": input_ref, "archive_ref": archive_ref,
        "manifest_ref": manifest_ref, "audit_ref": audit_ref, "descriptor_ref": descriptor_ref,
        "member_count": count, "raw_bytes": raw_total, "members": actual_members,
        "native_artifact_count": 5, "v6_parent_closure_ref": parent_closure_ref,
        "v6_parent_archive_ref": parent_archive_ref,
        "campaign_admission": False, "deployment_authorized": False,
        "full_qualification_claim": False, "query_invoked": False,
        "lambda_invoked": False, "reserve_access": False,
    }


def now_utc() -> str:
    return datetime.now(timezone.utc).isoformat()


def atomic_json(path: Path, doc: dict) -> None:
    raw = (json.dumps(doc, sort_keys=True, indent=2) + "\n").encode()
    need(len(raw) <= MAX_METADATA, "PROOF_RECORD_CAP")
    tmp = path.with_name(path.name + f".{os.getpid()}.tmp")
    with tmp.open("xb") as f:
        view = memoryview(raw)
        while view:
            n = f.write(view)
            need(n is not None and n > 0, "SHORT_FILE_WRITE")
            view = view[n:]
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)
    dfd = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(dfd)
    finally:
        os.close(dfd)


def record_event(state: dict, stage: str, details: dict | None = None, root: Path = CAP) -> None:
    state["history"].append({"utc": now_utc(), "monotonic_ns": time.monotonic_ns() - state["monotonic_origin_ns"],
                             "stage": stage, "details": details or {}})
    atomic_json(root / PROOF_REL, state)


def stream_body(body, cap: int) -> tuple[bytes, int, str]:
    out, digest = bytearray(), hashlib.sha256()
    while True:
        try:
            chunk = body.read(64 * 1024)
        except Exception as exc:
            raise StreamFailure("REMOTE_BODY_READ_ERROR", len(out), digest.hexdigest(), type(exc).__name__) from None
        if not chunk:
            break
        if len(out) + len(chunk) > cap:
            raise StreamFailure("REMOTE_BODY_CAP", len(out), digest.hexdigest(), "BoundExceeded")
        out.extend(chunk)
        digest.update(chunk)
    return bytes(out), len(out), digest.hexdigest()


def review_plan(root: Path, local: dict, review_sha: str) -> tuple[dict, bytes, list[dict], dict]:
    review_raw = read_local(root, REVIEW_REL, MAX_REVIEW)
    need(sha(review_raw) == review_sha, "ROOT_REVIEW_SHA_ARGUMENT")
    review = json_object(review_raw, "root-review")
    need(review.get("schema") == "runtime99-source-package-v8-s3-preservation-review-v1"
         and review.get("status") == "ROOT_APPROVED_RUNTIME99_V8_SOURCE_PACKAGE_S3_PRESERVATION_ONLY"
         and review.get("campaign_id") == "lambda-granular-v3-capture-r10"
         and review.get("schema_version") == 8, "ROOT_REVIEW_STATE")
    need(review.get("profile") == PROFILE and review.get("region") == REGION
         and review.get("bucket") == BUCKET and review.get("account") == ACCOUNT
         and review.get("principal_arn") == ARN, "ROOT_REVIEW_AWS_TARGET")
    need(review.get("descriptor_ref") == local["descriptor_ref"], "ROOT_REVIEW_DESCRIPTOR_REF")
    uploader_ref, _ = local_ref(root, UPLOADER_REL, MAX_UPLOADER)
    need(review.get("uploader_ref") == uploader_ref, "ROOT_REVIEW_UPLOADER_REF")
    need(review.get("package_input_manifest_ref") == local["input_manifest_ref"], "ROOT_REVIEW_INPUT_REF")
    for flag in FALSE_FLAGS:
        need(review.get(flag) is False, "ROOT_REVIEW_FLAG:" + flag)
    need(review.get("max_objects") == MAX_OBJECTS and review.get("max_script_seconds") == MAX_SCRIPT_SECONDS
         and review.get("max_member_count") == local["member_count"]
         and review.get("max_raw_bytes") == MAX_RAW_BYTES
         and review.get("max_archive_bytes") == MAX_ARCHIVE
         and review.get("max_member_bytes") == MAX_MEMBER_BYTES
         and review.get("max_total_bytes") == MAX_TOTAL_BYTES, "ROOT_REVIEW_USAGE_CAPS")
    cost_ref = review.get("cost_forecast_ref")
    need(isinstance(cost_ref, dict) and set(cost_ref) == {"path", "bytes", "sha256"}, "ROOT_REVIEW_COST_REF")
    cost_raw = read_local(root, cost_ref["path"], MAX_METADATA)
    need(len(cost_raw) == cost_ref["bytes"] and sha(cost_raw) == cost_ref["sha256"], "ROOT_REVIEW_COST_REF_BYTES")
    cost = json_object(cost_raw, "cost-forecast")
    need(cost.get("schema") == "runtime99-source-package-v8-preservation-cost-forecast-v1"
         and cost.get("status") == "BOUNDED_SIX_OBJECT_PRESERVATION_COST_FORECAST"
         and cost.get("currency") == "USD" and cost.get("max_archive_bytes") == MAX_ARCHIVE
         and cost.get("max_total_object_bytes") == MAX_TOTAL_BYTES
         and cost.get("object_count") == MAX_OBJECTS
         and isinstance(cost.get("max_estimated_cost_usd"), (int, float))
         and cost.get("max_estimated_cost_usd") >= cost.get("estimated_cost_usd", -1) >= 0
         and review.get("cost_forecast_ref") == cost_ref, "ROOT_REVIEW_COST_BOUND")
    key_prefix = f"{KEY_ROOT}/{local['archive_ref']['sha256']}/"
    need(review.get("key_prefix") == key_prefix, "ROOT_REVIEW_KEY_PREFIX")
    uuid_part = review.get("key_suffix_uuid")
    try:
        need(isinstance(uuid_part, str) and str(uuid.UUID(uuid_part)) == uuid_part, "ROOT_REVIEW_UUID")
    except (ValueError, AttributeError):
        raise PreserveError("ROOT_REVIEW_UUID") from None
    object_specs = [
        (ARCHIVE_REL, ARCHIVE_NAME, MAX_ARCHIVE),
        (MANIFEST_REL, Path(MANIFEST_REL).name, MAX_METADATA),
        (AUDIT_REL, Path(AUDIT_REL).name, MAX_METADATA),
        (DESCRIPTOR_REL, Path(DESCRIPTOR_REL).name, MAX_METADATA),
        (REVIEW_REL, Path(REVIEW_REL).name, MAX_REVIEW),
        (UPLOADER_REL, Path(UPLOADER_REL).name, MAX_UPLOADER),
    ]
    rows, total = [], 0
    for path, object_name, cap in object_specs:
        body = review_raw if path == REVIEW_REL else read_local(root, path, cap)
        total += len(body)
        need(total <= MAX_TOTAL_BYTES, "OBJECT_TOTAL_CAP")
        rows.append({"path": path, "object_name": object_name, "bytes": len(body), "sha256": sha(body),
                     "key": key_prefix + uuid_part + "/" + object_name, "expected_bucket_owner": ACCOUNT})
    need(len(rows) == MAX_OBJECTS and review.get("approved_object_refs") == [
        {k: r[k] for k in ("path", "object_name", "bytes", "sha256")} for r in rows if r["path"] != REVIEW_REL
    ], "ROOT_REVIEW_APPROVED_OBJECTS")
    need(review.get("max_total_bytes") >= total, "ROOT_REVIEW_ACTUAL_TOTAL")
    return review, review_raw, rows, cost


def response_meta(response: dict) -> dict:
    meta = response.get("ResponseMetadata", {})
    return {"http_status": meta.get("HTTPStatusCode"), "request_id": meta.get("RequestId"), "host_id": meta.get("HostId")}


def client_error_meta(exc) -> dict:
    response = getattr(exc, "response", {})
    err = response.get("Error", {}) if isinstance(response, dict) else {}
    meta = response.get("ResponseMetadata", {}) if isinstance(response, dict) else {}
    return {"http_status": meta.get("HTTPStatusCode"), "request_id": meta.get("RequestId"), "error_code": err.get("Code")}


def verify_object_get(response: dict, row: dict, cap: int) -> dict:
    meta = {**response_meta(response), "etag": response.get("ETag"), "version_id": response.get("VersionId"),
            "content_length": response.get("ContentLength"), "checksum_sha256": response.get("ChecksumSHA256")}
    need(meta["http_status"] == 200 and meta["content_length"] == row["bytes"], "REMOTE_GET_HTTP_OR_LENGTH")
    body_stream = response.get("Body")
    need(body_stream is not None, "REMOTE_GET_BODY_MISSING")
    try:
        body, length, digest = stream_body(body_stream, cap)
    finally:
        try:
            body_stream.close()
        except Exception:
            pass
    need(length == row["bytes"] and digest == row["sha256"], "REMOTE_OBJECT_BODY_MISMATCH")
    return {**meta, "body_bytes": length, "body_sha256": digest}


def make_state(review_sha: str, local: dict, review_ref: dict, uploader_ref: dict,
               review: dict, rows: list[dict], cost: dict) -> dict:
    return {"schema": "runtime99-source-package-v8-s3-preservation-progress-v1", "status": "STARTED",
            "started_utc": now_utc(), "monotonic_origin_ns": time.monotonic_ns(), "profile": PROFILE,
            "region": REGION, "bucket": BUCKET, "expected_account": ACCOUNT, "expected_principal_arn": ARN,
            "campaign_id": "lambda-granular-v3-capture-r10", "schema_version": 8,
            "max_script_seconds": MAX_SCRIPT_SECONDS, "root_review_sha256": review_sha,
            "root_review_ref": review_ref, "uploader_ref": uploader_ref,
            "descriptor_ref": local["descriptor_ref"], "manifest_ref": local["manifest_ref"],
            "local_audit_ref": local["audit_ref"], "input_manifest_ref": local["input_manifest_ref"],
            "archive_ref": local["archive_ref"], "member_count": local["member_count"],
            "raw_bytes": local["raw_bytes"], "native_artifact_count": 5,
            "cost_forecast_ref": review["cost_forecast_ref"], "cost_bound_usd": cost["max_estimated_cost_usd"],
            "object_plan": rows, "objects": [],
            "request_counts": {"conditional_put_attempts": 0, "complete_get_attempts": 0, "object_count": len(rows)},
            "campaign_admission": False, "deployment_authorized": False, "dispatch_authorized": False,
            "scientific_qualification_reuse": False, "full_qualification_claim": False,
            "query_invoked": False, "lambda_invoked": False, "reserve_access": False,
            "native_recompiled_by_archiver": False, "history": []}


def execute(review_sha: str, root: Path = CAP) -> dict:
    global NETWORK_API_ATTEMPTED
    NETWORK_API_ATTEMPTED = False
    local = verify_local_package(root)
    review, review_raw, rows, cost = review_plan(root, local, review_sha)
    proof_path = root / PROOF_REL
    need(not proof_path.exists() and not proof_path.is_symlink(), "EXISTING_PROOF_RECONCILE_MANUALLY")
    review_ref = {"path": REVIEW_REL, "bytes": len(review_raw), "sha256": sha(review_raw)}
    uploader_ref, _ = local_ref(root, UPLOADER_REL, MAX_UPLOADER)
    state = make_state(review_sha, local, review_ref, uploader_ref, review, rows, cost)
    record_event(state, "STARTED", {"object_count": MAX_OBJECTS, "archive_ref": local["archive_ref"],
                                    "member_count": local["member_count"], "raw_bytes": local["raw_bytes"]}, root)

    try:
        import boto3
        import botocore
        from botocore.config import Config
        from botocore.exceptions import ClientError
    except Exception as exc:
        state["status"] = "FAILED"
        record_event(state, "SDK_IMPORT_FAILED", {"error_class": type(exc).__name__}, root)
        raise PreserveError("SDK_IMPORT_FAILED", type(exc).__name__) from None
    if boto3.__version__ != "1.43.103" or botocore.__version__ != "1.43.103":
        state["status"] = "FAILED"
        record_event(state, "SDK_VERSION_REFUSED", {"boto3": boto3.__version__, "botocore": botocore.__version__}, root)
        raise PreserveError("PINNED_BOTO_SDK_VERSION")
    try:
        session = boto3.Session(profile_name=PROFILE, region_name=REGION)
    except Exception as exc:
        state["status"] = "FAILED"
        record_event(state, "AWS_SESSION_INIT_FAILED", {"error_class": type(exc).__name__}, root)
        raise PreserveError("AWS_SESSION_INIT_FAILED", type(exc).__name__) from None
    config = Config(connect_timeout=5, read_timeout=60, retries={"total_max_attempts": 1, "mode": "standard"},
                    s3={"addressing_style": "path"})
    record_event(state, "CALLER_LOOKUP_STARTED", {"expected_account": ACCOUNT, "expected_arn": ARN}, root)
    NETWORK_API_ATTEMPTED = True
    try:
        sts = session.client("sts", region_name=REGION, config=Config(connect_timeout=5, read_timeout=20,
            retries={"total_max_attempts": 1, "mode": "standard"}))
        who = sts.get_caller_identity()
    except ClientError as exc:
        state["status"] = "FAILED"
        record_event(state, "CALLER_LOOKUP_FAILED", client_error_meta(exc), root)
        raise PreserveError("CALLER_LOOKUP_FAILED", type(exc).__name__) from None
    except Exception as exc:
        state["status"] = "FAILED"
        record_event(state, "CALLER_LOOKUP_OUTCOME_UNKNOWN", {"error_class": type(exc).__name__}, root)
        raise PreserveError("CALLER_LOOKUP_OUTCOME_UNKNOWN", type(exc).__name__) from None
    state["caller"] = {"account": who.get("Account"), "arn": who.get("Arn"), "user_id": who.get("UserId"), **response_meta(who)}
    record_event(state, "CALLER_IDENTITY_OBSERVED", state["caller"], root)
    if who.get("Account") != ACCOUNT or who.get("Arn") != ARN:
        state["status"] = "FAILED"
        record_event(state, "CALLER_IDENTITY_REFUSED", {"account": who.get("Account"), "arn": who.get("Arn")}, root)
        raise PreserveError("WRONG_AWS_CALLER")
    record_event(state, "CALLER_VERIFIED", {"account": ACCOUNT, "arn": ARN}, root)
    s3 = session.client("s3", region_name=REGION, config=config)

    for row in rows:
        obj = {k: row[k] for k in ("path", "object_name", "key", "bytes", "sha256")}
        obj.update({"head_attempts": 0, "conditional_put_attempts": 0, "complete_get_attempts": 0,
                    "head": None, "put": None, "get": None, "status": "PENDING"})
        state["objects"].append(obj)
        common = {"Bucket": BUCKET, "Key": row["key"], "ExpectedBucketOwner": ACCOUNT}
        obj["head_attempts"] = 1
        record_event(state, "HEAD_STARTED", {"object_name": row["object_name"], "attempt": 1}, root)
        try:
            head = s3.head_object(**common, ChecksumMode="ENABLED")
            obj["head"] = {**response_meta(head), "content_length": head.get("ContentLength"),
                           "etag": head.get("ETag"), "version_id": head.get("VersionId"),
                           "checksum_sha256": head.get("ChecksumSHA256")}
            need(obj["head"]["content_length"] == row["bytes"], "EXISTING_REMOTE_LENGTH_MISMATCH")
            obj["status"] = "HEAD_FOUND"
            record_event(state, "HEAD_FOUND", {"object_name": row["object_name"], **obj["head"]}, root)
        except ClientError as exc:
            em = client_error_meta(exc)
            if em.get("http_status") != 404 and em.get("error_code") not in ("404", "NoSuchKey", "NotFound"):
                obj["head"] = em
                obj["status"] = "HEAD_FAILED"
                state["status"] = "FAILED"
                record_event(state, "HEAD_FAILED", {"object_name": row["object_name"], **em}, root)
                raise PreserveError("HEAD_FAILED", type(exc).__name__) from None
            obj["head"] = {**em, "not_found": True}
            obj["status"] = "HEAD_NOT_FOUND"
            record_event(state, "HEAD_NOT_FOUND", {"object_name": row["object_name"], **em}, root)
            obj["conditional_put_attempts"] = 1
            state["request_counts"]["conditional_put_attempts"] += 1
            record_event(state, "CONDITIONAL_PUT_STARTED", {"object_name": row["object_name"], "attempt": 1}, root)
            body_path = root / row["path"]
            try:
                with body_path.open("rb") as body:
                    put = s3.put_object(**common, Body=body, ContentLength=row["bytes"], IfNoneMatch="*",
                        ChecksumSHA256=base64.b64encode(bytes.fromhex(row["sha256"])).decode("ascii"),
                        Metadata={"sha256": row["sha256"], "schema-version": "8"})
                obj["put"] = {**response_meta(put), "etag": put.get("ETag"), "version_id": put.get("VersionId"),
                               "checksum_sha256": put.get("ChecksumSHA256")}
                obj["status"] = "PUT_ACKNOWLEDGED"
                record_event(state, "CONDITIONAL_PUT_ACKNOWLEDGED", {"object_name": row["object_name"], **obj["put"]}, root)
            except ClientError as put_exc:
                pem = client_error_meta(put_exc)
                obj["put"] = {**pem, "attempted": True, "failed": True}
                obj["status"] = "PUT_FAILED"
                record_event(state, "CONDITIONAL_PUT_FAILED", {"object_name": row["object_name"], **pem}, root)
                if pem.get("http_status") != 412 and pem.get("error_code") not in ("412", "PreconditionFailed"):
                    state["status"] = "FAILED"
                    raise PreserveError("CONDITIONAL_PUT_FAILED", type(put_exc).__name__) from None
                # Read-only reconciliation after conditional-write conflict; never repeat PUT.
                obj["head_attempts"] += 1
                record_event(state, "HEAD_RECONCILE_STARTED", {"object_name": row["object_name"], "attempt": 2}, root)
                try:
                    head = s3.head_object(**common, ChecksumMode="ENABLED")
                    obj["head"] = {**response_meta(head), "content_length": head.get("ContentLength"),
                                   "etag": head.get("ETag"), "version_id": head.get("VersionId"),
                                   "checksum_sha256": head.get("ChecksumSHA256"), "reconciled_after_412": True}
                    need(obj["head"]["content_length"] == row["bytes"], "CONFLICT_OBJECT_LENGTH_MISMATCH")
                    record_event(state, "HEAD_RECONCILED_AFTER_412", {"object_name": row["object_name"], **obj["head"]}, root)
                except ClientError as head_exc:
                    obj["head_reconcile_error"] = client_error_meta(head_exc)
                    state["status"] = "FAILED"
                    record_event(state, "HEAD_RECONCILE_FAILED", {"object_name": row["object_name"], **obj["head_reconcile_error"]}, root)
                    raise PreserveError("PRECONDITION_RECONCILIATION_FAILED", type(head_exc).__name__) from None
            except Exception as put_exc:
                obj["put"] = {"attempted": True, "outcome_unknown": True,
                               "error_class": type(put_exc).__name__}
                obj["status"] = "PUT_OUTCOME_UNKNOWN"
                state["status"] = "FAILED"
                record_event(state, "CONDITIONAL_PUT_OUTCOME_UNKNOWN", {"object_name": row["object_name"],
                    "error_class": type(put_exc).__name__}, root)
                raise PreserveError("CONDITIONAL_PUT_OUTCOME_UNKNOWN", type(put_exc).__name__) from None
        except Exception as exc:
            obj["head"] = {"outcome_unknown": True, "error_class": type(exc).__name__,
                            "error_code": exc.code if isinstance(exc, PreserveError) else None}
            obj["status"] = "HEAD_OUTCOME_UNKNOWN"
            state["status"] = "FAILED"
            record_event(state, "HEAD_OUTCOME_UNKNOWN", {"object_name": row["object_name"],
                "error_class": type(exc).__name__,
                "error_code": exc.code if isinstance(exc, PreserveError) else None}, root)
            raise PreserveError("HEAD_OUTCOME_UNKNOWN", type(exc).__name__) from None

        get_args = dict(common)
        get_version = (obj.get("put") or {}).get("version_id") or (obj.get("head") or {}).get("version_id")
        etag = (obj.get("put") or {}).get("etag") or (obj.get("head") or {}).get("etag")
        if get_version is not None:
            get_args["VersionId"] = get_version
        if etag:
            get_args["IfMatch"] = etag
        obj["complete_get_attempts"] = 1
        state["request_counts"]["complete_get_attempts"] += 1
        record_event(state, "COMPLETE_GET_STARTED", {"object_name": row["object_name"], "attempt": 1}, root)
        try:
            response = s3.get_object(**get_args)
            obj["get"] = verify_object_get(response, row, MAX_ARCHIVE if row["path"] == ARCHIVE_REL else MAX_REVIEW if row["path"] == REVIEW_REL else MAX_UPLOADER if row["path"] == UPLOADER_REL else MAX_METADATA)
            need(etag is None or obj["get"].get("etag") == etag, "GET_ETAG_MISMATCH")
            need(get_version is None or obj["get"].get("version_id") == get_version, "GET_VERSION_MISMATCH")
            if row["path"] == ARCHIVE_REL:
                archive_ref, archive_body = local_ref(root, ARCHIVE_REL, MAX_ARCHIVE)
                need(archive_ref["bytes"] == row["bytes"] and archive_ref["sha256"] == row["sha256"]
                     and len(archive_body) == row["bytes"] and obj["get"]["body_sha256"] == row["sha256"],
                     "ARCHIVE_REMOTE_LOCAL_JOIN")
                obj["archive_member_audit"] = {"status": "ALL_V8_MEMBERS_VERIFIED", "member_count": local["member_count"], "raw_bytes": local["raw_bytes"]}
            obj["status"] = "FULL_GET_SHA256_VERIFIED"
            record_event(state, "COMPLETE_GET_VERIFIED", {"object_name": row["object_name"],
                "body_bytes": obj["get"]["body_bytes"], "body_sha256": obj["get"]["body_sha256"],
                "etag": obj["get"].get("etag"), "version_id": obj["get"].get("version_id")}, root)
        except ClientError as get_exc:
            em = client_error_meta(get_exc)
            obj["get"] = {"failed": True, **em}
            obj["status"] = "GET_FAILED"
            state["status"] = "FAILED"
            record_event(state, "COMPLETE_GET_FAILED", {"object_name": row["object_name"], **em}, root)
            raise PreserveError("COMPLETE_GET_FAILED", type(get_exc).__name__) from None
        except StreamFailure as exc:
            obj["get"] = {"failed": True, "partial_body_bytes": exc.partial_bytes,
                           "partial_body_sha256": exc.partial_sha256, "error_class": exc.error_class,
                           "error_code": exc.code}
            obj["status"] = "GET_BODY_VERIFICATION_FAILED"
            state["status"] = "FAILED"
            record_event(state, "COMPLETE_GET_BODY_FAILED", {"object_name": row["object_name"],
                "partial_body_bytes": exc.partial_bytes, "partial_body_sha256": exc.partial_sha256,
                "error_code": exc.code}, root)
            raise
        except PreserveError as exc:
            obj["get"] = {"failed": True, "error_code": exc.code}
            obj["status"] = "GET_BODY_VERIFICATION_FAILED"
            state["status"] = "FAILED"
            record_event(state, "COMPLETE_GET_BODY_FAILED", {"object_name": row["object_name"], "error_code": exc.code}, root)
            raise
        except Exception as exc:
            obj["get"] = {"failed": True, "error_class": type(exc).__name__}
            obj["status"] = "GET_BODY_FAILED"
            state["status"] = "FAILED"
            record_event(state, "COMPLETE_GET_BODY_FAILED", {"object_name": row["object_name"], "error_class": type(exc).__name__}, root)
            raise PreserveError("COMPLETE_GET_BODY_FAILED", type(exc).__name__) from None

    need(len(state["objects"]) == MAX_OBJECTS and all(o.get("status") == "FULL_GET_SHA256_VERIFIED" for o in state["objects"]), "OBJECT_COMPLETION_SET")
    need(state["request_counts"]["conditional_put_attempts"] <= MAX_OBJECTS
         and state["request_counts"]["complete_get_attempts"] == MAX_OBJECTS, "REQUEST_COUNT_BOUND")
    state["status"] = "FULL_REMOTE_V8_SOURCE_PACKAGE_AND_SIX_OBJECTS_VERIFIED_NOT_QUALIFICATION"
    state["completed_utc"] = now_utc()
    record_event(state, "COMPLETE", {"object_count": MAX_OBJECTS, "member_count": local["member_count"], "raw_bytes": local["raw_bytes"]}, root)
    return state


def main() -> int:
    global NETWORK_API_ATTEMPTED
    NETWORK_API_ATTEMPTED = False
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--root-review-sha256")
    args = parser.parse_args()
    try:
        if not args.execute:
            local = verify_local_package()
            print(json.dumps({k: local[k] for k in ("status", "archive_ref", "manifest_ref", "audit_ref",
                "descriptor_ref", "member_count", "raw_bytes", "native_artifact_count",
                "source_freeze_sha256", "build_manifest_sha256")}, sort_keys=True))
            return 0
        need(isinstance(args.root_review_sha256, str) and len(args.root_review_sha256) == 64,
             "ROOT_REVIEW_SHA_REQUIRED")
        need(hasattr(signal, "SIGALRM") and os.name != "nt", "ALARM_UNAVAILABLE")
        def timeout_handler(_signum, _frame):
            raise PreserveError("TIME_LIMIT")
        signal.signal(signal.SIGALRM, timeout_handler)
        signal.alarm(MAX_SCRIPT_SECONDS)
        try:
            state = execute(args.root_review_sha256)
            print(json.dumps({"status": state["status"], "object_count": len(state["objects"]),
                "conditional_put_attempts": state["request_counts"]["conditional_put_attempts"],
                "complete_get_attempts": state["request_counts"]["complete_get_attempts"],
                "archive_sha256": state["archive_ref"]["sha256"], "member_count": state["member_count"],
                "proof_path": PROOF_REL}, sort_keys=True))
            return 0
        finally:
            signal.alarm(0)
    except Exception as exc:
        print(json.dumps({"status": "FAILED_OR_REFUSED", "error_code": getattr(exc, "code", "PRESERVATION_FAILED"),
                          "error_class": type(exc).__name__, "network_used": NETWORK_API_ATTEMPTED,
                          "proof_path": PROOF_REL if (CAP / PROOF_REL).exists() else None}, sort_keys=True))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
