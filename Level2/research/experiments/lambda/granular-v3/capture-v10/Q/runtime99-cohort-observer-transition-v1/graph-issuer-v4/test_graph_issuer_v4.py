from __future__ import annotations

import importlib.util
import inspect
import json
import unittest
from unittest.mock import patch
from pathlib import Path

HERE = Path(__file__).resolve().parent
CAP = HERE.parents[2]


def load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


issuer = load("graph_issuer_v4_tests", HERE / "issue_graph_input_manifest_v4.py")
preflight = load("graph_preflight_v4_tests", HERE / "preflight_v4.py")
PUBLISH_ACTION = "9c16ef3071364fbeb57a8a7c9045dbf4"


class GraphIssuerV4Tests(unittest.TestCase):
    def test_actual_published_metadata_chain_uses_real_wrapper_shape(self) -> None:
        terminal_ref, result_ref, preflight_ref, input_ref, review_ref = (
            issuer.validate_publisher_action(issuer.CAP, PUBLISH_ACTION)
        )
        self.assertEqual(result_ref["path"],
                         f"evidence/actions/{PUBLISH_ACTION}/runtime99-native-build-rekey-publication.json")
        self.assertEqual(terminal_ref["path"], f"evidence/actions/{PUBLISH_ACTION}/terminal.json")
        result = json.loads((issuer.CAP / result_ref["path"]).read_bytes())
        strict = json.loads((issuer.CAP / preflight_ref["path"]).read_bytes())
        self.assertEqual(result["source_transition"]["binding"],
                         json.loads((issuer.CAP / strict["strict_source_result_ref"]["path"]).read_bytes())["binding"])
        self.assertEqual(input_ref["path"], issuer.PUBLISHER_INPUT_REL)
        self.assertEqual(review_ref["path"], issuer.PUBLISHER_REVIEW_REL)
        self.assertEqual(preflight.EXACT_ORIGINS["metadata_publication_terminal_ref"],
                         f"evidence/actions/{PUBLISH_ACTION}/terminal.json")
        self.assertEqual(preflight.EXACT_ORIGINS["metadata_publication_result_ref"],
                         f"evidence/actions/{PUBLISH_ACTION}/runtime99-native-build-rekey-publication.json")

    def test_v9_package_inputs_carry_t01_snapshot_refs(self) -> None:
        path = issuer.CAP / "Q/runtime99-cohort-observer-transition-v1/source-package-v1/package-input-manifest-v1.json"
        package_input = json.loads(path.read_bytes())
        refs = package_input["refs"]
        self.assertEqual(package_input["schema"], "runtime99-source-delta-v9-input-manifest-v1")
        self.assertEqual(package_input["status"], "ROOT_REVIEWED_SOURCE_PACKAGE_INPUTS_V9_NOT_ADMISSION")
        self.assertEqual(refs["t01_source_freeze_snapshot_ref"]["path"],
                         "Q/current-output-role-pretransition-source-bytes-v1/evidence/source/freeze.json")
        self.assertEqual(refs["t01_pretransition_snapshot_receipt_ref"]["path"],
                         "Q/current-output-role-pretransition-source-bytes-v1/receipt-v1.json")
        self.assertEqual(package_input["publication_action_id"], PUBLISH_ACTION)

    def test_actual_v9_closure_uses_list_shaped_member_audit(self) -> None:
        path = issuer.CAP / issuer.V9_CLOSURE_REL
        closure = json.loads(path.read_bytes())
        self.assertEqual(closure["schema"], "runtime99-source-package-v9-remote-closure-candidate-v1")
        self.assertEqual(closure["status"], "V9_SOURCE_PACKAGE_AND_OBJECTS_FULL_GET_VERIFIED_NOT_FULL_QUALIFICATION")
        member_audit = closure["source_archive"]["member_audit"]
        self.assertIsInstance(member_audit, list)
        self.assertEqual(len(member_audit), closure["member_count"])
        self.assertEqual(closure["source_manifest_ref"]["path"],
                         "Q/runtime99-cohort-observer-transition-v1/source-package-v1/manifest-v9-candidate.json")
        self.assertEqual(closure["source_local_audit_ref"]["path"],
                         "Q/runtime99-cohort-observer-transition-v1/source-package-v1/local-audit-v9-candidate.json")

    def test_source_closure_origin_is_v9_not_publication_predecessor(self) -> None:
        self.assertEqual(
            issuer.V9_CLOSURE_REL,
            "Q/runtime99-cohort-observer-transition-v1/source-package-v1/remote-closure-v9-candidate.json",
        )
        self.assertNotEqual(issuer.V9_CLOSURE_REL, issuer.PUBLISHER_PREFLIGHT_REL)
        self.assertIn("source_closure_ref", issuer.INPUT_KEYS)
        self.assertEqual(len(inspect.signature(preflight._check_source_package).parameters), 3)

    def test_emitter_is_pinned_to_v4_pack_and_preflight(self) -> None:
        emitter_path = HERE / "emit_graph_pack_v4.py"
        raw = emitter_path.read_bytes()
        compile(raw, str(emitter_path), "exec")
        emitter = load("graph_pack_emitter_v4_tests", emitter_path)
        self.assertEqual(emitter.PACK,
                         "Q/runtime99-cohort-observer-transition-v1/graph-issuer-v4/candidate-pack-v1")
        self.assertEqual(emitter.PREFLIGHT_REL,
                         "Q/runtime99-cohort-observer-transition-v1/graph-issuer-v4/preflight_v4.py")
        self.assertEqual(emitter.PREFLIGHT_SHA, issuer.PREFLIGHT_SHA256)
        self.assertEqual(emitter.TARGETS["bridge_candidate"],
                         "evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1/controller-runtime99-bridge-candidate-v3/bridge-candidate-v3.json")
        self.assertEqual(emitter.TARGETS["cap_candidate"],
                         "evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1/candidate-v6.json")

    def test_actual_issued_manifest_full_readonly_preflight_and_pack_preview(self) -> None:
        manifest_ref, manifest_raw = issuer.file_ref(issuer.CAP, issuer.OUTPUT_REL, 256 * 1024)
        actual_manifest = json.loads(manifest_raw)
        rebuilt = issuer.build_manifest(issuer.CAP, PUBLISH_ACTION)
        self.assertEqual(issuer.canon(rebuilt), manifest_raw)
        self.assertEqual(len(actual_manifest["refs"]), 36)
        self.assertEqual(actual_manifest["validation_summary"]["status"],
                         "READ_ONLY_COHORT_OBSERVER_GRAPH_INPUTS_VERIFIED_NOT_ISSUED")
        self.assertFalse(actual_manifest["authority"]["campaign_admission"])

        emitter = load("graph_pack_emitter_v4_actual_tests", HERE / "emit_graph_pack_v4.py")
        cap_path = "Q/runtime99-cohort-observer-transition-v1/cap-bootstrap-v1/candidate-v6.json"
        cap_ref, _ = issuer.file_ref(issuer.CAP, cap_path, 512 * 1024)
        verified = emitter.validate_inputs(issuer.CAP, manifest_ref, cap_ref)
        placeholder = {"path": "Q/ROOT_DECISION_REF_REQUIRED", "bytes": 1,
                       "sha256": "0" * 64}
        docs, descriptor = emitter.make_docs(
            issuer.CAP, verified, placeholder, "2000-01-01T00:00:00+00:00")
        self.assertEqual(set(descriptor["planned_targets"]), set(emitter.TARGETS))
        self.assertEqual(len(docs), 8)
        bridge = json.loads(docs[emitter.PACK + "/proposed/" +
                                emitter.TARGETS["bridge_candidate"]])
        self.assertEqual(bridge["source_package_closure_ref"],
                         actual_manifest["refs"]["source_closure_ref"])
        self.assertFalse(bridge["campaign_admission"])
        self.assertFalse(bridge["deployment_authorized"])
        self.assertFalse(bridge["new_measurements_claimed"])

    def test_source_contract_ref_mode_and_byte_identity_are_enforced(self) -> None:
        manifest = json.loads((issuer.CAP / issuer.OUTPUT_REL).read_bytes())
        contract_ref = manifest["refs"]["source_contract_ref"]
        contract = json.loads((issuer.CAP / contract_ref["path"]).read_bytes())
        lineage_ref = contract["platform_logs_candidate_review_ref"]
        original = dict(lineage_ref)
        with self.assertRaisesRegex(preflight.PreflightError, "CONTRACT_REF_MODE"):
            preflight._contract_ref(issuer.CAP, {**original, "mode": original["mode"] ^ 0o100},
                                    512 * 1024)
        with self.assertRaisesRegex(preflight.PreflightError, "REF_IDENTITY_MISMATCH"):
            preflight._contract_ref(issuer.CAP, {**original, "bytes": original["bytes"] + 1},
                                    512 * 1024)

    def test_missing_v9_closure_refuses_before_manifest_issue(self) -> None:
        original_file_ref = issuer.file_ref

        def hide_only_v9_closure(root: Path, rel: str, maximum: int = 32 * 1024 * 1024):
            if rel == issuer.V9_CLOSURE_REL:
                raise issuer.Refusal("FILE_MISSING:" + rel)
            return original_file_ref(root, rel, maximum)

        with patch.object(issuer, "file_ref", side_effect=hide_only_v9_closure):
            with self.assertRaisesRegex(issuer.Refusal, "FILE_MISSING"):
                issuer.build_manifest(issuer.CAP, PUBLISH_ACTION)


if __name__ == "__main__":
    unittest.main()
