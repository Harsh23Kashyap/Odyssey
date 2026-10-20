import copy
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'python'))
from qualification import _sample_worker_rss, _resource_diagnostics


class TargetResourceDiagnosticsTests(unittest.TestCase):
    def sample(self):
        return {'schema_version': 4, 'sampler_process': {'rusage': {
                    'max_rss_native': 999999, 'max_rss_unit': 'KiB'}},
                'target': {'availability': 'MEASURED', 'pid': 42,
                    'expected_start_ticks': 123, 'observed_start_ticks': 123,
                    'proc_status': 'Name:\tworker\nVmHWM:\t20 kB\n',
                    'memory': {'resident_pages': 3, 'page_size_bytes': 4096,
                               'resident_bytes': 12288}}}

    def test_target_current_and_lifetime_are_distinct(self):
        self.assertEqual(_sample_worker_rss(self.sample()), (20480, 12288))

    def test_helper_never_substitutes_for_invalid_target(self):
        sample = self.sample()
        sample['target']['availability'] = 'INVALID'
        self.assertEqual(_sample_worker_rss(sample), (None, None))

    def test_replaced_incarnation_is_unavailable(self):
        sample = self.sample()
        sample['target']['observed_start_ticks'] = 124
        self.assertEqual(_sample_worker_rss(sample), (None, None))

    def test_boolean_identity_is_not_an_integer(self):
        sample = self.sample()
        sample['target']['pid'] = True
        self.assertEqual(_sample_worker_rss(sample), (None, None))

    def test_absent_lifetime_not_inferred_from_current(self):
        sample = self.sample()
        sample['target']['proc_status'] = 'VmRSS:\t12 kB\n'
        self.assertEqual(_sample_worker_rss(sample), (None, 12288))

    def test_ambiguous_or_wrong_unit_high_water_is_missing(self):
        for status in ['VmHWM: 20 KiB\n', 'VmHWM: 20 kB\nVmHWM: 21 kB\n']:
            sample = self.sample()
            sample['target']['proc_status'] = status
            self.assertEqual(_sample_worker_rss(sample), (None, 12288))

    def test_invalid_page_conversion_does_not_erase_valid_lifetime(self):
        sample = self.sample()
        for resident in [-1, True, 12.5, 12289]:
            invalid = copy.deepcopy(sample)
            invalid['target']['memory']['resident_bytes'] = resident
            self.assertEqual(_sample_worker_rss(invalid), (20480, None))

    def test_legacy_units_preserved_without_inventing_current_rss(self):
        for unit, expected in [('bytes', 20), ('KiB', 20480), ('kB', None)]:
            sample = {'schema_version': 3, 'sample': {'rusage': {
                'max_rss_native': 20, 'max_rss_unit': unit}}}
            self.assertEqual(_sample_worker_rss(sample), (expected, None))

    def test_unknown_schema_does_not_use_legacy_or_helper_fields(self):
        sample = self.sample()
        sample['schema_version'] = 99
        self.assertEqual(_sample_worker_rss(sample), (None, None))

    def test_hashed_sampler_stream_aggregates_worker_without_helper_fallback(self):
        measured = self.sample()
        measured['workspace'] = {'availability': 'MEASURED', 'bytes_by_role': {'input': 100, 'spill': 4}}
        invalid = self.sample()
        invalid['target']['availability'] = 'INVALID'
        invalid['workspace'] = {'availability': 'PARTIAL', 'bytes_by_role': {'spill': 8}}
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            encoded = ''.join(json.dumps(row) + '\n' for row in [measured, invalid]).encode()
            (root / 'samples.jsonl').write_bytes(encoded)
            (root / 'index.json').write_text(json.dumps({'artifacts': [{
                'source': {'key': 'campaigns/campaign-1/attempt-1/resources.jsonl'},
                'path': 'samples.jsonl', 'sha256': hashlib.sha256(encoded).hexdigest()}]}))
            result = _resource_diagnostics(root, {'artifact_index_path': 'index.json'})
        self.assertEqual(result['values']['process_lifetime_peak_rss_bytes'], 20480)
        self.assertEqual(result['values']['sampled_worker_rss_peak_bytes'], 12288)
        self.assertEqual(result['values']['sampled_attempt_workspace_peak_bytes'], 104)
        self.assertEqual(result['values']['sampled_spill_workspace_peak_bytes'], 8)
        self.assertEqual(result['availability']['sampled_attempt_workspace_peak_bytes'], 'PARTIAL')
        self.assertEqual(result['availability']['resource_samples'], {
            'count': 2, 'partial_workspace_samples': 1,
            'missing_worker_lifetime_rss_samples': 1, 'schema_versions': [4]})


if __name__ == '__main__':
    unittest.main()
