import hashlib
import json
import pathlib
import tempfile
import time
import unittest

import preserve_verified_zip as subject

BASE_URL = "https://" + subject.EXPECTED_S3_HOST + subject.EXPECTED_S3_PATH
PUT_URL = BASE_URL + "?sig=fixture-put"
GET_URL = BASE_URL + "?sig=fixture-get"


class PreserveTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self.tmp.name)
        self.archive = self.root / "artifact.zip"
        self.audit = self.root / "audit.json"
        self.receipt = self.root / "receipt.json"
        # Make a deterministic shape fixture with patched pins for fast tests.
        self.data = b"archive-fixture"
        subject.EXPECTED_BYTES = len(self.data)
        subject.EXPECTED_SHA256 = hashlib.sha256(self.data).hexdigest()
        self.archive.write_bytes(self.data)
        self.audit.write_text(json.dumps({
            "schema": "hosted-toolchain-local-zip-audit-v1",
            "artifact_bytes": len(self.data),
            "artifact_sha256": subject.EXPECTED_SHA256,
            "head_sha": subject.EXPECTED_HEAD_SHA,
        }))

    def tearDown(self):
        self.tmp.cleanup()

    def test_conditional_put_then_bound_get_and_sanitized_receipt(self):
        calls = []
        def put(path, url, deadline):
            calls.append(("put", url))
            return {"status": 200, "etag": '"e1"', "version_id": "v1", "request_id": "r1", "checksum_sha256": None}
        def get(url, put_identity, deadline):
            calls.append(("get", url, put_identity))
            return {"bytes": len(self.data), "sha256": subject.EXPECTED_SHA256, "etag": '"e1"', "version_id": "v1", "request_id": "r2", "checksum_sha256": None}
        row = subject.preserve(self.archive, self.audit, self.receipt, time.monotonic()+20,
            env={"HOSTED_TOOLCHAIN_ARCHIVE_PUT_URL": "https://put.invalid/signed?secret=one",
                 "HOSTED_TOOLCHAIN_ARCHIVE_GET_URL": "https://get.invalid/signed?secret=two"},
            put_fn=put, get_fn=get)
        self.assertEqual(row["status"], "PRESERVED_FULL_GET_VERIFIED")
        self.assertEqual([x[0] for x in calls], ["put", "get"])
        raw = self.receipt.read_text()
        self.assertNotIn("secret=one", raw)
        self.assertNotIn("secret=two", raw)

    def test_ambiguous_put_is_not_retried(self):
        calls = []
        def put(*args):
            calls.append("put")
            raise subject.PreserveError("PUT_OUTCOME_AMBIGUOUS_RECONCILE_HEAD")
        row = subject.preserve(self.archive, self.audit, self.receipt, time.monotonic()+20,
            env={"HOSTED_TOOLCHAIN_ARCHIVE_PUT_URL": "https://put.invalid/x",
                 "HOSTED_TOOLCHAIN_ARCHIVE_GET_URL": "https://get.invalid/y"},
            put_fn=put, get_fn=lambda *args: self.fail("GET must not run"))
        self.assertEqual(calls, ["put"])
        self.assertEqual(row["status"], "PUT_OUTCOME_UNKNOWN")
        self.assertEqual(json.loads(self.receipt.read_text())["status"], "PUT_OUTCOME_UNKNOWN")

    def test_get_digest_mismatch_keeps_acknowledged_state(self):
        row = subject.preserve(self.archive, self.audit, self.receipt, time.monotonic()+20,
            env={"HOSTED_TOOLCHAIN_ARCHIVE_PUT_URL": "https://put.invalid/x",
                 "HOSTED_TOOLCHAIN_ARCHIVE_GET_URL": "https://get.invalid/y"},
            put_fn=lambda *args: {"status": 200, "etag": '"e1"', "version_id": "v1"},
            get_fn=lambda *args: {"bytes": len(self.data), "sha256": "0"*64, "etag": '"e1"', "version_id": "v1"})
        self.assertEqual(row["status"], "PUT_ACKNOWLEDGED_GET_FAILED")
        self.assertEqual(json.loads(self.receipt.read_text())["put"]["etag"], '"e1"')


    def test_put_sends_conditional_owner_and_checksum_headers(self):
        class Response:
            status = 200
            def getheaders(self): return [("ETag", '"etag"'), ("x-amz-version-id", "v1"), ("x-amz-request-id", "r1")]
            def read(self, n): return b""
        class Conn:
            def __init__(self, *a, **kw): self.headers={}; self.sock=None; self.sent=0
            def connect(self): pass
            def putrequest(self, *a): self.request=a
            def putheader(self, k, v): self.headers[k.lower()]=v
            def endheaders(self): pass
            def send(self, b): self.sent += len(b)
            def getresponse(self): return Response()
            def close(self): pass
        conn=[]
        def factory(*a, **kw):
            c=Conn(); conn.append(c); return c
        ident=subject.put_archive(self.archive, PUT_URL, time.monotonic()+10, factory)
        self.assertEqual(ident["etag"], '"etag"')
        self.assertEqual(conn[0].headers["if-none-match"], "*")
        self.assertEqual(conn[0].headers["x-amz-expected-bucket-owner"], subject.EXPECTED_BUCKET_OWNER)
        self.assertEqual(conn[0].headers["content-length"], str(len(self.data)))
        self.assertEqual(conn[0].sent, len(self.data))

    def test_get_sends_if_match_and_rejects_changed_identity(self):
        class Response:
            status=200
            def __init__(self): self.blocks=[subject.EXPECTED_SHA256.encode(), b""]
            def getheaders(self): return [("ETag", '"changed"'), ("x-amz-version-id", "v1")]
            def read(self, n): return self.blocks.pop(0)
        class Conn:
            def __init__(self,*a,**kw): self.headers={}; self.sock=None
            def connect(self): pass
            def putrequest(self,*a): pass
            def putheader(self,k,v): self.headers[k.lower()]=v
            def endheaders(self): pass
            def getresponse(self): return Response()
            def close(self): pass
        conns=[]
        def factory(*a,**kw):
            c=Conn(); conns.append(c); return c
        with self.assertRaisesRegex(subject.PreserveError, "GET_ETAG_MISMATCH"):
            subject.verify_get(GET_URL, {"etag": '"wanted"', "version_id":"v1"}, time.monotonic()+10, factory)
        self.assertEqual(conns[0].headers["if-match"], '"wanted"')
        self.assertEqual(conns[0].headers["x-amz-expected-bucket-owner"], subject.EXPECTED_BUCKET_OWNER)

    def test_rejects_wrong_s3_host_or_path_before_connection(self):
        calls=[]
        def factory(*args, **kwargs):
            calls.append(args)
            raise AssertionError("must not connect")
        bad_urls=[
            "https://wrong.example"+subject.EXPECTED_S3_PATH+"?sig=x",
            "https://"+subject.EXPECTED_S3_HOST+"/wrong?sig=x",
        ]
        for url in bad_urls:
            with self.assertRaisesRegex(subject.PreserveError, "PRESIGNED_URL_RESOURCE_MISMATCH"):
                subject.put_archive(self.archive, url, time.monotonic()+10, factory)
        self.assertEqual(calls, [])

    def test_operation_deadline_caps_are_600_and_240_seconds(self):
        from unittest.mock import patch
        with patch.object(subject.time, "monotonic", return_value=100.0):
            self.assertEqual(subject.operation_deadline(2000.0, subject.PUT_TIMEOUT), 700.0)
            self.assertEqual(subject.operation_deadline(2000.0, subject.GET_TIMEOUT), 340.0)
            self.assertEqual(subject.operation_deadline(250.0, subject.GET_TIMEOUT), 250.0)

    def test_missing_put_etag_stops_before_get(self):
        row = subject.preserve(
            self.archive, self.audit, self.receipt, time.monotonic()+10,
            env={"HOSTED_TOOLCHAIN_ARCHIVE_PUT_URL": PUT_URL,
                 "HOSTED_TOOLCHAIN_ARCHIVE_GET_URL": GET_URL},
            put_fn=lambda *args: {"status": 200, "etag": None},
            get_fn=lambda *args: self.fail("GET requires a PUT ETag"),
        )
        self.assertEqual(row["status"], "PUT_ACKNOWLEDGED_RECONCILE_REQUIRED")
        self.assertEqual(row["error_code"], "PUT_ETAG_REQUIRED_FOR_READBACK")

    def test_put_uses_600_second_cap_at_actual_callsite(self):
        from unittest.mock import patch
        class Response:
            status = 200
            def getheaders(self):
                return [("ETag", '"e600"')]
            def read(self, n):
                return b""
        class Conn:
            sock = None
            def __init__(self, *args, **kwargs):
                self.sent = 0
            def connect(self): pass
            def putrequest(self, *args): pass
            def putheader(self, *args): pass
            def endheaders(self): pass
            def send(self, block):
                self.sent += len(block)
            def getresponse(self): return Response()
            def close(self): pass
        subject.EXPECTED_BYTES = 4
        subject.EXPECTED_SHA256 = hashlib.sha256(b"four").hexdigest()
        self.archive.write_bytes(b"four")
        times = iter([0, 0, 0, 0, 0, 300, 300, 300])
        with patch.object(subject.time, "monotonic", side_effect=lambda: next(times)):
            result = subject.put_archive(self.archive, PUT_URL, 1000, lambda *a, **k: Conn())
        self.assertEqual(result["etag"], '"e600"')

    def test_get_enforces_240_second_cap_at_actual_callsite(self):
        from unittest.mock import patch
        class Response:
            status = 200
            def getheaders(self):
                return [("ETag", '"e1"')]
            def read(self, n):
                raise AssertionError("deadline should stop before body read")
        class Conn:
            sock = None
            def __init__(self, *args, **kwargs): pass
            def connect(self): pass
            def putrequest(self, *args): pass
            def putheader(self, *args): pass
            def endheaders(self): pass
            def getresponse(self): return Response()
            def close(self): pass
        times = iter([0, 0, 0, 0, 241])
        with patch.object(subject.time, "monotonic", side_effect=lambda: next(times)):
            with self.assertRaisesRegex(subject.PreserveError, "DEADLINE_DURING_GET"):
                subject.verify_get(GET_URL, {"etag": '"e1"'}, 1000, lambda *a, **k: Conn())

    def test_wrong_audit_identity_stops_before_mutation(self):
        self.audit.write_text(json.dumps({
            "schema": "hosted-toolchain-local-zip-audit-v1", "artifact_bytes": len(self.data), "artifact_sha256": "0"*64,
            "head_sha": subject.EXPECTED_HEAD_SHA,
        }))
        calls = []
        with self.assertRaisesRegex(subject.PreserveError, "AUDIT_IDENTITY_MISMATCH"):
            subject.preserve(self.archive, self.audit, self.receipt, time.monotonic()+20,
                env={}, put_fn=lambda *a: calls.append("put"), get_fn=lambda *a: None)
        self.assertEqual(calls, [])
        self.assertFalse(self.receipt.exists())


if __name__ == "__main__":
    unittest.main()
