from pathlib import Path
import importlib.util
import json
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location("admission_inventory", HERE / "collect.py")
collector = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = collector
SPEC.loader.exec_module(collector)


class InventoryTests(unittest.TestCase):
    def test_missing_outputs_remain_pending_and_reserve_path_is_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            missing = collector.inventory_tree(root, "qualification/not-yet-captured")
            self.assertEqual(missing["state"], "PENDING_NOT_PRESENT")
            with self.assertRaisesRegex(collector.InventoryError, "RESERVE_PATH_FORBIDDEN"):
                collector.inventory_tree(root, "reserve/private")

    def test_small_files_are_hashed_but_large_files_are_only_inventoried(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            tree = root / "evidence/output"
            tree.mkdir(parents=True)
            (tree / "receipt.json").write_text('{"bounded":true}')
            (tree / "large.bin").write_bytes(b"x" * (collector.MAX_HASH_BYTES + 1))
            result = collector.inventory_tree(root, "evidence/output")
            self.assertEqual(result["state"], "PRESENT_SNAPSHOT_ONLY")
            rows = {Path(row["path"]).name: row for row in result["files"]}
            self.assertEqual(rows["receipt.json"]["content_state"], "HASHED_STABLE_SNAPSHOT")
            self.assertIsNotNone(rows["receipt.json"]["sha256"])
            self.assertEqual(rows["large.bin"]["content_state"], "SIZE_LIMIT_NOT_HASHED")
            self.assertIsNone(rows["large.bin"]["sha256"])
            self.assertEqual(result["file_count"], 2)

    def test_symlink_is_recorded_as_untrusted_and_not_followed(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            tree = root / "evidence/output"
            tree.mkdir(parents=True)
            outside = root / "outside.txt"
            outside.write_text("do not read")
            (tree / "outside-link").symlink_to(outside)
            result = collector.inventory_tree(root, "evidence/output")
            self.assertEqual(result["file_count"], 0)
            self.assertEqual(result["unsafe_or_unreadable_entries"], ["evidence/output/outside-link"])

    def test_artifact_paths_come_from_manifest_fields(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            lambda_dir = "evidence/build/artifacts/freeze/lambda"
            lambda_path = root / lambda_dir
            lambda_path.mkdir(parents=True)
            launcher = root / "evidence/build/artifacts/freeze/telemetry-limit-launcher"
            launcher.parent.mkdir(parents=True, exist_ok=True)
            manifest = {"lambda_dir": lambda_dir,
                        "worker_package_path": "evidence/build/artifacts/freeze/worker.zip",
                        "telemetry_layer_path": "evidence/build/artifacts/freeze/layer.zip",
                        "launcher_command": ["zig", "cc", "-o", str(launcher)]}
            paths = collector.artifact_locations(root, manifest)
            self.assertEqual(paths["bootstrap"], lambda_dir + "/bootstrap/bootstrap")
            self.assertEqual(paths["helper"], lambda_dir + "/telemetry-extension/bootstrap")
            self.assertEqual(paths["launcher"], "evidence/build/artifacts/freeze/telemetry-limit-launcher")
            self.assertEqual(paths["worker_package"], manifest["worker_package_path"])
            self.assertEqual(paths["telemetry_layer"], manifest["telemetry_layer_path"])

    def test_inventory_report_is_non_admission_and_does_not_write_gate_pass(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "evidence/build").mkdir(parents=True)
            (root / "config").mkdir()
            (root / "evidence/qualification/repaired-instrument-linux-admission-v1").mkdir(parents=True)
            (root / "evidence/build/manifest.json").write_text(json.dumps({
                "source_freeze_sha256": "a" * 64, "verified_source_identity_sha256": "b" * 64,
                "architecture": "x86_64", "remote_trace_memory_identity": {},
                "lambda_dir": "evidence/build/artifacts/freeze/lambda",
                "launcher_command": ["cc", "-o", str(root / "evidence/build/artifacts/freeze/telemetry-limit-launcher")],
                "worker_package_path": None, "telemetry_layer_path": None,
                "package_sha256": None, "telemetry_layer_sha256": None,
                "bootstrap_sha256": None, "extension_sha256": None, "launcher_sha256": None}))
            (root / "config/telemetry-allocation-contract-v2.json").write_text("{}")
            (root / "evidence/qualification/repaired-instrument-linux-admission-v1/requirements.json").write_text(json.dumps({
                "checks": [{"id": "x", "evidence": []}],
                "main_dispatch_authorized": False, "reserve_access_authorized": False}))
            report = collector.collect(root)
            text = json.dumps(report, sort_keys=True)
            self.assertEqual(report["status"], "OBSERVATION_INVENTORY_ONLY_NOT_ADMISSION")
            self.assertEqual(report["decision"], "PENDING_REVIEW_ALL_ADMISSION_GATES_UNCHANGED")
            self.assertFalse(report["requirements_snapshot"]["modified"])
            self.assertFalse(report["cloud_or_vm_action"])
            self.assertNotIn("PASS", text)
            self.assertTrue(all(row["state"] == "PENDING_NOT_PRESENT"
                                for row in report["evidence_groups"].values()))


if __name__ == "__main__":
    unittest.main()
