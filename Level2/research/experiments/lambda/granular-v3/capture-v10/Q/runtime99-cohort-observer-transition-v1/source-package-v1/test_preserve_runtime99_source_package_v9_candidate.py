from __future__ import annotations

import hashlib
import importlib.util
import io
import json
import tarfile
import tempfile
import unittest
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent


def load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


uploader = load("v9_uploader_tested_bytes", HERE / "preserve_runtime99_source_package_v9_candidate.py")
finalizer = load("v9_finalizer_tested_bytes", HERE / "finalize_runtime99_source_package_v9_candidate.py")


def canonical(value):
    return (json.dumps(value, sort_keys=True, indent=2) + "\n").encode()


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


class V9PreservationTests(unittest.TestCase):
    def make_local_package(self, root: Path):
        (root / uploader.DIR).mkdir(parents=True)
        (root / uploader.UPLOADER_REL).write_bytes(b"exact uploader source bytes")
        (root / (uploader.DIR + "/prepare_runtime99_source_package_v9_candidate.py")).write_bytes(b"package writer")
        payload = b"bounded synthetic member"
        member = "controls/test-member.bin"
        tar_io = io.BytesIO()
        with tarfile.open(fileobj=tar_io, mode="w", format=tarfile.USTAR_FORMAT) as tf:
            info = tarfile.TarInfo(member)
            info.size = len(payload)
            info.mode = 0o644
            info.mtime = 0
            tf.addfile(info, io.BytesIO(payload))
        import gzip
        archive = gzip.compress(tar_io.getvalue(), compresslevel=9, mtime=0)
        (root / uploader.ARCHIVE_REL).write_bytes(archive)
        archive_ref = {"path": uploader.ARCHIVE_REL, "bytes": len(archive), "sha256": sha(archive)}
        manifest = {"schema": "runtime99-source-delta-v9-manifest-v1",
            "status": "LOCAL_ONLY_UNPUBLISHED_CANDIDATE_NOT_ADMISSION", "campaign_id": uploader.CAMPAIGN,
            "schema_version": 9, "archive": archive_ref, "input_manifest_ref": None,
            "successor_source_freeze_ref": {"path": "evidence/source/freeze.json", "bytes": 1, "sha256": "a"*64},
            "successor_build_candidate_ref": {"path": "evidence/build/manifest.json", "bytes": 1, "sha256": "b"*64},
            "native_artifact_refs": [], "member_count": 1, "raw_bytes": len(payload),
            "local_audit_sha256": "", "campaign_admission": False, "deployment_authorized": False,
            "dispatch_authorized": False, "query_invoked": False, "reserve_access": False,
            "full_qualification_claim": False}
        audit = {"schema": "runtime99-source-delta-v9-local-audit-v1",
            "status": "ALL_V9_ARCHIVE_MEMBERS_HASHED_MODE_AND_TYPE_VERIFIED", "archive": archive_ref,
            "member_count": 1, "raw_bytes": len(payload), "members": [{"archive_member": member,
            "bytes": len(payload), "mode": 0o644, "sha256": sha(payload), "kind": "fixture", "verified": True}]}
        input_doc = {"schema": "runtime99-source-delta-v9-input-manifest-v1",
            "status": "ROOT_REVIEWED_SOURCE_PACKAGE_INPUTS_V9_NOT_ADMISSION", "reviewed_by": "root",
            "campaign_id": uploader.CAMPAIGN, "additional_evidence_refs": [], "campaign_admission": False,
            "deployment_authorized": False, "query_invoked": False, "reserve_opened": False}
        # Keep a one-member fixture focused on uploader object-plan semantics; local
        # verifier's five-native check is exercised by production writer validation.
        input_raw = canonical(input_doc)
        input_ref = {"path": uploader.INPUT_REL, "bytes": len(input_raw), "sha256": sha(input_raw)}
        manifest["input_manifest_ref"] = input_ref
        audit_raw = canonical(audit)
        manifest["local_audit_sha256"] = sha(audit_raw)
        manifest_raw = canonical(manifest)
        descriptor = {"schema": "runtime99-source-delta-v9-descriptor-v1",
            "status": "LOCAL_ONLY_UNPUBLISHED_CANDIDATE_NOT_ADMISSION", "archive": archive_ref,
            "manifest": {"path": Path(uploader.MANIFEST_REL).name, "bytes": len(manifest_raw), "sha256": sha(manifest_raw)},
            "local_audit": {"path": Path(uploader.AUDIT_REL).name, "bytes": len(audit_raw), "sha256": sha(audit_raw)}}
        (root / uploader.INPUT_REL).write_bytes(input_raw)
        (root / uploader.AUDIT_REL).write_bytes(audit_raw)
        (root / uploader.MANIFEST_REL).write_bytes(manifest_raw)
        (root / uploader.DESCRIPTOR_REL).write_bytes(canonical(descriptor))
        return archive_ref

    def make_review(self, root: Path, archive_ref):
        refs = []
        for path, cap in ((uploader.ARCHIVE_REL, uploader.MAX_ARCHIVE),
                          (uploader.MANIFEST_REL, uploader.MAX_JSON), (uploader.AUDIT_REL, uploader.MAX_JSON),
                          (uploader.DESCRIPTOR_REL, uploader.MAX_JSON), (uploader.UPLOADER_REL, uploader.MAX_UPLOADER)):
            body = (root / path).read_bytes()
            refs.append({"path": path, "object_name": Path(path).name, "bytes": len(body), "sha256": sha(body)})
        suffix = str(uuid.uuid4())
        total = sum(row["bytes"] for row in refs)
        pricing = {"schema": "configured-s3-pricing-assumptions-v1", "version": "fixture-v1",
            "currency": "USD", "basis": "configured-estimate-not-live-quote",
            "put_usd_per_1000": 0.01, "get_usd_per_1000": 0.01,
            "storage_usd_per_gib_month": 0.02, "storage_period_days": 1}
        estimate = (5 * pricing["put_usd_per_1000"] + 5 * pricing["get_usd_per_1000"]) / 1000
        estimate += (total / (1024 ** 3)) * (pricing["storage_period_days"] / 30) * pricing["storage_usd_per_gib_month"]
        cost = {"schema": "runtime99-source-package-v9-preservation-cost-forecast-v1",
            "status": "BOUNDED_FIVE_OBJECT_PRESERVATION_COST_FORECAST", "currency": "USD",
            "object_count": 5, "max_archive_bytes": uploader.MAX_ARCHIVE,
            "max_total_object_bytes": uploader.MAX_TOTAL_BYTES, "estimated_cost_usd": estimate,
            "max_estimated_cost_usd": 0.01, "pricing_assumptions": pricing,
            "planned_objects": refs, "total_object_bytes": total,
            "request_counts": {"conditional_put_attempts": 5, "full_get_attempts": 5}}
        cost_raw = canonical(cost)
        cost_rel = uploader.DIR + "/cost-forecast-v1.json"
        (root / cost_rel).write_bytes(cost_raw)
        cost_ref = {"path": cost_rel, "bytes": len(cost_raw), "sha256": sha(cost_raw)}
        review = {"schema": "runtime99-source-package-v9-s3-preservation-review-v1",
            "status": "ROOT_APPROVED_RUNTIME99_V9_SOURCE_PACKAGE_S3_PRESERVATION_ONLY",
            "campaign_id": uploader.CAMPAIGN, "profile": uploader.PROFILE, "region": uploader.REGION,
            "bucket": uploader.BUCKET, "account": uploader.ACCOUNT, "principal_arn": uploader.ARN,
            "package_input_manifest_ref": uploader.ref(root, uploader.INPUT_REL, uploader.MAX_JSON)[0],
            "descriptor_ref": uploader.ref(root, uploader.DESCRIPTOR_REL, uploader.MAX_JSON)[0],
            "uploader_ref": uploader.ref(root, uploader.UPLOADER_REL, uploader.MAX_UPLOADER)[0],
            "max_objects": 5, "max_script_seconds": uploader.MAX_SCRIPT_SECONDS,
            "max_archive_bytes": uploader.MAX_ARCHIVE, "max_total_bytes": uploader.MAX_TOTAL_BYTES,
            "max_raw_bytes": uploader.MAX_RAW_BYTES, "max_member_count": 1,
            "max_member_bytes": uploader.MAX_MEMBER_BYTES, "cost_forecast_ref": cost_ref,
            "key_prefix": f"{uploader.KEY_ROOT}/{archive_ref['sha256']}/", "key_suffix_uuid": suffix,
            "approved_object_refs": refs, **{flag: False for flag in uploader.FALSE_FLAGS}}
        review_raw = canonical(review)
        (root / uploader.REVIEW_REL).write_bytes(review_raw)
        return sha(review_raw)

    def test_review_plan_is_exactly_five_object_set(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            archive_ref = self.make_local_package(root)
            review_sha = self.make_review(root, archive_ref)
            local = {
                "archive_ref": uploader.ref(root, uploader.ARCHIVE_REL, uploader.MAX_ARCHIVE)[0],
                "manifest_ref": uploader.ref(root, uploader.MANIFEST_REL, uploader.MAX_JSON)[0],
                "audit_ref": uploader.ref(root, uploader.AUDIT_REL, uploader.MAX_JSON)[0],
                "descriptor_ref": uploader.ref(root, uploader.DESCRIPTOR_REL, uploader.MAX_JSON)[0],
                "input_manifest_ref": uploader.ref(root, uploader.INPUT_REL, uploader.MAX_JSON)[0],
                "member_count": 1,
            }
            _, _, rows = uploader.review_plan(root, local, review_sha)
            self.assertEqual(len(rows), 5)
            self.assertEqual({row["path"] for row in rows}, {row["path"] for row in json.loads((root / uploader.REVIEW_REL).read_bytes())["approved_object_refs"]})

    def test_wrong_object_identity_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            archive_ref = self.make_local_package(root)
            review_sha = self.make_review(root, archive_ref)
            review_path = root / uploader.REVIEW_REL
            review = json.loads(review_path.read_bytes())
            review["approved_object_refs"][0]["sha256"] = "0" * 64
            review_path.write_bytes(canonical(review))
            local = {k: uploader.ref(root, rel, cap)[0] for k, rel, cap in (
                ("archive_ref", uploader.ARCHIVE_REL, uploader.MAX_ARCHIVE),
                ("manifest_ref", uploader.MANIFEST_REL, uploader.MAX_JSON),
                ("audit_ref", uploader.AUDIT_REL, uploader.MAX_JSON),
                ("descriptor_ref", uploader.DESCRIPTOR_REL, uploader.MAX_JSON),
                ("input_manifest_ref", uploader.INPUT_REL, uploader.MAX_JSON))}
            local["member_count"] = 1
            with self.assertRaisesRegex(uploader.PreserveError, "REVIEW_OBJECT_SET"):
                uploader.review_plan(root, local, sha(review_path.read_bytes()))

    def test_get_body_hash_and_cap_are_checked(self):
        payload = b"full GET body"
        self.assertEqual(uploader.body_digest(io.BytesIO(payload), len(payload)), (len(payload), sha(payload)))
        with self.assertRaisesRegex(uploader.PreserveError, "GET_BODY_CAP"):
            uploader.body_digest(io.BytesIO(payload), len(payload) - 1)

    def test_finalizer_refuses_before_remote_progress_exists(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            with self.assertRaises((FileNotFoundError, finalizer.FinalizeError)):
                finalizer.validate(root)


if __name__ == "__main__":
    unittest.main()
