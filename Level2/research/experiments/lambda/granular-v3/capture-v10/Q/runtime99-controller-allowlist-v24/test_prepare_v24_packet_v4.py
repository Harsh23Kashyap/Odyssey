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
ISSUER_PATH = HERE / "prepare_v24_packet_v4.py"
SPEC = importlib.util.spec_from_file_location("v24_packet_issuer_guard_tests_v4", ISSUER_PATH)
issuer = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(issuer)


def find_cap_root(start: Path) -> Path:
    for candidate in (start.resolve(), *start.resolve().parents):
        if (candidate / "config/campaign.json").is_file() and (candidate / "python/controller.py").is_file():
            return candidate
    raise AssertionError("CAP_ROOT_NOT_FOUND")


class V24PacketGuardTests(unittest.TestCase):
    def current_prefreeze_inputs(self):
        cap = find_cap_root(HERE)
        contract_rel = "Q/runtime99-v8-controller-transition-v1/source-contract/source-contract-v1.json"
        staged_rel = issuer.STAGED_MANIFEST_REL
        preflight_rel = issuer.PREFLIGHT_REL
        contract = json.loads((cap / contract_rel).read_bytes())
        staged = json.loads((cap / staged_rel).read_bytes())
        preflight = json.loads((cap / preflight_rel).read_bytes())
        manifest = {
            "source_contract_ref": issuer.ref_for(cap, contract_rel),
            "staged_manifest_ref": issuer.ref_for(cap, staged_rel),
            "preflight_ref": issuer.ref_for(cap, preflight_rel),
            "preflight_derivation_ref": issuer.ref_for(cap, issuer.PREFLIGHT_DERIVATION_REL),
        }
        return cap, manifest, contract, staged, preflight

    def test_missing_postfreeze_manifest_refuses_without_any_output(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            ref = {"path":issuer.INPUT_REL,"bytes":0,"sha256":hashlib.sha256(b"").hexdigest()}
            with self.assertRaisesRegex(issuer.PacketError, "POSTFREEZE_INPUT_MANIFEST_UNAVAILABLE"):
                issuer.prepare(root, ref)
            for rel in (issuer.BUILD_CANDIDATE_REL,
                        issuer.PROPOSED_CANDIDATE_REL,
                        issuer.STRICT_RESULT_REL):
                self.assertFalse((root / rel).exists())

    def test_absent_public_gates_refuse_before_any_packet_outputs(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            with self.assertRaisesRegex(issuer.PacketError, "PUBLIC_GATE_MISSING:verify-local"):
                issuer.require_public_gates(root, {}, {})
            self.assertFalse((root / issuer.BUILD_CANDIDATE_REL).exists())
            self.assertFalse((root / issuer.PROPOSED_CANDIDATE_REL).exists())

    def test_stale_public_gate_receipt_refuses_with_actual_campaign_checker(self):
        cap = find_cap_root(HERE)
        sys.path.insert(0, str(cap / "python"))
        try:
            campaign, _raw = issuer.load_source_module(cap, "python/campaign.py", "v24_test_actual_campaign")
            with tempfile.TemporaryDirectory() as td:
                root = Path(td)
                gate_path = root / "evidence/gates/verify-local.json"
                gate_path.parent.mkdir(parents=True)
                gate_path.write_text('{"stale": true}\n')
                with self.assertRaisesRegex(issuer.PacketError, "PUBLIC_GATE_NOT_CURRENT:verify-local"):
                    issuer.require_current_gate(campaign, root, "verify-local")
                self.assertFalse((root / issuer.BUILD_CANDIDATE_REL).exists())
                self.assertFalse((root / issuer.PROPOSED_CANDIDATE_REL).exists())
        finally:
            sys.path.remove(str(cap / "python"))

    def test_output_paths_match_root_design_and_remain_unissued(self):
        cap = find_cap_root(HERE)
        design = json.loads((cap / "Q/runtime99-v8-controller-transition-v1/root-design-decision-v2.json").read_bytes())
        self.assertEqual(issuer.BUILD_CANDIDATE_REL, design["future_build_candidate_path"])
        self.assertEqual(issuer.STRICT_RESULT_REL, design["future_strict_result_path"])
        publisher_rel = "Q/runtime99-v8-controller-transition-v1/metadata-publisher/prepare_runtime99_build_rekey_v4.py"
        publisher, _raw = issuer.load_source_module(cap, publisher_rel, "v24_test_actual_v4_publisher")
        for name, rel in (
            ("source_freeze", "evidence/source/freeze.json"),
            ("source_contract", issuer.CONTRACT_REL),
            ("source_candidate", issuer.CANDIDATE_REL),
            ("source_review", issuer.REVIEW_REL),
            ("strict_source_result", issuer.STRICT_RESULT_REL),
            ("build_candidate", issuer.BUILD_CANDIDATE_REL),
        ):
            publisher.require_successor_path_allowlist(name, rel)
        for rel in (issuer.BUILD_CANDIDATE_REL, issuer.PROPOSED_CANDIDATE_REL, issuer.STRICT_RESULT_REL):
            self.assertFalse((cap / rel).exists())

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
            proposed = root / issuer.PROPOSED_CANDIDATE_REL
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

    def test_wrapper_receipt_is_not_accepted_as_a_bare_preflight(self):
        cap, manifest, contract, staged, _preflight = self.current_prefreeze_inputs()
        wrapper = json.loads((cap / "Q/runtime99-v8-controller-transition-v1/source-contract/root-actual-preflight-v2.json").read_bytes())
        with self.assertRaisesRegex(issuer.PacketError, "PREFLIGHT_BINDING"):
            issuer.validate_preflight_binding(wrapper, staged, contract, manifest["staged_manifest_ref"])

    def test_stale_v1_top_level_patch_map_is_rejected(self):
        cap, _manifest, contract, _staged, preflight = self.current_prefreeze_inputs()
        v1 = json.loads((cap / "Q/runtime99-v8-controller-transition-v1/source-contract/staged-manifest-v1.json").read_bytes())
        with self.assertRaisesRegex(issuer.PacketError, "STAGED_MANIFEST_CONTRACT_MAP"):
            issuer.validate_staged_map(v1, contract)
        self.assertEqual(preflight["source_patch_map"], contract["source_patch_map"])

    def test_actual_current_25_path_metadata_and_ref_only_derivation_validate(self):
        cap, manifest, contract, _staged, expected_preflight = self.current_prefreeze_inputs()
        preflight, staged = issuer.validate_prefreeze_metadata(cap, manifest, contract)
        self.assertEqual(preflight, expected_preflight)
        self.assertEqual(len(preflight["source_patch_paths"]), 25)
        self.assertEqual(staged["source_patch_map"], contract["source_patch_map"])
        self.assertEqual(manifest["preflight_derivation_ref"]["path"], issuer.PREFLIGHT_DERIVATION_REL)

    def test_changed_preflight_field_is_rejected(self):
        cap, manifest, contract, staged, preflight = self.current_prefreeze_inputs()
        changed = json.loads(json.dumps(preflight))
        changed["source_patch_map"]["python/campaign.py"]["after"]["bytes"] += 1
        with self.assertRaisesRegex(issuer.PacketError, "PREFLIGHT_BINDING"):
            issuer.validate_preflight_binding(changed, staged, contract, manifest["staged_manifest_ref"])


if __name__ == "__main__":
    unittest.main()
