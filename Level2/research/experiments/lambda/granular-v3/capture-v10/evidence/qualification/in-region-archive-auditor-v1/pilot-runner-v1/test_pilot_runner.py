import json
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pilot_runner as pilot


class PilotPreparationTests(unittest.TestCase):
    def test_builds_exactly_one_e760_nonreserve_schema2_job(self):
        plan = pilot.build_e760_job("c91b39b1-28fb-4e54-990a-82ffcc6b7481")
        job = plan["jobs"][0]
        manifest = job["manifest"]
        self.assertEqual(plan["source_attempt_id"], pilot.ATTEMPT)
        self.assertEqual(plan["job_count"], 1)
        self.assertEqual(job["job_number"], 0)
        self.assertEqual(job["mode"], "ANALYSIS")
        self.assertEqual(manifest["attempt_id"], pilot.ATTEMPT)
        self.assertNotEqual(manifest["block"], "reserve")
        self.assertEqual(manifest["audit_mode"], "ANALYSIS")
        self.assertEqual(len(manifest["chunks"]), 58)
        self.assertEqual(manifest["helper_retention"]["retained_chunk_count"], 58)
        self.assertEqual(len(manifest["observation"]["sha256"]), 64)

    def test_prepare_emits_review_template_and_zero_mutation_receipt(self):
        sid = "c91b39b1-28fb-4e54-990a-82ffcc6b7481"
        with tempfile.TemporaryDirectory(dir=pilot.HERE) as tmp:
            out = Path(tmp) / "prepared"
            result = pilot.prepare(sid, out)
            self.assertEqual(result["status"], "PREPARED_LOCAL_ONLY")
            self.assertEqual(result["invoke_performed"], False)
            self.assertEqual(result["s3_mutations"], 0)
            self.assertEqual(result["lambda_mutations"], 0)
            template = json.loads((out / "root-review-template.json").read_bytes())
            self.assertEqual(template["analysis_max_sessions"], 1536)
            self.assertEqual(template["analysis_max_jobs"], 46752)
            self.assertEqual(template["global_attempt_ceiling"], 15584)
            self.assertEqual(template["pilot_action"], "RUN_ONE_POSTHOC_ANALYSIS_SESSION")

    def test_job_plan_validation_rejects_reserve_mode(self):
        plan = pilot.build_e760_job("c91b39b1-28fb-4e54-990a-82ffcc6b7481")
        plan["jobs"][0]["mode"] = "INTEGRITY_ONLY"
        plan["jobs"][0]["manifest"]["block"] = "reserve"
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "plan.json"
            path.write_bytes(pilot.canonical(plan) + b"\n")
            import sys
            sys.path.insert(0, str(pilot.DEPLOY))
            import admission
            info, _ = admission.validate_job_plan(path)
            self.assertTrue(info["reserve_present"])

    def test_job_cap_counts_prior_sessions_and_jobs(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger = Path(tmp) / "analysis-ledger.jsonl"
            ledger.write_text(json.dumps({"record_type": "DISPATCH", "job_count": 30,
                                          "session_id": "00000000-0000-4000-8000-000000000001"}) + "\n"
                              + json.dumps({"record_type": "DISPATCH", "job_count": 3,
                                            "session_id": "00000000-0000-4000-8000-000000000002"}) + "\n")
            with patch.object(pilot, "ANALYSIS_LEDGER", ledger):
                totals = pilot._ledger_totals()
                self.assertEqual((totals["sessions"], totals["jobs"]), (2, 33))
                self.assertEqual(len(totals["session_ids"]), 2)

    def test_controller_job_ledgers_require_exact_matching_append_rows(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            budget, registry = root / "job-budget.jsonl", root / "job-registry.jsonl"
            row = {"schema_version": 1, "record_type": "AUDIT_JOB_ASSIGNMENT",
                   "attempt_id": "00000000-0000-4000-8000-000000000011",
                   "manifest_sha256": "a" * 64,
                   "session_id": "00000000-0000-4000-8000-000000000012",
                   "job_number": 0, "ordinal": 0, "charge": "CONSUMED_NO_REFUND"}
            encoded = pilot.canonical(row) + b"\n"
            budget.write_bytes(encoded)
            registry.write_bytes(encoded)
            with patch.object(pilot, "JOB_BUDGET", budget), patch.object(pilot, "JOB_REGISTRY", registry):
                snap = pilot._job_ledger_snapshot()
                self.assertEqual(snap["count"], 1)
                self.assertEqual(snap["budget_sha256"], snap["registry_sha256"])
                registry.write_bytes(pilot.canonical({**row, "job_number": 1}) + b"\n")
                with self.assertRaisesRegex(ValueError, "AUDITOR_JOB_BUDGET_REGISTRY_DISAGREEMENT"):
                    pilot._job_ledger_snapshot()


class FullProofTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.plan = pilot.build_e760_job("c91b39b1-28fb-4e54-990a-82ffcc6b7481")
        cls.manifest = cls.plan["jobs"][0]["manifest"]
        cls.package = pilot._package_bindings()
        cls.config = json.loads((pilot.PACKAGE / "deployment-config.json").read_bytes())
        cls.local = json.loads((pilot.ATTEMPT_DIR / "trace-audit.json").read_bytes())
        cls.expected = {r["key"]: r for r in [cls.manifest["observation"], *cls.manifest["chunks"]]}
        cls.expected[cls.manifest["helper_retention"]["receipt"]["key"]] = cls.manifest["helper_retention"]["receipt"]
        cls.expected[cls.manifest["helper_retention"]["journal"]["key"]] = cls.manifest["helper_retention"]["journal"]

    def valid_fixture(self):
        session = self.plan["session_id"]
        proofs = [{"key": key, "bytes": ref["bytes"], "sha256": ref["sha256"],
                   "verification": "DOWNLOADED_FULL_OBJECT_SHA256"} for key, ref in self.expected.items()]
        trace = {key: self.local[key] for key in (
            "complete", "events", "unfinished_spans", "errors", "warning",
            "boundary_event_counts", "inclusive_overlapping_duration_sums_ns", "identity_coverage")}
        audit = {"byte_verification_complete": True, "trace_integrity_status": "COMPLETE",
                 "attempt": {key: self.manifest[key] for key in
                             ("campaign_id", "block", "cell_id", "attempt_id")},
                 "original_query_request_id": self.manifest["expected_request_id"],
                 "process_uuid": self.manifest["expected_process_uuid"],
                 "source_identities": self.manifest["expected_source_identities"],
                 "manifest_sha256": pilot.sha(pilot.canonical(self.manifest)),
                 "auditor_code_sha256": self.package["package_sha256"],
                 "auditor_source_sha256": self.config["core_deployment"]["auditor_source_sha256"],
                 "trace_reader_sha256": self.config["core_deployment"]["trace_reader_sha256"],
                 "objects": proofs, "object_count": len(proofs),
                 "expected_object_count": len(proofs),
                 "expected_total_bytes": sum(x["bytes"] for x in self.expected.values()),
                 "total_bytes_full_get_verified": sum(x["bytes"] for x in self.expected.values()),
                 "trace_audit": trace}
        result = {"session_id": session, "job_number": 0, "mode": "ANALYSIS", "status": "VERIFIED", "audit": audit}
        start = {"session_id": session, "session_source_sha256": self.config["session_source_sha256"],
                 "auditor_code_sha256": self.package["package_sha256"]}
        end = {"session_id": session, "session_source_sha256": self.config["session_source_sha256"],
               "auditor_code_sha256": self.package["package_sha256"], "status": "CLOSED",
               "next_job_number": 1, "jobs_succeeded": 1, "jobs_failed": 0}
        return start, result, end

    def test_fullproof_matches_e760_accepted_trace_and_all_objects(self):
        start, result, end = self.valid_fixture()
        verified = pilot.verify_return(self.plan, start, result, end, self.local,
                                       self.package, self.config["session_source_sha256"])
        self.assertTrue(verified["verified"])
        self.assertEqual(verified["trace_events"], 918939)
        self.assertEqual(verified["object_count"], 61)

    def test_rejects_wrong_session_and_missing_object_hash_proof(self):
        start, result, end = self.valid_fixture()
        start["session_id"] = "00000000-0000-4000-8000-000000000000"
        with self.assertRaisesRegex(ValueError, "RETURN_SESSION_ID_MISMATCH"):
            pilot.verify_return(self.plan, start, result, end, self.local,
                                self.package, self.config["session_source_sha256"])
        start, result, end = self.valid_fixture()
        result["audit"]["objects"].pop()
        with self.assertRaisesRegex(ValueError, "RETURN_FULL_GET_OBJECT_COVERAGE_MISMATCH"):
            pilot.verify_return(self.plan, start, result, end, self.local,
                                self.package, self.config["session_source_sha256"])

    def test_rejects_trace_result_not_equal_to_accepted_local_audit(self):
        start, result, end = self.valid_fixture()
        result["audit"]["trace_audit"]["events"] += 1
        with self.assertRaisesRegex(ValueError, "RETURN_LOCAL_ACCEPTED_TRACE_AUDIT_MISMATCH"):
            pilot.verify_return(self.plan, start, result, end, self.local,
                                self.package, self.config["session_source_sha256"])

    def test_partial_result_raw_document_is_saved_before_verification_fails(self):
        start, result, end = self.valid_fixture()
        result["status"] = "PARTIAL"
        result["error"] = "PARTIAL_HELPER_RECEIPT_JOURNAL_IDENTITY_MISMATCH"
        raw = pilot.canonical(result) + b"\n"

        class FakeS3:
            def get_object(self, **kwargs):
                return {"Body": io.BytesIO(raw), "ContentLength": len(raw),
                        "ETag": '"partial-result-etag"', "VersionId": "fixture-version"}

        with tempfile.TemporaryDirectory() as tmp:
            saved = Path(tmp) / "session-objects/results/job-00000000.json"
            fetched = pilot._read_s3_json(FakeS3(), "sessions/test/results/job-00000000.json",
                                          raw_path=saved)
            self.assertEqual(fetched["status"], "PARTIAL")
            self.assertEqual(saved.read_bytes(), raw)
            with self.assertRaisesRegex(ValueError, "RETURN_NOT_FULLY_VERIFIED"):
                pilot.verify_return(self.plan, start, fetched, end, self.local,
                                    self.package, self.config["session_source_sha256"])
            self.assertEqual(saved.read_bytes(), raw)


class ImmutablePublishTests(unittest.TestCase):
    class FakeS3:
        def __init__(self, body):
            self.body = body
            self.put_args = None
            self.get_args = None

        def put_object(self, **kwargs):
            self.put_args = kwargs
            return {"ETag": '"etag-1"'}

        def get_object(self, **kwargs):
            self.get_args = kwargs
            return {"Body": io.BytesIO(self.body), "ContentLength": len(self.body),
                    "ETag": '"etag-1"'}

    def test_conditional_put_and_etag_pinned_full_get(self):
        body = b'{"schema_version":1}'
        client = self.FakeS3(body)
        receipt = pilot._put_immutable(client, "prefix/jobs/job-00000000.json", body)
        self.assertEqual(client.put_args["IfNoneMatch"], "*")
        self.assertEqual(client.put_args["ChecksumSHA256"],
                         __import__("base64").b64encode(__import__("hashlib").sha256(body).digest()).decode())
        self.assertEqual(client.get_args["IfMatch"], '"etag-1"')
        self.assertEqual(receipt["sha256"], pilot.sha(body))
        self.assertEqual(receipt["full_get_sha256"], pilot.sha(body))

    def test_full_get_mismatch_never_returns_proof(self):
        body = b"expected"
        client = self.FakeS3(b"different")
        with self.assertRaisesRegex(ValueError, "SESSION_OBJECT_FULL_GET_MISMATCH"):
            pilot._put_immutable(client, "prefix/CLOSE.json", body)

    def test_namespace_preflight_uses_only_exact_heads_and_rejects_existing_state(self):
        class MissingError(Exception):
            response = {"Error": {"Code": "NoSuchKey"},
                        "ResponseMetadata": {"HTTPStatusCode": 404}}
        class FakeS3:
            def __init__(self, present=None):
                self.present = present
                self.heads = []
                self.list_called = False
            def head_object(self, **kwargs):
                self.heads.append(kwargs)
                if kwargs["Key"] == self.present:
                    return {}
                raise MissingError()
            def list_objects_v2(self, **_kwargs):
                self.list_called = True
                raise AssertionError("prefix listing forbidden")
        keys = ["prefix/START.json", "prefix/jobs/job-00000000.json"]
        client = FakeS3()
        pilot._assert_session_namespace_empty(client, keys)
        self.assertEqual([row["Key"] for row in client.heads], keys)
        self.assertFalse(client.list_called)
        with self.assertRaisesRegex(ValueError, "PILOT_SESSION_KEY_ALREADY_EXISTS"):
            pilot._assert_session_namespace_empty(FakeS3(present=keys[0]), keys)

    def test_poll_transport_error_still_durably_keeps_invoke_response(self):
        class FakeLambda:
            calls = 0
            def invoke(self, **kwargs):
                self.calls += 1
                return {"StatusCode": 200, "ExecutedVersion": "1",
                        "Payload": io.BytesIO(b'{"status":"CLOSED"}'),
                        "ResponseMetadata": {"RequestId": "fake-request"}}

        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            client = FakeLambda()
            def failing_poll(_outcome):
                raise OSError("simulated result S3 GET transport failure")
            outcome, poll_error = pilot._request_with_concurrent_poll(
                client, {"Payload": pilot.canonical({"session_id": "c91b39b1-28fb-4e54-990a-82ffcc6b7481"})},
                out, failing_poll, join_timeout=2.0)
            self.assertEqual(client.calls, 1)
            self.assertIsNotNone(poll_error)
            self.assertEqual(outcome["response"]["StatusCode"], 200)
            self.assertTrue((out / "invoke-response.json").is_file())
            self.assertTrue((out / "poll-transport-error.json").is_file())
            saved = json.loads((out / "invoke-response.json").read_bytes())
            self.assertEqual(saved["Payload"], '{"status":"CLOSED"}')
            self.assertEqual(saved["PayloadSHA256"], pilot.sha(b'{"status":"CLOSED"}'))


if __name__ == "__main__":
    unittest.main()
