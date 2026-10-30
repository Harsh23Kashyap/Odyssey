#!/usr/bin/env python3
"""Reconcile already-dispatched, successful non-reserve auditor sessions.

Default operation is offline preflight. ``--apply --review`` performs only
bounded S3 GETs, validates every closed job against the frozen audit client and
its local per-attempt receipt, preserves the fetched evidence, then appends
terminal rows for the entire validated set. It never invokes Lambda or a worker.
"""
from __future__ import annotations

import argparse
from collections import defaultdict
from contextlib import contextmanager
from datetime import date, datetime
import fcntl
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import sys
import time
import uuid

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
CAMPAIGN_ID = "lambda-granular-v3-capture-r10"
ANALYSIS_LEDGER = ROOT / "evidence/qualification/in-region-archive-auditor-v1/deploy-stage-v1/analysis-ledger.jsonl"
JOB_LEDGER = ROOT / "evidence/qualification/in-region-archive-auditor/job-budget.jsonl"
JOB_REGISTRY = ROOT / "evidence/qualification/in-region-archive-auditor/job-registry.jsonl"
BINDING_PATH = ROOT / "python/archive_auditor_binding.json"
MAX_OBJECT_BYTES = 4 * 1024 * 1024
MAX_TOTAL_BYTES = 8 * 1024**3
MIN_FREE_BYTES = 2 * 1024**3
MAX_JOBS_PER_SESSION = 64
ALLOWED_PENDING_ATTEMPT = "f3c7b052-a658-4c60-9a31-5c7aca28761b"
TARGET_SESSION_ID = "7346ad8c-becf-41c2-ba88-8ee266176464"
TARGET_JOBS = [(0, '02dfaac4-5208-487a-90f7-6d7361bb6e72', 'ed193de2aeaa76f8240aa932d50be953a1b92e5e2a256dd0a5a27b841f56498c'), (1, 'b947eeac-d38b-4f5a-abf6-fbeeb64631f7', 'c6ae041d7d0312324444e98dc7602dcfa1983609521bc8346b1c8ea6fff26c2a'), (2, 'f8617907-4ba9-4729-a428-ac17d7973504', 'edcba495b2ae270645ff0af590834fda8539e99137816dba247c6feb2ee72f01'), (3, '0dcf762f-35aa-4525-8069-4e40d0bbcc51', '8a743220f11809d3ee4db7394e972b8a3440359a3b71a0da3cd3ab587ba5d0f5'), (4, '708655d7-b89e-499f-a907-84ca7e7ef92e', '9da3e2f778075fbe69b37aa13391672af1d5757b16367fc6bd05db6e2b0327fb'), (5, 'd5855f67-02ac-4532-af4d-6211886c1757', '4b02a858869cdbcfe6c449b75e81ff4fc32aec97f30d0eb79c78ee47e52359d1'), (6, '7f06cb70-a7b1-4236-8d9d-26fd17ef78e4', '8083ff30cc98177ea7ea235a13415326c1508fa2a898eebf58fe993e34fa4dc2'), (7, 'e3ae4308-d83c-4ece-bacc-95cd862cbfde', '6b3ffc3ad53faf8c86d0531f1cdf98028af565477a1d7b6bcce6248cfe2e9c08'), (8, '8372386c-9505-4057-92a6-a637e6cf9d51', 'b2f1703d4e9b3969e2404353e4af62945e3263ad87f25002ed177b3ad7138ab9'), (9, '1947d684-0471-41df-b79c-0dcfefcfd292', 'd7732c0f87adc2eb1d4b6a92e5d6408d031d991d420cdaad64a10adec63f1df3'), (10, '465eb601-7da0-4708-9d83-30b0229a2a9f', 'a101682a1a9dfade64542431189239b7b5e7fe2f6b9ef54d5ba56bf7b199b124'), (11, 'f2de53d9-a4c0-475a-9ee0-6448ce7f57cd', '3ba8af206dd89c39f5538b4d4e1465bc5f1d6d51c01ada800495e2b24b8039cd'), (12, 'cf6609f9-4be3-4f7a-b9dd-578c7bca2da3', '99bcc2552dfa8c27a52530f162cf92084abc5ac16b32d954b51c4bad8129dac2'), (13, '92de9104-6f60-47de-8166-5c34414ea992', '54fffaf62e305ccc5915e222739553df300a356978d714392ca8a7cf42ade900'), (14, '91721c52-1f26-44ea-bb77-35dba06bf6c9', '26df11493d6dbd22072f98a590483abc47e090adfd64f1cea3f337da9334400d'), (15, '64bc3f4a-feaa-4513-97f3-87cad9d16b64', '4c60329762e4ba60113c6eceb7789debfb99c6044fe033c9d82d562615f3799a'), (16, 'd6cc8a62-bbac-4014-bfc6-1336763c7989', '8ff0c89b814913f0a09855911f622ab2c73d45a55ca5e78680611274aeffc9f1'), (17, 'a7bf111d-b5ea-438a-9dfa-e4a436b770ef', '21dba7051a0a67949977a24aaeee9052dbef9031203fb5a52d0991e584cd1b1c'), (18, '1f87f281-b2a0-4903-a9e2-0c040ccbdb05', '57ac1b569839091c84d1f631373cd96ab81d2c47fdee34ae379308a7c48e1b97')]
ALLOWED_REQUEST_REL = "evidence/attempts/calibration/Q3-sf1-m6144-n1/" + ALLOWED_PENDING_ATTEMPT + "/request.json"
ALLOWED_REQUEST_SHA256 = "0d523916ac9d9728e83b6ff509d389b54f905fff526663ab0242918aeef4b06d"
ALLOWED_METADATA_SHA256 = "ce6e0a39ca71d1d463731c822a3902165a69201bf8bb8afd83fc5ab4eb9ae36e"
ALLOWED_RESPONSE_SHA256 = "e07eab5b835fa7c4b91f56489d4a1a8f9a3b37303b3ec3ad4e3901c50e151039"


FIXED_SUBJECTS_SHA = '42d252609252717eee8e7bc849413a311f0961f8698a96b7161da1e0093d77ad'
OBSERVED_END_SHA = 'd60bdf9469e41b2064d228ff22649c8e5c48696fca7c2e378b49c3c584501237'
EXPECTED_AUDIT_REQUEST_ID = 'd9773fbc-a5b8-4313-872c-7321f6c027ef'

class ReconciliationError(RuntimeError):
    pass


def canonical(value: object) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=True, allow_nan=False).encode("utf-8")


def sha_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def sha_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        while block := stream.read(1024 * 1024):
            h.update(block)
    return h.hexdigest()


def read_jsonl(path: Path) -> list[dict]:
    if path.is_symlink():
        raise ReconciliationError("LEDGER_SYMLINK")
    if not path.exists():
        return []
    rows = []
    with path.open("rb") as stream:
        for n, line in enumerate(stream, 1):
            if not line.endswith(b"\n"):
                raise ReconciliationError(f"LEDGER_TORN_ROW:{n}")
            try:
                row = json.loads(line)
            except (ValueError, UnicodeDecodeError):
                raise ReconciliationError(f"LEDGER_INVALID_ROW:{n}") from None
            if not isinstance(row, dict):
                raise ReconciliationError(f"LEDGER_ROW_SHAPE:{n}")
            rows.append(row)
    return rows


def digest_or_empty(path: Path) -> str:
    return sha_file(path) if path.exists() else sha_bytes(b"")


@contextmanager
def campaign_lock(root: Path):
    """Take the existing campaign lock nonblocking; fail if a run is active."""
    path = root / "evidence/locks/campaign.lock"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+b") as handle:
        try:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise ReconciliationError("LIVE_CAMPAIGN_LOCK") from error
        try:
            yield
        finally:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


@contextmanager
def probe_lock(path: Path):
    """Read-only lock probe for preflight; no lock file is created."""
    if path.is_symlink() or not path.is_file():
        raise ReconciliationError("REQUIRED_LOCK_FILE_MISSING_OR_UNSAFE")
    with path.open("rb") as handle:
        try:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise ReconciliationError("LIVE_CAMPAIGN_OR_ADMISSION_LOCK") from error
        try:
            yield
        finally:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def load_frozen_audit_client(root: Path):
    sys.path.insert(0, str(root / "python"))
    import archive
    archive.verify_sources(root)
    import archive_auditor_session as audit
    if Path(audit.__file__).resolve() != (root / "python/archive_auditor_session.py").resolve():
        raise ReconciliationError("AUDIT_CLIENT_IMPORT_PATH_MISMATCH")
    return audit


def load_binding(root: Path, audit) -> tuple[dict, str]:
    if BINDING_PATH.is_symlink() or not BINDING_PATH.is_file():
        raise ReconciliationError("AUDITOR_BINDING_MISSING_OR_SYMLINK")
    raw = BINDING_PATH.read_bytes()
    sidecar = json.loads(raw)
    if sidecar.get("status") != "REVIEWED_ENABLED" or sidecar.get("campaign_id") not in (None, CAMPAIGN_ID):
        raise ReconciliationError("AUDITOR_BINDING_NOT_ENABLED_FOR_CAMPAIGN")
    binding = audit.validate_auditor_binding(sidecar.get("binding"))
    if binding.get("campaign_id") != CAMPAIGN_ID:
        raise ReconciliationError("AUDITOR_BINDING_CAMPAIGN_MISMATCH")
    for item in sidecar.get("backend_evidence", []):
        rel = Path(item.get("path", ""))
        candidate = root / rel
    current = root
    for part in rel.parts:
        current /= part
        if current.is_symlink():raise ReconciliationError("SOURCE_PATH_SYMLINK")
        if rel.is_absolute() or ".." in rel.parts or candidate.is_symlink():
            raise ReconciliationError("AUDITOR_BACKEND_BINDING_EVIDENCE_MISMATCH")
        p = candidate.resolve()
        if (not p.is_relative_to(root.resolve()) or not p.is_file() or p.stat().st_size != item.get("bytes")
                or sha_file(p) != item.get("sha256")):
            raise ReconciliationError("AUDITOR_BACKEND_BINDING_EVIDENCE_MISMATCH")
    return binding, sha_bytes(raw)


def pending_worker_dispatches(root: Path, config: dict) -> list[str]:
    pending = []
    for block in config.get("blocks", {}):
        if block == "reserve":
            continue
        rows = read_jsonl(root / "evidence/raw" / f"{block}.jsonl")
        dispatch = {r.get("attempt_id") for r in rows if r.get("record_type") == "DISPATCH"}
        terminal = {r.get("attempt_id") for r in rows if r.get("record_type") in ("OUTCOME", "RESOLUTION")}
        pending.extend(f"{block}:{attempt}" for attempt in sorted(dispatch - terminal))
    return pending


def index_unique(rows: list[dict], key: str, label: str) -> dict[str, dict]:
    out = {}
    for row in rows:
        value = row.get(key)
        if not isinstance(value, str) or not value or value in out:
            raise ReconciliationError(label + "_DUPLICATE_OR_INVALID_ID")
        out[value] = row
    return out


def validate_allowed_pending_worker(root: Path, config: dict, pending: list[str]) -> dict:
    expected = ["calibration:" + ALLOWED_PENDING_ATTEMPT]
    if pending != expected:
        raise ReconciliationError("ONLY_EXACT_SAVED_RESPONSE_CALIBRATION_PENDING_ALLOWED")
    rows = read_jsonl(root / "evidence/raw/calibration.jsonl")
    dispatches = [row for row in rows if row.get("record_type") == "DISPATCH" and row.get("attempt_id") == ALLOWED_PENDING_ATTEMPT]
    terminals = [row for row in rows if row.get("record_type") in ("OUTCOME", "RESOLUTION") and row.get("attempt_id") == ALLOWED_PENDING_ATTEMPT]
    if len(dispatches) != 1 or terminals:
        raise ReconciliationError("ALLOWED_PENDING_DISPATCH_NOT_UNIQUE_OR_ALREADY_SETTLED")
    dispatch = dispatches[0]
    if dispatch.get("block") != "calibration" or dispatch.get("cell_id") != "Q3-sf1-m6144-n1" or dispatch.get("request_path") != ALLOWED_REQUEST_REL or dispatch.get("request_sha256") != ALLOWED_REQUEST_SHA256:
        raise ReconciliationError("ALLOWED_PENDING_DISPATCH_IDENTITY_CHANGED")
    request_path, request_raw, request_sha = safe_source(root, ALLOWED_REQUEST_REL, ALLOWED_REQUEST_SHA256)
    metadata_rel = str(request_path.with_name("invoke-metadata.json").relative_to(root))
    response_rel = str(request_path.with_name("invoke-response.bin").relative_to(root))
    _, metadata_raw, metadata_sha = safe_source(root, metadata_rel, ALLOWED_METADATA_SHA256)
    _, response_raw, response_sha = safe_source(root, response_rel, ALLOWED_RESPONSE_SHA256)
    request, metadata, response = json.loads(request_raw), json.loads(metadata_raw), json.loads(response_raw)
    identity = {"campaign_id": CAMPAIGN_ID, "block": "calibration", "cell_id": "Q3-sf1-m6144-n1", "attempt_id": ALLOWED_PENDING_ATTEMPT}
    if any(request.get(k) != value or response.get(k) != value for k, value in identity.items()):
        raise ReconciliationError("ALLOWED_PENDING_SAVED_RESPONSE_IDENTITY_CHANGED")
    if metadata.get("StatusCode") != 200 or metadata.get("FunctionError") or str(metadata.get("ExecutedVersion")) != str(dispatch.get("deployment_identity", {}).get("version")):
        raise ReconciliationError("ALLOWED_PENDING_SAVED_HTTP_RESPONSE_NOT_SUCCESSFUL")
    artifact = response.get("observation_artifact", response.get("artifact")) or {}
    if not response.get("request_id") or artifact.get("bucket") != request.get("artifact_bucket") or artifact.get("key") != request.get("artifact_prefix", "").rstrip("/") + "/observation.json":
        raise ReconciliationError("ALLOWED_PENDING_ARTIFACT_RESPONSE_NOT_BOUND")
    return {"attempt_id": ALLOWED_PENDING_ATTEMPT, "block": "calibration", "cell_id": identity["cell_id"],
            "request_path": ALLOWED_REQUEST_REL, "request_sha256": request_sha,
            "metadata_path": metadata_rel, "metadata_sha256": metadata_sha,
            "response_path": response_rel, "response_sha256": response_sha,
            "saved_status_code": 200, "worker_invocations_performed": 0,
            "outcome_created_for_pending_worker": False}


def validate_target_session_jobs(session_ids: list[str], session_jobs: dict) -> None:
    if session_ids != [TARGET_SESSION_ID] or set(session_jobs) != {TARGET_SESSION_ID}:
        raise ReconciliationError("ONLY_EXACT_ORIGINAL_SESSION19_ALLOWED")
    jobs = session_jobs[TARGET_SESSION_ID]
    if [(x.get('job_number'),x.get('attempt_id'),x.get('manifest_sha256'))for x in jobs] != TARGET_JOBS or any(x.get('attempt_id')==ALLOWED_PENDING_ATTEMPT for x in jobs):
        raise ReconciliationError("EXACT_ORIGINAL_NINETEEN_JOB_SCOPE_REQUIRED")


def collect_plan(root: Path, config: dict, *, campaign_lock_held: bool = False) -> dict:
    """Read-only candidate list and hashes; deliberately never opens reserve ledger."""
    if config.get("campaign_id") != CAMPAIGN_ID or config.get("attempt_ceiling") != 15584:
        raise ReconciliationError("CAMPAIGN_ID_MISMATCH")
    validate_fixed_subjects(root)
    if any((root/rel).exists() or (root/rel).is_symlink() for rel in ('evidence/control/stop-resumed.json','evidence/raw/reserve.jsonl','evidence/sealed-reserve/reserve.jsonl')):
        raise ReconciliationError('ACTIVE_ACK_OR_RESERVE_PATH_PRESENT')
    pending_workers = pending_worker_dispatches(root, config)
    allowed_pending = validate_allowed_pending_worker(root, config, pending_workers)
    analysis = read_jsonl(ANALYSIS_LEDGER)
    dispatches = index_unique([r for r in analysis if r.get("record_type") == "DISPATCH"],
                              "attempt_id", "ANALYSIS_DISPATCH")
    terminals = index_unique([r for r in analysis if r.get("record_type") in ("OUTCOME", "RESOLUTION")],
                             "attempt_id", "ANALYSIS_TERMINAL")
    if any(row.get("reserve_integrity_only") is True for row in dispatches.values()):
        raise ReconciliationError("RESERVE_SESSION_PRESENT")
    pending_sessions = []
    for session_id, row in dispatches.items():
        if session_id in terminals:
            continue
        if row.get("block") != "analysis" or row.get("campaign_id") != CAMPAIGN_ID:
            raise ReconciliationError("NONANALYSIS_SESSION_IN_RECONCILIATION_SET")
        pending_sessions.append(session_id)
    if not pending_sessions:
        raise ReconciliationError("NO_NONTERMINAL_ANALYSIS_SESSIONS")
    job_rows = read_jsonl(JOB_REGISTRY)
    budget_rows = read_jsonl(JOB_LEDGER)
    job_hashes = defaultdict(list)
    budget_hashes = defaultdict(list)
    for row in job_rows:
        if row.get("charge") != "CONSUMED_NO_REFUND":
            raise ReconciliationError("JOB_ASSIGNMENT_CHARGE_INVALID")
        job_hashes[row.get("session_id")].append(row)
    for row in budget_rows:
        budget_hashes[row.get("session_id")].append(row)
    session_jobs = {}
    for sid in pending_sessions:
        jobs = sorted(job_hashes.get(sid, []), key=lambda r: r.get("job_number", -1))
        budgets = sorted(budget_hashes.get(sid, []), key=lambda r: r.get("job_number", -1))
        if not jobs or len(jobs) > MAX_JOBS_PER_SESSION or jobs != budgets:
            raise ReconciliationError("JOB_ASSIGNMENT_REGISTRY_BUDGET_MISMATCH")
        numbers = [r.get("job_number") for r in jobs]
        if numbers != list(range(len(jobs))):
            raise ReconciliationError("JOB_SEQUENCE_INVALID")
        session_jobs[sid] = jobs
    validate_target_session_jobs(sorted(pending_sessions), session_jobs)
    lock_paths = [root / "evidence/locks/campaign.lock"]
    # Shared-dispatch lock is derived from the frozen related-root list.
    roots = {root.resolve(), *((root / rel).resolve() for rel in config.get("related_campaign_roots", []))}
    common = Path(os.path.commonpath([str(p) for p in roots]))
    lock_paths.append(common / "evidence/locks/shared-dispatch-budget.lock")
    for path in lock_paths:
        if campaign_lock_held and path == root / "evidence/locks/campaign.lock":
            # campaign_lock() already owns this lock through a separate FD.
            # Reopening and probing it here would self-conflict with flock.
            continue
        with probe_lock(path):
            pass
    return {"reconciler_sha256": sha_file(Path(__file__)), "fixed_subjects_sha256": FIXED_SUBJECTS_SHA, "campaign_id": CAMPAIGN_ID, "session_ids": sorted(pending_sessions),
            "job_counts": {sid: len(session_jobs[sid]) for sid in sorted(pending_sessions)},
            "analysis_ledger_sha256": digest_or_empty(ANALYSIS_LEDGER),
            "job_registry_sha256": digest_or_empty(JOB_REGISTRY),
            "job_budget_sha256": digest_or_empty(JOB_LEDGER),
            "worker_ledger_sha256": {block: digest_or_empty(root / "evidence/raw" / f"{block}.jsonl")
                for block in config.get("blocks", {}) if block != "reserve"},
            "binding_path": str(BINDING_PATH.relative_to(root)),
            "binding_sha256": sha_file(BINDING_PATH),
            "reserve_ledger_opened": False,
            "pending_worker_dispatch_count": len(pending_workers),
            "pending_worker_dispatch_ids": pending_workers,
            "allowed_pending_worker": allowed_pending,
            "calibration_ledger_sha256": digest_or_empty(root / "evidence/raw/calibration.jsonl"),
            "max_jobs_per_session": MAX_JOBS_PER_SESSION}


def safe_source(root: Path, relative: str, expected_sha: str | None = None) -> tuple[Path, bytes, str]:
    rel = Path(relative)
    candidate = root / rel
    current = root
    for part in rel.parts:
        current /= part
        if current.is_symlink():raise ReconciliationError("SOURCE_PATH_SYMLINK")
    if rel.is_absolute() or ".." in rel.parts or candidate.is_symlink():
        raise ReconciliationError("SOURCE_PATH_OUTSIDE_ROOT")
    path = candidate.resolve()
    if not path.is_relative_to(root.resolve()):
        raise ReconciliationError("SOURCE_PATH_OUTSIDE_ROOT")
    if not path.is_file():
        raise ReconciliationError("SOURCE_FILE_MISSING_OR_SYMLINK")
    raw = path.read_bytes(); actual = sha_bytes(raw)
    if expected_sha is not None and actual != expected_sha:
        raise ReconciliationError("SOURCE_FILE_HASH_MISMATCH")
    return path, raw, actual


def _persist_bytes(target: Path, raw: bytes) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as stream:
        stream.write(raw); stream.flush(); os.fsync(stream.fileno())


def _json_safe(value):
    if isinstance(value, dict):
        return {str(k): _json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(v) for v in value]
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, bytes):
        return {"encoding": "base64", "data": __import__("base64").b64encode(value).decode("ascii")}
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    return str(value)


def validate_closed_counts(start: dict, end: dict, sid: str, count: int,
                           binding: dict) -> None:
    if (start.get("session_id") != sid or end.get("session_id") != sid
            or end.get("schema_version") != 1 or end.get("status") != "CLOSED"
            or end.get("next_job_number") != count or end.get("jobs_succeeded") != count
            or end.get("jobs_failed") != 0 or end.get("error_code") is not None
            or start.get("auditor_code_sha256") != binding["code_sha256"]
            or end.get("auditor_code_sha256") != binding["code_sha256"]
            or start.get("session_source_sha256") != binding["session_runtime_source_sha256"]
            or end.get("session_source_sha256") != binding["session_runtime_source_sha256"]):
        raise ReconciliationError("SESSION_END_COUNTS_OR_BINDING_MISMATCH")


def _download_json(s3, bucket: str, key: str, destination: Path,
                   *, cap: int, budget: dict) -> tuple[dict, dict]:
    response = s3.get_object(Bucket=bucket, Key=key)
    declared = response.get("ContentLength")
    if type(declared) is not int or declared < 1 or declared > cap:
        response["Body"].close()
        raise ReconciliationError("SESSION_OBJECT_SIZE_CAP")
    body = response["Body"]
    raw = bytearray(); digest = hashlib.sha256(); count = 0
    try:
        while True:
            chunk = body.read(64 * 1024)
            if not chunk:
                break
            count += len(chunk); budget["bytes"] += len(chunk)
            if count > cap or budget["bytes"] > MAX_TOTAL_BYTES:
                raise ReconciliationError("SESSION_RECONCILIATION_BYTE_CAP")
            raw.extend(chunk); digest.update(chunk)
    finally:
        body.close()
    if count != declared:
        raise ReconciliationError("SESSION_OBJECT_LENGTH_MISMATCH")
    data = bytes(raw); sha = digest.hexdigest()
    try:
        value = json.loads(data)
    except (ValueError, UnicodeDecodeError):
        raise ReconciliationError("SESSION_OBJECT_JSON_INVALID") from None
    if not isinstance(value, dict):
        raise ReconciliationError("SESSION_OBJECT_JSON_SHAPE")
    _persist_bytes(destination, data)
    response_meta = _json_safe({k: v for k, v in response.items() if k != "Body"})
    proof = {"bucket": bucket, "key": key, "path": str(destination.relative_to(ROOT)),
        "bytes": count, "sha256": sha, "etag": response.get("ETag"),
        "version_id": response.get("VersionId"), "verification": "DOWNLOADED_FULL_OBJECT_SHA256",
        "response_metadata": response_meta}
    return value, proof


def _proof_matches(local: dict, remote: dict) -> bool:
    if not isinstance(local, dict):
        return False
    return (local.get("sha256") == remote["sha256"] and local.get("bytes") == remote["bytes"]
            and local.get("etag") == remote.get("etag")
            and local.get("version_id") == remote.get("version_id"))


def _validate_successful_session(root: Path, audit, binding: dict, dispatch: dict,
                                 jobs: list[dict], s3, session_dir: Path,
                                 query_dispatches: dict, query_outcomes: dict,
                                 budget: dict) -> dict:
    sid = dispatch.get("session_id") or dispatch["attempt_id"]
    base = binding["session_prefix"].rstrip("/") + "/" + sid
    session_start_bytes = budget["bytes"]
    start, start_get = _download_json(s3, binding["bucket"], base + "/START.json",
        session_dir / "START.json", cap=64 * 1024, budget=budget)
    if (start.get("session_id") != sid or start.get("schema_version") != 1
            or start.get("auditor_code_sha256") != binding["code_sha256"]
            or start.get("session_source_sha256") != binding["session_runtime_source_sha256"]
            or start.get("auditor_source_sha256") != binding["source_sha256"]
            or start.get("audit_request_id") != EXPECTED_AUDIT_REQUEST_ID
            or type(start.get("max_jobs")) is not int or start["max_jobs"] != MAX_JOBS_PER_SESSION):
        raise ReconciliationError("SESSION_START_BINDING_MISMATCH")
    manifest_refs = []
    query_ids = set()
    for assignment in jobs:
        number = assignment["job_number"]
        job, job_get = _download_json(s3, binding["bucket"],
            f"{base}/jobs/job-{number:08d}.json", session_dir / "jobs" / f"job-{number:08d}.json",
            cap=MAX_OBJECT_BYTES, budget=budget)
        if (job.get("schema_version") != 1 or job.get("session_id") != sid
                or job.get("job_number") != number or job.get("mode") != "ANALYSIS"):
            raise ReconciliationError("SESSION_JOB_IDENTITY_MISMATCH")
        manifest = job.get("manifest")
        if not isinstance(manifest, dict) or manifest.get("audit_mode") != "ANALYSIS" or manifest.get("block") == "reserve":
            raise ReconciliationError("SESSION_JOB_MODE_OR_RESERVE_MISMATCH")
        manifest_sha = sha_bytes(canonical(manifest))
        if (manifest_sha != assignment.get("manifest_sha256")
                or assignment.get("attempt_id") != manifest.get("attempt_id")):
            raise ReconciliationError("SESSION_JOB_MANIFEST_ASSIGNMENT_MISMATCH")
        attempt_id = manifest.get("attempt_id")
        qdispatch = query_dispatches.get(attempt_id)
        qoutcome = query_outcomes.get(attempt_id)
        if qdispatch is None or qoutcome is None:
            raise ReconciliationError("SESSION_JOB_QUERY_DISPATCH_OR_OUTCOME_MISSING")
        request_path, request_raw, request_sha = safe_source(root, qdispatch["request_path"], qdispatch["request_sha256"])
        request = json.loads(request_raw)
        if (request.get("attempt_id") != attempt_id or request.get("block") == "reserve"
                or request.get("campaign_id") != CAMPAIGN_ID
                or manifest.get("campaign_id") != CAMPAIGN_ID
                or manifest.get("block") != request.get("block")
                or manifest.get("cell_id") != request.get("cell_id")
                or manifest.get("artifact_prefix") != request.get("artifact_prefix")
                or manifest.get("bucket") != request.get("artifact_bucket")
                or manifest.get("bucket") != binding["bucket"]):
            raise ReconciliationError("SESSION_JOB_REQUEST_BINDING_MISMATCH")
        observation = qoutcome.get("observation")
        if (not isinstance(observation, dict) or qoutcome.get("record_type") != "OUTCOME"
                or observation.get("request_id") != manifest.get("expected_request_id")
                or observation.get("identities") != manifest.get("expected_source_identities")):
            raise ReconciliationError("SESSION_JOB_WORKER_REQUEST_BINDING_MISMATCH")
        receipt_rel = f"evidence/attempts/{manifest['block']}/{manifest['cell_id']}/{attempt_id}/trace-auditor-receipt.json"
        _, receipt_raw, receipt_sha = safe_source(root, receipt_rel)
        receipt = json.loads(receipt_raw)
        if (receipt.get("session_id") != sid or receipt.get("job_number") != number
                or receipt.get("manifest_sha256") != manifest_sha
                or receipt.get("audit_request_id") is None):
            raise ReconciliationError("LOCAL_TRACE_RECEIPT_IDENTITY_MISMATCH")
        result, result_get = _download_json(s3, binding["bucket"],
            f"{base}/results/job-{number:08d}.json", session_dir / "results" / f"job-{number:08d}.json",
            cap=MAX_OBJECT_BYTES, budget=budget)
        if result.get("status") != "VERIFIED" or result.get("mode") != "ANALYSIS":
            raise ReconciliationError("SESSION_RESULT_NOT_SUCCESSFUL_COMPLETE")
        validated = audit.validate_audit_result(result, sid, number, manifest, binding)
        trace = validated.get("trace_audit")
        if (validated.get("byte_verification_complete") is not True
                or validated.get("trace_integrity_status") != "COMPLETE"
                or not isinstance(trace, dict) or trace.get("complete") is not True
                or not isinstance(trace.get("identity_coverage"), dict)
                or trace["identity_coverage"].get("complete") is not True):
            raise ReconciliationError("SESSION_RESULT_TRACE_NOT_COMPLETE")
        if (result.get("audit_request_id") != receipt.get("audit_request_id")
                or result.get("audit_request_id") is None
                or result.get("original_query_request_id") != manifest.get("expected_request_id")
                or receipt.get("trace_audit") != validated.get("trace_audit")
                or receipt.get("objects") != validated.get("objects")
                or receipt.get("byte_verification_complete") is not True
                or receipt.get("trace_integrity_status") != "COMPLETE"
                or not _proof_matches(receipt.get("result_full_get", {}), result_get)):
            raise ReconciliationError("LOCAL_AND_REMOTE_TRACE_RECEIPT_DISAGREE")
        for field, getproof in (("session_start_full_get", start_get), ("session_job_full_get", job_get)):
            if not _proof_matches(receipt.get(field, {}), getproof):
                raise ReconciliationError("LOCAL_SESSION_FULL_GET_RECEIPT_DISAGREES")
        query_ids.add(attempt_id)
        manifest_refs.append({"job_number": number, "attempt_id": attempt_id,
            "request_path": str(request_path.relative_to(root)), "request_sha256": request_sha,
            "query_dispatch_sha256": sha_bytes(canonical(qdispatch) + b"\n"),
            "query_outcome_sha256": sha_bytes(canonical(qoutcome) + b"\n"),
            "trace_receipt_path": receipt_rel, "trace_receipt_sha256": receipt_sha,
            "manifest_sha256": manifest_sha,
            "objects": [job_get, result_get]})
    end, end_get = _download_json(s3, binding["bucket"], base + "/END.json",
        session_dir / "END.json", cap=64 * 1024, budget=budget)
    if end_get['sha256'] != OBSERVED_END_SHA or end.get('audit_request_id') != EXPECTED_AUDIT_REQUEST_ID:
        raise ReconciliationError('EXACT_ORIGINAL_END_CHANGED')
    count = len(jobs)
    validate_closed_counts(start, end, sid, count, binding)
    if len(query_ids) != count:
        raise ReconciliationError("SESSION_END_COUNTS_OR_BINDING_MISMATCH")
    audit_request_ids = set()
    for ref in manifest_refs:
        result_path = session_dir / "results" / f"job-{ref['job_number']:08d}.json"
        result = json.loads(result_path.read_bytes())
        audit_request_ids.add(result.get("audit_request_id"))
    if len(audit_request_ids) != 1 or None in audit_request_ids or end.get("audit_request_id") not in audit_request_ids:
        raise ReconciliationError("SESSION_AUDIT_REQUEST_ID_MISMATCH")
    return {"session_id": sid, "terminal_status": "COMPLETED", "session_end_status": "CLOSED", "session_end_closed": True, "lambda_transport_status": "HTTP_NOT_CAPTURED", "lambda_status_code": None, "lambda_executed_version": None, "lambda_payload_sha256": None, "jobs_succeeded": count,
        "jobs_failed": 0, "audit_request_id": end["audit_request_id"],
        "session_source_sha256": binding["session_runtime_source_sha256"],
        "auditor_code_sha256": binding["code_sha256"],
        "objects": [start_get, *[p for jobref in manifest_refs for p in jobref["objects"]], end_get],
        "session_full_get_bytes": budget["bytes"] - session_start_bytes,
        "job_refs": manifest_refs}


def _validate_review(review_path: Path, plan: dict) -> dict:
    resolved = review_path.resolve()
    if (review_path.is_symlink() or not resolved.is_relative_to(ROOT.resolve())
            or not resolved.is_file()):
        raise ReconciliationError("ROOT_REVIEW_MISSING_OR_SYMLINK")
    review = json.loads(resolved.read_bytes())
    for key in ("schema_version", "status", "analysis_ledger_sha256", "job_registry_sha256",
                "job_budget_sha256", "binding_sha256", "session_ids", "main_campaign_admitted", "pending_worker_dispatch_count",
                "pending_worker_dispatch_ids", "allowed_pending_worker", "calibration_ledger_sha256", "fixed_subjects_sha256", "reconciler_sha256"):
        if key not in review:
            raise ReconciliationError("ROOT_REVIEW_FIELD_MISSING:" + key)
    if (review["schema_version"] != 1 or review["status"] != "ROOT_REVIEWED_AUDITOR_SESSION_RECONCILIATION"
            or review["main_campaign_admitted"] is not False
            or not isinstance(review["session_ids"], list)
            or any(not isinstance(sid, str) for sid in review["session_ids"])
            or sorted(review["session_ids"]) != plan["session_ids"]):
        raise ReconciliationError("ROOT_REVIEW_SCOPE_MISMATCH")
    for key in ("analysis_ledger_sha256", "job_registry_sha256", "job_budget_sha256", "binding_sha256"):
        if review[key] != plan[key]:
            raise ReconciliationError("ROOT_REVIEW_SOURCE_HASH_MISMATCH:" + key)
    for key in ("reconciler_sha256", "fixed_subjects_sha256", "pending_worker_dispatch_count", "pending_worker_dispatch_ids", "allowed_pending_worker", "calibration_ledger_sha256", "fixed_subjects_sha256", "reconciler_sha256"):
        if review[key] != plan[key]:
            raise ReconciliationError("ROOT_REVIEW_PENDING_WORKER_OR_CALIBRATION_BINDING_CHANGED:" + key)
    return review


def _analysis_module(root: Path):
    path = root / "evidence/qualification/in-region-archive-auditor-v1/deploy-stage-v1/admission.py"
    spec = importlib.util.spec_from_file_location("bulk_auditor_admission", path)
    if spec is None or spec.loader is None:
        raise ReconciliationError("ADMISSION_MODULE_UNAVAILABLE")
    module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    return module


def validate_fixed_subjects(root):
    path=HERE/'fixed-subjects.json'
    if path.is_symlink() or sha_file(path)!=FIXED_SUBJECTS_SHA:raise ReconciliationError('FIXED_SUBJECT_MANIFEST_CHANGED')
    fixed=json.loads(path.read_bytes())
    for rel,ref in fixed['files'].items():
        _,raw,_=safe_source(root,rel,ref['sha256'])
        if len(raw)!=ref['bytes']:raise ReconciliationError('FIXED_SUBJECT_SIZE_CHANGED')
    cal=read_jsonl(root/'evidence/raw/calibration.jsonl');analysis=read_jsonl(ANALYSIS_LEDGER)
    if [sum(x.get('record_type')==kind for x in cal)for kind in ('DISPATCH','OUTCOME','RESOLUTION')] != [48,46,1]:raise ReconciliationError('EXACT_CALIBRATION_COUNTERS_CHANGED')
    if [sum(x.get('record_type')==kind for x in analysis)for kind in ('DISPATCH','OUTCOME')] != [44,43]:raise ReconciliationError('EXACT_ANALYSIS_COUNTERS_CHANGED')
    for job in fixed['jobs']:
        outcomes=[x for x in cal if x.get('record_type')=='OUTCOME'and x.get('attempt_id')==job['attempt_id']]
        if len(outcomes)!=1 or sha_bytes(canonical(outcomes[0])+b'\n')!=job['outcome_sha256']:raise ReconciliationError('ORIGINAL_JOB_OUTCOME_CHANGED')


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true", help="full-GET and reconcile after root review")
    parser.add_argument("--review", type=Path, help="root-reviewed receipt binding the exact pending session set")
    parser.add_argument("--review-sha")
    args = parser.parse_args()
    config = json.loads((ROOT / "config/campaign.json").read_bytes())
    audit = load_frozen_audit_client(ROOT)
    binding, binding_sha = load_binding(ROOT, audit)
    plan = collect_plan(ROOT, config)
    plan["binding_sha256"] = binding_sha
    if not args.apply:
        print(json.dumps({"status": "PREFLIGHT_ONLY_NO_NETWORK_NO_LEDGER_WRITES",
            "plan": plan}, indent=2))
        return 0
    if args.review is None or args.review_sha is None:
        raise ReconciliationError("--apply_REQUIRES_ROOT_REVIEW")
    if sha_file(args.review) != args.review_sha:raise ReconciliationError("ROOT_REVIEW_HASH_CHANGED")
    _validate_review(args.review, plan)
    # campaign lock is acquired before any network access and retained through
    # terminal recording; it rejects the live query controller and prevents a
    # new worker DISPATCH from racing this reconciliation.
    with campaign_lock(ROOT):
        current = collect_plan(ROOT, config, campaign_lock_held=True)
        current["binding_sha256"] = binding_sha
        _validate_review(args.review, current)
        if current != plan:
            raise ReconciliationError("PREFLIGHT_PLAN_CHANGED")
        import boto3
        from botocore.config import Config
        session = boto3.Session(profile_name=config["aws"]["profile"], region_name=binding["region"])
        identity = session.client("sts").get_caller_identity()
        if identity.get("Account") != binding["function_arn"].split(":")[4]:
            raise ReconciliationError("AWS_ACCOUNT_MISMATCH")
        s3 = session.client("s3", config=Config(connect_timeout=10, read_timeout=180,
            retries={"total_max_attempts": 2}, s3={"addressing_style": "path"}))
        query_dispatches = {}; query_outcomes = {}
        for block in config.get("blocks", {}):
            if block == "reserve":
                continue
            rows = read_jsonl(ROOT / "evidence/raw" / f"{block}.jsonl")
            for row in rows:
                if row.get("record_type") == "DISPATCH":
                    query_dispatches[row["attempt_id"]] = row
                elif row.get("record_type") in ("OUTCOME", "RESOLUTION"):
                    query_outcomes[row["attempt_id"]] = row
        assignment_rows = read_jsonl(JOB_REGISTRY)
        by_session = defaultdict(list)
        for row in assignment_rows:
            if row.get("session_id") in plan["session_ids"]:
                by_session[row["session_id"]].append(row)
        run_id = uuid.uuid4().hex
        run_dir = HERE / "session-reconciliation" / run_id
        run_dir.mkdir(parents=True, exist_ok=False)
        disk_free = shutil.disk_usage(ROOT).free
        if disk_free < MIN_FREE_BYTES:
            raise ReconciliationError("LOCAL_FREE_SPACE_GUARD")
        budget = {"bytes": 0}
        evidence_rows = []
        for sid in plan["session_ids"]:
            dispatch = next(row for row in read_jsonl(ANALYSIS_LEDGER)
                            if row.get("record_type") == "DISPATCH"
                            and (row.get("session_id") or row.get("attempt_id")) == sid)
            evidence_rows.append(_validate_successful_session(ROOT, audit, binding, dispatch,
                sorted(by_session[sid], key=lambda r: r["job_number"]), s3,
                run_dir / sid, query_dispatches, query_outcomes, budget))
            if shutil.disk_usage(ROOT).free < MIN_FREE_BYTES:
                raise ReconciliationError("LOCAL_FREE_SPACE_GUARD")
        # Recheck all source ledgers after GET and validation; no terminal row
        # is appended unless the entire target set still matches the reviewed plan.
        final_plan = collect_plan(ROOT, config, campaign_lock_held=True); final_plan["binding_sha256"] = binding_sha
        if final_plan != plan:
            raise ReconciliationError("SOURCE_LEDGERS_CHANGED_DURING_RECONCILIATION")
        terminal_paths = []
        for row in evidence_rows:
            path = run_dir / row["session_id"] / "terminal-evidence.json"
            row.update({"schema_version": 1, "status": "ROOT_RECONCILED_CLOSED_SUCCESS",
                "reconciler_sha256": plan["reconciler_sha256"], "fixed_subjects_sha256": FIXED_SUBJECTS_SHA,
                "root_review_path": str(args.review.resolve().relative_to(ROOT.resolve())), "root_review_sha256": args.review_sha,
                "source_manifest_sha256": next(x.get("source_manifest_sha256") for x in read_jsonl(ANALYSIS_LEDGER)
                    if x.get("record_type") == "DISPATCH"
                    and (x.get("session_id") or x.get("attempt_id")) == row["session_id"]),
                "observed_utc_ns": time.time_ns(),
                "time_boundary": "Local reconciliation time; END object does not assert terminal wall-clock time.",
                "worker_or_auditor_invocations_performed": 0,
                "total_full_get_bytes": row["session_full_get_bytes"],
                "analysis_ledger_sha256_before_terminal_append": plan["analysis_ledger_sha256"],
                "pending_worker_dispatch_count": plan["pending_worker_dispatch_count"],
                "pending_worker_dispatch_ids": plan["pending_worker_dispatch_ids"],
                "allowed_pending_worker": plan["allowed_pending_worker"],
                "calibration_ledger_sha256": plan["calibration_ledger_sha256"]})
            path.parent.mkdir(parents=True, exist_ok=True)
            raw = json.dumps(row, sort_keys=True, indent=2, ensure_ascii=True, allow_nan=False).encode() + b"\n"
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "wb") as stream:
                stream.write(raw); stream.flush(); os.fsync(stream.fileno())
            terminal_paths.append(path)
        if sha_file(args.review) != args.review_sha:raise ReconciliationError("ROOT_REVIEW_HASH_CHANGED")
        admission = _analysis_module(ROOT)
        results = []
        for row, path in zip(evidence_rows, terminal_paths):
            results.append(admission._record_terminal(row["session_id"], "OUTCOME", "COMPLETED", path))
        print(json.dumps({"status": "ALL_VALIDATED_SESSIONS_TERMINAL_RECORDED",
            "session_count": len(results), "sessions": results,
            "evidence_directory": str(run_dir.relative_to(ROOT)),
            "total_full_get_bytes": budget["bytes"], "worker_invocations": 0,
            "lambda_invocations": 0, "pending_worker_dispatch_count": plan["pending_worker_dispatch_count"],
            "pending_worker_dispatch_ids": plan["pending_worker_dispatch_ids"],
            "pending_worker_outcome_created": False}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
