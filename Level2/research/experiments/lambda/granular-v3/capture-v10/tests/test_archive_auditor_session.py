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

    def test_one_lambda_invocation_full_get_proof_and_close(self):
        request, observation, receipt, manifest = fixture()
        s3 = MemoryS3(); bind = binding(); lam = SessionLambda(s3, bind, manifest)
        with tempfile.TemporaryDirectory() as tmp:
            session = client.SessionClient(tmp, s3, lam, bind,
                session_budget_path=Path(tmp) / "session-budget.jsonl", timeout=2,
                dispatch_admission=lambda row, append: append())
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


if __name__ == "__main__":
    unittest.main()
