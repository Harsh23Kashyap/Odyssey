import copy
import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'python'))
from helper_capture import RECEIPT_CAP, RETENTION_ROW_CAP, ingest, validate_receipt, audit_target_samples, audit_retained_chunks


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

    def retention_fixture(self, original=False):
        chunk = dict(ordinal=0, filename='chunk-00000000.gtrace', bytes=184, sha256='a' * 64)
        key = self.request['artifact_prefix'] + '/trace/' + (
            chunk['filename'] if original else 'retained-chunks/00000000-' + chunk['sha256'] + '.gtrace')
        ref = dict(bucket='bucket', key=key, bytes=184, sha256=chunk['sha256'])
        row = dict(ordinal=0, original_filename=chunk['filename'], expected_bytes=184,
            expected_sha256=chunk['sha256'], matches_index=True,
            outcome='ORIGINAL_ACKNOWLEDGED' if original else 'RETAINED_UPLOAD',
            artifact_reference=copy.deepcopy(ref), **ref)
        index = dict(chunks=[chunk], sink_acknowledgements=[json.dumps(ref)] if original else [],
            sink_uploads=[dict(ordinal=0, outcome='ACKNOWLEDGED_AND_DELETED', error=None)] if original else [])
        return row, index

    def retention_audit(self, rows, index):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'retained.jsonl'
            path.write_text(''.join(json.dumps(row) + '\n' for row in rows))
            return audit_retained_chunks(path, index, self.request)

    def test_retained_upload_preserves_raw_without_reclassifying_trace(self):
        row, index = self.retention_fixture()
        index['complete'] = False
        audit, refs = self.retention_audit([row], index)
        self.assertTrue(audit['complete'])
        self.assertEqual(refs, [row['artifact_reference']])
        self.assertFalse(index['complete'])
        self.assertNotIn('trace_complete', audit)

    def test_original_durability_requires_both_ack_and_deleted_outcome(self):
        row, index = self.retention_fixture(original=True)
        self.assertTrue(self.retention_audit([row], index)[0]['complete'])
        for field in ('sink_acknowledgements', 'sink_uploads'):
            invalid = copy.deepcopy(index)
            invalid[field] = []
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, 'ORIGINAL_ACK_MISSING'):
                self.retention_audit([row], invalid)

    def test_retention_live_serialized_reference_and_exact_ack_parity(self):
        row, index = self.retention_fixture(original=True)
        row['artifact_reference'] = json.dumps(row['artifact_reference'])
        self.assertTrue(self.retention_audit([row], index)[0]['complete'])
        changed = json.loads(row['artifact_reference'])
        changed['version_id'] = 'wrong-version'
        row['artifact_reference'] = json.dumps(changed)
        with self.assertRaisesRegex(ValueError, 'ORIGINAL_ACK_MISSING'):
            self.retention_audit([row], index)
        row, index = self.retention_fixture(original=True)
        index['sink_uploads'].append(dict(ordinal=0, outcome='FAILED', error='timeout'))
        with self.assertRaisesRegex(ValueError, 'ORIGINAL_ACK_MISSING'):
            self.retention_audit([row], index)

    def test_retention_missing_or_failed_rows_remain_incomplete(self):
        row, index = self.retention_fixture()
        self.assertFalse(self.retention_audit([], index)[0]['complete'])
        row['outcome'] = 'RETAINED_UPLOAD_FAILED: timeout'
        audit, refs = self.retention_audit([row], index)
        self.assertFalse(audit['complete'])
        self.assertEqual(refs, [])
        self.assertIn('RAW_CHUNK_NOT_DURABLE', audit['errors'])

    def test_retention_rejects_duplicate_and_out_of_range_ordinals(self):
        row, index = self.retention_fixture()
        with self.assertRaisesRegex(ValueError, 'ROW_IDENTITY'):
            self.retention_audit([row, row], index)
        for ordinal in (True, -1, 2048):
            invalid = copy.deepcopy(index)
            invalid['chunks'][0]['ordinal'] = ordinal
            with self.subTest(ordinal=ordinal), self.assertRaisesRegex(ValueError, 'INDEX_IDENTITY'):
                self.retention_audit([row], invalid)

    def test_retention_rejects_cross_prefix_and_wrong_hash_artifacts(self):
        row, index = self.retention_fixture()
        for field, value in [('key', 'other/chunk'), ('bucket', 'other'), ('bytes', True), ('sha256', 'b' * 64)]:
            invalid = copy.deepcopy(row)
            invalid[field] = value
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, 'ARTIFACT_IDENTITY'):
                self.retention_audit([invalid], index)

    def test_retention_line_is_bounded_and_index_mismatch_is_visible(self):
        row, index = self.retention_fixture()
        row['expected_sha256'] = 'b' * 64
        audit, refs = self.retention_audit([row], index)
        self.assertFalse(audit['complete'])
        self.assertEqual(refs, [])
        row['extra'] = 'x' * RETENTION_ROW_CAP
        with self.assertRaisesRegex(ValueError, 'JOURNAL_LIMIT'):
            self.retention_audit([row], index)

    def test_new_receipt_requires_retention_journal_and_typed_count(self):
        receipt = copy.deepcopy(self.receipt)
        receipt.update(retained_chunks_complete=True, retained_chunk_count=0)
        with self.assertRaisesRegex(ValueError, 'REQUIRED_ARTIFACT_MISSING'):
            validate_receipt(self.request, self.observation, receipt)
        receipt['artifacts'].append(dict(bucket='bucket',
            key=self.request['artifact_prefix'] + '/trace/retained-chunks.jsonl', bytes=0, sha256='a' * 64))
        self.assertEqual(len(validate_receipt(self.request, self.observation, receipt)), 8)
        receipt['retained_chunk_count'] = True
        with self.assertRaisesRegex(ValueError, 'RETENTION_SHAPE'):
            validate_receipt(self.request, self.observation, receipt)

    def test_actual_incomplete_receipt_allows_missing_zero_chunk_journal(self):
        receipt = dict(schema_version=1, attempt_id='attempt-1', aws_request_id='request-1',
            artifact_prefix=self.request['artifact_prefix'], worker_pid=3, worker_start_ticks=102420,
            status='INCOMPLETE', trace_complete=False, resources_complete=True, archive_complete=False,
            final_workspace_cleanup=False, retained_chunks_complete=False, retained_chunk_count=0,
            sampler_summary={'complete': True, 'samples': 1220, 'sampler_pid': 2,
                'clock_domain': 'target-sampler-domain', 'utc_anchor_ns': '1792865259624453759'},
            artifacts=[dict(bucket='bucket', key=self.request['artifact_prefix'] + '/trace/target-process.jsonl',
                bytes=6297197, sha256='d' * 64)])
        self.assertEqual(validate_receipt(self.request, self.observation, receipt), receipt['artifacts'])

    def test_missing_retention_journal_exception_rejects_contradictory_receipts(self):
        actual_shape = dict(schema_version=1, attempt_id='attempt-1', aws_request_id='request-1',
            artifact_prefix=self.request['artifact_prefix'], worker_pid=3, worker_start_ticks=102420,
            status='INCOMPLETE', trace_complete=False, resources_complete=True, archive_complete=False,
            final_workspace_cleanup=False, retained_chunks_complete=False, retained_chunk_count=0,
            sampler_summary={'complete': True, 'samples': 1, 'sampler_pid': 2,
                'clock_domain': 'domain', 'utc_anchor_ns': '123'},
            artifacts=[dict(bucket='bucket', key=self.request['artifact_prefix'] + '/trace/target-process.jsonl',
                bytes=1, sha256='d' * 64)])
        for changes, error in (
                ({'retained_chunk_count': 1}, 'REQUIRED_ARTIFACT_MISSING'),
                ({'retained_chunks_complete': True}, 'REQUIRED_ARTIFACT_MISSING'),
                ({'trace_complete': True}, 'REQUIRED_ARTIFACT_MISSING'),
                ({'archive_complete': True}, 'ARCHIVE_WITHOUT_RETENTION')):
            receipt = copy.deepcopy(actual_shape)
            receipt.update(changes)
            with self.subTest(changes=changes), self.assertRaisesRegex(ValueError, error):
                validate_receipt(self.request, self.observation, receipt)

    def test_ingest_partial_trace_mirrors_retained_bytes_and_records_malformed_proof(self):
        for malformed in (False, True):
            row, index = self.retention_fixture()
            row['artifact_reference'] = json.dumps(row['artifact_reference'])
            receipt = copy.deepcopy(self.receipt)
            receipt.update(status='INCOMPLETE', trace_complete=False, final_workspace_cleanup=False,
                           retained_chunks_complete=True, retained_chunk_count=1)
            journal_key = self.request['artifact_prefix'] + '/trace/retained-chunks.jsonl'
            receipt['artifacts'].append(dict(bucket='bucket', key=journal_key, bytes=1, sha256='b' * 64))
            response = self.response(json.dumps(receipt).encode())
            class Storage:
                def get_object(self, **kwargs): return response
            mirrored_keys = []
            def mirror(root, base, s3, bucket, reference):
                key = reference['key']
                mirrored_keys.append(key)
                path = str(len(mirrored_keys))
                value = ('invalid-json' if malformed else json.dumps(row)) if key == journal_key else (
                    json.dumps(index) if key.endswith('/trace-index.json') else json.dumps(self.sample()))
                (root / path).write_text(value + '\n')
                return dict(path=path, sha256=reference['sha256'])
            with tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                result = ingest(root, self.request, copy.deepcopy(self.observation), root, Storage(), mirror, polls=1)
                audit = json.loads((root / 'helper-capture-join.json').read_text())
            self.assertFalse(audit['trace_complete'])
            self.assertEqual(result['archive_complete'], not malformed)
            self.assertFalse(result['final_workspace_cleanup'])
            self.assertEqual(row['key'] in mirrored_keys, not malformed)
            self.assertEqual(audit['retention_integrity_audit']['complete'], not malformed)


if __name__ == '__main__':
    unittest.main()
