import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

SCRIPT = Path(__file__).with_name("finalize_admission.py")
SPEC = importlib.util.spec_from_file_location("finalize_admission_tested", SCRIPT)
finalizer = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(finalizer)


def line(kind, attempt):
    return json.dumps({"record_type": kind, "attempt_id": attempt}).encode() + b"\n"


class FinalizerTests(unittest.TestCase):
    def test_dispatches_require_matching_terminal_records(self):
        self.assertEqual(finalizer.dispatch_pair_summary([
            line("DISPATCH", "a"), line("OUTCOME", "a"),
            line("DISPATCH", "b"), line("RESOLUTION", "b")]), (2, 2))

    def test_unsettled_dispatch_rejected(self):
        with self.assertRaisesRegex(ValueError, "UNSETTLED"):
            finalizer.dispatch_pair_summary([line("DISPATCH", "a")])

    def test_orphan_terminal_rejected(self):
        with self.assertRaisesRegex(ValueError, "ORPHAN"):
            finalizer.dispatch_pair_summary([line("OUTCOME", "a")])

    def test_duplicate_dispatch_rejected(self):
        with self.assertRaisesRegex(ValueError, "DUPLICATE"):
            finalizer.dispatch_pair_summary([line("DISPATCH", "a"), line("DISPATCH", "a")])

    def test_torn_record_rejected(self):
        with self.assertRaisesRegex(ValueError, "TORN"):
            finalizer.dispatch_pair_summary([b'{"record_type":"DISPATCH"}'])

    def test_second_outcome_for_attempt_rejected(self):
        with self.assertRaisesRegex(ValueError, "DUPLICATE_TERMINAL"):
            finalizer.dispatch_pair_summary([
                line("DISPATCH", "a"), line("OUTCOME", "a"), line("OUTCOME", "a")])

    def test_second_resolution_for_attempt_rejected(self):
        with self.assertRaisesRegex(ValueError, "DUPLICATE_TERMINAL"):
            finalizer.dispatch_pair_summary([
                line("DISPATCH", "a"), line("RESOLUTION", "a"), line("RESOLUTION", "a")])

    def test_outcome_and_resolution_pair_is_also_rejected(self):
        with self.assertRaisesRegex(ValueError, "DUPLICATE_TERMINAL"):
            finalizer.dispatch_pair_summary([
                line("DISPATCH", "a"), line("OUTCOME", "a"), line("RESOLUTION", "a")])

    def test_resume_ack_archived_byte_identically_then_deactivated(self):
        original_root = finalizer.ROOT
        original_history = finalizer.CONTROL_HISTORY
        original_ack_path = finalizer.STOP_ACK
        try:
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                control = root / "evidence/control"
                history = control / "history"
                control.mkdir(parents=True)
                active = control / "stop-resumed.json"
                raw = b'{ "operation" : "RESUME_AFTER_REVIEW", "retained": true }\n'
                active.write_bytes(raw)
                finalizer.ROOT = root
                finalizer.CONTROL_HISTORY = history
                finalizer.STOP_ACK = active
                result = finalizer.archive_resume_ack({"ack_bytes": raw,
                                                       "ack_sha256": finalizer.sha(raw)})
                saved = root / result["path"]
                self.assertEqual(saved.read_bytes(), raw)
                self.assertFalse(active.exists())
                self.assertTrue(result["active_acknowledgement_removed"])
        finally:
            finalizer.ROOT = original_root
            finalizer.CONTROL_HISTORY = original_history
            finalizer.STOP_ACK = original_ack_path

    def test_archived_ack_recovery_keeps_missing_active_ack_absent(self):
        original_root = finalizer.ROOT
        original_history = finalizer.CONTROL_HISTORY
        original_ack_path = finalizer.STOP_ACK
        try:
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                control = root / "evidence/control"
                history = control / "history"
                history.mkdir(parents=True)
                active = control / "stop-resumed.json"
                raw = b'{"operation":"RESUME_AFTER_REVIEW","retained":true}\n'
                digest = finalizer.sha(raw)
                destination = history / f"stop-resumed.json.{digest}.json"
                destination.write_bytes(raw)
                finalizer.ROOT = root
                finalizer.CONTROL_HISTORY = history
                finalizer.STOP_ACK = active
                result = finalizer.archive_resume_ack({"ack_bytes": raw, "ack_sha256": digest})
                self.assertEqual((root / result["path"]).read_bytes(), raw)
                self.assertFalse(active.exists())
                self.assertTrue(result["active_acknowledgement_removed"])
        finally:
            finalizer.ROOT = original_root
            finalizer.CONTROL_HISTORY = original_history
            finalizer.STOP_ACK = original_ack_path

    def test_controller_process_scan_detects_absolute_or_relative_invocation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "config").mkdir()
            (root / "config/campaign.json").write_text(json.dumps({"related_campaign_roots": []}))
            absolute = str(root / "python/campaign.py")
            actual_cli = f"123 python {absolute} readiness --limit 2"
            dns_wrapped = "124 python dns_adapter.py -- python/campaign.py readiness --limit 2"
            relative_cli = "125 uv run python/campaign.py stress"
            for process in (actual_cli, dns_wrapped, relative_cli):
                with self.subTest(process=process), self.assertRaisesRegex(ValueError, "ACTIVE_QUERY_CONTROLLER"):
                    finalizer.assert_no_controller_process(root, process)
            # Listing or compiling the source file is not an active CLI run.
            finalizer.assert_no_controller_process(root, f"126 python -m py_compile {absolute}")
            finalizer.assert_no_controller_process(root, f"127 rg campaign.py {absolute}")

    def test_actual_campaign_controller_module_import_and_operational_stop_gate(self):
        module = finalizer.load_module(
            "actual_capture_controller_import_regression",
            finalizer.ROOT / "python/controller.py")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            control = root / "evidence/control"
            control.mkdir(parents=True)
            stop = {"campaign_id": "test-campaign", "operation": "STOP_AFTER_CURRENT_ATTEMPT",
                    "reason": "test only"}
            raw = finalizer.canonical(stop) + b"\n"
            (control / "stop-request.json").write_bytes(raw)
            observed = module.stop_requested(root, {"campaign_id": "test-campaign"})
            self.assertEqual(observed, {"path": "evidence/control/stop-request.json",
                                        "sha256": finalizer.sha(raw), "state": "STOP_REQUESTED"})

    def test_root_approval_must_bind_session_plan_package_inspection_and_stop(self):
        plan_info = {"receipt": {"session_id": "session-1"}, "plan_sha256": "plan"}
        approval = {"status": "APPROVED", "action": "FINALIZE_QUERY_DISPATCH_CLOSE_AND_REFRESH_REVIEW",
                    "session_id": "session-1", "job_plan_sha256": "plan",
                    "package_sha256": finalizer.EXPECTED_PACKAGE_SHA,
                    "inspection_sha256": "inspection", "stop_ack_sha256": "ack",
                    "finalizer_source_sha256": finalizer.file_sha(finalizer.HERE / "finalize_admission.py"),
                    "query_dispatches_at_review": 736, "query_ledger_fingerprint": "ledger",
                    "combined_dispatches_at_review": 736, "allow_operational_stop": True,
                    "allow_generation_scoped_query_close": True}
        ledger = {"dispatches": 736, "snapshot_fingerprint": "ledger",
                  "snapshot": {"combined_dispatches": 736}}
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "approval.json"
            raw = finalizer.canonical(approval) + b"\n"
            path.write_bytes(raw)
            checked = finalizer.verify_root_authorization(path, finalizer.sha(raw), plan_info,
                                                          "inspection", "ack", ledger)
            self.assertEqual(checked["action"], approval["action"])
            with self.assertRaisesRegex(ValueError, "HASH_MISMATCH"):
                finalizer.verify_root_authorization(path, "0" * 64, plan_info,
                                                    "inspection", "ack", ledger)


if __name__ == "__main__":
    unittest.main()
