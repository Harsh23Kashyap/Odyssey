"""Synthetic transfer fixtures only: no AWS, campaign invocation, or reserve access."""
from pathlib import Path
import hashlib, importlib.util, json, struct, sys, tempfile, threading, time, unittest
from unittest.mock import patch
import operations as CANDIDATE
PREFIX = 'campaigns/synthetic/auxiliary/CELL/ATTEMPT/'

def trace(sequence):
    return b'GTRACE3\0' + struct.pack('<22Q', sequence, *([0] * 21))

class Body:
    def __init__(self, client, data, delay):
        self.client, self.data, self.delay = client, data, delay
        self.started = False
        self.closed = False
    def read(self, size):
        if not self.started:
            self.started = True
            time.sleep(self.delay)
        data, self.data = self.data[:size], self.data[size:]
        return data
    def close(self):
        if not self.closed:
            self.closed = True
            with self.client.lock:
                self.client.active -= 1

class S3:
    def __init__(self, payloads, *, bad_sha=(), bad_size=(), get_fail=(), page_size=1000):
        self.payloads = payloads
        self.bad_sha, self.bad_size, self.get_fail = set(bad_sha), set(bad_size), set(get_fail)
        self.page_size = page_size
        self.lock = threading.Lock()
        self.active = self.maximum = 0
        self.gets = []
    def list_objects_v2(self, **args):
        keys = sorted(self.payloads)
        offset = int(args.get('ContinuationToken', '0'))
        limit = min(args['MaxKeys'], self.page_size)
        selected = keys[offset:offset+limit]
        rows = [{'Key': key, 'Size': len(self.payloads[key]) - (1 if key in self.bad_size else 0)} for key in selected]
        more = offset+len(selected) < len(keys)
        return {'Contents': rows, 'IsTruncated': more, **({'NextContinuationToken': str(offset+len(selected))} if more else {})}
    def get_object(self, *, Bucket, Key):
        with self.lock:
            self.gets.append(Key)
            if Key in self.get_fail:
                raise OSError('synthetic GET failure')
            self.active += 1
            self.maximum = max(self.maximum, self.active)
        payload = self.payloads[Key]
        sha = '0'*64 if Key in self.bad_sha else hashlib.sha256(payload).hexdigest()
        return {'Body': Body(self, payload, .04 if Key.endswith('00000000.gtrace') else .005), 'Metadata': {'sha256': sha}, 'ETag': 'synthetic', 'VersionId': 'synthetic-v1'}

class CandidateChecks(unittest.TestCase):
    def run_salvage(self, module, client, **limits):
        with tempfile.TemporaryDirectory(prefix='SYNTHETIC_ONLY_salvage_') as temp:
            root = Path(temp)
            base = root/'evidence/attempt'
            base.mkdir(parents=True)
            result = module.salvage_attempt_artifacts(root, {'aws': {'bucket': 'synthetic-bucket', 'artifact_prefix': 'campaigns/synthetic'}}, client, base, {'artifact_bucket': 'synthetic-bucket', 'artifact_prefix': PREFIX, 'block': 'auxiliary', 'cell_id': 'CELL', 'attempt_id': 'ATTEMPT'}, **limits)
            self.assertFalse(result['benchmark_eligible'])
            self.assertFalse(result['trace_complete'])
            self.assertFalse(result['archive_complete'])
            self.assertEqual(client.active, 0)
            self.assertFalse(list(base.rglob('.download-*')))
            described = {(root/artifact['path']).resolve() for artifact in result['artifacts']}
            actual = {path.resolve() for path in base.glob('orphan-salvage/*/objects/*')}
            self.assertEqual(actual, described, 'Every committed object must have an artifact record')
            for artifact in result['artifacts']:
                data = (root/artifact['path']).read_bytes()
                self.assertEqual(hashlib.sha256(data).hexdigest(), artifact['sha256'])
                self.assertEqual(len(data), artifact['bytes'])
                self.assertFalse(artifact['trace_complete'])
            proof = json.loads((root/result['salvage_record_path']).read_text())
            self.assertEqual(proof['artifacts'], result['artifacts'])
            for artifact in result['artifacts']:
                artifact.pop('path')
            result.pop('salvage_record_path')
            return result
    def payloads(self, count=5):
        return {PREFIX+f'trace/chunk-{i:08d}.gtrace': trace(i) for i in range(count)}
    def capture(self, payloads, **options):
        limits = options.pop('limits', {})
        client = S3(payloads, **options)
        result = self.run_salvage(CANDIDATE, client, **limits)
        self.assertLessEqual(client.maximum, 2)
        return client, result
    def test_parallel_downloads_preserve_order_and_all_bytes(self):
        client, result = self.capture(self.payloads())
        self.assertEqual(client.maximum, 2)
        self.assertTrue(result['listing_complete'])
        self.assertEqual(result['downloaded_bytes'], 5*len(trace(0)))
        self.assertEqual([a['partial_chunk']['largest_durable_sequence'] for a in result['artifacts']], list(range(5)))
    def test_duplicate_content_atomic_link(self):
        data = {PREFIX+f'trace/chunk-{i:08d}.gtrace': trace(7) for i in range(6)}
        _, result = self.capture(data)
        self.assertEqual(len(result['artifacts']), 6)
        self.assertEqual(result['downloaded_bytes'], 6*len(trace(0)))
        self.assertEqual(result['errors'], [])
    def test_sha_failure_stays_incomplete_and_other_objects_preserved(self):
        data = self.payloads()
        _, result = self.capture(data, bad_sha=[sorted(data)[1]])
        self.assertEqual(len(result['artifacts']), 4)
        self.assertEqual(len(result['errors']), 1)
        self.assertIn('SALVAGE_DECLARED_SHA_MISMATCH', result['errors'][0]['message'])
    def test_oversize_body_rejected(self):
        data = self.payloads()
        _, result = self.capture(data, bad_size=[sorted(data)[1]])
        self.assertEqual(len(result['artifacts']), 4)
        self.assertEqual(len(result['errors']), 1)
        self.assertIn('SALVAGE_OBJECT_SIZE_OR_CAP_CHANGED', result['errors'][0]['message'])
    def test_failed_reservation_does_not_consume_byte_cap(self):
        data = self.payloads(2)
        _, result = self.capture(data, bad_sha=[sorted(data)[0]], limits={'max_bytes': len(trace(0))})
        self.assertEqual(len(result['artifacts']), 1)
        self.assertEqual(result['artifacts'][0]['partial_chunk']['largest_durable_sequence'], 1)
    def test_byte_cap_stops_before_extra_get(self):
        client, result = self.capture(self.payloads(), limits={'max_bytes': 2*len(trace(0))})
        self.assertEqual(len(client.gets), 2)
        self.assertEqual(result['downloaded_bytes'], 2*len(trace(0)))
        self.assertFalse(result['listing_complete'])
        self.assertEqual(result['errors'][-1]['error'], 'SALVAGE_CAP_REACHED')
    def test_object_cap_and_page_limit(self):
        for limits in ({'max_objects': 2}, {'max_pages': 1}):
            with self.subTest(limits=limits):
                client, result = self.capture(self.payloads(), page_size=2, limits=limits)
                self.assertEqual(len(client.gets), 2)
                self.assertEqual(len(result['artifacts']), 2)
                self.assertFalse(result['listing_complete'])
    def test_get_failure_preserves_other_objects(self):
        data = self.payloads()
        client, result = self.capture(data, get_fail=[sorted(data)[1]])
        self.assertEqual(len(client.gets), 5)
        self.assertEqual(len(result['artifacts']), 4)
        self.assertEqual(len(result['errors']), 1)
    def test_body_close_failure_is_recorded_and_temporaries_removed(self):
        original_close = Body.close
        def failing_close(body):
            original_close(body)
            raise OSError('synthetic close failure')
        with patch.object(Body, 'close', failing_close):
            result = self.run_salvage(CANDIDATE, S3(self.payloads(2)))
        self.assertEqual(len(result['errors']), 2)
        self.assertEqual(len(result['artifacts']), 2)
        self.assertEqual(result['downloaded_bytes'], 2*len(trace(0)))
        self.assertTrue(all('synthetic close failure' in e['message'] for e in result['errors']))

    def test_close_failure_still_consumes_successful_byte_budget(self):
        original_close = Body.close
        def failing_close(body):
            original_close(body)
            raise OSError('synthetic close failure')
        client = S3(self.payloads(2))
        with patch.object(Body, 'close', failing_close):
            result = self.run_salvage(CANDIDATE, client, max_bytes=len(trace(0)))
        self.assertEqual(len(client.gets), 1)
        self.assertEqual(result['downloaded_bytes'], len(trace(0)))
        self.assertEqual(result['errors'][-1]['error'], 'SALVAGE_CAP_REACHED')

    def test_worker_cannot_get_before_submission_registration_completes(self):
        from concurrent.futures import ThreadPoolExecutor as RealPool
        client = S3(self.payloads(1))
        outer = self
        class ObservePool(RealPool):
            def submit(self, fn, *args, **kwargs):
                future = super().submit(fn, *args, **kwargs)
                time.sleep(.02)
                outer.assertEqual(client.gets, [])
                return future
        with patch('concurrent.futures.ThreadPoolExecutor', ObservePool):
            self.run_salvage(CANDIDATE, client)
        self.assertEqual(len(client.gets), 1)

    def test_submission_failure_after_worker_start_never_gets(self):
        from concurrent.futures import ThreadPoolExecutor as RealPool
        client = S3(self.payloads(1))
        class FailPool(RealPool):
            def submit(self, fn, *args, **kwargs):
                super().submit(fn, *args, **kwargs)
                time.sleep(.01)
                raise RuntimeError('synthetic submit failure')
        with patch('concurrent.futures.ThreadPoolExecutor', FailPool):
            result = self.run_salvage(CANDIDATE, client)
        self.assertEqual(client.gets, [])
        self.assertIn('synthetic submit failure', result['errors'][0]['message'])

    def test_disk_guard_performs_no_get(self):
        client = S3(self.payloads())
        with patch.object(CANDIDATE.shutil, 'disk_usage', return_value=type('Usage', (), {'free': 2*1024**3})()):
            result = self.run_salvage(CANDIDATE, client)
        self.assertEqual(client.gets, [])
        self.assertEqual(result['errors'][0]['error'], 'SALVAGE_LOCAL_DISK_GUARD')
    def test_outside_original_prefix_rejected(self):
        with tempfile.TemporaryDirectory(prefix='SYNTHETIC_ONLY_scope_') as temp:
            root=Path(temp)
            with self.assertRaisesRegex(ValueError, 'SALVAGE_PREFIX_OUTSIDE_ORIGINAL_ATTEMPT'):
                CANDIDATE.salvage_attempt_artifacts(root, {'aws': {'bucket': 'synthetic-bucket', 'artifact_prefix': 'campaigns/synthetic'}}, S3({}), root, {'artifact_bucket': 'synthetic-bucket', 'artifact_prefix': 'other/auxiliary/CELL/ATTEMPT', 'block': 'auxiliary', 'cell_id': 'CELL', 'attempt_id': 'ATTEMPT'})

if __name__ == '__main__':
    unittest.main(verbosity=2)
