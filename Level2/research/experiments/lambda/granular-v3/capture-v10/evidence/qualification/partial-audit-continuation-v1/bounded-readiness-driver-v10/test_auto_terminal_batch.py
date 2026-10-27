from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest


ROOT = next(p for p in Path(__file__).resolve().parents
            if (p / "python/controller.py").is_file() and (p / "Cargo.toml").is_file())
HERE = Path(__file__).resolve().parent
INTEGRATION_PATH = HERE / "bounded_readiness_v10_integration.py"
SPEC = importlib.util.spec_from_file_location("v4_auto_terminal_integration_test", INTEGRATION_PATH)
integration = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(integration)
ANALYSIS = ROOT / "evidence/qualification/in-region-archive-auditor-v1/deploy-stage-v1/analysis-ledger.jsonl"


def read_rows(path):
    return [json.loads(line) for line in path.read_text().splitlines() if line]


class V4AutoTerminalBatchTests(unittest.TestCase):
    def setUp(self):
        integration.SOURCE_FREEZE_SHA256 = integration.sha(ROOT / "evidence/source/freeze.json")
        integration.BUILD_MANIFEST_SHA256 = integration.sha(ROOT / "evidence/build/manifest.json")
        integration.QUALIFICATION_SHA256 = integration.sha(
            ROOT / "evidence/qualification/telemetry-allocation-x86.json")
        self.sid1 = "99b77f77-926b-4af3-b18f-961724f14ec2"
        self.aid1 = "ba6546d4-5308-4db1-85a9-a6c60537c342"
        self.sid2 = "00000000-0000-4000-8000-000000000002"
        self.aid2 = "00000000-0000-4000-8000-000000000003"
        rows = read_rows(ANALYSIS)
        dispatch = next(r for r in rows if r.get("record_type") == "DISPATCH"
                        and r.get("attempt_id") == self.sid1)
        outcome = next(r for r in rows if r.get("record_type") == "OUTCOME"
                       and r.get("session_id") == self.sid1)
        self.rows = [*rows, {**dispatch, "attempt_id": self.sid2},
                     {**outcome, "attempt_id": self.sid2, "session_id": self.sid2}]
        self.calls = []

        class Controller:
            ARCHIVE_AUDITOR_SESSION_LEDGER = "evidence/qualification/in-region-archive-auditor-v1/deploy-stage-v1/analysis-ledger.jsonl"

            @staticmethod
            def read_records(_path):
                return self.rows

        self.controller = Controller()

        class Driver:
            pass

        self.driver = Driver()
        self.driver.root = ROOT
        self.driver.controller = self.controller
        self.driver._pending_analysis_ids = lambda: set()
        self.driver._all_nonreserve_worker_pending = lambda: False
        self.driver._invoke = self._fake_invoke

    def _fake_invoke(self, batch_dir, command_id, _target, _args):
        self.calls.append(command_id)
        session_ids = sorted([self.sid1, self.sid2])
        query_ids = sorted([self.aid1, self.aid2])
        if "preflight" in command_id:
            return {"stdout": (json.dumps({"status": "PREFLIGHT_ONLY_NO_NETWORK_NO_LEDGER_WRITES",
                "plan": {"session_ids": session_ids, "query_ids": query_ids,
                         "binding_sha256": "e" * 64}}) + "\n").encode(),
                "record": {"actions": []}}
        proof_items = []
        for sid, aid in ((self.sid1, self.aid1), (self.sid2, self.aid2)):
            compatibility = {"dispatch_row_sha256": "d" * 64,
                             "terminal_row_sha256": "c" * 64}
            proof = {"status": "AUTO_TERMINAL_SESSION_AUDITED", "session_id": sid,
                "query_ids": [aid], "compatibility_validation_material": compatibility,
                "ledger_writes_performed": 0, "worker_invocations": 0, "lambda_invocations": 0}
            path = Path(batch_dir) / ("session-" + sid + ".json")
            path.write_text(json.dumps(proof, sort_keys=True))
            rel = str(path.relative_to(ROOT))
            proof_items.append({"session_id": sid, "proof_path": rel,
                "proof_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                "query_ids": [aid], "full_get_object_count": 5, "full_get_bytes": 100,
                "compatibility_validation_material": compatibility})
        result = {"status": "AUTO_TERMINAL_SESSIONS_AUDITED", "session_ids": session_ids,
            "query_ids": query_ids, "sessions": proof_items, "ledger_writes_performed": 0,
            "worker_invocations": 0, "lambda_invocations": 0}
        return {"stdout": (json.dumps(result) + "\n").encode(), "record": {"actions": []}}

    def test_two_cell_batch_audits_both_sessions_without_ledger_write(self):
        before = ANALYSIS.read_bytes()
        with tempfile.TemporaryDirectory(prefix="v4-batch-", dir=ROOT) as temp:
            def validate_scope(_root, _dispatch, _terminal, _proof, sid, _expected):
                return {self.aid1 if sid == self.sid1 else self.aid2}

            result = integration.audit_terminal_batch(self.driver, Path(temp),
                {self.sid1, self.sid2}, {self.aid1, self.aid2}, validate_scope)
        self.assertEqual(result["ledger_writes_performed"], 0)
        self.assertEqual(len(result["sessions"]), 2)
        self.assertEqual({a for item in result["sessions"] for a in item["query_ids"]},
                         {self.aid1, self.aid2})
        self.assertEqual(self.calls, ["auditor-auto-terminal-preflight", "auditor-auto-terminal-fullget"])
        self.assertEqual(ANALYSIS.read_bytes(), before)

    def test_both_consumers_accept_pretty_dns_wrapper(self):
        original = self._fake_invoke
        def wrapped(*args):
            value = original(*args)
            value["stdout"] += json.dumps({"operation":"run-local-entrypoint-with-bounded-dns-retries", "result":{"fixture":True}}, indent=2).encode() + b"\n"
            return value
        self.driver._invoke = wrapped
        with tempfile.TemporaryDirectory(prefix="v8-pretty-", dir=ROOT) as temp:
            result = integration.audit_terminal_batch(self.driver, Path(temp),
                {self.sid1,self.sid2}, {self.aid1,self.aid2},
                lambda _root,_dispatch,_terminal,_proof,sid,_expected: {self.aid1 if sid==self.sid1 else self.aid2})
        self.assertEqual(len(result["sessions"]),2)
        self.assertEqual(self.calls,["auditor-auto-terminal-preflight","auditor-auto-terminal-fullget"])

    def test_actual_saved_preflight_pretty_wrapper_and_malformed_streams(self):
        raw=(ROOT/"evidence/qualification/partial-audit-continuation-v1/bounded-readiness-driver-v7/runs/5d8a3e9b-82cf-4945-9811-468b4c7e19ec/batch-01/commands/auditor-auto-terminal-preflight/stdout.bin").read_bytes()
        docs=integration.json_docs(raw)
        self.assertEqual(len(docs),2)
        self.assertEqual(docs[0]["status"],"PREFLIGHT_ONLY_NO_NETWORK_NO_LEDGER_WRITES")
        self.assertEqual(docs[1]["action_id"],"2f302af40385411e8fd1d8182147d896")
        for bad in (b'{"x":1,"x":2}',b'{} trailing',b'[]',b'\xff'):
            with self.subTest(raw=bad),self.assertRaises(integration.IntegrationError):integration.json_docs(bad)

    def test_both_consumers_reject_duplicate_semantic_envelopes(self):
        for consumer in ('preflight','fullget'):
            with self.subTest(consumer=consumer),tempfile.TemporaryDirectory(prefix="v8-duplicate-",dir=ROOT) as temp:
                def duplicate(*args):
                    value=self._fake_invoke(*args)
                    if consumer in args[1]:value["stdout"] += value["stdout"]
                    return value
                self.driver._invoke=duplicate
                with self.assertRaisesRegex(integration.IntegrationError,"ENVELOPE_NOT_UNIQUE"):
                    integration.audit_terminal_batch(self.driver,Path(temp),{self.sid1,self.sid2},{self.aid1,self.aid2},lambda *_:set())

    def test_more_than_two_sessions_stops_before_any_cli(self):
        with tempfile.TemporaryDirectory(prefix="v4-batch-cap-", dir=ROOT) as temp:
            with self.assertRaisesRegex(integration.IntegrationError, "BATCH_SCOPE_SIZE_INVALID"):
                integration.audit_terminal_batch(self.driver, Path(temp),
                    {self.sid1, self.sid2, "00000000-0000-4000-8000-000000000004"},
                    {self.aid1, self.aid2}, lambda *_args: set())
        self.assertEqual(self.calls, [])

    def test_tampered_saved_proof_stops_batch(self):
        with tempfile.TemporaryDirectory(prefix="v4-batch-tamper-", dir=ROOT) as temp:
            def tamper(batch_dir, command_id, target, args):
                result = self._fake_invoke(batch_dir, command_id, target, args)
                if "fullget" in command_id:
                    docs = [json.loads(line) for line in result["stdout"].splitlines() if line]
                    docs[0]["sessions"][0]["proof_sha256"] = "0" * 64
                    result["stdout"] = (json.dumps(docs[0]) + "\n").encode()
                return result
            self.driver._invoke = tamper
            with self.assertRaisesRegex(integration.IntegrationError, "AUDIT_PROOF_FILE_HASH_MISMATCH"):
                integration.audit_terminal_batch(self.driver, Path(temp),
                    {self.sid1, self.sid2}, {self.aid1, self.aid2}, lambda *_args: {self.aid1})

    def test_ineligible_two_cell_outcome_stops_success_accounting(self):
        from test_run_bounded_readiness import driver as readiness_driver
        dispatches = [
            {"attempt_id": self.aid1, "block": "readiness", "cell_id": "cell-a"},
            {"attempt_id": self.aid2, "block": "readiness", "cell_id": "cell-b"},
        ]
        good_flags = {key: True for key in readiness_driver.QUALIFICATION_FLAGS}
        good = {"query_success": True, "correctness_success": True}
        outcomes = [{"attempt_id": aid, "block": "readiness", "cell_id": cell,
                     "qualification": {**good_flags, "qualification_errors": []},
                     "observation": good}
                    for aid, cell in ((self.aid1, "cell-a"), (self.aid2, "cell-b"))]
        outcomes[1]["qualification"]["archive_complete"] = False
        with self.assertRaisesRegex(readiness_driver.DriverError, "BATCH_OUTCOME_NOT_FULLY_ELIGIBLE"):
            readiness_driver.validate_success_outcomes(dispatches, outcomes, ["cell-a", "cell-b"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
