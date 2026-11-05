from __future__ import annotations

import pathlib
import shutil
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from helper_process_observer import (  # noqa: E402
    DEFAULT_ADDRESS_SPACE_CAP,
    HelperProcessSampler,
    PROC_FIELDS,
    ProcessObservationError,
    validate_summary,
)


def valid_summary():
    samples = []
    for i in range(6):
        samples.append({
            "monotonic_ns": 100 + i * 10,
            "pid": 101,
            "start_ticks": 777,
            "status_bytes": {"VmPeak": 2_000_000, "VmHWM": 1_000_000, "VmRSS": 900_000},
            "rlimit_as": {"soft_bytes": DEFAULT_ADDRESS_SPACE_CAP,
                          "hard_bytes": DEFAULT_ADDRESS_SPACE_CAP},
        })
    markers = []
    names = []
    for round_number in (1, 2):
        names.extend((f"round_{round_number}_runtime_done_sent",
                      f"round_{round_number}_receipt_received",
                      f"round_{round_number}_artifacts_validated"))
    for i, name in enumerate(names):
        markers.append({"name": name, "sample_index": i,
                        "monotonic_ns": samples[i]["monotonic_ns"] + 1})
    return {"status": "HELPER_PROCESS_SAMPLING_COMPLETE", "pid": 101,
            "start_ticks": 777, "errors": [], "sample_count": len(samples),
            "samples": samples, "markers": markers,
            "max_status_bytes": {field: max(s["status_bytes"][field] for s in samples)
                                 for field in PROC_FIELDS}}


def fake_proc(root, pid=101, ticks=777):
    proc = root / str(pid)
    proc.mkdir()
    tail = ["R"] + ["0"] * 19
    tail[19] = str(ticks)
    (proc / "stat").write_text(f"{pid} (helper (exec)) {' '.join(tail)}")
    (proc / "status").write_text(
        "VmPeak: 2000 kB\nVmHWM: 1000 kB\nVmRSS: 900 kB\n")
    (proc / "limits").write_text(
        f"Max address space {DEFAULT_ADDRESS_SPACE_CAP} "
        f"{DEFAULT_ADDRESS_SPACE_CAP} bytes\n")
    return proc


class StrictObserverTests(unittest.TestCase):
    def test_valid_rows_and_fresh_ordered_markers(self):
        validate_summary(valid_summary(), required_rounds=(1, 2))

    def test_out_of_range_marker_index_refuses(self):
        value = valid_summary()
        value["markers"][0]["sample_index"] = len(value["samples"])
        with self.assertRaisesRegex(ProcessObservationError, "MARKER_INDEX"):
            validate_summary(value)

    def test_duplicate_marker_names_refuse(self):
        value = valid_summary()
        value["markers"][1]["name"] = value["markers"][0]["name"]
        with self.assertRaisesRegex(ProcessObservationError, "MARKER_NAME"):
            validate_summary(value)

    def test_nonmonotonic_or_boolean_sample_time_refuses(self):
        value = valid_summary()
        value["samples"][2]["monotonic_ns"] = value["samples"][1]["monotonic_ns"]
        with self.assertRaisesRegex(ProcessObservationError, "MONOTONIC_ORDER"):
            validate_summary(value)
        value = valid_summary()
        value["samples"][0]["monotonic_ns"] = True
        with self.assertRaisesRegex(ProcessObservationError, "MONOTONIC_ORDER"):
            validate_summary(value)

    def test_forged_peak_or_negative_status_refuses(self):
        value = valid_summary()
        value["max_status_bytes"]["VmPeak"] += 1
        with self.assertRaisesRegex(ProcessObservationError, "PEAKS_MISMATCH"):
            validate_summary(value)
        value = valid_summary()
        value["samples"][0]["status_bytes"]["VmRSS"] = -1
        with self.assertRaisesRegex(ProcessObservationError, "STATUS_VALUE"):
            validate_summary(value)

    def test_marker_must_reference_sample_taken_before_marker(self):
        value = valid_summary()
        value["markers"][0]["monotonic_ns"] = value["samples"][0]["monotonic_ns"] - 1
        with self.assertRaisesRegex(ProcessObservationError, "MARKER_TIMESTAMP"):
            validate_summary(value)

    def test_process_exit_before_mark_is_typed_failure_not_old_sample_reuse(self):
        with tempfile.TemporaryDirectory() as temp:
            root = pathlib.Path(temp)
            proc = fake_proc(root)
            sampler = HelperProcessSampler(101, proc_root=root, interval_seconds=0.5)
            shutil.rmtree(proc)
            with self.assertRaisesRegex(ProcessObservationError, "WITHOUT_FRESH_SAMPLE"):
                sampler.mark("round_1_artifacts_validated")
            result = sampler.stop()
            self.assertIn("HELPER_PROCESS_EXITED_BEFORE_OBSERVATION_STOP", result["errors"])
            self.assertEqual(result["markers"], [])

    def test_duplicate_live_marker_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            root = pathlib.Path(temp)
            fake_proc(root)
            sampler = HelperProcessSampler(101, proc_root=root, interval_seconds=0.5)
            sampler.mark("round_1_runtime_done_sent")
            with self.assertRaisesRegex(ProcessObservationError, "MARKER_DUPLICATE"):
                sampler.mark("round_1_runtime_done_sent")
            sampler.stop()


if __name__ == "__main__":
    unittest.main()
