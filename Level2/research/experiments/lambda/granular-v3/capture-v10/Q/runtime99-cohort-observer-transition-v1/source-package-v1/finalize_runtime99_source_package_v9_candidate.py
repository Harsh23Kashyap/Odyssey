"""Offline V9 closure finalizer; consumes only locally retained full-GET proof."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import stat
import types
from pathlib import Path, PurePosixPath

CAP = Path(__file__).resolve().parents[3]
DIR = "Q/runtime99-cohort-observer-transition-v1/source-package-v1"
UPLOADER_REL = DIR + "/preserve_runtime99_source_package_v9_candidate.py"
WRITER_REL = DIR + "/prepare_runtime99_source_package_v9_candidate.py"
INPUT_REL = DIR + "/package-input-manifest-v1.json"
ARCHIVE_REL = DIR + "/runtime99-source-delta-v9-candidate.tar.gz"
MANIFEST_REL = DIR + "/manifest-v9-candidate.json"
AUDIT_REL = DIR + "/local-audit-v9-candidate.json"
DESCRIPTOR_REL = DIR + "/descriptor-v9-candidate.json"
REVIEW_REL = DIR + "/root-preservation-review-v1.json"
PROOF_REL = DIR + "/s3-preservation-progress-v1.json"
OUT_REL = DIR + "/remote-closure-v9-candidate.json"
BUCKET = "harsh-lambda-full-v1-356764711652"
ACCOUNT = "356764711652"
ARN = "arn:aws:iam::356764711652:user/harsh"
PROFILE = "edinburgh-shyam"
REGION = "us-west-1"
MAX_JSON = 4 * 1024 * 1024
MAX_ARCHIVE = 192 * 1024 * 1024
FALSE_FLAGS = ("campaign_admission", "deployment_authorized", "dispatch_authorized",
               "query_invoked", "lambda_invoked", "reserve_access", "full_qualification_claim")


class FinalizeError(ValueError):
    pass


def need(ok: bool, code: str) -> None:
    if not ok:
        raise FinalizeError(code)


def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def read(root: Path, rel: str, cap: int) -> bytes:
    p = PurePosixPath(rel)
    need(not p.is_absolute() and p.as_posix() == rel and ".." not in p.parts, "UNSAFE_PATH")
    at = root
    for i, part in enumerate(p.parts):
        at = at / part
        st = at.lstat()
        need(not stat.S_ISLNK(st.st_mode), "SYMLINK_REFUSED")
        if i < len(p.parts) - 1:
            need(stat.S_ISDIR(st.st_mode), "PARENT_NOT_DIRECTORY")
    need(stat.S_ISREG(st.st_mode) and st.st_size <= cap, "FILE_TYPE_OR_CAP")
    body = at.read_bytes()
    need(len(body) == st.st_size, "SHORT_READ")
    return body


def ref(rel: str, body: bytes) -> dict:
    return {"path": rel, "bytes": len(body), "sha256": sha(body)}


def obj(raw: bytes, name: str) -> dict:
    try:
        value = json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise FinalizeError("INVALID_JSON:" + name) from None
    need(isinstance(value, dict), "JSON_NOT_OBJECT:" + name)
    return value


def validate(root: Path = CAP) -> dict:
    uploader_raw = read(root, UPLOADER_REL, 2 * 1024 * 1024)
    module = types.ModuleType("_v9_uploader_finalizer_verified_bytes")
    module.__file__ = str(root / UPLOADER_REL)
    exec(compile(uploader_raw, module.__file__, "exec"), module.__dict__)
    local = module.verify_local_package(root)
    review_raw = read(root, REVIEW_REL, MAX_JSON)
    proof_raw = read(root, PROOF_REL, MAX_JSON)
    review, proof = obj(review_raw, "review"), obj(proof_raw, "progress")
    review_ref = ref(REVIEW_REL, review_raw)
    uploader_ref = ref(UPLOADER_REL, uploader_raw)
    review_doc, _, reviewed_plan = module.review_plan(root, local, sha(review_raw))
    need(review_doc == review and review.get("schema") == "runtime99-source-package-v9-s3-preservation-review-v1"
         and review.get("status") == "ROOT_APPROVED_RUNTIME99_V9_SOURCE_PACKAGE_S3_PRESERVATION_ONLY"
         and review.get("campaign_id") == "lambda-granular-v3-capture-r10", "REVIEW_STATE")
    need((review.get("profile"), review.get("region"), review.get("bucket"), review.get("account"),
          review.get("principal_arn")) == (PROFILE, REGION, BUCKET, ACCOUNT, ARN), "REVIEW_TARGET")
    need(review.get("package_input_manifest_ref") == local["input_manifest_ref"]
         and review.get("descriptor_ref") == local["descriptor_ref"]
         and review.get("uploader_ref") == uploader_ref, "REVIEW_BINDING")
    for flag in FALSE_FLAGS:
        need(review.get(flag) is False, "REVIEW_FLAG:" + flag)
    need(review.get("approved_object_refs") == [
        {"path": r["path"], "object_name": PurePosixPath(r["path"]).name,
         "bytes": r["bytes"], "sha256": r["sha256"]}
        for r in [local["archive_ref"], local["manifest_ref"], local["audit_ref"],
                  local["descriptor_ref"], uploader_ref]], "REVIEW_APPROVED_OBJECTS")
    need(proof.get("schema") == "runtime99-source-package-v9-s3-preservation-progress-v1"
         and proof.get("status") == "V9_SOURCE_PACKAGE_AND_FIVE_OBJECTS_FULL_GET_VERIFIED_NOT_FULL_QUALIFICATION"
         and proof.get("root_review_sha256") == sha(review_raw)
         and proof.get("root_preservation_review_ref") == review_ref
         and proof.get("uploader_ref") == uploader_ref
         and proof.get("input_manifest_ref") == local["input_manifest_ref"]
         and proof.get("archive_ref") == local["archive_ref"]
         and proof.get("source_manifest_ref") == local["manifest_ref"]
         and proof.get("source_local_audit_ref") == local["audit_ref"]
         and proof.get("source_descriptor_ref") == local["descriptor_ref"]
         and proof.get("source_freeze_sha256") == local["source_freeze_sha256"]
         and proof.get("build_manifest_sha256") == local["build_manifest_sha256"], "PROGRESS_BINDING")
    for flag in FALSE_FLAGS:
        need(proof.get(flag) is False, "PROGRESS_FLAG:" + flag)
    rows = proof.get("object_plan")
    objects = proof.get("objects")
    counts = proof.get("request_counts")
    expected_objects = [local["archive_ref"], local["manifest_ref"], local["audit_ref"],
                        local["descriptor_ref"], uploader_ref]
    need(isinstance(rows, list) and isinstance(objects, list) and len(rows) == len(objects) == 5,
         "OBJECT_COUNT")
    need(rows == reviewed_plan, "PROGRESS_REVIEWED_PLAN")
    need(isinstance(counts, dict) and counts.get("object_count") == 5
         and counts.get("complete_get_attempts") == 5
         and counts.get("conditional_put_attempts") == 5, "REQUEST_COUNTS")
    by_path = {o.get("path"): o for o in objects if isinstance(o, dict)}
    need(len(by_path) == 5, "OBJECT_DUPLICATE")
    reviewed_by_path = {row["path"]: row for row in reviewed_plan}
    need(set(by_path) == set(reviewed_by_path), "OBJECT_PATH_SET")
    for expected in expected_objects:
        row = by_path.get(expected["path"])
        planned = reviewed_by_path[expected["path"]]
        need(row is not None and row.get("bytes") == expected["bytes"]
             and row.get("sha256") == expected["sha256"]
             and row.get("key") == planned["key"]
             and row.get("object_name") == planned["object_name"]
             and row.get("status") == "FULL_GET_SHA256_VERIFIED"
             and row.get("conditional_put_attempts") == 1
             and row.get("complete_get_attempts") == 1, "OBJECT_BINDING:" + expected["path"])
        put, get = row.get("put"), row.get("get")
        need(isinstance(put, dict) and put.get("http_status") in (200, 201)
             and isinstance(put.get("request_id"), str) and put["request_id"], "PUT_RECEIPT")
        need(isinstance(get, dict) and get.get("http_status") == 200
             and isinstance(get.get("request_id"), str) and get["request_id"]
             and get.get("content_length") == expected["bytes"]
             and get.get("body_bytes") == expected["bytes"]
             and get.get("body_sha256") == expected["sha256"], "GET_RECEIPT")
        need(not put.get("version_id") or get.get("version_id") == put["version_id"], "VERSION_JOIN")
        need(not put.get("etag") or get.get("etag") == put["etag"], "ETAG_JOIN")
    audit = local["audit"]
    # The graph replay requires byte-for-byte equality with the local audit rows,
    # including their `kind` metadata, so carry the verified rows unchanged.
    member_audit = audit["members"]
    archive_obj = by_path[local["archive_ref"]["path"]]
    need(archive_obj.get("get", {}).get("body_sha256") == local["archive_ref"]["sha256"], "ARCHIVE_GET")
    need(counts["conditional_put_attempts"] == sum(o.get("conditional_put_attempts", 0) for o in objects)
         and counts["complete_get_attempts"] == sum(o.get("complete_get_attempts", 0) for o in objects),
         "REQUEST_COUNT_SUM")
    caller = proof.get("caller")
    need(isinstance(caller, dict) and caller.get("account") == ACCOUNT and caller.get("arn") == ARN
         and caller.get("http_status") == 200 and caller.get("request_id"), "CALLER_PROOF")
    return {"schema": "runtime99-source-package-v9-remote-closure-candidate-v1",
        "status": "V9_SOURCE_PACKAGE_AND_OBJECTS_FULL_GET_VERIFIED_NOT_FULL_QUALIFICATION",
        "campaign_id": "lambda-granular-v3-capture-r10", "schema_version": 9,
        "source_manifest_ref": local["manifest_ref"], "source_local_audit_ref": local["audit_ref"],
        "source_descriptor_ref": local["descriptor_ref"], "input_manifest_ref": local["input_manifest_ref"],
        "root_preservation_review_ref": review_ref, "uploader_ref": uploader_ref,
        "source_freeze_sha256": local["source_freeze_sha256"],
        "build_manifest_sha256": local["build_manifest_sha256"],
        "source_archive": {"path": local["archive_ref"]["path"], "bytes": local["archive_ref"]["bytes"],
            "sha256": local["archive_ref"]["sha256"], "bucket": BUCKET,
            "full_get_sha256_verified": True, "member_count": local["member_count"],
            "raw_bytes": local["raw_bytes"], "member_audit": member_audit},
        "member_count": local["member_count"], "raw_bytes": local["raw_bytes"],
        "objects": [{"path": x["path"], "object_name": x["object_name"], "key": x["key"],
            "bytes": x["bytes"], "sha256": x["sha256"], "status": x["status"],
            "put": x["put"], "get": x["get"]} for x in objects],
        "request_counts": counts, "caller": proof.get("caller"),
        "campaign_admission": False, "deployment_authorized": False, "dispatch_authorized": False,
        "query_invoked": False, "lambda_invoked": False, "reserve_access": False,
        "full_qualification_claim": False}


def finalize(root: Path = CAP) -> dict:
    closure = validate(root)
    target = root / OUT_REL
    need(not target.exists() and not target.is_symlink(), "CLOSURE_EXISTS_RECONCILE_MANUALLY")
    raw = (json.dumps(closure, sort_keys=True, indent=2) + "\n").encode()
    tmp = target.with_name(target.name + f".{os.getpid()}.tmp")
    with tmp.open("xb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(tmp, target)
    dfd = os.open(target.parent, os.O_RDONLY)
    try:
        os.fsync(dfd)
    finally:
        os.close(dfd)
    return {"path": OUT_REL, "bytes": len(raw), "sha256": sha(raw), "status": closure["status"]}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--validate-only", action="store_true")
    parser.add_argument("--finalize", action="store_true")
    args = parser.parse_args()
    need(args.validate_only != args.finalize, "CHOOSE_EXACTLY_ONE_MODE")
    value = validate() if args.validate_only else finalize()
    print(json.dumps(value, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
