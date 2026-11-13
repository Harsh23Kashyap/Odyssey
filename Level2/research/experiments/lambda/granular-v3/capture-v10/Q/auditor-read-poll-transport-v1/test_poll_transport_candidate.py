import importlib.util
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

BASE = Path(__file__).resolve().parent
CAP = BASE.parents[1]
sys.path.insert(0, str(CAP / 'python'))
spec = importlib.util.spec_from_file_location('archive_auditor_session', BASE / 'archive_auditor_session_candidate.py')
client = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = client
spec.loader.exec_module(client)
from botocore.exceptions import ClientError, ConnectionClosedError, IncompleteReadError, NoCredentialsError, ReadTimeoutError


class Clock:
    def __init__(self): self.now = 0; self.delays = []
    def __call__(self): return self.now
    def sleep(self, delay): self.delays.append(delay); self.now += delay


class SequenceS3:
    def __init__(self, items): self.items = list(items); self.calls = 0
    def get_object(self, **kwargs):
        self.calls += 1
        item = self.items.pop(0)
        if isinstance(item, BaseException): raise item
        return item


def response(raw=b'{"ok":true}', **kwargs):
    return {'Body': io.BytesIO(raw), 'ContentLength': len(raw), **kwargs}


def fixture(items):
    obj = object.__new__(client.SessionClient)
    obj.s3 = SequenceS3(items); obj.binding = {'bucket': 'fixture', 'session_prefix': 'fixture'}
    obj.clock = Clock(); obj.sleep = obj.clock.sleep
    return obj


class PollTransportTests(unittest.TestCase):
    def test_connection_failure_then_valid_full_object(self):
        good = response(); obj = fixture([ConnectionClosedError(endpoint_url='https://fixture.invalid'), good])
        result = obj._get_poll_json('fixture-key', deadline=10)
        self.assertTrue(result['ok']); self.assertEqual(obj.s3.calls, 2)
        self.assertEqual(obj.clock.delays, [client.POLL_SECONDS])
        self.assertTrue(good['Body'].closed)
        self.assertEqual(result['_full_get']['bytes'], 11)

    def test_direct_get_still_fails_after_one_call(self):
        error = ConnectionClosedError(endpoint_url='https://fixture.invalid')
        obj = fixture([error, response()])
        with self.assertRaises(client.SessionAuditError) as caught: obj._get_json('fixture-key')
        self.assertIs(caught.exception.__cause__, error); self.assertEqual(obj.s3.calls, 1)

    def test_three_transport_failures_stop_without_absence_or_fourth_read(self):
        errors = [ConnectionClosedError(endpoint_url='https://fixture.invalid') for _ in range(3)]
        obj = fixture([*errors, response()])
        with self.assertRaises(client.SessionAuditError) as caught:
            obj._get_poll_json('fixture-key', deadline=10, allow_missing=True)
        self.assertIs(caught.exception.__cause__, errors[-1]); self.assertEqual(obj.s3.calls, 3)
        self.assertEqual(len(obj.clock.delays), 2)

    def test_stream_failure_closes_first_body_before_new_full_get(self):
        class BrokenBody(io.BytesIO):
            reads = 0
            def read(self, *args):
                self.reads += 1
                if self.reads == 1: return b'{"discarded_partial":'
                raise ReadTimeoutError(endpoint_url='https://fixture.invalid')
        broken = BrokenBody(); good = response(); obj = fixture([{'Body': broken}, good])
        self.assertTrue(obj._get_poll_json('fixture-key', deadline=10)['ok'])
        self.assertTrue(broken.closed); self.assertTrue(good['Body'].closed)
        self.assertEqual(obj.s3.calls, 2)

    def test_expired_deadline_performs_no_get(self):
        obj = fixture([response()])
        with self.assertRaises(client.SessionAuditError): obj._get_poll_json('fixture-key', deadline=0)
        self.assertEqual(obj.s3.calls, 0)

    def test_deadline_during_failed_request_does_not_sleep_or_retry(self):
        error = ConnectionClosedError(endpoint_url='https://fixture.invalid'); obj = fixture([])
        def fail(**kwargs): obj.s3.calls += 1; obj.clock.now = 1; raise error
        obj.s3.get_object = fail
        with self.assertRaises(client.SessionAuditError) as caught:
            obj._get_poll_json('fixture-key', deadline=1)
        self.assertIs(caught.exception.__cause__, error)
        self.assertEqual(obj.s3.calls, 1); self.assertEqual(obj.clock.delays, [])

    def test_short_remaining_deadline_prevents_second_get(self):
        error = ConnectionClosedError(endpoint_url='https://fixture.invalid')
        obj = fixture([error, response()])
        with self.assertRaises(client.SessionAuditError) as caught: obj._get_poll_json('fixture-key', deadline=0.1)
        self.assertIs(caught.exception.__cause__, error)
        self.assertEqual(obj.s3.calls, 1); self.assertEqual(obj.clock.delays, [0.1])

    def test_auth_and_structural_errors_never_retry(self):
        error = ClientError({'Error': {'Code': 'AccessDenied'}, 'ResponseMetadata': {'HTTPStatusCode': 403}}, 'GetObject')
        for bad in (error, response(b'not json'), response(ContentLength=999), {'Body': None}):
            with self.subTest(bad_type=type(bad).__name__):
                obj = fixture([bad, response()])
                with self.assertRaises(client.SessionAuditError): obj._get_poll_json('fixture-key', deadline=10)
                self.assertEqual(obj.s3.calls, 1); self.assertEqual(obj.clock.delays, [])

    def test_explicit_missing_remains_single_read_and_none(self):
        error = ClientError({'Error': {'Code': 'NoSuchKey'}, 'ResponseMetadata': {'HTTPStatusCode': 404}}, 'GetObject')
        obj = fixture([error]); self.assertIsNone(obj._get_poll_json('fixture-key', deadline=10, allow_missing=True))
        self.assertEqual(obj.s3.calls, 1); self.assertEqual(obj.clock.delays, [])

    def test_credentials_and_incomplete_length_errors_do_not_retry(self):
        for error in (NoCredentialsError(), IncompleteReadError(actual_bytes=3, expected_bytes=11)):
            obj = fixture([error, response()])
            with self.assertRaises(client.SessionAuditError) as caught:
                obj._get_poll_json('fixture-key', deadline=10)
            self.assertIs(caught.exception.__cause__, error)
            self.assertEqual(obj.s3.calls, 1); self.assertEqual(obj.clock.delays, [])

    def test_stream_incomplete_length_is_not_a_transport_retry(self):
        class ShortBody(io.BytesIO):
            def read(self, *args): raise IncompleteReadError(actual_bytes=3, expected_bytes=11)
        body = ShortBody(); obj = fixture([{'Body': body}, response()])
        with self.assertRaises(IncompleteReadError): obj._get_poll_json('fixture-key', deadline=10)
        self.assertTrue(body.closed); self.assertEqual(obj.s3.calls, 1)

    def test_size_cap_is_not_retried_and_body_is_closed(self):
        bad = response(); obj = fixture([bad, response()])
        with self.assertRaises(client.SessionAuditError) as caught:
            obj._get_poll_json('fixture-key', deadline=10, max_bytes=4)
        self.assertEqual(str(caught.exception), 'SESSION_OBJECT_SIZE_CAP')
        self.assertTrue(bad['Body'].closed); self.assertEqual(obj.s3.calls, 1)

    def test_actual_result_and_end_poll_recover_only_read_transport(self):
        sid = '00000000-0000-0000-0000-000000000001'
        missing = ClientError({'Error': {'Code': 'NoSuchKey'}}, 'GetObject')
        end = response(json.dumps({'session_id': sid, 'next_job_number': 0}).encode())
        obj = fixture([ConnectionClosedError(endpoint_url='https://fixture.invalid'), missing,
                       ReadTimeoutError(endpoint_url='https://fixture.invalid'), end])
        self.assertIsNone(obj._proof_for_assignment({'session_id': sid, 'job_number': 0}, {}, 10))
        self.assertEqual(obj.s3.calls, 4); self.assertEqual(obj.clock.delays, [0.2, 0.2])

    def test_end_identity_failure_still_stops_without_retry(self):
        sid = '00000000-0000-0000-0000-000000000001'
        missing = ClientError({'Error': {'Code': 'NoSuchKey'}}, 'GetObject')
        obj = fixture([missing, response(b'{"session_id":"wrong","next_job_number":0}')])
        with self.assertRaises(client.SessionAuditError) as caught:
            obj._proof_for_assignment({'session_id': sid, 'job_number': 0}, {}, 10)
        self.assertEqual(str(caught.exception), 'SESSION_END_BINDING_MISMATCH')
        self.assertEqual(obj.s3.calls, 2)

    def test_retry_diagnostics_record_types_without_object_identity(self):
        from operations import ControllerTimings
        with tempfile.TemporaryDirectory() as directory:
            timer = ControllerTimings(directory, 'fixture-attempt')
            class SecretLookingSubclass(ConnectionClosedError): pass
            obj = fixture([SecretLookingSubclass(endpoint_url='https://fixture.invalid'), response()])
            obj.sealed_mode = True
            with timer.activate(): obj._get_poll_json('private-object-key', deadline=10)
            text = timer.path.read_text()
            self.assertIn('auditor_poll_transport_retry_ConnectionClosedError', text)
            self.assertNotIn('private-object-key', text); self.assertNotIn('fixture.invalid', text)
            self.assertNotIn('SecretLookingSubclass', text)
            events = [json.loads(line) for line in text.splitlines()]
            self.assertTrue(any(x.get('name') == 'auditor_poll_readonly_get' and x.get('status') == 'FAILED' for x in events))


if __name__ == '__main__':
    suite = unittest.TestLoader().loadTestsFromTestCase(PollTransportTests)
    suite.addTests(unittest.TestLoader().discover(str(CAP / 'tests'), pattern='test_archive_auditor_session.py'))
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    raise SystemExit(not result.wasSuccessful())
