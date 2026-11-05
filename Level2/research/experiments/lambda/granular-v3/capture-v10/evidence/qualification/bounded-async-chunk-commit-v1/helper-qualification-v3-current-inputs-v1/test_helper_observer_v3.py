"""Synthetic procfs lifecycle tests for the v3 expected-shutdown observer."""
import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
PACKAGE = HERE / "runtime-package-v3"
sys.path.insert(0, str(PACKAGE))
spec = importlib.util.spec_from_file_location("helper_process_observer_v3", PACKAGE / "helper_process_observer.py")
observer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(observer)

PID = 4242
TICKS = 987654
CAP = 40 * 1024 * 1024

class FakeProc:
    def __init__(self, root):
        self.root = Path(root)
        self.proc = self.root / "proc"
        self.pid = self.proc / str(PID)
        self.pid.mkdir(parents=True)
        self.write()

    def write(self, state="S", ticks=TICKS, status=None, limits=None):
        tail = [state] + ["0"] * 18 + [str(ticks)]
        (self.pid / "stat").write_text(f"{PID} (fixture helper with spaces) " + " ".join(tail) + "\n")
        if status is None:
            status = "VmPeak: 100 kB\nVmHWM: 80 kB\nVmRSS: 20 kB\n"
        if limits is None:
            limits = f"Max address space {CAP} {CAP} bytes\n"
        (self.pid / "status").write_text(status)
        (self.pid / "limits").write_text(limits)

    def sampler(self):
        return observer.HelperProcessSampler(PID, proc_root=self.proc,
                                             interval_seconds=0.5, max_samples=64)

def mark_all(sampler):
    for name in ("runtime_done_sent", "receipt_received", "artifacts_validated"):
        sampler.mark("round_1_" + name)

class ExpectedShutdownTests(unittest.TestCase):
    def test_announcement_requires_all_three_fresh_round_markers(self):
        with tempfile.TemporaryDirectory() as td:
            fake = FakeProc(td)
            sampler = fake.sampler()
            with self.assertRaisesRegex(observer.ProcessObservationError, "EXPECTED_EXIT_BEFORE_REQUIRED_MARKERS"):
                sampler.announce_expected_exit((1,))
            sampler.stop()

    def test_expected_proc_disappearance_is_explicit_and_has_no_fake_memory_sample(self):
        with tempfile.TemporaryDirectory() as td:
            fake = FakeProc(td)
            sampler = fake.sampler()
            mark_all(sampler)
            sampler.announce_expected_exit((1,))
            for child in fake.pid.iterdir():
                child.unlink()
            fake.pid.rmdir()
            sampler.confirm_parent_exit(PID, 0)
            summary = sampler.stop()
            observer.validate_summary(summary, CAP, required_rounds=(1,), require_expected_exit=True)
            terminal = summary["terminal_availability"]
            self.assertEqual(terminal["kind"], "PROC_ENTRY_ABSENT")
            self.assertTrue(terminal["identity_verified"])
            self.assertTrue(terminal["observed_after_announcement"])
            self.assertNotIn("status_bytes", terminal)
            self.assertNotIn("rlimit_as", terminal)
            self.assertTrue(all(row["status_bytes"]["VmRSS"] == 20 * 1024 for row in summary["samples"]))

    def test_expected_zombie_requires_same_verified_start_ticks(self):
        with tempfile.TemporaryDirectory() as td:
            fake = FakeProc(td)
            sampler = fake.sampler()
            mark_all(sampler)
            sampler.announce_expected_exit((1,))
            fake.write(state="Z")
            sampler._sample_locked()
            sampler.confirm_parent_exit(PID, 0)
            summary = sampler.stop()
            observer.validate_summary(summary, CAP, required_rounds=(1,), require_expected_exit=True)
            self.assertEqual(summary["terminal_availability"]["kind"], "PROC_STATE_Z")
            self.assertEqual(summary["terminal_availability"]["start_ticks"], TICKS)

    def test_process_exit_before_announcement_fails_closed(self):
        with tempfile.TemporaryDirectory() as td:
            fake = FakeProc(td)
            sampler = fake.sampler()
            mark_all(sampler)
            for child in fake.pid.iterdir():
                child.unlink()
            fake.pid.rmdir()
            with self.assertRaisesRegex(observer.ProcessObservationError, "PREANNOUNCEMENT_SAMPLE_FAILED"):
                sampler.announce_expected_exit((1,))
            summary = sampler.stop()
            self.assertEqual(summary["status"], "HELPER_PROCESS_SAMPLING_FAILED")
            self.assertIn("HELPER_PROCESS_EXITED_BEFORE_EXPECTED_SHUTDOWN", summary["errors"])

    def test_pid_reuse_after_announcement_is_not_accepted_as_exit(self):
        with tempfile.TemporaryDirectory() as td:
            fake = FakeProc(td)
            sampler = fake.sampler()
            mark_all(sampler)
            sampler.announce_expected_exit((1,))
            fake.write(ticks=TICKS + 1)
            summary = sampler.stop()
            self.assertEqual(summary["status"], "HELPER_PROCESS_SAMPLING_FAILED")
            self.assertIn("HELPER_PID_REUSED_DURING_SAMPLE", summary["errors"])
            self.assertIsNone(summary["terminal_availability"])

    def test_bad_limit_after_announcement_remains_failure(self):
        with tempfile.TemporaryDirectory() as td:
            fake = FakeProc(td)
            sampler = fake.sampler()
            mark_all(sampler)
            sampler.announce_expected_exit((1,))
            fake.write(limits="Max address space 1024 1024 bytes\n")
            summary = sampler.stop()
            self.assertEqual(summary["status"], "HELPER_PROCESS_SAMPLING_FAILED")
            self.assertTrue(any("PROC_LIMITS_ADDRESS_SPACE_MISMATCH" in error for error in summary["errors"]))

    def test_malformed_live_status_after_announcement_remains_failure(self):
        with tempfile.TemporaryDirectory() as td:
            fake = FakeProc(td)
            sampler = fake.sampler()
            mark_all(sampler)
            sampler.announce_expected_exit((1,))
            fake.write(status="VmPeak: 100 kB\nVmRSS: 20 kB\n")
            summary = sampler.stop()
            self.assertEqual(summary["status"], "HELPER_PROCESS_SAMPLING_FAILED")
            self.assertTrue(any("PROC_STATUS_REQUIRED_FIELDS_MISSING" in error for error in summary["errors"]))

    def test_live_zombie_before_announcement_is_failure(self):
        with tempfile.TemporaryDirectory() as td:
            fake = FakeProc(td)
            sampler = fake.sampler()
            mark_all(sampler)
            fake.write(state="Z")
            with self.assertRaisesRegex(observer.ProcessObservationError, "PREANNOUNCEMENT_SAMPLE_FAILED"):
                sampler.announce_expected_exit((1,))
            summary = sampler.stop()
            self.assertEqual(summary["status"], "HELPER_PROCESS_SAMPLING_FAILED")
            self.assertIn("HELPER_BECAME_ZOMBIE_BEFORE_EXPECTED_SHUTDOWN", summary["errors"])

    def test_forged_terminal_or_memory_values_are_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            fake = FakeProc(td)
            sampler = fake.sampler()
            mark_all(sampler)
            sampler.announce_expected_exit((1,))
            fake.pid.rmdir() if False else None
            for child in fake.pid.iterdir():
                child.unlink()
            fake.pid.rmdir()
            sampler.confirm_parent_exit(PID, 0)
            summary = sampler.stop()
            observer.validate_summary(summary, CAP, required_rounds=(1,), require_expected_exit=True)
            forged = dict(summary)
            forged["terminal_availability"] = {**summary["terminal_availability"], "identity_verified": False}
            with self.assertRaisesRegex(observer.ProcessObservationError, "TERMINAL_BINDING"):
                observer.validate_summary(forged, CAP, required_rounds=(1,), require_expected_exit=True)
            forged = dict(summary)
            forged["terminal_availability"] = {**summary["terminal_availability"], "VmRSS": 0}
            with self.assertRaisesRegex(observer.ProcessObservationError, "FABRICATED_SAMPLE"):
                observer.validate_summary(forged, CAP, required_rounds=(1,), require_expected_exit=True)

    def test_status_missing_race_rechecks_zombie_state_after_announcement(self):
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as td:
            fake = FakeProc(td)
            sampler = fake.sampler()
            mark_all(sampler)
            sampler.announce_expected_exit((1,))
            real_snapshot = observer.snapshot_process
            def zombie_before_status(proc_root, pid, start_ticks, expected_cap_bytes):
                fake.write(state="Z", status="VmPeak: 100 kB\n")
                return real_snapshot(proc_root, pid, start_ticks, expected_cap_bytes)
            with patch.object(observer, "snapshot_process", side_effect=zombie_before_status):
                sampler._sample_locked()
            sampler.confirm_parent_exit(PID, 0)
            summary = sampler.stop()
            observer.validate_summary(summary, CAP, required_rounds=(1,), require_expected_exit=True)
            self.assertEqual(summary["terminal_availability"]["kind"], "PROC_STATE_Z")
            self.assertEqual(summary["terminal_availability"]["memory_metrics_availability"], "NOT_APPLICABLE")
            self.assertEqual(summary["terminal_availability"]["parent_exit_code"], 0)

    def test_status_missing_race_before_announcement_stays_failure(self):
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as td:
            fake = FakeProc(td)
            sampler = fake.sampler()
            mark_all(sampler)
            real_snapshot = observer.snapshot_process
            def zombie_before_status(proc_root, pid, start_ticks, expected_cap_bytes):
                fake.write(state="Z", status="VmPeak: 100 kB\n")
                return real_snapshot(proc_root, pid, start_ticks, expected_cap_bytes)
            with patch.object(observer, "snapshot_process", side_effect=zombie_before_status):
                sampler._sample_locked()
            summary = sampler.stop()
            self.assertEqual(summary["status"], "HELPER_PROCESS_SAMPLING_FAILED")
            self.assertTrue(any("PROC_STATUS_REQUIRED_FIELDS_MISSING" in error
                                or "PROC_STATUS_REQUIRED_FIELDS_MISSING_WHILE_PROCESS_LIVE" in error
                                for error in summary["errors"]))
            self.assertIsNone(summary["terminal_availability"])

    def test_missing_proc_during_status_read_requires_zero_parent_exit(self):
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as td:
            fake = FakeProc(td)
            sampler = fake.sampler()
            mark_all(sampler)
            sampler.announce_expected_exit((1,))
            real_snapshot = observer.snapshot_process
            def disappear_during_status(proc_root, pid, start_ticks, expected_cap_bytes):
                for child in fake.pid.iterdir():
                    child.unlink()
                fake.pid.rmdir()
                raise observer.ProcessObservationError("PROC_STATUS_REQUIRED_FIELDS_MISSING")
            with patch.object(observer, "snapshot_process", side_effect=disappear_during_status):
                sampler._sample_locked()
            self.assertIsNotNone(sampler.pending_expected_exit)
            sampler.confirm_parent_exit(PID, 0)
            summary = sampler.stop()
            observer.validate_summary(summary, CAP, required_rounds=(1,), require_expected_exit=True)
            self.assertEqual(summary["terminal_availability"]["kind"], "PROC_ENTRY_ABSENT")
            self.assertEqual(summary["terminal_availability"]["memory_metrics_availability"], "NOT_APPLICABLE")

    def test_missing_proc_during_status_without_parent_exit_fails(self):
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as td:
            fake = FakeProc(td)
            sampler = fake.sampler()
            mark_all(sampler)
            sampler.announce_expected_exit((1,))
            def disappear_during_status(proc_root, pid, start_ticks, expected_cap_bytes):
                for child in fake.pid.iterdir():
                    child.unlink()
                fake.pid.rmdir()
                raise observer.ProcessObservationError("PROC_STATUS_REQUIRED_FIELDS_MISSING")
            with patch.object(observer, "snapshot_process", side_effect=disappear_during_status):
                sampler._sample_locked()
            summary = sampler.stop()
            self.assertEqual(summary["status"], "HELPER_PROCESS_SAMPLING_FAILED")
            self.assertIn("HELPER_PARENT_EXIT_NOT_VERIFIED", summary["errors"])
            if summary["terminal_availability"] is not None:
                self.assertIs(summary["terminal_availability"]["parent_exit_verified"], False)

    def test_fixture_announces_only_after_artifact_markers_and_persists_before_validate(self):
        text = (PACKAGE / "fixture" / "protocol_fixture.py").read_text()
        announce = text.index("helper_sampler.announce_expected_exit(")
        shutdown = text.index('state.event_queue.put({"eventType": "SHUTDOWN"', announce)
        observation = text.index('result["helper_process_observation"] = helper_observation')
        validate = text.index("helper_process_validation = validate_helper_process_summary(", observation)
        rounds = text.index('result["sequential_rounds"] = round_results', observation)
        self.assertLess(announce, shutdown)
        self.assertLess(rounds, validate)
        self.assertLess(observation, validate)
        waited = text.index("extension_process.wait(timeout=args.timeout_seconds)")
        confirmed = text.index("helper_sampler.confirm_parent_exit(extension_process.pid, extension_process.returncode)")
        stopped = text.index("helper_observation = helper_sampler.stop()", confirmed)
        self.assertLess(waited, confirmed)
        self.assertLess(confirmed, stopped)

if __name__ == "__main__":
    unittest.main()
