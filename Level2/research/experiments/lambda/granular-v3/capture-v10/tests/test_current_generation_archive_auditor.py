import base64
import hashlib
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

CAPTURE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(CAPTURE / "python"))
import current_generation_archive_auditor as mod

def dump(root, rel, value):
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    path.write_bytes(raw)
    return hashlib.sha256(raw).hexdigest()

def digest(raw):
    return hashlib.sha256(raw).hexdigest()

class AuditorBootstrapTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.old_policy_sha = mod.POLICY_SHA256
        self.make_root()

    def tearDown(self):
        mod.POLICY_SHA256 = self.old_policy_sha
        self.temp.cleanup()

    def make_root(self):
        for rel in ("config/campaign.json", "evidence/orders/readiness.json",
                    "python/archive_auditor_binding.json", "python/trace_reader.py",
                    "python/archive_auditor_session.py",
                    "evidence/qualification/in-region-archive-auditor-v1/deploy-stage-v1/admission.py"):
            dst = self.root / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(CAPTURE / rel, dst)
        policy = json.loads((CAPTURE / mod.POLICY_REL).read_text())
        policy["status"] = "ROOT_REVIEWED_STATIC_POLICY"
        policy_raw = json.dumps(policy, sort_keys=True, indent=2).encode() + b"\n"
        p = self.root / mod.POLICY_REL
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(policy_raw)
        mod.POLICY_SHA256 = digest(policy_raw)

        (self.root / "evidence/raw/readiness.jsonl").parent.mkdir(parents=True, exist_ok=True)
        (self.root / mod.LEDGER_REL).write_bytes(b"")
        freeze_raw = b"synthetic-current-source-freeze"
        freeze_sha = digest(freeze_raw)
        (self.root / mod.FREEZE_REL).parent.mkdir(parents=True, exist_ok=True)
        (self.root / mod.FREEZE_REL).write_bytes(freeze_raw)
        package = b"synthetic-current-worker-zip"
        layer = b"synthetic-current-layer-zip"
        package_sha, layer_sha = digest(package), digest(layer)
        self.build = {
            "source_freeze_sha256": freeze_sha,
            "architecture": "x86_64",
            "worker_package_path": "evidence/build/current-worker.zip",
            "telemetry_layer_path": "evidence/build/current-layer.zip",
            "package_sha256": package_sha,
            "telemetry_layer_sha256": layer_sha,
        }
        (self.root / self.build["worker_package_path"]).parent.mkdir(parents=True, exist_ok=True)
        (self.root / self.build["worker_package_path"]).write_bytes(package)
        (self.root / self.build["telemetry_layer_path"]).write_bytes(layer)
        build_raw = json.dumps(self.build, sort_keys=True, separators=(",", ":")).encode()
        (self.root / mod.BUILD_REL).write_bytes(build_raw)
        build_sha = digest(build_raw)
        config = json.loads((self.root / mod.CAMPAIGN_CONFIG_REL).read_text())
        base = config["aws"]["function_prefix"]
        self.generation = {
            "source_freeze_sha256": freeze_sha,
            "build_manifest_sha256": build_sha,
            "worker_package_sha256": package_sha,
            "telemetry_layer_sha256": layer_sha,
            "function_prefix": f"{base}-g{freeze_sha[:12]}-{build_sha[:8]}",
        }
        self.first = json.loads((self.root / mod.ORDER_REL).read_text())[0]
        functions = []
        self.by_memory = {}
        for memory in config["matrix"]["memory_mb"]:
            row = {
                "memory_mb": memory,
                "function_name": f"{self.generation['function_prefix']}-m{memory}",
                "version": "1",
                "package_sha256": package_sha,
                "telemetry_layer_sha256": layer_sha,
            }
            functions.append(row)
            self.by_memory[memory] = {
                "function_name": row["function_name"],
                "version": row["version"],
                "package_sha256": package_sha,
            }
        index = {"schema_version": 1, "generation": self.generation, "functions": functions}
        self.index_path = (f"evidence/deployment/generations/{freeze_sha}/{build_sha}/index.json")
        self.index_sha = dump(self.root, self.index_path, index)
        self.binding_doc = json.loads((self.root / mod.AUDITOR_BINDING_REL).read_text())
        create = json.loads((CAPTURE / "evidence/qualification/in-region-archive-auditor-v1/"
                             "deploy-stage-v1/aws-deployment-v2/create-request.json").read_text())
        cfg = create["function_config"]
        b = self.binding_doc["binding"]
        self.live_config = {
            "FunctionArn": b["function_arn"], "Version": b["version"],
            "CodeSha256": base64.b64encode(bytes.fromhex(b["code_sha256"])).decode(),
            "Runtime": b["runtime"], "Handler": b["handler"], "Role": b["role_arn"],
            "MemorySize": b["memory_mb"], "Timeout": b["timeout_seconds"],
            "Environment": cfg["Environment"],
        }
        self.live_sha = dump(self.root, mod.LIVE_CONFIG_REL, self.live_config)

    def append_rows(self, rows):
        path = self.root / mod.LEDGER_REL
        with path.open("ab") as stream:
            for row in rows:
                stream.write(json.dumps(row, sort_keys=True, separators=(",", ":")).encode() + b"\n")

    def add_dispatch(self, attempt_id, cell=None, *, outcome=None, chunk_proof=True,
                     trace_index_override=None):
        cell = cell or self.first
        request = {
            "campaign_id": "lambda-granular-v3-capture-r10",
            "attempt_id": attempt_id,
            "block": "readiness",
            "cell_id": cell["cell_id"],
            "trace_enabled": True,
            "artifact_bucket": "harsh-lambda-full-v1-356764711652",
            "artifact_prefix": f"campaigns/lambda-granular-v3-capture-r10/readiness/{cell['cell_id']}/{attempt_id}",
            "spec": {"query": cell["query"], "scale_factor": cell["scale_factor"],
                     "target_partitions": cell["target_partitions"], "memory_mb": cell["memory_mb"]},
        }
        base = f"evidence/attempts/readiness/{cell['cell_id']}/{attempt_id}"
        req_path = base + "/request.json"
        req_sha = dump(self.root, req_path, request)
        dispatch = {
            "record_type": "DISPATCH",
            "schema_version": 3, "block": "readiness", "cell_id": cell["cell_id"],
            "attempt_id": attempt_id, "request_path": req_path, "request_sha256": req_sha,
            "deployment_identity": self.by_memory[cell["memory_mb"]],
        }
        rows = [dispatch]
        if outcome is True:
            audit = {"complete": True, "errors": [],
                     "identity_coverage": {"complete": True, "contract": "parquet-reader-page-batch-v1"}}
            if trace_index_override is None:
                trace_bytes = b"abc"
                chunk_sha = digest(trace_bytes)
                trace_index = {"complete": True, "schema_version": 3,
                               "chunks": [{"filename": "chunk-00000000.gtrace",
                                           "sha256": chunk_sha, "bytes": len(trace_bytes)}]}
            else:
                trace_index = trace_index_override
            artifact_rows = []
            for chunk in trace_index["chunks"]:
                key = request["artifact_prefix"] + "/trace/" + chunk["filename"]
                proof = {
                    "verification": "DOWNLOADED_FULL_OBJECT_SHA256", "key": key,
                    "bucket": request["artifact_bucket"], "sha256": chunk["sha256"],
                    "bytes": chunk["bytes"], "version_id": "null",
                    "etag": '"fixture"', "version_state": "VERSIONED",
                }
                artifact_rows.append({
                    "source": {"key": key, "sha256": chunk["sha256"], "bytes": chunk["bytes"],
                               "version_id": "null", "etag": '"fixture"', "version_state": "VERSIONED"},
                    "remote_verification": proof})
            artifact_index = {"artifacts": artifact_rows, "remote_only_trace_objects": []}
            dump(self.root, base + "/artifact-index.json", artifact_index)
            dump(self.root, base + "/trace-audit.json", audit)
            observation = {
                "query_success": True, "correctness_success": True, "trace_complete": True,
                "trace_identity_coverage": {"complete": True},
                "trace_index": trace_index,
            }
            qualification = {"benchmark_eligible": True, "query_correct": True,
                             "trace_complete": True, "archive_complete": True,
                             "qualification_errors": []}
            rows.append({"record_type": "OUTCOME", "schema_version": 3, "block": "readiness", "cell_id": cell["cell_id"],
                         "attempt_id": attempt_id, "observation": observation,
                         "qualification": qualification,
                         "artifact_index_path": base + "/artifact-index.json"})
        elif outcome is False:
            rows.append({"record_type": "OUTCOME", "schema_version": 3, "block": "readiness", "cell_id": cell["cell_id"],
                         "attempt_id": attempt_id, "observation": {"query_success": False},
                         "qualification": {"benchmark_eligible": False, "qualification_errors": []},
                         "artifact_index_path": base + "/artifact-index.json"})
        self.append_rows(rows)
        return request, rows

    def test_request_spec_must_be_an_object(self):
        _request, rows = self.add_dispatch("attempt-bad-spec", outcome=False)
        dispatch = rows[0]
        request_path = dispatch["request_path"]
        request = {
            "campaign_id": "lambda-granular-v3-capture-r10",
            "attempt_id": dispatch["attempt_id"],
            "block": "readiness",
            "cell_id": self.first["cell_id"],
            "trace_enabled": True,
            "artifact_bucket": "harsh-lambda-full-v1-356764711652",
            "artifact_prefix": f"campaigns/lambda-granular-v3-capture-r10/readiness/{self.first['cell_id']}/{dispatch['attempt_id']}",
            "spec": ["malformed"],
        }
        dispatch["request_sha256"] = dump(self.root, request_path, request)
        config = json.loads((self.root / mod.CAMPAIGN_CONFIG_REL).read_text())
        policy = json.loads((self.root / mod.POLICY_REL).read_text())
        with self.assertRaisesRegex(mod.BootstrapError, "BOOTSTRAP_REQUEST_SPEC_NOT_OBJECT"):
            mod._attempt_paths(self.root, dispatch, {}, self.first, config, policy)

    def test_jsonl_large_ledger_and_activation_prefix_are_streamed(self):
        self.assertEqual(mod.MAX_LEDGER_BYTES, 4 * 1024 * 1024 * 1024)
        old_total, old_line = mod.MAX_LEDGER_BYTES, mod.MAX_LEDGER_LINE_BYTES
        try:
            mod.MAX_LEDGER_BYTES = 40 * 1024 * 1024
            mod.MAX_LEDGER_LINE_BYTES = 12 * 1024 * 1024
            path = self.root / mod.LEDGER_REL
            path.parent.mkdir(parents=True, exist_ok=True)
            line = json.dumps({"padding": "x" * (11 * 1024 * 1024)},
                              separators=(",", ":")).encode() + b"\n"
            with path.open("wb") as stream:
                stream.write(line)
                stream.write(line)
                stream.write(line)
            expected_prefix = hashlib.sha256()
            expected_full = hashlib.sha256()
            for _ in range(2):
                expected_prefix.update(line)
            for _ in range(3):
                expected_full.update(line)
            seen = []
            digest_value, byte_count = mod._jsonl(
                self.root, on_row=lambda row, sha: seen.append(sha))
            self.assertEqual(len(seen), 3)
            self.assertEqual(byte_count, 3 * len(line))
            self.assertEqual(digest_value, expected_full.hexdigest())
            seen.clear()
            prefix_digest, prefix_count = mod._jsonl(
                self.root, 2 * len(line), lambda row, sha: seen.append(sha))
            self.assertEqual(seen, [hashlib.sha256(line).hexdigest()] * 2)
            self.assertEqual(prefix_digest, expected_prefix.hexdigest())
            self.assertEqual(prefix_count, 2 * len(line))
        finally:
            mod.MAX_LEDGER_BYTES, mod.MAX_LEDGER_LINE_BYTES = old_total, old_line

    def test_jsonl_total_byte_cap_refuses(self):
        old = mod.MAX_LEDGER_BYTES
        try:
            mod.MAX_LEDGER_BYTES = 8
            self.append_rows([{"record_type": "DISPATCH"}])
            with self.assertRaisesRegex(mod.BootstrapError, "READINESS_LEDGER_SIZE_CAP"):
                mod._jsonl(self.root, on_row=lambda row, sha: None)
        finally:
            mod.MAX_LEDGER_BYTES = old

    def test_jsonl_line_byte_cap_refuses(self):
        old = mod.MAX_LEDGER_LINE_BYTES
        try:
            mod.MAX_LEDGER_LINE_BYTES = 8
            self.append_rows([{"record_type": "DISPATCH"}])
            with self.assertRaisesRegex(mod.BootstrapError, "READINESS_LEDGER_LINE_SIZE_CAP"):
                mod._jsonl(self.root, on_row=lambda row, sha: None)
        finally:
            mod.MAX_LEDGER_LINE_BYTES = old

    def test_request_json_must_be_an_object(self):
        _request, rows = self.add_dispatch("attempt-bad-request", outcome=False)
        dispatch = rows[0]
        req_path = self.root / dispatch["request_path"]
        request_sha = dump(self.root, dispatch["request_path"], [])
        dispatch["request_sha256"] = request_sha
        config = json.loads((self.root / mod.CAMPAIGN_CONFIG_REL).read_text())
        policy = json.loads((self.root / mod.POLICY_REL).read_text())
        with self.assertRaisesRegex(mod.BootstrapError, "BOOTSTRAP_REQUEST_NOT_OBJECT"):
            mod._attempt_paths(self.root, dispatch, {}, self.first, config, policy)

    def test_artifact_index_json_must_be_an_object(self):
        _request, rows = self.add_dispatch("attempt-bad-index", outcome=True)
        outcome = rows[1]
        dump(self.root, outcome["artifact_index_path"], [])
        config = json.loads((self.root / mod.CAMPAIGN_CONFIG_REL).read_text())
        policy = json.loads((self.root / mod.POLICY_REL).read_text())
        with self.assertRaisesRegex(mod.BootstrapError, "BOOTSTRAP_ARTIFACT_INDEX_NOT_OBJECT"):
            mod._attempt_paths(self.root, rows[0], outcome, self.first, config, policy)

    def test_valid_resolution_is_one_terminal_and_counts_as_failed_bootstrap_attempt(self):
        _request, rows = self.add_dispatch("attempt-resolved", outcome=None)
        base = rows[0]["request_path"].rsplit("/", 1)[0]
        response_rel = base + "/aws-error-response.json"
        response_sha = dump(self.root, response_rel, {"Error": {"Code": "AccessDeniedException"},
                                                       "ResponseMetadata": {"HTTPStatusCode": 403}})
        proof_rel = base + "/rejection-proof.json"
        proof_sha = dump(self.root, proof_rel, {"attempt_id": "attempt-resolved",
                                                "response_path": str((self.root / response_rel).resolve()),
                                                "response_sha256": response_sha})
        terminal = {"record_type": "RESOLUTION", "block": "readiness",
                    "cell_id": self.first["cell_id"], "attempt_id": "attempt-resolved",
                    "cohort": "excluded", "outcome": "DEFINITE_REJECTION_NO_EXECUTION",
                    "qualification": {"benchmark_eligible": False},
                    "proof_path": str((self.root / proof_rel).resolve()),
                    "proof_sha256": proof_sha, "attempt_cap_refunded": False}
        self.append_rows([terminal])
        selected = mod.select_audit_mode(self.root, "readiness")
        self.assertEqual(selected["current_attempts_in_cell"], 1)

    def test_duplicate_dispatch_id_refuses_instead_of_overwriting(self):
        _request, rows = self.add_dispatch("attempt-duplicate", outcome=False)
        self.append_rows([rows[0]])
        with self.assertRaisesRegex(mod.BootstrapError, "READINESS_DUPLICATE_DISPATCH_ID"):
            mod.select_audit_mode(self.root, "readiness")

    def test_duplicate_terminal_id_refuses_instead_of_overwriting(self):
        _request, rows = self.add_dispatch("attempt-duplicate-terminal", outcome=False)
        self.append_rows([rows[1]])
        with self.assertRaisesRegex(mod.BootstrapError, "READINESS_DUPLICATE_TERMINAL_ID"):
            mod.select_audit_mode(self.root, "readiness")

    def test_terminal_cell_must_match_dispatch_identity(self):
        order = json.loads((self.root / mod.ORDER_REL).read_text())
        _request, rows = self.add_dispatch("attempt-wrong-terminal-cell", outcome=False)
        terminal = dict(rows[1])
        terminal["cell_id"] = order[1]["cell_id"]
        self.append_rows([terminal])
        with self.assertRaisesRegex(mod.BootstrapError, "READINESS_TERMINAL_DISPATCH_IDENTITY_MISMATCH"):
            mod.select_audit_mode(self.root, "readiness")

    def test_terminal_without_dispatch_refuses(self):
        self.append_rows([{"record_type": "OUTCOME", "schema_version": 3,
                           "block": "readiness", "cell_id": self.first["cell_id"],
                           "attempt_id": "orphan", "observation": {},
                           "qualification": {}, "artifact_index_path": "missing.json"}])
        with self.assertRaisesRegex(mod.BootstrapError, "READINESS_TERMINAL_WITHOUT_DISPATCH"):
            mod.select_audit_mode(self.root, "readiness")

    def test_jsonl_row_must_be_an_object(self):
        self.append_rows([["not-an-object"]])
        with self.assertRaisesRegex(mod.BootstrapError, "READINESS_LEDGER_ROW_NOT_OBJECT"):
            mod.select_audit_mode(self.root, "readiness")

    def _actual_675_seed_trace_index(self):
        wanted = b"675b4233-b2d9-42e8-b826-0eef360f4f5e"
        with (CAPTURE / mod.LEDGER_REL).open("rb") as stream:
            for line in stream:
                if wanted not in line or b'"record_type":"OUTCOME"' not in line:
                    continue
                row = json.loads(line)
                self.assertTrue(row["qualification"]["benchmark_eligible"])
                self.assertEqual(row["qualification"]["qualification_errors"], [])
                return row["observation"]["trace_index"]
        self.fail("actual successful readiness seed trace index not found")

    def test_actual_seed_attempt_paths_accept_trace_index_v3_with_wire_protocol_v1(self):
        policy = json.loads((self.root / mod.POLICY_REL).read_text())
        config, generation, index_sha, by_memory = mod._current_generation(self.root, policy)
        deploy_index = json.loads((self.root / self.index_path).read_text())
        self.assertEqual(deploy_index["schema_version"], 1)
        actual_trace = self._actual_675_seed_trace_index()
        self.assertEqual(actual_trace["schema_version"], 3)
        self.assertTrue(actual_trace["complete"])
        self.assertEqual(len(actual_trace["chunks"]), 25)
        self.assertEqual(policy["bootstrap"]["trace_index_schema_version"], 3)
        self.assertEqual(policy["bootstrap"]["trace_schema_version"], 1)
        request, rows = self.add_dispatch("attempt-actual-675-trace-shape",
                                           outcome=True, trace_index_override=actual_trace)
        outcome = rows[1]
        result = mod._attempt_paths(self.root, rows[0], outcome, self.first, config, policy)
        self.assertEqual(result["trace_chunk_count"], 25)
        self.assertEqual(result["trace_chunk_keys"], sorted(
            request["artifact_prefix"] + "/trace/" + chunk["filename"]
            for chunk in actual_trace["chunks"]))
        self.assertEqual(outcome["observation"]["trace_index"], actual_trace)
        with self.assertRaisesRegex(mod.BootstrapError, "BOOTSTRAP_SEED_COMPLETE_WAIT_FOR_ROOT_ACTIVATION"):
            mod.select_audit_mode(self.root, "readiness")

    def test_wrong_deployment_index_schema_three_is_rejected(self):
        policy = json.loads((self.root / mod.POLICY_REL).read_text())
        index = json.loads((self.root / self.index_path).read_text())
        self.assertEqual(index["schema_version"], 1)
        index["schema_version"] = 3
        dump(self.root, self.index_path, index)
        with self.assertRaisesRegex(mod.BootstrapError, "CURRENT_DEPLOYMENT_GENERATION_INDEX_MISMATCH"):
            mod._current_generation(self.root, policy)

    def test_wrong_trace_index_schema_one_is_rejected(self):
        self.add_dispatch("attempt-wrong-trace-index-schema", outcome=True)
        ledger = self.root / mod.LEDGER_REL
        rows = [json.loads(line) for line in ledger.read_text().splitlines()]
        rows[1]["observation"]["trace_index"]["schema_version"] = 1
        ledger.write_text("".join(json.dumps(row, sort_keys=True, separators=(",", ":")) + "\n"
                                  for row in rows))
        with self.assertRaisesRegex(mod.BootstrapError, "BOOTSTRAP_TRACE_INDEX_INCOMPLETE"):
            mod.select_audit_mode(self.root, "readiness")

    def test_no_activation_selects_local_bootstrap_for_only_first_cell(self):
        selected = mod.select_audit_mode(self.root, "readiness")
        self.assertEqual(selected["mode"], "LOCAL_FULL_GET_BOOTSTRAP")
        self.assertEqual(selected["cell_id"], "Q3-sf2-m10240-n1")
        self.assertEqual(selected["remaining_dispatches_for_cell"], 2)
        self.assertTrue(selected["trace_enabled_required"])
        with self.assertRaisesRegex(mod.BootstrapError, "ROOT_REVIEWED_AUDITOR_ACTIVATION_REQUIRED"):
            mod.select_audit_mode(self.root, "stress")

    def test_pending_first_cell_dispatch_blocks_replacement(self):
        self.add_dispatch("attempt-pending")
        with self.assertRaisesRegex(mod.BootstrapError, "BOOTSTRAP_CURRENT_DISPATCH_PENDING"):
            mod.select_audit_mode(self.root, "readiness")

    def test_other_current_generation_cell_refuses_before_activation(self):
        order = json.loads((self.root / mod.ORDER_REL).read_text())
        self.add_dispatch("attempt-other", cell=order[1])
        with self.assertRaisesRegex(mod.BootstrapError, "BOOTSTRAP_OTHER_CURRENT_READINESS_CELL_ALREADY_DISPATCHED"):
            mod.select_audit_mode(self.root, "readiness")

    def test_two_failed_attempts_exhaust_bootstrap(self):
        self.add_dispatch("attempt-fail-1", outcome=False)
        self.add_dispatch("attempt-fail-2", outcome=False)
        with self.assertRaisesRegex(mod.BootstrapError, "BOOTSTRAP_ATTEMPTS_EXHAUSTED_NO_SEED"):
            mod.select_audit_mode(self.root, "readiness")

    def test_complete_local_full_get_seed_stops_and_waits_for_activation(self):
        self.add_dispatch("attempt-seed", outcome=True)
        with self.assertRaisesRegex(mod.BootstrapError, "BOOTSTRAP_SEED_COMPLETE_WAIT_FOR_ROOT_ACTIVATION"):
            mod.select_audit_mode(self.root, "readiness")

    def test_reserved_path_component_refuses_before_file_read(self):
        with self.assertRaisesRegex(mod.BootstrapError, "PATH_RESERVED_COMPONENT"):
            mod._path(self.root, "evidence/sealed-reserve/hidden.json")

    def test_local_bootstrap_refuses_changed_parser_bytes(self):
        parser = self.root / mod.PARSER_REL
        parser.write_bytes(parser.read_bytes() + b"# changed")
        with self.assertRaisesRegex(mod.BootstrapError, "CURRENT_TRACE_PARSER_HASH_MISMATCH"):
            mod.select_audit_mode(self.root, "readiness")

    def test_activation_refuses_changed_local_session_validator(self):
        self._activate()
        validator = self.root / mod.AUDITOR_SESSION_CLIENT_REL
        validator.write_bytes(validator.read_bytes() + b"# changed")
        with self.assertRaisesRegex(mod.BootstrapError, "AUDITOR_SESSION_VALIDATOR_HASH_MISMATCH"):
            mod.select_audit_mode(self.root, "readiness")

    def test_seed_request_must_match_frozen_first_cell_spec(self):
        self.add_dispatch("attempt-seed", outcome=True)
        ledger = self.root / mod.LEDGER_REL
        rows = [json.loads(line) for line in ledger.read_text().splitlines()]
        dispatch = rows[0]
        request_path = self.root / dispatch["request_path"]
        request = json.loads(request_path.read_text())
        request["spec"]["query"] = "Q9"
        request_sha = dump(self.root, dispatch["request_path"], request)
        rows[0]["request_sha256"] = request_sha
        ledger.write_text("".join(json.dumps(row, sort_keys=True, separators=(",", ":")) + "\n" for row in rows))
        with self.assertRaisesRegex(mod.BootstrapError, "BOOTSTRAP_REQUEST_SCOPE_OR_TRACE_INVALID"):
            mod.select_audit_mode(self.root, "readiness")

    def test_missing_local_chunk_full_get_proof_refuses_seed(self):
        self.add_dispatch("attempt-seed", outcome=True)
        idx_path = next((self.root / "evidence/attempts/readiness").rglob("artifact-index.json"))
        index = json.loads(idx_path.read_text())
        index["artifacts"][0]["remote_verification"]["verification"] = "HEAD_ONLY"
        dump(self.root, str(idx_path.relative_to(self.root)), index)
        with self.assertRaisesRegex(mod.BootstrapError, "BOOTSTRAP_TRACE_CHUNK_FULL_GET_BINDING_MISMATCH"):
            mod.select_audit_mode(self.root, "readiness")

    def _activate(self):
        self.add_dispatch("attempt-seed", outcome=True)
        request = mod.build_activation_request(self.root, self.live_sha)
        activation = dict(request)
        activation.update({
            "schema": "current-generation-auditor-activation-v1",
            "status": "ROOT_REVIEWED_CURRENT_GENERATION_AUDITOR_ACTIVATION",
            "reviewed_by": "fixture-root-review",
            "reviewed_utc": "2099-01-01T00:00:00Z",
        })
        dump(self.root, mod.ACTIVATION_REL, activation)

    def test_root_reviewed_activation_selects_current_remote_session(self):
        self._activate()
        selected = mod.select_audit_mode(self.root, "readiness")
        self.assertEqual(selected["mode"], "REMOTE_SESSION")
        self.assertEqual(selected["current_generation"], self.generation)
        self.assertEqual(selected["bootstrap_seed_attempt_ids"], ["attempt-seed"])
        self.assertFalse(selected["legacy_worker_compatibility_used"])
        self.assertFalse(selected["campaign_admission"])
        self.assertEqual(selected["auditor_binding_sha256"], mod.AUDITOR_BINDING_SHA256)

    def test_activation_allows_later_current_generation_cell_dispatch(self):
        self._activate()
        order = json.loads((self.root / mod.ORDER_REL).read_text())
        other = next(row for row in order if row["cell_id"] != self.first["cell_id"])
        self.add_dispatch("attempt-other-cell", cell=other, outcome=False)
        selected = mod.select_audit_mode(self.root, "readiness")
        self.assertEqual(selected["mode"], "REMOTE_SESSION")

    def test_activation_refuses_if_first_cell_dispatch_cap_was_exceeded(self):
        self._activate()
        self.add_dispatch("attempt-extra-cell", outcome=False)
        with self.assertRaisesRegex(mod.BootstrapError, "AUDITOR_ACTIVATION_BOOTSTRAP_ATTEMPT_LIMIT_EXCEEDED"):
            self.add_dispatch("attempt-extra-cell-2", outcome=False)
            mod.select_audit_mode(self.root, "readiness")

    def test_activation_survives_later_current_generation_cell_dispatch(self):
        self._activate()
        order = json.loads((self.root / mod.ORDER_REL).read_text())
        other = next(row for row in order if row["cell_id"] != self.first["cell_id"])
        self.add_dispatch("attempt-after-activation", cell=other, outcome=False)
        selected = mod.select_audit_mode(self.root, "readiness")
        self.assertEqual(selected["mode"], "REMOTE_SESSION")
        self.assertEqual(selected["bootstrap_seed_attempt_ids"], ["attempt-seed"])

    def test_activation_refuses_if_reviewed_ledger_prefix_was_rewritten(self):
        self._activate()
        path = self.root / mod.LEDGER_REL
        path.write_bytes(path.read_bytes().replace(b"attempt-seed", b"attempt-xed", 1))
        with self.assertRaisesRegex(mod.BootstrapError, "AUDITOR_ACTIVATION_LEDGER_PREFIX_MISMATCH"):
            mod.select_audit_mode(self.root, "readiness")

    def test_activation_wrong_generation_refuses(self):
        self._activate()
        activation, _ = mod._json(self.root, mod.ACTIVATION_REL)
        activation["current_generation"]["worker_package_sha256"] = "0" * 64
        dump(self.root, mod.ACTIVATION_REL, activation)
        with self.assertRaisesRegex(mod.BootstrapError, "AUDITOR_ACTIVATION_GENERATION_MISMATCH"):
            mod.select_audit_mode(self.root, "readiness")

    def test_activation_wrong_seed_set_refuses(self):
        self._activate()
        activation, _ = mod._json(self.root, mod.ACTIVATION_REL)
        activation["bootstrap_seed_attempt_ids"] = ["old-attempt"]
        dump(self.root, mod.ACTIVATION_REL, activation)
        with self.assertRaisesRegex(mod.BootstrapError, "AUDITOR_ACTIVATION_SEED_SET_MISMATCH"):
            mod.select_audit_mode(self.root, "readiness")

    def test_activation_live_lambda_code_mismatch_refuses(self):
        self._activate()
        live, _ = mod._json(self.root, mod.LIVE_CONFIG_REL)
        live["CodeSha256"] = base64.b64encode(b"wrong").decode()
        live_sha = dump(self.root, mod.LIVE_CONFIG_REL, live)
        activation, _ = mod._json(self.root, mod.ACTIVATION_REL)
        activation["live_configuration"]["sha256"] = live_sha
        dump(self.root, mod.ACTIVATION_REL, activation)
        with self.assertRaisesRegex(mod.BootstrapError, "AUDITOR_LIVE_CONFIGURATION_INVALID"):
            mod.select_audit_mode(self.root, "readiness")

    def test_activation_parser_byte_mismatch_refuses(self):
        self._activate()
        parser = self.root / mod.PARSER_REL
        parser.write_bytes(parser.read_bytes() + b"# changed")
        with self.assertRaisesRegex(mod.BootstrapError, "CURRENT_TRACE_PARSER_HASH_MISMATCH|AUDITOR_ACTIVATION_PARSER_PROTOCOL_MISMATCH|AUDITOR_PARSER_BYTE_COMPATIBILITY_MISMATCH"):
            mod.select_audit_mode(self.root, "readiness")

    def test_reviewed_activation_required_for_all_blocks_and_main_campaign(self):
        self._activate()
        selected = mod.select_audit_mode(self.root, "overhead")
        self.assertEqual(selected["mode"], "REMOTE_SESSION")
        with self.assertRaisesRegex(mod.BootstrapError, "AUDITOR_ACTIVATION_NOT_ROOT_REVIEWED"):
            activation_path = self.root / mod.ACTIVATION_REL
            activation = json.loads(activation_path.read_text())
            activation["status"] = "PROPOSED"
            dump(self.root, mod.ACTIVATION_REL, activation)
            mod.select_audit_mode(self.root, "readiness")

if __name__ == "__main__":
    unittest.main()
