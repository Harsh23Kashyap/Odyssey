#!/usr/bin/env python3
"""Offline V6 issuer scaffold tests; no canonical state is touched."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location("qualification_issuer_v6", HERE / "issue_local_qualification.py")
assert SPEC and SPEC.loader
ISSUER = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(ISSUER)


class IssuerV6Tests(unittest.TestCase):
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

    def test_final_v6_pins_are_installed(self):
        ISSUER.require_final_v6_pins()
        self.assertEqual(ISSUER.EXPECTED["canonical_sha256"],
                         "52e34ac2330be90b081a16e147fb8c8ebb0461b29390509e44c6d24f50eaac7e")
        self.assertEqual(ISSUER.EXPECTED["bridge_proof_sha256"],
                         "ff03ec0dac60aebd04f4628cf044002486dc6aaa9f16b0771dc76dd9cbd96e5d")

    def test_successive_prior_context_nests_full_older_lineage(self):
        previous = {"canonical_sha256": "older", "history_path": "history/older.json"}
        source = {
            "canonical_issuance": {"status": "ISSUED"},
            "root_review": {"status": "APPROVED"},
            "controller_context_rebind": {"status": "REBOUND"},
            "source_freeze_sha256": "freeze-old",
            "build_manifest_sha256": "build-old",
            "evidence": [{"path": "a"}],
            "prior_canonical_context": previous,
        }
        with tempfile.TemporaryDirectory() as temporary:
            old_root = ISSUER.ROOT
            try:
                ISSUER.ROOT = Path(temporary).resolve()
                history = ISSUER.ROOT / "evidence/history/current.json"
                history.parent.mkdir(parents=True)
                history.write_bytes(b"canonical bytes")
                prior = ISSUER.make_prior_canonical_context(source, history)
                self.assertEqual(prior["previous_prior_canonical_context"], previous)
                self.assertEqual(prior["canonical_issuance"], source["canonical_issuance"])
                self.assertEqual(prior["controller_context_rebind"], source["controller_context_rebind"])
                self.assertEqual(prior["evidence_row_count"], 1)
            finally:
                ISSUER.ROOT = old_root

    def test_new_output_creation_is_immutable_and_refuses_overwrite(self):
        with tempfile.TemporaryDirectory() as temporary:
            target = Path(temporary) / "candidate.json"
            ISSUER.write_new(target, b"first bytes\n")
            with self.assertRaises(FileExistsError):
                ISSUER.write_new(target, b"second bytes\n")
            self.assertEqual(target.read_bytes(), b"first bytes\n")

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
