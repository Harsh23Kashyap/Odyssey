"""Offline V8 S3 preservation closure finalizer, adapted to the actual proof schema.

The --validate-only path performs local reads and full binding checks without writing.
The --finalize path writes only the new Q closure after those same checks pass.
"""
from __future__ import annotations
import argparse, hashlib, json, os, stat, types
from pathlib import Path

CAP = Path(__file__).resolve().parents[3]
TOOLS_REL = "Q/runtime99-source-delta-v1/package-v8-preservation-candidate"
UPLOADER_REL = TOOLS_REL + "/preserve_runtime99_source_package_v8_candidate.py"
REVIEW_REL = TOOLS_REL + "/root-s3-preservation-review-v8.json"
PROOF_REL = TOOLS_REL + "/s3-preservation-proof-v8-candidate.json"
OUT_REL = TOOLS_REL + "/remote-closure-v8-candidate.json"
CAMPAIGN = "lambda-granular-v3-capture-r10"
BUCKET = "harsh-lambda-full-v1-356764711652"
ACCOUNT = "356764711652"
ARN = "arn:aws:iam::356764711652:user/harsh"
REGION = "us-west-1"
PROFILE = "edinburgh-shyam"
MAX_META = 2 * 1024 * 1024
MAX_UPLOADER = 2 * 1024 * 1024
FALSE_FLAGS = ("campaign_admission", "deployment_authorized", "dispatch_authorized",
               "scientific_qualification_reuse", "full_qualification_claim", "query_invoked",
               "lambda_invoked", "reserve_access", "native_recompiled_by_archiver")

class FinalizeError(ValueError):
    pass

def need(ok, code):
    if not ok: raise FinalizeError(code)

def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()

def read_rel(root: Path, rel: str, cap: int) -> bytes:
    p = Path(rel)
    need(not p.is_absolute() and ".." not in p.parts and "\\" not in rel and ":" not in rel, "UNSAFE_PATH")
    at = root
    for i, part in enumerate(p.parts):
        at = at / part
        st = at.lstat()
        need(not stat.S_ISLNK(st.st_mode), "SYMLINK_REFUSED")
        if i < len(p.parts)-1: need(stat.S_ISDIR(st.st_mode), "PARENT_NOT_DIRECTORY")
    need(stat.S_ISREG(st.st_mode) and st.st_size <= cap, "FILE_TYPE_OR_SIZE")
    body = at.read_bytes()
    need(len(body) == st.st_size, "SHORT_READ")
    return body

def ref(rel: str, raw: bytes) -> dict:
    return {"path": rel, "bytes": len(raw), "sha256": sha(raw)}

def import_uploader(root: Path):
    raw = read_rel(root, UPLOADER_REL, MAX_UPLOADER)
    name = "runtime99_v8_uploader_verified_bytes_v9"
    mod = types.ModuleType(name)
    mod.__file__ = str(root / UPLOADER_REL)
    exec(compile(raw, mod.__file__, "exec"), mod.__dict__)
    return mod, raw

def false_flags(doc: dict, label: str):
    for flag in FALSE_FLAGS:
        need(doc.get(flag) is False, f"{label}_FLAG:{flag}")

def validate_remote(root: Path, uploader, uploader_raw: bytes, local: dict,
                     review_raw: bytes, proof_raw: bytes) -> dict:
    review = json.loads(review_raw)
    proof = json.loads(proof_raw)
    review_sha = sha(review_raw)
    uploader_ref = ref(UPLOADER_REL, uploader_raw)
    review_ref = ref(REVIEW_REL, review_raw)
    need(review.get("schema") == "runtime99-source-package-v8-s3-preservation-review-v1"
         and review.get("status") == "ROOT_APPROVED_RUNTIME99_V8_SOURCE_PACKAGE_S3_PRESERVATION_ONLY"
         and review.get("campaign_id") == CAMPAIGN and review.get("schema_version") == 8,
         "REVIEW_STATE")
    need(review.get("profile") == PROFILE and review.get("region") == REGION
         and review.get("bucket") == BUCKET and review.get("account") == ACCOUNT
         and review.get("principal_arn") == ARN, "REVIEW_IDENTITY")
    need(review.get("source_freeze_sha256") == local["source_freeze_sha256"]
         and review.get("build_manifest_sha256") == local["build_manifest_sha256"], "REVIEW_SOURCE_BUILD_BINDING")
    need(review.get("descriptor_ref") == local["descriptor_ref"]
         and review.get("package_input_manifest_ref") == local["input_manifest_ref"]
         and review.get("uploader_ref") == uploader_ref, "REVIEW_LOCAL_REFS")
    false_flags(review, "REVIEW")
    need(review.get("max_objects") == 6 and type(review.get("max_script_seconds")) is int,
         "REVIEW_CAPS")

    need(proof.get("schema") == "runtime99-source-package-v8-s3-preservation-progress-v1"
         and proof.get("status") == "FULL_REMOTE_V8_SOURCE_PACKAGE_AND_SIX_OBJECTS_VERIFIED_NOT_QUALIFICATION"
         and proof.get("campaign_id") == CAMPAIGN and proof.get("schema_version") == 8,
         "PROOF_STATE")
    need(proof.get("root_review_sha256") == review_sha and proof.get("root_review_ref") == review_ref,
         "PROOF_REVIEW_BINDING")
    need(proof.get("uploader_ref") == uploader_ref
         and proof.get("descriptor_ref") == local["descriptor_ref"]
         and proof.get("manifest_ref") == local["manifest_ref"]
         and proof.get("local_audit_ref") == local["audit_ref"]
         and proof.get("input_manifest_ref") == local["input_manifest_ref"]
         and proof.get("archive_ref") == local["archive_ref"], "PROOF_LOCAL_REFS")
    # The actual progress proof has no top-level freeze/build fields. Those identities
    # are bound by the reviewed descriptor/input manifest and root review, and are
    # independently reconstructed by verify_local_package above.
    need(local["source_freeze_sha256"] == review["source_freeze_sha256"]
         and local["build_manifest_sha256"] == review["build_manifest_sha256"],
         "LOCAL_REVIEW_SOURCE_BUILD_BINDING")
    need(proof.get("profile") == PROFILE and proof.get("region") == REGION
         and proof.get("bucket") == BUCKET and proof.get("expected_account") == ACCOUNT
         and proof.get("expected_principal_arn") == ARN, "PROOF_TARGET")
    caller = proof.get("caller")
    need(isinstance(caller, dict) and caller.get("account") == ACCOUNT and caller.get("arn") == ARN
         and caller.get("http_status") == 200 and isinstance(caller.get("request_id"), str)
         and caller.get("request_id"), "PROOF_CALLER")
    false_flags(proof, "PROOF")

    # Reconstruct the reviewed six-object plan from exact on-disk review and package bytes.
    _, _, expected_plan, _ = uploader.review_plan(root, local, review_sha)
    plan = proof.get("object_plan")
    objects = proof.get("objects")
    counts = proof.get("request_counts")
    need(plan == expected_plan and isinstance(objects, list) and len(objects) == 6,
         "SIX_OBJECT_PLAN")
    need(isinstance(counts, dict) and counts.get("object_count") == 6
         and counts.get("complete_get_attempts") == 6
         and type(counts.get("conditional_put_attempts")) is int
         and 0 <= counts["conditional_put_attempts"] <= 6, "REQUEST_COUNT_BOUNDS")
    by_path = {o.get("path"): o for o in objects if isinstance(o, dict)}
    need(len(by_path) == 6 and set(by_path) == {r["path"] for r in plan}, "OBJECT_PATHS")
    for row in plan:
        obj = by_path[row["path"]]
        need(obj.get("key") == row["key"] and obj.get("object_name") == row["object_name"]
             and obj.get("bytes") == row["bytes"] and obj.get("sha256") == row["sha256"]
             and obj.get("status") == "FULL_GET_SHA256_VERIFIED", "OBJECT_IDENTITY:" + row["path"])
        need(obj.get("complete_get_attempts") == 1 and obj.get("conditional_put_attempts") in (0, 1),
             "OBJECT_ATTEMPTS:" + row["path"])
        get = obj.get("get") or {}
        need(get.get("http_status") == 200 and isinstance(get.get("request_id"), str)
             and get.get("request_id") and get.get("content_length") == row["bytes"]
             and get.get("body_bytes") == row["bytes"] and get.get("body_sha256") == row["sha256"]
             and get.get("etag"), "OBJECT_COMPLETE_GET:" + row["path"])
        put = obj.get("put") or {}
        head = obj.get("head") or {}
        expected_etag = put.get("etag") or head.get("etag")
        expected_version = put.get("version_id") or head.get("version_id")
        need(expected_etag is None or get.get("etag") == expected_etag, "OBJECT_ETAG_BINDING")
        need(expected_version is None or get.get("version_id") == expected_version, "OBJECT_VERSION_BINDING")
        if obj.get("conditional_put_attempts") == 1:
            need(isinstance(obj.get("put"), dict), "PUT_RECORD")
            if put.get("failed"):
                need((put.get("http_status") == 412 or put.get("error_code") in ("412", "PreconditionFailed"))
                     and head.get("reconciled_after_412") is True, "PUT_RECONCILIATION")
            else:
                need(put.get("http_status") == 200 and put.get("request_id"), "PUT_ACK")
    need(counts["complete_get_attempts"] == sum(o.get("complete_get_attempts", 0) for o in objects)
         and counts["conditional_put_attempts"] == sum(o.get("conditional_put_attempts", 0) for o in objects),
         "REQUEST_TOTALS")
    approved = [{k:r[k] for k in ("path", "object_name", "bytes", "sha256")}
                for r in plan if r["path"] != REVIEW_REL]
    need(review.get("approved_object_refs") == approved, "REVIEW_APPROVED_OBJECTS")

    archive_obj = by_path[local["archive_ref"]["path"]]
    remote_audit = archive_obj.get("archive_member_audit")
    need(isinstance(remote_audit, dict)
         and remote_audit.get("status") == "ALL_V8_MEMBERS_VERIFIED"
         and remote_audit.get("member_count") == local["member_count"]
         and remote_audit.get("raw_bytes") == local["raw_bytes"], "REMOTE_ARCHIVE_MEMBER_AUDIT")
    need(proof.get("member_count") == local["member_count"]
         and proof.get("raw_bytes") == local["raw_bytes"], "PROOF_MEMBER_TOTAL_JOIN")
    archive_get = archive_obj["get"]
    local_archive = read_rel(root, local["archive_ref"]["path"], uploader.MAX_ARCHIVE)
    need(len(local_archive) == local["archive_ref"]["bytes"]
         and sha(local_archive) == local["archive_ref"]["sha256"]
         and archive_get["body_sha256"] == sha(local_archive)
         and archive_get["body_bytes"] == len(local_archive), "ARCHIVE_FULL_GET_LOCAL_JOIN")
    members = local["members"]
    need(isinstance(members, list) and len(members) == local["member_count"]
         and all(m.get("verified") is True for m in members), "LOCAL_MEMBERS_VERIFIED")
    closure_member_audit = {
        "status": "ALL_V8_MEMBERS_VERIFIED_FROM_COMPLETE_GET_IDENTICAL_ARCHIVE_AND_LOCAL_AUDIT",
        "member_count": local["member_count"], "raw_bytes": local["raw_bytes"], "members": members,
        "local_audit_ref": local["audit_ref"],
    }
    result = {
        "schema": "runtime99-source-package-v8-remote-closure-candidate-v1",
        "schema_version": 8, "campaign_id": CAMPAIGN,
        "status": "V8_SOURCE_PACKAGE_AND_SIX_OBJECTS_FULL_GET_VERIFIED_NOT_FULL_QUALIFICATION",
        "source_freeze_sha256": local["source_freeze_sha256"],
        "build_manifest_sha256": local["build_manifest_sha256"],
        "input_manifest_ref": local["input_manifest_ref"], "source_descriptor_ref": local["descriptor_ref"],
        "source_manifest_ref": local["manifest_ref"], "source_local_audit_ref": local["audit_ref"],
        "uploader_ref": uploader_ref, "root_preservation_review_ref": review_ref,
        "source_archive": {"bytes": len(local_archive), "sha256": sha(local_archive), "bucket": BUCKET,
            "key": archive_obj["key"], "etag": archive_get["etag"], "version_id": archive_get.get("version_id"),
            "get_request_id": archive_get["request_id"], "full_get_sha256_verified": True,
            "member_count": local["member_count"], "raw_bytes": local["raw_bytes"],
            "member_audit": closure_member_audit},
        "member_count": local["member_count"], "raw_bytes": local["raw_bytes"], "members": members,
        "proof_coverage": local.get("proof_coverage"),
        "objects": [{"path":o["path"], "object_name":o["object_name"], "key":o["key"],
                     "bytes":o["bytes"], "sha256":o["sha256"], "head":o.get("head"),
                     "put":o.get("put"), "get":o["get"], "status":o["status"]} for o in objects],
        "request_counts": counts,
        "aws_identity": {"profile":PROFILE, "region":REGION, "account":ACCOUNT, "arn":ARN},
        "campaign_admission":False, "deployment_authorized":False, "dispatch_authorized":False,
        "scientific_qualification_reuse":False, "full_qualification_claim":False,
        "query_invoked":False, "lambda_invoked":False, "reserve_access":False,
        "native_recompiled_by_archiver":False,
    }
    return result

def validate_local(root: Path = CAP) -> dict:
    uploader, uploader_raw = import_uploader(root)
    local = uploader.verify_local_package(root)
    review_raw = read_rel(root, REVIEW_REL, 512 * 1024)
    proof_raw = read_rel(root, PROOF_REL, MAX_META)
    result = validate_remote(root, uploader, uploader_raw, local, review_raw, proof_raw)
    raw = (json.dumps(result, sort_keys=True, indent=2) + "\n").encode()
    need(len(raw) <= MAX_META, "CLOSURE_SIZE_CAP")
    return {"status": result["status"], "path": OUT_REL, "candidate_bytes": len(raw),
            "candidate_sha256": sha(raw), "member_count": result["member_count"],
            "full_get_objects": 6, "campaign_admission": False, "files_written": False,
            "network_used": False}

def finalize(root: Path = CAP) -> dict:
    out = root / OUT_REL
    need(not out.exists() and not out.is_symlink(), "OUTPUT_EXISTS_REFUSE_WITHOUT_MODIFICATION")
    # Validate fully before creating the exclusive output.
    validate_local(root)
    uploader, uploader_raw = import_uploader(root)
    local = uploader.verify_local_package(root)
    review_raw = read_rel(root, REVIEW_REL, 512 * 1024)
    proof_raw = read_rel(root, PROOF_REL, MAX_META)
    result = validate_remote(root, uploader, uploader_raw, local, review_raw, proof_raw)
    raw = (json.dumps(result, sort_keys=True, indent=2) + "\n").encode()
    with out.open("xb") as f:
        f.write(raw); f.flush(); os.fsync(f.fileno())
    return {"status":result["status"], "path":OUT_REL, "bytes":len(raw), "sha256":sha(raw),
            "member_count":result["member_count"], "full_get_objects":6,
            "campaign_admission":False, "files_written":True, "network_used":False}

def main() -> int:
    p=argparse.ArgumentParser(description=__doc__)
    mode=p.add_mutually_exclusive_group(required=True)
    mode.add_argument("--validate-only", action="store_true", help="read and verify actual local evidence without writing")
    mode.add_argument("--finalize", action="store_true", help="write the local Q closure after complete verified evidence exists")
    args=p.parse_args()
    try:
        if args.validate_only:
            print(json.dumps(validate_local(), sort_keys=True)); return 0
        print(json.dumps(finalize(), sort_keys=True)); return 0
    except (FinalizeError, OSError, ValueError, KeyError, TypeError) as exc:
        print(json.dumps({"status":"REFUSED", "error_code":str(exc), "network_used":False,
                          "files_written":False}, sort_keys=True)); return 2

if __name__ == "__main__": raise SystemExit(main())
