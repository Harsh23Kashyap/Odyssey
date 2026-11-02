"""Synthetic-only parser and classification checks; no helper/runtime is launched."""
import json
import os
from pathlib import Path
import subprocess
import threading
import time
import sys
import tempfile
import unittest

TOOLS = Path(__file__).resolve().parent
PACKET = TOOLS.parent
sys.path.insert(0, str(TOOLS))
from allocator_failure_interval import read_allocator_failure_interval

COMPARATOR = TOOLS / "compare_reports.py"

class OffDiagnosticTests(unittest.TestCase):
    def run_compare(self, warm, fresh):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            wp, fp, out = root / "warm.json", root / "fresh.json", root / "result.json"
            wp.write_text(json.dumps(warm)); fp.write_text(json.dumps(fresh))
            subprocess.run([sys.executable, str(COMPARATOR), str(wp), str(fp), str(out)],
                           check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            return json.loads(out.read_text())

    def reports(self, warm_rows, warm_complete, fresh_rows=None, fresh_complete=True):
        return ({"complete": warm_complete, "sequential_rounds": warm_rows},
                {"complete": fresh_complete, "sequential_rounds": fresh_rows or [{"round": 1}, {"round": 2}]})

    def failure_row(self, allocator_rows, line="OFF_BEGIN_FAILED TRACE_WRITER_START_FAILED: remote helper arena allocation failed"):
        return {"round": 8, "begin_failed": True, "failure_line": line,
                "helper_failure_interval": {"start_offset": 4096, "end_offset": 4500,
                    "bytes": 404, "sha256": "a" * 64, "allocator_failure_rows": allocator_rows},
                "helper_receipt_settled": False}

    def test_matching_failure_on_round_eight_is_observed_but_incomplete(self):
        interval = [{"kind": "UNDERLYING_SYSTEM_FAILURE", "requested_bytes": 8388608,
                     "denied_allocations": 1}]
        warm, fresh = self.reports([{"round": n} for n in range(1, 8)] + [self.failure_row(interval)], False)
        result = self.run_compare(warm, fresh)
        self.assertEqual(result["warm_sequence_outcome"], "OBSERVED_MATCHING_UNDERLYING_SYSTEM_FAILURE")
        self.assertEqual(result["status"], "INCOMPLETE_REPORTS")
        self.assertFalse(warm["complete"])

    def test_unrelated_begin_failure_is_not_allocator_reproduction(self):
        row = self.failure_row([], "OFF_BEGIN_FAILED TRACE_SESSION_ALREADY_ACTIVE")
        warm, fresh = self.reports([{"round": n} for n in range(1, 20)] + [row], True)
        self.assertEqual(self.run_compare(warm, fresh)["warm_sequence_outcome"],
                         "BEGIN_FAILURE_DIFFERENT_OR_UNCLASSIFIED")

    def test_truncated_allocator_interval_remains_unknown(self):
        line = b"GRANULAR_TELEMETRY_ALLOC_FAILURE kind=UNDERLYING_SYSTEM_FAILURE requested_bytes=8388608"
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "stderr.log"
            log.write_bytes(line)
            interval = read_allocator_failure_interval(log, 0, timeout=0.01)
        self.assertEqual(interval["bytes"], len(line))
        self.assertEqual(interval["allocator_failure_rows"], [])
        row = self.failure_row(interval["allocator_failure_rows"])
        warm, fresh = self.reports([row], False)
        self.assertEqual(self.run_compare(warm, fresh)["warm_sequence_outcome"], "UNKNOWN_INCOMPLETE_REPORTS")


    def test_partial_line_waits_for_completion_and_ignores_pre_begin_failure(self):
        old = (b"GRANULAR_TELEMETRY_ALLOC_FAILURE kind=UNDERLYING_SYSTEM_FAILURE requested_bytes=8388608 "
               b"cap_bytes=32505856 live_bytes=975657 high_water_bytes=9985629 denied_allocations=1 "
               b"vm_size_available=1 vm_size_bytes=38199296\n")
        current = (b"GRANULAR_TELEMETRY_ALLOC_FAILURE kind=UNDERLYING_SYSTEM_FAILURE requested_bytes=8388608 "
                   b"cap_bytes=32505856 live_bytes=900000 high_water_bytes=9985629 denied_allocations=1 "
                   b"vm_size_available=1 vm_size_bytes=38199296\n")
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "stderr.log"
            log.write_bytes(old + current[:61])
            start = len(old)
            def finish_line():
                time.sleep(0.04)
                with log.open("ab") as stream:
                    stream.write(current[61:])
            writer = threading.Thread(target=finish_line)
            writer.start()
            interval = read_allocator_failure_interval(log, start, timeout=0.5)
            writer.join()
        self.assertEqual(interval["start_offset"], len(old))
        self.assertEqual(interval["allocator_failure_rows"][0]["live_bytes"], 900000)
        self.assertEqual(interval["allocator_failure_rows"][0]["requested_bytes"], 8388608)

    def test_healthy_twenty_rounds_and_fresh_two_rounds_are_nonreproduction(self):
        warm, fresh = self.reports([{"round": n} for n in range(1, 21)], True)
        result = self.run_compare(warm, fresh)
        self.assertEqual(result["warm_sequence_outcome"], "NOT_REPRODUCED_IN_OFF_ZERO_EVENT_WARM_SEQUENCE")
        self.assertEqual(result["status"], "COMPARISON_READY")

if __name__ == "__main__":
    unittest.main()
