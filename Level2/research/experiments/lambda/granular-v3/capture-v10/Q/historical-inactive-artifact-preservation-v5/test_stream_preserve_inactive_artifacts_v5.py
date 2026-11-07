import gzip
import hashlib
import importlib.util
import io
import json
import pathlib
import tempfile
import unittest
from unittest import mock

MODULE_PATH = pathlib.Path(__file__).with_name("stream_preserve_inactive_artifacts_v5.py")
spec = importlib.util.spec_from_file_location("inactive_artifact_streamer", MODULE_PATH)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
VERIFY_PATH = MODULE_PATH.parents[2] / "Q/retired-build-cache-retention-v1/v2/verify_full_get_v2.py"
verify_spec = importlib.util.spec_from_file_location("retired_cache_full_get_verifier", VERIFY_PATH)
verify_mod = importlib.util.module_from_spec(verify_spec)
verify_spec.loader.exec_module(verify_mod)


class _Shape:
    members = {"IfNoneMatch": object()}


class _OperationModel:
    input_shape = _Shape()


class _ServiceModel:
    def operation_model(self, name):
        assert name == "CompleteMultipartUpload"
        return _OperationModel()


class _Meta:
    service_model = _ServiceModel()


class FakeS3:
    meta = _Meta()

    def __init__(self, fail_part=None, fail_complete=False):
        self.parts = []
        self.complete_calls = 0
        self.fail_part = fail_part
        self.fail_complete = fail_complete
        self.receipt_path = None

    def assert_last_status(self, expected):
        rows = [json.loads(x) for x in self.receipt_path.read_text().splitlines()]
        assert rows[-1]["status"] == expected, rows[-1]

    def upload_part(self, **kw):
        self.assert_last_status("PART_STARTED")
        if kw["PartNumber"] == self.fail_part:
            raise OSError("injected part failure")
        self.parts.append(kw["Body"])
        return {"ETag": f'"fake-{kw["PartNumber"]}"'}

    def complete_multipart_upload(self, **kw):
        self.complete_calls += 1
        self.assert_last_status("COMPLETE_STARTED")
        rows = [json.loads(x) for x in self.receipt_path.read_text().splitlines()]
        complete = rows[-1]
        assert complete["archive_bytes"] > 0 and len(complete["archive_sha256"]) == 64
        assert kw["IfNoneMatch"] == "*"
        assert kw["ExpectedBucketOwner"] == mod.AWS_ACCOUNT
        if self.fail_complete:
            raise OSError("injected ambiguous complete failure")
        return {"ETag": '"fake-complete"', "VersionId": "fake-version"}


class FakeSTS:
    def __init__(self, receipt_path):
        self.receipt_path = receipt_path

    def get_caller_identity(self):
        rows = [json.loads(x) for x in self.receipt_path.read_text().splitlines()]
        assert rows[-1]["status"] == "STARTED"
        return {"Account": "123456789012", "Arn": "arn:aws:iam::123456789012:user/test"}


class FakeCreateS3:
    def __init__(self, receipt_path):
        self.receipt_path = receipt_path
        self.calls = 0

    def create_multipart_upload(self, **kwargs):
        rows = [json.loads(x) for x in self.receipt_path.read_text().splitlines()]
        assert rows[-1]["status"] == "CREATE_MULTIPART_STARTED"
        self.calls += 1
        return {"UploadId": "upload-123", "ResponseMetadata": {"RequestId": "request-456"}}


class StreamTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.old_cap = mod.CAP
        mod.CAP = pathlib.Path(self.temp.name)

    def tearDown(self):
        mod.CAP = self.old_cap

    def manifest_for(self, rel):
        p = mod.CAP / rel
        st = p.stat()
        size, digest = mod.sha_file(p)
        return {"members": [{"path": rel, "bytes": size, "sha256": digest,
                             "mode": st.st_mode & 0o777, "mtime_ns": st.st_mtime_ns,
                             "uid": st.st_uid, "gid": st.st_gid,
                             "device": st.st_dev, "inode": st.st_ino,
                             "release_eligible": True}]}

    def test_success_is_streamed_and_embeds_inventory_without_local_archive(self):
        (mod.CAP / "sample").mkdir()
        payload = b"inactive artifact bytes\n" * 800
        path = mod.CAP / "sample/artifact.bin"
        path.write_bytes(payload)
        fake = FakeS3()
        fake.receipt_path = mod.CAP / "operations.jsonl"
        result = mod.stream_multipart_and_complete(self.manifest_for("sample/artifact.bin"), fake,
            "bucket", "key", "upload-id", fake.receipt_path, 2 * 1024 * 1024)
        self.assertEqual(fake.complete_calls, 1)
        with mod.tarfile.open(fileobj=io.BytesIO(gzip.decompress(b"".join(fake.parts))), mode="r:") as tf:
            self.assertEqual(tf.extractfile("sample/artifact.bin").read(), payload)
            embedded = json.loads(tf.extractfile("_retention/manifest.json").read())
        self.assertEqual(embedded["members"][0]["sha256"], hashlib.sha256(payload).hexdigest())
        self.assertEqual(result["complete_response"]["ETag"], '"fake-complete"')
        self.assertTrue(path.exists(), "upload path must retain all local inputs")
        self.assertEqual(sorted(p.name for p in mod.CAP.iterdir()), ["operations.jsonl", "sample"])

    def test_counting_sink_never_writes_archive_file_or_contacts_s3(self):
        (mod.CAP / "sample").mkdir()
        path = mod.CAP / "sample/artifact.bin"
        path.write_bytes(b"count only" * 100)
        sink = mod.CountingSink(1024 * 1024)
        mod.stream_tar(self.manifest_for("sample/artifact.bin"), sink)
        self.assertGreater(sink.total, 0)
        self.assertEqual(len(list(mod.CAP.rglob("*.tar.gz"))), 0)

    def test_v5_inventory_shape_reaches_actual_strict_full_get_stream_verifier(self):
        (mod.CAP / "sample").mkdir()
        payload = b"full-get schema compatibility body\n" * 31
        path = mod.CAP / "sample/compat.bin"
        path.write_bytes(payload)
        row = self.manifest_for("sample/compat.bin")["members"][0]
        manifest = {"schema_version": "historical-inactive-build-artifact-preservation-plan-v5",
                    "status": "LOCAL_INVENTORY_PREPARED_NOT_UPLOADED_NOT_RELEASED",
                    "member_count": 1, "logical_bytes": len(payload), "members": [row]}
        sink = io.BytesIO()
        mod.stream_tar(manifest, sink)
        archive = sink.getvalue()
        result = verify_mod.verify_archive_stream(io.BytesIO(archive), manifest,
                                                   len(archive), hashlib.sha256(archive).hexdigest())
        self.assertEqual(result["members_verified"], 1)
        self.assertEqual(result["logical_bytes_verified"], len(payload))

    def test_actual_v5_inventory_passes_live_scope_validation(self):
        temp_cap = mod.CAP
        mod.CAP = MODULE_PATH.parents[2]
        try:
            doc, raw = mod.load_exact_manifest(mod.CAP / mod.INVENTORY_REL, mod.INVENTORY_SHA)
            mod.verify_member_sources(doc)
        finally:
            mod.CAP = temp_cap
        self.assertEqual(len(raw), 23724)
        self.assertEqual(doc["member_count"], 22)
        self.assertEqual(doc["logical_bytes"], 391718533)
        self.assertEqual(doc["family_logical_bytes"], {"simultaneous-pressure-x86-v3": 142438992, "simultaneous-pressure-x86-v4": 249279541})
        self.assertEqual(doc["current_strict_proof_ref_count"], 36)
        self.assertEqual(len(doc["current_native_artifact_refs"]), 5)
        self.assertEqual(mod.MAX_RAW_BYTES, 512 * 1024 * 1024)
        self.assertEqual(mod.MAX_ARCHIVE_BYTES, 512 * 1024 * 1024)

    def test_wrong_inventory_digest_fails_closed(self):
        temp_cap = mod.CAP
        mod.CAP = MODULE_PATH.parents[2]
        try:
            with self.assertRaisesRegex(RuntimeError, "INVENTORY_SHA_OR_PATH_MISMATCH"):
                mod.load_exact_manifest(mod.CAP / mod.INVENTORY_REL, "0" * 64)
        finally:
            mod.CAP = temp_cap

    def test_member_validator_rejects_out_of_scope_and_protected_paths(self):
        import copy
        temp_cap = mod.CAP
        mod.CAP = MODULE_PATH.parents[2]
        try:
            doc, _ = mod.load_exact_manifest(mod.CAP / mod.INVENTORY_REL, mod.INVENTORY_SHA)
            outside = copy.deepcopy(doc)
            outside["members"][0]["path"] = "evidence/qualification/other-family/not-allowed"
            with self.assertRaisesRegex(RuntimeError, "MANIFEST_MEMBER_OUTSIDE_ALLOWED_ROOT"):
                mod.validate_member_rows(outside, set())
            protected = copy.deepcopy(doc)
            selected = protected["members"][0]["path"]
            with self.assertRaisesRegex(RuntimeError, "MANIFEST_MEMBER_IS_PROTECTED"):
                mod.validate_member_rows(protected, {selected})
        finally:
            mod.CAP = temp_cap

    def test_started_is_durable_before_sts_and_identity_readback_follows(self):
        receipt = mod.CAP / "operations.jsonl"
        got = mod.start_and_verify_identity(FakeSTS(receipt), receipt,
            {"operation": "test", "key": "fixed-key"},
            "123456789012", "arn:aws:iam::123456789012:user/test")
        statuses = [json.loads(x)["status"] for x in receipt.read_text().splitlines()]
        self.assertEqual(statuses, ["STARTED", "IDENTITY_VERIFIED"])
        self.assertEqual(got["Account"], "123456789012")

    def test_create_intent_precedes_api_and_upload_id_is_journaled(self):
        receipt = mod.CAP / "operations.jsonl"
        sidecar = mod.CAP / "upload-started.json"
        fake = FakeCreateS3(receipt)
        upload_id = mod.create_multipart_with_receipts(fake, "bucket", "fixed-key", "123456789012",
            {"inventory-sha256": "a" * 64}, receipt, sidecar, "a" * 64)
        rows = [json.loads(x) for x in receipt.read_text().splitlines()]
        self.assertEqual(fake.calls, 1)
        self.assertEqual(upload_id, "upload-123")
        self.assertEqual([r["status"] for r in rows], ["CREATE_MULTIPART_STARTED", "CREATE_MULTIPART_RETURNED"])
        self.assertEqual(rows[-1]["upload_id"], "upload-123")
        self.assertEqual(json.loads(sidecar.read_text())["upload_id"], "upload-123")

    def test_secondary_upload_started_failure_keeps_returned_upload_id(self):
        receipt = mod.CAP / "operations.jsonl"
        sidecar = mod.CAP / "upload-started.json"
        fake = FakeCreateS3(receipt)
        with mock.patch.object(mod, "atomic_receipt", side_effect=OSError("injected sidecar failure")):
            with self.assertRaises(OSError):
                mod.create_multipart_with_receipts(fake, "bucket", "fixed-key", "123456789012",
                    {"inventory-sha256": "b" * 64}, receipt, sidecar, "b" * 64)
        rows = [json.loads(x) for x in receipt.read_text().splitlines()]
        self.assertEqual([r["status"] for r in rows], ["CREATE_MULTIPART_STARTED", "CREATE_MULTIPART_RETURNED"])
        self.assertEqual(rows[-1]["upload_id"], "upload-123")
        self.assertFalse(sidecar.exists())
        self.assertEqual(fake.calls, 1)

    def test_producer_error_never_completes_and_keeps_local_input(self):
        fake = FakeS3()
        fake.receipt_path = mod.CAP / "operations.jsonl"
        bad = {"members": [{"path": "missing.bin", "bytes": 1, "sha256": "0" * 64,
                            "mode": 0o600, "mtime_ns": 0, "uid": 0, "gid": 0,
                            "device": 1, "inode": 1}]}
        with self.assertRaises(FileNotFoundError):
            mod.stream_multipart_and_complete(bad, fake, "bucket", "key", "producer-failure",
                                              fake.receipt_path, 1024 * 1024)
        self.assertEqual(fake.complete_calls, 0)
        self.assertIn("PRODUCER_OR_PART_FAILURE_INCOMPLETE_MULTIPART_LEFT_FOR_REVIEW",
                      fake.receipt_path.read_text())

    def test_part_failure_never_completes_and_retains_source(self):
        (mod.CAP / "sample").mkdir()
        path = mod.CAP / "sample/large.bin"
        path.write_bytes(b"x" * (mod.PART_SIZE + 1))
        fake = FakeS3(fail_part=1)
        fake.receipt_path = mod.CAP / "operations.jsonl"
        with self.assertRaises(OSError):
            mod.stream_multipart_and_complete(self.manifest_for("sample/large.bin"), fake,
                "bucket", "key", "part-failure", fake.receipt_path, mod.PART_SIZE * 2)
        self.assertEqual(fake.complete_calls, 0)
        self.assertTrue(path.exists())
        self.assertIn("PRODUCER_OR_PART_FAILURE_INCOMPLETE_MULTIPART_LEFT_FOR_REVIEW",
                      fake.receipt_path.read_text())

    def test_ambiguous_complete_preserves_stream_identity(self):
        (mod.CAP / "sample").mkdir()
        path = mod.CAP / "sample/artifact.bin"
        path.write_bytes(b"known body" * 200)
        fake = FakeS3(fail_complete=True)
        fake.receipt_path = mod.CAP / "operations.jsonl"
        with self.assertRaises(OSError):
            mod.stream_multipart_and_complete(self.manifest_for("sample/artifact.bin"), fake,
                "bucket", "key", "ambiguous-complete", fake.receipt_path, 1024 * 1024)
        rows = [json.loads(x) for x in fake.receipt_path.read_text().splitlines()]
        started = next(x for x in rows if x["status"] == "COMPLETE_STARTED")
        ambiguous = next(x for x in rows if x["status"] == "COMPLETE_AMBIGUOUS_REQUIRES_READ_ONLY_RECONCILIATION")
        self.assertEqual((started["archive_bytes"], started["archive_sha256"]),
                         (ambiguous["archive_bytes"], ambiguous["archive_sha256"]))
        self.assertTrue(path.exists())


if __name__ == "__main__":
    unittest.main()
