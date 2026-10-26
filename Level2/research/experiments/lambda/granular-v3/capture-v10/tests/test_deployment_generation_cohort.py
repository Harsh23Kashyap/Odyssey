"""No-cloud checks for reviewed deployment-generation cohort handling."""
import base64
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'python'))
from actions import append_jsonl, atomic_create_json
from controller import (CellState, block_ledger_binding, deployment_generation_cohort,
                        export_block, ledger_path, read_records, run_block)
from deployment_generation import resolve_generation


class DeploymentGenerationCohortTests(unittest.TestCase):
    def test_campaign_closure_archives_restart_reviews(self):
        from campaign import CLOSURE_EVIDENCE_DIRECTORIES
        self.assertIn('reviews', CLOSURE_EVIDENCE_DIRECTORIES)
        self.assertIn('operations', CLOSURE_EVIDENCE_DIRECTORIES)

    def fixture(self, root, cap=2):
        config = {
            'campaign_id': 'cohort-fixture',
            'blocks': {'readiness': {'cells': 1, 'cap': cap, 'conditioning': 0, 'retained': 1}},
            'attempt_ceiling': 10,
            'aws': {'account': '123456789012', 'region': 'us-west-1', 'function_prefix': 'fixture'},
            'matrix': {'memory_mb': [10240]},
            'platform_capture': {'mode': 'cloudwatch_only'},
        }
        cell = {'cell_id': 'Q6-sf5-m10240-n2', 'query': 'Q6', 'scale_factor': 5,
                'memory_mb': 10240, 'target_partitions': 2}
        atomic_create_json(root / 'config/campaign.json', config)
        atomic_create_json(root / 'evidence/orders/readiness.json', [cell])
        freeze = root / 'evidence/source/freeze.json'
        freeze.parent.mkdir(parents=True, exist_ok=True)
        freeze.write_text('{"status":"FROZEN"}\n')
        package = root / 'evidence/build/worker.zip'
        package.parent.mkdir(parents=True, exist_ok=True)
        package.write_bytes(b'current-worker-package')
        freeze_sha = hashlib.sha256(freeze.read_bytes()).hexdigest()
        package_sha = hashlib.sha256(package.read_bytes()).hexdigest()
        atomic_create_json(root / 'evidence/build/manifest.json', {
            'source_freeze_sha256': freeze_sha, 'package_sha256': package_sha,
            'telemetry_layer_sha256': None, 'worker_package_path': 'evidence/build/worker.zip',
        })
        generation = resolve_generation(root, config, package)
        function_name = generation.function_prefix + '-m10240'
        code_sha = base64.b64encode(bytes.fromhex(package_sha)).decode()
        actual = {'FunctionName': function_name, 'CodeSha256': code_sha, 'Layers': []}
        row = {'memory_mb': 10240, 'function_name': function_name, 'version': '1',
               'package_sha256': package_sha, 'source_freeze_sha256': freeze_sha,
               'build_manifest_sha256': generation.build_manifest_sha256,
               'telemetry_layer_arn': None, 'telemetry_layer_sha256': None,
               'configuration': actual}
        index = {'schema_version': 1, 'account': config['aws']['account'], 'functions': [row],
                 'generation': {'source_freeze_sha256': freeze_sha,
                    'build_manifest_sha256': generation.build_manifest_sha256,
                    'worker_package_sha256': package_sha, 'telemetry_layer_sha256': None,
                    'function_prefix': generation.function_prefix}, 'telemetry_layer': None}
        atomic_create_json(generation.directory / 'index.json', index)
        return config, cell, generation, row

    @staticmethod
    def append_attempt(root, cell, identity, attempt_id='legacy-1', eligible=False, error=False,
                       terminal_failure=None, recorder_failure=False, cohort='readiness',
                       process_uuid=None, lambda_error_type=None):
        dispatch = {'record_type': 'DISPATCH', 'block': 'readiness', 'cell_id': cell['cell_id'],
                    'attempt_id': attempt_id, 'deployment_identity': identity}
        observation = {'query_success': terminal_failure is None and not error}
        if process_uuid is not None:
            observation['process_uuid'] = process_uuid
        if terminal_failure is not None:
            observation.update(controller_terminal_failure=True, correctness_success=False,
                               failure={'category': terminal_failure, 'stage': 'PLATFORM_TERMINAL_NO_WORKER_RECORD'})
            if lambda_error_type is not None:
                observation['failure']['raw_lambda_payload'] = {'errorType': lambda_error_type}
        if recorder_failure:
            observation['trace_index'] = {'enabled': True, 'complete': False,
                'failure_reasons': ['RECORDER_FAILURE'], 'rejected_events': 1,
                'attempted_events': 1, 'written_events': 0}
        outcome = {'record_type': 'OUTCOME', 'block': 'readiness', 'cell_id': cell['cell_id'],
                   'attempt_id': attempt_id, 'cohort': cohort,
                   'qualification': {'benchmark_eligible': eligible,
                                     'qualification_errors': ['OLD_OR_CURRENT_FAILURE'] if error else [],
                                     'query_correct': not error and terminal_failure is None},
                   'observation': observation}
        for row in (dispatch, outcome):
            append_jsonl(ledger_path(root, 'readiness'), row)
        return dispatch, outcome

    def approve_prefix(self, root, config, cell, generation):
        ledger = ledger_path(root, 'readiness')
        raw = ledger.read_bytes()
        rows = [json.loads(line) for line in raw.splitlines()]
        line_hashes = {}
        for line, row in zip(raw.splitlines(keepends=True), rows):
            line_hashes[(row['record_type'], row['attempt_id'])] = hashlib.sha256(line).hexdigest()
        dispatches = {row['attempt_id']: row for row in rows if row['record_type'] == 'DISPATCH'}
        historical = []
        for row in rows:
            if row['record_type'] != 'OUTCOME':
                continue
            dispatch = dispatches[row['attempt_id']]
            historical.append({'attempt_id': row['attempt_id'],
                'dispatch_line_sha256': line_hashes[('DISPATCH', row['attempt_id'])],
                'outcome_line_sha256': line_hashes[('OUTCOME', row['attempt_id'])],
                'record_type': 'OUTCOME', 'prior_deployment_identity': dispatch['deployment_identity']})
        receipt = {'schema_version': 1, 'status': 'ENGINEERING_REVIEWED_RESTART_APPROVED',
            'decision': 'CONTINUE_WITH_CURRENT_DEPLOYMENT_GENERATION', 'block': 'readiness',
            'baseline_ledger_prefix_bytes': len(raw),
            'baseline_ledger_prefix_sha256': hashlib.sha256(raw).hexdigest(),
            'current_generation': {'source_freeze_sha256': generation.source_freeze_sha256,
                'build_manifest_sha256': generation.build_manifest_sha256,
                'worker_package_sha256': generation.worker_package_sha256,
                'telemetry_layer_sha256': generation.telemetry_layer_sha256,
                'function_prefix': generation.function_prefix},
            'reviewed_historical_attempts': historical,
            'reviewed_by': 'engineering-review-test', 'reviewed_utc': '2026-10-25T00:00:00Z',
            'rationale': 'Prior attempt belongs to a different deployment generation; retain its ledger and budget charge.'}
        atomic_create_json(root / 'evidence/reviews/deployment-generation-restarts/readiness.json', receipt)

    def test_unreviewed_legacy_failure_blocks_and_reviewed_one_does_not_count(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            config, cell, generation, current = self.fixture(root)
            old = {'function_name': 'fixture-r10-m10240', 'version': '1',
                   'package_sha256': 'a' * 64}
            self.append_attempt(root, cell, old, eligible=True, error=True)
            records = read_records(ledger_path(root, 'readiness'))
            with self.assertRaisesRegex(RuntimeError, 'DEPLOYMENT_GENERATION_RESTART_REVIEW_REQUIRED'):
                block_ledger_binding(root, config, 'readiness')
            self.approve_prefix(root, config, cell, generation)
            binding = block_ledger_binding(root, config, 'readiness')
            self.assertFalse(binding['terminal_full_block'])
            cohort = deployment_generation_cohort(root, config, 'readiness', [cell], records, True)
            self.assertEqual(cohort['historical_attempt_ids'], ['legacy-1'])
            state = CellState(config['blocks']['readiness'], records, cohort['current_attempt_ids'])
            self.assertEqual(state.retained, 0)
            self.assertEqual(len(state.dispatches), 1)  # cap charge is retained
            self.assertEqual(state.can_dispatch(), True)

    def test_current_generation_correctness_failure_still_stops_before_clients(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            config, cell, _generation, current = self.fixture(root)
            self.append_attempt(root, cell, {key: current[key] for key in
                ('function_name', 'version', 'package_sha256')}, eligible=False, error=True)
            with patch('controller.verify_sources'), patch('controller.session_clients') as clients:
                with self.assertRaisesRegex(RuntimeError, 'BLOCK_CONTAINS_IDENTITY_OR_CORRECTNESS_FAILURE'):
                    run_block(root, config, 'readiness')
            clients.assert_not_called()

    def _run_block_without_dispatch(self, root, config):
        guard_path = root / 'evidence/orders/readiness-storage-guard.json'
        guard_path.write_text('{}\n')
        client = unittest.mock.MagicMock()
        with patch('controller.verify_sources'), patch('controller.session_clients', return_value=(None, client, None, None)) as clients, \
             patch('controller.validate_function'), \
             patch('controller.function_config', return_value={}), \
             patch('controller.storage_guard_catalog', return_value={'allowance_bytes': {}, 'default_bytes': 0, 'semantics': 'fixture'}), \
             patch('controller.shared_dispatch_count', return_value=1):
            result = run_block(root, config, 'readiness', limit=0)
        clients.assert_called_once()
        return result

    def test_terminal_resource_failures_remain_retryable_but_unclassified_failure_stops(self):
        for category in ('OOM', 'TIMEOUT'):
            with self.subTest(category=category), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                config, cell, _generation, current = self.fixture(root)
                self.append_attempt(root, cell, {key: current[key] for key in
                    ('function_name', 'version', 'package_sha256')}, terminal_failure=category)
                result = self._run_block_without_dispatch(root, config)
                self.assertEqual(result['state'], 'PARTIAL')
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            config, cell, generation, current = self.fixture(root, cap=4)
            self.append_attempt(root, cell, {key: current[key] for key in
                ('function_name', 'version', 'package_sha256')}, terminal_failure='RUNTIME_FAILURE_UNCLASSIFIED')
            ledger = ledger_path(root, 'readiness')
            before = ledger.read_bytes()
            state_before = CellState(config['blocks']['readiness'], read_records(ledger), cell_id=cell['cell_id'])
            with patch('controller.verify_sources'), patch('controller.session_clients') as clients, \
                    patch('controller.assert_dispatch_budget') as budget:
                result = run_block(root, config, 'readiness', limit=0)
            clients.assert_not_called()
            budget.assert_not_called()
            self.assertEqual(result['state'], 'PAUSED_RECORDER_FAILURE')
            self.assertEqual(result['source'], 'EXISTING_LEDGER')
            self.assertEqual(result['new_attempts'], 0)
            self.assertFalse(result['retry_allowed'])
            self.assertEqual(result['recorder_failure']['signals'], ['TERMINAL_FAILURE_REQUIRES_REVIEW'])
            self.assertEqual(ledger.read_bytes(), before)
            state_after = CellState(config['blocks']['readiness'], read_records(ledger), cell_id=cell['cell_id'])
            self.assertEqual((len(state_after.dispatches), state_after.definition['cap']),
                             (len(state_before.dispatches), state_before.definition['cap']))

    def test_extension_error_type_stops_even_if_old_record_says_oom(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            config, cell, _generation, current = self.fixture(root)
            self.append_attempt(root, cell, {key: current[key] for key in
                ('function_name', 'version', 'package_sha256')}, terminal_failure='OOM',
                lambda_error_type='Extension.Crash')
            ledger = ledger_path(root, 'readiness')
            before = ledger.read_bytes()
            state_before = CellState(config['blocks']['readiness'], read_records(ledger), cell_id=cell['cell_id'])
            with patch('controller.verify_sources'), patch('controller.session_clients') as clients, \
                    patch('controller.assert_dispatch_budget') as budget:
                result = run_block(root, config, 'readiness', limit=0)
            clients.assert_not_called()
            budget.assert_not_called()
            self.assertEqual(result['state'], 'PAUSED_RECORDER_FAILURE')
            self.assertEqual(result['source'], 'EXISTING_LEDGER')
            self.assertEqual(result['new_attempts'], 0)
            self.assertFalse(result['retry_allowed'])
            self.assertEqual(result['recorder_failure']['signals'], ['TERMINAL_FAILURE_REQUIRES_REVIEW'])
            self.assertEqual(ledger.read_bytes(), before)
            state_after = CellState(config['blocks']['readiness'], read_records(ledger), cell_id=cell['cell_id'])
            self.assertEqual((len(state_after.dispatches), state_after.definition['cap']),
                             (len(state_before.dispatches), state_before.definition['cap']))

    def test_reviewed_historical_recorder_failure_is_ignored_but_current_one_pauses(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            config, cell, generation, current = self.fixture(root)
            self.append_attempt(root, cell,
                {'function_name': 'fixture-old-g-m10240', 'version': '1', 'package_sha256': 'a' * 64},
                recorder_failure=True)
            self.approve_prefix(root, config, cell, generation)
            result = self._run_block_without_dispatch(root, config)
            self.assertEqual(result['state'], 'PARTIAL')
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            config, cell, _generation, current = self.fixture(root)
            self.append_attempt(root, cell, {key: current[key] for key in
                ('function_name', 'version', 'package_sha256')}, recorder_failure=True)
            with patch('controller.verify_sources'), patch('controller.session_clients') as clients:
                result = run_block(root, config, 'readiness', limit=0)
            clients.assert_not_called()
            self.assertEqual(result['state'], 'PAUSED_RECORDER_FAILURE')

    def test_prior_generation_success_does_not_satisfy_current_conditioning(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            config, cell, generation, current = self.fixture(root, cap=4)
            config['blocks']['readiness']['conditioning'] = 1
            package = {key: current[key] for key in ('function_name', 'version', 'package_sha256')}
            old = {'function_name': 'fixture-old-g-m10240', 'version': '1', 'package_sha256': 'b' * 64}
            self.append_attempt(root, cell, old, eligible=True, cohort='conditioning', process_uuid='old-process')
            self.approve_prefix(root, config, cell, generation)
            self.append_attempt(root, cell, package, attempt_id='current-condition', eligible=True,
                                cohort='conditioning', process_uuid='current-process')
            self.append_attempt(root, cell, package, attempt_id='current-retained', eligible=True,
                                cohort='retained', process_uuid='current-process')
            records = read_records(ledger_path(root, 'readiness'))
            cohort = deployment_generation_cohort(root, config, 'readiness', [cell], records, True)
            state = CellState(config['blocks']['readiness'], records, cohort['current_attempt_ids'])
            self.assertEqual(state.conditioned, 1)
            self.assertEqual(state.retained, 1)

    def test_reviewed_prefix_allows_append_only_current_generation_cohort(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            config, cell, generation, current = self.fixture(root)
            old = {'function_name': 'fixture-old-g-m10240', 'version': '2',
                   'package_sha256': 'c' * 64}
            self.append_attempt(root, cell, old, eligible=True, error=False)
            self.approve_prefix(root, config, cell, generation)
            current_identity = {key: current[key] for key in
                                ('function_name', 'version', 'package_sha256')}
            self.append_attempt(root, cell, current_identity, attempt_id='current-1', eligible=True)
            records = read_records(ledger_path(root, 'readiness'))
            cohort = deployment_generation_cohort(root, config, 'readiness', [cell], records, True)
            self.assertEqual(cohort['historical_attempt_ids'], ['legacy-1'])
            self.assertEqual(cohort['current_attempt_ids'], {'current-1'})
            state = CellState(config['blocks']['readiness'], records, cohort['current_attempt_ids'])
            self.assertEqual(state.retained, 1)
            self.assertEqual(len(state.dispatches), 2)  # old and current both consume cap
            binding = block_ledger_binding(root, config, 'readiness')
            self.assertTrue(binding['terminal_full_block'])
            self.assertTrue(binding['restart_review_sha256'])

    def test_new_unreviewed_noncurrent_attempt_after_prefix_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            config, cell, generation, _current = self.fixture(root)
            self.append_attempt(root, cell,
                {'function_name': 'fixture-old-g-m10240', 'version': '1', 'package_sha256': 'd' * 64},
                eligible=False, error=True)
            self.approve_prefix(root, config, cell, generation)
            self.append_attempt(root, cell,
                {'function_name': 'unreviewed-generation', 'version': '1', 'package_sha256': 'e' * 64},
                attempt_id='new-stale', eligible=False, error=True)
            records = read_records(ledger_path(root, 'readiness'))
            with self.assertRaisesRegex(RuntimeError, 'DEPLOYMENT_GENERATION_RESTART_UNREVIEWED_SUFFIX'):
                deployment_generation_cohort(root, config, 'readiness', [cell], records, True)

    def test_changed_reviewed_prefix_bytes_are_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            config, cell, generation, _current = self.fixture(root)
            self.append_attempt(root, cell,
                {'function_name': 'fixture-old-g-m10240', 'version': '1', 'package_sha256': '1' * 64},
                eligible=False, error=True)
            self.approve_prefix(root, config, cell, generation)
            path = ledger_path(root, 'readiness')
            records = read_records(path)
            raw = path.read_bytes()
            path.write_bytes(b' ' + raw[1:])
            with self.assertRaisesRegex(RuntimeError, 'DEPLOYMENT_GENERATION_RESTART_REVIEW_INVALID'):
                deployment_generation_cohort(root, config, 'readiness', [cell], records, True)

    def test_review_cannot_omit_a_historical_attempt(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            config, cell, generation, _current = self.fixture(root)
            self.append_attempt(root, cell,
                {'function_name': 'fixture-old-g-m10240', 'version': '1', 'package_sha256': '2' * 64},
                eligible=False, error=True)
            self.approve_prefix(root, config, cell, generation)
            review_path = root / 'evidence/reviews/deployment-generation-restarts/readiness.json'
            review = json.loads(review_path.read_text())
            review['reviewed_historical_attempts'] = []
            review_path.write_text(json.dumps(review))
            with self.assertRaisesRegex(RuntimeError, 'DEPLOYMENT_GENERATION_RESTART_REVIEWED_ATTEMPTS_MISMATCH'):
                deployment_generation_cohort(root, config, 'readiness', [cell],
                                              read_records(ledger_path(root, 'readiness')), True)

    def test_historical_attempts_still_exhaust_the_cell_cap(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            config, cell, generation, _current = self.fixture(root, cap=2)
            old = {'function_name': 'fixture-old-g-m10240', 'version': '1',
                   'package_sha256': '3' * 64}
            self.append_attempt(root, cell, old, attempt_id='old-a', eligible=False, error=True)
            self.append_attempt(root, cell, old, attempt_id='old-b', eligible=False, error=True)
            self.approve_prefix(root, config, cell, generation)
            records = read_records(ledger_path(root, 'readiness'))
            cohort = deployment_generation_cohort(root, config, 'readiness', [cell], records, True)
            state = CellState(config['blocks']['readiness'], records, cohort['current_attempt_ids'])
            self.assertEqual(len(state.dispatches), 2)
            self.assertEqual(state.retained, 0)
            self.assertFalse(state.can_dispatch())

    def test_export_keeps_old_row_visible_but_not_benchmark_eligible(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            config, cell, generation, _current = self.fixture(root)
            self.append_attempt(root, cell,
                {'function_name': 'fixture-old-g-m10240', 'version': '1', 'package_sha256': 'f' * 64},
                eligible=True, error=False)
            self.approve_prefix(root, config, cell, generation)
            output = root / 'evidence/derived/readiness.jsonl'
            with patch('controller.derivation_provenance', return_value={'inputs': []}):
                export_block(root, 'readiness', output)
            row = json.loads(output.read_text().splitlines()[0])
            self.assertEqual(row['attempt_id'], 'legacy-1')
            self.assertEqual(row['deployment_generation_status'], 'HISTORICAL_REVIEWED')
            self.assertTrue(row['historical_benchmark_eligible'])
            self.assertFalse(row['benchmark_eligible'])
            self.assertTrue(row['restart_review_sha256'])

    def test_pending_old_attempt_blocks_even_with_reviewed_prefix(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            config, cell, generation, _current = self.fixture(root)
            dispatch = {'record_type': 'DISPATCH', 'block': 'readiness', 'cell_id': cell['cell_id'],
                        'attempt_id': 'pending-old', 'deployment_identity': {'function_name': 'old',
                        'version': '1', 'package_sha256': 'b' * 64}}
            append_jsonl(ledger_path(root, 'readiness'), dispatch)
            # The review contains no outcome; pending reconciliation remains mandatory.
            raw = ledger_path(root, 'readiness').read_bytes()
            receipt = {'schema_version': 1, 'status': 'ENGINEERING_REVIEWED_RESTART_APPROVED',
                'decision': 'CONTINUE_WITH_CURRENT_DEPLOYMENT_GENERATION', 'block': 'readiness',
                'baseline_ledger_prefix_bytes': len(raw),
                'baseline_ledger_prefix_sha256': hashlib.sha256(raw).hexdigest(),
                'current_generation': {'source_freeze_sha256': generation.source_freeze_sha256,
                    'build_manifest_sha256': generation.build_manifest_sha256,
                    'worker_package_sha256': generation.worker_package_sha256,
                    'telemetry_layer_sha256': None, 'function_prefix': generation.function_prefix},
                'reviewed_historical_attempts': [], 'reviewed_by': 'engineering-review-test',
                'reviewed_utc': '2026-10-25T00:00:00Z', 'rationale': 'Test only.'}
            atomic_create_json(root / 'evidence/reviews/deployment-generation-restarts/readiness.json', receipt)
            with patch('controller.verify_sources'):
                with self.assertRaisesRegex(RuntimeError, 'UNRESOLVED_INVOCATION_REQUIRES_RECONCILIATION'):
                    run_block(root, config, 'readiness')


if __name__ == '__main__':
    unittest.main()
