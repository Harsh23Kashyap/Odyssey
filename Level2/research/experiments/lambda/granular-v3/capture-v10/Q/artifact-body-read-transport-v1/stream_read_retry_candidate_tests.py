"""Isolated, no-network tests for complete pinned-object read recovery."""
import ast
import copy
import hashlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from botocore.exceptions import (ClientError, IncompleteReadError,
                                 ReadTimeoutError)
from baseline_remote_archive_candidate_tests import FakeS3
import artifact_body_read_candidate as cache
from operations import ControllerTimings


class RetryPartialTimeoutBody(io.BytesIO):
    def __init__(self, payload, error):
        super().__init__(payload)
        self.error = error
        self.read_count = 0

    def read(self, size=-1):
        self.read_count += 1
        if self.read_count == 1:
            return super().read(min(size, 3))
        raise self.error


class RetryImmediateErrorBody(io.BytesIO):
    def __init__(self, error):
        super().__init__(b'')
        self.error = error

    def read(self, size=-1):
        raise self.error


class RetryCloseErrorBody(io.BytesIO):
    def __init__(self, payload, close_error, read_error=None):
        super().__init__(payload)
        self.close_error = close_error
        self.read_error = read_error

    def read(self, size=-1):
        if self.read_error is not None:
            raise self.read_error
        return super().read(size)

    def close(self):
        already_closed = self.closed
        super().close()
        if not already_closed:
            raise self.close_error


class StreamReadRetryTests(unittest.TestCase):
    def setUp(self):
        self.payload = b'complete immutable object bytes'
        self.s3 = FakeS3()
        self.s3.add('fixture-bucket', 'fixture-key', self.payload)
        obj = self.s3.objects[('fixture-bucket', 'fixture-key')]
        self.ref = {'bucket': 'fixture-bucket', 'key': 'fixture-key',
                    'bytes': len(self.payload), 'sha256': hashlib.sha256(self.payload).hexdigest(),
                    'version_id': 'v1', 'etag': obj['etag']}
        self.s3.put_object = Mock(side_effect=AssertionError('Unexpected write'))
        self.s3.invoke = Mock(side_effect=AssertionError('Unexpected invocation'))

    def tearDown(self):
        self.s3.put_object.assert_not_called()
        self.s3.invoke.assert_not_called()

    def response(self, body):
        return {'ContentLength': len(self.payload), 'VersionId': 'v1',
                'ETag': self.ref['etag'], 'Body': body}

    def timeout(self):
        return ReadTimeoutError(endpoint_url=None, error='fixture read timeout')

    def test_partial_timeout_discards_bytes_and_rechecks_full_object(self):
        failed = RetryPartialTimeoutBody(self.payload, self.timeout())
        success = io.BytesIO(self.payload)
        before = copy.deepcopy(self.ref)
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / 'object.bin'
            def get_response(**kwargs):
                if get.call_count == 1:
                    return self.response(failed)
                self.assertEqual(list(target.parent.glob('.rehydrate-*')), [])
                return self.response(success)
            with patch.object(self.s3, 'get_object', side_effect=get_response) as get, \
                 patch.object(self.s3, 'head_object', wraps=self.s3.head_object) as head, \
                 patch.object(cache.time, 'sleep') as sleep:
                result = cache.verify_remote_reference(self.s3, self.ref, target)
            self.assertEqual(target.read_bytes(), self.payload)
            self.assertEqual(list(target.parent.glob('.rehydrate-*')), [])
        self.assertEqual(self.ref, before)
        self.assertEqual(result['sha256'], self.ref['sha256'])
        self.assertEqual((head.call_count, get.call_count), (2, 2))
        self.assertTrue(all(c.kwargs['VersionId'] == 'v1' for c in get.call_args_list))
        self.assertTrue(all(c.kwargs['IfMatch'] == self.ref['etag'] for c in get.call_args_list))
        sleep.assert_called_once_with(0.2)
        self.assertTrue(failed.closed and success.closed)

    def test_permanent_timeout_stops_after_three_cycles_and_keeps_last_error(self):
        errors = [self.timeout() for _ in range(3)]
        bodies = [RetryPartialTimeoutBody(self.payload, e) for e in errors]
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / 'object.bin'
            with patch.object(self.s3, 'get_object', side_effect=[self.response(b) for b in bodies]) as get, \
                 patch.object(self.s3, 'head_object', wraps=self.s3.head_object) as head, \
                 patch.object(cache.time, 'sleep') as sleep:
                with self.assertRaises(ReadTimeoutError) as caught:
                    cache.verify_remote_reference(self.s3, self.ref, target)
            self.assertIs(caught.exception, errors[-1])
            self.assertFalse(target.exists())
            self.assertEqual(list(target.parent.glob('.rehydrate-*')), [])
        self.assertEqual((head.call_count, get.call_count, sleep.call_count), (3, 3, 2))
        self.assertTrue(all(b.closed for b in bodies))

    def test_deadline_prevents_another_cycle(self):
        error = self.timeout()
        body = RetryImmediateErrorBody(error)
        with patch.object(self.s3, 'get_object', return_value=self.response(body)) as get, \
             patch.object(cache.time, 'monotonic', side_effect=[0, 181]), \
             patch.object(cache.time, 'sleep') as sleep:
            with self.assertRaises(ReadTimeoutError) as caught:
                cache.verify_remote_reference(self.s3, self.ref)
        self.assertIs(caught.exception, error)
        self.assertEqual(get.call_count, 1)
        sleep.assert_not_called()
        self.assertTrue(body.closed)

    def test_backoff_is_clamped_and_expired_start_is_refused(self):
        error = self.timeout()
        body = RetryImmediateErrorBody(error)
        with patch.object(self.s3, 'get_object', return_value=self.response(body)) as get, \
             patch.object(cache.time, 'monotonic', side_effect=[0, 179.95, 180]), \
             patch.object(cache.time, 'sleep') as sleep:
            with self.assertRaises(ReadTimeoutError) as caught:
                cache.verify_remote_reference(self.s3, self.ref)
        self.assertIs(caught.exception, error)
        self.assertEqual(get.call_count, 1)
        self.assertAlmostEqual(sleep.call_args.args[0], 0.05)

    def test_authorization_error_is_not_retried(self):
        error = ClientError({'Error': {'Code': 'AccessDenied', 'Message': 'denied'}}, 'GetObject')
        with patch.object(self.s3, 'get_object', side_effect=error) as get, \
             patch.object(cache.time, 'sleep') as sleep:
            with self.assertRaises(ClientError) as caught:
                cache.verify_remote_reference(self.s3, self.ref)
        self.assertIs(caught.exception, error)
        self.assertEqual(get.call_count, 1)
        sleep.assert_not_called()

    def test_incomplete_read_integrity_error_is_not_retried(self):
        error = IncompleteReadError(actual_bytes=2, expected_bytes=len(self.payload))
        body = RetryImmediateErrorBody(error)
        with patch.object(self.s3, 'get_object', return_value=self.response(body)) as get, \
             patch.object(cache.time, 'sleep') as sleep:
            with self.assertRaises(IncompleteReadError):
                cache.verify_remote_reference(self.s3, self.ref)
        self.assertEqual(get.call_count, 1)
        sleep.assert_not_called()
        self.assertTrue(body.closed)

    def test_hash_mismatch_is_not_retried_or_published(self):
        corrupted = io.BytesIO(b'x' * len(self.payload))
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / 'object.bin'
            with patch.object(self.s3, 'get_object', return_value=self.response(corrupted)) as get, \
                 patch.object(cache.time, 'sleep') as sleep:
                with self.assertRaisesRegex(ValueError, 'REMOTE_FULL_BYTES_MISMATCH'):
                    cache.verify_remote_reference(self.s3, self.ref, target)
            self.assertFalse(target.exists())
            self.assertEqual(list(target.parent.glob('.rehydrate-*')), [])
        self.assertEqual(get.call_count, 1)
        sleep.assert_not_called()
        self.assertTrue(corrupted.closed)

    def test_version_change_after_timeout_fails_without_fallback(self):
        first = RetryImmediateErrorBody(self.timeout())
        head = {'ContentLength': len(self.payload), 'VersionId': 'v1', 'ETag': self.ref['etag']}
        with patch.object(self.s3, 'get_object', return_value=self.response(first)) as get, \
             patch.object(self.s3, 'head_object', side_effect=[head, {**head, 'VersionId': 'v2'}]) as heads, \
             patch.object(cache.time, 'sleep'):
            with self.assertRaisesRegex(ValueError, 'REMOTE_HEAD_VERSION_MISMATCH'):
                cache.verify_remote_reference(self.s3, self.ref)
        self.assertEqual((heads.call_count, get.call_count), (2, 1))

    def test_close_timeout_cannot_mask_integrity_failure_or_trigger_retry(self):
        body = RetryCloseErrorBody(b'x' * len(self.payload), self.timeout())
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / 'object.bin'
            with patch.object(self.s3, 'get_object', return_value=self.response(body)) as get, \
                 patch.object(cache.time, 'sleep') as sleep:
                with self.assertRaisesRegex(ValueError, 'REMOTE_FULL_BYTES_MISMATCH'):
                    cache.verify_remote_reference(self.s3, self.ref, target)
            self.assertFalse(target.exists())
            self.assertEqual(list(target.parent.glob('.rehydrate-*')), [])
        self.assertTrue(body.closed)
        self.assertEqual(get.call_count, 1)
        sleep.assert_not_called()

    def test_primary_read_error_survives_a_second_close_error(self):
        primary = self.timeout()
        secondary = self.timeout()
        body = RetryCloseErrorBody(self.payload, secondary, read_error=primary)
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / 'object.bin'
            with patch.object(self.s3, 'get_object', return_value=self.response(body)) as get, \
                 patch.object(cache.time, 'monotonic', side_effect=[0, 181]), \
                 patch.object(cache.time, 'sleep') as sleep:
                with self.assertRaises(ReadTimeoutError) as caught:
                    cache.verify_remote_reference(self.s3, self.ref, target)
            self.assertIs(caught.exception, primary)
            self.assertEqual(list(target.parent.glob('.rehydrate-*')), [])
            self.assertFalse(target.exists())
        self.assertEqual(get.call_count, 1)
        sleep.assert_not_called()

    def test_filesystem_cleanup_failure_stops_read_retries(self):
        body = RetryImmediateErrorBody(self.timeout())
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / 'object.bin'
            with patch.object(self.s3, 'get_object', return_value=self.response(body)) as get, \
                 patch.object(Path, 'unlink', side_effect=OSError('fixture cleanup failure')), \
                 patch.object(cache.time, 'sleep') as sleep:
                with self.assertRaisesRegex(OSError, 'fixture cleanup failure'):
                    cache.verify_remote_reference(self.s3, self.ref, target)
            self.assertFalse(target.exists())
            self.assertEqual(len(list(target.parent.glob('.rehydrate-*'))), 1)
        self.assertEqual(get.call_count, 1)
        sleep.assert_not_called()

    def test_retry_diagnostics_use_only_whitelisted_base_type(self):
        private = 'private-selector-must-stay-out-of-diagnostics'
        subtype = type('PrivateLocatorTimeout', (ReadTimeoutError,), {})
        first = RetryImmediateErrorBody(subtype(endpoint_url=private, error=private))
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            with ControllerTimings(base, 'public-fixture-attempt').activate(), \
                 patch.object(self.s3, 'get_object', side_effect=[self.response(first), self.response(io.BytesIO(self.payload))]), \
                 patch.object(cache.time, 'sleep'):
                cache.verify_remote_reference(self.s3, self.ref)
            events = '\n'.join(p.read_text() for p in base.rglob('events.jsonl'))
        self.assertIn('remote_object_read_retry_ReadTimeoutError', events)
        self.assertNotIn(private, events)
        self.assertNotIn('PrivateLocatorTimeout', events)

    def test_other_module_bodies_are_unchanged(self):
        base = Path(__file__).resolve().parent
        old = ast.parse((base / 'remote_archive_before.py').read_bytes())
        new = ast.parse((base / 'artifact_body_read_candidate.py').read_bytes())
        added_names = {'_OBJECT_READ_MAX_CYCLES', '_OBJECT_READ_RETRY_START_WINDOW_SECONDS',
                       '_OBJECT_READ_BACKOFF_SECONDS'}
        nodes = []
        for node in new.body:
            if isinstance(node, ast.FunctionDef) and node.name in ('verify_remote_reference', '_object_read_transient_kind'):
                continue
            if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id in added_names for t in node.targets):
                continue
            if isinstance(node, ast.FunctionDef) and node.name == '_verify_remote_reference_once':
                node.name = 'verify_remote_reference'
                node.body = [item for item in node.body if not (
                    isinstance(item, ast.Assign) and any(isinstance(t, ast.Name)
                    and t.id == 'primary_error' for t in item.targets))]
                outer = [item for item in node.body if isinstance(item, ast.Try) and item.finalbody]
                self.assertEqual(len(outer), 1)
                self.assertEqual(len(outer[0].handlers), 1)
                self.assertEqual(outer[0].handlers[0].type.id, 'BaseException')
                outer[0].handlers = []
                outer[0].finalbody = [ast.Pass()]
            nodes.append(node)
        new.body = nodes
        original = next(node for node in old.body if isinstance(node, ast.FunctionDef)
                        and node.name == 'verify_remote_reference')
        original_outer = [item for item in original.body if isinstance(item, ast.Try) and item.finalbody]
        self.assertEqual(len(original_outer), 1)
        original_outer[0].finalbody = [ast.Pass()]
        self.assertEqual(ast.dump(old, include_attributes=False), ast.dump(new, include_attributes=False))


if __name__ == '__main__':
    unittest.main()
