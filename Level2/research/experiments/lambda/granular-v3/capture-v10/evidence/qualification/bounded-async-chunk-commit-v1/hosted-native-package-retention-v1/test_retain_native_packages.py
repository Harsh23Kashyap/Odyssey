import importlib.util
import json
import tempfile
import unittest
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location("retain_phase_b_zip", HERE / "retain_native_packages.py")
MOD = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MOD)


class RetentionTests(unittest.TestCase):
    def test_pinned_artifact_metadata_accepts_exact_failed_run(self):
        a = {"id": MOD.ARTIFACT, "name": MOD.ARTIFACT_NAME, "size_in_bytes": MOD.ARTIFACT_BYTES,
             "digest": "sha256:" + MOD.ARTIFACT_SHA, "expired": False, "workflow_run": {"id": MOD.RUN}}
        r = {"id": MOD.RUN, "status": "completed", "conclusion": "success", "head_sha": MOD.HEAD_SHA}
        MOD.validate_metadata(a, r)

    def test_artifact_digest_mismatch_refused(self):
        a = {"id": MOD.ARTIFACT, "name": MOD.ARTIFACT_NAME, "size_in_bytes": MOD.ARTIFACT_BYTES,
             "digest": "sha256:" + "0" * 64, "expired": False, "workflow_run": {"id": MOD.RUN}}
        r = {"id": MOD.RUN, "status": "completed", "conclusion": "success", "head_sha": MOD.HEAD_SHA}
        with self.assertRaisesRegex(MOD.Refusal, "GITHUB_ARTIFACT_BYTES_OR_SHA"):
            MOD.validate_metadata(a, r)

    def test_wrong_run_head_refused(self):
        a = {"id": MOD.ARTIFACT, "name": MOD.ARTIFACT_NAME, "size_in_bytes": MOD.ARTIFACT_BYTES,
             "digest": "sha256:" + MOD.ARTIFACT_SHA, "expired": False, "workflow_run": {"id": MOD.RUN}}
        r = {"id": MOD.RUN, "status": "completed", "conclusion": "success", "head_sha": "0" * 40}
        with self.assertRaisesRegex(MOD.Refusal, "GITHUB_RUN_BINDING"):
            MOD.validate_metadata(a, r)

    def test_zip_selects_only_bounded_json_and_logs(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            zpath = root / "fixture.zip"
            with zipfile.ZipFile(zpath, "w") as z:
                z.writestr("small/report.json", b'{"ok":true}')
                z.writestr("logs/run.log", b"diagnostic\n")
                z.writestr("binary/trace.bin", b"not selected")
                z.writestr("large/too-big.json", b"x" * (MOD.MAX_SELECTED_MEMBER + 1))
            out = root / "out"
            out.mkdir()
            result = MOD.inspect_zip(zpath, out)
            self.assertEqual(result["selected_bytes"], len(b'{"ok":true}') + len(b"diagnostic\n"))
            self.assertTrue((out / "selected").is_dir())
            self.assertEqual(sum(r["selection"] == "SAVED" for r in result["members"]), 2)
            self.assertIn("OMITTED_MEMBER_LIMIT", {r["selection"] for r in result["members"]})
            self.assertTrue(all("binary/trace.bin" != r.get("selected_path") for r in result["members"]))

    def test_zip_traversal_refused(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            zpath = root / "bad.zip"
            with zipfile.ZipFile(zpath, "w") as z:
                z.writestr("../escape.json", b"{}")
            out = root / "out"
            out.mkdir()
            with self.assertRaisesRegex(MOD.Refusal, "ZIP_MEMBER_PATH"):
                MOD.inspect_zip(zpath, out)


if __name__ == "__main__":
    unittest.main()
