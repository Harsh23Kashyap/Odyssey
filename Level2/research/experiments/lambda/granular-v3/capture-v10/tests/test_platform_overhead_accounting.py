import copy
import unittest
from unittest.mock import patch
from pathlib import Path
import json
import hashlib
import tempfile

from platform_exact_failure_accounting import canonical_sha
from platform_overhead_accounting import (scoped_admission, approved_overhead_scope, DOCUMENT_PINS,
    validated_shared_charge_total, effective_overhead_cell_caps)


class ApprovedOverheadScopeTests(unittest.TestCase):
    def test_sparse_approved_caps_preserve_original_limits_for_every_other_cell(self):
        root = Path(__file__).resolve().parents[1]
        config = json.loads((root / 'config/campaign.json').read_bytes())
        overrides = {'Q6-sf10-m3072-n2-off': 16, 'Q18-sf10-m1769-n2-off': 9}
        caps = effective_overhead_cell_caps(config, overrides)
        self.assertEqual(len(caps), 320)
        self.assertEqual(caps['Q6-sf10-m3072-n2-off'], 16)
        self.assertEqual(caps['Q18-sf10-m1769-n2-off'], 9)
        self.assertEqual(caps['Q1-sf1-m1769-n1-off'], 8)
        self.assertEqual({cap for cell, cap in caps.items() if cell not in overrides}, {8})
        for bad in ({'unknown-cell': 8}, {'Q6-sf10-m3072-n2-off': True},
                    {'Q6-sf10-m3072-n2-off': 0}):
            with self.assertRaisesRegex(ValueError, 'CAP_CATALOG_INVALID'):
                effective_overhead_cell_caps(config, bad)
        changed = copy.deepcopy(config)
        changed['blocks']['overhead']['cap'] = 9
        with self.assertRaisesRegex(ValueError, 'CAP_CATALOG_INVALID'):
            effective_overhead_cell_caps(changed, overrides)

    def test_live_global_and_other_block_charges_cannot_exceed_limits(self):
        good = {'attempt_ceiling': 15584, 'total_dispatches': 15584,
                'query_dispatches': 15574, 'auditor_session_dispatches': 10,
                'blocks': {'overhead': {'dispatches': 1714, 'allocation': 2291},
                           'other': {'dispatches': 13860, 'allocation': 13860}}}
        self.assertEqual(validated_shared_charge_total(good), 15584)
        for change in ('global-charge', 'global-limit', 'other-block-charge'):
            value = copy.deepcopy(good)
            if change == 'global-charge': value['total_dispatches'] += 1
            elif change == 'global-limit': value['attempt_ceiling'] += 1
            else: value['blocks']['other']['dispatches'] += 1
            with self.assertRaisesRegex(ValueError, 'SHARED_BUDGET_EXCEEDED'):
                validated_shared_charge_total(value)

    def test_shared_summary_must_preserve_query_and_auditor_session_charges(self):
        good = {'attempt_ceiling': 15584, 'total_dispatches': 1724,
                'query_dispatches': 1714, 'auditor_session_dispatches': 10,
                'blocks': {'overhead': {'dispatches': 1714, 'allocation': 2291}}}
        self.assertEqual(validated_shared_charge_total(good), 1724)
        for fault in ('query', 'sessions', 'total', 'negative-block', 'boolean-block'):
            value = copy.deepcopy(good)
            if fault == 'query': value['query_dispatches'] = 0
            elif fault == 'sessions': value['auditor_session_dispatches'] = -1
            elif fault == 'total': value['total_dispatches'] = 0
            elif fault == 'negative-block': value['blocks']['overhead']['dispatches'] = -1
            else: value['blocks']['overhead']['dispatches'] = True
            with self.assertRaisesRegex(ValueError, 'SHARED_BUDGET_EXCEEDED'):
                validated_shared_charge_total(value)

    def test_missing_source_or_build_gate_blocks_before_policy_loading(self):
        with patch('campaign.require_gate', side_effect=ValueError('PREREQUISITE_MISSING')):
            with self.assertRaisesRegex(ValueError, 'PREREQUISITE_MISSING'):
                approved_overhead_scope(Path('/nonexistent'),
                    {'campaign_id': 'lambda-granular-v3-capture-r10'}, 'overhead', [], {}, [], [], [])

    def test_policy_failure_ids_must_match_owner_and_proposal(self):
        source = Path(__file__).resolve().parents[1] / 'python'
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'python').mkdir()
            pins = dict(DOCUMENT_PINS)
            for name in pins:
                data = (source / name).read_bytes()
                if name == 'platform-overhead-failure-policy-v1.json':
                    policy = json.loads(data)
                    policy['failure_attempts'][0]['attempt_id'] = 'unapproved-failure'
                    data = json.dumps(policy).encode()
                    pins[name] = hashlib.sha256(data).hexdigest()
                (root / 'python' / name).write_bytes(data)
            with patch('campaign.require_gate'), patch('campaign.require_verified_sources'), \
                    patch('archive.verify_sources'), patch('platform_overhead_accounting.DOCUMENT_PINS', pins):
                with self.assertRaisesRegex(ValueError, 'EXACT_OVERHEAD_APPROVAL_BINDING'):
                    approved_overhead_scope(root, {'campaign_id': 'lambda-granular-v3-capture-r10',
                        'attempt_ceiling': 15584}, 'overhead', [], {}, [], [], [])

    def fixture(self):
        rows, pins, integrity, joins = [], [], [], []
        for i in range(10):
            aid, request = 'failed-' + str(i), 'request-' + str(i)
            dispatch = {'record_type': 'DISPATCH', 'attempt_id': aid}
            outcome = {'record_type': 'OUTCOME', 'attempt_id': aid, 'block': 'overhead',
                'cell_id': 'cell', 'cohort': 'excluded',
                'qualification': {'benchmark_eligible': False, 'failure_identity_complete': True,
                                  'platform_join_complete': True},
                'observation': {'request_id': request, 'failure': {'category': 'OOM'}}}
            rows.extend([dispatch, outcome])
            pins.append({'attempt_id': aid, 'cell_id': 'cell', 'request_id': request,
                'failure_category': 'OOM', 'dispatch_canonical_sha256': canonical_sha(dispatch),
                'outcome_canonical_sha256': canonical_sha(outcome)})
            integrity.append({'attempt_id': aid, 'complete': False, 'logs_dropped_observed': False,
                              'environment_ids': ['process']})
            joins.append({'attempt_id': aid, 'status': 'JOINED'})
        integrity.append({'attempt_id': 'measurement', 'complete': True, 'logs_dropped_observed': False,
                          'environment_ids': ['process']})
        joins.append({'attempt_id': 'measurement', 'status': 'JOINED'})
        approval = {'owner_answer': 'Approve this exact amendment', 'automatic_future_exceptions': False,
            'prior_charges_preserved': True, 'attempt_ids': [p['attempt_id'] for p in pins],
            'overhead_ceiling': 2291, 'global_ceiling': 15584}
        scope = {'current_cohort_attempt_ids': [i['attempt_id'] for i in integrity],
            'platform_completeness_scope': 'CURRENT_DEPLOYMENT_COHORT_ALL_TERMINAL_ATTEMPTS',
            'current_cohort_environment_ids': ['process'],
            'current_cohort_reports_complete': True, 'current_cohort_environment_integrity_complete': True,
            'current_cohort_runtime_done_complete': False, 'current_cohort_platform_complete': False}
        return [rows, {'failure_attempts': pins}, approval, scope, integrity, joins,
                [{'environment_id': 'process', 'status_found': True, 'integrity_complete': True}]]

    def test_accounted_admission_preserves_raw_incompleteness(self):
        args = self.fixture()
        before = copy.deepcopy(args)
        result = scoped_admission(*args)
        self.assertTrue(result['approved_scope_conditions_satisfied'])
        self.assertFalse(result['platform_complete'])
        self.assertNotIn('platform_gate_eligible', result)
        self.assertNotIn('gate_written', result)
        self.assertFalse(result['accounting_writes_gate'])
        self.assertEqual(args, before)

    def test_the_fixed_amendment_requires_exactly_ten_distinct_failures(self):
        for change in ('remove-one', 'duplicate-policy-row', 'duplicate-approval-id'):
            args = self.fixture()
            if change == 'remove-one':
                args[0] = args[0][2:]
                args[1]['failure_attempts'] = args[1]['failure_attempts'][1:]
                args[2]['attempt_ids'] = args[2]['attempt_ids'][1:]
                args[3]['current_cohort_attempt_ids'] = args[3]['current_cohort_attempt_ids'][1:]
                args[4] = args[4][1:]
                args[5] = args[5][1:]
            elif change == 'duplicate-policy-row':
                args[1]['failure_attempts'].append(copy.deepcopy(args[1]['failure_attempts'][0]))
            else:
                args[2]['attempt_ids'].append(args[2]['attempt_ids'][0])
            with self.assertRaisesRegex(ValueError, 'FAILURE_CARDINALITY'):
                scoped_admission(*args)

    def test_every_other_attempt_and_all_integrity_checks_remain_required(self):
        for fault in ('new-gap', 'missing-report', 'dropped', 'missing-status', 'bad-status',
                      'duplicate-runtime', 'raw-flags', 'approval', 'budget',
                      'scientific-scope', 'historical-scientific-gap', 'foreign-status',
                      'missing-attribution', 'uncovered-process', 'duplicate-status'):
            with self.subTest(fault=fault):
                args = self.fixture()
                if fault == 'new-gap': args[4][-1]['complete'] = False
                elif fault == 'missing-report': args[5][-1]['status'] = 'MISSING_REPORT'
                elif fault == 'dropped': args[4][-1]['logs_dropped_observed'] = True
                elif fault == 'missing-status': args[6][0]['status_found'] = False
                elif fault == 'bad-status': args[6][0]['integrity_complete'] = False
                elif fault == 'duplicate-runtime': args[4].append(copy.deepcopy(args[4][0]))
                elif fault == 'raw-flags': args[3]['current_cohort_platform_complete'] = True
                elif fault == 'approval': args[2]['automatic_future_exceptions'] = True
                elif fault == 'budget': args[2]['global_ceiling'] += 1
                elif fault == 'scientific-scope': args[3]['platform_completeness_scope'] = 'CALIBRATION_EPOCH'
                elif fault == 'historical-scientific-gap': args[3]['scientific_platform_complete'] = False
                elif fault == 'foreign-status': args[6][0]['environment_id'] = 'other'
                elif fault == 'missing-attribution': args[4][-1]['environment_ids'] = []
                elif fault == 'uncovered-process': args[4][-1]['environment_ids'] = ['other']
                else: args[6].append(copy.deepcopy(args[6][0]))
                with self.assertRaises(ValueError):
                    scoped_admission(*args)


if __name__ == '__main__':
    unittest.main()
