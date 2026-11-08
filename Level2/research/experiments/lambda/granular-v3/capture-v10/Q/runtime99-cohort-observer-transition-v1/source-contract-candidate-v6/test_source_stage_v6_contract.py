from __future__ import annotations

import ast
import hashlib
import json
import re
import unittest
from pathlib import Path


CAP = Path(__file__).resolve().parents[3]
STAGE = CAP / "Q/runtime99-cohort-observer-transition-v1/source-contract-candidate-v6/staged"
CONTRACT_PATH = CAP / "Q/runtime99-cohort-observer-transition-v1/source-contract-candidate-v6/source-contract-candidate-v1.json"
EXPECTED_GRAPH_DIR = "evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1/controller-runtime99-cohort-observer-v1"
EXPECTED_BRIDGE_DIR = "evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1/controller-runtime99-bridge-candidate-v3"


def digest(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def assignments(path: Path) -> dict[str, object]:
    tree = ast.parse(path.read_bytes())
    values: dict[str, object] = {}
    def evaluate(node: ast.AST) -> object:
        if isinstance(node, ast.Constant):
            return node.value
        if isinstance(node, ast.Name) and node.id in values:
            return values[node.id]
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
            left, right = evaluate(node.left), evaluate(node.right)
            if isinstance(left, str) and isinstance(right, str):
                return left + right
        if isinstance(node, ast.Call):
            return ast.literal_eval(node.args[0])
        return ast.literal_eval(node)
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    try:
                        values[target.id] = evaluate(node.value)
                    except (ValueError, TypeError):
                        continue
    return values


def verify_transition_join(gate: dict[str, object], bridge: dict[str, object]) -> None:
    if gate["RUNTIME99_SOURCE_CANDIDATE_PATH"] != bridge["SOURCE_TRANSITION_CANDIDATE_REL"]:
        raise AssertionError("STRICT_GATE_BRIDGE_CANDIDATE_PATH_MISMATCH")
    if gate["RUNTIME99_SOURCE_REVIEW_PATH"] != bridge["SOURCE_TRANSITION_REVIEW_REL"]:
        raise AssertionError("STRICT_GATE_BRIDGE_REVIEW_PATH_MISMATCH")


class SourceStageV6ContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.gate_path = STAGE / "python/current_native_qualification_transition.py"
        cls.bridge_path = STAGE / "python/runtime99_controller_bridge.py"
        cls.cap_path = STAGE / "python/readiness_cell_cap_extension.py"
        cls.gate_raw = cls.gate_path.read_bytes()
        cls.bridge_raw = cls.bridge_path.read_bytes()
        cls.cap_raw = cls.cap_path.read_bytes()
        cls.gate = assignments(cls.gate_path)
        cls.bridge = assignments(cls.bridge_path)
        cls.cap = assignments(cls.cap_path)
        cls.contract = json.loads(CONTRACT_PATH.read_bytes())

    def test_gate_and_bridge_resolve_to_same_transition_docs(self) -> None:
        verify_transition_join(self.gate, self.bridge)
        self.assertEqual(self.gate["RUNTIME99_SOURCE_DIR"], EXPECTED_GRAPH_DIR)
        self.assertEqual(self.gate["RUNTIME99_SOURCE_CANDIDATE_PATH"], EXPECTED_GRAPH_DIR + "/source-transition-candidate-v3.json")
        self.assertEqual(self.gate["RUNTIME99_SOURCE_REVIEW_PATH"], EXPECTED_GRAPH_DIR + "/source-transition-root-review-v3.json")
        self.assertEqual(self.bridge["DIR"], EXPECTED_BRIDGE_DIR)
        self.assertEqual(self.bridge["SOURCE_TRANSITION_CANDIDATE_REL"], EXPECTED_GRAPH_DIR + "/source-transition-candidate-v3.json")
        self.assertEqual(self.bridge["SOURCE_TRANSITION_REVIEW_REL"], EXPECTED_GRAPH_DIR + "/source-transition-root-review-v3.json")

    def test_previous_private_bridge_path_is_rejected(self) -> None:
        wrong = dict(self.bridge)
        wrong["SOURCE_TRANSITION_CANDIDATE_REL"] = EXPECTED_BRIDGE_DIR + "/source-transition-candidate-v3.json"
        with self.assertRaisesRegex(AssertionError, "CANDIDATE_PATH_MISMATCH"):
            verify_transition_join(self.gate, wrong)

    def test_contract_has_exact_29_path_and_unchanged_native_parent(self) -> None:
        paths = self.contract["allowed_source_paths"]
        self.assertEqual(len(paths), 29)
        self.assertEqual(paths, sorted(paths))
        self.assertEqual(len(set(paths)), 29)
        self.assertEqual(set(paths), {row["path"] for row in self.contract["files"]})
        self.assertEqual(set(paths), set(self.contract["source_patch_map"]))
        self.assertEqual(self.contract["parent_runtime"]["source_freeze_sha256"], "99a0fdc081f4435d23820418dc2d0b8ba85c9f2a2e208ce276e8dc2f0078b084")
        self.assertEqual(self.contract["parent_runtime"]["build_manifest_sha256"], "2731cf75f942e937a06d874f624c940b7031f5c4836ddde087cdb0d80fa04b3b")
        self.assertEqual(self.contract["controller_source_parent"]["source_freeze_ref"]["sha256"], "75d130aaabf943daea8c538c73a16621614b09708033547e886d8322f39df8c5")
        self.assertEqual(self.contract["controller_source_parent"]["build_manifest_ref"]["sha256"], "60f33b3f881838e0a48f7b49b16196ee9ad334c72b77cdc113451d7af16d0648")

    def test_gate_and_bridge_allowlists_equal_the_reviewed_path_set(self) -> None:
        self.assertEqual(set(self.bridge["ALLOWED_CONTROLLER_PATCHES"]), set(self.contract["allowed_source_paths"]))
        self.assertEqual(set(self.gate["RUNTIME99_CONTROLLER_PATCH_PATHS"]) | set(self.gate["RUNTIME99_TEST_PATCH_PATHS"]), set(self.contract["allowed_source_paths"]))

    def test_all_29_stage_rows_match_contract_and_actual_gate_preflight(self) -> None:
        manifest_path = CAP / "Q/runtime99-cohort-observer-transition-v1/source-contract-candidate-v6/staged-manifest-v1.json"
        result_path = CAP / "Q/runtime99-cohort-observer-transition-v1/source-contract-candidate-v6/actual-staged-gate-preflight-v1.json"
        manifest = json.loads(manifest_path.read_bytes())
        result = json.loads(result_path.read_bytes())
        self.assertEqual(manifest["status"], "RUNTIME99_V8_COMPOSITE_SOURCE_CANDIDATE_PENDING_REVIEW")
        self.assertEqual(result["status"], "RUNTIME99_CONTROLLER_SUCCESSOR_PREFLIGHT_VALIDATED_PENDING_ROOT_REVIEW")
        self.assertEqual(result["source_patch_paths"], self.contract["source_patch_paths"])
        self.assertEqual(result["source_patch_map"], self.contract["source_patch_map"])
        self.assertEqual({r["path"] for r in manifest["files"]}, set(self.contract["allowed_source_paths"]))
        for row in self.contract["files"]:
            raw = (STAGE / row["path"]).read_bytes()
            self.assertEqual(row["after"]["bytes"], len(raw), row["path"])
            self.assertEqual(row["after"]["sha256"], digest(raw), row["path"])
            manifest_row = next(x for x in manifest["files"] if x["path"] == row["path"])
            self.assertEqual(manifest_row["staged_bytes"], len(raw), row["path"])
            self.assertEqual(manifest_row["staged_sha256"], digest(raw), row["path"])

    def test_gate_authority_is_normalized_from_actual_staged_source(self) -> None:
        normalized, count = re.subn(rb'(?m)^RUNTIME99_SOURCE_AUTHORITY_SHA256=(?:None|"[0-9a-f]{64}")$', b"RUNTIME99_SOURCE_AUTHORITY_SHA256=None", self.gate_raw)
        self.assertEqual(count, 1)
        self.assertEqual(hashlib.sha256(normalized).hexdigest(), self.gate["RUNTIME99_SOURCE_AUTHORITY_SHA256"])
        self.assertEqual(self.contract["source_authority_sha256"], self.gate["RUNTIME99_SOURCE_AUTHORITY_SHA256"])

    def test_cap_v6_pins_exact_staged_bridge_bytes(self) -> None:
        pin = self.cap["TRI_EXPECTED_SOURCE_PINS"]["python/runtime99_controller_bridge.py"]
        self.assertEqual(pin, {"bytes": len(self.bridge_raw), "sha256": digest(self.bridge_raw)})
        self.assertEqual(self.cap["TRI_CANDIDATE_REL"], "Q/runtime99-cohort-observer-transition-v1/cap-bootstrap-v1/candidate-v6.json")
        self.assertIn(b'readiness-cell-cap-extension-three-cell-candidate-v6', self.cap_raw)
        self.assertIn(b'ROOT_REVIEWED_READINESS_THREE_CELL_CAP_EXTENSION_V6', self.cap_raw)
        self.assertIn(b'ACTIVE_FOR_THREE_CELL_CAP_EXTENSION_V6', self.cap_raw)


if __name__ == "__main__":
    unittest.main()
