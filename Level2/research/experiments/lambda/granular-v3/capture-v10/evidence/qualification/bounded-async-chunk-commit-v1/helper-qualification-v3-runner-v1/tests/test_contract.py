from __future__ import annotations

import json
import hashlib
import pathlib
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from helper_process_observer import (  # noqa: E402
    DEFAULT_ADDRESS_SPACE_CAP,
    HelperProcessSampler,
    ProcessObservationError,
    parse_address_space_limit,
    parse_status,
    read_start_ticks,
    snapshot_process,
    validate_summary,
)
from validation import validate_helper_process_summary, validate_remote_trace_index  # noqa: E402


def fake_proc(root: pathlib.Path, pid: int, ticks: int, *, vmpeak_kb: int = 20_000,
              vmhwm_kb: int = 10_000, vmrss_kb: int = 9_000,
              soft: int = DEFAULT_ADDRESS_SPACE_CAP,
              hard: int = DEFAULT_ADDRESS_SPACE_CAP) -> pathlib.Path:
    process = root / str(pid)
    process.mkdir(parents=True)
    tail = ["R"] + ["0"] * 19
    tail[19] = str(ticks)
    (process / "stat").write_text(f"{pid} (helper (exec)) {' '.join(tail)}")
    (process / "status").write_text(
        f"Name:\thelper\nVmPeak:\t{vmpeak_kb} kB\nVmHWM:\t{vmhwm_kb} kB\nVmRSS:\t{vmrss_kb} kB\n")
    (process / "limits").write_text(
        f"Limit                     Soft Limit           Hard Limit           Units\n"
        f"Max address space         {soft}              {hard}              bytes\n")
    return process


def valid_index(*, complete: bool = True, attempted: int = 50_000,
                encoded: int | None = None, durable: int | None = None,
                chunk_count: int = 3) -> dict:
    if encoded is None:
        encoded = attempted if complete else 30_000
    if durable is None:
        durable = encoded if complete else 23_000
    event_counts = [22_000, 22_000, 6_000][:chunk_count]
    chunks = [{"bytes": count * 176, "events": count} for count in event_counts]
    committed_bytes = sum(chunk["bytes"] for chunk in chunks)
    committer = {
        "request_channel_capacity": 0,
        "in_flight_commit_limit": 1,
        "result_channel_capacity": 1,
        "chunk_buffer_count": 2,
        "chunk_buffer_capacity_bytes": 8 * 1024 * 1024,
        "in_flight_commit_high_water": 1,
        "committed_chunks": len(chunks),
        "writer_wait_count": 1,
        "writer_wait_ns": 123,
        "writer_wait_max_ns": 123,
        "thread_elapsed_ns": 1_000,
        "thread_cpu_ns": None,
    }
    return {
        "schema_version": 3,
        "complete": complete,
        "writer_pipeline_schema_version": 2,
        "written_events_scope": "DURABLE_COMMITTED_CHUNK_PREFIX",
        "attempted_events": attempted,
        "encoded_events": encoded,
        "written_events": durable,
        "rejected_events": 0 if complete else attempted - encoded,
        "chunks": chunks,
        "collector_costs": {"chunk_committer": committer},
        "configured_producer_wait_ms": 100,
        "record_bytes": 176,
    }


class PhaseBContractTests(unittest.TestCase):
    def test_proc_stat_rightmost_parenthesis_and_expected_start_ticks(self):
        with tempfile.TemporaryDirectory() as temp:
            root = pathlib.Path(temp)
            fake_proc(root, 101, 777)
            self.assertEqual(read_start_ticks(root, 101), 777)
            snapshot = snapshot_process(root, 101, 777)
            self.assertEqual(snapshot["rlimit_as"]["soft_bytes"], DEFAULT_ADDRESS_SPACE_CAP)
            with self.assertRaisesRegex(ProcessObservationError, "PID_REUSED"):
                snapshot_process(root, 101, 778)

    def test_proc_limits_must_pin_exact_40_mib(self):
        raw = ("Limit Soft Hard Units\n"
               "Max address space 41943040 41943040 bytes\n")
        self.assertEqual(parse_address_space_limit(raw), {
            "soft_bytes": DEFAULT_ADDRESS_SPACE_CAP, "hard_bytes": DEFAULT_ADDRESS_SPACE_CAP})
        with self.assertRaisesRegex(ProcessObservationError, "MISMATCH"):
            parse_address_space_limit("Max address space 32505856 32505856 bytes\n")
        with self.assertRaises(ProcessObservationError):
            parse_address_space_limit("Max address space unlimited unlimited bytes\n")

    def test_status_vmppeak_and_rss_fields_are_bounded_and_typed(self):
        values = parse_status("VmPeak:\t1024 kB\nVmHWM:\t512 kB\nVmRSS:\t256 kB\n")
        self.assertEqual(values["VmPeak"], 1024 * 1024)
        self.assertEqual(values["VmHWM"], 512 * 1024)
        self.assertEqual(values["VmRSS"], 256 * 1024)
        with self.assertRaises(ProcessObservationError):
            parse_status("VmPeak: 4 MB\nVmHWM: 1 kB\nVmRSS: 1 kB\n")

    def test_success_index_requires_pipeline_v2_durable_accounting_and_three_chunks(self):
        result = validate_remote_trace_index(valid_index(), expected_attempted_events=50_000,
                                             expected_complete=True, require_multichunk=True)
        self.assertEqual(result["durable_events"], 50_000)
        self.assertEqual(result["committed_chunks"], 3)

    def test_success_index_rejects_missing_committer_or_stale_counter_meaning(self):
        index = valid_index()
        del index["collector_costs"]["chunk_committer"]
        with self.assertRaisesRegex(ValueError, "COMMITTER_METRICS_MISSING"):
            validate_remote_trace_index(index, expected_attempted_events=50_000,
                                        expected_complete=True, require_multichunk=True)
        index = valid_index()
        index["written_events_scope"] = "ENCODED_EVENTS"
        with self.assertRaisesRegex(ValueError, "WRITTEN_EVENT_SCOPE"):
            validate_remote_trace_index(index, expected_attempted_events=50_000,
                                        expected_complete=True, require_multichunk=True)

    def test_success_index_rejects_committer_chunk_count_mismatch(self):
        index = valid_index()
        index["collector_costs"]["chunk_committer"]["committed_chunks"] = 2
        with self.assertRaisesRegex(ValueError, "CHUNK_ACCOUNTING"):
            validate_remote_trace_index(index, expected_attempted_events=50_000,
                                        expected_complete=True, require_multichunk=True)

    def test_failure_index_preserves_only_a_nonempty_durable_prefix(self):
        index = valid_index(complete=False, chunk_count=1)
        index["chunks"] = [{"bytes": 4_048_000, "events": 23_000}]
        index["collector_costs"]["chunk_committer"]["committed_chunks"] = 1
        result = validate_remote_trace_index(index, expected_attempted_events=50_000,
                                             expected_complete=False)
        self.assertLess(result["durable_events"], result["attempted_events"])
        self.assertGreater(result["durable_events"], 0)

    def test_failure_index_rejects_fabricated_or_empty_durable_prefix(self):
        index = valid_index(complete=False, chunk_count=1, durable=0, encoded=0)
        index["chunks"] = []
        index["collector_costs"]["chunk_committer"]["committed_chunks"] = 0
        with self.assertRaisesRegex(ValueError, "FAILURE_DURABLE_PREFIX_REQUIRED"):
            validate_remote_trace_index(index, expected_attempted_events=50_000,
                                        expected_complete=False)

    def test_helper_summary_carries_runtime_done_receipt_and_finalization_samples(self):
        samples = []
        for i, peak in enumerate((9_000_000, 10_000_000, 11_000_000, 12_000_000, 12_000_000, 12_000_000)):
            samples.append({
                "monotonic_ns": 100 + i * 10, "pid": 101, "start_ticks": 777,
                "rlimit_as": {"soft_bytes": DEFAULT_ADDRESS_SPACE_CAP,
                              "hard_bytes": DEFAULT_ADDRESS_SPACE_CAP},
                "status_bytes": {"VmPeak": peak, "VmHWM": 4_000_000, "VmRSS": 3_000_000},
            })
        names = [
            "round_1_runtime_done_sent", "round_1_receipt_received",
            "round_1_artifacts_validated", "round_2_runtime_done_sent",
            "round_2_receipt_received", "round_2_artifacts_validated"]
        markers = [{"name": name, "sample_index": i, "monotonic_ns": 105 + i * 10}
                   for i, name in enumerate(names)]
        summary = {"status": "HELPER_PROCESS_SAMPLING_COMPLETE", "pid": 101,
                   "start_ticks": 777, "samples": samples, "sample_count": len(samples),
                   "markers": markers, "errors": [],
                   "max_status_bytes": {"VmPeak": 12_000_000, "VmHWM": 4_000_000, "VmRSS": 3_000_000}}
        validate_summary(summary)
        result = validate_helper_process_summary(summary)
        self.assertEqual(result["max_vm_peak_bytes"], 12_000_000)

    def test_helper_summary_allows_one_round_fault_capture_but_requires_its_markers(self):
        samples = [{
            "monotonic_ns": 100 + i * 10, "pid": 101, "start_ticks": 777,
            "rlimit_as": {"soft_bytes": DEFAULT_ADDRESS_SPACE_CAP,
                          "hard_bytes": DEFAULT_ADDRESS_SPACE_CAP},
            "status_bytes": {"VmPeak": 12_000_000, "VmHWM": 4_000_000, "VmRSS": 3_000_000},
        } for i in range(3)]
        summary = {
            "status": "HELPER_PROCESS_SAMPLING_COMPLETE", "pid": 101,
            "start_ticks": 777, "samples": samples, "sample_count": 3, "errors": [],
            "markers": [
                {"name": "round_1_runtime_done_sent", "sample_index": 0, "monotonic_ns": 105},
                {"name": "round_1_receipt_received", "sample_index": 1, "monotonic_ns": 115},
                {"name": "round_1_artifacts_validated", "sample_index": 2, "monotonic_ns": 125},
            ],
            "max_status_bytes": {"VmPeak": 12_000_000, "VmHWM": 4_000_000, "VmRSS": 3_000_000},
        }
        validate_summary(summary, required_rounds=(1,))
        with self.assertRaisesRegex(ProcessObservationError, "MISSING_FINALIZATION"):
            validate_summary(summary)

    def test_helper_summary_rejects_fabricated_peak_or_sample_count(self):
        summary = {
            "status": "HELPER_PROCESS_SAMPLING_COMPLETE", "pid": 101,
            "start_ticks": 777, "samples": [{
                "pid": 101, "start_ticks": 777,
                "rlimit_as": {"soft_bytes": DEFAULT_ADDRESS_SPACE_CAP,
                              "hard_bytes": DEFAULT_ADDRESS_SPACE_CAP},
                "status_bytes": {"VmPeak": 12_000_000, "VmHWM": 4_000_000, "VmRSS": 3_000_000},
            }] * 2,
            "sample_count": 3, "errors": [],
            "markers": [],
            "max_status_bytes": {"VmPeak": 12_000_000, "VmHWM": 4_000_000, "VmRSS": 3_000_000},
        }
        with self.assertRaisesRegex(ProcessObservationError, "SAMPLE_COUNT_RECEIPT"):
            validate_summary(summary)

    def test_helper_summary_rejects_pid_reuse_or_missing_finalization_markers(self):
        summary = {"status": "HELPER_PROCESS_SAMPLING_COMPLETE", "pid": 101,
                   "start_ticks": 777, "samples": [
                       {"monotonic_ns": 100 + i * 10, "pid": 101, "start_ticks": 778,
                        "rlimit_as": {"soft_bytes": DEFAULT_ADDRESS_SPACE_CAP,
                                      "hard_bytes": DEFAULT_ADDRESS_SPACE_CAP},
                        "status_bytes": {"VmPeak": 1, "VmHWM": 1, "VmRSS": 1}}
                       for i in range(2)],
                   "sample_count": 2, "markers": [], "errors": [],
                   "max_status_bytes": {"VmPeak": 1, "VmHWM": 1, "VmRSS": 1}}
        with self.assertRaisesRegex(ProcessObservationError, "HELPER_SAMPLE_IDENTITY"):
            validate_summary(summary)

    def test_fixture_event_count_derivation_exceeds_two_chunk_buffers(self):
        self.assertEqual(50_000 * 176, 8_800_000)
        self.assertGreater(50_000 * 176, 2 * 4 * 1024 * 1024)

    def test_draft_has_no_executable_helper_identity(self):
        candidate = json.loads((ROOT / "candidate.json").read_text())
        self.assertEqual(candidate["status"], "DRAFT_V3_WAITING_FOR_ROOT_REVIEWED_INPUT_AND_EXECUTION")
        self.assertEqual(candidate["supersedes_candidate_sha256"], "410a43b12ece6c8127ac44105e8fcaec53afe53307df1755e42d5506db4e5a7d")
        self.assertIsNone(candidate["new_helper_sha256"])
        self.assertEqual(candidate["historical_helper_sha256_excluded"],
                         "8fbd1ad2b3e62b2ce728d6b416e423027529eacc7b89f10786154b59305bd1e9")

    def test_synthetic_probe_snapshot_changes_only_event_count_and_fixture_label(self):
        base = (ROOT / "probe/src/bin/remote_trace_probe_base.rs").read_text()
        derived = (ROOT / "probe/src/bin/remote_trace_probe.rs").read_text()
        expected = base.replace("const EVENT_COUNT: u64 = 1_000;",
                                "const EVENT_COUNT: u64 = 50_000;")
        expected = expected.replace('fixture: "LOCAL_REMOTE_PROTOCOL_FIXTURE"',
                                    'fixture: "PHASE_B_SYNTHETIC_MULTICHUNK_PROBE"')
        self.assertEqual(derived, expected)

    def test_fixture_uses_outer_tls_assets_and_observes_uploaded_index_and_helper(self):
        fixture = (ROOT / "fixture/protocol_fixture.py").read_text()
        self.assertIn("QUALIFICATION_TLS_CERTIFICATE", fixture)
        self.assertIn("QUALIFICATION_TLS_PRIVATE_KEY", fixture)
        self.assertIn("QUALIFICATION_TLS_SETUP_RECEIPT", fixture)
        self.assertIn("HelperProcessSampler(extension_process.pid)", fixture)
        self.assertIn("validate_remote_trace_index(", fixture)
        self.assertIn('remote_index_obj["body"]', fixture)
        self.assertNotIn('"openssl", "req"', fixture)

    def test_candidate_source_manifest_hash_and_all_rows_match(self):
        candidate = json.loads((ROOT / "candidate.json").read_text())
        manifest_path = ROOT / "source-manifest.json"
        raw = manifest_path.read_bytes()
        self.assertEqual(hashlib.sha256(raw).hexdigest(), candidate["source_manifest_sha256"])
        manifest = json.loads(raw)
        self.assertEqual(manifest["schema"], "phase-b-source-snapshot-manifest-v3")
        self.assertEqual(manifest["status"], "SOURCE_SNAPSHOT_HASHES_VERIFIED_V3")
        self.assertEqual(manifest["file_count"], len(manifest["files"]))
        for row in manifest["files"]:
            path = ROOT.parents[3] / row["path"]
            body = path.read_bytes()
            self.assertEqual(len(body), row["bytes"], row["path"])
            self.assertEqual(hashlib.sha256(body).hexdigest(), row["sha256"], row["path"])


if __name__ == "__main__":
    unittest.main()
