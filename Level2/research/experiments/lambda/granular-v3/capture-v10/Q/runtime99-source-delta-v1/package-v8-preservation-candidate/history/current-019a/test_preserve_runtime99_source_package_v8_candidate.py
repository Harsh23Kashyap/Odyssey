#!/usr/bin/env python3
"""Offline checks for the isolated V8 source-package preserver."""
import gzip
import hashlib
import importlib.util
import io
import json
import tarfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = HERE / "preserve_runtime99_source_package_v8_candidate.py"
SPEC = importlib.util.spec_from_file_location("v8_preserver_under_test", SCRIPT)
PRESERVER = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(PRESERVER)


def archive_for(name: str, body: bytes, mode: int = 0o644) -> bytes:
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w:gz", compresslevel=1) as tf:
        info = tarfile.TarInfo(name)
        info.size = len(body)
        info.mode = mode
        tf.addfile(info, io.BytesIO(body))
    return out.getvalue()


class BrokenBody:
    def __init__(self):
        self.once = False

    def read(self, _size):
        if not self.once:
            self.once = True
            return b"partial"
        raise OSError("simulated stream interruption")

    def close(self):
        return None


class V8PreserverTests(unittest.TestCase):
    def test_archive_stream_and_exact_member_hash(self):
        body = b"immutable source member\n"
        rows = [{"archive_member": "source/module.py", "bytes": len(body), "mode": 0o644,
                 "sha256": hashlib.sha256(body).hexdigest()}]
        verified, total = PRESERVER.verify_archive(archive_for("source/module.py", body), rows, 1024)
        self.assertEqual(total, len(body))
        self.assertEqual(verified[0]["sha256"], rows[0]["sha256"])
        bad = [dict(rows[0], sha256="0" * 64)]
        with self.assertRaisesRegex(PRESERVER.PreserveError, "TAR_MEMBER_BODY"):
            PRESERVER.verify_archive(archive_for("source/module.py", body), bad, 1024)

    def test_tar_traversal_and_duplicate_names_refuse(self):
        body = b"x"
        rows = [{"archive_member": "safe/x", "bytes": 1, "mode": 0o644,
                 "sha256": hashlib.sha256(body).hexdigest()}]
        with self.assertRaisesRegex(PRESERVER.PreserveError, "PATH_INVALID"):
            PRESERVER.verify_archive(archive_for("../x", body), rows, 10)
        duplicate = io.BytesIO()
        with tarfile.open(fileobj=duplicate, mode="w:gz") as tf:
            for _ in range(2):
                info = tarfile.TarInfo("safe/x")
                info.size = 1
                info.mode = 0o644
                tf.addfile(info, io.BytesIO(body))
        with self.assertRaisesRegex(PRESERVER.PreserveError, "TAR_MEMBER_COUNT"):
            PRESERVER.verify_archive(duplicate.getvalue(), rows, 10)

    def test_v8_version_and_admission_state_are_exact(self):
        campaign = "lambda-granular-v3-capture-r10"
        manifest = {"schema": "runtime99-source-delta-v8-manifest-v1",
                    "status": "LOCAL_ONLY_UNPUBLISHED_CANDIDATE_NOT_ADMISSION",
                    "schema_version": 8, "campaign_id": campaign, "query_invoked": False}
        descriptor = {"schema": "runtime99-source-delta-v8-descriptor-v1",
                      "status": "LOCAL_ONLY_UNPUBLISHED_CANDIDATE_NOT_ADMISSION",
                      "schema_version": 8, "campaign_id": campaign}
        inputs = {"schema": "runtime99-source-delta-v8-input-manifest-v1",
                  "status": "ROOT_REVIEWED_RUNTIME99_SOURCE_DELTA_V8_INPUTS",
                  "reviewed_by": "root", "campaign_id": campaign}
        PRESERVER.validate_v8_package_states(manifest, descriptor, inputs)
        with self.assertRaisesRegex(PRESERVER.PreserveError, "V8_MANIFEST_STATE"):
            PRESERVER.validate_v8_package_states(dict(manifest, schema_version=7), descriptor, inputs)
        with self.assertRaisesRegex(PRESERVER.PreserveError, "AUTHORITY_FLAG"):
            PRESERVER.validate_v8_package_states(dict(manifest, query_invoked=True), descriptor, inputs)

    def test_exact_five_native_roles_required(self):
        rows = [{"role": role} for role in PRESERVER.NATIVE_ROLES]
        by_role, input_by_role = PRESERVER.validate_native_role_rows(rows, list(rows))
        self.assertEqual(set(by_role), set(PRESERVER.NATIVE_ROLES))
        self.assertEqual(set(input_by_role), set(PRESERVER.NATIVE_ROLES))
        with self.assertRaisesRegex(PRESERVER.PreserveError, "V8_NATIVE_ROW_COUNT"):
            PRESERVER.validate_native_role_rows(rows[:-1], rows[:-1])
        duplicate = list(rows[:-1]) + [dict(rows[0])]
        with self.assertRaisesRegex(PRESERVER.PreserveError, "V8_NATIVE_ROLE_SET"):
            PRESERVER.validate_native_role_rows(duplicate, duplicate)

    def test_native_source_must_match_published_build_sha_and_path(self):
        digest = PRESERVER.NATIVE_EXPECTED["worker_elf"][1]
        ref = {"path": "build/bootstrap/bootstrap", "bytes": 12, "sha256": digest}
        row = {"role": "worker_elf", "archive_member": "native/bootstrap/bootstrap",
               "ref": ref, "mode": 0o755}
        build = {"bootstrap_sha256": digest}
        got = PRESERVER.validate_native_binding(
            "worker_elf", row, dict(row), "build/bootstrap/bootstrap",
            "native/bootstrap/bootstrap", digest, "bootstrap_sha256", build)
        self.assertEqual(got, ref)
        wrong = dict(row, ref=dict(ref, sha256="0" * 64))
        with self.assertRaisesRegex(PRESERVER.PreserveError, "V8_NATIVE_SOURCE_JOIN|V8_NATIVE_BUILD_HASH"):
            PRESERVER.validate_native_binding(
                "worker_elf", wrong, dict(wrong), "build/bootstrap/bootstrap",
                "native/bootstrap/bootstrap", digest, "bootstrap_sha256", build)

    def test_interrupted_get_reports_partial_bytes_and_digest(self):
        with self.assertRaises(PRESERVER.StreamFailure) as raised:
            PRESERVER.stream_body(BrokenBody(), 1024)
        self.assertEqual(raised.exception.partial_bytes, len(b"partial"))
        self.assertEqual(raised.exception.partial_sha256, hashlib.sha256(b"partial").hexdigest())
        self.assertEqual(raised.exception.code, "REMOTE_BODY_READ_ERROR")

    def test_full_get_checks_exact_bytes_not_only_headers(self):
        payload = b"small object"

        class Body(io.BytesIO):
            pass

        row = {"bytes": len(payload), "sha256": hashlib.sha256(payload).hexdigest()}
        response = {"ResponseMetadata": {"HTTPStatusCode": 200, "RequestId": "r1"},
                    "ContentLength": len(payload), "ETag": '"etag"', "VersionId": "v1",
                    "Body": Body(payload)}
        got = PRESERVER.verify_object_get(response, row, 1024)
        self.assertEqual(got["body_sha256"], row["sha256"])
        bad = dict(response, Body=Body(b"different"))
        bad["ContentLength"] = len(b"different")
        bad_row = {"bytes": len(b"different"), "sha256": row["sha256"]}
        with self.assertRaisesRegex(PRESERVER.PreserveError, "REMOTE_OBJECT_BODY_MISMATCH"):
            PRESERVER.verify_object_get(bad, bad_row, 1024)


if __name__ == "__main__":
    unittest.main(verbosity=2)
