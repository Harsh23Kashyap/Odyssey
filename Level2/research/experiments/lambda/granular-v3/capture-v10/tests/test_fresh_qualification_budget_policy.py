import collections
import copy
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import fresh_qualification_budget_policy as policy


def _raw(value):
    return (json.dumps(value, sort_keys=True, indent=2, ensure_ascii=True) + "\n").encode()


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


def _line(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode() + b"\n"


class FreshQualificationBudgetPolicyTests(unittest.TestCase):
    def setUp(self):
        policy.clear_process_cache_for_tests()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        (self.root / "python").mkdir()
        (self.root / "evidence/orders").mkdir(parents=True)
        (self.root / "evidence/raw").mkdir(parents=True)
        self.orders = {
            "stress": [f"stress-cell-{i:02d}" for i in range(16)],
            "calibration": [f"calibration-cell-{i:02d}" for i in range(48)],
            "overhead": [f"overhead-cell-{i:03d}" for i in range(318)]
                + list(policy.OVERHEAD_APPROVED_CELLS),
        }
        self.counts = {
            "stress": {cell: (2 if i < 2 else 1) for i, cell in enumerate(self.orders["stress"])},
            "calibration": {cell: (6 if i < 25 else 5)
                            for i, cell in enumerate(self.orders["calibration"])},
            "overhead": {policy.OVERHEAD_APPROVED_CELLS[0]: 4,
                         policy.OVERHEAD_APPROVED_CELLS[1]: 6},
        }
        for block, cells in self.orders.items():
            (self.root / "evidence/orders" / f"{block}.json").write_bytes(
                _raw([{"cell_id": cell} for cell in cells]))
        self._write_ledgers()
        self.approval = {
            "schema": "fresh-qualification-budget-approval-v1",
            "status": "USER_APPROVED",
            "campaign_id": policy.CAMPAIGN_ID,
            "global_attempt_ceiling": policy.GLOBAL_ATTEMPT_CEILING,
            "approvals": [
                {
                    "call_id": "call_f6abbb577dcd4185a93ff7f4a5a6c625",
                    "response": "Approve both; keep global ceiling unchanged",
                    "scope": {
                        "shared_allocations": {
                            "stress": {"before": 51, "after": 69},
                            "calibration": {"before": 634, "after": 899},
                            "overhead": {"before": 2291, "after": 2291},
                        },
                        "per_cell_new_attempts": {
                            "stress": {"cells": 16, "additional_per_cell": 2},
                            "calibration": {"cells": 48, "additional_per_cell": 8},
                        },
                        "readiness_allocation_unchanged": 231,
                        "global_attempt_ceiling_unchanged": True,
                        "historical_dispatches_refunded": False,
                    },
                },
                {
                    "call_id": "call_3abc2a768d774f5f9b1243688277fe86",
                    "response": "Approve these two per-cell extensions",
                    "scope": {
                        "block": "overhead",
                        "cells": list(policy.OVERHEAD_APPROVED_CELLS),
                        "additional_per_cell": 8,
                        "shared_overhead_allocation_unchanged": 2291,
                    },
                },
            ],
            "claims": {"main_campaign_admission": False, "campaign_dispatch_authorization": False},
        }
        approval_raw = _raw(self.approval)
        (self.root / policy.APPROVAL_PATH).write_bytes(approval_raw)
        self.contract = self._contract(approval_raw)
        contract_raw = _raw(self.contract)
        (self.root / policy.CONTRACT_PATH).write_bytes(contract_raw)
        self.hash_pins = patch.object(policy, "CONTRACT_SHA256", _sha(contract_raw)), patch.object(
            policy, "APPROVAL_SHA256", _sha(approval_raw))
        for item in self.hash_pins:
            item.start()
            self.addCleanup(item.stop)
        self.config = {
            "campaign_id": policy.CAMPAIGN_ID,
            "attempt_ceiling": 15584,
            "blocks": copy.deepcopy(policy.EXPECTED_BLOCK_SPECS),
        }

    def _write_ledgers(self):
        for block, cells in self.orders.items():
            rows = []
            for cell in cells:
                count = self.counts[block].get(cell, 0)
                for number in range(count):
                    attempt = f"{block}-{cell}-{number}"
                    rows.append({
                        "record_type": "DISPATCH", "block": block, "cell_id": cell,
                        "attempt_id": attempt, "request_path": f"attempts/{attempt}/request.json",
                        "request_sha256": "a" * 64,
                    })
                    rows.append({
                        "record_type": "OUTCOME", "block": block, "cell_id": cell,
                        "attempt_id": attempt,
                    })
            (self.root / "evidence/raw" / f"{block}.jsonl").write_bytes(b"".join(map(_line, rows)))

    def _contract(self, approval_raw):
        descriptors = {}
        for block, cells in self.orders.items():
            order_path = self.root / "evidence/orders" / f"{block}.json"
            ledger_path = self.root / "evidence/raw" / f"{block}.jsonl"
            ledger_raw = ledger_path.read_bytes()
            counts = dict(sorted(self.counts[block].items()))
            descriptors[block] = {
                "ledger_path": f"evidence/raw/{block}.jsonl",
                "baseline_prefix_bytes": len(ledger_raw),
                "baseline_prefix_sha256": _sha(ledger_raw),
                "baseline_dispatch_count": sum(counts.values()),
                "baseline_dispatches_by_cell": counts,
                "baseline_row_count": sum(counts.values()) * 2,
                "order_path": f"evidence/orders/{block}.json",
                "order_sha256": _sha(order_path.read_bytes()),
                "order_cell_count": len(cells),
                "approved_cells": (list(policy.OVERHEAD_APPROVED_CELLS)
                                   if block == "overhead" else list(cells)),
                "additional_per_cell": {"stress": 2, "calibration": 8, "overhead": 8}[block],
                "block_local_cap": {"stress": 2, "calibration": 8, "overhead": 8}[block],
            }
        return {
            "schema": "fresh-qualification-budget-contract-v1",
            "status": "USER_APPROVED_BUDGET_OVERLAY_NOT_CAMPAIGN_ADMISSION",
            "campaign_id": policy.CAMPAIGN_ID,
            "global_attempt_ceiling": policy.GLOBAL_ATTEMPT_CEILING,
            "readiness_allocation": 231,
            "base_allocations": dict(policy.EXPECTED_BASE),
            "new_allocations": dict(policy.EXPECTED_NEW),
            "block_specs": copy.deepcopy(policy.EXPECTED_BLOCK_SPECS),
            "shared_deltas": {"stress": 18, "calibration": 265, "overhead": 0},
            "ledger_baselines": descriptors,
            "approval": {"path": policy.APPROVAL_PATH, "sha256": _sha(approval_raw)},
            "preservation": {
                "historical_dispatches_refunded": False,
                "other_allocations_changed": False,
                "readiness_changed": False,
                "campaign_admission": False,
            },
        }

    def _rebind_contract(self, mutate):
        contract = copy.deepcopy(self.contract)
        mutate(contract)
        raw = _raw(contract)
        (self.root / policy.CONTRACT_PATH).write_bytes(raw)
        pin = patch.object(policy, "CONTRACT_SHA256", _sha(raw))
        pin.start()
        self.addCleanup(pin.stop)
        policy.clear_process_cache_for_tests()

    def _append(self, block, cell, attempt, terminal=True):
        path = self.root / "evidence/raw" / f"{block}.jsonl"
        rows = [{
            "record_type": "DISPATCH", "block": block, "cell_id": cell,
            "attempt_id": attempt, "request_path": f"attempts/{attempt}/request.json",
            "request_sha256": "b" * 64,
        }]
        if terminal:
            rows.append({"record_type": "OUTCOME", "block": block,
                         "cell_id": cell, "attempt_id": attempt})
        with path.open("ab") as stream:
            stream.write(b"".join(map(_line, rows)))

    def test_shared_overlay_changes_only_approved_budgets_and_preserves_global_ceiling(self):
        updated, metadata = policy.overlay_allocations(
            self.root, self.config, dict(policy.EXPECTED_BASE), {"status": "BASE"})
        self.assertEqual(updated, policy.EXPECTED_NEW)
        self.assertEqual(updated["readiness"], 231)
        self.assertEqual(updated["overhead"], 2291)
        self.assertEqual(updated["auxiliary"], policy.EXPECTED_BASE["auxiliary"])
        self.assertEqual(metadata["fresh_qualification_budget_overlay"]["shared_deltas"],
                         {"stress": 18, "calibration": 265, "overhead": 0})
        self.assertEqual(metadata["allocation_sum"], sum(updated.values()))
        self.assertFalse(metadata["local_cell_caps_unchanged"])
        self.assertTrue(metadata["preserveglobal_ceiling_dominates"])
        self.assertEqual(metadata["fresh_qualification_budget_overlay"]["global_attempt_ceiling"], 15584)
        self.assertFalse(metadata["fresh_qualification_budget_overlay"]["campaign_admission"])
        self.assertFalse(metadata["fresh_qualification_budget_overlay"]["historical_dispatches_refunded"])

    def test_absolute_caps_are_baseline_plus_exact_approved_cell_deltas(self):
        caps = policy.approved_cell_caps(self.root, self.config)
        self.assertEqual(len(caps["stress"]), 16)
        self.assertEqual(len(caps["calibration"]), 48)
        self.assertEqual(caps["stress"]["stress-cell-00"], 4)
        self.assertEqual(caps["stress"]["stress-cell-02"], 3)
        self.assertEqual(caps["calibration"]["calibration-cell-00"], 14)
        self.assertEqual(caps["calibration"]["calibration-cell-47"], 13)
        self.assertEqual(caps["overhead"], {
            policy.OVERHEAD_APPROVED_CELLS[0]: 12,
            policy.OVERHEAD_APPROVED_CELLS[1]: 14,
        })

    def test_tampered_approval_bytes_refuse(self):
        path = self.root / policy.APPROVAL_PATH
        path.write_bytes(path.read_bytes() + b" ")
        with self.assertRaisesRegex(policy.BudgetPolicyError, "APPROVAL_HASH_MISMATCH"):
            policy.overlay_allocations(self.root, self.config, dict(policy.EXPECTED_BASE), {})

    def test_baseline_prefix_rewrite_refuses_even_when_jsonl_remains_valid(self):
        path = self.root / "evidence/raw/stress.jsonl"
        raw = path.read_bytes()
        self.assertIn(b'"request_sha256":"' + b"a" * 64, raw)
        path.write_bytes(raw.replace(b'"request_sha256":"' + b"a" * 64,
                                     b'"request_sha256":"' + b"b" * 64, 1))
        with self.assertRaisesRegex(policy.BudgetPolicyError, "BASELINE_PREFIX_MISMATCH"):
            policy.overlay_allocations(self.root, self.config, dict(policy.EXPECTED_BASE), {})

    def test_baseline_dispatch_counts_are_independently_checked(self):
        self._rebind_contract(lambda c: c["ledger_baselines"]["stress"].update(
            baseline_dispatches_by_cell={}))
        with self.assertRaisesRegex(policy.BudgetPolicyError, "BASELINE_COUNTS_MISMATCH"):
            policy.approved_cell_caps(self.root, self.config)

    def test_missing_ledger_refuses(self):
        (self.root / "evidence/raw/calibration.jsonl").unlink()
        with self.assertRaisesRegex(policy.BudgetPolicyError, "LEDGER_MISSING:calibration"):
            policy.approved_cell_caps(self.root, self.config)

    def test_pending_dispatch_is_charged_during_auditor_budget_admission_then_settles(self):
        policy.approved_cell_caps(self.root, self.config)
        cell = self.orders["stress"][0]
        self._append("stress", cell, "pending", terminal=False)
        updated, _metadata = policy.overlay_allocations(
            self.root, self.config, dict(policy.EXPECTED_BASE), {})
        self.assertEqual(updated["stress"], 69)
        path = self.root / "evidence/raw/stress.jsonl"
        with path.open("ab") as stream:
            stream.write(_line({"record_type": "OUTCOME", "block": "stress",
                                "cell_id": cell, "attempt_id": "pending"}))
        caps = policy.approved_cell_caps(self.root, self.config)
        self.assertEqual(caps["stress"][cell], 4)

    def test_restart_after_valid_append_rechecks_prefix_and_accepts_charged_dispatch(self):
        cell = self.orders["stress"][2]
        self._append("stress", cell, "restart-append")
        # A new controller process has no in-memory state; revalidation must
        # accept the preserved historical prefix and count the appended row.
        policy.clear_process_cache_for_tests()
        caps = policy.approved_cell_caps(self.root, self.config)
        self.assertEqual(caps["stress"][cell], self.counts["stress"][cell] + 2)

    def test_rewrite_then_append_cannot_bypass_prefix_hash(self):
        path = self.root / "evidence/raw/stress.jsonl"
        raw = path.read_bytes()
        path.write_bytes(raw.replace(b'"request_sha256":"' + b"a" * 64,
                                     b'"request_sha256":"' + b"b" * 64, 1))
        self._append("stress", self.orders["stress"][2], "tampered-append")
        with self.assertRaisesRegex(policy.BudgetPolicyError, "BASELINE_PREFIX_MISMATCH"):
            policy.approved_cell_caps(self.root, self.config)

    def test_per_cell_delta_is_a_hard_absolute_cap(self):
        policy.approved_cell_caps(self.root, self.config)
        cell = self.orders["stress"][0]  # baseline 2, approved absolute cap 4
        self._append("stress", cell, "new-one")
        self._append("stress", cell, "new-two")
        self._append("stress", cell, "over-cap")
        with self.assertRaisesRegex(policy.BudgetPolicyError, "CELL_CAP_EXCEEDED:stress"):
            policy.approved_cell_caps(self.root, self.config)

    def test_attempt_id_length_is_bounded_before_retaining_dispatch(self):
        self._append("stress", self.orders["stress"][2], "x" * 129, terminal=False)
        with self.assertRaisesRegex(policy.BudgetPolicyError, "ROW_IDENTITY_INVALID:stress"):
            policy.approved_cell_caps(self.root, self.config)

    def test_cell_cap_is_enforced_at_dispatch_before_later_rows_are_read(self):
        cell = self.orders["stress"][0]  # baseline 2, absolute cap 4
        self._append("stress", cell, "fills-cap-one")
        self._append("stress", cell, "fills-cap-two")
        path = self.root / "evidence/raw/stress.jsonl"
        with path.open("ab") as stream:
            stream.write(_line({
                "record_type": "DISPATCH", "block": "stress", "cell_id": cell,
                "attempt_id": "over-cap-before-malformed-row",
                "request_path": "attempts/over-cap/request.json",
                "request_sha256": "c" * 64,
            }))
            stream.write(b"this following row is deliberately malformed\n")
        with self.assertRaisesRegex(policy.BudgetPolicyError, "CELL_CAP_EXCEEDED:stress"):
            policy.approved_cell_caps(self.root, self.config)

    def test_large_valid_ledger_streams_above_32_mib(self):
        cell = self.orders["calibration"][47]  # baseline 5, absolute cap 13
        payload = "p" * (12 * 1024 * 1024)
        path = self.root / "evidence/raw/calibration.jsonl"
        with path.open("ab") as stream:
            for number in range(3):
                attempt = f"large-stream-{number}"
                stream.write(_line({
                    "record_type": "DISPATCH", "block": "calibration", "cell_id": cell,
                    "attempt_id": attempt, "request_path": payload,
                    "request_sha256": "d" * 64,
                }))
                stream.write(_line({
                    "record_type": "OUTCOME", "block": "calibration", "cell_id": cell,
                    "attempt_id": attempt,
                }))
        self.assertGreater(path.stat().st_size, 32 * 1024 * 1024)
        caps = policy.approved_cell_caps(self.root, self.config)
        self.assertEqual(caps["calibration"][cell], 13)

    def test_wrong_base_allocation_and_boolean_global_ceiling_refuse(self):
        wrong = dict(policy.EXPECTED_BASE, stress=50)
        with self.assertRaisesRegex(policy.BudgetPolicyError, "BASE_ALLOCATIONS_MISMATCH"):
            policy.overlay_allocations(self.root, self.config, wrong, {})
        boolean_config = dict(self.config, attempt_ceiling=True)
        with self.assertRaisesRegex(policy.BudgetPolicyError, "GLOBAL_CEILING_CHANGED"):
            policy.approved_cell_caps(self.root, boolean_config)

    def test_unknown_overhead_cell_cannot_be_added_to_approved_set(self):
        self._rebind_contract(lambda c: c["ledger_baselines"]["overhead"].update(
            approved_cells=["overhead-cell-000"]))
        with self.assertRaisesRegex(policy.BudgetPolicyError, "OVERHEAD_APPROVED_CELL_SCOPE_INVALID"):
            policy.approved_cell_caps(self.root, self.config)

    def test_order_bytes_are_pinned(self):
        path = self.root / "evidence/orders/stress.json"
        order = json.loads(path.read_bytes())
        order.reverse()
        path.write_bytes(_raw(order))
        with self.assertRaisesRegex(policy.BudgetPolicyError, "ORDER_HASH_MISMATCH:stress"):
            policy.approved_cell_caps(self.root, self.config)


class Q6ExactCapApprovalTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.source = Path(__file__).resolve().parents[1]

    def install(self):
        for relative in (policy.Q6_CAP_APPROVAL_PATH, policy.Q6_CAP_PROPOSAL_PATH):
            path = self.root / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes((self.source / relative).read_bytes())

    def test_absent_approval_preserves_existing_caps(self):
        with patch("q18_crash_recovery.approved_caps", return_value={"existing": 9}):
            self.assertEqual(policy._approved_overhead_caps(self.root), {"existing": 9})

    def test_exact_approval_changes_only_target_cap(self):
        self.install()
        with patch("q18_crash_recovery.approved_caps", return_value={"existing": 9}):
            self.assertEqual(policy._approved_overhead_caps(self.root),
                             {"existing": 9, policy.Q6_CAP_CELL: 12})

    def test_approval_tampering_fails_closed(self):
        self.install()
        path = self.root / policy.Q6_CAP_APPROVAL_PATH
        path.write_bytes(path.read_bytes().replace(b'"approved_cap": 12', b'"approved_cap": 13'))
        with self.assertRaisesRegex(policy.BudgetPolicyError, "Q6_CAP_APPROVAL_HASH_MISMATCH"):
            policy._approved_overhead_caps(self.root)

    def test_proposal_tampering_fails_closed(self):
        self.install()
        path = self.root / policy.Q6_CAP_PROPOSAL_PATH
        path.write_bytes(path.read_bytes() + b" ")
        with self.assertRaisesRegex(policy.BudgetPolicyError, "Q6_CAP_PROPOSAL_HASH_MISMATCH"):
            policy._approved_overhead_caps(self.root)

    def test_missing_bound_proposal_fails_closed(self):
        self.install()
        (self.root / policy.Q6_CAP_PROPOSAL_PATH).unlink()
        with self.assertRaisesRegex(policy.BudgetPolicyError, "BUDGET_INPUT_MISSING"):
            policy._approved_overhead_caps(self.root)

    def test_symlink_approval_fails_closed(self):
        self.install()
        path = self.root / policy.Q6_CAP_APPROVAL_PATH
        raw = path.read_bytes()
        path.unlink()
        target = self.root / "copied-approval.json"
        target.write_bytes(raw)
        path.symlink_to(target)
        with self.assertRaisesRegex(policy.BudgetPolicyError, "BUDGET_INPUT_SYMLINK"):
            policy._approved_overhead_caps(self.root)


if __name__ == "__main__":
    unittest.main()
