#!/usr/bin/env python3
"""Network-free tests for T01 presigned-fetch and runner input gates."""
from __future__ import annotations

import hashlib
import http.client
import importlib.util
import json
import tempfile
import sys
import threading
import time
import unittest
import urllib.error
import urllib.request
import zipfile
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


FETCHER = module_from(HERE / "fetch_sf1_input_v7.py", "t01_fetcher_v3_fake_tests")
RUNNER = module_from(HERE / "run_local_t01_v7.py", "t01_runner_v3_fake_tests")
FINALIZER = module_from(HERE / "finalize_hosted_result_v7.py", "t01_finalizer_v3_fake_tests")
HARNESS = module_from(HERE / "bootstrap_t01_container_v10.py", "t01_harness_v5_fake_tests")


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
        self.bucket = json.loads((HERE / "contract-v7.json").read_bytes())["input"]["bucket"]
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
            "plan": "request-plan-v7.json",
            "container_harness": "bootstrap_t01_container_v10.py",
            "fixture_helper": "exporter_memory_fixture.py",
            "fixture_decoder": "telemetry_memory_fixture.py",
            "fetcher": "fetch_sf1_input_v7.py",
            "derivation": "derive_container_t01.py",
            "runner": "run_local_t01_v7.py",
            "result_finalizer": "finalize_hosted_result_v7.py",
            "workflow": "workflow-candidate-v7.yml",
            "retained_observation_fixture": "fixtures/retained-t5-observation-v1.json",
            "retained_observation_provenance": "fixtures/retained-t5-observation-provenance-v1.json",
        }
        for name in source_names.values():
            target = root / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes((HERE / name).read_bytes())
        contract = json.loads((HERE / "contract-v7.json").read_bytes())
        contract["input"]["bytes"] = 4
        contract["input"]["sha256"] = sha(b"data")
        contract["fixture_decoder"]["path"] = str((root / "telemetry_memory_fixture.py").relative_to(CAP))
        helper_path = root / "exporter_memory_fixture.py"
        contract["fixture_helper"] = {"path": str(helper_path.relative_to(CAP)),
                                       "bytes": helper_path.stat().st_size,
                                       "sha256": sha(helper_path.read_bytes())}
        for key, filename in (("retained_observation_fixture", source_names["retained_observation_fixture"]),
                              ("retained_observation_provenance", source_names["retained_observation_provenance"])):
            path = root / filename
            contract[key] = {"path": str(path.relative_to(CAP)), "bytes": path.stat().st_size,
                             "sha256": sha(path.read_bytes())}
        contract_path = root / "contract-v7.json"
        contract_path.write_text(json.dumps(contract, sort_keys=True), encoding="utf-8")
        plan = json.loads((HERE / "request-plan-v7.json").read_bytes())
        plan["contract_sha256"] = sha(contract_path.read_bytes())
        plan["request"]["inputs"][0]["size_bytes"] = 4
        plan["request"]["inputs"][0]["sha256"] = sha(b"data")
        (root / "request-plan-v7.json").write_text(json.dumps(plan, sort_keys=True), encoding="utf-8")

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
        schema_row = contract["worker_request_schema"]["source_freeze_artifact"]
        freeze_path = CAP / "evidence/source/freeze.json"
        worker_path = CAP / schema_row["path"]
        worker_cas_path = CAP / schema_row["archived_path"]
        for pin_name, pin_path in (("worker_source_freeze", freeze_path),
                                   ("worker_source", worker_path),
                                   ("worker_source_cas", worker_cas_path)):
            raw = pin_path.read_bytes()
            pins[pin_name] = {"path": str(pin_path.relative_to(CAP)), "bytes": len(raw),
                              "sha256": sha(raw)}
        compiled_schema = contract["compiled_worker_request_schema"]
        for pin_name, ref_name in (("compiled_w_source_manifest", "source_manifest_ref"),
                                   ("compiled_w_worker_source", "source_file_ref")):
            pins[pin_name] = dict(compiled_schema[ref_name])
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

    def assert_plan_mutation_rejected(self, mutate, code):
        with tempfile.TemporaryDirectory(dir=CAP, prefix=".t01-request-identity-") as tmp:
            root = Path(tmp)
            _, object_dir, review_path, _ = self.build_temp_case(root)
            plan_path = root / "request-plan-v7.json"
            plan = json.loads(plan_path.read_bytes())
            mutate(plan)
            plan_raw = json.dumps(plan, sort_keys=True).encode()
            plan_path.write_bytes(plan_raw)
            review = json.loads(review_path.read_bytes())
            review["pinned_files"]["plan"] = {
                "path": str(plan_path.relative_to(CAP)), "bytes": len(plan_raw), "sha256": sha(plan_raw)}
            review_raw = json.dumps(review, sort_keys=True).encode()
            review_path.write_bytes(review_raw)
            old_here, old_max = RUNNER.HERE, RUNNER.MAX_OBJECTS
            RUNNER.HERE = root
            RUNNER.MAX_OBJECTS = {"input": (4, sha(b"data")),
                                  "image": (3, sha(b"img")),
                                  "python_overlay": (2, sha(b"ov"))}
            try:
                with self.assertRaisesRegex(ValueError, code):
                    RUNNER.verified_inputs(CAP, review_path, sha(review_raw), object_dir)
            finally:
                RUNNER.HERE, RUNNER.MAX_OBJECTS = old_here, old_max

    def test_stale_attempt_prefix_is_rejected(self):
        self.assert_plan_mutation_rejected(
            lambda plan: plan["request"].update({
                "artifact_prefix": "campaigns/lambda-granular-v3-capture-r10/auxiliary/"
                                  "T01-sf1-m1769-n1/local-t01-sf1-functional-v1-001"}),
            "T01_REQUEST_ARTIFACT_PREFIX_BINDING")

    def test_nested_request_id_is_rejected(self):
        self.assert_plan_mutation_rejected(
            lambda plan: plan["request"].update({"request_id": plan["request_id"]}),
            "T01_NESTED_REQUEST_ID_UNSUPPORTED")

    def test_unknown_worker_request_field_is_rejected(self):
        self.assert_plan_mutation_rejected(
            lambda plan: plan["request"].update({"unfrozen_extension": True}),
            "T01_REQUEST_UNKNOWN_WORKER_FIELD")

    def test_top_level_runtime_request_id_must_match_contract_uuid(self):
        self.assert_plan_mutation_rejected(
            lambda plan: plan.update({"request_id": "t01-local-00000000-0000-0000-0000-000000000000"}),
            "T01_REQUEST_PLAN_BINDING")

    def test_allowlist_tampering_is_detected_against_frozen_rust_source(self):
        with tempfile.TemporaryDirectory(dir=CAP, prefix=".t01-schema-drift-") as tmp:
            root = Path(tmp)
            _, object_dir, review_path, _ = self.build_temp_case(root)
            contract_path = root / "contract-v7.json"
            contract = json.loads(contract_path.read_bytes())
            contract["worker_request_schema"]["fields"].append("request_id")
            contract_raw = json.dumps(contract, sort_keys=True).encode()
            contract_path.write_bytes(contract_raw)
            plan_path = root / "request-plan-v7.json"
            plan = json.loads(plan_path.read_bytes())
            plan["contract_sha256"] = sha(contract_raw)
            plan_raw = json.dumps(plan, sort_keys=True).encode()
            plan_path.write_bytes(plan_raw)
            review = json.loads(review_path.read_bytes())
            review["contract_sha256"] = sha(contract_raw)
            review["pinned_files"]["contract"] = {
                "path": str(contract_path.relative_to(CAP)), "bytes": len(contract_raw), "sha256": sha(contract_raw)}
            review["pinned_files"]["plan"] = {
                "path": str(plan_path.relative_to(CAP)), "bytes": len(plan_raw), "sha256": sha(plan_raw)}
            review_raw = json.dumps(review, sort_keys=True).encode()
            review_path.write_bytes(review_raw)
            old_here, old_max = RUNNER.HERE, RUNNER.MAX_OBJECTS
            RUNNER.HERE = root
            RUNNER.MAX_OBJECTS = {"input": (4, sha(b"data")), "image": (3, sha(b"img")),
                                  "python_overlay": (2, sha(b"ov"))}
            try:
                with self.assertRaisesRegex(ValueError, "WORKER_REQUEST_SCHEMA_SOURCE_DRIFT"):
                    RUNNER.verified_inputs(CAP, review_path, sha(review_raw), object_dir)
            finally:
                RUNNER.HERE, RUNNER.MAX_OBJECTS = old_here, old_max

    def test_compiled_w_schema_is_exact_parent_plus_optional_output_fixture(self):
        with tempfile.TemporaryDirectory(dir=CAP, prefix=".t01-compiled-schema-") as tmp:
            root = Path(tmp)
            _, object_dir, review_path, review_sha = self.build_temp_case(root)
            old_here, old_max = RUNNER.HERE, RUNNER.MAX_OBJECTS
            RUNNER.HERE = root
            RUNNER.MAX_OBJECTS = {"input": (4, sha(b"data")), "image": (3, sha(b"img")),
                                  "python_overlay": (2, sha(b"ov"))}
            try:
                _, plan, _ = RUNNER.verified_inputs(CAP, review_path, review_sha, object_dir)
                contract = json.loads((root / "contract-v7.json").read_bytes())
                self.assertEqual(contract["compiled_worker_request_schema"]["parent_freeze_delta"], {
                    "added_fields": ["output_fixture"], "removed_fields": [],
                    "type_changes": {}, "default_changes": {}})
                self.assertIn("output_fixture", contract["compiled_worker_request_schema"]["defaulted_fields"])
                self.assertNotIn("output_fixture", plan["request"])
                self.assertLessEqual(set(plan["request"]),
                                     set(contract["compiled_worker_request_schema"]["fields"]))
                self.assertLessEqual(set(plan["request"]), set(contract["worker_request_schema"]["fields"]))
            finally:
                RUNNER.HERE, RUNNER.MAX_OBJECTS = old_here, old_max

    def test_full_preflight_reaches_first_staged_object_identity_check(self):
        with tempfile.TemporaryDirectory(dir=CAP, prefix=".t01-full-preflight-") as tmp:
            root = Path(tmp)
            _, object_dir, review_path, review_sha = self.build_temp_case(root)
            (object_dir / "lineitem.parquet").write_bytes(b"evil")
            old_here, old_max = RUNNER.HERE, RUNNER.MAX_OBJECTS
            old_argv = sys.argv
            RUNNER.HERE = root
            RUNNER.MAX_OBJECTS = {"input": (4, sha(b"data")), "image": (3, sha(b"img")),
                                  "python_overlay": (2, sha(b"ov"))}
            sys.argv = ["run_local_t01_v7.py", "--preflight", "--review", str(review_path),
                        "--review-sha256", review_sha, "--object-dir", str(object_dir),
                        "--w-artifact", str(root / "unused-artifact"),
                        "--output", str(root / "unused-output")]
            try:
                with self.assertRaisesRegex(ValueError, "STAGED_OBJECT_IDENTITY:input"):
                    RUNNER.main()
                self.assertFalse((root / "unused-output").exists())
            finally:
                RUNNER.HERE, RUNNER.MAX_OBJECTS, sys.argv = old_here, old_max, old_argv

    def test_pinned_derivation_helper_targets_v10_candidate(self):
        source = (HERE / "derive_container_t01.py").read_text()
        self.assertIn('OUT = HERE / "bootstrap_t01_container_v10.py"', source)
        self.assertNotIn('OUT = HERE / "bootstrap_t01_container_v6.py"', source)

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
                plan_path = root / "request-plan-v7.json"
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
                plan["contract_sha256"] = sha((root / "contract-v7.json").read_bytes())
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


class DigestAndRuntimeProtocolTests(unittest.TestCase):
    def test_preserved_failed_run_observation_matches_measured_fields_not_reference_policy(self):
        fixture_path = HERE / "fixtures/retained-t5-observation-v1.json"
        provenance_path = HERE / "fixtures/retained-t5-observation-provenance-v1.json"
        raw = fixture_path.read_bytes()
        self.assertEqual(len(raw), 91331)
        self.assertEqual(sha(raw), "8e238d0c2359712115f85bf7b71a04e22bb3b51ed20848c7c06af3f162d82931")
        provenance = json.loads(provenance_path.read_bytes())
        self.assertEqual(provenance["source_member"], "container-results/s3-objects/object-0019.bin")
        self.assertEqual(provenance["source_archive"]["run_id"], "42344787178")
        self.assertEqual(provenance["fixture"]["sha256"], sha(raw))
        observation = json.loads(raw)
        plan = json.loads((HERE / "request-plan-v7.json").read_bytes())
        reference = json.loads(plan["request"]["reference_json"])["digest"]
        measured = observation["digest"]
        HARNESS.validate_reference_digest(measured, reference)
        RUNNER.validate_reference_digest(measured, reference)
        self.assertNotIn("float_policy", measured)
        self.assertNotIn("sorted_hash_protocol", measured)
        self.assertEqual(measured["assurance"], "PROBABILISTIC_DIGEST_SCREENING_ONLY")
        self.assertIs(measured["exact_types_supported"], True)

    def test_measured_digest_policy_and_assurance_fail_independently(self):
        plan = json.loads((HERE / "request-plan-v7.json").read_bytes())
        reference = json.loads(plan["request"]["reference_json"])["digest"]
        actual = {key: reference[key] for key in HARNESS.MEASURED_DIGEST_FIELDS}
        actual.update({"assurance": "PROBABILISTIC_DIGEST_SCREENING_ONLY",
                       "exact_types_supported": True})
        HARNESS.validate_reference_digest(actual, reference)
        changed = dict(actual)
        changed["ordered_sha256"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "MEASURED_DIGEST_MISMATCH"):
            HARNESS.validate_reference_digest(changed, reference)
        bad_policy = dict(reference)
        bad_policy["validation_strength"] = "EXACT"
        with self.assertRaisesRegex(ValueError, "REFERENCE_DIGEST_POLICY_MISMATCH"):
            HARNESS.validate_reference_digest(actual, bad_policy)
        bad_assurance = dict(actual)
        bad_assurance["assurance"] = "EXACT_ROW_EQUALITY"
        with self.assertRaisesRegex(ValueError, "ACTUAL_DIGEST_ASSURANCE_MISMATCH"):
            HARNESS.validate_reference_digest(bad_assurance, reference)

    def test_second_runtime_poll_blocks_until_worker_termination_without_error_response(self):
        state = HARNESS.OneInvocationRuntimeState({"request_id": "test"}, "test-request")
        server = HARNESS.ThreadingHTTPServer(("127.0.0.1", 0), HARNESS.runtime_api_handler(state))
        server.daemon_threads = True
        server_thread = threading.Thread(target=server.serve_forever, daemon=True)
        server_thread.start()
        address = server.server_address
        route = "/2018-06-01/runtime/invocation/next"
        try:
            first = http.client.HTTPConnection(address[0], address[1], timeout=3)
            first.request("GET", route)
            first_response = first.getresponse()
            self.assertEqual(first_response.status, 200)
            self.assertEqual(json.loads(first_response.read()), {"request_id": "test"})
            first.close()

            done = threading.Event()
            outcome = {}
            def second_poll():
                connection = http.client.HTTPConnection(address[0], address[1], timeout=4)
                try:
                    connection.request("GET", route)
                    response = connection.getresponse()
                    outcome["status"] = response.status
                    outcome["body"] = response.read()
                except Exception as error:
                    outcome["error"] = type(error).__name__
                finally:
                    connection.close()
                    done.set()
            poll_thread = threading.Thread(target=second_poll, daemon=True)
            poll_thread.start()
            self.assertTrue(state.second_poll_waiting.wait(2))
            self.assertFalse(done.wait(0.1), "second poll returned before worker termination")
            state.worker_terminated.set()
            self.assertTrue(done.wait(3))
            self.assertNotIn("status", outcome, "no error or duplicate invocation response is allowed")
            self.assertIn(outcome.get("error"), {"RemoteDisconnected", "ConnectionResetError", "IncompleteRead"})
            self.assertEqual(state.next_count, 2)
            poll_thread.join(timeout=1)
        finally:
            state.worker_terminated.set()
            server.shutdown()
            server.server_close()
            server_thread.join(timeout=2)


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
    def test_actual_main_binds_contract_v5_review_and_fetcher_pin(self):
        contract_raw = (HERE / "contract-v7.json").read_bytes()
        contract = json.loads(contract_raw)
        fetcher_path = HERE / "fetch_sf1_input_v7.py"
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

            argv = ["fetch_sf1_input_v7.py", "--object", "input", "--review", str(review_path),
                    "--review-sha256", review_sha, "--output", str(output),
                    "--receipt", str(receipt_path)]
            with mock.patch.object(FETCHER, "fetch", side_effect=fake_transport) as fetch_mock, \
                 mock.patch.object(FETCHER, "CONTRACT", HERE / "contract-v7.json"), \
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
            [sys.executable, "-B", str(HERE / "bootstrap_t01_container_v10.py"), "--self-test"],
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
        workflow = (HERE / "workflow-candidate-v7.yml").read_text()
        test_step = workflow.index("Run offline T01 candidate tests before large downloads")
        artifact_download = workflow.index("uses: actions/download-artifact@")
        first_presigned_fetch = workflow.index("Retrieve the exact full SF1 object")
        self.assertLess(test_step, artifact_download)
        self.assertLess(test_step, first_presigned_fetch)
        receipt_name = workflow.index("name: current-t01-fetch-receipts-v7-")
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


class V5RuntimeAndEnvironmentUploadTests(unittest.TestCase):
    CAMPAIGN = "lambda-granular-v3-capture-r10"
    REQUEST_ID = "fixture-runtime-id"
    PREFIX = "campaigns/lambda-granular-v3-capture-r10/auxiliary/T01-test"

    def setUp(self):
        self.environment_id = "12345678-1234-4234-8234-123456789abc"
        self.batch_id = "22345678-1234-4234-8234-123456789abc"
        self.status_id = "32345678-1234-4234-8234-123456789abc"
        self.events = [
            {"type": "platform.runtimeDone", "record": {"requestId": self.REQUEST_ID}},
            {"type": "platform.report", "record": {"requestId": self.REQUEST_ID}},
        ]

    def test_required_lambda_function_version_is_contract_and_child_environment_value(self):
        contract = json.loads((HERE / "contract-v7.json").read_bytes())
        self.assertEqual(contract["local_fixture"]["lambda_function_version"], "$LATEST")
        self.assertEqual(HARNESS.RUNTIME_FUNCTION_VERSION, "$LATEST")
        request = {"spec": {"memory_mb": 1769}, "campaign_id": self.CAMPAIGN,
                   "expected_identities": {"build": "b", "telemetry": "t",
                                           "config": "c", "data": "d"}}
        env = HARNESS.build_worker_environment(
            {"AWS_LAMBDA_FUNCTION_VERSION": "old", "KEEP": "value"}, request,
            "bucket", 1234, 4321, Path("/tls/ca.pem"))
        self.assertEqual(env["AWS_LAMBDA_FUNCTION_VERSION"], "$LATEST")
        self.assertEqual(env["AWS_LAMBDA_FUNCTION_MEMORY_SIZE"], "1769")
        self.assertEqual(env["KEEP"], "value")

    def test_only_exact_attempt_and_uuid_shaped_helper_environment_keys_classify(self):
        status_key = (f"campaigns/{self.CAMPAIGN}/platform-status/"
                      f"{self.environment_id}/{self.status_id}.json")
        raw_key = (f"campaigns/{self.CAMPAIGN}/platform-raw/"
                   f"{self.environment_id}/{self.batch_id}.json")
        self.assertEqual(HARNESS.classify_put_key(self.PREFIX + "/trace/a", self.CAMPAIGN,
                                                  self.PREFIX), "attempt")
        self.assertEqual(HARNESS.classify_put_key(status_key, self.CAMPAIGN, self.PREFIX),
                         "platform-status")
        self.assertEqual(HARNESS.classify_put_key(raw_key, self.CAMPAIGN, self.PREFIX),
                         "platform-raw")
        for key in (f"campaigns/{self.CAMPAIGN}/platform-errors/x/y.json",
                    f"campaigns/{self.CAMPAIGN}/arbitrary/x.json",
                    f"campaigns/{self.CAMPAIGN}/platform-status/not-a-uuid/{self.status_id}.json",
                    f"campaigns/other/platform-status/{self.environment_id}/{self.status_id}.json",
                    "campaigns/lambda-granular-v3-capture-r10/other-attempt/trace/a"):
            with self.subTest(key=key):
                self.assertIsNone(HARNESS.classify_put_key(key, self.CAMPAIGN, self.PREFIX))

    def test_status_and_raw_payloads_must_join_exact_environment_and_runtime_request(self):
        status_key = (f"campaigns/{self.CAMPAIGN}/platform-status/"
                      f"{self.environment_id}/{self.status_id}.json")
        status = json.dumps({"schema_version": 4, "environment_id": self.environment_id}).encode()
        self.assertEqual(HARNESS.validate_environment_upload_payload(
            "platform-status", status_key, status, self.CAMPAIGN, self.REQUEST_ID,
            self.events), self.environment_id)
        raw_key = (f"campaigns/{self.CAMPAIGN}/platform-raw/"
                   f"{self.environment_id}/{self.batch_id}.json")
        raw = json.dumps(self.events, separators=(",", ":")).encode()
        self.assertEqual(HARNESS.validate_environment_upload_payload(
            "platform-raw", raw_key, raw, self.CAMPAIGN, self.REQUEST_ID,
            self.events), self.environment_id)
        with self.assertRaisesRegex(ValueError, "schema/environment"):
            HARNESS.validate_environment_upload_payload(
                "platform-status", status_key,
                json.dumps({"schema_version": 4, "environment_id": self.batch_id}).encode(),
                self.CAMPAIGN, self.REQUEST_ID, self.events)
        with self.assertRaisesRegex(ValueError, "exact fixture"):
            HARNESS.validate_environment_upload_payload(
                "platform-raw", raw_key,
                json.dumps([{**self.events[0], "record": {"requestId": "wrong"}}, self.events[1]]).encode(),
                self.CAMPAIGN, self.REQUEST_ID, self.events)
        with self.assertRaisesRegex(ValueError, "UUID changed"):
            HARNESS.validate_environment_upload_payload(
                "platform-raw", raw_key, raw, self.CAMPAIGN, self.REQUEST_ID,
                self.events, "42345678-1234-4234-8234-123456789abc")

    def test_environment_artifact_join_checks_full_hashes_and_no_unexpected_success_puts(self):
        status_key = (f"campaigns/{self.CAMPAIGN}/platform-status/"
                      f"{self.environment_id}/{self.status_id}.json")
        raw_key = (f"campaigns/{self.CAMPAIGN}/platform-raw/"
                   f"{self.environment_id}/{self.batch_id}.json")
        platform_key = f"{self.PREFIX}/platform/{self.batch_id}-{self.REQUEST_ID}.json"
        objects = {
            status_key: json.dumps({"schema_version": 4, "environment_id": self.environment_id}).encode(),
            raw_key: json.dumps(self.events, separators=(",", ":")).encode(),
            platform_key: json.dumps({"schema_version": 3, "environment_id": self.environment_id,
                                      "events": self.events, "source": "AWS_TELEMETRY_API",
                                      "raw_batch_key": raw_key, "global_capture_complete": False}).encode(),
        }
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            metadata, events = {}, []
            for index, (key, body) in enumerate(objects.items()):
                path = root / f"obj-{index}.json"
                path.write_bytes(body)
                meta = {"bytes": len(body), "sha256": sha(body), "path": str(path)}
                metadata[("bucket", key)] = meta
                events.append({"method": "PUT", "bucket": "bucket", "key": key,
                               "status": 200, **meta})
            result = HARNESS.verify_helper_environment_artifacts(
                metadata, events, "bucket", self.CAMPAIGN, self.PREFIX,
                self.REQUEST_ID, self.events, root)
            self.assertEqual(result["environment_id"], self.environment_id)
            self.assertEqual(result["raw_batch_key"], raw_key)
            self.assertEqual(result["platform_key"], platform_key)
            self.assertEqual(len(result["environment_keys"]), 2)
            saved = json.loads((root / "helper-environment-artifacts.json").read_bytes())
            self.assertEqual(saved["status"], "HELPER_ENVIRONMENT_UPLOADS_FULLY_JOINED_AND_SHA256_VERIFIED")
            expected = {platform_key: {"bytes": metadata[("bucket", platform_key)]["bytes"],
                                       "sha256": metadata[("bucket", platform_key)]["sha256"]},
                        status_key: {"bytes": metadata[("bucket", status_key)]["bytes"],
                                     "sha256": metadata[("bucket", status_key)]["sha256"]},
                        raw_key: {"bytes": metadata[("bucket", raw_key)]["bytes"],
                                  "sha256": metadata[("bucket", raw_key)]["sha256"]}}
            self.assertEqual(HARNESS.validate_successful_put_set(
                events, expected, "bucket", self.PREFIX, result["environment_keys"]), expected)
            with self.assertRaisesRegex(ValueError, "outside the exact"):
                HARNESS.validate_successful_put_set(
                    events + [{"method": "PUT", "bucket": "bucket",
                               "key": f"campaigns/{self.CAMPAIGN}/platform-errors/x/y.json",
                               "bytes": 1, "sha256": "0" * 64}], expected,
                    "bucket", self.PREFIX, result["environment_keys"])
            with self.assertRaisesRegex(ValueError, "set differs"):
                HARNESS.validate_successful_put_set(
                    events[:-1], expected, "bucket", self.PREFIX, result["environment_keys"])

    def test_platform_record_must_name_raw_key_and_exactly_join_events(self):
        key = f"{self.PREFIX}/platform/{self.batch_id}-{self.REQUEST_ID}.json"
        self.assertEqual(HARNESS.classify_put_key(key, self.CAMPAIGN, self.PREFIX), "attempt")
        status_key = (f"campaigns/{self.CAMPAIGN}/platform-status/"
                      f"{self.environment_id}/{self.status_id}.json")
        raw_key = (f"campaigns/{self.CAMPAIGN}/platform-raw/"
                   f"{self.environment_id}/{self.batch_id}.json")
        platform = {"schema_version": 3, "environment_id": self.environment_id,
                    "events": self.events, "source": "AWS_TELEMETRY_API",
                    "raw_batch_key": "wrong", "global_capture_complete": False}
        objects = {
            status_key: json.dumps({"schema_version": 4,
                                    "environment_id": self.environment_id}).encode(),
            raw_key: json.dumps(self.events, separators=(",", ":")).encode(),
            key: json.dumps(platform, separators=(",", ":")).encode(),
        }
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            metadata, events = {}, []
            for index, (object_key, body) in enumerate(objects.items()):
                path = root / f"bad-{index}.json"
                path.write_bytes(body)
                metadata[("bucket", object_key)] = {"bytes": len(body), "sha256": sha(body),
                                                    "path": str(path)}
                events.append({"method": "PUT", "bucket": "bucket", "key": object_key,
                               "status": 200, "bytes": len(body), "sha256": sha(body)})
            with self.assertRaisesRegex(ValueError, "does not join"):
                HARNESS.verify_helper_environment_artifacts(
                    metadata, events, "bucket", self.CAMPAIGN, self.PREFIX,
                    self.REQUEST_ID, self.events, root)

    def test_real_mock_s3_handler_accepts_only_status_raw_and_attempt_routes(self):
        from urllib.request import ProxyHandler, Request, build_opener
        status_key = (f"campaigns/{self.CAMPAIGN}/platform-status/"
                      f"{self.environment_id}/{self.status_id}.json")
        raw_key = (f"campaigns/{self.CAMPAIGN}/platform-raw/"
                   f"{self.environment_id}/{self.batch_id}.json")
        status_body = json.dumps({"schema_version": 4,
                                  "environment_id": self.environment_id}).encode()
        raw_body = json.dumps(self.events, separators=(",", ":")).encode()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            input_path = root / "input.bin"
            input_path.write_bytes(b"input")
            events = []
            server, thread = HARNESS.start_server(HARNESS.s3_handler(
                input_path, "bucket", "input.bin", self.PREFIX, root / "objects", events,
                5, sha(b"input"), 1024 * 1024, self.CAMPAIGN,
                self.REQUEST_ID, self.events))
            http = build_opener(ProxyHandler({}))
            try:
                for key, body in ((status_key, status_body), (raw_key, raw_body),
                                  (self.PREFIX + "/trace/pre-collection.json", b"attempt")):
                    request = Request(f"http://127.0.0.1:{server.server_port}/bucket/{key}",
                                      data=body, method="PUT",
                                      headers={"If-None-Match": "*",
                                               "x-amz-meta-sha256": sha(body)})
                    with http.open(request, timeout=3) as response:
                        self.assertEqual(response.status, 200)
                denied_key = f"campaigns/{self.CAMPAIGN}/platform-errors/{self.environment_id}/x.json"
                request = Request(f"http://127.0.0.1:{server.server_port}/bucket/{denied_key}",
                                  data=b"forbidden", method="PUT",
                                  headers={"If-None-Match": "*",
                                           "x-amz-meta-sha256": sha(b"forbidden")})
                with self.assertRaises(Exception) as raised:
                    http.open(request, timeout=3)
                self.assertEqual(getattr(raised.exception, "code", None), 400)
                self.assertEqual(sum(event.get("method") == "PUT" for event in events), 3)
            finally:
                server.shutdown(); server.server_close(); thread.join(timeout=2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
