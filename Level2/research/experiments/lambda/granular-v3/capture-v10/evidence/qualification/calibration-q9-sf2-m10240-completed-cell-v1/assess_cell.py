"""Assess one completed fetch-only cell without closing the running batch."""
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
CELL = "Q9-sf2-m10240-n1"
FLAGS = (
    "query_correct", "trace_complete", "archive_complete",
    "collector_s3_capture_complete", "platform_join_complete",
    "identity_complete", "cleanup_success", "benchmark_eligible",
)


def reference(path):
    path = ROOT / path
    assert path.is_relative_to(ROOT)
    assert not any(p.is_symlink() for p in (path, *path.parents))
    data = path.read_bytes()
    return {"path": str(path.relative_to(ROOT)), "bytes": len(data),
            "sha256": hashlib.sha256(data).hexdigest()}


def main():
    ledger = ROOT / "evidence/raw/calibration.jsonl"
    raw = ledger.read_bytes()
    assert raw.endswith(b"\n")
    lines = raw.splitlines(keepends=True)
    rows = [json.loads(line) for line in lines]
    selected = [r for r in rows if r.get("cell_id") == CELL]
    dispatches = {r["attempt_id"]: r for r in selected if r["record_type"] == "DISPATCH"}
    outcomes = [r for r in selected if r["record_type"] == "OUTCOME"]
    assert len(dispatches) == len(outcomes) == 5
    assert [r["cohort"] for r in outcomes] == ["conditioning"] * 2 + ["retained"] * 3
    assert len({r["observation"]["process_uuid"] for r in outcomes}) == 1
    assert [r["observation"]["lifecycle"] for r in outcomes] == ["cold"] + ["warm"] * 4
    assert len({r["observation"]["request_id"] for r in outcomes}) == 5
    checked_artifacts = []
    results = []
    for outcome in outcomes:
        attempt = outcome["attempt_id"]
        dispatch = dispatches[attempt]
        qualification = outcome["qualification"]
        assert all(qualification[k] is True for k in FLAGS)
        assert qualification["qualification_errors"] == []
        observation = outcome["observation"]
        assert observation["mode"] == "fetch_only"
        request_ref = reference(dispatch["request_path"])
        assert request_ref["sha256"] == dispatch["request_sha256"]
        index_ref = reference(outcome["artifact_index_path"])
        index = json.loads((ROOT / index_ref["path"]).read_bytes())
        attempt_artifacts = []
        for artifact in index["artifacts"]:
            actual = reference(artifact["path"])
            assert actual["bytes"] == artifact["bytes"]
            assert actual["sha256"] == artifact["sha256"]
            attempt_artifacts.append(actual)
        checked_artifacts.extend(attempt_artifacts)
        stages = observation["model_stages_ns"]
        assert all(type(v) is int and v >= 0 for v in stages.values())
        assert sum(v for k, v in stages.items() if k != "handler_ns") == stages["handler_ns"]
        results.append({"attempt_id": attempt, "request_id": observation["request_id"],
                        "cohort": outcome["cohort"], "lifecycle": observation["lifecycle"],
                        "process_uuid": observation["process_uuid"], "stages_ns": stages,
                        "request_ref": request_ref, "artifact_index_ref": index_ref,
                        "checked_local_artifacts": attempt_artifacts})
    output = Path(__file__).parent
    selected_lines = b"".join(line for line, row in zip(lines, rows) if row.get("cell_id") == CELL)
    with (output / "original-cell-records.jsonl").open("xb") as stream:
        stream.write(selected_lines)
    assessment = {
        "status": "SINGLE_FETCH_ONLY_CELL_COMPLETE_BATCH_STILL_LIVE",
        "cell_id": CELL, "charged_attempts": 5, "attempt_cap": 8,
        "conditioning_successes": 2, "retained_warm_successes": 3,
        "all_eight_native_qualification_flags": True,
        "checked_local_artifact_count": len(checked_artifacts),
        "observations": results,
        "ledger_prefix": {"path": "evidence/raw/calibration.jsonl", "bytes": len(raw),
                          "sha256": hashlib.sha256(raw).hexdigest()},
        "original_cell_records_ref": reference("evidence/qualification/calibration-q9-sf2-m10240-completed-cell-v1/original-cell-records.jsonl"),
        "remote_reverification_performed_by_this_assessment": False,
        "sql_execution_or_decode_measured": False,
        "batch_complete": False, "next_batch_authorized": False,
    }
    with (output / "assessment.json").open("x") as stream:
        json.dump(assessment, stream, sort_keys=True, indent=2)
        stream.write("\n")
    print(assessment["status"], len(checked_artifacts))


if __name__ == "__main__":
    main()
