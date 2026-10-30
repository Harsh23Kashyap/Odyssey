#!/usr/bin/env python3
"""Read-only full-GET audit for analysis sessions already terminalized by SessionClient.

This module deliberately never appends analysis-ledger rows. It validates the
client-authored terminal receipt, independently fetches the closed session's
START/jobs/results/END/CLOSE objects, and emits a separate immutable audit proof.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sys

RECONCILER_REL = "evidence/qualification/stop-resume-current-auditor-v9/readiness-sweep-v1/reconcile_terminal_sessions.py"
RECONCILER_SHA256 = "75fc2b975fe3cc0c48c4ce8cbf65070ff0e02b4e599d2fae995c88ae257ce928"
SESSION_LEDGER_REL = "evidence/qualification/in-region-archive-auditor-v1/deploy-stage-v1/analysis-ledger.jsonl"
JOB_REGISTRY_REL = "evidence/qualification/in-region-archive-auditor/job-registry.jsonl"
JOB_BUDGET_REL = "evidence/qualification/in-region-archive-auditor/job-budget.jsonl"
PHASE = None
STRESS_LEDGER_REL = None

def configure_phase(block):
    global PHASE, STRESS_LEDGER_REL
    need(block in ("calibration", "overhead"), "MEASUREMENT_PHASE_INVALID")
    PHASE = block
    STRESS_LEDGER_REL = "evidence/raw/" + block + ".jsonl"
    return block
CAMPAIGN_ID = "lambda-granular-v3-capture-r10"
MAX_SESSIONS_PER_BATCH = 32
MAX_JOBS_PER_SESSION = 64
MAX_TOTAL_BYTES = 8 * 1024**3


class TerminalAuditError(RuntimeError):
    pass


def need(value: bool, code: str) -> None:
    if not value:
        raise TerminalAuditError(code)


def canonical(value: object) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=True, allow_nan=False).encode("utf-8")


def sha_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def sha_file(path: Path) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            h.update(chunk)
    return h.hexdigest()


def rooted_file(root: Path, relative: str | Path, code: str) -> Path:
    root = Path(root).resolve()
    rel = Path(relative)
    need(not rel.is_absolute() and ".." not in rel.parts, code)
    cursor = root
    for part in rel.parts:
        cursor = cursor / part
        need(not cursor.is_symlink(), code)
    path = cursor.resolve(strict=True)
    need(path.is_relative_to(root) and path.is_file(), code)
    return path


def read_jsonl(path: Path) -> tuple[list[dict], bytes]:
    path = Path(path)
    need(not path.is_symlink(), "LEDGER_SYMLINK")
    if not path.exists():
        return [], b""
    raw = path.read_bytes()
    rows = []
    for index, line in enumerate(raw.splitlines(keepends=True), 1):
        need(line.endswith(b"\n"), f"LEDGER_TORN_ROW:{index}")
        row = json.loads(line)
        need(isinstance(row, dict), f"LEDGER_ROW_SHAPE:{index}")
        rows.append(row)
    return rows, raw


def read_root_jsonl(root: Path, relative: str) -> tuple[list[dict], bytes]:
    return read_jsonl(rooted_file(root, relative, "LEDGER_PATH_INVALID:" + relative))


def _unique_rows(rows: list[dict], record_type: str, label: str) -> dict[str, dict]:
    result = {}
    for row in rows:
        if row.get("record_type") != record_type:
            continue
        key = row.get("session_id") or row.get("attempt_id")
        need(isinstance(key, str) and key and key not in result, label + "_DUPLICATE_OR_INVALID")
        result[key] = row
    return result


def _safe_output_dir(root: Path, relative: str | Path) -> Path:
    root_lexical = Path(root).absolute()
    root = root_lexical.resolve()
    rel = Path(relative)
    if rel.is_absolute():
        rel = rel.absolute()
        need(rel.is_relative_to(root_lexical), "AUDIT_OUTPUT_OUTSIDE_ROOT")
        rel = rel.relative_to(root_lexical)
    need(".." not in rel.parts, "AUDIT_OUTPUT_PATH_INVALID")
    cursor = root_lexical
    for part in rel.parts:
        cursor = cursor / part
        need(not cursor.is_symlink(), "AUDIT_OUTPUT_SYMLINK")
    output = cursor.resolve()
    need(output.is_relative_to(root), "AUDIT_OUTPUT_OUTSIDE_ROOT")
    return output


def load_reconciler(root: Path):
    path = rooted_file(root, RECONCILER_REL, "RECONCILER_PATH_INVALID")
    need(sha_file(path) == RECONCILER_SHA256, "RECONCILER_SOURCE_PIN_CHANGED")
    spec = importlib.util.spec_from_file_location("pinned_terminal_session_reconciler", path)
    need(spec is not None and spec.loader is not None, "RECONCILER_IMPORT_FAILED")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.ROOT = Path(root).resolve()
    return module


def _proof_matches(local: dict, fetched: dict) -> bool:
    return (isinstance(local, dict)
            and local.get("sha256") == fetched.get("sha256")
            and local.get("bytes") == fetched.get("bytes")
            and local.get("etag") == fetched.get("etag")
            and local.get("version_id") == fetched.get("version_id"))


def validate_auto_terminal_row(root: Path, dispatch: dict, terminal: dict,
                               binding: dict) -> tuple[dict, Path]:
    """Check immutable auto-terminal row/evidence without reading session objects."""
    sid = dispatch.get("session_id") or dispatch.get("attempt_id")
    need(isinstance(sid, str) and sid and terminal.get("session_id") == sid
         and terminal.get("attempt_id") == sid, "SESSION_TERMINAL_ID_MISMATCH")
    need(dispatch.get("record_type") == "DISPATCH"
         and dispatch.get("schema_version") == 1
         and dispatch.get("campaign_id") == CAMPAIGN_ID
         and dispatch.get("block") == "analysis"
         and dispatch.get("dispatch_kind") == "ARCHIVE_AUDITOR_SESSION"
         and dispatch.get("charge") == "CONSUMED_NO_REFUND"
         and dispatch.get("package_sha256") == binding["code_sha256"]
         and dispatch.get("published_function_version") == str(binding["version"])
         and dispatch.get("function_arn") == binding["function_arn"]
         and dispatch.get("source_manifest_sha256") == binding["source_sha256"],
         "SESSION_DISPATCH_BINDING_INVALID")
    need(dispatch.get("reserve_integrity_only") is not True,
         "RESERVE_SESSION_NOT_ALLOWED_IN_STRESS_AUDIT")
    expected_dispatch_sha = sha_bytes(canonical(dispatch) + b"\n")
    need(terminal.get("record_type") == "OUTCOME"
         and terminal.get("schema_version") == 1
         and terminal.get("block") == "analysis"
         and terminal.get("campaign_id") == CAMPAIGN_ID
         and terminal.get("terminal_status") == "COMPLETED"
         and terminal.get("dispatch_sha256") == expected_dispatch_sha
         and terminal.get("package_sha256") == dispatch.get("package_sha256")
         and terminal.get("published_function_version") == dispatch.get("published_function_version"),
         "SESSION_TERMINAL_DISPATCH_BINDING_INVALID")
    rel = terminal.get("evidence_path")
    path = rooted_file(root, rel, "SESSION_TERMINAL_EVIDENCE_PATH_INVALID")
    need(sha_file(path) == terminal.get("evidence_sha256"), "SESSION_TERMINAL_EVIDENCE_SHA_MISMATCH")
    evidence = json.loads(path.read_bytes())
    need(isinstance(evidence, dict)
         and evidence.get("schema_version") == 1
         and evidence.get("session_id") == sid
         and evidence.get("terminal_status") == "COMPLETED"
         and evidence.get("session_end_status") == "CLOSED"
         and evidence.get("session_end_closed") is True
         and evidence.get("session_end_counts_consistent") is True
         and evidence.get("session_partial_job_count") == 0
         and type(evidence.get("session_verified_job_count")) is int
         and evidence["session_verified_job_count"] > 0
         and evidence.get("session_end_next_job_number") == evidence["session_verified_job_count"]
         and evidence.get("lambda_status_code") == 200
         and str(evidence.get("lambda_executed_version")) == str(binding["version"])
         and isinstance(evidence.get("lambda_payload_sha256"), str)
         and len(evidence["lambda_payload_sha256"]) == 64
         and all(ch in "0123456789abcdef" for ch in evidence["lambda_payload_sha256"])
         and evidence.get("sealed_integrity_only") is False
         and evidence.get("reserve_human_readable") is False,
         "SESSION_TERMINAL_EVIDENCE_STATUS_OR_COUNTS_INVALID")
    for field in ("start_full_get", "end_full_get", "close_full_get"):
        proof = evidence.get(field)
        need(isinstance(proof, dict)
             and isinstance(proof.get("sha256"), str) and len(proof["sha256"]) == 64
             and type(proof.get("bytes")) is int and proof["bytes"] > 0,
             "SESSION_TERMINAL_FULLGET_PROOF_MISSING:" + field)
    need(evidence.get("end_document_sha256") == evidence["end_full_get"].get("sha256"),
         "SESSION_TERMINAL_END_DOCUMENT_SHA_MISMATCH")
    return evidence, path


def _build_plan_original(root: Path, session_ids: list[str], query_ids: list[str], binding: dict,
               binding_sha256: str | None = None) -> dict:
    """Bind exact new, completed ANALYSIS sessions to this slice's stress IDs."""
    root = Path(root).resolve()
    need(1 <= len(session_ids) <= MAX_SESSIONS_PER_BATCH
         and len(session_ids) == len(set(session_ids)), "SESSION_SET_SIZE_OR_DUPLICATE")
    need(1 <= len(query_ids) <= MAX_SESSIONS_PER_BATCH
         and len(query_ids) == len(set(query_ids)), "QUERY_SET_SIZE_OR_DUPLICATE")
    analysis_rows, analysis_raw = read_root_jsonl(root, SESSION_LEDGER_REL)
    query_rows, query_raw = read_root_jsonl(root, STRESS_LEDGER_REL)
    registry, registry_raw = read_root_jsonl(root, JOB_REGISTRY_REL)
    budget, budget_raw = read_root_jsonl(root, JOB_BUDGET_REL)
    dispatches = _unique_rows(analysis_rows, "DISPATCH", "SESSION_DISPATCH")
    terminals = _unique_rows(analysis_rows, "OUTCOME", "SESSION_OUTCOME")
    qdispatch = _unique_rows(query_rows, "DISPATCH", "QUERY_DISPATCH")
    qoutcome = _unique_rows(query_rows, "OUTCOME", "QUERY_OUTCOME")
    need(set(session_ids) <= set(dispatches) and set(session_ids) <= set(terminals),
         "SESSION_BATCH_TERMINALS_MISSING")
    jobs_by_session = {sid: [] for sid in session_ids}
    for row in registry:
        if row.get("session_id") in jobs_by_session:
            jobs_by_session[row["session_id"]].append(row)
    budget_by_session = {sid: [] for sid in session_ids}
    for row in budget:
        if row.get("session_id") in budget_by_session:
            budget_by_session[row["session_id"]].append(row)
    job_attempts = set()
    terminal_refs = []
    for sid in sorted(session_ids):
        jobs = sorted(jobs_by_session[sid], key=lambda r: r.get("job_number", -1))
        job_budget = sorted(budget_by_session[sid], key=lambda r: r.get("job_number", -1))
        need(jobs and len(jobs) <= MAX_JOBS_PER_SESSION and jobs == job_budget,
             "SESSION_JOB_REGISTRY_BUDGET_MISMATCH")
        need([row.get("job_number") for row in jobs] == list(range(len(jobs)))
             and all(row.get("charge") == "CONSUMED_NO_REFUND" for row in jobs),
             "SESSION_JOB_SEQUENCE_OR_CHARGE_INVALID")
        dispatch, terminal = dispatches[sid], terminals[sid]
        evidence, evidence_path = validate_auto_terminal_row(root, dispatch, terminal, binding)
        need(evidence["session_verified_job_count"] == len(jobs), "SESSION_TERMINAL_JOB_COUNT_MISMATCH")
        for job in jobs:
            aid = job.get("attempt_id")
            need(isinstance(aid, str) and aid in qdispatch and aid in qoutcome,
                 "SESSION_QUERY_DISPATCH_OUTCOME_MISSING")
            need(qdispatch[aid].get("block") == qoutcome[aid].get("block") == PHASE,
                 "SESSION_QUERY_SCOPE_NOT_STRESS")
            job_attempts.add(aid)
        terminal_refs.append({"session_id": sid,
            "dispatch_sha256": sha_bytes(canonical(dispatch) + b"\n"),
            "terminal_sha256": sha_bytes(canonical(terminal) + b"\n"),
            "terminal_evidence_path": str(evidence_path.relative_to(root)),
            "terminal_evidence_sha256": sha_file(evidence_path),
            "job_count": len(jobs)})
    need(job_attempts == set(query_ids), "SESSION_QUERY_SET_NOT_EQUAL_BATCH")
    for aid in query_ids:
        request_rel = qdispatch[aid].get("request_path")
        request_path = rooted_file(root, request_rel, "QUERY_REQUEST_PATH_INVALID")
        need(sha_file(request_path) == qdispatch[aid].get("request_sha256"), "QUERY_REQUEST_SHA_MISMATCH")
        request = json.loads(request_path.read_bytes())
        need(request.get("attempt_id") == aid and request.get("block") == PHASE
             and request.get("campaign_id") == CAMPAIGN_ID, "QUERY_REQUEST_IDENTITY_INVALID")
    return {"schema_version": 1, "status": "AUTO_TERMINAL_PLAN",
        "session_ids": sorted(session_ids), "query_ids": sorted(query_ids),
        "session_refs": terminal_refs,
        "analysis_ledger_sha256": sha_bytes(analysis_raw),
        "stress_ledger_sha256": sha_bytes(query_raw),
        "job_registry_sha256": sha_bytes(registry_raw),
        "job_budget_sha256": sha_bytes(budget_raw),
        "binding_sha256": binding_sha256 or sha_bytes(canonical(binding)),
        "reserve_ledger_opened": False, "ledger_writes_performed": 0}


def validate_stress_scope(root, dispatch, terminal, proof, binding, expected_query_ids):
    """Supplement generic wire validation with stress-specific source/ledger scope."""
    sid = dispatch.get("session_id") or dispatch.get("attempt_id")
    objects, refs = proof.get("objects"), proof.get("job_refs")
    need(isinstance(objects, list) and isinstance(refs, list) and refs
         and len(objects) == 2 + 2 * len(refs), "STRESS_SCOPE_OBJECT_SET_INVALID")
    docs = {}
    for item in objects:
        path = rooted_file(root, item["path"], "STRESS_SCOPE_OBJECT_PATH_INVALID")
        need(item.get("verification") == "DOWNLOADED_FULL_OBJECT_SHA256"
             and path.stat().st_size == item.get("bytes") and sha_file(path) == item.get("sha256")
             and item.get("key") not in docs, "STRESS_SCOPE_FULLGET_PROOF_INVALID")
        docs[item["key"]] = json.loads(path.read_bytes())
    start, end = docs[objects[0]["key"]], docs[objects[-1]["key"]]
    need(objects[0]["key"].endswith("/START.json") and objects[-1]["key"].endswith("/END.json")
         and start.get("session_id") == end.get("session_id") == sid
         and start.get("auditor_source_sha256") == dispatch.get("source_manifest_sha256") == binding.get("source_sha256")
         and start.get("audit_request_id") == end.get("audit_request_id") == proof.get("audit_request_id")
         and isinstance(start.get("audit_request_id"), str), "STRESS_SCOPE_START_SOURCE_OR_REQUEST_MISMATCH")
    query_rows, _ = read_root_jsonl(root, STRESS_LEDGER_REL)
    qd = _unique_rows(query_rows, "DISPATCH", "QUERY_DISPATCH")
    qo = _unique_rows(query_rows, "OUTCOME", "QUERY_OUTCOME")
    covered = set(); ordered = [objects[0]]
    for number, ref in enumerate(refs):
        aid = ref.get("attempt_id"); pair = ref.get("objects")
        need(aid in expected_query_ids and aid not in covered and ref.get("job_number") == number
             and isinstance(pair, list) and len(pair) == 2, "STRESS_SCOPE_JOB_REFERENCE_INVALID")
        job, result = (docs.get(item.get("key")) for item in pair)
        need(isinstance(job, dict) and isinstance(result, dict)
             and job.get("mode") == result.get("mode") == "ANALYSIS"
             and job.get("session_id") == result.get("session_id") == sid
             and job.get("job_number") == result.get("job_number") == number
             and result.get("audit_request_id") == start["audit_request_id"], "STRESS_SCOPE_JOB_REQUEST_MISMATCH")
        manifest = job.get("manifest") or {}
        need(manifest.get("block") == PHASE and manifest.get("audit_mode") == "ANALYSIS"
             and manifest.get("attempt_id") == aid
             and all(doc.get("reserve_integrity_only") is not True for doc in (job, result, manifest)), "STRESS_SCOPE_WRONG_BLOCK_OR_RESERVE")
        need(aid in qd and aid in qo
             and ref.get("query_dispatch_sha256") == sha_bytes(canonical(qd[aid]) + b"\n")
             and ref.get("query_outcome_sha256") == sha_bytes(canonical(qo[aid]) + b"\n"), "STRESS_SCOPE_QUERY_LEDGER_HASH_MISMATCH")
        ordered.extend(pair); covered.add(aid)
    ordered.append(objects[-1])
    need(ordered == objects and covered == set(expected_query_ids), "STRESS_SCOPE_ROLE_ORDER_OR_COVERAGE_INVALID")
    analysis, raw = read_root_jsonl(root, SESSION_LEDGER_REL)
    dispatch_lines = []; terminal_offsets = []; offset = 0
    for line in raw.splitlines(keepends=True):
        row = json.loads(line)
        if (row.get("session_id") or row.get("attempt_id")) == sid:
            if row.get("record_type") == "DISPATCH": dispatch_lines.append(sha_bytes(line))
            if row.get("record_type") == "OUTCOME": terminal_offsets.append(offset)
        offset += len(line)
    need(len(dispatch_lines) == len(terminal_offsets) == 1
         and terminal.get("dispatch_sha256") == dispatch_lines[0], "STRESS_SCOPE_ANALYSIS_DISPATCH_HASH_MISMATCH")
    return {"query_ids": sorted(covered), "analysis_ledger_prefix_sha256": sha_bytes(raw[:terminal_offsets[0]])}


def _audit_plan_original(root: Path, plan: dict, audit, binding: dict, s3,
               output_dir: Path, binding_sha256: str | None = None) -> dict:
    """Full-GET and validate sessions; return compatibility view plus saved proof refs."""
    root_lexical = Path(root).absolute()
    output_dir = _safe_output_dir(root_lexical, output_dir)
    root = root_lexical.resolve()
    need(not output_dir.exists(), "AUDIT_OUTPUT_DIRECTORY_ALREADY_EXISTS")
    reconciler = load_reconciler(root)
    current = build_plan(root, plan["session_ids"], plan["query_ids"], binding,
                         binding_sha256=binding_sha256)
    need(current == plan, "AUTO_TERMINAL_PLAN_CHANGED_BEFORE_GET")
    qrows, qraw_before = read_root_jsonl(root, STRESS_LEDGER_REL)
    arows, araw_before = read_root_jsonl(root, SESSION_LEDGER_REL)
    regrows, regraw_before = read_root_jsonl(root, JOB_REGISTRY_REL)
    budgetrows, budgetraw_before = read_root_jsonl(root, JOB_BUDGET_REL)
    qdispatch = _unique_rows(qrows, "DISPATCH", "QUERY_DISPATCH")
    qoutcome = _unique_rows(qrows, "OUTCOME", "QUERY_OUTCOME")
    adispatch = _unique_rows(arows, "DISPATCH", "SESSION_DISPATCH")
    aoutcome = _unique_rows(arows, "OUTCOME", "SESSION_OUTCOME")
    by_session = {sid: [] for sid in plan["session_ids"]}
    for row in regrows:
        if row.get("session_id") in by_session: by_session[row["session_id"]].append(row)
    proof_rows = []
    queried = set(); total_bytes = 0
    for sid in plan["session_ids"]:
        dispatch, terminal = adispatch[sid], aoutcome[sid]
        terminal_meta, _ = validate_auto_terminal_row(root, dispatch, terminal, binding)
        jobs = sorted(by_session[sid], key=lambda r: r["job_number"])
        session_dir = output_dir / sid
        budget = {"bytes": 0}
        session_proof = reconciler._validate_successful_session(
            root, audit, binding, dispatch, jobs, s3, session_dir,
            qdispatch, qoutcome, budget)
        prefix = binding["session_prefix"].rstrip("/") + "/" + sid
        close, close_get = reconciler._download_json(s3, binding["bucket"],
            prefix + "/CLOSE.json", session_dir / "CLOSE.json",
            cap=64 * 1024, budget=budget)
        need(close.get("schema_version") == 1 and close.get("session_id") == sid
             and type(close.get("next_job_number")) is int
             and close.get("next_job_number") == len(jobs), "SESSION_CLOSE_OBJECT_INVALID")
        start_get, *_, end_get = session_proof["objects"]
        need(_proof_matches(terminal_meta["start_full_get"], start_get),
             "TERMINAL_START_FULLGET_DISAGREES")
        need(_proof_matches(terminal_meta["end_full_get"], end_get),
             "TERMINAL_END_FULLGET_DISAGREES")
        need(_proof_matches(terminal_meta["close_full_get"], close_get),
             "TERMINAL_CLOSE_FULLGET_DISAGREES")
        need(terminal_meta.get("end_document_sha256") == end_get["sha256"],
             "TERMINAL_END_DOCUMENT_HASH_DISAGREES")
        need(terminal_meta.get("session_end_next_job_number") == close["next_job_number"]
             and terminal_meta.get("session_verified_job_count") == session_proof["jobs_succeeded"]
             and terminal_meta.get("session_partial_job_count") == 0,
             "TERMINAL_COUNTS_DISAGREE_WITH_REMOTE_SESSION")
        # Preserve the exact shape consumed by the existing strict ANALYSIS scope
        # validator, while keeping CLOSE in its own proof field so old object-role
        # checks remain exact. This is a separate evidence file, not an OUTCOME.
        query_ids = [ref["attempt_id"] for ref in session_proof["job_refs"]]
        for aid in query_ids:
            queried.add(aid)
        analysis_raw = (root / SESSION_LEDGER_REL).read_bytes()
        term_offset = None; offset = 0
        for line in analysis_raw.splitlines(keepends=True):
            row = json.loads(line)
            if row.get("attempt_id") == sid and row.get("record_type") == "OUTCOME":
                term_offset = offset; break
            offset += len(line)
        need(term_offset is not None, "AUTO_TERMINAL_OUTCOME_LINE_MISSING")
        compatibility = {
            "schema_version": 1, "status": "AUTO_TERMINAL_FULLGET_AUDITED",
            "session_id": sid, "terminal_status": "COMPLETED",
            "source_manifest_sha256": dispatch["source_manifest_sha256"],
            "auditor_code_sha256": binding["code_sha256"],
            "session_source_sha256": binding["session_runtime_source_sha256"],
            "audit_request_id": session_proof["audit_request_id"],
            "jobs_succeeded": session_proof["jobs_succeeded"], "jobs_failed": 0,
            "objects": session_proof["objects"], "job_refs": session_proof["job_refs"],
            "session_full_get_bytes": session_proof["session_full_get_bytes"],
            "total_full_get_bytes": session_proof["session_full_get_bytes"],
            "close_full_get": close_get,
            "analysis_ledger_sha256_before_terminal_append": sha_bytes(analysis_raw[:term_offset]),
            "terminal_evidence_path": terminal["evidence_path"],
            "terminal_evidence_sha256": terminal["evidence_sha256"],
            "terminal_row_sha256": sha_bytes(canonical(terminal) + b"\n"),
            "dispatch_row_sha256": sha_bytes(canonical(dispatch) + b"\n"),
        }
        need(set(query_ids) <= set(plan["query_ids"]), "SESSION_REFERENCED_QUERY_OUTSIDE_BATCH")
        scope_validation = validate_stress_scope(root, dispatch, terminal, session_proof, binding, set(query_ids))
        need(scope_validation["analysis_ledger_prefix_sha256"] == compatibility["analysis_ledger_sha256_before_terminal_append"], "STRESS_SCOPE_PREFIX_MISMATCH")
        # Stress-specific scope is validated here; the readiness validator hardcodes its own ledger.
        proof = {"schema_version": 1, "status": "AUTO_TERMINAL_SESSION_AUDITED",
            "session_id": sid, "query_ids": query_ids,
            "full_get_object_count": len(session_proof["objects"]) + 1,
            "full_get_bytes": session_proof["session_full_get_bytes"] + close_get["bytes"],
            "objects": [*session_proof["objects"], close_get],
            "compatibility_validation_material": compatibility,
            "ledger_writes_performed": 0, "worker_invocations": 0,
            "lambda_invocations": 0}
        target = session_dir / "auto-terminal-audit.json"
        raw = json.dumps(proof, sort_keys=True, indent=2, ensure_ascii=True,
                         allow_nan=False).encode() + b"\n"
        need(not target.exists(), "AUTO_TERMINAL_AUDIT_PROOF_ALREADY_EXISTS")
        target.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as stream:
            stream.write(raw); stream.flush(); os.fsync(stream.fileno())
        proof_rows.append({"session_id": sid, "proof_path": str(target.relative_to(root)),
            "proof_sha256": sha_bytes(raw), "query_ids": query_ids,
            "full_get_object_count": proof["full_get_object_count"],
            "full_get_bytes": proof["full_get_bytes"],
            "compatibility_validation_material": compatibility})
        total_bytes += proof["full_get_bytes"]
        need(total_bytes <= MAX_TOTAL_BYTES, "AUTO_TERMINAL_AUDIT_BYTE_CAP")
    need(queried == set(plan["query_ids"]), "AUTO_TERMINAL_QUERY_COVERAGE_MISMATCH")
    # S3 audit is read-only: all source ledger bytes must stay identical.
    need(read_root_jsonl(root, STRESS_LEDGER_REL)[1] == qraw_before
         and read_root_jsonl(root, SESSION_LEDGER_REL)[1] == araw_before
         and read_root_jsonl(root, JOB_REGISTRY_REL)[1] == regraw_before
         and read_root_jsonl(root, JOB_BUDGET_REL)[1] == budgetraw_before,
         "LEDGER_CHANGED_DURING_AUTO_TERMINAL_AUDIT")
    return {"schema_version": 1, "status": "AUTO_TERMINAL_SESSIONS_AUDITED",
        "session_ids": plan["session_ids"], "query_ids": sorted(queried),
        "sessions": proof_rows, "total_full_get_bytes": total_bytes,
        "ledger_writes_performed": 0, "worker_invocations": 0, "lambda_invocations": 0}


def _configure_reconciler(root: Path):
    reconciler = load_reconciler(root)
    reconciler.ROOT = root.resolve()
    reconciler.ANALYSIS_LEDGER = root / SESSION_LEDGER_REL
    reconciler.JOB_REGISTRY = root / JOB_REGISTRY_REL
    reconciler.JOB_LEDGER = root / JOB_BUDGET_REL
    reconciler.BINDING_PATH = root / "python/archive_auditor_binding.json"
    return reconciler


def _binding(root: Path, reconciler):
    sys.path.insert(0, str(root / "python"))
    import archive
    archive.verify_sources(root)
    import archive_auditor_session as audit
    need(Path(audit.__file__).resolve() == (root / "python/archive_auditor_session.py").resolve(),
         "AUDIT_CLIENT_IMPORT_PATH_MISMATCH")
    binding, binding_sha = reconciler.load_binding(root, audit)
    return audit, binding, binding_sha


def _write_json_once(path: Path, value: dict) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = json.dumps(value, sort_keys=True, indent=2, ensure_ascii=True,
                     allow_nan=False).encode("utf-8") + b"\n"
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as stream:
        stream.write(raw); stream.flush(); os.fsync(stream.fileno())
    return sha_bytes(raw)


def _review_value(plan: dict) -> dict:
    return {"schema_version": 1, "status": "ROOT_REVIEWED_AUTO_TERMINAL_AUDIT_ONLY",
        "plan_sha256": sha_bytes(canonical(plan)),
        "session_ids": plan["session_ids"], "query_ids": plan["query_ids"],
        "binding_sha256": plan["binding_sha256"],
        "reserve_ledger_opened": False, "ledger_writes_performed": 0,
        "lambda_invocations": 0, "worker_invocations": 0,
        "main_campaign_admitted": False}


def _check_review(path: Path, plan: dict) -> None:
    need(path.is_file() and not path.is_symlink(), "AUTO_TERMINAL_REVIEW_MISSING_OR_SYMLINK")
    review = json.loads(path.read_bytes())
    expected = _review_value(plan)
    need(review == expected, "AUTO_TERMINAL_REVIEW_SCOPE_OR_HASH_MISMATCH")


def validate_cell_caps(root):
    from cap_policy import validate,validate_resolution,CELL,reference
    validate(root)
    if PHASE=='calibration':
        records,_=read_root_jsonl(root,STRESS_LEDGER_REL);validate_resolution(records)
        counts={}
        for row in records:
            if row.get('record_type')=='DISPATCH':counts[row['cell_id']]=counts.get(row['cell_id'],0)+1
        need(all(n <= (9 if cell==CELL else 8) for cell,n in counts.items()),'AUDIT_CELL_CAP_EXCEEDED')
    return reference()

def build_plan(root,session_ids,query_ids,binding,binding_sha256=None):
    policy=validate_cell_caps(root)
    result=_build_plan_original(root,session_ids,query_ids,binding,binding_sha256)
    result['cell_cap_policy']=policy
    return result

def audit_plan(root,plan,client,binding,s3,output,**kwargs):
    policy=validate_cell_caps(root);need(plan.get('cell_cap_policy')==policy,'AUDIT_CAP_POLICY_REQUIRED')
    result=_audit_plan_original(root,plan,client,binding,s3,output,**kwargs)
    result['cell_cap_policy']=policy
    return result

def cli(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--session-id", action="append", required=True)
    parser.add_argument("--query-id", action="append", required=True)
    parser.add_argument("--output-dir", required=True,
                        help="root-relative, unique output directory for full-GET evidence")
    parser.add_argument("--review", type=Path,
                        help="root-reviewed exact plan receipt required by --apply")
    parser.add_argument("--apply", action="store_true",
                        help="perform S3 GET validation only; never invokes Lambda or appends ledgers")
    args = parser.parse_args(argv)
    root = args.root.resolve()
    try:
        reconciler = _configure_reconciler(root)
        audit, binding, binding_sha = _binding(root, reconciler)
        plan = build_plan(root, args.session_id, args.query_id, binding,
                          binding_sha256=binding_sha)
        output_dir = _safe_output_dir(root, args.output_dir)
        if not args.apply:
            print(json.dumps({"status": "PREFLIGHT_ONLY_NO_NETWORK_NO_LEDGER_WRITES",
                "plan": plan, "output_dir": str(output_dir.relative_to(root)),
                "required_review": _review_value(plan)}, sort_keys=True))
            return 0
        need(args.review is not None, "AUTO_TERMINAL_REVIEW_REQUIRED")
        raw_review = args.review if args.review.is_absolute() else root / args.review
        review_rel = raw_review.relative_to(root) if raw_review.is_absolute() else raw_review
        review_path = rooted_file(root, review_rel, "AUTO_TERMINAL_REVIEW_OUTSIDE_ROOT")
        _check_review(review_path, plan)
        need(not reconciler.pending_worker_dispatches(root,
             json.loads((root / "config/campaign.json").read_bytes())),
             "PENDING_NONRESERVE_WORKER_DISPATCH")
        analysis_rows, _ = read_root_jsonl(root, SESSION_LEDGER_REL)
        dispatch_ids = {r.get("session_id", r.get("attempt_id")) for r in analysis_rows
                        if r.get("record_type") == "DISPATCH"}
        terminal_ids = {r.get("session_id", r.get("attempt_id")) for r in analysis_rows
                        if r.get("record_type") in ("OUTCOME", "RESOLUTION")}
        need(dispatch_ids == terminal_ids, "PENDING_ANALYSIS_SESSION")
        # Probe existing governance locks read-only. This audit does not charge
        # a dispatch and deliberately never opens reserve ledgers or payloads.
        lock_paths = [root / "evidence/locks/campaign.lock"]
        cfg = json.loads((root / "config/campaign.json").read_bytes())
        roots = {root, *((root / rel).resolve() for rel in cfg.get("related_campaign_roots", []))}
        common = Path(os.path.commonpath([str(p) for p in roots]))
        lock_paths.append(common / "evidence/locks/shared-dispatch-budget.lock")
        for lock_path in lock_paths:
            with reconciler.probe_lock(lock_path):
                pass
        current = build_plan(root, args.session_id, args.query_id, binding,
                             binding_sha256=binding_sha)
        need(current == plan, "AUTO_TERMINAL_PLAN_CHANGED_BEFORE_GET")
        import boto3
        from botocore.config import Config
        session = boto3.Session(profile_name=cfg["aws"]["profile"], region_name=binding["region"])
        need(session.client("sts").get_caller_identity()["Account"] == cfg["aws"]["account"],
             "STRESS_AUDIT_AWS_ACCOUNT_MISMATCH")
        s3 = session.client("s3", config=Config(connect_timeout=5, read_timeout=30,
            retries={"total_max_attempts": 1}, s3={"addressing_style": "path"}))
        result = audit_plan(root, plan, audit, binding, s3, output_dir,
                            binding_sha256=binding_sha)
        proof_path = output_dir / "audit-terminal.json"
        proof_sha = _write_json_once(proof_path, {**result,
            "plan_sha256": sha_bytes(canonical(plan)),
            "reconciler_sha256": RECONCILER_SHA256,
            "audit_client_sha256": sha_file(root / "python/archive_auditor_session.py"),
            "ledger_writes_performed": 0})
        print(json.dumps({**result, "proof_path": str(proof_path.relative_to(root)),
            "proof_sha256": proof_sha}, sort_keys=True))
        return 0
    except Exception as error:
        print(json.dumps({"status": "AUTO_TERMINAL_AUDIT_FAILED",
            "error_code": getattr(error, "args", [type(error).__name__])[0],
            "ledger_writes_performed": 0, "worker_invocations": 0,
            "lambda_invocations": 0}, sort_keys=True), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(cli())
