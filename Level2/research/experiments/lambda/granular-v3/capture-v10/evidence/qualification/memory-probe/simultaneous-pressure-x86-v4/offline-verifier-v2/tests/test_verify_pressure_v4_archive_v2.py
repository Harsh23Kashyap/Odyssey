"""Offline regressions for the post-run namespace-aware pressure verifier."""
from __future__ import annotations

import copy
import importlib.util
import json
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[6]
CASE = ROOT / "evidence/qualification/memory-probe/simultaneous-pressure-x86-v4"
ARCHIVE = CASE / "run-008-output/pressure-v4-run-008-99971932-8ff4-4fe8-9eb5-d83362939974.tar.gz"
ARCHIVE_RECEIPT = CASE / "run-008-output/pressure-v4-run-008-99971932-8ff4-4fe8-9eb5-d83362939974.receipt.json"
CANDIDATE = CASE / "candidate-v7/candidate-manifest.json"
VERIFIER_PATH = CASE / "offline-verifier-v2/verify_pressure_v4_archive_v2.py"

spec = importlib.util.spec_from_file_location("pressure_v4_verifier_v2", VERIFIER_PATH)
verifier = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(verifier)


class NamespaceJoinRegression(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        receipt = json.loads(ARCHIVE_RECEIPT.read_text())
        cls.payload, _ = verifier.read_verified_archive(
            ARCHIVE, receipt["archive_sha256"], receipt["archive_bytes"])
        cls.report = verifier.json_member(cls.payload, "pressure-overlap/report.json")
        cls.rows = [json.loads(line) for line in
                    cls.payload["helper-process-samples.jsonl"].splitlines() if line]
        candidate = json.loads(CANDIDATE.read_text())
        helper = next(row for row in candidate["files"]
                      if row["path"] == "binaries/telemetry-extension")
        cls.expected_identity = cls.report["simultaneous_pressure_overlap"]["helper_target_identity"]
        cls.exe_sha256 = helper["sha256"]
        cls.exe_bytes = helper["bytes"]

    def test_actual_archive_joins_inner_pid_suffix_to_stable_outer_identity(self):
        ok, detail = verifier.validate_helper_process_rows(
            self.rows, self.expected_identity, self.exe_sha256, self.exe_bytes)
        self.assertTrue(ok, detail)
        self.assertEqual(detail["outer_host_pid"], 1271)
        self.assertEqual(detail["start_ticks"], 5567)
        self.assertEqual(detail["outer_nspid_hierarchy"], [1271, 11])
        self.assertEqual(detail["inner_namespace_suffix"], [11])
        self.assertEqual(detail["matched_rows"], 105)

    def test_actual_archive_maps_are_bound_to_the_same_outer_process(self):
        self.assertTrue(verifier._verify_maps_files(
            self.payload, self.rows, self.expected_identity, self.exe_sha256, self.exe_bytes))

    def test_pid_reuse_start_ticks_mismatch_is_rejected(self):
        rows = copy.deepcopy(self.rows)
        for row in rows:
            process = row.get("helper")
            if isinstance(process, dict) and process.get("pid") == 1271:
                process["start_ticks"] = 5568
        ok, detail = verifier.validate_helper_process_rows(
            rows, self.expected_identity, self.exe_sha256, self.exe_bytes)
        self.assertFalse(ok)
        self.assertIn("kernel_start_ticks_mismatch", detail["reason"])

    def test_multiple_outer_ancestors_for_same_inner_pid_are_rejected(self):
        rows = copy.deepcopy(self.rows)
        template = next(row for row in rows if isinstance(row.get("helper"), dict))
        ambiguous = copy.deepcopy(template)
        ambiguous["helper"]["pid"] = 2222
        ambiguous["helper"]["nspid"] = "2222\t11"
        rows.append(ambiguous)
        ok, detail = verifier.validate_helper_process_rows(
            rows, self.expected_identity, self.exe_sha256, self.exe_bytes)
        self.assertFalse(ok)
        self.assertIn("ambiguous_or_changed_outer_host_pid_start_ticks", detail["reason"])
        self.assertIn("ambiguous_or_changed_outer_nspid_hierarchy", detail["reason"])

    def test_wrong_namespace_suffix_is_not_joined(self):
        rows = copy.deepcopy(self.rows)
        for row in rows:
            process = row.get("helper")
            if isinstance(process, dict):
                process["nspid"] = "1271\t12"
        ok, detail = verifier.validate_helper_process_rows(
            rows, self.expected_identity, self.exe_sha256, self.exe_bytes)
        self.assertFalse(ok)
        self.assertEqual(detail["reason"], "helper_pid_not_found_in_nspid_hierarchy")

    def test_maps_absence_is_rejected(self):
        rows = copy.deepcopy(self.rows)
        for row in rows:
            process = row.get("helper")
            if isinstance(process, dict):
                process.pop("maps_snapshot", None)
        self.assertFalse(verifier._verify_maps_files(
            self.payload, rows, self.expected_identity, self.exe_sha256, self.exe_bytes))


if __name__ == "__main__":
    unittest.main()
