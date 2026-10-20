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
from controller import build_request, cells, deploy_layer, function_config, platform_capture_mode

class InternalPlatformTests(unittest.TestCase):
    def setUp(self):
        self.config = configuration(ROOT)

    def test_internal_profile_is_explicit_and_has_no_external_layer(self):
        self.assertEqual(platform_capture_mode(self.config), 'telemetry_api_internal')
        self.assertEqual(self.config['platform_capture']['external_extension'], 'NOT_DEPLOYED')
        self.assertEqual(self.config['platform_capture']['raw_telemetry_api_events'], 'REQUIRED')
        self.assertEqual(self.config['platform_capture']['shutdown_event'], 'UNSUPPORTED_INTERNAL_EXTENSION')

    def test_collector_identity_is_exactly_its_enclosing_worker(self):
        result = function_config(self.config, 1769, 'a'*64)
        self.assertEqual(result['Layers'], [])
        self.assertEqual(result['Environment']['Variables']['BUILD_ID'], 'a'*64)
        self.assertEqual(result['Environment']['Variables']['TELEMETRY_BUILD_ID'], 'a'*64)
        with self.assertRaisesRegex(ValueError, 'LAYER_MUST_BE_ABSENT'):
            function_config(self.config, 1769, 'a'*64, 'arn:layer:unwanted', 'b'*64)

    def test_deployment_never_uses_a_layer_api(self):
        class NoLayerCalls:
            def __getattr__(self, name):
                raise AssertionError('Layer API was called: '+name)
        self.assertIsNone(deploy_layer(ROOT, self.config, NoLayerCalls(), 'source'))

    def test_resource_sampler_includes_runtime_collector_threads(self):
        contract = telemetry_resource_contract(self.config)
        self.assertEqual(contract['combined_telemetry_rss']['worker_resource_sampler_scope'], 'WORKER_PROCESS_INCLUDES_INTERNAL_EXTENSION')
        self.assertIsNone(contract['combined_telemetry_rss']['hard_cap_bytes'])
        config = copy.deepcopy(self.config)
        config['telemetry_resource_contract']['combined_telemetry_rss']['worker_resource_sampler_scope'] = 'WORKER_PROCESS_ONLY_EXCLUDES_EXTENSION'
        with self.assertRaisesRegex(ValueError, 'RESOURCE_SCOPE_CONTRACT_MISMATCH'):
            telemetry_resource_contract(config)

    def test_request_does_not_bind_an_unused_layer_package(self):
        def pinned(path):
            if Path(path).name == 'telemetry-layer.zip':
                raise AssertionError('Internal collector cannot use layer identity')
            return 'a'*64 if Path(path).name == 'worker.zip' else digest(path)
        with patch('controller.digest', side_effect=pinned):
            request = build_request(ROOT, self.config, 'readiness', cells(self.config, 'readiness')[0], 'test')
        self.assertEqual(request['expected_identities']['build'], 'a'*64)
        self.assertEqual(request['expected_identities']['telemetry'], 'a'*64)
        self.assertTrue(request['trace_enabled'])

if __name__ == '__main__':
    unittest.main()
