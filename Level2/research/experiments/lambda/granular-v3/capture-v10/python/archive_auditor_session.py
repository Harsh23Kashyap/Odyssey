"""Controller-side client for the staged in-region archive-auditor session.

This module is deliberately outside ``python/`` and is not loaded by the frozen
controller. It submits only post-response audit jobs. The worker invocation has
already completed before ``audit_trace`` is called.
"""
from __future__ import annotations

import hashlib
import json
import os
import base64
from pathlib import Path
import threading
import time
import uuid

from auditor_cost_reference import load_reference

MAX_SESSIONS = 1536
MAX_AUDIT_JOB_ASSIGNMENTS = 46752
MAX_ANALYSIS_JOBS = MAX_AUDIT_JOB_ASSIGNMENTS
MAX_JOBS_PER_SESSION = 64
MAX_JOB_BYTES = 4 * 1024 * 1024
MAX_SESSION_SECONDS = 840
POLL_SECONDS = 0.2


class SessionAuditError(RuntimeError):
    pass


def existing_admission_terminal_callback(root, admission_module, *, expected_ledger_path=None):
    """Adapt settled session evidence to the campaign's fsynced admission API.

    The caller must pass the admission module whose ledger is the same file used
    for session DISPATCH. A terminal is written only after END and Lambda response
    validation; callback errors leave the client stopped and the charge unresolved.
    """
    root = Path(root).resolve()
    if expected_ledger_path is not None:
        expected_ledger_path = Path(expected_ledger_path).resolve()

    def record(session_id, status, evidence):
        if (Path(admission_module.ROOT).resolve() != root
                or (expected_ledger_path is not None
                    and Path(admission_module.LEDGER).resolve() != expected_ledger_path)):
            raise SessionAuditError("AUDITOR_TERMINAL_ADMISSION_SCOPE_MISMATCH")
        evidence = dict(evidence)
        sealed_details = evidence.pop("_sealed_details", None)
        if evidence.get("sealed_integrity_only") is True:
            if not isinstance(sealed_details, dict):
                raise SessionAuditError("SEALED_SESSION_TERMINAL_DETAILS_MISSING")
            sealed_target = (root / "evidence/sealed-reserve/archive-auditor-session-terminals/"
                             / (session_id + ".json"))
            sealed_sha = persist_exact_json(sealed_target, sealed_details)
            evidence["sealed_evidence"] = {
                "path": str(sealed_target.relative_to(root)),
                "sha256": sealed_sha,
                "bytes": sealed_target.stat().st_size,
            }
        elif sealed_details is not None:
            raise SessionAuditError("UNSEALED_SESSION_TERMINAL_HAS_SEALED_DETAILS")
        target = (root / "evidence/qualification/in-region-archive-auditor-v1/"
                  "session-terminals" / (session_id + ".json"))
        persist_exact_json(target, evidence)
        return admission_module._record_terminal(
            session_id, "OUTCOME", status, target)

    return record


def canonical_bytes(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=True, allow_nan=False).encode("utf-8")


def sha256_bytes(value):
    return hashlib.sha256(value).hexdigest()


def sha256_file(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            h.update(chunk)
    return h.hexdigest()


def persist_exact_json(path, value):
    """Persist a replay-stable receipt or accept only byte-equivalent recovery."""
    from actions import atomic_create_json
    path = Path(path)
    if path.exists():
        if path.is_symlink() or not path.is_file():
            raise SessionAuditError("AUDITOR_RECEIPT_PATH_UNSAFE")
        try:
            saved = json.loads(path.read_text())
        except (ValueError, UnicodeDecodeError):
            raise SessionAuditError("AUDITOR_RECEIPT_EXISTING_JSON_INVALID") from None
        if canonical_bytes(saved) != canonical_bytes(value):
            raise SessionAuditError("AUDITOR_RECEIPT_REPLAY_CONFLICT")
        return sha256_file(path)
    atomic_create_json(path, value)
    return sha256_file(path)


def _uuid(value):
    try:
        return isinstance(value, str) and str(uuid.UUID(value)) == value
    except (ValueError, TypeError, AttributeError):
        return False


def _sha(value):
    return isinstance(value, str) and len(value) == 64 and all(c in "0123456789abcdef" for c in value)


def validate_auditor_binding(binding):
    """Validate the externally pinned published auditor identity.

    ``binding`` must be formed from a fresh Lambda GetFunctionConfiguration
    result and the independently reviewed deployment receipt. The session
    client never resolves an unqualified function name or follows $LATEST.
    """
    required = ("function_arn", "version", "code_sha256", "source_sha256",
                "session_runtime_source_sha256",
                "trace_reader_sha256", "region", "bucket", "session_prefix",
                "campaign_id", "session_config_sha256", "runtime", "handler",
                "role_arn", "memory_mb", "timeout_seconds")
    if not isinstance(binding, dict) or any(not binding.get(k) for k in required):
        raise SessionAuditError("AUDITOR_BINDING_INCOMPLETE")
    if (not str(binding["version"]).isdigit() or not all(_sha(binding[k]) for k in
            ("code_sha256", "source_sha256", "session_runtime_source_sha256",
             "trace_reader_sha256", "session_config_sha256"))
            or type(binding["memory_mb"]) is not int or binding["memory_mb"] <= 0
            or type(binding["timeout_seconds"]) is not int or not 1 <= binding["timeout_seconds"] <= 900):
        raise SessionAuditError("AUDITOR_BINDING_SHA_OR_VERSION_INVALID")
    arn = binding["function_arn"]
    if not isinstance(arn, str) or not arn.endswith(":" + binding["version"]):
        raise SessionAuditError("AUDITOR_FUNCTION_NOT_VERSION_PINNED")
    prefix = binding["session_prefix"]
    if (not isinstance(prefix, str) or prefix.startswith("/") or prefix.endswith("/")
            or any(p in ("", ".", "..") for p in prefix.split("/"))):
        raise SessionAuditError("AUDITOR_SESSION_PREFIX_INVALID")
    if binding.get("max_sessions", MAX_SESSIONS) != MAX_SESSIONS:
        raise SessionAuditError("AUDITOR_SESSION_CAP_MISMATCH")
    return dict(binding)


def verify_published_lambda_config(actual, binding):
    """Bind a fresh GetFunctionConfiguration response to the pinned version."""
    binding = validate_auditor_binding(binding)
    if not isinstance(actual, dict):
        raise SessionAuditError("AUDITOR_LIVE_CONFIGURATION_SHAPE")
    try:
        code_hex = base64.b64decode(actual["CodeSha256"], validate=True).hex()
        env = actual["Environment"]["Variables"]
    except (KeyError, TypeError, ValueError):
        raise SessionAuditError("AUDITOR_LIVE_CONFIGURATION_INCOMPLETE") from None
    exact = {
        "FunctionArn": binding["function_arn"],
        "Version": binding["version"],
        "Runtime": binding.get("runtime"),
        "Handler": binding.get("handler"),
        "Role": binding.get("role_arn"),
        "MemorySize": binding.get("memory_mb"),
        "Timeout": binding.get("timeout_seconds"),
    }
    for field, expected in exact.items():
        if expected is not None and actual.get(field) != expected:
            raise SessionAuditError("AUDITOR_LIVE_CONFIGURATION_MISMATCH:" + field)
    if code_hex != binding["code_sha256"]:
        raise SessionAuditError("AUDITOR_LIVE_CODE_SHA_MISMATCH")
    if env.get("AUDITOR_CODE_SHA256") != binding["code_sha256"]:
        raise SessionAuditError("AUDITOR_LIVE_ENVIRONMENT_PIN_MISMATCH")
    config_body = env.get("AUDITOR_SESSION_CONFIG")
    if not isinstance(config_body, str) or sha256_bytes(config_body.encode()) != binding.get("session_config_sha256"):
        raise SessionAuditError("AUDITOR_SESSION_CONFIG_HASH_MISMATCH")
    try:
        config = json.loads(config_body)
    except ValueError:
        raise SessionAuditError("AUDITOR_SESSION_CONFIG_JSON_INVALID") from None
    if (config.get("session_source_sha256") != binding["session_runtime_source_sha256"]
            or config.get("auditor_code_sha256") != binding["code_sha256"]
            or config.get("campaign_id") != binding["campaign_id"]
            or config.get("bucket") != binding["bucket"]
            or config.get("session_prefix") != binding["session_prefix"]
            or config.get("region") != binding["region"]):
        raise SessionAuditError("AUDITOR_SESSION_CONFIG_BINDING_MISMATCH")
    return {"function_arn": actual["FunctionArn"], "version": actual["Version"],
            "code_sha256": code_hex, "session_config_sha256": binding["session_config_sha256"],
            "runtime": actual.get("Runtime"), "handler": actual.get("Handler"),
            "role_arn": actual.get("Role"), "memory_mb": actual.get("MemorySize"),
            "timeout_seconds": actual.get("Timeout")}


def build_schema2_manifest(request, observation, receipt_observation, *, helper_retention=None,
                           mode="ANALYSIS"):
    """Build the exact server manifest from the already persisted worker receipt."""
    trace = observation.get("trace_index")
    if not isinstance(trace, dict) or type(trace.get("complete")) is not bool:
        raise SessionAuditError("TRACE_INDEX_COMPLETION_FLAG_INVALID")
    if (request.get("block") == "reserve") != (mode == "INTEGRITY_ONLY"):
        raise SessionAuditError("RESERVE_MODE_BINDING_MISMATCH")
    locator = None
    if isinstance(receipt_observation, dict):
        locator = receipt_observation.get("observation_artifact", receipt_observation.get("artifact"))
    if not isinstance(locator, dict):
        raise SessionAuditError("WORKER_OBSERVATION_REMOTE_LOCATOR_MISSING")
    prefix = request.get("artifact_prefix")
    bucket = request.get("artifact_bucket")
    if not isinstance(prefix, str) or not isinstance(bucket, str):
        raise SessionAuditError("REQUEST_ARTIFACT_SCOPE_MISSING")
    observation_ref = dict(locator)
    observation_ref.setdefault("bucket", bucket)
    observation_ref.setdefault("key", prefix.rstrip("/") + "/observation.json")
    observation_ref.setdefault("bytes", locator.get("size"))
    if observation_ref["bucket"] != bucket or observation_ref["key"] != prefix.rstrip("/") + "/observation.json":
        raise SessionAuditError("WORKER_OBSERVATION_LOCATOR_OUTSIDE_ATTEMPT")
    if type(observation_ref.get("bytes")) is not int or not _sha(observation_ref.get("sha256")):
        raise SessionAuditError("WORKER_OBSERVATION_LOCATOR_IDENTITY_MISSING")
    acks = trace.get("sink_acknowledgements")
    chunks = trace.get("chunks")
    if not isinstance(acks, list) or not isinstance(chunks, list):
        raise SessionAuditError("TRACE_ACK_OR_CHUNK_LIST_MISSING")
    ack_by_key = {}
    for raw in acks:
        try:
            row = json.loads(raw) if isinstance(raw, str) else raw
        except (ValueError, TypeError):
            raise SessionAuditError("TRACE_ACK_INVALID_JSON") from None
        if not isinstance(row, dict) or not isinstance(row.get("key"), str) or row["key"] in ack_by_key:
            raise SessionAuditError("TRACE_ACK_INVALID_OR_DUPLICATE")
        ack_by_key[row["key"]] = row
    expected_chunks = []
    for chunk in chunks:
        if not isinstance(chunk, dict):
            raise SessionAuditError("TRACE_CHUNK_SHAPE")
        filename = chunk.get("filename")
        key = prefix.rstrip("/") + "/trace/" + str(filename)
        ack = ack_by_key.get(key)
        if (not isinstance(filename, str) or Path(filename).name != filename
                or not _sha(chunk.get("sha256")) or type(chunk.get("bytes")) is not int
                or chunk["bytes"] <= 0):
            raise SessionAuditError("TRACE_CHUNK_ACK_BINDING_MISMATCH")
        ref = {"filename": filename, "bucket": bucket, "key": key,
               "sha256": chunk["sha256"], "bytes": chunk["bytes"]}
        if ack is not None:
            if (ack.get("sha256") != chunk.get("sha256") or ack.get("bytes") != chunk.get("bytes")
                    or ack.get("bucket", bucket) != bucket):
                raise SessionAuditError("TRACE_CHUNK_ACK_BINDING_MISMATCH")
            for key_name in ("version_id", "etag", "version_state"):
                if ack.get(key_name) is not None or key_name in ack:
                    ref[key_name] = ack.get(key_name)
        expected_chunks.append(ref)
    expected_chunks.sort(key=lambda row: row["filename"])
    identities = request.get("expected_identities")
    req_id = observation.get("request_id")
    proc = observation.get("process_uuid")
    if not isinstance(identities, dict) or not identities or not isinstance(req_id, str) or not req_id or not isinstance(proc, str) or not proc:
        raise SessionAuditError("WORKER_IDENTITY_BINDING_MISSING")
    if observation.get("identities") != identities or observation.get("original_identities") != identities:
        raise SessionAuditError("WORKER_IDENTITIES_DISAGREE_WITH_DISPATCH")
    if (type(observation.get("schema_version")) is not int
            or type(trace.get("schema_version")) is not int):
        raise SessionAuditError("WORKER_TRACE_SCHEMA_INVALID")
    manifest = {
        "schema_version": 2, "campaign_id": request["campaign_id"],
        "block": request["block"], "cell_id": request["cell_id"],
        "attempt_id": request["attempt_id"], "bucket": bucket,
        "artifact_prefix": prefix, "expected_request_id": req_id,
        "expected_process_uuid": proc,
        "worker_schema_version": observation["schema_version"],
        "trace_schema_version": trace["schema_version"],
        "expected_source_identities": identities,
        "observation": observation_ref, "chunks": expected_chunks,
        "audit_mode": mode,
    }
    if helper_retention is not None:
        if not isinstance(helper_retention, dict):
            raise SessionAuditError("HELPER_RETENTION_BINDING_SHAPE")
        receipt_ref = helper_retention.get("receipt")
        journal_ref = helper_retention.get("journal")
        expected_helper_keys = {
            "receipt": prefix.rstrip("/") + "/trace/helper-capture-receipt.json",
            "journal": prefix.rstrip("/") + "/trace/retained-chunks.jsonl"}
        normalized_small_refs = {}
        for field, expected_key in expected_helper_keys.items():
            row = receipt_ref if field == "receipt" else journal_ref
            if not isinstance(row, dict):
                raise SessionAuditError("HELPER_RETENTION_SMALL_OBJECT_BINDING_INVALID")
            explicit_bucket = row.get("bucket")
            explicit_key = row.get("key")
            alias_key = row.get("s3_key")
            if ((explicit_bucket is not None and explicit_bucket != bucket)
                    or (explicit_key is not None and alias_key is not None and explicit_key != alias_key)):
                raise SessionAuditError("HELPER_RETENTION_SMALL_OBJECT_BINDING_INVALID")
            object_key = explicit_key if explicit_key is not None else alias_key
            if (row.get("bucket", bucket) != bucket
                    or object_key != expected_key
                    or type(row.get("bytes")) is not int or row["bytes"] <= 0
                    or not _sha(row.get("sha256"))):
                raise SessionAuditError("HELPER_RETENTION_SMALL_OBJECT_BINDING_INVALID")
            normalized = {"bucket": bucket, "key": expected_key,
                          "bytes": row["bytes"], "sha256": row["sha256"]}
            for key_name in ("etag", "version_id", "version_state"):
                if key_name in row:
                    normalized[key_name] = row[key_name]
            normalized_small_refs[field] = normalized
        raw_refs = helper_retention.get("supplemental_objects")
        if type(helper_retention.get("retained_chunk_count")) is not int or helper_retention["retained_chunk_count"] < 0:
            raise SessionAuditError("HELPER_RETENTION_COUNT_INVALID")
        if helper_retention["retained_chunk_count"] != len(chunks):
            raise SessionAuditError("HELPER_RETENTION_COUNT_NOT_EQUAL_TRACE_COVERAGE")
        if not isinstance(raw_refs, list) or len(raw_refs) > len(chunks):
            raise SessionAuditError("HELPER_RETENTION_SUPPLEMENTAL_SHAPE")
        supplemental = []
        trace_by_ordinal = {row.get("ordinal"): row for row in chunks if isinstance(row, dict)}
        for row in raw_refs:
            if not isinstance(row, dict):
                raise SessionAuditError("HELPER_RETENTION_SUPPLEMENTAL_IDENTITY_INVALID")
            explicit_bucket = row.get("bucket")
            explicit_key = row.get("key")
            alias_key = row.get("s3_key")
            if ((explicit_bucket is not None and explicit_bucket != bucket)
                    or (explicit_key is not None and alias_key is not None and explicit_key != alias_key)):
                raise SessionAuditError("HELPER_RETENTION_SUPPLEMENTAL_IDENTITY_INVALID")
            key = explicit_key if explicit_key is not None else alias_key
            ordinal = row.get("ordinal") if isinstance(row, dict) else None
            original = trace_by_ordinal.get(ordinal)
            if (not isinstance(key, str) or not key.startswith(prefix.rstrip("/") + "/trace/retained-chunks/")
                    or not key.endswith(".gtrace") or type(row.get("bytes")) is not int
                    or row["bytes"] <= 0 or not _sha(row.get("sha256"))
                    or row.get("bucket", bucket) != bucket or original is None
                    or row.get("sha256") != original.get("sha256")
                    or row.get("bytes") != original.get("bytes")
                    or row.get("filename") != original.get("filename")
                    or key != (prefix.rstrip("/") + "/trace/retained-chunks/"
                               + f"{ordinal:08d}-{row.get('sha256')}.gtrace")):
                raise SessionAuditError("HELPER_RETENTION_SUPPLEMENTAL_IDENTITY_INVALID")
            normalized = {"ordinal": ordinal, "filename": row["filename"],
                          "bucket": bucket, "key": key,
                          "bytes": row["bytes"], "sha256": row["sha256"]}
            for key_name in ("version_id", "version_state", "etag"):
                if key_name in row:
                    normalized[key_name] = row[key_name]
            supplemental.append(normalized)
        manifest["helper_retention"] = {
            "receipt": normalized_small_refs["receipt"],
            "journal": normalized_small_refs["journal"],
            "retained_chunk_count": helper_retention["retained_chunk_count"]}
        manifest["supplemental_objects"] = supplemental
    return manifest


def validate_audit_result(result, session_id, job_number, manifest, binding):
    """Reject incomplete/foreign receipts; return server trace summary and provenance."""
    wanted_mode = manifest.get("audit_mode", "ANALYSIS")
    if (not isinstance(result, dict) or result.get("schema_version") != 1
            or result.get("session_id") != session_id or result.get("job_number") != job_number
            or result.get("mode") != wanted_mode
            or result.get("status") not in ("VERIFIED", "VERIFIED_BYTES_TRACE_INCOMPLETE", "PARTIAL")):
        raise SessionAuditError("AUDITOR_JOB_RESULT_NOT_VERIFIED")
    if wanted_mode == "INTEGRITY_ONLY":
        summary = result.get("integrity")
        if not isinstance(summary, dict):
            raise SessionAuditError("SEALED_INTEGRITY_SUMMARY_MISSING")
        expected_refs = [manifest["observation"], *manifest["chunks"]]
        if manifest.get("helper_retention"):
            expected_refs.extend([manifest["helper_retention"]["receipt"], manifest["helper_retention"]["journal"]])
        supplemental_refs = manifest.get("supplemental_objects", [])
        expected_all = [*expected_refs, *supplemental_refs]
        object_proofs = summary.get("objects")
        supplemental_proofs = summary.get("supplemental_objects", [])
        byte_complete = summary.get("byte_verification_complete") is True
        if (summary.get("manifest_sha256") != sha256_bytes(canonical_bytes(manifest))
                or summary.get("auditor_code_sha256") != binding["code_sha256"]
                or summary.get("auditor_source_sha256") != binding["source_sha256"]
                or summary.get("trace_reader_sha256") != binding["trace_reader_sha256"]
                or type(summary.get("trace_complete")) is not bool
                or type(summary.get("identity_coverage_complete")) is not bool
                or not isinstance(object_proofs, list) or not isinstance(supplemental_proofs, list)
                or summary.get("object_count") != len(object_proofs)
                or len(object_proofs) > len(expected_all)):
            raise SessionAuditError("SEALED_INTEGRITY_SUMMARY_BINDING_MISMATCH")
        if byte_complete and (len(object_proofs) != len(expected_all)
                or summary.get("full_get_bytes") != sum(row["bytes"] for row in expected_all)):
            raise SessionAuditError("SEALED_OBJECT_PROOF_COVERAGE_MISMATCH")
        expected_by_key_hash = {sha256_bytes(row["key"].encode()): row for row in expected_all}
        seen_keys = set()
        for proof in object_proofs:
            ref = expected_by_key_hash.get(proof.get("key_sha256")) if isinstance(proof, dict) else None
            if (ref is None or proof.get("sha256") != ref["sha256"]
                    or proof.get("bytes") != ref["bytes"]
                    or proof.get("verification_flag") is not True
                    or proof.get("key_sha256") in seen_keys):
                raise SessionAuditError("SEALED_OBJECT_PROOF_BINDING_MISMATCH")
            seen_keys.add(proof["key_sha256"])
            if ref.get("version_id") is not None and proof.get("version_id") != ref["version_id"]:
                raise SessionAuditError("SEALED_OBJECT_VERSION_MISMATCH")
            if ref.get("etag") is not None and proof.get("etag") != ref["etag"]:
                raise SessionAuditError("SEALED_OBJECT_ETAG_MISMATCH")
            if ref.get("version_state") is not None and proof.get("version_state") != ref["version_state"]:
                raise SessionAuditError("SEALED_OBJECT_VERSION_STATE_MISMATCH")
        for proof in supplemental_proofs:
            if proof not in object_proofs or proof.get("key_sha256") not in {
                    sha256_bytes(row["key"].encode()) for row in supplemental_refs}:
                raise SessionAuditError("SEALED_SUPPLEMENTAL_PROOF_SCOPE_MISMATCH")
        proof_by_key = {row["key_sha256"]: row for row in object_proofs}
        private_mapped_objects = []
        for ref in expected_all:
            compact = proof_by_key.get(sha256_bytes(ref["key"].encode()))
            if compact is None:
                continue
            private_mapped_objects.append({"bucket": ref["bucket"], "key": ref["key"],
                "sha256": compact["sha256"], "bytes": compact["bytes"],
                "version_id": compact.get("version_id"), "etag": compact.get("etag"),
                "version_state": compact.get("version_state"),
                "verification": "DOWNLOADED_FULL_OBJECT_SHA256"})
        return {"integrity_only": True, "byte_verification_complete": byte_complete,
                "trace_complete": summary["trace_complete"],
                "identity_coverage_complete": summary["identity_coverage_complete"],
                "object_count": summary["object_count"], "full_get_bytes": summary["full_get_bytes"],
                "object_sha256s": sorted(row.get("sha256") for row in object_proofs),
                "object_proofs": object_proofs, "objects": private_mapped_objects,
                "manifest_sha256": summary["manifest_sha256"],
                "auditor_request_id": result.get("audit_request_id"),
                "session_id": session_id, "job_number": job_number,
                "auditor": {"function_arn": binding["function_arn"], "version": binding["version"],
                            "code_sha256": binding["code_sha256"],
                            "source_sha256": binding["source_sha256"],
                            "trace_reader_sha256": binding["trace_reader_sha256"]}}
    audit = result.get("audit")
    attempt = audit.get("attempt") if isinstance(audit, dict) else None
    wanted = {k: manifest[k] for k in ("campaign_id", "block", "cell_id", "attempt_id")}
    if attempt != wanted or audit.get("artifact_prefix") != manifest["artifact_prefix"]:
        raise SessionAuditError("AUDITOR_JOB_RESULT_ATTEMPT_MISMATCH")
    if (audit.get("manifest_sha256") != sha256_bytes(canonical_bytes(manifest))
            or result.get("original_query_request_id") != manifest["expected_request_id"]):
        raise SessionAuditError("AUDITOR_JOB_RESULT_MANIFEST_OR_REQUEST_MISMATCH")
    if any(audit.get(k) != binding[source] for k, source in (
            ("auditor_code_sha256", "code_sha256"),
            ("auditor_source_sha256", "source_sha256"),
            ("trace_reader_sha256", "trace_reader_sha256"))):
        raise SessionAuditError("AUDITOR_JOB_RESULT_CODE_OR_SOURCE_MISMATCH")
    trace = audit.get("trace_audit")
    trace_status = audit.get("trace_integrity_status", "NOT_RUN")
    if trace_status not in ("COMPLETE", "INCOMPLETE", "ERROR", "NOT_RUN"):
        raise SessionAuditError("AUDITOR_TRACE_STATUS_INVALID")
    byte_complete = audit.get("byte_verification_complete") is True
    objects = audit.get("objects")
    supplemental_proofs = audit.get("supplemental_objects", [])
    helper = manifest.get("helper_retention")
    expected_refs = [manifest["observation"], *manifest["chunks"]]
    if helper:
        expected_refs.extend([helper["receipt"], helper["journal"]])
    supplemental_refs = manifest.get("supplemental_objects", [])
    expected_all = [*expected_refs, *supplemental_refs]
    if not isinstance(objects, list) or not isinstance(supplemental_proofs, list):
        raise SessionAuditError("AUDITOR_OBJECT_PROOF_COVERAGE_MISMATCH")
    if (len(objects) > len(expected_all)
            or len(supplemental_proofs) > len(supplemental_refs)
            or audit.get("object_count") != len(objects)):
        raise SessionAuditError("AUDITOR_OBJECT_PROOF_COVERAGE_MISMATCH")
    by_key = {row.get("key"): row for row in objects if isinstance(row, dict)}
    if len(by_key) != len(objects):
        raise SessionAuditError("AUDITOR_DUPLICATE_OBJECT_PROOF")
    expected_by_key = {row["key"]: row for row in expected_all}
    if not set(by_key) <= set(expected_by_key):
        raise SessionAuditError("AUDITOR_FOREIGN_OBJECT_PROOF")
    for key, proof in by_key.items():
        expected = expected_by_key[key]
        if (proof is None or proof.get("verification") != "DOWNLOADED_FULL_OBJECT_SHA256"
                or proof.get("sha256") != expected["sha256"] or proof.get("bytes") != expected["bytes"]
                or proof.get("bucket") != expected["bucket"]):
            raise SessionAuditError("AUDITOR_FULL_GET_PROOF_MISMATCH")
        for field in ("version_id", "etag"):
            if expected.get(field) is not None and proof.get(field) != expected[field]:
                raise SessionAuditError("AUDITOR_FULL_GET_VERSION_OR_ETAG_MISMATCH")
        if expected.get("version_state") is not None and proof.get("version_state") != expected["version_state"]:
            raise SessionAuditError("AUDITOR_FULL_GET_VERSION_STATE_MISMATCH")
    for proof in supplemental_proofs:
        if (proof not in objects or proof.get("key") not in {row["key"] for row in supplemental_refs}):
            raise SessionAuditError("AUDITOR_SUPPLEMENTAL_PROOF_SCOPE_MISMATCH")
    if byte_complete and (set(by_key) != set(expected_by_key)
            or audit.get("expected_object_count") != len(expected_all)
            or audit.get("expected_total_bytes") != sum(row["bytes"] for row in expected_all)
            or audit.get("total_bytes_full_get_verified") != sum(row["bytes"] for row in expected_all)):
        raise SessionAuditError("AUDITOR_FULL_GET_COVERAGE_MISMATCH")
    return {"trace_audit": trace if isinstance(trace, dict) else None,
            "objects": objects, "byte_verification_complete": byte_complete,
            "trace_integrity_status": trace_status,
            "audit_request_id": result.get("audit_request_id"),
            "manifest_sha256": audit["manifest_sha256"],
            "session_id": session_id, "job_number": job_number,
            "auditor": {"function_arn": binding["function_arn"], "version": binding["version"],
                        "code_sha256": binding["code_sha256"],
                        "source_sha256": binding["source_sha256"],
                        "trace_reader_sha256": binding["trace_reader_sha256"]}}


def remote_only_trace_entries(proof, root_prefix):
    """Return explicit remote-only records; never claim a local path or local hash."""
    rows = []
    for item in proof["objects"]:
        if item.get("verification") != "DOWNLOADED_FULL_OBJECT_SHA256":
            raise SessionAuditError("REMOTE_TRACE_PROOF_KIND_INVALID")
        rows.append({"storage": "REMOTE_ONLY", "local_path": None,
                     "local_sha256": None, "local_bytes": None,
                     "source": {key: item.get(key) for key in
                                ("bucket", "key", "version_id", "etag", "version_state")},
                     "remote_verification": {"verification": item["verification"],
                         "sha256": item["sha256"], "bytes": item["bytes"],
                         "bucket": item["bucket"], "key": item["key"],
                         "version_id": item.get("version_id"), "etag": item.get("etag"),
                         "version_state": item.get("version_state"),
                         "verification_service": proof["auditor"]},
                     "auditor_session": {"session_id": proof["session_id"],
                         "job_number": proof["job_number"],
                         "manifest_sha256": proof["manifest_sha256"],
                         "audit_request_id": proof.get("audit_request_id",
                             proof.get("auditor_request_id"))}})
    if (not rows and proof.get("byte_verification_complete") is True) or any(
            not row["source"]["key"].startswith(root_prefix.rstrip("/") + "/") for row in rows):
        raise SessionAuditError("REMOTE_TRACE_PROOF_PREFIX_INVALID")
    return rows


class SessionClient:
    """One RequestResponse Lambda invocation in a worker thread per session."""
    def __init__(self, root, s3, lambda_client, binding, *, session_budget_path,
                 analysis_budget_path=None, job_registry_path=None,
                 job_status_path=None,
                 clock=time.monotonic, sleep=time.sleep, timeout=MAX_SESSION_SECONDS,
                 dispatch_admission=None, terminal_admission=None, sealed_mode=False,
                 cold_job_estimate_seconds=600, rotation_safety_seconds=60,
                 min_job_start_seconds=45, end_write_guard_seconds=30,
                 observed_cost_multiplier=2.0,
                 min_observed_job_estimate_seconds=60):
        self.root = Path(root).resolve()
        self.s3 = s3
        self.lambda_client = lambda_client
        self.binding = validate_auditor_binding(binding)
        self._cost_reference = load_reference(self.root, self.binding)
        self.budget_path = Path(session_budget_path)
        self.analysis_budget_path = Path(analysis_budget_path or self.root /
            "evidence/qualification/in-region-archive-auditor/analysis-budget.jsonl")
        self.job_registry_path = Path(job_registry_path or self.root /
            "evidence/qualification/in-region-archive-auditor/job-registry.jsonl")
        self.job_status_path = Path(job_status_path or self.root /
            "evidence/qualification/in-region-archive-auditor/job-status.jsonl")
        self.clock, self.sleep, self.timeout = clock, sleep, min(timeout, MAX_SESSION_SECONDS)
        self.dispatch_admission = dispatch_admission
        self.terminal_admission = terminal_admission
        self.sealed_mode = bool(sealed_mode)
        self.cold_job_estimate_seconds = int(cold_job_estimate_seconds)
        self.rotation_safety_seconds = int(rotation_safety_seconds)
        self.min_job_start_seconds = int(min_job_start_seconds)
        self.end_write_guard_seconds = int(end_write_guard_seconds)
        self.observed_cost_multiplier = float(observed_cost_multiplier)
        self.min_observed_job_estimate_seconds = int(min_observed_job_estimate_seconds)
        if (self.cold_job_estimate_seconds <= 0 or self.rotation_safety_seconds < 0
                or self.min_job_start_seconds < 0 or self.end_write_guard_seconds < 0
                or self.observed_cost_multiplier < 1.0
                or self.min_observed_job_estimate_seconds <= 0):
            raise ValueError("AUDITOR_ROTATION_POLICY_INVALID")
        if self._cost_reference is not None and (
                self.cold_job_estimate_seconds != 600
                or self.observed_cost_multiplier != 2.0
                or self.min_observed_job_estimate_seconds != 60):
            raise ValueError("COST_REFERENCE_POLICY_OVERRIDE_FORBIDDEN")
        self._mode = None
        self._session_id = None
        self._next_job = 0
        self._session_start_full_get = None
        self._session_started_at = None
        self._session_max_seconds = None
        self._session_end_full_get = None
        self._session_end_document_sha256 = None
        self._session_verified_jobs = 0
        self._session_partial_jobs = 0
        self._session_job_states = {}
        self._high_water_seconds_per_byte = 0.0
        self._high_water_seconds_per_object = 0.0
        self._has_successful_job_sample = False
        self._terminalized_sessions = set()
        self._thread = None
        self._invoke_result = {}
        self._lock = threading.RLock()

    def _record_budget(self, session_id):
        """Charge before invocation; failed/ambiguous starts are not refunded."""
        import fcntl
        self.budget_path.parent.mkdir(parents=True, exist_ok=True)
        if self.budget_path.is_symlink():
            raise SessionAuditError("AUDITOR_SESSION_BUDGET_SYMLINK")
        with self.budget_path.open("a+b") as stream:
            fcntl.flock(stream.fileno(), fcntl.LOCK_EX)
            stream.seek(0); raw_rows = [line for line in stream.read().splitlines() if line]
            rows = []; seen = set()
            for raw in raw_rows:
                try: row = json.loads(raw)
                except (ValueError, UnicodeDecodeError):
                    raise SessionAuditError("AUDITOR_SESSION_BUDGET_ROW_INVALID") from None
                if (row.get("record_type") not in ("DISPATCH", "OUTCOME", "RESOLUTION")
                        or row.get("block") not in ("analysis", None)):
                    raise SessionAuditError("AUDITOR_SESSION_BUDGET_SEQUENCE_INVALID")
                if row.get("record_type") == "DISPATCH":
                    attempt = row.get("attempt_id")
                    if (not _uuid(attempt) or not isinstance(row.get("function_arn"), str)
                            or not row["function_arn"] or not _sha(row.get("package_sha256"))):
                        raise SessionAuditError("AUDITOR_SESSION_BUDGET_SEQUENCE_INVALID")
                    if attempt in seen:
                        raise SessionAuditError("AUDITOR_SESSION_ID_REPLAY")
                    seen.add(attempt); rows.append(row)
            if len(rows) >= MAX_SESSIONS:
                raise SessionAuditError("AUDITOR_SESSION_CAP_EXHAUSTED")
            if not _uuid(session_id) or session_id in seen:
                raise SessionAuditError("AUDITOR_SESSION_ID_REPLAY")
            row = {"record_type": "DISPATCH", "schema_version": 1, "block": "analysis",
                   "campaign_id": self.binding["campaign_id"], "attempt_id": session_id,
                   "dispatch_kind": "ARCHIVE_AUDITOR_SESSION",
                   "function_arn": self.binding["function_arn"],
                   "published_function_version": str(self.binding["version"]),
                   "package_sha256": self.binding["code_sha256"],
                   "source_manifest_sha256": self.binding["source_sha256"],
                   "global_attempt_ceiling": 15584, "analysis_session_ceiling": MAX_SESSIONS,
                   "charge": "CONSUMED_NO_REFUND"}
            def append_dispatch():
                stream.seek(0, os.SEEK_END); stream.write(canonical_bytes(row) + b"\n")
                stream.flush(); os.fsync(stream.fileno())
            if self.dispatch_admission is None:
                raise SessionAuditError("AUDITOR_GLOBAL_DISPATCH_ADMISSION_REQUIRED")
            self.dispatch_admission(row, append_dispatch)

    def _job_assignments(self, attempt_id):
        if not self.job_registry_path.exists():
            return []
        rows = []
        for ordinal, line in enumerate(self.job_registry_path.read_text().splitlines()):
            if not line:
                continue
            try: row = json.loads(line)
            except (ValueError, UnicodeDecodeError):
                raise SessionAuditError("AUDITOR_JOB_REGISTRY_ROW_INVALID") from None
            if (row.get("schema_version") != 1 or row.get("record_type") != "AUDIT_JOB_ASSIGNMENT"
                    or row.get("ordinal") != ordinal or row.get("charge") != "CONSUMED_NO_REFUND"
                    or not _uuid(row.get("session_id")) or not _uuid(row.get("attempt_id"))
                    or not _sha(row.get("manifest_sha256"))
                    or type(row.get("job_number")) is not int
                    or not 0 <= row["job_number"] < MAX_JOBS_PER_SESSION):
                raise SessionAuditError("AUDITOR_JOB_REGISTRY_SEQUENCE_INVALID")
            if row.get("attempt_id") == attempt_id:
                rows.append(row)
        return rows

    def _charge_analysis_job(self, attempt_id, manifest_sha, session_id, number):
        import fcntl
        if (not _uuid(attempt_id) or not _sha(manifest_sha) or not _uuid(session_id)
                or type(number) is not int or not 0 <= number < MAX_JOBS_PER_SESSION):
            raise SessionAuditError("AUDITOR_JOB_ASSIGNMENT_IDENTITY_INVALID")
        self.analysis_budget_path.parent.mkdir(parents=True, exist_ok=True)
        self.job_registry_path.parent.mkdir(parents=True, exist_ok=True)
        if self.analysis_budget_path.is_symlink() or self.job_registry_path.is_symlink():
            raise SessionAuditError("AUDITOR_JOB_BUDGET_SYMLINK")
        # One lock protects both the global job cap and its attempt/session index.
        lock_path = self.analysis_budget_path.with_suffix(self.analysis_budget_path.suffix + ".lock")
        with lock_path.open("a+b") as lock:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
            raw_budget = [line for line in self.analysis_budget_path.read_bytes().splitlines() if line] if self.analysis_budget_path.exists() else []
            raw_registry = [line for line in self.job_registry_path.read_bytes().splitlines() if line] if self.job_registry_path.exists() else []
            budget_rows = []
            registry_rows = []
            for target, raw_rows, label in ((budget_rows, raw_budget, "BUDGET"),
                                            (registry_rows, raw_registry, "REGISTRY")):
                for ordinal, raw in enumerate(raw_rows):
                    try: row = json.loads(raw)
                    except (ValueError, UnicodeDecodeError):
                        raise SessionAuditError("AUDITOR_JOB_" + label + "_ROW_INVALID") from None
                    if (row.get("schema_version") != 1 or row.get("record_type") != "AUDIT_JOB_ASSIGNMENT"
                            or row.get("ordinal") != ordinal or row.get("charge") != "CONSUMED_NO_REFUND"
                            or not _uuid(row.get("session_id")) or not _uuid(row.get("attempt_id"))
                            or not _sha(row.get("manifest_sha256"))):
                        raise SessionAuditError("AUDITOR_JOB_" + label + "_SEQUENCE_INVALID")
                    target.append(row)
            if len(budget_rows) != len(registry_rows) or budget_rows != registry_rows:
                raise SessionAuditError("AUDITOR_JOB_BUDGET_REGISTRY_DISAGREEMENT")
            if any(row["attempt_id"] == attempt_id and row["manifest_sha256"] != manifest_sha
                   for row in registry_rows):
                raise SessionAuditError("AUDITOR_ATTEMPT_MANIFEST_REPLAY_CONFLICT")
            session_numbers = sorted(row["job_number"] for row in registry_rows
                                     if row["session_id"] == session_id)
            if session_numbers != list(range(len(session_numbers))) or number != len(session_numbers):
                raise SessionAuditError("AUDITOR_SESSION_JOB_SEQUENCE_INVALID")
            if len(budget_rows) >= MAX_AUDIT_JOB_ASSIGNMENTS:
                raise SessionAuditError("AUDITOR_ANALYSIS_JOB_CAP_EXHAUSTED")
            assignment = {"schema_version": 1, "record_type": "AUDIT_JOB_ASSIGNMENT", "attempt_id": attempt_id,
                "manifest_sha256": manifest_sha, "session_id": session_id,
                "job_number": number, "ordinal": len(budget_rows),
                "charge": "CONSUMED_NO_REFUND"}
            with self.analysis_budget_path.open("ab") as budget:
                budget.write(canonical_bytes(assignment) + b"\n"); budget.flush(); os.fsync(budget.fileno())
            with self.job_registry_path.open("ab") as registry:
                registry.write(canonical_bytes(assignment) + b"\n"); registry.flush(); os.fsync(registry.fileno())
            return assignment

    def _record_job_event(self, assignment, manifest, status, proof=None):
        """Keep job outcomes separate from Lambda invocation charges.

        This summary contains only opaque identity hashes, counts, flags, and a
        generic failure code. Detailed reserve evidence stays in the sealed
        attempt directory and the remote session result.
        """
        import fcntl
        if status not in ("VERIFIED_COMPLETE", "BYTE_VERIFIED_TRACE_INCOMPLETE",
                          "PARTIAL_BYTE_PROOF", "NOT_CONSUMED_BY_SESSION",
                          "RECONCILIATION_REQUIRED"):
            raise SessionAuditError("AUDITOR_JOB_STATUS_INVALID")
        self.job_status_path.parent.mkdir(parents=True, exist_ok=True)
        if self.job_status_path.is_symlink():
            raise SessionAuditError("AUDITOR_JOB_STATUS_SYMLINK")
        assignment_id = sha256_bytes(canonical_bytes({
            "attempt_id": assignment["attempt_id"], "manifest_sha256": assignment["manifest_sha256"],
            "session_id": assignment["session_id"], "job_number": assignment["job_number"]}))
        if proof is None:
            byte_complete = trace_complete = identity_complete = None
            trace_state = "NOT_RUN"
            object_count = 0
        else:
            byte_complete = proof.get("byte_verification_complete") is True
            if proof.get("integrity_only"):
                trace_complete = proof.get("trace_complete") is True
                identity_complete = proof.get("identity_coverage_complete") is True
                trace_state = "COMPLETE" if trace_complete and identity_complete else "INCOMPLETE"
            else:
                trace = proof.get("trace_audit") or {}
                trace_complete = trace.get("complete") is True
                coverage = trace.get("identity_coverage")
                identity_complete = coverage.get("complete") is True if isinstance(coverage, dict) else False
                trace_state = proof.get("trace_integrity_status", "NOT_RUN")
            object_count = len(proof.get("objects", proof.get("object_proofs", [])))
        expected_count = (1 + len(manifest.get("chunks", []))
            + len(manifest.get("supplemental_objects", []))
            + (2 if manifest.get("helper_retention") else 0))
        if proof is not None:
            if byte_complete and trace_complete and identity_complete:
                status = "VERIFIED_COMPLETE"
            elif byte_complete:
                status = "BYTE_VERIFIED_TRACE_INCOMPLETE"
            else:
                status = "PARTIAL_BYTE_PROOF"
        row = {"schema_version": 1, "record_type": "AUDIT_JOB_EVENT",
            "assignment_sha256": assignment_id,
            "attempt_id_sha256": sha256_bytes(assignment["attempt_id"].encode()),
            "session_id_sha256": sha256_bytes(assignment["session_id"].encode()),
            "job_number": assignment["job_number"],
            "manifest_sha256": assignment["manifest_sha256"],
            "status": status, "byte_verification_complete": byte_complete,
            "trace_integrity_status": trace_state,
            "identity_coverage_complete": identity_complete,
            "verified_object_count": object_count,
            "expected_object_count": expected_count,
            "error_code": "AUDITOR_JOB_RECONCILIATION_REQUIRED" if status == "RECONCILIATION_REQUIRED" else None}
        lock_path = self.job_status_path.with_suffix(self.job_status_path.suffix + ".lock")
        if lock_path.is_symlink():
            raise SessionAuditError("AUDITOR_JOB_STATUS_LOCK_SYMLINK")
        with lock_path.open("a+b") as lock:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
            prior_rows = []
            if self.job_status_path.exists():
                with self.job_status_path.open("rb") as stream:
                    for line in stream:
                        if not line.endswith(b"\n"):
                            raise SessionAuditError("AUDITOR_JOB_STATUS_LEDGER_TORN")
                        try: existing = json.loads(line)
                        except (ValueError, UnicodeDecodeError):
                            raise SessionAuditError("AUDITOR_JOB_STATUS_LEDGER_INVALID") from None
                        if (existing.get("schema_version") != 1
                                or existing.get("record_type") != "AUDIT_JOB_EVENT"
                                or not _sha(existing.get("assignment_sha256"))):
                            raise SessionAuditError("AUDITOR_JOB_STATUS_LEDGER_INVALID")
                        if existing["assignment_sha256"] == assignment_id:
                            prior_rows.append(existing)
            terminal = {"VERIFIED_COMPLETE", "BYTE_VERIFIED_TRACE_INCOMPLETE",
                        "PARTIAL_BYTE_PROOF", "NOT_CONSUMED_BY_SESSION"}
            if prior_rows and prior_rows[-1].get("status") in terminal:
                comparable = dict(prior_rows[-1]); comparable.pop("event_index", None)
                if comparable != row:
                    raise SessionAuditError("AUDITOR_JOB_STATUS_TERMINAL_CONFLICT")
                return prior_rows[-1]
            row["event_index"] = len(prior_rows)
            with self.job_status_path.open("ab") as stream:
                stream.write(canonical_bytes(row) + b"\n"); stream.flush(); os.fsync(stream.fileno())
        return row

    def _proof_for_assignment(self, assignment, manifest, deadline):
        base = self._keys(assignment["session_id"])
        key = f"{base}/results/job-{assignment['job_number']:08d}.json"
        end_key = base + "/END.json"
        while self.clock() < deadline:
            result = self._get_poll_json(key, deadline=deadline, allow_missing=True)
            if result is not None:
                raw_result = result.pop("_raw_bytes", None)
                full_get = result.pop("_full_get", {})
                try:
                    proof = validate_audit_result(result, assignment["session_id"],
                        assignment["job_number"], manifest, self.binding)
                except SessionAuditError as error:
                    if raw_result is not None:
                        self._preserve_failed_result(assignment, manifest, raw_result,
                                                     full_get, error)
                    raise
                proof["result_full_get"] = full_get
                return proof
            end = self._get_poll_json(end_key, deadline=deadline, allow_missing=True, max_bytes=64 * 1024)
            if end is not None:
                if end.get("session_id") != assignment["session_id"]:
                    raise SessionAuditError("SESSION_END_BINDING_MISMATCH")
                if end.get("next_job_number", -1) > assignment["job_number"]:
                    raise SessionAuditError("SESSION_PROCESSED_JOB_RESULT_MISSING")
                return None
            self.sleep(POLL_SECONDS)
        raise SessionAuditError("AUDITOR_JOB_PENDING_WITHOUT_TERMINAL_SESSION_EVIDENCE")

    def _preserve_failed_result(self, assignment, manifest, raw_result, full_get, error):
        """Keep the exact invalid response and a typed hash-only error receipt."""
        try:
            uuid.UUID(assignment["session_id"])
            job_number = assignment["job_number"]
            if type(job_number) is not int or job_number < 0:
                raise ValueError
        except (KeyError, TypeError, ValueError, AttributeError):
            raise SessionAuditError("AUDITOR_FAILED_RESULT_ASSIGNMENT_INVALID") from None
        area = ("evidence/sealed-reserve/archive-auditor-failed-results" if self.sealed_mode else
                "evidence/qualification/in-region-archive-auditor/failed-results")
        target = self.root / area / assignment["session_id"] / f"job-{job_number:08d}"
        target.mkdir(parents=True, exist_ok=True)
        if target.is_symlink():
            raise SessionAuditError("AUDITOR_FAILED_RESULT_PATH_UNSAFE")
        result_path = target / "result.json"
        if result_path.exists():
            if result_path.is_symlink() or not result_path.is_file() or result_path.read_bytes() != raw_result:
                raise SessionAuditError("AUDITOR_FAILED_RESULT_REPLAY_CONFLICT")
        else:
            try:
                with result_path.open("xb") as stream:
                    stream.write(raw_result); stream.flush(); os.fsync(stream.fileno())
            except FileExistsError:
                if result_path.is_symlink() or result_path.read_bytes() != raw_result:
                    raise SessionAuditError("AUDITOR_FAILED_RESULT_REPLAY_CONFLICT") from None
        receipt = {"schema_version": 1, "record_type": "FAILED_AUDITOR_RESULT",
            "mode": "INTEGRITY_ONLY" if self.sealed_mode else manifest.get("audit_mode"),
            "session_id": assignment["session_id"], "job_number": job_number,
            "manifest_sha256": assignment.get("manifest_sha256"),
            "result_sha256": sha256_bytes(raw_result), "result_bytes": len(raw_result),
            "result_full_get": full_get,
            "validation_error_code": str(error),
            "result_path": str(result_path.relative_to(self.root))}
        persist_exact_json(target / "failure-receipt.json", receipt)

    def _keys(self, session_id):
        base = self.binding["session_prefix"].rstrip("/") + "/" + session_id
        return base

    def _invoke_once(self, session_id):
        try:
            response = self.lambda_client.invoke(
                FunctionName=self.binding["function_arn"], InvocationType="RequestResponse",
                Payload=canonical_bytes({"session_id": session_id}))
            payload = response.get("Payload")
            raw = payload.read() if payload is not None else b""
            self._invoke_result.update(response=response, payload=raw)
        except BaseException as error:
            # An invoke error after the request may be ambiguous. Never retry.
            self._invoke_result["error"] = type(error).__name__

    def _get_poll_json(self, key, *, deadline, allow_missing=False, max_bytes=MAX_JOB_BYTES):
        """Retry only bounded, read-only result polling transport failures."""
        from botocore.exceptions import (ConnectionClosedError, ConnectTimeoutError,
            EndpointConnectionError, ReadTimeoutError,
            ResponseStreamingError)
        from operations import timed_call
        transient = (ConnectionClosedError, ConnectTimeoutError, EndpointConnectionError,
                     ReadTimeoutError, ResponseStreamingError)
        last_error = None
        for read_number in range(3):
            if self.clock() >= deadline:
                if last_error is not None:
                    raise last_error
                raise SessionAuditError("AUDITOR_JOB_PENDING_WITHOUT_TERMINAL_SESSION_EVIDENCE")
            try:
                return timed_call("auditor_poll_readonly_get", self._get_json, key,
                                  allow_missing=allow_missing, max_bytes=max_bytes)
            except Exception as error:
                transport = error
                if isinstance(error, SessionAuditError):
                    if str(error) != "SESSION_OBJECT_GET_FAILED":
                        raise
                    transport = error.__cause__
                transport_type = next((kind for kind in transient if isinstance(transport, kind)), None)
                if transport_type is None or read_number == 2:
                    raise
                last_error = error
                remaining = deadline - self.clock()
                if remaining <= 0:
                    raise
                timed_call("auditor_poll_transport_retry_" + transport_type.__name__,
                           self.sleep, min(POLL_SECONDS, remaining))

    def _get_json(self, key, *, allow_missing=False, max_bytes=MAX_JOB_BYTES):
        try:
            response = self.s3.get_object(Bucket=self.binding["bucket"], Key=key)
        except BaseException as error:
            error_response = getattr(error, "response", None)
            if not isinstance(error_response, dict):
                error_response = {}
            error_details = error_response.get("Error")
            metadata = error_response.get("ResponseMetadata")
            code = error_details.get("Code") if isinstance(error_details, dict) else None
            status = metadata.get("HTTPStatusCode") if isinstance(metadata, dict) else None
            if allow_missing and (code in ("NoSuchKey", "NotFound", "404") or status == 404):
                return None
            raise SessionAuditError("SESSION_OBJECT_GET_FAILED") from error
        body = response.get("Body")
        if body is None:
            raise SessionAuditError("SESSION_OBJECT_BODY_MISSING")
        data = bytearray()
        try:
            while True:
                part = body.read(min(64 * 1024, max_bytes + 1 - len(data)))
                if not part: break
                data.extend(part)
                if len(data) > max_bytes: raise SessionAuditError("SESSION_OBJECT_SIZE_CAP")
        finally:
            body.close()
        if response.get("ContentLength") is not None and response["ContentLength"] != len(data):
            raise SessionAuditError("SESSION_OBJECT_LENGTH_MISMATCH")
        try:
            value = json.loads(data)
        except (ValueError, UnicodeDecodeError):
            raise SessionAuditError("SESSION_OBJECT_JSON_INVALID") from None
        if not isinstance(value, dict): raise SessionAuditError("SESSION_OBJECT_JSON_SHAPE")
        value["_raw_bytes"] = bytes(data)
        value["_full_get"] = {"sha256": sha256_bytes(data), "bytes": len(data),
                              "etag": response.get("ETag"), "version_id": response.get("VersionId")}
        return value

    def _put_json_immutable(self, key, value):
        data = canonical_bytes(value)
        try:
            self.s3.put_object(Bucket=self.binding["bucket"], Key=key, Body=data,
                               ContentType="application/json", IfNoneMatch="*")
        except BaseException:
            # Reconcile a lost PUT acknowledgment by complete exact GET only.
            stored = self._get_json(key, allow_missing=True)
            if stored is None or {k: v for k, v in stored.items()
                                  if k not in ("_full_get", "_raw_bytes")} != value:
                raise SessionAuditError("SESSION_IMMUTABLE_PUT_NOT_RECONCILED") from None
            return stored["_full_get"]
        stored = self._get_json(key, allow_missing=False)
        if {k: v for k, v in stored.items()
                if k not in ("_full_get", "_raw_bytes")} != value:
            raise SessionAuditError("SESSION_IMMUTABLE_PUT_CONTENT_MISMATCH")
        return stored["_full_get"]

    def _start_session(self):
        sid = str(uuid.uuid4())
        self._record_budget(sid)
        self._session_id, self._next_job = sid, 0
        self._invoke_result = {}
        self._session_started_at = self.clock()
        self._session_max_seconds = None
        self._session_end_full_get = None
        self._session_end_document_sha256 = None
        self._session_verified_jobs = 0
        self._session_partial_jobs = 0
        self._session_job_states = {}
        self._thread = threading.Thread(target=self._invoke_once, args=(sid,),
                                        name="archive-auditor-session", daemon=True)
        self._thread.start()
        deadline = self.clock() + self.timeout
        start_key = self._keys(sid) + "/START.json"
        while self.clock() < deadline:
            start = self._get_poll_json(start_key, deadline=deadline, allow_missing=True, max_bytes=64 * 1024)
            if start is not None:
                if (start.get("session_id") != sid
                        or start.get("session_source_sha256") != self.binding["session_runtime_source_sha256"]
                        or start.get("auditor_source_sha256") != self.binding["source_sha256"]
                        or start.get("auditor_code_sha256") != self.binding["code_sha256"]
                        or type(start.get("max_jobs")) is not int
                        or not 1 <= start["max_jobs"] <= MAX_JOBS_PER_SESSION
                        or type(start.get("max_session_seconds")) is not int
                        or not 1 <= start["max_session_seconds"] <= MAX_SESSION_SECONDS):
                    raise SessionAuditError("SESSION_START_BINDING_MISMATCH")
                self._session_start_full_get = start["_full_get"]
                self._session_max_seconds = start["max_session_seconds"]
                return
            if self._invoke_result.get("error"):
                # Positive S3 session evidence is mandatory before any retry.
                raise SessionAuditError("SESSION_INVOKE_AMBIGUOUS_WITHOUT_START")
            self.sleep(POLL_SECONDS)
        raise SessionAuditError("SESSION_START_EVIDENCE_TIMEOUT")

    def _wait_end(self, deadline):
        key = self._keys(self._session_id) + "/END.json"
        while self.clock() < deadline:
            end = self._get_json(key, allow_missing=True, max_bytes=64 * 1024)
            if end is not None:
                status = end.get("status")
                succeeded = end.get("jobs_succeeded")
                failed = end.get("jobs_failed")
                next_job = end.get("next_job_number")
                if (end.get("session_id") != self._session_id
                        or status not in ("CLOSED", "EXPIRED_INSUFFICIENT_JOB_HEADROOM",
                                          "MAX_JOBS_REACHED", "FAILED")
                        or type(next_job) is not int
                        or not 0 <= next_job <= MAX_JOBS_PER_SESSION
                        or type(succeeded) is not int or succeeded < 0
                        or type(failed) is not int or failed < 0
                        or succeeded + failed != next_job
                        or end.get("session_source_sha256") != self.binding["session_runtime_source_sha256"]
                        or end.get("auditor_code_sha256") != self.binding["code_sha256"]
                        or end.get("error_code") is not None):
                    raise SessionAuditError("SESSION_END_SCHEMA_OR_BINDING_INVALID")
                self._session_end_full_get = end.get("_full_get")
                self._session_end_document_sha256 = sha256_bytes(end.get("_raw_bytes", b""))
                if self._thread is not None:
                    self._thread.join(timeout=max(0.0, deadline - self.clock()))
                    response = self._invoke_result.get("response")
                    if response is None:
                        raise SessionAuditError("SESSION_END_WITHOUT_LAMBDA_RESPONSE")
                    if (response.get("StatusCode") != 200 or response.get("FunctionError")
                            or response.get("ExecutedVersion") != self.binding["version"]):
                        raise SessionAuditError("SESSION_LAMBDA_TERMINAL_RESPONSE_INVALID")
                return end
            self.sleep(POLL_SECONDS)
        raise SessionAuditError("SESSION_END_TIMEOUT")

    @staticmethod
    def _manifest_cost(manifest):
        refs = [manifest.get("observation", {}), *manifest.get("chunks", []),
                *manifest.get("supplemental_objects", [])]
        retention = manifest.get("helper_retention")
        if retention:
            refs.extend([retention.get("receipt", {}), retention.get("journal", {})])
        return max(1, sum(int(ref.get("bytes", 0)) for ref in refs)), max(1, len(refs))

    def _estimated_job_seconds(self, manifest):
        """Use an explicit cold-start floor and scale only from completed jobs."""
        byte_count, object_count = self._manifest_cost(manifest)
        if self._cost_reference is not None:
            return max(float(self.min_observed_job_estimate_seconds),
                       self._cost_reference.estimate(byte_count, object_count))
        if not self._has_successful_job_sample:
            return float(self.cold_job_estimate_seconds)
        return max(float(self.min_observed_job_estimate_seconds),
                   self.observed_cost_multiplier * self._high_water_seconds_per_byte * byte_count,
                   self.observed_cost_multiplier * self._high_water_seconds_per_object * object_count)

    @staticmethod
    def _proof_fully_accepted(proof):
        if proof.get("byte_verification_complete") is not True:
            return False
        if proof.get("integrity_only") is True:
            return (proof.get("trace_complete") is True
                    and proof.get("identity_coverage_complete") is True)
        trace = proof.get("trace_audit")
        coverage = trace.get("identity_coverage") if isinstance(trace, dict) else None
        return (proof.get("trace_integrity_status") in ("COMPLETE", "VERIFIED")
                and isinstance(trace, dict) and trace.get("complete") is True
                and isinstance(coverage, dict) and coverage.get("complete") is True)

    def _assignment_state_key(self, assignment):
        return (assignment.get("session_id"), assignment.get("job_number"))

    def _mark_assignment_state(self, assignment, state):
        if assignment.get("session_id") != self._session_id:
            return
        self._session_job_states[self._assignment_state_key(assignment)] = state
        self._session_verified_jobs = sum(
            value == "VERIFIED_COMPLETE" for value in self._session_job_states.values())
        self._session_partial_jobs = sum(
            value != "VERIFIED_COMPLETE" for value in self._session_job_states.values())

    def _job_fits_active_session(self, manifest):
        if (self._session_id is None or self._session_started_at is None
                or self._session_max_seconds is None
                or self._next_job >= MAX_JOBS_PER_SESSION):
            return False
        # This is checked after the worker response. Any time spent waiting for
        # that response while this session was open is already subtracted here.
        remaining = self._session_started_at + self._session_max_seconds - self.clock()
        required = (self._estimated_job_seconds(manifest) + self.min_job_start_seconds
                    + self.end_write_guard_seconds + self.rotation_safety_seconds)
        return remaining >= required

    def _job_fits_fresh_session(self, manifest):
        """Preflight that a job can fit the configured maximum session window."""
        required = (self._estimated_job_seconds(manifest) + self.min_job_start_seconds
                    + self.end_write_guard_seconds + self.rotation_safety_seconds)
        return required <= MAX_SESSION_SECONDS

    def _record_job_sample(self, elapsed, manifest):
        byte_count, object_count = self._manifest_cost(manifest)
        if self._cost_reference is not None:
            self._cost_reference.accepted_sample(elapsed, byte_count, object_count)
        self._high_water_seconds_per_byte = max(
            self._high_water_seconds_per_byte, max(0.0, elapsed) / byte_count)
        self._high_water_seconds_per_object = max(
            self._high_water_seconds_per_object, max(0.0, elapsed) / object_count)
        self._has_successful_job_sample = True

    def _terminalize_session(self, end, close_full_get):
        sid = self._session_id
        if sid in self._terminalized_sessions:
            return
        if self.terminal_admission is None:
            raise SessionAuditError("AUDITOR_SESSION_TERMINAL_ADMISSION_REQUIRED")
        response = self._invoke_result.get("response") or {}
        payload = self._invoke_result.get("payload", b"")
        end_counts_consistent = (
            type(end.get("next_job_number")) is int
            and end.get("next_job_number") == self._next_job
            and type(end.get("jobs_succeeded")) is int
            and end.get("jobs_succeeded") == self._session_verified_jobs
            and type(end.get("jobs_failed")) is int
            and end.get("jobs_failed") == self._session_partial_jobs
            and end.get("jobs_succeeded", -1) + end.get("jobs_failed", -1)
                == end.get("next_job_number", -2))
        end_closed = end.get("status") == "CLOSED"
        terminal_status = ("COMPLETED" if end_closed and end_counts_consistent
                           and not self._session_partial_jobs else "PARTIAL")
        details = {
            "schema_version": 1, "session_id": sid,
            "terminal_status": terminal_status,
            "session_end_status": end.get("status"),
            "session_end_counts_consistent": end_counts_consistent,
            "session_end_closed": end_closed,
            "session_end_next_job_number": end.get("next_job_number"),
            "session_verified_job_count": self._session_verified_jobs,
            "session_partial_job_count": self._session_partial_jobs,
            "start_full_get": self._session_start_full_get,
            "end_full_get": self._session_end_full_get,
            "end_document_sha256": self._session_end_document_sha256,
            "close_full_get": close_full_get,
            "lambda_status_code": response.get("StatusCode"),
            "lambda_executed_version": response.get("ExecutedVersion"),
            "lambda_payload_sha256": sha256_bytes(payload),
            "reserve_human_readable": False,
            "sealed_integrity_only": self._mode == "INTEGRITY_ONLY",
        }
        if self.sealed_mode:
            evidence = {
                "schema_version": 1, "session_id": sid,
                "terminal_status": terminal_status,
                "session_verified_job_count": self._session_verified_jobs,
                "session_partial_job_count": self._session_partial_jobs,
                "session_end_counts_consistent": end_counts_consistent,
                "session_end_closed": end_closed,
                "reserve_human_readable": False,
                "sealed_integrity_only": True,
                "_sealed_details": details,
            }
        else:
            evidence = details
        self.terminal_admission(sid, terminal_status, evidence)
        self._terminalized_sessions.add(sid)

    def _close_and_terminalize(self):
        if self._session_id is None:
            return None
        sid = self._session_id
        base = self._keys(sid)
        close_full_get = self._put_json_immutable(base + "/CLOSE.json", {
            "schema_version": 1, "session_id": sid,
            "next_job_number": self._next_job})
        end = self._wait_end(self.clock() + self.timeout)
        end["close_full_get"] = close_full_get
        self._terminalize_session(end, close_full_get)
        self._session_id = None
        self._session_started_at = None
        self._session_max_seconds = None
        if self.sealed_mode:
            return {key: end.get(key) for key in (
                "schema_version", "session_id", "status", "next_job_number",
                "jobs_succeeded", "jobs_failed")} | {"integrity_only": True}
        return end

    def preflight_query_capacity(self, *, global_remaining, trace_expected=True):
        """Read-only check before query DISPATCH; charges remain in admission callbacks."""
        if not trace_expected:
            return {"required_global_slots": 1, "session_needed": False}
        if self.analysis_budget_path.is_symlink() or self.job_registry_path.is_symlink():
            raise SessionAuditError("AUDITOR_JOB_BUDGET_SYMLINK")
        assignment_rows = []
        for path, label in ((self.analysis_budget_path, "BUDGET"),
                            (self.job_registry_path, "REGISTRY")):
            rows = []
            if path.exists():
                for ordinal, line in enumerate(path.read_bytes().splitlines()):
                    if not line:
                        continue
                    try:
                        row = json.loads(line)
                    except (ValueError, UnicodeDecodeError):
                        raise SessionAuditError("AUDITOR_JOB_" + label + "_ROW_INVALID") from None
                    if (row.get("schema_version") != 1
                            or row.get("record_type") != "AUDIT_JOB_ASSIGNMENT"
                            or row.get("ordinal") != ordinal
                            or row.get("charge") != "CONSUMED_NO_REFUND"
                            or not _uuid(row.get("attempt_id"))
                            or not _uuid(row.get("session_id"))
                            or not _sha(row.get("manifest_sha256"))):
                        raise SessionAuditError("AUDITOR_JOB_" + label + "_SEQUENCE_INVALID")
                    rows.append(row)
            assignment_rows.append(rows)
        if assignment_rows[0] != assignment_rows[1]:
            raise SessionAuditError("AUDITOR_JOB_BUDGET_REGISTRY_DISAGREEMENT")
        assignments = len(assignment_rows[0])
        if assignments >= MAX_AUDIT_JOB_ASSIGNMENTS:
            raise SessionAuditError("AUDITOR_ANALYSIS_JOB_CAP_EXHAUSTED")
        # The exact object count/size cannot be known before the worker returns.
        # Therefore hold a fresh-session slot before every traced query, even if the
        # active session may eventually fit; actual charge still occurs after response.
        session_needed = True
        session_count = self._count_session_dispatches()
        if session_needed and session_count >= MAX_SESSIONS:
            raise SessionAuditError("AUDITOR_SESSION_CAP_EXHAUSTED")
        required = 1 + int(session_needed)
        if type(global_remaining) is not int or global_remaining < required:
            raise SessionAuditError("AUDITOR_GLOBAL_CAPACITY_INSUFFICIENT")
        return {"required_global_slots": required, "session_needed": session_needed,
                "session_dispatches": session_count, "job_assignments": assignments}

    def _count_session_dispatches(self):
        if self.budget_path.is_symlink():
            raise SessionAuditError("AUDITOR_SESSION_BUDGET_SYMLINK")
        if not self.budget_path.exists():
            return 0
        count = 0
        for line in self.budget_path.read_bytes().splitlines():
            if not line:
                continue
            try:
                row = json.loads(line)
            except (ValueError, UnicodeDecodeError):
                raise SessionAuditError("AUDITOR_SESSION_BUDGET_ROW_INVALID") from None
            if row.get("record_type") == "DISPATCH":
                count += 1
        return count

    def _ensure_session(self):
        if self._session_id is None:
            self._start_session()
            return
        end = self._get_json(self._keys(self._session_id) + "/END.json",
                             allow_missing=True, max_bytes=64 * 1024)
        if end is not None:
            if end.get("session_id") != self._session_id:
                raise SessionAuditError("SESSION_END_BINDING_MISMATCH")
            if self._next_job < end.get("next_job_number", -1):
                raise SessionAuditError("SESSION_END_HAS_UNCONSUMED_JOB")
            end = self._wait_end(self.clock() + self.timeout)
            self._terminalize_session(end, None)
            self._session_id = None
            return self._start_session()
        if self._next_job >= MAX_JOBS_PER_SESSION:
            self._close_and_terminalize()
            self._start_session()

    def audit_trace(self, request, observation, receipt_observation, *, mode="ANALYSIS",
                    helper_retention=None):
        if mode not in ("ANALYSIS", "INTEGRITY_ONLY"):
            raise SessionAuditError("SESSION_AUDIT_MODE_INVALID")
        if (self.sealed_mode and mode != "INTEGRITY_ONLY") or (not self.sealed_mode and mode == "INTEGRITY_ONLY"):
            raise SessionAuditError("SESSION_MODE_MIXED_OR_POLICY_MISMATCH")
        if self._mode is not None and self._mode != mode:
            raise SessionAuditError("SESSION_MODE_MIXED_OR_POLICY_MISMATCH")
        self._mode = mode
        manifest = build_schema2_manifest(request, observation, receipt_observation,
                                          helper_retention=helper_retention, mode=mode)
        with self._lock:
            manifest_sha = sha256_bytes(canonical_bytes(manifest))
            deadline = self.clock() + self.timeout
            prior = self._job_assignments(request["attempt_id"])
            if prior:
                latest = prior[-1]
                if latest.get("manifest_sha256") != manifest_sha:
                    raise SessionAuditError("AUDITOR_ATTEMPT_MANIFEST_REPLAY_CONFLICT")
                try:
                    proof = self._proof_for_assignment(latest, manifest, deadline)
                except Exception:
                    self._mark_assignment_state(latest, "FAILED")
                    self._record_job_event(latest, manifest, "RECONCILIATION_REQUIRED")
                    raise
                if proof is not None:
                    sid = latest["session_id"]
                    try:
                        start = self._get_json(self._keys(sid) + "/START.json", max_bytes=64 * 1024)
                        job = self._get_json(
                            f"{self._keys(sid)}/jobs/job-{latest['job_number']:08d}.json")
                        if (start.get("session_source_sha256") != self.binding["session_runtime_source_sha256"]
                                or start.get("auditor_code_sha256") != self.binding["code_sha256"]
                                or job.get("session_id") != sid or job.get("job_number") != latest["job_number"]
                                or job.get("manifest") != manifest):
                            raise SessionAuditError("AUDITOR_REPLAY_SESSION_EVIDENCE_MISMATCH")
                    except SessionAuditError:
                        self._mark_assignment_state(latest, "FAILED")
                        raise
                    except Exception:
                        self._mark_assignment_state(latest, "FAILED")
                        raise SessionAuditError("AUDITOR_REPLAY_SESSION_EVIDENCE_MISMATCH") from None
                    self._mark_assignment_state(
                        latest, "VERIFIED_COMPLETE" if self._proof_fully_accepted(proof) else "PARTIAL")
                    proof["session_start_full_get"] = start["_full_get"]
                    proof["session_job_full_get"] = job["_full_get"]
                    self._record_job_event(latest, manifest, "VERIFIED_COMPLETE", proof)
                    return proof
                self._record_job_event(latest, manifest, "NOT_CONSUMED_BY_SESSION")
                # END with next_job_number <= this job proves it was unfinished;
                # the immutable query evidence is resubmitted under a fresh
                # session UUID, never the query or its Lambda invocation.
            # Reject a manifest that cannot fit even a brand-new session before
            # dispatching a metered Lambda session invocation.
            if not self._job_fits_fresh_session(manifest):
                raise SessionAuditError("AUDITOR_JOB_ESTIMATE_EXCEEDS_FRESH_SESSION")
            previous_sid = self._session_id
            self._ensure_session()
            if not self._job_fits_active_session(manifest):
                # If _ensure_session just dispatched a fresh session, this is
                # an actual START window smaller than policy's maximum. Close
                # it and fail; never consume a second fresh-session charge.
                if previous_sid is None or self._session_id != previous_sid:
                    self._close_and_terminalize()
                    raise SessionAuditError("AUDITOR_JOB_ESTIMATE_EXCEEDS_FRESH_SESSION")
                self._close_and_terminalize()
                self._start_session()
                if not self._job_fits_active_session(manifest):
                    self._close_and_terminalize()
                    raise SessionAuditError("AUDITOR_JOB_ESTIMATE_EXCEEDS_FRESH_SESSION")
            sid, number = self._session_id, self._next_job
            base = self._keys(sid)
            job = {"schema_version": 1, "session_id": sid,
                   "job_number": number, "mode": mode, "manifest": manifest}
            if len(canonical_bytes(job)) > MAX_JOB_BYTES:
                raise SessionAuditError("SESSION_JOB_SIZE_CAP")
            job_key = f"{base}/jobs/job-{number:08d}.json"
            assignment = self._charge_analysis_job(request["attempt_id"], manifest_sha, sid, number)
            self._next_job = number + 1
            try:
                job_full_get = self._put_json_immutable(job_key, job)
            except Exception:
                self._mark_assignment_state(assignment, "FAILED")
                self._record_job_event(assignment, manifest, "RECONCILIATION_REQUIRED")
                raise
            assignment = dict(assignment, job_full_get=job_full_get)
            job_started = self.clock()
            job_deadline = min(self.clock() + self.timeout,
                               self._session_started_at + self._session_max_seconds)
            try:
                proof = self._proof_for_assignment(assignment, manifest, job_deadline)
            except Exception:
                self._mark_assignment_state(assignment, "FAILED")
                self._record_job_event(assignment, manifest, "RECONCILIATION_REQUIRED")
                raise
            if proof is None:
                self._mark_assignment_state(assignment, "FAILED")
                self._record_job_event(assignment, manifest, "NOT_CONSUMED_BY_SESSION")
                raise SessionAuditError("SESSION_JOB_RESULT_TIMEOUT")
            proof["session_start_full_get"] = self._session_start_full_get
            proof["session_job_full_get"] = job_full_get
            elapsed = max(0.0, self.clock() - job_started)
            fully_accepted = self._proof_fully_accepted(proof)
            self._mark_assignment_state(
                assignment, "VERIFIED_COMPLETE" if fully_accepted else "PARTIAL")
            if fully_accepted:
                self._record_job_sample(elapsed, manifest)
            self._record_job_event(assignment, manifest, "VERIFIED_COMPLETE", proof)
            return proof

    def close(self):
        """Request a clean session end; never invokes or retries Lambda."""
        with self._lock:
            if self._session_id is None:
                return None
            return self._close_and_terminalize()


def validate_worker_compatibility(receipt, *, previous, current,
                                   worker_inputs_previous, worker_inputs_current,
                                   source_paths_previous, source_paths_current,
                                   policy_sidecar_path=None, epoch_root=None):
    """Allow only a controller/archive-auditor generation bridge.

    This does not qualify new runtime behavior. It proves byte-identical worker
    inputs and rejects any change in package, layer, launcher, config, SQL, data,
    plan, or trace schema. Caller must also bind the accepted readiness IDs and
    run-generation source/build receipts in ``receipt``.
    """
    hard = ("worker_zip_sha256", "bootstrap_sha256", "helper_sha256",
            "telemetry_layer_sha256", "launcher_sha256", "config_sha256",
            "sql_sha256", "data_sha256", "plan_sha256", "trace_schema_sha256",
            "runtime_identity")
    if not isinstance(receipt, dict) or receipt.get("kind") != "ARCHIVE_AUDITOR_CONTROLLER_ONLY_COMPATIBILITY":
        raise SessionAuditError("COMPATIBILITY_RECEIPT_KIND")
    if (not _sha(receipt.get("previous_generation_sha256"))
            or (policy_sidecar_path is None and not _sha(receipt.get("current_generation_sha256")))):
        raise SessionAuditError("COMPATIBILITY_GENERATION_HASH_MISSING")
    pin_fields = ("previous_source_freeze_sha256", "previous_build_manifest_sha256")
    if any(not _sha(receipt.get(key)) for key in pin_fields):
        raise SessionAuditError("COMPATIBILITY_SOURCE_BUILD_PINS_MISSING")
    if policy_sidecar_path is None and any(not _sha(receipt.get(key)) for key in
            ("current_source_freeze_sha256", "current_build_manifest_sha256")):
        raise SessionAuditError("COMPATIBILITY_SOURCE_BUILD_PINS_MISSING")
    if policy_sidecar_path is not None and any(receipt.get(key) is not None for key in
            ("current_generation_sha256", "current_source_freeze_sha256", "current_build_manifest_sha256")):
        raise SessionAuditError("COMPATIBILITY_CURRENT_IDENTITY_MUST_BE_RUNTIME_DERIVED")
    if (previous.get("source_freeze_sha256") != receipt["previous_source_freeze_sha256"]
            or previous.get("build_manifest_sha256") != receipt["previous_build_manifest_sha256"]
            or (receipt.get("current_source_freeze_sha256") is not None
                and current.get("source_freeze_sha256") != receipt["current_source_freeze_sha256"])
            or (receipt.get("current_build_manifest_sha256") is not None
                and current.get("build_manifest_sha256") != receipt["current_build_manifest_sha256"])):
        raise SessionAuditError("COMPATIBILITY_SOURCE_BUILD_RECEIPT_MISMATCH")
    if worker_inputs_previous != worker_inputs_current:
        raise SessionAuditError("WORKER_INPUT_SET_CHANGED")
    for key in hard:
        if previous.get(key) != current.get(key) or receipt.get(key) != current.get(key):
            raise SessionAuditError("WORKER_OR_QUERY_IDENTITY_CHANGED:" + key)
    if not receipt.get("accepted_readiness_attempt_ids") or len(set(receipt["accepted_readiness_attempt_ids"])) != len(receipt["accepted_readiness_attempt_ids"]):
        raise SessionAuditError("COMPATIBILITY_READINESS_IDS_INVALID")
    if receipt.get("readiness_attempts_rerun") is not False or receipt.get("feature_generation_changed") is not False:
        raise SessionAuditError("COMPATIBILITY_RECEIPT_ASSERTS_FORBIDDEN_CHANGE")
    allowed_controller_paths = {
        "python/campaign.py", "python/controller.py", "python/remote_archive.py",
        "python/helper_capture.py", "python/archive_auditor_session.py",
        "python/platform_logs.py", "tests/test_platform_scope.py", "tests/test_platform_logs.py",
        "tests/test_archive_auditor_session.py",
        "tests/test_session_rotation.py",
        "tests/test_controller_auditor_dispatch_gate.py",
        "tests/test_controller_auditor_generation_bridge.py",
        "tests/test_controller_auditor_recovery.py",
        "tests/test_operations.py",
        "tests/test_recorder_fail_stop.py",
        "tests/test_controller_partial_audit.py",
        "tests/test_remote_archive_partial_not_run.py",
        "python/archive_auditor_binding.json"}
    delta = receipt.get("controller_only_changed_paths")
    if (not isinstance(delta, list) or not delta or len(delta) != len(set(delta))
            or not set(delta) <= allowed_controller_paths):
        raise SessionAuditError("COMPATIBILITY_CONTROLLER_DELTA_SCOPE_INVALID")
    if not isinstance(source_paths_previous, dict) or not isinstance(source_paths_current, dict):
        raise SessionAuditError("COMPATIBILITY_SOURCE_PATH_MAPS_MISSING")
    actual_delta = sorted(path for path in set(source_paths_previous) | set(source_paths_current)
                          if source_paths_previous.get(path) != source_paths_current.get(path))
    expected_delta = list(actual_delta)
    if policy_sidecar_path is not None:
        if (policy_sidecar_path != "python/archive_auditor_binding.json"
                or policy_sidecar_path in source_paths_previous
                or policy_sidecar_path in source_paths_current
                or policy_sidecar_path not in delta):
            raise SessionAuditError("COMPATIBILITY_POLICY_SIDECAR_DELTA_INVALID")
        expected_delta.append(policy_sidecar_path)
    epoch_contract = None
    effective_delta = list(delta)
    if epoch_root is not None:
        epoch_contract = validate_calibration_epoch_source_contract(epoch_root, receipt,
            source_paths_previous, source_paths_current)
        if (not set(delta) <= set(expected_delta)
                or not (set(expected_delta) - set(delta)) <= set(epoch_contract['allowed_extra_paths'])):
            raise SessionAuditError("COMPATIBILITY_EPOCH_SOURCE_DELTA_MISMATCH")
        effective_delta = sorted(expected_delta)
    elif sorted(expected_delta) != sorted(delta):
        raise SessionAuditError("COMPATIBILITY_SOURCE_PATH_DELTA_MISMATCH")
    current_generation_sha = receipt.get("current_generation_sha256")
    if current_generation_sha is None:
        current_generation_sha = sha256_bytes(canonical_bytes({
            "source_freeze_sha256": current.get("source_freeze_sha256"),
            "build_manifest_sha256": current.get("build_manifest_sha256")}))
    return {"status": "IDENTICAL_WORKER_AND_QUERY_CLOSURE", "receipt_sha256": sha256_bytes(canonical_bytes(receipt)),
            "previous_generation_sha256": receipt["previous_generation_sha256"],
            "current_generation_sha256": current_generation_sha,
            "source_freezes": {"previous": receipt["previous_source_freeze_sha256"],
                               "current": current.get("source_freeze_sha256")},
            "build_manifests": {"previous": receipt["previous_build_manifest_sha256"],
                                "current": current.get("build_manifest_sha256")},
            "controller_only_changed_paths": delta,
            "effective_controller_only_changed_paths": effective_delta,
            "calibration_epoch_source_contract": epoch_contract,
            "policy_sidecar_path": policy_sidecar_path,
            "accepted_readiness_attempt_ids": list(receipt["accepted_readiness_attempt_ids"]),
            "worker_input_set_sha256": sha256_bytes(canonical_bytes(worker_inputs_current))}



def validate_calibration_epoch_source_contract(root, receipt, previous_sources, current_sources):
    """Authenticate a separately reviewed finite source delta without altering old receipt."""
    from archive import contained
    from calibration_epoch_admission import controller_only_historical_paths, policy, review_dependency_paths, runtime_dependency_paths, prior_contract_dependency_paths, replay_dependency_paths
    root=Path(root).resolve()
    contract_name='python/calibration_epoch_auditor_contract.json'
    review_name='python/calibration_epoch_auditor_review.json'
    def load_ref(ref):
        relative=Path(ref['path'])
        if relative.is_absolute() or '..' in relative.parts or any('reserve' in p.lower() or 'confirmation' in p.lower() for p in relative.parts):
            raise SessionAuditError('EPOCH_AUDITOR_REFERENCE_SCOPE')
        raw=contained(root,ref['path']).read_bytes()
        if type(ref.get('bytes')) is not int or len(raw)!=ref['bytes'] or sha256_bytes(raw)!=ref['sha256']:
            raise SessionAuditError('EPOCH_AUDITOR_REFERENCE_CHANGED')
        return json.loads(raw)
    def frozen_json(name):
        raw=contained(root,name).read_bytes()
        if current_sources.get(name)!=sha256_bytes(raw):
            raise SessionAuditError('EPOCH_AUDITOR_METADATA_NOT_IN_CURRENT_FREEZE')
        return json.loads(raw),{'path':name,'bytes':len(raw),'sha256':sha256_bytes(raw)}
    contract,contract_ref=frozen_json(contract_name)
    pointer,pointer_ref=frozen_json(review_name)
    review=load_ref(pointer['review_ref'])
    if current_sources.get(pointer['review_ref']['path'])!=pointer['review_ref']['sha256']:
        raise SessionAuditError('EPOCH_AUDITOR_REVIEW_NOT_IN_CURRENT_FREEZE')
    if (review.get('status')!='BOUNDED_GO_FOR_CALIBRATION_EPOCH_AUDITOR_SOURCE_COMPATIBILITY_NOT_CLOUD_ADMISSION'
            or review.get('source_contract_ref')!=contract_ref):
        raise SessionAuditError('EPOCH_AUDITOR_SEPARATE_REVIEW_REQUIRED')
    if (contract.get('schema_version')!=1 or contract.get('kind')!='CALIBRATION_EPOCH_FINITE_AUDITOR_SOURCE_CONTRACT'
            or contract.get('original_receipt_canonical_sha256')!=sha256_bytes(canonical_bytes(receipt))
            or contract.get('original_declared_delta')!=receipt.get('controller_only_changed_paths')):
        raise SessionAuditError('EPOCH_AUDITOR_ORIGINAL_RECEIPT_BINDING')
    static_policy_name='python/calibration_epoch_binding.json'
    static_raw=contained(root,static_policy_name).read_bytes();static_ref=contract['static_epoch_policy_ref']
    if (static_ref!={'path':static_policy_name,'bytes':len(static_raw),'sha256':sha256_bytes(static_raw)}
            or current_sources.get(static_policy_name)!=static_ref['sha256']):
        raise SessionAuditError('EPOCH_AUDITOR_STATIC_POLICY_CHANGED')
    p=policy(root)
    historical=controller_only_historical_paths(root)
    from presend_resolution import dependency_paths,source_paths as presend_source_paths
    presend_paths=dependency_paths(root);presend_source_paths(root)
    refs={r['path']:r for r in p['historical_source_refs']}
    if historical!=set(refs)|set(review_dependency_paths(root))|set(runtime_dependency_paths(root))|set(prior_contract_dependency_paths(root))|set(replay_dependency_paths(root))|set(presend_paths) or any(current_sources.get(name)!=ref['sha256'] for name,ref in refs.items()):
        raise SessionAuditError('EPOCH_AUDITOR_HISTORICAL_SOURCE_MAP_CHANGED')
    required={'python/archive.py','python/campaign.py','python/controller.py','python/platform_logs.py',
       'python/archive_auditor_session.py','python/calibration_epoch_admission.py','python/calibration_epoch_platform.py'}
    managed=contract.get('managed_source_hashes')
    if not isinstance(managed,dict) or not required<=set(managed):
        raise SessionAuditError('EPOCH_AUDITOR_MANAGED_SOURCE_SET')
    legacy=set(receipt['controller_only_changed_paths'])-{'python/archive_auditor_binding.json'}
    extension={'python/presend_resolution.py', 'python/actions.py', 'python/record_command.py', 'python/auxiliary_roles.py', 'python/calibration_epoch_reference_map.py', 'python/calibration_epoch_runtime.py', 'python/layer_boundary.py', 'python/model_production_adapter/__init__.py', 'python/model_production_adapter/analysis/model-protocol.json', 'python/model_production_adapter/auxiliary.py', 'python/model_production_adapter/cli.py', 'python/model_production_adapter/controller_bridge.py', 'python/model_production_adapter/excluded.py', 'python/model_production_adapter/issuer-pins.json', 'python/model_production_adapter/native_issuer.py', 'python/model_production_adapter/operations_hook.py', 'python/model_production_adapter/pipeline.py', 'python/model_production_adapter/population.py', 'python/model_production_adapter/population_assembler.py', 'python/model_production_adapter/promotion.py', 'python/model_production_adapter/refit.py', 'python/model_production_adapter/runtime/adapter-pins.json', 'python/model_production_adapter/runtime/core.py', 'python/model_production_adapter/runtime/foundation.py', 'python/model_production_adapter/runtime/legacy/T_descriptor_selector.py', 'python/model_production_adapter/runtime/legacy/actions.py', 'python/model_production_adapter/runtime/legacy/application_timing.py', 'python/model_production_adapter/runtime/legacy/closure.json', 'python/model_production_adapter/runtime/legacy/frozen_parser/extract_descriptors.py', 'python/model_production_adapter/runtime/legacy/historical_transfer.py', 'python/model_production_adapter/runtime/legacy/historical_v2_inference.py', 'python/model_production_adapter/runtime/legacy/legacy_science.py', 'python/model_production_adapter/runtime/legacy/plan_diff.py', 'python/model_production_adapter/runtime/legacy/reporting.py', 'python/model_production_adapter/runtime/legacy/rust_debug.py', 'python/model_production_adapter/runtime/legacy/static_descriptor_parser.py', 'python/model_production_adapter/runtime/legacy/workloads.py', 'python/model_production_adapter/runtime/schema4.py', 'python/model_production_adapter/scientific_loader.py', 'python/output_fixture_contract.py', 'python/t_witness.py', 'python/worker_roles.py'}
    runtime_binding={'python/calibration_epoch_runtime_binding.json'} if (root/'python/calibration_epoch_runtime_binding.json').exists() else set()
    auxiliary_catalog={'evidence/qualification/output-only-deployment-v2/source-candidates/output-digest-windowed-r1/config/output-fixture-catalog.json':'a80844a2f4a4978a8c16933e04c3d31cedc23f7b85e1cbb29f52539b5dcf6c62'}
    if any(managed.get(name)!=expected for name,expected in auxiliary_catalog.items()):
        raise SessionAuditError('EPOCH_AUDITOR_AUXILIARY_CATALOG_PIN_CHANGED')
    if set(managed)!=required|legacy|extension|runtime_binding|set(auxiliary_catalog):
        raise SessionAuditError('EPOCH_AUDITOR_MANAGED_SOURCE_SET')
    if any(current_sources.get(name)!=expected or not _sha(expected) for name,expected in managed.items()):
        raise SessionAuditError('EPOCH_AUDITOR_MANAGED_SOURCE_BYTES_CHANGED')
    # A different running validator cannot claim this reviewed source map.
    if managed['python/archive_auditor_session.py']!=sha256_bytes(Path(__file__).read_bytes()):
        raise SessionAuditError('EPOCH_AUDITOR_VALIDATOR_BYTES_CHANGED')
    prior=contract.get('preserved_original_contract_refs')
    if not isinstance(prior,list) or len(prior)!=2:
        raise SessionAuditError('EPOCH_AUDITOR_ORIGINAL_CONTRACT_HISTORY_MISSING')
    for ref in prior:
        load_ref(ref)
        if current_sources.get(ref['path'])!=ref['sha256']:
            raise SessionAuditError('EPOCH_AUDITOR_ORIGINAL_CONTRACT_HISTORY_NOT_FROZEN')
    extras=set(managed)|historical|{static_policy_name,contract_name,review_name}
    return {'status':'SEPARATELY_REVIEWED_FINITE_CALIBRATION_EPOCH_SOURCE_DELTA',
       'contract_ref':contract_ref,'review_pointer_ref':pointer_ref,'review_ref':pointer['review_ref'],
       'original_receipt_canonical_sha256':sha256_bytes(canonical_bytes(receipt)),
       'original_receipt_declared_paths':list(receipt['controller_only_changed_paths']),
       'allowed_extra_paths':sorted(extras),'historical_source_refs':len(refs),
       'legacy_receipt_unchanged':True,'cloud_admission':False}
