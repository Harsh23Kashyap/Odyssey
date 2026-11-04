"""Strict, inactive-by-default R10 within-global reallocation decision tests."""
import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from actions import atomic_create_json, digest
from budget_policy import (
    CONTINUATION_R10_CAMPAIGN,
    R10_REALLOCATION_AUTHORIZATION_BASIS,
    R10_REALLOCATION_AUTHORIZATION_CONTEXT,
    R10_REALLOCATION_CELLS_CAPS,
    R10_REALLOCATION_CURRENT,
    R10_REALLOCATION_HISTORICAL,
    R10_REALLOCATION_NEW,
    R10_REALLOCATION_SCOPE,
    R10_REALLOCATION_TRANSFER,
    R10_REALLOCATION_TYPE,
    R10_REALLOCATION_CONFIG_KEY,
    shared_allocations,
)


class BudgetReallocationTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve() / 'capture-v10'
        self.root.mkdir()
        self.config = {
            'campaign_id': CONTINUATION_R10_CAMPAIGN,
            'attempt_ceiling': 15584,
            'blocks': copy.deepcopy(R10_REALLOCATION_CELLS_CAPS),
        }
        self.campaigns = self._campaigns()
        self.decision_path = self.root / 'evidence/decisions/r10-within-global-reallocation.json'
        # These tests exercise the historical 181-allocation boundary. The
        # current 231 epoch overlay has separate contract-backed tests; keep
        # that production gate out of this isolated legacy fixture.
        epoch = patch(
            'readiness_budget_epoch_admission.overlay_readiness_allocation',
            side_effect=lambda root, config, allocations, policy: (allocations, policy),
        )
        epoch.start()
        self.addCleanup(epoch.stop)
        # The newly approved stress/calibration overlay is validated separately;
        # this suite remains a regression for the original within-global decision.
        fresh_budget = patch(
            'fresh_qualification_budget_policy.overlay_allocations',
            side_effect=lambda root, config, allocations, policy: (allocations, policy),
        )
        fresh_budget.start()
        self.addCleanup(fresh_budget.stop)

    def _campaigns(self):
        names = ('readiness','stress','calibration','overhead','auxiliary',
                 'discovery','confirmation','reserve','faults')
        empty = {name: 0 for name in names}
        current = {'root': str(self.root), 'campaign_id': CONTINUATION_R10_CAMPAIGN,
                   'dispatches_by_block': dict(empty)}
        r9 = dict(empty, readiness=41, stress=19, calibration=250, overhead=348)
        r8 = dict(empty, readiness=19)
        earlier = dict(empty, readiness=41)
        return [
            current,
            {'root': str(self.root.parent / 'capture-v9'),
             'campaign_id': 'lambda-granular-v3-capture-r9','dispatches_by_block': r9},
            {'root': str(self.root.parent / 'capture-v8'),
             'campaign_id': 'lambda-granular-v3-capture-r8','dispatches_by_block': r8},
            {'root': str(self.root.parent / 'capture-v7'),
             'campaign_id': 'lambda-granular-v3-capture-r7','dispatches_by_block': earlier},
        ]

    def _decision(self):
        return {
            'schema_version': 1,
            'record_type': R10_REALLOCATION_TYPE,
            'scope': R10_REALLOCATION_SCOPE,
            'campaign_id': CONTINUATION_R10_CAMPAIGN,
            'authorization_basis': R10_REALLOCATION_AUTHORIZATION_BASIS,
            'authorization_context': R10_REALLOCATION_AUTHORIZATION_CONTEXT,
            'current_campaign_identity': {'root_relative': '.', 'campaign_id': CONTINUATION_R10_CAMPAIGN},
            'historical_campaign_inventory': [
                {'root_relative': '../capture-v7','campaign_id':'lambda-granular-v3-capture-r7'},
                {'root_relative': '../capture-v8','campaign_id':'lambda-granular-v3-capture-r8'},
                {'root_relative': '../capture-v9','campaign_id':'lambda-granular-v3-capture-r9'},
            ],
            'historical_dispatches_by_block': dict(R10_REALLOCATION_HISTORICAL),
            'current_campaign_dispatches_at_adoption': dict(R10_REALLOCATION_CURRENT),
            'old_allocations': {
                'readiness': 181, 'stress': 32, 'calibration': 384, 'overhead': 2560,
                'auxiliary': 992, 'discovery': 3840, 'confirmation': 3840,
                'reserve': 3840, 'faults': 16,
            },
            'new_allocations': dict(R10_REALLOCATION_NEW),
            'transfers': dict(R10_REALLOCATION_TRANSFER),
            'allocation_sum_before': 15685,
            'allocation_sum_after': 15685,
            'global_attempt_ceiling': 15584,
            'global_ceiling_unchanged': True,
            'local_cell_caps_unchanged': copy.deepcopy(R10_REALLOCATION_CELLS_CAPS),
            'dispatch_refunds': False,
            'minimum_fresh_attempt_capacity': {'calibration': 384, 'stress': 32},
            'overhead_expected_attempts': 1600,
            'overhead_fresh_capacity_after_reallocation': 1943,
        }

    def _activate(self, payload=None, reference_changes=None):
        decision = copy.deepcopy(payload if payload is not None else self._decision())
        atomic_create_json(self.decision_path, decision)
        reference = {
            'decision_path': str(self.decision_path.relative_to(self.root)),
            'decision_sha256': digest(self.decision_path),
        }
        reference.update(reference_changes or {})
        self.config[R10_REALLOCATION_CONFIG_KEY] = reference

    def _resolve(self):
        with patch('budget_policy.validate_phase_continuation_r10',
                   return_value={'derivation': {'sha256': 'd'*64},
                                 'readiness_approval': {'sha256': 'a'*64}}):
            return shared_allocations(self.root, self.config,
                {name: cells['cells'] * cells['cap'] for name,cells in self.config['blocks'].items()},
                self.campaigns)

    def test_legacy_r10_without_reference_keeps_original_allocations(self):
        allocations, policy = self._resolve()
        self.assertEqual(allocations['readiness'], 181)
        self.assertEqual(allocations['calibration'], 384)
        self.assertEqual(allocations['stress'], 32)
        self.assertEqual(allocations['overhead'], 2560)
        self.assertEqual(policy['status'], 'OWNER_APPROVED_R10_READINESS_AMENDMENT')
        self.assertFalse(self.decision_path.exists())

    def test_valid_hash_bound_decision_is_opt_in_zero_sum_and_preserves_limits(self):
        self._activate()
        allocations, policy = self._resolve()
        self.assertEqual(allocations, R10_REALLOCATION_NEW)
        self.assertEqual(policy['status'], 'ENGINEERING_DECISION_WITHIN_GLOBAL_REALLOCATION')
        self.assertTrue(policy['new_owner_consent'])
        self.assertFalse(policy['reallocation_explicit_numeric_owner_consent'])
        self.assertEqual(policy['engineering_decision']['allocation_sum_before'], 15685)
        self.assertEqual(policy['engineering_decision']['allocation_sum_after'], 15685)
        self.assertEqual(sum(policy['engineering_decision']['transfers'].values()), 0)
        self.assertEqual(policy['engineering_decision']['global_attempt_ceiling'], 15584)
        self.assertEqual(allocations['overhead'] - R10_REALLOCATION_HISTORICAL['overhead'], 1943)
        self.assertEqual(self.config['blocks'], R10_REALLOCATION_CELLS_CAPS)

    def test_unknown_reference_fields_rejected(self):
        self._activate(reference_changes={'approval_path': 'fake.json'})
        with self.assertRaisesRegex(ValueError, 'REFERENCE_FIELDS_INVALID'):
            self._resolve()

    def test_wrong_hash_rejected(self):
        self._activate(reference_changes={'decision_sha256': '0'*64})
        with self.assertRaisesRegex(ValueError, 'DECISION_HASH_MISMATCH'):
            self._resolve()

    def test_path_escape_rejected(self):
        self._activate(reference_changes={'decision_path': '../outside.json'})
        with self.assertRaisesRegex(ValueError, 'DECISION_PATH_INVALID'):
            self._resolve()

    def test_path_outside_decisions_directory_rejected(self):
        self._activate(reference_changes={'decision_path': 'evidence/receipts/approvals/x.json'})
        with self.assertRaisesRegex(ValueError, 'DECISION_PATH_INVALID'):
            self._resolve()

    def test_symlink_decision_rejected(self):
        outside = self.root / 'outside.json'
        outside.write_text(json.dumps(self._decision()))
        self.decision_path.parent.mkdir(parents=True)
        self.decision_path.symlink_to(outside)
        self.config[R10_REALLOCATION_CONFIG_KEY] = {
            'decision_path': str(self.decision_path.relative_to(self.root)),
            'decision_sha256': digest(outside),
        }
        with self.assertRaisesRegex(ValueError, 'MISSING_OR_SYMLINK'):
            self._resolve()

    def test_symlink_parent_rejected(self):
        real = self.root / 'real-decisions'
        real.mkdir()
        self.decision_path.parent.parent.mkdir(parents=True)
        self.decision_path.parent.symlink_to(real)
        actual = real / self.decision_path.name
        actual.write_text(json.dumps(self._decision()))
        self.config[R10_REALLOCATION_CONFIG_KEY] = {
            'decision_path': str(self.decision_path.relative_to(self.root)),
            'decision_sha256': digest(actual),
        }
        with self.assertRaisesRegex(ValueError, 'MISSING_OR_SYMLINK'):
            self._resolve()

    def test_unknown_decision_field_rejected(self):
        decision = self._decision(); decision['owner_approved'] = True
        self._activate(decision)
        with self.assertRaisesRegex(ValueError, 'FIELDS_OR_IDENTITIES_INVALID'):
            self._resolve()

    def test_explicit_numeric_approval_claim_rejected(self):
        decision = self._decision(); decision['new_owner_consent'] = True
        self._activate(decision)
        with self.assertRaisesRegex(ValueError, 'FIELDS_OR_IDENTITIES_INVALID'):
            self._resolve()

    def test_refund_semantics_rejected(self):
        decision = self._decision(); decision['dispatch_refunds'] = True
        self._activate(decision)
        with self.assertRaisesRegex(ValueError, 'FIELDS_OR_IDENTITIES_INVALID'):
            self._resolve()

    def test_global_ceiling_change_rejected(self):
        decision = self._decision(); decision['global_attempt_ceiling'] = 15585
        self._activate(decision)
        with self.assertRaisesRegex(ValueError, 'FIELDS_OR_IDENTITIES_INVALID'):
            self._resolve()

    def test_new_allocations_or_transfer_mutation_rejected(self):
        for path, value in [('new_allocations', dict(R10_REALLOCATION_NEW, calibration=635)),
                            ('transfers', dict(R10_REALLOCATION_TRANSFER, overhead=-268))]:
            with self.subTest(path=path):
                self.decision_path = self.root / f'evidence/decisions/{path}.json'
                decision = self._decision(); decision[path] = value
                self._activate(decision)
                with self.assertRaisesRegex(ValueError, 'FIELDS_OR_IDENTITIES_INVALID'):
                    self._resolve()

    def test_changed_historical_counter_invalidates_decision(self):
        self._activate()
        self.campaigns[1]['dispatches_by_block']['calibration'] += 1
        with self.assertRaisesRegex(ValueError, 'HISTORICAL_COUNTERS_CHANGED'):
            self._resolve()

    def test_dispatches_after_adoption_are_accepted_and_remain_charged(self):
        self._activate()
        current = self.campaigns[0]['dispatches_by_block']
        current.update(calibration=3, stress=2, overhead=5)
        allocations, policy = self._resolve()
        decision = policy['engineering_decision']
        self.assertEqual(decision['current_campaign_dispatches_at_adoption'], R10_REALLOCATION_CURRENT)
        self.assertEqual(decision['current_campaign_dispatches_by_block'], current)
        self.assertEqual(allocations, R10_REALLOCATION_NEW)
        self.assertEqual(allocations['calibration'] - R10_REALLOCATION_HISTORICAL['calibration'] - current['calibration'], 381)
        self.assertEqual(allocations['stress'] - R10_REALLOCATION_HISTORICAL['stress'] - current['stress'], 30)
        self.assertEqual(allocations['overhead'] - R10_REALLOCATION_HISTORICAL['overhead'] - current['overhead'], 1938)

    def test_controller_budget_remains_charged_after_adoption(self):
        self._activate()
        blocks = copy.deepcopy(R10_REALLOCATION_CELLS_CAPS)
        self.config['related_campaign_roots'] = ['../capture-v9', '../capture-v8', '../capture-v7']
        current_counts = dict(R10_REALLOCATION_CURRENT, calibration=3, stress=2, overhead=5)
        self._write_campaign(self.root, self.config, current_counts)
        history = {
            'capture-v9': dict(R10_REALLOCATION_CURRENT, readiness=41, stress=19, calibration=250, overhead=348),
            'capture-v8': dict(R10_REALLOCATION_CURRENT, readiness=19),
            'capture-v7': dict(R10_REALLOCATION_CURRENT, readiness=41),
        }
        for folder, counts in history.items():
            campaign_root = self.root.parent / folder
            campaign_root.mkdir()
            campaign_config = {
                'campaign_id': folder.replace('capture-v', 'lambda-granular-v3-capture-r'),
                'attempt_ceiling': 15584, 'blocks': blocks,
            }
            self._write_campaign(campaign_root, campaign_config, counts)

        from controller import shared_budget_summary
        with patch('budget_policy.validate_phase_continuation_r10',
                   return_value={'derivation': {'sha256': 'd'*64},
                                 'readiness_approval': {'sha256': 'a'*64}}):
            summary = shared_budget_summary(self.root, self.config)
        self.assertEqual(summary['blocks']['calibration']['allocation'], 634)
        self.assertEqual(summary['blocks']['calibration']['dispatches'], 253)
        self.assertEqual(summary['blocks']['calibration']['remaining'], 381)
        self.assertEqual(summary['blocks']['stress']['dispatches'], 21)
        self.assertEqual(summary['blocks']['stress']['remaining'], 30)
        self.assertEqual(summary['blocks']['overhead']['dispatches'], 353)
        self.assertEqual(summary['blocks']['overhead']['remaining'], 1938)

    @staticmethod
    def _write_campaign(root, config, counts):
        config_dir = root / 'config'
        config_dir.mkdir(parents=True, exist_ok=True)
        (config_dir / 'campaign.json').write_text(json.dumps(config))
        for block in config['blocks']:
            count = counts.get(block, 0)
            if count:
                evidence = root / 'evidence/raw'
                evidence.mkdir(parents=True, exist_ok=True)
                with (evidence / f'{block}.jsonl').open('w') as stream:
                    for index in range(count):
                        stream.write(json.dumps({'record_type': 'DISPATCH', 'attempt_id': f'{block}-{index}'}) + '\n')

    def test_campaign_inventory_change_invalidates_decision(self):
        self._activate()
        self.campaigns[2]['campaign_id'] = 'renamed-history'
        with self.assertRaisesRegex(ValueError, 'FIELDS_OR_IDENTITIES_INVALID'):
            self._resolve()

    def test_global_or_local_cap_mutations_rejected(self):
        self._activate()
        self.config['attempt_ceiling'] = 15585
        with self.assertRaisesRegex(ValueError, 'CAMPAIGN_OR_GLOBAL_CEILING_INVALID'):
            self._resolve()
        self.config['attempt_ceiling'] = 15584
        self.config['blocks']['overhead'] = {'cells': 640, 'cap': 4}
        with self.assertRaisesRegex(ValueError, 'LOCAL_CELL_CAPS_CHANGED'):
            self._resolve()


if __name__ == '__main__':
    unittest.main()
