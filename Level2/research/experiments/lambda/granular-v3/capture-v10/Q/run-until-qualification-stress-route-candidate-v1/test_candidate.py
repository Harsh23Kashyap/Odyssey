import importlib.util
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("qualification_route_candidate", HERE / "candidate.py")
candidate = importlib.util.module_from_spec(spec)
spec.loader.exec_module(candidate)


class CandidateRouteTests(unittest.TestCase):
    def setUp(self):
        self.gate = {"pinned_gate_sha256": "gate-pin", "name": "platform-stress",
                     "receipt_sha256": "receipt-pin", "ledger_binding": {"exact": True},
                     "pinned_ledger_binding": {"exact": True}}
        self.receipt = {"pinned_receipt_sha256": "receipt-pin", "status": "SUCCEEDED", "exit_code": 0}
        self.accounting = {"status": candidate.EXPECTED_ACCOUNTING_STATUS,
            "accounting_complete": True, "scientific_accepted_count": 14,
            "expected_failure_count": 4, "historical_excluded_count": 18,
            "platform_gate_eligible": False, "gate_written": False,
            "scientific_failure_rows_included": False,
            "current_missing_runtime_done_attempt_ids": candidate.EXPECTED_MISSING}

    def test_alias_skips_only_stale_stress_gate_and_retains_other_gates(self):
        steps = ["stress", "platform:stress", "calibration", "platform:calibration",
                 "overhead", "platform:overhead", "faults", "platform:faults",
                 "operator-mapping", "qualification"]
        actual = candidate.qualification_alias_steps({"qualification": steps})
        self.assertEqual(actual, [s for s in steps if s != "platform:stress"])
        self.assertIn("platform:calibration", actual)
        self.assertIn("platform:faults", actual)
        self.assertEqual(actual[-1], "qualification")

    def test_exact_historical_route_is_accepted_without_promotion(self):
        self.assertTrue(candidate.historical_stress_route_valid(
            gate_hash="gate-pin", gate=self.gate, receipt_hash="receipt-pin",
            receipt=self.receipt, accounting=self.accounting))

    def test_wrong_gate_hash_rejected(self):
        self.assertFalse(candidate.historical_stress_route_valid(
            gate_hash="wrong", gate=self.gate, receipt_hash="receipt-pin",
            receipt=self.receipt, accounting=self.accounting))

    def test_unknown_expected_failure_count_rejected(self):
        accounting = dict(self.accounting, expected_failure_count=5)
        self.assertFalse(candidate.historical_stress_route_valid(
            gate_hash="gate-pin", gate=self.gate, receipt_hash="receipt-pin",
            receipt=self.receipt, accounting=accounting))

    def test_changed_missing_ids_rejected(self):
        accounting = dict(self.accounting,
                          current_missing_runtime_done_attempt_ids=["other"])
        self.assertFalse(candidate.historical_stress_route_valid(
            gate_hash="gate-pin", gate=self.gate, receipt_hash="receipt-pin",
            receipt=self.receipt, accounting=accounting))

    def test_accounting_false_rejected(self):
        accounting = dict(self.accounting, accounting_complete=False)
        self.assertFalse(candidate.historical_stress_route_valid(
            gate_hash="gate-pin", gate=self.gate, receipt_hash="receipt-pin",
            receipt=self.receipt, accounting=accounting))


if __name__ == "__main__":
    unittest.main()
