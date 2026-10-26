"""Prototype in-region trace auditor; S3 remains the raw-byte authority.

The Lambda adapter reads immutable deployment settings from environment. The core
is dependency-injected for offline tests and uses only stdlib plus the pinned
trace_reader module; production supplies an S3 client from the Lambda runtime.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import tempfile
import time
import uuid

import trace_reader

READ_CHUNK_BYTES = 1024 * 1024
MAX_REQUEST_BYTES = 4 * 1024 * 1024
ABSOLUTE_MAX_TRACE_BYTES = 16 * 1024**3
# One 16 GiB worker trace may be accompanied by a separate retained copy of
# every chunk plus small observation/helper metadata. Those bytes are all
# verified and charged, but only one source chunk is staged on local disk.
ABSOLUTE_MAX_TOTAL_BYTES = 32 * 1024**3 + 21 * 1024**2
ABSOLUTE_MAX_CHUNKS = 2048
ABSOLUTE_MAX_OBJECTS = 2 * ABSOLUTE_MAX_CHUNKS + 3
ABSOLUTE_MAX_INDEX_BYTES = 4 * 1024**2
ABSOLUTE_MAX_HELPER_RETENTION_BYTES = 16 * 1024**2
ABSOLUTE_MAX_HELPER_ROW_BYTES = 16 * 1024
ABSOLUTE_MAX_CHUNK_BYTES = 8 * 1024**2
# Keep the controller-side event guard aligned with the unchanged production
# reader's accepted attempted_events bound; a lower cap would silently exclude
# otherwise permitted worker traces. The reader's maximum sequence bitset is
# 31,250,000 bytes (about 29.8 MiB).
ABSOLUTE_MAX_EVENTS = 250_000_000
SHA_RE = re.compile(r"^[0-9a-f]{64}$")
CELL_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,127}$")
CHUNK_RE = re.compile(r"^chunk-[0-9]{8}\.gtrace$")
NON_RESERVE_BLOCKS = frozenset({
    "readiness", "stress", "calibration", "overhead", "auxiliary",
    "discovery", "confirmation", "faults",
})


class AuditRejected(ValueError):
    """Fail-closed validation or remote-integrity error."""


def _canonical(value: object) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
                      allow_nan=False).encode("utf-8")


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def source_bundle_sha256() -> str:
    """Hash the exact prototype handler and pinned trace reader source bytes."""
    rows = []
    for name in ("handler.py", "trace_reader.py"):
        data = (Path(__file__).resolve().parent / name).read_bytes()
        rows.append(name.encode("ascii") + b"\0" + len(data).to_bytes(8, "big") + data)
    return _sha256(b"IN_REGION_ARCHIVE_AUDITOR_SOURCE_V1\0" + b"".join(rows))


def _valid_sha(value: object) -> bool:
    return isinstance(value, str) and SHA_RE.fullmatch(value) is not None


def _valid_locator(ref: object, *, expected_key: str, bucket: str, expected_size_cap: int,
                   allow_unpinned: bool = False) -> dict:
    if not isinstance(ref, dict):
        raise AuditRejected("REMOTE_REFERENCE_SHAPE")
    if (ref.get("bucket") != bucket or ref.get("key") != expected_key
            or not _valid_sha(ref.get("sha256"))):
        raise AuditRejected("REMOTE_REFERENCE_SCOPE_OR_SHA")
    size = ref.get("bytes")
    if type(size) is not int or size <= 0 or size > expected_size_cap:
        raise AuditRejected("REMOTE_REFERENCE_SIZE_CAP")
    etag = ref.get("etag")
    if not allow_unpinned and (not isinstance(etag, str) or not etag or len(etag) > 1024):
        raise AuditRejected("REMOTE_REFERENCE_ETAG_REQUIRED")
    if etag is not None and (not isinstance(etag, str) or not etag or len(etag) > 1024):
        raise AuditRejected("REMOTE_REFERENCE_ETAG_INVALID")
    version_state = ref.get("version_state")
    version_id = ref.get("version_id")
    if allow_unpinned and version_state is None:
        if ("version_id" in ref and ref["version_id"] is not None
                and (not isinstance(ref["version_id"], str) or not ref["version_id"])):
            raise AuditRejected("REMOTE_REFERENCE_VERSION_ID")
        return ref
    if version_state not in ("VERSIONED", "NULL_VERSION", "UNVERSIONED"):
        raise AuditRejected("REMOTE_REFERENCE_VERSION_STATE")
    if version_state == "VERSIONED" and (not isinstance(version_id, str) or version_id in ("", "null")):
        raise AuditRejected("REMOTE_REFERENCE_VERSION_ID")
    if version_state == "NULL_VERSION" and version_id != "null":
        raise AuditRejected("REMOTE_REFERENCE_VERSION_ID")
    if version_state == "UNVERSIONED" and version_id is not None:
        raise AuditRejected("REMOTE_REFERENCE_VERSION_ID")
    return ref


def _deployment_limits(deployment: dict) -> tuple[str, str, int, int, int, int, int, int, str, str, str]:
    if not isinstance(deployment, dict):
        raise AuditRejected("DEPLOYMENT_CONFIG_SHAPE")
    bucket, root = deployment.get("bucket"), deployment.get("artifact_prefix")
    if not isinstance(bucket, str) or not bucket or not isinstance(root, str) or not root:
        raise AuditRejected("DEPLOYMENT_CONFIG_LOCATOR")
    if (root.startswith("/") or root.endswith("/")
            or any(part in ("", ".", "..") for part in root.split("/"))):
        raise AuditRejected("DEPLOYMENT_CONFIG_PREFIX")
    try:
        max_total = deployment["max_total_bytes"]
        max_chunks = deployment["max_chunks"]
        max_index = deployment["max_index_bytes"]
        max_chunk = deployment["max_chunk_bytes"]
        min_free = deployment["min_free_bytes"]
        max_objects = deployment["max_objects"]
        max_events = deployment["max_events"]
        reader_sha = deployment["trace_reader_sha256"]
        source_sha = deployment["auditor_source_sha256"]
        code_sha = deployment["auditor_code_sha256"]
    except KeyError as error:
        raise AuditRejected("DEPLOYMENT_CONFIG_MISSING:" + str(error)) from error
    caps = (max_total, max_chunks, max_index, max_chunk, min_free, max_objects, max_events)
    if any(type(value) is not int or value <= 0 for value in caps):
        raise AuditRejected("DEPLOYMENT_CONFIG_LIMITS")
    if (max_total > ABSOLUTE_MAX_TOTAL_BYTES or max_chunks > ABSOLUTE_MAX_CHUNKS
            or max_index > ABSOLUTE_MAX_INDEX_BYTES or max_chunk > ABSOLUTE_MAX_CHUNK_BYTES
            or min_free > 2 * 1024**3 or min_free < 2 * 1024**3
            or max_objects > ABSOLUTE_MAX_OBJECTS or max_objects < 1
            or max_events > ABSOLUTE_MAX_EVENTS):
        raise AuditRejected("DEPLOYMENT_CONFIG_CAP_EXCEEDS_HARD_LIMIT")
    if not _valid_sha(reader_sha) or not _valid_sha(source_sha) or not _valid_sha(code_sha):
        raise AuditRejected("DEPLOYMENT_CONFIG_SHA")
    actual_reader_sha = hashlib.sha256(Path(trace_reader.__file__).read_bytes()).hexdigest()
    if actual_reader_sha != reader_sha:
        raise AuditRejected("TRACE_READER_SOURCE_PIN_MISMATCH")
    if source_bundle_sha256() != source_sha:
        raise AuditRejected("AUDITOR_SOURCE_PIN_MISMATCH")
    return bucket, root, max_total, max_chunks, max_index, max_chunk, min_free, max_objects, max_events, reader_sha, source_sha, code_sha


def _attempt_prefix(manifest: dict, deployment: dict, bucket: str, root: str,
                    *, allow_reserve: bool = False) -> str:
    if manifest.get("schema_version") not in (1, 2):
        raise AuditRejected("MANIFEST_SCHEMA")
    campaign = deployment.get("campaign_id")
    if not isinstance(campaign, str) or manifest.get("campaign_id") != campaign:
        raise AuditRejected("MANIFEST_CAMPAIGN_IDENTITY")
    block = manifest.get("block")
    if block not in NON_RESERVE_BLOCKS and not (allow_reserve and block == "reserve"):
        raise AuditRejected("BLOCK_NOT_ALLOWED_FOR_AUDIT")
    cell, attempt = manifest.get("cell_id"), manifest.get("attempt_id")
    if not isinstance(cell, str) or not CELL_RE.fullmatch(cell):
        raise AuditRejected("CELL_ID_INVALID")
    try:
        if str(uuid.UUID(attempt)) != attempt:
            raise ValueError("noncanonical uuid")
    except (ValueError, TypeError, AttributeError) as error:
        raise AuditRejected("ATTEMPT_ID_INVALID") from error
    expected = f"{root}/{block}/{cell}/{attempt}"
    if manifest.get("artifact_prefix") != expected or manifest.get("bucket") != bucket:
        raise AuditRejected("ATTEMPT_PREFIX_MISMATCH")
    if not allow_reserve and ("sealed-reserve" in expected.split("/") or "reserve" in expected.split("/")):
        raise AuditRejected("RESERVE_AUDIT_FORBIDDEN")
    return expected


def _parse_worker_ack(value: object) -> dict:
    """Parse the worker's native JSON-string ACK record without rewriting it."""
    if not isinstance(value, str) or len(value) > 16_384:
        raise AuditRejected("WORKER_ACK_SHAPE")
    try:
        ack = json.loads(value)
    except (ValueError, UnicodeDecodeError) as error:
        raise AuditRejected("WORKER_ACK_JSON_INVALID") from error
    if not isinstance(ack, dict):
        raise AuditRejected("WORKER_ACK_SHAPE")
    return ack


def _parse_reference_value(value: object, *, code: str) -> dict:
    if isinstance(value, str):
        if len(value) > 16_384:
            raise AuditRejected(code)
        try:
            value = json.loads(value)
        except (ValueError, UnicodeDecodeError) as error:
            raise AuditRejected(code) from error
    if not isinstance(value, dict):
        raise AuditRejected(code)
    return value


def _same_expected_object(left: dict, right: dict) -> bool:
    # helper_capture.validate_receipt accepts worker receipt artifact references
    # that omit bucket (defaulting it to the request's bound artifact bucket).
    # The remote audit has already validated the same expected reference against
    # that configured bucket, so mirror that narrow default here while still
    # rejecting an explicitly supplied, different bucket.
    expected_bucket = right.get("bucket")
    return (isinstance(expected_bucket, str) and bool(expected_bucket)
            and left.get("bucket", expected_bucket) == expected_bucket
            and all(left.get(name) == right.get(name)
                    for name in ("key", "bytes", "sha256")))


def _safe_audit_error(error: BaseException) -> str:
    value = str(error).split(":", 1)[0]
    return value if re.fullmatch(r"[A-Z][A-Z0-9_]{0,95}", value) else "AUDIT_REJECTED"


def _partial_audit_result(manifest: dict, prefix: str, bucket: str,
                           code_sha: str, source_sha: str, reader_sha: str,
                           started: int, verified_objects: list,
                           expected_count: int, expected_bytes: int,
                           error: BaseException,
                           supplemental_proofs: list | None = None) -> dict:
    supplemental_proofs = supplemental_proofs or []
    return {
        "schema_version": 2, "kind": "IN_REGION_FULL_TRACE_AUDIT",
        "status": "PARTIAL", "byte_verification_complete": False,
        "trace_integrity_status": "NOT_RUN", "error_code": _safe_audit_error(error),
        "manifest_sha256": _sha256(_canonical(manifest)),
        "attempt": {key: manifest[key] for key in ("campaign_id", "block", "cell_id", "attempt_id")},
        "original_query_request_id": manifest.get("expected_request_id"),
        "artifact_prefix": prefix,
        "auditor_code_sha256": code_sha, "auditor_source_sha256": source_sha,
        "trace_reader_sha256": reader_sha,
        "objects": verified_objects, "verified_prefix_objects": verified_objects,
        "supplemental_objects": supplemental_proofs,
        "object_count": len(verified_objects),
        "verified_object_count": len(verified_objects),
        "expected_object_count": expected_count,
        "total_bytes_full_get_verified": sum(row["bytes"] for row in verified_objects),
        "expected_total_bytes": expected_bytes,
        "raw_s3_objects_unchanged": True,
        "scope": "Only listed prefix objects passed full GET identity checks; remaining expected bytes are unverified. No query executed; no source object written or deleted.",
    }


def _validate_helper_retention(manifest: dict, index: dict, safe_chunks: list,
                               prefix: str, bucket: str, max_chunk: int) -> tuple[list, dict]:
    """Validate helper receipt/journal, returning only separately retained raw refs."""
    section = manifest.get("helper_retention")
    supplemental = manifest.get("supplemental_objects", [])
    if section is None:
        if supplemental:
            raise AuditRejected("HELPER_RETENTION_BINDING_REQUIRED")
        return [], {"complete": True, "retained_upload_count": 0,
                    "original_acknowledged_count": 0}
    if not isinstance(section, dict) or not isinstance(supplemental, list):
        raise AuditRejected("HELPER_RETENTION_MANIFEST_SHAPE")
    receipt_ref = _valid_locator(
        section.get("receipt"), expected_key=prefix + "/trace/helper-capture-receipt.json",
        bucket=bucket, expected_size_cap=512 * 1024, allow_unpinned=True)
    journal_ref = _valid_locator(
        section.get("journal"), expected_key=prefix + "/trace/retained-chunks.jsonl",
        bucket=bucket, expected_size_cap=ABSOLUTE_MAX_HELPER_RETENTION_BYTES,
        allow_unpinned=True)
    count = section.get("retained_chunk_count")
    if type(count) is not int or not (0 <= count <= ABSOLUTE_MAX_CHUNKS):
        raise AuditRejected("HELPER_RETENTION_COUNT")
    if len(supplemental) > len(safe_chunks):
        raise AuditRejected("HELPER_SUPPLEMENTAL_COUNT_CAP")
    retained_refs = []
    for raw in supplemental:
        if not isinstance(raw, dict) or type(raw.get("ordinal")) is not int:
            raise AuditRejected("HELPER_SUPPLEMENTAL_SHAPE")
        ordinal = raw["ordinal"]
        if ordinal < 0 or ordinal >= len(safe_chunks):
            raise AuditRejected("HELPER_SUPPLEMENTAL_ORDINAL")
        chunk = safe_chunks[ordinal]
        if raw.get("filename") != chunk.get("filename"):
            raise AuditRejected("HELPER_SUPPLEMENTAL_FILENAME")
        expected_key = (prefix + "/trace/retained-chunks/"
                        + f"{ordinal:08d}-{chunk['sha256']}.gtrace")
        ref = _valid_locator(raw, expected_key=expected_key, bucket=bucket,
                             expected_size_cap=max_chunk, allow_unpinned=True)
        if ref["bytes"] != chunk["bytes"] or ref["sha256"] != chunk["sha256"]:
            raise AuditRejected("HELPER_SUPPLEMENTAL_INDEX_IDENTITY")
        ref = {**ref, "ordinal": ordinal, "filename": chunk["filename"]}
        retained_refs.append(ref)
    if len({row["ordinal"] for row in retained_refs}) != len(retained_refs):
        raise AuditRejected("HELPER_SUPPLEMENTAL_DUPLICATE")
    return [receipt_ref, journal_ref, *retained_refs], {
        "expected_retained_chunk_count": count,
        "retained_refs": retained_refs,
    }


def _check_helper_retention(receipt_bytes: bytes, journal_bytes: bytes,
                            helper_refs: list, helper_plan: dict,
                            observation: dict, index: dict, chunks: list,
                            prefix: str, bucket: str) -> dict:
    try:
        receipt = json.loads(receipt_bytes)
    except (ValueError, UnicodeDecodeError) as error:
        raise AuditRejected("HELPER_RECEIPT_JSON_INVALID") from error
    if not isinstance(receipt, dict):
        raise AuditRejected("HELPER_RECEIPT_SHAPE")
    if (receipt.get("attempt_id") != observation.get("attempt_id")
            or receipt.get("aws_request_id") != observation.get("request_id")
            or receipt.get("artifact_prefix") != prefix
            or receipt.get("status") != "COMPLETE"
            or receipt.get("retained_chunks_complete") is not True
            or receipt.get("retained_chunk_count") != helper_plan["expected_retained_chunk_count"]):
        raise AuditRejected("HELPER_RECEIPT_BINDING_MISMATCH")
    receipt_retention_ref = _parse_reference_value(receipt.get("retained_chunks"),
                                                    code="HELPER_RECEIPT_JOURNAL_REFERENCE")
    artifact_rows = receipt.get("artifacts")
    if not isinstance(artifact_rows, list):
        raise AuditRejected("HELPER_RECEIPT_ARTIFACTS_SHAPE")
    receipt_entry_matches = [row for row in artifact_rows
                             if isinstance(row, dict)
                             and row.get("key") == helper_refs[1]["key"]]
    if (not _same_expected_object(receipt_retention_ref, helper_refs[1])
            or len(receipt_entry_matches) != 1
            or not _same_expected_object(receipt_entry_matches[0], helper_refs[1])):
        raise AuditRejected("HELPER_RECEIPT_JOURNAL_IDENTITY_MISMATCH")

    rows = []
    total = 0
    for line in journal_bytes.splitlines():
        total += len(line) + 1
        if len(line) > ABSOLUTE_MAX_HELPER_ROW_BYTES or total > ABSOLUTE_MAX_HELPER_RETENTION_BYTES:
            raise AuditRejected("HELPER_JOURNAL_SIZE_CAP")
        try:
            row = json.loads(line)
        except (ValueError, UnicodeDecodeError) as error:
            raise AuditRejected("HELPER_JOURNAL_JSON_INVALID") from error
        if not isinstance(row, dict) or len(rows) >= ABSOLUTE_MAX_CHUNKS:
            raise AuditRejected("HELPER_JOURNAL_ROW_SHAPE")
        rows.append(row)
    if len(rows) != helper_plan["expected_retained_chunk_count"] or len(rows) != len(chunks):
        raise AuditRejected("HELPER_JOURNAL_COUNT_MISMATCH")
    index_chunks = {row["ordinal"]: row for row in index["chunks"]}
    if len(index_chunks) != len(chunks):
        raise AuditRejected("HELPER_TRACE_CHUNK_ORDINALS")
    acks = {}
    for raw in index.get("sink_acknowledgements", []):
        ack = _parse_worker_ack(raw)
        if ack.get("key") in acks:
            raise AuditRejected("HELPER_DUPLICATE_WORKER_ACK")
        acks[ack.get("key")] = ack
    uploads = index.get("sink_uploads", [])
    if not isinstance(uploads, list) or len(uploads) > ABSOLUTE_MAX_CHUNKS:
        raise AuditRejected("HELPER_UPLOADS_SHAPE")
    uploads_by_ordinal = {}
    for upload in uploads:
        if not isinstance(upload, dict) or type(upload.get("ordinal")) is not int:
            raise AuditRejected("HELPER_UPLOAD_IDENTITY")
        uploads_by_ordinal[upload["ordinal"]] = uploads_by_ordinal.get(upload["ordinal"], 0) + 1
    successful_uploads = {row["ordinal"] for row in uploads
                          if isinstance(row, dict)
                          and row.get("outcome") == "ACKNOWLEDGED_AND_DELETED"
                          and row.get("error") is None}
    seen = set()
    retained_seen = {}
    original_count = 0
    for row in rows:
        ordinal = row.get("ordinal")
        if type(ordinal) is not int or ordinal not in index_chunks or ordinal in seen:
            raise AuditRejected("HELPER_JOURNAL_ORDINAL")
        seen.add(ordinal)
        worker_chunk = index_chunks[ordinal]
        if (row.get("original_filename") != worker_chunk.get("filename")
                or row.get("expected_bytes") != worker_chunk.get("bytes")
                or row.get("expected_sha256") != worker_chunk.get("sha256")
                or row.get("matches_index") is not True):
            raise AuditRejected("HELPER_JOURNAL_INDEX_IDENTITY")
        outcome = row.get("outcome")
        if outcome == "RETAINED_UPLOAD":
            expected_key = (prefix + "/trace/retained-chunks/"
                            + f"{ordinal:08d}-{worker_chunk['sha256']}.gtrace")
        elif outcome == "ORIGINAL_ACKNOWLEDGED":
            expected_key = prefix + "/trace/" + worker_chunk["filename"]
            original_count += 1
            ack = acks.get(expected_key)
            if (ack is None or ordinal not in successful_uploads
                    or uploads_by_ordinal.get(ordinal) != 1):
                raise AuditRejected("HELPER_ORIGINAL_ACK_NOT_DURABLE")
        else:
            raise AuditRejected("HELPER_RETENTION_OUTCOME_INVALID")
        reference = _parse_reference_value(row.get("artifact_reference"),
                                           code="HELPER_JOURNAL_REFERENCE")
        if (row.get("key") != expected_key or row.get("bucket") != bucket
                or reference.get("key", reference.get("s3_key")) != expected_key
                or reference.get("bucket", bucket) != bucket
                or row.get("bytes") != worker_chunk["bytes"]
                or row.get("sha256") != worker_chunk["sha256"]
                or reference.get("bytes") != worker_chunk["bytes"]
                or reference.get("sha256") != worker_chunk["sha256"]):
            raise AuditRejected("HELPER_JOURNAL_REFERENCE_IDENTITY")
        if outcome == "ORIGINAL_ACKNOWLEDGED" and reference != ack:
            raise AuditRejected("HELPER_ORIGINAL_ACK_REFERENCE_MISMATCH")
        if outcome == "RETAINED_UPLOAD":
            retained_seen[expected_key] = reference
    if seen != set(index_chunks):
        raise AuditRejected("HELPER_JOURNAL_COVERAGE")
    supplied = {row["key"]: row for row in helper_plan["retained_refs"]}
    if set(supplied) != set(retained_seen):
        raise AuditRejected("HELPER_SUPPLEMENTAL_JOURNAL_COVERAGE")
    for key, ref in supplied.items():
        if not _same_expected_object(ref, retained_seen[key]):
            raise AuditRejected("HELPER_SUPPLEMENTAL_REFERENCE_MISMATCH")
    return {"complete": True, "retained_chunk_count": len(rows),
            "retained_upload_count": len(retained_seen),
            "original_acknowledged_count": original_count}


def _validate_observation_binding(manifest: dict, observation: object, context=None) -> dict:
    """Bind the inline worker index to the full-hash-verified observation bytes."""
    if not isinstance(observation, dict):
        raise AuditRejected("WORKER_OBSERVATION_SHAPE")
    for key in ("campaign_id", "block", "cell_id", "attempt_id"):
        if observation.get(key) != manifest.get(key):
            raise AuditRejected("WORKER_OBSERVATION_IDENTITY_MISMATCH:" + key)
    if (observation.get("request_id") != manifest.get("expected_request_id")
            or observation.get("process_uuid") != manifest.get("expected_process_uuid")):
        raise AuditRejected("WORKER_OBSERVATION_REQUEST_OR_PROCESS_MISMATCH")
    if type(observation.get("schema_version")) is not int or observation["schema_version"] != manifest.get("worker_schema_version"):
        raise AuditRejected("WORKER_OBSERVATION_SCHEMA_MISMATCH")
    expected_ids = manifest.get("expected_source_identities")
    if (not isinstance(expected_ids, dict) or not expected_ids
            or observation.get("identities") != expected_ids
            or observation.get("original_identities") != expected_ids):
        raise AuditRejected("WORKER_OBSERVATION_SOURCE_IDENTITIES_MISMATCH")
    index = observation.get("trace_index")
    if not isinstance(index, dict):
        raise AuditRejected("WORKER_INLINE_TRACE_INDEX_MISSING")
    if (type(index.get("schema_version")) is not int
            or index.get("schema_version") != manifest.get("trace_schema_version")
            or index.get("invocation_id") != manifest.get("attempt_id")):
        raise AuditRejected("WORKER_INLINE_TRACE_INDEX_IDENTITY_MISMATCH")
    if (index.get("enabled") is not True or type(index.get("complete")) is not bool):
        raise AuditRejected("WORKER_INLINE_TRACE_INDEX_INCOMPLETE")
    return index


def _audit_observation_manifest(manifest: dict, s3, deployment: dict, context,
                                workdir: Path, prefix: str, bucket: str,
                                max_total: int, max_chunks: int, max_index: int,
                                max_chunk: int, min_free: int, max_objects: int,
                                max_events: int, reader_sha: str, source_sha: str,
                                code_sha: str, safety_ms: int, started: int,
                                sealed_integrity_only: bool) -> dict:
    """Audit actual worker shape: observation.json embeds trace_index inline."""
    observation_ref = _valid_locator(
        manifest.get("observation"), expected_key=prefix + "/observation.json",
        bucket=bucket, expected_size_cap=max_index, allow_unpinned=True)
    chunks = manifest.get("chunks")
    if not isinstance(chunks, list) or len(chunks) > max_chunks:
        raise AuditRejected("MANIFEST_CHUNK_COUNT_CAP")
    safe_chunks = []
    for row in chunks:
        if not isinstance(row, dict):
            raise AuditRejected("CHUNK_REFERENCE_SHAPE")
        filename = row.get("filename")
        if not isinstance(filename, str) or not CHUNK_RE.fullmatch(filename):
            raise AuditRejected("CHUNK_FILENAME_INVALID")
        ref = _valid_locator(row, expected_key=prefix + "/trace/" + filename,
                             bucket=bucket, expected_size_cap=max_chunk,
                             allow_unpinned=True)
        safe_chunks.append({**ref, "filename": filename})
    helper_refs, helper_plan = _validate_helper_retention(
        manifest, {}, safe_chunks, prefix, bucket, max_chunk)
    trace_bytes = sum(row["bytes"] for row in safe_chunks)
    if trace_bytes > ABSOLUTE_MAX_TRACE_BYTES:
        raise AuditRejected("AUDIT_TRACE_BYTES_CAP")
    declared_total = (observation_ref["bytes"] + trace_bytes
                      + sum(row["bytes"] for row in helper_refs))
    if declared_total > max_total:
        raise AuditRejected("AUDIT_TOTAL_BYTES_CAP")
    if len(safe_chunks) + 1 + len(helper_refs) > max_objects:
        raise AuditRejected("MANIFEST_OBJECT_COUNT_CAP")
    largest_object = max([observation_ref["bytes"],
                          *(row["bytes"] for row in safe_chunks),
                          *(row["bytes"] for row in helper_refs)])
    free = shutil.disk_usage(workdir).free
    if free < largest_object + min_free:
        raise AuditRejected("AUDIT_TEMP_STORAGE_GUARD")
    _remaining(context, safety_ms)
    observation_path = workdir / "observation.json"
    try:
        observation_receipt = _download_verified(
            s3, observation_ref, observation_path, max_bytes=max_index,
            context=context, safety_ms=safety_ms)
    except AuditRejected as error:
        return _partial_audit_result(manifest, prefix, bucket, code_sha,
                                     source_sha, reader_sha, started, [],
                                     len(safe_chunks) + 1 + len(helper_refs),
                                     declared_total, error)
    sources = [observation_receipt]
    observation_bytes = observation_path.read_bytes()
    try:
        observation = json.loads(observation_bytes)
    except (ValueError, UnicodeDecodeError):
        return _partial_audit_result(manifest, prefix, bucket, code_sha,
                                     source_sha, reader_sha, started, sources,
                                     len(safe_chunks) + 1 + len(helper_refs),
                                     declared_total, AuditRejected("WORKER_OBSERVATION_JSON_INVALID"))
    try:
        index = _validate_observation_binding(manifest, observation, context)
        if manifest.get("helper_retention") is not None:
            helper_refs, helper_plan = _validate_helper_retention(
                manifest, index, safe_chunks, prefix, bucket, max_chunk)
        # ACKs have no ETag. Bind each native ACK identity to its exact artifact-index
        # source reference supplied in the manifest; the ref is then HEAD/GET checked.
        acks = index.get("sink_acknowledgements")
        if not isinstance(acks, list) or len(acks) != len(safe_chunks):
            raise AuditRejected("WORKER_ACK_COVERAGE_MISMATCH")
        by_key = {row["key"]: row for row in safe_chunks}
        if len(by_key) != len(safe_chunks):
            raise AuditRejected("CHUNK_KEY_DUPLICATE")
        seen = set()
        for raw_ack in acks:
            ack = _parse_worker_ack(raw_ack)
            key = ack.get("key")
            ref = by_key.get(key)
            if ref is None or key in seen:
                raise AuditRejected("WORKER_ACK_KEY_SCOPE_OR_DUPLICATE")
            seen.add(key)
            if (ack.get("bucket") != bucket or ack.get("bytes") != ref["bytes"]
                    or ack.get("sha256") != ref["sha256"]
                    or ack.get("version_id") != ref.get("version_id")):
                raise AuditRejected("WORKER_ACK_REMOTE_IDENTITY_MISMATCH")
        if seen != set(by_key):
            raise AuditRejected("WORKER_ACK_COVERAGE_MISMATCH")
        verified_chunks = _validate_index(index, safe_chunks, prefix, bucket,
                                          allow_unpinned=True, allow_incomplete=True)
        for count_name in ("attempted_events", "written_events"):
            count_value = index.get(count_name)
            if count_name in index and (type(count_value) is not int
                                        or count_value < 0 or count_value > max_events):
                raise AuditRejected("AUDIT_EVENT_COUNT_CAP")
    except AuditRejected as error:
        return _partial_audit_result(manifest, prefix, bucket, code_sha,
                                     source_sha, reader_sha, started, sources,
                                     len(safe_chunks) + 1 + len(helper_refs),
                                     declared_total, error)
    trace_dir = workdir / "trace"
    trace_dir.mkdir()
    # trace_reader accepts a standalone index path. Materialize canonical JSON
    # from the parsed inline value, while retaining the exact observation GET SHA
    # as the byte identity proof for the native embedded worker index.
    embedded_index_bytes = _canonical(index)
    (trace_dir / "trace-index.json").write_bytes(embedded_index_bytes)
    supplemental_proofs = []
    helper_summary = {"complete": True, "retained_upload_count": 0,
                      "original_acknowledged_count": 0}
    if helper_refs:
        receipt_ref, journal_ref, retained_refs = helper_refs[0], helper_refs[1], helper_refs[2:]
        receipt_path = workdir / "helper-capture-receipt.json"
        journal_path = workdir / "retained-chunks.jsonl"
        for ref, target in ((receipt_ref, receipt_path), (journal_ref, journal_path)):
            try:
                proof = _download_verified(s3, ref, target,
                                           max_bytes=(512 * 1024 if ref is receipt_ref
                                                      else ABSOLUTE_MAX_HELPER_RETENTION_BYTES),
                                           context=context, safety_ms=safety_ms)
            except AuditRejected as error:
                return _partial_audit_result(manifest, prefix, bucket, code_sha,
                                             source_sha, reader_sha, started,
                                             sources, len(safe_chunks) + 1 + len(helper_refs),
                                             declared_total, error)
            sources.append(proof)
        try:
            helper_summary = _check_helper_retention(
                receipt_path.read_bytes(), journal_path.read_bytes(), helper_refs,
                helper_plan, observation, index, safe_chunks, prefix, bucket)
        except AuditRejected as error:
            return _partial_audit_result(manifest, prefix, bucket, code_sha,
                                         source_sha, reader_sha, started, sources,
                                         len(safe_chunks) + 1 + len(helper_refs),
                                         declared_total, error)
        retained_dir = workdir / "retained"
        retained_dir.mkdir()
        for ref in retained_refs:
            target = retained_dir / f"{ref['ordinal']:08d}-{ref['sha256']}.gtrace"
            try:
                proof = _download_verified(s3, ref, target, max_bytes=max_chunk,
                                           context=context, safety_ms=safety_ms)
            except AuditRejected as error:
                return _partial_audit_result(manifest, prefix, bucket, code_sha,
                                             source_sha, reader_sha, started,
                                             sources, len(safe_chunks) + 1 + len(helper_refs),
                                             declared_total, error, supplemental_proofs)
            finally:
                target.unlink(missing_ok=True)
            sources.append(proof)
            supplemental_proofs.append(proof)

    # The worker allows 16 GiB of raw trace objects while Lambda /tmp is 10
    # GiB. Keep the exact pinned trace_reader.inspect and IdentityAudit engine,
    # but adapt its module-level event iterator to stage one full-GET-verified
    # chunk at a time. The iterator's existing chunk SHA/count checks remain in
    # force. The downloaded chunk is removed before the next one is fetched.
    original_events = trace_reader.events
    verified_chunk_names = set()
    streamed_parse_errors = []
    event_counter = 0

    def streamed_events(directory, full_index):
        nonlocal event_counter
        for chunk in full_index["chunks"]:
            ref = next((row for row in verified_chunks if row["filename"] == chunk["filename"]), None)
            if ref is None:
                raise AuditRejected("TRACE_CHUNK_REFERENCE_MISSING")
            target = Path(directory) / ref["filename"]
            try:
                _remaining(context, safety_ms)
                proof = _download_verified(s3, ref, target, max_bytes=max_chunk,
                                           context=context, safety_ms=safety_ms)
            except AuditRejected:
                raise
            sources.append(proof)
            verified_chunk_names.add(ref["filename"])
            one_chunk_index = dict(full_index, chunks=[chunk])
            try:
                for event in original_events(directory, one_chunk_index):
                    yield event
                    event_counter += 1
                    if event_counter % 4096 == 0 and shutil.disk_usage(workdir).free < min_free:
                        raise AuditRejected("AUDIT_TEMP_STORAGE_GUARD")
            except AuditRejected:
                raise
            except Exception:
                # Keep byte verification independent: the remote bytes already
                # passed full SHA/size checks, so finish the remaining GETs and
                # report trace integrity incomplete rather than losing proofs.
                streamed_parse_errors.append("TRACE_CHUNK_STREAM_INVALID")
            finally:
                target.unlink(missing_ok=True)

    audit = None
    prior_tempdir = tempfile.tempdir
    tempfile.tempdir = str(workdir)
    trace_reader.events = streamed_events
    try:
        _remaining(context, safety_ms)
        audit = trace_reader.inspect(trace_dir, integrity_only=sealed_integrity_only)
    except AuditRejected as error:
        return _partial_audit_result(manifest, prefix, bucket, code_sha,
                                     source_sha, reader_sha, started, sources,
                                     len(safe_chunks) + 1 + len(helper_refs),
                                     declared_total, error, supplemental_proofs)
    except BaseException:
        audit = None
    finally:
        trace_reader.events = original_events
        tempfile.tempdir = prior_tempdir

    # If the trace consumer itself stopped early on malformed semantic input,
    # still verify remaining source objects. The byte proof may be complete
    # even when the semantic trace result is not.
    for ref in verified_chunks:
        if ref["filename"] in verified_chunk_names:
            continue
        target = trace_dir / ref["filename"]
        try:
            _remaining(context, safety_ms)
            sources.append(_download_verified(s3, ref, target, max_bytes=max_chunk,
                                              context=context, safety_ms=safety_ms))
            verified_chunk_names.add(ref["filename"])
        except AuditRejected as error:
            return _partial_audit_result(manifest, prefix, bucket, code_sha,
                                         source_sha, reader_sha, started,
                                         sources, len(safe_chunks) + 1 + len(helper_refs),
                                         declared_total, error, supplemental_proofs)
        finally:
            target.unlink(missing_ok=True)
    if streamed_parse_errors and isinstance(audit, dict):
        audit = dict(audit)
        audit["complete"] = False
        audit["errors"] = sorted(set(audit.get("errors", []) + streamed_parse_errors))
    if not isinstance(audit, dict):
        integrity_status = "ERROR"
        audit = None
    else:
        integrity_status = "COMPLETE" if audit.get("complete") is True else "INCOMPLETE"
    byte_status = "VERIFIED" if integrity_status == "COMPLETE" else "VERIFIED_BYTES_TRACE_INCOMPLETE"
    completed = time.time_ns()
    return {
        "schema_version": 2, "kind": "IN_REGION_FULL_TRACE_AUDIT",
        "status": byte_status,
        "byte_verification_complete": True,
        "trace_integrity_status": integrity_status,
        "manifest_sha256": _sha256(_canonical(manifest)),
        "attempt": {key: manifest[key] for key in ("campaign_id", "block", "cell_id", "attempt_id")},
        "original_query_request_id": manifest["expected_request_id"],
        "audit_request_id": getattr(context, "aws_request_id", None) if context is not None else None,
        "process_uuid": manifest["expected_process_uuid"],
        "source_identities": manifest["expected_source_identities"],
        "artifact_prefix": prefix,
        "auditor_code_sha256": code_sha, "auditor_source_sha256": source_sha,
        "trace_reader_sha256": reader_sha,
        "worker_observation_sha256": observation_receipt["sha256"],
        "worker_observation_bytes": observation_receipt["bytes"],
        "worker_observation_schema_version": observation["schema_version"],
        "worker_trace_index_schema_version": index["schema_version"],
        "worker_trace_index_canonical_sha256": _sha256(embedded_index_bytes),
        "worker_trace_index_source": "observation.json#trace_index; canonical materialization for trace_reader",
        "trace_audit": audit, "objects": sources, "object_count": len(sources),
        "error_code": "TRACE_AUDIT_NOT_RUN" if integrity_status == "ERROR" else None,
        "expected_object_count": len(safe_chunks) + 1 + len(helper_refs),
        "expected_total_bytes": declared_total,
        "supplemental_objects": supplemental_proofs,
        "helper_retention_audit": helper_summary,
        "total_bytes_full_get_verified": sum(row["bytes"] for row in sources),
        "started_utc_ns": started, "completed_utc_ns": completed,
        "raw_s3_objects_unchanged": True,
        "scope": "Exact full-GET-hash-verified worker observation bytes bind its inline trace_index; raw chunks are pinned from HEAD to GET and full-GET-hash-verified against worker ACK/index expectations. No query executed; no source object written or deleted.",
    }


def _remaining(context, safety_ms: int) -> None:
    if context is None:
        return
    remaining = getattr(context, "get_remaining_time_in_millis", None)
    if callable(remaining) and remaining() <= safety_ms:
        raise AuditRejected("AUDIT_TIMEOUT_HEADROOM_EXHAUSTED")


def _download_verified(s3, ref: dict, target: Path, *, max_bytes: int, context,
                       safety_ms: int) -> dict:
    bucket, key = ref["bucket"], ref["key"]
    _remaining(context, safety_ms)
    head_args = {"Bucket": bucket, "Key": key, "ChecksumMode": "ENABLED"}
    expected_version = ref.get("version_id")
    if expected_version is not None:
        head_args["VersionId"] = expected_version
    try:
        head = s3.head_object(**head_args)
    except BaseException:
        raise AuditRejected("REMOTE_HEAD_FAILED") from None
    resolved_etag = head.get("ETag")
    resolved_version = head.get("VersionId")
    expected_state = ref.get("version_state")
    resolved_state = "NULL_VERSION" if resolved_version == "null" else "VERSIONED" if resolved_version is not None else "UNVERSIONED"
    if (head.get("ContentLength") != ref["bytes"]
            or (ref.get("etag") is not None and resolved_etag != ref["etag"])
            or (expected_version is not None and resolved_version != expected_version)
            or (expected_state is not None and expected_state != resolved_state)
            or not isinstance(resolved_etag, str) or not resolved_etag):
        raise AuditRejected("REMOTE_HEAD_IDENTITY_MISMATCH")
    checksum = head.get("ChecksumSHA256")
    if (checksum is not None and head.get("ChecksumType") == "FULL_OBJECT"
            and checksum != base64.b64encode(bytes.fromhex(ref["sha256"])).decode("ascii")):
        raise AuditRejected("REMOTE_HEAD_CHECKSUM_MISMATCH")
    # Worker ACK/index SHA and length are the expected content identity. HEAD
    # only resolves a version and ETag so the subsequent full GET can be pinned.
    get_args = {"Bucket": bucket, "Key": key, "IfMatch": resolved_etag}
    if resolved_version is not None:
        get_args["VersionId"] = resolved_version
    _remaining(context, safety_ms)
    try:
        response = s3.get_object(**get_args)
    except BaseException:
        raise AuditRejected("REMOTE_GET_FAILED") from None
    body = response.get("Body")
    if body is None:
        raise AuditRejected("REMOTE_GET_BODY_MISSING")
    actual_version = response.get("VersionId")
    if (response.get("ContentLength") != ref["bytes"]
            or response.get("ETag") != resolved_etag
            or actual_version != resolved_version):
        body.close()
        raise AuditRejected("REMOTE_GET_IDENTITY_MISMATCH")
    if target.is_symlink() or target.exists():
        body.close()
        raise AuditRejected("LOCAL_AUDIT_PATH_CONFLICT")
    hasher = hashlib.sha256()
    count = 0
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("xb") as output:
            while True:
                _remaining(context, safety_ms)
                block = body.read(READ_CHUNK_BYTES)
                if not block:
                    break
                if not isinstance(block, bytes):
                    raise AuditRejected("REMOTE_STREAM_NONBYTES")
                count += len(block)
                if count > ref["bytes"] or count > max_bytes:
                    raise AuditRejected("REMOTE_STREAM_SIZE_EXCEEDED")
                hasher.update(block)
                output.write(block)
            output.flush()
            os.fsync(output.fileno())
    except AuditRejected:
        target.unlink(missing_ok=True)
        raise
    except BaseException:
        target.unlink(missing_ok=True)
        raise AuditRejected("REMOTE_STREAM_OR_LOCAL_WRITE_FAILED") from None
    finally:
        body.close()
    if count != ref["bytes"] or hasher.hexdigest() != ref["sha256"]:
        target.unlink(missing_ok=True)
        raise AuditRejected("REMOTE_FULL_BYTES_SHA_MISMATCH")
    return {
        "bucket": bucket, "key": key, "version_id": actual_version,
        "version_state": resolved_state,
        "etag": response.get("ETag"), "sha256": hasher.hexdigest(), "bytes": count,
        "verification": "DOWNLOADED_FULL_OBJECT_SHA256",
        "expected_sha256": ref["sha256"], "expected_bytes": ref["bytes"],
        "head_checksum_sha256": checksum, "head_checksum_type": head.get("ChecksumType"),
    }


def _validate_index(index: object, chunk_refs: list, prefix: str, bucket: str,
                    allow_unpinned: bool = False,
                    allow_incomplete: bool = False) -> list:
    if (not isinstance(index, dict) or type(index.get("complete")) is not bool
            or (not allow_incomplete and index.get("complete") is not True)):
        raise AuditRejected("TRACE_INDEX_NOT_COMPLETE")
    index_chunks = index.get("chunks")
    if (not isinstance(index_chunks, list)
            or (index.get("complete") is True and not index_chunks)):
        raise AuditRejected("TRACE_INDEX_CHUNKS_INVALID")
    by_name = {}
    for row in chunk_refs:
        if not isinstance(row, dict):
            raise AuditRejected("CHUNK_REFERENCE_SHAPE")
        filename = row.get("filename")
        if not isinstance(filename, str) or not CHUNK_RE.fullmatch(filename):
            raise AuditRejected("CHUNK_FILENAME_INVALID")
        if filename in by_name:
            raise AuditRejected("CHUNK_FILENAME_DUPLICATE")
        expected_key = prefix + "/trace/" + filename
        by_name[filename] = _valid_locator(row, expected_key=expected_key, bucket=bucket,
                                           expected_size_cap=ABSOLUTE_MAX_CHUNK_BYTES,
                                           allow_unpinned=allow_unpinned)
    if len(index_chunks) != len(by_name):
        raise AuditRejected("TRACE_INDEX_CHUNK_COVERAGE_MISMATCH")
    expected_names = set()
    for chunk in index_chunks:
        if not isinstance(chunk, dict):
            raise AuditRejected("TRACE_INDEX_CHUNK_SHAPE")
        filename = chunk.get("filename")
        if not isinstance(filename, str) or not CHUNK_RE.fullmatch(filename) or filename in expected_names:
            raise AuditRejected("TRACE_INDEX_CHUNK_NAME")
        expected_names.add(filename)
        ref = by_name.get(filename)
        if ref is None or any(ref.get(k) != chunk.get(k) for k in ("sha256", "bytes")):
            raise AuditRejected("TRACE_INDEX_CHUNK_IDENTITY_MISMATCH")
        if type(chunk.get("events")) is not int or chunk["events"] < 0:
            raise AuditRejected("TRACE_INDEX_CHUNK_EVENTS")
    if expected_names != set(by_name):
        raise AuditRejected("TRACE_INDEX_CHUNK_COVERAGE_MISMATCH")
    return [by_name[name] for name in sorted(by_name)]


def audit_manifest(manifest: dict, s3, deployment: dict, context=None, *, work_parent=None,
                   sealed_integrity_only: bool = False) -> dict:
    """Verify bounded exact S3 objects and run the pinned production trace audit."""
    request_bytes = _canonical(manifest)
    if len(request_bytes) > MAX_REQUEST_BYTES:
        raise AuditRejected("MANIFEST_SIZE_CAP")
    started = time.time_ns()
    (bucket, root, max_total, max_chunks, max_index, max_chunk,
     min_free, max_objects, max_events, reader_sha, source_sha, code_sha) = _deployment_limits(deployment)
    if sealed_integrity_only:
        if manifest.get("block") != "reserve" or manifest.get("audit_mode") != "INTEGRITY_ONLY":
            raise AuditRejected("SEALED_MODE_REQUIRES_RESERVE_INTEGRITY_ONLY")
    elif manifest.get("block") == "reserve" or manifest.get("audit_mode") == "INTEGRITY_ONLY":
        raise AuditRejected("RESERVE_AUDIT_REQUIRES_EXPLICIT_INTEGRITY_ONLY")
    prefix = _attempt_prefix(manifest, deployment, bucket, root,
                             allow_reserve=sealed_integrity_only)
    safety_ms = deployment.get("timeout_safety_ms", 60_000)
    if type(safety_ms) is not int or safety_ms < 45_000:
        raise AuditRejected("DEPLOYMENT_TIMEOUT_GUARD_INVALID")
    if manifest.get("schema_version") == 2:
        # The accepted worker shape embeds trace_index inside the immutable
        # observation.json. Do not invent or fetch a standalone index object.
        required = ("expected_request_id", "expected_process_uuid",
                    "worker_schema_version", "trace_schema_version",
                    "expected_source_identities")
        if any(key not in manifest for key in required):
            raise AuditRejected("OBSERVATION_MANIFEST_BINDING_MISSING")
        if (not isinstance(manifest["expected_request_id"], str)
                or not manifest["expected_request_id"]
                or not isinstance(manifest["expected_process_uuid"], str)
                or not manifest["expected_process_uuid"]
                or type(manifest["worker_schema_version"]) is not int
                or type(manifest["trace_schema_version"]) is not int):
            raise AuditRejected("OBSERVATION_MANIFEST_BINDING_INVALID")
        with tempfile.TemporaryDirectory(prefix="trace-audit-", dir=work_parent or "/tmp") as temporary:
            workdir = Path(temporary)
            if not workdir.is_dir() or workdir.is_symlink():
                raise AuditRejected("AUDIT_WORKDIR_INVALID")
            return _audit_observation_manifest(
                manifest, s3, deployment, context, workdir, prefix, bucket,
                max_total, max_chunks, max_index, max_chunk, min_free,
                max_objects, max_events, reader_sha, source_sha, code_sha,
                safety_ms, started, sealed_integrity_only)
    chunks = manifest.get("chunks")
    index_ref = manifest.get("trace_index")
    index_key = prefix + "/trace/trace-index.json"
    index_ref = _valid_locator(index_ref, expected_key=index_key, bucket=bucket,
                               expected_size_cap=max_index)
    if not isinstance(chunks, list) or len(chunks) == 0 or len(chunks) > max_chunks:
        raise AuditRejected("MANIFEST_CHUNK_COUNT_CAP")
    if len(chunks) + 1 > max_objects:
        raise AuditRejected("MANIFEST_OBJECT_COUNT_CAP")
    safe_chunks = []
    for row in chunks:
        if not isinstance(row, dict):
            raise AuditRejected("CHUNK_REFERENCE_SHAPE")
        filename = row.get("filename")
        if not isinstance(filename, str) or not CHUNK_RE.fullmatch(filename):
            raise AuditRejected("CHUNK_FILENAME_INVALID")
        safe_chunks.append(_valid_locator(row, expected_key=prefix + "/trace/" + filename,
                                          bucket=bucket, expected_size_cap=max_chunk))
        safe_chunks[-1]["filename"] = row.get("filename")
        safe_chunks[-1]["events"] = row.get("events")
    declared_total = index_ref["bytes"] + sum(row["bytes"] for row in safe_chunks)
    if declared_total > max_total:
        raise AuditRejected("AUDIT_TOTAL_BYTES_CAP")
    if work_parent is None:
        work_parent = "/tmp"
    with tempfile.TemporaryDirectory(prefix="trace-audit-", dir=work_parent) as temporary:
        workdir = Path(temporary)
        if not workdir.is_dir() or workdir.is_symlink():
            raise AuditRejected("AUDIT_WORKDIR_INVALID")
        free = shutil.disk_usage(workdir).free
        if free < declared_total + min_free:
            raise AuditRejected("AUDIT_TEMP_STORAGE_GUARD")
        _remaining(context, safety_ms)
        index_path = workdir / "trace-index.json"
        index_receipt = _download_verified(s3, index_ref, index_path, max_bytes=max_index,
                                            context=context, safety_ms=safety_ms)
        try:
            index = json.loads(index_path.read_bytes())
        except (ValueError, UnicodeDecodeError) as error:
            raise AuditRejected("TRACE_INDEX_JSON_INVALID") from error
        verified_chunks = _validate_index(index, safe_chunks, prefix, bucket)
        if len(verified_chunks) + 1 > max_objects:
            raise AuditRejected("AUDIT_OBJECT_COUNT_CAP")
        if (type(index.get("attempted_events")) is not int
                or type(index.get("written_events")) is not int
                or index["attempted_events"] > max_events
                or index["written_events"] > max_events):
            raise AuditRejected("AUDIT_EVENT_COUNT_CAP")
        sources = [index_receipt]
        trace_dir = workdir / "trace"
        trace_dir.mkdir()
        # The auditor uses only the worker index verified above. The reader
        # consumes its required conventional location within this exact temp dir.
        shutil.copyfile(index_path, trace_dir / "trace-index.json")
        for ref in verified_chunks:
            _remaining(context, safety_ms)
            target = trace_dir / ref["filename"]
            sources.append(_download_verified(s3, ref, target, max_bytes=max_chunk,
                                              context=context, safety_ms=safety_ms))
        _remaining(context, safety_ms)
        audit = trace_reader.inspect(trace_dir, integrity_only=True)
        if not isinstance(audit, dict) or audit.get("complete") is not True:
            raise AuditRejected("TRACE_AUDIT_INCOMPLETE:" + json.dumps(audit, sort_keys=True, separators=(",", ":"))[:4096])
        completed = time.time_ns()
        return {
            "schema_version": 1,
            "kind": "IN_REGION_FULL_TRACE_AUDIT",
            "status": "VERIFIED",
            "manifest_sha256": _sha256(request_bytes),
            "attempt": {key: manifest[key] for key in ("campaign_id", "block", "cell_id", "attempt_id")},
            "artifact_prefix": prefix,
            "auditor_code_sha256": code_sha,
            "auditor_source_sha256": source_sha,
            "trace_reader_sha256": reader_sha,
            "trace_index_sha256": index_ref["sha256"],
            "trace_audit": audit,
            "objects": sources,
            "object_count": len(sources),
            "total_bytes_full_get_verified": sum(row["bytes"] for row in sources),
            "started_utc_ns": started,
            "completed_utc_ns": completed,
            "raw_s3_objects_unchanged": True,
            "scope": "Exact attempt trace-index and raw chunks were full-GET SHA256 verified and audited; no query executed; no source object written or deleted.",
        }


def lambda_handler(event, context):
    """AWS adapter; deployment config is injected by the immutable function config."""
    try:
        deployment = json.loads(os.environ["AUDITOR_DEPLOYMENT_CONFIG"])
        expected_code_sha = os.environ["AUDITOR_CODE_SHA256"]
    except (KeyError, ValueError) as error:
        raise AuditRejected("AUDITOR_RUNTIME_CONFIG_INVALID") from error
    if deployment.get("auditor_code_sha256") != expected_code_sha:
        raise AuditRejected("AUDITOR_CODE_PIN_ENV_MISMATCH")
    import boto3
    from botocore.config import Config
    s3 = boto3.client("s3", region_name=deployment["region"],
                      config=Config(connect_timeout=5, read_timeout=30,
                                    retries={"total_max_attempts": 1, "mode": "standard"}))
    return audit_manifest(event, s3, deployment, context)
