"""Derive, prevalidate, and exclusively publish a real faults capture binding.

This helper has no campaign import. The caller passes the already-loaded
campaign module/API and the source-pinned file-backed fault evaluator. It never
creates or changes gates, dispatches, records, or claims qualification.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import tempfile
from typing import Any


CAMPAIGN_ID = "lambda-granular-v3-capture-r10"
BLOCK = "faults"
HEX_SHA256 = re.compile(r"^[0-9a-f]{64}$")
MAX_GATE_BYTES = 4 * 1024 * 1024
MAX_REQUEST_BYTES = 1024 * 1024
MAX_INDEX_BYTES = 32 * 1024 * 1024
MAX_TIMING_FILE_BYTES = 4 * 1024 * 1024


class FaultBindingError(ValueError):
    pass


def need(condition: bool, code: str) -> None:
    if not condition:
        raise FaultBindingError(code)


def sha_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _safe_path(root: Path, relative: str, *, must_exist: bool = True) -> Path:
    rel = PurePosixPath(relative)
    need(isinstance(relative, str) and relative and not rel.is_absolute() and ".." not in rel.parts,
         "FAULT_BINDING_PATH_INVALID")
    current = root
    for part in rel.parts:
        current = current / part
        need(not current.is_symlink(), "FAULT_BINDING_SYMLINK")
    try:
        current.resolve(strict=must_exist).relative_to(root.resolve())
    except (OSError, ValueError):
        raise FaultBindingError("FAULT_BINDING_PATH_MISSING_OR_ESCAPES_ROOT") from None
    return current


def _read_bytes(root: Path, relative: str, limit: int) -> bytes:
    path = _safe_path(root, relative)
    st = path.stat()
    need(path.is_file() and st.st_size <= limit, "FAULT_BINDING_FILE_SIZE_OR_TYPE")
    raw = path.read_bytes()
    need(len(raw) == st.st_size and len(raw) <= limit, "FAULT_BINDING_FILE_CHANGED_DURING_READ")
    return raw


def _ref(root: Path, relative: str, limit: int) -> dict[str, Any]:
    raw = _read_bytes(root, relative, limit)
    return {"path": relative, "bytes": len(raw), "sha256": sha_bytes(raw)}


def _json(root: Path, relative: str, limit: int) -> tuple[dict | list, bytes]:
    raw = _read_bytes(root, relative, limit)
    try:
        value = json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise FaultBindingError("FAULT_BINDING_JSON_INVALID") from None
    need(isinstance(value, (dict, list)), "FAULT_BINDING_JSON_SHAPE")
    return value, raw


def _load_gate_receipt(root: Path, gate: dict) -> dict:
    need(isinstance(gate, dict), "FAULT_GATE_RECORD_REQUIRED")
    receipt_path = gate.get("receipt_path")
    receipt_ref = _ref(root, receipt_path, MAX_GATE_BYTES)
    need(receipt_ref["sha256"] == gate.get("receipt_sha256"), "FAULT_GATE_RECEIPT_HASH_CHANGED")
    receipt, _ = _json(root, receipt_path, MAX_GATE_BYTES)
    need(isinstance(receipt, dict) and receipt.get("status") == "SUCCEEDED" and
         receipt.get("exit_code") == 0, "FAULT_GATE_TERMINAL_NOT_SUCCESSFUL")
    sealed = receipt.get("sealed_receipt")
    if sealed is not None:
        need(isinstance(sealed, dict), "FAULT_GATE_SEALED_REF_INVALID")
        sealed_ref = _ref(root, sealed.get("path"), MAX_GATE_BYTES)
        need(sealed_ref["sha256"] == sealed.get("sha256"), "FAULT_GATE_SEALED_RECEIPT_CHANGED")
        receipt, _ = _json(root, sealed["path"], MAX_GATE_BYTES)
        need(isinstance(receipt, dict) and receipt.get("status") == "SUCCEEDED" and
             receipt.get("exit_code") == 0, "FAULT_GATE_SEALED_TERMINAL_NOT_SUCCESSFUL")
    return receipt


def _verify_platform_gate(root: Path, gate: dict, current_binding: dict, expected_attempt_ids: list[str]) -> dict:
    need(gate.get("name") == "platform-faults", "FAULT_PLATFORM_GATE_NAME")
    need(gate.get("ledger_binding") == current_binding and
         current_binding.get("terminal_full_block") is True,
         "FAULT_PLATFORM_GATE_LEDGER_BINDING_MISMATCH")
    receipt = _load_gate_receipt(root, gate)
    result = receipt.get("result")
    need(isinstance(result, dict) and result.get("platform_gate_eligible") is True and
         result.get("block") == BLOCK and result.get("ledger_binding") == current_binding,
         "FAULT_PLATFORM_GATE_RESULT_NOT_COMPLETE")
    outputs = receipt.get("outputs")
    need(isinstance(outputs, list), "FAULT_PLATFORM_GATE_OUTPUTS_MISSING")
    indexes = []
    for output in outputs:
        need(isinstance(output, dict), "FAULT_PLATFORM_GATE_OUTPUT_ROW")
        path = output.get("path")
        if isinstance(path, str) and path.startswith("evidence/platform/faults/") and path.endswith("/index.json"):
            ref = _ref(root, path, MAX_INDEX_BYTES)
            need(ref["bytes"] == output.get("bytes") and ref["sha256"] == output.get("sha256"),
                 "FAULT_PLATFORM_INDEX_OUTPUT_CHANGED")
            indexes.append(ref)
    need(len(indexes) == 1, "FAULT_PLATFORM_GATE_INDEX_OUTPUT_NOT_UNIQUE")
    index_ref = indexes[0]
    parts = PurePosixPath(index_ref["path"]).parts
    need(len(parts) == 5 and parts[:3] == ("evidence", "platform", "faults") and
         parts[4] == "index.json" and bool(parts[3]), "FAULT_PLATFORM_INDEX_PATH_INVALID")
    index, _ = _json(root, index_ref["path"], MAX_INDEX_BYTES)
    need(isinstance(index, dict) and index.get("schema_version") == 3 and
         index.get("block") == BLOCK and index.get("capture_id") == parts[3] and
         index.get("ledger_binding") == current_binding and
         index.get("ledger_stable") is True and index.get("collection_complete") is True and
         index.get("current_cohort_platform_complete") is True and
         index.get("current_cohort_runtime_done_complete") is True and
         index.get("current_missing_runtime_done_attempts") == [],
         "FAULT_PLATFORM_INDEX_NOT_TERMINAL_CURRENT_CAPTURE")
    need(index.get("current_cohort_attempt_ids") == sorted(expected_attempt_ids),
         "FAULT_PLATFORM_CURRENT_COHORT_ATTEMPT_SET_MISMATCH")
    need(index.get("historical_reviewed_attempt_ids") == [],
         "FAULT_PLATFORM_HISTORICAL_COHORT_NOT_EMPTY")
    need(index.get("historical_missing_runtime_done_attempts") == [],
         "FAULT_PLATFORM_HISTORICAL_RUNTIME_DONE_MISSING")
    return index_ref


def _verify_order(root: Path, fault_module: Any, campaign_api: Any) -> tuple[list[dict], dict]:
    relative, expected_sha = fault_module.ORDER_REF
    order, raw = _json(root, relative, fault_module.MAX_ORDER_BYTES)
    need(isinstance(order, list) and sha_bytes(raw) == expected_sha,
         "FAULT_CONFIGURED_ORDER_BYTES_CHANGED")
    config = campaign_api.configuration(root)
    configured = campaign_api.cells(config, BLOCK)
    need(order == configured and len(order) == 16 and
         len({row.get("cell_id") for row in order if isinstance(row, dict)}) == 16,
         "FAULT_CONFIGURED_16_CELL_ORDER_REQUIRED")
    return order, {"path": relative, "bytes": len(raw), "sha256": sha_bytes(raw)}


def _verify_request(root: Path, dispatch: dict, cell: dict) -> dict:
    attempt_id = dispatch.get("attempt_id")
    need(isinstance(attempt_id, str) and attempt_id, "FAULT_ATTEMPT_ID_REQUIRED")
    relative = f"evidence/attempts/faults/{cell['cell_id']}/{attempt_id}/request.json"
    need(dispatch.get("request_path") == relative, "FAULT_REQUEST_PATH_NOT_LEDGER_BOUND")
    request, raw = _json(root, relative, MAX_REQUEST_BYTES)
    need(isinstance(request, dict) and sha_bytes(raw) == dispatch.get("request_sha256"),
         "FAULT_REQUEST_BODY_HASH_MISMATCH")
    for key, expected in (("campaign_id", CAMPAIGN_ID), ("block", BLOCK),
                          ("attempt_id", attempt_id), ("cell_id", cell["cell_id"]),
                          ("fault_case", cell["fault_case"])):
        need(request.get(key) == expected, "FAULT_REQUEST_SUBJECT_MISMATCH:" + key)
    prefix = request.get("artifact_prefix")
    need(isinstance(prefix, str) and prefix.endswith("/" + attempt_id),
         "FAULT_REQUEST_ARTIFACT_PREFIX_MISMATCH")
    return {"path": relative, "bytes": len(raw), "sha256": sha_bytes(raw)}


def _collect_timing_files(root: Path, dispatch: dict, cell: dict, attempt_id: str,
                          fault_module: Any) -> list[dict]:
    expected_prefix = f"evidence/attempts/faults/{cell['cell_id']}/{attempt_id}/controller-timings/"
    relative = dispatch.get("controller_timing_directory")
    need(isinstance(relative, str) and relative.startswith(expected_prefix),
         "FAULT_TIMING_DIRECTORY_NOT_LEDGER_BOUND")
    timing_dir = _safe_path(root, relative)
    need(timing_dir.is_dir(), "FAULT_TIMING_DIRECTORY_MISSING")
    files = []
    total = 0
    for path in timing_dir.rglob("*"):
        need(not path.is_symlink(), "FAULT_TIMING_SYMLINK")
        if path.is_dir():
            continue
        need(path.is_file(), "FAULT_TIMING_NONREGULAR_FILE")
        item_path = path.relative_to(root).as_posix()
        ref = _ref(root, item_path, MAX_TIMING_FILE_BYTES)
        total += ref["bytes"]
        need(total <= fault_module.MAX_TIMING_BYTES_TOTAL, "FAULT_TIMING_TOTAL_CAP")
        files.append(ref)
        need(len(files) <= fault_module.MAX_RECEIPTS_PER_ATTEMPT, "FAULT_TIMING_FILE_COUNT_CAP")
    files.sort(key=lambda item: item["path"])
    need(files, "FAULT_TIMING_RECEIPTS_MISSING")
    return files


def _derive_binding(root: Path, fault_module: Any, campaign_api: Any) -> dict:
    need(fault_module.CAMPAIGN_ID == CAMPAIGN_ID, "FAULT_ACCOUNTING_SUBJECT_CHANGED")
    order, order_ref = _verify_order(root, fault_module, campaign_api)
    ledger_path = Path(campaign_api.ledger_path(root, BLOCK))
    ledger_relative = ledger_path.relative_to(root).as_posix()
    need(ledger_relative == fault_module.LEDGER_PATH, "FAULT_LEDGER_PATH_CHANGED")
    records = campaign_api.read_records(ledger_path)
    need(isinstance(records, list), "FAULT_LEDGER_RECORDS_INVALID")
    dispatches = [row for row in records if isinstance(row, dict) and row.get("record_type") == "DISPATCH"]
    outcomes = [row for row in records if isinstance(row, dict) and row.get("record_type") == "OUTCOME"]
    need(len(records) == 32 and len(dispatches) == len(outcomes) == len(order),
         "FAULT_LEDGER_MUST_HAVE_EXACTLY_16_SETTLED_PAIRS")
    need(all(row.get("record_type") in ("DISPATCH", "OUTCOME") for row in records),
         "FAULT_LEDGER_UNKNOWN_RECORD_TYPE")
    need([row.get("cell_id") for row in dispatches] == [row["cell_id"] for row in order] and
         [row.get("cell_id") for row in outcomes] == [row["cell_id"] for row in order],
         "FAULT_LEDGER_ORDER_MISMATCH")
    attempt_ids = []
    attempt_receipts = []
    for dispatch, outcome, cell in zip(dispatches, outcomes, order):
        attempt_id = dispatch.get("attempt_id")
        need(isinstance(attempt_id, str) and attempt_id and attempt_id not in attempt_ids,
             "FAULT_DISPATCH_ATTEMPT_DUPLICATE_OR_MISSING")
        attempt_ids.append(attempt_id)
        need(dispatch.get("schema_version") == 3 and dispatch.get("block") == BLOCK and
             outcome.get("schema_version") == 3 and outcome.get("block") == BLOCK and
             outcome.get("attempt_id") == attempt_id and outcome.get("cell_id") == cell["cell_id"],
             "FAULT_DISPATCH_OUTCOME_PAIR_MISMATCH")
        request_ref = _verify_request(root, dispatch, cell)
        attempt_dir = f"evidence/attempts/faults/{cell['cell_id']}/{attempt_id}/"
        artifact_index_path = f"{attempt_dir}artifact-index.json"
        need(outcome.get("artifact_index_path") == artifact_index_path,
             "FAULT_ARTIFACT_INDEX_NOT_OUTCOME_BOUND")
        artifact_index, artifact_raw = _json(root, artifact_index_path, fault_module.MAX_INDEX_BYTES)
        need(isinstance(artifact_index, dict) and isinstance(artifact_index.get("artifacts"), list) and
             len(artifact_index["artifacts"]) <= fault_module.MAX_RECEIPTS_PER_ATTEMPT,
             "FAULT_ATTEMPT_ARTIFACT_INDEX_INVALID")
        timing_files = _collect_timing_files(root, dispatch, cell, attempt_id, fault_module)
        attempt_receipts.append({
            "attempt_id": attempt_id,
            "request": request_ref,
            "artifact_index": {"path": artifact_index_path, "bytes": len(artifact_raw),
                               "sha256": sha_bytes(artifact_raw)},
            "controller_timing_files": timing_files,
        })
    ledger_ref = _ref(root, ledger_relative, fault_module.MAX_LEDGER_BYTES)
    current_binding = campaign_api.block_ledger_binding(root,
        campaign_api.configuration(root), BLOCK)
    need(isinstance(current_binding, dict) and current_binding.get("block") == BLOCK and
         current_binding.get("ledger_path") == ledger_relative and
         current_binding.get("ledger_sha256") == ledger_ref["sha256"] and
         current_binding.get("order_path") == order_ref["path"] and
         current_binding.get("order_sha256") == order_ref["sha256"] and
         current_binding.get("terminal_full_block") is True,
         "FAULT_LEDGER_NOT_TERMINAL_FULL_BLOCK")
    # Both gates are required before index acceptance. The platform gate itself
    # also checks the current ledger/order binding through campaign.require_gate.
    campaign_api.require_gate(root, "faults")
    platform_gate = campaign_api.require_gate(root, "platform-faults")
    index_ref = _verify_platform_gate(root, platform_gate, current_binding, attempt_ids)
    return {
        "schema": "expected-fault-capture-binding-v1",
        "status": "CAPTURE_EVIDENCE_BOUND",
        "campaign_id": CAMPAIGN_ID,
        "block": BLOCK,
        "refs": {"order": order_ref, "ledger": ledger_ref, "platform_index": index_ref},
        "attempt_receipts": attempt_receipts,
    }


def _durable_exclusive_publish(final_path: Path, raw: bytes) -> None:
    final_path.parent.mkdir(parents=True, exist_ok=True)
    # Check every existing parent component before creating the immutable file.
    parent = final_path.parent
    current = parent
    while current != current.parent:
        need(not current.is_symlink(), "FAULT_BINDING_OUTPUT_PARENT_SYMLINK")
        current = current.parent
    temp_fd, temp_name = tempfile.mkstemp(prefix=".fault-binding-", suffix=".tmp", dir=parent)
    temp_path = Path(temp_name)
    try:
        with os.fdopen(temp_fd, "wb") as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        try:
            os.link(temp_path, final_path)
        except FileExistsError:
            raise FaultBindingError("FAULT_BINDING_OUTPUT_ALREADY_EXISTS") from None
        dir_fd = os.open(parent, os.O_RDONLY)
        try:
            os.fsync(dir_fd)
        finally:
            os.close(dir_fd)
    finally:
        try:
            temp_path.unlink()
        except FileNotFoundError:
            pass


def materialize_fault_capture_binding(root: Path, fault_module: Any,
                                       campaign_api: Any) -> dict:
    """Create binding only from real settled evidence; exact replay is idempotent."""
    root = Path(root).resolve()
    final_rel = fault_module.BINDING_PATH
    need(final_rel == "evidence/qualification/current-expected-failure-accounting-v1/fault-capture-binding-v1.json",
         "FAULT_BINDING_DESTINATION_CHANGED")
    binding = _derive_binding(root, fault_module, campaign_api)
    raw = (json.dumps(binding, sort_keys=True, indent=2, allow_nan=False) + "\n").encode()
    need(len(raw) <= fault_module.MAX_BINDING_BYTES, "FAULT_BINDING_SIZE_CAP")
    final_path = _safe_path(root, final_rel, must_exist=False)
    if final_path.exists():
        existing = _read_bytes(root, final_rel, fault_module.MAX_BINDING_BYTES)
        need(existing == raw, "FAULT_BINDING_EXISTING_BYTES_DIFFER")
        validation = fault_module.load_fault_capture_inputs(root, final_rel)
        return {"status": "EXISTING_IDENTICAL_BINDING_REVALIDATED",
                "binding_ref": _ref(root, final_rel, fault_module.MAX_BINDING_BYTES),
                "validation_status": validation.get("status"),
                "written": False}

    # Validate the prospective exact bytes while they are still in a private
    # sibling file. The evaluator is the authority for all content cross-links.
    final_path.parent.mkdir(parents=True, exist_ok=True)
    temp_fd, temp_name = tempfile.mkstemp(prefix=".fault-binding-validation-",
                                         suffix=".json", dir=final_path.parent)
    temp_path = Path(temp_name)
    temp_rel = temp_path.relative_to(root).as_posix()
    try:
        with os.fdopen(temp_fd, "wb") as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        fault_module.load_fault_capture_inputs(root, temp_rel)
        try:
            _durable_exclusive_publish(final_path, raw)
        except FaultBindingError as exc:
            if str(exc) != "FAULT_BINDING_OUTPUT_ALREADY_EXISTS":
                raise
            existing = _read_bytes(root, final_rel, fault_module.MAX_BINDING_BYTES)
            need(existing == raw, "FAULT_BINDING_EXISTING_BYTES_DIFFER")
            validation = fault_module.load_fault_capture_inputs(root, final_rel)
            return {"status": "EXISTING_IDENTICAL_BINDING_REVALIDATED",
                    "binding_ref": _ref(root, final_rel, fault_module.MAX_BINDING_BYTES),
                    "validation_status": validation.get("status"),
                    "written": False}
    finally:
        try:
            temp_path.unlink()
        except FileNotFoundError:
            pass
    validation = fault_module.load_fault_capture_inputs(root, final_rel)
    return {"status": "CAPTURE_EVIDENCE_BOUND",
            "binding_ref": _ref(root, final_rel, fault_module.MAX_BINDING_BYTES),
            "validation_status": validation.get("status"),
            "written": True}
