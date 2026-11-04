from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import shutil
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "python"))
import native_test_evidence_reuse as reuse

class NativeTestEvidenceReuseTests(unittest.TestCase):
    def test_all_four_parent_step_receipts_validate_as_historical(self):
        action = ROOT / reuse.PARENT_ACTION
        for step in reuse.STEP_EXPECTED:
            with self.subTest(step=step):
                argv, started_sha, exit_sha, stdout_sha, stderr_sha = reuse.STEP_EXPECTED[step]
                result = reuse.validate_step_bytes(
                    step,
                    (action / f"{step}-started.json").read_bytes(),
                    (action / f"{step}-exit.json").read_bytes(),
                    (action / f"{step}.stdout.log").read_bytes(),
                    (action / f"{step}.stderr.log").read_bytes(),
                )
                self.assertEqual(result["argv"], argv)
                self.assertEqual(result["exit_code"], 0)
                self.assertFalse(result["fresh_execution"])
                self.assertEqual(result["started_sha256"], started_sha)
                self.assertEqual(result["exit_sha256"], exit_sha)
                self.assertEqual(result["stdout_sha256"], stdout_sha)
                self.assertEqual(result["stderr_sha256"], stderr_sha)

    def test_archived_parent_bundle_has_all_24_full_hash_members(self):
        import json
        manifest = json.loads((ROOT / reuse.PARENT_MANIFEST).read_bytes())
        archive = (ROOT / reuse.PARENT_ARCHIVE).read_bytes()
        reuse.validate_archive_members(archive, manifest["members"])

    def test_source_delta_rejects_non_controller_change(self):
        import local_native_qualification_compatibility as compat
        old = {"config/campaign.json": {"path": "config/campaign.json", "bytes": 1, "sha256": "a"},
               "python/campaign.py": {"path": "python/campaign.py", "bytes": 1, "sha256": "b"}}
        current = {"config/campaign.json": dict(old["config/campaign.json"]),
                   "python/campaign.py": {"path": "python/campaign.py", "bytes": 1, "sha256": "c"}}
        self.assertEqual(compat._source_diff(old, current)[0]["kind"], "controller_allowlist")
        current["config/campaign.json"] = {"path": "config/campaign.json", "bytes": 1, "sha256": "d"}
        with self.assertRaisesRegex(compat.CompatibilityError, "NON_CONTROLLER_SOURCE_DIFF"):
            compat._source_diff(old, current)

    def test_modified_exit_receipt_is_rejected(self):
        action = ROOT / reuse.PARENT_ACTION
        step = "rust-tests"
        argv, _, _, _, _ = reuse.STEP_EXPECTED[step]
        with self.assertRaisesRegex(reuse.ReuseError, "STEP_RAW_SHA_MISMATCH"):
            reuse.validate_step_bytes(
                step,
                (action / f"{step}-started.json").read_bytes(),
                b'{"exit_code":1}',
                (action / f"{step}.stdout.log").read_bytes(),
                (action / f"{step}.stderr.log").read_bytes(),
            )

    def test_modified_log_is_rejected(self):
        action = ROOT / reuse.PARENT_ACTION
        step = "recorder-tests"
        with self.assertRaisesRegex(reuse.ReuseError, "STEP_RAW_SHA_MISMATCH"):
            reuse.validate_step_bytes(
                step,
                (action / f"{step}-started.json").read_bytes(),
                (action / f"{step}-exit.json").read_bytes(),
                (action / f"{step}.stdout.log").read_bytes() + b"changed",
                (action / f"{step}.stderr.log").read_bytes(),
            )

    def test_unknown_step_is_rejected(self):
        with self.assertRaisesRegex(reuse.ReuseError, "UNKNOWN_STEP"):
            reuse.validate_step_bytes("cargo-test", b"", b"", b"", b"")

    def test_safe_path_rejects_traversal_and_symlink(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "safe").mkdir()
            (root / "safe" / "item").write_bytes(b"x")
            self.assertEqual(reuse._safe_path(root, "safe/item").read_bytes(), b"x")
            with self.assertRaisesRegex(reuse.ReuseError, "PATH_NOT_CANONICAL"):
                reuse._safe_path(root, "safe/../item")
            (root / "link").symlink_to(root / "safe", target_is_directory=True)
            with self.assertRaisesRegex(reuse.ReuseError, "PATH_SYMLINK"):
                reuse._safe_path(root, "link/item")

    def test_disk_floor_rejects_before_evidence_reads(self):
        usage = shutil.disk_usage(".")._replace(free=reuse.FLOOR_BYTES - 1)
        with patch.object(reuse.shutil, "disk_usage", return_value=usage):
            with self.assertRaisesRegex(reuse.ReuseError, "DISK_FLOOR"):
                reuse.check_floor(ROOT)

    def test_streaming_native_hash_check_accepts_exact_and_rejects_tamper(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "native.bin"
            path.write_bytes(b"native-artifact")
            expected = reuse.sha(b"native-artifact")
            self.assertEqual(reuse.require_digest(path, expected, len(b"native-artifact")), len(b"native-artifact"))
            with self.assertRaisesRegex(reuse.ReuseError, "ARTIFACT_SHA_MISMATCH"):
                reuse.require_digest(path, "0" * 64)

    def test_verified_source_requires_identity_from_current_gate_action(self):
        import json
        import campaign
        expected = {"schema_version": 3, "artifacts": [{"path": "python/x.py", "bytes": 1, "sha256": "a"}]}
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            current = root / "evidence/actions/current"
            parent = root / "evidence/actions/parent"
            current.mkdir(parents=True)
            parent.mkdir(parents=True)
            (current / "verified-source-identity.json").write_text(json.dumps(expected))
            (parent / "verified-source-identity.json").write_text(json.dumps({"schema_version": 3, "artifacts": []}))
            receipt_rel = "evidence/actions/current/terminal.json"
            (root / receipt_rel).write_text(json.dumps({
                "outputs": [
                    {"path": "evidence/actions/parent/verified-source-identity.json"},
                    {"path": "evidence/actions/current/verified-source-identity.json"},
                ]
            }))
            gate = {"receipt_path": receipt_rel}
            with patch.object(campaign, "require_gate", return_value=gate), \
                 patch.object(campaign, "source_identity", return_value=expected):
                self.assertEqual(campaign.require_verified_sources(root), expected)
                receipt = json.loads((root / receipt_rel).read_text())
                receipt["outputs"] = [receipt["outputs"][0]]
                (root / receipt_rel).write_text(json.dumps(receipt))
                with self.assertRaisesRegex(ValueError, "LOCAL_VERIFICATION_SOURCE_IDENTITY_REQUIRED"):
                    campaign.require_verified_sources(root)

    def test_native_hash_map_is_exact_pinned_parent_identity(self):
        self.assertEqual(reuse.NATIVE["bootstrap"][1], "6d958f2a5d10b19ae850653b6e1381c52d714dfeadbddd5b3ac63d20a71f4bc3")
        self.assertEqual(reuse.NATIVE["helper"][1], "8fbd1ad2b3e62b2ce728d6b416e423027529eacc7b89f10786154b59305bd1e9")
        self.assertEqual(reuse.NATIVE["launcher"][1], "171b69ce291245c2585ee45546f4e2e77bdbced1dd27a58ad0c16190d269989b")

if __name__ == "__main__":
    unittest.main()
