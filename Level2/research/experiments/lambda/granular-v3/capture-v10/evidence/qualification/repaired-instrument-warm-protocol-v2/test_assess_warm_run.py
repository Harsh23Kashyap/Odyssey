import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
MODULE_PATH = HERE / "source" / "assess_warm_run.py"
spec = importlib.util.spec_from_file_location("assess_warm_run_under_test", MODULE_PATH)
assess_mod = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = assess_mod
spec.loader.exec_module(assess_mod)


def write_json(root, rel, value):
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(value, sort_keys=True) + "\n")


def make_output(root, terminal=True, requested=20, actual=1, fixture_sha=None):
    fixture_sha = fixture_sha or assess_mod.LEGACY_Q6_FIXTURE
    report = {
        "schema_version": 1, "scope": "LOCAL_AL2023_WARM_REPEAT_HELPER_RETENTION_DIAGNOSTIC",
        "qualification_state": "DIAGNOSTIC_ONLY_NOT_QUALIFICATION",
        "requested_rounds": requested, "trace_mode": "on", "fresh_process": False,
        "source_freeze_sha256": assess_mod.EXPECTED_BINDINGS["source_freeze_sha256"],
        "build_manifest_sha256": assess_mod.EXPECTED_BINDINGS["build_manifest_sha256"],
        "helper_sha256": assess_mod.EXPECTED_BINDINGS["helper_sha256"],
        "launcher_sha256": assess_mod.EXPECTED_BINDINGS["launcher_sha256"],
        "fixture_sha256": fixture_sha,
        "probe_sha256": assess_mod.EXPECTED_BINDINGS["probe_sha256"],
        "container_image": assess_mod.EXPECTED_BINDINGS["container_image"],
        "supplemental_probe_binding": {
            "source_sha256": assess_mod.EXPECTED_BINDINGS["supplemental_source_sha256"],
            "manifest_sha256": assess_mod.EXPECTED_BINDINGS["supplemental_manifest_sha256"],
            "lock_sha256": assess_mod.EXPECTED_BINDINGS["supplemental_lock_sha256"],
            "binary_sha256": assess_mod.EXPECTED_BINDINGS["probe_sha256"]},
        "binary_snapshots": {
            "telemetry_extension": {"sha256": assess_mod.EXPECTED_BINDINGS["helper_sha256"]},
            "supplemental_pressure_probe": {"sha256": assess_mod.EXPECTED_BINDINGS["probe_sha256"]}},
        "extension_sha256": assess_mod.EXPECTED_BINDINGS["helper_sha256"],
        "error": "synthetic partial diagnostic", "complete": False,
        "helper_launcher_rlimit": {"requested_bytes": 40*1024*1024,
                                   "effective_bytes": 40*1024*1024,
                                   "hard_bytes": 40*1024*1024,
                                   "vm_size_before_bytes": 8*1024*1024},
        "helper_allocator_snapshots": [
            {"boundary": boundary, "cap_bytes": 31*1024*1024,
             "high_water_bytes": 24*1024*1024, "denied_allocations": 0}
            for boundary in ("startup", "shutdown")],
        "sequential_rounds": [
            {"round": i, "worker_before_runtime_done": {
                "round": i, "pressure_bytes": 10485760,
                "heap": {"capacity_bytes": 16777216, "charged_peak_bytes": 14943880},
                "trace_index_before_runtime_done": {
                    "telemetry_arena_capacity_bytes": 8388608,
                    "remote_producer_arena_bytes": 4194304}},
             "simultaneous_pressure_overlap": {
                 "verified": True, "helper_pid": 24, "s3_response_hold_ns": 500000000,
                 "helper_target_identity": {"host_pid": 24, "start_ticks": 9717,
                     "nspid_hierarchy": [24], "exe": "/opt/granular-telemetry/telemetry-extension"},
                 "worker_charged_peak_bytes_at_hold": 14943880, "worker_capacity_bytes": 16777216,
                 "helper_vm_samples_during_held_put": [
                     {"pid": 24, "start_ticks": 9717, "nspid_hierarchy": [24],
                      "exe": "/opt/granular-telemetry/telemetry-extension", "vmsize_kib": 35280,
                      "within_40_mib_vmsize": True} for _ in range(3)]}}
            for i in range(1, actual + 1)],
        "pressure_overlap_diagnostics": {
            "verified": True, "checks": {k: True for k in (
                "at_least_three_samples", "gated_response_at_least_400ms",
                "sample_pid_matches_helper", "all_samples_within_40mib_vmsize",
                "stable_pid_start_ticks_nspid_exe", "nspid_ends_at_helper_pid",
                "positive_start_ticks", "canonical_helper_executable")},
            "samples": [{}, {}, {}], "response_hold_ns": 500000000}}
    write_json(root, "scenario/on-warm20/capture/report.json", report)
    write_json(root, "scenario/on-warm20/capture/evidence.json", report)
    runner = {"scenario": {"id": "on-warm20", "rounds": requested, "trace_mode": "on"},
              "result": {"error": report["error"]}, "exit_code": 1, "passed": False,
              "timed_out": False, "drains_done": True}
    write_json(root, "scenario/on-warm20/runner-receipt.json", runner)
    write_json(root, "scenario/matrix-receipt.json", {
        "scenario_id": "on-warm20", "scenario_count": 1, "passed_count": 0,
        "status": "SCENARIO_FAILED_FAIL_CLOSED",
        "scenarios": [{"id": "on-warm20", "passed": False}]})
    write_json(root, "results-copy-status.json", {
        "results_copy_status": "COPIED", "copy_exit_code": 0,
        "guest_exit_code": 1, "container_exit_code": 1})
    write_json(root, "actual-assessment.json", {
        "host_action": "test-only", "requested_rounds": requested,
        "verified_recorded_rounds": actual, "error": report["error"]})
    (root / "workload-started.marker").write_text("true\n")
    if terminal:
        (root / "guest-exit-code.txt").write_text("1\n")
        (root / "container-exit-code.txt").write_text("1\n")
        write_json(root, "guest-exit-receipt.json", {
            "status": "GUEST_RUN_FAILED", "guest_exit_code": 1,
            "container_exit_code": 1, "container_started": True,
            "workload_started": True, "overlay_members_verified": True})
    rows = []
    for p in sorted(x for x in root.rglob("*") if x.is_file() and x.name not in (
            "artifact-hashes.tsv", "results-copy-status.json", "actual-assessment.json")):
        digest = hashlib.sha256(p.read_bytes()).hexdigest()
        rows.append(f"{digest}  ./{p.relative_to(root).as_posix()}")
    (root / "artifact-hashes.tsv").write_text("\n".join(rows) + "\n")




def refresh_manifest(root):
    rows = []
    excluded = {"artifact-hashes.tsv", "results-copy-status.json", "actual-assessment.json"}
    for path in sorted(p for p in root.rglob("*") if p.is_file() and p.name not in excluded):
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        rows.append(f"{digest}  ./{path.relative_to(root).as_posix()}")
    (root / "artifact-hashes.tsv").write_text("\n".join(rows) + "\n")


def make_v4_sink_failure_output(root):
    make_output(root, terminal=True, requested=1, actual=1,
                fixture_sha=assess_mod.CURRENT_V4_FIXTURE)
    old = root / "scenario/on-warm20"
    new = root / "scenario/failure-collector_sink_failure"
    old.rename(new)
    report_path = new / "capture/report.json"
    report = json.loads(report_path.read_text())
    report.update({
        "fixture_sha256": assess_mod.CURRENT_V4_FIXTURE,
        "complete": True, "error": None, "fault_case": "collector_sink_failure",
        "failure_case": "collector_sink_failure", "failure_type": "COLLECTOR_SINK_FAILURE",
        "fault_triggered": True, "helper_teardown_complete": True,
        "worker_teardown_complete": True, "partial_evidence_retained": True,
        "fallible_exhaustion": {"observed": True},
        "network_overlap_policy": {"applicability": "NOT_APPLICABLE",
                                   "gate_kind": "none", "key_suffix": None},
        "s3_events": [
            {"method": "PUT", "key": "campaigns/fixture-campaign/faults/collector_sink_failure/a/trace/trace-index.json"},
            {"method": "PUT", "key": "campaigns/fixture-campaign/faults/collector_sink_failure/a/trace/retained-chunks.jsonl"},
        ],
        "extension_exit_code": 0, "probe_exit_code": 0,
        "helper_launcher_rlimit": {"requested_bytes": 40*1024*1024,
                                   "effective_bytes": 40*1024*1024,
                                   "hard_bytes": 40*1024*1024,
                                   "vm_size_before_bytes": 8*1024*1024},
        "helper_allocator_snapshots": [
            {"boundary": boundary, "cap_bytes": 31*1024*1024,
             "high_water_bytes": 24*1024*1024, "denied_allocations": 0}
            for boundary in ("startup", "shutdown")],
    })
    row = report["sequential_rounds"][0]
    prefix = "campaigns/fixture-campaign/faults/collector_sink_failure/a"
    row["artifact_prefix"] = prefix
    row["worker_before_runtime_done"].update({
        "fault_case": "collector_sink_failure", "trace_complete": False,
        "trace_status": "incomplete", "attempted_event_count": 1000,
        "pressure_bytes": 10*1024*1024,
        "heap": {"capacity_bytes": 16*1024*1024, "charged_peak_bytes": 14943880},
        "written_event_count": 100})
    row["late_receipt"] = {
        "status": "INCOMPLETE", "trace_complete": False, "resources_complete": True,
        "archive_complete": True, "final_workspace_cleanup": False,
        "retained_chunks_complete": True, "retained_chunk_count": 1,
        "sampler_summary": {"samples": 5}}
    row["helper_receipt_settled"] = True
    row["helper_receipt_incomplete"] = True
    row["partial_workspace_retained"] = True
    row["workspace_removed_after_receipt"] = False
    row["retention_integrity"] = {"audit": {"complete": True}}
    row["simultaneous_pressure_overlap"] = {
        "applicability": "NOT_APPLICABLE", "verified": False,
        "gate_observed": False, "gate_kind": "none",
        "observed_worker_chunk_put_count": 0,
        "worker_capacity_bytes": 16*1024*1024,
        "worker_charged_peak_bytes_at_hold": 14681552,
        "helper_vm_samples_during_held_put": []}
    write_json(root, "scenario/failure-collector_sink_failure/capture/report.json", report)
    write_json(root, "scenario/failure-collector_sink_failure/capture/evidence.json", report)
    runner = json.loads((new / "runner-receipt.json").read_text())
    runner.update({"scenario": {"id": "failure-collector_sink_failure",
                               "rounds": 1, "trace_mode": "on"},
                   "result": {"error": None}, "exit_code": 0, "passed": True})
    write_json(root, "scenario/failure-collector_sink_failure/runner-receipt.json", runner)
    write_json(root, "scenario/matrix-receipt.json", {
        "scenario_id": "failure-collector_sink_failure", "scenario_count": 1,
        "passed_count": 1, "status": "SCENARIO_PASSED_DIAGNOSTIC_ONLY",
        "scenarios": [{"id": "failure-collector_sink_failure", "passed": True}]})
    (root / "guest-exit-code.txt").write_text("0\n")
    (root / "container-exit-code.txt").write_text("0\n")
    write_json(root, "guest-exit-receipt.json", {
        "status": "GUEST_RUN_SUCCEEDED", "guest_exit_code": 0,
        "container_exit_code": 0, "container_started": True,
        "workload_started": True, "overlay_members_verified": True})
    write_json(root, "results-copy-status.json", {
        "results_copy_status": "COPIED", "copy_exit_code": 0,
        "guest_exit_code": 0, "container_exit_code": 0})
    refresh_manifest(root)


def make_complete_normal_output(root):
    make_output(root, terminal=True, requested=1, actual=1)
    report_path = root / "scenario/on-warm20/capture/report.json"
    report = json.loads(report_path.read_text())
    report.update(complete=True, error=None)
    write_json(root, "scenario/on-warm20/capture/report.json", report)
    write_json(root, "scenario/on-warm20/capture/evidence.json", report)
    runner_path = root / "scenario/on-warm20/runner-receipt.json"
    runner = json.loads(runner_path.read_text())
    runner.update(exit_code=0, passed=True, result={"error": None})
    write_json(root, "scenario/on-warm20/runner-receipt.json", runner)
    write_json(root, "scenario/matrix-receipt.json", {
        "scenario_id": "on-warm20", "scenario_count": 1, "passed_count": 1,
        "status": "SCENARIO_PASSED_DIAGNOSTIC_ONLY",
        "scenarios": [{"id": "on-warm20", "passed": True}]})
    (root / "guest-exit-code.txt").write_text("0\n")
    (root / "container-exit-code.txt").write_text("0\n")
    write_json(root, "guest-exit-receipt.json", {
        "status": "GUEST_RUN_SUCCEEDED", "guest_exit_code": 0,
        "container_exit_code": 0, "container_started": True,
        "workload_started": True, "overlay_members_verified": True})
    write_json(root, "results-copy-status.json", {
        "results_copy_status": "COPIED", "copy_exit_code": 0,
        "guest_exit_code": 0, "container_exit_code": 0})
    refresh_manifest(root)


class WarmAssessmentTests(unittest.TestCase):
    def test_partial_synthetic_run_is_diagnostic_and_never_admitted(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            make_output(root)
            got = assess_mod.assess(root)
            self.assertEqual(got["status"], "FAILED_DIAGNOSTIC_ONLY")
            self.assertIs(got["main_admission"], False)
            self.assertEqual(got["scenario"]["requested_rounds"], 20)
            self.assertEqual(got["scenario"]["actual_rounds"], 1)
            self.assertEqual(got["error"], "synthetic partial diagnostic")
            self.assertEqual(got["pressure"]["status"], "PASS_FOR_RECORDED_ROUND(S)")
            self.assertEqual(got["pacing"]["status"], "NOT_ATTESTED")
            self.assertEqual(got["resource_caps"]["container"]["memory_bytes"], 192 * 1024 * 1024)
            self.assertIn("REQUESTED_ROUNDS_NOT_COMPLETED", got["failure_reasons"])


    def test_complete_synthetic_run_stays_diagnostic_only(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            make_output(root, requested=2, actual=2)
            report_path = root / "scenario/on-warm20/capture/report.json"
            report = json.loads(report_path.read_text())
            report["complete"] = True
            report["error"] = None
            for row in report["sequential_rounds"]:
                row["runtime_done_pacing"] = {
                    "required": True, "minimum_elapsed_seconds": 13.0,
                    "elapsed_after_wait_seconds": 13.1,
                    "minimum_met_before_runtime_done": True,
                    "elapsed_after_platform_runtime_done_send_seconds": 13.2}
            for rel in ("scenario/on-warm20/capture/report.json", "scenario/on-warm20/capture/evidence.json"):
                (root / rel).write_text(json.dumps(report, sort_keys=True) + "\n")
            runner_path = root / "scenario/on-warm20/runner-receipt.json"
            runner = json.loads(runner_path.read_text())
            runner.update(exit_code=0, passed=True, result={"error": None})
            runner_path.write_text(json.dumps(runner, sort_keys=True) + "\n")
            write_json(root, "scenario/matrix-receipt.json", {
                "scenario_id": "on-warm20", "scenario_count": 1, "passed_count": 1,
                "status": "SCENARIO_PASSED_DIAGNOSTIC_ONLY",
                "scenarios": [{"id": "on-warm20", "passed": True}]})
            (root / "guest-exit-code.txt").write_text("0\n")
            (root / "container-exit-code.txt").write_text("0\n")
            write_json(root, "guest-exit-receipt.json", {
                "status": "GUEST_RUN_SUCCEEDED", "guest_exit_code": 0,
                "container_exit_code": 0, "container_started": True,
                "workload_started": True, "overlay_members_verified": True})
            write_json(root, "results-copy-status.json", {
                "results_copy_status": "COPIED", "copy_exit_code": 0,
                "guest_exit_code": 0, "container_exit_code": 0})
            write_json(root, "actual-assessment.json", {
                "host_action": "synthetic-only", "requested_rounds": 2,
                "verified_recorded_rounds": 2, "error": None})
            rows = []
            for f in sorted(x for x in root.rglob("*") if x.is_file() and x.name not in (
                    "artifact-hashes.tsv", "results-copy-status.json", "actual-assessment.json")):
                rows.append(f"{hashlib.sha256(f.read_bytes()).hexdigest()}  ./{f.relative_to(root).as_posix()}")
            (root / "artifact-hashes.tsv").write_text("\n".join(rows) + "\n")
            got = assess_mod.assess(root)
            self.assertEqual(got["status"], "PASSED_DIAGNOSTIC_ONLY")
            self.assertIs(got["main_admission"], False)
            self.assertEqual(got["scenario"]["actual_rounds"], 2)
            self.assertEqual(got["pacing"]["status"], "COMPLETE")

    def test_host_assessment_sidecar_is_optional_and_not_authoritative(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            make_output(root)
            (root / "actual-assessment.json").unlink()
            got = assess_mod.assess(root)
            self.assertEqual(got["status"], "FAILED_DIAGNOSTIC_ONLY")
            self.assertIs(got["main_admission"], False)
            self.assertIs(got["terminal_outcomes"]["host_assessment_sidecar_used"], False)
            self.assertFalse(got["artifact_inventory"]["host_assessment_optional_and_untrusted"])

    def test_v6_fixture_pin_is_explicit_and_unknown_fixture_is_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            make_output(root, fixture_sha=assess_mod.CURRENT_V6_FIXTURE)
            got = assess_mod.assess(root)
            self.assertEqual(got["fixture_build_bindings"]["fixture_sha256"],
                             assess_mod.CURRENT_V6_FIXTURE)
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            make_output(root, fixture_sha="0" * 64)
            with self.assertRaisesRegex(assess_mod.AssessmentRefused,
                                        "BINDING_MISMATCH:fixture_sha256_for_scenario"):
                assess_mod.assess(root)

    def test_missing_container_terminal_receipt_is_refused_even_if_report_exists(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            make_output(root, terminal=False)
            with self.assertRaisesRegex(assess_mod.AssessmentRefused, "MISSING_TERMINAL_STATUS"):
                assess_mod.assess(root)

    def test_artifact_corruption_is_refused_before_report_interpretation(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            make_output(root)
            p = root / "scenario/on-warm20/capture/report.json"
            p.write_text(p.read_text() + " ")
            with self.assertRaisesRegex(assess_mod.AssessmentRefused, "ARTIFACT_HASH_MISMATCH"):
                assess_mod.assess(root)

    def test_path_traversal_in_artifact_manifest_is_refused(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            make_output(root)
            p = root / "artifact-hashes.tsv"
            p.write_text("0" * 64 + "  ./../outside\n")
            with self.assertRaisesRegex(assess_mod.AssessmentRefused, "ARTIFACT_PATH_INVALID"):
                assess_mod.assess(root)

    def test_normal_run_requires_helper_rlimit_and_allocator_caps(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            make_complete_normal_output(root)
            got = assess_mod.assess(root)
            self.assertEqual(got["status"], "PASSED_DIAGNOSTIC_ONLY")
            self.assertTrue(got["runtime_limits_observed"]["helper_rlimit_and_allocator_cap_check"])
            report_path = root / "scenario/on-warm20/capture/report.json"
            report = json.loads(report_path.read_text())
            report["helper_launcher_rlimit"]["effective_bytes"] = 41*1024*1024
            write_json(root, "scenario/on-warm20/capture/report.json", report)
            write_json(root, "scenario/on-warm20/capture/evidence.json", report)
            refresh_manifest(root)
            got = assess_mod.assess(root)
            self.assertEqual(got["status"], "FAILED_DIAGNOSTIC_ONLY")
            self.assertFalse(got["main_admission"])
            self.assertFalse(got["runtime_limits_observed"]["helper_rlimit_and_allocator_cap_check"])
            self.assertIn("HELPER_MEMORY_CAP_EVIDENCE_INCOMPLETE", got["failure_reasons"])

    def test_v4_sink_failure_is_truthfully_non_overlapping_diagnostic(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            make_v4_sink_failure_output(root)
            got = assess_mod.assess(root)
            self.assertEqual(got["status"], "PASSED_DIAGNOSTIC_ONLY")
            self.assertIs(got["main_admission"], False)
            self.assertEqual(got["pressure"]["status"],
                             "NOT_APPLICABLE_VERIFIED_COLLECTOR_SINK_FAILURE")
            self.assertEqual(got["fault_assessment"]["request_chunk_put_count_from_raw_events"], 0)
            self.assertTrue(got["fault_assessment"]["helper_rlimit_cap_check"])
            self.assertTrue(got["fault_assessment"]["helper_allocator_cap_check"])
            self.assertIsNone(got["runtime_limits_observed"]["max_sampled_helper_virtual_bytes"])
            self.assertEqual(got["runtime_limits_observed"]["helper_vm_limit_status"],
                             "NOT_SAMPLED_NO_GATED_PUT")

    def test_v4_sink_failure_rejects_bad_gate_or_hidden_chunk_put(self):
        mutations = (
            ("gate claimed", lambda r: r["sequential_rounds"][0]["simultaneous_pressure_overlap"].update(
                applicability="REQUIRED")),
            ("hidden chunk PUT", lambda r: r["s3_events"].append({
                "method": "PUT",
                "key": r["sequential_rounds"][0]["artifact_prefix"] +
                      "/trace/chunk-00000000.gtrace"})),
        )
        for label, mutate in mutations:
            with self.subTest(label=label), tempfile.TemporaryDirectory() as td:
                root = Path(td)
                make_v4_sink_failure_output(root)
                report_path = root / "scenario/failure-collector_sink_failure/capture/report.json"
                report = json.loads(report_path.read_text())
                evidence_path = root / "scenario/failure-collector_sink_failure/capture/evidence.json"
                mutate(report)
                report_path.write_text(json.dumps(report, sort_keys=True) + "\n")
                evidence_path.write_text(json.dumps(report, sort_keys=True) + "\n")
                refresh_manifest(root)
                with self.assertRaises(assess_mod.AssessmentRefused):
                    assess_mod.assess(root)

    def test_v4_sink_failure_rejects_worker_heap_capacity_drift(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            make_v4_sink_failure_output(root)
            report_path = root / "scenario/failure-collector_sink_failure/capture/report.json"
            report = json.loads(report_path.read_text())
            report["sequential_rounds"][0]["worker_before_runtime_done"]["heap"]["capacity_bytes"] = 15*1024*1024
            evidence_path = root / "scenario/failure-collector_sink_failure/capture/evidence.json"
            report_path.write_text(json.dumps(report, sort_keys=True) + "\n")
            evidence_path.write_text(json.dumps(report, sort_keys=True) + "\n")
            refresh_manifest(root)
            with self.assertRaisesRegex(assess_mod.AssessmentRefused,
                                        "SINK_FAILURE_WORKER_PRESSURE_CAPACITY_INVALID"):
                assess_mod.assess(root)

    def test_v4_failure_scenario_rejects_wrong_fault_identity(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            make_v4_sink_failure_output(root)
            report_path = root / "scenario/failure-collector_sink_failure/capture/report.json"
            report = json.loads(report_path.read_text())
            report["fault_case"] = "trace_cap"
            evidence_path = root / "scenario/failure-collector_sink_failure/capture/evidence.json"
            report_path.write_text(json.dumps(report, sort_keys=True) + "\n")
            evidence_path.write_text(json.dumps(report, sort_keys=True) + "\n")
            refresh_manifest(root)
            with self.assertRaisesRegex(assess_mod.AssessmentRefused,
                                        "SCENARIO_FAULT_CASE_MISMATCH"):
                assess_mod.assess(root)

    def test_resource_cap_source_drift_is_refused(self):
        with mock.patch.object(assess_mod, "PINNED_GUEST_RUN_SHA256", "0" * 64):
            with self.assertRaisesRegex(assess_mod.AssessmentRefused,
                                        "PINNED_GUEST_RESOURCE_CONTRACT_CHANGED"):
                assess_mod._resource_contract()

    def test_missing_round_cannot_be_reported_as_complete(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            make_output(root, requested=2, actual=1,
                        fixture_sha=assess_mod.CURRENT_V4_FIXTURE)
            got = assess_mod.assess(root)
            self.assertEqual(got["status"], "FAILED_DIAGNOSTIC_ONLY")
            self.assertFalse(got["main_admission"])
            self.assertIn("REQUESTED_ROUNDS_NOT_COMPLETED", got["failure_reasons"])
            self.assertNotEqual(got["pressure"]["status"], "COMPLETE_ALL_REQUESTED_ROUNDS")

    def test_binding_mismatch_and_wrong_report_copy_are_refused(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            make_output(root)
            p = root / "scenario/on-warm20/capture/report.json"
            data = json.loads(p.read_text())
            data["helper_sha256"] = "0" * 64
            p.write_text(json.dumps(data))
            (root / "scenario/on-warm20/capture/evidence.json").write_text(json.dumps(data))
            # Refresh the local test fixture's artifact inventory.
            rows = []
            for f in sorted(x for x in root.rglob("*") if x.is_file() and x.name not in (
                    "artifact-hashes.tsv", "results-copy-status.json", "actual-assessment.json")):
                rows.append(f"{hashlib.sha256(f.read_bytes()).hexdigest()}  ./{f.relative_to(root).as_posix()}")
            (root / "artifact-hashes.tsv").write_text("\n".join(rows) + "\n")
            with self.assertRaisesRegex(assess_mod.AssessmentRefused, "BINDING_MISMATCH:helper_sha256"):
                assess_mod.assess(root)


if __name__ == "__main__":
    unittest.main()
