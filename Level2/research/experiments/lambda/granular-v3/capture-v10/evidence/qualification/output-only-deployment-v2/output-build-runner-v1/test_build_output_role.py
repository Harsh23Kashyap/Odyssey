from __future__ import annotations

import hashlib
import importlib.util
import json
import os
from pathlib import Path
import signal
import subprocess
import tempfile
import unittest
from unittest import mock


SOURCE = Path(__file__).with_name("build_output_role.py")
spec = importlib.util.spec_from_file_location("build_output_role", SOURCE)
assert spec and spec.loader
build = importlib.util.module_from_spec(spec)
spec.loader.exec_module(build)
PINNED_CARGO_LAMBDA = build.CAPTURE / "tools/cargo-lambda-v1.9.2/cargo-lambda"


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class BuildRunnerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=build.HERE)
        self.base = Path(self.temp.name)
        self.capture = self.base / "capture"
        self.capture.mkdir()
        self.candidate = self.capture / "candidate"
        (self.candidate / "config").mkdir(parents=True)
        (self.candidate / "source.txt").write_bytes(b"frozen source bytes\n")
        self.cargo_lambda = self.capture / "tools/cargo-lambda-v1.9.2/cargo-lambda"
        self.zig = self.capture / "tools/zig/0.14.1/ziglang/zig"
        self.cargo_lambda.parent.mkdir(parents=True)
        self.zig.parent.mkdir(parents=True)
        for path in (self.cargo_lambda, self.zig):
            path.write_bytes((path.name + " pinned bytes").encode())
            path.chmod(0o755)
        self.archive = self.capture / "cargo-lambda.tar.gz"
        self.wheel = self.capture / "zig.whl"
        self.archive.write_bytes(b"pinned archive")
        self.wheel.write_bytes(b"pinned wheel")
        toolchain = {
            "status": "PINNED_LOCAL_BUILD_TOOLCHAIN",
            "target": "x86_64-unknown-linux-gnu",
            "cargo_version": subprocess.run(["cargo", "--version"], check=True, capture_output=True, text=True).stdout.strip(),
            "rustc_version": subprocess.run(["rustc", "--version"], check=True, capture_output=True, text=True).stdout.strip(),
            "cargo_lambda_version": "1.9.2",
            "zig_version": "0.14.1",
            "tools": {
                "cargo_lambda_executable": {"bytes": self.cargo_lambda.stat().st_size, "sha256": sha(self.cargo_lambda.read_bytes())},
                "zig_executable": {"bytes": self.zig.stat().st_size, "sha256": sha(self.zig.read_bytes())},
                "cargo_lambda_archive": {"path": "cargo-lambda.tar.gz", "bytes": self.archive.stat().st_size, "sha256": sha(self.archive.read_bytes())},
                "zig_wheel": {"path": "zig.whl", "bytes": self.wheel.stat().st_size, "sha256": sha(self.wheel.read_bytes())},
            },
        }
        (self.candidate / "config/build-toolchain.json").write_text(json.dumps(toolchain))
        rows = []
        for path in sorted(p for p in self.candidate.rglob("*") if p.is_file()):
            rel = path.relative_to(self.candidate).as_posix()
            rows.append({"path": rel, "bytes": path.stat().st_size, "sha256": sha(path.read_bytes())})
        rows.sort(key=lambda row: row["path"])
        files_digest = sha(build.canonical(rows))
        manifest = {
            "status": "OUTPUT_ROLE_SOURCE_CANDIDATE_ONLY_NOT_BUILD_OR_ADMISSION",
            "build_status": "NOT_BUILT",
            "linux_qualification_status": "NOT_QUALIFIED",
            "deployment_status": "NOT_DEPLOYED",
            "campaign_admission": False,
            "files": rows,
            "files_manifest_sha256": files_digest,
        }
        raw_manifest = build.canonical(manifest)
        (self.candidate / "SOURCE-CANDIDATE-MANIFEST.json").write_bytes(raw_manifest)
        self.patches = mock.patch.multiple(
            build,
            CAPTURE=self.capture,
            CANDIDATE=self.candidate,
            PLAN_PARENT=self.base / "staging/plans",
            EXPECTED_CANDIDATE_SHA=sha(raw_manifest),
            EXPECTED_FILES_SHA=files_digest,
            MIN_FREE_BYTES=100,
        )
        self.patches.start()
        self.freeze_identity = {
            "freeze_manifest_path": "freeze.json",
            "freeze_manifest_sha256": "freeze-pin",
            "archive_path": "source.tar.gz",
            "archive_sha256": "archive-pin",
            "archive_bytes": 99,
            "local_verification_path": "archive-local-verification.json",
            "local_verification_sha256": "verification-pin",
            "local_verified_members": 3,
            "local_uncompressed_bytes": 88,
            "remote_archive": {"status": "PENDING_NOT_REQUIRED_FOR_OFFLINE_BUILD"},
        }
        self.freeze_patch = mock.patch.object(build, "validate_source_freeze", return_value=self.freeze_identity)
        self.freeze_patch.start()
        build.output_paths = lambda candidate_sha: (self.capture / "build" / candidate_sha / "attempt-1", self.capture / "build" / candidate_sha / "attempt-1" / "cargo-target", self.capture / "build" / candidate_sha / "attempt-1" / "lambda")
        build.free_bytes = lambda path: 1000

    def tearDown(self):
        self.freeze_patch.stop()
        self.patches.stop()
        self.temp.cleanup()

    def test_valid_candidate_toolchain_and_plan_are_exact_and_output_only(self):
        manifest = build.validate_candidate()
        self.assertEqual(len(manifest["files"]), 2)
        toolchain = build.validate_toolchain()
        self.assertEqual(toolchain["tools"]["cargo-lambda"], str(self.cargo_lambda))
        result = build.plan()
        self.assertEqual(result["candidate_manifest_sha256"], sha((self.candidate / "SOURCE-CANDIDATE-MANIFEST.json").read_bytes()))
        self.assertEqual(result["build"]["binary_scope"], "OUTPUT_ROLE_BOOTSTRAP_ONLY")
        self.assertEqual(result["build"]["command"][1:3], ["lambda", "build"])
        self.assertEqual(Path(result["build"]["target_dir"]).parts[-2:], ("attempt-1", "cargo-target"))
        self.assertEqual(result["preservation"]["aws_calls"], 0)
        self.assertEqual(result["source_bundle"]["archive_sha256"], build.SOURCE_ARCHIVE_SHA)
        self.assertEqual(result["source_bundle"]["status"], "PENDING_NOT_REQUIRED_FOR_OFFLINE_BUILD")
        self.assertEqual(result["source_bundle"]["remote_archive"]["status"], "PENDING_NOT_REQUIRED_FOR_OFFLINE_BUILD")
        self.assertIn("--offline", result["build"]["command"])

    def test_pinned_cargo_lambda_accepts_lambda_build_help_without_building(self):
        result = subprocess.run([str(PINNED_CARGO_LAMBDA), "lambda", "build", "--help"], capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("build", result.stdout.lower() + result.stderr.lower())

    def test_candidate_byte_mutation_refuses(self):
        (self.candidate / "source.txt").write_bytes(b"tampered source bytes")
        with self.assertRaisesRegex(build.Refusal, "CANDIDATE_FILE_IDENTITY_CHANGED"):
            build.validate_candidate()

    def test_unlisted_candidate_file_refuses(self):
        (self.candidate / "extra.txt").write_text("unlisted")
        with self.assertRaisesRegex(build.Refusal, "CANDIDATE_FILE_SET_CHANGED"):
            build.validate_candidate()

    def test_nested_manifest_filename_does_not_escape_exact_file_set(self):
        nested = self.candidate / "nested"
        nested.mkdir()
        (nested / "SOURCE-CANDIDATE-MANIFEST.json").write_text("unlisted nested manifest")
        with self.assertRaisesRegex(build.Refusal, "CANDIDATE_FILE_SET_CHANGED"):
            build.validate_candidate()

    def test_tool_hash_mismatch_refuses(self):
        self.zig.write_bytes(b"changed zig")
        with self.assertRaisesRegex(build.Refusal, "PINNED_TOOL_HASH_MISMATCH"):
            build.validate_toolchain()

    def test_low_disk_prevents_plan_and_build_creation(self):
        build.free_bytes = lambda path: 99
        with self.assertRaisesRegex(build.Refusal, "DISK_FLOOR_NOT_MET"):
            build.plan()
        self.assertFalse((self.capture / "build").exists())

    def test_disk_floor_cannot_be_lowered(self):
        with self.assertRaisesRegex(build.Refusal, "DISK_FLOOR_CANNOT_BE_LOWERED"):
            build.plan(minimum_free=99)

    def test_plan_command_or_cwd_tampering_refuses_before_process(self):
        build_plan = build.plan()
        build_plan["build"]["command"][-1] = "--unexpected"
        with mock.patch.object(build, "validate_toolchain", return_value=build_plan["toolchain"]), mock.patch.object(build, "reject_symlink_ancestors"), mock.patch.object(build.subprocess, "Popen") as popen:
            with self.assertRaisesRegex(build.Refusal, "BUILD_COMMAND_CHANGED_AFTER_PLAN"):
                build.execute(build_plan)
            popen.assert_not_called()
        build_plan = build.plan()
        build_plan["build"]["cwd"] = str(self.base)
        with mock.patch.object(build, "validate_toolchain", return_value=build_plan["toolchain"]), mock.patch.object(build.subprocess, "Popen") as popen:
            with self.assertRaisesRegex(build.Refusal, "BUILD_CWD_CHANGED_AFTER_PLAN"):
                build.execute(build_plan)
            popen.assert_not_called()

    def test_symlinked_build_ancestor_refuses_before_process(self):
        build_plan = build.plan()
        linked = self.capture / "linked-build-root"
        linked.symlink_to(self.base, target_is_directory=True)
        build.output_paths = lambda candidate_sha: (linked / candidate_sha, linked / candidate_sha / "target", linked / candidate_sha / "lambda")
        with mock.patch.object(build, "validate_toolchain", return_value=build_plan["toolchain"]), mock.patch.object(build.subprocess, "Popen") as popen:
            with self.assertRaisesRegex(build.Refusal, "PATH_COMPONENT_SYMLINK"):
                build.execute(build_plan)
            popen.assert_not_called()

    def test_execute_rechecks_disk_before_creating_output_or_starting_process(self):
        build_plan = build.plan()
        build.free_bytes = lambda path: 99
        with mock.patch.object(build, "validate_toolchain", return_value=build_plan["toolchain"]), mock.patch.object(build, "reject_symlink_ancestors"), mock.patch.object(build.subprocess, "Popen") as popen:
            with self.assertRaisesRegex(build.Refusal, "DISK_FLOOR_NOT_MET"):
                build.execute(build_plan)
            popen.assert_not_called()
        self.assertFalse((self.capture / "build").exists())

    def test_mid_build_disk_floor_interrupts_process_group(self):
        build_plan = build.plan()

        class FakeProcess:
            pid = 4242
            returncode = None

            def poll(self):
                return self.returncode

            def wait(self, timeout=None):
                self.returncode = 130
                return self.returncode

        fake = FakeProcess()
        build.free_bytes = mock.Mock(side_effect=[1000, 99, 99])
        with mock.patch.object(build, "validate_toolchain", return_value=build_plan["toolchain"]), mock.patch.object(build, "reject_symlink_ancestors"), mock.patch.object(build.time, "sleep"), mock.patch.object(build.subprocess, "Popen", return_value=fake), mock.patch.object(build.os, "killpg") as killpg:
            result = build.execute(build_plan)
        self.assertEqual(result["status"], "STOPPED_DISK_FLOOR")
        self.assertEqual(result["returncode"], 130)
        killpg.assert_called_once_with(fake.pid, signal.SIGINT)
        self.assertTrue(result["candidate_unchanged"])

    def test_keyboard_interrupt_stops_process_and_returns_receipt_data(self):
        build_plan = build.plan()

        class FakeProcess:
            pid = 4343
            returncode = None
            calls = 0

            def poll(self):
                self.calls += 1
                if self.calls == 1:
                    raise KeyboardInterrupt()
                return self.returncode

            def wait(self, timeout=None):
                self.returncode = 130
                return self.returncode

        fake = FakeProcess()
        with mock.patch.object(build, "validate_toolchain", return_value=build_plan["toolchain"]), mock.patch.object(build, "reject_symlink_ancestors"), mock.patch.object(build.time, "sleep"), mock.patch.object(build.subprocess, "Popen", return_value=fake), mock.patch.object(build.os, "killpg") as killpg:
            result = build.execute(build_plan)
        self.assertEqual(result["status"], "INTERRUPTED")
        self.assertEqual(result["returncode"], 130)
        killpg.assert_called_once_with(fake.pid, signal.SIGINT)
        self.assertTrue(result["candidate_unchanged"])

    def test_existing_build_output_is_never_overwritten(self):
        root, _, _ = build.output_paths(build.EXPECTED_CANDIDATE_SHA)
        root.mkdir(parents=True)
        with self.assertRaisesRegex(build.Refusal, "OUTPUT_BUILD_DIRECTORY_ALREADY_EXISTS"):
            build.plan()


if __name__ == "__main__":
    unittest.main()
