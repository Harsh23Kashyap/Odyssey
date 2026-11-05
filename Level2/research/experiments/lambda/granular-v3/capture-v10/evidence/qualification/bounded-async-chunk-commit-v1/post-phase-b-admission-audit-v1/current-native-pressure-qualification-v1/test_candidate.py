from pathlib import Path
import json
import unittest

HERE = Path(__file__).resolve().parent

class CandidateBindingsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc = json.loads((HERE / "candidate-v1.json").read_text())
        cls.fixture = (HERE / "pressure_fixture.py").read_text()
        cls.matrix = (HERE / "run_matrix.py").read_text()

    def test_current_binary_and_source_pins(self):
        b = self.doc["bindings"]
        self.assertEqual(b["source_freeze_sha256"], "7b316c7d04ca2a7cc6ae1fe656ec9a4176aff6c481116c3e14ab06d883482e5d")
        self.assertEqual(b["build_manifest_sha256"], "4dcfc75e032868568a72e37f04247dacb9c52db8e90602a9c08f9483e6725f17")
        self.assertEqual(b["helper_sha256"], "180feaee2d1a6281c99b9fc7b3c1fb70f69eba0ae54220e0c84d263548703430")
        self.assertEqual(b["worker_sha256"], "52069d3bb97e1eaca3722fbbcf03eac34f348957a03b76ac2199fa6c20807ccf")
        self.assertEqual(b["launcher_sha256"], "171b69ce291245c2585ee45546f4e2e77bdbced1dd27a58ad0c16190d269989b")
        for old in ("0f600b9cf95860030e78cbe7e6185b48375ae82c8960982322393a0e19f6c039",
                    "0e6407e2ea1166faad0e02eae50fda4177fc3460cc875f6a9ec7d57e12c01715"):
            self.assertNotIn(old, self.fixture)
            self.assertNotIn(old, self.matrix)

    def test_memory_envelope_uses_nested_accounting(self):
        m = self.doc["memory_accounting"]
        self.assertEqual(m["worker_fixed_heap_bytes"], 16 * 1024 * 1024)
        self.assertEqual(m["producer_arena_bytes_nested_within_worker"], 4 * 1024 * 1024)
        self.assertEqual(m["helper_whole_process_rlimit_as_bytes"], 40 * 1024 * 1024)
        self.assertEqual(m["accounted_bytes"], 56 * 1024 * 1024)
        self.assertEqual(m["unassigned_headroom_bytes"], 8 * 1024 * 1024)
        self.assertEqual(m["total_envelope_bytes"], 64 * 1024 * 1024)
        self.assertFalse(m["physical_rss_hard_cap"])

    def test_matrix_scenarios_fault_caps_and_output_limit(self):
        self.assertEqual(set(self.doc["scenario_ids"]), {
            "on-warm20", "off-warm20", "on-fresh1", "on-fresh2",
            "off-fresh1", "off-fresh2", "failure-trace_cap",
            "failure-collector_sink_failure"})
        self.assertEqual(self.doc["fault_parameters"]["trace_cap"]["expected_events"], 50000)
        self.assertEqual(self.doc["fault_parameters"]["collector_sink_failure"]["expected_events"], 1000)
        self.assertEqual(self.doc["output_limits"]["per_scenario_raw_bytes"], 512 * 1024 * 1024)
        self.assertIn("MAX_RESULT_BYTES=512*1024*1024", self.matrix)
        self.assertFalse(self.doc["output_limits"]["samples_or_event_reduction"])

    def test_candidate_remains_nonadmitting(self):
        self.assertEqual(self.doc["status"], "CANDIDATE_PREPARED_NOT_EXECUTED")
        self.assertIn("campaign_admission=false", self.doc["scope"])
        self.assertIn("lambda_invoked=false", self.doc["scope"])

if __name__ == "__main__":
    unittest.main()
