from __future__ import annotations

import hashlib
import importlib.util
import io
import json
from pathlib import Path
import shutil
import tempfile
import unittest


ROOT = next(p for p in Path(__file__).resolve().parents
            if (p / "python/controller.py").is_file() and (p / "Cargo.toml").is_file())
AUTO_TOOL = "evidence/qualification/partial-audit-continuation-v1/auto-terminal-readiness-v2/audit_auto_terminal_sessions.py"
INTEGRATION_PATH = Path(__file__).with_name("bounded_readiness_v10_integration.py")
SPEC = importlib.util.spec_from_file_location("v4_two_cell_actual_auto_integration", INTEGRATION_PATH)
integration = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(integration)
TOOL_PATH = ROOT / AUTO_TOOL
TOOL_SPEC = importlib.util.spec_from_file_location("v4_two_cell_auto_auditor", TOOL_PATH)
tool = importlib.util.module_from_spec(TOOL_SPEC)
TOOL_SPEC.loader.exec_module(tool)
V3_PATH = ROOT / "evidence/qualification/partial-audit-continuation-v1/bounded-readiness-driver-v3/run_bounded_readiness.py"
V3_SPEC = importlib.util.spec_from_file_location("v4_two_cell_scope_validator", V3_PATH)
v3 = importlib.util.module_from_spec(V3_SPEC)
V3_SPEC.loader.exec_module(v3)


def rows(path):
    return [json.loads(line) for line in path.read_text().splitlines() if line]


class Body(io.BytesIO):
    pass


class LocalS3:
    def __init__(self, records):
        self.records = records

    def get_object(self, *, Bucket, Key):
        raw, proof = self.records[(Bucket, Key)]
        return {"Body": Body(raw), "ContentLength": len(raw),
                "ETag": proof.get("etag"), "VersionId": proof.get("version_id")}


class SavedResultAudit:
    def validate_audit_result(self, result, _session_id, _job, _manifest, _binding):
        return result["audit"]


class ActualTwoCellBatchTests(unittest.TestCase):
    """Pass two saved readiness jobs through the actual auditor and V4 seam."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="v4-two-cell-auto-")
        self.root = Path(self.temp.name).resolve()
        self.sid = "57b4a0fa-2912-4f9e-8323-c798c57cceef"
        analysis_rows = rows(ROOT / "evidence/qualification/in-region-archive-auditor-v1/deploy-stage-v1/analysis-ledger.jsonl")
        self.dispatch = next(r for r in analysis_rows if r.get("record_type") == "DISPATCH"
                             and r.get("attempt_id") == self.sid)
        old_terminal = next(r for r in analysis_rows if r.get("record_type") == "OUTCOME"
                            and r.get("attempt_id") == self.sid)
        old_path = ROOT / old_terminal["evidence_path"]
        self.old_evidence = json.loads(old_path.read_bytes())
        self.query_ids = sorted(ref["attempt_id"] for ref in self.old_evidence["job_refs"])
        self.bucket = "harsh-lambda-full-v1-356764711652"
        self.session_prefix = "campaigns/lambda-granular-v3-capture-r10/auditor-sessions/v1"
        self.binding = {"bucket": self.bucket, "region": "us-west-1",
            "session_prefix": self.session_prefix, "code_sha256": self.dispatch["package_sha256"],
            "source_sha256": self.dispatch["source_manifest_sha256"],
            "session_runtime_source_sha256": "dd4127d611fdcbea4e9e8f45a99d0f279fd80c49580958b09a1b29f083a01e06",
            "version": self.dispatch["published_function_version"],
            "function_arn": self.dispatch["function_arn"]}

        # Build a narrow fixture root containing only this analysis session,
        # its two original readiness queries, receipts, and frozen validator.
        for rel in (tool.RECONCILER_REL, AUTO_TOOL,
                    "python/controller.py", "python/archive_auditor_session.py",
                    "evidence/source/freeze.json", "evidence/build/manifest.json",
                    "evidence/qualification/telemetry-allocation-x86.json"):
            src = ROOT / rel
            dst = self.root / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
        query_rows = rows(ROOT / tool.READINESS_LEDGER_REL)
        self.query_dispatches = {aid: next(r for r in query_rows if r.get("record_type") == "DISPATCH"
                                           and r.get("attempt_id") == aid) for aid in self.query_ids}
        self.query_outcomes = {aid: next(r for r in query_rows if r.get("record_type") == "OUTCOME"
                                          and r.get("attempt_id") == aid) for aid in self.query_ids}
        self.jobs = [r for r in rows(ROOT / tool.JOB_REGISTRY_REL) if r.get("session_id") == self.sid]
        self.budgets = [r for r in rows(ROOT / tool.JOB_BUDGET_REL) if r.get("session_id") == self.sid]
        for aid, dispatch in self.query_dispatches.items():
            sources = [dispatch["request_path"]]
            ref = next(r for r in self.old_evidence["job_refs"] if r["attempt_id"] == aid)
            sources.append(ref["trace_receipt_path"])
            for rel in sources:
                src = ROOT / rel
                dst = self.root / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dst)

        self.analysis_path = self.root / tool.SESSION_LEDGER_REL
        self.readiness_path = self.root / tool.READINESS_LEDGER_REL
        self.registry_path = self.root / tool.JOB_REGISTRY_REL
        self.budget_path = self.root / tool.JOB_BUDGET_REL
        self.terminal_path = self.root / "evidence/synthetic/auto-terminal.json"
        self.terminal_path.parent.mkdir(parents=True, exist_ok=True)
        self.objects = self.old_evidence["objects"]
        self.fake_s3 = self._fake_s3()
        self.terminal_evidence = self._make_auto_terminal()
        self.terminal_path.write_text(json.dumps(self.terminal_evidence, sort_keys=True, indent=2) + "\n")
        terminal = {"record_type": "OUTCOME", "schema_version": 1, "block": "analysis",
            "campaign_id": "lambda-granular-v3-capture-r10", "attempt_id": self.sid,
            "session_id": self.sid, "terminal_status": "COMPLETED",
            "dispatch_sha256": tool.sha_bytes(tool.canonical(self.dispatch) + b"\n"),
            "package_sha256": self.dispatch["package_sha256"],
            "published_function_version": self.dispatch["published_function_version"],
            "evidence_path": str(self.terminal_path.relative_to(self.root)),
            "evidence_sha256": tool.sha_file(self.terminal_path)}
        write_rows = lambda path, values: path.write_bytes(b"".join(tool.canonical(v) + b"\n" for v in values))
        for path in (self.analysis_path, self.readiness_path, self.registry_path, self.budget_path):
            path.parent.mkdir(parents=True, exist_ok=True)
        write_rows(self.analysis_path, [self.dispatch, terminal])
        write_rows(self.readiness_path, [self.query_dispatches[aid] for aid in self.query_ids]
                   + [self.query_outcomes[aid] for aid in self.query_ids])
        write_rows(self.registry_path, self.jobs)
        write_rows(self.budget_path, self.budgets)
        self.plan = tool.build_plan(self.root, [self.sid], self.query_ids, self.binding)
        self.output_dir = self.root / "evidence/batch/auditor-auto-terminal-fullget"

        self._old_integration_pins = {key: getattr(integration, key) for key in (
            "SOURCE_FREEZE_SHA256", "BUILD_MANIFEST_SHA256", "QUALIFICATION_SHA256")}
        integration.SOURCE_FREEZE_SHA256 = integration.sha(self.root / "evidence/source/freeze.json")
        integration.BUILD_MANIFEST_SHA256 = integration.sha(self.root / "evidence/build/manifest.json")
        integration.QUALIFICATION_SHA256 = integration.sha(
            self.root / "evidence/qualification/telemetry-allocation-x86.json")

    def tearDown(self):
        for key, value in self._old_integration_pins.items():
            setattr(integration, key, value)
        self.temp.cleanup()

    def _make_auto_terminal(self):
        by_key = {item["key"].rsplit("/", 1)[-1]: item for item in self.objects}
        count = len(self.jobs)
        close_raw = tool.canonical({"schema_version": 1, "session_id": self.sid,
                                    "next_job_number": count}) + b"\n"
        return {"schema_version": 1, "session_id": self.sid, "terminal_status": "COMPLETED",
            "session_end_status": "CLOSED", "session_end_counts_consistent": True,
            "session_end_closed": True, "session_end_next_job_number": count,
            "session_verified_job_count": count, "session_partial_job_count": 0,
            "start_full_get": by_key["START.json"], "end_full_get": by_key["END.json"],
            "end_document_sha256": by_key["END.json"]["sha256"],
            "close_full_get": {"sha256": hashlib.sha256(close_raw).hexdigest(),
                "bytes": len(close_raw), "etag": '"synthetic-close-etag"', "version_id": None},
            "lambda_status_code": 200, "lambda_executed_version": self.dispatch["published_function_version"],
            "lambda_payload_sha256": "a" * 64, "sealed_integrity_only": False,
            "reserve_human_readable": False}

    def _fake_s3(self):
        items = {}
        for proof in self.objects:
            items[(proof["bucket"], proof["key"])] = ((ROOT / proof["path"]).read_bytes(), proof)
        close_raw = tool.canonical({"schema_version": 1, "session_id": self.sid,
                                    "next_job_number": len(self.jobs)}) + b"\n"
        items[(self.bucket, self.session_prefix + "/" + self.sid + "/CLOSE.json")] = (
            close_raw, {"etag": '"synthetic-close-etag"', "version_id": None})
        return LocalS3(items)

    def test_two_saved_readiness_jobs_make_one_fullget_audited_two_cell_batch(self):
        before = {path: path.read_bytes() for path in (
            self.analysis_path, self.readiness_path, self.registry_path, self.budget_path)}
        actual_audit = tool.audit_plan(self.root, self.plan, SavedResultAudit(), self.binding,
                                       self.fake_s3, self.output_dir)
        self.assertEqual(actual_audit["query_ids"], self.query_ids)
        self.assertEqual(actual_audit["sessions"][0]["compatibility_validation_material"]["jobs_succeeded"], 2)

        class Controller:
            ARCHIVE_AUDITOR_SESSION_LEDGER = tool.SESSION_LEDGER_REL

            @staticmethod
            def read_records(_path):
                return rows(test.analysis_path)

        class Driver:
            pass

        test = self
        driver = Driver()
        driver.root = self.root
        driver.controller = Controller()
        driver._pending_analysis_ids = lambda: set()
        driver._all_nonreserve_worker_pending = lambda: False
        calls = []

        def invoke(_batch_dir, command_id, _target, _args):
            calls.append(command_id)
            if "preflight" in command_id:
                return {"stdout": (json.dumps({"status": "PREFLIGHT_ONLY_NO_NETWORK_NO_LEDGER_WRITES",
                    "plan": self.plan}) + "\n").encode(), "record": {"actions": []}}
            return {"stdout": (json.dumps(actual_audit) + "\n").encode(), "record": {"actions": []}}

        driver._invoke = invoke
        with tempfile.TemporaryDirectory(prefix="v4-two-cell-batch-", dir=self.root) as temp:
            result = integration.audit_terminal_batch(driver, Path(temp), {self.sid},
                set(self.query_ids), v3.validate_nonreserve_session)
        self.assertEqual(len(result["sessions"]), 1)
        self.assertEqual(set(result["sessions"][0]["query_ids"]), set(self.query_ids))
        self.assertEqual(calls, ["auditor-auto-terminal-preflight", "auditor-auto-terminal-fullget"])
        self.assertEqual(result["ledger_writes_performed"], 0)
        self.assertEqual({path: path.read_bytes() for path in before}, before)


if __name__ == "__main__":
    unittest.main(verbosity=2)
