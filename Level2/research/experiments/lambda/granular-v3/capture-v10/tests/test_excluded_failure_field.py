"""Synthetic provenance checks for excluded records; no cloud or model fit."""
from pathlib import Path
import hashlib
import json
import tempfile
import unittest
from model_production_adapter import excluded

class ExcludedFailureFieldChecks(unittest.TestCase):
    def issue(self, failure=None, present=True, eligible=False):
        with tempfile.TemporaryDirectory(prefix='SYNTHETIC_ONLY_excluded_') as temporary:
            root = Path(temporary)
            def reference(path):
                raw = path.read_bytes()
                return {'path': str(path.relative_to(root)), 'sha256': hashlib.sha256(raw).hexdigest(), 'bytes': len(raw)}
            subject = {'block': 'auxiliary', 'cell_id': 'CELL', 'attempt_id': 'ATTEMPT'}
            request = {**subject, 'expected_identities': {}}
            request_path = root/'request.json'
            request_path.write_text(json.dumps(request))
            observation = {'spec': {'memory_mb': 1769}, 'stages_ns': {}, 'model_stages_ns': None,
                           'identities': None, 'query_success': False, 'correctness_success': False}
            if present:
                observation['failure'] = failure
            qualification = {'benchmark_eligible': False, 'trace_complete': False, 'archive_complete': False}
            dispatch = {**subject, 'record_type': 'DISPATCH', 'request_path': 'request.json', 'request_sha256': reference(request_path)['sha256']}
            terminal = {**subject, 'record_type': 'OUTCOME', 'cohort': 'excluded', 'observation': observation, 'qualification': qualification}
            ledger = root/'ledger.jsonl'
            ledger.write_text(json.dumps(dispatch)+'\n'+json.dumps(terminal)+'\n')
            source = root/'source.json'
            source.write_text('{"synthetic_fixture":true}\n')
            record = {**subject, **observation, **qualification, 'cohort': 'excluded'}
            record['benchmark_eligible'] = eligible
            result = excluded.issue(root, ledger_ref=reference(ledger), attempt_id='ATTEMPT', record=record,
                                    source_freeze_ref=reference(source), evidence_refs={'metadata': None, 'invoke_response': None, 'platform': None, 'archive_index': None}, evidence_mode='SYNTHETIC_ONLY')
            return result

    def assert_excluded(self, result, category):
        native = result['native_issuer']
        self.assertEqual(native['category'], category)
        self.assertFalse(result['flags']['benchmark_eligible'])
        self.assertTrue(native['attempt_charged'])
        self.assertFalse(native['attempt_cap_refunded'])
        self.assertFalse(native['qualification_success_claimed'])
        self.assertIsNone(native['valid_model_timing_values'])
        self.assertTrue(all(item['availability'] == 'NOT_AVAILABLE' for item in native['evidence'].values()))

    def test_absent_and_null_failure_remain_excluded(self):
        for present in (False, True):
            with self.subTest(present=present):
                self.assert_excluded(self.issue(present=present), 'EXCLUDED_NATIVE_OUTCOME')

    def test_dictionary_categories_are_preserved(self):
        for failure, category in (({}, 'EXCLUDED_NATIVE_OUTCOME'), ({'category': 'TIMEOUT'}, 'TIMEOUT')):
            with self.subTest(failure=failure):
                self.assert_excluded(self.issue(failure), category)

    def test_malformed_failure_types_are_rejected(self):
        for failure in ('TIMEOUT', ['TIMEOUT'], False, True, 0):
            with self.subTest(failure=failure):
                with self.assertRaisesRegex(ValueError, '^EXCLUDED_FAILURE_FIELD_TYPE$'):
                    self.issue(failure)

    def test_eligible_record_cannot_be_issued_as_excluded(self):
        with self.assertRaisesRegex(ValueError, 'EXCLUDED_NEVER_ELIGIBLE'):
            self.issue(eligible=True)

if __name__ == '__main__':
    unittest.main(verbosity=2)
