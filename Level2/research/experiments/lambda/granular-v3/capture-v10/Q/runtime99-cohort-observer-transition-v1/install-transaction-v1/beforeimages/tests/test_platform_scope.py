"""Generation-scoped platform evidence retains historical gaps and global guards."""
import copy
import unittest
from platform_logs import platform_completeness_scope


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
        environments = [{'integrity_complete': True}, {'integrity_complete': True}]
        return joins, telemetry, environments, ids, binding, cohort

    def test_historical_gap_visible_but_every_current_attempt_required(self):
        args = self.fixture()
        scope = platform_completeness_scope(*args)
        self.assertTrue(scope['current_cohort_platform_complete'])
        self.assertFalse(scope['all_recorded_platform_complete'])
        self.assertEqual(scope['historical_missing_runtime_done_attempts'], ['historical-crash'])
        self.assertEqual(scope['current_cohort_attempt_ids'], ['current-good', 'current-incomplete'])
        # The second current attempt represents a failed/incomplete capture; its
        # runtime completion remains required despite exclusion from model fitting.
        args[1][1]['complete'] = False
        scope = platform_completeness_scope(*args)
        self.assertFalse(scope['current_cohort_platform_complete'])
        self.assertEqual(scope['current_missing_runtime_done_attempts'], ['current-incomplete'])

    def test_all_historical_reports_and_all_environments_still_required(self):
        for fault in ('historical-report', 'environment'):
            with self.subTest(fault=fault):
                args = self.fixture()
                if fault == 'historical-report':
                    args[0][2]['status'] = 'MISSING_REPORT'
                else:
                    args[2][1]['integrity_complete'] = False
                self.assertFalse(platform_completeness_scope(*args)['current_cohort_platform_complete'])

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
