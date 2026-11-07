from __future__ import annotations

import ast
import hashlib
import http.client
import importlib.util
import json
import sys
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlsplit

HERE = Path(__file__).resolve().parent
CAP = HERE.parents[2]
RUNNER = CAP / "evidence/qualification/current-output-w-hosted-v4/templates/fixture_runner.py"
COMPAT = CAP / "evidence/qualification/memory-probe/full-bootstrap-x86-v9/full_bootstrap_container.py"
COMPAT_SHA256 = "9489cef74201da19497a12c26b05b0a648e890bbeead7219291a8ce2117108ef"
COMPAT_BYTES = 54646


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


module = load_module("w16_output_roundtrip", HERE / "output_roundtrip_v2.py")


class OutputRoundtripV2Tests(unittest.TestCase):
    def setUp(self):
        self.case = {
            "request_id": "w16-request-001",
            "cell": {"format": "ipc"},
            "request": {
                "attempt_id": "w16-attempt-001",
                "artifact_bucket": "fixture-bucket",
                "artifact_prefix": "campaigns/lambda-granular-v3-capture-r10/aux/Wipc-1000-m1769",
                "input_bucket": "fixture-bucket",
                "inputs": [],
                "output_fixture": {"key": "input/fixture.arrow", "etag": '"input-etag"'},
            },
        }

    def valid_records(self, body_path):
        body = Path(body_path).read_bytes()
        digest = hashlib.sha256(body).hexdigest()
        bucket, key = module.output_key_for_case(self.case)
        receipt = {
            "outcome": "VERIFIED", "verification": "FULL_DOWNLOAD_SHA256_MATCH",
            "bucket": bucket, "key": key, "sha256": digest, "bytes": len(body),
            "verification_sha256": digest, "verification_bytes": len(body),
        }
        observation = {
            "request_id": self.case["request_id"],
            "attempt_id": self.case["request"]["attempt_id"],
            "query_success": True, "correctness_success": True,
            "output_success": True, "failure": None,
            "output_publication": {"status": "VERIFIED", "failure": None},
            "output_artifact": receipt,
        }
        events = [
            {"method": "PUT", "status": 200, "bucket": bucket, "key": key,
             "bytes": len(body), "sha256": digest,
             "path": "/results/s3-objects/object-0001.bin"},
            {"method": "GET", "status": 200, "bucket": bucket, "key": key,
             "bytes": len(body), "sha256": digest, "advertised_sha256": digest,
             "output_roundtrip": True, "request_id": self.case["request_id"]},
        ]
        return {"output_success": True, "failure": None}, observation, events

    def test_retained_v11_false_positive_is_rejected(self):
        fixture = CAP / "evidence/qualification/current-output-w-functional-42305368965/download-v1/fixture"
        rid = "linux-fixture-request-Wipc-1000-m1769"
        observation = json.loads((fixture / f"{rid}.observation.json").read_bytes())
        response = json.loads((fixture / f"{rid}.response.json").read_bytes())
        self.assertTrue(observation["query_success"] and observation["correctness_success"])
        self.assertIs(observation["output_success"], False)
        with self.assertRaisesRegex(module.Refused, "OUTPUT_RUNTIME_NOT_VERIFIED"):
            module.validate_output_roundtrip(self.case, response, observation, [], fixture)

    def test_host_validation_uses_actual_container_path_field_and_confines_it(self):
        with tempfile.TemporaryDirectory() as temp:
            fixture = Path(temp)
            body_dir = fixture / "s3-objects"
            body_dir.mkdir()
            body = b"verified output bytes from PUT"
            (body_dir / "object-0001.bin").write_bytes(body)
            response, observation, events = self.valid_records(body_dir / "object-0001.bin")
            module.validate_output_roundtrip(self.case, response, observation, events, fixture)
            events[0]["path"] = "/results/s3-objects/../escape.bin"
            with self.assertRaisesRegex(module.Refused, "OUTPUT_PUT_PATH_NAMESPACE"):
                module.validate_output_roundtrip(self.case, response, observation, events, fixture)

    def test_host_validation_rejects_old_alternate_field_and_symlink(self):
        with tempfile.TemporaryDirectory() as temp:
            fixture = Path(temp)
            body_dir = fixture / "s3-objects"
            body_dir.mkdir()
            target = fixture / "target.bin"
            target.write_bytes(b"verified output bytes from PUT")
            (body_dir / "object-0001.bin").symlink_to(target)
            response, observation, events = self.valid_records(target)
            events[0]["body_path"] = events[0].pop("path")
            with self.assertRaisesRegex(module.Refused, "OUTPUT_PUT_PATH_REQUIRED"):
                module.validate_output_roundtrip(self.case, response, observation, events, fixture)
            events[0]["path"] = "/results/s3-objects/object-0001.bin"
            with self.assertRaisesRegex(module.Refused, "OUTPUT_PUT_BODY_PATH"):
                module.validate_output_roundtrip(self.case, response, observation, events, fixture)

    def test_host_validation_rejects_symlinked_objects_directory(self):
        with tempfile.TemporaryDirectory() as temp:
            fixture = Path(temp) / "fixture"
            fixture.mkdir()
            external = Path(temp) / "external"
            external.mkdir()
            (external / "object-0001.bin").write_bytes(b"verified output bytes from PUT")
            (fixture / "s3-objects").symlink_to(external, target_is_directory=True)
            response, observation, events = self.valid_records(external / "object-0001.bin")
            with self.assertRaisesRegex(module.Refused, "OUTPUT_OBJECTS_DIRECTORY"):
                module.validate_output_roundtrip(self.case, response, observation, events, fixture)

    def test_get_digest_and_duplicate_put_are_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            fixture = Path(temp)
            body_dir = fixture / "s3-objects"
            body_dir.mkdir()
            (body_dir / "object-0001.bin").write_bytes(b"verified output bytes from PUT")
            response, observation, events = self.valid_records(body_dir / "object-0001.bin")
            events[1]["sha256"] = "0" * 64
            with self.assertRaisesRegex(module.Refused, "OUTPUT_GET_IDENTITY"):
                module.validate_output_roundtrip(self.case, response, observation, events, fixture)
            events[1]["sha256"] = observation["output_artifact"]["sha256"]
            with self.assertRaisesRegex(module.Refused, "OUTPUT_PUT_GET_CARDINALITY"):
                module.validate_output_roundtrip(self.case, response, observation, events[0:1] + events, fixture)

    def test_actual_pinned_compat_put_then_patched_get_roundtrip(self):
        compat_bytes = COMPAT.read_bytes()
        self.assertEqual(len(compat_bytes), COMPAT_BYTES)
        self.assertEqual(hashlib.sha256(compat_bytes).hexdigest(), COMPAT_SHA256)
        compat = load_module("w16_pinned_compat", COMPAT)
        source = module.patch_runner(RUNNER.read_text())
        tree = ast.parse(source)
        class_node = next(n for n in ast.walk(tree)
                          if isinstance(n, ast.ClassDef) and n.name == "S3Handler")

        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            input_path = root / "input.bin"
            input_bytes = b"the exact pinned input fixture body"
            input_path.write_bytes(input_bytes)
            input_sha = hashlib.sha256(input_bytes).hexdigest()
            input_key = "input/fixture.arrow"
            output_bucket, output_key = module.output_key_for_case(self.case)
            output_root = root / "results"
            events = []
            parent = compat.s3_handler(
                input_path, output_bucket, input_key, output_root, events,
                expected_input_bytes=len(input_bytes), expected_input_sha256=input_sha,
                total_put_bytes_cap=1024 * 1024,
            )
            class_node.bases = [ast.Name(id="parent", ctx=ast.Load())]
            ns = {
                "parent": parent,
                "Path": Path,
                "hashlib": hashlib,
                "urlsplit": urlsplit,
                "response": compat.response,
                "args": SimpleNamespace(output=output_root),
                "output_keys": {(output_bucket, output_key): {"request_id": self.case["request_id"]}},
                "cases": [self.case],
                "bucket": output_bucket,
                "allowed": {input_key: (input_path, len(input_bytes), input_sha)},
                "s3_events": events,
            }
            exec(compile(ast.fix_missing_locations(ast.Module(body=[class_node], type_ignores=[])),
                         "pinned-patched-S3Handler", "exec"), ns)
            handler_class = ns["S3Handler"]
            server = ThreadingHTTPServer(("127.0.0.1", 0), handler_class)
            server.daemon_threads = True
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                port = server.server_address[1]
                body = b"actual uploaded output returned by patched GET"
                output_path = "/" + output_bucket + "/" + output_key
                conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                conn.request("PUT", output_path, body=body, headers={
                    "Content-Length": str(len(body)), "If-None-Match": "*",
                    "x-amz-meta-sha256": hashlib.sha256(body).hexdigest(),
                })
                put_response = conn.getresponse()
                self.assertEqual(put_response.status, 200)
                put_response.read()
                conn.close()
                put = next(e for e in events if e.get("method") == "PUT")
                self.assertEqual(set(("path", "bytes", "sha256", "etag")) - set(put), set())
                self.assertNotIn("body_path", put)
                self.assertTrue(Path(put["path"]).is_file())
                self.assertEqual(Path(put["path"]).read_bytes(), body)

                conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                conn.request("GET", output_path)
                get_response = conn.getresponse()
                get_body = get_response.read()
                self.assertEqual(get_response.status, 200, get_body)
                self.assertEqual(get_body, body)
                conn.close()
                get_event = next(e for e in events if e.get("method") == "GET" and e.get("key") == output_key)
                self.assertEqual(get_event["sha256"], hashlib.sha256(body).hexdigest())
                self.assertEqual(get_event["advertised_sha256"], get_event["sha256"])
                self.assertTrue(get_event["output_roundtrip"])

                # The patched output branch permits no If-Match, but rejects a wrong one.
                conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                conn.request("GET", output_path, headers={"If-Match": '"wrong"'})
                mismatch = conn.getresponse()
                self.assertEqual(mismatch.status, 412)
                mismatch.read()
                conn.close()

                # Original input GET still requires its exact If-Match and still exposes corruption.
                input_url = "/" + output_bucket + "/" + input_key
                conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                conn.request("GET", input_url)
                missing = conn.getresponse()
                self.assertEqual(missing.status, 412)
                missing.read()
                conn.close()
                conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                conn.request("GET", input_url, headers={"If-Match": '"input-etag"'})
                valid_input = conn.getresponse()
                self.assertEqual(valid_input.status, 200)
                self.assertEqual(valid_input.read(), input_bytes)
                conn.close()
                handler_class.corrupt_next = True
                conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                conn.request("GET", input_url, headers={"If-Match": '"input-etag"'})
                corrupted = conn.getresponse()
                self.assertEqual(corrupted.status, 200)
                self.assertNotEqual(corrupted.read(), input_bytes)
                conn.close()
                self.assertTrue(events[-1]["corrupted_fixture_body"])
            finally:
                server.shutdown()
                server.server_close()
                thread.join(timeout=5)

    def test_patched_runner_compiles_and_requires_output_success(self):
        patched = module.patch_runner(RUNNER.read_text())
        compile(patched, "fixture_runner_w16.py", "exec")
        self.assertIn("_runner_validate_output_roundtrip(case,decoded,obs,s3_events,args.output)", patched)
        self.assertIn("output_case=output_keys.get((b,k))", patched)
        self.assertIn("put.get('path')", patched)
        self.assertNotIn("put.get('body_path')", patched)


if __name__ == "__main__":
    unittest.main()
