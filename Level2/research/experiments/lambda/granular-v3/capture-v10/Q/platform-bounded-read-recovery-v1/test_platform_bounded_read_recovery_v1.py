import io
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from platform_bounded_read_recovery_v1 import (  # noqa: E402
    BoundedReadRefused,
    BoundedS3ReadProxy,
    MAX_OBJECT_BYTES,
    PREFETCH_WINDOW,
    reserve_ledger_is_empty_by_metadata,
)


class FakeS3:
    def __init__(self, keys=(), *, delay=0.01, transient_count=0, fail=False,
                 body_override=None):
        self.keys = list(keys)
        self.delay = delay
        self.transient_count = transient_count
        self.fail = fail
        self.body_override = body_override
        self.lock = threading.Lock()
        self.active = 0
        self.max_active = 0
        self.calls = {}
        self.list_calls = []
        self.response_metadata = {"HTTPStatusCode": 200, "RequestId": "fake-request"}

    def list_objects_v2(self, **kwargs):
        self.list_calls.append(dict(kwargs))
        return {
            "ResponseMetadata": dict(self.response_metadata),
            "IsTruncated": False,
            "Contents": [{"Key": key, "Size": len(key)} for key in self.keys],
            "Name": "bounded-test-bucket",
        }

    def get_object(self, **kwargs):
        key = kwargs["Key"]
        with self.lock:
            self.active += 1
            self.max_active = max(self.max_active, self.active)
            call = self.calls.get(key, 0) + 1
            self.calls[key] = call
        try:
            time.sleep(self.delay)
            if self.fail:
                raise ValueError("permanent fake failure")
            if call <= self.transient_count:
                raise type("EndpointConnectionError", (Exception,), {})("transient fake failure")
            body = self.body_override if self.body_override is not None else key.encode("utf-8")
            return {
                "Body": io.BytesIO(body),
                "ContentLength": len(body),
                "ContentType": "application/octet-stream",
                "Metadata": {"sha256": "example-metadata"},
                "VersionId": "version-123",
                "ETag": '"etag-123"',
                "ResponseMetadata": dict(self.response_metadata),
            }
        finally:
            with self.lock:
                self.active -= 1


class BoundedReadProxyTests(unittest.TestCase):
    def make_proxy(self, client, *, prefixes=None, sleep=lambda _seconds: None):
        return BoundedS3ReadProxy(
            client,
            bucket="campaign-bucket",
            global_prefixes={"campaigns/camp-1/platform-raw/"},
            attempt_prefixes=prefixes or {"campaigns/camp-1/stress/a1/platform/"},
            sleep=sleep,
        )

    def test_prefetch_is_bounded_and_response_metadata_and_bytes_are_preserved(self):
        keys = [f"campaigns/camp-1/stress/a1/platform/{n}.json" for n in range(8)]
        client = FakeS3(keys)
        with self.make_proxy(client) as proxy:
            listed = proxy.list_objects_v2(
                Bucket="campaign-bucket",
                Prefix="campaigns/camp-1/stress/a1/platform/",
                MaxKeys=1000,
            )
            self.assertEqual(listed["Name"], "bounded-test-bucket")
            self.assertEqual(listed["ResponseMetadata"], client.response_metadata)
            self.assertEqual(listed["Contents"], [{"Key": key, "Size": len(key)} for key in keys])
            for key in keys:
                response = proxy.get_object(Bucket="campaign-bucket", Key=key)
                self.assertEqual(response["Body"].read(), key.encode())
                self.assertEqual(response["ContentType"], "application/octet-stream")
                self.assertEqual(response["Metadata"], {"sha256": "example-metadata"})
                self.assertEqual(response["VersionId"], "version-123")
                self.assertEqual(response["ETag"], '"etag-123"')
                self.assertEqual(response["ResponseMetadata"], client.response_metadata)
            summary = proxy.summary()
        self.assertLessEqual(client.max_active, PREFETCH_WINDOW)
        self.assertGreaterEqual(client.max_active, 2)
        self.assertEqual(summary["maximum_active_gets"], client.max_active)
        self.assertEqual(summary["maximum_prefetch_window"], PREFETCH_WINDOW)
        self.assertEqual(summary["bytes_read"], sum(len(key) for key in keys))
        self.assertFalse(summary["put_delete_invoke"])

    def test_repeated_listing_fetches_fresh_bytes_without_cross_call_cache(self):
        key = "campaigns/camp-1/stress/a1/platform/repeated.json"
        client = FakeS3([key], delay=0)
        with self.make_proxy(client) as proxy:
            for _ in range(2):
                proxy.list_objects_v2(Bucket="campaign-bucket", Prefix="campaigns/camp-1/stress/a1/platform/")
                self.assertEqual(proxy.get_object(Bucket="campaign-bucket", Key=key)["Body"].read(), key.encode())
        self.assertEqual(client.calls[key], 2)

    def test_transient_get_retries_are_explicitly_bounded(self):
        key = "campaigns/camp-1/stress/a1/platform/retry.json"
        client = FakeS3([key], delay=0, transient_count=2)
        with self.make_proxy(client) as proxy:
            proxy.list_objects_v2(Bucket="campaign-bucket", Prefix="campaigns/camp-1/stress/a1/platform/")
            result = proxy.get_object(Bucket="campaign-bucket", Key=key)
            self.assertEqual(result["Body"].read(), key.encode())
            summary = proxy.summary()
        self.assertEqual(client.calls[key], 3)
        self.assertEqual(summary["retry_count"], 2)

    def test_permanent_failure_propagates_without_retry(self):
        key = "campaigns/camp-1/stress/a1/platform/fail.json"
        client = FakeS3([key], delay=0, fail=True)
        with self.make_proxy(client) as proxy:
            proxy.list_objects_v2(Bucket="campaign-bucket", Prefix="campaigns/camp-1/stress/a1/platform/")
            with self.assertRaisesRegex(ValueError, "permanent fake failure"):
                proxy.get_object(Bucket="campaign-bucket", Key=key)
        self.assertEqual(client.calls[key], 1)

    def test_rejects_out_of_scope_bucket_prefix_key_and_methods(self):
        client = FakeS3([], delay=0)
        with self.make_proxy(client) as proxy:
            with self.assertRaisesRegex(BoundedReadRefused, "BUCKET_SCOPE"):
                proxy.list_objects_v2(Bucket="other-bucket", Prefix="campaigns/camp-1/platform-raw/")
            with self.assertRaisesRegex(BoundedReadRefused, "LIST_PREFIX_SCOPE"):
                proxy.list_objects_v2(Bucket="campaign-bucket", Prefix="campaigns/other/platform-raw/")
            with self.assertRaisesRegex(BoundedReadRefused, "GET_KEY_SCOPE"):
                proxy.get_object(Bucket="campaign-bucket", Key="campaigns/other/platform-raw/x")
            with self.assertRaises(AttributeError):
                proxy.put_object(Bucket="campaign-bucket", Key="x", Body=b"x")

    def test_object_byte_bound_and_fixed_limit_contract(self):
        key = "campaigns/camp-1/stress/a1/platform/large.json"
        client = FakeS3([key], delay=0, body_override=b"x" * (MAX_OBJECT_BYTES + 1))
        with self.make_proxy(client) as proxy:
            proxy.list_objects_v2(Bucket="campaign-bucket", Prefix="campaigns/camp-1/stress/a1/platform/")
            with self.assertRaises(BoundedReadRefused):
                proxy.get_object(Bucket="campaign-bucket", Key=key)
        with self.assertRaises(BoundedReadRefused):
            BoundedS3ReadProxy(client, bucket="campaign-bucket",
                               global_prefixes={"campaigns/camp-1/platform-raw/"},
                               attempt_prefixes={"campaigns/camp-1/stress/a1/platform/"},
                               max_object_bytes=MAX_OBJECT_BYTES - 1)

    def test_reserve_guard_reads_metadata_only_and_refuses_nonempty_file(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            self.assertTrue(reserve_ledger_is_empty_by_metadata(root))
            reserve = root / "evidence/sealed-reserve/reserve.jsonl"
            reserve.parent.mkdir(parents=True)
            reserve.write_bytes(b"x")
            with self.assertRaisesRegex(BoundedReadRefused, "NONEMPTY_RESERVE"):
                reserve_ledger_is_empty_by_metadata(root)


if __name__ == "__main__":
    unittest.main(verbosity=2)
