from __future__ import annotations

import contextlib
import importlib.util
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
SCRIPT = HERE / "install_graph_pack_v2_candidate.py"
spec = importlib.util.spec_from_file_location("install_graph_pack_v2_candidate_test", SCRIPT)
installer = importlib.util.module_from_spec(spec)
assert spec and spec.loader
spec.loader.exec_module(installer)


def put(root: Path, rel: str, raw: bytes) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(raw)


def copy_pack(root: Path) -> tuple[dict, dict, dict[str, bytes]]:
    pack = ROOT / installer.PACK_REL
    for source in pack.rglob("*"):
        if source.is_file():
            put(root, source.relative_to(ROOT).as_posix(), source.read_bytes())
    shutil.copy2(SCRIPT, root / installer.SCRIPT_REL)
    (root / "python").mkdir(parents=True, exist_ok=True)
    shutil.copy2(ROOT / "python/actions.py", root / "python/actions.py")
    source_descriptor = json.loads((pack / "pack-descriptor-v1.json").read_bytes())
    closure_ref = json.loads((pack / source_descriptor["planned_targets"]["bridge_candidate"]["package_member"].split("/candidate-pack-v2/")[-1]).read_bytes()).get("source_package_closure_ref")
    closure_review = json.loads((pack / source_descriptor["planned_targets"]["bridge_candidate"]["package_member"].split("/candidate-pack-v2/")[-1]).read_bytes()).get("source_package_closure_review_ref")
    for row in (closure_ref, closure_review):
        put(root, row["path"], (ROOT / row["path"]).read_bytes())
    descriptor, before, members = installer.load_package(root)
    before_raw = (root / source_descriptor["beforeimages"][0]["package_member"]).read_bytes()
    put(root, source_descriptor["beforeimages"][0]["path"], before_raw)
    cap_path = source_descriptor["planned_targets"]["cap_candidate"]["canonical_path"]
    put(root, cap_path, before_raw)
    return descriptor, before, members


def make_closure(root: Path, freeze_ref: dict, build_ref: dict) -> tuple[dict, dict]:
    archive = {"path": "s3://reviewed-test/archive.tar.gz", "bytes": 123,
               "sha256": "a" * 64, "object_name": "archive.tar.gz",
               "status": "FULL_GET_SHA256_VERIFIED",
               "get": {"http_status": 200, "body_sha256": "a" * 64,
                       "body_bytes": 123, "content_length": 123, "request_id": "req-archive"}}
    review_path = "Q/test-source-closure/root-review.json"
    review_doc = {
        "schema": "runtime99-source-package-v7-s3-preservation-review-v1",
        "status": "ROOT_APPROVED_RUNTIME99_V7_SOURCE_PACKAGE_S3_PRESERVATION_ONLY",
        "campaign_id": "lambda-granular-v3-capture-r10",
        "source_freeze_sha256": freeze_ref["sha256"],
        "build_manifest_sha256": build_ref["sha256"],
        "approved_object_refs": [{k: archive[k] for k in ("path", "bytes", "sha256", "object_name")}],
        "campaign_admission": False, "deployment_authorized": False,
        "query_invoked": False, "lambda_invoked": False, "reserve_access": False,
    }
    review_raw = installer.canonical(review_doc)
    review_ref = installer.ref(review_path, review_raw)
    review_object = {"path": review_path, "bytes": len(review_raw),
                     "sha256": installer.sha(review_raw), "object_name": "root-review.json",
                     "status": "FULL_GET_SHA256_VERIFIED",
                     "get": {"http_status": 200, "body_sha256": installer.sha(review_raw),
                             "body_bytes": len(review_raw), "content_length": len(review_raw),
                             "request_id": "req-review"}}
    members = [
        {"archive_member": "controls/evidence/source/freeze.json", "bytes": freeze_ref["bytes"],
         "mode": 0o644, "sha256": freeze_ref["sha256"], "verified": True},
        {"archive_member": "controls/evidence/build/manifest.json", "bytes": build_ref["bytes"],
         "mode": 0o644, "sha256": build_ref["sha256"], "verified": True},
    ]
    raw_bytes = sum(row["bytes"] for row in members)
    closure_doc = {
        "schema": "runtime99-source-package-v7-remote-closure-candidate-v1",
        "status": "V7_SOURCE_PACKAGE_FULL_GET_VERIFIED_NOT_FULL_QUALIFICATION",
        "campaign_id": "lambda-granular-v3-capture-r10",
        "source_freeze_sha256": freeze_ref["sha256"],
        "build_manifest_sha256": build_ref["sha256"],
        "root_preservation_review_ref": review_ref,
        "objects": [archive, review_object],
        "members": members,
        "member_count": len(members), "raw_bytes": raw_bytes,
        "source_archive": {"bytes": 123, "sha256": "a" * 64,
                           "full_get_sha256_verified": True, "get_request_id": "req-archive",
                           "member_count": len(members), "raw_bytes": raw_bytes,
                           "member_audit": {"status": "ALL_V7_ARCHIVE_MEMBERS_VERIFIED",
                                            "member_count": len(members), "raw_bytes": raw_bytes,
                                            "members": members}},
        "full_qualification_claim": False,
        "campaign_admission": False, "deployment_authorized": False,
        "query_invoked": False, "lambda_invoked": False, "reserve_access": False,
    }
    closure_raw = installer.canonical(closure_doc)
    closure_path = "Q/test-source-closure/closure.json"
    put(root, review_path, review_raw)
    put(root, closure_path, closure_raw)
    return installer.ref(closure_path, closure_raw), review_ref


def make_decision(root: Path, descriptor: dict, before: dict, members: dict[str, bytes]) -> tuple[str, str]:
    bridge_row = descriptor["planned_targets"]["bridge_candidate"]
    bridge = json.loads(members[bridge_row["package_member"]])
    freeze_ref = bridge["successor_freeze_ref"]
    build_ref = bridge["successor_build_ref"]
    put(root, freeze_ref["path"], (ROOT / freeze_ref["path"]).read_bytes())
    put(root, build_ref["path"], (ROOT / build_ref["path"]).read_bytes())
    put(root, "evidence/source/freeze.json", (ROOT / "evidence/source/freeze.json").read_bytes())
    put(root, "evidence/build/manifest.json", (ROOT / "evidence/build/manifest.json").read_bytes())
    closure_ref, review_ref = make_closure(root, freeze_ref, build_ref)
    desc_path = installer.PACK_REL + "/pack-descriptor-v1.json"
    decision_path = "Q/test-install-decision/decision.json"
    decision = {
        "schema": installer.DECISION_SCHEMA,
        "status": installer.DECISION_STATUS,
        "mode": "LOCAL_CANONICAL_GRAPH_INSTALL_ONLY",
        "campaign_id": "lambda-granular-v3-capture-r10",
        "reviewed_by": "root",
        "reviewed_utc": "2026-11-07T00:00:00+00:00",
        "descriptor_ref": installer.ref(desc_path, (root / desc_path).read_bytes()),
        "installer_ref": installer.ref(installer.SCRIPT_REL, SCRIPT.read_bytes()),
        "planned_targets": descriptor["planned_targets"],
        "bootstrap_beforeimage_ref": {k: before[k] for k in ("path", "bytes", "sha256")},
        "successor_source_freeze_ref": freeze_ref,
        "successor_build_ref": build_ref,
        "successor_archive_closure_ref": closure_ref,
        "successor_archive_root_review_ref": review_ref,
        "successor_archive_binding": {
            "closure_ref": closure_ref, "root_review_ref": review_ref,
            "closure_status": "V7_SOURCE_PACKAGE_FULL_GET_VERIFIED_NOT_FULL_QUALIFICATION",
            "root_review_status": "ROOT_APPROVED_RUNTIME99_V7_SOURCE_PACKAGE_S3_PRESERVATION_ONLY",
        },
        "authority": {"canonical_graph_install": True, "campaign_admission": False,
                      "deployment_authorized": False, "cloud_calls": False,
                      "lambda_invoked": False, "query_invoked": False, "reserve_access": False},
    }
    raw = installer.canonical(decision)
    put(root, decision_path, raw)
    return decision_path, installer.sha(raw)


class CandidatePackInstallerTests(unittest.TestCase):
    def test_actual_pack_read_only_preflight_and_predecessor_v6_label(self):
        descriptor, before, members = installer.load_package(ROOT)
        self.assertEqual(len(descriptor["planned_targets"]), 6)
        self.assertEqual(len(members), 7)
        self.assertEqual(before["sha256"], "7fdfe677edbb9e390b76d718eda790fd427cb364516c8a7eee0f52ce0b0f7525")
        with contextlib.redirect_stdout(__import__("io").StringIO()):
            self.assertEqual(installer.main(["--root", str(ROOT)]), 0)

    def test_predecessor_v6_closure_cannot_satisfy_successor_binding(self):
        v6 = ROOT / "Q/runtime99-source-delta-v1/composite-remote-closure-v7-candidate.json"
        review = ROOT / "Q/runtime99-source-delta-v1/package-v6-preservation-candidate/root-s3-preservation-review-v6.json"
        closure_ref = installer.ref(str(v6.relative_to(ROOT)), v6.read_bytes())
        review_ref = installer.ref(str(review.relative_to(ROOT)), review.read_bytes())
        with self.assertRaisesRegex(installer.Refusal, "SUCCESSOR_CLOSURE_SOURCE_BUILD_BINDING"):
            installer._validate_successor_closure(ROOT, closure_ref, review_ref,
                                                  installer.SUCCESSOR_FREEZE_SHA,
                                                  installer.SUCCESSOR_BUILD_SHA)

    def test_full_successor_archive_review_and_install_transaction_in_temp_root(self):
        with tempfile.TemporaryDirectory(prefix="graph-pack-v2-install-test-") as temp:
            root = Path(temp)
            descriptor, before, members = copy_pack(root)
            decision_path, decision_sha = make_decision(root, descriptor, before, members)
            checked = installer.validate_review_decision(root, decision_path, decision_sha,
                                                         descriptor, before, members)
            self.assertEqual(checked["successor_freeze_ref"]["sha256"], installer.SUCCESSOR_FREEZE_SHA)
            self.assertEqual(checked["successor_build_ref"]["sha256"], installer.SUCCESSOR_BUILD_SHA)
            with patch.object(installer, "run_production_validators",
                              return_value={"synthetic_test_validator": "PASS"}):
                result = installer.install(root, decision_path, decision_sha)
            self.assertEqual(result["status"],
                             "LOCAL_GRAPH_INSTALLED_AND_PRODUCTION_VALIDATORS_PASSED_NOT_ADMISSION")
            self.assertEqual(len(result["written_refs"]), 6)
            self.assertEqual(result["production_validation"]["synthetic_test_validator"], "PASS")
            for name, target in descriptor["planned_targets"].items():
                self.assertEqual(installer.read_bytes(root, target["canonical_path"]),
                                 members[target["package_member"]])
            history = root / result["history_ref"]["path"]
            self.assertEqual(history.read_bytes(),
                             (root / "Q/runtime99-v8-controller-transition-v1/graph-issuer/candidate-pack-v2/beforeimages/bootstrap-cap-candidate-v5.json").read_bytes())
            run_dir = root / "Q/runtime99-v8-controller-transition-v1/graph-issuer/install-runs-v1" / result["run_id"]
            self.assertTrue(all((run_dir / f"write-{i:02d}-intent.json").is_file()
                                and (run_dir / f"write-{i:02d}-terminal.json").is_file()
                                for i in range(1, 7)))

    def test_modified_member_and_authority_flags_refuse(self):
        with tempfile.TemporaryDirectory(prefix="graph-pack-v2-refusal-test-") as temp:
            root = Path(temp)
            descriptor, before, members = copy_pack(root)
            target = descriptor["planned_targets"]["bridge_candidate"]["package_member"]
            put(root, target, b"{}\n")
            with self.assertRaisesRegex(installer.Refusal, "PACK_TARGET_HASH:bridge_candidate"):
                installer.load_package(root)


if __name__ == "__main__":
    unittest.main()
