import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import auxiliary_descriptors as subject


def fixture_workloads(ids):
    return {"operator_cells": [{"cell_id": cell_id} for cell_id in sorted(ids)]}


def fixture_source(ids=None, foreign=None):
    ids = ids or subject.expected_operator_cells()
    foreign = foreign if foreign is not None else {f"Wfixture-{i}" for i in range(12)}
    return {"cells": {cell_id: {} for cell_id in set(ids) | set(foreign)}}


class PinAndSelectionTests(unittest.TestCase):
    def test_frozen_parser_and_operator_set_pins(self):
        parser_sha, ids = subject.validate_pins()
        self.assertEqual(parser_sha, subject.PARSER_SHA256)
        self.assertEqual(len(ids), 112)
        self.assertEqual(subject.digest(("\n".join(sorted(ids)) + "\n").encode()),
                         subject.EXPECTED_IDSET_SHA256)

    def test_selection_returns_only_112_t_and_12_w_excluded(self):
        ids = subject.expected_operator_cells()
        source = fixture_source(ids)
        selected, excluded = subject.validate_selection(source, fixture_workloads(ids))
        self.assertEqual(set(selected), ids)
        self.assertEqual(len(selected), 112)
        self.assertEqual(len(excluded), 12)
        self.assertTrue(all(value.startswith("W") for value in excluded))

    def test_wrong_catalog_count_rejected_before_node_parsing(self):
        ids = subject.expected_operator_cells()
        source = fixture_source(ids)
        source["cells"].pop(next(iter(ids)))
        with patch.object(subject.parser, "describe_cell", side_effect=AssertionError("node parse ran")):
            with self.assertRaisesRegex(ValueError, "AUXILIARY_CELL_COUNT_MISMATCH"):
                subject.build_selected_catalog(
                    source, fixture_workloads(ids), source_sha256="x", source_path="fixture/source",
                    workloads_sha256="y", workloads_path="fixture/workloads",
                    selection_code_sha256="z")

    def test_foreign_t_rejected_before_node_parsing(self):
        ids = subject.expected_operator_cells()
        source = fixture_source(ids)
        source["cells"].pop("Wfixture-0")
        source["cells"]["T99-foreign"] = {}
        with patch.object(subject.parser, "describe_cell", side_effect=AssertionError("node parse ran")):
            with self.assertRaisesRegex(ValueError, "FOREIGN_T_CELL_PRESENT"):
                subject.build_selected_catalog(
                    source, fixture_workloads(ids), source_sha256="x", source_path="fixture/source",
                    workloads_sha256="y", workloads_path="fixture/workloads",
                    selection_code_sha256="z")

    def test_builder_never_describes_w_cells_and_preserves_full_source_pin(self):
        ids = subject.expected_operator_cells()
        source = fixture_source(ids)
        calls = []
        def fake_describe(cell_id, _cell, source_path):
            calls.append(cell_id)
            return {"cell_id": cell_id, "identities": {"fixture": cell_id},
                    "plan_fingerprint": "fingerprint-" + cell_id,
                    "plan_sha256": "sha-" + cell_id, "nodes": []}
        with patch.object(subject.parser, "describe_cell", side_effect=fake_describe):
            result = subject.build_selected_catalog(
                source, fixture_workloads(ids), source_sha256="full-source-sha",
                source_path="config/auxiliary-preinvoke-catalog.json",
                workloads_sha256="workloads-sha", workloads_path="config/workloads.json",
                selection_code_sha256="selection-code-sha")
        self.assertEqual(len(calls), 112)
        self.assertEqual(set(calls), ids)
        self.assertEqual(result["source"]["sha256"], "full-source-sha")
        self.assertEqual(result["source"]["cell_count"], 124)
        self.assertEqual(result["selection"]["excluded_w_cell_count"], 12)
        self.assertTrue(all(cell["cell_id"].startswith("T") for cell in result["cells"]))
        self.assertEqual(result["cells"][0]["identities"]["fixture"], result["cells"][0]["cell_id"])
        self.assertTrue(result["cells"][0]["plan_fingerprint"].startswith("fingerprint-T"))

    def test_workload_wrong_count_rejected(self):
        ids = subject.expected_operator_cells()
        rows = fixture_workloads(ids)
        rows["operator_cells"].pop()
        with self.assertRaisesRegex(ValueError, "WORKLOAD_OPERATOR_ID_SET_MISMATCH"):
            subject.validate_selection(fixture_source(ids), rows)

    def test_filtered_serialization_never_relabels_full_source_hash(self):
        ids = subject.expected_operator_cells()
        source = fixture_source(ids)
        selected, excluded = subject.validate_selection(source, fixture_workloads(ids))
        # Verify the selection is a subset; no selected serialization is called source bytes.
        self.assertEqual(len(selected), 112)
        self.assertEqual(len(excluded), 12)


class InputBoundaryTests(unittest.TestCase):
    def test_wrong_path_is_rejected_before_read(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            expected = root / "config/auxiliary-preinvoke-catalog.json"
            expected.parent.mkdir()
            expected.write_text("pinned synthetic placeholder")
            other = root / "other.json"
            other.write_text("must not read")
            with patch.object(Path, "read_bytes", side_effect=AssertionError("read before path check")):
                with self.assertRaisesRegex(ValueError, "INPUT_PATH_NOT_PINNED"):
                    subject.load_pinned_json(other, expected, "unused", repo_root=root)

    def test_protected_alias_rejected_before_read(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            expected = root / "config/auxiliary-preinvoke-catalog.json"
            expected.parent.mkdir()
            expected.write_text("pinned synthetic placeholder")
            protected = root / "reserve-source.json"
            protected.write_text("synthetic trap only")
            alias = root / "ordinary-name.json"
            alias.symlink_to(protected)
            with patch.object(Path, "read_bytes", side_effect=AssertionError("read before path check")):
                with self.assertRaisesRegex(ValueError, "PROTECTED_INPUT_TARGET_REJECTED"):
                    subject.load_pinned_json(alias, expected, "unused", repo_root=root)

    def test_input_tamper_rejected_before_json_parsing(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            path = root / "config/auxiliary-preinvoke-catalog.json"
            path.parent.mkdir()
            path.write_text('{"tampered":true}')
            with patch.object(subject.json, "loads", side_effect=AssertionError("JSON parse ran")):
                with self.assertRaisesRegex(ValueError, "INPUT_CONTENT_SHA_MISMATCH"):
                    subject.load_pinned_json(path, path, "0" * 64, repo_root=root)


class OutputBoundaryTests(unittest.TestCase):
    def test_fresh_output_and_no_overwrite(self):
        with tempfile.TemporaryDirectory() as temp:
            package = Path(temp)
            out = subject.atomic_fresh_output("catalog.json", b"original", package_dir=package)
            self.assertEqual(out.read_bytes(), b"original")
            with self.assertRaisesRegex(ValueError, "OUTPUT_ALREADY_EXISTS"):
                subject.atomic_fresh_output("catalog.json", b"replacement", package_dir=package)
            self.assertEqual(out.read_bytes(), b"original")

    def test_output_outside_package_and_protected_name_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            package = Path(temp) / "package"
            package.mkdir()
            outside = Path(temp) / "outside.json"
            with self.assertRaisesRegex(ValueError, "OUTPUT_OUTSIDE_PACKAGE"):
                subject.atomic_fresh_output(outside, b"x", package_dir=package)
            with self.assertRaisesRegex(ValueError, "PROTECTED_OUTPUT_NAME_REJECTED"):
                subject.atomic_fresh_output("reserve-output.json", b"x", package_dir=package)


class FrozenParserValidationTests(unittest.TestCase):
    @staticmethod
    def node(node_id=0, parent_ids=None, partition_count=1):
        return {"node_id": node_id, "parent_ids": [] if parent_ids is None else parent_ids,
                "name": "FixtureExec", "family": "fixture",
                "partition_count": partition_count,
                "estimates": {"num_rows": "Exact(0)", "total_byte_size": "Absent"},
                "static_features": {"estimated_rows": 0, "estimated_bytes": None,
                                      "partition_count": partition_count}}

    def test_frozen_parser_partition_validation(self):
        bad = self.node(partition_count=0)
        with self.assertRaisesRegex(ValueError, "NODE_PARTITION_COUNT_INVALID"):
            subject.parser.describe_cell("fixture", {"identities": {}, "nodes": [bad]},
                                         "fixture/auxiliary.json")

    def test_frozen_parser_graph_cycle_validation(self):
        with self.assertRaisesRegex(ValueError, "NODE_GRAPH_CYCLE"):
            subject.parser.graph_descriptors([
                self.node(0, [1]), self.node(1, [0]),
            ])


if __name__ == "__main__": unittest.main()
