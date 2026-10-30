import unittest
import json
import tempfile
from pathlib import Path
from unittest.mock import patch

from extract_descriptors import (build_catalog_from_bytes, describe_cell,
                                 graph_descriptors, parse_precision,
                                 load_pinned_input, resolve_pinned_input,
                                 write_fresh_output)


class PrecisionTests(unittest.TestCase):
    def test_exact_zero_is_available_and_zero(self):
        self.assertEqual(parse_precision("Exact(0)"),
                         {"value": 0, "status": "EXACT", "raw": "Exact(0)"})

    def test_inexact_integer_is_retained_with_status(self):
        self.assertEqual(parse_precision("Inexact(42)"),
                         {"value": 42, "status": "INEXACT", "raw": "Inexact(42)"})

    def test_absent_is_not_numeric_zero(self):
        result = parse_precision("Absent")
        self.assertIsNone(result["value"])
        self.assertEqual(result["status"], "ABSENT")

    def test_malformed_unknown_and_negative_are_unsupported(self):
        for raw in ("Exact(-1)", "Inexact(1.0)", "Unknown(3)", "Exact(01)", None):
            with self.subTest(raw=raw):
                result = parse_precision(raw)
                self.assertIsNone(result["value"])
                self.assertEqual(result["status"], "UNSUPPORTED")


class GraphTests(unittest.TestCase):
    def test_shared_node_counts_and_depth(self):
        nodes = [
            {"node_id": 0, "parent_ids": []},
            {"node_id": 1, "parent_ids": [0]},
            {"node_id": 2, "parent_ids": [0]},
            {"node_id": 3, "parent_ids": [1, 2]},
        ]
        result = graph_descriptors(nodes)
        self.assertEqual(result[0], {"child_count": 2, "parent_count": 0, "depth": 0})
        self.assertEqual(result[3], {"child_count": 0, "parent_count": 2, "depth": 2})

    def test_cycle_rejected(self):
        with self.assertRaisesRegex(ValueError, "NODE_GRAPH_CYCLE"):
            graph_descriptors([{"node_id": 0, "parent_ids": [1]},
                               {"node_id": 1, "parent_ids": [0]}])

    def test_unknown_edge_and_duplicate_id_rejected(self):
        with self.assertRaisesRegex(ValueError, "NODE_PARENT_REFERENCE_UNKNOWN"):
            graph_descriptors([{"node_id": 1, "parent_ids": [2]}])
        with self.assertRaisesRegex(ValueError, "NODE_ID_INVALID_OR_DUPLICATE"):
            graph_descriptors([{"node_id": 1, "parent_ids": []},
                               {"node_id": 1, "parent_ids": []}])


class ComparisonTests(unittest.TestCase):
    def test_numeric_static_estimate_mismatch_is_explicit(self):
        cell = {"identities": {"sql": "a"}, "nodes": [{
            "node_id": 0, "parent_ids": [], "name": "DemoExec", "family": "demo",
            "partition_count": 1,
            "estimates": {"num_rows": "Inexact(10)", "total_byte_size": "Absent"},
            "static_features": {"estimated_rows": 11, "estimated_bytes": None,
                                  "partition_count": 1},
            "static_feature_availability": "WORKER_PRECOLLECTION",
        }]}
        row = describe_cell("c", cell, "fixture/catalog.json")["nodes"][0]
        self.assertEqual(row["numeric_comparison"]["estimated_rows"], "MISMATCH")
        self.assertEqual(row["numeric_comparison"]["estimated_bytes"], "NOT_COMPARABLE")
        self.assertEqual(row["precision"]["estimated_bytes"]["status"], "ABSENT")

    def test_static_partition_count_must_match(self):
        cell = {"identities": {}, "nodes": [{
            "node_id": 0, "parent_ids": [], "name": "DemoExec", "family": "demo",
            "partition_count": 2,
            "estimates": {"num_rows": "Absent", "total_byte_size": "Absent"},
            "static_features": {"estimated_rows": None, "estimated_bytes": None,
                                  "partition_count": 1},
        }]}
        with self.assertRaisesRegex(ValueError, "STATIC_PARTITION_COUNT_MISMATCH"):
            describe_cell("c", cell, "fixture/catalog.json")

    def test_names_and_family_must_be_nonempty(self):
        cell = {"identities": {}, "nodes": [{
            "node_id": 0, "parent_ids": [], "name": " ", "family": "demo",
            "partition_count": 1,
            "estimates": {"num_rows": "Absent", "total_byte_size": "Absent"},
            "static_features": {"partition_count": 1},
        }]}
        with self.assertRaisesRegex(ValueError, "NODE_NAME_MISSING"):
            describe_cell("c", cell, "fixture/catalog.json")


class CliBoundaryTests(unittest.TestCase):
    def test_wrong_input_path_rejected_before_read(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "config").mkdir()
            allowed = root / "config/preinvoke-catalog.json"
            allowed.write_text("must not be read by resolver")
            other = root / "other.json"
            other.write_text("do not read")
            with patch.object(Path, "read_bytes", side_effect=AssertionError("read occurred")):
                with self.assertRaisesRegex(ValueError, "INPUT_PATH_NOT_PINNED"):
                    load_pinned_input(other, repo_root=root)

    def test_protected_path_alias_rejected_before_read(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "config").mkdir()
            protected = root / "reserve-catalog.json"
            protected.write_text("synthetic protected-path trap")
            alias = root / "catalog-alias.json"
            alias.symlink_to(protected)
            with patch.object(Path, "read_bytes", side_effect=AssertionError("read occurred")):
                with self.assertRaisesRegex(ValueError, "PROTECTED_INPUT_TARGET_REJECTED"):
                    load_pinned_input(alias, repo_root=root)

    def test_fresh_output_is_created_and_overwrite_refused(self):
        with tempfile.TemporaryDirectory() as temp:
            package = Path(temp)
            output = write_fresh_output("catalog.json", b"first", package_dir=package)
            self.assertEqual(output.read_bytes(), b"first")
            with self.assertRaisesRegex(ValueError, "OUTPUT_ALREADY_EXISTS"):
                write_fresh_output("catalog.json", b"replacement", package_dir=package)
            self.assertEqual(output.read_bytes(), b"first")

    def test_output_symlink_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            package = Path(temp)
            target = package / "target.json"
            target.write_text("keep")
            link = package / "link.json"
            link.symlink_to(target)
            with self.assertRaisesRegex(ValueError, "OUTPUT_ALREADY_EXISTS"):
                write_fresh_output("link.json", b"no", package_dir=package)

    def test_forest_is_explicitly_unsupported(self):
        with self.assertRaisesRegex(ValueError, "NODE_GRAPH_FOREST_UNSUPPORTED"):
            graph_descriptors([{"node_id": 0, "parent_ids": []},
                               {"node_id": 1, "parent_ids": []}])

    def test_catalog_provenance_uses_supplied_source_path(self):
        source = {"canonicalization_version": "fixture-v1", "cells": {
            "cell-fixture": {"identities": {"sql": "sha"}, "nodes": [{
                "node_id": 0, "parent_ids": [], "name": "FixtureExec",
                "family": "fixture", "partition_count": 1,
                "estimates": {"num_rows": "Exact(0)", "total_byte_size": "Absent"},
                "static_features": {"estimated_rows": 0, "estimated_bytes": None,
                                      "partition_count": 1},
                "static_feature_availability": "FIXTURE",
            }]}}
        }
        raw = json.dumps(source).encode()
        catalog = build_catalog_from_bytes(raw, source_path="fixture/catalog.json")
        self.assertEqual(catalog["source"]["path"], "fixture/catalog.json")
        self.assertEqual(catalog["cells"][0]["nodes"][0]["provenance"]["source"],
                         "fixture/catalog.json")


if __name__ == "__main__": unittest.main()
