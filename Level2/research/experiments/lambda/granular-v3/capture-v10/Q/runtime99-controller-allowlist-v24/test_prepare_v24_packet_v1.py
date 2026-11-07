"""Local guard tests for the inert V24 Q-only packet helper.

These tests never issue a post-freeze packet, install selectors, or call the
strict transition gate's verify() entrypoint.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
ISSUER_PATH = HERE / "prepare_v24_packet_v1.py"
SPEC = importlib.util.spec_from_file_location("v24_packet_issuer_guard_tests", ISSUER_PATH)
issuer = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(issuer)


def find_cap_root(start: Path) -> Path:
    for candidate in (start.resolve(), *start.resolve().parents):
        if (candidate / "config/campaign.json").is_file() and (candidate / "python/controller.py").is_file():
            return candidate
    raise AssertionError("CAP_ROOT_NOT_FOUND")


class V24PacketGuardTests(unittest.TestCase):
    def test_missing_postfreeze_manifest_refuses_without_any_output(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            ref = {"path":issuer.INPUT_REL,"bytes":0,"sha256":hashlib.sha256(b"").hexdigest()}
            with self.assertRaisesRegex(issuer.PacketError, "POSTFREEZE_INPUT_MANIFEST_UNAVAILABLE"):
                issuer.prepare(root, ref)
            for rel in (issuer.BUILD_CANDIDATE_REL,
                        issuer.QDIR + "/source-transition-candidate-v2-proposed.json",
                        issuer.STRICT_RESULT_REL):
                self.assertFalse((root / rel).exists())

    def test_build_rekey_changes_only_the_three_authorized_fields(self):
        cap = find_cap_root(HERE)
        native_path = cap / issuer.BUILD_PARENT_REL
        native = json.loads(native_path.read_bytes())
        successor = "a" * 64
        authority = "b" * 64
        actual = issuer.exact_native_rekey(native, successor, authority)
        expected = dict(native)
        expected["source_freeze_sha256"] = successor
        expected["previous_build_manifest_sha256"] = issuer.PARENT["build_manifest_sha256"]
        expected["controller_transition"] = {
            "authority_sha256": authority,
            "parent_build_sha256": issuer.PARENT["build_manifest_sha256"],
        }
        self.assertEqual(actual, expected)
        changed = {key for key in set(native) | set(actual) if native.get(key) != actual.get(key)}
        self.assertEqual(changed, {"source_freeze_sha256", "previous_build_manifest_sha256", "controller_transition"})
        with self.assertRaisesRegex(issuer.PacketError, "SUCCESSOR_FREEZE_SHA_SCHEMA"):
            issuer.exact_native_rekey(native, "not-a-sha", authority)

    def test_installed_selector_must_match_the_proposed_candidate_bytes(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            installed = root / issuer.CANDIDATE_REL
            proposed = root / (issuer.QDIR + "/source-transition-candidate-v2-proposed.json")
            installed.parent.mkdir(parents=True)
            proposed.parent.mkdir(parents=True)
            installed.write_bytes(b'{"candidate":"installed"}\n')
            proposed.write_bytes(b'{"candidate":"proposed"}\n')
            with self.assertRaisesRegex(issuer.PacketError, "INSTALLED_CANDIDATE_DIFFERS_FROM_PROPOSAL"):
                issuer.verify_candidate_selector(root)
            proposed.write_bytes(installed.read_bytes())
            self.assertEqual(issuer.verify_candidate_selector(root), installed.read_bytes())

    def test_only_the_normalized_gate_authority_literal_is_ignored(self):
        cap = find_cap_root(HERE)
        sys.path.insert(0, str(cap / "python"))
        try:
            gate_path = cap / issuer.STAGED_GATE_REL
            gate, raw = issuer.load_source_module(cap, issuer.STAGED_GATE_REL, "v24_test_actual_staged_gate")
            expected = gate.normalized_runtime99_gate_sha256(raw)
            issuer.verify_gate_authority(gate, raw, expected)
            altered = raw.replace(b"RUNTIME99_CONTROLLER_PATCH_PATHS", b"RUNTIME99_CONTROLLER_PATCH_PATHX", 1)
            self.assertNotEqual(altered, raw)
            with self.assertRaisesRegex(issuer.PacketError, "INSTALLED_GATE_AUTHORITY_DRIFT"):
                issuer.verify_gate_authority(gate, altered, expected)
        finally:
            sys.path.remove(str(cap / "python"))


if __name__ == "__main__":
    unittest.main()
