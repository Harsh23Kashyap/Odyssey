import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "python"))
from telemetry_memory_fixture import allocator_snapshots, decode_body, probe_completed, MAX_PAYLOAD


class MemoryFixtureEvidenceTests(unittest.TestCase):
    def test_chunked_file_upload_is_decoded_and_over_limit_is_rejected(self):
        self.assertEqual(decode_body(b"4\r\ndata\r\n0\r\nchecksum: value\r\n\r\n", True), b"data")
        with self.assertRaises(ValueError):
            decode_body(f"{MAX_PAYLOAD + 1:x}\r\n".encode(), True)

    def test_allocator_snapshots_retain_scope_counters(self):
        raw = b"GRANULAR_TELEMETRY_RUST_ALLOCATOR boundary=startup cap_bytes=100 live_bytes=20 high_water_bytes=30 denied_allocations=0 coverage=rust_global_alloc_only\n"
        self.assertEqual(allocator_snapshots(raw), [{"boundary": "startup", "cap_bytes": 100,
            "live_bytes": 20, "high_water_bytes": 30, "denied_allocations": 0}])

    def test_success_exit_without_tls_exchange_or_complete_counters_is_insufficient(self):
        run = {"exit_code": 0, "allocator_snapshot_complete": True,
               "events": [], "allocator_snapshots": []}
        self.assertFalse(probe_completed(run))
        run["events"] = [{"method": name, "tls": "TLSv1.3"} for name in ("PUT", "PUT", "HEAD", "GET")]
        run["allocator_snapshots"] = [{"cap_bytes": 100, "live_bytes": 20,
                                      "high_water_bytes": 30, "denied_allocations": 0}]
        self.assertTrue(probe_completed(run))
        run["allocator_snapshot_complete"] = False
        self.assertFalse(probe_completed(run))
        run["allocator_snapshot_complete"] = True
        run["allocator_snapshots"][0]["denied_allocations"] = 1
        self.assertFalse(probe_completed(run))


if __name__ == "__main__":
    unittest.main()
