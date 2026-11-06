"""Offline verifier/finalizer for the v4 source-delta S3 readback receipt.

Default behavior verifies only the local package. --finalize checks the local
root review and uploader receipt, then writes a local composite closure. It has
no AWS, GitHub, Lambda, deployment, or reserve-access code.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import stat
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
PACKAGE_REL = "Q/runtime99-source-delta-v1/package-v4-candidate"
UPLOADER_REL = PACKAGE_REL + "/preserve_runtime99_source_package_v4_candidate.py"
REVIEW_REL = PACKAGE_REL + "/root-s3-preservation-review-v4.json"
PROOF_REL = PACKAGE_REL + "/s3-preservation-proof-v4-candidate.json"
OUT = ROOT / "Q/runtime99-source-delta-v1/composite-remote-closure-v5-candidate.json"
BUCKET = "harsh-lambda-full-v1-356764711652"
ACCOUNT = "356764711652"
ARN = "arn:aws:iam::356764711652:user/harsh"
REGION = "us-west-1"
PROFILE = "edinburgh-shyam"
MAX_META = 2 * 1024 * 1024
MAX_PROOF = 2 * 1024 * 1024


def need(ok: bool, code: str) -> None:
    if not ok:
        raise ValueError(code)


def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def read(rel: str, cap: int) -> bytes:
    p = Path(rel)
    need(not p.is_absolute() and ".." not in p.parts and "\\" not in rel and ":" not in rel, "UNSAFE_PATH")
    at = ROOT
    for i, part in enumerate(p.parts):
        at = at / part
        st = at.lstat()
        need(not stat.S_ISLNK(st.st_mode) and (i == len(p.parts) - 1 or stat.S_ISDIR(st.st_mode)), "SYMLINK_OR_PATH_TYPE")
    need(stat.S_ISREG(st.st_mode) and st.st_size <= cap, "FILE_CAP_OR_TYPE")
    raw = at.read_bytes()
    need(len(raw) == st.st_size, "SHORT_READ")
    return raw


def load_uploader(path: Path):
    spec = importlib.util.spec_from_file_location("runtime99_source_package_v4_uploader", path)
    need(spec is not None and spec.loader is not None, "UPLOADER_IMPORT")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def finalize() -> dict:
    need(not OUT.exists() and not OUT.is_symlink(), "OUTPUT_EXISTS_REFUSE")
    uploader_raw = read(UPLOADER_REL, 2 * 1024 * 1024)
    uploader_sha = sha(uploader_raw)
    review_raw = read(REVIEW_REL, 512 * 1024)
    review_sha = sha(review_raw)
    proof_raw = read(PROOF_REL, MAX_PROOF)
    proof = json.loads(proof_raw)
    review = json.loads(review_raw)
    uploader = load_uploader(ROOT / UPLOADER_REL)
    local = uploader.verify_local()
    _review, expected_plan = uploader.make_plan(review_raw, review_sha)
    need(review.get("status") == "ROOT_APPROVED_RUNTIME99_V4_SOURCE_PACKAGE_S3_PRESERVATION_ONLY", "REVIEW_STATUS")
    need(review.get("campaign_id") == "lambda-granular-v3-runtime99-controller-allowlist-v21" and review.get("schema_version") == 4, "REVIEW_CAMPAIGN_SCHEMA")
    desc_ref = {"path": uploader.DESCRIPTOR_REL, "bytes": uploader.DESCRIPTOR_BYTES, "sha256": uploader.DESCRIPTOR_SHA}
    uploader_ref = {"path": UPLOADER_REL, "bytes": len(uploader_raw), "sha256": uploader_sha}
    need(review.get("descriptor_ref") == desc_ref and review.get("uploader_ref") == uploader_ref, "REVIEW_LOCAL_REFERENCES")
    need(proof.get("schema") == "runtime99-source-package-v4-s3-preservation-progress-v1" and proof.get("status") == "FULL_REMOTE_V4_SOURCE_PACKAGE_AND_SIX_OBJECTS_VERIFIED", "REMOTE_PROOF_STATUS")
    need(proof.get("campaign_id") == "lambda-granular-v3-runtime99-controller-allowlist-v21" and proof.get("schema_version") == 4, "REMOTE_PROOF_CAMPAIGN_SCHEMA")
    need(proof.get("root_review_sha256") == review_sha and proof.get("root_review_ref") == {"path": REVIEW_REL, "bytes": len(review_raw), "sha256": review_sha}, "PROOF_REVIEW_BINDING")
    need(proof.get("uploader_ref") == uploader_ref and proof.get("descriptor_sha256") == desc_ref["sha256"] and proof.get("manifest_sha256") == uploader.MANIFEST_SHA and proof.get("local_audit_sha256") == uploader.AUDIT_SHA, "PROOF_LOCAL_REFERENCE_BINDING")
    need(proof.get("profile") == PROFILE and proof.get("region") == REGION and proof.get("bucket") == BUCKET and proof.get("expected_account") == ACCOUNT and proof.get("expected_principal_arn") == ARN, "PROOF_IDENTITY_SCOPE")
    caller = proof.get("caller", {})
    need(caller.get("account") == ACCOUNT and caller.get("arn") == ARN and caller.get("http_status") == 200 and isinstance(caller.get("request_id"), str) and caller.get("user_id"), "PROOF_CALLER_IDENTITY")
    for flag in ("campaign_admission", "deployment_authorized", "dispatch_authorized", "full_qualification_claim", "lambda_invoked", "reserve_access"):
        need(proof.get(flag) is False, "PROOF_FLAG:" + flag)
    counts = proof.get("request_counts", {})
    plan, objects = proof.get("object_plan"), proof.get("objects")
    need(isinstance(plan, list) and isinstance(objects, list) and len(plan) == len(objects) == 6 and plan == expected_plan, "SIX_OBJECT_PLAN_BINDING")
    need(counts.get("object_count") == 6 and counts.get("complete_get_attempts") == 6 and 0 <= counts.get("conditional_put_attempts", -1) <= 6, "REQUEST_COUNT_BOUNDS")
    by_path = {o.get("path"): o for o in objects}
    need(len(by_path) == 6 and set(by_path) == {r["path"] for r in plan}, "OBJECT_PATH_SET")
    for row in plan:
        obj = by_path[row["path"]]
        need(obj.get("status") == "FULL_GET_SHA256_VERIFIED" and obj.get("key") == row["key"] and obj.get("bytes") == row["bytes"] and obj.get("sha256") == row["sha256"], "OBJECT_BINDING:" + row["path"])
        need(obj.get("complete_get_attempts") == 1 and obj.get("conditional_put_attempts") in (0, 1) and obj.get("head_attempts") in (1, 2), "OBJECT_REQUEST_LIMIT:" + row["path"])
        get = obj.get("get", {})
        need(get.get("http_status") == 200 and isinstance(get.get("request_id"), str) and get.get("content_length") == row["bytes"] and get.get("body_bytes") == row["bytes"] and get.get("body_sha256") == row["sha256"] and get.get("etag"), "OBJECT_COMPLETE_GET:" + row["path"])
        put = obj.get("put")
        head = obj.get("head") or {}
        expected_etag = (put or {}).get("etag") or head.get("etag")
        expected_version = (put or {}).get("version_id") or head.get("version_id")
        need((expected_etag is None or get.get("etag") == expected_etag) and (expected_version is None or get.get("version_id") == expected_version), "OBJECT_GET_HEAD_PUT_BINDING:" + row["path"])
        if obj.get("conditional_put_attempts") == 1:
            need(isinstance(put, dict), "OBJECT_PUT_RECORD:" + row["path"])
            if put.get("failed") is True:
                need(put.get("http_status") == 412 or put.get("error_code") in ("412", "PreconditionFailed"), "OBJECT_PUT_CONFLICT:" + row["path"])
                need(obj.get("head", {}).get("reconciled_after_412") is True, "OBJECT_PUT_CONFLICT_RECONCILED:" + row["path"])
            else:
                need(put.get("http_status") == 200 and isinstance(put.get("request_id"), str), "OBJECT_PUT_STATUS:" + row["path"])
    need(counts.get("conditional_put_attempts") == sum(int(o.get("conditional_put_attempts", 0)) for o in objects) and counts.get("complete_get_attempts") == sum(int(o.get("complete_get_attempts", 0)) for o in objects), "REQUEST_COUNT_TOTALS")
    approved = [{k: r[k] for k in ("path", "bytes", "sha256", "object_name")} for r in plan if r["path"] != REVIEW_REL]
    need(review.get("approved_object_refs") == approved, "REVIEW_OBJECT_APPROVAL_SET")
    archive_obj = next(o for o in objects if o["path"] == PACKAGE_REL + "/" + uploader.ARCHIVE_NAME)
    outer_audit = archive_obj.get("outer_member_audit", {})
    need(outer_audit.get("status") == "ALL_80_OUTER_SOURCE_MEMBERS_VERIFIED" and outer_audit.get("member_count") == 80 and outer_audit.get("members") == local.get("outer_member_audit"), "REMOTE_OUTER_MEMBER_AUDIT_JOIN")
    base_audit = archive_obj.get("v18_nested_member_audit", {})
    need(base_audit.get("status") == "ALL_33_NESTED_V18_BASE_MEMBERS_VERIFIED" and base_audit.get("member_count") == 33 and base_audit.get("members") == local.get("v18_nested_member_audit"), "REMOTE_V18_NESTED_AUDIT_JOIN")
    need(proof.get("proof_coverage") == local.get("proof_coverage") and proof["proof_coverage"].get("strict_proof_ref_count") == 35, "STRICT_PROOF_COVERAGE_JOIN")
    need(proof.get("local_member_count") == 80 and proof.get("fixture_logical_rows") == 57 and proof.get("fixture_unique_bodies") == 53 and proof.get("fixture_physical_unique_bytes") == 46044153, "PACKAGE_COUNTS_JOIN")
    need(proof.get("archive_sha256") == uploader.ARCHIVE_SHA and proof.get("archive_bytes") == uploader.ARCHIVE_BYTES, "ARCHIVE_PROOF_IDENTITY")

    archive_get = archive_obj["get"]
    result = {
        "schema": "runtime99-source-package-v4-remote-closure-candidate-v1",
        "schema_version": 4,
        "campaign_id": proof["campaign_id"],
        "status": "V4_SOURCE_PACKAGE_AND_SIX_OBJECTS_FULL_GET_VERIFIED_NOT_FULL_QUALIFICATION",
        "source_freeze_sha256": uploader.FREEZE_SHA,
        "build_manifest_sha256": uploader.BUILD_SHA,
        "source_member_count": 46004,
        "changed_path_count": 3,
        "source_descriptor_ref": desc_ref,
        "source_manifest_ref": {"path": uploader.MANIFEST_REL, "bytes": uploader.MANIFEST_BYTES, "sha256": uploader.MANIFEST_SHA},
        "source_local_audit_ref": {"path": uploader.AUDIT_REL, "bytes": uploader.AUDIT_BYTES, "sha256": uploader.AUDIT_SHA},
        "uploader_ref": uploader_ref,
        "root_preservation_review_ref": {"path": REVIEW_REL, "bytes": len(review_raw), "sha256": review_sha},
        "publication_terminal_ref": json.loads(uploader.read_local(uploader.MANIFEST_REL, MAX_META)).get("control", {}).get("publication_terminal"),
        "publication_result_ref": json.loads(uploader.read_local(uploader.MANIFEST_REL, MAX_META)).get("control", {}).get("publication_result"),
        "v18_inherited_source_archive": {"bytes": 2664811, "sha256": "49ec9aa65c52a7a1cbf8d99e3ea26152a9f5635ba9f7b62e0e5671a871f04329", "nested_member_count": 33, "nested_member_audit": local["v18_nested_member_audit"], "closure_ref": {"path": "Q/runtime99-source-delta-v1/composite-remote-closure-v4.json", "sha256": "5fb4f118e1285911e7be559ce786ed0ab46b9c0cc63a0e0425c614944e4b7667"}},
        "source_archive": {"bytes": uploader.ARCHIVE_BYTES, "sha256": uploader.ARCHIVE_SHA, "bucket": BUCKET, "key": archive_obj["key"], "etag": archive_get["etag"], "version_id": archive_get.get("version_id"), "get_request_id": archive_get["request_id"], "full_get_sha256_verified": True, "outer_member_count": 80, "outer_member_audit": outer_audit},
        "fixture_binding": {"logical_rows": 57, "unique_bodies": 53, "logical_bytes": 46100439, "physical_unique_bytes": 46044153},
        "objects": [{"path": o["path"], "object_name": o["object_name"], "key": o["key"], "bytes": o["bytes"], "sha256": o["sha256"], "head": o.get("head"), "put": o.get("put"), "get": o["get"], "status": o["status"]} for o in objects],
        "request_counts": counts,
        "strict_proof_coverage": local["proof_coverage"],
        "aws_identity": {"profile": PROFILE, "region": REGION, "account": ACCOUNT, "arn": ARN},
        "campaign_admission": False, "deployment_authorized": False,
        "full_qualification_claim": False, "native_recompiled_by_archiver": False,
        "lambda_invoked": False, "reserve_access": False,
    }
    output = (json.dumps(result, sort_keys=True, indent=2) + "\n").encode()
    need(len(output) <= MAX_PROOF, "CLOSURE_OUTPUT_CAP")
    with OUT.open("xb") as f:
        f.write(output)
        f.flush()
        os.fsync(f.fileno())
    return {"status": result["status"], "path": str(OUT.relative_to(ROOT)), "bytes": len(output), "sha256": sha(output), "outer_member_count": 80, "v18_nested_member_count": 33, "strict_proof_ref_count": 35}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--verify-local", action="store_true", help="verify package only; no remote proof required")
    mode.add_argument("--finalize", action="store_true", help="validate existing review/readback evidence and write local closure")
    args = ap.parse_args()
    uploader = load_uploader(ROOT / UPLOADER_REL)
    local = uploader.verify_local()
    if not args.finalize:
        print(json.dumps({k: local[k] for k in ("status", "descriptor_sha256", "manifest_sha256", "local_audit_sha256", "archive_bytes", "archive_sha256", "member_count", "proof_coverage", "fixture_logical_rows", "fixture_unique_bodies", "fixture_physical_unique_bytes", "campaign_admission", "deployment_authorized", "full_qualification_claim", "lambda_invoked")}, sort_keys=True))
        return 0
    review_path, proof_path = ROOT / REVIEW_REL, ROOT / PROOF_REL
    if not review_path.exists() or review_path.is_symlink() or not proof_path.exists() or proof_path.is_symlink():
        print(json.dumps({"status": "REFUSED", "error_code": "ROOT_REVIEW_OR_REMOTE_READBACK_PROOF_MISSING", "files_written": False, "network_used": False}, sort_keys=True))
        return 2
    print(json.dumps(finalize(), sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
