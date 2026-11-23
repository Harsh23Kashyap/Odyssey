"""No-cloud tests for the exact recovery's stop-after-any-later-failure rule."""
import copy
import json
from contextlib import ExitStack
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import controller
from q18_n1_crash_recovery import ATTEMPT, CELL, REVIEW_PATH, subsequent_failure
import test_recorder_fail_stop as fixtures
from deployment_generation import resolve_generation

CAMPAIGN = 'lambda-granular-v3-capture-r10'


def row(aid, success=True, category=None):
    return {'record_type': 'OUTCOME', 'block': 'overhead', 'cell_id': CELL,
        'attempt_id': aid, 'cohort': 'retained' if success else 'excluded',
        'observation': {'query_success': success, 'trace_complete': True,
                        'failure': {'category': category} if category else None},
        'qualification': {'query_correct': success, 'benchmark_eligible': success,
                          'qualification_errors': []}}


class N1PostRecoveryStopTests(unittest.TestCase):
    def test_anchor_and_scope_boundaries(self):
        anchor = row(ATTEMPT, False, 'TELEMETRY_EXTENSION_FAILURE')
        failed = row('later', False, 'ENGINE_MEMORY_EXHAUSTED')
        before = copy.deepcopy([anchor, failed])
        self.assertEqual(subsequent_failure(before, 'overhead', CAMPAIGN)['attempt_id'], 'later')
        self.assertEqual(before, [anchor, failed])
        self.assertIsNone(subsequent_failure([failed, anchor, row('good')], 'overhead', CAMPAIGN))
        self.assertIsNone(subsequent_failure([], 'reserve', CAMPAIGN))
        self.assertIsNone(subsequent_failure([], 'overhead', 'other'))
        for rows in [[], [failed], [anchor, anchor]]:
            with self.subTest(rows=len(rows)), self.assertRaises(ValueError):
                subsequent_failure(rows, 'overhead', CAMPAIGN)
        other = dict(failed, cell_id='other')
        self.assertIsNone(subsequent_failure([anchor, other], 'overhead', CAMPAIGN))

    def test_incomplete_or_incorrect_later_outcomes_stop(self):
        anchor = row(ATTEMPT, False, 'TELEMETRY_EXTENSION_FAILURE')
        for update in [{'observation': {}}, {'qualification': {}},
                       {'qualification': {'query_correct': False, 'benchmark_eligible': False}},
                       {'observation': {'query_success': False, 'failure': {'category': 'OOM'}}}]:
            bad = row('later')
            bad.update(update)
            with self.subTest(update=update):
                self.assertIsNotNone(subsequent_failure([anchor, bad], 'overhead', CAMPAIGN))

    def run_fixture(self, existing_failure, review_valid=True):
        helper = fixtures.RecorderFailStopTests()
        with tempfile.TemporaryDirectory() as temporary, ExitStack() as stack:
            root = Path(temporary).resolve()
            config, cell, guards = helper.fixture(root, 'overhead', cap=8)
            config['campaign_id'] = CAMPAIGN
            (root / 'config/campaign.json').write_text(json.dumps(config))
            cell['cell_id'] = CELL
            (root / 'evidence/orders/overhead.json').write_text(json.dumps([cell]))
            review = root / REVIEW_PATH
            review.parent.mkdir(parents=True)
            review.write_text('{}')
            helper.append_settled(root, 'overhead', row(ATTEMPT, False, 'TELEMETRY_EXTENSION_FAILURE'))
            if existing_failure:
                helper.append_settled(root, 'overhead', row('later', False, 'ENGINE_MEMORY_EXHAUSTED'))
            generation = resolve_generation(root, config, root / 'evidence/build/worker.zip')
            auditor = Mock()
            for name, value in [('verify_sources', None),
                    ('resolve_operation_generation', (generation, None)),
                    ('select_current_generation_auditor_mode', None),
                    ('deployment_generation_cohort', None), ('calibration_epoch_view', None),
                    ('reviewed_recorder_capacity_loss', review_valid),
                    ('validate_function', None), ('function_config', {}),
                    ('storage_guard_catalog', guards), ('shared_dispatch_count', 1),
                    ('assert_dispatch_budget', {'total_dispatches': 1}),
                    ('create_archive_auditor_client', auditor), ('stop_requested', None)]:
                stack.enter_context(patch('controller.' + name, return_value=value))
            stack.enter_context(patch('remote_archive.enabled', return_value=False))
            clients = stack.enter_context(patch('controller.session_clients', return_value=(None, Mock(), None, None)))
            def settle(root, config, block, cell, state, *args, **kwargs):
                return helper.append_settled(root, block, row('later', False, 'ENGINE_MEMORY_EXHAUSTED'), state)
            execute = stack.enter_context(patch('controller.execute_attempt', side_effect=settle))
            if not review_valid:
                with self.assertRaisesRegex(ValueError, 'EXACT_N1_RECOVERY_SOURCE_BOUND_ANCHOR_REQUIRED'):
                    controller.run_block(root, config, 'overhead')
                clients.assert_not_called()
                execute.assert_not_called()
                auditor.close.assert_not_called()
                return
            result = controller.run_block(root, config, 'overhead')
            self.assertEqual(result['state'], 'PAUSED_EXACT_RECOVERY_REVIEW')
            self.assertFalse(result['retry_allowed'])
            self.assertEqual(result['failure']['attempt_id'], 'later')
            records = controller.read_records(controller.ledger_path(root, 'overhead'))
            self.assertEqual(sum(r['record_type'] == 'DISPATCH' for r in records), 2)
            self.assertEqual(sum(r['record_type'] == 'OUTCOME' for r in records), 2)
            self.assertEqual(config['blocks']['overhead']['cap'], 8)
            if existing_failure:
                clients.assert_not_called()
                execute.assert_not_called()
                auditor.close.assert_not_called()
                self.assertEqual(result['new_attempts'], 0)
            else:
                self.assertEqual(execute.call_count, 1)
                auditor.close.assert_called_once()
                self.assertEqual(result['new_attempts'], 1)

    def test_existing_failure_stops_before_clients(self):
        self.run_fixture(True)

    def test_invalid_review_stops_before_clients(self):
        self.run_fixture(False, review_valid=False)

    def test_just_settled_resource_failure_closes_and_never_dispatches_again(self):
        self.run_fixture(False)
