"""No-cloud regressions for stopping a campaign after durable recorder loss."""
import copy
import base64
import hashlib
import io
import json
from contextlib import ExitStack, redirect_stdout
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'python'))
from actions import append_jsonl, atomic_create_json
from controller import CellState, ledger_path, read_records, run_block, unexpected_recorder_failure
from deployment_generation import resolve_generation


class RecorderFailStopTests(unittest.TestCase):
    def outcome(self, block='readiness', enabled=True, failed=True, query_success=True):
        return {'record_type': 'OUTCOME', 'block': block, 'cell_id': 'Q6-sf5-m10240-n2',
                'attempt_id': 'original', 'cohort': 'excluded',
                'qualification': {'benchmark_eligible': False, 'query_correct': query_success,
                                  'qualification_errors': []},
                'observation': {'query_success': query_success, 'trace_complete': not failed,
                    'trace_index': {'enabled': enabled, 'complete': not failed,
                        'failure_reasons': ['PRODUCER_QUEUE_TIMEOUT'] if failed else [],
                        'attempted_events': 17, 'written_events': 12 if failed else 17,
                        'rejected_events': 5 if failed else 0}}}

    def extension_terminal_outcome(self, category='TELEMETRY_EXTENSION_FAILURE', error_type='Extension.Crash'):
        return {'record_type': 'OUTCOME', 'block': 'readiness', 'cell_id': 'Q6-sf5-m10240-n2',
                'attempt_id': 'extension-crash', 'cohort': 'excluded',
                'qualification': {'benchmark_eligible': False, 'query_correct': False,
                                  'qualification_errors': []},
                'observation': {'controller_terminal_failure': True, 'query_success': False,
                    'failure': {'category': category, 'raw_lambda_payload': {'errorType': error_type}}}}

    def fixture(self, root, block='readiness', cap=3, retained=1):
        config = {'campaign_id': 'fixture', 'blocks': {block: {'cells': 1, 'cap': cap,
                   'conditioning': 0, 'retained': retained}}, 'attempt_ceiling': 10,
                  'aws': {'account': '123456789012', 'region': 'us-west-1', 'function_prefix': 'fixture'},
                  'matrix': {'memory_mb': [10240]},
                  'platform_capture': {'mode': 'cloudwatch_only'}}
        cell = {'cell_id': 'Q6-sf5-m10240-n2', 'query': 'Q6', 'scale_factor': 5,
                'memory_mb': 10240, 'target_partitions': 2}
        atomic_create_json(root / 'config/campaign.json', config)
        atomic_create_json(root / 'evidence/orders' / (block + '.json'), [cell])
        freeze = root / 'evidence/source/freeze.json'; freeze.parent.mkdir(parents=True, exist_ok=True)
        freeze.write_text('{"status":"FROZEN"}\n')
        package = root / 'evidence/build/worker.zip'; package.parent.mkdir(parents=True, exist_ok=True)
        package.write_bytes(b'fixture-worker-package')
        package_sha = hashlib.sha256(package.read_bytes()).hexdigest()
        source_sha = hashlib.sha256(freeze.read_bytes()).hexdigest()
        manifest = root / 'evidence/build/manifest.json'
        manifest.write_text(json.dumps({'source_freeze_sha256': source_sha, 'package_sha256': package_sha,
                                        'telemetry_layer_sha256': None}))
        generation = resolve_generation(root, config, package)
        function_name = generation.function_prefix + '-m10240'
        actual = {'FunctionName': function_name,
                  'CodeSha256': base64.b64encode(bytes.fromhex(package_sha)).decode(), 'Layers': []}
        row = {'memory_mb': 10240, 'function_name': function_name, 'version': '1', 'package_sha256': package_sha,
               'source_freeze_sha256': source_sha, 'build_manifest_sha256': generation.build_manifest_sha256,
               'telemetry_layer_arn': None, 'telemetry_layer_sha256': None, 'configuration': actual}
        index = {'schema_version': 1, 'account': config['aws']['account'], 'functions': [row],
                 'generation': {'source_freeze_sha256': source_sha,
                    'build_manifest_sha256': generation.build_manifest_sha256,
                    'worker_package_sha256': package_sha, 'telemetry_layer_sha256': None,
                    'function_prefix': generation.function_prefix}, 'telemetry_layer': None}
        atomic_create_json(generation.directory / 'index.json', index)
        guards = {'allowance_bytes': {}, 'default_bytes': 64 * 1024 ** 2, 'semantics': 'fixture'}
        atomic_create_json(root / 'evidence/orders' / (block + '-storage-guard.json'), guards)
        return config, cell, guards

    def append_settled(self, root, block, outcome, state=None):
        config = json.loads((Path(root) / 'config/campaign.json').read_text())
        package = Path(root) / 'evidence/build/worker.zip'
        generation = resolve_generation(root, config, package)
        index = json.loads((generation.directory / 'index.json').read_text())
        row = index['functions'][0]
        dispatch = {'record_type': 'DISPATCH', 'block': block, 'cell_id': outcome['cell_id'],
                    'attempt_id': outcome['attempt_id'], 'deployment_identity': {
                        key: row[key] for key in ('function_name', 'version', 'package_sha256')}}
        for row in (dispatch, outcome):
            append_jsonl(ledger_path(root, block), row)
            if state is not None:
                state.consume(row)
        return outcome

    def run_mocked(self, root, config, block, guards, effect, limit=None):
        def fixture_execute(*args, auditor=None, worker_selection=None, **kwargs):
            # These fixtures have no frozen auditor sidecar. Verify that the
            # controller explicitly takes the disabled-backend path instead of
            # silently accepting a real or unexpected auditor client.
            self.assertIsNone(auditor)
            self.assertIsNone(worker_selection)
            self.assertEqual(kwargs, {})
            return effect(*args)

        with ExitStack() as stack:
            stack.enter_context(patch('controller.verify_sources'))
            stack.enter_context(patch('controller.session_clients', return_value=(None, Mock(), None, None)))
            stack.enter_context(patch('controller.validate_function'))
            stack.enter_context(patch('controller.function_config', return_value={}))
            stack.enter_context(patch('controller.storage_guard_catalog', return_value=guards))
            stack.enter_context(patch('controller.shared_dispatch_count', return_value=0))
            stack.enter_context(patch('controller.assert_dispatch_budget', return_value={'total_dispatches': 0}))
            stack.enter_context(patch('controller.stop_requested', return_value=None))
            invoke = stack.enter_context(patch('controller.execute_attempt', side_effect=fixture_execute))
            result = run_block(root, config, block, limit=limit)
            return result, invoke.call_count

    def test_each_explicit_loss_signal_pauses_without_mutating_query_success(self):
        base = self.outcome(failed=False)
        cases = [({'complete': False}, 'RECORDER_REPORTED_INCOMPLETE'),
                 ({'failure_reasons': ['SINK_FAILURE']}, 'RECORDER_REPORTED_FAILURE'),
                 ({'rejected_events': 1}, 'RECORDER_REJECTED_EVENTS'),
                 ({'written_events': 16}, 'RECORDER_EVENT_COUNT_MISMATCH')]
        for change, signal in cases:
            row = copy.deepcopy(base); row['observation']['trace_index'].update(change)
            before = copy.deepcopy(row)
            with self.subTest(signal=signal):
                failure = unexpected_recorder_failure('readiness', row)
                self.assertIn(signal, failure['signals'])
                self.assertTrue(failure['query_success']); self.assertEqual(row, before)

    def test_faults_and_disabled_treatments_remain_exempt(self):
        self.assertIsNone(unexpected_recorder_failure('faults', self.outcome('faults')))
        self.assertIsNone(unexpected_recorder_failure('overhead', self.outcome('overhead', enabled=False)))
        self.assertIsNone(unexpected_recorder_failure('readiness', {'record_type': 'DISPATCH'}))

    def test_missing_trace_or_ordinary_query_resource_failure_is_not_recorder_loss(self):
        for category in ('OOM', 'TIMEOUT', 'STORAGE_EXHAUSTED'):
            for summary in ('absent', 'complete'):
                row = self.outcome(failed=False, query_success=False)
                row['observation'].update(failure={'category': category}, trace_complete=False)
                if summary == 'absent': row['observation'].pop('trace_index')
                with self.subTest(category=category, summary=summary):
                    self.assertIsNone(unexpected_recorder_failure('readiness', row))
        # Waiting and a full queue are not loss when every event is retained.
        row = self.outcome(failed=False)
        row['observation']['trace_index'].update(producer_wait_count=10, queue_high_water_events=64, queue_capacity=64)
        self.assertIsNone(unexpected_recorder_failure('readiness', row))

    def test_extension_crash_without_worker_trace_is_terminal_stop_signal(self):
        failure = unexpected_recorder_failure('readiness', self.extension_terminal_outcome())
        self.assertIsNotNone(failure)
        self.assertEqual(failure['signals'], ['TERMINAL_FAILURE_REQUIRES_REVIEW'])
        self.assertIsNone(failure['attempted_events'])
        for category in ('OOM', 'TIMEOUT'):
            ordinary = self.extension_terminal_outcome(category=category, error_type='Runtime.Error')
            self.assertIsNone(unexpected_recorder_failure('readiness', ordinary), category)

    def test_existing_settled_loss_blocks_before_any_cloud_or_budget_call(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); config, _, _ = self.fixture(root)
            original = self.outcome(); self.append_settled(root, 'readiness', original)
            before = ledger_path(root, 'readiness').read_bytes()
            with patch('controller.verify_sources'), patch('controller.session_clients') as clients, patch('controller.assert_dispatch_budget') as budget:
                result = run_block(root, config, 'readiness')
            self.assertEqual(result['state'], 'PAUSED_RECORDER_FAILURE')
            self.assertEqual(result['source'], 'EXISTING_LEDGER'); self.assertEqual(result['new_attempts'], 0)
            clients.assert_not_called(); budget.assert_not_called()
            self.assertEqual(ledger_path(root, 'readiness').read_bytes(), before)

    def test_new_settled_loss_preserves_original_and_does_not_retry(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); config, _, guards = self.fixture(root)
            original = self.outcome()
            def settle(root, config, block, cell, state, *args):
                return self.append_settled(root, block, original, state)
            result, calls = self.run_mocked(root, config, 'readiness', guards, settle)
            self.assertEqual(calls, 1); self.assertEqual(result['state'], 'PAUSED_RECORDER_FAILURE')
            self.assertEqual(result['new_attempts'], 1); self.assertFalse(result['retry_allowed'])
            rows = read_records(ledger_path(root, 'readiness'))
            self.assertEqual(rows[-1], original); self.assertTrue(rows[-1]['observation']['query_success'])
            state = CellState(config['blocks']['readiness'], rows)
            self.assertEqual(len(state.dispatches), 1); self.assertEqual(state.pending, []); self.assertEqual(state.retained, 0)

    def test_new_extension_crash_without_trace_is_durable_and_not_retried(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); config, _, guards = self.fixture(root)
            original = self.extension_terminal_outcome()
            def settle(root, config, block, cell, state, *args):
                return self.append_settled(root, block, original, state)
            result, calls = self.run_mocked(root, config, 'readiness', guards, settle)
            self.assertEqual(calls, 1)
            self.assertEqual(result['state'], 'PAUSED_RECORDER_FAILURE')
            self.assertEqual(result['new_attempts'], 1)
            self.assertFalse(result['retry_allowed'])
            self.assertEqual(result['recorder_failure']['signals'], ['TERMINAL_FAILURE_REQUIRES_REVIEW'])
            rows = read_records(ledger_path(root, 'readiness'))
            self.assertEqual(len(rows), 2)
            self.assertEqual(rows[-1], original)
            self.assertNotIn('trace_index', rows[-1]['observation'])

    def test_loss_at_attempt_cap_is_paused_not_capture_complete(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); config, _, guards = self.fixture(root, cap=1)
            def settle(root, config, block, cell, state, *args):
                return self.append_settled(root, block, self.outcome(), state)
            result, calls = self.run_mocked(root, config, 'readiness', guards, settle)
            self.assertEqual(calls, 1); self.assertEqual(result['state'], 'PAUSED_RECORDER_FAILURE')

    def test_trace_identity_exception_after_durable_settlement_becomes_typed_pause(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); config, _, guards = self.fixture(root)
            original = self.outcome(); original['qualification']['qualification_errors'] = ['TRACE_IDENTITY_COVERAGE_INVALID']
            def settle(root, config, block, cell, state, *args):
                self.append_settled(root, block, original, state)
                raise ValueError('STOP_CAMPAIGN_IDENTITY_OR_CORRECTNESS_FAILURE')
            result, calls = self.run_mocked(root, config, 'readiness', guards, settle)
            self.assertEqual(calls, 1); self.assertEqual(result['state'], 'PAUSED_RECORDER_FAILURE')
            self.assertEqual(result['settlement_error']['message'], 'STOP_CAMPAIGN_IDENTITY_OR_CORRECTNESS_FAILURE')
            self.assertEqual(result['recorder_failure']['qualification_errors'], ['TRACE_IDENTITY_COVERAGE_INVALID'])

    def test_unrelated_exception_and_unsettled_attempt_are_not_swallowed(self):
        for error, settled in ((RuntimeError('transport interrupted'), False),
                               (ValueError('STOP_CAMPAIGN_IDENTITY_OR_CORRECTNESS_FAILURE'), False),
                               (ValueError('different failure'), True)):
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp); config, _, guards = self.fixture(root)
                def execute(root, config, block, cell, state, *args):
                    if settled: self.append_settled(root, block, self.outcome(), state)
                    raise error
                with self.subTest(error=str(error), settled=settled):
                    with self.assertRaisesRegex(type(error), str(error)):
                        self.run_mocked(root, config, 'readiness', guards, execute)

    def test_fault_off_and_oom_paths_do_not_pause_or_change_caps(self):
        for block, variant in (('faults', 'fault'), ('overhead', 'off'), ('readiness', 'oom')):
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp); config, _, guards = self.fixture(root, block=block)
                row = self.outcome(block, enabled=variant != 'off', failed=variant != 'oom', query_success=variant != 'oom')
                if variant == 'oom': row['observation'].update(failure={'category': 'OOM'}, trace_complete=False)
                def settle(root, config, block, cell, state, *args):
                    return self.append_settled(root, block, row, state)
                result, calls = self.run_mocked(root, config, block, guards, settle, limit=1)
                with self.subTest(variant=variant):
                    self.assertEqual(calls, 1); self.assertNotEqual(result['state'], 'PAUSED_RECORDER_FAILURE')
                    self.assertEqual(len(read_records(ledger_path(root, block))), 2)

    def test_reserve_pause_exposes_integrity_status_not_results(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); config, _, _ = self.fixture(root, block='reserve')
            self.append_settled(root, 'reserve', self.outcome('reserve'))
            with patch('controller.verify_sources'), patch('controller.session_clients') as clients:
                result = run_block(root, config, 'reserve')
            self.assertEqual(result['state'], 'PAUSED_RECORDER_FAILURE'); self.assertTrue(result['integrity_only'])
            self.assertNotIn('recorder_failure', result); self.assertNotIn('new_attempts', result)
            self.assertNotIn('settlement_error', result); clients.assert_not_called()

    def test_pause_never_creates_source_command_gate_or_advances_alias(self):
        import campaign
        for alias in (False, True):
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp); config, _, _ = self.fixture(root)
                result = {'block': 'readiness', 'state': 'PAUSED_RECORDER_FAILURE', 'retry_allowed': False}
                with patch('campaign.configuration', return_value=config), patch('campaign.dispatch', return_value=result) as dispatch, patch('campaign.mark_gate') as gate, redirect_stdout(io.StringIO()):
                    if alias:
                        with self.assertRaisesRegex(RuntimeError, 'REQUIRED_GATE_MISSING:readiness'):
                            campaign.main(['run', '--until', 'readiness', '--root', str(root)])
                    else:
                        campaign.main(['readiness', '--root', str(root)])
                with self.subTest(alias=alias):
                    self.assertEqual(dispatch.call_count, 1); gate.assert_not_called()
                    self.assertFalse(campaign.gate_path(root, 'readiness').exists())


if __name__ == '__main__':
    unittest.main()
