from __future__ import annotations

import gzip
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import export_bundle as bundle  # noqa: E402


ROOT = HERE.parents[2]


def _load_json(path: Path) -> dict:
    return json.loads(path.read_text())


class HistoricalExportTests(unittest.TestCase):
    def test_actual_index_audit_count_semantics_are_not_conflated(self):
        index = _load_json(ROOT / "evidence/historical/v2/index.json")
        audit = _load_json(ROOT / bundle.AUDIT_PATH)
        definitions = bundle.payload_definitions(index, audit)
        self.assertEqual(definitions["successful_observations"]["discovery_confirmation_readiness"], 3874)
        self.assertEqual(definitions["nonempty_operator_metric_payloads"]["total"], 3834)
        self.assertEqual(definitions["successful_observations_without_operator_metrics"],
                         {"readiness": 40, "calibration": 240})

    def test_count_contract_rejects_relabeling_3874_as_full_payloads(self):
        index = _load_json(ROOT / "evidence/historical/v2/index.json")
        audit = _load_json(ROOT / bundle.AUDIT_PATH)
        audit["successful_operator_payloads"]["full_detail_payloads_in_discovery_confirmation"] = 3874
        with self.assertRaisesRegex(bundle.ExportError, "AUDIT_FULL_DETAIL_COUNT_MISMATCH"):
            bundle.payload_definitions(index, audit)

    def test_streamed_gzip_verifier_checks_bytes_hash_and_jsonl_rows(self):
        payload = b'{"row":1}\n{"row":2}\n'
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "metrics.jsonl.gz"
            with gzip.open(path, "wb") as stream:
                stream.write(payload)
            bundle.EXPECTED["plain_metrics_rows"] = 2
            try:
                receipt = bundle.verify_gzip_payload(path, len(payload), hashlib.sha256(payload).hexdigest())
                self.assertEqual(receipt["decoded_rows"], 2)
                self.assertTrue(receipt["full_stream_verified"])
                with self.assertRaisesRegex(bundle.ExportError, "METRICS_DECODED_IDENTITY_MISMATCH"):
                    bundle.verify_gzip_payload(path, len(payload) + 1, hashlib.sha256(payload).hexdigest())
            finally:
                bundle.EXPECTED["plain_metrics_rows"] = 1251536

    def test_symlink_source_refuses_before_export(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            outside = root.parent / (root.name + "-outside")
            outside.write_text("protected")
            try:
                (root / "linked.jsonl").symlink_to(outside)
                with self.assertRaisesRegex(bundle.ExportError, "SYMLINK_PATH"):
                    bundle._safe_path(root, "linked.jsonl")
            finally:
                outside.unlink(missing_ok=True)

    def test_hardlink_export_preserves_source_inode_and_bytes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "source.jsonl"
            source.write_bytes(b"immutable\n")
            size, sha = bundle._sha256(source)
            row = {"source_path": "source.jsonl", "export_path": "export/data.jsonl",
                   "bytes": size, "sha256": sha, "method": "HARDLINK"}
            bundle._materialize_member(root, row)
            target = root / row["export_path"]
            self.assertEqual(source.stat().st_ino, target.stat().st_ino)
            self.assertEqual(source.read_bytes(), target.read_bytes())

    def test_started_receipt_is_written_before_first_bundle_member(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "source.txt"
            source.write_bytes(b"source\n")
            size, sha = bundle._sha256(source)
            relative = {
                "OUTPUT_DIR": "evidence/historical-import/v2",
                "STARTED_PATH": "evidence/historical-import/EXPORT-STARTED.json",
                "MANIFEST_PATH": "evidence/historical-import/EXPORT-MANIFEST.json",
                "COPIED_SOURCE_INDEX_PATH": "evidence/historical-import/v2/source-index.json",
                "EXPORT_INDEX_PATH": "evidence/historical-import/v2/export-index.json",
            }
            plan = {
                "source_root": root,
                "manifest": {"source_index_ref": {"path": "source-index.json", "bytes": 1, "sha256": "a" * 64}},
                "members": [{"source_path": "source.txt", "export_path": relative["OUTPUT_DIR"] + "/linked.txt",
                             "bytes": size, "sha256": sha, "method": "HARDLINK"}],
                "source_index_raw": b"{}\n",
                "export_index": {"schema": "test-export-index"},
            }
            original_member = bundle._materialize_member
            observed = []

            def observe_member(work_root, row):
                self.assertTrue((work_root / relative["STARTED_PATH"]).is_file())
                observed.append("started-before-member")
                return original_member(work_root, row)

            with (mock.patch.object(bundle, "create_plan", return_value=plan),
                  mock.patch.object(bundle, "verify_root_review", return_value={"path": "test-review"}),
                  mock.patch.object(bundle, "_materialize_member", side_effect=observe_member),
                  mock.patch.multiple(bundle, **relative)):
                result = bundle.materialize(root)
            self.assertEqual(observed, ["started-before-member"])
            self.assertEqual(result["status"], "EXPORTED_EXACT_CONTENTS_GZIP_ENCODED")
            self.assertTrue((root / relative["MANIFEST_PATH"]).is_file())

    def test_real_preflight_finds_exact_gzip_locator_without_writing(self):
        result = bundle.create_plan(ROOT)
        metrics = result["export_index"]["operator_metrics"]
        self.assertEqual(metrics["stored_sha256"], bundle.EXPECTED["sidecar_sha256"])
        self.assertEqual(metrics["decoded_sha256"], bundle.EXPECTED["plain_metrics_sha256"])
        self.assertEqual(metrics["decoded_rows"], bundle.EXPECTED["plain_metrics_rows"])
        self.assertFalse((ROOT / bundle.STARTED_PATH).exists())
        self.assertFalse((ROOT / bundle.OUTPUT_DIR).exists())
        self.assertFalse((ROOT / bundle.MANIFEST_PATH).exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
