#!/usr/bin/env python3
"""Prepare a readiness generation-restart review candidate; never approve it.

The output is a noncanonical proposal for root engineering review. It only
allows the two exact, settled readiness ledger records for attempt 9f80...;
all baseline, failure, current qualification, and deployed-generation identities
must match. It does not inspect reserve data, invoke AWS, or edit the canonical
restart review.
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
BASELINE_DIR = HERE / "baseline"
BASELINE_INDEX = BASELINE_DIR / "index.json"
OUTPUT = HERE / "readiness-restart-review-candidate.json"
CANONICAL_REVIEW = ROOT / "evidence/reviews/deployment-generation-restarts/readiness.json"
LEDGER = ROOT / "evidence/raw/readiness.jsonl"
EXPECTED_BASELINE_INDEX_SHA256 = "18f25fb7b4a00c64272831886414611fd65e47ba9094b952685166c7a53663cb"
ATTEMPT_ID = "9f80c58e-9b83-4dd6-8a16-6368ea23e671"
CELL_ID = "Q3-sf2-m10240-n1"


def require(ok: bool, code: str) -> None:
    if not ok:
        raise RuntimeError(code)


def sha_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def load(path: Path, code: str) -> Any:
    try:
        return json.loads(path.read_text())
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise RuntimeError(code) from exc


def check_baseline() -> tuple[dict[str, Any], dict[str, dict[str, Any]]]:
    require(BASELINE_INDEX.is_file() and not BASELINE_INDEX.is_symlink()
            and sha_file(BASELINE_INDEX) == EXPECTED_BASELINE_INDEX_SHA256,
            "GENERATION_RESTART_BASELINE_INDEX_INVALID")
    index = load(BASELINE_INDEX, "GENERATION_RESTART_BASELINE_INDEX_INVALID")
    require(isinstance(index, dict) and index.get("status") == "IMMUTABLE_PRE_RESTART_BASELINE",
            "GENERATION_RESTART_BASELINE_SCOPE_INVALID")
    entries = index.get("entries")
    require(isinstance(entries, list), "GENERATION_RESTART_BASELINE_ENTRIES_INVALID")
    by_original = {row.get("original_path"): row for row in entries if isinstance(row, dict)}
    expected_paths = {
        "evidence/source/freeze.json", "evidence/build/manifest.json",
        "evidence/qualification/telemetry-allocation-x86.json",
        "evidence/deployment/generations/a1e6b5b1be3556b473d8ab41e8d658ef2fc79d39b7fc33c7b9719c7b38f5fac1/"
        "b994bc8910adb65464bffa6423f941521fa26aafcc7bfd4cdccff79761b928da/index.json",
    }
    require(set(by_original) == expected_paths, "GENERATION_RESTART_BASELINE_SOURCE_SET_INVALID")
    for row in entries:
        snapshot = BASELINE_DIR / row["snapshot_name"]
        require(snapshot.is_file() and not snapshot.is_symlink()
                and snapshot.stat().st_size == row["bytes"] and sha_file(snapshot) == row["sha256"],
                "GENERATION_RESTART_BASELINE_SNAPSHOT_INVALID:" + row["original_path"])
    return index, by_original


def current_generation() -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    sys.path.insert(0, str(ROOT / "python"))
    from campaign import configuration
    from deployment_generation import load_generation_index, resolve_generation

    freeze_path = ROOT / "evidence/source/freeze.json"
    manifest_path = ROOT / "evidence/build/manifest.json"
    freeze_sha, manifest_sha = sha_file(freeze_path), sha_file(manifest_path)
    manifest = load(manifest_path, "CURRENT_BUILD_MANIFEST_INVALID")
    require(manifest.get("source_freeze_sha256") == freeze_sha, "CURRENT_BUILD_NOT_BOUND_TO_FREEZE")
    config = configuration(ROOT)
    worker = ROOT / manifest["worker_package_path"]
    layer = ROOT / manifest["telemetry_layer_path"] if manifest.get("telemetry_layer_sha256") else None
    resolved = resolve_generation(ROOT, config, worker, layer)
    index = load_generation_index(resolved, config)
    index_path = resolved.directory / "index.json"
    identity = {
        "source_freeze_sha256": resolved.source_freeze_sha256,
        "build_manifest_sha256": resolved.build_manifest_sha256,
        "worker_package_sha256": resolved.worker_package_sha256,
        "telemetry_layer_sha256": resolved.telemetry_layer_sha256,
        "function_prefix": resolved.function_prefix,
    }
    return {"identity": identity, "index": index, "index_path": index_path,
            "index_sha256": sha_file(index_path), "freeze_sha256": freeze_sha,
            "manifest_sha256": manifest_sha}, config, manifest


def verify_ledger_prefix() -> dict[str, Any]:
    require(LEDGER.is_file() and not LEDGER.is_symlink(), "READINESS_LEDGER_MISSING_OR_SYMLINK")
    raw = LEDGER.read_bytes()
    require(raw and raw.endswith(b"\n"), "READINESS_LEDGER_TORN")
    lines = raw.splitlines(keepends=True)
    require(len(lines) == 2, "READINESS_LEDGER_PREFIX_NOT_EXACTLY_TWO_SETTLED_RECORDS")
    parsed = []
    for line in lines:
        require(line.endswith(b"\n"), "READINESS_LEDGER_TORN")
        parsed.append(json.loads(line))
    dispatch, outcome = parsed
    require(dispatch.get("record_type") == "DISPATCH" and outcome.get("record_type") == "OUTCOME"
            and dispatch.get("attempt_id") == outcome.get("attempt_id") == ATTEMPT_ID
            and dispatch.get("block") == outcome.get("block") == "readiness"
            and dispatch.get("cell_id") == outcome.get("cell_id") == CELL_ID,
            "READINESS_LEDGER_PREFIX_IDENTITY_MISMATCH")
    require(dispatch.get("deployment_identity") == {
        "function_name": "harsh-lambda-granular-v3-r10-m10240",
        "version": "1",
        "package_sha256": "445ff6bb6ca1698178039d1d83ce439657a3d5bb168ef2fd901df63d73dbe078",
    }, "HISTORICAL_DISPATCH_IDENTITY_MISMATCH")
    observation = outcome.get("observation")
    qualification = outcome.get("qualification")
    require(isinstance(observation, dict) and isinstance(qualification, dict)
            and observation.get("benchmark_eligible") is False
            and observation.get("query_success") is False
            and observation.get("correctness_success") is False
            and observation.get("archive_complete") is False
            and observation.get("cleanup_success") is False
            and qualification.get("query_correct") is False
            and qualification.get("benchmark_eligible") is False,
            "HISTORICAL_OUTCOME_NOT_FAILED_INCOMPLETE")
    failure = observation.get("failure")
    require(isinstance(failure, dict) and failure.get("category") == "PLANNING_ERROR"
            and failure.get("stage") == "query_prepare"
            and failure.get("message") == "IPC_UPLOAD_QUEUE_FULL: IPC_UPLOAD_QUEUE_FULL",
            "HISTORICAL_FAILURE_REASON_MISMATCH")
    request_rel = dispatch.get("request_path")
    require(isinstance(request_rel, str) and not Path(request_rel).is_absolute()
            and ".." not in Path(request_rel).parts, "HISTORICAL_REQUEST_PATH_INVALID")
    request_path = ROOT / request_rel
    require(request_path.is_file() and not request_path.is_symlink()
            and sha_file(request_path) == dispatch.get("request_sha256"),
            "HISTORICAL_REQUEST_HASH_MISMATCH")
    request = load(request_path, "HISTORICAL_REQUEST_INVALID")
    require(request.get("attempt_id") == ATTEMPT_ID, "HISTORICAL_REQUEST_ATTEMPT_MISMATCH")
    diagnostic_path = request_path.parent / "helper-capture-receipt.diagnostic.json"
    diagnostic = load(diagnostic_path, "HISTORICAL_CAPTURE_DIAGNOSTIC_MISSING")
    require(diagnostic_path.is_file() and not diagnostic_path.is_symlink()
            and diagnostic.get("status") == "INCOMPLETE"
            and diagnostic.get("trace_complete") is False
            and diagnostic.get("archive_complete") is False
            and diagnostic.get("retained_chunks_complete") is False,
            "HISTORICAL_CAPTURE_DIAGNOSTIC_NOT_INCOMPLETE")
    return {
        "raw_prefix_bytes": len(raw),
        "raw_prefix_sha256": sha_bytes(raw),
        "dispatch_line_sha256": sha_bytes(lines[0]),
        "outcome_line_sha256": sha_bytes(lines[1]),
        "request": {"path": request_rel, "bytes": request_path.stat().st_size,
                    "sha256": sha_file(request_path)},
        "diagnostic": {"path": str(diagnostic_path.relative_to(ROOT)),
                       "bytes": diagnostic_path.stat().st_size, "sha256": sha_file(diagnostic_path),
                       "status": diagnostic.get("status"),
                       "trace_complete": diagnostic.get("trace_complete"),
                       "archive_complete": diagnostic.get("archive_complete"),
                       "retained_chunks_complete": diagnostic.get("retained_chunks_complete")},
        "dispatch": dispatch,
        "outcome": outcome,
        "failure": failure,
    }


def main() -> None:
    require(not OUTPUT.exists() and not OUTPUT.is_symlink(), "READINESS_RESTART_CANDIDATE_ALREADY_EXISTS")
    require(not CANONICAL_REVIEW.exists() and not CANONICAL_REVIEW.is_symlink(),
            "CANONICAL_RESTART_REVIEW_ALREADY_EXISTS")
    baseline_index, baseline = check_baseline()
    historical = verify_ledger_prefix()
    baseline_freeze = load(BASELINE_DIR / "source-freeze.json", "BASELINE_FREEZE_INVALID")
    baseline_manifest = load(BASELINE_DIR / "build-manifest.json", "BASELINE_BUILD_INVALID")
    baseline_qualification = load(BASELINE_DIR / "telemetry-allocation-x86.json", "BASELINE_QUALIFICATION_INVALID")
    require(baseline_qualification.get("outcome") == "PASS"
            and baseline_qualification.get("main_campaign_admitted") is False
            and baseline_qualification.get("source_freeze_sha256") == baseline["evidence/source/freeze.json"]["sha256"]
            and baseline_qualification.get("build_manifest_sha256") == baseline["evidence/build/manifest.json"]["sha256"],
            "BASELINE_QUALIFICATION_BINDING_INVALID")

    current, config, manifest = current_generation()
    freeze_sha = current["freeze_sha256"]
    manifest_sha = current["manifest_sha256"]
    qualification_path = ROOT / "evidence/qualification/telemetry-allocation-x86.json"
    qualification = load(qualification_path, "CURRENT_QUALIFICATION_INVALID")
    rebind = qualification.get("controller_context_rebind")
    require(qualification.get("outcome") == "PASS"
            and qualification.get("main_campaign_admitted") is False
            and qualification.get("source_freeze_sha256") == freeze_sha
            and qualification.get("build_manifest_sha256") == manifest_sha,
            "CURRENT_QUALIFICATION_IDENTITY_MISMATCH")
    require(isinstance(rebind, dict)
            and rebind.get("original_runtime_source_freeze_sha256") == baseline["evidence/source/freeze.json"]["sha256"]
            and rebind.get("original_runtime_build_manifest_sha256") == baseline["evidence/build/manifest.json"]["sha256"]
            and rebind.get("original_qualification_sha256") == baseline["evidence/qualification/telemetry-allocation-x86.json"]["sha256"]
            and rebind.get("worker_build_inputs_unchanged") is True
            and rebind.get("binary_bytes_identical") is True
            and rebind.get("runtime_evidence_unchanged") is True
            and rebind.get("fresh_runtime_qualification_claimed") is False,
            "CURRENT_QUALIFICATION_REBIND_PROVENANCE_INVALID")
    expected_generation = rebind.get("expected_new_generation")
    require(isinstance(expected_generation, dict)
            and expected_generation.get("source_freeze_sha256") == current["identity"]["source_freeze_sha256"]
            and expected_generation.get("build_manifest_sha256") == current["identity"]["build_manifest_sha256"]
            and expected_generation.get("worker_package_sha256") == current["identity"]["worker_package_sha256"]
            and expected_generation.get("telemetry_layer_sha256") == current["identity"]["telemetry_layer_sha256"]
            and expected_generation.get("function_prefix") == current["identity"]["function_prefix"],
            "CURRENT_QUALIFICATION_EXPECTED_GENERATION_MISMATCH")
    require(current["identity"]["worker_package_sha256"] == baseline_manifest.get("package_sha256")
            and current["identity"]["telemetry_layer_sha256"] == baseline_manifest.get("telemetry_layer_sha256"),
            "CURRENT_DEPLOYMENT_BYTES_DIFFER_FROM_QUALIFIED_BASELINE")
    require(current["index"].get("telemetry_extension_status") == "DEPLOYED",
            "CURRENT_GENERATION_EXTENSION_NOT_DEPLOYED")

    old_package = historical["dispatch"]["deployment_identity"]["package_sha256"]
    require(old_package != current["identity"]["worker_package_sha256"],
            "HISTORICAL_FAILURE_NOT_FROM_DIFFERENT_WORKER_PACKAGE")
    old_generation_index_path = next(path for path in baseline if path.endswith("/index.json"))
    original_index_path = ROOT / old_generation_index_path
    require(original_index_path.is_file() and not original_index_path.is_symlink()
            and sha_file(original_index_path) == baseline[old_generation_index_path]["sha256"],
            "ORIGINAL_DEPLOYED_GENERATION_INDEX_CHANGED")

    identity = current["identity"]
    reviewed_attempt = {
        "attempt_id": ATTEMPT_ID,
        "dispatch_line_sha256": historical["dispatch_line_sha256"],
        "outcome_line_sha256": historical["outcome_line_sha256"],
        "record_type": "OUTCOME",
        "prior_deployment_identity": historical["dispatch"]["deployment_identity"],
    }
    timestamp = datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    candidate = {
        "schema_version": 1,
        "status": "CANDIDATE_PENDING_ROOT_ENGINEERING_REVIEW",
        "decision": "CONTINUE_WITH_CURRENT_DEPLOYMENT_GENERATION",
        "block": "readiness",
        "baseline_ledger_prefix_bytes": historical["raw_prefix_bytes"],
        "baseline_ledger_prefix_sha256": historical["raw_prefix_sha256"],
        "current_generation": identity,
        "reviewed_historical_attempts": [reviewed_attempt],
        "reviewed_by": "root-engineering-review",
        "reviewed_utc": "PENDING_ROOT_ENGINEERING_REVIEW",
        "rationale": (
            "The only settled readiness attempt is retained as a failed, incomplete historical outcome. "
            "Its query preparation failed with IPC_UPLOAD_QUEUE_FULL, correctness was false, and its trace/archive/cleanup "
            "were incomplete. Its deployed worker package " + old_package + " differs from the exact worker package "
            + identity["worker_package_sha256"] + " bound to the passing finite telemetry allocation qualification "
            "and the current deployed generation. Keep the old dispatch charged and preserve its outcome; review whether "
            "to continue only with the current generation. This review does not turn the failed attempt into a success, "
            "does not admit the main campaign, and does not claim fresh runtime qualification."
        ),
        "candidate_created_utc": timestamp,
        "historical_failure_evidence": {
            "attempt_id": ATTEMPT_ID,
            "failure": historical["failure"],
            "request": historical["request"],
            "helper_capture_diagnostic": historical["diagnostic"],
            "baseline_source_freeze_sha256": baseline["evidence/source/freeze.json"]["sha256"],
            "baseline_build_manifest_sha256": baseline["evidence/build/manifest.json"]["sha256"],
            "baseline_qualification_sha256": baseline["evidence/qualification/telemetry-allocation-x86.json"]["sha256"],
        },
        "current_identity_evidence": {
            "source_freeze_sha256": freeze_sha,
            "build_manifest_sha256": manifest_sha,
            "qualification_sha256": sha_file(qualification_path),
            "generation_index_path": str(current["index_path"].relative_to(ROOT)),
            "generation_index_sha256": current["index_sha256"],
            "worker_package_sha256": identity["worker_package_sha256"],
            "telemetry_layer_sha256": identity["telemetry_layer_sha256"],
            "function_prefix": identity["function_prefix"],
            "function_names": [row["function_name"] for row in current["index"]["functions"]],
        },
        "baseline_index_sha256": EXPECTED_BASELINE_INDEX_SHA256,
        "baseline_index_status": baseline_index.get("status"),
        "canonical_destination": str(CANONICAL_REVIEW.relative_to(ROOT)),
        "canonical_receipt_written": False,
        "main_campaign_admitted": False,
        "fresh_runtime_qualification_claimed": False,
        "candidate_sha256": None,
    }
    candidate["candidate_sha256"] = hashlib.sha256(
        json.dumps(candidate, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    with OUTPUT.open("x") as stream:
        stream.write(json.dumps(candidate, indent=2, sort_keys=True) + "\n")
        stream.flush()
        os.fsync(stream.fileno())
    print(json.dumps({"status": candidate["status"], "path": str(OUTPUT.relative_to(ROOT)),
                      "candidate_sha256": candidate["candidate_sha256"],
                      "ledger_records": 2, "historical_attempt_id": ATTEMPT_ID,
                      "canonical_review_written": False}, sort_keys=True))


if __name__ == "__main__":
    main()
