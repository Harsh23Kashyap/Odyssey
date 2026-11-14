from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import stat
import sys
from pathlib import Path, PurePosixPath

POLICY_REL = "python/current_generation_archive_auditor_policy.json"
POLICY_SHA256 = "16604ad42ef9dd472b0d4fe2a60d491b9f1dee67650317e8d67b83a811603adb"
AUDITOR_BINDING_SHA256 = "057df2335ec98307ef470281dc6482d1c59e1f163b72d6ed2b993e1f569165c5"
PARSER_SHA256 = "8f2bef1fd2d20572a6d5d3e1ece985d55d09e364bad3fc0df4ecf9488e2d3501"
ACTIVATION_REL = "evidence/qualification/current-generation-auditor-bootstrap-v1/activation-review-v1.json"
LIVE_CONFIG_REL = "evidence/qualification/current-generation-auditor-bootstrap-v1/live-auditor-config.json"
AUDITOR_BINDING_REL = "python/archive_auditor_binding.json"
AUDITOR_SESSION_CLIENT_REL = "python/archive_auditor_session.py"
AUDITOR_SESSION_CLIENT_SHA256 = "5d578d420bc1933b05a777ab732218c6ce52507baaf8a9f1db1c2ce2837d2b59"
AUDITOR_ADMISSION_REL = "evidence/qualification/in-region-archive-auditor-v1/deploy-stage-v1/admission.py"
AUDITOR_ADMISSION_SHA256 = "225d5578a6702f71eda5d2a532db1f81bd20fcdfd3e57a108741d1362b7d5e1f"
ORDER_REL = "evidence/orders/readiness.json"
LEDGER_REL = "evidence/raw/readiness.jsonl"
CAMPAIGN_CONFIG_REL = "config/campaign.json"
FREEZE_REL = "evidence/source/freeze.json"
BUILD_REL = "evidence/build/manifest.json"
PARSER_REL = "python/trace_reader.py"
MAX_JSON_BYTES = 32 * 1024 * 1024
MAX_LEDGER_BYTES = 4 * 1024 * 1024 * 1024
MAX_LEDGER_LINE_BYTES = 16 * 1024 * 1024
MAX_FILE_BYTES = 4 * 1024 * 1024 * 1024
CHUNK = 1024 * 1024

class BootstrapError(ValueError):
    pass

def _need(ok, code):
    if not ok:
        raise BootstrapError(code)

def _rel(value):
    _need(isinstance(value, str) and value and "\\" not in value, "PATH_INVALID")
    p = PurePosixPath(value)
    _need(not p.is_absolute() and p.as_posix() == value
          and all(part not in ("", ".", "..") for part in p.parts), "PATH_NOT_CANONICAL_RELATIVE")
    _need(not any(part.casefold() in {"reserve", "sealed-reserve"} for part in p.parts),
          "PATH_RESERVED_COMPONENT")
    return p.parts

def _path(root, rel, *, must_exist=True):
    root = Path(root).resolve(strict=True)
    parts = _rel(rel)
    cur = root
    for part in parts:
        cur = cur / part
        _need(not cur.is_symlink(), "INPUT_SYMLINK:" + rel)
    if must_exist:
        _need(cur.exists() and cur.is_file(), "INPUT_MISSING_OR_NOT_FILE:" + rel)
    return cur

def _read(root, rel, limit=MAX_FILE_BYTES):
    path = _path(root, rel)
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(path, flags)
    try:
        before = os.fstat(fd)
        _need(stat.S_ISREG(before.st_mode), "INPUT_NOT_REGULAR:" + rel)
        _need(before.st_size <= limit, "INPUT_SIZE_CAP:" + rel)
        h = hashlib.sha256()
        chunks = []
        total = 0
        while True:
            chunk = os.read(fd, min(CHUNK, limit + 1 - total))
            if not chunk:
                break
            total += len(chunk)
            _need(total <= limit, "INPUT_SIZE_CAP:" + rel)
            h.update(chunk)
            chunks.append(chunk)
        after = os.fstat(fd)
        _need((before.st_dev, before.st_ino, before.st_mode, before.st_size, before.st_mtime_ns, before.st_ctime_ns)
              == (after.st_dev, after.st_ino, after.st_mode, after.st_size, after.st_mtime_ns, after.st_ctime_ns),
              "INPUT_CHANGED_DURING_READ:" + rel)
        _need(total == before.st_size, "INPUT_SIZE_CHANGED:" + rel)
        return b"".join(chunks), h.hexdigest()
    finally:
        os.close(fd)

def _json(root, rel, limit=MAX_JSON_BYTES):
    raw, sha = _read(root, rel, limit)
    try:
        value = json.loads(raw, object_pairs_hook=_unique_pairs)
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise BootstrapError("JSON_INVALID:" + rel) from None
    _need(isinstance(value, (dict, list)), "JSON_VALUE_INVALID:" + rel)
    return value, sha

def _unique_pairs(pairs):
    out = {}
    for key, value in pairs:
        _need(key not in out, "JSON_DUPLICATE_KEY")
        out[key] = value
    return out

def _canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
                      allow_nan=False).encode()

def _policy(root):
    policy, sha = _json(root, POLICY_REL)
    _need(isinstance(policy, dict), "STATIC_POLICY_NOT_OBJECT")
    _need(sha == POLICY_SHA256, "STATIC_POLICY_HASH_MISMATCH")
    _need(policy.get("schema") == "current-generation-auditor-bootstrap-policy-v1",
          "STATIC_POLICY_SCHEMA_INVALID")
    _need(policy.get("status") == "ROOT_REVIEWED_STATIC_POLICY",
          "STATIC_POLICY_NOT_ROOT_REVIEWED")
    _need(policy.get("campaign_id") == "lambda-granular-v3-capture-r10",
          "STATIC_POLICY_CAMPAIGN_MISMATCH")
    _need(policy.get("readiness_order") == {
        "path": ORDER_REL,
        "sha256": "3d047a3504f28fe562931ad181c6e20d2c3faec53360c7d5edccb876a591176c",
        "first_cell_id": "Q3-sf2-m10240-n1",
    }, "STATIC_POLICY_ORDER_SCOPE_MISMATCH")
    _need(policy.get("campaign_config") == {
        "path": CAMPAIGN_CONFIG_REL,
        "sha256": "68d26e8c6a005fe9054bf40c4bb4b0dccb923c082979c867f2401735563e43da",
    }, "STATIC_POLICY_CONFIG_SCOPE_MISMATCH")
    bootstrap = policy.get("bootstrap")
    _need(bootstrap == {
        "block": "readiness",
        "max_dispatches_for_first_cell": 2,
        "max_eligible_current_seed_attempts": 1,
        "stop_after_first_eligible_seed": True,
        "trace_enabled_required": True,
        "trace_index_complete_required": True,
        "trace_index_schema_version": 3,
        "local_get_verification": "DOWNLOADED_FULL_OBJECT_SHA256",
        "local_parser_contract": "parquet-reader-page-batch-v1",
        "trace_schema_version": 1,
        "other_cells_before_activation": "REFUSE",
    }, "STATIC_POLICY_BOOTSTRAP_CONTRACT_MISMATCH")
    _need(policy.get("activation") == {"path": ACTIVATION_REL,
          "status": "ROOT_REVIEWED_CURRENT_GENERATION_AUDITOR_ACTIVATION"},
          "STATIC_POLICY_ACTIVATION_PATH_MISMATCH")
    _need(policy.get("auditor_admission") == {
        "path": AUDITOR_ADMISSION_REL,
        "sha256": AUDITOR_ADMISSION_SHA256,
    }, "STATIC_POLICY_ADMISSION_SOURCE_MISMATCH")
    _need(policy.get("auditor_session_client") == {
        "path": AUDITOR_SESSION_CLIENT_REL,
        "sha256": AUDITOR_SESSION_CLIENT_SHA256,
    }, "STATIC_POLICY_SESSION_VALIDATOR_MISMATCH")
    _need(policy.get("auditor_binding") == {
        "path": AUDITOR_BINDING_REL,
        "sha256": AUDITOR_BINDING_SHA256,
        "legacy_compatibility": "IGNORED_ONLY_AFTER_NEW_ACTIVATION_VALIDATION",
        "live_version_pinning_required": True,
    }, "STATIC_POLICY_AUDITOR_BINDING_MISMATCH")
    _need(policy.get("parser") == {
        "path": PARSER_REL,
        "sha256": PARSER_SHA256,
        "identity_contract": "parquet-reader-page-batch-v1",
    }, "STATIC_POLICY_PARSER_MISMATCH")
    _need(policy.get("budget_caps") == {
        "combined_dispatch_ceiling": 15584,
        "session_invocation_ceiling": 1536,
        "job_assignment_ceiling": 46752,
        "jobs_per_session": 64,
    }, "STATIC_POLICY_BUDGET_CAP_MISMATCH")
    return policy, sha

def _current_generation(root, policy):
    config, config_sha = _json(root, CAMPAIGN_CONFIG_REL)
    _need(isinstance(config, dict), "CAMPAIGN_CONFIG_NOT_OBJECT")
    _need(config_sha == policy["campaign_config"]["sha256"], "CAMPAIGN_CONFIG_HASH_MISMATCH")
    _need(_read(root, PARSER_REL)[1] == policy["parser"]["sha256"],
          "CURRENT_TRACE_PARSER_HASH_MISMATCH")
    _need(config.get("campaign_id") == policy["campaign_id"], "CAMPAIGN_CONFIG_ID_MISMATCH")
    freeze_raw, freeze_sha = _read(root, FREEZE_REL)
    build, build_sha = _json(root, BUILD_REL)
    _need(isinstance(build, dict), "BUILD_MANIFEST_NOT_OBJECT")
    from runtime99_controller_bridge import (
        current_auditor_runtime_view,
        runtime99_bridge_authority_selected,
    )
    if runtime99_bridge_authority_selected(root):
        return current_auditor_runtime_view(root, config)
    _need(build.get("source_freeze_sha256") == freeze_sha, "BUILD_FREEZE_BINDING_MISMATCH")
    _need(build.get("architecture") == "x86_64", "CURRENT_BUILD_ARCHITECTURE_MISMATCH")
    package_path = build.get("worker_package_path")
    layer_path = build.get("telemetry_layer_path")
    _need(isinstance(package_path, str) and isinstance(layer_path, str), "CURRENT_BUILD_ARTIFACT_PATHS_MISSING")
    package_sha = _read(root, package_path)[1]
    layer_sha = _read(root, layer_path)[1]
    _need(package_sha == build.get("package_sha256"), "CURRENT_WORKER_PACKAGE_HASH_MISMATCH")
    _need(layer_sha == build.get("telemetry_layer_sha256"), "CURRENT_TELEMETRY_LAYER_HASH_MISMATCH")
    prefix_base = config.get("aws", {}).get("function_prefix")
    _need(isinstance(prefix_base, str) and prefix_base, "CAMPAIGN_FUNCTION_PREFIX_MISSING")
    function_prefix = f"{prefix_base}-g{freeze_sha[:12]}-{build_sha[:8]}"
    generation = {
        "source_freeze_sha256": freeze_sha,
        "build_manifest_sha256": build_sha,
        "worker_package_sha256": package_sha,
        "telemetry_layer_sha256": layer_sha,
        "function_prefix": function_prefix,
    }
    index_rel = f"evidence/deployment/generations/{freeze_sha}/{build_sha}/index.json"
    index, index_sha = _json(root, index_rel)
    _need(isinstance(index, dict), "CURRENT_DEPLOYMENT_INDEX_NOT_OBJECT")
    _need(index.get("schema_version") == 1 and index.get("generation") == generation,
          "CURRENT_DEPLOYMENT_GENERATION_INDEX_MISMATCH")
    functions = index.get("functions")
    memories = config.get("matrix", {}).get("memory_mb")
    _need(isinstance(functions, list) and isinstance(memories, list) and len(functions) == len(memories),
          "CURRENT_DEPLOYMENT_FUNCTION_SET_INVALID")
    by_memory = {}
    for row, memory in zip(functions, memories):
        _need(isinstance(row, dict) and row.get("memory_mb") == memory
              and row.get("function_name") == f"{function_prefix}-m{memory}"
              and row.get("package_sha256") == package_sha
              and row.get("telemetry_layer_sha256") == layer_sha
              and isinstance(row.get("version"), str) and row["version"].isdigit(),
              "CURRENT_DEPLOYMENT_FUNCTION_IDENTITY_MISMATCH")
        by_memory[memory] = {k: row[k] for k in ("function_name", "version", "package_sha256")}
    return config, generation, index_sha, by_memory

def _jsonl(root, prefix_bytes=None, on_row=None):
    _need(prefix_bytes is None or (type(prefix_bytes) is int and prefix_bytes >= 0),
          "READINESS_LEDGER_PREFIX_LENGTH_INVALID")
    _need(callable(on_row), "READINESS_LEDGER_CALLBACK_REQUIRED")
    path = _path(root, LEDGER_REL)
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
    try:
        stream = os.fdopen(fd, "rb", closefd=True)
    except BaseException:
        os.close(fd)
        raise
    prefix_hash = hashlib.sha256()
    total_bytes = 0
    parsed_bytes = 0
    with stream:
        before = os.fstat(stream.fileno())
        _need(stat.S_ISREG(before.st_mode), "READINESS_LEDGER_NOT_REGULAR")
        _need(before.st_size <= MAX_LEDGER_BYTES, "READINESS_LEDGER_SIZE_CAP")
        while True:
            line = stream.readline(MAX_LEDGER_LINE_BYTES + 1)
            if not line:
                break
            _need(len(line) <= MAX_LEDGER_LINE_BYTES, "READINESS_LEDGER_LINE_SIZE_CAP")
            total_bytes += len(line)
            _need(total_bytes <= MAX_LEDGER_BYTES, "READINESS_LEDGER_SIZE_CAP")
            _need(line.endswith(b"\n"), "READINESS_LEDGER_TORN_LINE")
            should_parse = prefix_bytes is None or parsed_bytes < prefix_bytes
            if should_parse:
                if prefix_bytes is not None:
                    _need(parsed_bytes + len(line) <= prefix_bytes,
                          "READINESS_LEDGER_PREFIX_TORN_LINE")
                try:
                    row = json.loads(line, object_pairs_hook=_unique_pairs)
                except (UnicodeDecodeError, json.JSONDecodeError):
                    raise BootstrapError("READINESS_LEDGER_JSON_INVALID:" + str(total_bytes)) from None
                on_row(row, hashlib.sha256(line).hexdigest())
                prefix_hash.update(line)
                parsed_bytes += len(line)
        _need(total_bytes == before.st_size, "READINESS_LEDGER_SIZE_CHANGED")
        if prefix_bytes is not None:
            _need(prefix_bytes <= total_bytes, "READINESS_LEDGER_PREFIX_LENGTH_INVALID")
            _need(parsed_bytes == prefix_bytes, "READINESS_LEDGER_PREFIX_TORN_LINE")
        after = os.fstat(stream.fileno())
        _need((before.st_dev, before.st_ino, before.st_mode, before.st_size,
               before.st_mtime_ns, before.st_ctime_ns)
              == (after.st_dev, after.st_ino, after.st_mode, after.st_size,
                  after.st_mtime_ns, after.st_ctime_ns),
              "READINESS_LEDGER_CHANGED_DURING_READ")
    return prefix_hash.hexdigest(), parsed_bytes


def _same_deployment(dispatch, by_memory, cell_memory):
    cell = dispatch.get("cell_id")
    memory = cell_memory.get(cell)
    expected = by_memory.get(memory)
    observed = dispatch.get("deployment_identity")
    return isinstance(expected, dict) and observed == expected

def _attempt_paths(root, dispatch, outcome, expected_cell, config, policy):
    request_rel = dispatch.get("request_path")
    _need(isinstance(request_rel, str), "BOOTSTRAP_REQUEST_PATH_MISSING")
    request, request_sha = _json(root, request_rel)
    _need(isinstance(request, dict), "BOOTSTRAP_REQUEST_NOT_OBJECT")
    _need(request_sha == dispatch.get("request_sha256"), "BOOTSTRAP_REQUEST_HASH_MISMATCH")
    expected_prefix = (config.get("aws", {}).get("artifact_prefix", "").rstrip("/")
                       + "/readiness/" + expected_cell["cell_id"] + "/"
                       + str(dispatch.get("attempt_id")))
    spec = request.get("spec") or {}
    _need(isinstance(spec, dict), "BOOTSTRAP_REQUEST_SPEC_NOT_OBJECT")
    _need(request.get("attempt_id") == dispatch.get("attempt_id")
          and request.get("campaign_id") == policy["campaign_id"]
          and request.get("block") == "readiness"
          and request.get("cell_id") == expected_cell["cell_id"]
          and request.get("trace_enabled") is True
          and request.get("artifact_bucket") == config.get("aws", {}).get("bucket")
          and request.get("artifact_prefix") == expected_prefix
          and spec.get("query") == expected_cell.get("query")
          and spec.get("scale_factor") == expected_cell.get("scale_factor")
          and spec.get("target_partitions") == expected_cell.get("target_partitions")
          and spec.get("memory_mb") == expected_cell.get("memory_mb"),
          "BOOTSTRAP_REQUEST_SCOPE_OR_TRACE_INVALID")
    index_rel = outcome.get("artifact_index_path")
    _need(isinstance(index_rel, str), "BOOTSTRAP_ARTIFACT_INDEX_PATH_MISSING")
    artifact_index, index_sha = _json(root, index_rel)
    _need(isinstance(artifact_index, dict), "BOOTSTRAP_ARTIFACT_INDEX_NOT_OBJECT")
    artifact_rows = artifact_index.get("artifacts")
    _need(isinstance(artifact_rows, list) and all(isinstance(row, dict) for row in artifact_rows),
          "BOOTSTRAP_ARTIFACT_ROWS_INVALID")
    _need(isinstance(artifact_index.get("remote_only_trace_objects"), list),
          "BOOTSTRAP_REMOTE_ONLY_ROWS_INVALID")
    base = str(PurePosixPath(index_rel).parent)
    audit_rel = base + "/trace-audit.json"
    audit, audit_sha = _json(root, audit_rel)
    _need(isinstance(audit, dict), "BOOTSTRAP_TRACE_AUDIT_NOT_OBJECT")
    _need(isinstance(audit.get("errors"), list)
          and isinstance(audit.get("identity_coverage"), dict),
          "BOOTSTRAP_TRACE_AUDIT_SHAPE_INVALID")
    _need(artifact_index.get("remote_only_trace_objects") == [],
          "BOOTSTRAP_EXPECTED_LOCAL_FULL_GET_ARCHIVE")
    observation = outcome.get("observation") or {}
    _need(isinstance(observation, dict), "BOOTSTRAP_OBSERVATION_NOT_OBJECT")
    trace = observation.get("trace_index")
    _need(isinstance(trace, dict) and trace.get("complete") is True
          and trace.get("schema_version") == policy["bootstrap"]["trace_index_schema_version"]
          and isinstance(trace.get("chunks"), list)
          and trace["chunks"] and all(isinstance(row, dict) for row in trace["chunks"]),
          "BOOTSTRAP_TRACE_INDEX_INCOMPLETE")
    _need(audit.get("complete") is True and audit.get("errors") == []
          and audit.get("identity_coverage", {}).get("complete") is True
          and audit.get("identity_coverage", {}).get("contract") == "parquet-reader-page-batch-v1",
          "BOOTSTRAP_LOCAL_TRACE_READER_AUDIT_INCOMPLETE")
    proofs = {}
    for row in artifact_rows:
        proof = row.get("remote_verification") if isinstance(row, dict) else None
        source = row.get("source") if isinstance(row, dict) else None
        if not isinstance(proof, dict) or not isinstance(source, dict):
            continue
        key = proof.get("key")
        if isinstance(key, str):
            _need(key not in proofs, "BOOTSTRAP_DUPLICATE_REMOTE_TRACE_PROOF")
            proofs[key] = (proof, source)
    expected_chunks = set()
    for chunk in trace["chunks"]:
        filename = chunk.get("filename")
        _need(isinstance(filename, str) and PurePosixPath(filename).name == filename,
              "BOOTSTRAP_TRACE_CHUNK_FILENAME_INVALID")
        key = request.get("artifact_prefix", "").rstrip("/") + "/trace/" + filename
        _need(key not in expected_chunks, "BOOTSTRAP_DUPLICATE_TRACE_CHUNK_KEY")
        expected_chunks.add(key)
        pair = proofs.get(key)
        _need(pair is not None, "BOOTSTRAP_TRACE_CHUNK_FULL_GET_MISSING")
        proof, source = pair
        _need(proof.get("verification") == "DOWNLOADED_FULL_OBJECT_SHA256"
              and proof.get("key") == key and proof.get("bucket") == request.get("artifact_bucket")
              and proof.get("sha256") == chunk.get("sha256")
              and type(chunk.get("bytes")) is int and chunk["bytes"] > 0
              and proof.get("bytes") == chunk.get("bytes")
              and source.get("key") == key and source.get("sha256") == chunk.get("sha256")
              and source.get("bytes") == chunk.get("bytes")
              and proof.get("version_id") == source.get("version_id")
              and proof.get("etag") == source.get("etag")
              and proof.get("version_state") == source.get("version_state"),
              "BOOTSTRAP_TRACE_CHUNK_FULL_GET_BINDING_MISMATCH")
    actual_gtrace_keys = {key for key in proofs if key.startswith(
        request["artifact_prefix"].rstrip("/") + "/trace/") and key.endswith(".gtrace")}
    _need(actual_gtrace_keys == expected_chunks, "BOOTSTRAP_TRACE_CHUNK_SET_MISMATCH")
    return {
        "request_path": request_rel,
        "request_sha256": request_sha,
        "artifact_index_path": index_rel,
        "artifact_index_sha256": index_sha,
        "trace_audit_path": audit_rel,
        "trace_audit_sha256": audit_sha,
        "trace_index_sha256": hashlib.sha256(_canonical(trace)).hexdigest(),
        "trace_chunk_keys": sorted(expected_chunks),
        "trace_chunk_count": len(expected_chunks),
    }

def _verify_ledger_prefix_binding(root, prefix_bytes, expected_sha256):
    _need(type(prefix_bytes) is int and prefix_bytes > 0
          and isinstance(expected_sha256, str) and len(expected_sha256) == 64
          and all(ch in "0123456789abcdef" for ch in expected_sha256),
          "AUDITOR_ACTIVATION_LEDGER_PREFIX_REF_INVALID")
    path = _path(root, LEDGER_REL)
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
    try:
        stream = os.fdopen(fd, "rb", closefd=True)
    except BaseException:
        os.close(fd)
        raise
    digest = hashlib.sha256()
    with stream:
        before = os.fstat(stream.fileno())
        _need(stat.S_ISREG(before.st_mode), "READINESS_LEDGER_NOT_REGULAR")
        _need(before.st_size <= MAX_LEDGER_BYTES, "READINESS_LEDGER_SIZE_CAP")
        _need(prefix_bytes <= before.st_size, "AUDITOR_ACTIVATION_LEDGER_PREFIX_MISMATCH")
        remaining = prefix_bytes
        last = b""
        while remaining:
            chunk = stream.read(min(CHUNK, remaining))
            _need(chunk, "AUDITOR_ACTIVATION_LEDGER_PREFIX_MISMATCH")
            digest.update(chunk)
            last = chunk[-1:]
            remaining -= len(chunk)
        _need(last == b"\n", "AUDITOR_ACTIVATION_LEDGER_PREFIX_MISMATCH")
        after = os.fstat(stream.fileno())
        _need((before.st_dev, before.st_ino, before.st_mode, before.st_size,
               before.st_mtime_ns, before.st_ctime_ns)
              == (after.st_dev, after.st_ino, after.st_mode, after.st_size,
                  after.st_mtime_ns, after.st_ctime_ns),
              "READINESS_LEDGER_CHANGED_DURING_READ")
    _need(digest.hexdigest() == expected_sha256,
          "AUDITOR_ACTIVATION_LEDGER_PREFIX_MISMATCH")

def _readiness_state(root, policy, generation, index_sha, by_memory, config, ledger_prefix_bytes=None):
    order, order_sha = _json(root, ORDER_REL)
    _need(order_sha == policy["readiness_order"]["sha256"], "READINESS_ORDER_HASH_MISMATCH")
    _need(isinstance(order, list) and order, "READINESS_ORDER_SHAPE_INVALID")
    _need(all(isinstance(row, dict) for row in order), "READINESS_ORDER_ROW_INVALID")
    _need(order[0].get("cell_id") == policy["readiness_order"]["first_cell_id"],
          "READINESS_FIRST_CELL_MISMATCH")
    cell_memory = {}
    for row in order:
        cell_id = row.get("cell_id")
        memory = row.get("memory_mb")
        _need(isinstance(cell_id, str) and cell_id and type(memory) is int,
              "READINESS_ORDER_ROW_INVALID")
        _need(cell_id not in cell_memory, "READINESS_ORDER_DUPLICATE_CELL")
        cell_memory[cell_id] = memory
    dispatches = {}
    outcomes = {}

    def consume(row, line_sha):
        _need(isinstance(row, dict), "READINESS_LEDGER_ROW_NOT_OBJECT")
        kind = row.get("record_type")
        _need(kind in ("DISPATCH", "OUTCOME", "RESOLUTION"),
              "READINESS_LEDGER_RECORD_TYPE_INVALID")
        aid = row.get("attempt_id")
        _need(row.get("block") == "readiness" and isinstance(aid, str) and aid,
              "READINESS_LEDGER_RECORD_IDENTITY_INVALID")
        cell_id = row.get("cell_id")
        _need(isinstance(cell_id, str) and cell_id in cell_memory,
              "READINESS_LEDGER_CELL_IDENTITY_INVALID")
        if kind == "DISPATCH":
            _need(row.get("schema_version") == 3, "READINESS_DISPATCH_SCHEMA_INVALID")
            request_path = row.get("request_path")
            request_sha = row.get("request_sha256")
            deployment = row.get("deployment_identity")
            _need(isinstance(request_path, str) and isinstance(request_sha, str)
                  and len(request_sha) == 64
                  and all(ch in "0123456789abcdef" for ch in request_sha)
                  and isinstance(deployment, dict)
                  and isinstance(deployment.get("function_name"), str)
                  and isinstance(deployment.get("version"), str)
                  and isinstance(deployment.get("package_sha256"), str)
                  and len(deployment["package_sha256"]) == 64
                  and all(ch in "0123456789abcdef" for ch in deployment["package_sha256"]),
                  "READINESS_DISPATCH_IDENTITY_INVALID")
            _need(aid not in dispatches, "READINESS_DUPLICATE_DISPATCH_ID")
            dispatches[aid] = (row, line_sha)
            return
        _need(aid in dispatches, "READINESS_TERMINAL_WITHOUT_DISPATCH")
        dispatch = dispatches[aid][0]
        _need(row.get("block") == dispatch.get("block")
              and row.get("cell_id") == dispatch.get("cell_id")
              and row.get("attempt_id") == dispatch.get("attempt_id"),
              "READINESS_TERMINAL_DISPATCH_IDENTITY_MISMATCH")
        if kind == "OUTCOME":
            _need(row.get("schema_version") == 3, "READINESS_OUTCOME_SCHEMA_INVALID")
            _need(isinstance(row.get("observation"), dict)
                  and isinstance(row.get("qualification"), dict)
                  and isinstance(row.get("artifact_index_path"), str),
                  "READINESS_OUTCOME_SHAPE_INVALID")
        else:
            _need(row.get("outcome") == "DEFINITE_REJECTION_NO_EXECUTION"
                  and row.get("attempt_cap_refunded") is False
                  and row.get("cohort") == "excluded"
                  and isinstance(row.get("qualification"), dict)
                  and row["qualification"].get("benchmark_eligible") is False,
                  "READINESS_RESOLUTION_SHAPE_INVALID")
            proof_path = row.get("proof_path")
            proof_sha = row.get("proof_sha256")
            _need(isinstance(proof_path, str) and Path(proof_path).is_absolute()
                  and isinstance(proof_sha, str) and len(proof_sha) == 64
                  and all(ch in "0123456789abcdef" for ch in proof_sha),
                  "READINESS_RESOLUTION_PROOF_REF_INVALID")
            try:
                proof_rel = Path(proof_path).relative_to(Path(root).resolve()).as_posix()
            except ValueError:
                raise BootstrapError("READINESS_RESOLUTION_PROOF_OUTSIDE_CAPTURE") from None
            proof_doc, observed_proof_sha = _json(root, proof_rel)
            _need(isinstance(proof_doc, dict) and observed_proof_sha == proof_sha
                  and proof_doc.get("attempt_id") == aid,
                  "READINESS_RESOLUTION_PROOF_BINDING_MISMATCH")
            response_ref = proof_doc.get("response_path")
            response_sha = proof_doc.get("response_sha256")
            _need(isinstance(response_ref, str) and isinstance(response_sha, str)
                  and len(response_sha) == 64
                  and all(ch in "0123456789abcdef" for ch in response_sha),
                  "READINESS_RESOLUTION_RESPONSE_REF_INVALID")
            expected_response_rel = str(PurePosixPath(dispatch.get("request_path", "")).parent
                                        / "aws-error-response.json")
            if Path(response_ref).is_absolute():
                try:
                    response_rel = Path(response_ref).relative_to(Path(root).resolve()).as_posix()
                except ValueError:
                    raise BootstrapError("READINESS_RESOLUTION_RESPONSE_OUTSIDE_CAPTURE") from None
            else:
                response_rel = response_ref
            _need(response_rel == expected_response_rel,
                  "READINESS_RESOLUTION_RESPONSE_PATH_MISMATCH")
            response_doc, observed_response_sha = _json(root, response_rel)
            _need(isinstance(response_doc, dict) and observed_response_sha == response_sha
                  and isinstance(response_doc.get("Error"), dict)
                  and isinstance(response_doc.get("ResponseMetadata"), dict),
                  "READINESS_RESOLUTION_RESPONSE_BINDING_MISMATCH")
            error_code = response_doc["Error"].get("Code")
            http_status = response_doc["ResponseMetadata"].get("HTTPStatusCode")
            _need(error_code in ("AccessDeniedException", "ResourceNotFoundException",
                                 "InvalidParameterValueException", "TooManyRequestsException")
                  and http_status in (400, 403, 404, 429),
                  "READINESS_RESOLUTION_NOT_DEFINITE_REJECTION")
        _need(aid not in outcomes, "READINESS_DUPLICATE_TERMINAL_ID")
        outcomes[aid] = (row, line_sha)

    ledger_sha, ledger_bytes = _jsonl(root, ledger_prefix_bytes, consume)
    current = {}
    for aid, (dispatch, dispatch_line_sha) in dispatches.items():
        if _same_deployment(dispatch, by_memory, cell_memory):
            current[aid] = (dispatch, dispatch_line_sha)
    first_cell = policy["readiness_order"]["first_cell_id"]
    first = {aid: item for aid, item in current.items() if item[0].get("cell_id") == first_cell}
    outside = [aid for aid, item in current.items() if item[0].get("cell_id") != first_cell]
    seeds = []
    for aid, (dispatch, dsha) in first.items():
        _need(aid in outcomes, "BOOTSTRAP_CURRENT_DISPATCH_PENDING")
        outcome, osha = outcomes[aid]
        if outcome.get("record_type") == "RESOLUTION":
            continue
        qualification = outcome.get("qualification") or {}
        observation = outcome.get("observation") or {}
        _need(isinstance(qualification, dict) and isinstance(observation, dict),
              "READINESS_OUTCOME_OBSERVATION_SHAPE_INVALID")
        _need(isinstance(qualification.get("qualification_errors"), list),
              "READINESS_QUALIFICATION_ERRORS_NOT_LIST")
        trace_identity = observation.get("trace_identity_coverage") or {}
        _need(isinstance(trace_identity, dict), "READINESS_TRACE_IDENTITY_SHAPE_INVALID")
        if (qualification.get("benchmark_eligible") is True
                and qualification.get("query_correct") is True
                and qualification.get("trace_complete") is True
                and qualification.get("archive_complete") is True
                and not qualification["qualification_errors"]
                and observation.get("query_success") is True
                and observation.get("correctness_success") is True
                and observation.get("trace_complete") is True
                and trace_identity.get("complete") is True):
            expected_cell = next(row for row in order if row["cell_id"] == first_cell)
            paths = _attempt_paths(root, dispatch, outcome, expected_cell, config, policy)
            seed = {"attempt_id": aid, "dispatch_line_sha256": dsha,
                    "outcome_line_sha256": osha, **paths}
            seed["seed_proof_sha256"] = hashlib.sha256(_canonical(seed)).hexdigest()
            seeds.append(seed)
    return {
        "generation": generation,
        "deployment_index_sha256": index_sha,
        "ledger_sha256": ledger_sha,
        "readiness_ledger_bytes": ledger_bytes,
        "current_attempt_ids": sorted(current),
        "first_cell_dispatch_ids": sorted(first),
        "other_cell_dispatch_ids": sorted(outside),
        "eligible_seed_records": sorted(seeds, key=lambda row: row["attempt_id"]),
    }

def _auditor_binding(root, policy):
    rel = policy["auditor_binding"]["path"]
    doc, sha = _json(root, rel)
    _need(isinstance(doc, dict), "AUDITOR_BINDING_DOCUMENT_NOT_OBJECT")
    _need(sha == policy["auditor_binding"]["sha256"], "AUDITOR_BINDING_FILE_HASH_MISMATCH")
    binding = doc.get("binding")
    _need(isinstance(binding, dict), "AUDITOR_BINDING_BODY_MISSING")
    return binding, sha

def _verify_live_config(root, binding, live_rel, live_sha):
    _need(live_rel == LIVE_CONFIG_REL, "AUDITOR_LIVE_CONFIG_PATH_NOT_FIXED")
    actual, actual_sha = _json(root, live_rel)
    _need(isinstance(actual, dict), "AUDITOR_LIVE_CONFIGURATION_NOT_OBJECT")
    _need(actual_sha == live_sha, "AUDITOR_LIVE_CONFIG_HASH_MISMATCH")
    _need(_read(root, AUDITOR_ADMISSION_REL)[1] == AUDITOR_ADMISSION_SHA256,
          "AUDITOR_ADMISSION_SOURCE_HASH_MISMATCH")
    _need(_read(root, AUDITOR_SESSION_CLIENT_REL)[1] == AUDITOR_SESSION_CLIENT_SHA256,
          "AUDITOR_SESSION_VALIDATOR_HASH_MISMATCH")
    # Reuse the existing strict GetFunctionConfiguration validator. This is a
    # local check of a saved live response; this module never calls AWS.
    sys.path.insert(0, str((Path(root).resolve() / "python")))
    try:
        from archive_auditor_session import verify_published_lambda_config
        verified = verify_published_lambda_config(actual, binding)
    except Exception as exc:
        raise BootstrapError("AUDITOR_LIVE_CONFIGURATION_INVALID:" + type(exc).__name__) from None
    return verified, actual_sha

def _validate_activation(root, policy, generation, index_sha, by_memory, config):
    activation, activation_sha = _json(root, ACTIVATION_REL)
    _need(isinstance(activation, dict), "AUDITOR_ACTIVATION_NOT_OBJECT")
    _need(activation.get("schema") == "current-generation-auditor-activation-v1"
          and activation.get("status") == "ROOT_REVIEWED_CURRENT_GENERATION_AUDITOR_ACTIVATION",
          "AUDITOR_ACTIVATION_NOT_ROOT_REVIEWED")
    _need(isinstance(activation.get("reviewed_by"), str) and activation["reviewed_by"].strip()
          and isinstance(activation.get("reviewed_utc"), str) and activation["reviewed_utc"].strip(),
          "AUDITOR_ACTIVATION_REVIEWER_MISSING")
    _need(activation.get("campaign_id") == policy["campaign_id"], "AUDITOR_ACTIVATION_CAMPAIGN_MISMATCH")
    _need(activation.get("current_generation") == generation
          and activation.get("deployment_index_sha256") == index_sha,
          "AUDITOR_ACTIVATION_GENERATION_MISMATCH")
    prefix = activation.get("readiness_ledger_prefix")
    _need(isinstance(prefix, dict) and prefix.get("path") == LEDGER_REL
          and type(prefix.get("bytes")) is int and prefix["bytes"] > 0
          and isinstance(prefix.get("sha256"), str),
          "AUDITOR_ACTIVATION_LEDGER_PREFIX_REF_INVALID")
    prefix_bytes = prefix["bytes"]
    _verify_ledger_prefix_binding(root, prefix_bytes, prefix["sha256"])
    state = _readiness_state(root, policy, generation, index_sha, by_memory, config, prefix_bytes)
    _need(state["ledger_sha256"] == prefix["sha256"],
          "AUDITOR_ACTIVATION_LEDGER_PREFIX_MISMATCH")
    _need(state["other_cell_dispatch_ids"] == [],
          "AUDITOR_ACTIVATION_OTHER_CELL_DISPATCH_PRESENT")
    seeds = activation.get("bootstrap_seed_attempt_ids")
    actual_seeds = [row["attempt_id"] for row in state["eligible_seed_records"]]
    _need(isinstance(seeds, list) and seeds == actual_seeds and len(seeds) == 1,
          "AUDITOR_ACTIVATION_SEED_SET_MISMATCH")
    seed_proofs = activation.get("bootstrap_seed_proof_sha256s")
    expected_seed_proofs = [row["seed_proof_sha256"] for row in state["eligible_seed_records"]]
    _need(seed_proofs == expected_seed_proofs, "AUDITOR_ACTIVATION_SEED_PROOF_MISMATCH")
    complete_state = _readiness_state(root, policy, generation, index_sha, by_memory, config)
    _need(len(complete_state["first_cell_dispatch_ids"]) <= 2,
          "AUDITOR_ACTIVATION_BOOTSTRAP_ATTEMPT_LIMIT_EXCEEDED")
    _need(activation.get("auditor_admission") == policy["auditor_admission"],
          "AUDITOR_ACTIVATION_ADMISSION_SOURCE_MISMATCH")
    _need(activation.get("auditor_binding_sha256") == policy["auditor_binding"]["sha256"],
          "AUDITOR_ACTIVATION_BINDING_HASH_MISMATCH")
    binding, binding_sha = _auditor_binding(root, policy)
    _need(binding_sha == activation.get("auditor_binding_sha256"),
          "AUDITOR_ACTIVATION_BINDING_CHANGED")
    live = activation.get("live_configuration")
    _need(isinstance(live, dict) and live.get("path") == LIVE_CONFIG_REL
          and isinstance(live.get("sha256"), str), "AUDITOR_ACTIVATION_LIVE_CONFIG_REF_INVALID")
    live_verified, live_sha = _verify_live_config(root, binding, live["path"], live["sha256"])
    parser_sha = _read(root, PARSER_REL)[1]
    _need(activation.get("parser") == {
        "path": PARSER_REL, "sha256": parser_sha,
        "identity_contract": policy["parser"]["identity_contract"],
        "trace_schema_version": policy["bootstrap"]["trace_schema_version"],
    }, "AUDITOR_ACTIVATION_PARSER_PROTOCOL_MISMATCH")
    _need(parser_sha == binding.get("trace_reader_sha256")
          and parser_sha == policy["parser"]["sha256"],
          "AUDITOR_PARSER_BYTE_COMPATIBILITY_MISMATCH")
    _need(activation.get("auditor_protocol") == {
        "session_runtime_source_sha256": binding.get("session_runtime_source_sha256"),
        "session_config_sha256": binding.get("session_config_sha256"),
        "trace_reader_sha256": binding.get("trace_reader_sha256"),
    }, "AUDITOR_ACTIVATION_PROTOCOL_BINDING_MISMATCH")
    _need(activation.get("budget_caps") == policy["budget_caps"],
          "AUDITOR_ACTIVATION_BUDGET_CAP_MISMATCH")
    _need(activation.get("legacy_worker_compatibility_used") is False
          and activation.get("main_campaign_admission") is False,
          "AUDITOR_ACTIVATION_SCOPE_CLAIM_INVALID")
    return {
        "mode": "REMOTE_SESSION",
        "activation_path": ACTIVATION_REL,
        "activation_sha256": activation_sha,
        "current_generation": generation,
        "deployment_index_sha256": index_sha,
        "auditor_binding": binding,
        "auditor_binding_sha256": binding_sha,
        "live_configuration_sha256": live_sha,
        "live_configuration_verified": live_verified,
        "bootstrap_seed_attempt_ids": seeds,
        "legacy_worker_compatibility_used": False,
        "campaign_admission": False,
    }

def select_audit_mode(root: Path, block: str) -> dict:
    """Select local bootstrap or root-activated remote auditing; never calls AWS."""
    root = Path(root).resolve(strict=True)
    policy, _ = _policy(root)
    config, generation, index_sha, by_memory = _current_generation(root, policy)
    activation_path = _path(root, ACTIVATION_REL, must_exist=False)
    if activation_path.exists():
        if not activation_path.is_file():
            raise BootstrapError("AUDITOR_ACTIVATION_PATH_NOT_REGULAR")
        return _validate_activation(root, policy, generation, index_sha, by_memory, config)
    state = _readiness_state(root, policy, generation, index_sha, by_memory, config)
    if block != "readiness":
        raise BootstrapError("ROOT_REVIEWED_AUDITOR_ACTIVATION_REQUIRED")
    if state["other_cell_dispatch_ids"]:
        raise BootstrapError("BOOTSTRAP_OTHER_CURRENT_READINESS_CELL_ALREADY_DISPATCHED")
    seed_rows = state["eligible_seed_records"]
    _need(len(seed_rows) <= 1, "BOOTSTRAP_MORE_THAN_ONE_ELIGIBLE_SEED")
    if seed_rows:
        raise BootstrapError("BOOTSTRAP_SEED_COMPLETE_WAIT_FOR_ROOT_ACTIVATION")
    current_attempts = len(state["first_cell_dispatch_ids"])
    _need(current_attempts < 2, "BOOTSTRAP_ATTEMPTS_EXHAUSTED_NO_SEED")
    return {
        "mode": "LOCAL_FULL_GET_BOOTSTRAP",
        "block": "readiness",
        "cell_id": policy["readiness_order"]["first_cell_id"],
        "current_generation": generation,
        "deployment_index_sha256": index_sha,
        "current_attempts_in_cell": current_attempts,
        "remaining_dispatches_for_cell": 2 - current_attempts,
        "trace_enabled_required": True,
        "trace_audit_method": "DOWNLOADED_FULL_OBJECT_SHA256_PLUS_LOCAL_TRACE_READER_INSPECT",
        "stop_after_first_eligible_seed": True,
        "campaign_admission": False,
    }

def build_activation_request(root: Path, live_config_sha256: str) -> dict:
    """Derive a request for root review after bootstrap; does not approve or write it."""
    root = Path(root).resolve(strict=True)
    policy, policy_sha = _policy(root)
    config, generation, index_sha, by_memory = _current_generation(root, policy)
    state = _readiness_state(root, policy, generation, index_sha, by_memory, config)
    _need(state["other_cell_dispatch_ids"] == [], "ACTIVATION_OTHER_CELL_ALREADY_DISPATCHED")
    seeds = state["eligible_seed_records"]
    _need(len(seeds) == 1, "ACTIVATION_REQUIRES_EXACTLY_ONE_CURRENT_LOCAL_SEED")
    binding, binding_sha = _auditor_binding(root, policy)
    live, actual_sha = _verify_live_config(root, binding, LIVE_CONFIG_REL, live_config_sha256)
    parser_sha = _read(root, PARSER_REL)[1]
    _need(parser_sha == binding.get("trace_reader_sha256")
          and parser_sha == policy["parser"]["sha256"], "AUDITOR_PARSER_BYTE_COMPATIBILITY_MISMATCH")
    return {
        "schema": "current-generation-auditor-activation-request-v1",
        "status": "DERIVED_REQUEST_NOT_APPROVED",
        "static_policy_path": POLICY_REL,
        "static_policy_sha256": policy_sha,
        "campaign_id": policy["campaign_id"],
        "current_generation": generation,
        "deployment_index_sha256": index_sha,
        "readiness_ledger_prefix": {
            "path": LEDGER_REL,
            "bytes": state["readiness_ledger_bytes"],
            "sha256": state["ledger_sha256"],
        },
        "bootstrap_seed_attempt_ids": [seeds[0]["attempt_id"]],
        "bootstrap_seed_proof_sha256s": [seeds[0]["seed_proof_sha256"]],
        "auditor_admission": policy["auditor_admission"],
        "auditor_binding_path": policy["auditor_binding"]["path"],
        "auditor_binding_sha256": binding_sha,
        "live_configuration": {"path": LIVE_CONFIG_REL, "sha256": actual_sha},
        "live_configuration_verified": live,
        "parser": {"path": PARSER_REL, "sha256": parser_sha,
                   "identity_contract": policy["parser"]["identity_contract"],
                   "trace_schema_version": policy["bootstrap"]["trace_schema_version"]},
        "auditor_protocol": {
            "session_runtime_source_sha256": binding["session_runtime_source_sha256"],
            "session_config_sha256": binding["session_config_sha256"],
            "trace_reader_sha256": binding["trace_reader_sha256"],
        },
        "budget_caps": policy["budget_caps"],
        "legacy_worker_compatibility_used": False,
        "main_campaign_admission": False,
    }

def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--block", required=True)
    args = parser.parse_args(argv)
    try:
        print(json.dumps(select_audit_mode(args.root, args.block), sort_keys=True))
    except (BootstrapError, OSError) as exc:
        print(json.dumps({"status": "REFUSED", "reason": str(exc)}, sort_keys=True))
        return 2
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
