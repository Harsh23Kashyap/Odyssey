from __future__ import annotations
import contextlib
import email.message
import io
import json
import os
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

import stream_exact_archive_signed_get_v2 as reader

SECRET = "https://harsh-lambda-full-v1-356764711652.s3.us-west-1.amazonaws.com/campaigns/lambda-granular-v3-capture-r10/private?X-Amz-Signature=SECRET_SENTINEL_6b4f"

class FakeOpener:
    def __init__(self, error):
        self.error = error
        self.calls = []
    def open(self, request, timeout):
        self.calls.append((request, timeout))
        raise self.error

class ReadbackFailureSecurityTests(unittest.TestCase):
    def _run_failure(self, error):
        obj = {
            "bucket": reader.BUCKET,
            "key": "campaigns/lambda-granular-v3-capture-r10/test/object.tar.gz",
            "bytes": 10,
            "sha256": "a" * 64,
            "etag": '"fixture-etag"',
            "expected_bucket_owner": reader.ACCOUNT,
            "region": reader.REGION,
            "presigned_host": reader.BUCKET + ".s3." + reader.REGION + ".amazonaws.com",
            "version_id": None,
        }
        policy = {"campaign_id": "lambda-granular-v3-capture-r10", "secret_name": "HOSTED_EXACT_ARCHIVE_PRESIGNED_GET_URL"}
        target = {
            "target": {"object": obj, "member_count": 0, "logical_bytes": 0},
            "target_ref": {"path": "Q/hosted-exact-archive-readback-v2/targets/fixture.json", "bytes": 1, "sha256": "b" * 64},
            "member_manifest": {"members": []},
            "member_manifest_ref": {"path": "Q/retired-build-cache-retention-v1/v2/manifest-v2.json", "bytes": 1, "sha256": "c" * 64},
        }
        review = {}
        opener = FakeOpener(error)
        with tempfile.TemporaryDirectory() as td:
            outdir = Path(td) / "proof"
            env = {
                "RUNNER_TEMP": td,
                "HOSTED_EXACT_ARCHIVE_PRESIGNED_GET_URL": SECRET,
            }
            stdout, stderr = io.StringIO(), io.StringIO()
            patches = [
                mock.patch.dict(os.environ, env, clear=True),
                mock.patch.object(reader, "preflight", return_value={"status": "PREFLIGHT_PASSED"}),
                mock.patch.object(reader, "validate_review", return_value=(policy, target, review, "d" * 64)),
                mock.patch.object(reader, "validate_url", return_value={"host": obj["presigned_host"], "region": reader.REGION, "url_age_seconds": 1, "expiry_seconds": 60, "signature_checked_by": "S3_ON_GET"}),
                mock.patch.object(reader, "load_pure_verifier", return_value=object()),
                mock.patch.object(reader, "build_request", side_effect=lambda url, _target: type("Request", (), {"full_url": url})()),
                mock.patch.object(reader.urllib.request, "build_opener", return_value=opener),
                mock.patch.object(reader, "output_dir", side_effect=lambda value, create: (Path(value).mkdir(parents=True, exist_ok=True) or Path(value))),
            ]
            stack = contextlib.ExitStack()
            try:
                for p in patches:
                    stack.enter_context(p)
                import sys
                argv = ["reader", "--execute", "--review-sha256", "e" * 64,
                        "--target-manifest", target["target_ref"]["path"],
                        "--target-manifest-sha256", target["target_ref"]["sha256"],
                        "--output-dir", str(outdir)]
                with mock.patch.object(sys, "argv", argv), contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                    rc = reader.main()
            finally:
                stack.close()
            files = {p.name: p.read_bytes() for p in outdir.iterdir() if p.is_file()}
            combined = stdout.getvalue() + stderr.getvalue() + "\n" + "\n".join(v.decode("utf-8", "replace") for v in files.values())
            self.assertEqual(rc, 2)
            self.assertNotIn(SECRET, combined)
            self.assertNotIn("SECRET_SENTINEL_6b4f", combined)
            self.assertIn("terminal.json", files)
            terminal = json.loads(files["terminal.json"])
            self.assertEqual(terminal["status"], "FAILED")
            self.assertEqual(len(opener.calls), 1)
            self.assertEqual(opener.calls[0][1], reader.SOCKET_TIMEOUT)
            return opener, terminal, stdout.getvalue(), stderr.getvalue(), files

    def test_http_error_and_url_error_never_emit_secret(self):
        for kind, error in (
            ("http", urllib.error.HTTPError(SECRET, 403, "denied " + SECRET, email.message.Message(), io.BytesIO(b"blocked"))),
            ("url", urllib.error.URLError("connection failed " + SECRET)),
        ):
            with self.subTest(kind=kind):
                opener, terminal, stdout, stderr, files = self._run_failure(error)
                self.assertEqual(opener.calls[0][0].full_url, SECRET)
                self.assertNotIn(SECRET, stdout + stderr + b"".join(files.values()).decode("utf-8", "replace"))
                self.assertEqual(terminal["get_attempts"], 1)
                self.assertFalse(terminal["archive_file_written"])
                self.assertFalse(terminal["member_files_extracted"])

    def test_redirect_http_error_stops_after_one_open(self):
        headers = email.message.Message()
        headers["Location"] = SECRET + "&redirected=yes"
        headers["x-amz-request-id"] = "fixture-request-id"
        error = urllib.error.HTTPError(SECRET, 302, "redirect to " + SECRET, headers, io.BytesIO(b"redirect body"))
        opener, terminal, stdout, stderr, files = self._run_failure(error)
        self.assertEqual(len(opener.calls), 1)
        self.assertEqual(terminal["failure_code"], "HTTP_ERROR")
        self.assertEqual(terminal["http_status"], 302)
        self.assertNotIn(SECRET, stdout + stderr + b"".join(files.values()).decode("utf-8", "replace"))

if __name__ == "__main__":
    unittest.main()
