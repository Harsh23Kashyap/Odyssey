"""Review-only model for the narrow qualification alias correction.

Candidate behavior omits only the standalone platform:stress alias step. The
qualification action already validates the exact legacy gate plus pinned
accounting, or requires the ordinary current platform-stress gate. Production
implementation should keep that single validator in qualification and not copy
this model into a second runtime path.
"""
from __future__ import annotations

EXPECTED_ACCOUNTING_STATUS = "ACCOUNTED_WITH_PLATFORM_INCOMPLETE_NOT_ADMITTED"
EXPECTED_MISSING = sorted(("293e760b-cb6c-488c-b47c-6ce668e4e133",
                          "454ca257-7203-4b2c-8cc2-387d2dc832c9"))


def qualification_alias_steps(run_until):
    """Use the existing qualification validator instead of stale gate check."""
    return [step for step in run_until["qualification"] if step != "platform:stress"]


def historical_stress_route_valid(*, gate_hash, gate, receipt_hash, receipt, accounting):
    """Strict fail-closed predicate mirroring the existing qualification branch."""
    if gate_hash != gate.get("pinned_gate_sha256"):
        return False
    if (gate.get("name") != "platform-stress"
            or gate.get("receipt_sha256") != receipt_hash
            or gate.get("ledger_binding") != gate.get("pinned_ledger_binding")):
        return False
    if (receipt_hash != receipt.get("pinned_receipt_sha256")
            or receipt.get("status") != "SUCCEEDED" or receipt.get("exit_code") != 0):
        return False
    if (accounting.get("status") != EXPECTED_ACCOUNTING_STATUS
            or accounting.get("accounting_complete") is not True
            or accounting.get("scientific_accepted_count") != 14
            or accounting.get("expected_failure_count") != 4
            or accounting.get("historical_excluded_count") != 18
            or accounting.get("platform_gate_eligible") is not False
            or accounting.get("gate_written") is not False
            or accounting.get("scientific_failure_rows_included") is not False
            or accounting.get("current_missing_runtime_done_attempt_ids") != EXPECTED_MISSING):
        return False
    return True
