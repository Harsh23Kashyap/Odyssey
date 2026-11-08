from __future__ import annotations

import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location("cohort_observer_emitter_v2", HERE / "emit_graph_pack_v3.py")
assert SPEC and SPEC.loader
emitter = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(emitter)


class CohortObserverEmitterTests(unittest.TestCase):
    def test_output_paths_are_new_bridge_v3_and_cap_v6_namespace(self) -> None:
        self.assertTrue(emitter.PACK.startswith("Q/runtime99-cohort-observer-transition-v1/"))
        self.assertIn("controller-runtime99-bridge-candidate-v3", emitter.TARGETS["bridge_candidate"])
        self.assertTrue(emitter.TARGETS["cap_candidate"].endswith("candidate-v6.json"))
        self.assertTrue(emitter.TARGETS["cap_review"].endswith("root-review-v6.json"))
        self.assertTrue(emitter.TARGETS["cap_activation"].endswith("activation-v6.json"))

    def test_cap_bootstrap_is_distinct_q_candidate(self) -> None:
        self.assertEqual(emitter.CAP_BOOT,
                         "Q/runtime99-cohort-observer-transition-v1/cap-bootstrap-v1/candidate-v6.json")
        self.assertEqual(emitter.CAP_ACTIVE,
                         "evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1/candidate-v5.json")

    def test_source_transition_and_bridge_outputs_use_distinct_sibling_paths(self) -> None:
        source_dir = (
            "evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1/"
            "controller-runtime99-cohort-observer-v1/"
        )
        self.assertTrue(emitter.CAP_BOOT.startswith("Q/runtime99-cohort-observer-transition-v1/"))
        self.assertTrue(emitter.TARGETS["bridge_candidate"].startswith(emitter.BRIDGE + "/"))
        self.assertEqual(emitter.TRI + "/controller-runtime99-cohort-observer-v1/source-transition-candidate-v3.json",
                         source_dir + "source-transition-candidate-v3.json")
        self.assertNotEqual(emitter.BRIDGE, source_dir.rstrip("/"))

    def test_docs_keep_all_canonical_targets_in_proposed_pack(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            owner_raw = emitter.read_actual(emitter.CAP, emitter.OWNER, 64 * 1024)
            owner_path = root / emitter.OWNER
            owner_path.parent.mkdir(parents=True)
            owner_path.write_bytes(owner_raw)
            owner_ref = emitter.ref(emitter.OWNER, owner_raw)
            paths = sorted(emitter.CAP_PRODUCTION_PATHS)
            bridge = {
                "schema": "runtime99-controller-bridge-candidate-v3",
                "status": "RUNTIME99_CONTROLLER_SUCCESSOR_BRIDGE_CANDIDATE_V3_NOT_ACTIVE",
                "parent_runtime": emitter.PARENT,
                "controller_patch_paths": paths,
                "campaign_admission": False,
                "deployment_authorized": False,
                "scientific_qualification_reuse": False,
            }
            bridge_raw = emitter.canon(bridge)
            bridge_ref = emitter.ref(emitter.TARGETS["bridge_candidate"], bridge_raw)
            cap = {
                "schema": "readiness-cell-cap-extension-three-cell-candidate-v6",
                "status": "OWNER_APPROVED_ROOT_REVIEW_PENDING",
                "campaign_id": "lambda-granular-v3-capture-r10",
                "block": "readiness",
                "scope": {"cells": []},
                "owner_consent_ref": owner_ref,
            }
            g = {
                "bridge_candidate": bridge,
                "bridge_candidate_raw": bridge_raw,
                "bridge_candidate_ref": bridge_ref,
                "owner_ref": owner_ref,
                "continuity": {"contract_ref": {"path": "contract", "bytes": 1, "sha256": "1" * 64},
                               "verifier_ref": {"path": "verifier", "bytes": 1, "sha256": "2" * 64},
                               "result_ref": {"path": "result", "bytes": 1, "sha256": "3" * 64}},
                "refs": {"source_transition_candidate_ref": {"path": "source-candidate", "bytes": 1, "sha256": "4" * 64},
                         "source_transition_root_review_ref": {"path": "source-review", "bytes": 1, "sha256": "5" * 64},
                         "successor_freeze_ref": {"path": "freeze", "bytes": 1, "sha256": "6" * 64},
                         "successor_build_candidate_ref": {"path": "build", "bytes": 1, "sha256": "7" * 64}},
                "closure_ref": {"path": "closure", "bytes": 1, "sha256": "8" * 64},
                "closure_review_ref": {"path": "closure-review", "bytes": 1, "sha256": "9" * 64},
                "manifest_ref": {"path": "manifest", "bytes": 1, "sha256": "a" * 64},
                "preflight_ref": {"path": "preflight", "bytes": 1, "sha256": "c" * 64},
                "source_patch_paths": paths,
                "source_patch_map": {path: {"after": {"bytes": i + 1, "sha256": format(i + 1, "064x")}}
                                     for i, path in enumerate(paths)},
                "cap_bootstrap": cap,
                "cap_bootstrap_raw": emitter.canon(cap),
            }
            docs, descriptor = emitter.make_docs(
                root, g, {"path": "Q/decision.json", "bytes": 2, "sha256": "b" * 64},
                "2026-11-08T00:00:00+00:00")
            self.assertEqual(len(docs), 8)
            self.assertEqual(set(descriptor["planned_targets"][key]["canonical_path"]
                                 for key in descriptor["planned_targets"]), set(emitter.TARGETS.values()))
            cap_doc = json.loads(docs[emitter.PACK + "/proposed/" + emitter.TARGETS["cap_candidate"]])
            self.assertEqual(cap_doc["status"], "OWNER_APPROVED_ROOT_REVIEW_PENDING")
            self.assertIn("runtime99_bridge_refs", cap_doc)
            self.assertNotIn("runtime99_bridge_refs", cap)
            self.assertFalse(any(path.startswith("evidence/") for path in docs))


if __name__ == "__main__":
    unittest.main()


    def test_emitter_uses_stage8_cap_module_and_its_own_pinned_preflight(self) -> None:
        self.assertEqual(emitter.CAP_MODULE,
            "Q/runtime99-cohort-observer-transition-v1/source-contract-candidate-v8/staged/python/readiness_cell_cap_extension.py")
        self.assertEqual(emitter.PREFLIGHT_REL,
            "Q/runtime99-cohort-observer-transition-v1/graph-issuer-v3/preflight_v3.py")
        self.assertTrue(emitter.PACK.startswith("Q/runtime99-cohort-observer-transition-v1/graph-issuer-v3/"))
