from __future__ import annotations

import hashlib
import json
import os
import stat
from pathlib import Path, PurePosixPath

CONTRACT_PATH = "python/fresh_qualification_budget_contract.json"
CONTRACT_SHA256 = "4eea9339539988c3d8686013033f0a9cb2828c9f233324bff1deb1e6cfb8b19f"
APPROVAL_PATH = "python/fresh_qualification_budget_approval.json"
APPROVAL_SHA256 = "35ce8a644352cf922980b3e88b00e25d0ff3427817563af80ccebb32842c5261"
CAMPAIGN_ID = "lambda-granular-v3-capture-r10"
GLOBAL_ATTEMPT_CEILING = 15584
MAX_DOCUMENT_BYTES = 4 * 1024 * 1024
MAX_LEDGER_BYTES = 4 * 1024 * 1024 * 1024
MAX_LEDGER_LINE_BYTES = 16 * 1024 * 1024
MAX_ATTEMPT_ID_CHARS = 128
CHUNK_BYTES = 1024 * 1024

EXPECTED_BASE = {
    "readiness": 231, "stress": 51, "calibration": 634, "overhead": 2291,
    "auxiliary": 992, "discovery": 3840, "confirmation": 3840, "reserve": 3840, "faults": 16,
}
EXPECTED_NEW = {
    "readiness": 231, "stress": 69, "calibration": 899, "overhead": 2291,
    "auxiliary": 992, "discovery": 3840, "confirmation": 3840, "reserve": 3840, "faults": 16,
}
EXPECTED_BLOCK_SPECS = {
    "readiness": {"cells": 40, "cap": 2},
    "stress": {"cells": 16, "cap": 2},
    "calibration": {"cells": 48, "cap": 8},
    "overhead": {"cells": 320, "cap": 8},
    "auxiliary": {"cells": 124, "cap": 8},
    "discovery": {"cells": 160, "cap": 24},
    "confirmation": {"cells": 160, "cap": 24},
    "reserve": {"cells": 160, "cap": 24},
    "faults": {"cells": 16, "cap": 1},
}
Q6_CAP_APPROVAL_PATH = "Q/q6-sf10-m3072-n2-off-cap-proposal-20261114-v1/owner-approval-v1.json"
Q6_CAP_APPROVAL_SHA256 = "e4db0a8062b7e9a1103f53292a72570b52154c3c734382ac31f15aa2c7cbe8db"
Q6_CAP_PROPOSAL_PATH = "Q/q6-sf10-m3072-n2-off-cap-proposal-20261114-v1/proposal-v1.json"
Q6_CAP_PROPOSAL_SHA256 = "7e96de73c5249aa46d093eccea71770b708e6a87cbc0aca4298ffa99407618ab"
Q6_CAP_CELL = "Q6-sf10-m3072-n2-off"

OVERHEAD_APPROVED_CELLS = ("Q3-sf2-m1769-n1-off", "Q3-sf5-m1769-n2-off")


class BudgetPolicyError(ValueError):
    pass


def _need(condition, code):
    if not condition:
        raise BudgetPolicyError(code)


def _canonical_parts(value):
    _need(isinstance(value, str) and value and "\\" not in value, "BUDGET_PATH_INVALID")
    path = PurePosixPath(value)
    _need(not path.is_absolute() and path.as_posix() == value
          and all(part not in ("", ".", "..") for part in path.parts),
          "BUDGET_PATH_NOT_CANONICAL_RELATIVE")
    _need(not any(part.casefold() in {"reserve", "sealed-reserve"} for part in path.parts),
          "BUDGET_PATH_RESERVED_COMPONENT")
    return path.parts


def _regular_bytes(root, relative, limit=MAX_DOCUMENT_BYTES):
    root = Path(root).resolve(strict=True)
    path = root
    for part in _canonical_parts(relative):
        path = path / part
        _need(not path.is_symlink(), "BUDGET_INPUT_SYMLINK:" + relative)
    try:
        fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
    except FileNotFoundError:
        raise BudgetPolicyError("BUDGET_INPUT_MISSING:" + relative) from None
    try:
        before = os.fstat(fd)
        _need(stat.S_ISREG(before.st_mode) and before.st_size <= limit,
              "BUDGET_INPUT_TYPE_OR_SIZE:" + relative)
        raw = bytearray()
        while True:
            chunk = os.read(fd, min(CHUNK_BYTES, limit + 1 - len(raw)))
            if not chunk:
                break
            raw.extend(chunk)
            _need(len(raw) <= limit, "BUDGET_INPUT_SIZE_LIMIT:" + relative)
        after = os.fstat(fd)
        _need((before.st_dev, before.st_ino, before.st_mode, before.st_size,
               before.st_mtime_ns, before.st_ctime_ns)
              == (after.st_dev, after.st_ino, after.st_mode, after.st_size,
                  after.st_mtime_ns, after.st_ctime_ns)
              and len(raw) == before.st_size, "BUDGET_INPUT_CHANGED_DURING_READ:" + relative)
        return bytes(raw)
    finally:
        os.close(fd)


def _unique_pairs(pairs):
    result = {}
    for key, value in pairs:
        _need(key not in result, "BUDGET_JSON_DUPLICATE_KEY")
        result[key] = value
    return result


def _decode_json(raw, code):
    try:
        return json.loads(raw, object_pairs_hook=_unique_pairs)
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise BudgetPolicyError(code) from None


def _approved_overhead_caps(root):
    """Combine exact owner-approved absolute caps without refunding any dispatch."""
    from q18_crash_recovery import approved_caps as q18_caps
    caps = q18_caps(root)
    approval_path = Path(root) / Q6_CAP_APPROVAL_PATH
    if not approval_path.exists() and not approval_path.is_symlink():
        return caps
    raw = _regular_bytes(root, Q6_CAP_APPROVAL_PATH)
    _need(hashlib.sha256(raw).hexdigest() == Q6_CAP_APPROVAL_SHA256,
          "BUDGET_Q6_CAP_APPROVAL_HASH_MISMATCH")
    approval = _decode_json(raw, "BUDGET_Q6_CAP_APPROVAL_INVALID")
    proposal_raw = _regular_bytes(root, Q6_CAP_PROPOSAL_PATH)
    _need(hashlib.sha256(proposal_raw).hexdigest() == Q6_CAP_PROPOSAL_SHA256,
          "BUDGET_Q6_CAP_PROPOSAL_HASH_MISMATCH")
    expected = {
        "status": "OWNER_APPROVED_PENDING_NATURAL_STOPPED_BOUNDARY_IMPLEMENTATION",
        "campaign_id": CAMPAIGN_ID, "block": "overhead", "cell_id": Q6_CAP_CELL,
        "previous_cap": 8, "approved_cap": 12, "additional_attempts_maximum": 4,
        "proposal_path": Q6_CAP_PROPOSAL_PATH, "proposal_sha256": Q6_CAP_PROPOSAL_SHA256,
        "all_previous_attempts_remain_charged": True,
        "excluded_d76844c5_not_promoted_or_reinvoked": True,
        "shared_overhead_ceiling": 2291, "global_ceiling": GLOBAL_ATTEMPT_CEILING,
        "other_cell_limits_unchanged": True, "no_automatic_future_exceptions": True,
        "admission_gates_bypassed": False, "reserve_accessed": False,
    }
    _need(all(type(approval.get(key)) is type(value) and approval[key] == value
              for key, value in expected.items()), "BUDGET_Q6_CAP_APPROVAL_SCOPE_CHANGED")
    caps[Q6_CAP_CELL] = 12
    return caps


def _load_documents(root):
    contract_raw = _regular_bytes(root, CONTRACT_PATH)
    _need(hashlib.sha256(contract_raw).hexdigest() == CONTRACT_SHA256,
          "BUDGET_CONTRACT_HASH_MISMATCH")
    contract = _decode_json(contract_raw, "BUDGET_CONTRACT_JSON_INVALID")
    _need(isinstance(contract, dict)
          and contract.get("schema") == "fresh-qualification-budget-contract-v1"
          and contract.get("status") == "USER_APPROVED_BUDGET_OVERLAY_NOT_CAMPAIGN_ADMISSION"
          and contract.get("campaign_id") == CAMPAIGN_ID
          and type(contract.get("global_attempt_ceiling")) is int
          and contract["global_attempt_ceiling"] == GLOBAL_ATTEMPT_CEILING
          and contract.get("base_allocations") == EXPECTED_BASE
          and contract.get("new_allocations") == EXPECTED_NEW
          and contract.get("block_specs") == EXPECTED_BLOCK_SPECS
          and contract.get("shared_deltas") == {"stress": 18, "calibration": 265, "overhead": 0}
          and contract.get("preservation") == {
              "historical_dispatches_refunded": False,
              "other_allocations_changed": False,
              "readiness_changed": False,
              "campaign_admission": False,
          }, "BUDGET_CONTRACT_SCOPE_INVALID")
    _need(contract.get("approval") == {"path": APPROVAL_PATH, "sha256": APPROVAL_SHA256},
          "BUDGET_APPROVAL_REFERENCE_INVALID")
    approval_raw = _regular_bytes(root, APPROVAL_PATH)
    _need(hashlib.sha256(approval_raw).hexdigest() == APPROVAL_SHA256,
          "BUDGET_APPROVAL_HASH_MISMATCH")
    approval = _decode_json(approval_raw, "BUDGET_APPROVAL_JSON_INVALID")
    expected = {
        "schema": "fresh-qualification-budget-approval-v1",
        "status": "USER_APPROVED",
        "campaign_id": CAMPAIGN_ID,
        "global_attempt_ceiling": GLOBAL_ATTEMPT_CEILING,
        "approvals": [
            {
                "call_id": "call_f6abbb577dcd4185a93ff7f4a5a6c625",
                "response": "Approve both; keep global ceiling unchanged",
                "scope": {
                    "shared_allocations": {
                        "stress": {"before": 51, "after": 69},
                        "calibration": {"before": 634, "after": 899},
                        "overhead": {"before": 2291, "after": 2291},
                    },
                    "per_cell_new_attempts": {
                        "stress": {"cells": 16, "additional_per_cell": 2},
                        "calibration": {"cells": 48, "additional_per_cell": 8},
                    },
                    "readiness_allocation_unchanged": 231,
                    "global_attempt_ceiling_unchanged": True,
                    "historical_dispatches_refunded": False,
                },
            },
            {
                "call_id": "call_3abc2a768d774f5f9b1243688277fe86",
                "response": "Approve these two per-cell extensions",
                "scope": {
                    "block": "overhead",
                    "cells": list(OVERHEAD_APPROVED_CELLS),
                    "additional_per_cell": 8,
                    "shared_overhead_allocation_unchanged": 2291,
                },
            },
        ],
        "claims": {"main_campaign_admission": False, "campaign_dispatch_authorization": False},
    }
    _need(approval == expected, "BUDGET_APPROVAL_SCOPE_INVALID")
    return contract


def _validate_config(config):
    _need(isinstance(config, dict) and config.get("campaign_id") == CAMPAIGN_ID,
          "BUDGET_CAMPAIGN_ID_MISMATCH")
    _need(type(config.get("attempt_ceiling")) is int
          and config["attempt_ceiling"] == GLOBAL_ATTEMPT_CEILING,
          "BUDGET_GLOBAL_CEILING_CHANGED")
    blocks = config.get("blocks")
    _need(isinstance(blocks, dict) and set(blocks) == set(EXPECTED_BLOCK_SPECS),
          "BUDGET_BLOCK_SET_CHANGED")
    for name, expected in EXPECTED_BLOCK_SPECS.items():
        row = blocks.get(name)
        _need(isinstance(row, dict) and type(row.get("cells")) is int
              and type(row.get("cap")) is int
              and row["cells"] == expected["cells"] and row["cap"] == expected["cap"],
              "BUDGET_BLOCK_CONFIGURATION_CHANGED:" + name)


def _parse_line(line, block, order_ids, dispatches, terminals, counts, cell_caps):
    _need(line.endswith(b"\n"), "BUDGET_LEDGER_TORN_LINE:" + block)
    try:
        row = json.loads(line)
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise BudgetPolicyError("BUDGET_LEDGER_JSON_INVALID:" + block) from None
    _need(isinstance(row, dict), "BUDGET_LEDGER_ROW_NOT_OBJECT:" + block)
    kind = row.get("record_type")
    aid = row.get("attempt_id")
    cell = row.get("cell_id")
    _need(row.get("block") == block and isinstance(aid, str) and aid
          and len(aid) <= MAX_ATTEMPT_ID_CHARS
          and isinstance(cell, str) and cell in order_ids,
          "BUDGET_LEDGER_ROW_IDENTITY_INVALID:" + block)
    if kind == "DISPATCH":
        _need(aid not in dispatches and aid not in terminals,
              "BUDGET_LEDGER_DUPLICATE_DISPATCH:" + block)
        _need(counts.get(cell, 0) < cell_caps[cell],
              "BUDGET_CELL_CAP_EXCEEDED:" + block + ":" + cell)
        _need(isinstance(row.get("request_path"), str)
              and isinstance(row.get("request_sha256"), str)
              and len(row["request_sha256"]) == 64
              and all(ch in "0123456789abcdef" for ch in row["request_sha256"]),
              "BUDGET_LEDGER_DISPATCH_SHAPE_INVALID:" + block)
        dispatches[aid] = cell
        counts[cell] = counts.get(cell, 0) + 1
        return kind, cell
    _need(kind in ("OUTCOME", "RESOLUTION"), "BUDGET_LEDGER_RECORD_TYPE_INVALID:" + block)
    _need(aid in dispatches and dispatches[aid] == cell and aid not in terminals,
          "BUDGET_LEDGER_TERMINAL_IDENTITY_INVALID:" + block)
    terminals.add(aid)
    return kind, cell


def _effective_scan_caps(root, block, descriptor, order_ids, config=None):
    approved = set(descriptor["approved_cells"])
    baseline = descriptor["baseline_dispatches_by_cell"]
    caps = {cell: (baseline.get(cell, 0) + descriptor["additional_per_cell"]
                   if cell in approved else descriptor["block_local_cap"])
            for cell in order_ids}
    if block == "overhead":
        caps.update(_approved_overhead_caps(root))
        from q6_cap16_extension import apply_q6_cap16, BASE
        decision = Path(root) / (BASE + 'owner-q6-cap16-approval.json')
        if decision.exists() or decision.is_symlink():
            _validate_config(config)
            contract = _load_documents(root)
            effective, _policy = _overlay_validated_contract_allocations(contract, contract['base_allocations'], {})
            caps = apply_q6_cap16(root, config, caps, effective_allocations=effective)
    return caps


def _scan_ledger_uncached(root, block, descriptor, order_ids, config=None):
    relative = descriptor["ledger_path"]
    path = Path(root).resolve(strict=True)
    for part in _canonical_parts(relative):
        path = path / part
        _need(not path.is_symlink(), "BUDGET_LEDGER_SYMLINK:" + block)
    try:
        fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
    except FileNotFoundError:
        raise BudgetPolicyError("BUDGET_LEDGER_MISSING:" + block) from None
    try:
        before = os.fstat(fd)
        prefix_limit = descriptor["baseline_prefix_bytes"]
        _need(stat.S_ISREG(before.st_mode) and before.st_size <= MAX_LEDGER_BYTES
              and before.st_size >= prefix_limit,
              "BUDGET_LEDGER_SIZE_INVALID:" + block)
        prefix_hash = hashlib.sha256()
        prefix_dispatches = {}
        prefix_counts = {}
        prefix_terminals = set()
        dispatches = {}
        terminals = set()
        counts = {}
        cell_caps = _effective_scan_caps(root, block, descriptor, order_ids, config=config)
        total = rows = 0
        with os.fdopen(fd, "rb", closefd=False) as stream:
            while True:
                line = stream.readline(MAX_LEDGER_LINE_BYTES + 1)
                if not line:
                    break
                _need(len(line) <= MAX_LEDGER_LINE_BYTES and line.endswith(b"\n"),
                      "BUDGET_LEDGER_LINE_INVALID:" + block)
                old_total = total
                total += len(line)
                _need(total <= MAX_LEDGER_BYTES, "BUDGET_LEDGER_SIZE_LIMIT:" + block)
                kind, cell = _parse_line(
                    line, block, order_ids, dispatches, terminals, counts, cell_caps)
                row = json.loads(line)
                aid = row["attempt_id"]
                rows += 1
                if old_total < prefix_limit:
                    _need(total <= prefix_limit, "BUDGET_BASELINE_PREFIX_NOT_LINE_BOUNDARY:" + block)
                    prefix_hash.update(line)
                    if kind == "DISPATCH":
                        prefix_dispatches[aid] = cell
                        prefix_counts[cell] = prefix_counts.get(cell, 0) + 1
                    else:
                        prefix_terminals.add(aid)
        after = os.fstat(fd)
        _need((before.st_dev, before.st_ino, before.st_mode, before.st_size,
               before.st_mtime_ns, before.st_ctime_ns)
              == (after.st_dev, after.st_ino, after.st_mode, after.st_size,
                  after.st_mtime_ns, after.st_ctime_ns)
              and total == before.st_size,
              "BUDGET_LEDGER_CHANGED_DURING_READ:" + block)
    finally:
        os.close(fd)
    _need(total >= prefix_limit and prefix_hash.hexdigest() == descriptor["baseline_prefix_sha256"],
          "BUDGET_LEDGER_BASELINE_PREFIX_MISMATCH:" + block)
    _need(rows >= descriptor["baseline_row_count"]
          and sum(prefix_counts.values()) == descriptor["baseline_dispatch_count"]
          and prefix_counts == descriptor["baseline_dispatches_by_cell"],
          "BUDGET_LEDGER_BASELINE_COUNTS_MISMATCH:" + block)
    _need(set(prefix_dispatches) == prefix_terminals, "BUDGET_BASELINE_LEDGER_PENDING:" + block)
    return {"identity": (before.st_dev, before.st_ino), "size": total,
            "dispatches": dispatches, "terminals": terminals, "counts": counts}


_PROCESS_SCAN_CACHE = {}


def _scan_ledger(root, block, descriptor, order_ids, config=None):
    # Cache is never authority: validate cap documents and rehash old bytes each call.
    _need(block in {"stress", "calibration", "overhead"}
          and descriptor.get("ledger_path") == f"evidence/raw/{block}.jsonl",
          "BUDGET_SCAN_SCOPE")
    root = Path(root).resolve(strict=True)
    caps = _effective_scan_caps(root, block, descriptor, order_ids, config=config)
    key = (str(root), block, json.dumps(descriptor, sort_keys=True, allow_nan=False),
           tuple(sorted(order_ids)), json.dumps(caps, sort_keys=True, allow_nan=False))
    path = root
    for part in _canonical_parts(descriptor["ledger_path"]):
        path = path / part
        _need(not path.is_symlink(), "BUDGET_LEDGER_SYMLINK:" + block)
    try:
        fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
    except FileNotFoundError:
        raise BudgetPolicyError("BUDGET_LEDGER_MISSING:" + block) from None
    def stamp(value):
        return (value.st_dev, value.st_ino, value.st_mode, value.st_size,
                value.st_mtime_ns, value.st_ctime_ns)
    try:
        before = os.fstat(fd)
        _need(stat.S_ISREG(before.st_mode) and before.st_size <= MAX_LEDGER_BYTES,
              "BUDGET_LEDGER_SIZE_INVALID:" + block)
        cached = _PROCESS_SCAN_CACHE.get(key)
        if cached is None:
            result = _scan_ledger_uncached(root, block, descriptor, order_ids, config=config)
            _need(result["identity"] == (before.st_dev, before.st_ino)
                  and result["size"] == before.st_size, "BUDGET_LEDGER_CHANGED_DURING_READ:" + block)
            full = hashlib.sha256()
            with os.fdopen(fd, "rb", closefd=False) as stream:
                while chunk := stream.read(CHUNK_BYTES):
                    full.update(chunk)
        else:
            previous = cached["result"]
            _need(before.st_size >= previous["size"], "BUDGET_LEDGER_SIZE_REGRESSED:" + block)
            full = hashlib.sha256()
            result = {"identity": (before.st_dev, before.st_ino), "size": before.st_size,
                      "dispatches": dict(previous["dispatches"]),
                      "terminals": set(previous["terminals"]), "counts": dict(previous["counts"])}
            with os.fdopen(fd, "rb", closefd=False) as stream:
                remaining = previous["size"]
                while remaining:
                    chunk = stream.read(min(CHUNK_BYTES, remaining))
                    _need(bool(chunk), "BUDGET_LEDGER_VALIDATED_PREFIX_CHANGED:" + block)
                    full.update(chunk); remaining -= len(chunk)
                _need(full.hexdigest() == cached["sha256"], "BUDGET_LEDGER_VALIDATED_PREFIX_CHANGED:" + block)
                total = previous["size"]
                while line := stream.readline(MAX_LEDGER_LINE_BYTES + 1):
                    _need(len(line) <= MAX_LEDGER_LINE_BYTES and line.endswith(b"\n"),
                          "BUDGET_LEDGER_LINE_INVALID:" + block)
                    total += len(line)
                    _need(total <= MAX_LEDGER_BYTES, "BUDGET_LEDGER_SIZE_LIMIT:" + block)
                    _parse_line(line, block, order_ids, result["dispatches"],
                                result["terminals"], result["counts"], caps)
                    full.update(line)
                _need(total == before.st_size, "BUDGET_LEDGER_CHANGED_DURING_READ:" + block)
        _need(stamp(before) == stamp(os.fstat(fd)), "BUDGET_LEDGER_CHANGED_DURING_READ:" + block)
        for cell in order_ids:
            _need(result["counts"].get(cell, 0) <= caps[cell], "BUDGET_CELL_CAP_EXCEEDED:" + block + ":" + cell)
        # The authoritative pathname must still name the descriptor we read.
        check_path = root
        for part in _canonical_parts(descriptor["ledger_path"]):
            check_path = check_path / part
            _need(not check_path.is_symlink(), "BUDGET_LEDGER_SYMLINK:" + block)
        check_fd = os.open(check_path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
        try:
            _need(stamp(before) == stamp(os.fstat(check_fd)), "BUDGET_LEDGER_AUTHORITATIVE_PATH_CHANGED:" + block)
        finally:
            os.close(check_fd)
        saved = {"identity": result["identity"], "size": result["size"],
                 "dispatches": dict(result["dispatches"]), "terminals": set(result["terminals"]),
                 "counts": dict(result["counts"])}
        if len(_PROCESS_SCAN_CACHE) >= 16 and key not in _PROCESS_SCAN_CACHE:
            _PROCESS_SCAN_CACHE.pop(next(iter(_PROCESS_SCAN_CACHE)))
        _PROCESS_SCAN_CACHE[key] = {"result": saved, "sha256": full.hexdigest()}
        return result
    finally:
        os.close(fd)


def _validate_ledgers(root, contract, config=None):
    root = Path(root).resolve(strict=True)
    descriptors = contract.get("ledger_baselines")
    _need(isinstance(descriptors, dict)
          and set(descriptors) == {"stress", "calibration", "overhead"},
          "BUDGET_LEDGER_CONTRACT_SET_INVALID")
    state = {}
    for block, descriptor in descriptors.items():
        _need(isinstance(descriptor, dict)
              and descriptor.get("ledger_path") == f"evidence/raw/{block}.jsonl"
              and descriptor.get("order_path") == f"evidence/orders/{block}.json",
              "BUDGET_LEDGER_PATH_INVALID:" + block)
        order_raw = _regular_bytes(root, descriptor["order_path"])
        _need(hashlib.sha256(order_raw).hexdigest() == descriptor.get("order_sha256"),
              "BUDGET_ORDER_HASH_MISMATCH:" + block)
        order = _decode_json(order_raw, "BUDGET_ORDER_JSON_INVALID:" + block)
        _need(isinstance(order, list) and len(order) == descriptor.get("order_cell_count")
              and all(isinstance(row, dict) and isinstance(row.get("cell_id"), str) for row in order),
              "BUDGET_ORDER_SHAPE_INVALID:" + block)
        order_ids = [row["cell_id"] for row in order]
        _need(len(order_ids) == len(set(order_ids)), "BUDGET_ORDER_DUPLICATE_CELL:" + block)
        approved = descriptor.get("approved_cells")
        _need(isinstance(approved, list) and approved
              and len(approved) == len(set(approved))
              and set(approved).issubset(set(order_ids)),
              "BUDGET_APPROVED_CELL_SET_INVALID:" + block)
        if block in ("stress", "calibration"):
            _need(set(approved) == set(order_ids), "BUDGET_ALL_CELLS_MUST_BE_INCLUDED:" + block)
        else:
            _need(tuple(approved) == OVERHEAD_APPROVED_CELLS,
                  "BUDGET_OVERHEAD_APPROVED_CELL_SCOPE_INVALID")
        scanned = _scan_ledger(root, block, descriptor, set(order_ids), config=config)
        _need(scanned["counts"] == descriptor["baseline_dispatches_by_cell"]
              or all(scanned["counts"].get(cell, 0)
                     >= descriptor["baseline_dispatches_by_cell"].get(cell, 0)
                     for cell in order_ids),
              "BUDGET_LEDGER_DISPATCH_COUNT_ROLLBACK:" + block)
        effective_caps = _effective_scan_caps(root, block, descriptor, set(order_ids), config=config)
        for cell in order_ids:
            _need(scanned["counts"].get(cell, 0) <= effective_caps[cell],
                  "BUDGET_CELL_CAP_EXCEEDED:" + block + ":" + cell)
        state[block] = scanned
    return state

def _validate(root, config):
    _validate_config(config)
    contract = _load_documents(root)
    ledgers = _validate_ledgers(root, contract, config=config)
    return contract, ledgers


def overlay_allocations(root, config, allocations, policy):
    """Apply only the approved shared stress/calibration deltas; never admit the campaign."""
    contract, _ledgers = _validate(root, config)
    return _overlay_validated_contract_allocations(contract, allocations, policy)


def _overlay_validated_contract_allocations(contract, allocations, policy):
    _need(isinstance(allocations, dict) and all(type(value) is int for value in allocations.values())
          and allocations == contract["base_allocations"], "BUDGET_BASE_ALLOCATIONS_MISMATCH")
    _need(isinstance(policy, dict), "BUDGET_POLICY_METADATA_NOT_OBJECT")
    updated = dict(allocations)
    updated["stress"] = 69
    updated["calibration"] = 899
    metadata = dict(policy)
    metadata["allocation_sum"] = sum(updated.values())
    metadata["local_cell_caps_unchanged"] = False
    metadata["preserveglobal_ceiling_dominates"] = True
    metadata["fresh_qualification_budget_overlay"] = {
        "status": "USER_APPROVED_BUDGET_OVERLAY_NOT_CAMPAIGN_ADMISSION",
        "contract_sha256": CONTRACT_SHA256,
        "approval_sha256": APPROVAL_SHA256,
        "shared_allocations_before": {
            "readiness": 231, "stress": 51, "calibration": 634, "overhead": 2291,
        },
        "shared_allocations_after": {
            "readiness": 231, "stress": 69, "calibration": 899, "overhead": 2291,
        },
        "shared_deltas": {"stress": 18, "calibration": 265, "overhead": 0},
        "global_attempt_ceiling": GLOBAL_ATTEMPT_CEILING,
        "historical_dispatches_refunded": False,
        "other_allocations_changed": False,
        "campaign_admission": False,
    }
    return updated, metadata


def recovery_effective_allocations(root, config):
    # Use the same validated overlay as normal shared allocation accounting.
    contract = _load_documents(root)
    effective, _policy = overlay_allocations(root, config, contract['base_allocations'], {})
    return effective


def approved_cell_caps(root, config):
    """Return only approved absolute cell caps; non-target cells retain their existing limits."""
    contract, _ledgers = _validate(root, config)
    caps = {
        block: {
            cell: contract["ledger_baselines"][block]["baseline_dispatches_by_cell"].get(cell, 0)
                 + contract["ledger_baselines"][block]["additional_per_cell"]
            for cell in contract["ledger_baselines"][block]["approved_cells"]
        }
        for block in ("stress", "calibration", "overhead")
    }
    caps["overhead"].update(_approved_overhead_caps(root))
    from q6_cap16_extension import apply_q6_cap16, BASE
    decision = Path(root) / (BASE + 'owner-q6-cap16-approval.json')
    if decision.exists() or decision.is_symlink():
        effective = recovery_effective_allocations(root, config)
        caps['overhead'] = apply_q6_cap16(root, config, caps['overhead'], effective_allocations=effective)
    return caps


def clear_process_cache_for_tests():
    """Clear process-local counts; every validation still rehashes prior bytes."""
    _PROCESS_SCAN_CACHE.clear()
