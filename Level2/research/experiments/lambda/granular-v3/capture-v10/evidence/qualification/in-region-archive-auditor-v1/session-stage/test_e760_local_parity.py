"""Offline full-object e760 parity test; deliberately outside the Lambda source closure."""
from __future__ import annotations

import base64
import gzip
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import handler
import trace_reader


def _repository_root() -> Path:
    return next(parent for parent in HERE.parents
                if (parent / "Cargo.toml").is_file()
                and (parent / "python/helper_capture.py").is_file())


def _load_client(root: Path):
    path = (root / "evidence/qualification/in-region-archive-auditor-v1"
            / "controller-stage/archive_auditor_session.py")
    spec = importlib.util.spec_from_file_location("e760_parity_client", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class MirroredObjectStore:
    """S3 test double that serves local full-object mirrors and enforces IfMatch."""
    def __init__(self, sources: dict[str, dict], expected_refs: list[dict]):
        self.sources = sources
        self.refs = {row["key"]: row for row in expected_refs}
        self.head_calls = []
        self.get_calls = []
        self.bytes_served = 0
        self.last_error = None

    def _row(self, bucket: str, key: str, version_id=None):
        ref = self.refs.get(key)
        source = self.sources.get(key)
        if ref is None or source is None or bucket != ref["bucket"]:
            raise AssertionError("unmanifested local object requested")
        if version_id is not None and version_id != ref.get("version_id"):
            raise AssertionError("unexpected VersionId")
        return ref, source

    @staticmethod
    def _read_source(source: dict) -> bytes:
        raw = Path(source["path"]).read_bytes()
        if (source.get("compression") or {}).get("format") == "gzip":
            raw = gzip.decompress(raw)
        if (len(raw) != source["bytes"]
                or hashlib.sha256(raw).hexdigest() != source["sha256"]):
            raise AssertionError("local mirror does not match its recorded decoded identity")
        return raw

    def head_object(self, *, Bucket, Key, ChecksumMode=None, VersionId=None):
        self.head_calls.append((Bucket, Key, VersionId, ChecksumMode))
        ref, source = self._row(Bucket, Key, VersionId)
        if ChecksumMode != "ENABLED":
            raise AssertionError("HEAD must request checksum metadata")
        etag = source["etag"]
        return {"ContentLength": ref["bytes"], "ETag": etag,
                "ChecksumSHA256": base64.b64encode(bytes.fromhex(ref["sha256"])).decode("ascii"),
                "ChecksumType": "FULL_OBJECT",
                **({"VersionId": ref["version_id"]} if ref.get("version_id") is not None else {})}

    def get_object(self, *, Bucket, Key, VersionId=None, IfMatch=None):
        self.get_calls.append((Bucket, Key, VersionId, IfMatch))
        ref, source = self._row(Bucket, Key, VersionId)
        if IfMatch != source["etag"]:
            raise AssertionError("GET did not pin the HEAD-resolved ETag")
        try:
            data = self._read_source(source)
        except BaseException as error:
            self.last_error = repr(error)
            raise
        self.bytes_served += len(data)
        return {"Body": io.BytesIO(data), "ContentLength": len(data), "ETag": source["etag"],
                **({"VersionId": ref["version_id"]} if ref.get("version_id") is not None else {})}


class E760LocalParityTests(unittest.TestCase):
    def test_full_schema2_e760_audit_matches_accepted_local_trace_audit(self):
        root = _repository_root()
        attempt = "e760a375-3e48-40f7-9dc1-39721a7613e4"
        attempt_dir = root / "evidence/attempts/readiness/Q6-sf5-m10240-n2" / attempt
        plan_path = (root / "evidence/qualification/in-region-archive-auditor-v1"
                     / "pilot-runner-v1/e760-pilot-preparation-v2/job-plan.json")
        plan = json.loads(plan_path.read_bytes())
        self.assertEqual(plan["job_count"], 1)
        manifest = plan["jobs"][0]["manifest"]
        self.assertEqual(manifest["attempt_id"], attempt)
        self.assertEqual(manifest["schema_version"], 2)
        self.assertEqual(len(manifest["chunks"]), 58)
        prior_path = (root / "evidence/qualification/in-region-archive-auditor-v1"
                      / "pilot-runner-v1/e760-aws-pilot-v1/reconciliation-v1/job-00000000.json")
        prior = json.loads(prior_path.read_bytes())
        manifest_sha = handler._sha256(handler._canonical(manifest))
        self.assertEqual(prior["error_code"], "HELPER_RECEIPT_JOURNAL_IDENTITY_MISMATCH")
        self.assertEqual(prior["audit"]["manifest_sha256"], manifest_sha)
        self.assertEqual([row["key"] for row in prior["audit"]["objects"]], [
            manifest["observation"]["key"],
            manifest["helper_retention"]["receipt"]["key"],
            manifest["helper_retention"]["journal"]["key"],
        ])

        index = json.loads((attempt_dir / "artifact-index.json").read_bytes())
        indexed = {}
        for row in index["artifacts"]:
            source = row.get("source", {})
            key = source.get("key")
            if not isinstance(key, str):
                continue
            verification = row.get("remote_verification", {})
            if (verification.get("verification") != "DOWNLOADED_FULL_OBJECT_SHA256"
                    or verification.get("sha256") != source.get("sha256")
                    or verification.get("bytes") != source.get("bytes")):
                raise AssertionError(f"local cache proof missing or inconsistent for {key}")
            indexed[key] = {
                "path": str(root / row["path"]), "bytes": source["bytes"],
                "sha256": source["sha256"], "etag": source.get("etag"),
                "version_id": source.get("version_id"),
                "compression": row.get("compression"),
            }

        refs = [manifest["observation"], *manifest["chunks"],
                manifest["helper_retention"]["receipt"], manifest["helper_retention"]["journal"],
                *manifest.get("supplemental_objects", [])]
        self.assertEqual(len(refs), 61)
        self.assertEqual(len({row["key"] for row in refs}), len(refs))
        for ref in refs:
            source = indexed[ref["key"]]
            self.assertEqual(source["bytes"], ref["bytes"], ref["key"])
            self.assertEqual(source["sha256"], ref["sha256"], ref["key"])
            self.assertEqual(source.get("version_id"), ref.get("version_id"), ref["key"])
            if ref.get("etag") is not None:
                self.assertEqual(source.get("etag"), ref["etag"], ref["key"])

        store = MirroredObjectStore(indexed, refs)
        client_test = _load_client(root)
        core_deployment = {
            "campaign_id": manifest["campaign_id"], "bucket": manifest["bucket"],
            "artifact_prefix": "campaigns/" + manifest["campaign_id"],
            "region": "us-east-1",
            "max_total_bytes": handler.ABSOLUTE_MAX_TOTAL_BYTES,
            "max_chunks": handler.ABSOLUTE_MAX_CHUNKS,
            "max_objects": handler.ABSOLUTE_MAX_OBJECTS,
            "max_index_bytes": handler.ABSOLUTE_MAX_INDEX_BYTES,
            "max_chunk_bytes": handler.ABSOLUTE_MAX_CHUNK_BYTES,
            "max_events": handler.ABSOLUTE_MAX_EVENTS,
            "min_free_bytes": 2 * 1024**3,
            "timeout_safety_ms": 60_000,
            "trace_reader_sha256": hashlib.sha256(Path(trace_reader.__file__).read_bytes()).hexdigest(),
            "auditor_source_sha256": handler.source_bundle_sha256(),
            "auditor_code_sha256": "c" * 64,
        }
        context = type("OfflineContext", (), {
            "aws_request_id": "offline-e760-parity",
            "get_remaining_time_in_millis": lambda self: 900_000,
        })()
        with tempfile.TemporaryDirectory(prefix="e760-local-audit-") as tmp:
            result = handler.audit_manifest(manifest, store, core_deployment,
                                            context, work_parent=tmp)

        self.assertEqual(result["status"], "VERIFIED",
                         (result.get("error_code"), store.head_calls[-1:],
                          store.get_calls[-1:], store.last_error))
        self.assertTrue(result["byte_verification_complete"])
        self.assertEqual(result["trace_integrity_status"], "COMPLETE")
        self.assertEqual(result["expected_object_count"], 61)
        self.assertEqual(result["object_count"], 61)
        self.assertEqual(result["expected_total_bytes"], 162_080_535)
        self.assertEqual(result["total_bytes_full_get_verified"], 162_080_535)
        self.assertEqual(len(store.head_calls), 61)
        self.assertEqual(len(store.get_calls), 61)
        self.assertEqual(store.bytes_served, 162_080_535)
        self.assertEqual(result["helper_retention_audit"], {
            "complete": True, "retained_chunk_count": 58,
            "retained_upload_count": 0, "original_acknowledged_count": 58})

        accepted_audit = json.loads((attempt_dir / "trace-audit.json").read_bytes())
        self.assertEqual(result["trace_audit"], accepted_audit)
        self.assertEqual(result["trace_audit"]["events"], 918_939)

        binding = {"code_sha256": core_deployment["auditor_code_sha256"],
                   "source_sha256": core_deployment["auditor_source_sha256"],
                   "trace_reader_sha256": core_deployment["trace_reader_sha256"],
                   "function_arn": "offline:test", "version": "1"}
        session_id = "376dd0e4-712c-487b-aa75-0dbc9fa940b6"
        session_result = {
            "schema_version": 1, "session_id": session_id, "job_number": 0,
            "mode": "ANALYSIS", "status": result["status"],
            "original_query_request_id": manifest["expected_request_id"],
            "audit": result,
        }
        proof = client_test.validate_audit_result(session_result, session_id, 0,
                                                  manifest, binding)
        self.assertEqual(proof["trace_audit"], accepted_audit)
        self.assertTrue(proof["byte_verification_complete"])
        self.assertEqual(len(proof["objects"]), 61)


if __name__ == "__main__":
    unittest.main()
