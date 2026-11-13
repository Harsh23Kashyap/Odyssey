"""Exact preserved-crash recovery boundaries, including controller integration."""
import copy
import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import q18_on_crash_recovery as recovery
from controller import reviewed_recorder_capacity_loss

ROOT = Path(__file__).resolve().parents[1]


class ExactOnCrashTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.config = json.loads((ROOT / 'config/campaign.json').read_text())
        cls.rows = []
        with (ROOT / 'evidence/raw/overhead.jsonl').open('rb') as stream:
            for raw in stream:
                if recovery.ATTEMPT.encode() in raw:
                    row = json.loads(raw)
                    if row.get('attempt_id') == recovery.ATTEMPT:
                        cls.rows.append(row)
        cls.outcome = cls.rows[-1]

    def test_exact_preservation_is_valid_without_admission(self):
        before = copy.deepcopy(self.rows)
        self.assertTrue(recovery.preserved_failure(ROOT, self.config, 'overhead', self.outcome, self.rows))
        with tempfile.TemporaryDirectory() as temporary:
            self.assertFalse(recovery.reviewed_crash(Path(temporary), self.config,
                                                    'overhead', self.outcome, self.rows))
        self.assertEqual(self.rows, before)

    def test_other_attempt_never_inherits_approval(self):
        outcome = dict(self.outcome, attempt_id='future-attempt')
        self.assertFalse(recovery.reviewed_crash(ROOT, self.config, 'overhead', outcome, self.rows))

    def test_other_block_never_inherits_approval(self):
        self.assertFalse(recovery.reviewed_crash(ROOT, self.config, 'reserve', self.outcome, self.rows))

    def test_changed_caps_or_campaign_rejected(self):
        for field, value in [('attempt_ceiling', 15585), ('campaign_id', 'another')]:
            config = copy.deepcopy(self.config)
            config[field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                recovery.preserved_failure(ROOT, config, 'overhead', self.outcome, self.rows)
        config = copy.deepcopy(self.config)
        config['blocks']['overhead']['cap'] = 9
        with self.assertRaises(ValueError):
            recovery.preserved_failure(ROOT, config, 'overhead', self.outcome, self.rows)

    def test_mutated_or_reordered_pair_rejected(self):
        for rows in [self.rows[::-1], self.rows[:1], self.rows + self.rows]:
            with self.subTest(length=len(rows)), self.assertRaises(ValueError):
                recovery.preserved_failure(ROOT, self.config, 'overhead', self.outcome, rows)

    def test_promoted_timing_or_changed_failure_rejected(self):
        for key, value in [('cohort', 'retained'), ('qualification', {'benchmark_eligible': True}),
                           ('observation', {'failure': {'category': 'OOM'}})]:
            outcome = copy.deepcopy(self.outcome)
            outcome[key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                recovery.preserved_failure(ROOT, self.config, 'overhead', outcome, [self.rows[0], outcome])

    def test_controller_routes_only_exact_attempt_to_new_reviewer(self):
        with patch('q18_on_crash_recovery.reviewed_crash', return_value=False) as review:
            self.assertFalse(reviewed_recorder_capacity_loss(ROOT, self.config, 'overhead', self.outcome, self.rows))
            review.assert_called_once_with(ROOT.resolve(), self.config, 'overhead', self.outcome, self.rows)

    def test_source_review_and_hashes_required_for_admission(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            proposal = json.loads((ROOT / (recovery.BASE + 'proposed-recovery.json')).read_text())
            paths = [recovery.BASE + 'owner-approval-20261113.json',
                     recovery.BASE + 'proposed-recovery.json', self.rows[0]['request_path']]
            paths += [ref['path'] for ref in proposal['evidence'].values()]
            identity_paths = {'config': 'config/campaign.json', 'freeze': 'evidence/source/freeze.json',
                'controller': 'python/controller.py', 'module': 'python/q18_on_crash_recovery.py',
                'build': 'evidence/build/manifest.json', 'deployment': 'evidence/gates/deploy.json'}
            paths += list(identity_paths.values())
            for relative in set(paths):
                destination = root / relative
                destination.parent.mkdir(parents=True, exist_ok=True)
                destination.write_bytes((ROOT / relative).read_bytes())
            ledger = root / 'evidence/raw/overhead.jsonl'
            ledger.parent.mkdir(parents=True)
            os.link(ROOT / 'evidence/raw/overhead.jsonl', ledger)
            review = {'status': 'REVIEWED_EXACT_SETTLED_EXTENSION_CRASH',
                'attempt_id': recovery.ATTEMPT, 'cell_id': recovery.CELL,
                'approval_sha256': recovery.APPROVAL_SHA, 'proposal_sha256': recovery.PROPOSAL_SHA,
                'automatic_future_recovery': False, 'budget_refunded': False,
                'trace_promoted': False, 'cell_declared_infeasible': False,
                'reviewers': ['root', 'q18_review_luna'], 'independent_source_review_passed': True,
                'reviewed_utc': '2026-11-13T00:00:00+00:00',
                'rationale': 'Exact preserved failure reviewed for normal budgeted continuation.',
                'active_identities': {k: hashlib.sha256((root / v).read_bytes()).hexdigest()
                                      for k, v in identity_paths.items()}}
            destination = root / recovery.REVIEW_PATH
            destination.parent.mkdir(parents=True)
            destination.write_text(json.dumps(review))
            self.assertTrue(recovery.reviewed_crash(root, self.config, 'overhead', self.outcome, self.rows))
            for key in ['automatic_future_recovery', 'budget_refunded', 'trace_promoted', 'cell_declared_infeasible']:
                bad = copy.deepcopy(review)
                bad[key] = True
                destination.write_text(json.dumps(bad))
                with self.subTest(key=key), self.assertRaises(ValueError):
                    recovery.reviewed_crash(root, self.config, 'overhead', self.outcome, self.rows)
            destination.write_text(json.dumps(review))
            for key, value in [('reviewers', ['root']), ('independent_source_review_passed', False),
                               ('rationale', ''), ('reviewed_utc', '2026-11-13T00:00:00')]:
                bad = copy.deepcopy(review)
                bad[key] = value
                destination.write_text(json.dumps(bad))
                with self.subTest(key=key), self.assertRaises(ValueError):
                    recovery.reviewed_crash(root, self.config, 'overhead', self.outcome, self.rows)
            destination.write_text(json.dumps(review))
            (root / 'python/controller.py').write_bytes(b'changed source')
            with self.assertRaises(ValueError):
                recovery.reviewed_crash(root, self.config, 'overhead', self.outcome, self.rows)
