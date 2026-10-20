import unittest
from pathlib import Path
import json
import hashlib
import tempfile
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'python'))
from forecast import storage_arrangement, trace_size_reference, LOCAL_TRACE_RELATIVE, R9_CAMPAIGN_ID
from forecast import forecast as run_forecast


class ForecastStorageTests(unittest.TestCase):
    def test_forecast_output_override_must_remain_inside_campaign(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / 'campaign'; root.mkdir()
            destination = root / 'evidence/budget/forecast-r2.json'
            with self.assertRaisesRegex(ValueError, 'FORECAST_OUTPUT_MUST_STAY_WITHIN_CAMPAIGN_ROOT'):
                run_forecast(root, {}, Path(temporary) / 'outside.json')
            self.assertFalse(destination.exists())

    def test_legacy_contract_preserved(self):
        result = storage_arrangement({})
        self.assertEqual(result['contract'], 'full-local-v1')
        self.assertIsNone(result['local_payload_cache_max_bytes'])

    def test_approved_cache_scope_not_entire_disk_cap(self):
        result = storage_arrangement({'local_archive_cache': {
            'mode': 's3_durable_bounded', 'max_bytes': 16 * 1024 ** 3,
            'min_free_bytes': 48 * 1024 ** 3}})
        self.assertEqual(result['contract'], 'complete-s3-raw-bounded-local-v1')
        self.assertEqual(result['local_payload_cache_max_bytes'], 16 * 1024 ** 3)
        self.assertEqual(result['local_pre_dispatch_free_guard_bytes'], 48 * 1024 ** 3)
        self.assertIn('pending attempts', result['local_copy_scope'])
        self.assertIn('networked rehydration', result['offline_scope'])
        self.assertIn('Additional remote integrity reads', result['durability_and_restore_costs'])

    def test_invalid_policy_does_not_silently_fall_back(self):
        for policy in ({}, {'mode': 'other', 'max_bytes': 1, 'min_free_bytes': 1},
                       {'mode': 's3_durable_bounded', 'max_bytes': True, 'min_free_bytes': 1},
                       {'mode': 's3_durable_bounded', 'max_bytes': 1, 'min_free_bytes': 0}):
            with self.subTest(policy=policy):
                with self.assertRaisesRegex(ValueError, 'STORAGE_POLICY_UNSUPPORTED'):
                    storage_arrangement({'local_archive_cache': policy})

    def test_missing_r10_trace_uses_r9_index_only_as_labeled_predecessor_illustration(self):
        with tempfile.TemporaryDirectory() as temporary:
            phase = Path(temporary)
            root = phase / 'capture-v10'; root.mkdir()
            predecessor = phase / 'capture-v9'
            config_path = predecessor / 'config/campaign.json'
            config_path.parent.mkdir(parents=True)
            config_path.write_text(json.dumps({'campaign_id': R9_CAMPAIGN_ID}))
            index_path = predecessor / LOCAL_TRACE_RELATIVE
            index_path.parent.mkdir(parents=True)
            index_path.write_text(json.dumps({'complete': True, 'invocation_id': 'prior-invocation',
                'written_events': 12, 'chunks': [{'filename': 'a.gtrace', 'bytes': 120, 'sha256': 'a'*64},
                                                  {'filename': 'b.gtrace', 'bytes': 80, 'sha256': 'b'*64}]}))
            result = trace_size_reference(root, {'campaign_id': 'lambda-granular-v3-capture-r10',
                'instrumentation_revision': {'prior_campaign': R9_CAMPAIGN_ID}})
            self.assertEqual(result['source_campaign_id'], R9_CAMPAIGN_ID)
            self.assertEqual(result['source_scope'], 'PREDECESSOR_R9_LOCAL_TRACE_INDEX_ILLUSTRATION_NOT_R10_QUALIFICATION')
            self.assertEqual(result['path'], '../capture-v9/evidence/qualification/local-Q6-SF1-N1-r2/trace/trace-index.json')
            self.assertEqual(result['bytes'], 200)
            self.assertFalse(result['chunk_payloads_present'])
            self.assertFalse(result['chunk_payloads_sha256_verified'])
            self.assertIn('does not qualify R10', result['limitation'])

    def test_predecessor_trace_fallback_requires_exact_prior_campaign_identity(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / 'capture-v10'; root.mkdir()
            with self.assertRaisesRegex(FileNotFoundError, 'NO_VERIFIED_R9_PREDECESSOR'):
                trace_size_reference(root, {'campaign_id': 'lambda-granular-v3-capture-r10',
                    'instrumentation_revision': {'prior_campaign': 'unexpected-campaign'}})


if __name__ == '__main__':
    unittest.main()
