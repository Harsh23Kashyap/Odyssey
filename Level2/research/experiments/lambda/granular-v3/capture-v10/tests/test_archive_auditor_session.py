import io
import json
import sys
import tempfile
import threading
import time
import unittest
import uuid
import hashlib
import base64
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
for _parent in Path(__file__).resolve().parents:
    if ((_parent / "python/controller.py").is_file()
            and (_parent / "evidence/attempts").is_dir()):
        sys.path.insert(0, str(_parent / "python"))
        break
import archive_auditor_session as client


class Missing(Exception):
    def __init__(self):
        self.response = {"Error": {"Code": "NoSuchKey"},
                         "ResponseMetadata": {"HTTPStatusCode": 404}}


class Body(io.BytesIO):
    pass


class MemoryS3:
    def __init__(self): self.objects = {}; self.lock = threading.Lock()
    def put_object(self, Bucket, Key, Body, **kwargs):
        with self.lock:
            if kwargs.get("IfNoneMatch") == "*" and (Bucket, Key) in self.objects:
                raise RuntimeError("conditional conflict")
            data = Body if isinstance(Body, bytes) else Body.read()
            self.objects[(Bucket, Key)] = data
            return {"ETag": '"mock"'}
    def get_object(self, Bucket, Key):
        with self.lock:
            data = self.objects.get((Bucket, Key))
        if data is None: raise Missing()
        return {"Body": Body(data), "ContentLength": len(data), "ETag": '"mock"', "VersionId": "v1"}


def identity(payload):
    return {"sha256": client.sha256_bytes(payload), "bytes": len(payload)}


def fixture():
    campaign = "fixture-campaign"; block = "readiness"; cell = "q3-sf2-m10240-n1"
    attempt = str(uuid.uuid4()); prefix = f"campaign/{block}/{cell}/{attempt}"
    obs_bytes = b'{"schema_version":3}'
    chunk_bytes = b"GTRACE3\\0fixture"
    observation = {"schema_version": 3, "request_id": "request-123", "process_uuid": "proc-1",
        "identities": {"build": "a" * 64, "config": "b" * 64},
        "original_identities": {"build": "a" * 64, "config": "b" * 64},
        "trace_index": {"schema_version": 3, "complete": True,
            "chunks": [{"filename": "chunk-00000000.gtrace", **identity(chunk_bytes)}],
            "sink_acknowledgements": [json.dumps({"bucket": "trace-bucket",
                "key": prefix + "/trace/chunk-00000000.gtrace", **identity(chunk_bytes),
                "version_id": "v1", "etag": '"mock"'})]}}
    receipt = {"artifact": {"bucket": "trace-bucket", "key": prefix + "/observation.json",
                              **identity(obs_bytes), "version_id": "v1", "etag": '"mock"'}}
    request = {"campaign_id": campaign, "block": block, "cell_id": cell, "attempt_id": attempt,
        "artifact_bucket": "trace-bucket", "artifact_prefix": prefix,
        "expected_identities": observation["identities"]}
    manifest = client.build_schema2_manifest(request, observation, receipt)
    return request, observation, receipt, manifest


class SessionLambda:
    def __init__(self, s3, binding, manifest):
        self.s3, self.binding, self.manifest = s3, binding, manifest
        self.calls = []
    def invoke(self, **kwargs):
        self.calls.append(kwargs)
        sid = json.loads(kwargs["Payload"])["session_id"]
        base = self.binding["session_prefix"] + "/" + sid
        self.s3.put_object(Bucket=self.binding["bucket"], Key=base + "/START.json",
            Body=client.canonical_bytes({"schema_version": 1, "session_id": sid,
                "session_source_sha256": self.binding["session_runtime_source_sha256"],
                "auditor_source_sha256": self.binding["source_sha256"],
                "auditor_code_sha256": self.binding["code_sha256"],
                "max_jobs": 64, "max_session_seconds": 840}), IfNoneMatch="*")
        def finish():
            job_key = base + "/jobs/job-00000000.json"
            deadline = time.monotonic() + 2
            while time.monotonic() < deadline:
                try: job = json.loads(self.s3.get_object(Bucket=self.binding["bucket"], Key=job_key)["Body"].read()); break
                except Missing: time.sleep(.001)
            else: return
            manifest = job["manifest"]
            objects = []
            for ref in [manifest["observation"], *manifest["chunks"]]:
                objects.append({"bucket": ref["bucket"], "key": ref["key"], "sha256": ref["sha256"],
                    "bytes": ref["bytes"], "version_id": "v1", "etag": '"mock"',
                    "version_state": "VERSIONED", "verification": "DOWNLOADED_FULL_OBJECT_SHA256"})
            audit = {"attempt": {k: manifest[k] for k in ("campaign_id", "block", "cell_id", "attempt_id")},
                "artifact_prefix": manifest["artifact_prefix"],
                "manifest_sha256": client.sha256_bytes(client.canonical_bytes(manifest)),
                "auditor_code_sha256": self.binding["code_sha256"],
                "auditor_source_sha256": self.binding["source_sha256"],
                "trace_reader_sha256": self.binding["trace_reader_sha256"],
                "byte_verification_complete": True, "trace_integrity_status": "COMPLETE",
                "object_count": len(objects), "expected_object_count": len(objects),
                "total_bytes_full_get_verified": sum(row["bytes"] for row in objects),
                "expected_total_bytes": sum(row["bytes"] for row in objects),
                "trace_audit": {"complete": True, "identity_coverage": {"complete": True}},
                "objects": objects, "supplemental_objects": []}
            result = {"schema_version": 1, "session_id": sid, "job_number": 0,
                "mode": "ANALYSIS", "status": "VERIFIED",
                "original_query_request_id": manifest["expected_request_id"],
                "audit_request_id": "auditor-context-id", "audit": audit}
            self.s3.put_object(Bucket=self.binding["bucket"], Key=base + "/results/job-00000000.json",
                               Body=client.canonical_bytes(result), IfNoneMatch="*")
            close_key = base + "/CLOSE.json"
            while time.monotonic() < deadline:
                try:
                    close = json.loads(self.s3.get_object(Bucket=self.binding["bucket"], Key=close_key)["Body"].read())
                    end = {"schema_version": 1, "session_id": sid, "status": "CLOSED",
                        "next_job_number": close["next_job_number"],
                        "jobs_succeeded": close["next_job_number"], "jobs_failed": 0,
                        "session_source_sha256": self.binding["session_runtime_source_sha256"],
                        "auditor_code_sha256": self.binding["code_sha256"]}
                    self.s3.put_object(Bucket=self.binding["bucket"], Key=base + "/END.json",
                        Body=client.canonical_bytes(end), IfNoneMatch="*")
                    break
                except Missing: time.sleep(.001)
        threading.Thread(target=finish, daemon=True).start()
        return {"StatusCode": 200, "ExecutedVersion": self.binding["version"],
                "Payload": Body(b'{"ok":true}')}


def binding():
    cfg = json.dumps({"bucket": "trace-bucket", "campaign_id": "fixture-campaign",
        "session_prefix": "campaign/auditor-sessions", "region": "us-east-1",
        "session_source_sha256": "3" * 64, "auditor_source_sha256": "2" * 64,
        "auditor_code_sha256": "1" * 64}, sort_keys=True, separators=(",", ":"))
    return {"function_arn": "arn:aws:lambda:us-east-1:123456789012:function:trace-auditor:7",
        "version": "7", "code_sha256": "1" * 64, "source_sha256": "2" * 64,
        "session_runtime_source_sha256": "3" * 64, "trace_reader_sha256": "4" * 64,
        "region": "us-east-1", "bucket": "trace-bucket", "session_prefix": "campaign/auditor-sessions",
        "campaign_id": "fixture-campaign", "max_sessions": 1536,
        "session_config_sha256": hashlib.sha256(cfg.encode()).hexdigest(),
        "runtime": "python3.14", "handler": "session_handler.lambda_handler",
        "role_arn": "arn:aws:iam::123456789012:role/auditor", "memory_mb": 4096,
        "timeout_seconds": 900}


class SessionClientTests(unittest.TestCase):
    def test_live_published_lambda_configuration_is_exactly_pinned(self):
        bind = binding()
        cfg = json.dumps({"bucket": bind["bucket"], "campaign_id": bind["campaign_id"],
            "session_prefix": bind["session_prefix"], "region": bind["region"],
            "session_source_sha256": bind["session_runtime_source_sha256"],
            "auditor_source_sha256": bind["source_sha256"],
            "auditor_code_sha256": bind["code_sha256"]}, sort_keys=True, separators=(",", ":"))
        actual = {"FunctionArn": bind["function_arn"], "Version": bind["version"],
            "Runtime": bind["runtime"], "Handler": bind["handler"], "Role": bind["role_arn"],
            "MemorySize": bind["memory_mb"], "Timeout": bind["timeout_seconds"],
            "CodeSha256": base64.b64encode(bytes.fromhex(bind["code_sha256"])).decode(),
            "Environment": {"Variables": {"AUDITOR_CODE_SHA256": bind["code_sha256"],
                "AUDITOR_SESSION_CONFIG": cfg}}}
        bind["session_config_sha256"] = hashlib.sha256(cfg.encode()).hexdigest()
        self.assertEqual(client.verify_published_lambda_config(actual, bind)["version"], "7")
        changed = dict(actual, Role="arn:aws:iam::123456789012:role/other")
        with self.assertRaisesRegex(client.SessionAuditError, "CONFIGURATION_MISMATCH:Role"):
            client.verify_published_lambda_config(changed, bind)

    def test_schema2_manifest_binds_observation_and_acknowledged_chunks(self):
        request, observation, receipt, manifest = fixture()
        self.assertEqual(manifest["schema_version"], 2)
        self.assertEqual(manifest["expected_request_id"], observation["request_id"])
        self.assertEqual(manifest["observation"]["key"], request["artifact_prefix"] + "/observation.json")
        self.assertEqual(manifest["chunks"][0]["etag"], '"mock"')
        receipt["artifact"]["key"] = "foreign/observation.json"
        with self.assertRaisesRegex(client.SessionAuditError, "OUTSIDE_ATTEMPT"):
            client.build_schema2_manifest(request, observation, receipt)

    def test_saved_worker_manifest_normalizes_helper_locators_and_server_accepts_them(self):
        repo = next(parent for parent in Path(__file__).resolve().parents
                    if (parent / "python/controller.py").is_file()
                    and (parent / "evidence/attempts").is_dir())
        sys.path.insert(0, str(repo / "python"))
        attempt_id = "275a9491-d994-44be-8c48-31396c608fbe"
        attempt_dir = repo / "evidence/attempts/readiness/Q6-sf10-m10240-n1" / attempt_id
        saved_job = repo / ("evidence/qualification/in-region-archive-auditor-v1/"
            "controller-stage/root-promotion-v6/live-pilot-reconciliation-v1/"
            "jobs--job-00000000.json")
        job = json.loads(saved_job.read_bytes())
        prior_manifest = job["manifest"]
        request = json.loads((attempt_dir / "request.json").read_bytes())
        response = json.loads((attempt_dir / "invoke-response.bin").read_bytes())
        observation = json.loads((attempt_dir / "objects" /
            prior_manifest["observation"]["sha256"]).read_bytes())
        retention = json.loads(json.dumps(prior_manifest["helper_retention"]))
        retention["supplemental_objects"] = prior_manifest.get("supplemental_objects", [])
        self.assertNotIn("bucket", retention["journal"])
        manifest = client.build_schema2_manifest(request, observation, response,
            helper_retention=retention)
        bucket = request["artifact_bucket"]
        self.assertEqual(manifest["helper_retention"]["journal"]["bucket"], bucket)
        self.assertEqual(manifest["helper_retention"]["journal"]["key"],
            request["artifact_prefix"] + "/trace/retained-chunks.jsonl")

        # Validate the exact normalized references with the staged server's
        # manifest validator. No S3 reads or query execution are involved.
        import importlib.util
        sys.path.insert(0, str(repo / "evidence/qualification/in-region-archive-auditor-v1/session-stage"))
        server_path = repo / ("evidence/qualification/in-region-archive-auditor-v1/"
                              "session-stage/handler.py")
        spec = importlib.util.spec_from_file_location("staged_auditor_handler", server_path)
        server = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(server)
        trace_index = observation["trace_index"]
        safe_chunks = sorted(trace_index["chunks"], key=lambda row: row["filename"])
        helper_refs, plan = server._validate_helper_retention(manifest, trace_index,
            safe_chunks, request["artifact_prefix"], bucket, server.ABSOLUTE_MAX_CHUNK_BYTES)
        self.assertEqual([ref["bucket"] for ref in helper_refs], [bucket, bucket])
        self.assertEqual(plan["expected_retained_chunk_count"], 110)

    def test_helper_locator_alias_conflicts_are_rejected_before_normalization(self):
        request, observation, receipt, _ = fixture()
        prefix = request["artifact_prefix"]
        chunk = observation["trace_index"]["chunks"][0]
        retention = {"receipt": {"key": prefix + "/trace/helper-capture-receipt.json",
                "bytes": 10, "sha256": "a" * 64},
            "journal": {"s3_key": prefix + "/trace/retained-chunks.jsonl",
                "bytes": 10, "sha256": "b" * 64},
            "retained_chunk_count": 1, "supplemental_objects": []}
        manifest = client.build_schema2_manifest(request, observation, receipt,
            helper_retention=retention)
        self.assertEqual(manifest["helper_retention"]["receipt"]["bucket"], request["artifact_bucket"])
        self.assertEqual(manifest["helper_retention"]["journal"]["key"],
                         prefix + "/trace/retained-chunks.jsonl")
        retention["journal"].update({"bucket": "foreign-bucket"})
        with self.assertRaisesRegex(client.SessionAuditError, "SMALL_OBJECT_BINDING_INVALID"):
            client.build_schema2_manifest(request, observation, receipt, helper_retention=retention)
        retention["journal"].update({"bucket": request["artifact_bucket"],
                                     "key": prefix + "/trace/other.json"})
        with self.assertRaisesRegex(client.SessionAuditError, "SMALL_OBJECT_BINDING_INVALID"):
            client.build_schema2_manifest(request, observation, receipt, helper_retention=retention)

    def test_one_lambda_invocation_full_get_proof_and_close(self):
        request, observation, receipt, manifest = fixture()
        s3 = MemoryS3(); bind = binding(); lam = SessionLambda(s3, bind, manifest)
        with tempfile.TemporaryDirectory() as tmp:
            terminal_rows = []
            def terminal_admission(session_id, status, evidence):
                self.assertEqual(evidence["session_id"], session_id)
                self.assertEqual(evidence["terminal_status"], status)
                terminal_rows.append((session_id, status))
            session = client.SessionClient(tmp, s3, lam, bind,
                session_budget_path=Path(tmp) / "session-budget.jsonl", timeout=2,
                dispatch_admission=lambda row, append: append(),
                terminal_admission=terminal_admission)
            proof = session.audit_trace(request, observation, receipt)
            self.assertEqual(proof["trace_audit"]["complete"], True)
            self.assertEqual(len(proof["objects"]), 2)
            rows = client.remote_only_trace_entries(proof, request["artifact_prefix"])
            self.assertEqual(len(rows), 2)
            self.assertTrue(all(row["storage"] == "REMOTE_ONLY" and row["local_path"] is None
                                and row["local_sha256"] is None for row in rows))
            replay = session.audit_trace(request, observation, receipt)
            self.assertEqual(replay["manifest_sha256"], proof["manifest_sha256"])
            self.assertEqual(len(lam.calls), 1)
            status_path = Path(tmp) / "evidence/qualification/in-region-archive-auditor/job-status.jsonl"
            status_rows = [json.loads(line) for line in status_path.read_text().splitlines()]
            self.assertEqual(len(status_rows), 1)
            self.assertEqual(status_rows[0]["status"], "VERIFIED_COMPLETE")
            self.assertTrue(status_rows[0]["attempt_id_sha256"])
            self.assertNotIn("attempt_id", status_rows[0])
            self.assertFalse({'duration_ns', 'raw_result', 'operator_values', 'error_message'} & set(status_rows[0]))
            end = session.close()
            self.assertEqual(end["status"], "CLOSED")
            self.assertEqual(len(terminal_rows), 1)
            self.assertEqual(terminal_rows[0][1], "COMPLETED")
            self.assertEqual(len(lam.calls), 1)
            self.assertEqual(lam.calls[0]["InvocationType"], "RequestResponse")
            self.assertTrue(lam.calls[0]["FunctionName"].endswith(":7"))

    def test_compatibility_rejects_worker_or_plan_drift(self):
        common = {key: str(i) * 64 for i, key in enumerate(("worker_zip_sha256", "bootstrap_sha256",
            "helper_sha256", "telemetry_layer_sha256", "launcher_sha256", "config_sha256",
            "sql_sha256", "data_sha256", "plan_sha256", "trace_schema_sha256"), 1)}
        common["runtime_identity"] = "python3.14-x86_64"
        common["source_freeze_sha256"] = "c" * 64
        common["build_manifest_sha256"] = "e" * 64
        receipt = {"kind": "ARCHIVE_AUDITOR_CONTROLLER_ONLY_COMPATIBILITY",
            "previous_generation_sha256": "a" * 64, "current_generation_sha256": "b" * 64,
            "previous_source_freeze_sha256": "c" * 64, "current_source_freeze_sha256": "c" * 64,
            "previous_build_manifest_sha256": "e" * 64, "current_build_manifest_sha256": "e" * 64,
            "controller_only_changed_paths": ["python/controller.py", "python/remote_archive.py"],
            **common, "accepted_readiness_attempt_ids": [str(uuid.uuid4())],
            "readiness_attempts_rerun": False, "feature_generation_changed": False}
        self.assertEqual(client.validate_worker_compatibility(receipt, previous=common, current=common,
            worker_inputs_previous={"python/controller.py": "x"},
            worker_inputs_current={"python/controller.py": "x"},
            source_paths_previous={"python/controller.py": "0" * 64,
                                   "python/remote_archive.py": "1" * 64},
            source_paths_current={"python/controller.py": "2" * 64,
                                  "python/remote_archive.py": "3" * 64})["status"],
            "IDENTICAL_WORKER_AND_QUERY_CLOSURE")
        changed = dict(common, plan_sha256="f" * 64)
        with self.assertRaisesRegex(client.SessionAuditError, "WORKER_INPUT_SET_CHANGED|plan_sha256"):
            client.validate_worker_compatibility(receipt, previous=common, current=changed,
                worker_inputs_previous={"worker": "same"}, worker_inputs_current={"worker": "changed"},
                source_paths_previous={"python/controller.py": "0" * 64,
                                       "python/remote_archive.py": "1" * 64},
                source_paths_current={"python/controller.py": "2" * 64,
                                      "python/remote_archive.py": "3" * 64})

    def test_platform_controller_delta_allows_only_exact_reviewed_paths(self):
        hard = ("worker_zip_sha256", "bootstrap_sha256", "helper_sha256", "telemetry_layer_sha256",
                "launcher_sha256", "config_sha256", "data_sha256", "sql_sha256", "plan_sha256", "trace_schema_sha256")
        common = {key: "a" * 64 for key in hard}
        common.update(runtime_identity="x86_64", source_freeze_sha256="b" * 64, build_manifest_sha256="c" * 64)
        def validate(paths, *, worker_changed=False, plan_changed=False, hide_delta=False):
            receipt = {"kind": "ARCHIVE_AUDITOR_CONTROLLER_ONLY_COMPATIBILITY", **common,
                "previous_generation_sha256": "d" * 64, "current_generation_sha256": "e" * 64,
                "previous_source_freeze_sha256": "b" * 64, "current_source_freeze_sha256": "b" * 64,
                "previous_build_manifest_sha256": "c" * 64, "current_build_manifest_sha256": "c" * 64,
                "controller_only_changed_paths": paths,
                "accepted_readiness_attempt_ids": [str(uuid.uuid4())],
                "readiness_attempts_rerun": False, "feature_generation_changed": False}
            before = {path: "0" * 64 for path in paths}
            after = {path: "1" * 64 for path in paths}
            if hide_delta:
                after["python/unreviewed.py"] = "2" * 64
            current = dict(common, plan_sha256="f" * 64) if plan_changed else common
            return client.validate_worker_compatibility(receipt, previous=common, current=current,
                worker_inputs_previous={"src/main.rs": "same"},
                worker_inputs_current={"src/main.rs": "different" if worker_changed else "same"},
                source_paths_previous=before, source_paths_current=after)
        exact = ["python/platform_logs.py", "tests/test_platform_scope.py", "tests/test_platform_logs.py"]
        self.assertEqual(validate(exact)["status"], "IDENTICAL_WORKER_AND_QUERY_CLOSURE")
        for paths in (["python/platform_logs_extra.py"], ["tests/test_platform_scope_other.py"], ["tests/test_platform_logs_other.py"], ["vendor/changed.rs"]):
            with self.assertRaisesRegex(client.SessionAuditError, "CONTROLLER_DELTA_SCOPE_INVALID"):
                validate(paths)
        for changed, code in (({"worker_changed": True}, "WORKER_INPUT_SET_CHANGED"),
                              ({"plan_changed": True}, "WORKER_OR_QUERY_IDENTITY_CHANGED"),
                              ({"hide_delta": True}, "SOURCE_PATH_DELTA_MISMATCH")):
            with self.assertRaisesRegex(client.SessionAuditError, code):
                validate(exact, **changed)

    def test_frozen_policy_sidecar_is_an_explicit_source_delta(self):
        common = {key: str(i) * 64 for i, key in enumerate(("worker_zip_sha256", "bootstrap_sha256",
            "helper_sha256", "telemetry_layer_sha256", "launcher_sha256", "config_sha256",
            "sql_sha256", "data_sha256", "plan_sha256", "trace_schema_sha256"), 1)}
        common["runtime_identity"] = "python3.14-x86_64"
        common["source_freeze_sha256"] = "c" * 64; common["build_manifest_sha256"] = "e" * 64
        receipt = {"kind": "ARCHIVE_AUDITOR_CONTROLLER_ONLY_COMPATIBILITY",
            "previous_generation_sha256": "a" * 64,
            "previous_source_freeze_sha256": "c" * 64,
            "previous_build_manifest_sha256": "e" * 64,
            "controller_only_changed_paths": ["python/controller.py", "python/archive_auditor_binding.json"],
            **common, "accepted_readiness_attempt_ids": [str(uuid.uuid4())],
            "readiness_attempts_rerun": False, "feature_generation_changed": False}
        result = client.validate_worker_compatibility(receipt, previous=common, current=common,
            worker_inputs_previous={"python/controller.py": "x"},
            worker_inputs_current={"python/controller.py": "x"},
            source_paths_previous={"python/controller.py": "0" * 64},
            source_paths_current={"python/controller.py": "1" * 64},
            policy_sidecar_path="python/archive_auditor_binding.json")
        self.assertEqual(result["policy_sidecar_path"], "python/archive_auditor_binding.json")
        with self.assertRaisesRegex(client.SessionAuditError, "POLICY_SIDECAR_DELTA_INVALID"):
            client.validate_worker_compatibility(receipt, previous=common, current=common,
                worker_inputs_previous={"python/controller.py": "x"},
                worker_inputs_current={"python/controller.py": "x"},
                source_paths_previous={"python/controller.py": "0" * 64,
                                       "python/archive_auditor_binding.json": "4" * 64},
                source_paths_current={"python/controller.py": "1" * 64,
                                     "python/archive_auditor_binding.json": "5" * 64},
                policy_sidecar_path="python/archive_auditor_binding.json")

    def test_session_dispatch_is_durable_and_requires_global_admission_callback(self):
        bind = binding()
        with tempfile.TemporaryDirectory() as tmp:
            ledger = Path(tmp) / "analysis-ledger.jsonl"
            client_without_gate = client.SessionClient(tmp, MemoryS3(), object(), bind,
                session_budget_path=ledger, dispatch_admission=None)
            with self.assertRaisesRegex(client.SessionAuditError, "GLOBAL_DISPATCH_ADMISSION_REQUIRED"):
                client_without_gate._record_budget(str(uuid.uuid4()))
            self.assertEqual(ledger.read_bytes(), b"")
            def admit(row, append):
                row.update(pre_dispatch_combined_count=0, pre_dispatch_query_count=0,
                           pre_dispatch_analysis_count=0)
                append()
            client_with_gate = client.SessionClient(tmp, MemoryS3(), object(), bind,
                session_budget_path=ledger, dispatch_admission=admit)
            sid = str(uuid.uuid4())
            client_with_gate._record_budget(sid)
            row = json.loads(ledger.read_text().splitlines()[0])
            self.assertEqual(row["record_type"], "DISPATCH")
            self.assertEqual(row["block"], "analysis")
            self.assertEqual(row["dispatch_kind"], "ARCHIVE_AUDITOR_SESSION")
            self.assertEqual(row["attempt_id"], sid)
            self.assertEqual(row["pre_dispatch_combined_count"], 0)
            self.assertFalse({'dispatch_started_utc_ns', 'job_count', 'reserve_integrity_only',
                              'raw_result', 'error_message'} & set(row))
            with self.assertRaisesRegex(client.SessionAuditError, "SESSION_ID_REPLAY"):
                client_with_gate._record_budget(sid)

    def test_session_cannot_mix_sealed_and_analysis_jobs(self):
        bind = binding()
        with tempfile.TemporaryDirectory() as tmp:
            sealed = client.SessionClient(tmp, MemoryS3(), object(), bind,
                session_budget_path=Path(tmp) / "sealed-ledger.jsonl",
                dispatch_admission=lambda row, append: append(), sealed_mode=True)
            request, observation, receipt, _ = fixture()
            with self.assertRaisesRegex(client.SessionAuditError, "SESSION_MODE_MIXED"):
                sealed.audit_trace(request, observation, receipt, mode="ANALYSIS")
            unsealed = client.SessionClient(tmp, MemoryS3(), object(), bind,
                session_budget_path=Path(tmp) / "analysis-ledger.jsonl",
                dispatch_admission=lambda row, append: append(), sealed_mode=False)
            with self.assertRaisesRegex(client.SessionAuditError, "SESSION_MODE_MIXED"):
                unsealed.audit_trace(request, observation, receipt, mode="INTEGRITY_ONLY")

    def test_job_assignments_have_separate_durable_cap_and_manifest_binding(self):
        bind = binding()
        with tempfile.TemporaryDirectory() as tmp:
            session = client.SessionClient(tmp, MemoryS3(), object(), bind,
                session_budget_path=Path(tmp) / "analysis-ledger.jsonl",
                analysis_budget_path=Path(tmp) / "job-budget.jsonl",
                job_registry_path=Path(tmp) / "job-registry.jsonl",
                dispatch_admission=lambda row, append: append())
            attempt = str(uuid.uuid4()); sid = str(uuid.uuid4()); sha = "a" * 64
            old_cap = client.MAX_AUDIT_JOB_ASSIGNMENTS
            try:
                client.MAX_AUDIT_JOB_ASSIGNMENTS = 1
                session._charge_analysis_job(attempt, sha, sid, 0)
                self.assertEqual((Path(tmp) / "job-budget.jsonl").read_bytes(),
                                 (Path(tmp) / "job-registry.jsonl").read_bytes())
                with self.assertRaisesRegex(client.SessionAuditError, "ATTEMPT_MANIFEST_REPLAY_CONFLICT"):
                    session._charge_analysis_job(attempt, "b" * 64, str(uuid.uuid4()), 0)
                with self.assertRaisesRegex(client.SessionAuditError, "JOB_CAP_EXHAUSTED"):
                    session._charge_analysis_job(str(uuid.uuid4()), sha, str(uuid.uuid4()), 0)
            finally:
                client.MAX_AUDIT_JOB_ASSIGNMENTS = old_cap

    def test_job_failure_status_is_hash_only_and_separate_from_dispatch_charge(self):
        bind = binding()
        with tempfile.TemporaryDirectory() as tmp:
            session_ledger = Path(tmp) / "analysis-ledger.jsonl"
            job_status = Path(tmp) / "job-status.jsonl"
            session = client.SessionClient(tmp, MemoryS3(), object(), bind,
                session_budget_path=session_ledger, job_status_path=job_status,
                dispatch_admission=lambda row, append: append(), sealed_mode=True)
            attempt = str(uuid.uuid4()); sid = str(uuid.uuid4()); manifest_sha = "5" * 64
            assignment = {'attempt_id': attempt, 'manifest_sha256': manifest_sha,
                          'session_id': sid, 'job_number': 0}
            manifest = {'chunks': [], 'supplemental_objects': [], 'helper_retention': None}
            session._record_job_event(assignment, manifest, 'RECONCILIATION_REQUIRED')
            row = json.loads(job_status.read_text().splitlines()[0])
            self.assertEqual(row['status'], 'RECONCILIATION_REQUIRED')
            self.assertEqual(row['error_code'], 'AUDITOR_JOB_RECONCILIATION_REQUIRED')
            self.assertEqual(row['attempt_id_sha256'], hashlib.sha256(attempt.encode()).hexdigest())
            self.assertNotIn(attempt, job_status.read_text())
            self.assertFalse(session_ledger.exists())

    def test_invalid_raw_auditor_result_is_preserved_with_typed_full_get_evidence(self):
        bind = binding()
        with tempfile.TemporaryDirectory() as tmp:
            s3 = MemoryS3()
            session = client.SessionClient(tmp, s3, object(), bind,
                session_budget_path=Path(tmp) / "analysis-ledger.jsonl",
                dispatch_admission=lambda row, append: append())
            request, observation, receipt, manifest = fixture()
            sid = str(uuid.uuid4()); job_number = 0
            raw = client.canonical_bytes({"schema_version": 1, "session_id": sid,
                "job_number": job_number, "mode": "ANALYSIS", "status": "FAILED",
                "error_code": "REMOTE_REFERENCE_SCOPE_OR_SHA"})
            key = session._keys(sid) + "/results/job-00000000.json"
            s3.put_object(Bucket=bind["bucket"], Key=key, Body=raw)
            assignment = {"attempt_id": request["attempt_id"], "manifest_sha256":
                client.sha256_bytes(client.canonical_bytes(manifest)),
                "session_id": sid, "job_number": job_number}
            with self.assertRaisesRegex(client.SessionAuditError, "RESULT_NOT_VERIFIED"):
                session._proof_for_assignment(assignment, manifest, time.monotonic() + 1)
            result_path = (Path(tmp) / "evidence/qualification/in-region-archive-auditor/"
                           "failed-results" / sid / "job-00000000/result.json")
            receipt_path = result_path.parent / "failure-receipt.json"
            self.assertEqual(result_path.read_bytes(), raw)
            failure = json.loads(receipt_path.read_bytes())
            self.assertEqual(failure["result_sha256"], client.sha256_bytes(raw))
            self.assertEqual(failure["result_full_get"]["bytes"], len(raw))
            self.assertEqual(failure["validation_error_code"], "AUDITOR_JOB_RESULT_NOT_VERIFIED")
            import archive
            self.assertTrue(archive.assert_readable(result_path, Path(tmp)).is_file())

        with tempfile.TemporaryDirectory() as tmp:
            s3 = MemoryS3()
            session = client.SessionClient(tmp, s3, object(), bind,
                session_budget_path=Path(tmp) / "sealed-ledger.jsonl",
                dispatch_admission=lambda row, append: append(), sealed_mode=True)
            request, observation, receipt, manifest = fixture()
            sid = str(uuid.uuid4()); job_number = 0
            raw = client.canonical_bytes({"schema_version": 1, "session_id": sid,
                "job_number": job_number, "mode": "INTEGRITY_ONLY", "status": "FAILED",
                "error_code": "SEALED_FIXTURE_FAILURE"})
            key = session._keys(sid) + "/results/job-00000000.json"
            s3.put_object(Bucket=bind["bucket"], Key=key, Body=raw)
            assignment = {"attempt_id": request["attempt_id"], "manifest_sha256":
                client.sha256_bytes(client.canonical_bytes(manifest)),
                "session_id": sid, "job_number": job_number}
            with self.assertRaisesRegex(client.SessionAuditError, "RESULT_NOT_VERIFIED"):
                session._proof_for_assignment(assignment, manifest, time.monotonic() + 1)
            sealed_result = (Path(tmp) / "evidence/sealed-reserve/archive-auditor-failed-results"
                / sid / "job-00000000/result.json")
            sealed_receipt = sealed_result.parent / "failure-receipt.json"
            self.assertTrue(sealed_result.is_file())
            self.assertTrue(sealed_receipt.is_file())
            import archive
            with self.assertRaisesRegex(PermissionError, "RESERVE_IS_SEALED"):
                archive.assert_readable(sealed_result, Path(tmp))
            with self.assertRaisesRegex(PermissionError, "RESERVE_IS_SEALED"):
                archive.assert_readable(sealed_receipt, Path(tmp))

    def test_tampered_or_partial_auditor_proof_is_rejected(self):
        _, _, _, manifest = fixture(); bind = binding()
        result = {"schema_version": 1, "session_id": str(uuid.uuid4()), "job_number": 0,
            "mode": "ANALYSIS", "status": "VERIFIED", "original_query_request_id": manifest["expected_request_id"],
            "audit": {"attempt": {k: manifest[k] for k in ("campaign_id", "block", "cell_id", "attempt_id")},
                "artifact_prefix": manifest["artifact_prefix"],
                "manifest_sha256": client.sha256_bytes(client.canonical_bytes(manifest)),
                "auditor_code_sha256": bind["code_sha256"], "auditor_source_sha256": bind["source_sha256"],
                "trace_reader_sha256": bind["trace_reader_sha256"], "trace_audit": {"complete": True},
                "objects": []}}
        with self.assertRaisesRegex(client.SessionAuditError, "OBJECT_PROOF_COVERAGE"):
            client.validate_audit_result(result, result["session_id"], 0, manifest, bind)
        # An incomplete trace audit must remain visible when byte proofs are
        # complete; qualification consumes the separate trace flag.
        obs = {"bucket": manifest["observation"]["bucket"], "key": manifest["observation"]["key"],
            "sha256": manifest["observation"]["sha256"], "bytes": manifest["observation"]["bytes"],
            "version_id": "v1", "etag": '"mock"', "verification": "DOWNLOADED_FULL_OBJECT_SHA256"}
        chunk = dict(manifest["chunks"][0], verification="DOWNLOADED_FULL_OBJECT_SHA256",
                     version_id="v1", etag='"mock"')
        audit = result["audit"]
        audit.update({"byte_verification_complete": True, "trace_integrity_status": "INCOMPLETE",
            "object_count": 2, "expected_object_count": 2,
            "total_bytes_full_get_verified": obs["bytes"] + chunk["bytes"],
            "expected_total_bytes": obs["bytes"] + chunk["bytes"],
            "trace_audit": {"complete": False, "identity_coverage": {"complete": False}},
            "objects": [obs, chunk], "supplemental_objects": []})
        result["status"] = "VERIFIED_BYTES_TRACE_INCOMPLETE"
        proof = client.validate_audit_result(result, result["session_id"], 0, manifest, bind)
        self.assertTrue(proof["byte_verification_complete"])
        self.assertEqual(proof["trace_integrity_status"], "INCOMPLETE")
        self.assertFalse(proof["trace_audit"]["complete"])

    def test_partial_full_get_proof_is_preserved_but_not_complete(self):
        _, _, _, manifest = fixture(); bind = binding()
        sid = str(uuid.uuid4()); ref = manifest["observation"]
        object_proof = {"bucket": ref["bucket"], "key": ref["key"], "sha256": ref["sha256"],
            "bytes": ref["bytes"], "version_id": ref.get("version_id"),
            "etag": ref.get("etag"), "verification": "DOWNLOADED_FULL_OBJECT_SHA256"}
        result = {"schema_version": 1, "session_id": sid, "job_number": 1,
            "mode": "ANALYSIS", "status": "PARTIAL", "original_query_request_id": manifest["expected_request_id"],
            "audit": {"attempt": {k: manifest[k] for k in ("campaign_id", "block", "cell_id", "attempt_id")},
                "artifact_prefix": manifest["artifact_prefix"],
                "manifest_sha256": client.sha256_bytes(client.canonical_bytes(manifest)),
                "auditor_code_sha256": bind["code_sha256"], "auditor_source_sha256": bind["source_sha256"],
                "trace_reader_sha256": bind["trace_reader_sha256"],
                "byte_verification_complete": False, "trace_integrity_status": "NOT_RUN",
                "object_count": 1, "expected_object_count": 2,
                "objects": [object_proof], "supplemental_objects": [], "trace_audit": None}}
        proof = client.validate_audit_result(result, sid, 1, manifest, bind)
        self.assertFalse(proof["byte_verification_complete"])
        self.assertEqual(len(proof["objects"]), 1)
        self.assertIsNone(proof["trace_audit"])

    def test_sealed_integrity_summary_contains_only_bound_hash_proofs(self):
        request, observation, receipt, _ = fixture()
        request = dict(request, block="reserve",
                       artifact_prefix=request["artifact_prefix"].replace("/readiness/", "/reserve/"))
        observation = dict(observation, block="reserve")
        receipt = {"artifact": dict(receipt["artifact"], key=request["artifact_prefix"] + "/observation.json")}
        manifest = client.build_schema2_manifest(request, observation, receipt, mode="INTEGRITY_ONLY")
        bind = binding(); sid = str(uuid.uuid4())
        refs = [manifest["observation"], *manifest["chunks"]]
        proofs = [{"key_sha256": client.sha256_bytes(row["key"].encode()),
            "sha256": row["sha256"], "bytes": row["bytes"],
            "version_id": row.get("version_id"), "etag": row.get("etag"),
            "version_state": row.get("version_state", "VERSIONED"),
            "verification_flag": True} for row in refs]
        result = {"schema_version": 1, "session_id": sid, "job_number": 0,
            "mode": "INTEGRITY_ONLY", "status": "VERIFIED_BYTES_TRACE_INCOMPLETE",
            "integrity": {"byte_verification_complete": True, "trace_complete": False,
                "identity_coverage_complete": False, "object_count": len(refs),
                "full_get_bytes": sum(row["bytes"] for row in refs),
                "objects": proofs, "supplemental_objects": [],
                "manifest_sha256": client.sha256_bytes(client.canonical_bytes(manifest)),
                "auditor_code_sha256": bind["code_sha256"],
                "auditor_source_sha256": bind["source_sha256"],
                "trace_reader_sha256": bind["trace_reader_sha256"]}}
        proof = client.validate_audit_result(result, sid, 0, manifest, bind)
        self.assertTrue(proof["integrity_only"])
        self.assertTrue(proof["byte_verification_complete"])
        self.assertFalse(proof["trace_complete"])
        self.assertTrue(all("key" not in row for row in proof["object_proofs"]))




# Null/malformed botocore response envelope regressions.
from botocore.exceptions import (ReadTimeoutError, ClientError, ConnectionClosedError,
    IncompleteReadError, NoCredentialsError)

class FailingS3:
    def __init__(self,error):self.error=error;self.calls=0
    def get_object(self,**kwargs):self.calls+=1;raise self.error

class EnvelopeError(Exception):
    def __init__(self,response):self.response=response

def session(error):
    obj=object.__new__(client.SessionClient)
    obj.s3=FailingS3(error);obj.binding={'bucket':'fixture-only'}
    return obj

class NullResponseTests(unittest.TestCase):
    def assert_failed(self,error,allow_missing):
        obj=session(error)
        with self.assertRaises(client.SessionAuditError) as caught:
            obj._get_json('not-a-real-key',allow_missing=allow_missing)
        self.assertEqual(str(caught.exception),'SESSION_OBJECT_GET_FAILED')
        self.assertIs(caught.exception.__cause__,error)
        self.assertEqual(obj.s3.calls,1,'transport errors must not be retried')

    def test_actual_botocore_read_timeout_preserved_with_and_without_missing_option(self):
        for missing in (False,True):
            with self.subTest(allow_missing=missing):
                error=ReadTimeoutError(endpoint_url='https://example.invalid')
                self.assertIsNone(error.response)
                self.assert_failed(error,missing)

    def test_missing_and_malformed_response_shapes_are_failures(self):
        for response in (None,False,0,'404',[],['404'],{'Error':None},
                         {'Error':[]},{'Error':'NoSuchKey'},
                         {'ResponseMetadata':None},{'ResponseMetadata':[]},
                         {'Error':{'Code':'AccessDenied'},'ResponseMetadata':{'HTTPStatusCode':403}},
                         {'Error':{'Code':None},'ResponseMetadata':{'HTTPStatusCode':None}}):
            for missing in (False,True):
                with self.subTest(response=response,allow_missing=missing):
                    self.assert_failed(EnvelopeError(response),missing)
        self.assert_failed(RuntimeError('no response attribute'),True)

    def test_allow_missing_accepts_only_existing_explicit_not_found_signals(self):
        responses=[{'Error':{'Code':code}} for code in ('NoSuchKey','NotFound','404')]
        responses += [{'ResponseMetadata':{'HTTPStatusCode':404}},
                      {'Error':None,'ResponseMetadata':{'HTTPStatusCode':404}},
                      {'Error':{'Code':'NoSuchKey'},'ResponseMetadata':None}]
        for response in responses:
            with self.subTest(response=response):
                error=ClientError(response,'GetObject') if isinstance(response.get('Error'),dict) and response.get('ResponseMetadata',{}) is not None else EnvelopeError(response)
                obj=session(error)
                self.assertIsNone(obj._get_json('fixture',allow_missing=True))
                self.assertEqual(obj.s3.calls,1)
                self.assert_failed(error,False)


class PollClock:
    def __init__(self): self.now = 0; self.delays = []
    def __call__(self): return self.now
    def sleep(self, delay): self.delays.append(delay); self.now += delay


class PollSequenceS3:
    def __init__(self, items): self.items = list(items); self.calls = 0
    def get_object(self, **kwargs):
        self.calls += 1
        item = self.items.pop(0)
        if isinstance(item, BaseException): raise item
        return item


def poll_response(raw=b'{"ok":true}', **kwargs):
    return {'Body': io.BytesIO(raw), 'ContentLength': len(raw), **kwargs}


def poll_fixture(items):
    obj = object.__new__(client.SessionClient)
    obj.s3 = PollSequenceS3(items); obj.binding = {'bucket': 'poll_fixture', 'session_prefix': 'poll_fixture'}
    obj.clock = PollClock(); obj.sleep = obj.clock.sleep
    return obj


class PollTransportTests(unittest.TestCase):
    def test_connection_failure_then_valid_full_object(self):
        good = poll_response(); obj = poll_fixture([ConnectionClosedError(endpoint_url='https://poll_fixture.invalid'), good])
        result = obj._get_poll_json('poll_fixture-key', deadline=10)
        self.assertTrue(result['ok']); self.assertEqual(obj.s3.calls, 2)
        self.assertEqual(obj.clock.delays, [client.POLL_SECONDS])
        self.assertTrue(good['Body'].closed)
        self.assertEqual(result['_full_get']['bytes'], 11)

    def test_direct_get_still_fails_after_one_call(self):
        error = ConnectionClosedError(endpoint_url='https://poll_fixture.invalid')
        obj = poll_fixture([error, poll_response()])
        with self.assertRaises(client.SessionAuditError) as caught: obj._get_json('poll_fixture-key')
        self.assertIs(caught.exception.__cause__, error); self.assertEqual(obj.s3.calls, 1)

    def test_three_transport_failures_stop_without_absence_or_fourth_read(self):
        errors = [ConnectionClosedError(endpoint_url='https://poll_fixture.invalid') for _ in range(3)]
        obj = poll_fixture([*errors, poll_response()])
        with self.assertRaises(client.SessionAuditError) as caught:
            obj._get_poll_json('poll_fixture-key', deadline=10, allow_missing=True)
        self.assertIs(caught.exception.__cause__, errors[-1]); self.assertEqual(obj.s3.calls, 3)
        self.assertEqual(len(obj.clock.delays), 2)

    def test_stream_failure_closes_first_body_before_new_full_get(self):
        class BrokenBody(io.BytesIO):
            reads = 0
            def read(self, *args):
                self.reads += 1
                if self.reads == 1: return b'{"discarded_partial":'
                raise ReadTimeoutError(endpoint_url='https://poll_fixture.invalid')
        broken = BrokenBody(); good = poll_response(); obj = poll_fixture([{'Body': broken}, good])
        self.assertTrue(obj._get_poll_json('poll_fixture-key', deadline=10)['ok'])
        self.assertTrue(broken.closed); self.assertTrue(good['Body'].closed)
        self.assertEqual(obj.s3.calls, 2)

    def test_expired_deadline_performs_no_get(self):
        obj = poll_fixture([poll_response()])
        with self.assertRaises(client.SessionAuditError): obj._get_poll_json('poll_fixture-key', deadline=0)
        self.assertEqual(obj.s3.calls, 0)

    def test_deadline_during_failed_request_does_not_sleep_or_retry(self):
        error = ConnectionClosedError(endpoint_url='https://poll_fixture.invalid'); obj = poll_fixture([])
        def fail(**kwargs): obj.s3.calls += 1; obj.clock.now = 1; raise error
        obj.s3.get_object = fail
        with self.assertRaises(client.SessionAuditError) as caught:
            obj._get_poll_json('poll_fixture-key', deadline=1)
        self.assertIs(caught.exception.__cause__, error)
        self.assertEqual(obj.s3.calls, 1); self.assertEqual(obj.clock.delays, [])

    def test_short_remaining_deadline_prevents_second_get(self):
        error = ConnectionClosedError(endpoint_url='https://poll_fixture.invalid')
        obj = poll_fixture([error, poll_response()])
        with self.assertRaises(client.SessionAuditError) as caught: obj._get_poll_json('poll_fixture-key', deadline=0.1)
        self.assertIs(caught.exception.__cause__, error)
        self.assertEqual(obj.s3.calls, 1); self.assertEqual(obj.clock.delays, [0.1])

    def test_auth_and_structural_errors_never_retry(self):
        error = ClientError({'Error': {'Code': 'AccessDenied'}, 'ResponseMetadata': {'HTTPStatusCode': 403}}, 'GetObject')
        for bad in (error, poll_response(b'not json'), poll_response(ContentLength=999), {'Body': None}):
            with self.subTest(bad_type=type(bad).__name__):
                obj = poll_fixture([bad, poll_response()])
                with self.assertRaises(client.SessionAuditError): obj._get_poll_json('poll_fixture-key', deadline=10)
                self.assertEqual(obj.s3.calls, 1); self.assertEqual(obj.clock.delays, [])

    def test_explicit_missing_remains_single_read_and_none(self):
        error = ClientError({'Error': {'Code': 'NoSuchKey'}, 'ResponseMetadata': {'HTTPStatusCode': 404}}, 'GetObject')
        obj = poll_fixture([error]); self.assertIsNone(obj._get_poll_json('poll_fixture-key', deadline=10, allow_missing=True))
        self.assertEqual(obj.s3.calls, 1); self.assertEqual(obj.clock.delays, [])

    def test_credentials_and_incomplete_length_errors_do_not_retry(self):
        for error in (NoCredentialsError(), IncompleteReadError(actual_bytes=3, expected_bytes=11)):
            obj = poll_fixture([error, poll_response()])
            with self.assertRaises(client.SessionAuditError) as caught:
                obj._get_poll_json('poll_fixture-key', deadline=10)
            self.assertIs(caught.exception.__cause__, error)
            self.assertEqual(obj.s3.calls, 1); self.assertEqual(obj.clock.delays, [])

    def test_stream_incomplete_length_is_not_a_transport_retry(self):
        class ShortBody(io.BytesIO):
            def read(self, *args): raise IncompleteReadError(actual_bytes=3, expected_bytes=11)
        body = ShortBody(); obj = poll_fixture([{'Body': body}, poll_response()])
        with self.assertRaises(IncompleteReadError): obj._get_poll_json('poll_fixture-key', deadline=10)
        self.assertTrue(body.closed); self.assertEqual(obj.s3.calls, 1)

    def test_size_cap_is_not_retried_and_body_is_closed(self):
        bad = poll_response(); obj = poll_fixture([bad, poll_response()])
        with self.assertRaises(client.SessionAuditError) as caught:
            obj._get_poll_json('poll_fixture-key', deadline=10, max_bytes=4)
        self.assertEqual(str(caught.exception), 'SESSION_OBJECT_SIZE_CAP')
        self.assertTrue(bad['Body'].closed); self.assertEqual(obj.s3.calls, 1)

    def test_actual_result_and_end_poll_recover_only_read_transport(self):
        sid = '00000000-0000-0000-0000-000000000001'
        missing = ClientError({'Error': {'Code': 'NoSuchKey'}}, 'GetObject')
        end = poll_response(json.dumps({'session_id': sid, 'next_job_number': 0}).encode())
        obj = poll_fixture([ConnectionClosedError(endpoint_url='https://poll_fixture.invalid'), missing,
                       ReadTimeoutError(endpoint_url='https://poll_fixture.invalid'), end])
        self.assertIsNone(obj._proof_for_assignment({'session_id': sid, 'job_number': 0}, {}, 10))
        self.assertEqual(obj.s3.calls, 4); self.assertEqual(obj.clock.delays, [0.2, 0.2])

    def test_end_identity_failure_still_stops_without_retry(self):
        sid = '00000000-0000-0000-0000-000000000001'
        missing = ClientError({'Error': {'Code': 'NoSuchKey'}}, 'GetObject')
        obj = poll_fixture([missing, poll_response(b'{"session_id":"wrong","next_job_number":0}')])
        with self.assertRaises(client.SessionAuditError) as caught:
            obj._proof_for_assignment({'session_id': sid, 'job_number': 0}, {}, 10)
        self.assertEqual(str(caught.exception), 'SESSION_END_BINDING_MISMATCH')
        self.assertEqual(obj.s3.calls, 2)

    def test_retry_diagnostics_record_types_without_object_identity(self):
        from operations import ControllerTimings
        with tempfile.TemporaryDirectory() as directory:
            timer = ControllerTimings(directory, 'poll_fixture-attempt')
            class SecretLookingSubclass(ConnectionClosedError): pass
            obj = poll_fixture([SecretLookingSubclass(endpoint_url='https://poll_fixture.invalid'), poll_response()])
            obj.sealed_mode = True
            with timer.activate(): obj._get_poll_json('private-object-key', deadline=10)
            text = timer.path.read_text()
            self.assertIn('auditor_poll_transport_retry_ConnectionClosedError', text)
            self.assertNotIn('private-object-key', text); self.assertNotIn('poll_fixture.invalid', text)
            self.assertNotIn('SecretLookingSubclass', text)
            events = [json.loads(line) for line in text.splitlines()]
            self.assertTrue(any(x.get('name') == 'auditor_poll_readonly_get' and x.get('status') == 'FAILED' for x in events))



if __name__ == '__main__':
    unittest.main()
