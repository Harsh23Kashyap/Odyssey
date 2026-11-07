#!/usr/bin/env python3
"""Network-free tests for T01 presigned-fetch and runner input gates."""
from __future__ import annotations

import hashlib
import importlib.util
import json
import tempfile
import sys
import unittest
import urllib.error
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock
from urllib.parse import urlencode

HERE = Path(__file__).resolve().parent
CAP = HERE.parents[1]


def module_from(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


FETCHER = module_from(HERE / "fetch_sf1_input_v4.py", "t01_fetcher_v3_fake_tests")
RUNNER = module_from(HERE / "run_local_t01_v4.py", "t01_runner_v3_fake_tests")
FINALIZER = module_from(HERE / "finalize_hosted_result_v4.py", "t01_finalizer_v3_fake_tests")
HARNESS = module_from(HERE / "bootstrap_t01_container_v7.py", "t01_harness_v4_fake_tests")


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class FakeResponse:
    status = 200

    def __init__(self, body: bytes, headers: dict[str, str]):
        self.body = body
        self.headers = headers
        self.read_offset = 0

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self, size: int) -> bytes:
        block = self.body[self.read_offset:self.read_offset + size]
        self.read_offset += len(block)
        return block


class FakeOpener:
    def __init__(self, response=None, error=None):
        self.response = response
        self.error = error
        self.calls = 0

    def open(self, _request, timeout):
        self.calls += 1
        if self.error:
            raise self.error
        return self.response


def signed_url(host: str, path: str, *, age_seconds: int = 0, expires: int = 300) -> str:
    date = datetime.now(timezone.utc).replace(microsecond=0)
    from datetime import timedelta
    date -= timedelta(seconds=age_seconds)
    query = urlencode({
        "X-Amz-Algorithm": "AWS4-HMAC-SHA256",
        "X-Amz-Date": date.strftime("%Y%m%dT%H%M%SZ"),
        "X-Amz-Expires": str(expires),
        "X-Amz-Signature": "0" * 64,
    })
    return f"https://{host}{path}?{query}"


class FetcherTests(unittest.TestCase):
    def setUp(self):
        self.bucket = json.loads((HERE / "contract-v4.json").read_bytes())["input"]["bucket"]
        self.key = "unit-test/object.bin"
        self.path = f"/{self.bucket}/{self.key}"
        self.host = "unit-test.example"

    def call(self, url: str, output: Path, opener: FakeOpener,
             *, expected_bytes=4, expected_sha=None, path=None, host=None):
        with mock.patch.object(FETCHER.urllib.request, "build_opener", return_value=opener):
            return FETCHER.fetch(url, host or self.host, path or self.path, output,
                                 expected_bytes, expected_sha or sha(b"data"), self.key)

    def test_exact_body_is_streamed_and_verified(self):
        body = b"data"
        opener = FakeOpener(FakeResponse(body, {"Content-Encoding": "identity",
                                                "Content-Length": "4"}))
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "object.bin"
            result = self.call(signed_url(self.host, self.path), output, opener)
            self.assertEqual(output.read_bytes(), body)
            self.assertEqual(result["sha256"], sha(body))
            self.assertEqual(opener.calls, 1)

    def test_host_path_and_expiry_fail_before_network(self):
        cases = [
            (signed_url("wrong.example", self.path), self.host, self.path, "PRESIGNED_URL_HOST"),
            (signed_url(self.host, "/wrong/object"), self.host, self.path, "PRESIGNED_URL_OBJECT_PATH"),
            (signed_url(self.host, self.path, age_seconds=1000), self.host, self.path,
             "PRESIGNED_URL_LIFETIME"),
            (signed_url(self.host, self.path, expires=901), self.host, self.path,
             "PRESIGNED_URL_LIFETIME"),
        ]
        for url, host, path, code in cases:
            with self.subTest(code=code, url=url):
                opener = FakeOpener()
                with tempfile.TemporaryDirectory() as tmp:
                    with self.assertRaisesRegex(ValueError, code):
                        self.call(url, Path(tmp) / "out", opener, host=host, path=path)
                self.assertEqual(opener.calls, 0)

    def test_redirect_is_not_followed_and_partial_file_is_removed(self):
        url = signed_url(self.host, self.path)
        error = urllib.error.HTTPError(url, 302, "redirect", {}, None)
        opener = FakeOpener(error=error)
        self.assertIsNone(FETCHER.NoRedirect().redirect_request(None, None, 302, "redirect", {}, None))
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "out"
            with self.assertRaisesRegex(ValueError, "PRESIGNED_GET_TRANSPORT_FAILED:HTTPError"):
                self.call(url, output, opener)
            self.assertFalse(output.exists())

    def test_body_digest_and_length_mismatch_are_rejected(self):
        cases = [
            (FakeResponse(b"evil", {"Content-Encoding": "identity", "Content-Length": "4"}),
             sha(b"data"), "PRESIGNED_GET_IDENTITY"),
            (FakeResponse(b"data", {"Content-Encoding": "identity", "Content-Length": "5"}),
             sha(b"data"), "PRESIGNED_GET_LENGTH"),
        ]
        for response, digest, code in cases:
            with self.subTest(code=code), tempfile.TemporaryDirectory() as tmp:
                output = Path(tmp) / "out"
                with self.assertRaisesRegex(ValueError, code):
                    self.call(signed_url(self.host, self.path), output,
                              FakeOpener(response=response), expected_sha=digest)
                self.assertFalse(output.exists())


class RunnerInputTests(unittest.TestCase):
    def build_temp_case(self, root: Path):
        source_names = {
            "plan": "request-plan-v4.json",
            "container_harness": "bootstrap_t01_container_v7.py",
            "fixture_helper": "exporter_memory_fixture.py",
            "fixture_decoder": "telemetry_memory_fixture.py",
            "fetcher": "fetch_sf1_input_v4.py",
            "derivation": "derive_container_t01.py",
            "runner": "run_local_t01_v4.py",
            "result_finalizer": "finalize_hosted_result_v4.py",
            "workflow": "workflow-candidate-v4.yml",
        }
        for name in source_names.values():
            (root / name).write_bytes((HERE / name).read_bytes())
        contract = json.loads((HERE / "contract-v4.json").read_bytes())
        contract["input"]["bytes"] = 4
        contract["input"]["sha256"] = sha(b"data")
        contract["fixture_decoder"]["path"] = str((root / "telemetry_memory_fixture.py").relative_to(CAP))
        contract_path = root / "contract-v4.json"
        contract_path.write_text(json.dumps(contract, sort_keys=True), encoding="utf-8")
        plan = json.loads((HERE / "request-plan-v4.json").read_bytes())
        plan["contract_sha256"] = sha(contract_path.read_bytes())
        plan["request"]["inputs"][0]["size_bytes"] = 4
        plan["request"]["inputs"][0]["sha256"] = sha(b"data")
        (root / "request-plan-v4.json").write_text(json.dumps(plan, sort_keys=True), encoding="utf-8")

        object_dir = root / "objects"
        object_dir.mkdir()
        object_specs = {
            "input": ("lineitem.parquet", b"data", contract["input"]["key"]),
            "image": ("image.tar", b"img", contract["runtime"]["image"]["key"]),
            "python_overlay": ("overlay.tar.gz", b"ov", contract["runtime"]["python_overlay"]["key"]),
        }
        for kind, (filename, body, key) in object_specs.items():
            (object_dir / filename).write_bytes(body)
            receipt_name = {"input": "input-fetch.json", "image": "image-fetch.json",
                            "python_overlay": "overlay-fetch.json"}[kind]
            receipt = {"status": "FULL_OBJECT_SHA256_VERIFIED", "object": kind, "key": key,
                       "bytes": len(body), "sha256": sha(body), "aws_credentials_used": False,
                       "request_url_recorded": False}
            (object_dir / receipt_name).write_text(json.dumps(receipt), encoding="utf-8")

        pins = {}
        for key, filename in source_names.items():
            path = root / filename
            pins[key] = {"path": str(path.relative_to(CAP)), "bytes": path.stat().st_size,
                         "sha256": sha(path.read_bytes())}
        pins["contract"] = {"path": str(contract_path.relative_to(CAP)),
                            "bytes": contract_path.stat().st_size,
                            "sha256": sha(contract_path.read_bytes())}
        tls = RUNNER.TLS_HELPER
        pins["tls_helper"] = {"path": str(tls.relative_to(CAP)), "bytes": tls.stat().st_size,
                              "sha256": sha(tls.read_bytes())}
        review = {"schema": "current-t01-bootstrap-local-root-review-v1",
                  "status": "ROOT_APPROVED_CURRENT_W_T01_LOCAL_BOOTSTRAP_WITNESS",
                  "pinned_files": pins, "contract_sha256": pins["contract"]["sha256"],
                  "lambda_invoked": False, "campaign_admission": False,
                  "benchmark_eligible": False, "performance_claim": False,
                  "local_execution_authorized": True, "ci_execution_authorized": True}
        review_path = root / "review.json"
        review_path.write_text(json.dumps(review, sort_keys=True), encoding="utf-8")
        return contract, object_dir, review_path, sha(review_path.read_bytes())

    def test_runner_accepts_exact_input_and_rejects_changed_input_bytes(self):
        with tempfile.TemporaryDirectory(dir=CAP, prefix=".t01-fake-review-") as tmp:
            root = Path(tmp)
            contract, object_dir, review_path, review_sha = self.build_temp_case(root)
            old_here, old_max = RUNNER.HERE, RUNNER.MAX_OBJECTS
            RUNNER.HERE = root
            RUNNER.MAX_OBJECTS = {"input": (4, sha(b"data")),
                                  "image": (3, sha(b"img")),
                                  "python_overlay": (2, sha(b"ov"))}
            try:
                _, plan, receipts = RUNNER.verified_inputs(CAP, review_path, review_sha, object_dir)
                self.assertEqual(plan["scope"], "LOCAL_T01_SF1_FUNCTIONAL_ONLY")
                self.assertEqual(len(receipts), 3)
                plan_path = root / "request-plan-v4.json"
                plan["contract_sha256"] = "0" * 64
                plan_raw = json.dumps(plan, sort_keys=True).encode()
                plan_path.write_bytes(plan_raw)
                review = json.loads(review_path.read_bytes())
                review["pinned_files"]["plan"] = {
                    "path": str(plan_path.relative_to(CAP)),
                    "bytes": len(plan_raw), "sha256": sha(plan_raw)}
                review_raw = json.dumps(review, sort_keys=True).encode()
                review_path.write_bytes(review_raw)
                with self.assertRaisesRegex(ValueError, "REQUEST_PLAN_CONTRACT_BINDING"):
                    RUNNER.verified_inputs(CAP, review_path, sha(review_raw), object_dir)
                plan["contract_sha256"] = sha((root / "contract-v4.json").read_bytes())
                plan_raw = json.dumps(plan, sort_keys=True).encode()
                plan_path.write_bytes(plan_raw)
                review = json.loads(review_path.read_bytes())
                review["pinned_files"]["plan"]["bytes"] = len(plan_raw)
                review["pinned_files"]["plan"]["sha256"] = sha(plan_raw)
                review_raw = json.dumps(review, sort_keys=True).encode()
                review_path.write_bytes(review_raw)
                (object_dir / "lineitem.parquet").write_bytes(b"evil")
                with self.assertRaisesRegex(ValueError, "STAGED_OBJECT_IDENTITY:input"):
                    RUNNER.verified_inputs(CAP, review_path, sha(review_raw), object_dir)
            finally:
                RUNNER.HERE, RUNNER.MAX_OBJECTS = old_here, old_max


class HostedResultClosureTests(unittest.TestCase):
    def make_case(self, root: Path):
        result_dir = root / "result"
        input_dir = root / "inputs"
        result_dir.mkdir()
        input_dir.mkdir()
        receipt_specs = [
            ("input-fetch.json", "input", "lineitem.parquet", b"input"),
            ("image-fetch.json", "image", "image.tar", b"image"),
            ("overlay-fetch.json", "python_overlay", "overlay.tar.gz", b"overlay"),
        ]
        summaries = []
        for filename, obj, key, body in receipt_specs:
            receipt = {"status": "FULL_OBJECT_SHA256_VERIFIED", "object": obj,
                       "key": key, "bytes": len(body), "sha256": sha(body),
                       "aws_credentials_used": False, "request_url_recorded": False}
            raw = json.dumps(receipt, sort_keys=True).encode()
            (input_dir / filename).write_bytes(raw)
            summaries.append({"object": obj, "receipt_path": filename,
                              "receipt_bytes": len(raw), "receipt_sha256": sha(raw),
                              "object_sha256": sha(body)})
        witness = {"scope": "LOCAL_T01_SF1_FUNCTIONAL_ONLY",
                   "status": "LOCAL_T01_SF1_BOOTSTRAP_FUNCTIONAL_PASSED_NOT_LAMBDA",
                   "runtime": {"lambda_invoked": False},
                   "claims": {"campaign_admission": False},
                   "s3": {"host_presigned_get_receipts": summaries}}
        (result_dir / "witness-v1.json").write_text(json.dumps(witness), encoding="utf-8")
        terminal = {"status": "LOCAL_T01_SF1_FUNCTIONAL_PASSED_NOT_LAMBDA"}
        (result_dir / "terminal.json").write_text(json.dumps(terminal), encoding="utf-8")
        review = {"schema": "current-t01-bootstrap-local-root-review-v1",
                  "status": "ROOT_APPROVED_CURRENT_W_T01_LOCAL_BOOTSTRAP_WITNESS",
                  "local_execution_authorized": True, "ci_execution_authorized": True,
                  "lambda_invoked": False, "campaign_admission": False}
        review_path = root / "root-review.json"
        review_path.write_text(json.dumps(review), encoding="utf-8")
        env = {"T01_GITHUB_REPOSITORY": "owner/repo", "T01_GITHUB_REF": "refs/heads/test",
               "T01_GITHUB_SHA": "a" * 40, "T01_GITHUB_RUN_ID": "12345",
               "T01_GITHUB_RUN_ATTEMPT": "1", "T01_GITHUB_WORKFLOW": "T01 fake test",
               "T01_GITHUB_EVENT_NAME": "workflow_dispatch"}
        return result_dir, input_dir, review_path, env

    def test_copies_exact_receipts_and_binds_run_review_witness(self):
        with tempfile.TemporaryDirectory(dir=CAP, prefix=".t01-finalize-fake-") as tmp:
            root = Path(tmp)
            result_dir, input_dir, review_path, env = self.make_case(root)
            review_sha = sha(review_path.read_bytes())
            result = FINALIZER.close_bundle(result_dir, input_dir, review_path, review_sha, env)
            self.assertEqual(result["receipt_count"], 3)
            provenance = json.loads((result_dir / "hosted-run-provenance.json").read_bytes())
            self.assertEqual(provenance["root_review"]["sha256"], review_sha)
            self.assertEqual(provenance["hosted_run"]["run_id"], "12345")
            for name in FINALIZER.RECEIPTS:
                self.assertEqual((result_dir / name).read_bytes(), (input_dir / name).read_bytes())

    def test_mismatched_witness_receipt_fails_before_copy(self):
        with tempfile.TemporaryDirectory(dir=CAP, prefix=".t01-finalize-fake-") as tmp:
            root = Path(tmp)
            result_dir, input_dir, review_path, env = self.make_case(root)
            witness_path = result_dir / "witness-v1.json"
            witness = json.loads(witness_path.read_bytes())
            witness["s3"]["host_presigned_get_receipts"][0]["receipt_sha256"] = "0" * 64
            witness_path.write_text(json.dumps(witness), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "WITNESS_FETCH_RECEIPT_MISMATCH"):
                FINALIZER.close_bundle(result_dir, input_dir, review_path,
                                       sha(review_path.read_bytes()), env)
            self.assertFalse((result_dir / "input-fetch.json").exists())


class FetcherMainIntegrationTests(unittest.TestCase):
    def test_actual_main_binds_contract_v4_review_and_fetcher_pin(self):
        contract_raw = (HERE / "contract-v4.json").read_bytes()
        contract = json.loads(contract_raw)
        fetcher_path = HERE / "fetch_sf1_input_v4.py"
        with tempfile.TemporaryDirectory(dir=CAP, prefix=".t01-fetch-main-fake-") as tmp:
            root = Path(tmp)
            review_path = root / "review.json"
            output = root / "input.parquet"
            receipt_path = root / "input-fetch.json"
            review = {
                "schema": "current-t01-bootstrap-local-root-review-v1",
                "status": "ROOT_APPROVED_CURRENT_W_T01_LOCAL_BOOTSTRAP_WITNESS",
                "contract_sha256": sha(contract_raw),
                "ci_execution_authorized": True,
                "lambda_invoked": False,
                "campaign_admission": False,
                "pinned_files": {"fetcher": {
                    "path": str(fetcher_path.relative_to(CAP)),
                    "bytes": fetcher_path.stat().st_size,
                    "sha256": sha(fetcher_path.read_bytes())}},
                "presigned_sources": {"input": {
                    "secret_env": "T01_SF1_PRESIGNED_GET_URL",
                    "host": "unit.example", "path": "/bucket/key",
                    "key": contract["input"]["key"],
                    "bytes": contract["input"]["bytes"],
                    "sha256": contract["input"]["sha256"]}},
            }
            review_path.write_text(json.dumps(review), encoding="utf-8")
            review_sha = sha(review_path.read_bytes())

            def fake_transport(_url, _host, _path, destination, expected_bytes, expected_sha, key):
                destination.write_bytes(b"stubbed transport body")
                return {"schema": "current-t01-sf1-input-fetch-v1",
                        "status": "FULL_OBJECT_SHA256_VERIFIED", "key": key,
                        "bytes": expected_bytes, "sha256": expected_sha,
                        "version_id": None, "request_url_recorded": False,
                        "aws_credentials_used": False, "lambda_invoked": False}

            argv = ["fetch_sf1_input_v4.py", "--object", "input", "--review", str(review_path),
                    "--review-sha256", review_sha, "--output", str(output),
                    "--receipt", str(receipt_path)]
            with mock.patch.object(FETCHER, "fetch", side_effect=fake_transport) as fetch_mock, \
                 mock.patch.object(FETCHER, "CONTRACT", HERE / "contract-v4.json"), \
                 mock.patch.object(sys, "argv", argv), \
                 mock.patch.dict(FETCHER.os.environ, {"T01_SF1_PRESIGNED_GET_URL":
                                                      "https://unit.example/presigned"}, clear=False):
                FETCHER.main()
            self.assertEqual(fetch_mock.call_count, 1)
            self.assertTrue(output.is_file())
            receipt = json.loads(receipt_path.read_bytes())
            self.assertEqual(receipt["key"], contract["input"]["key"])
            self.assertEqual(receipt["bytes"], contract["input"]["bytes"])
            self.assertEqual(receipt["sha256"], contract["input"]["sha256"])


class V4RuntimeClosureTests(unittest.TestCase):
    def test_mock_s3_handler_self_test_rejects_put_outside_exact_attempt_prefix(self):
        import subprocess
        result = subprocess.run(
            [sys.executable, "-B", str(HERE / "bootstrap_t01_container_v7.py"), "--self-test"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False, timeout=20)
        self.assertEqual(result.returncode, 0, result.stderr.decode(errors="replace"))
        self.assertIn(b'"worker_started": false', result.stdout)

    def test_successful_puts_exactly_match_verified_attempt_artifacts(self):
        expected = {"attempt/observation.json": {"bytes": 12, "sha256": "a" * 64},
                    "attempt/trace.json": {"bytes": 34, "sha256": "b" * 64}}
        events = [
            {"method": "PUT", "bucket": "bucket", "key": key, **value}
            for key, value in expected.items()]
        self.assertEqual(HARNESS.validate_successful_put_set(events, expected, "bucket", "attempt"),
                         expected)
        cases = [
            (events + [{"method": "PUT", "bucket": "bucket", "key": "other/extra",
                        "bytes": 1, "sha256": "c" * 64}], "outside"),
            (events[:-1], "set differs"),
            (events + [events[0]], "duplicated"),
            ([{**events[0], "sha256": "d" * 64}, events[1]], "set differs"),
        ]
        for altered, message in cases:
            with self.subTest(message=message), self.assertRaisesRegex(ValueError, message):
                HARNESS.validate_successful_put_set(altered, expected, "bucket", "attempt")

    def test_exporter_fixture_imports_the_pinned_decoder_from_fixture_directory(self):
        import subprocess
        result = subprocess.run([sys.executable, "-B", "-c",
            "import sys; sys.path.insert(0, %r); import telemetry_memory_fixture; import exporter_memory_fixture; assert callable(telemetry_memory_fixture.decode_body); assert exporter_memory_fixture.decode_aws_chunked is telemetry_memory_fixture.decode_body" % str(HERE)],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr.decode(errors="replace"))

    def test_workflow_tests_precede_download_and_receipts_artifact_is_json_only(self):
        workflow = (HERE / "workflow-candidate-v4.yml").read_text()
        test_step = workflow.index("Run offline T01 candidate tests before large downloads")
        artifact_download = workflow.index("uses: actions/download-artifact@")
        first_presigned_fetch = workflow.index("Retrieve the exact full SF1 object")
        self.assertLess(test_step, artifact_download)
        self.assertLess(test_step, first_presigned_fetch)
        receipt_name = workflow.index("name: current-t01-fetch-receipts-v4-")
        receipt_start = workflow.rfind("- uses: actions/upload-artifact@", 0, receipt_name)
        receipt_step = workflow[receipt_start:]
        self.assertIn("if: always()", receipt_step)
        for receipt in ("input-fetch.json", "image-fetch.json", "overlay-fetch.json"):
            self.assertIn(receipt, receipt_step)
        for sensitive_or_large in ("lineitem.parquet", "image.tar", "overlay.tar.gz", "PRESIGNED_GET_URL"):
            self.assertNotIn(sensitive_or_large, receipt_step)

    def test_verified_binary_entrypoints_exist_at_guest_paths_under_input_mount(self):
        runner = RUNNER
        with tempfile.TemporaryDirectory() as tmp:
            stage = Path(tmp) / "stage"
            binaries = stage / "bin-input"
            binaries.mkdir(parents=True)
            worker_bytes = b"fixture-worker-bytes"
            launcher_bytes = b"fixture-launcher-bytes"
            (binaries / "bootstrap").write_bytes(worker_bytes)
            (binaries / "telemetry-limit-launcher").write_bytes(launcher_bytes)
            contract = {"current_w_build": {
                "worker_elf": {"sha256": sha(worker_bytes), "bytes": len(worker_bytes)},
                "launcher_sha256": sha(launcher_bytes)}}
            runner.stage_guest_entrypoints(stage, contract)
            self.assertEqual((stage / "bootstrap").read_bytes(), worker_bytes)
            self.assertEqual((stage / "telemetry-limit-launcher").read_bytes(), launcher_bytes)
            helper = binaries / "telemetry-extension"
            helper.write_bytes(b"fixture-extension-helper")
            runtime, source_root = stage / "runtime", stage / "sources"
            tls_dir, results = stage / "tls", stage / "results"
            for directory in (runtime, source_root, tls_dir, results):
                directory.mkdir()
            mounts = runner.fixture_mounts(stage, runtime, source_root, HERE,
                                           binaries, tls_dir, results)
            self.assertIn((stage, "/input", True), mounts)
            self.assertIn((binaries, "/opt/granular-telemetry", True), mounts)
            self.assertEqual(mounts[0][0] / "bootstrap", stage / "bootstrap")
            self.assertEqual(mounts[0][0] / "telemetry-limit-launcher",
                             stage / "telemetry-limit-launcher")
            self.assertEqual(mounts[4][0] / "telemetry-extension", helper)


if __name__ == "__main__":
    unittest.main(verbosity=2)
