"""Bounded comparison of warm off-session and fresh-process fixture reports."""
import hashlib
import json
import sys
from pathlib import Path

CAP = 32 * 1024 * 1024

def read(path):
    p = Path(path)
    with p.open("rb") as stream:
        raw = stream.read(CAP + 1)
    if not 0 < len(raw) <= CAP:
        raise ValueError(f"report size outside 1..{CAP} byte bound: {p}")
    return raw, json.loads(raw)

def main():
    if len(sys.argv) != 4:
        raise SystemExit("usage: compare_reports.py WARM_REPORT FRESH_REPORT OUTPUT")
    wp, fp, output = map(Path, sys.argv[1:])
    wr, warm = read(wp)
    fr, fresh = read(fp)
    wrows = warm.get("sequential_rounds", [])
    frows = fresh.get("sequential_rounds", [])
    wfail = [r.get("round") for r in wrows if r.get("begin_failed") is True]
    ffail = [r.get("round") for r in frows if r.get("begin_failed") is True]
    complete = (warm.get("complete") is True and fresh.get("complete") is True
                and len(wrows) == 20 and len(frows) == 2)
    classified_failure = any(
        row.get("begin_failed") is True
        and "TRACE_WRITER_START_FAILED" in str(row.get("failure_line", ""))
        and "remote helper arena allocation failed" in str(row.get("failure_line", ""))
        and any(item.get("kind") == "UNDERLYING_SYSTEM_FAILURE"
                and item.get("requested_bytes") == 8388608
                and item.get("denied_allocations", 0) > 0
                for item in (row.get("helper_failure_interval") or {}).get("allocator_failure_rows", []))
        for row in wrows)
    if classified_failure:
        outcome = "OBSERVED_MATCHING_UNDERLYING_SYSTEM_FAILURE"
    elif not complete:
        outcome = "UNKNOWN_INCOMPLETE_REPORTS"
    elif wfail:
        outcome = "BEGIN_FAILURE_DIFFERENT_OR_UNCLASSIFIED"
    else:
        outcome = "NOT_REPRODUCED_IN_OFF_ZERO_EVENT_WARM_SEQUENCE"
    result = {"schema_version": 1, "classification": "BOUNDED_TRACE_DISABLED_ZERO_EVENT_DIAGNOSTIC",
              "status": "COMPARISON_READY" if complete else "INCOMPLETE_REPORTS",
              "warm_report": {"path": str(wp), "bytes": len(wr), "sha256": hashlib.sha256(wr).hexdigest(),
                              "round_count": len(wrows), "first_begin_failure_rounds": wfail,
                              "helper_identity_stable": warm.get("helper_process_identity_stable")},
              "fresh_process_report": {"path": str(fp), "bytes": len(fr), "sha256": hashlib.sha256(fr).hexdigest(),
                                       "round_count": len(frows), "first_begin_failure_rounds": ffail,
                                       "helper_identity_stable": fresh.get("helper_process_identity_stable")},
              "warm_sequence_outcome": outcome,
              "matching_allocator_failure_observed": classified_failure,
              "first_failure_settled": next((r.get("helper_receipt_settled") for r in wrows if r.get("begin_failed")), None),
              "limitation": "Trace-disabled zero-event fixture only; it omits real DataFusion artifact-upload sizes and cannot establish a fix, allocator root cause, or full memory bound."}
    output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    print(result["status"] + ":" + outcome)

if __name__ == "__main__":
    main()
