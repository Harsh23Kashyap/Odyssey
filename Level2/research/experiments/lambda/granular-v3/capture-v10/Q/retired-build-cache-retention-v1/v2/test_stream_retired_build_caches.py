import importlib.util
import io
import json
import pathlib
import tempfile
import unittest

MODULE_PATH = pathlib.Path(__file__).with_name("stream_retired_build_caches.py")
spec = importlib.util.spec_from_file_location("retired_cache_streamer", MODULE_PATH)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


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
        payload = kw["Body"]
        self.parts.append(payload)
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


class StreamTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.old_cap = mod.CAP
        mod.CAP = pathlib.Path(self.temp.name)
        (mod.CAP / "sample").mkdir()
        strict_path = mod.CAP / mod.STRICT_REF["path"]
        strict_path.parent.mkdir(parents=True, exist_ok=True)
        strict_path.write_text(json.dumps({"status": "QUALIFIED_NATIVE_RUNTIME99_CONTROLLER_SOURCE_TRANSITION", "binding": {"proof_refs": []}}))
        artifact_root = "evidence/build/artifacts/test-native"
        lam = artifact_root + "/lambda"
        protected = (
            (artifact_root + "/worker.zip", "worker"),
            (artifact_root + "/telemetry-layer.zip", "layer"),
            (lam + "/bootstrap/bootstrap", "bootstrap"),
            (lam + "/telemetry-extension/bootstrap", "extension"),
            (artifact_root + "/telemetry-limit-launcher", "launcher"),
        )
        rows = []
        for rel, contents in protected:
            p = mod.CAP / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(contents.encode())
            rows.append({"path": rel, "bytes": len(contents), "sha256": __import__("hashlib").sha256(contents.encode()).hexdigest()})
        self.active_build = {"worker_package_path": protected[0][0], "package_sha256": rows[0]["sha256"],
            "telemetry_layer_path": protected[1][0], "telemetry_layer_sha256": rows[1]["sha256"],
            "lambda_dir": lam, "bootstrap_sha256": rows[2]["sha256"],
            "extension_sha256": rows[3]["sha256"], "launcher_sha256": rows[4]["sha256"]}
        active_path = mod.CAP / mod.ACTIVE_BUILD_REF_PATH
        active_path.parent.mkdir(parents=True, exist_ok=True)
        active_raw = json.dumps(self.active_build).encode()
        active_path.write_bytes(active_raw)
        self.active_ref = {"path": mod.ACTIVE_BUILD_REF_PATH, "bytes": len(active_raw),
            "sha256": __import__("hashlib").sha256(active_raw).hexdigest()}
        self.protected_rows = rows

    def tearDown(self):
        mod.CAP = self.old_cap

    def manifest_for(self, rel):
        path = mod.CAP / rel
        st = path.stat()
        size, digest = mod.sha_file(path)
        return {"members": [{"path": rel, "bytes": size, "sha256": digest,
                             "mode": st.st_mode & 0o777, "mtime_ns": st.st_mtime_ns,
                             "uid": st.st_uid, "gid": st.st_gid,
                             "device": st.st_dev, "inode": st.st_ino}]}

    def complete_manifest_doc(self, rel):
        strict = mod.CAP / mod.STRICT_REF["path"]
        strict_raw = strict.read_bytes()
        members = self.manifest_for(rel)["members"]
        return {"schema_version": "retired-build-cache-retention-manifest-v2",
                "status": "LOCAL_INVENTORY_PREPARED_NOT_UPLOADED_NOT_RELEASED",
                "selection": list(mod.ROOTS), "direct_current_strict_proof_overlap": False,
                "member_count": len(members), "logical_bytes": sum(r["bytes"] for r in members),
                "members": members,
                "current_strict_result_ref": {"path": mod.STRICT_REF["path"], "bytes": len(strict_raw),
                    "sha256": __import__("hashlib").sha256(strict_raw).hexdigest(),
                    "status": "QUALIFIED_NATIVE_RUNTIME99_CONTROLLER_SOURCE_TRANSITION"},
                "current_native_build_manifest_ref": self.active_ref,
                "protected_current_native_artifacts": self.protected_rows}

    def test_stream_success_completes_once_and_is_tar_gzip(self):
        payload = b"cache fixture\n" * 800
        path = mod.CAP / "sample/file.bin"
        path.write_bytes(payload)
        fake = FakeS3()
        fake.receipt_path = mod.CAP / "receipt.jsonl"
        result = mod.stream_multipart_and_complete(self.manifest_for("sample/file.bin"), fake,
            "bucket", "key", "upload-1", fake.receipt_path, 1024 * 1024)
        self.assertEqual(fake.complete_calls, 1)
        compressed = b"".join(fake.parts)
        import gzip
        with mod.tarfile.open(fileobj=io.BytesIO(gzip.decompress(compressed)), mode="r:") as tf:
            self.assertEqual(tf.extractfile("sample/file.bin").read(), payload)
            embedded = json.loads(tf.extractfile("_retention/manifest.json").read())
        self.assertEqual(embedded["members"][0]["sha256"], mod.sha_file(path)[1])
        self.assertEqual(result["complete_response"]["ETag"], '"fake-complete"')

    def test_producer_error_never_completes(self):
        fake = FakeS3()
        fake.receipt_path = mod.CAP / "receipt.jsonl"
        bad = {"members": [{"path": "sample/missing", "bytes": 1, "sha256": "0" * 64,
                            "mode": 0o600, "mtime_ns": 0, "uid": 0, "gid": 0}]}
        with self.assertRaises(FileNotFoundError):
            mod.stream_multipart_and_complete(bad, fake, "bucket", "key", "upload-2",
                fake.receipt_path, 1024 * 1024)
        self.assertEqual(fake.complete_calls, 0)
        receipt = (mod.CAP / "receipt.jsonl").read_text()
        self.assertIn("PRODUCER_OR_PART_FAILURE_INCOMPLETE_MULTIPART_LEFT_FOR_REVIEW", receipt)

    def test_part_failure_never_completes(self):
        path = mod.CAP / "sample/large.bin"
        path.write_bytes(b"z" * (mod.PART_SIZE + 1))
        fake = FakeS3(fail_part=1)
        fake.receipt_path = mod.CAP / "receipt.jsonl"
        with self.assertRaises(OSError):
            mod.stream_multipart_and_complete(self.manifest_for("sample/large.bin"), fake,
                "bucket", "key", "upload-3", fake.receipt_path, mod.PART_SIZE * 2)
        self.assertEqual(fake.complete_calls, 0)
        receipt = (mod.CAP / "receipt.jsonl").read_text()
        self.assertIn("PRODUCER_OR_PART_FAILURE_INCOMPLETE_MULTIPART_LEFT_FOR_REVIEW", receipt)

    def test_complete_failure_keeps_archive_identity_and_ambiguous_receipt(self):
        path = mod.CAP / "sample/file.bin"
        path.write_bytes(b"known bytes" * 100)
        fake = FakeS3(fail_complete=True)
        fake.receipt_path = mod.CAP / "receipt.jsonl"
        with self.assertRaises(OSError):
            mod.stream_multipart_and_complete(self.manifest_for("sample/file.bin"), fake,
                "bucket", "key", "upload-4", fake.receipt_path, 1024 * 1024)
        self.assertEqual(fake.complete_calls, 1)
        rows = [json.loads(x) for x in fake.receipt_path.read_text().splitlines()]
        started = next(x for x in rows if x["status"] == "COMPLETE_STARTED")
        ambiguous = next(x for x in rows if x["status"] == "COMPLETE_AMBIGUOUS_REQUIRES_READ_ONLY_RECONCILIATION")
        self.assertEqual((started["archive_bytes"], started["archive_sha256"]),
                         (ambiguous["archive_bytes"], ambiguous["archive_sha256"]))
        self.assertEqual(len(started["archive_sha256"]), 64)

    def test_manifest_loader_accepts_only_safe_selected_member_paths(self):
        rel = mod.ROOTS[0] + "/cache.bin"
        target = mod.CAP / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"x")
        good = self.complete_manifest_doc(rel)
        raw = (json.dumps(good, sort_keys=True) + "\n").encode()
        path = mod.CAP / "manifest.json"
        path.write_bytes(raw)
        loaded, _ = mod.load_exact_manifest(path, __import__("hashlib").sha256(raw).hexdigest())
        self.assertEqual(loaded["member_count"], 1)
        bad = dict(good)
        bad["members"] = [dict(good["members"][0], path="../outside")]
        badraw = (json.dumps(bad, sort_keys=True) + "\n").encode()
        path.write_bytes(badraw)
        with self.assertRaisesRegex(RuntimeError, "MANIFEST_UNSAFE_MEMBER_PATH"):
            mod.load_exact_manifest(path, __import__("hashlib").sha256(badraw).hexdigest())
        bad = dict(good)
        bad["members"] = [dict(good["members"][0], path="evidence/build/artifacts/7b316c7d04ca2a7cc6ae1fe656ec9a4176aff6c481116c3e14ab06d883482e5d/current")]
        badraw = (json.dumps(bad, sort_keys=True) + "\n").encode()
        path.write_bytes(badraw)
        with self.assertRaisesRegex(RuntimeError, "MANIFEST_MEMBER_OUTSIDE_APPROVED_ROOTS"):
            mod.load_exact_manifest(path, __import__("hashlib").sha256(badraw).hexdigest())
        bad = dict(good)
        bad["members"] = [dict(good["members"][0], path=mod.ROOTS[0] + "/reserve/cache.bin")]
        badraw = (json.dumps(bad, sort_keys=True) + "\n").encode()
        path.write_bytes(badraw)
        with self.assertRaisesRegex(RuntimeError, "MANIFEST_UNSAFE_MEMBER_PATH"):
            mod.load_exact_manifest(path, __import__("hashlib").sha256(badraw).hexdigest())

    def test_manifest_refuses_symlinked_member_component(self):
        rel = mod.ROOTS[0] + "/cache-link"
        target = mod.CAP / mod.ROOTS[0] / "real.bin"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"x")
        (target.parent / "cache-link").symlink_to(target)
        good = self.complete_manifest_doc(mod.ROOTS[0] + "/real.bin")
        good["members"] = [dict(good["members"][0], path=rel)]
        raw = (json.dumps(good, sort_keys=True) + "\n").encode()
        path = mod.CAP / "manifest.json"
        path.write_bytes(raw)
        with self.assertRaisesRegex(RuntimeError, "MANIFEST_MEMBER_SYMLINK_COMPONENT"):
            mod.load_exact_manifest(path, __import__("hashlib").sha256(raw).hexdigest())

    def test_loader_rechecks_strict_result_did_not_adopt_cache_path(self):
        rel = mod.ROOTS[0] + "/cache.bin"
        target = mod.CAP / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"x")
        doc = self.complete_manifest_doc(rel)
        strict_path = mod.CAP / mod.STRICT_REF["path"]
        strict_path.write_text(json.dumps({"status": "QUALIFIED_NATIVE_RUNTIME99_CONTROLLER_SOURCE_TRANSITION",
            "binding": {"proof_refs": [{"path": rel}]}}))
        strict_raw = strict_path.read_bytes()
        doc["current_strict_result_ref"] = {"path": mod.STRICT_REF["path"], "bytes": len(strict_raw),
            "sha256": __import__("hashlib").sha256(strict_raw).hexdigest(),
            "status": "QUALIFIED_NATIVE_RUNTIME99_CONTROLLER_SOURCE_TRANSITION"}
        raw = (json.dumps(doc, sort_keys=True) + "\n").encode()
        path = mod.CAP / "manifest.json"
        path.write_bytes(raw)
        with self.assertRaisesRegex(RuntimeError, "SELECTED_CACHE_BECAME_CURRENT_STRICT_PROOF"):
            mod.load_exact_manifest(path, __import__("hashlib").sha256(raw).hexdigest())


if __name__ == "__main__":
    unittest.main()
