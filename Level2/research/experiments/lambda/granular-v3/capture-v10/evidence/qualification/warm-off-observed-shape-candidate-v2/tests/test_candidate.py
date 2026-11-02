"""Pure local checks for the separately named paced offline candidate."""
from pathlib import Path
import sys
import unittest
HERE=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(HERE/"fixture"))
from observed_artifact_shape import OBSERVED, summarize_artifact_shape

class CandidateTests(unittest.TestCase):
    def uploads(self):
        return {f"prefix/trace/{name}":{"bytes":size}
                for name,size in OBSERVED.items()}

    def test_reports_exact_artifact_kind_count_and_byte_deltas_without_padding(self):
        got=self.uploads()
        got["prefix/trace/finalization.json"]={"bytes":700}
        out=summarize_artifact_shape(got,130,12_900_000_000)
        self.assertEqual(out["actual_upload_count"],8)
        self.assertEqual(out["artifact_bytes"]["finalization.json"]["delta_bytes"],700-12256)
        self.assertFalse(out["synthetic_bytes_created"])
        self.assertTrue(out["sampler"]["sample_count_is_timing_dependent"])

    def test_missing_or_extra_artifact_kinds_fail_closed(self):
        got=self.uploads(); got.pop("prefix/trace/uploads.jsonl")
        with self.assertRaises(ValueError): summarize_artifact_shape(got,130,12_900_000_000)
        got=self.uploads(); got["prefix/trace/unknown.bin"]={"bytes":1}
        with self.assertRaises(ValueError): summarize_artifact_shape(got,130,12_900_000_000)

    def test_bad_sampler_values_fail_closed(self):
        with self.assertRaises(ValueError): summarize_artifact_shape(self.uploads(),0,5)
        with self.assertRaises(ValueError): summarize_artifact_shape(self.uploads(),3,-1)

    def test_candidate_paces_only_when_requested_and_keeps_zero_event_probe(self):
        source=(HERE/"fixture/warm_off_protocol_fixture.py").read_text()
        self.assertIn("--sampler-window-seconds",source)
        self.assertIn("time.sleep(args.sampler_window_seconds)",source)
        self.assertIn("timeout_seconds + args.sampler_window_seconds",source)
        probe=Path("evidence/qualification/warm-off-session-reproduction-candidate-v1/probe/src/main.rs").read_text()
        self.assertIn("Trace disabled: intentionally emit no events and no metadata.",probe)
        self.assertIn("const HEAP_CAP: usize = 16 * 1024 * 1024;",probe)

    def test_report_reader_is_bounded_to_32_mib(self):
        source=(HERE/"tools/compare_reports.py").read_text()
        self.assertIn("CAP = 32 * 1024 * 1024",source)
        self.assertIn("stream.read(CAP + 1)",source)
        self.assertNotIn("CAP = 2 * 1024 * 1024",source)

if __name__=="__main__": unittest.main()
