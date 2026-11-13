"""Verify the preserved overhead crash offline without granting dispatch authority."""

import argparse
import hashlib
import json
from pathlib import Path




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



APPROVAL_PATH = "Q/settled-recorder-loss-c7bf902c-v1/owner-approval-20261113.json"
APPROVAL_SHA256 = "c3737fe31c97d4c0211a126b405f076f7804a7c85efdcea2765c03becb48d0de"
PROPOSAL_PATH = "Q/settled-recorder-loss-c7bf902c-v1/minimum-recovery-amendment-proposal.json"
PROPOSAL_SHA256 = "baf43939a4cfc10a368b4a494b7f8ff465210c4baf339037cfaccd262fdc793e"
ATTEMPT = "c7bf902c-0b1d-44f6-b077-7c3bbaeae70f"
CELL = "Q18-sf10-m1769-n2-off"
REVIEW_PATH = "evidence/reviews/q18-settled-extension-recovery.json"


def approved_caps(root):
    root = Path(root).resolve()
    path = root / APPROVAL_PATH
    if not path.exists() and not path.is_symlink():
        return {}
    approval = json.loads(checked_path(root, {"path": APPROVAL_PATH,
                                             "sha256": APPROVAL_SHA256}).read_bytes())
    expected = {"status": "USER_APPROVED_NOT_YET_ACTIVATED",
                "campaign_id": "lambda-granular-v3-capture-r10", "block": "overhead",
                "cell_id": CELL, "attempt_id": ATTEMPT, "old_cell_cap": 8,
                "new_cell_cap": 9, "shared_overhead_ceiling": 2291,
                "global_ceiling": 15584, "historical_attempts_refunded": False,
                "automatic_future_recovery": False, "campaign_admission": False,
                "proposal_sha256": PROPOSAL_SHA256}
    require(all(type(approval.get(k)) is type(v) and approval[k] == v
                for k, v in expected.items()), "Q18 approval scope changed")
    checked_path(root, {"path": PROPOSAL_PATH, "sha256": PROPOSAL_SHA256})
    return {CELL: 9}


def reviewed_crash(root, config, block, outcome):
    if block != "overhead" or outcome.get("attempt_id") != ATTEMPT:
        return False
    root = Path(root).resolve()
    review_path = root / REVIEW_PATH
    if not review_path.exists() and not review_path.is_symlink():
        return False
    require(approved_caps(root) == {CELL: 9}, "Q18 approval missing")
    require(review_path.resolve() == review_path and review_path.is_file()
            and review_path.stat().st_size <= 256 * 1024, "Q18 review path or size")
    review = json.loads(review_path.read_bytes())
    require(review.get("status") == "REVIEWED_EXACT_SETTLED_EXTENSION_CRASH"
            and review.get("attempt_id") == ATTEMPT and review.get("cell_id") == CELL
            and review.get("approval_sha256") == APPROVAL_SHA256
            and review.get("automatic_future_recovery") is False
            and review.get("budget_refunded") is False
            and review.get("trace_promoted") is False
            and review.get("cell_declared_infeasible") is False,
            "Q18 recovery review scope mismatch")
    identity_paths = {"config": "config/campaign.json", "freeze": "evidence/source/freeze.json",
                      "controller": "python/controller.py", "build": "evidence/build/manifest.json",
                      "deployment": "evidence/gates/deploy.json"}
    require(set(review.get("active_identities", {})) == set(identity_paths), "Q18 review identity set")
    for key, relative in identity_paths.items():
        checked_path(root, {"path": relative, "sha256": review["active_identities"][key]})
    require(config.get("campaign_id") == "lambda-granular-v3-capture-r10"
            and config.get("attempt_ceiling") == 15584
            and outcome.get("cell_id") == CELL and outcome.get("cohort") == "excluded",
            "Q18 active campaign or outcome mismatch")
    proposal = json.loads((root / PROPOSAL_PATH).read_bytes())
    verify(root, proposal)
    assessment = json.loads(checked_path(root, proposal["evidence"]["assessment"]).read_bytes())
    matched = []
    with (root / assessment["ledger"]["path"]).open("rb") as stream:
        for raw in stream:
            if ATTEMPT.encode() in raw:
                row = json.loads(raw)
                if row.get("attempt_id") == ATTEMPT and row.get("record_type") == "OUTCOME":
                    matched.append(row)
    require(matched == [outcome], "Q18 preserved outcome changed")
    return True
