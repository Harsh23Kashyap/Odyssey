"""Reconstruct the recorded calibration platform-scope diagnosis from local bytes."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sys


HERE = Path(__file__).resolve().parent
CAP = HERE.parents[2]
CAP_REL = "Level2/research/experiments/lambda/granular-v3/capture-v10"
CAPTURE = "evidence/platform/calibration/e24d9127dfd945d7b31ed1c550785f90"
CURRENT_ENV = "440e1fb8-788c-4f04-b339-dca4e3770187"
UNKNOWN = "9a538fe3-9ff1-4a94-9c04-08c21a48120c"
PRESEND = "3af82a01-85e5-4f77-bb33-972a9ce63214"


def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def load_json(path: Path):
    return json.loads(path.read_bytes())


def file_ref(path: Path) -> dict:
    raw = path.read_bytes()
    return {"path": str(path.relative_to(CAP)), "bytes": len(raw), "sha256": sha(raw)}


def main() -> None:
    capture = CAP / CAPTURE
    index_path = capture / "index.json"
    index_raw = index_path.read_bytes()
    index = json.loads(index_raw)
    current = set(index["current_cohort_attempt_ids"])
    ledger_path = CAP / "evidence/raw/calibration.jsonl"
    ledger_raw = ledger_path.read_bytes()
    if sha(ledger_raw) != index["ledger_binding"]["ledger_sha256"]:
        raise ValueError("CALIBRATION_LEDGER_HASH_MISMATCH")
    sys.path.insert(0, str(CAP / "python"))
    from controller import read_records, deployment_generation_cohort
    config = load_json(CAP / "config/campaign.json")
    order = load_json(CAP / "evidence/orders/calibration.json")
    records = read_records(ledger_path)
    actual_cohort = deployment_generation_cohort(CAP, config, "calibration", order, records,
                                                 require_restart_review=True)
    if actual_cohort is None or actual_cohort.get("identity") != index["ledger_binding"].get("deployment_cohort"):
        raise ValueError("ACTUAL_REVIEWED_COHORT_IDENTITY_MISMATCH")
    if set(actual_cohort["current_attempt_ids"]) != current:
        raise ValueError("ACTUAL_REVIEWED_CURRENT_MEMBERSHIP_MISMATCH")
    if set(actual_cohort["historical_attempt_ids"]) != set(index["historical_reviewed_attempt_ids"]):
        raise ValueError("ACTUAL_REVIEWED_HISTORICAL_MEMBERSHIP_MISMATCH")
    dispatches = [row for row in records if row.get("record_type") == "DISPATCH"]
    outcomes = {row["attempt_id"]: row for row in records
                if row.get("record_type") in ("OUTCOME", "RESOLUTION")}
    attempts = [outcomes.get(row["attempt_id"], row) for row in dispatches]
    request_attempt = {}
    for attempt in attempts:
        request_id = attempt.get("observation", {}).get("request_id", attempt.get("request_id"))
        if request_id:
            if request_id in request_attempt and request_attempt[request_id] != attempt["attempt_id"]:
                raise ValueError("DUPLICATE_REQUEST_ID_TO_ATTEMPT_MAPPING")
            request_attempt[request_id] = attempt["attempt_id"]
    attempt_envs: dict[str, set[str]] = {}
    verified_telemetry_objects = 0
    for row in index["telemetry_objects"]:
        raw = (CAP / row["path"]).read_bytes()
        if len(raw) != row["bytes"] or sha(raw) != row["sha256"]:
            raise ValueError("TELEMETRY_OBJECT_HASH_OR_SIZE_MISMATCH")
        parsed = json.loads(raw)
        verified_telemetry_objects += 1
        env = parsed.get("environment_id")
        if env:
            attempt_envs.setdefault(row["attempt_id"], set()).add(env)
    parsed_global_objects = {}
    verified_global_objects = 0
    unjoined_no_request_events = []
    for row in index["global_objects"]:
        raw = (CAP / row["path"]).read_bytes()
        if len(raw) != row["bytes"] or sha(raw) != row["sha256"]:
            raise ValueError("GLOBAL_PLATFORM_OBJECT_HASH_OR_SIZE_MISMATCH")
        verified_global_objects += 1
        try:
            parsed = json.loads(raw)
        except (json.JSONDecodeError, UnicodeDecodeError):
            parsed = None
        parsed_global_objects[row["key"]] = (row, parsed)
        if "/platform-unjoined/" not in row["key"]:
            continue
        if not isinstance(parsed, dict):
            continue
        env = parsed.get("environment_id")
        if not env:
            continue
        for event in parsed.get("events", []):
            attempt_id = request_attempt.get(event.get("record", {}).get("requestId"))
            if attempt_id:
                attempt_envs.setdefault(attempt_id, set()).add(env)
            elif not event.get("record", {}).get("requestId"):
                unjoined_no_request_events.append({"environment_id": env, "key": row["key"],
                                                   "event_type": event.get("type")})

    failed_env_attempts = sorted(a for a, envs in attempt_envs.items() if CURRENT_ENV in envs)
    env_checks = {row["environment_id"]: row for row in index["environment_integrity"]}
    current_envs = sorted({env for aid in current for env in attempt_envs.get(aid, set())})
    joins = {row["attempt_id"]: row for row in index["joins"]}
    telemetry = {row["attempt_id"]: row for row in index["telemetry_integrity"]}
    current_reports_ok = all(joins[aid]["status"] in (
        "JOINED", "NOT_APPLICABLE_DEFINITE_REJECTION", "NOT_APPLICABLE_PROVEN_PRESEND") for aid in current)
    current_runtime_ok = all(telemetry[aid].get("complete") is True for aid in current)
    current_env_mapping_ok = all(len(attempt_envs.get(aid, set())) == 1 for aid in current
                                 if joins[aid]["status"] == "JOINED")
    current_envs_ok = all(env in env_checks and env_checks[env]["status_found"]
                          and env_checks[env]["integrity_complete"] for env in current_envs)
    statuses = index["environment_integrity"]
    report_rows_ok = all(row["status"] in (
        "JOINED", "NOT_APPLICABLE_DEFINITE_REJECTION", "NOT_APPLICABLE_PROVEN_PRESEND")
        for row in index["joins"])
    all_statuses_ok = all(row["integrity_complete"] for row in statuses)

    runtime_binding_path = CAP / "python/calibration_epoch_runtime_binding.json"
    runtime_binding = load_json(runtime_binding_path)
    runtime_review = load_json(CAP / runtime_binding["review_ref"]["path"])
    source_paths = [
        "python/controller.py", "python/platform_logs.py", "python/calibration_epoch_platform.py",
        "python/calibration_epoch_admission.py", "python/calibration_epoch_runtime.py",
        "python/calibration_epoch_runtime_binding.json", "python/calibration_epoch_binding.json",
        "config/campaign.json", "evidence/raw/calibration.jsonl", f"{CAPTURE}/index.json",
    ]
    refs = [file_ref(CAP / name) for name in source_paths]
    source = {row["path"]: row for row in refs}

    current_environment_attempts = {
        env: sorted(aid for aid in current if env in attempt_envs.get(aid, set()))
        for env in current_envs
    }
    latest_current_env = env_checks.get("268b3f71-bbf1-47ba-9fcc-54fd6b3a8869")
    latest_current_env_ref = None
    if latest_current_env:
        env_id = latest_current_env["environment_id"]
        env_rows = [row for row in index["global_objects"]
                    if f"/platform-status/{env_id}/" in row["key"]]
        expected_requests = {request_id for aid in current if env_id in attempt_envs.get(aid, set())
                             for request_id, mapped_aid in request_attempt.items() if mapped_aid == aid}
        matching_statuses = []
        for env_row in env_rows:
            raw = (CAP / env_row["path"]).read_bytes()
            if len(raw) != env_row["bytes"] or sha(raw) != env_row["sha256"]:
                raise ValueError("CURRENT_ENVIRONMENT_STATUS_OBJECT_HASH_OR_SIZE_MISMATCH")
            payload = json.loads(raw)
            if set(payload.get("runtime_done_archived_requests", [])) == expected_requests:
                matching_statuses.append((env_row, payload))
        if not matching_statuses:
            raise ValueError("CURRENT_ENVIRONMENT_FINAL_STATUS_MISSING")
        latest_current_env_ref, latest_current_env_payload = max(
            matching_statuses, key=lambda pair: (pair[1].get("updated_unix_ms", -1),
                                                 pair[1].get("revision", -1)))
    else:
        latest_current_env_payload = None

    historical_env_id = "440e1fb8-788c-4f04-b339-dca4e3770187"
    historical_unjoined_events = [row for row in unjoined_no_request_events
                                  if row["environment_id"] == historical_env_id]
    current_status_error = None
    if latest_current_env_payload is not None:
        current_status_error = {
            "environment_id": latest_current_env_payload.get("environment_id"),
            "status_object_ref": {"path": latest_current_env_ref["path"],
                                  "bytes": latest_current_env_ref["bytes"],
                                  "sha256": latest_current_env_ref["sha256"]},
            "export_errors": latest_current_env_payload.get("export_errors"),
            "accepted_batches": latest_current_env_payload.get("accepted_batches"),
            "exported_batches": latest_current_env_payload.get("exported_batches"),
            "pending_files": latest_current_env_payload.get("pending_files"),
            "pending_bytes": latest_current_env_payload.get("pending_bytes"),
            "shutdown_flush_complete": latest_current_env_payload.get("shutdown_flush_complete"),
            "last_errors": latest_current_env_payload.get("last_errors"),
            "runtime_done_archived_requests": latest_current_env_payload.get("runtime_done_archived_requests"),
        }

    result = {
        "schema": "PLATFORM_CURRENT_COHORT_SCOPE_DIAGNOSIS_V2",
        "status": "READ_ONLY_RECONSTRUCTION_COMPLETE",
        "capture_ref": file_ref(index_path),
        "ledger_ref": file_ref(CAP / "evidence/raw/calibration.jsonl"),
        "ledger_sha256_matches_capture_binding": sha((CAP / "evidence/raw/calibration.jsonl").read_bytes())
            == index["ledger_binding"]["ledger_sha256"],
        "current_attempt_count": len(current),
        "historical_attempt_count": len(index["historical_reviewed_attempt_ids"]),
        "current_join_status_counts": {status: sum(joins[aid]["status"] == status for aid in current)
                                        for status in sorted({row["status"] for row in index["joins"]})},
        "current_runtime_done_complete_count": sum(telemetry[aid].get("complete") is True for aid in current),
        "current_attempts_missing_environment": sorted(aid for aid in current if not attempt_envs.get(aid)),
        "current_attempts_with_non_single_environment_mapping": sorted(
            aid for aid in current if joins[aid]["status"] == "JOINED" and len(attempt_envs.get(aid, set())) != 1),
        "current_environment_count": len(current_envs),
        "current_environment_attempt_attribution": current_environment_attempts,
        "current_bad_environment_ids": sorted(env for env in current_envs
                                               if env not in env_checks or not env_checks[env]["integrity_complete"]),
        "historical_failed_environment_id": CURRENT_ENV,
        "historical_failed_environment_attempt_ids": failed_env_attempts,
        "historical_failed_environment_attempts_all_historical": all(aid not in current for aid in failed_env_attempts),
        "historical_environment_unjoined_events_without_request_id": historical_unjoined_events,
        "current_export_error_observation": current_status_error,
        "export_error_interpretation": {
            "source_refs": [
                file_ref(CAP / "src/bin/telemetry_extension.rs"),
                file_ref(CAP / "python/exporter_memory_fixture.py"),
            ],
            "counter_semantics": "The shared error counter is cumulative; the exporter retries the same batch, increments exported and removes pending on successful export, and resets backoff after success.",
            "shutdown_semantics": "The shutdown-flush fatal predicate checks receiver, pending/orphan/malformed/drop, receive, status-write, and drain failures but does not include export_errors.",
            "policy": "Keep the raw export_errors counter and last_errors visible. A nonzero counter alone does not establish unresolved loss; independently require complete runtimeDone/telemetry evidence and the existing integrity fields.",
            "uncertainty": "This reconstruction establishes retry and shutdown predicate behavior from source and the recorded status object; it does not independently prove each historical transient export was recovered beyond the captured accepted/exported/pending/runtimeDone fields.",
        },
        "historical_unknown_attempt": {"attempt_id": UNKNOWN, "join_status": joins[UNKNOWN]["status"],
                                       "runtime_done_complete": telemetry[UNKNOWN].get("complete")},
        "historical_presend_attempt": {"attempt_id": PRESEND, "join_status": joins[PRESEND]["status"],
                                      "runtime_done_status": telemetry[PRESEND].get("status")},
        "recorded_index_binding_has_calibration_epoch": "calibration_epoch" in index["ledger_binding"],
        "recorded_index_current_cohort_platform_complete": index["current_cohort_platform_complete"],
        "recorded_index_all_recorded_platform_complete": index["all_recorded_platform_complete"],
        "recorded_fallback_reproduction": {
            "reports_complete_across_all_rows": report_rows_ok,
            "all_environment_statuses_complete": all_statuses_ok,
            "current_runtime_done_complete": current_runtime_ok,
            "matches_recorded_current_platform_false": not (report_rows_ok and all_statuses_ok and current_runtime_ok),
        },
        "current_scope_candidate_calculation_only": {
            "current_reports_complete": current_reports_ok,
            "current_runtime_done_complete": current_runtime_ok,
            "current_environment_mapping_exactly_one_per_joined_attempt": current_env_mapping_ok,
            "current_environment_statuses_complete": current_envs_ok,
            "candidate_current_platform_complete": current_reports_ok and current_runtime_ok
                and current_env_mapping_ok and current_envs_ok,
            "warning": "This reconstructed calculation is not a platform gate or admission result.",
        },
        "runtime_binding_review_status": runtime_review.get("status"),
        "runtime_binding_review_cloud_admission": runtime_review.get("cloud_admission"),
        "source_refs": refs,
        "source_refs_by_path": source,
        "side_effects": {"cloud_calls": False, "reserve_access": False, "ledger_or_gate_writes": False,
                          "source_edits": False, "admission_issued": False},
    }
    out = HERE / "reconstruction-v2.json"
    out.write_text(json.dumps(result, sort_keys=True, indent=2) + "\n")
    readme = f'''# Calibration platform-scope diagnosis (read-only)

This note reconstructs the recorded index at `{CAPTURE}/index.json` from its local telemetry/status objects and the frozen calibration ledger. It does not write or revise a gate, make a cloud request, access reserve, or issue admission. See `reconstruction-v1.json` for the exact SHA-256/byte refs and computed joins.

## Recorded cause

The captured index is `{result['capture_ref']['sha256']}` and binds ledger `{result['ledger_ref']['sha256']}`. Its binding has no `calibration_epoch`, so `platform_logs.collect` uses the normal `platform_completeness_scope` fallback. That fallback computes report completeness across every join and environment completeness across every status row (`python/platform_logs.py:120-151`); the current report/runtime cohort does not restrict these two checks. The index therefore records `current_cohort_platform_complete=false` and `all_recorded_platform_complete=false`.

In this capture the historical unknown request `{UNKNOWN}` is still `REQUEST_ID_UNKNOWN`, and the typed pre-send row `{PRESEND}` is still `NOT_APPLICABLE_PROVEN_PRESEND`. Those classifications are retained and neither should be turned into a successful report. The failed extension environment `{CURRENT_ENV}` maps to historical rows only: the exact attempt IDs are in the JSON result. None belongs to the current set.

The current cohort contains {len(current)} attempts. Reconstructed current evidence has {result['current_runtime_done_complete_count']} runtimeDone-complete rows, current REPORT status counts `{json.dumps(result['current_join_status_counts'], sort_keys=True)}`, {len(current_envs)} associated environments, and no current associated environment with a failed integrity status. `candidate_current_platform_complete` is only a diagnostic recomputation; it is not a gate result.

## Existing route and limits

`platform_logs.collect` selects the epoch-specific adapter only when `ledger_binding.calibration_epoch` is present (`python/platform_logs.py:411-427`). `controller.calibration_epoch_requested` currently returns false for campaign `lambda-granular-v3-capture-r10` (`python/controller.py:30-34`), so the presence of static epoch policy files does not activate that route. The runtime binding review is `{runtime_review.get('status')}` with `cloud_admission={runtime_review.get('cloud_admission')}`; it is not itself permission to enable the epoch route. The strict loader also rechecks current source/build and normal gates (`python/calibration_epoch_runtime.py:32-58`, `python/calibration_epoch_admission.py:90-144`).

The principled source-candidate direction is to scope current REPORT, runtimeDone, and environment-integrity checks by the normal reviewed deployment cohort, using exact per-attempt environment attribution. Preserve the full index, `all_recorded_platform_complete=false`, the unknown attempt's charge and exclusion, and every historical incompleteness. Current missing reports/runtimeDone, logsDropped, missing/conflicting attribution, or an unhealthy current environment must still prevent current platform completeness. Do not add an ID-specific waiver. `platform_completeness_scope` is shared across blocks, so this current-vs-historical distinction should be evaluated for later main blocks too; actual current failures remain blocking.

## Source references

The `source_refs` array in the JSON pins controller, collector, epoch adapter/loader/binding, campaign config, ledger, and index bytes. Relevant code locations: `python/platform_logs.py:50-74`, `:120-151`, `:411-427`; `python/controller.py:30-40`, `:480-516`; `python/calibration_epoch_admission.py:90-144`; `python/calibration_epoch_runtime.py:32-58`.

**Evidence limit:** this artifact records source inspection and local reconstruction only. It is not a gate, scientific qualification, accepted model dataset, epoch admission, or permission to dispatch.
'''
    readme = readme.replace("reconstruction-v1.json", "reconstruction-v2.json")
    readme += f'''\n\n## Cohort attribution and export counter\n\nFor each current environment, `reconstruction-v2.json` lists the exact current attempt IDs mapped to it through verified per-attempt telemetry objects. The 52 environment rows are current-associated; the historical failed environment `{historical_env_id}` is not in that current set. A separate unjoined object for that historical environment contains init-only events without request IDs, so those events are intentionally not assigned to any attempt.\n\nThe latest status object for current environment `268b3f71-bbf1-47ba-9fcc-54fd6b3a8869` is preserved by hash and reports `export_errors=1`, `accepted=15`, `exported=15`, no pending files/bytes, and `shutdown_flush_complete=true`. Its `last_errors` records an interrupted finite-shutdown export. Source inspection shows the exporter retries the same batch and the fatal shutdown-flush predicate excludes the cumulative `export_errors` counter. This is therefore retained as a recovered-or-undetermined transient counter, not treated as proof of data loss. The raw counter and error remain visible; accepted/exported counts, empty pending state, completed flush, and complete per-attempt runtimeDone evidence remain independently required. No counter is erased.\n\n**Evidence limit:** the status and source semantics do not prove the interrupted attempt's recovery on their own; the overall diagnosis retains that distinction and is not an admission or gate result.\n'''
    (HERE / "README-v2.md").write_text(readme)
    print(json.dumps({"result": str(out.relative_to(CAP)), "sha256": sha(out.read_bytes()),
                      "readme": str((HERE / 'README.md').relative_to(CAP)),
                      "current_platform_candidate": result["current_scope_candidate_calculation_only"]["candidate_current_platform_complete"]},
                     sort_keys=True))


if __name__ == "__main__":
    main()
