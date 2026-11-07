"""Bounded preservation candidate for the runtime99 v5 source-delta package.

Default behavior is local verification only. Cloud execution requires both
--execute and the exact root review SHA. The six S3 objects are the reviewed
source archive, its manifest/audit/descriptor, the review sidecar, and this
uploader source. No Lambda, deployment, reserve access, or qualification claim.

Root review contract: descriptor_ref and uploader_ref each contain path/bytes/
sha256; approved_object_refs contains the five planned rows other than the
review itself, each path/bytes/sha256; bucket/profile/region/principal_arn,
key_prefix and policy flags match the pinned values below. The CLI SHA binds
the review bytes without creating a self-reference in the review document.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import io
import json
import os
import signal
import stat
import tarfile
import time
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
TOOLS_REL = "Q/runtime99-source-delta-v1/package-v5-preservation-candidate"
PACKAGE_REL = "Q/runtime99-source-delta-v1/package-v5-candidate"
DESCRIPTOR_REL = PACKAGE_REL + "/descriptor-v5-candidate.json"
MANIFEST_REL = PACKAGE_REL + "/manifest-v5-candidate.json"
AUDIT_REL = PACKAGE_REL + "/local-audit-v5-candidate.json"
REVIEW_REL = TOOLS_REL + "/root-s3-preservation-review-v5.json"
PROOF_REL = TOOLS_REL + "/s3-preservation-proof-v5-candidate.json"
ARCHIVE_NAME = "runtime99-source-delta-v5-candidate.tar.gz"
ACCOUNT = "356764711652"
ARN = "arn:aws:iam::356764711652:user/harsh"
PROFILE = "edinburgh-shyam"
REGION = "us-west-1"
BUCKET = "harsh-lambda-full-v1-356764711652"
KEY_ROOT = "campaigns/lambda-granular-v3-capture-r10/qualification/runtime99-source-delta-v1/v5"
MAX_ARCHIVE = 32 * 1024 * 1024
MAX_METADATA = 2 * 1024 * 1024
MAX_REVIEW = 512 * 1024
MAX_UPLOADER = 2 * 1024 * 1024
MAX_OBJECTS = 6
MAX_TOTAL_BYTES = 40 * 1024 * 1024
MAX_ARCHIVE_RAW_BYTES = 96 * 1024 * 1024
MAX_MEMBER_COUNT = 256
MAX_MEMBER_SIZE = 32 * 1024 * 1024
MAX_SCRIPT_SECONDS = 300
V5_BUILDER_REL = "Q/runtime99-source-delta-v1/prepare_runtime99_source_delta_v7_candidate.py"
V5_BUILDER_BYTES = 31424
V5_BUILDER_SHA = "5ed108c240a4e3474a55b1c2fd5a0dcb0bbc6cc06b8a3316baa8693c69ac8bde"
PROOF_CREATED_THIS_RUN = False

import importlib.util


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


def digest_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def package_v5_relative(value: object) -> str:
    need(isinstance(value, str) and value and "\\" not in value and ":" not in value,
         "PACKAGE_PATH_TYPE")
    path = Path(value)
    need(not path.is_absolute() and path.as_posix() == value
         and all(part not in ("", ".", "..") for part in path.parts), "PACKAGE_PATH_INVALID")
    need(not ({part.casefold() for part in path.parts}
              & {"reserve", "sealed", "sealed-reserve", "confirmation", "sealed-confirmation"}),
         "PACKAGE_RESERVED_PATH")
    return value


def package_v5_import_builder():
    builder_raw = read_local(V5_BUILDER_REL, MAX_UPLOADER)
    need(len(builder_raw) == V5_BUILDER_BYTES and digest_bytes(builder_raw) == V5_BUILDER_SHA,
         "V5_BUILDER_PIN")
    path = ROOT / V5_BUILDER_REL
    spec = importlib.util.spec_from_file_location("runtime99_source_delta_v5_builder", path)
    need(spec is not None and spec.loader is not None, "V5_BUILDER_IMPORT")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def package_v5_expected_sidecars(validated: dict) -> tuple[dict, dict, dict]:
    archive = validated["archive"]
    archive_ref = {"path": ARCHIVE_NAME, "bytes": len(archive), "sha256": digest_bytes(archive)}
    audit = {"schema": "runtime99-source-delta-v5-local-audit-v1",
             "status": "ALL_ARCHIVE_MEMBERS_HASHED_AND_MODE_VERIFIED",
             "archive": archive_ref, "member_count": len(validated["audit_members"]),
             "raw_bytes": validated["raw_total"], "members": validated["audit_members"]}
    audit_raw = (json.dumps(audit, sort_keys=True, indent=2) + "\n").encode()
    manifest = {"schema": "runtime99-source-delta-v5-manifest-v1",
                "status": "LOCAL_ONLY_UNPUBLISHED_CANDIDATE_NOT_ADMISSION",
                "campaign_id": "lambda-granular-v3-capture-r10", "schema_version": 5,
                "control": validated["control"], "inventory": validated["inventory"],
                "input_manifest_ref": validated["input_manifest_ref"], "archive": archive_ref,
                "local_audit_sha256": digest_bytes(audit_raw),
                "member_count": len(validated["audit_members"]),
                "raw_bytes": validated["raw_total"], "campaign_admission": False,
                "deployment_authorized": False, "full_qualification_claim": False}
    manifest_raw = (json.dumps(manifest, sort_keys=True, indent=2) + "\n").encode()
    descriptor = {"schema": "runtime99-source-delta-v5-descriptor-v1",
                  "status": "LOCAL_ONLY_UNPUBLISHED_CANDIDATE_NOT_ADMISSION",
                  "campaign_id": manifest["campaign_id"], "schema_version": 5,
                  "archive": archive_ref,
                  "manifest": {"path": "manifest-v5-candidate.json", "bytes": len(manifest_raw),
                               "sha256": digest_bytes(manifest_raw)},
                  "local_audit": {"path": "local-audit-v5-candidate.json", "bytes": len(audit_raw),
                                  "sha256": digest_bytes(audit_raw)},
                  "campaign_admission": False, "deployment_authorized": False,
                  "full_qualification_claim": False}
    return manifest, audit, descriptor


def package_v5_audit_archive(archive: bytes, audit: dict) -> tuple[list[dict], int]:
    need(len(archive) <= MAX_ARCHIVE, "V5_ARCHIVE_COMPRESSED_CAP")
    rows = audit.get("members")
    count = audit.get("member_count")
    need(isinstance(rows, list) and type(count) is int and count == len(rows)
         and 0 < count <= MAX_MEMBER_COUNT, "V5_MEMBER_AUDIT_SHAPE")
    expected = {}
    for row in rows:
        name = package_v5_relative(row.get("archive_member"))
        need(name not in expected and type(row.get("bytes")) is int
             and 0 <= row["bytes"] <= MAX_MEMBER_SIZE and type(row.get("mode")) is int
             and 0 <= row["mode"] <= 0o777 and isinstance(row.get("sha256"), str)
             and len(row["sha256"]) == 64, "V5_MEMBER_AUDIT_ROW")
        expected[name] = row
    actual, seen, raw_total = [], set(), 0
    with tarfile.open(fileobj=io.BytesIO(archive), mode="r:gz") as tf:
        infos = tf.getmembers()
        need(len(infos) == count, "V5_TAR_MEMBER_COUNT")
        for info in infos:
            name = package_v5_relative(info.name)
            need(name not in seen and info.isfile() and not info.issym()
                 and not info.islnk() and not info.isdev(), "V5_TAR_MEMBER_TYPE_OR_DUP")
            seen.add(name)
            row = expected.get(name)
            need(row is not None and info.size == row["bytes"] and info.mode == row["mode"],
                 "V5_TAR_MEMBER_METADATA")
            stream = tf.extractfile(info)
            need(stream is not None, "V5_TAR_MEMBER_STREAM")
            digest, read = hashlib.sha256(), 0
            while True:
                chunk = stream.read(64 * 1024)
                if not chunk:
                    break
                read += len(chunk)
                raw_total += len(chunk)
                need(read <= row["bytes"] and raw_total <= MAX_ARCHIVE_RAW_BYTES,
                     "V5_TAR_EXPANSION_CAP")
                digest.update(chunk)
            need(read == row["bytes"] and digest.hexdigest() == row["sha256"],
                 "V5_TAR_MEMBER_BODY")
            actual.append({"archive_member": name, "bytes": read, "mode": info.mode,
                           "sha256": digest.hexdigest(), "verified": True})
    need(seen == set(expected), "V5_TAR_MEMBER_SET")
    actual.sort(key=lambda row: row["archive_member"])
    return actual, raw_total


def package_v5_verify_local() -> dict:
    manifest_rel = PACKAGE_REL + "/manifest-v5-candidate.json"
    audit_rel = PACKAGE_REL + "/local-audit-v5-candidate.json"
    descriptor_rel = PACKAGE_REL + "/descriptor-v5-candidate.json"
    archive_rel = PACKAGE_REL + "/" + ARCHIVE_NAME
    manifest_raw = read_local(manifest_rel, MAX_METADATA)
    audit_raw = read_local(audit_rel, MAX_METADATA)
    descriptor_raw = read_local(descriptor_rel, MAX_METADATA)
    manifest, audit, descriptor = json.loads(manifest_raw), json.loads(audit_raw), json.loads(descriptor_raw)
    need(manifest.get("schema") == "runtime99-source-delta-v5-manifest-v1"
         and manifest.get("status") == "LOCAL_ONLY_UNPUBLISHED_CANDIDATE_NOT_ADMISSION"
         and manifest.get("schema_version") == 5 and manifest.get("campaign_id") == "lambda-granular-v3-capture-r10",
         "V5_MANIFEST_STATE")
    need(descriptor.get("schema") == "runtime99-source-delta-v5-descriptor-v1"
         and descriptor.get("status") == "LOCAL_ONLY_UNPUBLISHED_CANDIDATE_NOT_ADMISSION"
         and descriptor.get("schema_version") == 5 and descriptor.get("campaign_id") == manifest["campaign_id"],
         "V5_DESCRIPTOR_STATE")
    for doc_name, doc in (("manifest", manifest), ("descriptor", descriptor)):
        for flag in ("campaign_admission", "deployment_authorized", "full_qualification_claim"):
            need(doc.get(flag) is False, "V5_FLAG:" + doc_name + ":" + flag)
    input_ref = manifest.get("input_manifest_ref")
    need(isinstance(input_ref, dict) and set(input_ref) == {"path", "bytes", "sha256"}
         and input_ref.get("path", "").startswith("Q/runtime99-source-delta-v1/package-v5-inputs/"),
         "V5_INPUT_REF")
    input_body = read_local(input_ref["path"], MAX_METADATA)
    need(type(input_ref["bytes"]) is int and len(input_body) == input_ref["bytes"]
         and digest_bytes(input_body) == input_ref["sha256"], "V5_INPUT_BODY_BINDING")
    validated = package_v5_import_builder().validate(input_ref["path"], input_ref["sha256"])
    embedded = [row for row in validated["members"]
                if row.get("archive_member") == "controls/package-input-manifest.json"]
    need(len(embedded) == 1 and embedded[0].get("source_path") == input_ref["path"]
         and embedded[0].get("body") == input_body and embedded[0].get("bytes") == len(input_body)
         and embedded[0].get("sha256") == digest_bytes(input_body), "V5_INPUT_ARCHIVE_MEMBER")
    expected_manifest, expected_audit, expected_descriptor = package_v5_expected_sidecars(validated)
    need(manifest_raw == (json.dumps(expected_manifest, sort_keys=True, indent=2) + "\n").encode()
         and audit_raw == (json.dumps(expected_audit, sort_keys=True, indent=2) + "\n").encode()
         and descriptor_raw == (json.dumps(expected_descriptor, sort_keys=True, indent=2) + "\n").encode(),
         "V5_METADATA_REBUILD_MISMATCH")
    archive = read_local(archive_rel, MAX_ARCHIVE)
    need(archive == validated["archive"], "V5_ARCHIVE_REBUILD_MISMATCH")
    members, raw_total = package_v5_audit_archive(archive, audit)
    need(raw_total == manifest.get("raw_bytes") == audit.get("raw_bytes")
         and len(members) == manifest.get("member_count") == audit.get("member_count"),
         "V5_MEMBER_TOTAL_JOIN")
    return {"status": "LOCAL_V5_SOURCE_PACKAGE_AND_ALL_MEMBERS_VERIFIED",
            "campaign_id": manifest["campaign_id"], "schema_version": 5,
            "source_freeze_sha256": validated["inventory"]["source_freeze_ref"]["sha256"],
            "build_manifest_sha256": validated["input_manifest"]["canonical_build_ref"]["sha256"],
            "input_manifest_ref": validated["input_manifest_ref"],
            "archive_ref": {"path": archive_rel, "bytes": len(archive), "sha256": digest_bytes(archive)},
            "manifest_ref": file_ref(MANIFEST_REL, MAX_METADATA),
            "audit_ref": file_ref(AUDIT_REL, MAX_METADATA),
            "descriptor_ref": file_ref(DESCRIPTOR_REL, MAX_METADATA),
            "member_count": len(members), "raw_bytes": raw_total, "members": members,
            "proof_coverage": validated["inventory"],
            "campaign_admission": False, "deployment_authorized": False,
            "full_qualification_claim": False, "lambda_invoked": False, "reserve_access": False}


def safe_relative(name: str) -> Path:
    rel = Path(name)
    need(isinstance(name, str) and name and not rel.is_absolute() and ".." not in rel.parts and "\\" not in name and ":" not in name, "UNSAFE_LOCAL_PATH")
    need(all(part not in ("", ".", "..") for part in name.split("/")), "UNSAFE_LOCAL_PATH_PART")
    return rel


def read_local(rel: str, cap: int) -> bytes:
    p = safe_relative(rel)
    at = ROOT
    for i, part in enumerate(p.parts):
        at = at / part
        st = at.lstat()
        need(not stat.S_ISLNK(st.st_mode) and (i == len(p.parts) - 1 or stat.S_ISDIR(st.st_mode)), "SYMLINK_OR_PATH_TYPE")
    need(stat.S_ISREG(st.st_mode) and st.st_size <= cap, "LOCAL_FILE_CAP_OR_TYPE")
    raw = at.read_bytes()
    need(len(raw) == st.st_size, "LOCAL_SHORT_READ")
    return raw


def file_ref(rel: str, cap: int) -> dict:
    raw = read_local(rel, cap)
    return {"path": rel, "bytes": len(raw), "sha256": digest_bytes(raw)}


def safe_tar_name(name: str) -> None:
    need(isinstance(name, str) and name and "\\" not in name and ":" not in name and not name.startswith("/"), "UNSAFE_TAR_MEMBER_NAME")
    need(all(part not in ("", ".", "..") for part in name.split("/")), "UNSAFE_TAR_MEMBER_COMPONENT")


def archive_member_audit(archive_raw: bytes, audit: dict) -> list[dict]:
    need(len(archive_raw) <= MAX_ARCHIVE, "SOURCE_ARCHIVE_COMPRESSED_CAP")
    rows, total = package_v5_audit_archive(archive_raw, audit)
    need(total == audit.get("raw_bytes"), "SOURCE_ARCHIVE_RAW_TOTAL")
    return rows


# V4 validation for the 80-member outer packet and embedded V18 base archive.
def extract_members(archive_raw: bytes) -> dict[str, dict]:
    indexed, total = {}, 0
    with tarfile.open(fileobj=io.BytesIO(archive_raw), mode="r:gz") as tf:
        infos = tf.getmembers()
        need(len(infos) <= MAX_MEMBER_COUNT, "TAR_MEMBER_COUNT_CAP")
        names = []
        for info in infos:
            safe_tar_name(info.name)
            need(info.isfile() and not info.issym() and not info.islnk() and not info.isdev() and info.size <= MAX_MEMBER_SIZE, "TAR_MEMBER_TYPE_OR_CAP")
            stream = tf.extractfile(info)
            need(stream is not None, "TAR_MEMBER_STREAM")
            body = stream.read(info.size + 1)
            need(len(body) == info.size, "TAR_MEMBER_SHORT_READ")
            names.append(info.name)
            total += len(body)
            need(total <= MAX_TOTAL_BYTES * 3, "TAR_EXPANDED_TOTAL_CAP")
            indexed[info.name] = {"body": body, "bytes": len(body), "sha256": digest_bytes(body), "mode": info.mode}
        need(len(names) == len(set(names)), "DUPLICATE_TAR_NAME")
    return indexed


def verify_v18_embedded_base(outer: dict) -> dict:
    base = outer.get("proofs/v18-base-source-delta-v3.tar.gz")
    audit_row = outer.get("proofs/v18-base/local-audit-v3.json")
    closure_row = outer.get("proofs/v18-composite-remote-closure.json")
    need(base is not None and base["bytes"] == 2664811 and base["sha256"] == "49ec9aa65c52a7a1cbf8d99e3ea26152a9f5635ba9f7b62e0e5671a871f04329", "V18_BASE_ARCHIVE_IDENTITY")
    need(audit_row is not None and closure_row is not None, "V18_BASE_AUDIT_OR_CLOSURE_MISSING")
    base_audit = json.loads(audit_row["body"])
    need(base_audit.get("member_count") == 33 and base_audit.get("archive_sha256") == base["sha256"] and base_audit.get("archive_bytes") == base["bytes"], "V18_BASE_AUDIT_BINDING")
    inner = extract_members(base["body"])
    expected = {m["archive_member"]: m for m in base_audit.get("members", [])}
    need(len(expected) == 33 and set(expected) == set(inner), "V18_BASE_MEMBER_SET")
    rows = []
    for name, item in inner.items():
        row = expected[name]
        need(row.get("bytes") == item["bytes"] and row.get("sha256") == item["sha256"] and row.get("mode") == item["mode"], "V18_BASE_MEMBER_AUDIT:" + name)
        rows.append({"archive_member": name, "bytes": item["bytes"], "mode": item["mode"], "sha256": item["sha256"], "verified": True})
    rows.sort(key=lambda r: r["archive_member"])
    closure = json.loads(closure_row["body"])
    source = closure.get("source_archive", {})
    nested = source.get("nested_member_audit", {})
    need(closure.get("schema") == "runtime99-source-package-remote-closure-v4" and closure.get("status") == "SOURCE_PACKAGE_AND_SIX_SIDECARS_FULL_GET_VERIFIED_NOT_FULL_QUALIFICATION", "V18_CLOSURE_SCHEMA_STATE")
    need(source.get("full_get_sha256_verified") is True and source.get("bytes") == base["bytes"] and source.get("sha256") == base["sha256"] and source.get("nested_member_count") == 33, "V18_CLOSURE_ARCHIVE_BINDING")
    need(nested.get("status") == "ALL_33_NESTED_SOURCE_MEMBERS_VERIFIED" and nested.get("member_count") == 33 and nested.get("members") == rows, "V18_CLOSURE_NESTED_AUDIT_BINDING")
    objects = closure.get("objects", [])
    need(len(objects) == 6, "V18_CLOSURE_OBJECT_COUNT")
    inner_ids = {(x["bytes"], x["sha256"]) for x in inner.values()}
    outer_ids = {(x["bytes"], x["sha256"]) for x in outer.values()}
    for obj in objects:
        get = obj.get("get", {})
        need(obj.get("status") == "FULL_GET_SHA256_VERIFIED" and get.get("http_status") == 200 and isinstance(get.get("request_id"), str) and get.get("body_bytes") == obj.get("bytes") and get.get("body_sha256") == obj.get("sha256") and get.get("content_length") == obj.get("bytes"), "V18_CLOSURE_OBJECT_GET_PROOF")
        ident = (obj.get("bytes"), obj.get("sha256"))
        need(ident in inner_ids or ident in outer_ids, "V18_CLOSURE_OBJECT_BODY_LINK")
    return {"members": rows, "body_ids": inner_ids, "archive_bytes": base["bytes"], "archive_sha256": base["sha256"], "nested_member_count": len(rows), "remote_closure_ref": {"sha256": digest_bytes(closure_row["body"]), "bytes": closure_row["bytes"]}}


def verify_proof_coverage_v4(outer: dict, manifest: dict, base_check: dict) -> dict:
    control = manifest.get("control", {})
    strict_member = outer.get("proofs/strict-transition-proof.json")
    need(strict_member is not None and strict_member["bytes"] == 18920 and strict_member["sha256"] == STRICT_PROOF_SHA, "STRICT_PROOF_MEMBER")
    strict_doc = json.loads(strict_member["body"])
    refs = strict_doc.get("binding", {}).get("proof_refs")
    need(strict_doc.get("status") == "QUALIFIED_NATIVE_RUNTIME99_CONTROLLER_SOURCE_TRANSITION" and isinstance(refs, list) and len(refs) == 35, "STRICT_PROOF_REF_COUNT")
    source_ref = strict_doc.get("binding", {}).get("source_review_ref")
    need(source_ref == {"path": EXPECTED_SOURCE_REVIEW_PATH, "bytes": 13125, "sha256": EXPECTED_SOURCE_REVIEW_SHA}, "STRICT_SOURCE_REVIEW_REF")
    source_review_member = outer.get("proofs/source-transition-root-review.json")
    need(source_review_member is not None and (source_review_member["bytes"], source_review_member["sha256"]) == (source_ref["bytes"], source_ref["sha256"]), "STRICT_SOURCE_REVIEW_BODY")
    body_ids = {(x["bytes"], x["sha256"]) for x in outer.values()} | base_check["body_ids"]
    freeze = outer.get("controls/evidence/source/freeze.json")
    need(freeze is not None and freeze["bytes"] == 15145652 and freeze["sha256"] == FREEZE_SHA, "CURRENT_FREEZE_ARCHIVE_MEMBER")
    freeze_count = 0
    for ref in refs:
        need(isinstance(ref, dict) and type(ref.get("bytes")) is int and isinstance(ref.get("sha256"), str), "STRICT_REF_SHAPE")
        ident = (ref["bytes"], ref["sha256"])
        need(ident in body_ids, "STRICT_REF_BODY_IDENTITY_MISSING")
        if ref.get("path") == "evidence/source/freeze.json":
            need(ident == (15145652, FREEZE_SHA), "STRICT_FREEZE_REF_IDENTITY")
            freeze_count += 1
    need(freeze_count == 1 and control.get("strict_proof_ref_count") == 35 and control.get("strict_refs_covered_by_base_fixture_or_members") == 35, "STRICT_REF_COVERAGE_COUNT")
    return {"status": "ALL_35_STRICT_REFS_BODY_IDENTITY_COVERED", "strict_proof_ref_count": len(refs), "current_freeze_ref_count": freeze_count, "base_v18_nested_members_verified": 33}


def verify_local() -> dict:
    local = package_v5_verify_local()
    globals().update({
        "ARCHIVE_SHA": local["archive_ref"]["sha256"],
        "ARCHIVE_BYTES": local["archive_ref"]["bytes"],
        "DESCRIPTOR_SHA": local["descriptor_ref"]["sha256"],
        "DESCRIPTOR_BYTES": local["descriptor_ref"]["bytes"],
        "MANIFEST_SHA": local["manifest_ref"]["sha256"],
        "MANIFEST_BYTES": local["manifest_ref"]["bytes"],
        "AUDIT_SHA": local["audit_ref"]["sha256"],
        "AUDIT_BYTES": local["audit_ref"]["bytes"],
    })
    return local
    descriptor_raw = read_local(DESCRIPTOR_REL, MAX_METADATA)
    need(len(descriptor_raw) == DESCRIPTOR_BYTES and digest_bytes(descriptor_raw) == DESCRIPTOR_SHA, "DESCRIPTOR_SHA")
    descriptor = json.loads(descriptor_raw)
    need(descriptor.get("schema") == "runtime99-source-delta-v4-candidate-descriptor" and descriptor.get("status") == "LOCAL_ONLY_UNPUBLISHED_CANDIDATE_NOT_ADMISSION" and descriptor.get("campaign_id") == "lambda-granular-v3-runtime99-controller-allowlist-v21" and descriptor.get("schema_version") == 4, "DESCRIPTOR_SCHEMA_OR_STATE")
    need(descriptor.get("campaign_admission") is False and descriptor.get("deployment_authorized") is False and descriptor.get("full_qualification_claim") is False, "DESCRIPTOR_FLAGS")
    manifest_raw = read_local(MANIFEST_REL, MAX_METADATA)
    audit_raw = read_local(AUDIT_REL, MAX_METADATA)
    need(len(manifest_raw) == MANIFEST_BYTES == descriptor.get("manifest", {}).get("bytes") and digest_bytes(manifest_raw) == MANIFEST_SHA == descriptor.get("manifest", {}).get("sha256"), "MANIFEST_IDENTITY")
    need(len(audit_raw) == AUDIT_BYTES == descriptor.get("local_audit", {}).get("bytes") and digest_bytes(audit_raw) == AUDIT_SHA == descriptor.get("local_audit", {}).get("sha256"), "LOCAL_AUDIT_IDENTITY")
    manifest, audit = json.loads(manifest_raw), json.loads(audit_raw)
    need(manifest.get("schema") == "runtime99-source-delta-v4-candidate-manifest" and audit.get("schema") == "runtime99-source-delta-v4-candidate-local-audit", "PACKAGE_METADATA_SCHEMA")
    need(manifest.get("status") == "LOCAL_ONLY_UNPUBLISHED_CANDIDATE_NOT_ADMISSION" and audit.get("status") == "ALL_ARCHIVE_MEMBERS_HASHED_AND_MODE_VERIFIED", "PACKAGE_METADATA_STATE")
    control = manifest.get("control", {})
    need(manifest.get("campaign_id") == descriptor.get("campaign_id") and manifest.get("schema_version") == 4 and manifest.get("campaign_admission") is False and manifest.get("deployment_authorized") is False, "MANIFEST_IDENTITY_SCOPE")
    need(control.get("canonical_freeze") == {"path": "evidence/source/freeze.json", "bytes": 15145652, "rows": 46004, "sha256": FREEZE_SHA} and control.get("canonical_build_manifest", {}).get("sha256") == BUILD_SHA and control.get("build_candidate_published") is True, "CONTROL_CANONICAL_BINDING")
    need(descriptor.get("archive") == manifest.get("archive") == audit.get("archive") and manifest.get("local_audit_sha256") == AUDIT_SHA and manifest.get("member_count") == audit.get("member_count") == 80 and manifest.get("raw_bytes") == audit.get("raw_bytes") == 64396928, "PACKAGE_DESCRIPTOR_JOIN")
    archive_raw = read_local(PACKAGE_REL + "/" + ARCHIVE_NAME, MAX_ARCHIVE)
    need(len(archive_raw) == ARCHIVE_BYTES and digest_bytes(archive_raw) == ARCHIVE_SHA, "ARCHIVE_IDENTITY")
    outer_rows = archive_member_audit(archive_raw, audit)
    outer = extract_members(archive_raw)
    base_check = verify_v18_embedded_base(outer)
    coverage = verify_proof_coverage_v4(outer, manifest, base_check)
    changed = control.get("exact_changed_paths")
    expected_changed = ["python/readiness_cell_cap_extension.py", "python/runtime99_controller_bridge.py", "tests/test_runtime99_controller_bridge.py"]
    need(changed == expected_changed, "EXACT_THREE_CHANGED_PATHS")
    freeze_doc = json.loads(outer["controls/evidence/source/freeze.json"]["body"])
    freeze_rows = {r.get("path"): {"bytes": r.get("bytes"), "sha256": r.get("sha256")} for r in freeze_doc.get("artifacts", [])}
    base_contents = extract_members(outer["proofs/v18-base-source-delta-v3.tar.gz"]["body"])
    old_freeze = json.loads(base_contents["controls/evidence/source/freeze.json"]["body"])
    old_rows = {r.get("path"): {"bytes": r.get("bytes"), "sha256": r.get("sha256")} for r in old_freeze.get("artifacts", [])}
    need(len(freeze_rows) == len(old_rows) == 46004 and set(freeze_rows) == set(old_rows), "FREEZE_ROW_SET")
    need(sorted(path for path in freeze_rows if freeze_rows[path] != old_rows[path]) == changed, "EXACT_FREEZE_DELTA")
    for path in changed:
        row, item = freeze_rows[path], outer.get("source-delta/" + path)
        need(item is not None and (item["bytes"], item["sha256"]) == (row["bytes"], row["sha256"]), "CHANGED_SOURCE_BODY_BINDING")
    fixture = json.loads(outer["proofs/retired-v18-fixture-manifest.json"]["body"])
    fixture_rows = fixture.get("members", [])
    need(fixture.get("member_count") == 57 and len(fixture_rows) == 57 and fixture.get("logical_bytes") == 46100439, "FIXTURE_LOGICAL_SHAPE")
    unique = {}
    for row in fixture_rows:
        ident = (row.get("bytes"), row.get("sha256"))
        need(type(ident[0]) is int and isinstance(ident[1], str) and (ident[1] not in unique or unique[ident[1]] == ident), "FIXTURE_ROW_IDENTITY")
        unique[ident[1]] = ident
        item = outer.get("fixtures/retired-v18-graph-fixture-v4/" + ident[1])
        need(item is not None and (item["bytes"], item["sha256"]) == ident, "FIXTURE_BODY_COVERAGE")
    physical = sum(size for size, _ in unique.values())
    need(len(unique) == 53 and physical == 46044153 and control.get("historical_fixture_unique_bodies") == 53 and control.get("historical_fixture_physical_unique_bytes") == physical, "FIXTURE_UNIQUE_BODY_TOTAL")
    return {"status": "LOCAL_V4_SOURCE_PACKAGE_AND_80_MEMBERS_VERIFIED", "descriptor_sha256": DESCRIPTOR_SHA, "manifest_sha256": MANIFEST_SHA, "local_audit_sha256": AUDIT_SHA, "archive_bytes": ARCHIVE_BYTES, "archive_sha256": ARCHIVE_SHA, "member_count": len(outer_rows), "outer_member_audit": outer_rows, "v18_nested_member_audit": base_check["members"], "proof_coverage": coverage, "fixture_logical_rows": 57, "fixture_unique_bodies": len(unique), "fixture_physical_unique_bytes": physical, "campaign_admission": False, "deployment_authorized": False, "full_qualification_claim": False, "lambda_invoked": False}


def now_utc() -> str:
    return datetime.now(timezone.utc).isoformat()


def atomic_json(path: Path, doc: dict) -> None:
    tmp = path.with_name(path.name + ".tmp")
    raw = (json.dumps(doc, sort_keys=True, indent=2) + "\n").encode()
    need(len(raw) <= MAX_METADATA, "PROGRESS_RECORD_CAP")
    with tmp.open("xb") as f:
        f.write(raw)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def add_event(state: dict, stage: str, details: dict | None = None) -> None:
    global PROOF_CREATED_THIS_RUN
    proof_path = ROOT / PROOF_REL
    if not PROOF_CREATED_THIS_RUN:
        need(not proof_path.exists() and not proof_path.is_symlink(), "EXISTING_PROOF_REFUSE_WITHOUT_MODIFICATION")
    state["history"].append({"utc": now_utc(), "monotonic_ns": time.monotonic_ns() - state["monotonic_origin_ns"], "stage": stage, "details": details or {}})
    atomic_json(proof_path, state)
    PROOF_CREATED_THIS_RUN = True


def response_meta(response: dict) -> dict:
    meta = response.get("ResponseMetadata", {})
    return {"http_status": meta.get("HTTPStatusCode"), "request_id": meta.get("RequestId"), "host_id": meta.get("HostId")}


def client_error_meta(exc) -> dict:
    response = getattr(exc, "response", {})
    err = response.get("Error", {}) if isinstance(response, dict) else {}
    meta = response.get("ResponseMetadata", {}) if isinstance(response, dict) else {}
    return {"http_status": meta.get("HTTPStatusCode"), "request_id": meta.get("RequestId"), "error_code": err.get("Code")}


def update_get_record(obj: dict, fields: dict) -> dict:
    if not isinstance(obj.get("get"), dict):
        obj["get"] = {}
    obj["get"].update(fields)
    return obj["get"]


def record_get_client_error(obj: dict, exc) -> dict:
    details = client_error_meta(exc)
    update_get_record(obj, {**details, "failed": True})
    return details


def stream_response(body, cap: int) -> tuple[bytes, int]:
    out = bytearray()
    h = hashlib.sha256()
    while True:
        try:
            chunk = body.read(64 * 1024)
        except Exception as exc:
            raise StreamFailure("REMOTE_BODY_READ_ERROR", len(out), h.hexdigest(), type(exc).__name__) from None
        if not chunk:
            break
        if len(out) + len(chunk) > cap:
            raise StreamFailure("REMOTE_BODY_CAP", len(out), h.hexdigest(), "BoundExceeded")
        out.extend(chunk)
        h.update(chunk)
    return bytes(out), len(out)


def make_plan(review_raw: bytes, review_arg_sha: str) -> tuple[dict, list[dict]]:
    review = json.loads(review_raw)
    uploader_rel = Path(__file__).resolve().relative_to(ROOT).as_posix()
    uploader_raw = read_local(uploader_rel, MAX_UPLOADER)
    descriptor_raw = read_local(DESCRIPTOR_REL, MAX_METADATA)
    descriptor_ref = {"path": DESCRIPTOR_REL, "bytes": len(descriptor_raw), "sha256": digest_bytes(descriptor_raw)}
    uploader_ref = {"path": uploader_rel, "bytes": len(uploader_raw), "sha256": digest_bytes(uploader_raw)}
    prefix = f"{KEY_ROOT}/{ARCHIVE_SHA}/"
    need(review_arg_sha == digest_bytes(review_raw), "ROOT_REVIEW_SHA_ARGUMENT")
    need(review.get("schema") == "runtime99-source-package-v5-s3-preservation-review-v1"
         and review.get("status") == "ROOT_APPROVED_RUNTIME99_V5_SOURCE_PACKAGE_S3_PRESERVATION_ONLY", "ROOT_REVIEW_STATUS")
    need(review.get("campaign_id") == "lambda-granular-v3-capture-r10" and review.get("schema_version") == 5, "ROOT_REVIEW_CAMPAIGN_SCHEMA")
    need(review.get("descriptor_ref") == descriptor_ref and descriptor_ref["sha256"] == DESCRIPTOR_SHA, "ROOT_REVIEW_DESCRIPTOR_REF")
    need(review.get("uploader_ref") == uploader_ref, "ROOT_REVIEW_UPLOADER_REF")
    need(review.get("bucket") == BUCKET and review.get("account") == ACCOUNT and review.get("principal_arn") == ARN and review.get("profile") == PROFILE and review.get("region") == REGION, "ROOT_REVIEW_AWS_SCOPE")
    need(review.get("key_prefix") == prefix and review.get("max_objects") == MAX_OBJECTS, "ROOT_REVIEW_OBJECT_SCOPE")
    for flag in ("campaign_admission", "deployment_authorized", "dispatch_authorized",
                 "scientific_qualification_reuse", "full_qualification_claim",
                 "query_invoked", "lambda_invoked", "reserve_access"):
        need(review.get(flag) is False, "ROOT_REVIEW_FLAG:" + flag)
    need(review.get("review_object_name") == Path(REVIEW_REL).name, "ROOT_REVIEW_SIDECAR_NAME")
    candidates = [
        (PACKAGE_REL + "/" + ARCHIVE_NAME, MAX_ARCHIVE),
        (MANIFEST_REL, MAX_METADATA), (AUDIT_REL, MAX_METADATA), (DESCRIPTOR_REL, MAX_METADATA),
        (REVIEW_REL, MAX_REVIEW), (uploader_rel, MAX_UPLOADER),
    ]
    rows = []
    total = 0
    for local_path, cap in candidates:
        body = review_raw if local_path == REVIEW_REL else read_local(local_path, cap)
        total += len(body)
        need(total <= MAX_TOTAL_BYTES, "PLAN_TOTAL_BYTE_CAP")
        leaf = Path(local_path).name
        rows.append({"path": local_path, "bytes": len(body), "sha256": digest_bytes(body), "object_name": leaf, "key": prefix + leaf, "expected_bucket_owner": ACCOUNT})
    need(len(rows) == MAX_OBJECTS and len({r["key"] for r in rows}) == MAX_OBJECTS, "EXACT_SIX_OBJECT_PLAN")
    approved = [{k: r[k] for k in ("path", "bytes", "sha256", "object_name")} for r in rows if r["path"] != REVIEW_REL]
    need(review.get("approved_object_refs") == approved, "ROOT_REVIEW_APPROVED_OBJECTS")
    return review, rows


def make_state(review_sha: str, local: dict, rows: list[dict]) -> dict:
    review_row = next(r for r in rows if r["path"] == REVIEW_REL)
    uploader_row = next(r for r in rows if r["path"] == Path(__file__).resolve().relative_to(ROOT).as_posix())
    return {"schema": "runtime99-source-package-v5-s3-preservation-progress-v1", "status": "STARTED", "started_utc": now_utc(), "monotonic_origin_ns": time.monotonic_ns(), "profile": PROFILE, "region": REGION, "bucket": BUCKET, "expected_account": ACCOUNT, "expected_principal_arn": ARN, "campaign_id": "lambda-granular-v3-capture-r10", "schema_version": 5, "root_review_sha256": review_sha, "root_review_ref": {"path": REVIEW_REL, "bytes": review_row["bytes"], "sha256": review_row["sha256"]}, "uploader_ref": {"path": uploader_row["path"], "bytes": uploader_row["bytes"], "sha256": uploader_row["sha256"]}, "descriptor_sha256": local["descriptor_ref"]["sha256"], "manifest_sha256": local["manifest_ref"]["sha256"], "local_audit_sha256": local["audit_ref"]["sha256"], "archive_sha256": local["archive_ref"]["sha256"], "archive_bytes": local["archive_ref"]["bytes"], "source_freeze_sha256": local["source_freeze_sha256"], "build_manifest_sha256": local["build_manifest_sha256"], "local_member_count": local["member_count"], "raw_bytes": local["raw_bytes"], "proof_coverage": local["proof_coverage"], "object_plan": rows, "objects": [], "request_counts": {"conditional_put_attempts": 0, "complete_get_attempts": 0, "object_count": len(rows)}, "campaign_admission": False, "deployment_authorized": False, "dispatch_authorized": False, "full_qualification_claim": False, "lambda_invoked": False, "reserve_access": False, "history": []}


def execute(review_sha: str) -> dict:
    local = verify_local()
    review_raw = read_local(REVIEW_REL, MAX_REVIEW)
    review, rows = make_plan(review_raw, review_sha)
    proof_path = ROOT / PROOF_REL
    need(not proof_path.exists() and not proof_path.is_symlink(), "EXISTING_PROOF_RECONCILE_MANUALLY")
    state = make_state(review_sha, local, rows)
    state["monotonic_origin_ns"] = time.monotonic_ns()
    add_event(state, "STARTED", {"object_count": len(rows), "archive_sha256": ARCHIVE_SHA, "member_count": 80, "v18_nested_member_count": 33})

    import boto3
    import botocore
    from botocore.config import Config
    from botocore.exceptions import ClientError
    need(boto3.__version__ == "1.43.103" and botocore.__version__ == "1.43.103", "PINNED_BOTO_SDK_VERSION")
    session = boto3.Session(profile_name=PROFILE, region_name=REGION)
    config = Config(connect_timeout=5, read_timeout=20, retries={"total_max_attempts": 1})
    try:
        who = session.client("sts", config=config).get_caller_identity()
    except ClientError as exc:
        state["caller_lookup_error"] = client_error_meta(exc)
        state["status"] = "FAILED"
        add_event(state, "CALLER_LOOKUP_FAILED", state["caller_lookup_error"])
        raise PreserveError("CALLER_LOOKUP_FAILED", type(exc).__name__)
    state["caller"] = {"account": who.get("Account"), "arn": who.get("Arn"), "user_id": who.get("UserId"), **response_meta(who)}
    add_event(state, "CALLER_IDENTITY_OBSERVED", state["caller"])
    need(who.get("Account") == ACCOUNT and who.get("Arn") == ARN, "WRONG_AWS_CALLER")
    s3 = session.client("s3", config=config, endpoint_url="https://s3.us-west-1.amazonaws.com")
    add_event(state, "CALLER_VERIFIED", {"account": ACCOUNT, "arn": ARN})

    for row in rows:
        obj = {**{k: row[k] for k in ("path", "object_name", "key", "bytes", "sha256")}, "head_attempts": 0, "conditional_put_attempts": 0, "complete_get_attempts": 0, "put": None, "head": None, "get": None, "status": "PENDING"}
        state["objects"].append(obj)
        common = {"Bucket": BUCKET, "Key": row["key"], "ExpectedBucketOwner": ACCOUNT}
        obj["head_attempts"] += 1
        add_event(state, "HEAD_STARTED", {"object_name": row["object_name"]})
        try:
            head = s3.head_object(**common, ChecksumMode="ENABLED")
            obj["head"] = {**response_meta(head), "content_length": head.get("ContentLength"), "etag": head.get("ETag"), "version_id": head.get("VersionId"), "checksum_sha256": head.get("ChecksumSHA256")}
            obj["status"] = "HEAD_FOUND"
            add_event(state, "HEAD_FOUND", {"object_name": row["object_name"], **obj["head"]})
        except ClientError as exc:
            em = client_error_meta(exc)
            if em.get("http_status") != 404 and em.get("error_code") not in ("404", "NoSuchKey", "NotFound"):
                obj["head"] = em
                obj["status"] = "HEAD_FAILED"
                state["status"] = "FAILED"
                add_event(state, "HEAD_FAILED", {"object_name": row["object_name"], **em})
                raise PreserveError("HEAD_FAILED", type(exc).__name__)
            obj["head"] = {**em, "not_found": True}
            obj["status"] = "HEAD_NOT_FOUND"
            add_event(state, "HEAD_NOT_FOUND", {"object_name": row["object_name"], **em})
            body_path = ROOT / row["path"]
            obj["conditional_put_attempts"] = 1
            state["request_counts"]["conditional_put_attempts"] += 1
            add_event(state, "CONDITIONAL_PUT_STARTED", {"object_name": row["object_name"], "put_attempt": 1})
            try:
                with body_path.open("rb") as body:
                    put = s3.put_object(**common, Body=body, ContentLength=row["bytes"], IfNoneMatch="*", ChecksumSHA256=base64.b64encode(bytes.fromhex(row["sha256"])).decode("ascii"), Metadata={"sha256": row["sha256"]})
                obj["put"] = {**response_meta(put), "etag": put.get("ETag"), "version_id": put.get("VersionId"), "checksum_sha256": put.get("ChecksumSHA256")}
                obj["status"] = "PUT_ACKNOWLEDGED"
                add_event(state, "CONDITIONAL_PUT_ACKNOWLEDGED", {"object_name": row["object_name"], **obj["put"]})
            except ClientError as exc:
                em = client_error_meta(exc)
                obj["put"] = {**em, "attempted": True, "failed": True}
                obj["status"] = "PUT_FAILED"
                add_event(state, "CONDITIONAL_PUT_FAILED", {"object_name": row["object_name"], **em})
                if em.get("http_status") != 412 and em.get("error_code") not in ("412", "PreconditionFailed"):
                    state["status"] = "FAILED"
                    raise PreserveError("CONDITIONAL_PUT_FAILED", type(exc).__name__)
                obj["head_attempts"] += 1
                try:
                    head = s3.head_object(**common, ChecksumMode="ENABLED")
                    obj["head"] = {**response_meta(head), "content_length": head.get("ContentLength"), "etag": head.get("ETag"), "version_id": head.get("VersionId"), "checksum_sha256": head.get("ChecksumSHA256"), "reconciled_after_412": True}
                    add_event(state, "HEAD_RECONCILED_AFTER_412", {"object_name": row["object_name"], **obj["head"]})
                except ClientError as head_exc:
                    obj["head_reconcile_error"] = client_error_meta(head_exc)
                    state["status"] = "FAILED"
                    add_event(state, "HEAD_RECONCILE_FAILED", {"object_name": row["object_name"], **obj["head_reconcile_error"]})
                    raise PreserveError("PRECONDITION_RECONCILIATION_FAILED", type(head_exc).__name__)
        get_args = dict(common)
        version_id = (obj.get("put") or {}).get("version_id") or (obj.get("head") or {}).get("version_id")
        etag = (obj.get("put") or {}).get("etag") or (obj.get("head") or {}).get("etag")
        if version_id is not None:
            get_args["VersionId"] = version_id
        if etag:
            get_args["IfMatch"] = etag
        obj["complete_get_attempts"] = 1
        state["request_counts"]["complete_get_attempts"] += 1
        add_event(state, "COMPLETE_GET_STARTED", {"object_name": row["object_name"], "get_attempt": 1})
        try:
            response = s3.get_object(**get_args)
            obj["get"] = {**response_meta(response), "etag": response.get("ETag"), "version_id": response.get("VersionId"), "content_length": response.get("ContentLength"), "checksum_sha256": response.get("ChecksumSHA256")}
            add_event(state, "COMPLETE_GET_RESPONSE", {"object_name": row["object_name"], **obj["get"]})
            need(obj["get"].get("http_status") == 200 and obj["get"].get("content_length") == row["bytes"], "REMOTE_GET_HTTP_OR_LENGTH")
            need((etag is None or obj["get"].get("etag") == etag) and (version_id is None or obj["get"].get("version_id") == version_id), "REMOTE_GET_VERSION_OR_ETAG_BINDING")
            cap = MAX_ARCHIVE if row["path"].endswith(".tar.gz") else MAX_REVIEW if row["path"] == REVIEW_REL else MAX_UPLOADER if row["path"] == Path(__file__).resolve().relative_to(ROOT).as_posix() else MAX_METADATA
            try:
                body, length = stream_response(response["Body"], cap)
            finally:
                try:
                    response["Body"].close()
                except Exception:
                    pass
            got_sha = digest_bytes(body)
            obj["get"].update({"body_bytes": length, "body_sha256": got_sha})
            need(length == row["bytes"] and got_sha == row["sha256"], "REMOTE_OBJECT_BODY_MISMATCH")
            if row["path"] == PACKAGE_REL + "/" + ARCHIVE_NAME:
                outer_audit = archive_member_audit(body, json.loads(read_local(AUDIT_REL, MAX_METADATA)))
                local_remote = verify_local()
                need(outer_audit == local_remote["members"], "REMOTE_LOCAL_MEMBER_AUDIT_MISMATCH")
                obj["archive_member_audit"] = {"status": "ALL_V5_ARCHIVE_MEMBERS_VERIFIED", "member_count": len(outer_audit), "raw_bytes": local_remote["raw_bytes"], "members": outer_audit}
            obj["status"] = "FULL_GET_SHA256_VERIFIED"
            add_event(state, "COMPLETE_GET_VERIFIED", {"object_name": row["object_name"], "body_bytes": length, "body_sha256": got_sha, "etag": obj["get"].get("etag"), "version_id": obj["get"].get("version_id")})
        except ClientError as exc:
            em = record_get_client_error(obj, exc)
            obj["status"] = "GET_FAILED"
            state["status"] = "FAILED"
            add_event(state, "COMPLETE_GET_FAILED", {"object_name": row["object_name"], **em})
            raise PreserveError("COMPLETE_GET_FAILED", type(exc).__name__)
        except PreserveError as exc:
            details = {"failed": True, "error_code": exc.code}
            if isinstance(exc, StreamFailure):
                details.update({"partial_body_bytes": exc.partial_bytes, "partial_body_sha256": exc.partial_sha256, "error_class": exc.error_class})
            update_get_record(obj, details)
            obj["status"] = "GET_BODY_VERIFICATION_FAILED"
            state["status"] = "FAILED"
            add_event(state, "COMPLETE_GET_BODY_FAILED", {"object_name": row["object_name"], "error_code": exc.code})
            raise
        except Exception as exc:
            update_get_record(obj, {"failed": True, "error_class": type(exc).__name__})
            obj["status"] = "GET_BODY_FAILED"
            state["status"] = "FAILED"
            add_event(state, "COMPLETE_GET_BODY_FAILED", {"object_name": row["object_name"], "error_class": type(exc).__name__})
            raise PreserveError("COMPLETE_GET_BODY_FAILED", type(exc).__name__)

    need(all(o.get("status") == "FULL_GET_SHA256_VERIFIED" for o in state["objects"]), "OBJECT_COMPLETION_SET")
    need(state["request_counts"]["conditional_put_attempts"] <= MAX_OBJECTS and state["request_counts"]["complete_get_attempts"] == MAX_OBJECTS, "REQUEST_COUNT_BOUND")
    archive_obj = next(o for o in state["objects"] if o["path"] == PACKAGE_REL + "/" + ARCHIVE_NAME)
    state["archive_member_audit"] = archive_obj["archive_member_audit"]
    state["status"] = "FULL_REMOTE_V5_SOURCE_PACKAGE_AND_SIX_OBJECTS_VERIFIED"
    state["completed_utc"] = now_utc()
    add_event(state, "COMPLETE", {"object_count": len(state["objects"]), "member_count": local["member_count"], "raw_bytes": local["raw_bytes"]})
    return state


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--execute", action="store_true", help="perform the reviewed bounded S3 preservation")
    ap.add_argument("--root-review-sha256", help="exact local root review SHA required with --execute")
    args = ap.parse_args()
    if not args.execute:
        result = verify_local()
        print(json.dumps({k: result[k] for k in ("status", "descriptor_ref", "manifest_ref", "audit_ref", "archive_ref", "member_count", "raw_bytes", "proof_coverage", "source_freeze_sha256", "build_manifest_sha256", "campaign_admission", "deployment_authorized", "full_qualification_claim", "lambda_invoked")}, sort_keys=True))
        return 0
    if not args.root_review_sha256 or len(args.root_review_sha256) != 64:
        print(json.dumps({"status": "REFUSED", "error_code": "ROOT_REVIEW_SHA_REQUIRED", "network_used": False}, sort_keys=True))
        return 2
    if not hasattr(signal, "SIGALRM") or os.name == "nt":
        print(json.dumps({"status": "REFUSED", "error_code": "ALARM_UNAVAILABLE", "network_used": False}, sort_keys=True))
        return 2

    class TimedOut(Exception):
        pass
    def timeout_handler(_signum, _frame):
        raise TimedOut("TIME_LIMIT")
    signal.signal(signal.SIGALRM, timeout_handler)
    signal.alarm(MAX_SCRIPT_SECONDS)
    try:
        state = execute(args.root_review_sha256)
        print(json.dumps({"status": state["status"], "object_count": len(state["objects"]), "conditional_put_attempts": state["request_counts"]["conditional_put_attempts"], "complete_get_attempts": state["request_counts"]["complete_get_attempts"], "archive_sha256": state["archive_sha256"], "member_count": state["local_member_count"], "raw_bytes": state["raw_bytes"], "proof_path": PROOF_REL}, sort_keys=True))
        return 0
    except Exception as exc:
        proof = ROOT / PROOF_REL
        if PROOF_CREATED_THIS_RUN and proof.exists() and not proof.is_symlink():
            try:
                state = json.loads(proof.read_text())
                state["status"] = "FAILED"
                state["error"] = {"code": getattr(exc, "code", "PRESERVATION_FAILED"), "class": type(exc).__name__}
                state["failed_utc"] = now_utc()
                add_event(state, "FAILED", state["error"])
            except Exception:
                pass
        print(json.dumps({"status": "FAILED", "error_code": getattr(exc, "code", "PRESERVATION_FAILED"), "error_class": type(exc).__name__, "proof_path": PROOF_REL}, sort_keys=True))
        return 1
    finally:
        signal.alarm(0)


if __name__ == "__main__":
    raise SystemExit(main())
