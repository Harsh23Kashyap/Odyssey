#!/usr/bin/env python3
"""Read the combined dispatch budget and record reviewed auditor sessions.

This utility never calls AWS and never invokes Lambda. The read-only default
prints a count snapshot. `--record-dispatch` is guarded by an explicit root
review and a cross-ledger bridge so a standalone analysis ledger cannot become
invisible to the query controller's 15,584-call ceiling.
"""
from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import sys
import time
import uuid

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
CONFIG_PATH = ROOT / "config/campaign.json"
LEDGER = HERE / "analysis-ledger.jsonl"
GLOBAL_CEILING = 15_584
ANALYSIS_CEILING = 1_536


def canonical(value: object) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=True, allow_nan=False).encode("utf-8")


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def digest_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while block := stream.read(1024 * 1024):
            digest.update(block)
    return digest.hexdigest()


def read_config(path: Path, *, current: bool = False) -> tuple[dict, str]:
    raw = path.read_bytes()
    config = json.loads(raw)
    if (not isinstance(config, dict) or not isinstance(config.get("campaign_id"), str)
            or (current and config.get("campaign_id") != "lambda-granular-v3-capture-r10")
            or config.get("attempt_ceiling") != GLOBAL_CEILING or not isinstance(config.get("blocks"), dict)):
        raise ValueError("ACTIVE_CAMPAIGN_CONFIG_IDENTITY_MISMATCH")
    return config, sha(raw)


def ledger_path(root: Path, block: str) -> Path:
    return root / ("evidence/sealed-reserve" if block == "reserve" else "evidence/raw") / (block + ".jsonl")


def count_ledger(path: Path, *, reserve_root: Path | None = None) -> dict:
    if path.is_symlink():
        raise ValueError("LEDGER_SYMLINK_FORBIDDEN")
    if not path.exists():
        return {"dispatches": 0, "bytes": 0, "sha256": sha(b""), "terminal_rows": 0}
    if reserve_root is not None:
        # Follow the campaign's sealed-ledger count-only access path. It records
        # access metadata but never exports reserve records or outcome contents.
        sys.path.insert(0, str(ROOT / "python"))
        from archive import assert_readable
        assert_readable(path, reserve_root, integrity_only=True, audit_root=ROOT)
    digest = hashlib.sha256()
    dispatch_ids = set()
    dispatches = 0
    terminal_rows = 0
    size = 0
    with path.open("rb") as stream:
        for line_number, line in enumerate(stream, 1):
            size += len(line)
            digest.update(line)
            if not line.endswith(b"\n"):
                raise ValueError(f"TORN_LEDGER_RECORD:{path}:{line_number}")
            try:
                row = json.loads(line)
            except (ValueError, UnicodeDecodeError) as error:
                raise ValueError(f"INVALID_LEDGER_RECORD:{path}:{line_number}") from error
            if not isinstance(row, dict) or not isinstance(row.get("record_type"), str):
                raise ValueError(f"LEDGER_RECORD_SHAPE:{path}:{line_number}")
            if row["record_type"] == "DISPATCH":
                attempt = row.get("attempt_id")
                if not isinstance(attempt, str) or attempt in dispatch_ids:
                    raise ValueError(f"DUPLICATE_OR_INVALID_DISPATCH_ID:{path}:{line_number}")
                dispatch_ids.add(attempt)
                dispatches += 1
            elif row["record_type"] in {"OUTCOME", "RESOLUTION"}:
                terminal_rows += 1
    return {"dispatches": dispatches, "bytes": size, "sha256": digest.hexdigest(),
            "terminal_rows": terminal_rows}


def query_snapshot() -> dict:
    config, config_sha = read_config(CONFIG_PATH, current=True)
    roots = {ROOT.resolve()}
    for relative in config.get("related_campaign_roots", []):
        roots.add((ROOT / relative).resolve())
    campaigns = []
    aggregate = 0
    expected_blocks = set(config["blocks"])
    for root in sorted(roots, key=str):
        related_path = root / "config/campaign.json"
        related, related_sha = read_config(related_path)
        if (related.get("attempt_ceiling") != GLOBAL_CEILING
                or set(related.get("blocks", {})) != expected_blocks):
            raise ValueError("RELATED_CAMPAIGN_BUDGET_SHAPE_MISMATCH")
        by_block = {}
        for block in sorted(expected_blocks):
            row = count_ledger(ledger_path(root, block), reserve_root=root if block == "reserve" else None)
            by_block[block] = row
            aggregate += row["dispatches"]
        campaigns.append({"campaign_id": related.get("campaign_id"), "root": str(root),
                          "config_sha256": related_sha, "dispatches_by_block": by_block,
                          "total_dispatches": sum(v["dispatches"] for v in by_block.values())})
    analysis = count_ledger(LEDGER)
    total = aggregate + analysis["dispatches"]
    result = {
        "schema_version": 1,
        "snapshot_utc_ns": time.time_ns(),
        "active_campaign_config_sha256": config_sha,
        "controller_source_sha256": digest_file(ROOT / "python/controller.py"),
        "attempt_ceiling": GLOBAL_CEILING,
        "analysis_dispatch_ceiling": ANALYSIS_CEILING,
        "query_dispatches": aggregate,
        "analysis_dispatches": analysis["dispatches"],
        "combined_dispatches": total,
        "remaining_global": max(0, GLOBAL_CEILING - total),
        "remaining_analysis": max(0, ANALYSIS_CEILING - analysis["dispatches"]),
        "analysis_ledger_sha256": analysis["sha256"],
        "campaigns": campaigns,
        "reserve_semantics": "reserve ledgers are parsed only for DISPATCH counts; record contents are not printed or exported",
        "read_only": True,
    }
    fingerprint_payload = {
        "active_campaign_config_sha256": config_sha,
        "controller_source_sha256": result["controller_source_sha256"],
        "campaigns": [
            {"campaign_id": campaign["campaign_id"], "config_sha256": campaign["config_sha256"],
             "dispatches_by_block": {block: {"dispatches": row["dispatches"], "sha256": row["sha256"]}
                                     for block, row in campaign["dispatches_by_block"].items()}}
            for campaign in campaigns
        ],
        "analysis_dispatches": analysis["dispatches"],
        "analysis_ledger_sha256": analysis["sha256"],
    }
    result["snapshot_fingerprint"] = sha(canonical(fingerprint_payload))
    return result


def validate_job_plan(path: Path) -> tuple[dict, str]:
    if path.is_symlink() or not path.is_file():
        raise ValueError("JOB_PLAN_MISSING_OR_SYMLINK")
    raw = path.read_bytes()
    plan = json.loads(raw)
    if not isinstance(plan, dict) or plan.get("schema_version") != 1:
        raise ValueError("JOB_PLAN_SCHEMA")
    try:
        sid = str(uuid.UUID(plan["session_id"]))
    except (ValueError, KeyError, TypeError, AttributeError) as error:
        raise ValueError("JOB_PLAN_SESSION_ID") from error
    if sid != plan["session_id"]:
        raise ValueError("JOB_PLAN_SESSION_ID_NOT_CANONICAL")
    jobs = plan.get("jobs")
    if not isinstance(jobs, list) or not 1 <= len(jobs) <= 64:
        raise ValueError("JOB_PLAN_JOB_COUNT")
    seen = set()
    reserve_present = False
    for index, job in enumerate(jobs):
        if (not isinstance(job, dict) or job.get("job_number") != index
                or job.get("session_id") != sid or not isinstance(job.get("manifest"), dict)):
            raise ValueError("JOB_PLAN_JOB_IDENTITY")
        mode = job.get("mode")
        manifest = job["manifest"]
        if mode == "ANALYSIS":
            if manifest.get("block") == "reserve" or manifest.get("audit_mode") == "INTEGRITY_ONLY":
                raise ValueError("RESERVE_MUST_USE_SEALED_INTEGRITY_MODE")
        elif mode == "INTEGRITY_ONLY":
            if manifest.get("block") != "reserve":
                raise ValueError("INTEGRITY_ONLY_REQUIRES_SEALED_RESERVE")
            reserve_present = True
        else:
            raise ValueError("JOB_PLAN_MODE")
        attempt = manifest.get("attempt_id")
        try:
            if str(uuid.UUID(attempt)) != attempt:
                raise ValueError
        except (ValueError, TypeError, AttributeError) as error:
            raise ValueError("JOB_PLAN_ATTEMPT_ID") from error
        if attempt in seen:
            raise ValueError("JOB_PLAN_DUPLICATE_ATTEMPT")
        seen.add(attempt)
    return {"plan": plan, "sha256": sha(raw), "reserve_present": reserve_present}, sha(raw)


def _load_review(path: Path, expected_sha: str, package: dict, plan_sha: str) -> dict:
    if path.is_symlink() or not path.is_file():
        raise ValueError("ADMISSION_REVIEW_MISSING_OR_SYMLINK")
    raw = path.read_bytes()
    if sha(raw) != expected_sha:
        raise ValueError("ADMISSION_REVIEW_SHA_MISMATCH")
    review = json.loads(raw)
    expected = {
        "status": "APPROVED",
        "action": "RECORD_ANALYSIS_DISPATCH",
        "analysis_max_sessions": ANALYSIS_CEILING,
        "global_attempt_ceiling": GLOBAL_CEILING,
        "package_sha256": package["package_sha256"],
        "source_manifest_sha256": package["source_manifest_sha256"],
        "dependency_lock_sha256": package["dependency_lock_sha256"],
        "deployment_config_sha256": package["deployment_config_sha256"],
        "build_receipt_sha256": package["build_receipt_sha256"],
        "job_plan_sha256": plan_sha,
        "workflow_scripts": package["workflow_scripts"],
    }
    if any(review.get(k) != v for k, v in expected.items()):
        raise ValueError("ADMISSION_REVIEW_SCOPE_MISMATCH")
    if review.get("published_function_version") is None or review.get("function_arn") is None:
        raise ValueError("ADMISSION_REVIEW_DEPLOYMENT_PIN_MISSING")
    package_sha = package["package_sha256"]
    expected_name = f"harsh-lambda-granular-v3-r10-analysis-{package_sha[:12]}"
    expected_arn_prefix = f"arn:aws:lambda:us-west-1:356764711652:function:{expected_name}:"
    published_version = str(review["published_function_version"])
    if (not published_version.isdigit() or review.get("function_name") != expected_name
            or not str(review["function_arn"]).startswith(expected_arn_prefix)
            or not str(review["function_arn"]).endswith(":" + published_version)):
        raise ValueError("ADMISSION_REVIEW_FUNCTION_IDENTITY_MISMATCH")
    if review.get("cross_ledger_mode") not in {"QUERY_DISPATCH_FROZEN", "CONTROLLER_COUNTS_ANALYSIS_LEDGER"}:
        raise ValueError("CROSS_LEDGER_MODE_NOT_APPROVED")
    current_controller_sha = digest_file(ROOT / "python/controller.py")
    if review.get("controller_source_sha256") != current_controller_sha:
        raise ValueError("CONTROLLER_SOURCE_CHANGED_AFTER_ADMISSION_REVIEW")
    snapshot = query_snapshot()
    if (review.get("snapshot_query_dispatches") != snapshot["query_dispatches"]
            or review.get("snapshot_analysis_dispatches") != snapshot["analysis_dispatches"]
            or review.get("snapshot_combined_dispatches") != snapshot["combined_dispatches"]
            or review.get("snapshot_fingerprint") != snapshot["snapshot_fingerprint"]):
        raise ValueError("ADMISSION_REVIEW_BUDGET_SNAPSHOT_STALE")
    if review["cross_ledger_mode"] == "QUERY_DISPATCH_FROZEN":
        freeze = review.get("query_dispatch_freeze_receipt")
        if not isinstance(freeze, dict) or not freeze.get("path") or not freeze.get("sha256"):
            raise ValueError("QUERY_DISPATCH_FREEZE_RECEIPT_MISSING")
        freeze_path = (ROOT / freeze["path"]).resolve()
        if not freeze_path.is_relative_to(ROOT) or not freeze_path.is_file() or digest_file(freeze_path) != freeze["sha256"]:
            raise ValueError("QUERY_DISPATCH_FREEZE_RECEIPT_PIN_MISMATCH")
        proof = json.loads(freeze_path.read_bytes())
        _, active_config_sha = read_config(CONFIG_PATH)
        if (proof.get("status") != "APPROVED" or proof.get("operation") != "QUERY_DISPATCH_CLOSED"
                or proof.get("campaign_config_sha256") != active_config_sha
                or proof.get("controller_source_sha256") != current_controller_sha
                or proof.get("no_future_query_dispatches") is not True
                or proof.get("query_dispatches_at_close") != snapshot["query_dispatches"]):
            raise ValueError("QUERY_DISPATCH_FREEZE_RECEIPT_INVALID")
    else:
        controller_text = (ROOT / "python/controller.py").read_text("utf-8")
        if (review.get("controller_counts_analysis_ledger") is not True
                or "analysis-ledger.jsonl" not in controller_text):
            raise ValueError("ANALYSIS_LEDGER_BRIDGE_NOT_ASSERTED")
    return review


def _shared_lock_path() -> Path:
    config, _ = read_config(CONFIG_PATH)
    roots = {ROOT.resolve(), *((ROOT / item).resolve() for item in config.get("related_campaign_roots", []))}
    common = Path(os.path.commonpath([str(path) for path in roots]))
    return common / "evidence/locks/shared-dispatch-budget.lock"


def _record_dispatch(plan_info: dict, package: dict, review: dict) -> dict:
    plan = plan_info["plan"]
    if plan_info["reserve_present"] and review.get("reserve_integrity_only_authorized") is not True:
        raise ValueError("RESERVE_INTEGRITY_ROUTE_NOT_EXPLICITLY_REVIEWED")
    if plan_info["reserve_present"] and review.get("reserve_human_readable_output") is not False:
        raise ValueError("RESERVE_OUTPUT_NOT_SEALED")
    lock_path = _shared_lock_path()
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with lock_path.open("a+b") as lock:
        try:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise RuntimeError("ANOTHER_SHARED_DISPATCH_ADMISSION_IS_ACTIVE") from error
        try:
            snapshot = query_snapshot()
            if review.get("snapshot_fingerprint") != snapshot["snapshot_fingerprint"]:
                raise ValueError("ADMISSION_REVIEW_BUDGET_CHANGED_DURING_ADMISSION")
            if snapshot["combined_dispatches"] >= GLOBAL_CEILING:
                raise RuntimeError("GLOBAL_15584_DISPATCH_CAP_REACHED")
            if snapshot["analysis_dispatches"] >= ANALYSIS_CEILING:
                raise RuntimeError("ANALYSIS_1536_SESSION_CAP_REACHED")
            if LEDGER.is_symlink():
                raise ValueError("ANALYSIS_LEDGER_SYMLINK_FORBIDDEN")
            if LEDGER.exists():
                with LEDGER.open("rb") as stream:
                    for line in stream:
                        row = json.loads(line)
                        if row.get("record_type") == "DISPATCH" and row.get("attempt_id") == plan["session_id"]:
                            raise ValueError("ANALYSIS_SESSION_ALREADY_DISPATCHED")
            row = {
                "record_type": "DISPATCH", "schema_version": 1, "block": "analysis",
                "campaign_id": "lambda-granular-v3-capture-r10",
                "attempt_id": plan["session_id"], "session_id": plan["session_id"],
                "dispatch_started_utc_ns": time.time_ns(),
                "job_count": len(plan["jobs"]), "job_plan_sha256": plan_info["sha256"],
                "reserve_integrity_only": plan_info["reserve_present"],
                "function_arn": review["function_arn"],
                "published_function_version": str(review["published_function_version"]),
                "package_sha256": package["package_sha256"],
                "source_manifest_sha256": package["source_manifest_sha256"],
                "global_attempt_ceiling": GLOBAL_CEILING,
                "analysis_session_ceiling": ANALYSIS_CEILING,
                "pre_dispatch_combined_count": snapshot["combined_dispatches"],
                "pre_dispatch_query_count": snapshot["query_dispatches"],
                "pre_dispatch_analysis_count": snapshot["analysis_dispatches"],
            }
            line = canonical(row) + b"\n"
            fd = os.open(LEDGER, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
            try:
                with os.fdopen(fd, "ab", closefd=False) as stream:
                    stream.write(line)
                    stream.flush()
                    os.fsync(stream.fileno())
            finally:
                os.close(fd)
            return {"status": "DISPATCH_RECORDED_ONLY_NO_INVOKE", "dispatch": row,
                    "dispatch_sha256": sha(line), "ledger": str(LEDGER.relative_to(ROOT)),
                    "invoke_performed": False}
        finally:
            fcntl.flock(lock.fileno(), fcntl.LOCK_UN)


def _record_terminal(session_id: str, terminal_type: str, status: str,
                     evidence_path: Path) -> dict:
    try:
        if str(uuid.UUID(session_id)) != session_id:
            raise ValueError
    except (ValueError, TypeError, AttributeError) as error:
        raise ValueError("TERMINAL_SESSION_ID_INVALID") from error
    if terminal_type not in {"OUTCOME", "RESOLUTION"}:
        raise ValueError("TERMINAL_RECORD_TYPE")
    if terminal_type == "OUTCOME" and status not in {"COMPLETED", "PARTIAL", "FAILED_DEFINITE"}:
        raise ValueError("OUTCOME_STATUS")
    if terminal_type == "RESOLUTION" and status != "AMBIGUOUS_RESOLVED":
        raise ValueError("RESOLUTION_STATUS")
    if evidence_path.is_symlink() or not evidence_path.is_file():
        raise ValueError("TERMINAL_EVIDENCE_MISSING_OR_SYMLINK")
    resolved = evidence_path.resolve()
    if not resolved.is_relative_to(ROOT):
        raise ValueError("TERMINAL_EVIDENCE_OUTSIDE_CAPTURE_ROOT")
    raw = resolved.read_bytes()
    if len(raw) > 1_048_576:
        raise ValueError("TERMINAL_EVIDENCE_SIZE_CAP")
    evidence = json.loads(raw)
    if (not isinstance(evidence, dict) or evidence.get("schema_version") != 1
            or evidence.get("session_id") != session_id or evidence.get("terminal_status") != status):
        raise ValueError("TERMINAL_EVIDENCE_IDENTITY_MISMATCH")
    lock_path = _shared_lock_path()
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with lock_path.open("a+b") as lock:
        try:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise RuntimeError("ANOTHER_SHARED_DISPATCH_ADMISSION_IS_ACTIVE") from error
        try:
            dispatch = None
            terminal_exists = False
            if LEDGER.exists():
                with LEDGER.open("rb") as stream:
                    for line_number, line in enumerate(stream, 1):
                        if not line.endswith(b"\n"):
                            raise ValueError(f"TORN_ANALYSIS_LEDGER:{line_number}")
                        row = json.loads(line)
                        if row.get("attempt_id") == session_id:
                            if row.get("record_type") == "DISPATCH":
                                if dispatch is not None:
                                    raise ValueError("DUPLICATE_ANALYSIS_DISPATCH")
                                dispatch = row
                            elif row.get("record_type") in {"OUTCOME", "RESOLUTION"}:
                                terminal_exists = True
            if dispatch is None:
                raise ValueError("TERMINAL_WITHOUT_DISPATCH")
            if terminal_exists:
                raise ValueError("ANALYSIS_SESSION_ALREADY_TERMINAL")
            if dispatch.get("reserve_integrity_only") and (
                    evidence.get("reserve_human_readable") is not False
                    or evidence.get("sealed_integrity_only") is not True):
                raise ValueError("RESERVE_TERMINAL_EVIDENCE_NOT_SEALED")
            row = {
                "record_type": terminal_type, "schema_version": 1, "block": "analysis",
                "campaign_id": "lambda-granular-v3-capture-r10",
                "attempt_id": session_id, "session_id": session_id,
                "terminal_status": status, "terminal_utc_ns": time.time_ns(),
                "evidence_path": str(resolved.relative_to(ROOT)),
                "evidence_sha256": sha(raw),
                "dispatch_sha256": sha(canonical(dispatch) + b"\n"),
                "package_sha256": dispatch["package_sha256"],
                "published_function_version": dispatch["published_function_version"],
            }
            line = canonical(row) + b"\n"
            fd = os.open(LEDGER, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
            try:
                with os.fdopen(fd, "ab", closefd=False) as stream:
                    stream.write(line)
                    stream.flush()
                    os.fsync(stream.fileno())
            finally:
                os.close(fd)
            return {"status": "TERMINAL_RECORDED", "record": row,
                    "record_sha256": sha(line), "invoke_performed": False}
        finally:
            fcntl.flock(lock.fileno(), fcntl.LOCK_UN)


def main() -> int:
    ap = argparse.ArgumentParser()
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--snapshot", action="store_true", help="read-only combined count snapshot (default)")
    mode.add_argument("--record-dispatch", action="store_true", help="fsync a reviewed DISPATCH row only; never invokes AWS")
    mode.add_argument("--record-terminal", action="store_true", help="fsync reviewed OUTCOME/RESOLUTION evidence only; never invokes AWS")
    ap.add_argument("--job-plan", type=Path)
    ap.add_argument("--package-dir", type=Path, default=HERE / "package")
    ap.add_argument("--review-receipt", type=Path)
    ap.add_argument("--review-sha256")
    ap.add_argument("--session-id")
    ap.add_argument("--terminal-type", choices=("OUTCOME", "RESOLUTION"))
    ap.add_argument("--terminal-status", choices=("COMPLETED", "PARTIAL", "FAILED_DEFINITE", "AMBIGUOUS_RESOLVED"))
    ap.add_argument("--terminal-evidence", type=Path)
    args = ap.parse_args()
    if not args.record_dispatch:
        if args.record_terminal:
            required = (args.session_id, args.terminal_type, args.terminal_status, args.terminal_evidence)
            if any(value is None for value in required):
                raise SystemExit("--record-terminal requires --session-id, --terminal-type, --terminal-status, and --terminal-evidence")
            print(json.dumps(_record_terminal(args.session_id, args.terminal_type,
                                              args.terminal_status, args.terminal_evidence), sort_keys=True, indent=2))
            return 0
        snapshot = query_snapshot()
        compact = {key: snapshot[key] for key in (
            "snapshot_utc_ns", "attempt_ceiling", "analysis_dispatch_ceiling", "query_dispatches",
            "analysis_dispatches", "combined_dispatches", "remaining_global", "remaining_analysis",
            "controller_source_sha256", "active_campaign_config_sha256", "analysis_ledger_sha256",
            "snapshot_fingerprint", "read_only")}
        compact["campaigns"] = [
            {"campaign_id": row["campaign_id"], "root": row["root"],
             "dispatches": row["total_dispatches"],
             "nonzero_blocks": {block: value["dispatches"] for block, value in row["dispatches_by_block"].items()
                                if value["dispatches"]}}
            for row in snapshot["campaigns"]]
        print(json.dumps(compact, sort_keys=True, indent=2))
        return 0
    if not args.job_plan or not args.review_receipt or not args.review_sha256:
        raise SystemExit("--record-dispatch requires --job-plan, --review-receipt, and exact --review-sha256")
    receipt_path = args.package_dir / "build-receipt.json"
    zip_path = args.package_dir / "auditor.zip"
    source_manifest_path = args.package_dir / "source-manifest.json"
    dependency_lock_path = args.package_dir / "dependency-lock.json"
    spec = json.loads(receipt_path.read_bytes())
    config_raw = (args.package_dir / "deployment-config.json").read_bytes()
    if (digest_file(zip_path) != spec.get("package_sha256")
            or digest_file(source_manifest_path) != spec.get("source_manifest_sha256")
            or digest_file(dependency_lock_path) != spec.get("dependency_lock_sha256")
            or sha(config_raw) != spec.get("deployment_config_sha256")
            or spec.get("mock_tests", {}).get("status") != "PASS"
            or spec.get("deployment_mock_tests", {}).get("status") != "PASS"
            or spec.get("package_import", {}).get("status") != "PASS"):
        raise ValueError("PACKAGE_BUILD_RECEIPT_INVALID")
    workflow_scripts = {
        "package_builder.py": digest_file(HERE / "package_builder.py"),
        "deploy_auditor.py": digest_file(HERE / "deploy_auditor.py"),
        "admission.py": digest_file(Path(__file__).resolve()),
        "test_deploy_recipe.py": digest_file(HERE / "test_deploy_recipe.py"),
    }
    if spec.get("workflow_scripts") != workflow_scripts:
        raise ValueError("ADMISSION_WORKFLOW_SCRIPT_HASH_MISMATCH")
    package = {
        "package_sha256": spec["package_sha256"],
        "source_manifest_sha256": spec["source_manifest_sha256"],
        "dependency_lock_sha256": spec["dependency_lock_sha256"],
        "deployment_config_sha256": sha(config_raw),
        "build_receipt_sha256": digest_file(receipt_path),
        "workflow_scripts": spec["workflow_scripts"],
    }
    plan_info, plan_sha = validate_job_plan(args.job_plan)
    review = _load_review(args.review_receipt, args.review_sha256, package, plan_sha)
    print(json.dumps(_record_dispatch(plan_info, package, review), sort_keys=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
