from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import socket
import tempfile
import unittest

MODULE_PATH = Path(__file__).with_name("dns_retry_adapter.py")
SPEC = importlib.util.spec_from_file_location("dns_retry_adapter_under_test", MODULE_PATH)
adapter_module = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(adapter_module)


class FakeClock:
    def __init__(self):
        self.now = 100.0
        self.utc = 1_000

    def monotonic(self):
        return self.now

    def utc_ns(self):
        self.utc += 1
        return self.utc


class DNSRetryAdapterTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.log = Path(self.temp.name) / "events.jsonl"
        self.clock = FakeClock()
        self.sleeps = []

    def tearDown(self):
        self.temp.cleanup()

    def make_adapter(self, original, ttl=30):
        return adapter_module.DNSRetryAdapter(original=original, log_path=self.log, ttl=ttl,
            clock=self.clock.monotonic, utc_ns=self.clock.utc_ns, sleeper=self.sleeps.append)

    def events(self):
        return [json.loads(line) for line in self.log.read_text().splitlines()] if self.log.exists() else []

    def test_retries_only_gaierror_and_preserves_original_resolver_arguments(self):
        calls = []
        answer = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("192.0.2.7", 443))]

        def resolver(host, service, family=0, type=0, proto=0, flags=0):
            calls.append((host, service, family, type, proto, flags))
            if len(calls) == 1:
                raise socket.gaierror(8, "temporary resolver error")
            return answer

        wrapped = self.make_adapter(resolver).getaddrinfo
        actual = wrapped("lambda.us-east-1.amazonaws.com", 443,
                         family=socket.AF_INET, type=socket.SOCK_STREAM,
                         proto=6, flags=socket.AI_ADDRCONFIG)
        self.assertEqual(actual, answer)
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[0], ("lambda.us-east-1.amazonaws.com", 443,
                         socket.AF_INET, socket.SOCK_STREAM, 6, socket.AI_ADDRCONFIG))
        self.assertEqual(self.sleeps, [0.25])
        events = self.events()
        self.assertEqual([event["event"] for event in events], ["dns_retry"])
        self.assertNotIn("host", events[0])
        self.assertEqual(events[0]["retry_limit"], 4)

    def test_exhaustion_is_initial_lookup_plus_four_retries(self):
        calls = []

        def resolver(host, *args, **kwargs):
            calls.append((host, args, kwargs))
            raise socket.gaierror(-2, "not known")

        with self.assertRaises(socket.gaierror):
            self.make_adapter(resolver).getaddrinfo("s3.us-west-2.amazonaws.com", "bucket")
        self.assertEqual(len(calls), 5)
        self.assertEqual(self.sleeps, [0.25, 0.5, 1.0, 2.0])
        events = self.events()
        self.assertEqual(sum(row["event"] == "dns_retry" for row in events), 4)
        self.assertEqual(events[-1]["event"], "dns_resolution_failed")

    def test_non_aws_hosts_and_non_dns_errors_are_never_retried(self):
        calls = []

        def resolver(host, *args, **kwargs):
            calls.append(host)
            raise socket.gaierror(-2, "failure")

        with self.assertRaises(socket.gaierror):
            self.make_adapter(resolver).getaddrinfo("amazonaws.com", 443)
        self.assertEqual(calls, ["amazonaws.com"])
        self.assertEqual(self.sleeps, [])
        calls.clear()

        def other_error(host, *args, **kwargs):
            calls.append(host)
            raise OSError("not a gaierror")

        with self.assertRaises(OSError):
            self.make_adapter(other_error).getaddrinfo("lambda.us-east-1.amazonaws.com", 443)
        self.assertEqual(calls, ["lambda.us-east-1.amazonaws.com"])
        self.assertEqual(self.sleeps, [])

    def test_exact_argument_success_cache_has_bounded_ttl_and_origin_timestamp(self):
        calls = []
        answer = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("192.0.2.8", 443))]

        def resolver(host, service, family=0, type=0, proto=0, flags=0):
            calls.append((host, service, family, type, proto, flags))
            return answer

        wrapped = self.make_adapter(resolver).getaddrinfo
        first = wrapped("s3.us-east-1.amazonaws.com", 443, type=socket.SOCK_STREAM)
        second = wrapped("s3.us-east-1.amazonaws.com", 443, type=socket.SOCK_STREAM)
        self.assertEqual(first, second)
        self.assertEqual(len(calls), 1)
        hit = self.events()[-1]
        self.assertEqual(hit["event"], "success_cache_hit")
        self.assertTrue(hit["served_from_cache"])
        self.assertIn("origin_lookup_utc_ns", hit)

        # Different flags are a different exact getaddrinfo key.
        wrapped("s3.us-east-1.amazonaws.com", 443, type=socket.SOCK_STREAM,
                flags=socket.AI_ADDRCONFIG)
        self.assertEqual(len(calls), 2)

        self.clock.now += 31
        wrapped("s3.us-east-1.amazonaws.com", 443, type=socket.SOCK_STREAM)
        self.assertEqual(len(calls), 3)

    def test_ttl_cannot_exceed_thirty_seconds(self):
        with self.assertRaisesRegex(ValueError, "BETWEEN_0_AND_30"):
            self.make_adapter(lambda *a, **k: [], ttl=30.01)


if __name__ == "__main__":
    unittest.main()
