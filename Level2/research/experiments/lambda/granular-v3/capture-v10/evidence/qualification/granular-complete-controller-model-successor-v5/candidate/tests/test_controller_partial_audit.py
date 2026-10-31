"""Focused no-cloud tests for a typed, archive-only partial-audit continuation."""
import copy
import hashlib
import importlib.util
import json
import shutil
import sys
import tempfile
import uuid
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

HERE = Path(__file__).resolve()


def find_capture_root(start):
    start = Path(start).resolve()
    candidates = [start] if start.is_dir() else []
    candidates.extend(start.parents)
    for candidate in candidates:
        if ((candidate / 'Cargo.toml').is_file()
                and (candidate / 'python' / 'controller.py').is_file()
                and (candidate / 'evidence' / 'raw' / 'readiness.jsonl').is_file()):
            return candidate
    raise RuntimeError('CAPTURE_ROOT_NOT_FOUND')


PROJECT = find_capture_root(HERE)
STAGE_CANDIDATE = PROJECT / 'evidence/qualification/partial-audit-continuation-v1/stage'
STAGED_CONTROLLER = STAGE_CANDIDATE / 'python/controller.py'
if HERE.parent.resolve() == (PROJECT / 'tests').resolve():
    SELECTED_CONTROLLER = PROJECT / 'python/controller.py'
else:
    SELECTED_CONTROLLER = STAGED_CONTROLLER
if not SELECTED_CONTROLLER.is_file():
    raise RuntimeError('SELECTED_CONTROLLER_NOT_FOUND')
sys.path[:0] = [str(SELECTED_CONTROLLER.parent), str(PROJECT / 'python')]
module_identity = hashlib.sha256(
    str(SELECTED_CONTROLLER.resolve()).encode() + b'\0' + SELECTED_CONTROLLER.read_bytes()).hexdigest()[:20]
CONTROLLER_MODULE_NAME = 'partial_audit_controller_' + module_identity
existing = sys.modules.get(CONTROLLER_MODULE_NAME)
if existing is not None and Path(existing.__file__).resolve() != SELECTED_CONTROLLER.resolve():
    raise RuntimeError('CANDIDATE_CONTROLLER_MODULE_CACHE_COLLISION')
if existing is None:
    spec = importlib.util.spec_from_file_location(CONTROLLER_MODULE_NAME, SELECTED_CONTROLLER)
    controller = importlib.util.module_from_spec(spec)
    sys.modules[CONTROLLER_MODULE_NAME] = controller
    spec.loader.exec_module(controller)
else:
    controller = existing


PARTIAL_ATTEMPT = '5d194823-9474-4143-89a7-26ce06b2f57a'


def load_actual_partial():
    records = controller.read_records(controller.ledger_path(PROJECT, 'readiness'))
    dispatch = next(row for row in records if row.get('record_type') == 'DISPATCH'
                    and row.get('attempt_id') == PARTIAL_ATTEMPT)
    outcome = next(row for row in records if row.get('record_type') == 'OUTCOME'
                   and row.get('attempt_id') == PARTIAL_ATTEMPT)
    return dispatch, outcome


def load_staged_campaign_module():
    path = SELECTED_CONTROLLER.parent / 'campaign.py'
    name = 'partial_audit_campaign_' + hashlib.sha256(
        str(path.resolve()).encode() + b'\0' + path.read_bytes()).hexdigest()[:16]
    existing = sys.modules.get(name)
    if existing is not None:
        return existing
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def copy_actual_partial(destination):
    dispatch, outcome = load_actual_partial()
    request_rel = dispatch['request_path']
    index_rel = outcome['artifact_index_path']
    base_rel = str(Path(index_rel).parent)
    for name in ('request.json', 'artifact-index.json', 'trace-audit.json', 'trace-auditor-receipt.json'):
        source = PROJECT / base_rel / name if name != 'request.json' else PROJECT / request_rel
        target = destination / base_rel / name if name != 'request.json' else destination / request_rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
    return dispatch, outcome


def synthetic_not_run_proof(request, base):
    session_id = str(uuid.uuid4())
    manifest_sha = 'a' * 64
    key = request['artifact_prefix'].rstrip('/') + '/trace/chunk-00000000.gtrace'
    proof = {'trace_complete': False, 'identity_coverage_complete': False,
        'byte_verification_complete': False, 'trace_integrity_status': 'NOT_RUN',
        'trace_audit': None, 'object_count': 0, 'expected_object_count': 1,
        'full_get_bytes': 0, 'object_sha256s': [], 'session_id': session_id,
        'job_number': 7, 'manifest_sha256': manifest_sha, 'audit_request_id': str(uuid.uuid4())}
    remote_entry = {'storage': 'REMOTE_ONLY', 'local_path': None, 'local_sha256': None,
        'local_bytes': None, 'source': {'bucket': request['artifact_bucket'], 'key': key},
        'remote_verification': {'bucket': request['artifact_bucket'], 'key': key,
            'verification': 'DOWNLOADED_FULL_OBJECT_SHA256', 'sha256': 'b' * 64,
            'bytes': 5},
        'auditor_session': {'session_id': session_id, 'job_number': 7,
            'manifest_sha256': manifest_sha, 'audit_request_id': proof['audit_request_id']}}
    proof['objects'] = [{'bucket': request['artifact_bucket'], 'key': key,
        'sha256': 'b' * 64, 'bytes': 5, 'verification': 'DOWNLOADED_FULL_OBJECT_SHA256'}]
    return proof, remote_entry


class PartialAuditContinuationTests(unittest.TestCase):
    def test_capture_root_discovery_handles_staged_and_active_like_test_paths(self):
        self.assertEqual(find_capture_root(HERE), PROJECT)
        with tempfile.TemporaryDirectory() as tmp:
            fake_root = Path(tmp) / 'capture-fixture'
            (fake_root / 'python').mkdir(parents=True)
            (fake_root / 'evidence/raw').mkdir(parents=True)
            (fake_root / 'tests').mkdir()
            (fake_root / 'Cargo.toml').write_text('[package]\nname = "fixture"\n')
            (fake_root / 'python/controller.py').write_text('# fixture marker\n')
            (fake_root / 'evidence/raw/readiness.jsonl').write_text('')
            copied_test = fake_root / 'tests/test_controller_partial_audit.py'
            shutil.copyfile(HERE, copied_test)
            self.assertEqual(find_capture_root(copied_test), fake_root.resolve())

    def test_candidate_controller_import_isolated_from_global_module_cache(self):
        self.assertEqual(Path(controller.__file__).resolve(), SELECTED_CONTROLLER.resolve())
        self.assertEqual(controller.__name__, CONTROLLER_MODULE_NAME)
        self.assertIsNot(sys.modules.get('controller'), controller)

    def test_copied_active_like_test_path_loads_active_controller_bytes(self):
        with tempfile.TemporaryDirectory() as tmp:
            active_root = Path(tmp) / 'capture-clone'
            shutil.copytree(PROJECT / 'python', active_root / 'python')
            (active_root / 'evidence/raw').mkdir(parents=True)
            (active_root / 'evidence/raw/readiness.jsonl').write_text('')
            (active_root / 'Cargo.toml').write_text('[package]\nname = "fixture"\n')
            active_tests = active_root / 'tests'
            active_tests.mkdir()
            copied = active_tests / 'test_controller_partial_audit.py'
            shutil.copyfile(HERE, copied)
            name = 'partial_audit_active_like_copy_test'
            spec = importlib.util.spec_from_file_location(name, copied)
            module = importlib.util.module_from_spec(spec)
            sys.modules[name] = module
            spec.loader.exec_module(module)
            self.assertEqual(module.PROJECT, active_root.resolve())
            self.assertEqual(module.SELECTED_CONTROLLER, (active_root / 'python/controller.py').resolve())
            self.assertEqual(Path(module.controller.__file__).resolve(),
                             (active_root / 'python/controller.py').resolve())
            self.assertNotEqual(module.controller.__file__, controller.__file__)
            sys.modules.pop(name, None)
            sys.modules.pop(module.CONTROLLER_MODULE_NAME, None)

    def test_campaign_identity_population_excludes_only_verified_archive_partial(self):
        dispatch, partial = load_actual_partial()
        valid_identity_row = copy.deepcopy(partial)
        valid_identity_row['attempt_id'] = 'successful-but-ineligible-for-benchmark'
        valid_identity_row['observation']['trace_identity_coverage'] = {
            'contract': 'fixture-contract', 'complete': True}
        valid_identity_row['qualification']['qualification_errors'] = []
        valid_identity_row['qualification']['benchmark_eligible'] = False
        valid_dispatch = {'record_type': 'DISPATCH', 'attempt_id': valid_identity_row['attempt_id']}
        records = [partial, valid_identity_row]
        block_records = {'readiness': [dispatch, valid_dispatch]}
        cohorts = {'readiness': {'current_attempt_ids': {
            partial['attempt_id'], valid_identity_row['attempt_id']}}}
        campaign = load_staged_campaign_module()
        identity_rows, archive_only = campaign.identity_coverage_rows(
            PROJECT, records, block_records, cohorts,
            archive_only_predicate=controller.is_partial_audit_incomplete_outcome)
        self.assertEqual([row['attempt_id'] for row in identity_rows],
                         ['successful-but-ineligible-for-benchmark'])
        self.assertEqual(archive_only, [partial['attempt_id']])
        missing_dispatch_predicate = Mock(return_value=True)
        identity_rows, archive_only = campaign.identity_coverage_rows(
            PROJECT, [partial], {'readiness': []}, cohorts,
            archive_only_predicate=missing_dispatch_predicate)
        self.assertEqual(identity_rows, [partial])
        self.assertEqual(archive_only, [])
        missing_dispatch_predicate.assert_not_called()

        parser_error = copy.deepcopy(partial)
        parser_error['observation']['trace_identity_coverage']['errors'] = ['TRACE_EVENT_IDENTITY_MISMATCH']
        identity_rows, archive_only = campaign.identity_coverage_rows(
            PROJECT, [parser_error], {'readiness': [dispatch]}, cohorts,
            archive_only_predicate=controller.is_partial_audit_incomplete_outcome)
        self.assertEqual([row['attempt_id'] for row in identity_rows], [partial['attempt_id']])
        self.assertEqual(archive_only, [])

    def run_block_fixture(self, root, *, corrupt_trace_audit=False):
        block = 'readiness'
        cell = {'cell_id': 'Q3-sf10-m10240-n2', 'query': 'Q3', 'scale_factor': 10,
                'memory_mb': 10240, 'target_partitions': 2}
        config = {'campaign_id': 'fixture', 'attempt_ceiling': 10,
            'blocks': {block: {'cells': 1, 'cap': 2, 'conditioning': 0, 'retained': 1}},
            'aws': {'account': '123456789012', 'region': 'us-west-1', 'function_prefix': 'fixture'},
            'matrix': {'memory_mb': [10240]}, 'platform_capture': {'mode': 'cloudwatch_only'}}
        controller.atomic_create_json(root / 'config/campaign.json', config)
        controller.atomic_create_json(root / 'evidence/orders/readiness.json', [cell])
        package_path = root / 'evidence/build/worker.zip'
        package_path.parent.mkdir(parents=True, exist_ok=True)
        package_path.write_bytes(b'fixture-package')
        guards = {'allowance_bytes': {}, 'default_bytes': 1024, 'semantics': 'fixture'}
        controller.atomic_create_json(root / 'evidence/orders/readiness-storage-guard.json', guards)
        attempt = str(uuid.uuid4())
        base = root / 'evidence/attempts/readiness' / cell['cell_id'] / attempt
        base.mkdir(parents=True)
        request = {'attempt_id': attempt, 'block': block, 'cell_id': cell['cell_id'],
            'artifact_prefix': f'fixture/{attempt}', 'artifact_bucket': 'fixture-bucket'}
        controller.atomic_create_json(base / 'request.json', request)
        trace_audit = {'schema_version': 1, 'complete': False, 'errors': ['TRACE_AUDIT_NOT_RUN'],
            'trace_integrity_status': 'NOT_RUN', 'full_get_proof_complete': False,
            'identity_coverage': {'complete': False, 'errors': ['TRACE_AUDIT_NOT_RUN']}}
        controller.atomic_create_json(base / 'trace-audit.json', trace_audit)
        session_id = str(uuid.uuid4()); manifest_sha = 'a' * 64; key = request['artifact_prefix'] + '/trace/chunk-00000000.gtrace'
        audit_request_id = str(uuid.uuid4())
        receipt = {'byte_verification_complete': False, 'trace_integrity_status': 'NOT_RUN',
            'trace_audit': None, 'session_id': session_id, 'job_number': 7,
            'manifest_sha256': manifest_sha, 'audit_request_id': audit_request_id,
            'objects': [{'bucket': 'fixture-bucket', 'key': key, 'sha256': 'b' * 64,
                'bytes': 5, 'verification': 'DOWNLOADED_FULL_OBJECT_SHA256'}]}
        controller.atomic_create_json(base / 'trace-auditor-receipt.json', receipt)
        index = {'artifacts': [], 'trace_auditor_receipt': {
            'path': str((base / 'trace-auditor-receipt.json').relative_to(root)),
            'sha256': controller.digest(base / 'trace-auditor-receipt.json')},
            'remote_only_trace_objects': [{'storage': 'REMOTE_ONLY', 'local_path': None,
                'local_sha256': None, 'local_bytes': None,
                'source': {'bucket': 'fixture-bucket', 'key': key},
                'remote_verification': {'bucket': 'fixture-bucket', 'key': key,
                    'verification': 'DOWNLOADED_FULL_OBJECT_SHA256', 'sha256': 'b' * 64, 'bytes': 5},
                'auditor_session': {'session_id': session_id, 'job_number': 7,
                    'manifest_sha256': manifest_sha, 'audit_request_id': audit_request_id}}]}
        controller.atomic_create_json(base / 'artifact-index.json', index)
        if corrupt_trace_audit:
            trace_audit['identity_coverage']['errors'] = ['TRACE_EVENT_IDENTITY_MISMATCH']
            (base / 'trace-audit.json').write_text(json.dumps(trace_audit))
        dispatch = {'record_type': 'DISPATCH', 'block': block, 'cell_id': cell['cell_id'],
            'attempt_id': attempt, 'request_path': str((base / 'request.json').relative_to(root)),
            'request_sha256': controller.digest(base / 'request.json'),
            'deployment_identity': {'function_name': 'fixture-m10240', 'version': '1',
                                    'package_sha256': 'c' * 64}}
        outcome = {'record_type': 'OUTCOME', 'block': block, 'cell_id': cell['cell_id'],
            'attempt_id': attempt, 'artifact_index_path': str((base / 'artifact-index.json').relative_to(root)),
            'cohort': 'excluded', 'observation': {'query_success': True, 'correctness_success': True,
                'trace_complete': False, 'archive_complete': False,
                'trace_identity_coverage': {'complete': False, 'errors': ['TRACE_AUDIT_NOT_RUN']},
                'trace_index': {'enabled': True, 'complete': True, 'chunks': [
                    {'filename': 'chunk-00000000.gtrace', 'sha256': 'b' * 64, 'bytes': 5},
                    {'filename': 'chunk-00000001.gtrace', 'sha256': 'c' * 64, 'bytes': 7}],
                    'failure_reasons': [],
                    'attempted_events': 1, 'written_events': 1, 'rejected_events': 0}},
            'qualification': {'query_correct': True, 'trace_complete': False, 'archive_complete': False,
                'identity_complete': True, 'platform_join_complete': True, 'cleanup_success': True,
                'collector_s3_capture_complete': True, 'benchmark_eligible': False,
                'qualification_errors': ['TRACE_IDENTITY_COVERAGE_INVALID']}}
        for row in (dispatch, outcome):
            controller.append_jsonl(controller.ledger_path(root, block), row)
        return config, cell, guards, attempt, dispatch, outcome

    def append_partial_attempt(self, root, block, cell, state, template_dispatch, template_outcome):
        attempt = str(uuid.uuid4())
        old_base = (Path(root) / template_outcome['artifact_index_path']).parent
        base = old_base.parent / attempt
        base.mkdir(parents=True)
        request = json.loads((old_base / 'request.json').read_text())
        request.update(attempt_id=attempt, artifact_prefix=f'fixture/{attempt}')
        controller.atomic_create_json(base / 'request.json', request)
        trace_audit = json.loads((old_base / 'trace-audit.json').read_text())
        controller.atomic_create_json(base / 'trace-audit.json', trace_audit)
        session_id = str(uuid.uuid4()); manifest_sha = 'e' * 64; audit_request_id = str(uuid.uuid4())
        receipt = {'byte_verification_complete': False, 'trace_integrity_status': 'NOT_RUN',
            'trace_audit': None, 'session_id': session_id, 'job_number': 2,
            'manifest_sha256': manifest_sha, 'audit_request_id': audit_request_id,
            'objects': [{'bucket': 'fixture-bucket',
                'key': request['artifact_prefix'] + '/trace/chunk-00000000.gtrace',
                'sha256': 'b' * 64, 'bytes': 5,
                'verification': 'DOWNLOADED_FULL_OBJECT_SHA256'}]}
        controller.atomic_create_json(base / 'trace-auditor-receipt.json', receipt)
        index = json.loads((old_base / 'artifact-index.json').read_text())
        index['trace_auditor_receipt'] = {
            'path': str((base / 'trace-auditor-receipt.json').relative_to(root)),
            'sha256': controller.digest(base / 'trace-auditor-receipt.json')}
        index['remote_only_trace_objects'][0]['source']['key'] = request['artifact_prefix'] + '/trace/chunk-00000000.gtrace'
        index['remote_only_trace_objects'][0]['remote_verification']['key'] = request['artifact_prefix'] + '/trace/chunk-00000000.gtrace'
        index['remote_only_trace_objects'][0]['auditor_session'] = {'session_id': session_id,
            'job_number': 2, 'manifest_sha256': manifest_sha, 'audit_request_id': audit_request_id}
        controller.atomic_create_json(base / 'artifact-index.json', index)
        dispatch = {'record_type': 'DISPATCH', 'block': block, 'cell_id': cell['cell_id'],
            'attempt_id': attempt, 'request_path': str((base / 'request.json').relative_to(root)),
            'request_sha256': controller.digest(base / 'request.json'),
            'deployment_identity': template_dispatch['deployment_identity']}
        outcome = copy.deepcopy(template_outcome)
        outcome.update(attempt_id=attempt,
            artifact_index_path=str((base / 'artifact-index.json').relative_to(root)))
        controller.append_jsonl(controller.ledger_path(root, block), dispatch); state.consume(dispatch)
        state.eligible_attempt_ids.add(attempt)
        controller.append_jsonl(controller.ledger_path(root, block), outcome); state.consume(outcome)
        return outcome

    def test_real_q3_partial_fixture_is_archive_only_and_hash_bound(self):
        dispatch, outcome = load_actual_partial()
        self.assertTrue(controller.is_partial_audit_incomplete_outcome(PROJECT, outcome, dispatch))
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            copied_dispatch, copied_outcome = copy_actual_partial(root)
            self.assertTrue(controller.is_partial_audit_incomplete_outcome(root, copied_outcome, copied_dispatch))
            base = root / Path(copied_outcome['artifact_index_path']).parent
            audit_path = base / 'trace-audit.json'
            audit = json.loads(audit_path.read_text())
            audit['identity_coverage']['errors'] = ['TRACE_EVENT_IDENTITY_MISMATCH']
            audit_path.write_text(json.dumps(audit))
            self.assertFalse(controller.is_partial_audit_incomplete_outcome(root, copied_outcome, copied_dispatch))

    def test_only_not_run_partial_audit_is_softened_and_real_parser_error_is_fatal(self):
        not_run = {'complete': False, 'errors': ['TRACE_AUDIT_NOT_RUN'],
            'trace_integrity_status': 'NOT_RUN', 'full_get_proof_complete': False,
            'identity_coverage': {'complete': False, 'errors': ['TRACE_AUDIT_NOT_RUN']}}
        proof = {'trace_integrity_status': 'NOT_RUN', 'byte_verification_complete': False,
                 'trace_audit': None}
        self.assertTrue(controller.trace_audit_is_not_run(not_run, proof))
        parser_error = copy.deepcopy(not_run)
        parser_error.update(trace_integrity_status='INVALID')
        parser_error['errors'] = ['TRACE_EVENT_IDENTITY_MISMATCH']
        parser_error['identity_coverage']['errors'] = ['TRACE_EVENT_IDENTITY_MISMATCH']
        self.assertFalse(controller.trace_audit_is_not_run(parser_error, proof))
        self.assertFalse(controller.trace_audit_is_not_run({**not_run, 'complete': True}, proof))

    def test_settlement_records_typed_ineligible_archive_failure_for_not_run_audit(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            attempt = str(uuid.uuid4())
            request = json.loads((PROJECT / 'evidence/attempts/readiness/Q3-sf10-m10240-n2'
                                  / PARTIAL_ATTEMPT / 'request.json').read_text())
            request.update(attempt_id=attempt, block='readiness', cell_id='Q3-sf10-m10240-n2',
                artifact_prefix=f'fixture/{attempt}', artifact_bucket='fixture-bucket',
                trace_enabled=True, preinvoke_snapshot={'path': 'fixture-snapshot.json'})
            base = root / 'evidence/attempts/readiness/Q3-sf10-m10240-n2' / attempt
            base.mkdir(parents=True)
            (base / 'request.json').write_text(json.dumps(request))
            chunk = {'ordinal': 0, 'filename': 'chunk-00000000.gtrace',
                     'sha256': 'b' * 64, 'bytes': 5}
            observation = {'schema_version': 3, 'ids': {key: request[key]
                for key in ('campaign_id', 'block', 'cell_id', 'attempt_id')},
                'spec': request['spec'], 'expected_identities': request['expected_identities'],
                'identities': request['expected_identities'], 'query_success': True,
                'correctness_success': True, 'final_workspace_cleanup': True,
                'trace_complete': True, 'archive_complete': True, 'artifacts': [],
                'trace_index': {'enabled': True, 'complete': True, 'chunks': [chunk,
                    {'ordinal': 1, 'filename': 'chunk-00000001.gtrace',
                     'sha256': 'd' * 64, 'bytes': 8}],
                    'sink_acknowledgements': [], 'failure_reasons': [],
                    'attempted_events': 1, 'written_events': 1, 'rejected_events': 0},
                'feature_snapshots': {'postplan': {'plan_sha256': 'd' * 64, 'physical_plan': 'fixture'}},
                'stages_ns': {}, 'outer_stage_names': []}
            dispatch = {'attempt_id': attempt, 'request_sha256': controller.digest(base / 'request.json'),
                'request_path': str((base / 'request.json').relative_to(root)),
                'block': 'readiness', 'cell_id': request['cell_id'],
                'dispatch_started_utc_ns': 1, 'prediction_receipt_sha256': None}
            cell = {'cell_id': request['cell_id']}
            state = SimpleNamespace(cohort=lambda _obs, eligible: 'readiness' if eligible else 'excluded',
                                    consume=lambda _row: None)
            proof, remote_entry = synthetic_not_run_proof(request, base)
            auditor = SimpleNamespace(audit_trace=Mock(return_value=proof))
            config = {'aws': {'bucket': 'fixture-bucket'}}
            with patch(f'{CONTROLLER_MODULE_NAME}._mirror_artifacts_parallel', return_value=[]), \
                 patch(f'{CONTROLLER_MODULE_NAME}.reconcile_platform_report', return_value={'request_id': 'req',
                    'join_complete': True, 'memory_mb': request['spec']['memory_mb']}), \
                 patch('qualification.audit_collector_s3_journal', return_value={'complete': True,
                    'required': True}), \
                 patch(f'{CONTROLLER_MODULE_NAME}.qualify', return_value={'query_correct': True,
                    'trace_complete': True, 'archive_complete': False, 'identity_complete': True,
                    'platform_join_complete': True, 'cleanup_success': True,
                    'collector_s3_capture_complete': True, 'benchmark_eligible': False,
                    'qualification_errors': []}), \
                 patch('archive_auditor_session.remote_only_trace_entries', return_value=[remote_entry]), \
                 patch('application_timing.ingest', return_value=None), \
                 patch('helper_capture.ingest', return_value=None), \
                 patch(f'{CONTROLLER_MODULE_NAME}.load_original_plan_snapshot', return_value={}), \
                 patch('plan_diff.compare_plan_snapshots', return_value={'status': 'MISMATCH'}), \
                 patch(f'{CONTROLLER_MODULE_NAME}.maintain_settled_cache'):
                outcome = controller.settle_response(root, config, 'readiness', cell, state,
                    Mock(), base, request, dispatch, {}, json.dumps({'observation': observation,
                    'final_workspace_cleanup': True}).encode(),
                    100, auditor=auditor)
            self.assertEqual(outcome['qualification']['qualification_errors'],
                             ['TRACE_ARCHIVE_AUDIT_INCOMPLETE'])
            self.assertFalse(outcome['qualification']['benchmark_eligible'])
            self.assertFalse(outcome['qualification']['trace_complete'])
            self.assertFalse(outcome['qualification']['archive_complete'])
            self.assertEqual(outcome['observation']['trace_archive_incomplete']['code'],
                             'TRACE_ARCHIVE_AUDIT_INCOMPLETE')
            self.assertTrue(controller.is_partial_audit_incomplete_outcome(root, outcome, dispatch))

    def test_run_block_continues_from_hash_bound_historical_partial_without_mutating_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            config, cell, guards, attempt, dispatch, outcome = self.run_block_fixture(root)
            path = controller.ledger_path(root, 'readiness')
            original = path.read_bytes()
            self.assertTrue(controller.is_partial_audit_incomplete_outcome(root, outcome, dispatch))
            generation = SimpleNamespace(function_prefix='fixture')

            def next_attempt(_root, _config, block, next_cell, state, *_args, **_kwargs):
                next_id = str(uuid.uuid4())
                new_dispatch = {'record_type': 'DISPATCH', 'block': block, 'cell_id': next_cell['cell_id'],
                    'attempt_id': next_id, 'deployment_identity': dispatch['deployment_identity']}
                new_outcome = {'record_type': 'OUTCOME', 'block': block, 'cell_id': next_cell['cell_id'],
                    'attempt_id': next_id, 'cohort': 'readiness', 'observation': {'query_success': True},
                    'qualification': {'benchmark_eligible': True}}
                controller.append_jsonl(path, new_dispatch); state.consume(new_dispatch)
                state.eligible_attempt_ids.add(next_id)
                controller.append_jsonl(path, new_outcome); state.consume(new_outcome)
                return new_outcome

            with patch(f'{CONTROLLER_MODULE_NAME}.verify_sources'), \
                 patch(f'{CONTROLLER_MODULE_NAME}.resolve_controller_generation', return_value=(generation, None)), \
                 patch('deployment_generation.load_generation_index', return_value={'functions': [
                    {'memory_mb': 10240, 'function_name': 'fixture-m10240', 'version': '1',
                     'package_sha256': 'c' * 64, 'telemetry_layer_arn': None,
                     'telemetry_layer_sha256': None}]}), \
                 patch(f'{CONTROLLER_MODULE_NAME}.deployment_generation_cohort', return_value={
                    'current_attempt_ids': {attempt}, 'identity': {'fixture': True}}), \
                 patch(f'{CONTROLLER_MODULE_NAME}.session_clients', return_value=(None, Mock(), None, None)), \
                 patch('remote_archive.enabled', return_value=False), \
                 patch(f'{CONTROLLER_MODULE_NAME}.validate_function'), \
                 patch(f'{CONTROLLER_MODULE_NAME}.function_config', return_value={}), \
                 patch(f'{CONTROLLER_MODULE_NAME}.storage_guard_catalog', return_value=guards), \
                 patch(f'{CONTROLLER_MODULE_NAME}.shared_dispatch_count', return_value=1), \
                 patch(f'{CONTROLLER_MODULE_NAME}.create_archive_auditor_client', return_value=None), \
                 patch(f'{CONTROLLER_MODULE_NAME}.stop_requested', return_value=None), \
                 patch(f'{CONTROLLER_MODULE_NAME}.assert_dispatch_budget', return_value={'total_dispatches': 1}), \
                 patch(f'{CONTROLLER_MODULE_NAME}.execute_attempt', side_effect=next_attempt) as execute:
                result = controller.run_block(root, config, 'readiness', limit=1)
            self.assertEqual(execute.call_count, 1)
            self.assertEqual(result['new_attempts'], 1)
            self.assertTrue(path.read_bytes().startswith(original))
            self.assertEqual(len(controller.read_records(path)), 4)

    def test_actual_trace_identity_mismatch_remains_a_fatal_pre_dispatch_stop(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            config, _cell, _guards, _attempt, _dispatch, _outcome = self.run_block_fixture(
                root, corrupt_trace_audit=True)
            with patch(f'{CONTROLLER_MODULE_NAME}.verify_sources'), \
                 patch(f'{CONTROLLER_MODULE_NAME}.resolve_controller_generation', return_value=(SimpleNamespace(function_prefix='fixture'), None)), \
                 patch('deployment_generation.load_generation_index', return_value={'functions': [
                    {'memory_mb': 10240, 'function_name': 'fixture-m10240', 'version': '1',
                     'package_sha256': 'c' * 64, 'telemetry_layer_arn': None,
                     'telemetry_layer_sha256': None}]}), \
                 patch(f'{CONTROLLER_MODULE_NAME}.deployment_generation_cohort', return_value={
                    'current_attempt_ids': None, 'identity': {'fixture': True}}), \
                 patch(f'{CONTROLLER_MODULE_NAME}.session_clients') as sessions, \
                 patch(f'{CONTROLLER_MODULE_NAME}.execute_attempt') as execute:
                with self.assertRaisesRegex(RuntimeError, 'BLOCK_CONTAINS_IDENTITY_OR_CORRECTNESS_FAILURE'):
                    controller.run_block(root, config, 'readiness', limit=1)
            sessions.assert_not_called()
            execute.assert_not_called()

    def test_auditor_close_failure_does_not_hide_settled_partial_outcome(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            config, cell, guards, attempt, dispatch, outcome = self.run_block_fixture(root)
            ledger = controller.ledger_path(root, 'readiness')
            before = ledger.read_bytes()
            generation = SimpleNamespace(function_prefix='fixture')
            auditor = Mock()
            auditor.close.side_effect = RuntimeError('session ended with partial audit')
            def settle_partial(_root, _config, block, next_cell, state, *_args, **_kwargs):
                return self.append_partial_attempt(root, block, next_cell, state, dispatch, outcome)
            with patch(f'{CONTROLLER_MODULE_NAME}.verify_sources'), \
                 patch(f'{CONTROLLER_MODULE_NAME}.resolve_controller_generation', return_value=(generation, None)), \
                 patch('deployment_generation.load_generation_index', return_value={'functions': [
                    {'memory_mb': 10240, 'function_name': 'fixture-m10240', 'version': '1',
                     'package_sha256': 'c' * 64, 'telemetry_layer_arn': None,
                     'telemetry_layer_sha256': None}]}), \
                 patch(f'{CONTROLLER_MODULE_NAME}.deployment_generation_cohort', return_value={
                    'current_attempt_ids': {attempt}, 'identity': {'fixture': True}}), \
                 patch(f'{CONTROLLER_MODULE_NAME}.session_clients', return_value=(None, Mock(), None, None)), \
                 patch('remote_archive.enabled', return_value=False), \
                 patch(f'{CONTROLLER_MODULE_NAME}.validate_function'), \
                 patch(f'{CONTROLLER_MODULE_NAME}.function_config', return_value={}), \
                 patch(f'{CONTROLLER_MODULE_NAME}.storage_guard_catalog', return_value=guards), \
                 patch(f'{CONTROLLER_MODULE_NAME}.shared_dispatch_count', return_value=1), \
                 patch(f'{CONTROLLER_MODULE_NAME}.create_archive_auditor_client', return_value=auditor), \
                 patch(f'{CONTROLLER_MODULE_NAME}.stop_requested', return_value=None), \
                 patch(f'{CONTROLLER_MODULE_NAME}.assert_dispatch_budget', return_value={'total_dispatches': 1}), \
                 patch(f'{CONTROLLER_MODULE_NAME}.execute_attempt', side_effect=settle_partial):
                result = controller.run_block(root, config, 'readiness', limit=1)
            self.assertEqual(result['state'], 'PAUSED_PARTIAL_ARCHIVE_AUDITOR_CLOSE')
            self.assertEqual(result['archive_audit_closure']['state'],
                'CLOSE_FAILED_AFTER_DURABLE_INCOMPLETE_AUDIT_OUTCOME')
            self.assertEqual(result['archive_audit_closure']['error_type'], 'RuntimeError')
            rows = controller.read_records(ledger)
            self.assertEqual(len(rows), 4)
            self.assertTrue(ledger.read_bytes().startswith(before))
            self.assertEqual(rows[-1]['qualification']['qualification_errors'],
                             ['TRACE_IDENTITY_COVERAGE_INVALID'])
            self.assertFalse(rows[-1]['qualification']['benchmark_eligible'])


if __name__ == '__main__':
    unittest.main()
