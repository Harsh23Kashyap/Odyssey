from __future__ import annotations

import importlib.util
import json
import pathlib
import shutil
import tempfile
import unittest
from unittest import mock


SCRIPT = pathlib.Path(__file__).with_name("release_local_cache_v5.py")
SPEC = importlib.util.spec_from_file_location("release_local_cache_v5_under_test", SCRIPT)
tool = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(tool)


class V5ReleaseTests(unittest.TestCase):
    def test_actual_v5_inventory_has_exact_22_member_scope(self):
        inventory, _raw, ref = tool.load_inventory(tool.CAP)
        self.assertEqual(ref["sha256"], tool.INV_SHA)
        self.assertEqual(inventory["member_count"], 22)
        self.assertEqual(sum(row["bytes"] for row in inventory["members"]), 391_718_533)
        self.assertEqual(len({row["path"] for row in inventory["members"]}), 22)

    def test_inventory_selection_refuses_protected_member(self):
        inventory = json.loads((tool.CAP / tool.INV_REL).read_bytes())
        inventory["members"][0]["path"] = inventory["current_strict_proof_paths"][0]
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            (root / tool.INV_REL).parent.mkdir(parents=True)
            raw = tool.canonical(inventory)
            (root / tool.INV_REL).write_bytes(raw)
            original_cap = tool.CAP
            original_size, original_sha = tool.INV_BYTES, tool.INV_SHA
            tool.CAP, tool.INV_BYTES, tool.INV_SHA = root, len(raw), tool.sha(raw)
            try:
                with self.assertRaisesRegex(RuntimeError, "MEMBER_IS_PROTECTED"):
                    tool.load_inventory(root)
            finally:
                tool.CAP, tool.INV_BYTES, tool.INV_SHA = original_cap, original_size, original_sha

    def test_changed_member_bytes_refuse_before_release(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            path = root / "cache.bin"
            path.write_bytes(b"before")
            expected = tool.identity(path)
            row = {"path": "cache.bin", **expected}
            path.write_bytes(b"after!")
            with self.assertRaisesRegex(RuntimeError, "MEMBER_PREIMAGE_DRIFT"):
                tool.validate_members(root, {"members": [row]})

    def test_release_review_must_pin_actual_tool_bytes(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            rel = tool.RELEASE_REL + "/release_local_cache_v5.py"
            script_path = root / rel
            script_path.parent.mkdir(parents=True)
            shutil.copyfile(SCRIPT, script_path)
            tool_ref = {"path": rel, "bytes": script_path.stat().st_size, "sha256": tool.sha(script_path.read_bytes())}
            review = {"schema": "inactive-build-artifact-local-release-review-v5",
                      "status": "ROOT_REVIEWED_INACTIVE_BUILD_ARTIFACT_LOCAL_RELEASE_V5",
                      "release_authorized": True, "release_tool_ref": tool_ref}
            review_path = root / tool.RELEASE_REVIEW_REL
            review_path.parent.mkdir(parents=True, exist_ok=True)
            review_raw = tool.canonical(review)
            review_path.write_bytes(review_raw)
            self.assertEqual(tool.load_release_review(root, tool.sha(review_raw))[0], review)
            script_path.write_bytes(script_path.read_bytes() + b"# drift\n")
            with self.assertRaisesRegex(RuntimeError, "REF_IDENTITY"):
                tool.load_release_review(root, tool.sha(review_raw))

    def test_evidence_join_requires_real_member_audit_and_api_receipt(self):
        inventory, _raw, inv_ref = tool.load_inventory(tool.CAP)
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            inv_path = root / tool.INV_REL
            inv_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(tool.CAP / tool.INV_REL, inv_path)
            actual_result_raw = (tool.CAP / tool.UPLOAD_RESULT_REL).read_bytes()
            actual_result = json.loads(actual_result_raw)
            actual_target = json.loads((tool.CAP / "Q/hosted-exact-archive-readback-v3/targets/historical-cache-v5.json").read_bytes())
            obj = {"bucket": tool.EXPECTED_BUCKET, "key": actual_result["key"], "etag": actual_result["etag"],
                   "version_id": actual_result.get("version_id"), "bytes": tool.EXPECTED_ARCHIVE_BYTES,
                   "sha256": tool.EXPECTED_ARCHIVE_SHA, "expected_bucket_owner": tool.EXPECTED_ACCOUNT, "region": tool.EXPECTED_REGION}
            refs = {}
            def put(name, value):
                rel = "fixture/" + name + ".json"
                path = root / rel
                path.parent.mkdir(parents=True, exist_ok=True)
                raw = tool.canonical(value)
                path.write_bytes(raw)
                refs[name] = {"path": rel, "bytes": len(raw), "sha256": tool.sha(raw)}
                return value, raw
            actual_review_raw = (tool.CAP / tool.UPLOAD_REVIEW_REL).read_bytes()
            upload_review = json.loads(actual_review_raw)
            actual_review_path = root / tool.UPLOAD_REVIEW_REL
            actual_review_path.parent.mkdir(parents=True, exist_ok=True)
            actual_review_path.write_bytes(actual_review_raw)
            refs["upload-review"] = {"path": tool.UPLOAD_REVIEW_REL, "bytes": len(actual_review_raw), "sha256": tool.sha(actual_review_raw)}
            result = actual_result
            result_path = root / tool.UPLOAD_RESULT_REL
            result_path.parent.mkdir(parents=True, exist_ok=True)
            result_path.write_bytes(actual_result_raw)
            refs["upload-result"] = {"path": tool.UPLOAD_RESULT_REL, "bytes": len(actual_result_raw), "sha256": tool.sha(actual_result_raw)}
            for evidence_ref in actual_target["upload_evidence_refs"]:
                source = tool.CAP / evidence_ref["path"]
                destination = root / evidence_ref["path"]
                destination.parent.mkdir(parents=True, exist_ok=True)
                if not destination.exists():
                    shutil.copyfile(source, destination)
            target, target_raw = put("target", {"schema": "hosted-exact-archive-target-v1", "status": "TARGET_BYTES_PINNED_PENDING_ROOT_REVIEW", "member_count": tool.EXPECTED_COUNT,
                "logical_bytes": tool.EXPECTED_LOGICAL_BYTES, "member_manifest_ref": inv_ref,
                "upload_evidence_refs": actual_target["upload_evidence_refs"], "object": obj})
            target_ref = refs["target"]
            audit_rows = [{k: row[k] for k in ("path", "bytes", "sha256")} for row in inventory["members"]]
            audit, audit_raw = put("member-audit", {"schema": "hosted-exact-archive-member-audit-v2", "status": "ALL_MEMBERS_VERIFIED_FROM_FULL_GET",
                "object": obj, "member_count": tool.EXPECTED_COUNT, "logical_bytes": tool.EXPECTED_LOGICAL_BYTES, "members": audit_rows})
            full_review, _ = put("full-review", {"schema": "hosted-exact-archive-readback-root-review-v3",
                "status": "ROOT_APPROVED_HOSTED_EXACT_ARCHIVE_READBACK_V3", "target_manifest_ref": refs["target"],
                "member_manifest_ref": inv_ref, "target_object": obj, "get_only_authorized": True,
                "upload_evidence_refs": target["upload_evidence_refs"], "local_removal": False, "campaign_admission": False,
                "deployment_authorized": False, "query_invoked": False, "aws_credentials_used": False,
                "head_authorized": False, "put_authorized": False, "delete_authorized": False,
                "lambda_invocation": False, "reserve_access": False})
            terminal, _ = put("terminal", {"schema": "hosted-exact-archive-v3-terminal-v1", "status": "FULL_GET_AND_ALL_MEMBERS_SHA256_VERIFIED",
                "target_manifest_ref": target_ref, "object": obj, "archive_sha256": tool.EXPECTED_ARCHIVE_SHA,
                "root_review_sha256": refs["full-review"]["sha256"], "root_review_path": refs["full-review"]["path"],
                "members_verified": tool.EXPECTED_COUNT, "logical_bytes_verified": tool.EXPECTED_LOGICAL_BYTES,
                "get_attempts": 1, "bytes_received": tool.EXPECTED_ARCHIVE_BYTES, "archive_file_written": False,
                "member_files_extracted": False, "aws_credentials_used": False, "query_invoked": False, "reserve_access": False,
                "head_attempts": 0, "put_attempts": 0, "delete_attempts": 0, "lambda_invocations": 0,
                "member_audit_sha256": tool.sha(audit_raw), "member_audit_bytes": len(audit_raw)})
            artifact_id, run_id, head = 1234, 5678, "d" * 40
            artifact_zip_ref = {"path": "fixture/artifact.zip", "bytes": 3, "sha256": tool.sha(b"zip")}
            (root / artifact_zip_ref["path"]).write_bytes(b"zip")
            metadata, _ = put("artifact-metadata", {"total_count": 1, "artifacts": [{"id": artifact_id,
                "name": "hosted-exact-archive-v3-proof-5678", "size_in_bytes": 3, "digest": "sha256:" + artifact_zip_ref["sha256"],
                "workflow_run": {"id": run_id, "head_sha": head}}]})
            run_metadata, _ = put("run-metadata", {"id": run_id, "head_sha": head, "workflow_id": 408424526,
                "event": "workflow_dispatch", "conclusion": "success"})
            adoption, _ = put("api-adoption", {"schema": tool.HOSTED_PROOF_SCHEMA, "status": tool.HOSTED_PROOF_STATUS,
                "target_manifest_ref": target_ref, "terminal_ref": refs["terminal"], "member_audit_ref": refs["member-audit"],
                "root_review_ref": refs["full-review"], "artifact_metadata_ref": refs["artifact-metadata"],
                "artifact_zip_ref": artifact_zip_ref, "run_metadata_ref": refs["run-metadata"],
                "artifact_id": artifact_id, "artifact_name": "hosted-exact-archive-v3-proof-5678", "run_id": run_id, "head_sha": head,
                "local_release_authorized": False, "campaign_admission": False, "deployment_authorized": False,
                "dispatch_authorized": False, "query_invoked": False})
            review = {"upload_review_ref": refs["upload-review"], "upload_result_ref": refs["upload-result"],
                "full_get_root_review_ref": refs["full-review"], "full_get_target_ref": target_ref,
                "full_get_terminal_ref": refs["terminal"], "member_audit_ref": refs["member-audit"],
                "api_root_adoption_ref": refs["api-adoption"],
                "api_root_adoption_binding": {"schema": adoption["schema"], "status": adoption["status"]},
                "campaign_admission": False, "deployment_authorized": False, "dispatch_authorized": False,
                "query_invoked": False, "remote_archive_removal": False}
            self.assertEqual(tool.validate_archive_evidence(root, review, inv_ref)["archive"]["archive_sha256"], tool.EXPECTED_ARCHIVE_SHA)
            review["api_root_adoption_ref"] = {"path": "fixture/missing.json", "bytes": 1, "sha256": "0" * 64}
            with self.assertRaisesRegex(RuntimeError, "REF_COMPONENT_UNAVAILABLE|REF_FILE_OR_CAP|REF_IDENTITY"):
                tool.validate_archive_evidence(root, review, inv_ref)

    def test_actual_hosted_v5_fullget_and_api_adoption_chain_joins(self):
        _inventory, _raw, inv_ref = tool.load_inventory(tool.CAP)
        base = "Q/hosted-exact-archive-readback-v3"
        run = base + "/hosted-run-42399195767"
        refs = {
            "upload_review_ref": tool.UPLOAD_REVIEW_REL,
            "upload_result_ref": tool.UPLOAD_RESULT_REL,
            "full_get_root_review_ref": base + "/reviews/historical-cache-v5-root-review-v1.json",
            "full_get_target_ref": base + "/targets/historical-cache-v5.json",
            "full_get_terminal_ref": run + "/terminal.json",
            "member_audit_ref": run + "/member-audit.json",
            "api_root_adoption_ref": run + "/root-verified-proof-v1.json",
        }
        exact = {}
        for name, rel in refs.items():
            raw = (tool.CAP / rel).read_bytes()
            exact[name] = {"path": rel, "bytes": len(raw), "sha256": tool.sha(raw)}
        adoption = json.loads((tool.CAP / refs["api_root_adoption_ref"]).read_bytes())
        review = {**exact, "api_root_adoption_binding": {"schema": adoption["schema"], "status": adoption["status"]},
            "campaign_admission": False, "deployment_authorized": False, "dispatch_authorized": False,
            "query_invoked": False, "remote_archive_removal": False}
        result = tool.validate_archive_evidence(tool.CAP, review, inv_ref)
        self.assertEqual(result["archive"]["archive_sha256"], tool.EXPECTED_ARCHIVE_SHA)
        self.assertEqual(result["archive"]["archive_bytes"], tool.EXPECTED_ARCHIVE_BYTES)

    def test_durable_receipts_are_exact_and_append_events_are_ordered(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            old_cap = tool.CAP
            tool.CAP = root
            try:
                p = root / "run/STARTED.json"
                ref = tool.durable_write(p, b"started\n")
                self.assertEqual(p.read_bytes(), b"started\n")
                self.assertEqual(ref["sha256"], tool.sha(b"started\n"))
                with self.assertRaisesRegex(RuntimeError, "SIDECAR_DRIFT"):
                    tool.durable_write(p, b"different\n")
                journal = root / "run/operations.jsonl"
                tool.append_event(journal, {"status": "UNLINK_STARTED", "path": "cache/file"})
                tool.append_event(journal, {"status": "UNLINK_COMPLETED", "path": "cache/file"})
                events = [json.loads(line) for line in journal.read_text().splitlines()]
                self.assertEqual([e["status"] for e in events], ["UNLINK_STARTED", "UNLINK_COMPLETED"])
            finally:
                tool.CAP = old_cap

    def test_execute_durably_records_sidecars_and_intent_before_first_unlink(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            rows = []
            for i in range(tool.EXPECTED_COUNT):
                rel = f"cache/item-{i:02d}.bin"
                path = root / rel
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(f"body-{i}".encode())
                rows.append({"path": rel, **tool.identity(path)})
            inventory = {"members": rows}
            inventory_raw = tool.canonical(inventory)
            inventory_ref = {"path": tool.INV_REL, "bytes": 23724, "sha256": tool.INV_SHA}
            review = {"archive": {"bucket": tool.EXPECTED_BUCKET, "key": "test/key", "etag": "etag",
                                  "version_id": None, "content_length": tool.EXPECTED_ARCHIVE_BYTES,
                                  "archive_sha256": tool.EXPECTED_ARCHIVE_SHA}}
            review_raw = tool.canonical(review)
            review_ref = {"path": tool.RELEASE_REVIEW_REL, "bytes": len(review_raw), "sha256": tool.sha(review_raw)}
            old_cap = tool.CAP
            tool.CAP = root
            original_unlink = pathlib.Path.unlink
            seen = {"calls": 0, "intent_before_first": False}

            def observed_unlink(path, *args, **kwargs):
                if path.is_relative_to(root / "cache"):
                    seen["calls"] += 1
                    run = root / tool.RELEASE_REL / "run-v1"
                    journal = run / "operations.jsonl"
                    events = [json.loads(line) for line in journal.read_text().splitlines()]
                    if seen["calls"] == 1:
                        seen["intent_before_first"] = (
                            (run / "inventory-v5.json").is_file()
                            and (run / "remote-restore-sidecar-v1.json").is_file()
                            and (run / "STARTED.json").is_file()
                            and events[-1]["status"] == "UNLINK_STARTED"
                        )
                    if seen["calls"] == 2:
                        raise OSError("simulated interruption after first file")
                return original_unlink(path, *args, **kwargs)

            try:
                with mock.patch.object(tool, "preflight", return_value={"status": "TEST_PREFLIGHT"}), \
                     mock.patch.object(tool, "load_inventory", return_value=(inventory, inventory_raw, inventory_ref)), \
                     mock.patch.object(tool, "load_release_review", return_value=(review, review_raw, review_ref)), \
                     mock.patch.object(tool, "validate_archive_evidence", return_value={"archive": review["archive"]}), \
                     mock.patch.object(tool, "validate_current", return_value=None), \
                     mock.patch.object(tool, "no_open_handles", return_value=None), \
                     mock.patch.object(pathlib.Path, "unlink", observed_unlink):
                    with self.assertRaisesRegex(OSError, "simulated interruption"):
                        tool.release(root, review_ref["sha256"], execute=True)
                self.assertTrue(seen["intent_before_first"])
                self.assertEqual(seen["calls"], 2)
                self.assertFalse((root / rows[0]["path"]).exists())
                self.assertTrue((root / rows[1]["path"]).exists())
                terminal = json.loads((root / tool.RELEASE_REL / "run-v1/terminal.json").read_bytes())
                self.assertEqual(terminal["status"], "PARTIAL_RELEASE_REQUIRES_RECONCILIATION")
            finally:
                tool.CAP = old_cap


if __name__ == "__main__":
    unittest.main()
