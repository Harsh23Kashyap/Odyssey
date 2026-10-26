import base64
import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import uuid

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import handler as core
import session_handler as session
import trace_reader


class S3Error(Exception):
    def __init__(self, code):
        super().__init__(code)
        self.response = {"Error": {"Code": code}, "ResponseMetadata": {"HTTPStatusCode": 404}}


class Body(io.BytesIO):
    def __init__(self, data):
        super().__init__(data)
        self.closed_seen = False

    def close(self):
        self.closed_seen = True
        super().close()


class FakeS3:
    def __init__(self):
        self.objects = {}  # (bucket,key) -> (bytes, etag)
        self.get_calls = []
        self.head_calls = []
        self.put_calls = []
        self.bodies = []
        self.before_result_put = None

    def put_object(self, Bucket, Key, Body, ContentType=None, IfNoneMatch=None):
        self.put_calls.append((Bucket, Key, IfNoneMatch, Body))
        if self.before_result_put and "/results/" in Key:
            self.before_result_put()
        if IfNoneMatch != "*":
            raise AssertionError("session writes must use IfNoneMatch=*")
        if (Bucket, Key) in self.objects:
            error = Exception("already exists")
            error.response = {"Error": {"Code": "PreconditionFailed"}}
            raise error
        self.objects[(Bucket, Key)] = (bytes(Body), '"' + hashlib.md5(bytes(Body)).hexdigest() + '"')
        return {"ETag": self.objects[(Bucket, Key)][1]}

    def get_object(self, Bucket, Key, VersionId=None, IfMatch=None):
        self.get_calls.append((Bucket, Key, VersionId, IfMatch))
        try:
            data, etag = self.objects[(Bucket, Key)]
        except KeyError:
            raise S3Error("NoSuchKey")
        if IfMatch is not None and IfMatch != etag:
            raise ValueError("IfMatch failed")
        body = Body(data)
        self.bodies.append(body)
        return {"Body": body, "ContentLength": len(data), "ETag": etag}

    def head_object(self, Bucket, Key, ChecksumMode=None, VersionId=None):
        self.head_calls.append((Bucket, Key, ChecksumMode, VersionId))
        try:
            data, etag = self.objects[(Bucket, Key)]
        except KeyError:
            raise S3Error("NoSuchKey")
        return {
            "ContentLength": len(data), "ETag": etag,
            "ChecksumSHA256": base64.b64encode(hashlib.sha256(data).digest()).decode("ascii"),
            "ChecksumType": "FULL_OBJECT",
        }


class Context:
    def __init__(self, remaining=900_000, request_id="auditor-request-id"):
        self.remaining = remaining
        self.aws_request_id = request_id

    def get_remaining_time_in_millis(self):
        return self.remaining


class FakeClock:
    def __init__(self):
        self.value = 100.0
        self.on_sleep = None

    def monotonic(self):
        return self.value

    def sleep(self, seconds):
        self.value += seconds
        if self.on_sleep:
            callback, self.on_sleep = self.on_sleep, None
            callback()


class AuditFixture:
    def __init__(self, block="readiness", attempt_id=None):
        self.bucket = "fixture-audit-bucket"
        self.campaign = "fixture-campaign"
        self.block = block
        self.cell = "Q6-fixture-cell"
        self.attempt = attempt_id or str(uuid.uuid4())
        self.prefix = f"campaigns/{self.campaign}/{block}/{self.cell}/{self.attempt}"
        self.request_id = "original-query-request-id-" + self.attempt[-4:]
        self.process_uuid = str(uuid.uuid4())
        self.ids = {key: "fixture-" + key for key in ("build", "config", "data", "reference", "sql", "telemetry")}
        rows = []
        for sequence, kind in enumerate((1, 2)):
            row = {name: 0 for name in trace_reader.NAMES}
            row.update({name: trace_reader.ABSENT for name in trace_reader.NAMES[8:16]})
            row.update(sequence=sequence, offset_ns=sequence + 1, thread_id=1,
                       span_id=7, parent_span_id=0, boundary_id=1, kind=kind,
                       duration_ns=1 if kind == 2 else 0)
            rows.append(row)
        self.chunk = trace_reader.MAGIC + b"".join(
            trace_reader.RECORD.pack(*(row[name] for name in trace_reader.NAMES)) for row in rows)
        self.chunk_sha = hashlib.sha256(self.chunk).hexdigest()
        self.chunk_key = self.prefix + "/trace/chunk-00000000.gtrace"
        self.chunk_ack = {"bucket": self.bucket, "key": self.chunk_key,
                          "bytes": len(self.chunk), "sha256": self.chunk_sha,
                          "version_id": None, "reconciled_existing": False}
        self.trace_index = {
            "schema_version": 3, "enabled": True, "complete": True,
            "invocation_id": self.attempt, "attempted_events": 2,
            "written_events": 2, "boundaries": {"1": "fixture.span"},
            "chunks": [{"ordinal": 0, "filename": "chunk-00000000.gtrace",
                        "sha256": self.chunk_sha, "bytes": len(self.chunk),
                        "events": 2, "first_sequence": 0, "last_sequence": 1}],
            "sink_acknowledgements": [json.dumps(self.chunk_ack, sort_keys=True, separators=(",", ":"))],
        }
        self.observation = {
            "schema_version": 3, "campaign_id": self.campaign, "block": block,
            "cell_id": self.cell, "attempt_id": self.attempt,
            "request_id": self.request_id, "process_uuid": self.process_uuid,
            "identities": self.ids, "original_identities": self.ids,
            "trace_index": self.trace_index,
        }
        self.observation_bytes = json.dumps(self.observation, sort_keys=True, separators=(",", ":")).encode()
        self.observation_sha = hashlib.sha256(self.observation_bytes).hexdigest()
        self.observation_key = self.prefix + "/observation.json"
        self.manifest = {
            "schema_version": 2, "campaign_id": self.campaign, "block": block,
            "cell_id": self.cell, "attempt_id": self.attempt,
            "bucket": self.bucket, "artifact_prefix": self.prefix,
            "expected_request_id": self.request_id,
            "expected_process_uuid": self.process_uuid,
            "worker_schema_version": 3, "trace_schema_version": 3,
            "expected_source_identities": self.ids,
            "observation": {"bucket": self.bucket, "key": self.observation_key,
                            "bytes": len(self.observation_bytes), "sha256": self.observation_sha,
                            "version_id": None},
            "chunks": [{"filename": "chunk-00000000.gtrace", "bucket": self.bucket,
                        "key": self.chunk_key, "bytes": len(self.chunk),
                        "sha256": self.chunk_sha, "version_id": None}],
        }
        if block == "reserve":
            self.manifest["audit_mode"] = "INTEGRITY_ONLY"
        self.s3_objects = {
            (self.bucket, self.observation_key): (self.observation_bytes, '"observation-etag"'),
            (self.bucket, self.chunk_key): (self.chunk, '"chunk-etag"'),
        }


def deployment(s3_bucket="fixture-audit-bucket"):
    reader_sha = hashlib.sha256((HERE / "trace_reader.py").read_bytes()).hexdigest()
    core_deployment = {
        "campaign_id": "fixture-campaign", "bucket": s3_bucket,
        "artifact_prefix": "campaigns/fixture-campaign", "region": "us-east-1",
        "max_total_bytes": 32 * 1024**3 + 21 * 1024**2, "max_chunks": 2048, "max_objects": 4099,
        "max_index_bytes": 4 * 1024**2, "max_chunk_bytes": 8 * 1024**2,
        "max_events": 250_000_000, "min_free_bytes": 2 * 1024**3,
        "timeout_safety_ms": 60_000, "trace_reader_sha256": reader_sha,
        "auditor_source_sha256": core.source_bundle_sha256(), "auditor_code_sha256": "c" * 64,
    }
    config = {
        "bucket": s3_bucket, "region": "us-east-1", "campaign_id": "fixture-campaign",
        "session_prefix": "auditor-sessions/fixture-campaign/v1",
        "max_jobs": 64, "max_session_seconds": 120, "poll_interval_ms": 1_000,
        "min_job_start_ms": 45_000, "end_write_guard_ms": 5_000,
        "session_source_sha256": session.source_closure_sha256(),
        "auditor_code_sha256": "c" * 64, "core_deployment": core_deployment,
    }
    return config


def add_job(s3, config, session_id, job_number, fixture, mode="ANALYSIS"):
    base = config["session_prefix"] + "/" + session_id
    job = {"schema_version": 1, "session_id": session_id,
           "job_number": job_number, "mode": mode, "manifest": fixture.manifest}
    s3.objects[(config["bucket"], f"{base}/jobs/job-{job_number:08d}.json")] = (
        json.dumps(job, sort_keys=True, separators=(",", ":")).encode(), '"job-etag"')
    s3.objects.update(fixture.s3_objects)


def add_close(s3, config, session_id, next_job_number):
    base = config["session_prefix"] + "/" + session_id
    body = {"schema_version": 1, "session_id": session_id,
            "next_job_number": next_job_number}
    s3.objects[(config["bucket"], base + "/CLOSE.json")] = (
        json.dumps(body, sort_keys=True, separators=(",", ":")).encode(), '"close-etag"')


def add_helper_retention(fixture, *, retained=True):
    """Attach a realistic one-row retention receipt/journal to the fixture."""
    index = fixture.trace_index
    index["sink_uploads"] = [{"ordinal": 0, "outcome": "ACKNOWLEDGED_AND_DELETED",
                              "error": None}]
    row = {
        "ordinal": 0, "original_filename": "chunk-00000000.gtrace",
        "expected_bytes": len(fixture.chunk), "expected_sha256": fixture.chunk_sha,
        "matches_index": True,
        "outcome": "RETAINED_UPLOAD" if retained else "ORIGINAL_ACKNOWLEDGED",
    }
    key = fixture.chunk_key
    if retained:
        key = (fixture.prefix + "/trace/retained-chunks/00000000-"
               + fixture.chunk_sha + ".gtrace")
        row["key"] = key
        row["bucket"] = fixture.bucket
        row["bytes"] = len(fixture.chunk)
        row["sha256"] = fixture.chunk_sha
        row["artifact_reference"] = {"bucket": fixture.bucket, "key": key,
                                     "bytes": len(fixture.chunk), "sha256": fixture.chunk_sha,
                                     "version_id": None}
        fixture.manifest["supplemental_objects"] = [{
            "ordinal": 0, "filename": "chunk-00000000.gtrace", "bucket": fixture.bucket,
            "key": key, "bytes": len(fixture.chunk), "sha256": fixture.chunk_sha,
            "version_id": None,
        }]
    else:
        row.update(key=fixture.chunk_key, bucket=fixture.bucket,
                   bytes=len(fixture.chunk), sha256=fixture.chunk_sha,
                   artifact_reference=fixture.chunk_ack)
    receipt_key = fixture.prefix + "/trace/helper-capture-receipt.json"
    journal_key = fixture.prefix + "/trace/retained-chunks.jsonl"
    receipt_ref = {"bucket": fixture.bucket, "key": journal_key,
                   "bytes": 1, "sha256": hashlib.sha256(b"x").hexdigest()}
    receipt = {
        "attempt_id": fixture.attempt, "aws_request_id": fixture.request_id,
        "artifact_prefix": fixture.prefix, "status": "COMPLETE",
        "retained_chunks_complete": True, "retained_chunk_count": 1,
        "retained_chunks": receipt_ref,
        "artifacts": [receipt_ref],
    }
    journal = json.dumps(row, sort_keys=True, separators=(",", ":")).encode() + b"\n"
    # Replace placeholder journal length/hash with the exact journal identity.
    receipt_ref.update(bytes=len(journal), sha256=hashlib.sha256(journal).hexdigest())
    receipt["artifacts"] = [dict(receipt_ref)]
    fixture.manifest["helper_retention"] = {
        "receipt": {"bucket": fixture.bucket, "key": receipt_key,
                    "bytes": 1, "sha256": hashlib.sha256(b"x").hexdigest()},
        "journal": dict(receipt_ref), "retained_chunk_count": 1,
    }
    receipt_bytes = json.dumps(receipt, sort_keys=True, separators=(",", ":")).encode()
    fixture.manifest["helper_retention"]["receipt"].update(
        bytes=len(receipt_bytes), sha256=hashlib.sha256(receipt_bytes).hexdigest())
    fixture.s3_objects[(fixture.bucket, receipt_key)] = (receipt_bytes, '"receipt-etag"')
    fixture.s3_objects[(fixture.bucket, journal_key)] = (journal, '"journal-etag"')
    if retained:
        fixture.s3_objects[(fixture.bucket, key)] = (fixture.chunk, '"retained-etag"')
    # The worker observation contains the finalized inline index. Its bytes and
    # hash are the exact object bound by the submitted manifest.
    fixture.observation_bytes = json.dumps(fixture.observation, sort_keys=True,
                                           separators=(",", ":")).encode()
    fixture.observation_sha = hashlib.sha256(fixture.observation_bytes).hexdigest()
    fixture.manifest["observation"].update(bytes=len(fixture.observation_bytes),
                                           sha256=fixture.observation_sha)
    fixture.s3_objects[(fixture.bucket, fixture.observation_key)] = (
        fixture.observation_bytes, '"observation-etag"')


def body_json(s3, config, session_id, name):
    raw, _ = s3.objects[(config["bucket"], f"{config['session_prefix']}/{session_id}/{name}")]
    return json.loads(raw)


class SessionTests(unittest.TestCase):
    def test_one_session_audits_two_sequential_jobs_and_publishes_immutable_receipts(self):
        s3 = FakeS3(); config = deployment(); session_id = str(uuid.uuid4())
        first = AuditFixture(attempt_id=str(uuid.uuid4()))
        second = AuditFixture(attempt_id=str(uuid.uuid4()))
        add_job(s3, config, session_id, 0, first)
        add_job(s3, config, session_id, 1, second)
        add_close(s3, config, session_id, 2)
        end = session.run_session(session_id, s3, config, Context())
        self.assertEqual(end["status"], "CLOSED")
        self.assertEqual(end["next_job_number"], 2)
        self.assertEqual(end["jobs_succeeded"], 2)
        self.assertEqual(body_json(s3, config, session_id, "results/job-00000000.json")["status"], "VERIFIED")
        result = body_json(s3, config, session_id, "results/job-00000001.json")
        self.assertEqual(result["original_query_request_id"], second.request_id)
        self.assertEqual(result["audit_request_id"], "auditor-request-id")
        self.assertNotEqual(result["original_query_request_id"], result["audit_request_id"])
        self.assertEqual(body_json(s3, config, session_id, "START.json")["audit_request_id"], "auditor-request-id")
        self.assertTrue(all(call[2] == "*" for call in s3.put_calls))
        self.assertTrue(all(body.closed_seen for body in s3.bodies))

    def test_delayed_job_is_long_polled_then_audited(self):
        s3 = FakeS3(); config = deployment(); session_id = str(uuid.uuid4())
        fixture = AuditFixture()
        clock = FakeClock()
        clock.on_sleep = lambda: add_job(s3, config, session_id, 0, fixture)
        add_close(s3, config, session_id, 1)
        # The close marker is published after job zero in the fake clock's wakeup.
        s3.objects.pop((config["bucket"], f"{config['session_prefix']}/{session_id}/CLOSE.json"))
        def insert_both():
            add_job(s3, config, session_id, 0, fixture)
            add_close(s3, config, session_id, 1)
        clock.on_sleep = insert_both
        end = session.run_session(session_id, s3, config, Context(), sleep_fn=clock.sleep, monotonic=clock.monotonic)
        self.assertEqual(end["status"], "CLOSED")
        self.assertEqual(end["jobs_succeeded"], 1)

    def test_expiry_with_insufficient_headroom_writes_end_without_consuming_job(self):
        s3 = FakeS3(); config = deployment(); config["max_session_seconds"] = 60
        config["min_job_start_ms"] = 55_000
        session_id = str(uuid.uuid4())
        fixture = AuditFixture(); add_job(s3, config, session_id, 0, fixture)
        end = session.run_session(session_id, s3, config, Context(70_000))
        self.assertEqual(end["status"], "EXPIRED_INSUFFICIENT_JOB_HEADROOM")
        self.assertEqual(end["next_job_number"], 0)
        self.assertNotIn((config["bucket"], f"{config['session_prefix']}/{session_id}/results/job-00000000.json"), s3.objects)

    def test_duplicate_result_key_is_not_overwritten_and_session_ends_failed(self):
        s3 = FakeS3(); config = deployment(); session_id = str(uuid.uuid4())
        base = f"{config['session_prefix']}/{session_id}"
        old = b'{"old":true}'
        s3.objects[(config["bucket"], base + "/results/job-00000000.json")] = (old, '"old"')
        end = session.run_session(session_id, s3, config, Context())
        self.assertEqual(end["status"], "FAILED")
        self.assertEqual(end["error_code"], "SESSION_JOB_RESULT_ALREADY_EXISTS")
        self.assertEqual(s3.objects[(config["bucket"], base + "/results/job-00000000.json")][0], old)

    def test_wrong_job_number_and_duplicate_session_are_fail_closed(self):
        s3 = FakeS3(); config = deployment(); session_id = str(uuid.uuid4())
        fixture = AuditFixture(); add_job(s3, config, session_id, 0, fixture)
        key = (config["bucket"], f"{config['session_prefix']}/{session_id}/jobs/job-00000000.json")
        job = json.loads(s3.objects[key][0]); job["job_number"] = 1
        s3.objects[key] = (json.dumps(job).encode(), '"job"')
        add_close(s3, config, session_id, 1)
        end = session.run_session(session_id, s3, config, Context())
        self.assertEqual(body_json(s3, config, session_id, "results/job-00000000.json")["error_code"], "SESSION_JOB_IDENTITY_MISMATCH")
        self.assertEqual(end["jobs_failed"], 1)
        with self.assertRaisesRegex(session.SessionRejected, "SESSION_IMMUTABLE_KEY_CONFLICT"):
            session.run_session(session_id, s3, config, Context())

    def test_cross_prefix_job_is_rejected_before_any_worker_object_read(self):
        s3 = FakeS3(); config = deployment(); session_id = str(uuid.uuid4())
        fixture = AuditFixture(); fixture.manifest["artifact_prefix"] = "campaigns/foreign/readiness/cell/" + fixture.attempt
        add_job(s3, config, session_id, 0, fixture); add_close(s3, config, session_id, 1)
        end = session.run_session(session_id, s3, config, Context())
        result = body_json(s3, config, session_id, "results/job-00000000.json")
        self.assertEqual(result["error_code"], "ATTEMPT_PREFIX_MISMATCH")
        self.assertEqual(end["jobs_failed"], 1)
        self.assertFalse(any("/observation.json" in call[1] or "/trace/chunk-" in call[1] for call in s3.get_calls))

    def test_sealed_mode_publishes_only_whitelisted_hashes_counts_and_checks(self):
        s3 = FakeS3(); config = deployment(); session_id = str(uuid.uuid4())
        fixture = AuditFixture(block="reserve")
        add_job(s3, config, session_id, 0, fixture, mode="INTEGRITY_ONLY")
        add_close(s3, config, session_id, 1)
        end = session.run_session(session_id, s3, config, Context())
        result = body_json(s3, config, session_id, "results/job-00000000.json")
        self.assertEqual(end["jobs_succeeded"], 1)
        encoded = json.dumps(result).lower()
        for forbidden in ("duration_ns", "offset_ns", "inclusive_overlapping", "boundary_event_counts", "operator_metrics"):
            self.assertNotIn(forbidden, encoded)
        self.assertTrue(result["integrity"]["objects"])
        self.assertTrue(all(row["verification_flag"] for row in result["integrity"]["objects"]))
        self.assertEqual(result["integrity"]["trace_integrity_complete"], True)
        self.assertNotIn("original_query_request_id", result)

    def test_retained_raw_chunk_is_fully_verified_in_analysis_and_sealed_modes(self):
        for block, mode in (("readiness", "ANALYSIS"), ("reserve", "INTEGRITY_ONLY")):
            s3 = FakeS3(); config = deployment(); session_id = str(uuid.uuid4())
            fixture = AuditFixture(block=block); add_helper_retention(fixture)
            add_job(s3, config, session_id, 0, fixture, mode=mode); add_close(s3, config, session_id, 1)
            session.run_session(session_id, s3, config, Context())
            result = body_json(s3, config, session_id, "results/job-00000000.json")
            self.assertEqual(result["status"], "VERIFIED")
            if mode == "ANALYSIS":
                self.assertEqual(len(result["audit"]["objects"]), 5)  # obs, helper receipt/journal, chunk, retained copy
                self.assertEqual(len(result["audit"]["supplemental_objects"]), 1)
                self.assertTrue(all(row["verification"] == "DOWNLOADED_FULL_OBJECT_SHA256"
                                    for row in result["audit"]["objects"]))
            else:
                proofs = result["integrity"]["supplemental_objects"]
                self.assertEqual(len(proofs), 1)
                self.assertTrue(proofs[0]["verification_flag"])
                self.assertEqual(proofs[0]["etag"], '"retained-etag"')
                self.assertNotIn(fixture.prefix, json.dumps(result))

    def test_e760_helper_receipt_journal_refs_may_omit_default_bucket(self):
        """Match helper_capture.validate_receipt's real e760 reference shape."""
        s3 = FakeS3(); config = deployment(); session_id = str(uuid.uuid4())
        fixture = AuditFixture(); add_helper_retention(fixture, retained=False)
        helper = fixture.manifest["helper_retention"]
        journal_key = helper["journal"]["key"]
        receipt_key = helper["receipt"]["key"]
        journal_bytes = fixture.s3_objects[(fixture.bucket, journal_key)][0]

        # Production helper receipts allow bucket omission on artifact refs,
        # using the request's bound artifact bucket as the default. The actual
        # e760 receipt has this shape; its nested upload receipt still records
        # bucket/key/size/SHA and its journal records all 58 acknowledged rows.
        receipt = {
            "schema_version": 1, "attempt_id": fixture.attempt,
            "aws_request_id": fixture.request_id, "artifact_prefix": fixture.prefix,
            "status": "COMPLETE", "trace_complete": True,
            "resources_complete": True, "archive_complete": True,
            "final_workspace_cleanup": True, "retained_chunks_complete": True,
            "retained_chunk_count": 1,
        }
        nested = json.dumps({"bucket": fixture.bucket, "key": journal_key,
                             "bytes": len(journal_bytes),
                             "sha256": hashlib.sha256(journal_bytes).hexdigest(),
                             "outcome": "ACKNOWLEDGED", "version_id": None},
                            sort_keys=True, separators=(",", ":"))
        receipt["retained_chunks"] = {
            "key": journal_key, "bytes": len(journal_bytes),
            "sha256": hashlib.sha256(journal_bytes).hexdigest(),
            "artifact_reference": nested,
        }
        receipt["artifacts"] = [{
            "key": journal_key, "bytes": len(journal_bytes),
            "sha256": hashlib.sha256(journal_bytes).hexdigest(),
            "artifact_reference": nested,
        }]
        receipt_bytes = json.dumps(receipt, sort_keys=True, separators=(",", ":")).encode()
        fixture.s3_objects[(fixture.bucket, receipt_key)] = (receipt_bytes, '"receipt-etag"')
        helper["receipt"].update(bytes=len(receipt_bytes),
                                 sha256=hashlib.sha256(receipt_bytes).hexdigest())

        add_job(s3, config, session_id, 0, fixture); add_close(s3, config, session_id, 1)
        session.run_session(session_id, s3, config, Context())
        result = body_json(s3, config, session_id, "results/job-00000000.json")
        self.assertEqual(result["status"], "VERIFIED")
        self.assertEqual(result["audit"]["helper_retention_audit"], {
            "complete": True, "retained_chunk_count": 1,
            "retained_upload_count": 0, "original_acknowledged_count": 1})

    def test_actual_e760_helper_receipt_and_journal_match_active_helper_capture(self):
        """Regression over the saved e760 mirrors, with no network or AWS calls."""
        repository = next(parent for parent in HERE.parents
                          if (parent / "Cargo.toml").is_file()
                          and (parent / "python/helper_capture.py").is_file())
        attempt = "e760a375-3e48-40f7-9dc1-39721a7613e4"
        attempt_dir = (repository / "evidence/attempts/readiness/Q6-sf5-m10240-n2" / attempt)
        index = json.loads((attempt_dir / "artifact-index.json").read_bytes())
        objects_by_key = {
            row["source"]["key"]: repository / row["path"]
            for row in index["artifacts"]
            if isinstance(row, dict) and isinstance(row.get("source"), dict)
            and isinstance(row["source"].get("key"), str)
        }
        prefix = ("campaigns/lambda-granular-v3-capture-r10/readiness/"
                  "Q6-sf5-m10240-n2/" + attempt)
        receipt_key = prefix + "/trace/helper-capture-receipt.json"
        journal_key = prefix + "/trace/retained-chunks.jsonl"
        observation_key = prefix + "/observation.json"
        receipt_bytes = objects_by_key[receipt_key].read_bytes()
        journal_bytes = objects_by_key[journal_key].read_bytes()
        observation_bytes = objects_by_key[observation_key].read_bytes()
        receipt = json.loads(receipt_bytes)
        observation = json.loads(observation_bytes)
        request = json.loads((attempt_dir / "request.json").read_bytes())
        plan_path = (repository / "evidence/qualification/in-region-archive-auditor-v1"
                     "/pilot-runner-v1/e760-pilot-preparation-v2/job-plan.json")
        manifest = json.loads(plan_path.read_bytes())["jobs"][0]["manifest"]

        python_path = str(repository / "python")
        inserted = python_path not in sys.path
        if inserted:
            sys.path.insert(0, python_path)
        try:
            import importlib.util
            spec = importlib.util.spec_from_file_location(
                "active_e760_helper_capture_contract", repository / "python/helper_capture.py")
            helper_capture = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(helper_capture)
        finally:
            if inserted:
                sys.path.remove(python_path)

        # This is the production parser that accepted the original helper join.
        self.assertEqual(len(helper_capture.validate_receipt(request, observation, receipt)),
                         len(receipt["artifacts"]))
        safe_chunks = manifest["chunks"]
        helper_refs, helper_plan = core._validate_helper_retention(
            manifest, observation["trace_index"], safe_chunks, prefix,
            request["artifact_bucket"], core.ABSOLUTE_MAX_CHUNK_BYTES)
        summary = core._check_helper_retention(
            receipt_bytes, journal_bytes, helper_refs, helper_plan, observation,
            observation["trace_index"], safe_chunks, prefix, request["artifact_bucket"])
        self.assertEqual(summary, {
            "complete": True, "retained_chunk_count": 58,
            "retained_upload_count": 0, "original_acknowledged_count": 58})

    def test_trace_incomplete_keeps_complete_full_byte_proofs(self):
        s3 = FakeS3(); config = deployment(); session_id = str(uuid.uuid4())
        fixture = AuditFixture(); add_job(s3, config, session_id, 0, fixture); add_close(s3, config, session_id, 1)
        incomplete = {"complete": False, "events": 2, "unfinished_spans": 1,
                      "errors": ["fixture incomplete"], "identity_coverage": {"complete": False, "errors": []}}
        with patch.object(core.trace_reader, "inspect", return_value=incomplete):
            session.run_session(session_id, s3, config, Context())
        result = body_json(s3, config, session_id, "results/job-00000000.json")
        self.assertEqual(result["status"], "VERIFIED_BYTES_TRACE_INCOMPLETE")
        self.assertTrue(result["audit"]["byte_verification_complete"])
        self.assertEqual(len(result["audit"]["objects"]), 2)
        self.assertEqual(result["audit"]["trace_integrity_status"], "INCOMPLETE")

    def test_sealed_supplemental_binding_mismatch_is_fail_closed_without_key_leak(self):
        s3 = FakeS3(); config = deployment(); session_id = str(uuid.uuid4())
        fixture = AuditFixture(block="reserve"); add_helper_retention(fixture)
        fixture.manifest["supplemental_objects"][0]["key"] = "campaigns/foreign/private.gtrace"
        add_job(s3, config, session_id, 0, fixture, mode="INTEGRITY_ONLY"); add_close(s3, config, session_id, 1)
        session.run_session(session_id, s3, config, Context())
        result = body_json(s3, config, session_id, "results/job-00000000.json")
        self.assertEqual(result["status"], "FAILED")
        self.assertNotIn("campaigns/foreign/private.gtrace", json.dumps(result))

    def test_reserve_analysis_mode_rejected_and_nonreserve_integrity_mode_rejected(self):
        for block, mode in (("reserve", "ANALYSIS"), ("readiness", "INTEGRITY_ONLY")):
            s3 = FakeS3(); config = deployment(); session_id = str(uuid.uuid4())
            fixture = AuditFixture(block=block)
            add_job(s3, config, session_id, 0, fixture, mode=mode); add_close(s3, config, session_id, 1)
            session.run_session(session_id, s3, config, Context())
            result = body_json(s3, config, session_id, "results/job-00000000.json")
            self.assertEqual(result["status"], "FAILED")
            self.assertIn(result["error_code"], ("RESERVE_ANALYSIS_MODE_FORBIDDEN", "SEALED_MODE_REQUIRES_RESERVE"))

    def test_error_is_sanitized_and_temporary_audit_directory_is_gone_before_result_put(self):
        s3 = FakeS3(); config = deployment(); session_id = str(uuid.uuid4())
        fixture = AuditFixture(); add_job(s3, config, session_id, 0, fixture); add_close(s3, config, session_id, 1)
        tracked = []
        original = tempfile.TemporaryDirectory
        def track_temp(*args, **kwargs):
            item = original(*args, **kwargs); tracked.append(item); return item
        def before_result():
            self.assertTrue(tracked)
            self.assertTrue(all(not Path(item.name).exists() for item in tracked))
        s3.before_result_put = before_result
        with patch.object(core.tempfile, "TemporaryDirectory", track_temp):
            session.run_session(session_id, s3, config, Context())
        self.assertTrue(all(body.closed_seen for body in s3.bodies))

        s3 = FakeS3(); config = deployment(); session_id = str(uuid.uuid4())
        fixture = AuditFixture(); add_job(s3, config, session_id, 0, fixture); add_close(s3, config, session_id, 1)
        with patch.object(session.auditor_core, "audit_manifest", side_effect=RuntimeError("secret-token-raw-timing")):
            session.run_session(session_id, s3, config, Context())
        result = body_json(s3, config, session_id, "results/job-00000000.json")
        self.assertEqual(result["error_code"], "AUDITOR_INTERNAL_ERROR")
        self.assertNotIn("secret-token-raw-timing", json.dumps(result))

    def test_session_and_job_caps_are_validated_before_io(self):
        s3 = FakeS3(); config = deployment(); config["max_jobs"] = 65
        with self.assertRaisesRegex(session.SessionRejected, "SESSION_CONFIG_LIMITS"):
            session.run_session(str(uuid.uuid4()), s3, config, Context())
        self.assertEqual(s3.put_calls, [])


if __name__ == "__main__":
    unittest.main()
