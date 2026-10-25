#!/usr/bin/env python3
"""Prepare a read-only candidate extending readiness history to the deployed generation.

Requires the exact deployed generation index hash as an input. Does not invoke
AWS, modify the ledger, or write the canonical review.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
LEDGER = ROOT / "evidence/raw/readiness.jsonl"
CANONICAL = ROOT / "evidence/reviews/deployment-generation-restarts/readiness.json"
OUTPUT = HERE / "readiness-restart-review-v3-candidate.json"
FREEZE = "8b178c97e102f3bbe6390e0a07987d7525b4bd4d7d8beb4958ad6a54a8761eb3"
MANIFEST = "058aa84b25035fde26c1d0fd7881160712b81d3eb84ea7f23eeabe03b3814976"
QUALIFICATION = "2b2261bb94cb8476c89b5c1a1f9f8b2cdaa0adac77c8fa25b5154845bbd1c1e9"
LEDGER_SHA = "e86923cf0a7e443289d51573c7e130e3d014b31b12fab8f88e6bc995a3367380"
ATTEMPTS = (
    "9f80c58e-9b83-4dd6-8a16-6368ea23e671",
    "c2209c6f-0a47-4469-9598-ca8463414e0d",
    "ce54c5eb-0333-4a2b-8f80-e58992de4b52",
)
CELL = "Q3-sf2-m10240-n1"
PREFIX = "harsh-lambda-granular-v3-r10-g8b178c97e102-058aa84b"


def need(ok: bool, code: str) -> None:
    if not ok:
        raise RuntimeError(code)


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def file_ref(path: Path, expected: str | None = None) -> dict:
    need(path.is_file() and not path.is_symlink(), "EVIDENCE_MISSING_OR_SYMLINK:" + str(path))
    digest = sha(path.read_bytes())
    need(expected is None or digest == expected, "EVIDENCE_HASH_MISMATCH:" + str(path))
    return {"path": str(path.relative_to(ROOT)), "bytes": path.stat().st_size, "sha256": digest}


def read_json(path: Path, code: str) -> dict:
    try:
        value = json.loads(path.read_text())
    except Exception as exc:
        raise RuntimeError(code) from exc
    need(isinstance(value, dict), code)
    return value


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--freeze-sha256", required=True)
    parser.add_argument("--manifest-sha256", required=True)
    parser.add_argument("--qualification-sha256", required=True)
    parser.add_argument("--generation-index-sha256", required=True)
    parser.add_argument("--ledger-prefix-sha256", required=True)
    args = parser.parse_args()
    need(not OUTPUT.exists() and not OUTPUT.is_symlink(), "CANDIDATE_ALREADY_EXISTS")
    need((args.freeze_sha256, args.manifest_sha256, args.qualification_sha256, args.ledger_prefix_sha256)
         == (FREEZE, MANIFEST, QUALIFICATION, LEDGER_SHA), "APPROVED_CURRENT_INPUT_HASH_MISMATCH")

    from sys import path as sys_path
    sys_path.insert(0, str(ROOT / "python"))
    from campaign import configuration
    from deployment_generation import load_generation_index, resolve_generation

    cfg = configuration(ROOT)
    readiness = cfg["blocks"]["readiness"]
    need(readiness.get("approved_cell_caps") == {CELL: 4} and readiness.get("cap") == 2,
         "READINESS_CELL_CAP_APPROVAL_INVALID")
    freeze_path = ROOT / "evidence/source/freeze.json"
    manifest_path = ROOT / "evidence/build/manifest.json"
    qual_path = ROOT / "evidence/qualification/telemetry-allocation-x86.json"
    need(sha(freeze_path.read_bytes()) == FREEZE and sha(manifest_path.read_bytes()) == MANIFEST,
         "CURRENT_BUILD_BYTES_MISMATCH")
    manifest = read_json(manifest_path, "CURRENT_BUILD_MANIFEST_INVALID")
    need(manifest.get("source_freeze_sha256") == FREEZE, "BUILD_NOT_BOUND_TO_CURRENT_FREEZE")
    qualification = read_json(qual_path, "CURRENT_QUALIFICATION_INVALID")
    need(sha(qual_path.read_bytes()) == QUALIFICATION and qualification.get("outcome") == "PASS"
         and qualification.get("qualification_stage") == "LOCAL_PINNED_X86_READINESS"
         and qualification.get("main_campaign_admitted") is False
         and qualification.get("source_freeze_sha256") == FREEZE
         and qualification.get("build_manifest_sha256") == MANIFEST,
         "QUALIFICATION_NOT_CURRENT_OR_NOT_LOCAL")

    worker = ROOT / manifest["worker_package_path"]
    layer = ROOT / manifest["telemetry_layer_path"]
    generation = resolve_generation(ROOT, cfg, worker, layer)
    index = load_generation_index(generation, cfg)
    index_path = generation.directory / "index.json"
    index_ref = file_ref(index_path, args.generation_index_sha256)
    identity = {
        "source_freeze_sha256": generation.source_freeze_sha256,
        "build_manifest_sha256": generation.build_manifest_sha256,
        "worker_package_sha256": generation.worker_package_sha256,
        "telemetry_layer_sha256": generation.telemetry_layer_sha256,
        "function_prefix": generation.function_prefix,
    }
    need(identity["source_freeze_sha256"] == FREEZE and identity["build_manifest_sha256"] == MANIFEST
         and identity["function_prefix"] == PREFIX, "DEPLOYED_GENERATION_IDENTITY_MISMATCH")
    need(index.get("telemetry_extension_status") == "DEPLOYED", "CURRENT_GENERATION_NOT_DEPLOYED")
    funcs = index.get("functions")
    need(isinstance(funcs, list) and len(funcs) == len(cfg["matrix"]["memory_mb"])
         and {f.get("memory_mb") for f in funcs} == set(cfg["matrix"]["memory_mb"]), "DEPLOYED_FUNCTION_SET_INCOMPLETE")
    need(all(f.get("function_name", "").startswith(PREFIX) for f in funcs), "FUNCTION_PREFIX_MISMATCH")

    order_path = ROOT / "evidence/orders/readiness.json"
    try:
        order = json.loads(order_path.read_text())
    except Exception as exc:
        raise RuntimeError("READINESS_ORDER_INVALID") from exc
    need(isinstance(order, list), "READINESS_ORDER_INVALID")
    need(any(row.get("cell_id") == CELL and row.get("memory_mb") == 10240 for row in order),
         "TARGET_CELL_ORDER_INVALID")

    ledger_bytes = LEDGER.read_bytes()
    need(ledger_bytes.endswith(b"\n") and sha(ledger_bytes) == LEDGER_SHA == args.ledger_prefix_sha256,
         "READINESS_LEDGER_PREFIX_CHANGED")
    lines = ledger_bytes.splitlines(keepends=True)
    need(len(lines) == 6 and all(line.endswith(b"\n") for line in lines), "LEDGER_NOT_EXACT_THREE_SETTLED_ATTEMPTS")
    rows = [json.loads(line) for line in lines]
    dispatches, outcomes = {}, {}
    for row in rows:
        need(row.get("block") == "readiness" and row.get("cell_id") == CELL, "HISTORICAL_LEDGER_SCOPE_MISMATCH")
        attempt = row.get("attempt_id")
        if row.get("record_type") == "DISPATCH":
            need(attempt not in dispatches, "DUPLICATE_DISPATCH")
            dispatches[attempt] = row
        elif row.get("record_type") in ("OUTCOME", "RESOLUTION"):
            need(attempt not in outcomes, "DUPLICATE_OUTCOME")
            outcomes[attempt] = row
        else:
            raise RuntimeError("HISTORICAL_LEDGER_RECORD_TYPE_INVALID")
    need(set(dispatches) == set(ATTEMPTS) and set(outcomes) == set(ATTEMPTS), "HISTORICAL_ATTEMPT_SET_MISMATCH")

    need(CANONICAL.is_file() and not CANONICAL.is_symlink(), "PRIOR_RESTART_REVIEW_MISSING")
    old_review = read_json(CANONICAL, "PRIOR_RESTART_REVIEW_INVALID")
    old_ref = file_ref(CANONICAL)
    need(old_review.get("status") == "ENGINEERING_REVIEWED_RESTART_APPROVED"
         and old_review.get("decision") == "CONTINUE_WITH_CURRENT_DEPLOYMENT_GENERATION"
         and old_review.get("block") == "readiness", "PRIOR_RESTART_REVIEW_SCHEMA_INVALID")
    prior_n = old_review.get("baseline_ledger_prefix_bytes")
    need(isinstance(prior_n, int) and 0 < prior_n < len(ledger_bytes)
         and sha(ledger_bytes[:prior_n]) == old_review.get("baseline_ledger_prefix_sha256"),
         "PRIOR_REVIEW_PREFIX_NO_LONGER_MATCHES")

    historical = []
    historical_flags = []
    for attempt in ATTEMPTS:
        dispatch, outcome = dispatches[attempt], outcomes[attempt]
        obs = outcome.get("observation", {})
        qual = outcome.get("qualification", {})
        need(obs.get("archive_complete") is False and obs.get("correctness_success") is False
             and obs.get("benchmark_eligible") is False and qual.get("benchmark_eligible") is False
             and qual.get("query_correct") is False, "HISTORICAL_FAILURE_FLAGS_CHANGED")
        package = dispatch.get("deployment_identity", {}).get("package_sha256")
        need(isinstance(package, str) and package and package != identity["worker_package_sha256"],
             "HISTORICAL_DISPATCH_NOT_PRIOR_PACKAGE")
        dispatch_index = next(i for i, row in enumerate(rows) if row is dispatch)
        outcome_index = next(i for i, row in enumerate(rows) if row is outcome)
        historical.append({
            "attempt_id": attempt,
            "dispatch_line_sha256": sha(lines[dispatch_index]),
            "outcome_line_sha256": sha(lines[outcome_index]),
            "record_type": outcome["record_type"],
            "prior_deployment_identity": dispatch["deployment_identity"],
        })
        historical_flags.append({
            "attempt_id": attempt,
            "observation_flags_as_recorded": {k: obs.get(k) for k in
                ("cleanup_success", "archive_complete", "benchmark_eligible", "correctness_success")},
            "qualification_flags_as_recorded": {k: qual.get(k) for k in
                ("benchmark_eligible", "query_correct", "archive_complete", "cleanup_success")},
        })

    evidence = [file_ref(freeze_path, FREEZE), file_ref(manifest_path, MANIFEST),
        file_ref(qual_path, QUALIFICATION), index_ref, file_ref(LEDGER, LEDGER_SHA), old_ref,
        file_ref(order_path), file_ref(Path(__file__))]
    candidate = {
        "schema_version": 1,
        "status": "CANDIDATE_PENDING_ROOT_ENGINEERING_REVIEW",
        "decision": "CONTINUE_WITH_CURRENT_DEPLOYMENT_GENERATION",
        "block": "readiness",
        "baseline_ledger_prefix_bytes": len(ledger_bytes),
        "baseline_ledger_prefix_sha256": sha(ledger_bytes),
        "current_generation": identity,
        "reviewed_historical_attempts": historical,
        "historical_flags_as_recorded": historical_flags,
        "reviewed_by": "root-engineering-review",
        "reviewed_utc": "PENDING_ROOT_ENGINEERING_REVIEW",
        "rationale": ("Preserve all three settled attempts from older deployment generations as historical failed or incomplete records. "
            "Their dispatches remain charged against lifetime cell caps; no failure is refunded or cleared. "
            "The new generation is bound to the accepted local controller-only qualification and deployed function index. "
            "This does not admit the main campaign or claim fresh runtime qualification."),
        "candidate_created_utc": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "historical_attempts": list(ATTEMPTS),
        "current_identity_evidence": {
            "source_freeze_sha256": FREEZE, "build_manifest_sha256": MANIFEST,
            "qualification_sha256": QUALIFICATION, "generation_index_path": index_ref["path"],
            "generation_index_sha256": index_ref["sha256"], "worker_package_sha256": identity["worker_package_sha256"],
            "telemetry_layer_sha256": identity["telemetry_layer_sha256"], "function_prefix": identity["function_prefix"],
            "function_names": [f["function_name"] for f in funcs],
        },
        "historical_prefix_evidence": {
            "ledger_path": str(LEDGER.relative_to(ROOT)), "ledger_bytes": len(ledger_bytes),
            "ledger_sha256": sha(ledger_bytes), "previous_review_path": str(CANONICAL.relative_to(ROOT)),
            "previous_review_sha256": old_ref["sha256"], "prior_review_prefix_bytes": prior_n,
            "prior_review_prefix_sha256": old_review["baseline_ledger_prefix_sha256"],
        },
        "evidence": evidence,
        "canonical_destination": str(CANONICAL.relative_to(ROOT)),
        "canonical_receipt_written": False,
        "main_campaign_admitted": False,
        "fresh_runtime_qualification_claimed": False,
        "candidate_sha256": None,
    }
    candidate["candidate_sha256"] = sha(json.dumps(candidate, sort_keys=True, separators=(",", ":")).encode())
    with OUTPUT.open("x") as stream:
        stream.write(json.dumps(candidate, indent=2, sort_keys=True) + "\n")
        stream.flush()
        os.fsync(stream.fileno())
    print(json.dumps({"status": candidate["status"], "path": str(OUTPUT.relative_to(ROOT)),
        "candidate_sha256": candidate["candidate_sha256"], "ledger_records": len(rows),
        "historical_attempts": list(ATTEMPTS), "canonical_review_written": False}, sort_keys=True))


if __name__ == "__main__":
    main()
