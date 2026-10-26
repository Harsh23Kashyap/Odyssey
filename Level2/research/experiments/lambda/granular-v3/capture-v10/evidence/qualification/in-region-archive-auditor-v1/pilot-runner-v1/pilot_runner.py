#!/usr/bin/env python3
"""Prepare and, only with a root-reviewed receipt, run the e760 auditor pilot.

The worker/query is never invoked here. The sole Lambda invocation is the
separately published posthoc auditor. Default operation is local-only prepare.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sys
import threading
import time
import uuid

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
STAGE = ROOT / "evidence/qualification/in-region-archive-auditor-v1/session-stage"
DEPLOY = ROOT / "evidence/qualification/in-region-archive-auditor-v1/deploy-stage-v1"
PACKAGE = DEPLOY / "package"
CONTROLLER_STAGE = ROOT / "evidence/qualification/in-region-archive-auditor-v1/controller-stage"
ATTEMPT = "e760a375-3e48-40f7-9dc1-39721a7613e4"
ATTEMPT_DIR = ROOT / "evidence/attempts/readiness/Q6-sf5-m10240-n2" / ATTEMPT
ANALYSIS_LEDGER = DEPLOY / "analysis-ledger.jsonl"
JOB_BUDGET = ROOT / "evidence/qualification/in-region-archive-auditor/job-budget.jsonl"
JOB_REGISTRY = ROOT / "evidence/qualification/in-region-archive-auditor/job-registry.jsonl"
SESSION_CAP = 1536
JOB_CAP = 46752
GLOBAL_CALL_CAP = 15584
REGION = "us-west-1"
PROFILE = "edinburgh-shyam"
ACCOUNT = "356764711652"
BUCKET = "harsh-lambda-full-v1-356764711652"


def canonical(value: object) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
                      allow_nan=False).encode("utf-8")


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def file_sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        while block := stream.read(1024 * 1024):
            h.update(block)
    return h.hexdigest()


def _load_controller_builder():
    path = CONTROLLER_STAGE / "archive_auditor_session.py"
    spec = importlib.util.spec_from_file_location("pilot_archive_auditor_session", path)
    if spec is None or spec.loader is None:
        raise RuntimeError("CONTROLLER_SESSION_BUILDER_UNAVAILABLE")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _local_object_ref(index: dict, key: str) -> dict:
    matches = []
    for row in index.get("artifacts", []):
        source = row.get("source", {})
        if source.get("key") == key:
            remote = row.get("remote_verification", {})
            ref = {k: source[k] for k in ("bucket", "key", "bytes", "sha256", "etag", "version_id")
                   if k in source}
            if remote.get("verification") != "DOWNLOADED_FULL_OBJECT_SHA256" or remote.get("sha256") != ref.get("sha256"):
                raise ValueError("E760_ARTIFACT_INDEX_FULL_GET_PROOF_MISSING:" + key)
            if len(remote.get("sha256", "")) != 64 or type(ref.get("bytes")) is not int:
                raise ValueError("E760_ARTIFACT_INDEX_LOCATOR_INVALID:" + key)
            matches.append((row, ref))
    if len(matches) != 1:
        raise ValueError("E760_ARTIFACT_REFERENCE_NOT_UNIQUE:" + key)
    row, ref = matches[0]
    local = ROOT / row["path"]
    if local.is_symlink() or not local.is_file() or local.stat().st_size != ref["bytes"] or file_sha(local) != ref["sha256"]:
        raise ValueError("E760_LOCAL_MIRROR_MISMATCH:" + key)
    return ref


def _helper_retention(index: dict, attempt_prefix: str, journal_path: Path) -> dict:
    receipt = _local_object_ref(index, attempt_prefix + "/trace/helper-capture-receipt.json")
    journal = _local_object_ref(index, attempt_prefix + "/trace/retained-chunks.jsonl")
    receipt_local = ROOT / next(row["path"] for row in index["artifacts"]
                                if row.get("source", {}).get("key") == receipt["key"])
    journal_local = ROOT / next(row["path"] for row in index["artifacts"]
                                if row.get("source", {}).get("key") == journal["key"])
    receipt_body = json.loads(receipt_local.read_bytes())
    if (receipt_body.get("attempt_id") != ATTEMPT or receipt_body.get("trace_complete") is not True
            or receipt_body.get("retained_chunk_count") != len(journal_local.read_text("utf-8").splitlines())):
        raise ValueError("E760_HELPER_RECEIPT_NOT_BOUND")
    supplemental = []
    for line in journal_local.read_text("utf-8").splitlines():
        row = json.loads(line)
        if row.get("outcome") == "RETAINED_UPLOAD":
            ref = json.loads(row["artifact_reference"])
            supplemental.append({"ordinal": row["ordinal"], "filename": row["original_filename"], **ref})
    return {"receipt": receipt, "journal": journal,
            "retained_chunk_count": receipt_body["retained_chunk_count"],
            "supplemental_objects": supplemental}


def build_e760_job(session_id: str) -> dict:
    if str(uuid.UUID(session_id)) != session_id:
        raise ValueError("SESSION_ID_NOT_CANONICAL")
    request_path = ATTEMPT_DIR / "request.json"
    artifact_index_path = ATTEMPT_DIR / "artifact-index.json"
    if any(p.is_symlink() or not p.is_file() for p in (request_path, artifact_index_path)):
        raise ValueError("E760_SOURCE_EVIDENCE_MISSING_OR_SYMLINK")
    request = json.loads(request_path.read_bytes())
    index = json.loads(artifact_index_path.read_bytes())
    if request.get("attempt_id") != ATTEMPT or request.get("mode") != "capture_only":
        raise ValueError("E760_REQUEST_IDENTITY_MISMATCH")
    if request.get("block") == "reserve" or request.get("campaign_id") != "lambda-granular-v3-capture-r10":
        raise ValueError("E760_NOT_NONRESERVE_CAMPAIGN_ATTEMPT")
    observation_key = request["artifact_prefix"].rstrip("/") + "/observation.json"
    observation_ref = _local_object_ref(index, observation_key)
    obs_path = ROOT / next(row["path"] for row in index["artifacts"]
                           if row.get("source", {}).get("key") == observation_key)
    observation = json.loads(obs_path.read_bytes())
    helper = _helper_retention(index, request["artifact_prefix"], ATTEMPT_DIR / "trace/retained-chunks.jsonl")
    builder = _load_controller_builder()
    manifest = builder.build_schema2_manifest(
        request, observation, {"artifact": observation_ref}, helper_retention=helper, mode="ANALYSIS")
    if manifest.get("attempt_id") != ATTEMPT or manifest.get("expected_request_id") != observation.get("request_id"):
        raise ValueError("E760_MANIFEST_SOURCE_BINDING_MISMATCH")
    if not manifest.get("chunks") or manifest.get("bucket") != BUCKET:
        raise ValueError("E760_MANIFEST_TRACE_OR_BUCKET_MISMATCH")
    return {"schema_version": 1, "session_id": session_id,
            "source_attempt_id": ATTEMPT, "source_request_sha256": file_sha(request_path),
            "source_artifact_index_sha256": file_sha(artifact_index_path),
            "source_observation_sha256": observation_ref["sha256"],
            "job_count": 1, "jobs": [{"schema_version": 1, "session_id": session_id,
                "job_number": 0, "mode": "ANALYSIS", "manifest": manifest}]}


def prepare(session_id: str, out_dir: Path) -> dict:
    out_dir = out_dir.resolve()
    if not out_dir.is_relative_to(ROOT) or out_dir.is_symlink():
        raise ValueError("OUTPUT_DIRECTORY_OUTSIDE_ROOT_OR_SYMLINK")
    out_dir.mkdir(parents=True, exist_ok=True)
    _package_bindings()
    package_receipt = json.loads((PACKAGE / "build-receipt.json").read_bytes())
    deployment = json.loads((PACKAGE / "deployment-config.json").read_bytes())
    if (file_sha(PACKAGE / "auditor.zip") != package_receipt["package_sha256"]
            or file_sha(PACKAGE / "deployment-config.json") != package_receipt["deployment_config_sha256"]):
        raise ValueError("PACKAGE_BUILD_RECEIPT_CHANGED")
    plan = build_e760_job(session_id)
    job_ledger = _job_ledger_snapshot()
    sys.path.insert(0, str(DEPLOY))
    import admission
    budget_snapshot = admission.query_snapshot()
    plan_path = out_dir / "job-plan.json"
    if plan_path.exists() or plan_path.is_symlink():
        raise ValueError("JOB_PLAN_OUTPUT_EXISTS")
    plan_bytes = canonical(plan) + b"\n"
    _write_new(plan_path, plan_bytes)
    plan_sha = sha(plan_bytes)
    config_sha = file_sha(PACKAGE / "deployment-config.json")
    review = {
        "schema_version": 1, "status": "PENDING_ROOT_REVIEW",
        "action": "RECORD_ANALYSIS_DISPATCH",
        "pilot_action": "RUN_ONE_POSTHOC_ANALYSIS_SESSION",
        "account": ACCOUNT, "region": REGION, "profile": PROFILE,
        "function_name": "harsh-lambda-granular-v3-r10-analysis-" + package_receipt["package_sha256"][:12],
        "function_arn": None, "published_function_version": None,
        "package_sha256": package_receipt["package_sha256"],
        "source_manifest_sha256": package_receipt["source_manifest_sha256"],
        "dependency_lock_sha256": package_receipt["dependency_lock_sha256"],
        "deployment_config_sha256": config_sha,
        "build_receipt_sha256": file_sha(PACKAGE / "build-receipt.json"),
        "workflow_scripts": package_receipt["workflow_scripts"],
        "job_plan_sha256": plan_sha,
        "snapshot_analysis_jobs": job_ledger["count"],
        "snapshot_job_budget_sha256": job_ledger["budget_sha256"],
        "snapshot_job_registry_sha256": job_ledger["registry_sha256"],
        "session_id": session_id, "source_attempt_id": ATTEMPT,
        "analysis_max_sessions": SESSION_CAP, "analysis_max_jobs": JOB_CAP,
        "global_attempt_ceiling": GLOBAL_CALL_CAP,
        "snapshot_query_dispatches": budget_snapshot["query_dispatches"],
        "snapshot_analysis_dispatches": budget_snapshot["analysis_dispatches"],
        "snapshot_combined_dispatches": budget_snapshot["combined_dispatches"],
        "snapshot_fingerprint": budget_snapshot["snapshot_fingerprint"],
        "controller_source_sha256": budget_snapshot["controller_source_sha256"],
        "snapshot_analysis_jobs": job_ledger["count"],
        "snapshot_job_budget_sha256": job_ledger["budget_sha256"],
        "snapshot_job_registry_sha256": job_ledger["registry_sha256"],
        "reserve_integrity_only_authorized": False, "reserve_human_readable_output": False,
        "cross_ledger_mode": "QUERY_DISPATCH_FROZEN",
        "query_dispatch_freeze_receipt": {"path": "", "sha256": ""},
        "approval_scope": "one nonreserve e760 trace analysis job; no worker/query invoke; no reserve access",
    }
    review_path = out_dir / "root-review-template.json"
    _write_new(review_path, canonical(review) + b"\n")
    evidence = {
        "schema_version": 1, "status": "PREPARED_LOCAL_ONLY",
        "session_id": session_id, "job_plan_sha256": plan_sha,
        "package_sha256": package_receipt["package_sha256"],
        "package_source_manifest_sha256": package_receipt["source_manifest_sha256"],
        "deployment_config_sha256": config_sha,
        "build_receipt_sha256": file_sha(PACKAGE / "build-receipt.json"),
        "session_source_sha256": deployment["session_source_sha256"],
        "e760_request_sha256": file_sha(ATTEMPT_DIR / "request.json"),
        "e760_artifact_index_sha256": file_sha(ATTEMPT_DIR / "artifact-index.json"),
        "e760_trace_audit_sha256": file_sha(ATTEMPT_DIR / "trace-audit.json"),
        "e760_helper_join_sha256": file_sha(ATTEMPT_DIR / "helper-capture-join.json"),
        "job_assignment_ledger_count": job_ledger["count"],
        "job_budget_ledger_sha256": job_ledger["budget_sha256"],
        "job_registry_ledger_sha256": job_ledger["registry_sha256"],
        "global_budget_snapshot_fingerprint": budget_snapshot["snapshot_fingerprint"],
        "query_dispatch_count": budget_snapshot["query_dispatches"],
        "analysis_session_count": budget_snapshot["analysis_dispatches"],
        "combined_dispatch_count": budget_snapshot["combined_dispatches"],
        "invoke_performed": False, "s3_mutations": 0, "lambda_mutations": 0,
    }
    _write_new(out_dir / "preparation-receipt.json", canonical(evidence) + b"\n")
    return evidence


def _write_new(path: Path, data: bytes) -> None:
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "wb", closefd=False) as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
    finally:
        os.close(fd)
    directory_fd = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(directory_fd)
    finally:
        os.close(directory_fd)


def _request_with_concurrent_poll(lam, request: dict, output_dir: Path, poll_loop,
                                  *, join_timeout: float = 980.0) -> tuple[dict, dict | None]:
    """Invoke once; persist response in worker before any S3 polling can fail."""
    outcome = {"done": False, "response": None, "error": None}

    def invoke_once():
        try:
            response = lam.invoke(**request)
            payload_stream = response["Payload"]
            payload = payload_stream.read()
            payload_stream.close()
            normalized = {key: value for key, value in response.items() if key != "Payload"}
            normalized["Payload"] = payload.decode("utf-8", "strict")
            normalized["PayloadBytes"] = len(payload)
            normalized["PayloadSHA256"] = sha(payload)
            # Fsync the exact successful SDK response before returning the result
            # to the polling thread or allowing any later cloud operation.
            _write_new(output_dir / "invoke-response.json", canonical(normalized) + b"\n")
            outcome["response"] = normalized
            outcome["response_sha256"] = file_sha(output_dir / "invoke-response.json")
        except BaseException as error:
            outcome["error"] = {"type": type(error).__name__, "message": str(error)[:2048]}
            try:
                _write_new(output_dir / "invoke-transport-error.json",
                           canonical({"record_type": "INVOKE_TRANSPORT_ERROR",
                                      "error": outcome["error"],
                                      "retry_prohibited": True}) + b"\n")
            except BaseException:
                pass
        finally:
            outcome["done"] = True

    thread = threading.Thread(target=invoke_once, name="auditor-invoke-once", daemon=False)
    thread.start()
    poll_error = None
    try:
        poll_loop(outcome)
    except BaseException as error:
        poll_error = {"type": type(error).__name__, "message": str(error)[:2048]}
        _write_new(output_dir / "poll-transport-error.json",
                   canonical({"record_type": "RESULT_POLL_OR_CLOSE_ERROR",
                              "error": poll_error,
                              "session_id": json.loads(request["Payload"].decode()).get("session_id")
                              if isinstance(request.get("Payload"), bytes) else None,
                              "invoke_retry_prohibited": True}) + b"\n")
    finally:
        thread.join(join_timeout)
        if thread.is_alive():
            # SDK read_timeout is bounded below this wait. Never leave a live
            # invocation thread behind and never issue another invoke.
            _write_new(output_dir / "invoke-still-running-ambiguous.json",
                       canonical({"status": "AMBIGUOUS_TRANSPORT", "retry_prohibited": True}) + b"\n")
            thread.join()
    return outcome, poll_error


def _read_s3_json(s3, key: str, *, required: bool = True, proof_sink: dict | None = None,
                  raw_path: Path | None = None) -> dict | None:
    try:
        got = s3.get_object(Bucket=BUCKET, Key=key)
    except Exception as e:
        code = getattr(e, "response", {}).get("Error", {}).get("Code")
        if not required and code in {"NoSuchKey", "NotFound", "404"}:
            return None
        raise
    body = got["Body"]
    raw = body.read()
    body.close()
    # Retain the exact S3 response bytes before validating length, JSON shape,
    # worker identity, or semantic proof. Partial/failed results remain
    # diagnosable locally without another GET.
    if raw_path is not None:
        raw_path.parent.mkdir(parents=True, exist_ok=True)
        _write_new(raw_path, raw)
    if type(got.get("ContentLength")) is int and got["ContentLength"] != len(raw):
        raise ValueError("SESSION_OBJECT_CONTENT_LENGTH_MISMATCH:" + key)
    if proof_sink is not None:
        proof_sink[key] = {"key": key, "bytes": len(raw), "sha256": sha(raw),
                           "etag": got.get("ETag"), "version_id": got.get("VersionId"),
                           "full_get": True}
    try:
        value = json.loads(raw)
    except (ValueError, UnicodeDecodeError):
        raise ValueError("SESSION_OBJECT_JSON_INVALID:" + key) from None
    if not isinstance(value, dict):
        raise ValueError("SESSION_OBJECT_JSON_SHAPE:" + key)
    return value


def _put_immutable(s3, key: str, body: bytes) -> dict:
    try:
        put = s3.put_object(Bucket=BUCKET, Key=key, Body=body, ContentType="application/json",
                            ChecksumSHA256=base64.b64encode(hashlib.sha256(body).digest()).decode("ascii"),
                            IfNoneMatch="*")
    except Exception as e:
        code = getattr(e, "response", {}).get("Error", {}).get("Code")
        if code in {"PreconditionFailed", "ConditionalRequestConflict", "412"}:
            raise RuntimeError("IMMUTABLE_SESSION_KEY_CONFLICT:" + key) from None
        raise
    get_args = {"Bucket": BUCKET, "Key": key}
    version_id = put.get("VersionId") if isinstance(put, dict) else None
    etag = put.get("ETag") if isinstance(put, dict) else None
    if version_id not in (None, "", "null"):
        get_args["VersionId"] = version_id
    elif etag:
        get_args["IfMatch"] = etag
    else:
        raise ValueError("IMMUTABLE_SESSION_PUT_RETURNED_NO_VERSION_OR_ETAG:" + key)
    got = s3.get_object(**get_args)
    raw = got["Body"].read()
    got["Body"].close()
    if raw != body or got.get("ContentLength") != len(body) or sha(raw) != sha(body):
        raise ValueError("SESSION_OBJECT_FULL_GET_MISMATCH:" + key)
    return {"key": key, "bytes": len(body), "sha256": sha(body),
            "version_id": got.get("VersionId", version_id), "etag": got.get("ETag", etag),
            "full_get_sha256": sha(raw)}


def _assert_session_namespace_empty(s3, keys: list[str]) -> None:
    """Use exact-key HEADs only; never list a session prefix or reuse prior state."""
    for key in keys:
        try:
            s3.head_object(Bucket=BUCKET, Key=key)
        except Exception as error:
            code = getattr(error, "response", {}).get("Error", {}).get("Code")
            status = getattr(error, "response", {}).get("ResponseMetadata", {}).get("HTTPStatusCode")
            if code in {"NoSuchKey", "NotFound", "404"} or status == 404:
                continue
            raise
        raise ValueError("PILOT_SESSION_KEY_ALREADY_EXISTS:" + key)


def _job_ledger_snapshot() -> dict:
    """Read and reconcile the controller-stage dual job ledgers without mutation."""
    rows = []
    paths = (JOB_BUDGET, JOB_REGISTRY)
    digests = []
    for path, label in zip(paths, ("BUDGET", "REGISTRY")):
        seen_attempts = set()
        if path.is_symlink():
            raise ValueError("AUDITOR_JOB_" + label + "_LEDGER_SYMLINK")
        digest = hashlib.sha256()
        target_rows = []
        if path.exists():
            with path.open("rb") as stream:
                for ordinal, line in enumerate(stream):
                    digest.update(line)
                    if not line.endswith(b"\n"):
                        raise ValueError("AUDITOR_JOB_" + label + "_LEDGER_TORN")
                    row = json.loads(line)
                    try:
                        session_id = str(uuid.UUID(row.get("session_id")))
                        attempt_id = str(uuid.UUID(row.get("attempt_id")))
                    except (ValueError, TypeError, AttributeError) as error:
                        raise ValueError("AUDITOR_JOB_" + label + "_LEDGER_UUID_INVALID") from error
                    if (row.get("schema_version") != 1 or row.get("record_type") != "AUDIT_JOB_ASSIGNMENT"
                            or row.get("ordinal") != ordinal or row.get("charge") != "CONSUMED_NO_REFUND"
                            or session_id != row.get("session_id") or attempt_id != row.get("attempt_id")
                            or not isinstance(row.get("manifest_sha256"), str)
                            or len(row["manifest_sha256"]) != 64
                            or any(c not in "0123456789abcdef" for c in row["manifest_sha256"])
                            or type(row.get("job_number")) is not int
                            or not 0 <= row["job_number"] < 64):
                        raise ValueError("AUDITOR_JOB_" + label + "_LEDGER_ROW_INVALID")
                    if attempt_id in seen_attempts:
                        raise ValueError("AUDITOR_JOB_" + label + "_LEDGER_ATTEMPT_REPLAY")
                    seen_attempts.add(attempt_id)
                    target_rows.append(row)
        rows.append(target_rows)
        digests.append(digest.hexdigest())
    if rows[0] != rows[1]:
        raise ValueError("AUDITOR_JOB_BUDGET_REGISTRY_DISAGREEMENT")
    if len(rows[0]) > JOB_CAP:
        raise ValueError("AUDITOR_JOB_ASSIGNMENT_CAP_EXCEEDED")
    return {"count": len(rows[0]), "rows": rows[0],
            "budget_sha256": digests[0], "registry_sha256": digests[1]}


def _charge_dispatch(plan_path: Path, review_path: Path, review_sha: str) -> dict:
    """Append session and exact-job charges under the two canonical locks."""
    sys.path.insert(0, str(DEPLOY))
    import admission
    package = _package_bindings()
    plan_info, plan_sha = admission.validate_job_plan(plan_path)
    review = admission._load_review(review_path, review_sha, package, plan_sha)
    if review.get("analysis_max_jobs") != JOB_CAP or review.get("analysis_max_sessions") != SESSION_CAP:
        raise ValueError("PILOT_REVIEW_CAPS_MISMATCH")
    if len(plan_info["plan"]["jobs"]) != 1 or plan_info["reserve_present"]:
        raise ValueError("PILOT_REQUIRES_ONE_NONRESERVE_JOB")
    lock_path = admission._shared_lock_path()
    job_lock_path = JOB_BUDGET.with_suffix(JOB_BUDGET.suffix + ".lock")
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    job_lock_path.parent.mkdir(parents=True, exist_ok=True)
    import fcntl
    with lock_path.open("a+b") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            with job_lock_path.open("a+b") as job_lock:
                fcntl.flock(job_lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                try:
                    snapshot = admission.query_snapshot()
                    existing = _ledger_totals()
                    jobs = _job_ledger_snapshot()
                    if snapshot["snapshot_fingerprint"] != review["snapshot_fingerprint"]:
                        raise RuntimeError("ADMISSION_SNAPSHOT_CHANGED_BEFORE_CHARGE")
                    if (jobs["count"] != review.get("snapshot_analysis_jobs")
                            or jobs["budget_sha256"] != review.get("snapshot_job_budget_sha256")
                            or jobs["registry_sha256"] != review.get("snapshot_job_registry_sha256")):
                        raise RuntimeError("AUDITOR_JOB_LEDGER_CHANGED_AFTER_REVIEW")
                    if snapshot["combined_dispatches"] >= GLOBAL_CALL_CAP:
                        raise RuntimeError("GLOBAL_15584_DISPATCH_CAP_REACHED")
                    if snapshot["analysis_dispatches"] >= SESSION_CAP:
                        raise RuntimeError("ANALYSIS_1536_SESSION_CAP_REACHED")
                    if jobs["count"] + len(plan_info["plan"]["jobs"]) > JOB_CAP:
                        raise RuntimeError("ANALYSIS_46752_JOB_CAP_REACHED")
                    if plan_info["plan"]["session_id"] in existing["session_ids"]:
                        raise ValueError("ANALYSIS_SESSION_ALREADY_DISPATCHED")
                    if any(row["attempt_id"] == ATTEMPT and row["manifest_sha256"] !=
                           sha(canonical(plan_info["plan"]["jobs"][0]["manifest"])) for row in jobs["rows"]):
                        raise ValueError("AUDITOR_ATTEMPT_MANIFEST_REPLAY_CONFLICT")
                    row = {"record_type": "DISPATCH", "schema_version": 1, "block": "analysis",
                           "campaign_id": "lambda-granular-v3-capture-r10",
                           "attempt_id": plan_info["plan"]["session_id"],
                           "session_id": plan_info["plan"]["session_id"],
                           "dispatch_started_utc_ns": time.time_ns(),
                           "job_count": len(plan_info["plan"]["jobs"]), "job_plan_sha256": plan_sha,
                           "reserve_integrity_only": False, "function_arn": review["function_arn"],
                           "published_function_version": str(review["published_function_version"]),
                           "package_sha256": package["package_sha256"],
                           "source_manifest_sha256": package["source_manifest_sha256"],
                           "global_attempt_ceiling": GLOBAL_CALL_CAP,
                           "analysis_session_ceiling": SESSION_CAP, "analysis_job_ceiling": JOB_CAP,
                           "pre_dispatch_combined_count": snapshot["combined_dispatches"],
                           "pre_dispatch_query_count": snapshot["query_dispatches"],
                           "pre_dispatch_analysis_count": snapshot["analysis_dispatches"],
                           "pre_dispatch_analysis_ledger_sha256": snapshot["analysis_ledger_sha256"],
                           "pre_dispatch_snapshot_fingerprint": snapshot["snapshot_fingerprint"],
                           "freeze_receipt_sha256": review["query_dispatch_freeze_receipt"]["sha256"],
                           "pre_dispatch_analysis_jobs": jobs["count"],
                           "pre_dispatch_job_budget_sha256": jobs["budget_sha256"],
                           "pre_dispatch_job_registry_sha256": jobs["registry_sha256"]}
                    line = canonical(row) + b"\n"
                    fd = os.open(ANALYSIS_LEDGER, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
                    try:
                        with os.fdopen(fd, "ab", closefd=False) as stream:
                            stream.write(line); stream.flush(); os.fsync(stream.fileno())
                    finally:
                        os.close(fd)
                    manifest_sha = sha(canonical(plan_info["plan"]["jobs"][0]["manifest"]))
                    ordinal = jobs["count"]
                    assignment = {"schema_version": 1, "record_type": "AUDIT_JOB_ASSIGNMENT",
                        "attempt_id": ATTEMPT, "manifest_sha256": manifest_sha,
                        "session_id": plan_info["plan"]["session_id"], "job_number": 0,
                        "ordinal": ordinal, "charge": "CONSUMED_NO_REFUND"}
                    for path in (JOB_BUDGET, JOB_REGISTRY):
                        with path.open("ab") as stream:
                            stream.write(canonical(assignment) + b"\n")
                            stream.flush(); os.fsync(stream.fileno())
                    return {"dispatch": row, "dispatch_sha256": sha(line),
                            "assignment": assignment, "assignment_sha256": sha(canonical(assignment) + b"\n"),
                            "ledger": str(ANALYSIS_LEDGER), "job_budget": str(JOB_BUDGET),
                            "job_registry": str(JOB_REGISTRY)}
                finally:
                    fcntl.flock(job_lock.fileno(), fcntl.LOCK_UN)
        finally:
            fcntl.flock(lock.fileno(), fcntl.LOCK_UN)


def _ledger_totals() -> dict:
    sessions = jobs = 0
    session_ids = set()
    if ANALYSIS_LEDGER.is_symlink():
        raise ValueError("ANALYSIS_LEDGER_SYMLINK_FORBIDDEN")
    if ANALYSIS_LEDGER.exists():
        with ANALYSIS_LEDGER.open("rb") as f:
            for line in f:
                if not line.endswith(b"\n"):
                    raise ValueError("ANALYSIS_LEDGER_TORN_RECORD")
                row = json.loads(line)
                if row.get("record_type") == "DISPATCH":
                    sessions += 1
                    sid = row.get("session_id", row.get("attempt_id"))
                    if not isinstance(sid, str) or sid in session_ids:
                        raise ValueError("ANALYSIS_LEDGER_DUPLICATE_OR_INVALID_SESSION")
                    session_ids.add(sid)
                    count = row.get("job_count", 0)
                    if type(count) is not int or not 0 <= count <= 64:
                        raise ValueError("ANALYSIS_LEDGER_INVALID_JOB_COUNT")
                    jobs += count
    return {"sessions": sessions, "jobs": jobs, "session_ids": session_ids}


def _package_bindings() -> dict:
    receipt = json.loads((PACKAGE / "build-receipt.json").read_bytes())
    config_raw = (PACKAGE / "deployment-config.json").read_bytes()
    if (file_sha(PACKAGE / "auditor.zip") != receipt["package_sha256"]
            or file_sha(PACKAGE / "source-manifest.json") != receipt["source_manifest_sha256"]
            or file_sha(PACKAGE / "dependency-lock.json") != receipt["dependency_lock_sha256"]
            or sha(config_raw) != receipt["deployment_config_sha256"]):
        raise ValueError("PACKAGE_BINDING_INVALID")
    if (receipt.get("mock_tests", {}).get("status") != "PASS"
            or receipt.get("deployment_mock_tests", {}).get("status") != "PASS"
            or receipt.get("package_import", {}).get("status") != "PASS"
            or receipt.get("reproducibility") != "two consecutive independently assembled ZIP byte streams matched"):
        raise ValueError("PACKAGE_QUALIFICATION_RECEIPT_NOT_PASS")
    scripts = {name: file_sha(DEPLOY / name) for name in
               ("package_builder.py", "deploy_auditor.py", "admission.py", "test_deploy_recipe.py")}
    if scripts != receipt["workflow_scripts"]:
        raise ValueError("PACKAGE_WORKFLOW_SOURCE_CHANGED")
    return {"package_sha256": receipt["package_sha256"],
            "source_manifest_sha256": receipt["source_manifest_sha256"],
            "dependency_lock_sha256": receipt["dependency_lock_sha256"],
            "deployment_config_sha256": sha(config_raw),
            "build_receipt_sha256": file_sha(PACKAGE / "build-receipt.json"),
            "workflow_scripts": receipt["workflow_scripts"]}


def verify_return(plan: dict, start: dict, result: dict, end: dict, local_audit: dict,
                  package: dict, session_source_sha: str) -> dict:
    session = plan["session_id"]
    job = plan["jobs"][0]
    manifest = job["manifest"]
    audit = result.get("audit", {})
    expected_manifest_sha = sha(canonical(manifest))
    if start.get("session_id") != session or end.get("session_id") != session:
        raise ValueError("RETURN_SESSION_ID_MISMATCH")
    if start.get("session_source_sha256") != session_source_sha or end.get("session_source_sha256") != session_source_sha:
        raise ValueError("RETURN_SESSION_SOURCE_MISMATCH")
    if start.get("auditor_code_sha256") != package["package_sha256"] or end.get("auditor_code_sha256") != package["package_sha256"]:
        raise ValueError("RETURN_CODE_SHA_MISMATCH")
    if result.get("session_id") != session or result.get("job_number") != 0 or result.get("mode") != "ANALYSIS":
        raise ValueError("RETURN_JOB_IDENTITY_MISMATCH")
    if result.get("status") != "VERIFIED" or audit.get("byte_verification_complete") is not True or audit.get("trace_integrity_status") != "COMPLETE":
        raise ValueError("RETURN_NOT_FULLY_VERIFIED")
    if (end.get("status") != "CLOSED" or end.get("next_job_number") != 1
            or end.get("jobs_succeeded") != 1 or end.get("jobs_failed") != 0):
        raise ValueError("RETURN_SESSION_NOT_CLEANLY_CLOSED")
    if (audit.get("attempt") != {key: manifest[key] for key in
            ("campaign_id", "block", "cell_id", "attempt_id")}
            or audit.get("original_query_request_id") != manifest.get("expected_request_id")
            or audit.get("process_uuid") != manifest.get("expected_process_uuid")
            or audit.get("source_identities") != manifest.get("expected_source_identities")):
        raise ValueError("RETURN_ORIGINAL_WORKER_IDENTITY_MISMATCH")
    if audit.get("manifest_sha256") != expected_manifest_sha:
        raise ValueError("RETURN_MANIFEST_SHA_MISMATCH")
    if audit.get("auditor_code_sha256") != package["package_sha256"]:
        raise ValueError("RETURN_AUDITOR_CODE_SHA_MISMATCH")
    config = json.loads((PACKAGE / "deployment-config.json").read_bytes())
    if audit.get("auditor_source_sha256") != config["core_deployment"]["auditor_source_sha256"]:
        raise ValueError("RETURN_AUDITOR_SOURCE_SHA_MISMATCH")
    if audit.get("trace_reader_sha256") != config["core_deployment"]["trace_reader_sha256"]:
        raise ValueError("RETURN_TRACE_READER_SHA_MISMATCH")
    expected = {row["key"]: row for row in [manifest["observation"], *manifest["chunks"]]}
    if manifest.get("helper_retention"):
        expected[manifest["helper_retention"]["receipt"]["key"]] = manifest["helper_retention"]["receipt"]
        expected[manifest["helper_retention"]["journal"]["key"]] = manifest["helper_retention"]["journal"]
        expected.update({row["key"]: row for row in manifest.get("supplemental_objects", [])})
    proofs = audit.get("objects")
    if not isinstance(proofs, list) or {row.get("key") for row in proofs} != set(expected):
        raise ValueError("RETURN_FULL_GET_OBJECT_COVERAGE_MISMATCH")
    for proof in proofs:
        ref = expected[proof["key"]]
        if (proof.get("sha256") != ref["sha256"] or proof.get("bytes") != ref["bytes"]
                or proof.get("verification") != "DOWNLOADED_FULL_OBJECT_SHA256"):
            raise ValueError("RETURN_OBJECT_HASH_OR_LENGTH_MISMATCH")
    total_bytes = sum(ref["bytes"] for ref in expected.values())
    if (audit.get("object_count") != len(expected)
            or audit.get("expected_object_count") != len(expected)
            or audit.get("expected_total_bytes") != total_bytes
            or audit.get("total_bytes_full_get_verified") != total_bytes):
        raise ValueError("RETURN_OBJECT_TOTAL_BINDING_MISMATCH")
    remote_trace = audit.get("trace_audit", {})
    compare_keys = ("complete", "events", "unfinished_spans", "errors", "warning",
                    "boundary_event_counts", "inclusive_overlapping_duration_sums_ns",
                    "identity_coverage")
    if any(remote_trace.get(key) != local_audit.get(key) for key in compare_keys):
        raise ValueError("RETURN_LOCAL_ACCEPTED_TRACE_AUDIT_MISMATCH")
    return {"verified": True, "session_id": session, "manifest_sha256": expected_manifest_sha,
            "object_count": len(proofs), "full_get_bytes": audit.get("total_bytes_full_get_verified"),
            "trace_events": remote_trace["events"], "trace_complete": True,
            "original_attempt_id": ATTEMPT, "worker_invocations": 0}


def run_pilot(plan_path: Path, review_path: Path, review_sha: str, output_dir: Path) -> dict:
    """Live AWS mode; intentionally requires separate future root authorization."""
    package = _package_bindings()
    sys.path.insert(0, str(DEPLOY))
    import admission
    plan_info, plan_sha = admission.validate_job_plan(plan_path)
    review = admission._load_review(review_path, review_sha, package, plan_sha)
    if (review.get("action") != "RECORD_ANALYSIS_DISPATCH"
            or review.get("pilot_action") != "RUN_ONE_POSTHOC_ANALYSIS_SESSION"
            or review.get("session_id") != plan_info["plan"]["session_id"]):
        raise ValueError("PILOT_ROOT_REVIEW_SCOPE_MISMATCH")
    if review.get("analysis_max_jobs") != JOB_CAP or review.get("analysis_max_sessions") != SESSION_CAP:
        raise ValueError("PILOT_ROOT_REVIEW_CAPS_MISMATCH")
    if len(plan_info["plan"]["jobs"]) != 1 or plan_info["reserve_present"]:
        raise ValueError("PILOT_ONLY_ACCEPTS_ONE_NONRESERVE_JOB")
    output_dir = output_dir.resolve()
    if not output_dir.is_relative_to(ROOT) or output_dir.exists() or output_dir.is_symlink():
        raise ValueError("RUN_OUTPUT_DIRECTORY_MUST_BE_FRESH_AND_IN_ROOT")
    output_dir.mkdir(parents=True, exist_ok=False)
    session_objects_dir = output_dir / "session-objects"
    session_objects_dir.mkdir()

    import boto3
    from botocore.config import Config
    aws = boto3.Session(profile_name=PROFILE, region_name=REGION)
    cfg = Config(connect_timeout=15, read_timeout=960, max_pool_connections=4,
                 retries={"mode": "standard", "total_max_attempts": 1})
    sts = aws.client("sts", config=cfg)
    identity = sts.get_caller_identity()
    if identity.get("Account") != ACCOUNT or not str(identity.get("Arn", "")).endswith(":user/harsh"):
        raise ValueError("AWS_CALLER_IDENTITY_MISMATCH")
    lam = aws.client("lambda", config=cfg)
    live = lam.get_function_configuration(FunctionName=review["function_name"],
                                          Qualifier=str(review["published_function_version"]))
    _validate_live_function(live, review, package)
    s3 = aws.client("s3", config=cfg)
    session_id = plan_info["plan"]["session_id"]
    base = json.loads((PACKAGE / "deployment-config.json").read_bytes())["session_prefix"] + "/" + session_id
    _assert_session_namespace_empty(s3, [base + suffix for suffix in (
        "/START.json", "/jobs/job-00000000.json", "/results/job-00000000.json",
        "/CLOSE.json", "/END.json")])
    # Charge before any S3 job publication or auditor invoke. Once fsynced,
    # failures and ambiguous transport remain counted and are never retried.
    dispatch = _charge_dispatch(plan_path, review_path, review_sha)
    _write_new(output_dir / "dispatch-receipt.json", canonical(dispatch) + b"\n")
    job = plan_info["plan"]["jobs"][0]
    job_body = canonical(job)
    invoke_event = {"session_id": session_id}
    job_receipt = _put_immutable(s3, base + "/jobs/job-00000000.json", job_body)
    _write_new(output_dir / "job-published.json", canonical(job_receipt) + b"\n")
    invoke_request = {"FunctionName": review["function_name"],
                      "Qualifier": str(review["published_function_version"]),
                      "InvocationType": "RequestResponse", "Payload": canonical(invoke_event)}
    _write_new(output_dir / "invoke-request.json", canonical({k: (v.decode() if isinstance(v, bytes) else v)
                for k, v in invoke_request.items()}) + b"\n")
    invoke_started = {"record_type": "INVOKE_STARTED", "session_id": session_id,
                      "dispatch_sha256": dispatch["dispatch_sha256"],
                      "invoke_request_sha256": file_sha(output_dir / "invoke-request.json"),
                      "started_utc_ns": time.time_ns(), "retry_policy": "NO_RETRY_AFTER_CALL_BEGINS"}
    _write_new(output_dir / "invoke-started.json", canonical(invoke_started) + b"\n")

    polling = {"result": None, "proofs": {}}
    def poll_results(outcome):
        deadline = time.monotonic() + 830
        while time.monotonic() < deadline:
            polling["result"] = _read_s3_json(
                s3, base + "/results/job-00000000.json", required=False,
                proof_sink=polling["proofs"],
                raw_path=session_objects_dir / "results/job-00000000.json")
            if polling["result"] is not None:
                close_body = canonical({"schema_version": 1, "session_id": session_id,
                                        "next_job_number": 1})
                close_receipt = _put_immutable(s3, base + "/CLOSE.json", close_body)
                _write_new(output_dir / "close-published.json", canonical(close_receipt) + b"\n")
                break
            if outcome["done"]:
                break
            time.sleep(1.0)

    outcome, poll_error = _request_with_concurrent_poll(
        lam, invoke_request, output_dir, poll_results, join_timeout=980.0)
    if (output_dir / "invoke-still-running-ambiguous.json").exists():
        raise RuntimeError("INVOKE_TRANSPORT_AMBIGUOUS_NO_RETRY")
    if poll_error is not None:
        raise RuntimeError("RESULT_POLL_OR_CLOSE_FAILED_AFTER_INVOKE; response evidence retained")
    if outcome["error"] is not None:
        _write_new(output_dir / "ambiguous-invoke.json", canonical({
            "status": "AMBIGUOUS_TRANSPORT", "error": outcome["error"],
            "session_id": session_id, "retry_prohibited": True,
            "response_error_receipt_sha256": file_sha(output_dir / "invoke-transport-error.json")
                if (output_dir / "invoke-transport-error.json").is_file() else None}) + b"\n")
        raise RuntimeError("INVOKE_TRANSPORT_AMBIGUOUS_NO_RETRY")
    response = outcome["response"]
    if response is None or not (output_dir / "invoke-response.json").is_file():
        raise RuntimeError("INVOKE_RESPONSE_NOT_DURABLY_RECORDED")
    if response.get("StatusCode") != 200 or response.get("FunctionError"):
        raise RuntimeError("AUDITOR_INVOKE_RETURNED_FUNCTION_ERROR")
    session_get_proofs = polling["proofs"]
    result_doc = polling["result"]
    start_doc = _read_s3_json(s3, base + "/START.json", proof_sink=session_get_proofs,
                              raw_path=session_objects_dir / "START.json")
    if result_doc is None:
        result_doc = _read_s3_json(s3, base + "/results/job-00000000.json",
                                   proof_sink=session_get_proofs,
                                   raw_path=session_objects_dir / "results/job-00000000.json")
        close_body = canonical({"schema_version": 1, "session_id": session_id, "next_job_number": 1})
        close_receipt = _put_immutable(s3, base + "/CLOSE.json", close_body)
        _write_new(output_dir / "close-published.json", canonical(close_receipt) + b"\n")
    end_doc = _read_s3_json(s3, base + "/END.json", proof_sink=session_get_proofs,
                            raw_path=session_objects_dir / "END.json")
    _write_new(output_dir / "session-object-full-get-proofs.json",
               canonical({"schema_version": 1, "objects": session_get_proofs}) + b"\n")
    document_rows = []
    for relative in (Path("START.json"), Path("results/job-00000000.json"), Path("END.json")):
        saved = session_objects_dir / relative
        if not saved.is_file():
            raise ValueError("SESSION_OBJECT_RAW_DOCUMENT_NOT_DURABLE:" + relative.as_posix())
        document_rows.append({"path": str(saved.relative_to(output_dir)),
                              "bytes": saved.stat().st_size, "sha256": file_sha(saved)})
    _write_new(output_dir / "session-object-documents-index.json",
               canonical({"schema_version": 1, "documents": document_rows}) + b"\n")
    plan = plan_info["plan"]
    local_audit = json.loads((ATTEMPT_DIR / "trace-audit.json").read_bytes())
    verified = verify_return(plan, start_doc, result_doc, end_doc, local_audit, package,
                             json.loads((PACKAGE / "deployment-config.json").read_bytes())["session_source_sha256"])
    terminal = {"schema_version": 1, "session_id": session_id,
                "terminal_status": "COMPLETED", "verified_summary": verified,
                "dispatch_sha256": dispatch["dispatch_sha256"],
                "invoke_response_sha256": file_sha(output_dir / "invoke-response.json"),
                "start_sha256": sha(canonical(start_doc)), "result_sha256": sha(canonical(result_doc)),
                "end_sha256": sha(canonical(end_doc)), "worker_invocations": 0,
                "reserve_human_readable": False, "sealed_integrity_only": False}
    _write_new(output_dir / "terminal-evidence.json", canonical(terminal) + b"\n")
    terminal_row = admission._record_terminal(session_id, "OUTCOME", "COMPLETED",
                                               output_dir / "terminal-evidence.json")
    _write_new(output_dir / "terminal-ledger-receipt.json", canonical(terminal_row) + b"\n")
    return {"terminal": terminal, "ledger": terminal_row}


def _validate_live_function(actual: dict, review: dict, package: dict) -> None:
    code_sha = base64.b64decode(actual["CodeSha256"], validate=True).hex()
    config = json.loads((PACKAGE / "deployment-config.json").read_bytes())
    exact = {"FunctionArn": review["function_arn"], "Version": str(review["published_function_version"]),
             "Runtime": "python3.13", "Architectures": ["x86_64"],
             "Handler": "session_handler.lambda_handler",
             "Role": "arn:aws:iam::356764711652:role/LambdaBasicExecutionRole-harsh",
             "MemorySize": 3072, "Timeout": 900,
             "EphemeralStorage": {"Size": 10240}}
    if any(actual.get(k) != v for k, v in exact.items()) or code_sha != package["package_sha256"]:
        raise ValueError("LIVE_FUNCTION_IDENTITY_OR_CONFIG_MISMATCH")
    env = actual.get("Environment", {}).get("Variables", {})
    expected_env = {"AUDITOR_CODE_SHA256": package["package_sha256"],
                    "AUDITOR_SESSION_CONFIG": canonical(config).decode()}
    if env != expected_env:
        raise ValueError("LIVE_FUNCTION_ENVIRONMENT_MISMATCH")
    if actual.get("State") != "Active" or actual.get("LastUpdateStatus") not in (None, "Successful"):
        raise ValueError("LIVE_FUNCTION_NOT_ACTIVE")


def main() -> int:
    ap = argparse.ArgumentParser()
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--prepare", action="store_true", help="derive exact e760 job and root-review template; local only")
    mode.add_argument("--run-reviewed", action="store_true", help="AWS S3 publish and one auditor RequestResponse invocation")
    ap.add_argument("--session-id", default="c91b39b1-28fb-4e54-990a-82ffcc6b7481")
    ap.add_argument("--output-dir", type=Path, default=HERE / "pilot-output")
    ap.add_argument("--job-plan", type=Path)
    ap.add_argument("--review-receipt", type=Path)
    ap.add_argument("--review-sha256")
    args = ap.parse_args()
    if args.run_reviewed:
        if not args.job_plan or not args.review_receipt or not args.review_sha256:
            raise SystemExit("--run-reviewed requires exact job plan, reviewed receipt, and receipt SHA-256")
        out = run_pilot(args.job_plan, args.review_receipt, args.review_sha256, args.output_dir)
    else:
        out = prepare(args.session_id, args.output_dir)
    print(json.dumps(out, sort_keys=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
