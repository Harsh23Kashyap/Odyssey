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
    parent = {
        **{path: (1, "a" * 64) for path in current_reuse.BASE_SOURCE_ROWS},
        "python/native_test_evidence_reuse.py": (10, "b" * 64),
        "Cargo.toml": (40, "c" * 64),
    }
    extra = {
        "python/current_native_parent_reuse.py": (10, "d" * 64),
        "python/native_test_evidence_reuse.py": (20, "e" * 64),
        "tests/test_current_native_parent_reuse.py": (10, "f" * 64),
    }
    current = dict(parent)
    current.update(current_reuse.BASE_SOURCE_ROWS)
    current.update(extra)
    return _identity(parent), _identity(current), extra


def _draft_dispatcher():
    path = SOURCE_DIR / "native_test_evidence_reuse.py"
    spec = importlib.util.spec_from_file_location("draft_native_test_evidence_reuse", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


class ExactSourceDeltaTests(unittest.TestCase):
    def test_exact_six_repair_and_three_reviewed_integration_rows_pass(self):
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
            data = {
                "python/current_native_parent_reuse.py": b"verifier bytes",
                "tests/test_current_native_parent_reuse.py": b"test bytes",
            }
            rows, pins = {}, {}
            for path, raw in data.items():
                target = root / path
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(raw)
                pins[path] = (len(raw), hashlib.sha256(raw).hexdigest())
                rows[path] = pins[path]
            measured = current_reuse._audit_added_source_bytes(root, rows, set(), pins)
            self.assertEqual(len(measured), 2)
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
