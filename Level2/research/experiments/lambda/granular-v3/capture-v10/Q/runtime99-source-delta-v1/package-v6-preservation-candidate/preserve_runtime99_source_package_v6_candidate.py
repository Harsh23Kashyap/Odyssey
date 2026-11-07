"""Bounded preservation candidate for a root-reviewed runtime99 V6 source package.

Default behavior is local verification only. Cloud execution requires both
--execute and the exact root review SHA. The six S3 objects are the reviewed
source archive, its manifest/audit/descriptor, the review sidecar, and this
uploader source. No Lambda, deployment, reserve access, or qualification claim.

The V6 package inputs and builder are read from a root-reviewed exact-ref
manifest; no future archive hash or member count is guessed here.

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
TOOLS_REL = "Q/runtime99-source-delta-v1/package-v6-preservation-candidate"
PACKAGE_REL = "Q/runtime99-source-delta-v1/package-v6-candidate"
INPUT_REL = "Q/runtime99-source-delta-v1/package-v6-inputs/root-reviewed-input-manifest-v1.json"
DESCRIPTOR_REL = PACKAGE_REL + "/descriptor-v6-candidate.json"
MANIFEST_REL = PACKAGE_REL + "/manifest-v6-candidate.json"
AUDIT_REL = PACKAGE_REL + "/local-audit-v6-candidate.json"
REVIEW_REL = TOOLS_REL + "/root-s3-preservation-review-v6.json"
PROOF_REL = TOOLS_REL + "/s3-preservation-proof-v6-candidate.json"
ARCHIVE_NAME = "runtime99-source-delta-v6-candidate.tar.gz"
ACCOUNT = "356764711652"
ARN = "arn:aws:iam::356764711652:user/harsh"
PROFILE = "edinburgh-shyam"
REGION = "us-west-1"
BUCKET = "harsh-lambda-full-v1-356764711652"
KEY_ROOT = "campaigns/lambda-granular-v3-capture-r10/qualification/runtime99-source-delta-v1/v6"
MAX_ARCHIVE = 32 * 1024 * 1024
MAX_METADATA = 2 * 1024 * 1024
MAX_REVIEW = 512 * 1024
MAX_UPLOADER = 2 * 1024 * 1024
MAX_OBJECTS = 6
MAX_TOTAL_BYTES = 40 * 1024 * 1024
MAX_ARCHIVE_RAW_BYTES = 96 * 1024 * 1024
MAX_MEMBER_COUNT = 256
MAX_MEMBER_SIZE = 32 * 1024 * 1024
MAX_SCRIPT_SECONDS = 1800
V6_PARENT_CLOSURE_REL = "Q/runtime99-source-delta-v1/composite-remote-closure-v6-candidate.json"
V6_PARENT_CLOSURE_BYTES = 50847
V6_PARENT_CLOSURE_SHA = "4015d1d07dd2d9e268a596985e293d787c5f0f4bab455017fec5d31fb451b828"
V6_WRITER_REL = "Q/runtime99-source-delta-v1/prepare_runtime99_source_delta_v6_successor_candidate.py"
V6_WRITER_SHA = "049059d08fd34d15b503f594014afce7e0aeff21441e40b6c7b1d2ab7bbefc0e"
V6_PLANNER_REL = "Q/runtime99-source-delta-v1/plan_runtime99_source_delta_v6_successor_v2.py"
V6_PLANNER_SHA = "480cb10b5500c70c0deeb5b8ebfb28f9313951140e5f2d92193bac0cb66d4b34"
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


def package_v6_relative(value: object) -> str:
    need(isinstance(value, str) and value and "\\" not in value and ":" not in value,
         "PACKAGE_PATH_TYPE")
    path = Path(value)
    need(not path.is_absolute() and path.as_posix() == value
         and all(part not in ("", ".", "..") for part in path.parts), "PACKAGE_PATH_INVALID")
    need(not ({part.casefold() for part in path.parts}
              & {"reserve", "sealed", "sealed-reserve", "confirmation", "sealed-confirmation"}),
         "PACKAGE_RESERVED_PATH")
    return value


def package_v6_import_module(module_rel: str, module_sha: str, module_name: str):
    module_raw = read_local(module_rel, MAX_UPLOADER)
    need(digest_bytes(module_raw) == module_sha, "V6_MODULE_PIN:" + module_name)
    path = ROOT / module_rel
    spec = importlib.util.spec_from_file_location(module_name, path)
    need(spec is not None and spec.loader is not None, "V6_BUILDER_IMPORT")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def package_v6_audit_archive(archive: bytes, audit: dict) -> tuple[list[dict], int]:
    need(len(archive) <= MAX_ARCHIVE, "V6_ARCHIVE_COMPRESSED_CAP")
    rows = audit.get("members")
    count = audit.get("member_count")
    need(isinstance(rows, list) and type(count) is int and count == len(rows)
         and 0 < count <= MAX_MEMBER_COUNT, "V6_MEMBER_AUDIT_SHAPE")
    expected = {}
    for row in rows:
        name = package_v6_relative(row.get("archive_member"))
        need(name not in expected and type(row.get("bytes")) is int
             and 0 <= row["bytes"] <= MAX_MEMBER_SIZE and type(row.get("mode")) is int
             and 0 <= row["mode"] <= 0o777 and isinstance(row.get("sha256"), str)
             and len(row["sha256"]) == 64, "V6_MEMBER_AUDIT_ROW")
        expected[name] = row
    actual, seen, raw_total = [], set(), 0
    with tarfile.open(fileobj=io.BytesIO(archive), mode="r:gz") as tf:
        infos = tf.getmembers()
        need(len(infos) == count, "V6_TAR_MEMBER_COUNT")
        for info in infos:
            name = package_v6_relative(info.name)
            need(name not in seen and info.isfile() and not info.issym()
                 and not info.islnk() and not info.isdev(), "V6_TAR_MEMBER_TYPE_OR_DUP")
            seen.add(name)
            row = expected.get(name)
            need(row is not None and info.size == row["bytes"] and info.mode == row["mode"],
                 "V6_TAR_MEMBER_METADATA")
            stream = tf.extractfile(info)
            need(stream is not None, "V6_TAR_MEMBER_STREAM")
            digest, read = hashlib.sha256(), 0
            while True:
                chunk = stream.read(64 * 1024)
                if not chunk:
                    break
                read += len(chunk)
                raw_total += len(chunk)
                need(read <= row["bytes"] and raw_total <= MAX_ARCHIVE_RAW_BYTES,
                     "V6_TAR_EXPANSION_CAP")
                digest.update(chunk)
            need(read == row["bytes"] and digest.hexdigest() == row["sha256"],
                 "V6_TAR_MEMBER_BODY")
            actual.append({"archive_member": name, "bytes": read, "mode": info.mode,
                           "sha256": digest.hexdigest(), "verified": True})
    need(seen == set(expected), "V6_TAR_MEMBER_SET")
    actual.sort(key=lambda row: row["archive_member"])
    return actual, raw_total


def package_v6_verify_local() -> dict:
    manifest_rel = PACKAGE_REL + "/manifest-v6-candidate.json"
    audit_rel = PACKAGE_REL + "/local-audit-v6-candidate.json"
    descriptor_rel = PACKAGE_REL + "/descriptor-v6-candidate.json"
    archive_rel = PACKAGE_REL + "/" + ARCHIVE_NAME
    manifest_raw = read_local(manifest_rel, MAX_METADATA)
    audit_raw = read_local(audit_rel, MAX_METADATA)
    descriptor_raw = read_local(descriptor_rel, MAX_METADATA)
    manifest, audit, descriptor = json.loads(manifest_raw), json.loads(audit_raw), json.loads(descriptor_raw)
    need(manifest.get("schema") == "runtime99-source-delta-v6-manifest-v1"
         and manifest.get("status") == "LOCAL_ONLY_UNPUBLISHED_CANDIDATE_NOT_ADMISSION"
         and manifest.get("schema_version") == 6 and manifest.get("campaign_id") == "lambda-granular-v3-capture-r10",
         "V6_MANIFEST_STATE")
    need(descriptor.get("schema") == "runtime99-source-delta-v6-descriptor-v1"
         and descriptor.get("status") == "LOCAL_ONLY_UNPUBLISHED_CANDIDATE_NOT_ADMISSION"
         and descriptor.get("schema_version") == 6 and descriptor.get("campaign_id") == manifest["campaign_id"],
         "V6_DESCRIPTOR_STATE")
    for doc_name, doc in (("manifest", manifest), ("descriptor", descriptor)):
        for flag in ("campaign_admission", "deployment_authorized", "full_qualification_claim"):
            need(doc.get(flag) is False, "V6_FLAG:" + doc_name + ":" + flag)
        for flag in ("dispatch_authorized", "scientific_qualification_reuse", "query_invoked",
                     "lambda_invoked", "reserve_access", "native_recompiled_by_archiver"):
            if flag in doc:
                need(doc[flag] is False, "V6_FLAG:" + doc_name + ":" + flag)
    input_ref = manifest.get("input_manifest_ref")
    need(isinstance(input_ref, dict) and set(input_ref) == {"path", "bytes", "sha256"}
         and input_ref.get("path", "").startswith("Q/runtime99-source-delta-v1/package-v6-inputs/"),
         "V6_INPUT_REF")
    input_body = read_local(input_ref["path"], MAX_METADATA)
    need(type(input_ref["bytes"]) is int and len(input_body) == input_ref["bytes"]
         and digest_bytes(input_body) == input_ref["sha256"], "V6_INPUT_BODY_BINDING")
    input_doc = json.loads(input_body)
    need(input_doc.get("schema") == "runtime99-source-delta-v6-input-manifest-v1"
         and input_doc.get("status") == "ROOT_REVIEWED_RUNTIME99_SOURCE_DELTA_V6_INPUTS"
         and input_doc.get("reviewed_by") == "root", "V6_INPUT_MANIFEST_STATE")
    for flag in ("campaign_admission", "deployment_authorized", "dispatch_authorized",
                 "scientific_qualification_reuse", "full_qualification_claim", "query_invoked",
                 "lambda_invoked", "reserve_access", "native_recompiled_by_archiver"):
        if flag in input_doc:
            need(input_doc[flag] is False, "V6_INPUT_FLAG:" + flag)

    # The planner is pure and supplies the expected member plan. The writer's
    # mutating prepare() function is deliberately never called by this verifier.
    evidence = input_doc.get("additional_evidence_refs")
    need(isinstance(evidence, list), "V6_RECIPE_EVIDENCE_LIST")
    recipe_refs = {row.get("ref", {}).get("path"): row.get("ref")
                   for row in evidence if isinstance(row, dict) and isinstance(row.get("ref"), dict)}
    expected_recipe_refs = {
        V6_WRITER_REL: V6_WRITER_SHA,
        V6_PLANNER_REL: V6_PLANNER_SHA,
    }
    for rel, expected_sha in expected_recipe_refs.items():
        raw = read_local(rel, MAX_UPLOADER)
        ref = recipe_refs.get(rel)
        need(ref == {"path": rel, "bytes": len(raw), "sha256": expected_sha}
             and digest_bytes(raw) == expected_sha, "V6_RECIPE_REF:" + rel)
    planner = package_v6_import_module(V6_PLANNER_REL, V6_PLANNER_SHA, "runtime99_v6_planner")
    report = planner.plan_future(input_ref["path"], input_ref["sha256"])
    need(report.get("status") == "ROOT_REVIEWED_FUTURE_INPUTS_VALIDATED_PLAN_ONLY"
         and report.get("archive_created") is False and report.get("network_used") is False
         and report.get("campaign_admission") is False and report.get("deployment_authorized") is False,
         "V6_PLANNER_PLAN_STATE")

    parent_body = read_local(V6_PARENT_CLOSURE_REL, MAX_METADATA)
    need(len(parent_body) == V6_PARENT_CLOSURE_BYTES and digest_bytes(parent_body) == V6_PARENT_CLOSURE_SHA,
         "V6_PARENT_CLOSURE_BODY")
    parent_doc = json.loads(parent_body)
    need(parent_doc.get("schema") == "runtime99-source-package-v5-remote-closure-candidate-v1"
         and parent_doc.get("status") == "V5_SOURCE_PACKAGE_AND_SIX_OBJECTS_FULL_GET_VERIFIED_NOT_FULL_QUALIFICATION"
         and type(parent_doc.get("member_count")) is int
         and parent_doc["member_count"] == 76
         and parent_doc.get("source_archive", {}).get("full_get_sha256_verified") is True,
         "V6_PARENT_CLOSURE_STATE")
    parent_archive = parent_doc["source_archive"]
    need(report.get("parent_v5_archive_ref", {}).get("sha256") == parent_archive.get("sha256")
         and report.get("parent_v5_archive_ref", {}).get("bytes") == parent_archive.get("bytes"),
         "V6_PARENT_ARCHIVE_JOIN")
    canonical_ref = input_doc.get("canonical_build_ref")
    need(isinstance(canonical_ref, dict) and set(canonical_ref) == {"path", "bytes", "sha256"}
         and canonical_ref.get("path") == "evidence/build/manifest.json", "V6_CANONICAL_BUILD_REF")
    canonical_body = read_local(canonical_ref["path"], MAX_METADATA)
    need(type(canonical_ref["bytes"]) is int and len(canonical_body) == canonical_ref["bytes"]
         and digest_bytes(canonical_body) == canonical_ref["sha256"], "V6_CANONICAL_BUILD_BODY")

    archive = read_local(archive_rel, MAX_ARCHIVE)
    members, raw_total = package_v6_audit_archive(archive, audit)
    need(audit.get("schema") == "runtime99-source-delta-v6-local-audit-v1"
         and audit.get("status") == "ALL_ARCHIVE_MEMBERS_HASHED_MODE_AND_TYPE_VERIFIED"
         and audit.get("archive") == manifest.get("archive") == descriptor.get("archive"),
         "V6_ARCHIVE_SIDECAR_JOIN")
    archive_ref = {"path": ARCHIVE_NAME, "bytes": len(archive), "sha256": digest_bytes(archive)}
    need(manifest.get("archive") == archive_ref and manifest.get("source_freeze_ref") == input_doc.get("source_freeze_ref")
         and manifest.get("build_candidate_ref") == input_doc.get("build_candidate_ref"),
         "V6_ARCHIVE_SOURCE_IDENTITY")
    need(manifest.get("input_manifest_ref") == input_ref
         and manifest.get("parent_v5_archive_ref") == report.get("parent_v5_archive_ref")
         and manifest.get("parent_v5_archive_occurrences") == 1
         and manifest.get("parent_v5_readback_sidecars") == 5,
         "V6_INPUT_PARENT_BINDING")
    planned = report.get("member_plan")
    need(isinstance(planned, list) and len(planned) == len(members), "V6_PLAN_MEMBER_COUNT")
    expected_rows = {row["archive_member"]: row for row in planned}
    need(len(expected_rows) == len(planned)
         and set(expected_rows) == {row["archive_member"] for row in members}, "V6_PLAN_MEMBER_SET")
    for row in members:
        want = expected_rows[row["archive_member"]]
        need(row["bytes"] == want["bytes"] and row["sha256"] == want["sha256"],
             "V6_PLAN_MEMBER_BODY:" + row["archive_member"])
    expected_manifest_ref = {"path": "manifest-v6-candidate.json", "bytes": len(manifest_raw),
                             "sha256": digest_bytes(manifest_raw)}
    expected_audit_ref = {"path": "local-audit-v6-candidate.json", "bytes": len(audit_raw),
                          "sha256": digest_bytes(audit_raw)}
    need(descriptor.get("manifest") == expected_manifest_ref
         and descriptor.get("local_audit") == expected_audit_ref
         and manifest.get("local_audit_sha256") == digest_bytes(audit_raw), "V6_DESCRIPTOR_JOIN")
    need(raw_total == manifest.get("raw_bytes") == audit.get("raw_bytes")
         and len(members) == manifest.get("member_count") == audit.get("member_count"),
         "V6_MEMBER_TOTAL_JOIN")
    parent_ref = {"path": V6_PARENT_CLOSURE_REL, "bytes": len(parent_body),
                  "sha256": digest_bytes(parent_body)}
    return {"status": "LOCAL_V6_SOURCE_PACKAGE_AND_ALL_MEMBERS_VERIFIED",
            "campaign_id": manifest["campaign_id"], "schema_version": 6,
            "source_freeze_sha256": manifest["source_freeze_ref"]["sha256"],
            "build_manifest_sha256": canonical_ref["sha256"],
            "canonical_build_ref": canonical_ref,
            "input_manifest_ref": input_ref,
            "archive_ref": {"path": archive_rel, "bytes": len(archive), "sha256": digest_bytes(archive)},
            "manifest_ref": file_ref(MANIFEST_REL, MAX_METADATA),
            "audit_ref": file_ref(AUDIT_REL, MAX_METADATA),
            "descriptor_ref": file_ref(DESCRIPTOR_REL, MAX_METADATA),
            "member_count": len(members), "raw_bytes": raw_total, "members": members,
            "parent_v5_closure_ref": parent_ref, "parent_v5_member_count": parent_doc["member_count"],
            "proof_coverage": manifest,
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


def archive_member_audit(archive_raw: bytes, audit: dict) -> list[dict]:
    need(len(archive_raw) <= MAX_ARCHIVE, "SOURCE_ARCHIVE_COMPRESSED_CAP")
    rows, total = package_v6_audit_archive(archive_raw, audit)
    need(total == audit.get("raw_bytes"), "SOURCE_ARCHIVE_RAW_TOTAL")
    return rows


def verify_local() -> dict:
    local = package_v6_verify_local()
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
    need(review.get("schema") == "runtime99-source-package-v6-s3-preservation-review-v1"
         and review.get("status") == "ROOT_APPROVED_RUNTIME99_V6_SOURCE_PACKAGE_S3_PRESERVATION_ONLY", "ROOT_REVIEW_STATUS")
    need(review.get("campaign_id") == "lambda-granular-v3-capture-r10" and review.get("schema_version") == 6, "ROOT_REVIEW_CAMPAIGN_SCHEMA")
    need(review.get("descriptor_ref") == descriptor_ref and descriptor_ref["sha256"] == DESCRIPTOR_SHA, "ROOT_REVIEW_DESCRIPTOR_REF")
    need(review.get("uploader_ref") == uploader_ref, "ROOT_REVIEW_UPLOADER_REF")
    need(review.get("bucket") == BUCKET and review.get("account") == ACCOUNT and review.get("principal_arn") == ARN and review.get("profile") == PROFILE and review.get("region") == REGION, "ROOT_REVIEW_AWS_SCOPE")
    need(review.get("key_prefix") == prefix and review.get("max_objects") == MAX_OBJECTS, "ROOT_REVIEW_OBJECT_SCOPE")
    need(type(review.get("max_script_seconds")) is int
         and review.get("max_script_seconds") == MAX_SCRIPT_SECONDS, "ROOT_REVIEW_DEADLINE")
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
    return {"schema": "runtime99-source-package-v6-s3-preservation-progress-v1", "status": "STARTED", "started_utc": now_utc(), "monotonic_origin_ns": time.monotonic_ns(), "profile": PROFILE, "region": REGION, "bucket": BUCKET, "expected_account": ACCOUNT, "expected_principal_arn": ARN, "campaign_id": "lambda-granular-v3-capture-r10", "schema_version": 6, "max_script_seconds": MAX_SCRIPT_SECONDS, "root_review_sha256": review_sha, "root_review_ref": {"path": REVIEW_REL, "bytes": review_row["bytes"], "sha256": review_row["sha256"]}, "uploader_ref": {"path": uploader_row["path"], "bytes": uploader_row["bytes"], "sha256": uploader_row["sha256"]}, "descriptor_sha256": local["descriptor_ref"]["sha256"], "manifest_sha256": local["manifest_ref"]["sha256"], "local_audit_sha256": local["audit_ref"]["sha256"], "archive_sha256": local["archive_ref"]["sha256"], "archive_bytes": local["archive_ref"]["bytes"], "source_freeze_sha256": local["source_freeze_sha256"], "build_manifest_sha256": local["build_manifest_sha256"], "local_member_count": local["member_count"], "parent_v5_member_count": local["parent_v5_member_count"], "parent_v5_closure_ref": local["parent_v5_closure_ref"], "raw_bytes": local["raw_bytes"], "proof_coverage": local["proof_coverage"], "object_plan": rows, "objects": [], "request_counts": {"conditional_put_attempts": 0, "complete_get_attempts": 0, "object_count": len(rows)}, "campaign_admission": False, "deployment_authorized": False, "dispatch_authorized": False, "scientific_qualification_reuse": False, "full_qualification_claim": False, "query_invoked": False, "native_recompiled_by_archiver": False, "lambda_invoked": False, "reserve_access": False, "history": []}


def execute(review_sha: str) -> dict:
    local = verify_local()
    review_raw = read_local(REVIEW_REL, MAX_REVIEW)
    review, rows = make_plan(review_raw, review_sha)
    proof_path = ROOT / PROOF_REL
    need(not proof_path.exists() and not proof_path.is_symlink(), "EXISTING_PROOF_RECONCILE_MANUALLY")
    state = make_state(review_sha, local, rows)
    state["monotonic_origin_ns"] = time.monotonic_ns()
    add_event(state, "STARTED", {"object_count": len(rows), "archive_sha256": ARCHIVE_SHA,
                                  "member_count": local["member_count"],
                                  "raw_bytes": local["raw_bytes"],
                                  "parent_v5_member_count": local["parent_v5_member_count"]})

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
                obj["archive_member_audit"] = {"status": "ALL_V6_ARCHIVE_MEMBERS_VERIFIED", "member_count": len(outer_audit), "raw_bytes": local_remote["raw_bytes"], "members": outer_audit}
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
    state["status"] = "FULL_REMOTE_V6_SOURCE_PACKAGE_AND_SIX_OBJECTS_VERIFIED"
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
