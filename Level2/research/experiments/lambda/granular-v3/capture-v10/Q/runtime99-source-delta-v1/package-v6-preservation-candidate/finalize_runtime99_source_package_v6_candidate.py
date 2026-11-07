"""Offline V6 source-package finalizer; never performs network operations."""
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
TOOLS_REL = "Q/runtime99-source-delta-v1/package-v6-preservation-candidate"
UPLOADER_REL = TOOLS_REL + "/preserve_runtime99_source_package_v6_candidate.py"
REVIEW_REL = TOOLS_REL + "/root-s3-preservation-review-v6.json"
PROOF_REL = TOOLS_REL + "/s3-preservation-proof-v6-candidate.json"
OUT_REL = "Q/runtime99-source-delta-v1/composite-remote-closure-v7-candidate.json"
BUCKET = "harsh-lambda-full-v1-356764711652"
ACCOUNT = "356764711652"
ARN = "arn:aws:iam::356764711652:user/harsh"
REGION = "us-west-1"
PROFILE = "edinburgh-shyam"
MAX_META = 2 * 1024 * 1024
MAX_REVIEW = 512 * 1024
MAX_PROOF = 2 * 1024 * 1024
MAX_SCRIPT_SECONDS = 1800
FALSE_FLAGS = ("campaign_admission", "deployment_authorized", "dispatch_authorized",
               "scientific_qualification_reuse", "full_qualification_claim", "query_invoked",
               "lambda_invoked", "reserve_access", "native_recompiled_by_archiver")


def need(ok: bool, code: str) -> None:
    if not ok:
        raise ValueError(code)


def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def verify_non_admission_flags(review: dict, proof: dict) -> None:
    for flag in FALSE_FLAGS:
        need(review.get(flag) is False and proof.get(flag) is False,
             "NON_ADMISSION_FLAG:" + flag)


def read(rel: str, cap: int) -> bytes:
    path = Path(rel)
    need(not path.is_absolute() and ".." not in path.parts and "\\" not in rel and ":" not in rel,
         "UNSAFE_PATH")
    at = ROOT
    for i, part in enumerate(path.parts):
        at = at / part
        info = at.lstat()
        need(not stat.S_ISLNK(info.st_mode)
             and (i == len(path.parts) - 1 or stat.S_ISDIR(info.st_mode)), "SYMLINK_OR_PATH_TYPE")
    need(stat.S_ISREG(info.st_mode) and info.st_size <= cap, "FILE_CAP_OR_TYPE")
    body = at.read_bytes()
    need(len(body) == info.st_size, "SHORT_READ")
    return body


def import_uploader():
    path = ROOT / UPLOADER_REL
    spec = importlib.util.spec_from_file_location("runtime99_source_package_v6_uploader", path)
    need(spec is not None and spec.loader is not None, "UPLOADER_IMPORT")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def finalize() -> dict:
    out = ROOT / OUT_REL
    need(not out.exists() and not out.is_symlink(), "OUTPUT_EXISTS_REFUSE_WITHOUT_MODIFICATION")
    uploader_raw = read(UPLOADER_REL, 2 * 1024 * 1024)
    uploader_sha = sha(uploader_raw)
    uploader = import_uploader()
    local = uploader.verify_local()
    review_raw = read(REVIEW_REL, MAX_REVIEW)
    review_sha = sha(review_raw)
    review, expected_plan = uploader.make_plan(review_raw, review_sha)
    proof_raw = read(PROOF_REL, MAX_PROOF)
    proof = json.loads(proof_raw)
    uploader_ref = {"path": UPLOADER_REL, "bytes": len(uploader_raw), "sha256": uploader_sha}
    need(review.get("schema") == "runtime99-source-package-v6-s3-preservation-review-v1"
         and review.get("status") == "ROOT_APPROVED_RUNTIME99_V6_SOURCE_PACKAGE_S3_PRESERVATION_ONLY"
         and review.get("campaign_id") == "lambda-granular-v3-capture-r10"
         and review.get("schema_version") == 6, "REVIEW_STATE")
    need(review.get("uploader_ref") == uploader_ref
         and review.get("descriptor_ref") == local["descriptor_ref"], "REVIEW_LOCAL_REFERENCES")
    need(type(review.get("max_script_seconds")) is int
         and review.get("max_script_seconds") == MAX_SCRIPT_SECONDS
         and proof.get("max_script_seconds") == MAX_SCRIPT_SECONDS, "REVIEW_DEADLINE_BINDING")
    need(proof.get("schema") == "runtime99-source-package-v6-s3-preservation-progress-v1"
         and proof.get("status") == "FULL_REMOTE_V6_SOURCE_PACKAGE_AND_SIX_OBJECTS_VERIFIED"
         and proof.get("campaign_id") == "lambda-granular-v3-capture-r10"
         and proof.get("schema_version") == 6, "REMOTE_PROOF_STATE")
    need(proof.get("root_review_sha256") == review_sha
         and proof.get("root_review_ref") == {"path": REVIEW_REL, "bytes": len(review_raw), "sha256": review_sha},
         "PROOF_REVIEW_BINDING")
    need(proof.get("uploader_ref") == uploader_ref
         and proof.get("descriptor_sha256") == local["descriptor_ref"]["sha256"]
         and proof.get("manifest_sha256") == local["manifest_ref"]["sha256"]
         and proof.get("local_audit_sha256") == local["audit_ref"]["sha256"]
         and proof.get("archive_sha256") == local["archive_ref"]["sha256"]
         and proof.get("archive_bytes") == local["archive_ref"]["bytes"], "PROOF_PACKAGE_BINDING")
    need(proof.get("source_freeze_sha256") == local["source_freeze_sha256"]
         and proof.get("build_manifest_sha256") == local["build_manifest_sha256"]
         and proof.get("parent_v5_closure_ref") == local["parent_v5_closure_ref"], "PROOF_SOURCE_BUILD_PARENT_BINDING")
    need(proof.get("profile") == PROFILE and proof.get("region") == REGION
         and proof.get("bucket") == BUCKET and proof.get("expected_account") == ACCOUNT
         and proof.get("expected_principal_arn") == ARN, "PROOF_AWS_SCOPE")
    caller = proof.get("caller", {})
    need(caller.get("account") == ACCOUNT and caller.get("arn") == ARN
         and caller.get("http_status") == 200 and isinstance(caller.get("request_id"), str)
         and caller.get("user_id"), "PROOF_CALLER")
    verify_non_admission_flags(review, proof)
    plan = proof.get("object_plan")
    objects = proof.get("objects")
    counts = proof.get("request_counts", {})
    need(isinstance(plan, list) and isinstance(objects, list) and len(plan) == len(objects) == 6
         and plan == expected_plan, "SIX_OBJECT_PLAN")
    need(counts.get("object_count") == 6 and counts.get("complete_get_attempts") == 6
         and type(counts.get("conditional_put_attempts")) is int
         and 0 <= counts["conditional_put_attempts"] <= 6, "REQUEST_COUNT_BOUNDS")
    by_path = {obj.get("path"): obj for obj in objects}
    need(len(by_path) == 6 and set(by_path) == {row["path"] for row in plan}, "OBJECT_PATH_SET")
    for row in plan:
        obj = by_path[row["path"]]
        need(obj.get("status") == "FULL_GET_SHA256_VERIFIED" and obj.get("key") == row["key"]
             and obj.get("bytes") == row["bytes"] and obj.get("sha256") == row["sha256"],
             "OBJECT_IDENTITY:" + row["path"])
        need(obj.get("complete_get_attempts") == 1
             and obj.get("conditional_put_attempts") in (0, 1)
             and obj.get("head_attempts") in (1, 2), "OBJECT_REQUEST_LIMIT:" + row["path"])
        get = obj.get("get", {})
        need(get.get("http_status") == 200 and isinstance(get.get("request_id"), str)
             and get.get("content_length") == row["bytes"] and get.get("body_bytes") == row["bytes"]
             and get.get("body_sha256") == row["sha256"] and get.get("etag"),
             "OBJECT_FULL_GET:" + row["path"])
        put = obj.get("put") or {}
        head = obj.get("head") or {}
        expected_etag = put.get("etag") or head.get("etag")
        expected_version = put.get("version_id") or head.get("version_id")
        need((expected_etag is None or get.get("etag") == expected_etag)
             and (expected_version is None or get.get("version_id") == expected_version),
             "OBJECT_VERSION_BINDING:" + row["path"])
        if obj.get("conditional_put_attempts") == 1:
            need(isinstance(obj.get("put"), dict), "PUT_RECORD:" + row["path"])
            if put.get("failed") is True:
                need(put.get("http_status") == 412 or put.get("error_code") in ("412", "PreconditionFailed"),
                     "PUT_CONFLICT:" + row["path"])
                need(head.get("reconciled_after_412") is True, "PUT_CONFLICT_RECONCILIATION:" + row["path"])
            else:
                need(put.get("http_status") == 200 and isinstance(put.get("request_id"), str),
                     "PUT_ACK:" + row["path"])
    need(counts.get("conditional_put_attempts") == sum(o.get("conditional_put_attempts", 0) for o in objects)
         and counts.get("complete_get_attempts") == sum(o.get("complete_get_attempts", 0) for o in objects),
         "REQUEST_TOTALS")
    approved = [{key: row[key] for key in ("path", "bytes", "sha256", "object_name")}
                for row in plan if row["path"] != REVIEW_REL]
    need(review.get("approved_object_refs") == approved, "REVIEW_APPROVED_OBJECTS")
    archive_row = next(obj for obj in objects if obj["path"] == local["archive_ref"]["path"])
    remote_audit = archive_row.get("archive_member_audit", {})
    need(remote_audit.get("status") == "ALL_V6_ARCHIVE_MEMBERS_VERIFIED"
         and remote_audit.get("member_count") == local["member_count"]
         and remote_audit.get("raw_bytes") == local["raw_bytes"]
         and remote_audit.get("members") == local["members"], "REMOTE_MEMBER_AUDIT_JOIN")
    need(proof.get("archive_member_audit") == remote_audit, "TOP_LEVEL_MEMBER_AUDIT_JOIN")
    need(proof.get("proof_coverage") == local["proof_coverage"], "PROOF_COVERAGE_JOIN")

    archive_get = archive_row["get"]
    result = {
        "schema": "runtime99-source-package-v6-remote-closure-candidate-v1",
        "schema_version": 6,
        "campaign_id": proof["campaign_id"],
        "status": "V6_SOURCE_PACKAGE_AND_SIX_OBJECTS_FULL_GET_VERIFIED_NOT_FULL_QUALIFICATION",
        "source_freeze_sha256": local["source_freeze_sha256"],
        "build_manifest_sha256": local["build_manifest_sha256"],
        "input_manifest_ref": local["input_manifest_ref"],
        "source_descriptor_ref": local["descriptor_ref"],
        "source_manifest_ref": local["manifest_ref"],
        "source_local_audit_ref": local["audit_ref"],
        "uploader_ref": uploader_ref,
        "root_preservation_review_ref": {"path": REVIEW_REL, "bytes": len(review_raw), "sha256": review_sha},
        "source_archive": {"bytes": local["archive_ref"]["bytes"],
                           "sha256": local["archive_ref"]["sha256"], "bucket": BUCKET,
                           "key": archive_row["key"], "etag": archive_get["etag"],
                           "version_id": archive_get.get("version_id"),
                           "get_request_id": archive_get["request_id"],
                           "full_get_sha256_verified": True,
                           "member_count": local["member_count"],
                           "raw_bytes": local["raw_bytes"],
                           "member_audit": remote_audit},
        "parent_v5_closure_ref": local["parent_v5_closure_ref"],
        "parent_v5_member_count": local["parent_v5_member_count"],
        "member_count": local["member_count"], "raw_bytes": local["raw_bytes"],
        "members": local["members"], "proof_coverage": local["proof_coverage"],
        "objects": [{"path": obj["path"], "object_name": obj["object_name"], "key": obj["key"],
                     "bytes": obj["bytes"], "sha256": obj["sha256"], "head": obj.get("head"),
                     "put": obj.get("put"), "get": obj["get"], "status": obj["status"]}
                    for obj in objects],
        "request_counts": counts,
        "aws_identity": {"profile": PROFILE, "region": REGION, "account": ACCOUNT, "arn": ARN},
        "campaign_admission": False, "deployment_authorized": False,
        "dispatch_authorized": False, "scientific_qualification_reuse": False,
        "full_qualification_claim": False, "query_invoked": False,
        "native_recompiled_by_archiver": False, "lambda_invoked": False,
        "reserve_access": False,
    }
    body = (json.dumps(result, sort_keys=True, indent=2) + "\n").encode()
    need(len(body) <= MAX_PROOF, "CLOSURE_SIZE_CAP")
    with out.open("xb") as stream:
        stream.write(body)
        stream.flush()
        os.fsync(stream.fileno())
    return {"status": result["status"], "path": OUT_REL, "bytes": len(body),
            "sha256": sha(body), "member_count": local["member_count"],
            "full_get_objects": 6, "campaign_admission": False}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--verify-local", action="store_true")
    mode.add_argument("--finalize", action="store_true")
    args = parser.parse_args()
    if args.verify_local:
        uploader = import_uploader()
        result = uploader.verify_local()
        print(json.dumps(result, sort_keys=True))
        return 0
    if not (ROOT / REVIEW_REL).is_file() or not (ROOT / PROOF_REL).is_file():
        print(json.dumps({"status": "REFUSED", "error_code": "ROOT_REVIEW_OR_READBACK_MISSING",
                          "files_written": False, "network_used": False}, sort_keys=True))
        return 2
    print(json.dumps(finalize(), sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
