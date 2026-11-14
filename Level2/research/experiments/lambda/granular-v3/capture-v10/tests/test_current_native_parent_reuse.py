"""Focused tests for native parent-test reuse and exact case dispatch."""
from __future__ import annotations

import importlib.util
import hashlib
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

DRAFT_DIR = Path(__file__).resolve().parent
SOURCE_DIR = (DRAFT_DIR if DRAFT_DIR.name == "integration-drafts"
              else DRAFT_DIR.parent / "python")
if str(SOURCE_DIR) not in sys.path:
    sys.path.insert(0, str(SOURCE_DIR))

import current_native_parent_reuse as current_reuse


def _identity(rows):
    return {"schema_version": 3, "artifacts": [
        {"path": path, "bytes": size, "sha256": digest}
        for path, (size, digest) in sorted(rows.items())
    ]}


def _valid_pair():
    parent = {**{path: (1, "a" * 64) for path in current_reuse.BASE_SOURCE_ROWS},
              "python/native_test_evidence_reuse.py": (10, "b" * 64),
              "Cargo.toml": (40, "c" * 64)}
    for path in current_reuse.EXTENSION_PATHS:
        if path.startswith("python/"):
            parent[path] = (1, "a" * 64)
    extra = {path: (20 + index, format(17 + index, "064x"))
             for index, path in enumerate(sorted(current_reuse.ADDITIONAL_SOURCE_PATHS))}
    current = dict(parent)
    current.update(current_reuse.BASE_SOURCE_ROWS)
    current.update(extra)
    return _identity(parent), _identity(current), extra


def _extension_fixture(parent, current):
    old = {r["path"]: (r["bytes"], r["sha256"]) for r in parent["artifacts"]}
    new = {r["path"]: (r["bytes"], r["sha256"]) for r in current["artifacts"]}
    return {"schema_version": 1, "status": "ROOT_REVIEWED_OBJECT_READ_SOURCE_EXTENSION",
            "reviewed_by": "synthetic-test", "reviewed_utc": "2026-11-14T00:00:00+00:00",
            "parent_identity_sha256": current_reuse.PARENT_IDENTITY_SHA256,
            "base_proof_manifest_sha256": current_reuse.PROOF_MANIFEST_SHA256,
            "source_rows": [{"path": path,
                "parent_bytes": old[path][0] if path in old else None,
                "parent_sha256": old[path][1] if path in old else None,
                "current_bytes": new[path][0], "current_sha256": new[path][1]}
                for path in sorted(current_reuse.EXTENSION_PATHS)]}



def _draft_dispatcher():
    path = SOURCE_DIR / "native_test_evidence_reuse.py"
    spec = importlib.util.spec_from_file_location("draft_native_test_evidence_reuse", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


class ExactSourceDeltaTests(unittest.TestCase):
    def test_exact_thirteen_reviewed_source_changes_pass(self):
        parent, current, extra = _valid_pair()
        result = current_reuse.validate_source_delta(parent, current, extra)
        self.assertEqual(set(result["changed_paths"]),
                         set(current_reuse.BASE_SOURCE_ROWS) | current_reuse.ADDITIONAL_SOURCE_PATHS)
        self.assertTrue(result["native_and_cargo_sources_unchanged"])

    def test_unexpected_cargo_change_is_rejected(self):
        parent, current, extra = _valid_pair()
        current["artifacts"] = [dict(row) for row in current["artifacts"]]
        for row in current["artifacts"]:
            if row["path"] == "Cargo.toml":
                row["sha256"] = "9" * 64
        with self.assertRaisesRegex(current_reuse.ReuseEvidenceError, "SOURCE_DELTA_SET"):
            current_reuse.validate_source_delta(parent, current, extra)

    def test_incorrect_repair_pin_is_rejected(self):
        parent, current, extra = _valid_pair()
        current["artifacts"] = [dict(row) for row in current["artifacts"]]
        for row in current["artifacts"]:
            if row["path"] == "python/archive_auditor_session.py":
                row["sha256"] = "9" * 64
        with self.assertRaisesRegex(current_reuse.ReuseEvidenceError, "SOURCE_DELTA_SET|BASE_REPAIR_SOURCE_PIN"):
            current_reuse.validate_source_delta(parent, current, extra)

    def test_missing_additional_pin_is_rejected(self):
        parent, current, extra = _valid_pair()
        extra.pop("python/current_native_parent_reuse.py")
        with self.assertRaisesRegex(current_reuse.ReuseEvidenceError, "ADDITIONAL_PIN_SET"):
            current_reuse.validate_source_delta(parent, current, extra)

    def test_duplicate_identity_path_is_rejected(self):
        parent, current, extra = _valid_pair()
        current["artifacts"].append(dict(current["artifacts"][0]))
        with self.assertRaisesRegex(current_reuse.ReuseEvidenceError, "IDENTITY_ROW_SHAPE|IDENTITY_ROW_VALUE"):
            current_reuse.validate_source_delta(parent, current, extra)


class ExactExtensionTests(unittest.TestCase):
    def test_four_exact_extension_rows_match_both_identities(self):
        parent, current, _ = _valid_pair()
        current_reuse.validate_source_extension(_extension_fixture(parent, current), parent, current)

    def test_unrelated_extension_path_is_rejected(self):
        parent, current, _ = _valid_pair(); data = _extension_fixture(parent, current)
        data["source_rows"][0]["path"] = "Cargo.toml"
        with self.assertRaisesRegex(current_reuse.ReuseEvidenceError, "EXTENSION_PATH"):
            current_reuse.validate_source_extension(data, parent, current)

    def test_wrong_parent_source_binding_is_rejected(self):
        parent, current, _ = _valid_pair(); data = _extension_fixture(parent, current)
        row = next(r for r in data["source_rows"] if r["path"] == "python/remote_archive.py")
        row["parent_sha256"] = "9" * 64
        with self.assertRaisesRegex(current_reuse.ReuseEvidenceError, "EXTENSION_OLD_PIN"):
            current_reuse.validate_source_extension(data, parent, current)

    def test_wrong_candidate_binding_is_rejected(self):
        parent, current, _ = _valid_pair(); data = _extension_fixture(parent, current)
        data["source_rows"][0]["current_sha256"] = "9" * 64
        with self.assertRaisesRegex(current_reuse.ReuseEvidenceError, "EXTENSION_NEW_PIN"):
            current_reuse.validate_source_extension(data, parent, current)


    def test_boolean_float_or_string_schema_is_rejected(self):
        parent, current, _ = _valid_pair()
        for value in (True, 1.0, "1"):
            with self.subTest(value=value):
                data = _extension_fixture(parent, current); data["schema_version"] = value
                with self.assertRaisesRegex(current_reuse.ReuseEvidenceError, "EXTENSION_PARENT_BINDING"):
                    current_reuse.validate_source_extension(data, parent, current)

    def test_review_timestamp_must_be_valid_timezone_aware_utc(self):
        parent, current, _ = _valid_pair()
        for value in (None, 42, "not-a-date", "2026-11-14T12:00:00", "2026-11-14T12:00:00+05:30"):
            with self.subTest(value=value):
                data = _extension_fixture(parent, current); data["reviewed_utc"] = value
                with self.assertRaisesRegex(current_reuse.ReuseEvidenceError, "EXTENSION_REVIEW"):
                    current_reuse.validate_source_extension(data, parent, current)


class BoundedFilesystemEvidenceTests(unittest.TestCase):
    def test_parent_directory_symlink_is_rejected(self):
        with tempfile.TemporaryDirectory(prefix="parent-link-", dir=DRAFT_DIR) as tmp:
            root = Path(tmp)
            (root / "actual").mkdir()
            (root / "actual" / "payload").write_bytes(b"safe")
            (root / "alias").symlink_to(root / "actual", target_is_directory=True)
            with self.assertRaises(OSError):
                current_reuse._read(root, "alias/payload")

    def test_exact_bundle_tree_rejects_extra_member(self):
        with tempfile.TemporaryDirectory(prefix="member-set-", dir=DRAFT_DIR) as tmp:
            root = Path(tmp)
            (root / "proof/bundle/parent-action").mkdir(parents=True)
            (root / "proof/bundle/reference-snapshots").mkdir()
            (root / "proof/bundle/parent-action/receipt").write_bytes(b"x")
            members = {"parent-action/receipt": (1, hashlib.sha256(b"x").hexdigest())}
            with patch.object(current_reuse, "PROOF_RELATIVE", "proof"):
                current_reuse._audit_tree(root, members)
                (root / "proof/bundle/parent-action/unexpected").write_bytes(b"y")
                with self.assertRaisesRegex(current_reuse.ReuseEvidenceError, "BUNDLE_TREE_MISMATCH"):
                    current_reuse._audit_tree(root, members)

    def test_native_artifact_digest_mismatch_is_rejected(self):
        with tempfile.TemporaryDirectory(prefix="native-hash-", dir=DRAFT_DIR) as tmp:
            root = Path(tmp)
            raw = b"parent native artifact"
            (root / "artifact.bin").write_bytes(raw)
            with self.assertRaisesRegex(current_reuse.ReuseEvidenceError, "FILE_HASH"):
                current_reuse._hash_file(root, "artifact.bin", len(raw), "0" * 64, cap=1024)

    def test_new_source_files_are_byte_hashed_after_identity_rows(self):
        with tempfile.TemporaryDirectory(prefix="added-source-", dir=DRAFT_DIR) as tmp:
            root = Path(tmp)
            data = {path: path.encode() for path in current_reuse.EXPECTED_ADDED_PATHS}
            rows, pins = {}, {}
            for path, raw in data.items():
                target = root / path
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(raw)
                pins[path] = (len(raw), hashlib.sha256(raw).hexdigest())
                rows[path] = pins[path]
            measured = current_reuse._audit_added_source_bytes(root, rows, set(), pins)
            self.assertEqual(len(measured), 4)
            self.assertEqual(sum(row["bytes"] for row in measured), sum(len(b) for b in data.values()))
            (root / "python/current_native_parent_reuse.py").write_bytes(b"tampered verifier")
            with self.assertRaisesRegex(current_reuse.ReuseEvidenceError, "FILE_TYPE_OR_SIZE|FILE_HASH"):
                current_reuse._audit_added_source_bytes(root, rows, set(), pins)


class DispatchTests(unittest.TestCase):
    def test_exact_poll_marker_dispatches_to_new_verifier(self):
        dispatcher = _draft_dispatcher()
        root = Path("/tmp/capture-root")
        identity = {"schema_version": 3, "artifacts": [
            {"path": "python/archive_auditor_session.py", "bytes": 95029,
             "sha256": dispatcher._CURRENT_PARENT_POLL_SOURCE_SHA256}
        ]}
        implementation = types.ModuleType("current_native_parent_reuse")
        implementation.verify = Mock(return_value={"status": "REUSED"})
        with patch.dict(sys.modules, {"current_native_parent_reuse": implementation}):
            result = dispatcher.verify(root, identity, Path("out.json"))
        implementation.verify.assert_called_once_with(root, identity, Path("out.json"))
        self.assertEqual(result["status"], "REUSED")

    def test_nonmatching_marker_preserves_legacy_path(self):
        dispatcher = _draft_dispatcher()
        root, identity, output = Path("/tmp/capture-root"), {"artifacts": []}, None
        expected = {"status": "LEGACY"}
        with patch.object(dispatcher, "_verify_legacy", return_value=expected) as legacy:
            self.assertIs(dispatcher.verify(root, identity, output), expected)
        legacy.assert_called_once_with(root, identity, output)

    def test_target_marker_failure_is_not_caught_or_fallen_back(self):
        dispatcher = _draft_dispatcher()
        root = Path("/tmp/capture-root")
        identity = {"schema_version": 3, "artifacts": [
            {"path": "python/archive_auditor_session.py", "bytes": 95029,
             "sha256": dispatcher._CURRENT_PARENT_POLL_SOURCE_SHA256}
        ]}
        implementation = types.ModuleType("current_native_parent_reuse")
        def fail(*args):
            raise current_reuse.ReuseEvidenceError("EXACT_CASE_REJECTED")
        implementation.verify = fail
        with patch.dict(sys.modules, {"current_native_parent_reuse": implementation}), \
             patch.object(dispatcher, "_verify_legacy") as legacy:
            with self.assertRaisesRegex(current_reuse.ReuseEvidenceError, "EXACT_CASE_REJECTED"):
                dispatcher.verify(root, identity)
        legacy.assert_not_called()


if __name__ == "__main__":
    unittest.main()
