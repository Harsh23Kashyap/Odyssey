import hashlib
from unittest.mock import patch
import importlib.util
import json
import sys
import tempfile
import types
import unittest
from pathlib import Path

SCRIPT = Path(__file__).with_name("issuer.py")
spec = importlib.util.spec_from_file_location("local_qualification_issuer", SCRIPT)
issuer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(issuer)


class IssuerTests(unittest.TestCase):
    def test_candidate_reference_conflicts_fail_closed(self):
        refs = {}
        issuer._collect_refs({"nested": [{"path": "evidence/a", "bytes": 1, "sha256": "a"}]}, refs)
        with self.assertRaisesRegex(issuer.Refusal, "CONFLICTING_EVIDENCE_REFERENCE"):
            issuer._collect_refs({"path": "evidence/a", "bytes": 2, "sha256": "b"}, refs)

    def test_reserved_and_symlink_paths_are_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "sealed-reserve").mkdir()
            with self.assertRaisesRegex(issuer.Refusal, "RESERVE_PATH_FORBIDDEN"):
                issuer._safe_file(root, "sealed-reserve/file")
            (root / "target").write_text("x")
            (root / "alias").symlink_to(root / "target")
            with self.assertRaisesRegex(issuer.Refusal, "SYMLINK_PATH_FORBIDDEN"):
                issuer._safe_file(root, "alias")

    def test_review_requires_exact_hashes_and_nonempty_reviewer(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "result.json").write_text('{"candidate_status":"READY_FOR_INDEPENDENT_REVIEW_NOT_ISSUED"}\n')
            state = {
                "candidate_path": "candidate.json", "candidate_sha256": "c" * 64,
                "validation_result_sha256": hashlib.sha256((root / "result.json").read_bytes()).hexdigest(),
                "validation_result": {"candidate_status": "READY_FOR_INDEPENDENT_REVIEW_NOT_ISSUED"},
                "validator_path": "validator.py", "validator_sha256": "v" * 64,
                "issuer_path": "issuer.py", "issuer_sha256": "i" * 64,
                "artifact_identity": {"source_freeze_sha256": "f" * 64, "build_manifest_sha256": "b" * 64,
                                      "worker_package_sha256": "w" * 64, "telemetry_layer_sha256": "l" * 64},
                "binary_identity": {"telemetry_extension": {"sha256": "e" * 64}, "bootstrap": {"sha256": "s" * 64},
                                    "telemetry_limit_launcher": {"sha256": "x" * 64}},
                "canonical_precondition_sha256": "p" * 64, "canonical_precondition_bytes": 4,
                "contract_id": "contract", "covered_scope": ["scope"],
            }
            template = issuer._review_template(state, "result.json")
            template["status"] = "APPROVED_V3"
            template["reviewer"] = "independent reviewer"
            raw = issuer._json_bytes(template)
            (root / "review.json").write_bytes(raw)
            review_sha = hashlib.sha256(raw).hexdigest()
            self.assertEqual(issuer._approved_review(root, state, "result.json", "review.json", review_sha)["status"], "APPROVED_V3")
            changed_issuer=json.loads(json.dumps(template)); changed_issuer["issuer_sha256"]="0"*64
            (root/"review.json").write_bytes(issuer._json_bytes(changed_issuer))
            changed_sha=hashlib.sha256((root/"review.json").read_bytes()).hexdigest()
            with self.assertRaisesRegex(issuer.Refusal, "INDEPENDENT_REVIEW_SCOPE_OR_HASH_MISMATCH"):
                issuer._approved_review(root, state, "result.json", "review.json", changed_sha)
            (root/"review.json").write_bytes(raw)
            with self.assertRaisesRegex(issuer.Refusal, "INDEPENDENT_REVIEW_HASH_MISMATCH"):
                issuer._approved_review(root, state, "result.json", "review.json", "0" * 64)
            template["reviewer"] = " "
            (root / "review.json").write_bytes(issuer._json_bytes(template))
            bad_sha = hashlib.sha256((root / "review.json").read_bytes()).hexdigest()
            with self.assertRaisesRegex(issuer.Refusal, "INDEPENDENT_REVIEWER_ID_REQUIRED"):
                issuer._approved_review(root, state, "result.json", "review.json", bad_sha)

    def test_receipt_uses_verified_identity_and_never_admits_campaign(self):
        state = {
            "contract_id": "contract", "covered_scope": ["scope"],
            "artifact_identity": {"source_freeze_sha256": "f" * 64, "build_manifest_sha256": "b" * 64,
                                  "worker_package_sha256": "w" * 64, "telemetry_layer_sha256": "l" * 64},
            "binary_identity": {"telemetry_extension": {"sha256": "e" * 64}, "bootstrap": {"sha256": "s" * 64},
                                "telemetry_limit_launcher": {"sha256": "x" * 64}},
            "identity": {"remote_trace_memory_identity": issuer.EXPECTED_IDENTITY},
            "build": {"extension_sha256": "e" * 64, "bootstrap_sha256": "s" * 64,
                      "launcher_sha256": "x" * 64, "launcher_rlimit_as_bytes": 40 * 1024**2,
                      "extension_payload_install_path": "/opt/granular-telemetry/telemetry-extension",
                      "extension_build_profile": {"profile": "release"},
                      "bootstrap_build_profile": {"profile": "release"}, "extension_profile_override": "override"},
            "evidence": [{"path": "evidence/report.json", "bytes": 1, "sha256": "r" * 64}],
            "candidate_path": "candidate.json", "candidate_sha256": "c" * 64,
            "validation_result_sha256": "z" * 64, "validator_path": "validator.py", "validator_sha256": "v" * 64,
            "issuer_path": "issuer.py", "issuer_sha256": "i" * 64,
        }
        receipt = issuer._receipt(state, {"reviewer": "reviewer"}, "review.json", "q" * 64)
        self.assertEqual(receipt["outcome"], "PASS")
        self.assertEqual(receipt["qualification_stage"], "LOCAL_PINNED_X86_READINESS")
        self.assertEqual(receipt["remote_trace_memory_identity"], issuer.EXPECTED_IDENTITY)
        self.assertIs(receipt["main_campaign_admitted"], False)
        self.assertEqual(receipt["evidence"], state["evidence"])
        self.assertEqual(receipt["candidate_validation"]["issuer_path"], "issuer.py")
        self.assertEqual(receipt["candidate_validation"]["issuer_sha256"], "i" * 64)

    def _issue_root(self, temp):
        root=Path(temp)
        (root/"evidence/locks").mkdir(parents=True)
        (root/"evidence/qualification").mkdir(parents=True)
        (root/"config").mkdir(parents=True)
        (root/"config/campaign.json").write_text("{}")
        (root/"config/telemetry-allocation-contract-v2.json").write_text("{}")
        issuer_rel=issuer.HERE.resolve().relative_to(issuer.ROOT.resolve()).as_posix()
        (root/issuer_rel).mkdir(parents=True)
        canonical=root/issuer.CANONICAL_REL
        canonical.write_bytes(b'{"old":"canonical"}\n')
        return root,issuer_rel,canonical

    def _issue_state(self, canonical):
        raw=canonical.read_bytes()
        return {
            "canonical_precondition_sha256":hashlib.sha256(raw).hexdigest(),
            "candidate_sha256":"c"*64,
            "validation_result_sha256":"v"*64,
            "candidate_path":"candidate.json",
        }

    def _run_issue(self, root, issuer_rel, canonical, guard):
        state=self._issue_state(canonical)
        fake_campaign=types.SimpleNamespace(
            telemetry_resource_contract=lambda _config,_root:guard(_root,{"stage":"postreplace"}),
            require_telemetry_allocation_qualification=lambda _root,_alloc:None)
        with patch.object(issuer,"validated_state",return_value=state), \
             patch.object(issuer,"_approved_review",return_value={"reviewer":"root"}), \
             patch.object(issuer,"_receipt",return_value={"outcome":"PASS","main_campaign_admitted":False}), \
             patch.object(issuer,"_validate_production",side_effect=guard), \
             patch.dict(sys.modules,{"campaign":fake_campaign}):
            return issuer.issue(root,"candidate.json","result.json","review.json","r"*64,
                                issuer_rel+"/issuance-run")

    def test_issue_precheck_rejection_leaves_canonical_history_and_action_untouched(self):
        with tempfile.TemporaryDirectory() as td:
            root,issuer_rel,canonical=self._issue_root(td)
            old=canonical.read_bytes()
            def reject(_root,_receipt):
                raise RuntimeError("synthetic precheck refusal")
            with self.assertRaisesRegex(RuntimeError,"synthetic precheck refusal"):
                self._run_issue(root,issuer_rel,canonical,reject)
            self.assertEqual(canonical.read_bytes(),old)
            self.assertFalse((root/issuer.HISTORY_REL).exists())
            self.assertFalse((root/issuer_rel/"issuance-run").exists())

    def test_issue_success_preserves_exact_old_canonical_and_completes(self):
        with tempfile.TemporaryDirectory() as td:
            root,issuer_rel,canonical=self._issue_root(td)
            old=canonical.read_bytes()
            result=self._run_issue(root,issuer_rel,canonical,lambda _root,_receipt:None)
            old_sha=hashlib.sha256(old).hexdigest()
            history=root/issuer.HISTORY_REL/f"telemetry-allocation-x86.{old_sha}.json"
            self.assertEqual(history.read_bytes(),old)
            self.assertEqual(result["status"],"LOCAL_PINNED_X86_QUALIFICATION_ISSUED_NOT_CAMPAIGN_ADMISSION")
            self.assertFalse(result["main_campaign_admitted"])
            self.assertNotEqual(canonical.read_bytes(),old)
            action=root/issuer_rel/"issuance-run"
            self.assertTrue((action/"issuance-started.json").is_file())
            self.assertTrue((action/"issuance-complete.json").is_file())

    def test_issue_postreplace_guard_rejection_restores_exact_old_bytes(self):
        with tempfile.TemporaryDirectory() as td:
            root,issuer_rel,canonical=self._issue_root(td)
            old=canonical.read_bytes()
            calls=[]
            def reject_after_replace(_root,_receipt):
                calls.append(1)
                if len(calls)==2:
                    raise RuntimeError("synthetic postreplace rejection")
            result=self._run_issue(root,issuer_rel,canonical,reject_after_replace)
            old_sha=hashlib.sha256(old).hexdigest()
            history=root/issuer.HISTORY_REL/f"telemetry-allocation-x86.{old_sha}.json"
            action=root/issuer_rel/"issuance-run"
            self.assertEqual(result["status"],"ROLLED_BACK_AFTER_VALIDATOR_REJECTION")
            self.assertEqual(canonical.read_bytes(),old)
            self.assertEqual(history.read_bytes(),old)
            self.assertTrue((action/"rollback-receipt.json").is_file())
            self.assertFalse((action/"issuance-complete.json").exists())

    def test_v3_pins_current_candidate_validator_path(self):
        expected = "evidence/qualification/filesystem-device-rebind-v1/current-local-candidate-v3/validate_candidate.py"
        self.assertEqual(issuer.VALIDATOR_REL, expected)
        self.assertEqual(issuer.PINNED_VALIDATOR_REL, expected)
        with patch.object(issuer, "VALIDATOR_REL", "evidence/qualification/repaired-instrument-linux-admission-v1/current-local-candidate-v1/validate_candidate.py"):
            with self.assertRaisesRegex(issuer.Refusal, "CANDIDATE_VALIDATOR_PATH_PIN_MISMATCH"):
                issuer._load_validator(issuer.ROOT)

    def test_v2_independent_review_cannot_authorize_v3(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "result.json").write_text('{"candidate_status":"READY_FOR_INDEPENDENT_REVIEW_NOT_ISSUED"}\n')
            state = {
                "candidate_path": "candidate.json", "candidate_sha256": "c" * 64,
                "validation_result_sha256": hashlib.sha256((root / "result.json").read_bytes()).hexdigest(),
                "validation_result": {"candidate_status": "READY_FOR_INDEPENDENT_REVIEW_NOT_ISSUED"},
                "validator_path": issuer.VALIDATOR_REL, "validator_sha256": "v" * 64,
                "issuer_path": issuer.ISSUER_REL, "issuer_sha256": "i" * 64,
                "artifact_identity": {"source_freeze_sha256": "f" * 64, "build_manifest_sha256": "b" * 64,
                                      "worker_package_sha256": "w" * 64, "telemetry_layer_sha256": "l" * 64},
                "binary_identity": {"telemetry_extension": {"sha256": "e" * 64}, "bootstrap": {"sha256": "s" * 64},
                                    "telemetry_limit_launcher": {"sha256": "x" * 64}},
                "canonical_precondition_sha256": "p" * 64, "canonical_precondition_bytes": 4,
                "contract_id": "contract", "covered_scope": ["scope"],
            }
            template = issuer._review_template(state, "result.json")
            self.assertEqual(template["schema"], "local-pinned-x86-qualification-independent-review-v3")
            self.assertEqual(template["status"], "PENDING_ROOT_REVIEW_V3")
            template.update(schema="local-pinned-x86-qualification-independent-review-v2", status="APPROVED_V2", reviewer="root")
            raw = issuer._json_bytes(template)
            (root / "review.json").write_bytes(raw)
            with self.assertRaisesRegex(issuer.Refusal, "INDEPENDENT_REVIEW_SCOPE_OR_HASH_MISMATCH"):
                issuer._approved_review(root, state, "result.json", "review.json", hashlib.sha256(raw).hexdigest())

    def test_cli_help_names_only_review_and_issue_phases(self):
        import subprocess
        result = subprocess.run([sys.executable, "-B", str(SCRIPT), "--help"], capture_output=True, text=True, check=True)
        self.assertIn("--prepare-review", result.stdout)
        self.assertIn("--issue", result.stdout)
        self.assertNotIn("--deploy", result.stdout)

    def test_write_new_does_not_replace_existing_bytes(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "receipt.json"
            path.write_bytes(b"old")
            with self.assertRaises(FileExistsError):
                issuer._write_new(path, b"new")
            self.assertEqual(path.read_bytes(), b"old")


if __name__ == "__main__":
    unittest.main()
