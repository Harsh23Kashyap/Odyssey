"""One-invocation, multi-job S3 session for the isolated archive auditor.

This staged server never invokes the worker. Session objects use an immutable,
configured bucket/prefix and monotonic job numbers. All S3 clients and time
sources are injectable so protocol tests remain offline.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import time
import uuid

import handler as auditor_core

MAX_SESSION_JOBS = 64
MAX_SESSION_SECONDS = 840
MAX_JOB_BYTES = 4 * 1024 * 1024
READ_BYTES = 64 * 1024
UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$")
SAFE_ERROR_RE = re.compile(r"^[A-Z][A-Z0-9_]{0,95}$")


class SessionRejected(ValueError):
    """Fail-closed session protocol or configuration rejection."""


def _canonical(value: object) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
                      allow_nan=False).encode("utf-8")


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def source_closure_sha256() -> str:
    """Hash staged Python closure; the ZIP CodeSha256 is checked externally."""
    rows = []
    root = Path(__file__).resolve().parent
    for name in ("session_handler.py", "handler.py", "trace_reader.py"):
        data = (root / name).read_bytes()
        rows.append(name.encode("ascii") + b"\0" + len(data).to_bytes(8, "big") + data)
    return _sha256(b"IN_REGION_ARCHIVE_AUDITOR_SESSION_V1\0" + b"".join(rows))


def _valid_session_id(value: object) -> str:
    if not isinstance(value, str) or not UUID_RE.fullmatch(value):
        raise SessionRejected("SESSION_ID_INVALID")
    try:
        if str(uuid.UUID(value)) != value:
            raise ValueError
    except (ValueError, AttributeError) as error:
        raise SessionRejected("SESSION_ID_INVALID") from error
    return value


def _validate_config(config: dict) -> dict:
    if not isinstance(config, dict):
        raise SessionRejected("SESSION_CONFIG_SHAPE")
    bucket = config.get("bucket")
    prefix = config.get("session_prefix")
    campaign_id = config.get("campaign_id")
    region = config.get("region")
    if (not isinstance(bucket, str) or not bucket or not isinstance(campaign_id, str)
            or not campaign_id or not isinstance(region, str) or not region):
        raise SessionRejected("SESSION_CONFIG_IDENTITY")
    if (not isinstance(prefix, str) or not prefix or prefix.startswith("/") or prefix.endswith("/")
            or any(part in ("", ".", "..") for part in prefix.split("/"))):
        raise SessionRejected("SESSION_CONFIG_PREFIX")
    try:
        max_jobs = config["max_jobs"]
        max_seconds = config["max_session_seconds"]
        poll = config["poll_interval_ms"]
        min_job_ms = config["min_job_start_ms"]
        end_guard_ms = config["end_write_guard_ms"]
        source_pin = config["session_source_sha256"]
        code_sha = config["auditor_code_sha256"]
        core_deployment = config["core_deployment"]
    except KeyError as error:
        raise SessionRejected("SESSION_CONFIG_MISSING") from error
    if (type(max_jobs) is not int or not (1 <= max_jobs <= MAX_SESSION_JOBS)
            or type(max_seconds) is not int or not (1 <= max_seconds <= MAX_SESSION_SECONDS)
            or type(poll) is not int or not (1_000 <= poll <= 30_000)
            or type(min_job_ms) is not int or min_job_ms < 45_000
            or type(end_guard_ms) is not int or end_guard_ms < 5_000):
        raise SessionRejected("SESSION_CONFIG_LIMITS")
    if (not auditor_core._valid_sha(source_pin) or source_closure_sha256() != source_pin
            or not auditor_core._valid_sha(code_sha)):
        raise SessionRejected("SESSION_SOURCE_OR_CODE_PIN")
    if not isinstance(core_deployment, dict) or core_deployment.get("bucket") != bucket:
        raise SessionRejected("SESSION_CORE_DEPLOYMENT_SCOPE")
    if core_deployment.get("auditor_code_sha256") != code_sha:
        raise SessionRejected("SESSION_CODE_PIN_MISMATCH")
    # Reuse the core's strict source/config cap validation before any session IO.
    auditor_core._deployment_limits(core_deployment)
    return config


def _is_missing(error: BaseException) -> bool:
    response = getattr(error, "response", None)
    if isinstance(response, dict):
        code = str(response.get("Error", {}).get("Code", ""))
        status = response.get("ResponseMetadata", {}).get("HTTPStatusCode")
        return code in {"NoSuchKey", "NotFound", "404", "NoSuchBucket"} or status == 404
    return isinstance(error, KeyError)


def _read_object(s3, bucket: str, key: str, *, max_bytes: int,
                 context=None, allow_missing: bool = False) -> bytes | None:
    auditor_core._remaining(context, 5_000)
    try:
        response = s3.get_object(Bucket=bucket, Key=key)
    except BaseException as error:
        if allow_missing and _is_missing(error):
            return None
        raise SessionRejected("SESSION_OBJECT_READ_FAILED") from None
    body = response.get("Body")
    if body is None:
        raise SessionRejected("SESSION_OBJECT_BODY_MISSING")
    declared = response.get("ContentLength")
    if type(declared) is int and (declared < 0 or declared > max_bytes):
        body.close()
        raise SessionRejected("SESSION_OBJECT_SIZE_CAP")
    chunks = []
    count = 0
    try:
        while True:
            auditor_core._remaining(context, 5_000)
            block = body.read(min(READ_BYTES, max_bytes + 1 - count))
            if not block:
                break
            if not isinstance(block, bytes):
                raise SessionRejected("SESSION_OBJECT_NONBYTES")
            chunks.append(block)
            count += len(block)
            if count > max_bytes:
                raise SessionRejected("SESSION_OBJECT_SIZE_CAP")
    finally:
        body.close()
    if declared is not None and count != declared:
        raise SessionRejected("SESSION_OBJECT_LENGTH_MISMATCH")
    return b"".join(chunks)


def _read_json(s3, bucket: str, key: str, *, max_bytes: int, context=None,
               allow_missing: bool = False) -> dict | None:
    raw = _read_object(s3, bucket, key, max_bytes=max_bytes,
                       context=context, allow_missing=allow_missing)
    if raw is None:
        return None
    try:
        value = json.loads(raw)
    except (ValueError, UnicodeDecodeError):
        raise SessionRejected("SESSION_OBJECT_JSON_INVALID") from None
    if not isinstance(value, dict):
        raise SessionRejected("SESSION_OBJECT_JSON_SHAPE")
    return value


def _put_immutable(s3, bucket: str, key: str, payload: dict) -> None:
    try:
        s3.put_object(Bucket=bucket, Key=key, Body=_canonical(payload),
                      ContentType="application/json", IfNoneMatch="*")
    except BaseException as error:
        code = getattr(error, "response", {}).get("Error", {}).get("Code", "")
        if code in {"PreconditionFailed", "ConditionalRequestConflict", "412"}:
            raise SessionRejected("SESSION_IMMUTABLE_KEY_CONFLICT") from None
        raise SessionRejected("SESSION_OBJECT_WRITE_FAILED") from None


class _DeadlineContext:
    def __init__(self, context, monotonic, deadline):
        self._context = context
        self._monotonic = monotonic
        self._deadline = deadline
        self.aws_request_id = getattr(context, "aws_request_id", None) if context is not None else None

    def get_remaining_time_in_millis(self):
        lambda_ms = getattr(self._context, "get_remaining_time_in_millis", None)
        real_ms = lambda_ms() if callable(lambda_ms) else 24 * 60 * 60 * 1000
        session_ms = max(0, int((self._deadline - self._monotonic()) * 1000))
        return min(real_ms, session_ms)


def _safe_error(error: BaseException) -> str:
    if isinstance(error, auditor_core.AuditRejected):
        candidate = str(error).split(":", 1)[0]
        return candidate if SAFE_ERROR_RE.fullmatch(candidate) else "AUDIT_REJECTED"
    if isinstance(error, SessionRejected):
        candidate = str(error).split(":", 1)[0]
        return candidate if SAFE_ERROR_RE.fullmatch(candidate) else "SESSION_REJECTED"
    return "AUDITOR_INTERNAL_ERROR"


def _sealed_summary(audit: dict) -> dict:
    """Whitelisted integrity summary: never serializes trace timing/operator values."""
    trace = audit.get("trace_audit") if isinstance(audit.get("trace_audit"), dict) else {}
    identities = trace.get("identity_coverage") if isinstance(trace.get("identity_coverage"), dict) else {}
    def compact(rows):
        proofs = []
        for row in rows if isinstance(rows, list) else []:
            if not isinstance(row, dict):
                continue
            key = row.get("key")
            proofs.append({
                # Hash of the exact S3 key lets the controller bind this byte
                # proof to a submitted locator without disclosing sealed keys.
                "key_sha256": _sha256(key.encode("utf-8")) if isinstance(key, str) else None,
                "sha256": row.get("sha256") if auditor_core._valid_sha(row.get("sha256")) else None,
                "bytes": row.get("bytes") if type(row.get("bytes")) is int else None,
                "version_id": row.get("version_id") if isinstance(row.get("version_id"), str) else None,
                "etag": row.get("etag") if isinstance(row.get("etag"), str) else None,
                "version_state": row.get("version_state") if isinstance(row.get("version_state"), str) else None,
                "verification_flag": row.get("verification") == "DOWNLOADED_FULL_OBJECT_SHA256",
            })
        return proofs

    compact_objects = compact(audit.get("objects"))
    compact_supplemental = compact(audit.get("supplemental_objects"))
    return {
        "byte_verification_complete": audit.get("byte_verification_complete") is True,
        "trace_integrity_status": audit.get("trace_integrity_status", "NOT_RUN"),
        # Alias consumed by the controller-side session client; both are
        # derived from the same semantic trace-completeness status.
        "trace_complete": audit.get("trace_integrity_status") == "COMPLETE",
        "trace_integrity_complete": audit.get("trace_integrity_status") == "COMPLETE",
        "trace_event_count": trace.get("events") if type(trace.get("events")) is int else None,
        "unfinished_span_count": trace.get("unfinished_spans") if type(trace.get("unfinished_spans")) is int else None,
        "trace_error_count": len(trace.get("errors", [])) if isinstance(trace.get("errors"), list) else None,
        "identity_coverage_complete": identities.get("complete") is True,
        "identity_error_count": len(identities.get("errors", [])) if isinstance(identities.get("errors"), list) else None,
        "object_count": audit.get("object_count") if type(audit.get("object_count")) is int else None,
        "expected_object_count": audit.get("expected_object_count") if type(audit.get("expected_object_count")) is int else None,
        "full_get_bytes": audit.get("total_bytes_full_get_verified") if type(audit.get("total_bytes_full_get_verified")) is int else None,
        "expected_total_bytes": audit.get("expected_total_bytes") if type(audit.get("expected_total_bytes")) is int else None,
        "objects": compact_objects,
        "supplemental_objects": compact_supplemental,
        "manifest_sha256": audit.get("manifest_sha256"),
        "worker_observation_sha256": audit.get("worker_observation_sha256"),
        "worker_trace_index_sha256": audit.get("worker_trace_index_canonical_sha256"),
        "trace_reader_sha256": audit.get("trace_reader_sha256"),
        "auditor_source_sha256": audit.get("auditor_source_sha256"),
        "auditor_code_sha256": audit.get("auditor_code_sha256"),
        "error_code": audit.get("error_code") if isinstance(audit.get("error_code"), str) else None,
    }


def _job_result(job: dict, audit: dict | None, error: BaseException | None,
                *, session_id: str, job_number: int, audit_request_id: str | None) -> dict:
    mode = job.get("mode")
    manifest = job.get("manifest") if isinstance(job.get("manifest"), dict) else {}
    manifest_sha = _sha256(_canonical(manifest)) if manifest else None
    if error is not None:
        result = {
            "schema_version": 1, "session_id": session_id, "job_number": job_number,
            "mode": mode, "status": "FAILED", "error_code": _safe_error(error),
            "manifest_sha256": manifest_sha,
        }
        if mode != "INTEGRITY_ONLY":
            result["audit_request_id"] = audit_request_id
        return result
    if mode == "INTEGRITY_ONLY":
        return {
            "schema_version": 1, "session_id": session_id, "job_number": job_number,
            "mode": mode, "status": audit.get("status") if audit else "FAILED",
            "integrity": _sealed_summary(audit or {}),
        }
    return {
        "schema_version": 1, "session_id": session_id, "job_number": job_number,
        "mode": mode, "status": audit.get("status") if audit else "FAILED",
        "error_code": audit.get("error_code") if audit else None,
        "original_query_request_id": audit.get("original_query_request_id") if audit else None,
        "audit_request_id": audit_request_id,
        "audit": {
            "attempt": audit.get("attempt"), "artifact_prefix": audit.get("artifact_prefix"),
            "original_query_request_id": audit.get("original_query_request_id"),
            "process_uuid": audit.get("process_uuid"),
            "source_identities": audit.get("source_identities"),
            "byte_verification_complete": audit.get("byte_verification_complete") is True,
            "trace_integrity_status": audit.get("trace_integrity_status", "NOT_RUN"),
            "expected_object_count": audit.get("expected_object_count"),
            "verified_object_count": audit.get("verified_object_count", audit.get("object_count")),
            "expected_total_bytes": audit.get("expected_total_bytes"),
            "manifest_sha256": audit.get("manifest_sha256"),
            "worker_observation_sha256": audit.get("worker_observation_sha256"),
            "worker_trace_index_sha256": audit.get("worker_trace_index_canonical_sha256"),
            "trace_reader_sha256": audit.get("trace_reader_sha256"),
            "auditor_source_sha256": audit.get("auditor_source_sha256"),
            "auditor_code_sha256": audit.get("auditor_code_sha256"),
            "trace_audit": audit.get("trace_audit"),
            "objects": audit.get("objects"),
            "supplemental_objects": audit.get("supplemental_objects"),
            "helper_retention_audit": audit.get("helper_retention_audit"),
            "object_count": audit.get("object_count"),
            "total_bytes_full_get_verified": audit.get("total_bytes_full_get_verified"),
        },
    }


def run_session(session_id: str, s3, config: dict, context=None, *,
                sleep_fn=time.sleep, monotonic=time.monotonic) -> dict:
    """Long-poll up to the bounded job/session caps and audit jobs sequentially."""
    session_id = _valid_session_id(session_id)
    config = _validate_config(config)
    bucket = config["bucket"]
    base = config["session_prefix"] + "/" + session_id
    audit_request_id = getattr(context, "aws_request_id", None) if context is not None else None
    remaining = getattr(context, "get_remaining_time_in_millis", None)
    available_ms = remaining() if callable(remaining) else (MAX_SESSION_SECONDS + 60) * 1000
    max_seconds = min(config["max_session_seconds"], MAX_SESSION_SECONDS,
                      max(0, (available_ms - config["end_write_guard_ms"]) // 1000))
    if max_seconds < 1:
        raise SessionRejected("SESSION_NO_START_HEADROOM")
    started_at = monotonic()
    deadline = started_at + max_seconds
    start = {
        "schema_version": 1, "session_id": session_id,
        "session_source_sha256": source_closure_sha256(),
        "auditor_source_sha256": config["core_deployment"]["auditor_source_sha256"],
        "auditor_code_sha256": config["auditor_code_sha256"],
        "audit_request_id": audit_request_id,
        "max_jobs": config["max_jobs"], "max_session_seconds": max_seconds,
    }
    _put_immutable(s3, bucket, base + "/START.json", start)

    processed = 0
    succeeded = 0
    failed = 0
    end_status = "SESSION_DEADLINE"
    end_error = None
    seen_attempt_modes = set()
    deadline_context = _DeadlineContext(context, monotonic, deadline)
    try:
        while processed < config["max_jobs"]:
            now = monotonic()
            lambda_remaining = remaining() if callable(remaining) else MAX_SESSION_SECONDS * 1000
            session_remaining_ms = max(0, int((deadline - now) * 1000))
            available_ms = min(lambda_remaining, session_remaining_ms)
            # Keep enough headroom both to finish the next bounded audit and to
            # publish the immutable END receipt before Lambda returns.
            if available_ms <= config["min_job_start_ms"] + config["end_write_guard_ms"]:
                end_status = "EXPIRED_INSUFFICIENT_JOB_HEADROOM"
                break

            close = _read_json(s3, bucket, base + "/CLOSE.json",
                               max_bytes=16_384, context=deadline_context,
                               allow_missing=True)
            if close is not None:
                if (close.get("schema_version") != 1 or close.get("session_id") != session_id
                        or type(close.get("next_job_number")) is not int
                        or close["next_job_number"] < processed
                        or close["next_job_number"] > config["max_jobs"]):
                    raise SessionRejected("SESSION_CLOSE_IDENTITY_MISMATCH")
                if close["next_job_number"] == processed:
                    end_status = "CLOSED"
                    break

            number = processed
            job_key = f"{base}/jobs/job-{number:08d}.json"
            result_key = f"{base}/results/job-{number:08d}.json"
            existing_result = _read_object(s3, bucket, result_key, max_bytes=MAX_JOB_BYTES,
                                           context=deadline_context, allow_missing=True)
            if existing_result is not None:
                raise SessionRejected("SESSION_JOB_RESULT_ALREADY_EXISTS")
            job = _read_json(s3, bucket, job_key, max_bytes=MAX_JOB_BYTES,
                             context=deadline_context, allow_missing=True)
            if job is None:
                sleep_ms = min(config["poll_interval_ms"], max(0, available_ms - config["end_write_guard_ms"]))
                if sleep_ms <= 0:
                    end_status = "EXPIRED_INSUFFICIENT_JOB_HEADROOM"
                    break
                sleep_fn(sleep_ms / 1000.0)
                continue

            audit = None
            job_error = None
            try:
                if (job.get("schema_version") != 1 or job.get("session_id") != session_id
                        or type(job.get("job_number")) is not int
                        or job["job_number"] != number):
                    raise SessionRejected("SESSION_JOB_IDENTITY_MISMATCH")
                mode = job.get("mode")
                manifest = job.get("manifest")
                if not isinstance(manifest, dict):
                    raise SessionRejected("SESSION_JOB_MANIFEST_SHAPE")
                if manifest.get("campaign_id") != config["campaign_id"]:
                    raise SessionRejected("SESSION_JOB_CAMPAIGN_MISMATCH")
                if mode == "ANALYSIS":
                    if manifest.get("block") == "reserve" or manifest.get("audit_mode") == "INTEGRITY_ONLY":
                        raise SessionRejected("RESERVE_ANALYSIS_MODE_FORBIDDEN")
                    if manifest.get("audit_mode") not in (None, "ANALYSIS"):
                        raise SessionRejected("SESSION_MODE_MISMATCH")
                    sealed = False
                elif mode == "INTEGRITY_ONLY":
                    if manifest.get("block") != "reserve" or manifest.get("audit_mode") != "INTEGRITY_ONLY":
                        raise SessionRejected("SEALED_MODE_REQUIRES_RESERVE")
                    sealed = True
                else:
                    raise SessionRejected("SESSION_AUDIT_MODE_INVALID")
                attempt_key = (manifest.get("attempt_id"), mode)
                if attempt_key in seen_attempt_modes:
                    raise SessionRejected("SESSION_DUPLICATE_ATTEMPT_JOB")
                seen_attempt_modes.add(attempt_key)
                # Audit only configured source bucket/campaign; event-controlled
                # S3 locators are checked by the core's attempt-prefix allowlist.
                audit = auditor_core.audit_manifest(
                    manifest, s3, config["core_deployment"], deadline_context,
                    sealed_integrity_only=sealed)
                if audit.get("status") not in ("VERIFIED", "VERIFIED_BYTES_TRACE_INCOMPLETE", "PARTIAL"):
                    raise SessionRejected("AUDIT_RESULT_STATUS_INVALID")
            except BaseException as error:
                job_error = error
            result = _job_result(job, audit, job_error, session_id=session_id,
                                 job_number=number, audit_request_id=audit_request_id)
            _put_immutable(s3, bucket, result_key, result)
            processed += 1
            if job_error is None and audit is not None and audit.get("status") == "VERIFIED":
                succeeded += 1
            else:
                failed += 1

        if processed >= config["max_jobs"] and end_status == "SESSION_DEADLINE":
            end_status = "MAX_JOBS_REACHED"
    except BaseException as error:
        end_status = "FAILED"
        end_error = _safe_error(error)

    end = {
        "schema_version": 1, "session_id": session_id,
        "status": end_status, "next_job_number": processed,
        "jobs_succeeded": succeeded, "jobs_failed": failed,
        "audit_request_id": audit_request_id,
        "session_source_sha256": source_closure_sha256(),
        "auditor_code_sha256": config["auditor_code_sha256"],
    }
    if end_error is not None:
        end["error_code"] = end_error
    _put_immutable(s3, bucket, base + "/END.json", end)
    return end


def lambda_handler(event, context):
    """AWS Lambda adapter; package CodeSha256 is verified by the controller."""
    try:
        config = json.loads(os.environ["AUDITOR_SESSION_CONFIG"])
        code_sha = os.environ["AUDITOR_CODE_SHA256"]
    except (KeyError, ValueError):
        raise SessionRejected("SESSION_RUNTIME_CONFIG_INVALID") from None
    if config.get("auditor_code_sha256") != code_sha:
        raise SessionRejected("SESSION_RUNTIME_CODE_PIN_MISMATCH")
    if source_closure_sha256() != config.get("session_source_sha256"):
        raise SessionRejected("SESSION_SOURCE_PIN_MISMATCH")
    import boto3
    from botocore.config import Config
    s3 = boto3.client("s3", region_name=config["region"],
                      config=Config(connect_timeout=5, read_timeout=30,
                                    retries={"total_max_attempts": 1, "mode": "standard"}))
    if not isinstance(event, dict):
        raise SessionRejected("SESSION_EVENT_SHAPE")
    return run_session(event.get("session_id"), s3, config, context)
