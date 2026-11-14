"""Synthetic, network-denied request-accounting checks for the isolated forecast."""
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'python'))
import forecast_candidate as forecast


class RetryForecastTests(unittest.TestCase):
    def sensitivity(self, cycles=3, sdk=3, objects=2, size=100, attempts=5):
        remote = types.SimpleNamespace(_OBJECT_READ_MAX_CYCLES=cycles)
        with patch.dict(sys.modules, {'remote_archive': remote}):
            return forecast.object_read_retry_sensitivity(
                {'controls': {'s3_max_attempts': sdk}},
                [{'name': 'synthetic', 'assumed_remote_objects_per_attempt': objects,
                  'archive_bytes': size}], attempts,
                {'s3_get': 0.1, 'internet_egress_gb_first_tier': 0.2})

    def test_three_cycles_counts_both_methods_without_multiplying_unmapped_allowance(self):
        result = self.sensitivity()
        row = result['initial_mirror_conditional_scenarios'][0]
        self.assertEqual(row['wrapper_head_http_attempts_scenario'], 90)
        self.assertEqual(row['wrapper_get_http_attempts_scenario'], 90)
        self.assertEqual(row['separate_unmapped_get_allowance_http_attempts'], 120)
        self.assertEqual(row['wrapper_plus_unmapped_get_allowance_http_attempts'], 210)
        self.assertEqual(row['verification_full_object_equivalent_bytes_scenario'], 900)
        self.assertAlmostEqual(row['wrapper_head_and_get_request_usd_scenario'], 18)

    def test_one_two_three_cycles_preserve_one_cycle_delta_semantics(self):
        for cycles in (1, 2, 3):
            with self.subTest(cycles=cycles):
                row = self.sensitivity(cycles)['initial_mirror_conditional_scenarios'][0]
                self.assertEqual(row['wrapper_get_http_attempts_scenario'], 30 * cycles)
                self.assertEqual(row['incremental_wrapper_get_attempts_vs_one_cycle'], 30 * (cycles - 1))

    def test_zero_objects_does_not_invent_wrapper_calls(self):
        row = self.sensitivity(objects=0, size=0)['initial_mirror_conditional_scenarios'][0]
        self.assertEqual(row['wrapper_get_http_attempts_scenario'], 0)
        self.assertEqual(row['verification_full_object_equivalent_bytes_scenario'], 0)
        self.assertEqual(row['separate_unmapped_get_allowance_http_attempts'], 120)

    def test_unknown_audit_restore_multiplicity_stays_unknown(self):
        result = self.sensitivity()
        self.assertIsNone(result['additional_verification_work']['aggregate_calls'])
        self.assertIsNone(result['additional_verification_work']['aggregate_cost_ceiling_usd'])
        self.assertTrue(any('must not be added' in text for text in result['limitations']))

    def test_invalid_limits_fail_instead_of_publishing_underestimate(self):
        for value in (True, 0, -1, 1.5):
            with self.subTest(value=value):
                with self.assertRaisesRegex(ValueError, 'LIMIT_INVALID'):
                    self.sensitivity(sdk=value)
                with self.assertRaisesRegex(ValueError, 'LIMIT_INVALID'):
                    self.sensitivity(cycles=value)

    def test_full_forecast_emits_separate_sensitivity_without_changing_invocation_allocation(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            for name in ('evidence/sources/pricing', 'evidence/historical/v2/raw', 'config'):
                (root / name).mkdir(parents=True)
            (root / 'config/campaign.json').write_text('{}')
            (root / 'evidence/historical/v2/raw/confirmation.jsonl').write_text('')
            (root / 'price-source').write_bytes(b'synthetic')
            source = {'path': 'price-source', 'sha256': hashlib.sha256(b'synthetic').hexdigest()}
            def dimension(usage):
                return {'attributes': {'usagetype': usage}, 'begin': '0', 'usd': '0.001'}
            prices = {'prices': {service: dict(source, dimensions=[dimension(x) for x in usages])
                for service, usages in {
                    'AWSLambda': ['USW1-Lambda-GB-Second', 'USW1-Request', 'USW1-Lambda-Storage-GB-Second'],
                    'AmazonS3': ['USW1-Requests-Tier1', 'USW1-Requests-Tier2', 'USW1-TimedStorage-ByteHrs'],
                    'AmazonCloudWatch': ['USW1-DataProcessing-Bytes', 'USW1-TimedStorage-ByteHrs']}.items()}}
            transfer = dict(source, dimensions=[{'attributes': {'usagetype': 'USW1-DataTransfer-Out-Bytes',
                'transferType': 'AWS Outbound', 'toLocation': 'External'}, 'begin': '0', 'usd': '0.01'}])
            (root / 'evidence/sources/pricing/regional-price-index.json').write_text(json.dumps(prices))
            (root / 'evidence/sources/pricing/data-transfer-index.json').write_text(json.dumps(transfer))
            check = root / 'price-check.json'; check.write_text('{"checked_at_utc":"synthetic"}')
            config = {'campaign_id': 'synthetic', 'controls': {'s3_max_attempts': 3, 'timeout_seconds': 900, 'tmp_mb': 1024},
                'blocks': {'synthetic': {'conditioning': 2, 'retained': 3, 'cap': 15584}}}
            remote = types.SimpleNamespace(_OBJECT_READ_MAX_CYCLES=3)
            with patch.dict(sys.modules, {'remote_archive': remote}), \
                 patch.object(forecast, 'shared_budget_summary', return_value={}), \
                 patch.object(forecast, 'verify_live_price_sources', return_value=check), \
                 patch.object(forecast, 'cells', return_value=[{'cell_id': 'synthetic', 'memory_mb': 1024}]), \
                 patch.object(forecast, 'catalog', return_value={}), \
                 patch.object(forecast, 'trace_size_reference', return_value={'bytes': 0}):
                forecast.forecast(root, config, 'forecast.json')
            result = json.loads((root / 'forecast.json').read_text())
            self.assertEqual(result['request_count_upper_bound'], 15584)
            self.assertEqual(result['planned_attempts_if_no_failure'], 5)
            self.assertIsNone(result['hard_dollar_limit'])
            sensitivity = result['object_read_retry_sensitivity']
            self.assertEqual(sensitivity['application_full_verification_cycles'], 3)
            self.assertEqual(len(sensitivity['initial_mirror_conditional_scenarios']), 3)
            self.assertEqual(result['trace_archive_scenarios'][0]['archive_bytes'], 15584 * 16 * 1024 ** 2)


if __name__ == '__main__':
    unittest.main()
