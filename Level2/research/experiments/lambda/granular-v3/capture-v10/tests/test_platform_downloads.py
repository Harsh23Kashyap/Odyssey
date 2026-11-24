import io
import threading
import unittest
import sys
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'python'))
from platform_downloads import download_page


class DownloadPageTests(unittest.TestCase):
    def test_parallel_reads_are_bounded_and_yield_original_order_and_metadata(self):
        release = threading.Event()
        eight_started = threading.Event()
        lock = threading.Lock()
        calls, bodies = [], []

        class Body(io.BytesIO):
            def __init__(self, key):
                super().__init__(key.encode())
                self.key = key

            def read(self):
                if self.key == '0' and not release.wait(5):
                    raise RuntimeError('test release missing')
                return super().read()

        class S3:
            def get_object(self, *, Bucket, Key):
                with lock:
                    calls.append((Bucket, Key))
                    body = Body(Key)
                    bodies.append(body)
                    if len(calls) == 8:
                        eight_started.set()
                return {'Body': body, 'VersionId': 'version-' + Key,
                        'Metadata': {'sha256': 'metadata-' + Key},
                        'ResponseMetadata': {'RequestId': 'request-' + Key}}

        items = [{'Key': str(i)} for i in range(40)]
        stream = download_page(S3(), 'bucket', items)
        with ThreadPoolExecutor(max_workers=1) as consumer:
            first = consumer.submit(next, stream)
            try:
                self.assertTrue(eight_started.wait(3))
                with lock:
                    self.assertEqual(len(calls), 8)
            finally:
                release.set()
            rows = [first.result(timeout=3), *stream]
        self.assertEqual([item for item, _, _ in rows], items)
        self.assertEqual([data for _, _, data in rows], [str(i).encode() for i in range(40)])
        self.assertEqual(len(set(calls)), 40)
        self.assertTrue(all(body.closed for body in bodies))
        for item, response, _ in rows:
            key = item['Key']
            self.assertEqual(response['VersionId'], 'version-' + key)
            self.assertEqual(response['Metadata'], {'sha256': 'metadata-' + key})
            self.assertEqual(response['ResponseMetadata'], {'RequestId': 'request-' + key})

    def test_body_failure_is_propagated_without_retry_and_closes_streams(self):
        calls, bodies = [], []

        class Body(io.BytesIO):
            def __init__(self, key):
                super().__init__(b'data')
                self.key = key

            def read(self):
                if self.key == '1':
                    raise OSError('body interrupted')
                return super().read()

        class S3:
            def get_object(self, *, Bucket, Key):
                calls.append(Key)
                body = Body(Key)
                bodies.append(body)
                return {'Body': body}

        with self.assertRaisesRegex(OSError, 'body interrupted'):
            list(download_page(S3(), 'bucket', [{'Key': str(i)} for i in range(40)]))
        self.assertEqual(len(calls), len(set(calls)))
        self.assertLessEqual(len(calls), 9)
        self.assertTrue(all(body.closed for body in bodies))

    def test_consumer_close_does_not_fetch_the_rest_of_the_page(self):
        calls, bodies = [], []

        class S3:
            def get_object(self, *, Bucket, Key):
                calls.append(Key)
                body = io.BytesIO(Key.encode())
                bodies.append(body)
                return {'Body': body}

        stream = download_page(S3(), 'bucket', [{'Key': str(i)} for i in range(40)])
        self.assertEqual(next(stream)[0]['Key'], '0')
        stream.close()
        self.assertLessEqual(len(calls), 8)
        self.assertGreaterEqual(len(calls), 1)
        self.assertTrue(all(body.closed for body in bodies))

    def test_listed_identity_is_bound_to_get_and_verified(self):
        class S3:
            def get_object(self, **kwargs):
                self.request = kwargs
                self.body = io.BytesIO(b'exact')
                return {'Body': self.body, 'ETag': 'etag', 'VersionId': 'v1'}
        client = S3()
        item = {'Key': 'key', 'ETag': 'etag', 'VersionId': 'v1'}
        self.assertEqual(list(download_page(client, 'bucket', [item]))[0][2], b'exact')
        self.assertEqual(client.request, {'Bucket': 'bucket', 'Key': 'key',
                                         'IfMatch': 'etag', 'VersionId': 'v1'})
        for field, expected in [('ETag', 'other'), ('VersionId', 'other')]:
            with self.assertRaisesRegex(ValueError, 'LISTED_OBJECT_'):
                list(download_page(client, 'bucket', [{**item, field: expected}]))
            self.assertTrue(client.body.closed)

    def test_empty_page_and_invalid_parallelism(self):
        class S3:
            def get_object(self, **kwargs):
                raise AssertionError('empty page must not fetch')

        self.assertEqual(list(download_page(S3(), 'bucket', [])), [])
        for workers in (True, 0, 9, -1, 1.5):
            with self.assertRaisesRegex(ValueError, 'WORKER_LIMIT'):
                list(download_page(S3(), 'bucket', [], workers=workers))


if __name__ == '__main__':
    unittest.main()
