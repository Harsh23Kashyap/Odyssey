import hashlib
import importlib.util
import tempfile
import unittest
from types import SimpleNamespace
from pathlib import Path

SCRIPT = Path(__file__).with_name("install_root_source_review_v3.py")
SPEC = importlib.util.spec_from_file_location("install_root_source_review_v3", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class SourceReviewInstallerV3Tests(unittest.TestCase):
    def test_manifest_envelope_requires_v2_root_review_and_false_authority(self):
        valid = {
            "schema": "runtime99-v24-postfreeze-packet-input-v2",
            "status": "ROOT_REVIEWED_RUNTIME99_V24_POSTFREEZE_PACKET_INPUTS_V2",
            "reviewed_by": "root",
            "campaign_id": "lambda-granular-v3-capture-r10",
            "campaign_admission": False,
            "deployment_authorized": False,
            "dispatch_authorized": False,
            "query_invoked": False,
            "campaign_source_ref": {}, "public_gate_refs": {},
            "preflight_ref": {}, "preflight_derivation_ref": {},
            "staged_manifest_ref": {}, "source_contract_ref": {},
            "successor_freeze_ref": {}, "runtime_continuity": {}, "packet_helper_ref": {},
        }
        MODULE.validate_manifest_envelope(valid)
        for field, value in (("campaign_admission", True), ("dispatch_authorized", True)):
            changed = dict(valid)
            changed[field] = value
            with self.subTest(field=field), self.assertRaisesRegex(MODULE.Refusal, "MANIFEST_AUTHORITY_FLAGS"):
                MODULE.validate_manifest_envelope(changed)
        changed = dict(valid)
        changed["status"] = "UNREVIEWED"
        with self.assertRaisesRegex(MODULE.Refusal, "MANIFEST_REVIEW_STATE"):
            MODULE.validate_manifest_envelope(changed)

    def test_under_lock_ref_recheck_rejects_content_drift(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            target = root / "evidence.json"
            target.write_bytes(b'{"state":"pinned"}\n')
            raw = target.read_bytes()
            ref = {"path": "evidence.json", "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}
            MODULE.recheck_refs(root, {"manifest": ref})
            target.write_bytes(b'{"state":"changed"}\n')
            with self.assertRaisesRegex(MODULE.Refusal, "LOCK_TIME_REF_DRIFT:manifest"):
                MODULE.recheck_refs(root, {"manifest": ref})

    def test_bad_ref_is_rejected_without_following_symlink(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            target = root / "outside.json"
            target.write_text("{}")
            link = root / "link.json"
            link.symlink_to(target)
            raw = target.read_bytes()
            ref = {"path": "link.json", "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}
            with self.assertRaisesRegex(MODULE.Refusal, "REF_FILE_TYPE"):
                MODULE.read_ref(root, ref)

    def test_candidate_build_must_be_exact_pinned_native_rekey(self):
        gate = SimpleNamespace(RUNTIME99_PATCH_ALLOWLIST={"python/campaign.py"},
                               RUNTIME99_SOURCE_AUTHORITY_SHA256="a" * 64)
        freeze = {"path": "evidence/source/freeze.json", "bytes": 10, "sha256": "b" * 64}
        build_ref = {"path": "Q/build.json", "bytes": 20, "sha256": "c" * 64}
        contract_ref = {"path": "Q/contract.json", "bytes": 30, "sha256": "d" * 64}
        parent = {"source_freeze_sha256": "e" * 64, "previous_build_manifest_sha256": "f" * 64,
                  "bootstrap_sha256": "1" * 64, "package_sha256": "2" * 64,
                  "telemetry_layer_sha256": "3" * 64, "architecture": "x86_64"}
        runtime_parent = {"source_freeze_sha256": "4" * 64}
        controller_parent = {"source_freeze_ref": {"sha256": "5" * 64}}
        contract = {"source_patch_paths": ["python/campaign.py"],
                    "source_patch_map": {"python/campaign.py": {"after": {"sha256": "6" * 64}}},
                    "parent_runtime": runtime_parent,
                    "controller_source_parent": controller_parent}
        expected_build = dict(parent)
        expected_build["source_freeze_sha256"] = freeze["sha256"]
        expected_build["previous_build_manifest_sha256"] = MODULE.PARENT_BUILD_SHA
        expected_build["controller_transition"] = {"authority_sha256": gate.RUNTIME99_SOURCE_AUTHORITY_SHA256,
                                                      "parent_build_sha256": MODULE.PARENT_BUILD_SHA}
        candidate = {"schema": "runtime99-controller-source-transition-candidate-v2",
                     "status": "RUNTIME99_CONTROLLER_SOURCE_TRANSITION_CANDIDATE_V2_NOT_ADMISSION",
                     "campaign_admission": False, "deployment_authorized": False,
                     "scientific_qualification_reuse": False,
                     "successor_freeze_ref": freeze, "successor_build_ref": build_ref,
                     "source_patch_paths": contract["source_patch_paths"],
                     "source_patch_map": contract["source_patch_map"],
                     "runtime_parent": runtime_parent,
                     "controller_source_parent": controller_parent}
        MODULE.validate_candidate_build(candidate, expected_build, freeze, build_ref, contract, parent, gate)
        corrupted = dict(expected_build)
        corrupted["package_sha256"] = "0" * 64
        with self.assertRaisesRegex(MODULE.Refusal, "BUILD_NOT_EXACT_PARENT_REKEY"):
            MODULE.validate_candidate_build(candidate, corrupted, freeze, build_ref, contract, parent, gate)


if __name__ == "__main__":
    unittest.main()
