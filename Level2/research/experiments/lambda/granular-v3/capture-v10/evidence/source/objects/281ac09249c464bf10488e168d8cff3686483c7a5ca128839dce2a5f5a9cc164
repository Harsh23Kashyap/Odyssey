import hashlib
import json
import sys
import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch

STAGE = Path(__file__).resolve().parent
ROOT = STAGE.parent
sys.path[:0] = [str(STAGE), str(ROOT / 'python')]
import controller
import deployment_generation
import archive
from actions import json_bytes


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


class GenerationBridgeTests(unittest.TestCase):
    def test_old_deployed_generation_is_selected_without_relabeling(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'snapshots').mkdir()
            (root / 'python').mkdir()
            old_source = root / 'snapshots/controller-old.py'; old_source.write_bytes(b'old controller bytes')
            new_source = root / 'python/controller.py'; new_source.write_bytes(b'new staged controller bytes')
            (root / 'config').mkdir()
            campaign_source = root / 'config/campaign.json'; campaign_source.write_bytes(b'{"campaign":"test"}\n')
            data_source = root / 'config/dataset-manifest.json'; data_source.write_bytes(b'{"dataset":"test"}\n')
            old_campaign = root / 'snapshots/old-campaign.json'; old_campaign.write_bytes(campaign_source.read_bytes())
            old_data = root / 'snapshots/old-data.json'; old_data.write_bytes(data_source.read_bytes())
            old_freeze = root / 'snapshots/old-freeze.json'
            old_build = root / 'snapshots/old-build.json'
            index = root / 'snapshots/old-generation-index.json'; index.write_bytes(b'old generation index')
            hard = {key: f'{i:064x}' for i, key in enumerate((
                'worker_zip_sha256', 'bootstrap_sha256', 'helper_sha256',
                'telemetry_layer_sha256', 'launcher_sha256', 'config_sha256',
                'sql_sha256', 'data_sha256', 'plan_sha256', 'trace_schema_sha256'), 1)}
            hard['config_sha256'] = sha(campaign_source); hard['data_sha256'] = sha(data_source)
            hard['runtime_identity'] = 'python3.14-x86_64'
            old_freeze.write_text(json.dumps({'schema_version': 3, 'artifacts': [
                {'path': 'python/controller.py', 'sha256': sha(old_source),
                 'archived_path': str(old_source.relative_to(root))},
                {'path': 'config/campaign.json', 'sha256': sha(old_campaign),
                 'archived_path': str(old_campaign.relative_to(root))},
                {'path': 'config/dataset-manifest.json', 'sha256': sha(old_data),
                 'archived_path': str(old_data.relative_to(root))}]}, sort_keys=True, separators=(',', ':')))
            previous_source_sha = sha(old_freeze)
            old_build.write_text(json.dumps({'source_freeze_sha256': previous_source_sha,
                'package_sha256': hard['worker_zip_sha256'],
                'bootstrap_sha256': hard['bootstrap_sha256'],
                'extension_sha256': hard['helper_sha256'],
                'launcher_sha256': hard['launcher_sha256'],
                'architecture': 'x86_64',
                'telemetry_layer_sha256': hard['telemetry_layer_sha256']},
                sort_keys=True, separators=(',', ':')))
            previous_build_sha = sha(old_build)
            old_function_prefix = f"capture-g{previous_source_sha[:12]}-{previous_build_sha[:8]}"
            previous = dict(hard, source_freeze_sha256=previous_source_sha,
                            build_manifest_sha256=previous_build_sha)
            current = dict(hard)
            previous_inputs = {'config/campaign.json': sha(old_campaign),
                               'config/dataset-manifest.json': sha(old_data)}
            current_inputs = dict(previous_inputs)
            sidecar = root / 'python/archive_auditor_binding.json'; sidecar.write_bytes(b'policy sidecar')
            current_freeze = root / 'evidence/source/freeze.json'; current_freeze.parent.mkdir(parents=True)
            current_freeze.write_text(json.dumps({'schema_version': 3, 'artifacts': [
                {'path': 'python/controller.py', 'sha256': sha(new_source)},
                {'path': 'python/archive_auditor_binding.json', 'sha256': sha(sidecar)},
                {'path': 'config/campaign.json', 'sha256': sha(campaign_source)},
                {'path': 'config/dataset-manifest.json', 'sha256': sha(data_source)}]},
                sort_keys=True, separators=(',', ':')))
            current_source_sha = sha(current_freeze)
            current_build = root / 'evidence/build/manifest.json'; current_build.parent.mkdir(parents=True)
            current_build.write_text(json.dumps({'source_freeze_sha256': current_source_sha,
                'package_sha256': hard['worker_zip_sha256'],
                'bootstrap_sha256': hard['bootstrap_sha256'],
                'extension_sha256': hard['helper_sha256'],
                'launcher_sha256': hard['launcher_sha256'],
                'architecture': 'x86_64',
                'telemetry_layer_sha256': hard['telemetry_layer_sha256']},
                sort_keys=True, separators=(',', ':')))
            current_build_sha = sha(current_build)
            prior_deployment_generation = {
                'source_freeze_sha256': previous_source_sha,
                'build_manifest_sha256': previous_build_sha,
                'worker_package_sha256': hard['worker_zip_sha256'],
                'telemetry_layer_sha256': hard['telemetry_layer_sha256'],
                'source_freeze_path': str(old_freeze.relative_to(root)),
                'build_manifest_path': str(old_build.relative_to(root)),
                'function_prefix': old_function_prefix,
                'index_sha256': sha(index),
            }
            prev_generation_sha = hashlib.sha256(json_bytes({key: prior_deployment_generation[key] for key in (
                'source_freeze_sha256', 'build_manifest_sha256', 'worker_package_sha256',
                'telemetry_layer_sha256', 'function_prefix', 'index_sha256')})).hexdigest()
            receipt = {
                'kind': 'ARCHIVE_AUDITOR_CONTROLLER_ONLY_COMPATIBILITY',
                'previous_generation_sha256': prev_generation_sha,
                'previous_source_freeze_sha256': previous_source_sha,
                'previous_build_manifest_sha256': previous_build_sha,
                'controller_only_changed_paths': ['python/controller.py',
                                                    'python/archive_auditor_binding.json'],
                **hard,
                'accepted_readiness_attempt_ids': ['attempt-proof-id'],
                'readiness_attempts_rerun': False,
                'feature_generation_changed': False,
                'previous_deployment_generation': prior_deployment_generation,
            }
            receipt_path = root / 'compatibility-receipt.json'
            receipt_path.write_text(json.dumps(receipt))
            compatibility = {
                'receipt_path': str(receipt_path.relative_to(root)),
                'receipt_sha256': sha(receipt_path),
                'previous_worker_identity': previous,
                'current_worker_identity': current,
                'previous_worker_inputs': previous_inputs,
                'current_worker_inputs': current_inputs,
            }
            policy = {'status': 'REVIEWED_ENABLED', 'compatibility': compatibility,
                      'binding': {}, 'limits': {}, 'session_ledger_path': '',
                      'job_ledger_path': '', 'job_registry_path': '',
                      'reserve_integrity_only_enabled': False}
            current_generation = deployment_generation.DeploymentGeneration(
                current_source_sha, current_build_sha, hard['worker_zip_sha256'], hard['telemetry_layer_sha256'],
                f'capture-g{current_source_sha[:12]}-{current_build_sha[:8]}', root / 'current-generation')
            config = {'aws': {'function_prefix': 'capture'}}
            def load_index(generation, _config):
                self.assertEqual(generation.source_freeze_sha256, previous_source_sha)
                self.assertEqual(generation.build_manifest_sha256, previous_build_sha)
                return {'generation': 'verified-by-test-double'}
            with patch.object(controller, 'load_archive_auditor_policy', return_value=policy), \
                 patch.object(deployment_generation, 'resolve_generation', return_value=current_generation), \
                 patch.object(deployment_generation, 'generation_index_path', return_value=index), \
                 patch.object(deployment_generation, 'load_generation_index', side_effect=load_index):
                resolved, bridge = controller.resolve_controller_generation(
                    root, config, root / 'worker.zip', root / 'layer.zip')
            self.assertEqual(resolved.source_freeze_sha256, previous_source_sha)
            self.assertEqual(resolved.build_manifest_sha256, previous_build_sha)
            self.assertEqual(resolved.function_prefix, old_function_prefix)
            self.assertEqual(bridge['status'], 'IDENTICAL_NATIVE_RUNTIME_CONTROLLER_ONLY_BRIDGE')
            self.assertEqual(bridge['controller_source_freeze_sha256'], current_source_sha)
            self.assertEqual(bridge['deployed_source_freeze_sha256'], previous_source_sha)
            self.assertNotEqual(bridge['controller_source_freeze_sha256'],
                                bridge['deployed_source_freeze_sha256'])
            forged_policy = dict(policy)
            forged_compat = dict(policy['compatibility'])
            forged_compat['current_worker_inputs'] = {'config/campaign.json': 'f' * 64}
            forged_policy['compatibility'] = forged_compat
            with patch.object(controller, 'load_archive_auditor_policy', return_value=forged_policy), \
                 patch.object(deployment_generation, 'resolve_generation', return_value=current_generation), \
                 patch.object(deployment_generation, 'generation_index_path', return_value=index), \
                 patch.object(deployment_generation, 'load_generation_index', side_effect=load_index):
                with self.assertRaisesRegex(ValueError, 'WORKER_INPUT_MAP_NOT_DERIVED_FROM_FREEZES'):
                    controller.resolve_controller_generation(root, config, root / 'worker.zip', root / 'layer.zip')
            new_source.write_bytes(b'tampered after freeze')
            with patch.object(controller, 'load_archive_auditor_policy', return_value=policy), \
                 patch.object(deployment_generation, 'resolve_generation', return_value=current_generation), \
                 patch.object(deployment_generation, 'generation_index_path', return_value=index), \
                 patch.object(deployment_generation, 'load_generation_index', side_effect=load_index):
                with self.assertRaisesRegex(ValueError, 'FROZEN_PYTHON_SOURCE_BYTES_MISMATCH'):
                    controller.resolve_controller_generation(root, config, root / 'worker.zip', root / 'layer.zip')

    def test_deploy_bridge_verifies_existing_generation_without_create_or_publish(self):
        from types import SimpleNamespace
        import base64
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            worker = root / 'worker.zip'; worker.write_bytes(b'worker')
            layer_package = root / 'layer.zip'; layer_package.write_bytes(b'layer')
            source_sha = 'a' * 64; worker_sha = sha(worker); layer_sha = sha(layer_package)
            generation = SimpleNamespace(source_freeze_sha256='b' * 64,
                build_manifest_sha256='c' * 64, worker_package_sha256=worker_sha,
                telemetry_layer_sha256=layer_sha, function_prefix='capture-old',
                directory=root / 'old-generation')
            bridge = {'status': 'IDENTICAL_NATIVE_RUNTIME_CONTROLLER_ONLY_BRIDGE',
                      'deployed_source_freeze_sha256': generation.source_freeze_sha256}
            config = {'campaign_id': 'campaign-test', '_config_sha256': 'd' * 64,
                '_data_sha256': 'e' * 64,
                'aws': {'account': '123456789012', 'region': 'us-east-1',
                        'bucket': 'bucket-test', 'role_name': 'role-test',
                        'function_prefix': 'capture'},
                'controls': {'timeout_seconds': 90, 'tmp_mb': 512,
                             'tokio_threads': 2},
                'matrix': {'memory_mb': [512, 1024, 2048, 4096]}}
            layer_arn = 'arn:aws:lambda:us-east-1:123456789012:layer:capture-old-telemetry:7'
            layer_record = {'layer_name': 'capture-old-telemetry', 'version': 7,
                'arn': layer_arn, 'package_sha256': layer_sha,
                'source_freeze_sha256': generation.source_freeze_sha256,
                'build_manifest_sha256': generation.build_manifest_sha256,
                'description': 'old frozen layer'}
            rows = []
            for memory in config['matrix']['memory_mb']:
                expected = controller.function_config(config, memory, worker_sha,
                    layer_arn, layer_sha, generation.function_prefix)
                actual = dict(expected)
                actual.update({'CodeSha256': base64.b64encode(bytes.fromhex(worker_sha)).decode(),
                    'Layers': [{'Arn': layer_arn}], 'State': 'Active',
                    'LastUpdateStatus': 'Successful', 'FunctionArn':
                    f"arn:aws:lambda:us-east-1:123456789012:function:{expected['FunctionName']}:3"})
                rows.append({'function_name': expected['FunctionName'], 'version': '3',
                    'memory_mb': memory, 'telemetry_layer_arn': layer_arn,
                    'telemetry_layer_sha256': layer_sha, 'package_sha256': worker_sha,
                    'source_freeze_sha256': generation.source_freeze_sha256,
                    'build_manifest_sha256': generation.build_manifest_sha256,
                    'configuration': actual})
            index = {'functions': rows, 'telemetry_layer': layer_record,
                'telemetry_extension_status': 'DEPLOYED'}
            class Client:
                class exceptions:
                    class ResourceNotFoundException(Exception): pass
                def get_layer_version(self, **kwargs):
                    self_outer.assertEqual(kwargs, {'LayerName': layer_record['layer_name'], 'VersionNumber': 7})
                    return {'LayerVersionArn': layer_arn, 'Version': 7,
                        'Description': layer_record['description'],
                        'CompatibleArchitectures': ['x86_64'],
                        'CompatibleRuntimes': ['provided.al2023'],
                        'Content': {'CodeSha256': base64.b64encode(bytes.fromhex(layer_sha)).decode()}}
                def get_function_configuration(self, **kwargs):
                    self_outer.assertEqual(kwargs.get('Qualifier'), '3')
                    return next(row['configuration'] for row in rows
                        if row['function_name'] == kwargs['FunctionName'])
                def list_tags(self, **kwargs):
                    resource = kwargs['Resource']
                    self_outer.assertEqual(resource,
                        f"arn:aws:lambda:us-east-1:123456789012:function:{kwargs['Resource'].split(':function:', 1)[1]}")
                    if resource.rsplit(':', 1)[-1] == '3':
                        raise AssertionError('AWS ListTags rejects qualified function ARNs')
                    return {'Tags': {'campaign': config['campaign_id'],
                        'source_freeze': generation.source_freeze_sha256}}
                def create_function(self, **kwargs): raise AssertionError('bridge must not create functions')
                def publish_layer_version(self, **kwargs): raise AssertionError('bridge must not publish layers')
                def list_layer_versions(self, **kwargs): raise AssertionError('bridge must not search/publish layers')
            self_outer = self
            client = Client()
            def artifact_path(_root, key, fallback):
                return worker if key == 'worker_package_path' else layer_package
            def load_index(selected, _config):
                self.assertIs(selected, generation)
                return index
            with patch.object(controller, 'verify_sources', return_value=source_sha), \
                 patch.object(controller, 'build_artifact_path', side_effect=artifact_path), \
                 patch.object(controller, 'platform_capture_mode', return_value='extension'), \
                 patch.object(controller, 'resolve_controller_generation', return_value=(generation, bridge)), \
                 patch('deployment_generation.load_generation_index', side_effect=load_index), \
                 patch('deployment_generation.generation_index_path', return_value=root / 'old-index.json'), \
                 patch.object(controller, 'session_clients', return_value=(None, client, None, {})):
                result = controller.deploy(root, config)
            self.assertEqual(result['functions'], 4)
            self.assertEqual(result['controller_generation_bridge'], bridge)
            self.assertEqual(result['artifact_paths'], [root / 'old-index.json'])
            self.assertFalse(generation.directory.exists(), 'bridge verification must not create generation directories')

    def test_cleanup_resolves_and_loads_the_deployed_bridge_generation(self):
        from types import SimpleNamespace
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            worker = root / 'worker.zip'; worker.write_bytes(b'worker')
            old = SimpleNamespace(source_freeze_sha256='1' * 64,
                build_manifest_sha256='2' * 64, worker_package_sha256=sha(worker),
                telemetry_layer_sha256=None, function_prefix='capture-old',
                directory=root / 'old-generation')
            bridge = {'status': 'IDENTICAL_NATIVE_RUNTIME_CONTROLLER_ONLY_BRIDGE'}
            config = {'campaign_id': 'campaign-test',
                'aws': {'function_prefix': 'capture'}, 'controls': {},
                'matrix': {'memory_mb': [512]}}
            def artifact_path(_root, key, fallback): return worker
            def load_index(generation, _config):
                self.assertIs(generation, old)
                return {'functions': [], 'telemetry_layer': None}
            with patch.object(controller, 'build_artifact_path', side_effect=artifact_path), \
                 patch.object(controller, 'platform_capture_mode', return_value='cloudwatch_only'), \
                 patch.object(controller, 'resolve_controller_generation', return_value=(old, bridge)), \
                 patch('deployment_generation.load_generation_index', side_effect=load_index), \
                 patch.object(controller, 'session_clients', return_value=(None, object(), None, {})):
                result = controller.cleanup(root, config)
            self.assertEqual(result['controller_generation_bridge'], bridge)
            self.assertEqual(result['status'], 'DEDICATED_FUNCTIONS_REMOVED_ARCHIVE_RETAINED')

    def test_enabled_factory_tracks_new_same_generation_accepts_without_proof_collision(self):
        import base64
        from archive_auditor_session import SessionClient
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            seed_ids = [f'attempt-{i:02d}' for i in range(1, 10)]
            receipt_path = root / 'compatibility-receipt.json'
            receipt_path.write_text(json.dumps({'accepted_readiness_attempt_ids': seed_ids}))
            ledger = root / 'evidence/raw/readiness.jsonl'
            ledger.parent.mkdir(parents=True)
            orders = root / 'evidence/orders/readiness.json'
            orders.parent.mkdir(parents=True)
            orders.write_text('[]\n')
            proof_root = 'evidence/qualification/in-region-archive-auditor'
            code_sha = 'a' * 64
            runtime_sha = 'b' * 64
            source_sha = 'c' * 64
            trace_sha = 'd' * 64
            session_config = json.dumps({
                'session_source_sha256': runtime_sha,
                'auditor_code_sha256': code_sha,
                'campaign_id': 'campaign-test', 'bucket': 'input-bucket',
                'session_prefix': 'campaigns/test/auditor-sessions/v1',
                'region': 'us-west-1'}, sort_keys=True, separators=(',', ':'))
            session_config_sha = hashlib.sha256(session_config.encode()).hexdigest()
            binding = {
                'function_arn': 'arn:aws:lambda:us-west-1:123456789012:function:auditor:7',
                'version': '7', 'code_sha256': code_sha, 'source_sha256': source_sha,
                'session_runtime_source_sha256': runtime_sha, 'trace_reader_sha256': trace_sha,
                'region': 'us-west-1', 'bucket': 'input-bucket',
                'session_prefix': 'campaigns/test/auditor-sessions/v1',
                'campaign_id': 'campaign-test', 'session_config_sha256': session_config_sha,
                'runtime': 'python3.13', 'handler': 'session_handler.lambda_handler',
                'role_arn': 'arn:aws:iam::123456789012:role/auditor',
                'memory_mb': 3072, 'timeout_seconds': 900, 'max_sessions': 1536}
            live = {
                'FunctionArn': binding['function_arn'], 'Version': '7',
                'CodeSha256': base64.b64encode(bytes.fromhex(code_sha)).decode(),
                'Runtime': binding['runtime'], 'Handler': binding['handler'],
                'Role': binding['role_arn'], 'MemorySize': binding['memory_mb'],
                'Timeout': binding['timeout_seconds'],
                'Environment': {'Variables': {'AUDITOR_CODE_SHA256': code_sha,
                    'AUDITOR_SESSION_CONFIG': session_config}}}
            policy = {
                'schema_version': 1, 'status': 'REVIEWED_ENABLED', 'binding': binding,
                'compatibility': {'receipt_path': str(receipt_path.relative_to(root)),
                    'receipt_sha256': sha(receipt_path)},
                'limits': {'combined_dispatch_ceiling': controller.GLOBAL_DISPATCH_CEILING,
                    'session_invocation_ceiling': controller.ARCHIVE_AUDITOR_SESSION_CEILING,
                    'job_assignment_ceiling': controller.ARCHIVE_AUDITOR_JOB_CEILING,
                    'jobs_per_session': 64},
                'session_ledger_path': controller.ARCHIVE_AUDITOR_SESSION_LEDGER,
                'job_ledger_path': controller.ARCHIVE_AUDITOR_JOB_LEDGER,
                'job_registry_path': controller.ARCHIVE_AUDITOR_JOB_REGISTRY,
                'job_status_path': controller.ARCHIVE_AUDITOR_JOB_STATUS,
                'reserve_integrity_only_enabled': True}
            sidecar = root / controller.ARCHIVE_AUDITOR_POLICY_PATH
            sidecar.parent.mkdir(parents=True)
            sidecar.write_text(json.dumps(policy, sort_keys=True))
            class FakeLambda:
                def get_function_configuration(self, **kwargs):
                    self_outer.assertEqual(kwargs, {'FunctionName': binding['function_arn']})
                    return live
            class FakeSession:
                def __init__(self): self.services = []
                def client(self, service, **kwargs):
                    self.services.append((service, kwargs))
                    if service == 'lambda': return FakeLambda()
                    if service == 's3': return object()
                    raise AssertionError('unexpected AWS client service: ' + service)
            session = FakeSession()
            config = {'campaign_id': 'campaign-test', 'aws': {
                'account': '123456789012', 'region': 'us-west-1', 'bucket': 'input-bucket',
                'function_prefix': 'capture'}}
            bridge = {'compatibility_validation': {'status': 'TEST_VERIFIED',
                'current_generation_sha256': 'e' * 64}}
            generation = object()
            outcomes = [{'record_type': 'OUTCOME', 'attempt_id': attempt,
                'qualification': {'benchmark_eligible': True}} for attempt in seed_ids]
            cohort = {'current_attempt_ids': set(seed_ids), 'identity': {'generation': 'old'}}
            self_outer = self
            def write_ledger():
                ledger.write_text(''.join(json.dumps({'record_type': 'OUTCOME', 'attempt_id': row['attempt_id']}) + '\n'
                    for row in outcomes))
            write_ledger()
            admission_dir = root / 'evidence/qualification/in-region-archive-auditor-v1/deploy-stage-v1'
            admission_dir.mkdir(parents=True, exist_ok=True)
            (admission_dir / 'admission.py').write_text(
                'from pathlib import Path\n'
                + 'ROOT = Path(' + repr(str(root)) + ')\n'
                + 'LEDGER = ROOT / ' + repr(controller.ARCHIVE_AUDITOR_SESSION_LEDGER) + '\n'
                + 'def _record_terminal(session_id, record_type, status, evidence_path):\n'
                + '    return {"status": "TERMINAL_RECORDED", "session_id": session_id}\n')
            with patch('auditor_transport.configure_auditor_keepalive', side_effect=lambda client: client), \
                 patch.object(archive, 'verify_sources', return_value='f' * 64), \
                 patch.object(controller, 'platform_capture_mode', return_value='cloudwatch_only'), \
                 patch.object(controller, 'build_artifact_path', return_value=root / 'worker.zip'), \
                 patch.object(controller, 'resolve_controller_generation', return_value=(generation, bridge)), \
                 patch.object(controller, 'deployment_generation_cohort', side_effect=lambda *args, **kwargs: cohort), \
                 patch.object(controller, 'read_records', side_effect=lambda *args, **kwargs: list(outcomes)), \
                 patch.object(controller, 'ledger_path', return_value=ledger):
                first = controller.create_archive_auditor_client(root, config, session, 'readiness')
                first_ledger_sha = sha(ledger)
                first_proof = root / proof_root / ('e' * 64 + '-' + first_ledger_sha + '-compatibility-proof.json')
                self.assertIsInstance(first, SessionClient)
                self.assertEqual(json.loads(first_proof.read_text())['readiness_ledger']['accepted_attempt_ids'], seed_ids)
                first_proof_sha = sha(first_proof)
                repeated = controller.create_archive_auditor_client(root, config, session, 'readiness')
                self.assertIsInstance(repeated, SessionClient)
                self.assertEqual(sha(first_proof), first_proof_sha)
                # A later same-generation accepted result extends the proof; the pinned seed set remains valid.
                extra_id = 'attempt-10'
                outcomes.append({'record_type': 'OUTCOME', 'attempt_id': extra_id,
                    'qualification': {'benchmark_eligible': True}})
                cohort['current_attempt_ids'].add(extra_id)
                write_ledger()
                second = controller.create_archive_auditor_client(root, config, session, 'readiness')
                second_ledger_sha = sha(ledger)
                second_proof = root / proof_root / ('e' * 64 + '-' + second_ledger_sha + '-compatibility-proof.json')
                self.assertIsInstance(second, SessionClient)
                self.assertNotEqual(first_proof, second_proof)
                self.assertTrue(first_proof.is_file())
                self.assertEqual(json.loads(second_proof.read_text())['readiness_ledger']['accepted_attempt_ids'],
                    sorted(seed_ids + [extra_id]))
                # Removing any original accepted seed must stop the factory.
                outcomes[:] = [row for row in outcomes if row['attempt_id'] != seed_ids[0]]
                cohort['current_attempt_ids'].remove(seed_ids[0])
                write_ledger()
                with self.assertRaisesRegex(ValueError, 'AUDITOR_READINESS_SEED_ATTEMPT_INVALID'):
                    controller.create_archive_auditor_client(root, config, session, 'readiness')
            self.assertFalse(first.sealed_mode)
            self.assertFalse(second.sealed_mode)
            self.assertEqual([service for service, _ in session.services],
                ['lambda', 's3', 'lambda', 's3', 'lambda', 's3', 'lambda'])

if __name__ == '__main__':
    unittest.main()
