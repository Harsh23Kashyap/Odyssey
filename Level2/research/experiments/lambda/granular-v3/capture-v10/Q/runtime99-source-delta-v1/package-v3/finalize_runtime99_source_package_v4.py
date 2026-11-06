"""Offline finalizer for the reviewed runtime99 source package S3 readback.

The finalizer makes no network calls. It checks the exact root review, uploader
self-reference, six remote object readbacks, the full 33-member inner archive,
and all 35 strict source proof references before writing a closure record.
"""
from __future__ import annotations
import hashlib
import importlib.util
import json
import os
import stat
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
PACKAGE_REL = "Q/runtime99-source-delta-v1/package-v3"
UPLOADER_REL = PACKAGE_REL + "/preserve_runtime99_source_package_v1.py"
REVIEW_REL = PACKAGE_REL + "/root-s3-preservation-review-v1.json"
PROOF_REL = PACKAGE_REL + "/s3-preservation-proof-v1.json"
OUT = ROOT / "Q/runtime99-source-delta-v1/composite-remote-closure-v4.json"
BASE_CLOSURE_REL = "Q/source-seventeen-delta-v1/composite-remote-closure-v10.json"
BASE_CLOSURE_SHA = "1b71586b410396cb132b0d89d61b4154f59e3091534052467a5ba782793f2a5f"
BUCKET = "harsh-lambda-full-v1-356764711652"
ACCOUNT = "356764711652"
ARN = "arn:aws:iam::356764711652:user/harsh"
REGION = "us-west-1"
PROFILE = "edinburgh-shyam"
MAX_META = 4 * 1024 * 1024
MAX_PROOF = 4 * 1024 * 1024


def need(ok: bool, code: str) -> None:
    if not ok:
        raise ValueError(code)


def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def read(rel: str, cap: int) -> bytes:
    p = Path(rel)
    need(not p.is_absolute() and ".." not in p.parts and "\\" not in rel, "UNSAFE_PATH")
    at = ROOT
    for i, part in enumerate(p.parts):
        at = at / part
        st = at.lstat()
        need(not stat.S_ISLNK(st.st_mode) and (i == len(p.parts) - 1 or stat.S_ISDIR(st.st_mode)), "SYMLINK_OR_PATH_TYPE")
    need(stat.S_ISREG(st.st_mode) and st.st_size <= cap, "FILE_CAP_OR_TYPE")
    raw = at.read_bytes()
    need(len(raw) == st.st_size, "SHORT_READ")
    return raw


def load_uploader_module(path: Path):
    spec = importlib.util.spec_from_file_location("runtime99_source_package_uploader", path)
    need(spec is not None and spec.loader is not None, "UPLOADER_IMPORT")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main() -> int:
    need(not OUT.exists() and not OUT.is_symlink(), "OUTPUT_EXISTS")
    uploader_raw = read(UPLOADER_REL, 2 * 1024 * 1024)
    uploader_sha = sha(uploader_raw)
    review_raw = read(REVIEW_REL, 512 * 1024)
    review_sha = sha(review_raw)
    proof_raw = read(PROOF_REL, MAX_PROOF)
    proof = json.loads(proof_raw)
    review = json.loads(review_raw)
    descriptor_raw = read(PACKAGE_REL + "/descriptor-v3.json", MAX_META)
    descriptor = json.loads(descriptor_raw)
    manifest_raw = read(PACKAGE_REL + "/manifest-v3.json", MAX_META)
    manifest = json.loads(manifest_raw)
    audit_raw = read(PACKAGE_REL + "/local-audit-v3.json", MAX_META)
    audit = json.loads(audit_raw)
    module = load_uploader_module(ROOT / UPLOADER_REL)
    local = module.verify_local()
    need(review.get("status") == "ROOT_APPROVED_RUNTIME99_SOURCE_PACKAGE_S3_PRESERVATION_ONLY", "ROOT_REVIEW_STATUS")
    descriptor_ref = {"path": PACKAGE_REL + "/descriptor-v3.json", "bytes": len(descriptor_raw), "sha256": sha(descriptor_raw)}
    uploader_ref = {"path": UPLOADER_REL, "bytes": len(uploader_raw), "sha256": uploader_sha}
    need(review.get("descriptor_ref") == descriptor_ref and review.get("uploader_ref") == uploader_ref, "REVIEW_DESCRIPTOR_UPLOADER_BINDING")
    prefix = f"campaigns/lambda-granular-v3-capture-r10/qualification/runtime99-source-delta-v1/{descriptor['archive']['sha256']}/"
    need(review.get("bucket") == BUCKET and review.get("account") == ACCOUNT and review.get("principal_arn") == ARN and review.get("profile") == PROFILE and review.get("region") == REGION and review.get("key_prefix") == prefix and review.get("max_objects") == 6, "REVIEW_AWS_SCOPE")
    for flag in ("campaign_admission", "deployment_authorized", "dispatch_authorized", "full_qualification_claim", "lambda_invoked", "reserve_access"):
        need(review.get(flag) is False, "REVIEW_FLAG:" + flag)
    need(review.get("review_object_name") == Path(REVIEW_REL).name, "REVIEW_SIDECAR_NAME")
    need(proof.get("schema") == "runtime99-source-package-s3-preservation-progress-v1" and proof.get("status") == "FULL_REMOTE_SOURCE_PACKAGE_AND_SIX_OBJECTS_VERIFIED", "REMOTE_PROOF_STATUS")
    need(proof.get("root_review_sha256") == review_sha and proof.get("root_review_ref") == {"path": REVIEW_REL, "bytes": len(review_raw), "sha256": review_sha}, "PROOF_REVIEW_REF")
    need(proof.get("uploader_ref") == uploader_ref and proof.get("descriptor_sha256") == descriptor_ref["sha256"], "PROOF_UPLOADER_DESCRIPTOR_REF")
    need(proof.get("profile") == PROFILE and proof.get("region") == REGION and proof.get("bucket") == BUCKET and proof.get("expected_account") == ACCOUNT and proof.get("expected_principal_arn") == ARN, "PROOF_IDENTITY_SCOPE")
    caller = proof.get("caller", {})
    need(caller.get("account") == ACCOUNT and caller.get("arn") == ARN and caller.get("http_status") == 200 and isinstance(caller.get("request_id"), str) and caller.get("user_id") is not None, "PROOF_CALLER")
    need(proof.get("campaign_admission") is False and proof.get("deployment_authorized") is False and proof.get("dispatch_authorized") is False and proof.get("full_qualification_claim") is False and proof.get("lambda_invoked") is False and proof.get("reserve_access") is False, "PROOF_FLAGS")
    plan = proof.get("object_plan")
    objects = proof.get("objects")
    need(isinstance(plan, list) and isinstance(objects, list) and len(plan) == len(objects) == 6, "SIX_OBJECT_SET")
    need(len({r.get("key") for r in plan}) == 6 and all(r.get("key", "").startswith(prefix) for r in plan), "OBJECT_KEY_PREFIX")
    expected_local = {
        PACKAGE_REL + "/runtime99-source-delta-v3.tar.gz": (descriptor["archive"]["bytes"], descriptor["archive"]["sha256"]),
        PACKAGE_REL + "/manifest-v3.json": (len(manifest_raw), sha(manifest_raw)),
        PACKAGE_REL + "/local-audit-v3.json": (len(audit_raw), sha(audit_raw)),
        PACKAGE_REL + "/descriptor-v3.json": (len(descriptor_raw), sha(descriptor_raw)),
        REVIEW_REL: (len(review_raw), review_sha),
        UPLOADER_REL: (len(uploader_raw), uploader_sha),
    }
    need({r.get("path") for r in plan} == set(expected_local), "OBJECT_PLAN_LOCAL_PATH_SET")
    for row in plan:
        need((row.get("bytes"), row.get("sha256")) == expected_local[row["path"]] and row.get("expected_bucket_owner") == ACCOUNT, "OBJECT_PLAN_LOCAL_BODY_BINDING:" + row["path"])
    need(proof.get("request_counts", {}).get("object_count") == 6 and proof["request_counts"].get("complete_get_attempts") == 6 and 0 <= proof["request_counts"].get("conditional_put_attempts", -1) <= 6, "REQUEST_COUNTS")
    by_path = {row.get("path"): row for row in objects}
    need(len(by_path) == 6 and set(by_path) == {row.get("path") for row in plan}, "OBJECT_PATH_SET")
    for row in plan:
        got = by_path[row["path"]]
        need(got.get("status") == "FULL_GET_SHA256_VERIFIED" and got.get("key") == row["key"] and got.get("bytes") == row["bytes"] and got.get("sha256") == row["sha256"], "OBJECT_ROW_BINDING:" + row["path"])
        need(got.get("complete_get_attempts") == 1 and got.get("conditional_put_attempts") in (0, 1), "OBJECT_REQUEST_LIMIT:" + row["path"])
        need(got.get("head_attempts") in (1, 2), "OBJECT_HEAD_COUNT:" + row["path"])
        remote = got.get("get", {})
        need(remote.get("http_status") == 200 and isinstance(remote.get("request_id"), str) and remote.get("body_bytes") == row["bytes"] and remote.get("body_sha256") == row["sha256"], "OBJECT_GET_PROOF:" + row["path"])
        need(remote.get("etag") is not None and remote.get("version_id") == (got.get("put", {}) or {}).get("version_id", remote.get("version_id")), "OBJECT_GET_IDENTITY_HEADERS:" + row["path"])
        put = got.get("put")
        if got.get("conditional_put_attempts") == 1:
            need(isinstance(put, dict), "OBJECT_PUT_RECORD:" + row["path"])
            if put.get("failed") is True:
                need(put.get("http_status") == 412 or put.get("error_code") in ("412", "PreconditionFailed"), "OBJECT_PUT_FAILURE_CLASS:" + row["path"])
                need(got.get("head", {}).get("reconciled_after_412") is True, "OBJECT_412_RECONCILIATION:" + row["path"])
            else:
                need(put.get("http_status") == 200 and isinstance(put.get("request_id"), str), "OBJECT_PUT_STATUS:" + row["path"])
    need(proof["request_counts"]["conditional_put_attempts"] == sum(int(o.get("conditional_put_attempts", 0)) for o in objects), "CONDITIONAL_PUT_COUNT_TOTAL")
    need(proof["request_counts"]["complete_get_attempts"] == sum(int(o.get("complete_get_attempts", 0)) for o in objects), "COMPLETE_GET_COUNT_TOTAL")
    expected_nonreview = [{k: row[k] for k in ("path", "bytes", "sha256", "object_name")} for row in plan if row["path"] != REVIEW_REL]
    need(review.get("approved_object_refs") == expected_nonreview, "REVIEW_OBJECT_APPROVAL_SET")
    nested = proof.get("nested_member_audit")
    need(isinstance(nested, dict) and nested.get("status") == "ALL_33_NESTED_SOURCE_MEMBERS_VERIFIED" and nested.get("member_count") == 33, "NESTED_AUDIT_STATUS")
    need(nested.get("members") == local.get("nested_member_audit"), "NESTED_AUDIT_LOCAL_JOIN")
    need(proof.get("proof_coverage") == local.get("proof_coverage") and proof["proof_coverage"].get("strict_proof_ref_count") == 35, "STRICT_PROOF_COVERAGE_JOIN")
    need(proof.get("archive_sha256") == descriptor["archive"]["sha256"] and proof.get("archive_bytes") == descriptor["archive"]["bytes"], "ARCHIVE_PROOF_DESCRIPTOR_JOIN")
    need(proof.get("manifest_sha256") == descriptor["manifest"]["sha256"] and proof.get("local_audit_sha256") == descriptor["local_audit"]["sha256"], "SIDECAR_DESCRIPTOR_JOIN")
    base_raw = read(BASE_CLOSURE_REL, 256 * 1024)
    need(sha(base_raw) == BASE_CLOSURE_SHA, "BASE_CLOSURE_SHA")
    base = json.loads(base_raw)
    need(base.get("status") == "CURRENT_SOURCE_BUILD_BYTES_PRESERVED_AND_VERIFIED_NOT_CAMPAIGN_ADMISSION", "BASE_CLOSURE_STATUS")
    all_verified = all(o.get("status") == "FULL_GET_SHA256_VERIFIED" for o in objects)
    need(all_verified, "NOT_ALL_OBJECTS_FULL_GET_VERIFIED")
    result = {
        "schema": "runtime99-source-package-remote-closure-v4",
        "status": "SOURCE_PACKAGE_AND_SIX_SIDECARS_FULL_GET_VERIFIED_NOT_FULL_QUALIFICATION",
        "source_freeze_sha256": descriptor["source_freeze_sha256"],
        "build_manifest_sha256": descriptor["build_manifest_sha256"],
        "source_member_count": descriptor["source_member_count"],
        "changed_path_count": descriptor["changed_path_count"],
        "source_descriptor_ref": descriptor_ref,
        "source_manifest_ref": {"path": PACKAGE_REL + "/manifest-v3.json", "bytes": len(manifest_raw), "sha256": sha(manifest_raw)},
        "source_local_audit_ref": {"path": PACKAGE_REL + "/local-audit-v3.json", "bytes": len(audit_raw), "sha256": sha(audit_raw)},
        "uploader_ref": uploader_ref,
        "root_preservation_review_ref": {"path": REVIEW_REL, "bytes": len(review_raw), "sha256": review_sha},
        "root_preservation_review_candidate_objects_sha256": sha(json.dumps(expected_nonreview, sort_keys=True, separators=(",", ":")).encode()),
        "base_composite_closure_ref": {"path": BASE_CLOSURE_REL, "bytes": len(base_raw), "sha256": sha(base_raw)},
        "source_archive": {"bytes": descriptor["archive"]["bytes"], "sha256": descriptor["archive"]["sha256"], "bucket": BUCKET, "key": next(r["key"] for r in plan if r["path"].endswith(".tar.gz")), "etag": next(by_path[r["path"]]["get"]["etag"] for r in plan if r["path"].endswith(".tar.gz")), "version_id": next(by_path[r["path"]]["get"].get("version_id") for r in plan if r["path"].endswith(".tar.gz")), "get_request_id": next(by_path[r["path"]]["get"]["request_id"] for r in plan if r["path"].endswith(".tar.gz")), "full_get_sha256_verified": True, "nested_member_count": 33, "nested_member_audit": nested},
        "objects": [{"path": o["path"], "object_name": o["object_name"], "key": o["key"], "bytes": o["bytes"], "sha256": o["sha256"], "head": o.get("head"), "put": o.get("put"), "get": o["get"], "status": o["status"]} for o in objects],
        "strict_proof_coverage": local["proof_coverage"],
        "aws_identity": {"profile": PROFILE, "region": REGION, "account": ACCOUNT, "arn": ARN},
        "campaign_admission": False,
        "deployment_authorized": False,
        "full_qualification_claim": False,
        "native_recompiled_by_archiver": False,
        "lambda_invoked": False,
        "reserve_access": False,
    }
    output = (json.dumps(result, sort_keys=True, indent=2) + "\n").encode()
    with OUT.open("xb") as f:
        f.write(output)
        f.flush()
        os.fsync(f.fileno())
    print(json.dumps({"status": result["status"], "path": str(OUT.relative_to(ROOT)), "bytes": len(output), "sha256": sha(output), "nested_member_count": 33, "strict_proof_ref_count": 35}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
