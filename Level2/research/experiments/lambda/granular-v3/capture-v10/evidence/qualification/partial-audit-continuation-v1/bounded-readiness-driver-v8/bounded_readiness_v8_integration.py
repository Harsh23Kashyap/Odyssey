#!/usr/bin/env python3
"""Drop-in evidence-only settlement seam for a future bounded readiness driver.

The surrounding runner owns dispatch caps, stop acknowledgements, CLI action
receipts, and batch ledger-prefix checks. This adapter handles only the new
SessionClient behavior where each successful analysis session already has an
OUTCOME row. It never reconciles or writes ledgers.

Freeze/build/qualification pins are intentionally unset until the root reviews
the next fully gated source context. This file is a template and refuses to run
until those parameters are filled from actual gate receipts.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path

AUTO_AUDITOR = "evidence/qualification/partial-audit-continuation-v1/auto-terminal-readiness-v1/audit_auto_terminal_sessions.py"
AUTO_AUDITOR_SHA256 = "ac4bcc12fe8ebae76efebcf6bc4ed3e2882ef624dfbc379e9e5409f9ea1ce98f"
CONTROLLER_SHA256 = "848ed0823887cc01799d8091b61b404d24ac5d997205b966bd12d3025a4af912"
ARCHIVE_CLIENT_SHA256 = "ab38188d57cefe120e9b5a9b47fd3f8af6d33b8fe0bdb04d75d9f6aa9ea453ee"
SOURCE_FREEZE_SHA256 = "bf7c78815a37e115bbedc0e4fcdcd6f24dbbe5765788024dce50cfa57202d1c3"
BUILD_MANIFEST_SHA256 = "8477bc91b3273d51cb53e59d1f54ce8ea4ea0fda4eddc2064b85773f846db283"
QUALIFICATION_SHA256 = "b182e10d3c58dca4109062d92820a5a7df91d9e2f7ff6061a6b67dbd242c0b79"
MAX_SESSIONS = 2
MAX_QUERIES = 2


class IntegrationError(RuntimeError):
    pass


def require(condition: bool, code: str) -> None:
    if not condition:
        raise IntegrationError(code)


def sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def json_docs(raw: bytes) -> list[dict]:
    def pairs(items):
        value = {}
        for key, item in items:
            require(key not in value, "STDOUT_DUPLICATE_JSON_KEY")
            value[key] = item
        return value
    try:
        text = raw.decode("utf-8")
        decoder = json.JSONDecoder(object_pairs_hook=pairs)
        docs, cursor = [], 0
        while cursor < len(text):
            while cursor < len(text) and text[cursor].isspace(): cursor += 1
            if cursor == len(text): break
            value, cursor = decoder.raw_decode(text, cursor)
            require(isinstance(value, dict), "STDOUT_JSON_DOCUMENT_NOT_OBJECT")
            docs.append(value)
        return docs
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise IntegrationError("STDOUT_JSON_STREAM_INVALID") from error



def _read_bound_json(root: Path, relative: str, expected_sha: str) -> dict:
    rel = Path(relative)
    require(not rel.is_absolute() and ".." not in rel.parts, "AUDIT_PROOF_PATH_INVALID")
    cursor = root
    for part in rel.parts:
        cursor = cursor / part
        require(not cursor.is_symlink(), "AUDIT_PROOF_PATH_SYMLINK")
    path = cursor.resolve(strict=True)
    require(path.is_relative_to(root) and path.is_file() and sha(path) == expected_sha,
            "AUDIT_PROOF_FILE_HASH_MISMATCH")
    value = json.loads(path.read_bytes())
    require(isinstance(value, dict), "AUDIT_PROOF_JSON_INVALID")
    return value


def _load_auto_module(root: Path):
    path = root / AUTO_AUDITOR
    require(AUTO_AUDITOR_SHA256 != "PENDING_ROOT_REVIEW", "AUTO_AUDITOR_PIN_PENDING_ROOT_REVIEW")
    require(path.is_file() and not path.is_symlink() and sha(path) == AUTO_AUDITOR_SHA256,
            "AUTO_AUDITOR_SOURCE_PIN_CHANGED")
    spec = importlib.util.spec_from_file_location("pinned_auto_terminal_auditor", path)
    require(spec is not None and spec.loader is not None, "AUTO_AUDITOR_IMPORT_FAILED")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def audit_terminal_batch(driver, batch_dir: Path, new_session_ids: set[str],
                         new_query_ids: set[str], validate_scope) -> dict:
    """Use the driver's recorded command wrapper for preflight then S3-only audit.

    `validate_scope` is the existing strict `validate_nonreserve_session` from
    the reviewed driver. This preserves its ANALYSIS/session/query identity
    assertions while replacing only its input source with auto-terminal proof
    material. The caller still performs all ledger-prefix, budget, cell, cap,
    pending-attempt and stop-ACK checks.
    """
    root = Path(driver.root).resolve()
    require(SOURCE_FREEZE_SHA256 != "PENDING_ROOT_REVIEW"
            and BUILD_MANIFEST_SHA256 != "PENDING_ROOT_REVIEW"
            and QUALIFICATION_SHA256 != "PENDING_ROOT_REVIEW",
            "SOURCE_CONTEXT_PINS_PENDING_ROOT_REVIEW")
    require(sha(root / "evidence/source/freeze.json") == SOURCE_FREEZE_SHA256,
            "SOURCE_FREEZE_PIN_CHANGED")
    require(sha(root / "evidence/build/manifest.json") == BUILD_MANIFEST_SHA256,
            "BUILD_MANIFEST_PIN_CHANGED")
    require(sha(root / "evidence/qualification/telemetry-allocation-x86.json") == QUALIFICATION_SHA256,
            "QUALIFICATION_PIN_CHANGED")
    require(sha(root / "python/controller.py") == CONTROLLER_SHA256
            and sha(root / "python/archive_auditor_session.py") == ARCHIVE_CLIENT_SHA256,
            "ACTIVE_RUNTIME_SOURCE_PIN_CHANGED")
    require(1 <= len(new_session_ids) <= MAX_SESSIONS
            and 1 <= len(new_query_ids) <= MAX_QUERIES,
            "BATCH_SCOPE_SIZE_INVALID")
    require(not driver._pending_analysis_ids(), "ANALYSIS_SESSION_NOT_AUTO_TERMINAL")
    require(not driver._all_nonreserve_worker_pending(), "WORKER_ATTEMPT_PENDING_AFTER_BATCH")

    auditor = _load_auto_module(root)
    output_rel = str((batch_dir / "auditor-auto-terminal-fullget").relative_to(root))
    query_args = [part for attempt in sorted(new_query_ids) for part in ("--query-id", attempt)]
    session_args = [part for session in sorted(new_session_ids) for part in ("--session-id", session)]
    base_args = ["--root", str(root), "--output-dir", output_rel, *session_args, *query_args]
    preflight = driver._invoke(batch_dir, "auditor-auto-terminal-preflight", AUTO_AUDITOR,
                               base_args)
    docs = json_docs(preflight["stdout"])
    plan_docs = [doc for doc in docs if doc.get("status") == "PREFLIGHT_ONLY_NO_NETWORK_NO_LEDGER_WRITES"]
    require(len(plan_docs) == 1, "AUTO_TERMINAL_PREFLIGHT_ENVELOPE_NOT_UNIQUE")
    plan_doc = plan_docs[0]
    require(plan_doc is not None and isinstance(plan_doc.get("plan"), dict),
            "AUTO_TERMINAL_PREFLIGHT_INVALID")
    plan = plan_doc["plan"]
    require(plan.get("session_ids") == sorted(new_session_ids)
            and plan.get("query_ids") == sorted(new_query_ids),
            "AUTO_TERMINAL_PREFLIGHT_SCOPE_MISMATCH")
    review_path = batch_dir / "auto-terminal-review.json"
    auditor._write_json_once(review_path, auditor._review_value(plan))
    applied = driver._invoke(batch_dir, "auditor-auto-terminal-fullget", AUTO_AUDITOR,
        [*base_args, "--apply", "--review", str(review_path.relative_to(root))])
    result_docs = json_docs(applied["stdout"])
    matching_results = [doc for doc in result_docs if doc.get("status") == "AUTO_TERMINAL_SESSIONS_AUDITED"]
    require(len(matching_results) == 1, "AUTO_TERMINAL_RESULT_ENVELOPE_NOT_UNIQUE")
    result = matching_results[0]
    require(result is not None and result.get("ledger_writes_performed") == 0
            and result.get("worker_invocations") == 0
            and result.get("lambda_invocations") == 0,
            "AUTO_TERMINAL_FULLGET_RESULT_INVALID")
    require(result.get("session_ids") == sorted(new_session_ids)
            and result.get("query_ids") == sorted(new_query_ids),
            "AUTO_TERMINAL_RESULT_SCOPE_MISMATCH")

    analysis_rows = driver.controller.read_records(
        root / driver.controller.ARCHIVE_AUDITOR_SESSION_LEDGER)
    dispatch_rows = {row.get("session_id", row.get("attempt_id")): row
                     for row in analysis_rows if row.get("record_type") == "DISPATCH"}
    terminal_rows = {row.get("session_id", row.get("attempt_id")): row
                     for row in analysis_rows if row.get("record_type") in ("OUTCOME", "RESOLUTION")}
    refs = []
    covered_queries: set[str] = set()
    for item in result["sessions"]:
        sid = item["session_id"]
        require(sid in new_session_ids and sid in terminal_rows, "AUTO_TERMINAL_SESSION_OUTSIDE_BATCH")
        saved = _read_bound_json(root, item["proof_path"], item["proof_sha256"])
        require(saved.get("status") == "AUTO_TERMINAL_SESSION_AUDITED"
                and saved.get("session_id") == sid
                and saved.get("query_ids") == item.get("query_ids")
                and saved.get("ledger_writes_performed") == 0
                and saved.get("worker_invocations") == 0
                and saved.get("lambda_invocations") == 0,
                "AUTO_TERMINAL_SESSION_PROOF_BINDING_INVALID")
        compatibility = item.get("compatibility_validation_material")
        require(isinstance(compatibility, dict)
                and compatibility == saved.get("compatibility_validation_material"),
                "AUTO_TERMINAL_COMPATIBILITY_PROOF_MISSING_OR_CHANGED")
        referenced = validate_scope(root, dispatch_rows[sid], terminal_rows[sid],
                                    compatibility, sid, new_query_ids)
        require(not (covered_queries & referenced), "QUERY_REFERENCED_BY_MULTIPLE_SESSIONS")
        covered_queries.update(referenced)
        refs.append({"session_id": sid,
            "terminal_row_sha256": compatibility["terminal_row_sha256"],
            "dispatch_row_sha256": compatibility["dispatch_row_sha256"],
            "audit_proof_path": item["proof_path"],
            "audit_proof_sha256": item["proof_sha256"],
            "query_ids": sorted(referenced),
            "full_get_objects": item["full_get_object_count"],
            "full_get_bytes": item["full_get_bytes"]})
    require(covered_queries == new_query_ids, "AUTO_TERMINAL_QUERY_COVERAGE_MISMATCH")
    return {"sessions": refs, "preflight_actions": preflight["record"]["actions"],
        "audit_actions": applied["record"]["actions"],
        "preflight_command": preflight["record"], "audit_command": applied["record"],
        "audit_result": result,
        "ledger_writes_performed": 0, "next_phase_started": False}
