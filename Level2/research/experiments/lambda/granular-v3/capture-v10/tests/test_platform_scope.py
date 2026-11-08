"""Generation-scoped platform evidence retains historical gaps and global guards."""
import copy
import unittest
from platform_logs import platform_completeness_scope, reviewed_cohort_environment_status


class PlatformScopeTests(unittest.TestCase):
    def fixture(self):
        binding = {'deployment_cohort': {'source_freeze_sha256': 'frozen'},
                   'restart_review_sha256': 'reviewed'}
        cohort = {'current_attempt_ids': {'current-good', 'current-incomplete'},
                  'historical_attempt_ids': {'historical-crash'},
                  'identity': copy.deepcopy(binding['deployment_cohort']),
                  'restart_review_sha256': binding['restart_review_sha256']}
        ids = ['current-good', 'current-incomplete', 'historical-crash']
        joins = [{'attempt_id': identity, 'status': 'JOINED'} for identity in ids]
        telemetry = [{'attempt_id': identity, 'complete': identity != 'historical-crash'}
                     for identity in ids]
        environments = [{'environment_id': 'env-current', 'integrity_complete': True},
                        {'environment_id': 'env-historical', 'integrity_complete': True}]
        return joins, telemetry, environments, ids, binding, cohort

    def run_current_scope(self, args):
        return platform_completeness_scope(*args,
            current_environment_status=[args[2][0]])

    def test_historical_gap_visible_but_every_current_attempt_required(self):
        args = self.fixture()
        scope = self.run_current_scope(args)
        self.assertTrue(scope['current_cohort_platform_complete'])
        self.assertFalse(scope['all_recorded_platform_complete'])
        self.assertTrue(scope['current_cohort_reports_complete'])
        self.assertTrue(scope['current_cohort_environment_integrity_complete'])
        self.assertTrue(scope['all_recorded_reports_complete'])
        self.assertEqual(scope['historical_missing_runtime_done_attempts'], ['historical-crash'])
        self.assertEqual(scope['current_cohort_attempt_ids'], ['current-good', 'current-incomplete'])
        # The second current attempt represents a failed/incomplete capture; its
        # runtime completion remains required despite exclusion from model fitting.
        args[1][1]['complete'] = False
        scope = self.run_current_scope(args)
        self.assertFalse(scope['current_cohort_platform_complete'])
        self.assertEqual(scope['current_missing_runtime_done_attempts'], ['current-incomplete'])
        self.assertTrue(scope['all_recorded_reports_complete'])
        self.assertFalse(scope['all_recorded_platform_complete'])

    def test_historical_report_and_environment_gaps_remain_visible_without_poisoning_current(self):
        for fault in ('historical-report', 'environment'):
            with self.subTest(fault=fault):
                args = self.fixture()
                if fault == 'historical-report':
                    args[0][2]['status'] = 'MISSING_REPORT'
                else:
                    args[2][1]['integrity_complete'] = False
                scope = self.run_current_scope(args)
                self.assertTrue(scope['current_cohort_platform_complete'])
                self.assertFalse(scope['all_recorded_platform_complete'])
                self.assertFalse(scope['all_recorded_reports_complete'] if fault == 'historical-report'
                                 else scope['all_recorded_environment_integrity_complete'])

    def test_current_report_runtime_and_environment_gaps_still_block(self):
        for fault in ('report', 'runtime', 'environment'):
            with self.subTest(fault=fault):
                args = self.fixture()
                if fault == 'report': args[0][0]['status'] = 'MISSING_REPORT'
                elif fault == 'runtime': args[1][0]['complete'] = False
                else: args[2][0]['integrity_complete'] = False
                scope = self.run_current_scope(args)
                self.assertFalse(scope['current_cohort_platform_complete'])

    def test_environment_attribution_is_exact_for_current_executions(self):
        current = [{'attempt_id': 'c1', 'status': 'JOINED', 'request_id': 'r1'}]
        integrity = [{'attempt_id': 'c1', 'status': 'JOINED', 'request_id': 'r1',
                      'complete': True, 'logs_dropped_observed': False}]
        statuses = [{'environment_id': 'env-c', 'status_found': True, 'integrity_complete': True},
                    {'environment_id': 'env-old', 'status_found': True, 'integrity_complete': False}]
        selected = reviewed_cohort_environment_status({'c1'}, {'c1': {'env-c'}, 'old': {'env-old'}},
                                                       statuses, integrity, current)
        self.assertEqual([row['environment_id'] for row in selected], ['env-c'])
        for mapping in ({}, {'c1': {'env-c', 'env-other'}}):
            with self.subTest(mapping=mapping), self.assertRaisesRegex(
                    ValueError, 'PLATFORM_COHORT_ENVIRONMENT_ATTRIBUTION_MISSING_OR_CONFLICT'):
                reviewed_cohort_environment_status({'c1'}, mapping, statuses, integrity, current)
        missing_status = reviewed_cohort_environment_status({'c1'}, {'c1': {'env-missing'}},
                                                             statuses, integrity, current)
        self.assertEqual(missing_status[0]['status_found'], False)
        self.assertEqual(missing_status[0]['integrity_complete'], False)

    def test_current_request_conflict_logs_dropped_and_unexpected_na_refuse(self):
        join = {'attempt_id': 'c1', 'status': 'JOINED', 'request_id': 'r1'}
        good = {'attempt_id': 'c1', 'status': 'JOINED', 'request_id': 'r1',
                'complete': True, 'logs_dropped_observed': False}
        statuses = [{'environment_id': 'env-c', 'status_found': True, 'integrity_complete': True}]
        mapping = {'c1': {'env-c'}}
        with self.assertRaisesRegex(ValueError, 'PLATFORM_COHORT_REQUEST_ID_MISSING_OR_CONFLICT'):
            reviewed_cohort_environment_status({'c1'}, mapping, statuses,
                [{**good, 'request_id': 'other'}], [join])
        with self.assertRaisesRegex(ValueError, 'PLATFORM_COHORT_UNEXPECTED_NOT_APPLICABLE'):
            reviewed_cohort_environment_status({'c1'}, mapping, statuses,
                [{**good, 'status': 'NOT_APPLICABLE_UNKNOWN'}], [join])
        dropped_scope = platform_completeness_scope([join],
            [{**good, 'complete': False, 'logs_dropped_observed': True}], statuses,
            ['c1'], {'deployment_cohort': {'source_freeze_sha256': 'frozen'},
                     'restart_review_sha256': 'reviewed'},
            {'current_attempt_ids': {'c1'}, 'historical_attempt_ids': set(),
             'identity': {'source_freeze_sha256': 'frozen'}, 'restart_review_sha256': 'reviewed'},
            current_environment_status=statuses)
        self.assertFalse(dropped_scope['current_cohort_platform_complete'])

    def test_typed_nonexecution_is_the_only_current_na_exception(self):
        proof = {'schema': 'PRESEND_PROOF'}
        join = {'attempt_id': 'p', 'status': 'NOT_APPLICABLE_PROVEN_PRESEND',
                'request_id': None, 'nonexecution_proof': proof}
        integrity = {'attempt_id': 'p', 'status': 'NOT_APPLICABLE_PROVEN_PRESEND',
                     'request_id': None, 'complete': True, 'nonexecution_proof': proof}
        selected = reviewed_cohort_environment_status({'p'}, {}, [], [integrity], [join])
        self.assertEqual(selected, [])
        with self.assertRaisesRegex(ValueError, 'PLATFORM_COHORT_PRESEND_PROOF_CONFLICT'):
            reviewed_cohort_environment_status({'p'}, {}, [], [integrity],
                [{**join, 'nonexecution_proof': {'schema': 'OTHER'}}])

    def test_duplicate_missing_and_stale_cohort_identity_rejected(self):
        for fault in ('duplicate-join', 'duplicate-telemetry', 'missing-telemetry',
                      'identity', 'restart', 'missing-member', 'overlap', 'empty-current'):
            with self.subTest(fault=fault):
                args = self.fixture()
                if fault == 'duplicate-join': args[0].append(copy.deepcopy(args[0][0]))
                elif fault == 'duplicate-telemetry': args[1].append(copy.deepcopy(args[1][0]))
                elif fault == 'missing-telemetry': args[1].pop()
                elif fault == 'identity': args[5]['identity']['source_freeze_sha256'] = 'stale'
                elif fault == 'restart': args[5]['restart_review_sha256'] = 'stale'
                elif fault == 'missing-member': args[5]['current_attempt_ids'].remove('current-incomplete')
                elif fault == 'empty-current':
                    args[5]['historical_attempt_ids'].update(args[5]['current_attempt_ids'])
                    args[5]['current_attempt_ids'] = set()
                    args[4]['terminal_full_block'] = True
                else: args[5]['historical_attempt_ids'].add('current-good')
                with self.assertRaisesRegex(ValueError, 'PLATFORM_SCOPE_'):
                    platform_completeness_scope(*args)

    def test_noncohort_and_reserve_none_preserve_all_recorded_semantics(self):
        args = self.fixture()
        scope = platform_completeness_scope(*args[:-1], None)
        self.assertEqual(scope['platform_completeness_scope'], 'ALL_RECORDED_TERMINAL_ATTEMPTS')
        self.assertFalse(scope['current_cohort_platform_complete'])
        self.assertFalse(scope['all_recorded_platform_complete'])
        self.assertEqual(scope['historical_reviewed_attempt_ids'], [])
        args[1][2]['complete'] = True
        self.assertTrue(platform_completeness_scope(*args[:-1], None)['all_recorded_platform_complete'])


if __name__ == '__main__':
    unittest.main()
