import copy
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'python'))
from actions import digest
from campaign import configuration, telemetry_resource_contract
from controller import build_request, cells, function_config, platform_capture_mode


class ExternalPlatformTests(unittest.TestCase):
    def setUp(self):
        self.config = configuration(ROOT)

    def test_external_profile_is_explicit_and_deployment_is_still_blocked(self):
        self.assertEqual(platform_capture_mode(self.config), 'telemetry_api')
        self.assertEqual(self.config['platform_capture']['external_extension'], 'REQUIRED_EXTERNAL_PROCESS')
        self.assertEqual(self.config['platform_capture']['external_extension_semantics'],
                         'REQUIREMENT_ONLY_ACTUAL_DEPLOYMENT_PROVEN_BY_DEPLOYMENT_AND_READINESS_RECEIPTS')
        self.assertEqual(self.config['platform_capture']['internal_extension'], 'NOT_USED_EXTERNAL_EXTENSION')
        self.assertEqual(self.config['platform_capture']['raw_telemetry_api_events'], 'REQUIRED')
        self.assertEqual(self.config['platform_capture']['shutdown_event'], 'AWS_EXTERNAL_EXTENSION_SHUTDOWN_EVENT')
        self.assertEqual(self.config['telemetry_resource_contract']['extension']['deployment_kind'],
                         'EXTERNAL_EXTENSION_PROCESS')

    def test_external_contract_rejects_an_internal_process_scope(self):
        config = copy.deepcopy(self.config)
        config['telemetry_resource_contract']['extension']['deployment_kind'] = 'INTERNAL_RUNTIME_THREADS'
        with self.assertRaisesRegex(ValueError, 'TELEMETRY_EXTENSION_PROCESS_SCOPE_MISMATCH'):
            telemetry_resource_contract(config)

    def test_external_profile_rejects_deployment_state_or_changed_semantics(self):
        for field, value in (
            ('external_extension', 'NOT_DEPLOYED'),
            ('external_extension_semantics', 'ACTUALLY_DEPLOYED'),
        ):
            config = copy.deepcopy(self.config)
            config['platform_capture'][field] = value
            with self.subTest(field=field), self.assertRaisesRegex(
                    ValueError, 'PLATFORM_CAPTURE_EXTERNAL_REQUIREMENT_INVALID'):
                telemetry_resource_contract(config)

    def test_function_config_binds_the_external_layer_identity(self):
        result = function_config(self.config, 1769, 'a'*64, 'arn:layer:telemetry', 'b'*64)
        self.assertEqual(result['Layers'], ['arn:layer:telemetry'])
        self.assertEqual(result['Environment']['Variables']['BUILD_ID'], 'a'*64)
        self.assertEqual(result['Environment']['Variables']['TELEMETRY_BUILD_ID'], 'b'*64)
        with self.assertRaisesRegex(ValueError, 'CLOUDWATCH_ONLY_LAYER_MUST_BE_ABSENT'):
            function_config({**self.config, 'platform_capture': {'mode':'cloudwatch_only'}},
                            1769, 'a'*64, 'arn:layer:unwanted', 'b'*64)

    def test_resource_sampler_excludes_separate_extension_process(self):
        contract = telemetry_resource_contract(self.config)
        self.assertEqual(contract['combined_telemetry_rss']['worker_resource_sampler_scope'], 'WORKER_PROCESS_ONLY_EXCLUDES_EXTERNAL_HELPER')
        self.assertIsNone(contract['combined_telemetry_rss']['hard_cap_bytes'])
        config = copy.deepcopy(self.config)
        config['telemetry_resource_contract']['combined_telemetry_rss']['worker_resource_sampler_scope'] = 'WORKER_PROCESS_INCLUDES_INTERNAL_EXTENSION'
        with self.assertRaisesRegex(ValueError, 'RESOURCE_SCOPE_CONTRACT_MISMATCH'):
            telemetry_resource_contract(config)

    def test_request_binds_the_external_layer_package_identity(self):
        def pinned(path):
            if Path(path).name == 'telemetry-layer.zip':
                return 'b'*64
            return 'a'*64 if Path(path).name == 'worker.zip' else digest(path)
        with patch('controller.digest', side_effect=pinned), patch(
            'controller.build_artifact_path',
            side_effect=lambda _root, _key, default: Path('/tmp') / default,
        ):
            request = build_request(ROOT, self.config, 'readiness', cells(self.config, 'readiness')[0], 'test')
        self.assertEqual(request['expected_identities']['build'], 'a'*64)
        self.assertEqual(request['expected_identities']['telemetry'], 'b'*64)
        self.assertTrue(request['trace_enabled'])


if __name__ == '__main__':
    unittest.main()
