import gzip
import hashlib
import io
import json
import pathlib
import tarfile
import unittest

import verify_full_get_v2 as verifier


def make_archive(payload: bytes, expected_payload: bytes | None = None) -> tuple[bytes, dict]:
    expected_payload = payload if expected_payload is None else expected_payload
    row = {
        "path": "cache/file.bin", "bytes": len(expected_payload),
        "sha256": hashlib.sha256(expected_payload).hexdigest(), "mode": 0o640,
        "uid": 501, "gid": 20, "mtime_ns": 1_700_000_000_123_456_789,
    }
    manifest = {"schema_version": "fixture", "members": [row], "member_count": 1,
                "logical_bytes": len(expected_payload)}
    embedded = (json.dumps(manifest, sort_keys=True, separators=(",", ":")) + "\n").encode()
    out = io.BytesIO()
    with gzip.GzipFile(fileobj=out, mode="wb", mtime=0) as gz:
        with tarfile.open(fileobj=gz, mode="w|") as archive:
            for name, data, mode in (("_retention/manifest.json", embedded, 0o600),
                                     (row["path"], payload, row["mode"])):
                info = tarfile.TarInfo(name)
                info.size = len(data)
                info.mode = mode
                info.uid = 501
                info.gid = 20
                info.mtime = row["mtime_ns"] // 1_000_000_000
                archive.addfile(info, io.BytesIO(data))
    return out.getvalue(), manifest


class FakeS3:
    def __init__(self, body, result):
        self.body = body
        self.result = result
        self.calls = []

    def get_object(self, **kwargs):
        self.calls.append(kwargs)
        return {"Body": self.body, "ETag": self.result["etag"],
                "VersionId": self.result.get("version_id"),
                "ContentLength": self.result["archive_bytes"],
                "ResponseMetadata": {"HTTPStatusCode": 200, "RequestId": "fixture-request"}}


class FullGetStreamTests(unittest.TestCase):
    def test_success_verifies_full_stream_and_single_conditional_get(self):
        raw, manifest = make_archive(b"immutable cache bytes")
        result = {"key": "fixture/key", "etag": '"fixture-etag"', "version_id": None,
                  "archive_bytes": len(raw), "archive_sha256": hashlib.sha256(raw).hexdigest()}
        client = FakeS3(io.BytesIO(raw), result)
        summary, request_id = verifier.verify_remote_object(client, result, manifest)
        self.assertEqual(request_id, "fixture-request")
        self.assertEqual(len(client.calls), 1)
        self.assertEqual(client.calls[0]["IfMatch"], result["etag"])
        self.assertEqual(client.calls[0]["ExpectedBucketOwner"], verifier.ACCOUNT)
        self.assertEqual(summary["archive_sha256"], result["archive_sha256"])
        self.assertEqual(summary["members_verified"], 1)

    def test_truncated_stream_refuses(self):
        complete, manifest = make_archive(b"payload")
        truncated = complete[:-5]
        raw = verifier.HashingBody(io.BytesIO(truncated))
        with self.assertRaises(Exception):
            verifier.verify_archive_stream(raw, manifest, len(truncated),
                                           hashlib.sha256(truncated).hexdigest())
        failure = verifier.failure_progress(raw.bytes_read, None)
        self.assertIsNone(failure["members_verified_before_failure"])
        self.assertEqual(failure["member_count_availability"], "NOT_RECORDED_DURING_STREAM_FAILURE")
        self.assertGreater(failure["compressed_bytes_consumed"], 0)

    def test_member_hash_mismatch_refuses_even_when_archive_hash_matches(self):
        raw, manifest = make_archive(b"tampered", expected_payload=b"original")
        with self.assertRaisesRegex(RuntimeError, "TAR_MEMBER_SHA256_MISMATCH"):
            verifier.verify_archive_stream(io.BytesIO(raw), manifest, len(raw), hashlib.sha256(raw).hexdigest())


if __name__ == "__main__":
    unittest.main()
