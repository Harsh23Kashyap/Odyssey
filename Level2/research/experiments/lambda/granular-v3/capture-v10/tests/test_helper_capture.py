import copy
import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'python'))
from helper_capture import RECEIPT_CAP, ingest, validate_receipt, audit_target_samples


class MissingObject(Exception):
    response = {'Error': {'Code': 'NoSuchKey'}}


class HelperCaptureTests(unittest.TestCase):
    def setUp(self):
        self.request = {'attempt_id': 'attempt-1', 'artifact_bucket': 'bucket',
                        'artifact_prefix': 'campaigns/campaign-1/discovery/cell/attempt-1'}
        self.observation = {'request_id': 'request-1', 'resources': {'availability': 'HELPER_PENDING_RUNTIME_DONE'}}
        self.receipt = dict(schema_version=1, attempt_id='attempt-1', aws_request_id='request-1',
            artifact_prefix=self.request['artifact_prefix'], worker_pid=42, worker_start_ticks=123,
            status='COMPLETE', trace_complete=True, resources_complete=True, archive_complete=True,
            final_workspace_cleanup=True, sampler_summary={'complete': True, 'samples': 1,
                'sampler_pid': 99, 'clock_domain': 'helper-domain', 'utc_anchor_ns': '123'}, errors=[])
        self.receipt['artifacts'] = [dict(bucket='bucket', key=self.request['artifact_prefix'] + '/trace/' + name,
            sha256='a' * 64, bytes=1) for name in ('trace-index.json', 'finalization.json', 'target-process.jsonl',
                'chunks.jsonl', 'uploads.jsonl', 'collector-s3.jsonl', 'helper-trace-artifacts.json')]

    def test_valid_complete_and_independent_partial_outcomes(self):
        self.assertEqual(len(validate_receipt(self.request, self.observation, self.receipt)), 7)
        partial = copy.deepcopy(self.receipt)
        partial.update(status='INCOMPLETE', trace_complete=False, archive_complete=False, final_workspace_cleanup=False)
        partial['artifacts'] = partial['artifacts'][2:3]
        self.assertEqual(len(validate_receipt(self.request, self.observation, partial)), 1)

    def test_archive_requires_control_journals_and_manifest(self):
        for name in ('chunks.jsonl', 'uploads.jsonl', 'collector-s3.jsonl', 'helper-trace-artifacts.json'):
            invalid = copy.deepcopy(self.receipt)
            invalid['artifacts'] = [item for item in invalid['artifacts'] if not item['key'].endswith('/' + name)]
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, 'REQUIRED_ARTIFACT_MISSING'):
                validate_receipt(self.request, self.observation, invalid)

    def test_archived_partial_trace_does_not_authorize_cleanup(self):
        partial = copy.deepcopy(self.receipt)
        partial.update(status='INCOMPLETE', trace_complete=False, final_workspace_cleanup=False)
        self.assertEqual(len(validate_receipt(self.request, self.observation, partial)), 7)
        partial['artifacts'] = [item for item in partial['artifacts'] if not item['key'].endswith('/finalization.json')]
        self.assertEqual(len(validate_receipt(self.request, self.observation, partial)), 6)
        partial['final_workspace_cleanup'] = True
        with self.assertRaisesRegex(ValueError, 'CLEANUP_BEFORE_CAPTURE_COMPLETE'):
            validate_receipt(self.request, self.observation, partial)

    def test_each_request_identity_must_match(self):
        for name in ('attempt_id', 'aws_request_id', 'artifact_prefix'):
            invalid = copy.deepcopy(self.receipt)
            invalid[name] = 'wrong'
            with self.assertRaisesRegex(ValueError, 'HELPER_RECEIPT_IDENTITY'):
                validate_receipt(self.request, self.observation, invalid)

    def test_process_booleans_are_not_integer_identities(self):
        for name in ('worker_pid', 'worker_start_ticks'):
            invalid = copy.deepcopy(self.receipt)
            invalid[name] = True
            with self.assertRaisesRegex(ValueError, 'PROCESS_IDENTITY'):
                validate_receipt(self.request, self.observation, invalid)

    def test_rejects_false_complete_and_cleanup_before_archive(self):
        invalid = copy.deepcopy(self.receipt)
        invalid['resources_complete'] = False
        with self.assertRaisesRegex(ValueError, 'CONTRADICTORY_COMPLETE'):
            validate_receipt(self.request, self.observation, invalid)
        invalid.update(status='INCOMPLETE', archive_complete=False)
        with self.assertRaisesRegex(ValueError, 'CLEANUP_BEFORE_ARCHIVE'):
            validate_receipt(self.request, self.observation, invalid)

    def test_rejects_cross_prefix_bucket_duplicate_and_missing_sources(self):
        for field, value in [('key', 'campaigns/other/source'), ('bucket', 'other'), ('sha256', 'invalid')]:
            invalid = copy.deepcopy(self.receipt)
            invalid['artifacts'][0][field] = value
            with self.assertRaisesRegex(ValueError, 'ARTIFACT_IDENTITY'):
                validate_receipt(self.request, self.observation, invalid)
        invalid = copy.deepcopy(self.receipt)
        invalid['artifacts'].append(invalid['artifacts'][0])
        with self.assertRaisesRegex(ValueError, 'DUPLICATE_ARTIFACT'):
            validate_receipt(self.request, self.observation, invalid)
        invalid = copy.deepcopy(self.receipt)
        invalid['artifacts'].pop()
        with self.assertRaisesRegex(ValueError, 'REQUIRED_ARTIFACT_MISSING'):
            validate_receipt(self.request, self.observation, invalid)

    def test_missing_receipt_remains_pending_without_reinvocation(self):
        class Storage:
            calls = 0
            def get_object(self, **kwargs):
                self.calls += 1
                raise MissingObject()
        storage = Storage()
        pauses = []
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(RuntimeError, 'HELPER_CAPTURE_PENDING'):
                ingest(Path(directory), self.request, self.observation, Path(directory), storage,
                       None, polls=2, pause=pauses.append)
        self.assertEqual(storage.calls, 2)
        self.assertEqual(pauses, [1])

    def response(self, encoded, sha=None):
        return {'Body': io.BytesIO(encoded), 'ContentLength': len(encoded),
                'Metadata': {'sha256': sha or hashlib.sha256(encoded).hexdigest()}}

    def test_oversized_or_hash_mismatched_body_is_closed_and_rejected(self):
        for encoded, sha, error in [(b'x' * (RECEIPT_CAP + 1), None, 'SIZE_LIMIT'),
                                    (b'{}', '0' * 64, 'CONTENT_IDENTITY')]:
            response = self.response(encoded, sha)
            class Storage:
                def get_object(self, **kwargs): return response
            with tempfile.TemporaryDirectory() as directory:
                with self.assertRaisesRegex(ValueError, error):
                    ingest(Path(directory), self.request, self.observation, Path(directory), Storage(), None, polls=1)
            self.assertTrue(response['Body'].closed)

    def test_ingest_archives_refs_and_only_reports_integrity_fields(self):
        encoded = json.dumps(self.receipt).encode()
        response = self.response(encoded)
        class Storage:
            def get_object(self, **kwargs): return response
        calls = []
        def mirror(root, base, s3, bucket, reference):
            calls.append(reference)
            path = str(len(calls))
            (root / path).write_text(json.dumps(self.sample()) + '\n')
            return {'path': path, 'sha256': reference['sha256']}
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            result = ingest(root, self.request, self.observation, root, Storage(), mirror, polls=1)
            audit = json.loads((root / 'helper-capture-join.json').read_text())
        self.assertEqual(len(result['artifacts']), 8)
        self.assertEqual(len(calls), 8)
        self.assertTrue(result['final_workspace_cleanup'])
        self.assertTrue(result['resources_complete'])
        self.assertNotIn('sampler_summary', audit)
        self.assertEqual(self.observation['resources']['availability'], 'HELPER_PENDING_RUNTIME_DONE')

    def sample(self):
        return {'schema_version': 4, 'sampler_pid': 99, 'clock_domain': 'helper-domain',
            'utc_anchor_ns': '123', 'offset_ns': 10,
            'target': {'pid': 42, 'expected_start_ticks': 123, 'observed_start_ticks': 123,
                       'availability': 'MEASURED'}}

    def test_resource_row_must_match_receipt_worker_not_helper(self):
        row = self.sample()
        row['target']['pid'] = 99
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'resources'
            path.write_text(json.dumps(row) + '\n')
            audit = audit_target_samples(path, self.receipt)
        self.assertFalse(audit['complete'])
        self.assertIn('RESOURCE_SAMPLE_WORKER_IDENTITY', audit['errors'])

    def test_resource_summary_cannot_hide_missing_helper_or_clock(self):
        row = self.sample()
        row.pop('sampler_pid')
        invalid = copy.deepcopy(self.receipt)
        invalid['sampler_summary'].pop('sampler_pid')
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'resources'
            path.write_text(json.dumps(row) + '\n')
            audit = audit_target_samples(path, invalid)
        self.assertFalse(audit['complete'])
        self.assertIn('RESOURCE_SUMMARY_HELPER_IDENTITY', audit['errors'])

    def test_resource_float_identity_is_not_an_integer(self):
        row = self.sample()
        row['target']['pid'] = 42.0
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'resources'
            path.write_text(json.dumps(row) + '\n')
            audit = audit_target_samples(path, self.receipt)
        self.assertIn('RESOURCE_SAMPLE_WORKER_IDENTITY', audit['errors'])

    def test_resource_sample_count_and_order_checked_without_timing_summary(self):
        first = self.sample()
        second = self.sample()
        second['offset_ns'] = 1
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'resources'
            path.write_text(json.dumps(first) + '\n' + json.dumps(second) + '\n')
            audit = audit_target_samples(path, self.receipt)
        self.assertEqual(audit['sample_count'], 2)
        self.assertIn('RESOURCE_SAMPLE_COUNT_MISMATCH', audit['errors'])
        self.assertIn('RESOURCE_SAMPLE_OFFSET_REVERSED', audit['errors'])
        self.assertNotIn('offset_ns', audit)

    def test_legacy_observation_does_not_fetch(self):
        self.assertIsNone(ingest(None, {}, {}, None, None, None))


if __name__ == '__main__':
    unittest.main()
