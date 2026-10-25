#!/usr/bin/env python3
"""Apply an explicitly root-reviewed v3 prefix review; never edit ledger bytes."""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

BASE = Path(__file__).resolve().parent
ROOT = BASE.parents[2]
CANDIDATE = BASE / "readiness-restart-review-v3-candidate.json"
CANONICAL = ROOT / "evidence/reviews/deployment-generation-restarts/readiness.json"
EXPECTED_LEDGER = "e86923cf0a7e443289d51573c7e130e3d014b31b12fab8f88e6bc995a3367380"
EXPECTED_ATTEMPTS = {
    "9f80c58e-9b83-4dd6-8a16-6368ea23e671",
    "c2209c6f-0a47-4469-9598-ca8463414e0d",
    "ce54c5eb-0333-4a2b-8f80-e58992de4b52",
}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--candidate-sha256", required=True,
                        help="Candidate digest independently reviewed by root")
    args = parser.parse_args()

    sys.path.insert(0, str(ROOT / "python"))
    from actions import atomic_create_json, digest, supersede_json
    from campaign import configuration
    from controller import deployment_generation_cohort, read_records

    assert digest(CANDIDATE) == args.candidate_sha256, "ROOT_REVIEWED_CANDIDATE_HASH_MISMATCH"
    review = json.loads(CANDIDATE.read_text())
    assert review["status"] == "CANDIDATE_PENDING_ROOT_ENGINEERING_REVIEW"
    unsigned = dict(review)
    claimed_inner = unsigned["candidate_sha256"]
    unsigned["candidate_sha256"] = None
    inner = hashlib.sha256(json.dumps(unsigned, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    assert inner == claimed_inner, "CANDIDATE_INTERNAL_DIGEST_MISMATCH"
    assert review["canonical_destination"] == str(CANONICAL.relative_to(ROOT))
    assert set(review["historical_attempts"]) == EXPECTED_ATTEMPTS
    assert {row["attempt_id"] for row in review["reviewed_historical_attempts"]} == EXPECTED_ATTEMPTS

    ledger = ROOT / "evidence/raw/readiness.jsonl"
    ledger_before = digest(ledger)
    assert ledger_before == EXPECTED_LEDGER == review["baseline_ledger_prefix_sha256"]
    assert digest(CANONICAL) == review["historical_prefix_evidence"]["previous_review_sha256"]
    for item in review["evidence"]:
        path = ROOT / item["path"]
        assert path.is_file() and not path.is_symlink(), item["path"]
        assert digest(path) == item["sha256"], item["path"]

    original = CANONICAL.read_bytes()
    old_hash = digest(CANONICAL)
    history = CANONICAL.parent / "history"
    historic_copy = history / f"{CANONICAL.name}.{old_hash}.json"
    review["historical_prefix_evidence"]["previous_review_path"] = str(historic_copy.relative_to(ROOT))
    for item in review["evidence"]:
        if item["path"] == str(CANONICAL.relative_to(ROOT)):
            assert item["sha256"] == old_hash
            item["path"] = str(historic_copy.relative_to(ROOT))
    review.update(
        status="ENGINEERING_REVIEWED_RESTART_APPROVED",
        reviewed_utc=datetime.now(timezone.utc).isoformat(),
        canonical_receipt_written=True,
        root_approval_candidate_file_sha256=args.candidate_sha256,
    )
    supersede_json(CANONICAL, review, history)
    try:
        cfg = configuration(ROOT)
        order = json.loads((ROOT / "evidence/orders/readiness.json").read_text())
        cohort = deployment_generation_cohort(
            ROOT, cfg, "readiness", order, read_records(ledger), True
        )
        assert set(cohort["historical_attempt_ids"]) == EXPECTED_ATTEMPTS
        assert not cohort["current_attempt_ids"]
        assert digest(ledger) == ledger_before
    except BaseException:
        rollback = CANONICAL.with_name(CANONICAL.name + ".rollback-prefix-review")
        rollback.write_bytes(original)
        rollback.replace(CANONICAL)
        raise

    result = {
        "status": "ROOT_REVIEWED_READINESS_PREFIX_ACCEPTED",
        "review_sha256": digest(CANONICAL),
        "historical_attempts_charged": len(cohort["historical_attempt_ids"]),
        "current_attempts": len(cohort["current_attempt_ids"]),
        "ledger_sha256_unchanged": ledger_before,
        "invoked": False,
    }
    atomic_create_json(BASE / "readiness-restart-review-v3-approved.json", result)
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
