from __future__ import annotations

import ast
import hashlib
import importlib.util
import json
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
CAP = HERE.parents[1]
PREPARER_PATH = HERE / "prepare_gate_refresh_v2.py"
V1_PROPOSAL = CAP / "Q/readiness-native-controller-gate-refresh-v1/proposal-v1/proposal.json"
V2_PROPOSAL = CAP / "Q/readiness-native-controller-gate-refresh-v1/proposal-v2/proposal.json"
VALIDATOR_PATH = CAP / "Q/readiness-native-runtime-bridge-fix-v1/root_metadata_refresh_v1.py"


def load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise AssertionError("MODULE_LOAD_FAILED:" + str(path))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


prepare = load("native_gate_refresh_v2_tests", PREPARER_PATH)
validator = load("native_epoch_existing_production_overlay_validator_v2", VALIDATOR_PATH)


class NativeGateRefreshV2Tests(unittest.TestCase):
    def test_selected_cap_candidate_is_bound_by_frozen_module_constant(self) -> None:
        _, proposal = prepare.make_proposal()
        source = (CAP / prepare.CAP_MODULE).read_bytes()
        tree = ast.parse(source.decode("utf-8"))
        selected = None
        for node in tree.body:
            if isinstance(node, ast.Assign) and any(
                    isinstance(target, ast.Name) and target.id == "TRI_CANDIDATE_REL"
                    for target in node.targets):
                selected = ast.literal_eval(node.value)
        self.assertEqual(proposal["active_cap_documents"]["candidate"]["path"], selected)
        self.assertEqual(proposal["active_cap_documents"]["candidate"]["sha256"],
                         hashlib.sha256((CAP / selected).read_bytes()).hexdigest())
        self.assertNotEqual(proposal["unselected_cap_candidate_artifact_ref"]["path"], selected)
        self.assertEqual(proposal["supersedes_proposal_ref"]["path"],
                         "Q/readiness-native-controller-gate-refresh-v1/proposal-v1/proposal.json")
        self.assertFalse(proposal["authority"]["root_review_issued"])

    def test_full_normal_admission_context_accepts_v2_overlay_without_writes(self) -> None:
        proposed, proposal = prepare.make_proposal()
        refs_before = {name: hashlib.sha256((CAP / rel).read_bytes()).hexdigest()
                       for name, rel in prepare.load_module(CAP / prepare.V1_PREPARER).DOCS.items()}
        validation = validator.validate(proposed, prepare.load_module(CAP / prepare.V1_PREPARER).DOCS, True)
        refs_after = {name: hashlib.sha256((CAP / rel).read_bytes()).hexdigest()
                      for name, rel in prepare.load_module(CAP / prepare.V1_PREPARER).DOCS.items()}
        self.assertEqual(validation["status"], "FULL_PRODUCTION_NATIVE_AND_READINESS_CONTEXT_VALIDATED")
        self.assertTrue(validation["overlay_used"])
        self.assertFalse(validation["query_invoked"])
        self.assertFalse(validation["cloud_calls"])
        self.assertEqual(refs_before, refs_after)
        self.assertFalse(proposal["authority"]["campaign_admission"])

    def test_candidate_refs_match_preserved_v1_proposal_exactly(self) -> None:
        proposed, proposal = prepare.make_proposal()
        old = json.loads(V1_PROPOSAL.read_bytes())
        self.assertEqual(proposal["proposed_document_refs"], old["proposed_document_refs"])
        self.assertEqual(V2_PROPOSAL.read_bytes(), prepare.encode(proposal))
        for name, raw in proposed.items():
            self.assertEqual(hashlib.sha256(raw).hexdigest(), old["proposed_document_refs"][name]["sha256"])
        for name, before_ref in proposal["beforeimage_refs"].items():
            saved = (V2_PROPOSAL.parent / "beforeimages" / f"{name}.json").read_bytes()
            self.assertEqual(len(saved), before_ref["bytes"])
            self.assertEqual(hashlib.sha256(saved).hexdigest(), before_ref["sha256"])

    def test_unrefreshed_canonical_preimage_refuses_current_controller_gate(self) -> None:
        old_docs = {name: (CAP / rel).read_bytes()
                    for name, rel in prepare.load_module(CAP / prepare.V1_PREPARER).DOCS.items()}
        with self.assertRaisesRegex(ValueError, "READINESS_NATIVE_EPOCH_REVIEWED_CONTROLLER_GATE_REF_MISMATCH"):
            validator.validate(old_docs, prepare.load_module(CAP / prepare.V1_PREPARER).DOCS, True)


if __name__ == "__main__":
    unittest.main()
