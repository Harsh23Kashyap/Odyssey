#!/usr/bin/env python3
"""Bounded S3 preservation for the root-reviewed V9 source package.

Default execution is local verification only. Cloud use requires an exact root
review SHA, uses conditional create-only PUTs, and fully streams one GET for
each of five approved objects. This tool does not change canonical source,
build metadata, deployment state, or qualification gates.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import stat
import tarfile
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath

CAP = Path(__file__).resolve().parents[3]
DIR = "Q/runtime99-cohort-observer-transition-v1/source-package-v1"
INPUT_REL = DIR + "/package-input-manifest-v1.json"
ARCHIVE_REL = DIR + "/runtime99-source-delta-v9-candidate.tar.gz"
MANIFEST_REL = DIR + "/manifest-v9-candidate.json"
AUDIT_REL = DIR + "/local-audit-v9-candidate.json"
DESCRIPTOR_REL = DIR + "/descriptor-v9-candidate.json"
REVIEW_REL = DIR + "/root-preservation-review-v1.json"
PROOF_REL = DIR + "/s3-preservation-progress-v1.json"
CLOSURE_REL = DIR + "/remote-closure-v9-candidate.json"
UPLOADER_REL = DIR + "/preserve_runtime99_source_package_v9_candidate.py"
UPLOADER_MEMBER = "proofs/v9-preservation/preserve_runtime99_source_package_v9_candidate.py"
ACCOUNT = "356764711652"
ARN = "arn:aws:iam::356764711652:user/harsh"
PROFILE = "edinburgh-shyam"
REGION = "us-west-1"
BUCKET = "harsh-lambda-full-v1-356764711652"
KEY_ROOT = "campaigns/lambda-granular-v3-capture-r10/qualification/runtime99-cohort-observer-transition-v1/v9"
CAMPAIGN = "lambda-granular-v3-capture-r10"
MAX_ARCHIVE = 192 * 1024 * 1024
MAX_JSON = 4 * 1024 * 1024
MAX_UPLOADER = 2 * 1024 * 1024
MAX_OBJECTS = 5
MAX_TOTAL_BYTES = 200 * 1024 * 1024
MAX_RAW_BYTES = 384 * 1024 * 1024
MAX_MEMBER_COUNT = 384
MAX_MEMBER_BYTES = 256 * 1024 * 1024
MAX_SCRIPT_SECONDS = 3600
FALSE_FLAGS = ("campaign_admission", "deployment_authorized", "dispatch_authorized",
               "query_invoked", "reserve_access", "lambda_invoked", "full_qualification_claim")


class PreserveError(ValueError):
    pass


def need(ok: bool, code: str) -> None:
    if not ok:
        raise PreserveError(code)


def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def read_rel(root: Path, rel: str, cap: int) -> bytes:
    p = PurePosixPath(rel)
    need(not p.is_absolute() and p.as_posix() == rel and ".." not in p.parts and "\\" not in rel,
         "UNSAFE_PATH")
    at = root
    for i, part in enumerate(p.parts):
        at = at / part
        st = at.lstat()
        need(not stat.S_ISLNK(st.st_mode), "SYMLINK_REFUSED")
        if i < len(p.parts) - 1:
            need(stat.S_ISDIR(st.st_mode), "PARENT_NOT_DIRECTORY")
    need(stat.S_ISREG(st.st_mode) and st.st_size <= cap, "FILE_TYPE_OR_CAP")
    body = at.read_bytes()
    after = at.lstat()
    need(len(body) == st.st_size and (st.st_dev, st.st_ino, st.st_mtime_ns) ==
         (after.st_dev, after.st_ino, after.st_mtime_ns), "FILE_CHANGED")
    return body


def ref(root: Path, rel: str, cap: int) -> tuple[dict, bytes]:
    body = read_rel(root, rel, cap)
    return {"path": rel, "bytes": len(body), "sha256": sha(body)}, body


def json_obj(raw: bytes, name: str) -> dict:
    try:
        obj = json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise PreserveError("INVALID_JSON:" + name) from None
    need(isinstance(obj, dict), "JSON_NOT_OBJECT:" + name)
    return obj


def verify_local_package(root: Path = CAP) -> dict:
    """Revalidate exact local metadata and every tar member before upload."""
    writer_rel = DIR + "/prepare_runtime99_source_package_v9_candidate.py"
    writer_raw = read_rel(root, writer_rel, MAX_UPLOADER)
    need(len(writer_raw) > 0, "PACKAGE_WRITER_MISSING")
    refs = {}
    for key, rel, cap in (("input_manifest_ref", INPUT_REL, MAX_JSON),
                          ("archive_ref", ARCHIVE_REL, MAX_ARCHIVE),
                          ("manifest_ref", MANIFEST_REL, MAX_JSON),
                          ("audit_ref", AUDIT_REL, MAX_JSON),
                          ("descriptor_ref", DESCRIPTOR_REL, MAX_JSON)):
        refs[key], _ = ref(root, rel, cap)
    manifest = json_obj(read_rel(root, MANIFEST_REL, MAX_JSON), "manifest")
    audit = json_obj(read_rel(root, AUDIT_REL, MAX_JSON), "audit")
    descriptor = json_obj(read_rel(root, DESCRIPTOR_REL, MAX_JSON), "descriptor")
    input_doc = json_obj(read_rel(root, INPUT_REL, MAX_JSON), "input")
    need(manifest.get("schema") == "runtime99-source-delta-v9-manifest-v1"
         and manifest.get("status") == "LOCAL_ONLY_UNPUBLISHED_CANDIDATE_NOT_ADMISSION"
         and input_doc.get("schema") == "runtime99-source-delta-v9-input-manifest-v1"
         and input_doc.get("status") == "ROOT_REVIEWED_SOURCE_PACKAGE_INPUTS_V9_NOT_ADMISSION",
         "PACKAGE_STATE")
    need(descriptor.get("archive") == refs["archive_ref"]
         and audit.get("archive") == refs["archive_ref"]
         and manifest.get("archive") == refs["archive_ref"]
         and manifest.get("input_manifest_ref") == refs["input_manifest_ref"], "PACKAGE_REF_JOIN")
    for doc in (manifest, input_doc):
        for flag in FALSE_FLAGS:
            if flag in doc:
                need(doc[flag] is False, "PACKAGE_AUTHORITY_FLAG:" + flag)
    members = audit.get("members")
    need(isinstance(members, list) and len(members) == audit.get("member_count")
         and 0 < len(members) <= 384, "AUDIT_MEMBER_COUNT")
    archive_path = root / ARCHIVE_REL
    expected = {}
    raw_total = 0
    for row in members:
        need(isinstance(row, dict) and set(row) >= {"archive_member", "bytes", "mode", "sha256"}, "AUDIT_ROW")
        name = row["archive_member"]
        p = PurePosixPath(name)
        need(isinstance(name, str) and p.as_posix() == name and not p.is_absolute()
             and ".." not in p.parts and name not in expected and type(row["bytes"]) is int
             and 0 <= row["bytes"] <= 256 * 1024 * 1024 and type(row["mode"]) is int
             and 0 <= row["mode"] <= 0o777 and isinstance(row["sha256"], str)
             and len(row["sha256"]) == 64, "AUDIT_ROW_INVALID")
        expected[name] = row
        raw_total += row["bytes"]
        need(raw_total <= 384 * 1024 * 1024, "AUDIT_RAW_CAP")
    need(audit.get("raw_bytes") == raw_total and manifest.get("raw_bytes") == raw_total
         and manifest.get("member_count") == len(members), "AUDIT_TOTAL_JOIN")
    seen = set()
    try:
        with tarfile.open(archive_path, mode="r:gz") as archive:
            infos = archive.getmembers()
            need(len(infos) == len(expected), "TAR_MEMBER_COUNT")
            for info in infos:
                name = info.name
                row = expected.get(name)
                need(row is not None and name not in seen and info.isfile() and not info.issym()
                     and not info.islnk() and not info.isdev() and info.size == row["bytes"]
                     and stat.S_IMODE(info.mode) == row["mode"], "TAR_MEMBER_METADATA")
                stream = archive.extractfile(info)
                need(stream is not None, "TAR_MEMBER_STREAM")
                digest, size = hashlib.sha256(), 0
                while True:
                    chunk = stream.read(1024 * 1024)
                    if not chunk:
                        break
                    size += len(chunk)
                    need(size <= row["bytes"], "TAR_MEMBER_OVERRUN")
                    digest.update(chunk)
                need(size == row["bytes"] and digest.hexdigest() == row["sha256"], "TAR_MEMBER_HASH")
                seen.add(name)
    except (OSError, tarfile.TarError, EOFError):
        raise PreserveError("ARCHIVE_INVALID") from None
    need(seen == set(expected), "TAR_MEMBER_SET")
    source_freeze = manifest.get("successor_source_freeze_ref")
    build = manifest.get("successor_build_candidate_ref")
    need(isinstance(source_freeze, dict) and isinstance(build, dict)
         and source_freeze.get("sha256") and build.get("sha256"), "FREEZE_BUILD_REFS")
    native = manifest.get("native_artifact_refs")
    need(isinstance(native, list) and len(native) == 5, "NATIVE_ARTIFACT_COUNT")
    by_name = expected
    roles = set()
    for row in native:
        need(isinstance(row, dict) and isinstance(row.get("role"), str)
             and row["role"] not in roles and isinstance(row.get("ref"), dict), "NATIVE_ROW")
        roles.add(row["role"])
        nref = row["ref"]
        local_ref, local_body = ref(root, nref.get("path"), MAX_ARCHIVE)
        need(local_ref == nref, "NATIVE_LOCAL_REF")
        member = by_name.get(row.get("archive_member"))
        need(member is not None and member["bytes"] == len(local_body)
             and member["sha256"] == sha(local_body) and member["mode"] == row.get("mode"),
             "NATIVE_MEMBER_BINDING")
    need(roles == {"worker_package", "telemetry_layer", "worker_elf", "helper_elf", "launcher_elf"},
         "NATIVE_ROLE_SET")
    evidence = input_doc.get("additional_evidence_refs")
    uploader_rows = [row for row in evidence if isinstance(row, dict)
        and row.get("ref") == ref(root, UPLOADER_REL, MAX_UPLOADER)[0]
        and row.get("archive_member") == UPLOADER_MEMBER] if isinstance(evidence, list) else []
    uploader_member = by_name.get(UPLOADER_MEMBER)
    uploader_raw = read_rel(root, UPLOADER_REL, MAX_UPLOADER)
    need(len(uploader_rows) == 1 and uploader_member is not None
         and uploader_member["bytes"] == len(uploader_raw)
         and uploader_member["sha256"] == sha(uploader_raw), "UPLOADER_ARCHIVE_BINDING")
    return {**refs, "manifest": manifest, "audit": audit, "descriptor": descriptor,
            "input": input_doc, "source_freeze_sha256": source_freeze["sha256"],
            "build_manifest_sha256": build["sha256"], "members": members,
            "member_count": len(members), "raw_bytes": audit.get("raw_bytes")}


def review_plan(root: Path, local: dict, expected_sha: str) -> tuple[dict, bytes, list[dict]]:
    raw = read_rel(root, REVIEW_REL, MAX_JSON)
    need(sha(raw) == expected_sha, "ROOT_REVIEW_SHA_MISMATCH")
    review = json_obj(raw, "review")
    uploader_ref, _ = ref(root, UPLOADER_REL, MAX_UPLOADER)
    need(review.get("schema") == "runtime99-source-package-v9-s3-preservation-review-v1"
         and review.get("status") == "ROOT_APPROVED_RUNTIME99_V9_SOURCE_PACKAGE_S3_PRESERVATION_ONLY"
         and review.get("campaign_id") == CAMPAIGN, "REVIEW_STATE")
    need((review.get("profile"), review.get("region"), review.get("bucket"), review.get("account"),
          review.get("principal_arn")) == (PROFILE, REGION, BUCKET, ACCOUNT, ARN), "REVIEW_TARGET")
    need(review.get("package_input_manifest_ref") == local["input_manifest_ref"]
         and review.get("descriptor_ref") == local["descriptor_ref"]
         and review.get("uploader_ref") == uploader_ref, "REVIEW_LOCAL_BINDING")
    for flag in FALSE_FLAGS:
        need(review.get(flag) is False, "REVIEW_FLAG:" + flag)
    need(review.get("max_objects") == MAX_OBJECTS and review.get("max_script_seconds") == MAX_SCRIPT_SECONDS,
         "REVIEW_CAPS")
    need(review.get("max_archive_bytes") == MAX_ARCHIVE
         and review.get("max_total_bytes") == MAX_TOTAL_BYTES
         and review.get("max_raw_bytes") == MAX_RAW_BYTES
         and review.get("max_member_count") == local["member_count"]
         and review.get("max_member_bytes") == MAX_MEMBER_BYTES, "REVIEW_PACKAGE_BOUNDS")
    cost_ref = review.get("cost_forecast_ref")
    need(isinstance(cost_ref, dict) and set(cost_ref) == {"path", "bytes", "sha256"}, "COST_FORECAST_REF")
    cost_raw = read_rel(root, cost_ref["path"], MAX_JSON)
    need(len(cost_raw) == cost_ref["bytes"] and sha(cost_raw) == cost_ref["sha256"], "COST_FORECAST_IDENTITY")
    cost = json_obj(cost_raw, "cost-forecast")
    need(cost.get("schema") == "runtime99-source-package-v9-preservation-cost-forecast-v1"
         and cost.get("status") == "BOUNDED_FIVE_OBJECT_PRESERVATION_COST_FORECAST"
         and cost.get("currency") == "USD" and cost.get("object_count") == MAX_OBJECTS
         and cost.get("max_archive_bytes") == MAX_ARCHIVE
         and cost.get("max_total_object_bytes") == MAX_TOTAL_BYTES
         and isinstance(cost.get("max_estimated_cost_usd"), (int, float)),
         "COST_FORECAST_BOUNDS")
    prefix = f"{KEY_ROOT}/{local['archive_ref']['sha256']}/"
    need(review.get("key_prefix") == prefix, "REVIEW_KEY_PREFIX")
    suffix = review.get("key_suffix_uuid")
    try:
        need(isinstance(suffix, str) and str(uuid.UUID(suffix)) == suffix, "REVIEW_UUID")
    except (ValueError, AttributeError):
        raise PreserveError("REVIEW_UUID") from None
    object_specs = ((ARCHIVE_REL, MAX_ARCHIVE), (MANIFEST_REL, MAX_JSON), (AUDIT_REL, MAX_JSON),
                    (DESCRIPTOR_REL, MAX_JSON), (UPLOADER_REL, MAX_UPLOADER))
    rows, total = [], 0
    for rel, cap in object_specs:
        body = read_rel(root, rel, cap)
        total += len(body)
        need(total <= MAX_TOTAL_BYTES, "TOTAL_OBJECT_CAP")
        rows.append({"path": rel, "object_name": PurePosixPath(rel).name, "bytes": len(body),
                     "sha256": sha(body), "key": prefix + suffix + "/" + PurePosixPath(rel).name,
                     "expected_bucket_owner": ACCOUNT})
    pricing = cost.get("pricing_assumptions")
    need(isinstance(pricing, dict)
         and pricing.get("schema") == "configured-s3-pricing-assumptions-v1"
         and isinstance(pricing.get("version"), str) and pricing["version"]
         and pricing.get("currency") == "USD"
         and pricing.get("basis") == "configured-estimate-not-live-quote"
         and type(pricing.get("storage_period_days")) is int
         and pricing["storage_period_days"] > 0, "COST_PRICING_ASSUMPTIONS")
    rate_names = ("put_usd_per_1000", "get_usd_per_1000", "storage_usd_per_gib_month")
    need(all(isinstance(pricing.get(k), (int, float)) and pricing[k] >= 0 for k in rate_names),
         "COST_PRICING_RATES")
    planned = [{k: row[k] for k in ("path", "object_name", "bytes", "sha256")} for row in rows]
    need(cost.get("planned_objects") == planned and cost.get("total_object_bytes") == total
         and cost.get("request_counts") == {"conditional_put_attempts": 5, "full_get_attempts": 5},
         "COST_PLAN_BINDING")
    expected_cost = (5 * pricing["put_usd_per_1000"] + 5 * pricing["get_usd_per_1000"]) / 1000
    expected_cost += (total / (1024 ** 3)) * (pricing["storage_period_days"] / 30) * pricing["storage_usd_per_gib_month"]
    need(isinstance(cost.get("estimated_cost_usd"), (int, float))
         and abs(cost["estimated_cost_usd"] - expected_cost) <= 1e-9
         and cost["max_estimated_cost_usd"] >= cost["estimated_cost_usd"] >= 0,
         "COST_ESTIMATE_REPLAY")
    approved = [{k: row[k] for k in ("path", "object_name", "bytes", "sha256")} for row in rows]
    need(review.get("approved_object_refs") == approved, "REVIEW_OBJECT_SET")
    return review, raw, rows


def body_digest(body, cap: int) -> tuple[int, str]:
    digest = hashlib.sha256()
    count = 0
    try:
        while True:
            chunk = body.read(min(1024 * 1024, cap - count + 1))
            if not chunk:
                break
            count += len(chunk)
            need(count <= cap, "GET_BODY_CAP")
            digest.update(chunk)
    finally:
        try:
            body.close()
        except Exception:
            pass
    return count, digest.hexdigest()


def meta(resp: dict) -> dict:
    rm = resp.get("ResponseMetadata", {})
    return {"http_status": rm.get("HTTPStatusCode"), "request_id": rm.get("RequestId"),
            "host_id": rm.get("HostId")}


def event(root: Path, state: dict, name: str, details: dict | None = None) -> None:
    state.setdefault("history", []).append({"utc": datetime.now(timezone.utc).isoformat(),
        "monotonic_ns": time.monotonic_ns() - state["monotonic_origin_ns"],
        "stage": name, "details": details or {}})
    raw = (json.dumps(state, sort_keys=True, indent=2) + "\n").encode()
    need(len(raw) <= MAX_JSON, "PROGRESS_RECORD_CAP")
    path = root / PROOF_REL
    tmp = path.with_name(path.name + f".{os.getpid()}.tmp")
    with tmp.open("wb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(tmp, path)
    dfd = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(dfd)
    finally:
        os.close(dfd)


def execute(review_sha: str, root: Path = CAP) -> dict:
    local = verify_local_package(root)
    review, review_raw, rows = review_plan(root, local, review_sha)
    proof_path = root / PROOF_REL
    need(not proof_path.exists() and not proof_path.is_symlink(), "EXISTING_PROGRESS_RECONCILE_MANUALLY")
    state = {"schema": "runtime99-source-package-v9-s3-preservation-progress-v1", "status": "STARTED",
        "started_utc": datetime.now(timezone.utc).isoformat(), "profile": PROFILE, "region": REGION,
        "bucket": BUCKET, "expected_account": ACCOUNT, "expected_principal_arn": ARN,
        "campaign_id": CAMPAIGN, "schema_version": 9, "root_review_sha256": review_sha,
        "monotonic_origin_ns": time.monotonic_ns(),
        "root_preservation_review_ref": {"path": REVIEW_REL, "bytes": len(review_raw), "sha256": sha(review_raw)},
        "uploader_ref": ref(root, UPLOADER_REL, MAX_UPLOADER)[0],
        "input_manifest_ref": local["input_manifest_ref"], "archive_ref": local["archive_ref"],
        "source_manifest_ref": local["manifest_ref"], "source_local_audit_ref": local["audit_ref"],
        "source_descriptor_ref": local["descriptor_ref"], "source_freeze_sha256": local["source_freeze_sha256"],
        "build_manifest_sha256": local["build_manifest_sha256"], "member_count": local["member_count"],
        "raw_bytes": local["raw_bytes"], "object_plan": rows, "objects": [],
        "request_counts": {"conditional_put_attempts": 0, "complete_get_attempts": 0, "object_count": 5},
        "campaign_admission": False, "deployment_authorized": False, "dispatch_authorized": False,
        "query_invoked": False, "lambda_invoked": False, "reserve_access": False,
        "full_qualification_claim": False, "monotonic_origin_ns": time.monotonic_ns()}
    event(root, state, "STARTED", {"objects": 5, "archive_ref": local["archive_ref"]})
    try:
        import boto3
        import botocore
        from botocore.config import Config
        from botocore.exceptions import ClientError
        need(boto3.__version__ == "1.43.103" and botocore.__version__ == "1.43.103", "SDK_VERSION")
        session = boto3.Session(profile_name=PROFILE, region_name=REGION)
        cfg = Config(connect_timeout=5, read_timeout=60, retries={"total_max_attempts": 1, "mode": "standard"},
                     s3={"addressing_style": "path"})
        event(root, state, "CALLER_LOOKUP_STARTED", {"account": ACCOUNT, "arn": ARN})
        caller = session.client("sts", region_name=REGION, config=Config(connect_timeout=5, read_timeout=20,
            retries={"total_max_attempts": 1, "mode": "standard"})).get_caller_identity()
        state["caller"] = {"account": caller.get("Account"), "arn": caller.get("Arn"), **meta(caller)}
        event(root, state, "CALLER_IDENTITY_OBSERVED", state["caller"])
        need(caller.get("Account") == ACCOUNT and caller.get("Arn") == ARN
             and meta(caller).get("http_status") == 200 and meta(caller).get("request_id"), "CALLER_IDENTITY")
        s3 = session.client("s3", region_name=REGION, config=cfg)
        for row in rows:
            need(time.monotonic_ns() - state["monotonic_origin_ns"] <= MAX_SCRIPT_SECONDS * 1_000_000_000,
                 "SCRIPT_DEADLINE")
            obj = {k: row[k] for k in ("path", "object_name", "key", "bytes", "sha256")}
            obj.update({"put": None, "get": None, "status": "PENDING"})
            state["objects"].append(obj)
            args = {"Bucket": BUCKET, "Key": row["key"], "ExpectedBucketOwner": ACCOUNT}
            obj["conditional_put_attempts"] = 1
            state["request_counts"]["conditional_put_attempts"] += 1
            event(root, state, "CONDITIONAL_PUT_STARTED", {"key": row["key"], "attempt": 1})
            try:
                with (root / row["path"]).open("rb") as stream:
                    put = s3.put_object(**args, Body=stream, ContentLength=row["bytes"], IfNoneMatch="*",
                        ChecksumSHA256=base64.b64encode(bytes.fromhex(row["sha256"])).decode("ascii"),
                        Metadata={"sha256": row["sha256"], "schema-version": "9"})
                obj["put"] = {**meta(put), "etag": put.get("ETag"), "version_id": put.get("VersionId")}
                need(meta(put).get("http_status") in (200, 201) and meta(put).get("request_id"), "PUT_ACK")
                obj["status"] = "PUT_ACKNOWLEDGED"
                event(root, state, "CONDITIONAL_PUT_ACKNOWLEDGED", {"key": row["key"], **obj["put"]})
            except Exception as exc:
                obj["status"] = "PUT_FAILED_OR_UNKNOWN"
                obj["put_error_class"] = type(exc).__name__
                state["status"] = "FAILED_RECONCILIATION_REQUIRED"
                event(root, state, "CONDITIONAL_PUT_FAILED_OR_UNKNOWN", {"key": row["key"],
                    "error_class": type(exc).__name__})
                raise PreserveError("PUT_FAILED_OR_UNKNOWN") from None
            get_args = dict(args)
            if obj["put"].get("version_id"):
                get_args["VersionId"] = obj["put"]["version_id"]
            if obj["put"].get("etag"):
                get_args["IfMatch"] = obj["put"]["etag"]
            obj["complete_get_attempts"] = 1
            state["request_counts"]["complete_get_attempts"] += 1
            event(root, state, "COMPLETE_GET_STARTED", {"key": row["key"], "attempt": 1})
            try:
                got = s3.get_object(**get_args)
                gm = meta(got)
                length, digest = body_digest(got["Body"], row["bytes"])
                obj["get"] = {**gm, "etag": got.get("ETag"), "version_id": got.get("VersionId"),
                    "content_length": got.get("ContentLength"), "body_bytes": length, "body_sha256": digest}
                need(gm.get("http_status") == 200 and gm.get("request_id")
                     and got.get("ContentLength") == row["bytes"] and length == row["bytes"]
                     and digest == row["sha256"], "FULL_GET_IDENTITY")
                need(not obj["put"].get("version_id") or obj["get"].get("version_id") == obj["put"]["version_id"],
                     "GET_VERSION_ID_MISMATCH")
                need(not obj["put"].get("etag") or obj["get"].get("etag") == obj["put"]["etag"],
                     "GET_ETAG_MISMATCH")
                obj["status"] = "FULL_GET_SHA256_VERIFIED"
                event(root, state, "COMPLETE_GET_VERIFIED", {"key": row["key"], **obj["get"]})
            except Exception as exc:
                obj["status"] = "GET_FAILED_OR_UNKNOWN"
                obj["get_error_class"] = type(exc).__name__
                state["status"] = "FAILED_RECONCILIATION_REQUIRED"
                event(root, state, "COMPLETE_GET_FAILED_OR_UNKNOWN", {"key": row["key"],
                    "error_class": type(exc).__name__})
                raise PreserveError("GET_FAILED_OR_UNKNOWN") from None
        need(len(state["objects"]) == 5 and all(o["status"] == "FULL_GET_SHA256_VERIFIED" for o in state["objects"]),
             "OBJECT_SET_INCOMPLETE")
        state["status"] = "V9_SOURCE_PACKAGE_AND_FIVE_OBJECTS_FULL_GET_VERIFIED_NOT_FULL_QUALIFICATION"
        state["completed_utc"] = datetime.now(timezone.utc).isoformat()
        event(root, state, "COMPLETE", {"object_count": 5})
        return state
    except Exception:
        if state.get("status") == "STARTED":
            state["status"] = "FAILED_RECONCILIATION_REQUIRED"
        event(root, state, "TERMINAL_FAILURE", {})
        raise


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--verify-local", action="store_true")
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--root-review-sha256")
    args = parser.parse_args()
    need(args.verify_local != args.execute, "CHOOSE_EXACTLY_ONE_MODE")
    if args.verify_local:
        print(json.dumps(verify_local_package(), sort_keys=True))
        return 0
    need(args.root_review_sha256 is not None, "ROOT_REVIEW_SHA_REQUIRED")
    result = execute(args.root_review_sha256)
    print(json.dumps({k: result[k] for k in ("status", "request_counts", "archive_ref")}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
