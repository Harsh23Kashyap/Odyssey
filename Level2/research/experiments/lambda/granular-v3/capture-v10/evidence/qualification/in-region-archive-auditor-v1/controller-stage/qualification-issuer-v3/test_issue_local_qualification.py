#!/usr/bin/env python3
"""Offline tests for the V3 qualification issuer; never writes canonical state."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location("qualification_issuer_v3", HERE / "issue_local_qualification.py")
assert SPEC and SPEC.loader
ISSUER = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(ISSUER)


class IssuerOfflineTests(unittest.TestCase):
    def test_pending_candidate_and_review_are_bound_and_non_admitting(self):
        candidate_path = HERE / "canonical-qualification-candidate-v1.json"
        review_path = HERE / "root-review-template-v1.json"
        candidate_raw = candidate_path.read_bytes()
        candidate = json.loads(candidate_raw)
        review = json.loads(review_path.read_bytes())
        self.assertEqual(ISSUER.sha_bytes(candidate_raw), review["candidate_sha256"])
        self.assertEqual(candidate["canonical_receipt_precondition_sha256"], ISSUER.EXPECTED["canonical_sha256"])
        self.assertEqual(candidate["controller_context_rebind"]["original_qualification_sha256"],
                         ISSUER.EXPECTED["canonical_sha256"])
        self.assertEqual(review["status"], "PENDING_ROOT_REVIEW")
        self.assertFalse(review["allow_atomic_canonical_write"])
        self.assertFalse(review["allow_rollback_on_validator_rejection"])
        self.assertFalse(candidate["main_campaign_admitted"])
        self.assertFalse(candidate["controller_context_rebind"]["fresh_runtime_qualification_claimed"])
        self.assertEqual(len(candidate["evidence"]), 1547)

    def test_issued_payload_retains_prior_runtime_identity_and_blocks_admission(self):
        candidate = json.loads((HERE / "canonical-qualification-candidate-v1.json").read_text())
        prior_runtime = candidate["remote_trace_memory_identity"]
        review = {"reviewer": "test reviewer"}
        history = ISSUER.HISTORY / "telemetry-allocation-x86.json.test-history.json"
        payload = json.loads(ISSUER.build_canonical_payload(
            candidate, review, HERE / "approved-review.json", "0" * 64, history))
        self.assertFalse(payload["candidate_only"])
        self.assertFalse(payload["main_campaign_admitted"])
        self.assertFalse(payload["canonical_issuance"]["fresh_runtime_qualification_claimed"])
        self.assertEqual(payload["remote_trace_memory_identity"], prior_runtime)
        self.assertEqual(payload["canonical_issuance"]["history_sha256"], ISSUER.EXPECTED["canonical_sha256"])
        self.assertEqual(payload["controller_context_rebind"]["status"], "CANONICAL_LOCAL_QUALIFICATION_REBOUND")

    def test_atomic_replace_changes_only_requested_temp_target(self):
        with tempfile.TemporaryDirectory() as temporary:
            target = Path(temporary) / "canonical.json"
            target.write_bytes(b"old canonical bytes\n")
            ISSUER.atomic_replace(target, b"new canonical bytes\n")
            self.assertEqual(target.read_bytes(), b"new canonical bytes\n")
            self.assertEqual(sorted(p.name for p in Path(temporary).iterdir()), ["canonical.json"])

    def test_campaign_validator_contract_is_actual_production_entrypoint(self):
        source = (ISSUER.ROOT / "python/campaign.py").read_text()
        self.assertIn("def require_telemetry_allocation_qualification", source)
        self.assertIn("def telemetry_resource_contract", source)
        self.assertIn("campaign.require_telemetry_allocation_qualification(root, allocation)",
                      (HERE / "issue_local_qualification.py").read_text())


if __name__ == "__main__":
    unittest.main(verbosity=2)
