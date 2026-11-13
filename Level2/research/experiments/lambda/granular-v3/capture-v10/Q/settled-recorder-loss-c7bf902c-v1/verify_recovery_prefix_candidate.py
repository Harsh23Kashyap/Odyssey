"""Verify the preserved overhead crash offline without granting dispatch authority."""

import argparse
import hashlib
import json
from pathlib import Path

CASE = Path(__file__).resolve().parent
ROOT = CASE.parents[1]
PROPOSAL = "minimum-recovery-amendment-proposal.json"


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def checked_path(root, ref):
    relative = Path(ref["path"])
    require(not relative.is_absolute() and ".." not in relative.parts, "invalid evidence path")
    require(all("reserve" not in part.casefold() and "sealed" not in part.casefold()
                for part in relative.parts), "evidence outside overhead scope")
    path = root / relative
    require(path.resolve() == path and path.is_file(), "invalid evidence file")
    with path.open("rb") as stream:
        size = path.stat().st_size
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    require(digest == ref["sha256"] and size == ref.get("bytes", size),
            "evidence identity changed")
    return path



def checked_ledger_prefix(root, ref):
    """Bind the immutable stopped prefix while permitting later ledger append."""
    relative = Path(ref["path"])
    require(relative.as_posix() == "evidence/raw/overhead.jsonl", "wrong recovery ledger")
    path = root / relative
    require(path.resolve() == path and path.is_file(), "invalid recovery ledger file")
    size = ref.get("bytes")
    require(type(size) is int and 0 < size <= 4 * 1024 ** 3, "invalid stopped prefix size")
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        require(path.stat().st_size >= size, "stopped ledger prefix truncated")
        remaining = size
        last = b""
        while remaining:
            chunk = stream.read(min(1024 * 1024, remaining))
            require(bool(chunk), "stopped ledger prefix truncated during read")
            digest.update(chunk)
            remaining -= len(chunk)
            last = chunk[-1:]
    require(last == b"\n" and digest.hexdigest() == ref["sha256"],
            "stopped ledger prefix identity changed")
    return path

def verify(root, proposal):
    require(proposal["status"] == "PROPOSED_NOT_APPROVED_NOT_APPLIED"
            and proposal["dispatch_authorized"] is False, "proposal must be inert")
    docs = {key: json.loads(checked_path(root, ref).read_bytes())
            for key, ref in proposal["evidence"].items()}
    a = docs["assessment"]
    cell = a["cell_id"]
    attempt = a["attempt_id"]
    require(proposal["scope"] == {"block": "overhead", "cell_id": cell,
                                  "settled_attempt_id": attempt}, "attempt scope mismatch")
    ledger = checked_ledger_prefix(root, a["ledger"])
    terminal = json.loads(checked_path(root, a["terminal_receipt"]).read_bytes())
    require(terminal["outputs"] == [a["ledger"]] and
            terminal["result"]["state"] == "PAUSED_RECORDER_FAILURE" and
            terminal["result"]["recorder_failure"]["attempt_id"] == attempt,
            "stop receipt mismatch")
    rows = []
    with ledger.open("rb") as stream:
        for raw in stream:
            if attempt.encode() in raw:
                row = json.loads(raw)
                if row.get("attempt_id") == attempt:
                    rows.append((raw, row))
    require(len(rows) == 2, "expected exactly one dispatch and one settlement")
    (dispatch_raw, dispatch), (outcome_raw, outcome) = rows
    require(dispatch["record_type"] == "DISPATCH" and outcome["record_type"] == "OUTCOME"
            and all(row["block"] == "overhead" and row["cell_id"] == cell
                    for _, row in rows)
            and hashlib.sha256(dispatch_raw).hexdigest() == a["dispatch_row_sha256"]
            and hashlib.sha256(outcome_raw).hexdigest() == a["outcome_row_sha256"],
            "settled rows mismatch")
    request = json.loads(checked_path(root, {
        "path": dispatch["request_path"], "sha256": dispatch["request_sha256"],
    }).read_bytes())
    require(request["attempt_id"] == attempt and request["trace_enabled"] is False
            and outcome["cohort"] == "excluded"
            and outcome["qualification"] == a["qualification"]
            and a["qualification"]["benchmark_eligible"] is False
            and outcome["observation"]["failure"] == a["failure"]
            and a["failure"]["category"] == "TELEMETRY_EXTENSION_FAILURE",
            "crash classification mismatch")
    archive = docs["closed-ledger-archive"]
    require(archive["source_ref"] == a["ledger"] and archive["terminal_receipt"] == a["terminal_receipt"]
            and archive["remote_ref"]["verification"] == "DOWNLOADED_FULL_OBJECT_SHA256",
            "stopped ledger archive mismatch")
    platform = docs["cloudwatch-terminal-report-verification"]
    require(platform["attempt_id"] == attempt
            and platform["request_id"] == outcome["platform"]["request_id"]
            and platform["resource_exhaustion_proven"] is False
            and platform["classification"] == a["failure"]["category"]
            and any(event["message"].rstrip("\n") == outcome["platform"]["raw_report"]
                    for event in platform["events"]), "platform report mismatch")
    index = json.loads(checked_path(root, a["artifact_index"]).read_bytes())
    partial = docs["partial-archive-verification"]
    require(outcome["artifact_index_path"] == a["artifact_index"]["path"]
            and partial["artifact_index"] == a["artifact_index"]
            and partial["complete_worker_archive"] is False
            and partial["verified"] == [{key: row[key] for key in ("source", "bytes", "sha256")}
                                        for row in index["artifacts"]], "partial archive mismatch")
    return {"status": "STOPPED_CRASH_EVIDENCE_VERIFIED", "attempt_id": attempt,
            "cell_id": cell, "campaign_admission": False, "dispatch_authorized": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    proposal = json.loads((CASE / PROPOSAL).read_bytes())
    print(json.dumps(verify(ROOT, proposal), sort_keys=True))


if __name__ == "__main__":
    main()
