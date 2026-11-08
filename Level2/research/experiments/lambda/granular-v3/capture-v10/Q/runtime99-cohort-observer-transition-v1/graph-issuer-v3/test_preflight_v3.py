from __future__ import annotations

import hashlib
import importlib.util
import io
import tarfile
import tempfile
import unittest
from pathlib import Path


HERE = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location("cohort_observer_preflight_v3", HERE / "preflight_v3.py")
assert SPEC and SPEC.loader
preflight = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(preflight)


def member(name: str, body: bytes, mode: int = 0o644) -> dict:
    return {"archive_member": name, "bytes": len(body),
            "sha256": hashlib.sha256(body).hexdigest(), "mode": mode,
            "verified": True}


def archive(path: Path, rows: list[tuple[str, bytes, int]]) -> None:
    with tarfile.open(path, "w:gz") as tar:
        for name, body, mode in rows:
            info = tarfile.TarInfo(name)
            info.size = len(body)
            info.mode = mode
            tar.addfile(info, io.BytesIO(body))


class ArchiveMemberReplayTests(unittest.TestCase):
    def test_exact_local_and_remote_member_audits_pass(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bundle.tar.gz"
            rows = [("source/a.py", b"a", 0o644), ("lineage/v8.tar.gz", b"v8", 0o600)]
            archive(path, rows)
            audit = {"members": [member(n, b, m) for n, b, m in rows]}
            self.assertEqual(preflight._verify_archive_members(path, audit, audit)["member_count"], 2)

    def test_remote_audit_must_match_local_audit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bundle.tar.gz"
            archive(path, [("a", b"body", 0o644)])
            local = {"members": [member("a", b"body")]}
            remote = {"members": [member("a", b"other")]}
            with self.assertRaisesRegex(preflight.PreflightError, "ARCHIVE_LOCAL_REMOTE_MEMBER_AUDIT_MISMATCH"):
                preflight._verify_archive_members(path, local, remote)

    def test_archive_content_drift_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bundle.tar.gz"
            archive(path, [("a", b"actual", 0o644)])
            audit = {"members": [member("a", b"expected")]}
            with self.assertRaisesRegex(preflight.PreflightError, "ARCHIVE_MEMBER_CONTENT_MISMATCH:a"):
                preflight._verify_archive_members(path, audit, audit)

    def test_nonregular_or_unsafe_audit_member_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bundle.tar.gz"
            archive(path, [("../escape", b"x", 0o644)])
            audit = {"members": [member("../escape", b"x")]}
            with self.assertRaisesRegex(preflight.PreflightError, "ARCHIVE_MEMBER_NAME"):
                preflight._verify_archive_members(path, audit, audit)


class CohortObserverContractTests(unittest.TestCase):
    def test_campaign_review_uses_actual_candidate_ref_shape(self) -> None:
        source = {"path": "Q/campaign.py", "bytes": 17, "sha256": "a" * 64}
        review = {
            "status": "SOURCE_REVIEWED_FOR_MERGED_OFFLINE_QUALIFICATION_NOT_ADMISSION",
            "candidate_ref": source,
            "installation": False,
            "gate_written": False,
            "deployment_or_dispatch_authorized": False,
        }
        preflight._validate_component_review("campaign_candidate_ref", source, review)
        for key in ("installation", "gate_written", "deployment_or_dispatch_authorized"):
            drifted = dict(review, **{key: True})
            with self.subTest(key=key), self.assertRaises(preflight.PreflightError):
                preflight._validate_component_review("campaign_candidate_ref", source, drifted)

    def test_campaign_review_rejects_stale_hash_only_binding(self) -> None:
        source = {"path": "Q/campaign.py", "bytes": 17, "sha256": "a" * 64}
        review = {
            "status": "SOURCE_REVIEWED_FOR_MERGED_OFFLINE_QUALIFICATION_NOT_ADMISSION",
            "candidate_sha256": source["sha256"],
            "installation": False,
            "gate_written": False,
            "deployment_or_dispatch_authorized": False,
        }
        with self.assertRaisesRegex(preflight.PreflightError, "COMPONENT_REVIEW_CANDIDATE_REF"):
            preflight._validate_component_review("campaign_candidate_ref", source, review)

    def test_platform_review_retains_its_actual_hash_binding_shape(self) -> None:
        source = {"path": "evidence/platform.py", "bytes": 19, "sha256": "b" * 64}
        review = {
            "status": "ISOLATED_SCOPE_CANDIDATE_REVIEWED_FOR_INTEGRATION_NOT_ADMISSION",
            "candidate_sha256": source["sha256"],
            "installation": False,
            "cloud_or_worker_calls": False,
            "gate_written": False,
        }
        preflight._validate_component_review("platform_logs_candidate_ref", source, review)
        with self.assertRaisesRegex(preflight.PreflightError, "COMPONENT_REVIEW_STATE"):
            preflight._validate_component_review(
                "platform_logs_candidate_ref", source, dict(review, campaign_admission=True))
        with self.assertRaisesRegex(preflight.PreflightError, "COMPONENT_REVIEW_CANDIDATE_SHA"):
            preflight._validate_component_review(
                "platform_logs_candidate_ref", source, dict(review, candidate_sha256="c" * 64))

    def test_publication_transition_uses_actual_wrapper_around_strict_binding(self) -> None:
        freeze = {"path": "freeze.json", "bytes": 2, "sha256": "d" * 64}
        build = {"path": "build.json", "bytes": 2, "sha256": "e" * 64}
        binding = {"successor": {"source_freeze_sha256": freeze["sha256"],
                                  "build_manifest_sha256": build["sha256"]}}
        wrapper = {
            "status": "QUALIFIED_NATIVE_RUNTIME99_CONTROLLER_SOURCE_TRANSITION",
            "binding": binding,
            "campaign_admission": False,
            "deployment_authorized": False,
            "scientific_qualification_reuse": False,
        }
        preflight._validate_publication_transition(wrapper, binding, freeze, build)
        with self.assertRaisesRegex(preflight.PreflightError, "PUBLISH_FREEZE_BUILD_BINDING"):
            preflight._validate_publication_transition(binding, binding, freeze, build)
        with self.assertRaisesRegex(preflight.PreflightError, "PUBLISH_FREEZE_BUILD_BINDING"):
            preflight._validate_publication_transition(
                dict(wrapper, binding={"successor": {"source_freeze_sha256": "f" * 64,
                                                      "build_manifest_sha256": build["sha256"]}}),
                binding, freeze, build)

    def test_publication_uses_v8_predecessor_closure_and_not_v9_output_closure(self) -> None:
        closure = {
            "schema": "runtime99-source-package-v8-remote-closure-candidate-v1",
            "status": "V8_SOURCE_PACKAGE_AND_SIX_OBJECTS_FULL_GET_VERIFIED_NOT_FULL_QUALIFICATION",
            "source_freeze_sha256": preflight.CONTROLLER["source_freeze_ref"]["sha256"],
            "build_manifest_sha256": preflight.CONTROLLER["build_manifest_ref"]["sha256"],
        }
        result = {"predecessor_closure_ref": preflight.V8_CLOSURE}
        preflight._validate_publication_predecessor(result, preflight.V8_CLOSURE, closure)
        wrong = {"path": "Q/new-v9-closure.json", "bytes": 2, "sha256": "a" * 64}
        with self.assertRaisesRegex(preflight.PreflightError, "PUBLISH_V8_PREDECESSOR_CLOSURE_BINDING"):
            preflight._validate_publication_predecessor(
                {"predecessor_closure_ref": wrong}, wrong, closure)

    def test_cap_bootstrap_is_a_required_distinct_future_ref(self) -> None:
        self.assertIn("cap_bootstrap_candidate_ref", preflight.FUTURE_REF_KEYS)
        refs = {key: {"path": path, "bytes": 1, "sha256": "0" * 64}
                for key, path in preflight.EXACT_ORIGINS.items()}
        preflight.check_exact_origins(refs)
        refs["cap_bootstrap_candidate_ref"]["path"] = "evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1/candidate-v5.json"
        with self.assertRaisesRegex(preflight.PreflightError, "REF_ORIGIN:cap_bootstrap_candidate_ref"):
            preflight.check_exact_origins(refs)

    def test_v8_closure_pin_is_the_package_closure_not_composite_v6(self) -> None:
        self.assertEqual(preflight.V8_CLOSURE["bytes"], 64984)
        self.assertEqual(preflight.V8_CLOSURE["sha256"],
                         "416fb627863202a8e40e0427d0d8b999d14a3fd6179d70a80b34263098188b62")
        self.assertIn("package-v8-preservation-candidate/remote-closure-v8-candidate.json",
                      preflight.V8_CLOSURE["path"])


if __name__ == "__main__":
    unittest.main()


class Stage8OriginAndT01ArchiveBindingTests(unittest.TestCase):
    def test_stage8_contract_and_v9_writer_origins_are_exact(self) -> None:
        contract = preflight.EXACT_ORIGINS["source_contract_ref"]
        self.assertEqual(contract,
            "Q/runtime99-cohort-observer-transition-v1/source-contract-candidate-v8/source-contract-candidate-v1.json")
        self.assertEqual(preflight.TEST_REF_ORIGIN_PREFIX,
            "Q/runtime99-cohort-observer-transition-v1/source-contract-candidate-v8/")
        self.assertEqual(preflight.EXACT_ORIGINS["metadata_publisher_source_ref"],
            "Q/runtime99-cohort-observer-transition-v1/metadata-publisher-v2/publish_runtime99_build_rekey_v8_candidate.py")
        self.assertEqual(preflight.EXACT_ORIGINS["metadata_publisher_input_manifest_ref"],
            "Q/runtime99-cohort-observer-transition-v1/metadata-publisher-v2/actual-input-refs-v1.json")
        self.assertEqual(preflight.EXACT_ORIGINS["metadata_publisher_root_review_ref"],
            "Q/runtime99-cohort-observer-transition-v1/metadata-publisher-v2/root-publication-review-v1.json")
        self.assertEqual(preflight.EXACT_ORIGINS["metadata_preflight_result_ref"],
            "Q/runtime99-cohort-observer-transition-v1/metadata-publisher-v2/actual-publication-preflight-result-v2.json")
        self.assertEqual(set(preflight.T01_PRETRANSITION_REFS), {
            "t01_source_freeze_snapshot_ref", "t01_pretransition_snapshot_receipt_ref"})

    def test_actual_t01_pretransition_refs_are_required_as_archive_members(self) -> None:
        cap = Path(__file__).resolve().parents[3]
        refs = preflight.T01_PRETRANSITION_REFS
        package_input = {"refs": refs}
        members = {
            preflight.T01_PRETRANSITION_ARCHIVE_MEMBERS[key]: {
                "bytes": row["bytes"], "sha256": row["sha256"], "verified": True}
            for key, row in refs.items()
        }
        result = preflight._verify_t01_pretransition_package_refs(cap, refs, package_input, members)
        self.assertEqual(result, refs)

    def test_stale_or_missing_t01_proof_rows_refuse(self) -> None:
        cap = Path(__file__).resolve().parents[3]
        refs = preflight.T01_PRETRANSITION_REFS
        wrong = dict(refs)
        wrong["t01_source_freeze_snapshot_ref"] = dict(refs["t01_source_freeze_snapshot_ref"], sha256="0" * 64)
        members = {
            preflight.T01_PRETRANSITION_ARCHIVE_MEMBERS[key]: {
                "bytes": row["bytes"], "sha256": row["sha256"], "verified": True}
            for key, row in refs.items()
        }
        with self.assertRaisesRegex(preflight.PreflightError, "FIXED_REF_CHANGED:t01_source_freeze_snapshot_ref"):
            preflight._verify_t01_pretransition_package_refs(cap, wrong, {"refs": refs}, members)
        members.pop(preflight.T01_PRETRANSITION_ARCHIVE_MEMBERS["t01_pretransition_snapshot_receipt_ref"])
        with self.assertRaisesRegex(preflight.PreflightError, "T01_PACKAGE_ARCHIVE_MEMBER:t01_pretransition_snapshot_receipt_ref"):
            preflight._verify_t01_pretransition_package_refs(cap, refs, {"refs": refs}, members)
