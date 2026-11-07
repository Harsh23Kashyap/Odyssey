from __future__ import annotations

import hashlib
import importlib.util
import io
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location("preserve_v9_delta_v2", HERE / "preserve_v9_delta_v2.py")
tool = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(tool)


class FakeSTS:
    def __init__(self, calls, status=200, request_id="sts-id"): self.calls, self.status, self.request_id = calls, status, request_id
    def get_caller_identity(self):
        self.calls.append(("sts", {}))
        return {"Account": tool.ACCOUNT, "Arn": tool.PRINCIPAL, "ResponseMetadata": {"HTTPStatusCode": self.status, "RequestId": self.request_id}}


class FakeS3:
    def __init__(self, calls, body, head_ok=False, get_version="delta-version"):
        self.calls, self.body, self.head_ok, self.get_version = calls, body, head_ok, get_version
    def head_object(self, **kwargs):
        self.calls.append(("head", kwargs))
        v10 = json.loads(self.body)["v10_remote_full_get"]
        if kwargs.get("Key") != v10["key"] or kwargs.get("IfMatch") != v10["etag"]:
            raise AssertionError("HEAD not bound to V10 identity")
        return {"ContentLength": v10["bytes"], "ETag": v10["etag"], "ResponseMetadata": {"HTTPStatusCode": 200, "RequestId": "head-id"}}
    def put_object(self, **kwargs):
        self.calls.append(("put", kwargs))
        assert kwargs["IfNoneMatch"] == "*"
        assert kwargs["ExpectedBucketOwner"] == tool.ACCOUNT
        assert kwargs["ContentLength"] == len(self.body)
        assert kwargs["Body"] == self.body
        return {"ETag": '"delta-etag"', "VersionId": "delta-version", "ResponseMetadata": {"HTTPStatusCode": 200, "RequestId": "put-id"}}
    def get_object(self, **kwargs):
        self.calls.append(("get", kwargs))
        assert kwargs["IfMatch"] == '"delta-etag"'
        assert kwargs["VersionId"] == "delta-version"
        return {"Body": io.BytesIO(self.body), "ETag": '"delta-etag"', "VersionId": self.get_version,
                "ContentLength": len(self.body), "ResponseMetadata": {"HTTPStatusCode": 200, "RequestId": "get-id"}}


class FakeSession:
    def __init__(self, calls, body, head_ok=False, get_version="delta-version", sts_status=200, sts_request_id="sts-id"):
        self.calls, self.body, self.head_ok, self.get_version = calls, body, head_ok, get_version
        self.sts_status, self.sts_request_id = sts_status, sts_request_id
    def client(self, service, **kwargs):
        self.calls.append(("client:" + service, kwargs))
        return FakeSTS(self.calls, self.sts_status, self.sts_request_id) if service == "sts" else FakeS3(self.calls, self.body, self.head_ok, self.get_version)


class PreservationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cap = Path(self.tmp.name).resolve()
        self.delta = (tool.CAP / tool.DELTA_REL).read_bytes()
        self.source_rel = "Q/execution-environment-closure-v1/s3-preservation-v1/preserve_v9_delta_v2.py"
        self.review_rel = "Q/execution-environment-closure-v1/s3-preservation-v1/root-s3-preservation-review-v1.json"
        self.runs_rel = "Q/execution-environment-closure-v1/s3-preservation-v1/runs-v1"
        self.delta_rel = tool.DELTA_REL
        for rel, body in ((self.delta_rel, self.delta), (self.source_rel, (HERE / "preserve_v9_delta_v2.py").read_bytes())):
            p = self.cap / rel; p.parent.mkdir(parents=True, exist_ok=True); p.write_bytes(body)
        self.uploader = (self.cap / self.source_rel).read_bytes()
        self.review = {
            "schema": "execution-environment-v9-delta-root-review-v1",
            "status": "ROOT_REVIEWED_V9_RESTORATION_DELTA_S3_PRESERVATION_V1",
            "delta_ref": {"path": tool.DELTA_REL, "bytes": len(self.delta), "sha256": hashlib.sha256(self.delta).hexdigest()},
            "uploader_ref": {"path": self.source_rel, "bytes": len(self.uploader), "sha256": hashlib.sha256(self.uploader).hexdigest()},
            "bucket": tool.BUCKET, "profile": tool.PROFILE, "region": tool.REGION, "principal_arn": tool.PRINCIPAL,
            "key_template": tool.KEY_PREFIX + "/" + tool.DELTA_SHA + "/{uuid}/restore-delta.json",
            "max_object_bytes": tool.MAX_OBJECT, "max_object_count": 1, "forecast_usd": 0.001, "v10_head_check": False,
            "campaign_admission": False, "deployment_authorized": False, "dispatch_authorized": False,
            "lambda_invoked": False, "archive_eviction_authorized": False,
        }
        self.review_raw = (json.dumps(self.review, sort_keys=True, indent=2) + "\n").encode()
        rp = self.cap / self.review_rel; rp.write_bytes(self.review_raw)
        self.review_sha = hashlib.sha256(self.review_raw).hexdigest()
        self.globals = patch.object(tool, "CAP", self.cap), patch.object(tool, "DELTA_REL", self.delta_rel), patch.object(tool, "REVIEW_REL", self.review_rel), patch.object(tool, "RUNS_REL", self.runs_rel), patch.object(tool, "__file__", str(self.cap / self.source_rel))
        for item in self.globals: item.start()

    def tearDown(self):
        for item in reversed(self.globals): item.stop()
        self.tmp.cleanup()

    def test_one_conditional_put_and_one_version_pinned_full_get(self):
        calls = []; session = FakeSession(calls, self.delta)
        run_id = "1a2b3c4d-5e6f-4789-8abc-def012345678"
        result = tool.execute(self.review_sha, session_factory=lambda: session, run_id=run_id)
        self.assertEqual(result["status"], "DELTA_CONDITIONAL_PUT_AND_FULL_GET_VERIFIED")
        self.assertEqual([name for name, _ in calls if name in ("put", "get", "head")], ["put", "get"])
        put = next(args for name, args in calls if name == "put")
        get = next(args for name, args in calls if name == "get")
        self.assertEqual(put["Key"], get["Key"])
        self.assertTrue(put["Key"].startswith(tool.KEY_PREFIX + "/" + tool.DELTA_SHA + "/" + run_id + "/"))
        self.assertEqual(put["IfNoneMatch"], "*")
        proof = json.loads((self.cap / self.runs_rel / run_id / "final-proof.json").read_text())
        self.assertFalse(proof["archive_eviction_authorized"])
        self.assertEqual(proof["sha256"], tool.DELTA_SHA)
        self.assertEqual(proof["caller_identity"], {"account": tool.ACCOUNT, "arn": tool.PRINCIPAL})
        self.assertEqual(proof["sts_response"]["http_status"], 200)
        self.assertEqual(proof["get_response"], {"http_status": 200, "request_id": "get-id"})

    def test_optional_head_is_exact_v10_conditional_identity_check(self):
        self.review["v10_head_check"] = True
        self.review_raw = (json.dumps(self.review, sort_keys=True, indent=2) + "\n").encode()
        (self.cap / self.review_rel).write_bytes(self.review_raw)
        self.review_sha = hashlib.sha256(self.review_raw).hexdigest()
        calls = []; session = FakeSession(calls, self.delta, True)
        result = tool.execute(self.review_sha, session_factory=lambda: session, run_id="2a2b3c4d-5e6f-4789-8abc-def012345678")
        self.assertEqual(result["status"], "DELTA_CONDITIONAL_PUT_AND_FULL_GET_VERIFIED")
        self.assertEqual([name for name, _ in calls if name in ("put", "get", "head")], ["head", "put", "get"])

    def test_review_cost_and_delta_mismatch_refuse_before_run_creation(self):
        bad = dict(self.review, forecast_usd=0.01001)
        raw = (json.dumps(bad, sort_keys=True, indent=2) + "\n").encode()
        with self.assertRaises(tool.Refusal):
            tool.verify_review(raw, hashlib.sha256(raw).hexdigest(), self.delta, self.uploader)
        bad = dict(self.review, delta_ref=dict(self.review["delta_ref"], sha256="0" * 64))
        raw = (json.dumps(bad, sort_keys=True, indent=2) + "\n").encode()
        with self.assertRaises(tool.Refusal):
            tool.verify_review(raw, hashlib.sha256(raw).hexdigest(), self.delta, self.uploader)

    def test_non_200_or_missing_request_id_refuses_and_keeps_failure_receipt(self):
        calls = []; session = FakeSession(calls, self.delta, sts_status=503)
        run_id = "3a2b3c4d-5e6f-4789-8abc-def012345678"
        with self.assertRaises(tool.Refusal): tool.execute(self.review_sha, session_factory=lambda: session, run_id=run_id)
        run = self.cap / self.runs_rel / run_id
        self.assertTrue((run / "started.json").is_file())
        self.assertTrue((run / "network-intent-01.json").is_file())
        failure = json.loads((run / "failure.json").read_text())
        self.assertEqual(failure["status"], "FAILED_OR_PARTIAL_RETAINED_NO_RETRY")
        with self.assertRaises(tool.Refusal): tool.response_meta({"ResponseMetadata": {"HTTPStatusCode": 200, "RequestId": ""}}, "GET")

    def test_readback_version_must_match_put_version(self):
        calls = []; session = FakeSession(calls, self.delta, get_version="wrong-version")
        run_id = "4a2b3c4d-5e6f-4789-8abc-def012345678"
        with self.assertRaises(tool.Refusal): tool.execute(self.review_sha, session_factory=lambda: session, run_id=run_id)
        run = self.cap / self.runs_rel / run_id
        self.assertFalse((run / "final-proof.json").exists())
        self.assertTrue((run / "failure.json").is_file())


if __name__ == "__main__": unittest.main()
