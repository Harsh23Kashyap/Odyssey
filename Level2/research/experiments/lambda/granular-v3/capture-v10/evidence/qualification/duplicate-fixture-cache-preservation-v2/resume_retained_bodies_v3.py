#!/usr/bin/env python3
"""Prepare or conditionally preserve retained unique fixture bodies; no deletions."""
from __future__ import annotations
import argparse, base64, hashlib, json, os, pathlib, shutil, stat, tempfile
from typing import Any

ROOT = pathlib.Path(__file__).resolve().parents[3]
HERE = pathlib.Path(__file__).resolve().parent
ACCOUNT = "356764711652"
BUCKET = "harsh-lambda-full-v1-356764711652"
REGION = "us-west-1"
PROFILE = "edinburgh-shyam"
KEY_PREFIX = "campaigns/lambda-granular-v3-capture-r10/qualification/duplicate-fixture-cache-recovery-v1-v2/retained-unique-bodies/sha256/"
FLOOR = 48 * 1024**3
CHUNK = 64 * 1024
MAX_OBJECT = 200 * 1024**2
MAX_TOTAL = 2 * 1024**3
MAPS = {
    "v1": "evidence/qualification/duplicate-fixture-cache-recovery-v1",
    "v2": "evidence/qualification/duplicate-fixture-cache-recovery-v2",
}


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def hash_file(path: pathlib.Path, cap: int = MAX_OBJECT) -> tuple[str, int]:
    h = hashlib.sha256()
    size = 0
    with path.open("rb") as stream:
        while block := stream.read(CHUNK):
            size += len(block)
            if size > cap:
                raise ValueError("SOURCE_BODY_CAP_EXCEEDED")
            h.update(block)
    return h.hexdigest(), size


def safe_regular(root: pathlib.Path, relative: str) -> pathlib.Path:
    parts = relative.split("/")
    if not relative or relative.startswith("/") or "\\" in relative or any(p in ("", ".", "..") or p.casefold() in ("reserve", "sealed", "sealed-reserve") for p in parts):
        raise ValueError("UNSAFE_SOURCE_PATH")
    root = root.resolve(strict=True)
    path = root
    for part in parts:
        path = path / part
        if stat.S_ISLNK(path.lstat().st_mode):
            raise ValueError("SYMLINK_SOURCE_PATH")
    if not path.resolve(strict=True).is_relative_to(root):
        raise ValueError("SOURCE_ESCAPES_CAPTURE_ROOT")
    st = path.stat(follow_symlinks=False)
    if not stat.S_ISREG(st.st_mode):
        raise ValueError("SOURCE_NOT_REGULAR")
    return path


def stat_identity(st: os.stat_result) -> dict[str, int]:
    return {
        "device": st.st_dev,
        "inode": st.st_ino,
        "bytes": st.st_size,
        "mode": stat.S_IMODE(st.st_mode),
        "mtime_ns": st.st_mtime_ns,
        "ctime_ns": st.st_ctime_ns,
        "nlink": st.st_nlink,
    }


def verify_source_row(root: pathlib.Path, row: dict[str, Any]) -> dict[str, Any]:
    path = safe_regular(root, row["path"])
    before = path.stat(follow_symlinks=False)
    actual = stat_identity(before)
    expected = {k: row[k] for k in ("device", "inode", "bytes", "mode", "mtime_ns", "ctime_ns", "nlink")}
    if actual != expected or actual["nlink"] != 1:
        raise ValueError("RETAINED_SOURCE_STAT_MISMATCH:" + row["path"])
    digest, size = hash_file(path)
    after = path.stat(follow_symlinks=False)
    if stat_identity(after) != actual or digest != row["sha256"] or size != row["bytes"]:
        raise ValueError("RETAINED_SOURCE_BYTES_OR_STAT_MISMATCH:" + row["path"])
    return {"path": row["path"], **actual, "sha256": digest}


def group_sources(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    grouped: dict[tuple[str, int], list[dict[str, Any]]] = {}
    sha_sizes: dict[str, int] = {}
    for row in rows:
        digest, size = row["sha256"], row["bytes"]
        if digest in sha_sizes and sha_sizes[digest] != size:
            raise ValueError("SAME_SHA_DIFFERENT_SIZE")
        sha_sizes[digest] = size
        grouped.setdefault((digest, size), []).append(row)
    result = []
    for (digest, size), sources in sorted(grouped.items()):
        sources = sorted(sources, key=lambda r: (r["recovery"], r["path"]))
        result.append({
            "sha256": digest,
            "bytes": size,
            "key": KEY_PREFIX + digest + ".blob",
            "canonical_source": sources[0]["path"],
            "source_refs": sources,
        })
    return result


def read_local_maps(root: pathlib.Path) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    metadata_refs = []
    source_rows = []
    for recovery, directory in MAPS.items():
        plan_path = directory + "/plan.json"
        result_path = directory + "/local-result.json"
        review_path = directory + "/local-root-review.json"
        loaded = {}
        for label, rel in (("plan", plan_path), ("result", result_path), ("review", review_path)):
            p = safe_regular(root, rel)
            data = p.read_bytes()
            if len(data) > 256 * 1024:
                raise ValueError("LOCAL_MAP_METADATA_CAP")
            loaded[label] = json.loads(data)
            metadata_refs.append({"recovery": recovery, "role": label, "path": rel, "bytes": len(data), "sha256": sha(data)})
        plan, result, review = loaded["plan"], loaded["result"], loaded["review"]
        plan_sha = next(x["sha256"] for x in metadata_refs if x["recovery"] == recovery and x["role"] == "plan")
        if plan.get("status") != "PREPARED_NOT_EXECUTED" or plan.get("campaign_id") != "lambda-granular-v3-capture-r10":
            raise ValueError("LOCAL_SOURCE_PLAN_STATUS_OR_CAMPAIGN")
        if plan.get("all_bodies_require_full_s3_get_before_unlink") is not True or plan.get("unique_bytes_must_be_retained") is not True:
            raise ValueError("LOCAL_SOURCE_PLAN_POLICY")
        if result.get("status") != "EXACT_DUPLICATE_ALIASES_REMOVED_ALL_UNIQUE_BODIES_AND_MODES_RETAINED_LOCALLY":
            raise ValueError("LOCAL_RESULT_STATUS")
        if result.get("remote_preservation") != "PENDING_AUTHENTICATION_NOT_CLAIMED" or result.get("unique_bodies_evicted") is not False:
            raise ValueError("LOCAL_RESULT_REMOTE_OR_EVICTION_STATE")
        if result.get("source_plan_sha256") != plan_sha or review.get("source_plan_sha256") != plan_sha:
            raise ValueError("LOCAL_PLAN_HASH_BINDING")
        if review.get("status") != "ROOT_REVIEWED_LOCAL_DUPLICATE_ALIASES_ONLY" or review.get("every_unique_body_and_mode_retained_locally") is not True:
            raise ValueError("LOCAL_ROOT_REVIEW_SCOPE")
        if result.get("lambda_invoked") is not False or result.get("reserve_access") is not False:
            raise ValueError("LOCAL_RESULT_SCOPE_FLAGS")
        refs = result.get("retained_source_refs")
        if not isinstance(refs, list) or not refs:
            raise ValueError("LOCAL_RETAINED_SOURCE_MAP_EMPTY")
        for source in refs:
            row = dict(source)
            row["recovery"] = recovery
            if row.get("nlink") != 1 or type(row.get("mode")) is not int or row.get("bytes", 0) <= 0:
                raise ValueError("RETAINED_SOURCE_ROW_INVALID")
            source_rows.append(row)
    return metadata_refs, source_rows


def build_plan(root: pathlib.Path) -> dict[str, Any]:
    metadata_refs, source_rows = read_local_maps(root)
    groups = group_sources(source_rows)
    total = sum(g["bytes"] for g in groups)
    if len(groups) != 9 or total > MAX_TOTAL or any(g["bytes"] > MAX_OBJECT for g in groups):
        raise ValueError("UNIQUE_BODY_COUNT_OR_SIZE_CAP")
    return {
        "schema": "duplicate-fixture-retained-body-preservation-plan-v2",
        "status": "PREPARED_RETAINED_UNIQUE_BODIES_PENDING_REMOTE_PRESERVATION",
        "campaign_id": "lambda-granular-v3-capture-r10",
        "account_id": ACCOUNT,
        "bucket": BUCKET,
        "region": REGION,
        "profile": PROFILE,
        "key_prefix": KEY_PREFIX,
        "groups": groups,
        "source_metadata_refs": metadata_refs,
        "unique_body_count": len(groups),
        "unique_body_bytes": total,
        "retained_source_ref_count": len(source_rows),
        "retained_source_refs_sha256": sha(json.dumps(source_rows, sort_keys=True, separators=(",", ":")).encode()),
        "max_object_bytes": MAX_OBJECT,
        "max_total_bytes": MAX_TOTAL,
        "stream_chunk_bytes": CHUNK,
        "minimum_free_bytes": FLOOR,
        "lambda_invoked": False,
        "reserve_access": False,
        "deletion_performed": False,
    }


def validate_v2_plan(root: pathlib.Path, plan: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any], str]:
    old_path = root / "evidence/qualification/duplicate-fixture-cache-preservation-v1/preservation-plan-v1.json"
    proof_path = HERE / "identity-rebind-full-verification-v1.json"
    old_raw = old_path.read_bytes(); proof_raw = proof_path.read_bytes()
    old_sha = sha(old_raw); proof_sha = sha(proof_raw)
    if old_sha != "9980ddf752d6b88cd6a03bdf7af443f9ee7d453c6ff3071f7456e83515695a58":
        raise ValueError("ORIGINAL_V1_PLAN_DRIFT")
    if plan.get("parent_plan_ref") != {"path":old_path.relative_to(root).as_posix(),"bytes":len(old_raw),"sha256":old_sha}:
        raise ValueError("V2_PARENT_PLAN_BINDING")
    if plan.get("identity_rebind_proof_ref") != {"path":proof_path.relative_to(root).as_posix(),"bytes":len(proof_raw),"sha256":proof_sha}:
        raise ValueError("V2_REBIND_PROOF_BINDING")
    old = json.loads(old_raw); proof = json.loads(proof_raw)
    if proof.get("status") != "ALL_13_RETAINED_SOURCE_BYTES_MATCH_ORIGINAL_MAP_CTIME_ONLY_REBIND_VERIFIED" or proof.get("old_plan_sha256") != old_sha:
        raise ValueError("FULL_REBIND_PROOF_STATUS_OR_PARENT")
    metadata_refs, old_rows = read_local_maps(root)
    if metadata_refs != old["source_metadata_refs"] or metadata_refs != plan["source_metadata_refs"]:
        raise ValueError("ORIGINAL_SOURCE_MAP_METADATA_DRIFT")
    planned = [r for g in plan["groups"] for r in g["source_refs"]]
    original = {(r["recovery"],r["path"]):r for r in old_rows}
    current = {(r["recovery"],r["path"]):r for r in planned}
    proof_rows = {(r["recovery"],r["path"]):r for r in proof.get("sources",[])}
    if len(original)!=13 or len(current)!=13 or original.keys()!=current.keys() or original.keys()!=proof_rows.keys():
        raise ValueError("REBOUND_SOURCE_MAP_SET")
    old_groups={g["sha256"]:g for g in old["groups"]}
    new_groups={g["sha256"]:g for g in plan["groups"]}
    if old_groups.keys()!=new_groups.keys() or len(new_groups)!=9:
        raise ValueError("UNIQUE_BODY_GROUP_SET")
    for digest,og in old_groups.items():
        ng=new_groups[digest]
        for field in ("bytes","key","canonical_source"):
            if ng.get(field)!=og.get(field): raise ValueError("BODY_GROUP_DESTINATION_OR_IDENTITY_DRIFT:"+digest)
        if ng.get("key")!=KEY_PREFIX+digest+".blob": raise ValueError("BODY_KEY_OUTSIDE_PINNED_PREFIX")
        if len(ng.get("source_refs",[]))!=len(og.get("source_refs",[])): raise ValueError("BODY_GROUP_SOURCE_COUNT")
    changed_ctime=0
    for key, before in original.items():
        after=current[key]; evidence=proof_rows[key]
        oi=evidence["original_identity"]; ci=evidence["current_identity"]
        for field in ("device","inode","bytes","mode","mtime_ns","nlink"):
            if before.get(field)!=oi.get(field) or before.get(field)!=ci.get(field) or after.get(field)!=ci.get(field):
                raise ValueError("NON_CTIME_REBIND_DRIFT:"+key[1]+":"+field)
        if before.get("ctime_ns")!=oi.get("ctime_ns") or after.get("ctime_ns")!=ci.get("ctime_ns"):
            raise ValueError("CTIME_REBIND_MAP_MISMATCH:"+key[1])
        changed_ctime += int(before.get("ctime_ns") != after.get("ctime_ns"))
        if after.get("sha256")!=before.get("sha256") or evidence.get("current_sha256")!=before.get("sha256") or not evidence.get("sha256_matches_original_map") or not evidence.get("non_ctime_fields_match"):
            raise ValueError("REBOUND_CONTENT_IDENTITY_MISMATCH:"+key[1])
        if ci.get("nlink")!=1:
            raise ValueError("REBOUND_SOURCE_NLINK_NOT_ONE:"+key[1])
    rows_for_digest=[current[k] for k in sorted(current)]
    if sha(json.dumps(rows_for_digest,sort_keys=True,separators=(",",":")).encode())!=plan.get("retained_source_refs_sha256"):
        raise ValueError("V2_RETAINED_SOURCE_ROWS_DIGEST")
    if plan.get("identity_change_policy")!={"allowed_fields":["ctime_ns"],"required_unchanged_fields":["device","inode","bytes","mode","mtime_ns","nlink","sha256"],"actual_changed_path_count":changed_ctime}:
        raise ValueError("V2_IDENTITY_CHANGE_POLICY")
    if changed_ctime!=7 or plan.get("status")!="PREPARED_RETAINED_UNIQUE_BODIES_PENDING_REMOTE_PRESERVATION" or plan.get("unique_body_count")!=9 or plan.get("unique_body_bytes")!=827299952:
        raise ValueError("V2_PLAN_STATUS_OR_COUNTS")
    return old,proof,proof_sha


def preflight(root: pathlib.Path, plan: dict[str, Any]) -> dict[str, Any]:
    if shutil.disk_usage(root).free < FLOOR:
        raise ValueError("FREE_SPACE_RESERVATION_BELOW_48_GIB")
    _, proof, proof_sha = validate_v2_plan(root, plan)
    metadata_refs, current_rows = read_local_maps(root)
    if metadata_refs != plan["source_metadata_refs"]:
        raise ValueError("LOCAL_MAP_METADATA_DRIFT")
    expected_rows = [r for group in plan["groups"] for r in group["source_refs"]]
    expected_map={(r["recovery"],r["path"]):r for r in expected_rows}
    source_map={(r["recovery"],r["path"]):r for r in current_rows}
    if expected_map.keys()!=source_map.keys():
        raise ValueError("RETAINED_SOURCE_MAP_DRIFT")
    checked=[]; total_read=0
    for key in sorted(source_map):
        oldrow=source_map[key]; row=expected_map[key]
        for field in ("device","inode","bytes","mode","mtime_ns","nlink","sha256"):
            if oldrow.get(field)!=row.get(field): raise ValueError("NON_CTIME_SOURCE_MAP_DRIFT:"+row["path"]+":"+field)
        checked.append({"recovery":row["recovery"], **verify_source_row(root,row)})
        total_read += row["bytes"]
        if total_read > MAX_TOTAL * 2: raise ValueError("PREFLIGHT_TOTAL_READ_CAP")
    if shutil.disk_usage(root).free < FLOOR: raise ValueError("FREE_SPACE_RESERVATION_LOST")
    plan_bytes=(json.dumps(plan,sort_keys=True,indent=2)+"\n").encode()
    return {"schema":"duplicate-fixture-retained-body-local-preflight-v2","status":"ALL_RETAINED_SOURCE_PATHS_AND_BYTES_VERIFIED_AFTER_CTIME_ONLY_REBIND","plan_sha256":sha(plan_bytes),"identity_rebind_proof_sha256":proof_sha,"source_ref_count":len(checked),"source_bytes_hashed":total_read,"unique_body_count":plan["unique_body_count"],"unique_body_bytes":plan["unique_body_bytes"],"sources":checked,"lambda_invoked":False,"reserve_access":False,"deletion_performed":False}


def write_json_once(path: pathlib.Path, value: dict[str, Any]) -> bytes:
    if path.exists():
        raise ValueError("REFUSE_OVERWRITE:" + path.name)
    data = (json.dumps(value, sort_keys=True, indent=2, ensure_ascii=False) + "\n").encode()
    path.write_bytes(data)
    return data


def error_code(exc: Exception) -> str:
    response=getattr(exc,"response",None) or {}
    if not isinstance(response,dict): return ""
    error=response.get("Error") or {}
    if not isinstance(error,dict): return ""
    return str(error.get("Code",""))


def missing_head(exc: Exception) -> bool:
    """Only definitive service absence is absence; transport errors stay unknown."""
    return error_code(exc) in ("404", "NoSuchKey", "NotFound")


def verify_get_stream(s3: Any, key: str, expected_sha: str, expected_bytes: int, head: dict[str, Any]) -> dict[str, Any]:
    request = {"Bucket": BUCKET, "Key": key, "ExpectedBucketOwner": ACCOUNT, "IfMatch": head["ETag"]}
    if head.get("VersionId"):
        request["VersionId"] = head["VersionId"]
    response = s3.get_object(**request)
    if response.get("ETag") != head.get("ETag"):
        raise ValueError("GET_ETAG_DIFFERS_FROM_HEAD")
    if head.get("VersionId") and response.get("VersionId") != head.get("VersionId"):
        raise ValueError("GET_VERSION_DIFFERS_FROM_HEAD")
    body = response["Body"]
    digest = hashlib.sha256()
    count = 0
    try:
        while True:
            chunk = body.read(CHUNK)
            if not chunk:
                break
            count += len(chunk)
            if count > expected_bytes:
                raise ValueError("GET_BODY_OVERLONG")
            digest.update(chunk)
    finally:
        body.close()
    if count != expected_bytes or digest.hexdigest() != expected_sha:
        raise ValueError("FULL_GET_BODY_MISMATCH")
    return {"bytes": count, "sha256": digest.hexdigest(), "etag": response["ETag"], "version_id": response.get("VersionId")}


def upload_one(s3: Any, group: dict[str, Any], root: pathlib.Path) -> dict[str, Any]:
    source = next(x for x in group["source_refs"] if x["path"] == group["canonical_source"])
    verify_source_row(root, source)
    key = group["key"]
    head_args = {"Bucket": BUCKET, "Key": key, "ExpectedBucketOwner": ACCOUNT}
    try:
        head = s3.head_object(**head_args, ChecksumMode="ENABLED")
        already_exists = True
    except Exception as exc:
        if not missing_head(exc):
            raise
        head = None
        already_exists = False
    if not already_exists:
        path = safe_regular(root, source["path"])
        digest, size = hash_file(path)
        if digest != group["sha256"] or size != group["bytes"]:
            raise ValueError("SOURCE_CHANGED_BEFORE_PUT")
        with path.open("rb") as stream:
            try:
                put = s3.put_object(
                    **head_args,
                    Body=stream,
                    ContentLength=size,
                    ContentType="application/octet-stream",
                    IfNoneMatch="*",
                    ChecksumSHA256=base64.b64encode(bytes.fromhex(digest)).decode("ascii"),
                    Metadata={"sha256": digest, "source-count": str(len(group["source_refs"]))},
                )
            except Exception as exc:
                if not missing_head(exc) and error_code(exc) not in ("412", "PreconditionFailed", "ConditionalRequestConflict"):
                    raise
                # Conditional conflicts are reconciled by HEAD and full GET; never repeat PUT.
                put = {"status": "CONDITIONAL_CONFLICT_RECONCILED"}
        head = s3.head_object(**head_args, ChecksumMode="ENABLED")
    if head.get("ContentLength") != group["bytes"] or head.get("Metadata", {}).get("sha256") != group["sha256"]:
        raise ValueError("HEAD_OBJECT_IDENTITY_MISMATCH")
    full_get = verify_get_stream(s3, key, group["sha256"], group["bytes"], head)
    verify_source_row(root, source)
    return {
        "key": key,
        "bytes": group["bytes"],
        "sha256": group["sha256"],
        "canonical_source": source,
        "source_ref_count": len(group["source_refs"]),
        "etag": head["ETag"],
        "version_id": head.get("VersionId"),
        "s3_checksum_sha256": head.get("ChecksumSHA256"),
        "put_status": put.get("status", "CREATED") if not already_exists else "PREEXISTING_IDENTICAL_OBJECT",
        "full_get": full_get,
    }


V2_PLAN_SHA = "b303c851542afaf61e03bba97e3efb83ca212d759458b5e433b2a01470457b26"
V2_PREFLIGHT_SHA = "1652cb73a7b944cac4143d0e513b9b8c519923d36dbbdece7e66f556f0223df2"
V2_STATE_SHA = "448329e033b756f3feca459802170846c6639bd774dc3a7094c1bd81cdfa4773"
V2_SCRIPT_SHA = "48a55b2795bef44a41e9788deddf846c6f7bec67cdbe5ce9f726ca21dd648a7c"
V2_REBIND_SHA = "2c34ea006ad83105b6777c9422dca818ee755dc715f57953b240c727ef5ee6ef"
V2_VERIFIED_OBJECTS = {"13239533d2d66cd9ce5a1215b3aafb0488618537b12ee944869342afc70dbd1b", "629b8f2bd9dbdffbae47bee08cff3ecf58c4e8f1f3f180575e6820aa579eda21"}
V2_ACTIVE_KEY = KEY_PREFIX + "6fbd2fb8a2676c5fdd64bc2ea28bb4208fda82dbdf0cbc7280ef59703757d04e.blob"


def validate_prior_document_bytes(plan_raw: bytes, pre_raw: bytes, state_raw: bytes, v2_script_raw: bytes) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    if [sha(x) for x in (plan_raw,pre_raw,state_raw,v2_script_raw)] != [V2_PLAN_SHA,V2_PREFLIGHT_SHA,V2_STATE_SHA,V2_SCRIPT_SHA]:
        raise ValueError("V2_PRIOR_ARTIFACT_SHA_MISMATCH")
    plan,pre,state=(json.loads(x) for x in (plan_raw,pre_raw,state_raw))
    if pre.get("plan_sha256")!=V2_PLAN_SHA or pre.get("identity_rebind_proof_sha256")!=V2_REBIND_SHA or pre.get("status")!="ALL_RETAINED_SOURCE_PATHS_AND_BYTES_VERIFIED_AFTER_CTIME_ONLY_REBIND":
        raise ValueError("V2_PREFLIGHT_NOT_BOUND")
    objects=state.get("objects")
    if state.get("schema")!="duplicate-fixture-retained-body-upload-state-v2" or state.get("status")!="STARTED" or state.get("plan_sha256")!=V2_PLAN_SHA or state.get("preflight_sha256")!=V2_PREFLIGHT_SHA or not isinstance(objects,list) or len(objects)!=2 or {x.get("sha256") for x in objects}!=V2_VERIFIED_OBJECTS:
        raise ValueError("V2_UPLOAD_STATE_OR_VERIFIED_PREFIX_MISMATCH")
    groups={g["sha256"]:g for g in plan.get("groups",[])}
    for obj in objects:
        group=groups.get(obj.get("sha256")); fg=obj.get("full_get",{})
        if not group or obj.get("key")!=group["key"] or obj.get("bytes")!=group["bytes"] or fg.get("sha256")!=group["sha256"] or fg.get("bytes")!=group["bytes"] or fg.get("etag")!=obj.get("etag") or fg.get("version_id")!=obj.get("version_id"):
            raise ValueError("V2_PRIOR_FULL_GET_PROOF_MISMATCH")
    if state.get("active_key")!=V2_ACTIVE_KEY or state.get("active_status")!="PUT_OR_RECONCILE_PENDING":
        raise ValueError("V2_ACTIVE_OBJECT_STATE_UNEXPECTED")
    return plan,pre,state


def load_prior(root: pathlib.Path) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any], str]:
    plan_path = HERE / "preservation-plan-v2.json"
    pre_path = HERE / "local-preflight-v2.json"
    state_path = HERE / "upload-state-v2.json"
    v2_script_path = HERE / "preserve_retained_bodies_v2.py"
    raws = [x.read_bytes() for x in (plan_path, pre_path, state_path, v2_script_path)]
    plan_raw, pre_raw, state_raw, v2_script_raw = raws
    plan,pre,state=validate_prior_document_bytes(plan_raw,pre_raw,state_raw,v2_script_raw)
    validate_v2_plan(root, plan)
    if state.get("account")!=ACCOUNT or state.get("bucket")!=BUCKET or state.get("region")!=REGION:
        raise ValueError("V2_UPLOAD_DESTINATION_BINDING")
    if pre.get("source_ref_count")!=13 or pre.get("unique_body_count")!=9:
        raise ValueError("V2_PREFLIGHT_COUNTS")
    if (HERE/"upload-state-v3.json").exists() or (HERE/"remote-preservation-proof-v3.json").exists():
        raise ValueError("V3_STATE_EXISTS_REQUIRES_RECONCILIATION")
    return plan,pre,state,sha(state_raw)


def _write_state(path: pathlib.Path, value: dict[str, Any]) -> None:
    raw=(json.dumps(value,sort_keys=True,indent=2)+"\n").encode()
    tmp=path.with_suffix(".tmp")
    if tmp.exists(): raise ValueError("V3_STATE_TEMP_EXISTS")
    with tmp.open("xb") as f:
        f.write(raw); f.flush(); os.fsync(f.fileno())
    os.replace(tmp,path)
    fd=os.open(path.parent,os.O_RDONLY)
    try: os.fsync(fd)
    finally: os.close(fd)


def resume_upload(root: pathlib.Path) -> dict[str, Any]:
    plan,pre,old_state,old_state_sha=load_prior(root)
    plan_sha=V2_PLAN_SHA; pre_sha=V2_PREFLIGHT_SHA
    if plan["account_id"]!=ACCOUNT or plan["bucket"]!=BUCKET or plan["region"]!=REGION or plan["profile"]!=PROFILE:
        raise ValueError("UPLOAD_DESTINATION_POLICY")
    if shutil.disk_usage(root).free<FLOOR: raise ValueError("FREE_SPACE_RESERVATION_BELOW_48_GIB")
    import boto3
    from botocore.config import Config
    cfg=Config(connect_timeout=10,read_timeout=120,retries={"total_max_attempts":1})
    session=boto3.Session(profile_name=PROFILE,region_name=REGION)
    caller=session.client("sts",config=cfg).get_caller_identity()
    if caller.get("Account")!=ACCOUNT: raise ValueError("AWS_CALLER_ACCOUNT_MISMATCH")
    s3=session.client("s3",config=cfg); s3.head_bucket(Bucket=BUCKET,ExpectedBucketOwner=ACCOUNT)
    inherited=list(old_state["objects"])
    state={"schema":"duplicate-fixture-retained-body-upload-state-v3","status":"STARTED_RESUME_FROM_V2_VERIFIED_PREFIX","plan_sha256":plan_sha,"preflight_sha256":pre_sha,"identity_rebind_proof_sha256":V2_REBIND_SHA,"parent_v2_state_sha256":old_state_sha,"parent_v2_script_sha256":V2_SCRIPT_SHA,"account":ACCOUNT,"bucket":BUCKET,"region":REGION,"caller_arn":caller.get("Arn"),"inherited_v2_full_get_sha256s":sorted(V2_VERIFIED_OBJECTS),"objects":inherited}
    state_path=HERE/"upload-state-v3.json"; proof_path=HERE/"remote-preservation-proof-v3.json"
    write_json_once(state_path,state)
    groups={g["sha256"]:g for g in plan["groups"]}
    verified={x["sha256"] for x in inherited}
    for digest,group in sorted(groups.items()):
        if digest in verified: continue
        state["active_key"]=group["key"]; state["active_sha256"]=digest; state["active_status"]="HEAD_RECONCILIATION_PENDING"
        _write_state(state_path,state)
        try:
            result=upload_one(s3,group,root)
        except Exception as exc:
            state["status"]="RECONCILIATION_REQUIRED"
            state["active_status"]="UNKNOWN_AFTER_HEAD_OR_PUT_ERROR"
            state["last_error_type"]=type(exc).__name__
            _write_state(state_path,state)
            raise RuntimeError("RECONCILIATION_REQUIRED:"+type(exc).__name__) from None
        state["objects"].append(result); verified.add(digest)
        state.pop("active_key",None); state.pop("active_sha256",None); state.pop("active_status",None); state.pop("last_error_type",None)
        state["status"]="IN_PROGRESS"; _write_state(state_path,state)
    if len(verified)!=9: raise ValueError("V3_OBJECT_COUNT_INCOMPLETE")
    proof={"schema":"duplicate-fixture-retained-body-remote-preservation-v3","status":"FULL_REMOTE_UNIQUE_BODY_UPLOADS_AND_READBACK_VERIFIED","plan_sha256":plan_sha,"preflight_sha256":pre_sha,"identity_rebind_proof_sha256":V2_REBIND_SHA,"parent_v2_state_sha256":old_state_sha,"prior_v2_verified_objects_reused_without_new_get":sorted(V2_VERIFIED_OBJECTS),"account":ACCOUNT,"bucket":BUCKET,"region":REGION,"caller_arn":caller.get("Arn"),"unique_body_count":9,"unique_body_bytes":sum(g["bytes"] for g in plan["groups"]),"objects":state["objects"],"lambda_invoked":False,"reserve_access":False,"deletion_performed":False}
    proof_raw=(json.dumps(proof,sort_keys=True,indent=2)+"\n").encode()
    if proof_path.exists(): raise ValueError("REFUSE_OVERWRITE_V3_REMOTE_PROOF")
    proof_path.write_bytes(proof_raw); state["status"]=proof["status"]; _write_state(state_path,state)
    return {"status":proof["status"],"unique_body_count":9,"unique_body_bytes":proof["unique_body_bytes"],"proof_sha256":sha(proof_raw)}


def main() -> None:
    ap=argparse.ArgumentParser()
    ap.add_argument("--resume-v2-prefix",action="store_true",required=True)
    ap.add_argument("--expected-v2-plan-sha256",required=True)
    ap.add_argument("--expected-v2-preflight-sha256",required=True)
    ap.add_argument("--expected-v2-state-sha256",required=True)
    args=ap.parse_args()
    if (args.expected_v2_plan_sha256,args.expected_v2_preflight_sha256,args.expected_v2_state_sha256)!=(V2_PLAN_SHA,V2_PREFLIGHT_SHA,V2_STATE_SHA):
        raise ValueError("EXPLICIT_V2_RESUME_PINS_REQUIRED")
    print(json.dumps(resume_upload(ROOT),sort_keys=True))


if __name__=="__main__": main()
