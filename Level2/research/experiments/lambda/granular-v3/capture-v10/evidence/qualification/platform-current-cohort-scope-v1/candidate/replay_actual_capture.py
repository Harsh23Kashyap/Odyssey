"""Offline replay of the reviewed current cohort against the saved capture bytes."""
from __future__ import annotations

import hashlib
import importlib.util
import json
import sys
from pathlib import Path


HERE = Path(__file__).resolve().parent
CAP = HERE.parents[3]
CAPTURE = "evidence/platform/calibration/e24d9127dfd945d7b31ed1c550785f90"
PYTHON = CAP / "python"
if str(PYTHON) not in sys.path:
    sys.path.insert(0, str(PYTHON))


def digest(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def verify_ref(path: Path, expected_sha: str, expected_bytes: int | None = None) -> bytes:
    raw = path.read_bytes()
    if digest(raw) != expected_sha or (expected_bytes is not None and len(raw) != expected_bytes):
        raise ValueError(f"CAPTURE_OBJECT_CHANGED:{path}")
    return raw


def load_candidate():
    path = HERE / "python/platform_logs.py"
    raw = path.read_bytes()
    spec = importlib.util.spec_from_file_location("isolated_platform_logs_candidate", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    exec(compile(raw, str(path), "exec"), module.__dict__)
    return module, digest(raw), len(raw)


def main() -> None:
    capture = CAP / CAPTURE
    index_path = capture / "index.json"
    index_raw = index_path.read_bytes()
    index = json.loads(index_raw)
    index_sha = digest(index_raw)
    ledger_path = CAP / "evidence/raw/calibration.jsonl"
    ledger_raw = verify_ref(ledger_path, index["ledger_binding"]["ledger_sha256"])
    if len(ledger_raw) != index["ledger_binding"].get("ledger_bytes", len(ledger_raw)):
        raise ValueError("LEDGER_SIZE_BINDING_CHANGED")

    telemetry_paths = {}
    attempt_environments: dict[str, set[str]] = {}
    for row in index["telemetry_objects"]:
        path = CAP / row["path"]
        raw = verify_ref(path, row["sha256"], row["bytes"])
        parsed = json.loads(raw)
        if parsed.get("source") != "AWS_TELEMETRY_API":
            raise ValueError("TELEMETRY_SOURCE_CHANGED")
        env = parsed.get("environment_id")
        if env:
            attempt_environments.setdefault(row["attempt_id"], set()).add(env)
        telemetry_paths[row["attempt_id"]] = telemetry_paths.get(row["attempt_id"], 0) + 1

    global_objects = []
    global_bytes = 0
    for row in index["global_objects"]:
        raw = verify_ref(CAP / row["path"], row["sha256"], row["bytes"])
        global_bytes += len(raw)
        try:
            parsed = json.loads(raw)
        except (json.JSONDecodeError, UnicodeDecodeError):
            parsed = None
        global_objects.append((row, parsed))

    raw_page_count = 0
    for row in index["raw_pages"]:
        verify_ref(CAP / row["path"], row["sha256"])
        raw_page_count += 1
    raw_batch_count = 0
    for row in index["raw_batches"]:
        verify_ref(CAP / row["path"], row["sha256"], row["bytes"])
        raw_batch_count += 1

    from controller import read_records, deployment_generation_cohort
    config = json.loads((CAP / "config/campaign.json").read_bytes())
    order = json.loads((CAP / "evidence/orders/calibration.json").read_bytes())
    records = read_records(CAP / "evidence/raw/calibration.jsonl")
    cohort = deployment_generation_cohort(CAP, config, "calibration", order, records,
                                         require_restart_review=True)
    if cohort is None:
        raise ValueError("REVIEWED_DEPLOYMENT_COHORT_MISSING")
    if cohort.get("identity") != index["ledger_binding"].get("deployment_cohort"):
        raise ValueError("REVIEWED_COHORT_IDENTITY_DIFFERS_FROM_CAPTURE")
    current = set(cohort["current_attempt_ids"])
    historical = set(cohort["historical_attempt_ids"])
    if current != set(index["current_cohort_attempt_ids"]):
        raise ValueError("REVIEWED_COHORT_CURRENT_MEMBERSHIP_DIFFERS_FROM_CAPTURE")
    if historical != set(index["historical_reviewed_attempt_ids"]):
        raise ValueError("REVIEWED_COHORT_HISTORICAL_MEMBERSHIP_DIFFERS_FROM_CAPTURE")

    dispatches = [row for row in records if row.get("record_type") == "DISPATCH"]
    outcomes = {row["attempt_id"]: row for row in records
                if row.get("record_type") in ("OUTCOME", "RESOLUTION")}
    attempts = [outcomes.get(row["attempt_id"], row) for row in dispatches]
    request_to_attempt = {row.get("observation", {}).get("request_id", row.get("request_id")): row["attempt_id"]
                          for row in attempts}
    request_to_attempt.pop(None, None)
    unjoined_env_objects = []
    unjoined_events_without_request_id = 0
    for row, parsed in global_objects:
        if "/platform-unjoined/" not in row["key"] or not isinstance(parsed, dict):
            continue
        env = parsed.get("environment_id")
        for event in parsed.get("events", []):
            request_id = event.get("record", {}).get("requestId")
            attempt_id = request_to_attempt.get(request_id)
            if attempt_id is not None and env:
                attempt_environments.setdefault(attempt_id, set()).add(env)
                unjoined_env_objects.append(row["key"])
            elif not request_id:
                unjoined_events_without_request_id += 1

    candidate, candidate_sha, candidate_bytes = load_candidate()
    env_status = candidate.reviewed_cohort_environment_status(
        cohort["current_attempt_ids"], attempt_environments, index["environment_integrity"],
        index["telemetry_integrity"], index["joins"])
    scope = candidate.platform_completeness_scope(index["joins"], index["telemetry_integrity"],
        index["environment_integrity"], [row["attempt_id"] for row in attempts], index["ledger_binding"],
        cohort, current_environment_status=env_status)
    source_ref = {"path": "evidence/qualification/platform-current-cohort-scope-v1/candidate/python/platform_logs.py",
                  "bytes": candidate_bytes, "sha256": candidate_sha}
    result = {
        "schema": "PLATFORM_CURRENT_COHORT_CANDIDATE_REPLAY_V1",
        "status": "CANDIDATE_REPLAY_NOT_GATE_NOT_ADMISSION",
        "activation_allowed": False,
        "gate_issued": False,
        "source_candidate_ref": source_ref,
        "original_index_ref": {"path": str(index_path.relative_to(CAP)), "bytes": len(index_raw),
                                "sha256": index_sha},
        "ledger_ref": {"path": str(ledger_path.relative_to(CAP)), "bytes": len(ledger_raw),
                       "sha256": digest(ledger_raw)},
        "deployment_cohort_identity": cohort["identity"],
        "current_attempt_count": len(current),
        "historical_attempt_count": len(historical),
        "verified_capture_objects": {"per_attempt_telemetry": len(index["telemetry_objects"]),
                                      "global_platform_objects": len(index["global_objects"]),
                                      "raw_cloudwatch_pages": raw_page_count,
                                      "raw_telemetry_batches": raw_batch_count,
                                      "global_object_bytes": global_bytes},
        "current_attempts_without_telemetry_environment_objects": sorted(
            aid for aid in current if aid not in telemetry_paths),
        "current_environment_status_rows": env_status,
        "unjoined_global_events_without_request_id": unjoined_events_without_request_id,
        "unjoined_environment_objects_exactly_correlated": sorted(set(unjoined_env_objects)),
        "candidate_scope": scope,
        "original_index_current_cohort_platform_complete": index["current_cohort_platform_complete"],
        "original_index_all_recorded_platform_complete": index["all_recorded_platform_complete"],
        "source_and_environment_changes": False,
        "side_effects": {"cloud_calls": False, "reserve_access": False, "ledger_writes": False,
                          "gate_writes": False, "configuration_changes": False},
    }
    output = HERE / "candidate-replay-v1.json"
    output.write_text(json.dumps(result, sort_keys=True, indent=2) + "\n")
    print(json.dumps({"output": str(output.relative_to(CAP)), "sha256": digest(output.read_bytes()),
                      "candidate_platform_complete": scope["current_cohort_platform_complete"],
                      "all_recorded_platform_complete": scope["all_recorded_platform_complete"]}, sort_keys=True))


if __name__ == "__main__":
    main()
