from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location(
    "source_transition_proposal_v2", HERE / "prepare_source_transition_proposal_v2.py")
assert SPEC and SPEC.loader
proposal = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(proposal)


class ActualStage8ProposalTests(unittest.TestCase):
    def test_real_stage8_preflight_and_successor_refs_plan_without_writes(self) -> None:
        result = proposal.prepare(proposal.CAP)
        self.assertEqual(result["status"], "SOURCE_TRANSITION_PROPOSAL_VALIDATED_PENDING_ROOT_REVIEW")
        self.assertEqual(result["source_contract_ref"]["path"], proposal.CONTRACT_REL)
        self.assertEqual(result["staged_preflight_ref"]["path"],
                         proposal.CONTRACT_REL.rsplit("/", 1)[0] + "/actual-staged-gate-preflight-v1.json")
        self.assertEqual(result["raw_staged_gate_preflight_ref"]["path"],
                         proposal.CONTRACT_REL.rsplit("/", 1)[0] + "/raw-hosted-prefreeze-result-v1.json")
        self.assertEqual(result["source_patch_count"], 29)
        self.assertFalse(result["campaign_admission"])
        self.assertFalse(result["deployment_authorized"])
        self.assertFalse(result["canonical_selector_written"])
        self.assertFalse(result["root_approval_issued"])
        self.assertFalse(result["cloud_calls_performed"])

    def test_real_contract_and_freezes_validate_modes_separately_from_patch_hashes(self) -> None:
        root = proposal.CAP
        contract_ref, contract_raw = proposal.safe_file(root, proposal.CONTRACT_REL, 4 * 1024 * 1024)
        contract = proposal.json_object(contract_raw, "contract")
        preflight_rel = proposal.CONTRACT_REL.rsplit("/", 1)[0] + "/actual-staged-gate-preflight-v1.json"
        _, preflight_raw = proposal.safe_file(root, preflight_rel, 2 * 1024 * 1024)
        preflight = proposal.json_object(preflight_raw, "preflight")
        parent = proposal.json_object(proposal.safe_file(root, preflight["parent_refs"]["freeze"]["path"],
                                                          32 * 1024 * 1024)[1], "parent")
        successor = proposal.json_object(proposal.safe_file(root, proposal.FREEZE_REL, 32 * 1024 * 1024)[1],
                                         "successor")
        changed = proposal.validate_source_patch(contract, proposal.source_rows(parent),
                                                  proposal.source_rows(successor))
        self.assertEqual(len(changed), 29)
        broken = proposal.source_rows(successor)
        broken[changed[0]] = {"bytes": broken[changed[0]]["bytes"], "sha256": "0" * 64}
        with self.assertRaisesRegex(proposal.ProposalError, "CUMULATIVE_PATCH_ROW"):
            proposal.validate_source_patch(contract, proposal.source_rows(parent), broken)


if __name__ == "__main__":
    unittest.main()
