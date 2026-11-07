from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "python"))
from actions import json_bytes


ROOT = Path(__file__).resolve().parents[3]
VERIFIER_PATH = Path(__file__).with_name("prepare_runtime99_build_rekey_v4.py")
PUBLISHER_PATH = Path(__file__).with_name("publish_runtime99_build_rekey_v5_candidate.py")


def load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class Runtime99BuildRekeyV4Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.verifier = load(VERIFIER_PATH, "rekey_v4_test_verifier")
        cls.publisher = load(PUBLISHER_PATH, "rekey_v4_test_publisher")

    def test_actual_parent_baseline_and_five_native_artifacts(self):
        result = self.verifier.verify_parent_baseline(ROOT, require_current_freeze=False)
        self.assertEqual(result["canonical_build_ref"]["sha256"],
                         "38aa24566e350c42ff88837f3419070cc0ab6c65f3adaf0ad7af179b8534ed0a")
        self.assertEqual(result["source_closure_ref"]["sha256"],
                         "5f6ef77c6846b322001cc6e2a57b90d2866b94695165a7e987c81aa3ca3873c1")
        self.assertEqual(result["immutable_native_parent_ref"]["sha256"],
                         "2731cf75f942e937a06d874f624c940b7031f5c4836ddde087cdb0d80fa04b3b")
        self.assertEqual([row["role"] for row in result["actual_native_artifacts"]],
                         ["worker_package", "telemetry_layer", "worker_elf", "helper_elf", "launcher_elf"])
        self.assertTrue(all(row["sha256"] for row in result["actual_native_artifacts"]))
        self.assertEqual(result["closure_outer_members"], 153)
        self.assertEqual(result["closure_inherited_members"], 76)

    def test_actual_six_ref_publication_chain_is_read_only(self):
        manifest_rel = "Q/runtime99-v8-controller-transition-v1/metadata-publisher/actual-input-refs-v1.json"
        raw = (ROOT / manifest_rel).read_bytes()
        import hashlib
        manifest = json.loads(raw)
        self.assertEqual(set(manifest["successor"]), {"source_freeze", "source_contract", "source_candidate", "source_review", "strict_source_result", "build_candidate"})
        before = (ROOT / "evidence/build/manifest.json").read_bytes()
        result = self.publisher.verify_candidate(ROOT, manifest_rel, hashlib.sha256(raw).hexdigest())
        self.assertEqual(result["status"], "RUNTIME99_NATIVE_PRESERVING_BUILD_REKEY_READY_NOT_PUBLISHED")
        self.assertEqual(result["source_contract_ref"], manifest["successor"]["source_contract"])
        self.assertEqual(result["publisher_ref"]["path"], str(PUBLISHER_PATH.relative_to(ROOT)))
        self.assertEqual((ROOT / "evidence/build/manifest.json").read_bytes(), before)
        self.assertFalse(result["campaign_admission"])
        self.assertFalse(result["fresh_native_build_performed"])
        print(json.dumps(result, sort_keys=True), flush=True)

    def test_v6_closure_requires_all_full_get_receipts(self):
        path = ROOT / self.verifier.PARENT_CLOSURE_REL
        closure = json.loads(path.read_bytes())
        self.verifier.closure_is_complete(closure)
        changed = json.loads(json.dumps(closure))
        changed["objects"][2]["get"]["body_sha256"] = "0" * 64
        with self.assertRaisesRegex(self.verifier.VerifyError, "PARENT_CLOSURE_OBJECT_GET:2"):
            self.verifier.closure_is_complete(changed)

    def test_v6_closure_requires_complete_member_audit(self):
        closure = json.loads((ROOT / self.verifier.PARENT_CLOSURE_REL).read_bytes())
        changed = json.loads(json.dumps(closure))
        changed["source_archive"]["member_audit"]["members"][12]["verified"] = False
        with self.assertRaisesRegex(self.verifier.VerifyError, "PARENT_OUTER_MEMBER_AUDIT"):
            self.verifier.closure_is_complete(changed)

    def test_v6_closure_rejects_admission_or_reserve_claims(self):
        closure = json.loads((ROOT / self.verifier.PARENT_CLOSURE_REL).read_bytes())
        for key in ("campaign_admission", "deployment_authorized", "dispatch_authorized",
                    "full_qualification_claim", "lambda_invoked", "query_invoked",
                    "reserve_access", "native_recompiled_by_archiver"):
            changed = json.loads(json.dumps(closure))
            changed[key] = True
            with self.subTest(key=key), self.assertRaisesRegex(self.verifier.VerifyError,
                                                               "PARENT_CLOSURE_FLAG:" + key):
                self.verifier.closure_is_complete(changed)

    def test_publisher_is_versioned_and_uses_v4_verifier(self):
        self.assertEqual(self.publisher.V4_VERIFIER_REL,
                         "Q/runtime99-v8-controller-transition-v1/metadata-publisher/"
                         "prepare_runtime99_build_rekey_v4.py")
        self.assertEqual(self.publisher.CANONICAL_PREDECESSOR_SHA256,
                         self.verifier.PARENT_CANONICAL_BUILD)
        self.assertEqual(self.publisher.CANONICAL_PREDECESSOR_CLOSURE_SHA256,
                         self.verifier.PARENT_REMOTE_CLOSURE)
        self.assertEqual(self.publisher.ROOT, ROOT)

    def test_rekey_allows_only_three_metadata_changes(self):
        parent = json.loads((ROOT / self.verifier.NATIVE_PARENT_REL).read_bytes())
        freeze = "a" * 64
        authority = "b" * 64
        candidate = self.publisher.expected_three_field_rekey(parent, freeze, authority)
        self.publisher.validate_exact_rekey(json_bytes(candidate), candidate, parent, freeze, authority)
        changed_native = dict(candidate, package_sha256="0" * 64)
        with self.assertRaisesRegex(self.publisher.RekeyError, "BUILD_NOT_EXACT_THREE_FIELD_REKEY"):
            self.publisher.validate_exact_rekey(json_bytes(changed_native), changed_native, parent, freeze, authority)
        extra_field = dict(candidate, deployment_authorized=False)
        with self.assertRaisesRegex(self.publisher.RekeyError, "BUILD_NOT_EXACT_THREE_FIELD_REKEY"):
            self.publisher.validate_exact_rekey(json_bytes(extra_field), extra_field, parent, freeze, authority)

    def test_rekey_requires_canonical_bytes_before_publication(self):
        parent = json.loads((ROOT / self.verifier.NATIVE_PARENT_REL).read_bytes())
        candidate = self.publisher.expected_three_field_rekey(parent, "a" * 64, "b" * 64)
        noncanonical = json.dumps(candidate, separators=(",", ":")).encode()
        with self.assertRaisesRegex(self.publisher.RekeyError, "BUILD_CANDIDATE_NOT_CANONICAL_JSON"):
            self.publisher.validate_exact_rekey(noncanonical, candidate, parent, "a" * 64, "b" * 64)

    def test_contract_is_versioned_and_requires_source_contract_ref(self):
        contract = json.loads((Path(__file__).with_name("input-contract-v1.json")).read_bytes())
        self.assertEqual(contract["schema"], "runtime99-build-rekey-v4-input-contract-v1")
        self.assertIn("source_contract", contract["successor"]["exact_keys"])
        self.assertEqual(contract["baseline"]["canonical_build"]["sha256"],
                         self.verifier.PARENT_CANONICAL_BUILD)
        self.assertEqual(contract["baseline"]["source_closure"]["sha256"],
                         self.verifier.PARENT_REMOTE_CLOSURE)

    def test_critical_module_loader_executes_hashed_source_bytes_not_pyc(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "module.py"
            source.write_text("VALUE = 'verified-source'\n")
            cache = Path(tmp) / "__pycache__"
            cache.mkdir()
            (cache / "module.cpython-314.pyc").write_bytes(b"not a valid pyc")
            module = self.publisher.load_exact_module(source, source.read_bytes(), "exact_source_test")
            self.assertEqual(module.VALUE, "verified-source")


if __name__ == "__main__":
    unittest.main()
