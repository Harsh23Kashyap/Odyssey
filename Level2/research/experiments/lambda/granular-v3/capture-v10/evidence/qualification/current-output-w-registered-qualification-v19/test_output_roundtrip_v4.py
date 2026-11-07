from __future__ import annotations

import ast
import hashlib
import http.client
import importlib.util
import json
import os
import sys
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from types import ModuleType, SimpleNamespace
from urllib.parse import urlsplit, parse_qsl

HERE = Path(__file__).resolve().parent
CAP = HERE.parents[2]
RUNNER = CAP / "evidence/qualification/current-output-w-hosted-v4/templates/fixture_runner.py"
COMPAT = CAP / "evidence/qualification/memory-probe/full-bootstrap-x86-v9/full_bootstrap_container.py"
COMPAT_SHA256 = "9489cef74201da19497a12c26b05b0a648e890bbeead7219291a8ce2117108ef"
COMPAT_BYTES = 54646


def load_module(name, path):
    module = ModuleType(name)
    module.__file__ = str(path)
    sys.modules[name] = module
    exec(compile(Path(path).read_bytes(), str(path), "exec"), module.__dict__)
    return module


module = ModuleType("w19_output_roundtrip")
module.__file__ = str(HERE / "output_roundtrip_v4.py")
sys.modules[module.__name__] = module
exec(compile((HERE / "output_roundtrip_v4.py").read_bytes(), module.__file__, "exec"), module.__dict__)


class OutputRoundtripV4Tests(unittest.TestCase):
    def setUp(self):
        self.case = {
            "request_id": "w18-request-001",
            "cell": {"format": "ipc"},
            "request": {
                "attempt_id": "w18-attempt-001",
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
            "output_publication": {"status": "VERIFIED", "failure": None,
                                   "destination": {"bucket": bucket, "key": key}},
            "output_artifact": receipt,
            "artifact_key": self.case["request"]["artifact_prefix"]+"/observation.json",
        }
        events = [
            {"method": "PUT", "status": 200, "bucket": bucket, "key": key,
             "bytes": len(body), "sha256": digest,
             "path": "/results/s3-objects/s3-objects/object-0001.bin"},
            {"method": "GET", "status": 200, "bucket": bucket, "key": key,
             "bytes": len(body), "sha256": digest, "advertised_sha256": digest,
             "output_roundtrip": True, "request_id": self.case["request_id"]},
        ]
        response = {"request_id": self.case["request_id"],
                    "attempt_id": self.case["request"]["attempt_id"],
                    "query_success": True, "correctness_success": True, "failure": None,
                    "artifact": {"bucket": self.case["request"]["artifact_bucket"],
                                 "key": self.case["request"]["artifact_prefix"]+"/observation.json",
                                 "outcome": "ACKNOWLEDGED"}}
        observation["artifact_key"] = response["artifact"]["key"]
        observation_raw=json.dumps(observation,sort_keys=True,separators=(",",":")).encode()
        response["artifact"]["bytes"]=len(observation_raw)
        response["artifact"]["sha256"]=hashlib.sha256(observation_raw).hexdigest()
        return response, observation, events

    def durable_events(self,path):
        patched=module.patch_runner(RUNNER.read_text())
        tree=ast.parse(patched)
        node=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=="_DurableEvents")
        ns={"Path":Path,"json":json,"os":os}
        exec(compile(ast.fix_missing_locations(ast.Module(body=[node],type_ignores=[])),"durable-events","exec"),ns)
        return ns["_DurableEvents"](path)

    def test_retained_w16_output_failure_is_rejected(self):
        fixture = CAP / "evidence/qualification/current-output-w-registered-qualification-v16/failed-run-42347918102/artifact/fixture"
        rid = "linux-fixture-request-Wipc-1000-m10240"
        observation = json.loads((fixture / "s3-objects/s3-objects/object-0014.bin").read_bytes())
        response = json.loads((fixture / f"{rid}.response.json").read_bytes())
        artifact_key=response["artifact"]["key"]
        prefix=artifact_key.rsplit("/",1)[0]
        attempt=response["attempt_id"]
        case={"request_id":rid,"cell":{"format":"ipc"},"request":{"attempt_id":attempt,
              "artifact_bucket":response["artifact"]["bucket"],"artifact_prefix":prefix}}
        self.assertTrue(observation["query_success"] and observation["correctness_success"])
        self.assertIs(observation["output_success"], False)
        with self.assertRaisesRegex(module.Refused, "OUTPUT_OBSERVATION_NOT_SUCCESS"):
            module.validate_output_roundtrip(case, response, observation, [], fixture)


    def test_actual_w17_first_case_full_success_and_mutations(self):
        golden = HERE / "golden-w17-first-success-v1"
        contract = json.loads((HERE / "qualification-inputs-v1.json").read_bytes())
        ref = contract["golden_w17_fixture"]
        provenance_path = golden / "provenance.json"
        provenance_raw = provenance_path.read_bytes()
        self.assertEqual(len(provenance_raw), ref["provenance"]["bytes"])
        self.assertEqual(hashlib.sha256(provenance_raw).hexdigest(), ref["provenance"]["sha256"])
        provenance = json.loads(provenance_raw)
        self.assertEqual(provenance["schema"], "w17-real-output-roundtrip-golden-v1")
        low_contract = json.loads((HERE / "qualification-inputs-v1.json").read_bytes())
        self.assertEqual(low_contract["qualification_scope"], "SAME_PREBUILT_WORKER_LOCAL_AL2023_LOW_MEMORY_CONFIGURATION_FUNCTIONAL_ONLY")
        self.assertEqual(low_contract["memory_contract"]["simulated_lambda_memory_mb"], 1769)
        self.assertEqual(low_contract["golden_w17_fixture"]["qualification_role"], "OUTPUT_PROTOCOL_REGRESSION_ONLY_NOT_W19_LOW_MEMORY_QUALIFICATION")
        rows = {row["path"]: row for row in provenance["members"]}
        for rel, row in rows.items():
            data = (golden / rel).read_bytes()
            self.assertEqual(len(data), row["bytes"], rel)
            self.assertEqual(hashlib.sha256(data).hexdigest(), row["sha256"], rel)
        case = json.loads((golden / "case.json").read_bytes())
        response_raw = (golden / "response.json").read_bytes()
        observation_raw = (golden / "observation.json").read_bytes()
        response = json.loads(response_raw)
        observation = json.loads(observation_raw)
        events = [json.loads(line) for line in (golden / "s3-events.jsonl").read_text().splitlines() if line]
        self.assertEqual(case["request"]["artifact_prefix"], provenance["artifact_prefix"])
        self.assertEqual(response["artifact"]["key"], provenance["expected_observation_key"])
        self.assertEqual(response["artifact"]["key"], case["request"]["artifact_prefix"] + "/observation.json")
        self.assertEqual(case["cell"]["memory_mb"], 10240)  # Golden high-memory case validates only the shared output protocol.
        self.assertTrue(observation["output_success"])
        self.assertIn(observation.get("failure"),(None,{}))
        module.validate_output_roundtrip(case, response, observation, events, golden, observation_raw)

        bad_key = json.loads(response_raw)
        bad_key["artifact"]["key"] = case["request"]["artifact_prefix"] + "/" + case["request"]["attempt_id"] + "/observation.json"
        with self.assertRaisesRegex(module.Refused, "OUTPUT_RUNTIME_ARTIFACT_BINDING"):
            module.validate_output_roundtrip(case, bad_key, observation, events, golden, observation_raw)
        for field, value in (("sha256", "0" * 64), ("bytes", response["artifact"]["bytes"] + 1)):
            changed = json.loads(response_raw)
            changed["artifact"][field] = value
            with self.assertRaisesRegex(module.Refused, "OUTPUT_RUNTIME_ARTIFACT_BYTES_HASH"):
                module.validate_output_roundtrip(case, changed, observation, events, golden, observation_raw)
        bad_observation = json.loads(observation_raw)
        bad_observation["output_artifact"]["key"] += ".tampered"
        with self.assertRaisesRegex(module.Refused, "OUTPUT_RECEIPT_DESTINATION"):
            module.validate_output_roundtrip(case, response, bad_observation, events, golden, observation_raw)
        for field, value in (("sha256", "0" * 64), ("bytes", observation["output_artifact"]["bytes"] + 1)):
            changed = json.loads(observation_raw)
            changed["output_artifact"][field] = value
            with self.assertRaisesRegex(module.Refused, "OUTPUT_RECEIPT_HASH_SIZE"):
                module.validate_output_roundtrip(case, response, changed, events, golden, observation_raw)

    def test_host_validation_uses_actual_container_path_field_and_confines_it(self):
        with tempfile.TemporaryDirectory() as temp:
            fixture = Path(temp)
            body_dir = fixture / "s3-objects" / "s3-objects"
            body_dir.mkdir(parents=True)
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
            body_dir = fixture / "s3-objects" / "s3-objects"
            body_dir.mkdir(parents=True)
            target = fixture / "target.bin"
            target.write_bytes(b"verified output bytes from PUT")
            (body_dir / "object-0001.bin").symlink_to(target)
            response, observation, events = self.valid_records(target)
            events[0]["body_path"] = events[0].pop("path")
            with self.assertRaisesRegex(module.Refused, "OUTPUT_PUT_PATH_REQUIRED"):
                module.validate_output_roundtrip(self.case, response, observation, events, fixture)
            events[0]["path"] = "/results/s3-objects/s3-objects/object-0001.bin"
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

    def test_failure_only_workflow_artifact_is_small_and_scope_limited(self):
        workflow = (HERE / "workflow-candidate-v1.yml").read_text()
        self.assertIn("name: current-output-w-output-roundtrip-v19-${{ github.run_id }}", workflow)
        self.assertIn("name: current-output-w-output-roundtrip-v19-failure-${{ github.run_id }}", workflow)
        self.assertIn("if: always()", workflow)
        self.assertIn("if: failure()", workflow)
        self.assertIn("fixture/s3-events.jsonl", workflow)
        self.assertIn("runtime-logs/functional-W-matrix.stderr", workflow)
        self.assertNotIn("image.tar", workflow)
        self.assertNotIn("private-tls", workflow)

    def test_get_digest_and_duplicate_put_are_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            fixture = Path(temp)
            body_dir = fixture / "s3-objects" / "s3-objects"
            body_dir.mkdir(parents=True)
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
            events = self.durable_events(root/"s3-events.jsonl")
            parent = compat.s3_handler(
                input_path, output_bucket, input_key, output_root / "s3-objects", events,
                expected_input_bytes=len(input_bytes), expected_input_sha256=input_sha,
                total_put_bytes_cap=1024 * 1024,
            )
            class_node.bases = [ast.Name(id="parent", ctx=ast.Load())]
            ns = {
                "parent": parent,
                "Path": Path,
                "hashlib": hashlib,
                "urlsplit": urlsplit,
                "parse_qsl": parse_qsl,
                "BaseHTTPRequestHandler": BaseHTTPRequestHandler,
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
                self.assertEqual(put_response.getheader("x-amz-version-id"),"fixture-object-v1")
                put_response.read()
                conn.close()
                put = next(e for e in events if e.get("method") == "PUT")
                self.assertEqual(set(("path", "bytes", "sha256", "etag")) - set(put), set())
                self.assertNotIn("body_path", put)
                self.assertTrue(Path(put["path"]).is_file())
                self.assertEqual(Path(put["path"]).read_bytes(), body)

                conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                conn.request("GET", output_path+"?versionId=fixture-object-v1&x-id=GetObject")
                get_response = conn.getresponse()
                self.assertEqual(get_response.status, 200)
                self.assertEqual(get_response.getheader("x-amz-version-id"),"fixture-object-v1")
                get_body = get_response.read()
                self.assertEqual(get_body, body)
                conn.close()
                for query, expected in [
                    ("versionId=wrong&x-id=GetObject",400),
                    ("versionId=fixture-object-v1&versionId=fixture-object-v1&x-id=GetObject",400),
                    ("versionId=fixture-object-v1&x-id=GetObject&x-id=GetObject",400),
                    ("versionId=fixture-object-v1&x-id=PutObject",400),
                    ("versionId=fixture-object-v1&unknown=1",400),
                ]:
                    conn=http.client.HTTPConnection("127.0.0.1",port,timeout=5)
                    conn.request("GET",output_path+"?"+query)
                    rejected=conn.getresponse(); self.assertEqual(rejected.status,expected)
                    rejected.read(); conn.close()
                conn=http.client.HTTPConnection("127.0.0.1",port,timeout=5)
                conn.request("GET","/"+output_bucket+"/unlisted/object.bin")
                unlisted=conn.getresponse(); self.assertEqual(unlisted.status,403)
                unlisted.read(); conn.close()
                self.assertEqual(events[-1]["reason"],"FIXTURE_GET_NOT_ALLOWLISTED")
                self.assertEqual([e["status"] for e in events if e.get("reason") in
                                  ("OUTPUT_QUERY_REJECTED","OUTPUT_VERSION_REJECTED")], [400,400,400,400,400])
                self.assertEqual(events[-5]["reason"],"OUTPUT_QUERY_REJECTED")
                unknown_event=next(e for e in events if e.get("reason")=="OUTPUT_QUERY_REJECTED" and e.get("query") and e["query"][-1][0]=="unknown")
                self.assertEqual(unknown_event["query"],[('versionId','fixture-object-v1'),('unknown','1')])
                persisted=[json.loads(line) for line in (root/"s3-events.jsonl").read_text().splitlines()]
                self.assertEqual(persisted,json.loads(json.dumps(events)))
                self.assertTrue(any(e.get("reason")=="OUTPUT_QUERY_REJECTED" and e.get("status")==400 for e in persisted))
                self.assertTrue(any(e.get("reason")=="FIXTURE_GET_NOT_ALLOWLISTED" and e.get("status")==403 for e in persisted))
                get_event = next(e for e in events if e.get("method") == "GET" and e.get("key") == output_key)
                self.assertEqual(get_event["sha256"], hashlib.sha256(body).hexdigest())
                self.assertEqual(get_event["advertised_sha256"], get_event["sha256"])
                self.assertTrue(get_event["output_roundtrip"])
                self.assertEqual(get_event["version_id"], "fixture-object-v1")
                reverse= http.client.HTTPConnection("127.0.0.1",port,timeout=5)
                reverse.request("GET",output_path+"?x-id=GetObject&versionId=fixture-object-v1")
                reverse_response=reverse.getresponse(); self.assertEqual(reverse_response.status,200)
                self.assertEqual(reverse_response.getheader("x-amz-version-id"),"fixture-object-v1")
                self.assertEqual(reverse_response.read(),body); reverse.close()
                other_key="campaigns/lambda-granular-v3-capture-r10/aux/Wipc-1000-m1769/trace/other.bin"
                conn=http.client.HTTPConnection("127.0.0.1",port,timeout=5)
                other_body=b'non-output object'
                conn.request("PUT","/"+output_bucket+"/"+other_key,body=other_body,headers={
                    "Content-Length":str(len(other_body)),"If-None-Match":"*",
                    "x-amz-meta-sha256":hashlib.sha256(other_body).hexdigest()})
                nonoutput=conn.getresponse(); self.assertEqual(nonoutput.status,200)
                self.assertIsNone(nonoutput.getheader("x-amz-version-id")); nonoutput.read(); conn.close()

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
                self.assertIsNone(valid_input.getheader("x-amz-version-id"))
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
                conn=http.client.HTTPConnection("127.0.0.1",port,timeout=5)
                conn.request("GET",input_url+"?versionId=fixture-object-v1")
                versioned_input=conn.getresponse(); self.assertEqual(versioned_input.status,400)
                versioned_input.read(); conn.close()
                self.assertEqual(events[-1]["reason"],"INPUT_VERSION_QUERY_REJECTED")
            finally:
                server.shutdown()
                server.server_close()
                thread.join(timeout=5)

    def test_patched_runner_compiles_and_persists_events_as_they_arrive(self):
        patched = module.patch_runner(RUNNER.read_text())
        compile(patched, "fixture_runner_w16.py", "exec")
        self.assertIn("_runner_validate_output_roundtrip(case,decoded,obs,s3_events,args.output,observation_raw)", patched)
        self.assertIn("output_case=output_keys.get((b,k))", patched)
        self.assertIn("put.get('path')", patched)
        self.assertNotIn("put.get('body_path')", patched)
        self.assertIn("class _DurableEvents(list)",patched)
        self.assertIn("s3_events=_DurableEvents(args.output/'s3-events.jsonl')",patched)
        self.assertIn("stream.flush(); os.fsync(stream.fileno())",patched)
        self.assertIn("Path(args.output/(rid+'.observation.json')).write_bytes(observation_raw)",patched)
        self.assertIn("self.send_header('X-Amz-Version-Id','fixture-object-v1')",patched)
        self.assertIn("BaseHTTPRequestHandler.send_header(self,keyword,value)",patched)
        self.assertIn("failure.json",patched)
        self.assertLess(patched.index("Path(args.output/(rid+'.response.json')).write_bytes(raw)"),
                        patched.index("observation_raw=Path(meta['path']).read_bytes()"))
        self.assertLess(patched.index("Path(args.output/(rid+'.observation.json')).write_bytes(observation_raw)"),
                        patched.index("output runtime response not successful: '+rid"))

    def test_runtime_observation_pointer_hash_and_size_are_joined(self):
        with tempfile.TemporaryDirectory() as temp:
            fixture=Path(temp); (fixture/'s3-objects'/'s3-objects').mkdir(parents=True)
            body=fixture/'s3-objects'/'s3-objects'/'object-0001.bin'; body.write_bytes(b'output')
            response,observation,events=self.valid_records(body)
            raw=json.dumps(observation,sort_keys=True,separators=(",",":")).encode()
            module.validate_output_roundtrip(self.case,response,observation,events,fixture,raw)
            for field,value in [('bytes',len(raw)+1),('sha256','0'*64)]:
                bad=dict(response); bad['artifact']=dict(response['artifact']); bad['artifact'][field]=value
                with self.assertRaisesRegex(module.Refused,'OUTPUT_RUNTIME_ARTIFACT_BYTES_HASH'):
                    module.validate_output_roundtrip(self.case,bad,observation,events,fixture,raw)


if __name__ == "__main__":
    unittest.main()
