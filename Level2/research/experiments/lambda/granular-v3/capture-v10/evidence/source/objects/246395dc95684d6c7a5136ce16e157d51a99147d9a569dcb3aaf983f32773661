"""Qualification keeps reviewed capture loss separate from identity samples."""
import copy
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'python'))
import campaign


class ReviewedRecorderLossIdentityTests(unittest.TestCase):
    def setUp(self):
        self.row = {'attempt_id': sorted(campaign.REVIEWED_IDENTITY_LOSS_ATTEMPT_IDS)[0], 'block': 'overhead',
                    'observation': {'trace_identity_coverage': {
                        'complete': False, 'errors': ['TRACE_AUDIT_NOT_RUN']}},
                    'qualification': {'benchmark_eligible': False, 'trace_complete': False}}
        self.records = {'overhead': [self.row]}

    def population(self):
        return [dict(copy.deepcopy(self.row), attempt_id=aid)
                for aid in sorted(campaign.REVIEWED_IDENTITY_LOSS_ATTEMPT_IDS)]

    def select(self, row):
        population = self.population()
        population[0] = row
        return self.select_population(population)

    def select_population(self, rows):
        return campaign.separate_reviewed_recorder_loss_identity_rows(
            Path('/fixture'), {'campaign_id': 'fixture'}, rows, self.records)

    @patch('controller.reviewed_recorder_capacity_loss', return_value=True)
    def test_validated_loss_is_separate_and_original_is_unchanged(self, review):
        before = copy.deepcopy(self.row)
        self.assertEqual(self.select(self.row), ([], sorted(campaign.REVIEWED_IDENTITY_LOSS_ATTEMPT_IDS)))
        self.assertEqual(self.row, before)
        self.assertEqual(review.call_count, 9)

    @patch('controller.reviewed_recorder_capacity_loss', return_value=False)
    def test_unreviewed_failure_remains_in_identity_checks(self, review):
        with self.assertRaisesRegex(ValueError, 'EXACT_POPULATION'):
            self.select(self.row)

    @patch('controller.reviewed_recorder_capacity_loss', side_effect=ValueError('changed evidence'))
    def test_invalid_review_fails_closed(self, review):
        with self.assertRaisesRegex(ValueError, 'changed evidence'):
            self.select(self.row)

    @patch('controller.reviewed_recorder_capacity_loss', return_value=True)
    def test_review_cannot_hide_parser_error_or_promoted_sample(self, review):
        variants = []
        for key, value in [('benchmark_eligible', True), ('trace_complete', True)]:
            row = copy.deepcopy(self.row); row['qualification'][key] = value; variants.append(row)
        row = copy.deepcopy(self.row)
        row['observation']['trace_identity_coverage']['errors'] = ['TRACE_EVENT_IDENTITY_MISMATCH']
        variants.append(row)
        row = copy.deepcopy(self.row); row['block'] = 'discovery'; variants.append(row)
        for row in variants:
            with self.subTest(row=row):
                with self.assertRaisesRegex(ValueError, 'EXACT_POPULATION'):
                    self.select(row)


    @patch('controller.reviewed_recorder_capacity_loss', return_value=True)
    def test_extra_reviewed_loss_stays_subject_to_identity_checks(self, review):
        extra = dict(copy.deepcopy(self.row), attempt_id='new-reviewed-loss')
        identity, excluded = self.select_population([*self.population(), extra])
        self.assertEqual(identity, [extra])
        self.assertEqual(excluded, sorted(campaign.REVIEWED_IDENTITY_LOSS_ATTEMPT_IDS))
        self.assertEqual(review.call_count, 9)

    @patch('controller.reviewed_recorder_capacity_loss', return_value=True)
    def test_duplicate_or_missing_known_loss_fails_closed(self, review):
        for population in (self.population()[:-1], [*self.population(), self.row]):
            with self.subTest(size=len(population)):
                with self.assertRaisesRegex(ValueError, 'EXACT_POPULATION'):
                    self.select_population(population)

    def test_fixed_population_excludes_special_crash_review_branches(self):
        from q18_n1_crash_recovery import ATTEMPT as n1
        from q18_on_crash_recovery import ATTEMPT as on
        from q18_crash_recovery import ATTEMPT as off
        self.assertEqual(len(campaign.REVIEWED_IDENTITY_LOSS_ATTEMPT_IDS), 9)
        self.assertTrue(campaign.REVIEWED_IDENTITY_LOSS_ATTEMPT_IDS.isdisjoint({n1, on, off}))


    @patch('controller.reviewed_recorder_capacity_loss', return_value=True)
    def test_qualification_rejects_additional_loss_before_publication(self, review):
        extra = dict(copy.deepcopy(self.row), attempt_id='new-reviewed-loss')
        rows = [*self.population(), extra]
        with tempfile.TemporaryDirectory() as temporary, \
                patch('campaign.qualification_platform_evidence', return_value={}), \
                patch('campaign.require_gate'), \
                patch('campaign.read_records', return_value=[]), \
                patch('campaign.telemetry_resource_contract', return_value={}), \
                patch('campaign.identity_coverage_rows', return_value=(rows, [])), \
                patch('campaign.atomic_create_json') as publish:
            with self.assertRaisesRegex(ValueError, 'PARQUET_IDENTITY_COVERAGE_NOT_QUALIFIED'):
                campaign.qualify_capture(Path(temporary), {'campaign_id': 'fixture'},
                                         allocation_evidence={})
            publish.assert_not_called()
        self.assertEqual(review.call_count, 9)


if __name__ == '__main__':
    unittest.main()
