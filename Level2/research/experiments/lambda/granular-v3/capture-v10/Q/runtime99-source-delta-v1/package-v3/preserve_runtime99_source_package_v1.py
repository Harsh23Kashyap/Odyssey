"""Bounded preservation candidate for the actual runtime99 source package.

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
PACKAGE_REL = "Q/runtime99-source-delta-v1/package-v3"
DESCRIPTOR_REL = PACKAGE_REL + "/descriptor-v3.json"
MANIFEST_REL = PACKAGE_REL + "/manifest-v3.json"
AUDIT_REL = PACKAGE_REL + "/local-audit-v3.json"
REVIEW_REL = PACKAGE_REL + "/root-s3-preservation-review-v1.json"
PROOF_REL = PACKAGE_REL + "/s3-preservation-proof-v1.json"
ARCHIVE_SHA = "49ec9aa65c52a7a1cbf8d99e3ea26152a9f5635ba9f7b62e0e5671a871f04329"
ARCHIVE_BYTES = 2664811
DESCRIPTOR_SHA = "6c9e42b2015a41e99cac3bc3a06608f3e32cf6a7ecfdd953ed6010a2a9fcae87"
MANIFEST_SHA = "e59041d365099aae4698f133a7267d2eb3050e9b962c5db372e034fa39ec7eeb"
AUDIT_SHA = "e1a73f4e805ac005d4d32643ad48d61fab1f56d87f5ece5b8e9bd900793525cb"
FREEZE_SHA = "a4e62859da4a348e8545dea37e828e1d2c9d782ae6d436412480d91dfbb9672c"
BUILD_SHA = "49420951b6d9fc65386337fc03269bebefb1cc0ecadcc286d39e69635a63caf1"
STRICT_PROOF_SHA = "26ee807bdf677be03c20f50756bff8d961124d3fee547fdc8a7f7b4c9892d307"
STRICT_PROOF_PATH = "evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1/controller-runtime99-bridge-candidate-v1/wip-v18/strict-source-transition-result-v1.json"
EXPECTED_SOURCE_REVIEW_SHA = "258d2919d4b7bc94186d7eee7df0623e0ddedea575d234e3771bd079c33df51b"
EXPECTED_SOURCE_REVIEW_PATH = "evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1/controller-runtime99-bridge-candidate-v1/source-transition-root-review-v1.json"
ACCOUNT = "356764711652"
ARN = "arn:aws:iam::356764711652:user/harsh"
PROFILE = "edinburgh-shyam"
REGION = "us-west-1"
BUCKET = "harsh-lambda-full-v1-356764711652"
KEY_ROOT = "campaigns/lambda-granular-v3-capture-r10/qualification/runtime99-source-delta-v1"
MAX_ARCHIVE = 32 * 1024 * 1024
MAX_METADATA = 2 * 1024 * 1024
MAX_REVIEW = 512 * 1024
MAX_UPLOADER = 2 * 1024 * 1024
MAX_OBJECTS = 6
MAX_TOTAL_BYTES = 40 * 1024 * 1024
MAX_MEMBER_COUNT = 128
MAX_MEMBER_SIZE = 32 * 1024 * 1024
MAX_SCRIPT_SECONDS = 300
PROOF_CREATED_THIS_RUN = False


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
    need(len(archive_raw) <= MAX_ARCHIVE and digest_bytes(archive_raw) == ARCHIVE_SHA and len(archive_raw) == ARCHIVE_BYTES, "SOURCE_ARCHIVE_IDENTITY")
    expected_rows = audit.get("members")
    need(audit.get("status") == "ALL_MEMBERS_VERIFIED" and audit.get("member_count") == 33 and isinstance(expected_rows, list) and len(expected_rows) == 33, "INNER_AUDIT_SHAPE")
    expected = {}
    for row in expected_rows:
        name = row.get("archive_member")
        safe_tar_name(name)
        need(name not in expected, "DUPLICATE_LOCAL_AUDIT_MEMBER")
        need(type(row.get("bytes")) is int and 0 <= row["bytes"] <= MAX_MEMBER_SIZE, "INNER_AUDIT_MEMBER_SIZE")
        need(type(row.get("mode")) is int and 0 <= row["mode"] <= 0o777, "INNER_AUDIT_MEMBER_MODE")
        sha = row.get("sha256")
        need(isinstance(sha, str) and len(sha) == 64 and all(c in "0123456789abcdef" for c in sha), "INNER_AUDIT_MEMBER_SHA")
        expected[name] = row
    audit_rows = []
    with tarfile.open(fileobj=io.BytesIO(archive_raw), mode="r:gz") as tf:
        infos = tf.getmembers()
        names = [i.name for i in infos]
        for name in names:
            safe_tar_name(name)
        need(len(names) == len(set(names)) == len(expected) and set(names) == set(expected), "INNER_TAR_MEMBER_SET")
        for info in infos:
            row = expected[info.name]
            need(info.isfile() and not info.issym() and not info.islnk() and not info.isdev() and info.mode == row["mode"] and info.size == row["bytes"], "INNER_TAR_MEMBER_METADATA")
            stream = tf.extractfile(info)
            need(stream is not None, "INNER_TAR_MEMBER_STREAM")
            h = hashlib.sha256()
            total = 0
            while True:
                chunk = stream.read(64 * 1024)
                if not chunk:
                    break
                total += len(chunk)
                need(total <= row["bytes"], "INNER_TAR_MEMBER_OVERRUN")
                h.update(chunk)
            need(total == row["bytes"] and h.hexdigest() == row["sha256"], "INNER_TAR_MEMBER_HASH")
            audit_rows.append({"archive_member": info.name, "bytes": total, "mode": info.mode, "sha256": h.hexdigest(), "verified": True})
    need(len(audit_rows) == 33, "INNER_TAR_MEMBER_COUNT")
    return sorted(audit_rows, key=lambda r: r["archive_member"])


def verify_proof_coverage(archive_raw: bytes, manifest: dict, audit: dict) -> dict:
    control = manifest.get("control", {})
    inherited = control.get("inherited_remote_proof_refs", [])
    proof_rows = manifest.get("proof_members", [])
    need(isinstance(inherited, list) and isinstance(proof_rows, list), "PROOF_COVERAGE_INPUTS")
    inherited_by_id = {}
    for row in inherited:
        ident = (row.get("bytes"), row.get("sha256"))
        provenance = row.get("provenance", {})
        need(type(ident[0]) is int and isinstance(ident[1], str) and len(ident[1]) == 64, "INHERITED_REF_IDENTITY")
        need(provenance.get("all_members_verified") is True and provenance.get("nested_source_delta_members_verified") is True and provenance.get("base_composite_sha256") == "1b71586b410396cb132b0d89d61b4154f59e3091534052467a5ba782793f2a5f", "INHERITED_REF_PROVENANCE")
        inherited_by_id.setdefault(ident, []).append(row)
    embedded = {}
    with tarfile.open(fileobj=io.BytesIO(archive_raw), mode="r:gz") as tf:
        for info in tf.getmembers():
            if info.name.startswith("proofs/"):
                body = tf.extractfile(info).read(info.size + 1)
                need(len(body) == info.size, "PROOF_MEMBER_SHORT_READ")
                embedded[info.name.removeprefix("proofs/")] = {"bytes": len(body), "sha256": digest_bytes(body)}
            if info.name == "controls/evidence/source/freeze.json":
                body = tf.extractfile(info).read(info.size + 1)
                need(len(body) == info.size and digest_bytes(body) == FREEZE_SHA, "ARCHIVED_FREEZE_BODY")
                embedded["evidence/source/freeze.json"] = {"bytes": len(body), "sha256": digest_bytes(body)}
    strict = embedded.get(STRICT_PROOF_PATH)
    need(strict == {"bytes": 19015, "sha256": STRICT_PROOF_SHA}, "STRICT_TRANSITION_PROOF_MEMBER")
    with tarfile.open(fileobj=io.BytesIO(archive_raw), mode="r:gz") as tf:
        member = tf.extractfile("proofs/" + STRICT_PROOF_PATH)
        strict_doc = json.loads(member.read(19015 + 1))
    refs = strict_doc.get("binding", {}).get("proof_refs")
    need(isinstance(refs, list) and len(refs) == 35, "STRICT_PROOF_REF_COUNT")
    review_ref = strict_doc.get("binding", {}).get("source_review_ref")
    need(review_ref == {"path": EXPECTED_SOURCE_REVIEW_PATH, "bytes": 13216, "sha256": EXPECTED_SOURCE_REVIEW_SHA}, "STRICT_SOURCE_REVIEW_REF")
    need(embedded.get(review_ref["path"]) == {"bytes": review_ref["bytes"], "sha256": review_ref["sha256"]}, "SOURCE_REVIEW_BODY_COVERAGE")
    body_count = inherited_count = freeze_count = 0
    for ref in refs:
        need(isinstance(ref, dict) and type(ref.get("bytes")) is int and isinstance(ref.get("sha256"), str), "STRICT_PROOF_REF_SHAPE")
        ident = (ref["bytes"], ref["sha256"])
        if ref["path"] == "evidence/source/freeze.json":
            need(ref["sha256"] == FREEZE_SHA and embedded.get(ref["path"]) == {"bytes": ref["bytes"], "sha256": ref["sha256"]}, "STRICT_FREEZE_COVERAGE")
            freeze_count += 1
        elif ident in inherited_by_id:
            inherited_count += 1
        else:
            body_ref = embedded.get(ref["path"])
            need(body_ref == {"bytes": ref["bytes"], "sha256": ref["sha256"]}, "STRICT_PROOF_BODY_MISSING")
            body_count += 1
    need(body_count + inherited_count + freeze_count == 35 and freeze_count == 1, "STRICT_PROOF_COVERAGE_TOTAL")
    need(audit.get("raw_bytes") == sum(r["bytes"] for r in audit.get("members", [])), "INNER_AUDIT_RAW_BYTE_SUM")
    source_rows = manifest.get("source_inventory")
    need(isinstance(source_rows, list) and len(source_rows) == 12, "SOURCE_INVENTORY_COUNT")
    source_names = {r.get("source_path") for r in source_rows}
    need(source_names == set(control.get("changed_paths", [])) and len(source_names) == 12, "SOURCE_INVENTORY_PATHSET")
    outer_names = {r.get("archive_member") for r in audit["members"]}
    need({"source-delta/" + p for p in source_names} <= outer_names, "SOURCE_BODIES_MISSING_FROM_ARCHIVE")
    return {"status": "ALL_STRICT_PROOF_REFS_COVERED", "strict_proof_ref_count": len(refs), "new_body_ref_count": body_count, "inherited_remote_ref_count": inherited_count, "successor_freeze_ref_count": freeze_count}


def verify_local() -> dict:
    descriptor_raw = read_local(DESCRIPTOR_REL, MAX_METADATA)
    need(digest_bytes(descriptor_raw) == DESCRIPTOR_SHA, "DESCRIPTOR_SHA")
    descriptor = json.loads(descriptor_raw)
    need(descriptor.get("schema") == "runtime99-source-delta-descriptor-v3" and descriptor.get("status") == "LOCAL_SOURCE_DELTA_VERIFIED_PENDING_REVIEW_AND_REMOTE_READBACK", "DESCRIPTOR_SCHEMA_OR_STATE")
    need(descriptor.get("source_freeze_sha256") == FREEZE_SHA and descriptor.get("build_manifest_sha256") == BUILD_SHA and descriptor.get("source_member_count") == 46004 and descriptor.get("changed_path_count") == 12, "DESCRIPTOR_SOURCE_IDENTITY")
    manifest_raw = read_local(PACKAGE_REL + "/" + descriptor["manifest"]["path"], MAX_METADATA)
    audit_raw = read_local(PACKAGE_REL + "/" + descriptor["local_audit"]["path"], MAX_METADATA)
    need(len(manifest_raw) == descriptor["manifest"]["bytes"] and digest_bytes(manifest_raw) == MANIFEST_SHA == descriptor["manifest"]["sha256"], "MANIFEST_IDENTITY")
    need(len(audit_raw) == descriptor["local_audit"]["bytes"] and digest_bytes(audit_raw) == AUDIT_SHA == descriptor["local_audit"]["sha256"], "LOCAL_AUDIT_IDENTITY")
    manifest, audit = json.loads(manifest_raw), json.loads(audit_raw)
    need(manifest.get("schema") == "runtime99-source-delta-manifest-v3" and audit.get("schema") == "runtime99-source-delta-local-audit-v3", "PACKAGE_METADATA_SCHEMA")
    need(manifest.get("status") == "LOCAL_SOURCE_DELTA_VERIFIED_PENDING_REVIEW_AND_REMOTE_READBACK" and audit.get("status") == "ALL_MEMBERS_VERIFIED", "PACKAGE_METADATA_STATE")
    archive_raw = read_local(PACKAGE_REL + "/" + descriptor["archive"]["path"], MAX_ARCHIVE)
    need(len(archive_raw) == descriptor["archive"]["bytes"] == ARCHIVE_BYTES and digest_bytes(archive_raw) == descriptor["archive"]["sha256"] == ARCHIVE_SHA, "ARCHIVE_DESCRIPTOR_BINDING")
    need(audit.get("archive_bytes") == len(archive_raw) and audit.get("archive_sha256") == ARCHIVE_SHA and audit.get("manifest_sha256") == MANIFEST_SHA, "AUDIT_PACKAGE_BINDING")
    nested = archive_member_audit(archive_raw, audit)
    coverage = verify_proof_coverage(archive_raw, manifest, audit)
    return {"status": "LOCAL_SOURCE_PACKAGE_AND_33_MEMBERS_VERIFIED", "descriptor_sha256": DESCRIPTOR_SHA, "manifest_sha256": MANIFEST_SHA, "local_audit_sha256": AUDIT_SHA, "archive_bytes": len(archive_raw), "archive_sha256": ARCHIVE_SHA, "member_count": len(nested), "nested_member_audit": nested, "proof_coverage": coverage, "campaign_admission": False, "deployment_authorized": False, "full_qualification_claim": False, "lambda_invoked": False}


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
    need(review.get("status") == "ROOT_APPROVED_RUNTIME99_SOURCE_PACKAGE_S3_PRESERVATION_ONLY", "ROOT_REVIEW_STATUS")
    need(review.get("descriptor_ref") == descriptor_ref and descriptor_ref["sha256"] == DESCRIPTOR_SHA, "ROOT_REVIEW_DESCRIPTOR_REF")
    need(review.get("uploader_ref") == uploader_ref, "ROOT_REVIEW_UPLOADER_REF")
    need(review.get("bucket") == BUCKET and review.get("account") == ACCOUNT and review.get("principal_arn") == ARN and review.get("profile") == PROFILE and review.get("region") == REGION, "ROOT_REVIEW_AWS_SCOPE")
    need(review.get("key_prefix") == prefix and review.get("max_objects") == MAX_OBJECTS, "ROOT_REVIEW_OBJECT_SCOPE")
    for flag in ("campaign_admission", "deployment_authorized", "dispatch_authorized", "full_qualification_claim", "lambda_invoked", "reserve_access"):
        need(review.get(flag) is False, "ROOT_REVIEW_FLAG:" + flag)
    need(review.get("review_object_name") == Path(REVIEW_REL).name, "ROOT_REVIEW_SIDECAR_NAME")
    candidates = [
        (PACKAGE_REL + "/runtime99-source-delta-v3.tar.gz", MAX_ARCHIVE),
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
    return {"schema": "runtime99-source-package-s3-preservation-progress-v1", "status": "STARTED", "started_utc": now_utc(), "monotonic_origin_ns": time.monotonic_ns(), "profile": PROFILE, "region": REGION, "bucket": BUCKET, "expected_account": ACCOUNT, "expected_principal_arn": ARN, "root_review_sha256": review_sha, "root_review_ref": {"path": REVIEW_REL, "bytes": review_row["bytes"], "sha256": review_row["sha256"]}, "uploader_ref": {"path": uploader_row["path"], "bytes": uploader_row["bytes"], "sha256": uploader_row["sha256"]}, "descriptor_sha256": DESCRIPTOR_SHA, "manifest_sha256": MANIFEST_SHA, "local_audit_sha256": AUDIT_SHA, "archive_sha256": ARCHIVE_SHA, "archive_bytes": ARCHIVE_BYTES, "local_member_count": local["member_count"], "proof_coverage": local["proof_coverage"], "object_plan": rows, "objects": [], "request_counts": {"conditional_put_attempts": 0, "complete_get_attempts": 0, "object_count": len(rows)}, "campaign_admission": False, "deployment_authorized": False, "dispatch_authorized": False, "full_qualification_claim": False, "lambda_invoked": False, "reserve_access": False, "history": []}


def execute(review_sha: str) -> dict:
    local = verify_local()
    review_raw = read_local(REVIEW_REL, MAX_REVIEW)
    review, rows = make_plan(review_raw, review_sha)
    proof_path = ROOT / PROOF_REL
    need(not proof_path.exists() and not proof_path.is_symlink(), "EXISTING_PROOF_RECONCILE_MANUALLY")
    state = make_state(review_sha, local, rows)
    state["monotonic_origin_ns"] = time.monotonic_ns()
    add_event(state, "STARTED", {"object_count": len(rows), "archive_sha256": ARCHIVE_SHA, "member_count": 33})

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
            if row["path"].endswith(".tar.gz"):
                nested = archive_member_audit(body, json.loads(read_local(AUDIT_REL, MAX_METADATA)))
                obj["nested_member_audit"] = {"status": "ALL_33_NESTED_SOURCE_MEMBERS_VERIFIED", "member_count": len(nested), "members": nested}
            obj["status"] = "FULL_GET_SHA256_VERIFIED"
            add_event(state, "COMPLETE_GET_VERIFIED", {"object_name": row["object_name"], "body_bytes": length, "body_sha256": got_sha, "etag": obj["get"].get("etag"), "version_id": obj["get"].get("version_id")})
        except ClientError as exc:
            em = client_error_meta(exc)
            obj.setdefault("get", {}).update({**em, "failed": True})
            obj["status"] = "GET_FAILED"
            state["status"] = "FAILED"
            add_event(state, "COMPLETE_GET_FAILED", {"object_name": row["object_name"], **em})
            raise PreserveError("COMPLETE_GET_FAILED", type(exc).__name__)
        except PreserveError as exc:
            details = {"failed": True, "error_code": exc.code}
            if isinstance(exc, StreamFailure):
                details.update({"partial_body_bytes": exc.partial_bytes, "partial_body_sha256": exc.partial_sha256, "error_class": exc.error_class})
            obj.setdefault("get", {}).update(details)
            obj["status"] = "GET_BODY_VERIFICATION_FAILED"
            state["status"] = "FAILED"
            add_event(state, "COMPLETE_GET_BODY_FAILED", {"object_name": row["object_name"], "error_code": exc.code})
            raise
        except Exception as exc:
            obj.setdefault("get", {}).update({"failed": True, "error_class": type(exc).__name__})
            obj["status"] = "GET_BODY_FAILED"
            state["status"] = "FAILED"
            add_event(state, "COMPLETE_GET_BODY_FAILED", {"object_name": row["object_name"], "error_class": type(exc).__name__})
            raise PreserveError("COMPLETE_GET_BODY_FAILED", type(exc).__name__)

    need(all(o.get("status") == "FULL_GET_SHA256_VERIFIED" for o in state["objects"]), "OBJECT_COMPLETION_SET")
    need(state["request_counts"]["conditional_put_attempts"] <= MAX_OBJECTS and state["request_counts"]["complete_get_attempts"] == MAX_OBJECTS, "REQUEST_COUNT_BOUND")
    archive_obj = next(o for o in state["objects"] if o["path"].endswith(".tar.gz"))
    state["nested_member_audit"] = archive_obj["nested_member_audit"]
    state["status"] = "FULL_REMOTE_SOURCE_PACKAGE_AND_SIX_OBJECTS_VERIFIED"
    state["completed_utc"] = now_utc()
    add_event(state, "COMPLETE", {"object_count": len(state["objects"]), "nested_member_count": 33})
    return state


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--execute", action="store_true", help="perform the reviewed bounded S3 preservation")
    ap.add_argument("--root-review-sha256", help="exact local root review SHA required with --execute")
    args = ap.parse_args()
    if not args.execute:
        result = verify_local()
        print(json.dumps({k: result[k] for k in ("status", "descriptor_sha256", "manifest_sha256", "local_audit_sha256", "archive_bytes", "archive_sha256", "member_count", "proof_coverage", "campaign_admission", "deployment_authorized", "full_qualification_claim", "lambda_invoked")}, sort_keys=True))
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
        print(json.dumps({"status": state["status"], "object_count": len(state["objects"]), "conditional_put_attempts": state["request_counts"]["conditional_put_attempts"], "complete_get_attempts": state["request_counts"]["complete_get_attempts"], "archive_sha256": ARCHIVE_SHA, "nested_member_count": 33, "proof_path": PROOF_REL}, sort_keys=True))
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
