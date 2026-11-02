import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

from reader import OrderedRangeReader, RangeReadError, validate_head_response


class Body:
    def __init__(self, data):
        self.data = data
        self.offset = 0
        self.closed = False

    def read(self, n=-1):
        if n < 0:
            n = len(self.data)
        part = self.data[self.offset:self.offset + n]
        self.offset += len(part)
        return part

    def close(self):
        self.closed = True


class FakeS3:
    def __init__(self, data, *, delay=None, fault=None, retries=1, pool=8, version_id=None):
        self.data = data
        self.delay = delay or (lambda i: 0)
        self.fault = fault
        self.version_id = version_id
        self.meta = SimpleNamespace(config=SimpleNamespace(
            retries={"total_max_attempts": retries}, max_pool_connections=pool))
        self.calls = []
        self.bodies = []
        self.active = 0
        self.max_active = 0
        self.lock = threading.Lock()
        self.completion_order = []
        self.transport_failures = {}

    def get_object(self, **request):
        import re
        m = re.fullmatch(r"bytes=(\d+)-(\d+)", request["Range"])
        start, end = map(int, m.groups())
        index = start // 4
        with self.lock:
            self.active += 1
            self.max_active = max(self.max_active, self.active)
            self.calls.append(request)
        failures = self.transport_failures.get(index, 0)
        if failures:
            self.transport_failures[index] = failures - 1
            from botocore.exceptions import ConnectionClosedError
            raise ConnectionClosedError(endpoint_url="https://s3.test")
        try:
            time.sleep(self.delay(index))
            data = self.data[start:end + 1]
            response = {
                "Body": Body(data), "ContentLength": len(data),
                "ContentRange": f"bytes {start}-{end}/{len(self.data)}",
                "ETag": '"pinned"', "VersionId": self.version_id,
                "ResponseMetadata": {"HTTPStatusCode": 206, "RequestId": f"req-{index}", "RetryAttempts": 0},
            }
            if self.fault:
                self.fault(response, index, start, end)
            self.bodies.append(response["Body"])
            with self.lock:
                self.completion_order.append(index)
            return response
        finally:
            with self.lock:
                self.active -= 1


def reader(s3, *, data=b"abcdefghijk", workers=3, range_bytes=4):
    return OrderedRangeReader(s3, "bucket", "path/object", "356764711652",
                              len(data), '"pinned"', workers=workers, range_bytes=range_bytes)


class OrderedRangeReaderTests(unittest.TestCase):
    def test_transport_recovery_keeps_complete_byte_proof_and_identity(self):
        data = b"abcdefghijk"
        s3 = FakeS3(data, pool=2, version_id="v1")
        s3.transport_failures[0] = 1
        r = OrderedRangeReader(s3, "bucket", "path/object", "356764711652", len(data),
                               '"pinned"', version_id="v1", workers=2, range_bytes=4)
        try:
            self.assertEqual(r.read(64), data)
            r.read(1)
            proof = r.proof()
        finally:
            r.close()
        self.assertEqual(proof["completed_bytes"], len(data))
        self.assertEqual(proof["failed_read_count"], 1)
        attempts = proof["range_request_attempts"]
        self.assertEqual([a["attempt"] for a in attempts if a["range_index"] == 0], [1, 2])
        self.assertEqual(attempts[-1]["outcome"], "SUCCESS")
        self.assertTrue(all(c["IfMatch"] == '"pinned"' and c["ExpectedBucketOwner"] == "356764711652"
                            and c["VersionId"] == "v1" for c in s3.calls))

    def test_transport_retry_exhaustion_is_bounded_to_three(self):
        s3 = FakeS3(b"abcdefgh", pool=2)
        s3.transport_failures[0] = 3
        r = reader(s3, data=b"abcdefgh", workers=2, range_bytes=4)
        try:
            with self.assertRaises(RangeReadError):
                r.read(1)
            self.assertEqual(sum(x["range_index"] == 0 for x in r._range_attempts), 3)
            self.assertEqual(r._failed_read_count, 3)
        finally:
            r.close()

    def test_identity_mismatch_is_never_retried(self):
        s3 = FakeS3(b"abcdefgh", pool=2,
                    fault=lambda response, *_: response.update(ETag='"wrong"'))
        r = reader(s3, data=b"abcdefgh", workers=2, range_bytes=4)
        try:
            with self.assertRaises(RangeReadError):
                r.read(1)
            self.assertEqual(len(s3.calls), 1)
        finally:
            r.close()

    def test_out_of_order_completion_final_short_range_and_request_contract(self):
        data = b"abcdefghijk"
        s3 = FakeS3(data, delay=lambda i: (3 - i) * 0.015, pool=3)
        r = reader(s3, data=data, workers=3)
        try:
            self.assertEqual(r.read(0), b"")
            self.assertEqual(r.read(3), b"abc")
            self.assertEqual(r.read(5), b"defgh")
            self.assertEqual(r.read(100), b"ijk")
            proof = r.proof()
        finally:
            r.close()
        self.assertEqual(s3.completion_order, [2, 1, 0])
        self.assertEqual(s3.max_active, 3)
        self.assertLessEqual(s3.max_active, 3)
        self.assertEqual(proof["status"], "RANGE_GET_OBJECT_COMPLETE_NOT_SINGLE_FULL_GET")
        self.assertEqual(proof["completed_bytes"], len(data))
        self.assertEqual(proof["completed_range_count"], 3)
        self.assertEqual([x["content_range"] for x in proof["ranges"]],
                         ["bytes 0-3/11", "bytes 4-7/11", "bytes 8-10/11"])
        self.assertLessEqual(proof["peak_held_response_bytes"], 3 * 4)
        self.assertEqual(len(s3.calls), 3)
        for call in s3.calls:
            self.assertEqual(call["IfMatch"], '"pinned"')
            self.assertEqual(call["ExpectedBucketOwner"], "356764711652")
            self.assertNotIn("VersionId", call)
        self.assertTrue(all(body.closed for body in s3.bodies))

    def test_exact_boundary_needs_explicit_eof_read_for_proof(self):
        data = b"abcdefgh"
        s3 = FakeS3(data, pool=2)
        r = reader(s3, data=data, workers=2)
        try:
            self.assertEqual(r.read(4), b"abcd")
            self.assertEqual(r.read(4), b"efgh")
            with self.assertRaisesRegex(RangeReadError, "THROUGH_EOF"):
                r.proof()
            self.assertEqual(r.read(1), b"")
            self.assertTrue(r.proof()["eof_observed"])
        finally:
            r.close()

    def test_unbounded_and_negative_reads_refused(self):
        r = reader(FakeS3(b"abcdefghijk", pool=2), workers=2)
        try:
            with self.assertRaisesRegex(ValueError, "UNBOUNDED_READ_REFUSED"):
                r.read(-1)
            with self.assertRaisesRegex(ValueError, "UNBOUNDED_READ_REFUSED"):
                r.read()
            self.assertEqual(r.read(1), b"a")
        finally:
            r.close()

    def test_bad_etag_content_range_retry_and_http_fail_closed(self):
        cases = {
            "etag": lambda x, *_: x.update(ETag='"wrong"'),
            "content_range": lambda x, *_: x.update(ContentRange="bytes 1-4/11"),
            "retry": lambda x, *_: x["ResponseMetadata"].update(RetryAttempts=1),
            "status": lambda x, *_: x["ResponseMetadata"].update(HTTPStatusCode=200),
        }
        for name, fault in cases.items():
            with self.subTest(name=name):
                s3 = FakeS3(b"abcdefghijk", fault=fault, pool=2)
                r = reader(s3, workers=2)
                try:
                    with self.assertRaises(RangeReadError):
                        r.read(1)
                    with self.assertRaises(RangeReadError):
                        r.proof()
                finally:
                    r.close()
                self.assertTrue(all(body.closed for body in s3.bodies))

    def test_sdk_retry_and_pool_policy_are_required(self):
        with self.assertRaisesRegex(ValueError, "TOTAL_MAX_ATTEMPTS"):
            reader(FakeS3(b"abcdefghijk", retries=2, pool=3), workers=3)
        with self.assertRaisesRegex(ValueError, "POOL_BELOW_WORKERS"):
            reader(FakeS3(b"abcdefghijk", retries=1, pool=2), workers=3)
        with self.assertRaisesRegex(ValueError, "BUFFER_BUDGET"):
            OrderedRangeReader(FakeS3(b"abcdefghijk", retries=1, pool=16),
                               "bucket", "path/object", "356764711652", 11,
                               '"pinned"', workers=16, range_bytes=16 * 1024**2)

    def test_version_id_is_pinned_on_each_range(self):
        data = b"abcdefghijk"
        s3 = FakeS3(data, pool=2, version_id="version-7")
        r = OrderedRangeReader(s3, "bucket", "path/object", "356764711652", len(data),
                               '"pinned"', version_id="version-7", workers=2, range_bytes=4)
        try:
            self.assertEqual(r.read(32), data)
            self.assertEqual(r.proof()["version_id"], "version-7")
        finally:
            r.close()
        self.assertTrue(all(call["VersionId"] == "version-7" for call in s3.calls))

    def test_head_response_pins_identity_and_no_retries(self):
        response = {"ContentLength": 11, "ETag": '"pinned"', "VersionId": None,
                    "ResponseMetadata": {"HTTPStatusCode": 200, "RequestId": "head-1", "RetryAttempts": 0}}
        identity = validate_head_response(response, bucket="bucket", key="path/object",
                                          owner="356764711652", expected_bytes=11,
                                          expected_etag='"pinned"')
        self.assertEqual(identity["request_id"], "head-1")
        for changed in ({**response, "ETag": '"changed"'},
                        {**response, "ResponseMetadata": {**response["ResponseMetadata"], "RetryAttempts": 1}}):
            with self.assertRaises(RangeReadError):
                validate_head_response(changed, bucket="bucket", key="path/object",
                                      owner="356764711652", expected_bytes=11,
                                      expected_etag='"pinned"')


if __name__ == "__main__":
    unittest.main(verbosity=2)
