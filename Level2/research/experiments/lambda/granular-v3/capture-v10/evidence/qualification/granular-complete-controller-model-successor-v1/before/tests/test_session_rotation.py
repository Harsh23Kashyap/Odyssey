import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve()
STAGE = HERE.parents[1]
ROOT = next((p for p in HERE.parents
             if (p / "Cargo.toml").is_file() and (p / "config/campaign.json").is_file()
             and (p / "tests/test_archive_auditor_session.py").is_file()), None)
if ROOT is None:
    raise RuntimeError("CAPTURE_ROOT_NOT_FOUND")
sys.path.insert(0, str(STAGE / "python"))

spec = importlib.util.spec_from_file_location(
    "rotation_client", STAGE / "python/archive_auditor_session.py")
client = importlib.util.module_from_spec(spec)
spec.loader.exec_module(client)

base_spec = importlib.util.spec_from_file_location(
    "session_test_fixtures", ROOT / "tests/test_archive_auditor_session.py")
fixtures = importlib.util.module_from_spec(base_spec)
base_spec.loader.exec_module(fixtures)
# Reuse the established fake S3/Lambda protocol fixture, but make its server
# validate and produce results with this isolated staged client copy.
fixtures.client = client


class CountedMemoryS3(fixtures.MemoryS3):
    """Bring the older fake server fixture up to the deployed END schema."""
    def put_object(self, **kwargs):
        if kwargs.get("Key", "").endswith("/END.json"):
            body = kwargs.get("Body", b"")
            row = json.loads(body)
            row.setdefault("jobs_succeeded", row.get("next_job_number", 0))
            row.setdefault("jobs_failed", 0)
            kwargs["Body"] = client.canonical_bytes(row)
        return super().put_object(**kwargs)


fixtures.MemoryS3 = CountedMemoryS3

admission_spec = importlib.util.spec_from_file_location(
    "session_admission", ROOT / "evidence/qualification/in-region-archive-auditor-v1/"
    "deploy-stage-v1/admission.py")
admission = importlib.util.module_from_spec(admission_spec)
admission_spec.loader.exec_module(admission)


class FakeClock:
    def __init__(self):
        self.value = 0.0

    def __call__(self):
        return self.value

    def advance(self, seconds):
        self.value += seconds


class ClockAdvancingS3(fixtures.MemoryS3):
    def __init__(self, clock, result_seconds):
        super().__init__()
        self.clock = clock
        self.result_seconds = result_seconds

    def get_object(self, Bucket, Key):
        response = super().get_object(Bucket=Bucket, Key=Key)
        if "/results/job-" in Key:
            self.clock.advance(self.result_seconds)
        return response


class OrderedLambda(fixtures.SessionLambda):
    def __init__(self, *args, events, **kwargs):
        super().__init__(*args, **kwargs)
        self.events = events

    def invoke(self, **kwargs):
        self.events.append(("invoke", len(self.calls) + 1))
        return super().invoke(**kwargs)


class SessionRotationTests(unittest.TestCase):
    def test_compatibility_allows_new_rotation_regression_test_path(self):
        digest = lambda char: char * 64
        hard = ("worker_zip_sha256", "bootstrap_sha256", "helper_sha256",
                "telemetry_layer_sha256", "launcher_sha256", "config_sha256",
                "sql_sha256", "data_sha256", "plan_sha256", "trace_schema_sha256",
                "runtime_identity")
        previous = {key: digest("a") for key in hard}
        previous.update(source_freeze_sha256=digest("b"), build_manifest_sha256=digest("c"))
        current = dict(previous)
        source_previous = {"python/controller.py": digest("1"),
                           "python/archive_auditor_session.py": digest("2")}
        source_current = {"python/controller.py": digest("3"),
                          "python/archive_auditor_session.py": digest("4"),
                          "tests/test_session_rotation.py": digest("5")}
        delta = sorted(set(source_previous) | set(source_current))
        delta = [path for path in delta
                 if source_previous.get(path) != source_current.get(path)]
        delta.append("python/archive_auditor_binding.json")
        receipt = {"kind": "ARCHIVE_AUDITOR_CONTROLLER_ONLY_COMPATIBILITY",
                   "previous_generation_sha256": digest("d"),
                   "previous_source_freeze_sha256": previous["source_freeze_sha256"],
                   "previous_build_manifest_sha256": previous["build_manifest_sha256"],
                   "accepted_readiness_attempt_ids": ["attempt-accepted"],
                   "readiness_attempts_rerun": False,
                   "feature_generation_changed": False,
                   "controller_only_changed_paths": sorted(delta)}
        receipt.update({key: previous[key] for key in hard})
        result = client.validate_worker_compatibility(
            receipt, previous=previous, current=current,
            worker_inputs_previous={"worker/source": digest("e")},
            worker_inputs_current={"worker/source": digest("e")},
            source_paths_previous=source_previous,
            source_paths_current=source_current,
            policy_sidecar_path="python/archive_auditor_binding.json")
        self.assertEqual(result["status"], "IDENTICAL_WORKER_AND_QUERY_CLOSURE")
        self.assertIn("tests/test_session_rotation.py", result["controller_only_changed_paths"])

    def test_proof_timeout_marks_assignment_partial_before_raise(self):
        request, observation, receipt, _manifest = fixtures.fixture()
        s3 = fixtures.MemoryS3()
        binding = fixtures.binding()
        terminals = []
        with tempfile.TemporaryDirectory() as tmp:
            session = client.SessionClient(
                tmp, s3, fixtures.SessionLambda(s3, binding, _manifest), binding,
                session_budget_path=Path(tmp) / "session-budget.jsonl",
                timeout=2, dispatch_admission=lambda row, append: append(),
                terminal_admission=lambda sid, status, evidence:
                    terminals.append((status, evidence)))
            session._proof_for_assignment = lambda *_args, **_kwargs: None
            with self.assertRaisesRegex(client.SessionAuditError, "SESSION_JOB_RESULT_TIMEOUT"):
                session.audit_trace(request, observation, receipt)
            self.assertEqual(session._session_partial_jobs, 1)
            self.assertEqual(session._session_verified_jobs, 0)
            session.close()
            self.assertEqual(terminals[0][0], "PARTIAL")
            self.assertEqual(terminals[0][1]["session_partial_job_count"], 1)
            rows = [json.loads(line) for line in
                    (Path(tmp) / "evidence/qualification/in-region-archive-auditor/job-status.jsonl")
                    .read_text().splitlines()]
            self.assertEqual(rows[-1]["status"], "NOT_CONSUMED_BY_SESSION")

    def test_end_status_and_typed_counts_gate_completion(self):
        session = object.__new__(client.SessionClient)
        session._session_id = "sid"
        session.binding = {"session_prefix": "sessions",
                           "session_runtime_source_sha256": "3" * 64,
                           "code_sha256": "1" * 64, "version": "7"}
        session._thread = None
        session.clock = lambda: 0.0
        session.sleep = lambda _: None
        session._get_json = lambda *_args, **_kwargs: {
            "session_id": "sid", "status": "EXPIRED_INSUFFICIENT_JOB_HEADROOM",
            "next_job_number": 1, "jobs_succeeded": 1, "jobs_failed": 0,
            "session_source_sha256": "3" * 64, "auditor_code_sha256": "1" * 64,
            "_full_get": {"sha256": "a" * 64}, "_raw_bytes": b"{}"}
        session._invoke_result = {"response": {"StatusCode": 200, "ExecutedVersion": "7"}}
        session._session_end_full_get = None
        session._session_end_document_sha256 = None
        with self.assertRaisesRegex(client.SessionAuditError, "SESSION_END_TIMEOUT"):
            # clock starts at the deadline, so the END reader is never entered.
            session._wait_end(0)
        session.clock = lambda: 0.0
        end = session._wait_end(1)
        session._session_partial_jobs = 0
        session._session_verified_jobs = 1
        session._next_job = 1
        session._session_id = "sid"
        session._terminalized_sessions = set()
        session.terminal_admission = lambda sid, status, evidence: self.assertEqual(status, "PARTIAL")
        session._invoke_result = {"response": {"StatusCode": 200, "ExecutedVersion": "7"},
                                  "payload": b""}
        session._mode = "ANALYSIS"
        session.sealed_mode = False
        session._session_start_full_get = {}
        session._session_end_full_get = end["_full_get"]
        session._session_end_document_sha256 = "b" * 64
        session._terminalize_session(end, {})
        self.assertEqual(end["status"], "EXPIRED_INSUFFICIENT_JOB_HEADROOM")

        session._get_json = lambda *_args, **_kwargs: {
            "session_id": "sid", "status": "CLOSED", "next_job_number": 1,
            "jobs_succeeded": True, "jobs_failed": 0,
            "session_source_sha256": "3" * 64, "auditor_code_sha256": "1" * 64}
        with self.assertRaisesRegex(client.SessionAuditError,
                                    "SESSION_END_SCHEMA_OR_BINDING_INVALID"):
            session._wait_end(1)

    def test_unfittable_fresh_job_is_rejected_before_session_charge(self):
        request, observation, receipt, manifest = fixtures.fixture()
        s3 = fixtures.MemoryS3()
        binding = fixtures.binding()
        lam = fixtures.SessionLambda(s3, binding, manifest)
        with tempfile.TemporaryDirectory() as tmp:
            session = client.SessionClient(
                tmp, s3, lam, binding,
                session_budget_path=Path(tmp) / "session-budget.jsonl",
                cold_job_estimate_seconds=800,
                dispatch_admission=lambda row, append: append(),
                terminal_admission=lambda *_: None)
            with self.assertRaisesRegex(client.SessionAuditError,
                                        "AUDITOR_JOB_ESTIMATE_EXCEEDS_FRESH_SESSION"):
                session.audit_trace(request, observation, receipt)
            self.assertEqual(lam.calls, [])
            self.assertFalse((Path(tmp) / "session-budget.jsonl").exists())

    def test_rotation_closes_and_terminalizes_before_next_session_invoke(self):
        request1, observation1, receipt1, manifest1 = fixtures.fixture()
        request2, observation2, receipt2, manifest2 = fixtures.fixture()
        self.assertNotEqual(request1["attempt_id"], request2["attempt_id"])
        clock = FakeClock()
        s3 = ClockAdvancingS3(clock, 100)
        binding = fixtures.binding()
        events = []
        lam = OrderedLambda(s3, binding, manifest1, events=events)
        with tempfile.TemporaryDirectory() as tmp:
            terminal_root = (Path(tmp) / "capture-root").resolve()
            terminal_root.mkdir()
            ledger = (terminal_root / "evidence/qualification/in-region-archive-auditor-v1/"
                      "deploy-stage-v1/analysis-ledger.jsonl")
            ledger.parent.mkdir(parents=True)
            admission.ROOT = terminal_root
            admission.LEDGER = ledger
            admission._shared_lock_path = lambda: terminal_root / "evidence/locks/shared-dispatch.lock"
            actual_admission = client.existing_admission_terminal_callback(
                terminal_root, admission, expected_ledger_path=ledger)
            terminals = []

            def terminal_admission(session_id, status, evidence):
                self.assertEqual(evidence["session_id"], session_id)
                self.assertEqual(evidence["terminal_status"], status)
                self.assertTrue(evidence["start_full_get"]["sha256"])
                self.assertTrue(evidence["end_full_get"]["sha256"])
                row = actual_admission(session_id, status, evidence)
                terminals.append((session_id, status, evidence, row))
                events.append(("terminal", session_id))

            session = client.SessionClient(
                terminal_root, s3, lam, binding,
                session_budget_path=ledger,
                timeout=2, clock=clock, sleep=lambda _: None,
                dispatch_admission=lambda row, append: append(),
                terminal_admission=terminal_admission)
            session.audit_trace(request1, observation1, receipt1)
            first_sid = session._session_id
            # The fake S3 result GET adds an observed 100-second audit cost. With
            # a second 100-second high-water cost and 110 seconds of margins, the
            # 140 seconds remaining cannot fit; rotate before assigning the job.
            clock.advance(600)
            session.audit_trace(request2, observation2, receipt2)
            self.assertEqual(len(lam.calls), 2)
            self.assertEqual(len(terminals), 1)
            self.assertEqual(terminals[0][0], first_sid)
            self.assertEqual(terminals[0][1], "COMPLETED")
            self.assertLess(events.index(("terminal", first_sid)),
                            events.index(("invoke", 2)))
            self.assertEqual(terminals[0][2]["session_end_status"], "CLOSED")
            self.assertEqual(terminals[0][2]["session_verified_job_count"], 1)
            self.assertEqual(terminals[0][3]["status"], "TERMINAL_RECORDED")
            rows = [__import__("json").loads(line) for line in ledger.read_text().splitlines()]
            self.assertEqual([row["record_type"] for row in rows],
                             ["DISPATCH", "OUTCOME", "DISPATCH"])
            session.close()
            self.assertEqual(len(terminals), 2)

    def test_preflight_holds_a_session_slot_before_worker_dispatch(self):
        request, observation, receipt, manifest = fixtures.fixture()
        s3 = fixtures.MemoryS3()
        binding = fixtures.binding()
        with tempfile.TemporaryDirectory() as tmp:
            session = client.SessionClient(
                tmp, s3, fixtures.SessionLambda(s3, binding, manifest), binding,
                session_budget_path=Path(tmp) / "session-budget.jsonl",
                timeout=2, dispatch_admission=lambda row, append: append(),
                terminal_admission=lambda *_: None)
            with self.assertRaisesRegex(client.SessionAuditError,
                                        "AUDITOR_GLOBAL_CAPACITY_INSUFFICIENT"):
                session.preflight_query_capacity(global_remaining=1)
            result = session.preflight_query_capacity(global_remaining=2)
            self.assertEqual(result["required_global_slots"], 2)
            self.assertTrue(result["session_needed"])
            self.assertFalse((Path(tmp) / "session-budget.jsonl").exists())

    def test_ten_representative_jobs_fit_and_capacity_scenario_is_bounded(self):
        request, observation, receipt, manifest = fixtures.fixture()
        s3 = fixtures.MemoryS3()
        binding = fixtures.binding()
        clock = FakeClock()
        with tempfile.TemporaryDirectory() as tmp:
            session = client.SessionClient(
                tmp, s3, object(), binding,
                session_budget_path=Path(tmp) / "session-budget.jsonl",
                clock=clock, dispatch_admission=lambda row, append: append(),
                terminal_admission=lambda *_: None)
            session._session_id = "00000000-0000-4000-8000-000000000001"
            session._session_started_at = clock()
            session._session_max_seconds = client.MAX_SESSION_SECONDS
            for index in range(10):
                self.assertTrue(session._job_fits_active_session(manifest), index)
                # Accepted readiness receipts: 14.40s median audit and 39.10s
                # median same-session inter-audit interval, rounded.
                clock.advance(14.4)
                session._record_job_sample(14.4, manifest)
                session._next_job += 1
                if index < 9:
                    clock.advance(39.1)
            self.assertEqual(session._next_job, 10)
            self.assertGreaterEqual(session._session_started_at + 840 - clock(),
                                    840 - 10 * 14.4 - 9 * 39.1)

            # Config-only maximum attempt arithmetic; no reserve ledger/outcome
            # is opened. Overhead's off half has trace disabled by controller code.
            campaign = __import__("json").loads((ROOT / "config/campaign.json").read_text())
            query_attempts = sum(b["cells"] * b["cap"] for b in campaign["blocks"].values())
            trace_attempts = query_attempts - (
                campaign["blocks"]["overhead"]["cells"] // 2
                * campaign["blocks"]["overhead"]["cap"])
            sessions_at_ten_jobs = (trace_attempts + 9) // 10
            combined_dispatches = query_attempts + sessions_at_ten_jobs
            self.assertEqual((query_attempts, trace_attempts, sessions_at_ten_jobs),
                             (15584, 14304, 1431))
            self.assertLess(sessions_at_ten_jobs, client.MAX_SESSIONS)
            # The full maximum worker plan already consumes the global cap;
            # auditor invocations necessarily make the combined plan exceed it.
            self.assertGreater(combined_dispatches, 15584)
            self.assertLess(trace_attempts, client.MAX_AUDIT_JOB_ASSIGNMENTS)

    def test_terminal_admission_failure_blocks_next_session_invoke(self):
        request1, observation1, receipt1, manifest1 = fixtures.fixture()
        request2, observation2, receipt2, _manifest2 = fixtures.fixture()
        s3 = fixtures.MemoryS3()
        binding = fixtures.binding()
        lam = fixtures.SessionLambda(s3, binding, manifest1)
        clock = FakeClock()
        with tempfile.TemporaryDirectory() as tmp:
            session = client.SessionClient(
                tmp, s3, lam, binding,
                session_budget_path=Path(tmp) / "session-budget.jsonl",
                timeout=2, clock=clock, sleep=lambda _: None,
                dispatch_admission=lambda row, append: append(),
                terminal_admission=lambda *_: (_ for _ in ()).throw(
                    RuntimeError("synthetic terminal admission failure")))
            session.audit_trace(request1, observation1, receipt1)
            clock.advance(700)
            with self.assertRaisesRegex(RuntimeError, "terminal admission failure"):
                session.audit_trace(request2, observation2, receipt2)
            self.assertEqual(len(lam.calls), 1)
            self.assertIsNotNone(session._session_id)

    def test_incomplete_job_marks_session_terminal_partial(self):
        request, observation, receipt, manifest = fixtures.fixture()
        clock = FakeClock()
        s3 = ClockAdvancingS3(clock, 123)
        binding = fixtures.binding()
        terminals = []
        with tempfile.TemporaryDirectory() as tmp:
            session = client.SessionClient(
                tmp, s3, fixtures.SessionLambda(s3, binding, manifest), binding,
                session_budget_path=Path(tmp) / "session-budget.jsonl",
                timeout=2, clock=clock, dispatch_admission=lambda row, append: append(),
                terminal_admission=lambda sid, status, evidence:
                    terminals.append((sid, status, evidence)))
            verified = session._proof_for_assignment

            def incomplete_proof(*args, **kwargs):
                proof = verified(*args, **kwargs)
                proof["byte_verification_complete"] = False
                proof["trace_integrity_status"] = "PARTIAL"
                proof["trace_audit"] = dict(proof.get("trace_audit", {}), complete=False)
                return proof

            session._proof_for_assignment = incomplete_proof
            session.audit_trace(request, observation, receipt)
            self.assertFalse(session._has_successful_job_sample)
            self.assertEqual(session._high_water_seconds_per_byte, 0.0)
            self.assertEqual(session._high_water_seconds_per_object, 0.0)
            self.assertEqual(session._session_verified_jobs, 0)
            session.close()
            self.assertEqual(terminals[0][1], "PARTIAL")
            self.assertEqual(terminals[0][2]["session_partial_job_count"], 1)
            self.assertFalse(terminals[0][2]["reserve_human_readable"])
            job_status = Path(tmp) / "evidence/qualification/in-region-archive-auditor/job-status.jsonl"
            self.assertEqual(__import__("json").loads(job_status.read_text())["status"],
                             "PARTIAL_BYTE_PROOF")

    def test_integrity_only_complete_predicate_and_terminal_are_sealed(self):
        complete = {"integrity_only": True, "byte_verification_complete": True,
                    "trace_complete": True, "identity_coverage_complete": True}
        incomplete = dict(complete, trace_complete=False)
        self.assertTrue(client.SessionClient._proof_fully_accepted(complete))
        self.assertFalse(client.SessionClient._proof_fully_accepted(incomplete))

        s3 = fixtures.MemoryS3()
        binding = fixtures.binding()
        with tempfile.TemporaryDirectory() as tmp:
            terminal_root = (Path(tmp) / "capture-root").resolve()
            terminal_root.mkdir()
            ledger = (terminal_root / "evidence/qualification/in-region-archive-auditor-v1/"
                      "deploy-stage-v1/analysis-ledger.jsonl")
            admission.ROOT = terminal_root
            admission.LEDGER = ledger
            admission._shared_lock_path = lambda: terminal_root / "evidence/locks/shared.lock"
            session = client.SessionClient(
                terminal_root, s3, object(), binding, session_budget_path=ledger,
                dispatch_admission=lambda row, append: append(),
                terminal_admission=client.existing_admission_terminal_callback(
                    terminal_root, admission, expected_ledger_path=ledger),
                sealed_mode=True)
            sid = "00000000-0000-4000-8000-000000000002"
            session._record_budget(sid)
            session._session_id = sid
            session._session_start_full_get = {"sha256": "a" * 64, "bytes": 12,
                                               "etag": '"x"', "version_id": "v1"}
            session._session_end_full_get = {"sha256": "b" * 64, "bytes": 13,
                                             "etag": '"y"', "version_id": "v1"}
            session._session_end_document_sha256 = "c" * 64
            session._invoke_result = {"response": {"StatusCode": 200,
                "ExecutedVersion": binding["version"]}, "payload": b"sealed"}
            session._mode = "INTEGRITY_ONLY"
            session._terminalize_session({
                "status": "CLOSED", "next_job_number": 0,
                "jobs_succeeded": 0, "jobs_failed": 0}, {"sha256": "d" * 64})
            public_path = (terminal_root / "evidence/qualification/in-region-archive-auditor-v1/"
                           "session-terminals" / (sid + ".json"))
            public = __import__("json").loads(public_path.read_text())
            sealed_path = terminal_root / public["sealed_evidence"]["path"]
            sealed_details = __import__("json").loads(sealed_path.read_text())
            self.assertEqual(public["sealed_integrity_only"], True)
            self.assertEqual(public["reserve_human_readable"], False)
            self.assertNotIn("start_full_get", public)
            self.assertNotIn("end_full_get", public)
            self.assertIn("start_full_get", sealed_details)
            self.assertFalse(any("time" in key.lower() or "duration" in key.lower()
                                 for key in public))

            sid2 = "00000000-0000-4000-8000-000000000003"
            session._record_budget(sid2)
            session._session_id = sid2
            session._next_job = 0
            session._session_start_full_get = {"sha256": "e" * 64, "bytes": 10,
                                               "etag": '"z"', "version_id": "v1"}
            session._invoke_result = {"response": {"StatusCode": 200,
                "ExecutedVersion": binding["version"]}, "payload": b"sealed-return"}
            session._keys = lambda _session_id: "sessions/" + _session_id
            session._put_json_immutable = lambda _key, _value: {
                "sha256": "f" * 64, "bytes": 20, "etag": '"c"', "version_id": "v1"}
            session._wait_end = lambda _deadline: {
                "schema_version": 1, "session_id": sid2, "status": "CLOSED",
                "next_job_number": 0, "jobs_succeeded": 0, "jobs_failed": 0,
                "_raw_bytes": b'{"private":true}',
                "_full_get": {"sha256": "1" * 64, "bytes": 22,
                              "etag": '"e"', "version_id": "v1"}}
            session._mode = "INTEGRITY_ONLY"
            visible_end = session._close_and_terminalize()
            self.assertEqual(visible_end["integrity_only"], True)
            self.assertFalse({"_raw_bytes", "_full_get", "close_full_get",
                              "audit_request_id"} & set(visible_end))
            public2_path = (terminal_root / "evidence/qualification/in-region-archive-auditor-v1/"
                            "session-terminals" / (sid2 + ".json"))
            public2 = __import__("json").loads(public2_path.read_text())
            self.assertFalse({"start_full_get", "end_full_get", "close_full_get",
                              "lambda_payload_sha256"} & set(public2))

    def test_native_result_parser_failure_cannot_terminalize_completed(self):
        request, observation, receipt, manifest = fixtures.fixture()
        s3 = fixtures.MemoryS3()
        binding = fixtures.binding()
        terminal_rows = []
        with tempfile.TemporaryDirectory() as tmp:
            session = client.SessionClient(
                tmp, s3, fixtures.SessionLambda(s3, binding, manifest), binding,
                session_budget_path=Path(tmp) / "session-budget.jsonl",
                timeout=2, dispatch_admission=lambda row, append: append(),
                terminal_admission=lambda sid, status, evidence:
                    terminal_rows.append((status, evidence)))

            def native_parse_failure(*_args, **_kwargs):
                raise client.SessionAuditError("TRACE_IDENTITY_COVERAGE_INVALID")

            session._proof_for_assignment = native_parse_failure
            with self.assertRaisesRegex(client.SessionAuditError,
                                        "TRACE_IDENTITY_COVERAGE_INVALID"):
                session.audit_trace(request, observation, receipt)
            session.close()
            self.assertEqual(terminal_rows[0][0], "PARTIAL")
            self.assertEqual(terminal_rows[0][1]["session_partial_job_count"], 1)


if __name__ == "__main__":
    unittest.main()
