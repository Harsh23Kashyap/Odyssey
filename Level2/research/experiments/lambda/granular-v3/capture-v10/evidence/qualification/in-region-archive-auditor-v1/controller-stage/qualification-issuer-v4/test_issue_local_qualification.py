#!/usr/bin/env python3
"""Offline V4 issuer path and fail-closed tests; no canonical state is touched."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location("qualification_issuer_v4", HERE / "issue_local_qualification.py")
assert SPEC and SPEC.loader
ISSUER = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(ISSUER)


class IssuerV4Tests(unittest.TestCase):
    def test_cli_review_path_resolves_relative_to_root(self):
        with tempfile.TemporaryDirectory() as temporary:
            old_root = ISSUER.ROOT
            try:
                ISSUER.ROOT = Path(temporary).resolve()
                (ISSUER.ROOT / "evidence").mkdir()
                review = ISSUER.ROOT / "evidence/review.json"
                review.write_text("{}\n")
                resolved = ISSUER.resolve_file_inside_root(Path("evidence/review.json"), "ROOT_REVIEW_RECEIPT")
                self.assertEqual(resolved, review)
                self.assertTrue(resolved.is_absolute())
                self.assertEqual(resolved.relative_to(ISSUER.ROOT).as_posix(), "evidence/review.json")
            finally:
                ISSUER.ROOT = old_root

    def test_cli_review_path_rejects_outside_and_symlink_paths(self):
        with tempfile.TemporaryDirectory() as temporary, tempfile.TemporaryDirectory() as external:
            old_root = ISSUER.ROOT
            try:
                ISSUER.ROOT = Path(temporary).resolve()
                outside = Path(external) / "review.json"
                outside.write_text("{}\n")
                with self.assertRaisesRegex(ValueError, "OUTSIDE_PROJECT_ROOT"):
                    ISSUER.resolve_file_inside_root(outside, "ROOT_REVIEW_RECEIPT")
                linked = ISSUER.ROOT / "linked.json"
                linked.symlink_to(outside)
                with self.assertRaisesRegex(ValueError, "SYMLINK"):
                    ISSUER.resolve_file_inside_root(linked, "ROOT_REVIEW_RECEIPT")
            finally:
                ISSUER.ROOT = old_root

    def test_action_directory_is_root_bound_fresh_and_symlink_safe(self):
        with tempfile.TemporaryDirectory() as temporary, tempfile.TemporaryDirectory() as external:
            old_root = ISSUER.ROOT
            try:
                ISSUER.ROOT = Path(temporary).resolve()
                fresh = ISSUER.resolve_fresh_directory_inside_root(Path("actions/next"))
                self.assertEqual(fresh, ISSUER.ROOT / "actions/next")
                with self.assertRaisesRegex(ValueError, "OUTSIDE_PROJECT_ROOT"):
                    ISSUER.resolve_fresh_directory_inside_root(Path(external) / "action")
                (ISSUER.ROOT / "linked").symlink_to(Path(external), target_is_directory=True)
                with self.assertRaisesRegex(ValueError, "SYMLINK"):
                    ISSUER.resolve_fresh_directory_inside_root(Path("linked/action"))
            finally:
                ISSUER.ROOT = old_root

    def test_final_v4_pins_are_installed(self):
        ISSUER.require_final_v4_pins()
        self.assertEqual(ISSUER.EXPECTED["canonical_sha256"],
                         "f5f915e35bfddcf82cdcf3945858a228fbb38759df416effed317e7e58092087")
        self.assertEqual(ISSUER.EXPECTED["bridge_proof_sha256"],
                         "601095406e2129672b02b9e501b00d45979b52e14caff8a739da69a0774d1b1a")

    def test_candidate_preserves_full_prior_canonical_and_issuance_chain(self):
        candidate_path = HERE / "canonical-qualification-candidate-v1.json"
        candidate = json.loads(candidate_path.read_text())
        canonical = ISSUER.CANONICAL.read_bytes()
        prior = candidate["prior_canonical_context"]
        history = ISSUER.ROOT / prior["history_path"]
        self.assertEqual(ISSUER.sha_bytes(canonical), ISSUER.EXPECTED["canonical_sha256"])
        self.assertEqual(history.read_bytes(), canonical)
        self.assertEqual(ISSUER.sha_file(history), ISSUER.EXPECTED["canonical_sha256"])
        self.assertEqual(prior["canonical_issuance"], json.loads(canonical)["canonical_issuance"])
        self.assertEqual(prior["controller_context_rebind"], json.loads(canonical)["controller_context_rebind"])
        self.assertTrue(candidate["controller_context_rebind"]["prior_canonical_context_preserved"])

    def test_atomic_replace_changes_only_requested_temporary_target(self):
        with tempfile.TemporaryDirectory() as temporary:
            target = Path(temporary) / "canonical.json"
            target.write_bytes(b"old canonical bytes\n")
            ISSUER.atomic_replace(target, b"new canonical bytes\n")
            self.assertEqual(target.read_bytes(), b"new canonical bytes\n")
            self.assertEqual([item.name for item in Path(temporary).iterdir()], ["canonical.json"])

    def test_payload_preserves_runtime_evidence_and_never_admits_campaign(self):
        candidate = {
            "candidate_only": True,
            "main_campaign_admitted": False,
            "remote_trace_memory_identity": {"generation_sha256": "old-runtime-generation"},
            "controller_context_rebind": {"fresh_runtime_qualification_claimed": False},
        }
        prior_runtime = candidate["remote_trace_memory_identity"]
        with tempfile.TemporaryDirectory() as temporary:
            old_root = ISSUER.ROOT
            try:
                ISSUER.ROOT = Path(temporary).resolve()
                review_path = ISSUER.ROOT / "review.json"
                review_path.write_text("{}\n")
                history = ISSUER.ROOT / "history/telemetry-allocation-x86.json.old.json"
                payload = json.loads(ISSUER.build_canonical_payload(
                    candidate, {"reviewer": "offline test"}, review_path, "0" * 64, history))
                self.assertFalse(payload["candidate_only"])
                self.assertFalse(payload["main_campaign_admitted"])
                self.assertFalse(payload["canonical_issuance"]["fresh_runtime_qualification_claimed"])
                self.assertEqual(payload["remote_trace_memory_identity"], prior_runtime)
                self.assertEqual(payload["controller_context_rebind"]["status"],
                                 "CANONICAL_LOCAL_QUALIFICATION_REBOUND")
            finally:
                ISSUER.ROOT = old_root

    def test_postwrite_path_calls_actual_campaign_validators(self):
        source = (ISSUER.ROOT / "python/campaign.py").read_text()
        issuer_source = (HERE / "issue_local_qualification.py").read_text()
        self.assertIn("def require_telemetry_allocation_qualification", source)
        self.assertIn("def telemetry_resource_contract", source)
        self.assertIn("campaign.require_telemetry_allocation_qualification(root, allocation)", issuer_source)


if __name__ == "__main__":
    unittest.main(verbosity=2)
