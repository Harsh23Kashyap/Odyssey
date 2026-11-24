"""Replay rejection checks against exact preserved failure rows."""
import copy
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'python'))
from controller import read_records, ledger_path
from failure_accounting_candidate import account


class ExactFailureAccountingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.proposal = json.loads(Path(__file__).with_name(
            'retained-cohort-and-exact-failure-accounting-v2.json').read_text())
        cls.ids = {r['attempt_id'] for r in cls.proposal['failure_attempts']}
        cls.rows = [r for r in read_records(ledger_path(ROOT, 'overhead'))
                    if r.get('attempt_id') in cls.ids]

    def test_original_failures_stay_incomplete_and_excluded(self):
        before = copy.deepcopy(self.rows)
        result = account(self.rows, self.proposal, self.ids)
        self.assertFalse(result['platform_complete'])
        self.assertFalse(result['platform_gate_eligible'])
        self.assertFalse(result['future_exceptions'])
        self.assertEqual(self.rows, before)

    def test_changed_failure_population_refuses(self):
        for ids in (self.ids | {'new-failure'}, self.ids - {min(self.ids)}):
            with self.assertRaisesRegex(ValueError, 'MISSING_SET_CHANGED'):
                account(self.rows, self.proposal, ids)

    def test_changed_or_promoted_rows_refuse(self):
        for fault in ('dispatch', 'request', 'promote', 'duplicate', 'missing'):
            with self.subTest(fault=fault):
                rows = copy.deepcopy(self.rows)
                if fault == 'dispatch':
                    next(r for r in rows if r['record_type'] == 'DISPATCH')['request_sha256'] = 'changed'
                elif fault == 'request':
                    next(r for r in rows if r['record_type'] == 'OUTCOME')['observation']['request_id'] = 'changed'
                elif fault == 'promote':
                    row = next(r for r in rows if r['record_type'] == 'OUTCOME')
                    row['cohort'] = 'retained'
                    row['qualification']['benchmark_eligible'] = True
                elif fault == 'duplicate': rows.append(copy.deepcopy(rows[0]))
                else: rows.pop()
                with self.assertRaises(ValueError):
                    account(rows, self.proposal, self.ids)


if __name__ == '__main__':
    unittest.main()
