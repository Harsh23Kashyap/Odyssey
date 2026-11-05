import hashlib
import importlib.util
import os
from pathlib import Path
import tempfile
import unittest
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[4]
RUNNER_PATH = Path(__file__).with_name("probe_build_runner.py")
SPEC = importlib.util.spec_from_file_location("probe_build_runner", RUNNER_PATH)
RUNNER = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(RUNNER)

class ProbeBuildRunnerTests(unittest.TestCase):
    def test_current_derivation_review_and_hosted_driver_pins(self):
        review = RUNNER.validate_fixed_inputs()
        self.assertFalse(review["probe_built"])
        driver = RUNNER.load_driver()
        self.assertEqual(driver.TARGET, "x86_64-unknown-linux-gnu")
        self.assertEqual(RUNNER.DRIVER_SHA256,
                         "41165c8f8ccea8bbd5255ee5fc04d166b65a1c8763e601bb4b6ab00707344c5f")

    def test_overlay_is_exactly_reviewed_synthetic_source(self):
        base = (RUNNER.ROOT / "src/bin/remote_trace_probe.rs").read_bytes()
        derived = RUNNER.DERIVED_PROBE.read_bytes()
        self.assertTrue(RUNNER.validate_derived_probe(base, derived))
        self.assertFalse(RUNNER.validate_derived_probe(base + b"\n", derived))
        self.assertFalse(RUNNER.validate_derived_probe(base, derived + b"\n"))

    def test_build_command_is_offline_locked_probe_only(self):
        command = RUNNER.build_command("/pinned/bin/cargo", Path("/tmp/target"))
        self.assertEqual(command, [
            "/pinned/bin/cargo", "build", "--offline", "--locked",
            "--target", "x86_64-unknown-linux-gnu", "--bin",
            "remote-trace-probe", "-j", "2",
        ])
        self.assertNotIn("lambda", command)
        self.assertNotIn("release", command)

    def test_build_environment_strips_overrides_and_keeps_debug_zero_incremental_off(self):
        class FakeDriver:
            @staticmethod
            def sanitized_build_env(base, tools, out):
                return {"PATH": base["PATH"], "CARGO_TARGET_DIR": str(Path(out) / "target"),
                        "CARGO_HOME": str(Path(out) / "cargo-home")}
        tools = {name: {"path": f"/tools/{name}"} for name in ("cargo", "rustc", "cargo_lambda", "zig")}
        env = RUNNER.build_environment(FakeDriver, tools, Path("/out"),
            {"PATH": "/usr/bin", "RUSTFLAGS": "-C target-cpu=native",
             "CARGO_INCREMENTAL": "1", "CARGO_PROFILE_DEV_DEBUG": "2"})
        self.assertEqual(env["CARGO_PROFILE_DEV_DEBUG"], "0")
        self.assertEqual(env["CARGO_INCREMENTAL"], "0")
        self.assertEqual(env["CARGO_NET_OFFLINE"], "true")
        self.assertEqual(env["CARGO_TARGET_DIR"], "/out/build-target")
        self.assertNotIn("RUSTFLAGS", env)

    def test_source_stage_copies_and_verifies_without_touching_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "source"
            source.mkdir()
            member = source / "src/bin/remote_trace_probe.rs"
            member.parent.mkdir(parents=True)
            body = b"fixed source row"
            member.write_bytes(body)
            digest = hashlib.sha256(body).hexdigest()
            info = {"root": source, "member_rows": [{
                "path": "src/bin/remote_trace_probe.rs", "bytes": len(body),
                "sha256": digest, "mode": 0o644}], "path_count": 1,
                "path_bytes": len(body)}
            class FakeDriver:
                @staticmethod
                def safe_relative(root_path, rel):
                    return Path(root_path) / rel
            staged = root / "staged"
            result = RUNNER.stage_source(FakeDriver, info, staged, lambda: RUNNER.STOP_FREE + 1)
            self.assertEqual(result, {"file_count": 1, "source_bytes": len(body)})
            self.assertEqual((staged / "src/bin/remote_trace_probe.rs").read_bytes(), body)
            self.assertEqual(member.read_bytes(), body)

    def test_stage_path_rejects_escape(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with self.assertRaisesRegex(RUNNER.Refusal, "STAGE_PATH_UNSAFE"):
                RUNNER.safe_dest(root, "../outside")

    def test_draft_candidate_refuses_before_source_or_toolchain_access(self):
        candidate = RUNNER.validate_runner_candidate()
        self.assertFalse(candidate["execution_allowed"])
        self.assertIsNone(candidate["toolchain_manifest"]["sha256"])
        with self.assertRaisesRegex(RUNNER.Refusal, "ROOT_REVIEWED_LINUX_TOOLCHAIN_REQUIRED"):
            RUNNER.load_verified_inputs(Path("/unread-source"), Path("/missing-toolchain"),
                Path("/missing-toolchain-review"), None, None)

    def test_overlay_changes_only_the_separate_staged_clone(self):
        driver = RUNNER.load_driver()
        original = RUNNER.ROOT / "src/bin/remote_trace_probe.rs"
        original_before = hashlib.sha256(original.read_bytes()).hexdigest()
        with tempfile.TemporaryDirectory() as tmp:
            staged = Path(tmp) / "workspace"
            probe = staged / "src/bin/remote_trace_probe.rs"
            probe.parent.mkdir(parents=True)
            base_bytes = original.read_bytes()
            probe.write_bytes(base_bytes)
            keep = staged / "Cargo.lock"
            keep.write_bytes(b"other staged member")
            info = {"member_rows": [{
                "path": "src/bin/remote_trace_probe.rs",
                "sha256": RUNNER.BASE_PROBE_SHA256,
                "bytes": len(base_bytes),
                "mode": 0o644,
            }]}
            overlay = RUNNER.overlay_probe(driver, info, staged, RUNNER.DERIVED_PROBE)
            self.assertEqual(overlay["derived_sha256"], RUNNER.DERIVED_PROBE_SHA256)
            self.assertEqual(hashlib.sha256(probe.read_bytes()).hexdigest(), RUNNER.DERIVED_PROBE_SHA256)
            self.assertEqual(keep.read_bytes(), b"other staged member")
            self.assertEqual(hashlib.sha256(original.read_bytes()).hexdigest(), original_before)
            self.assertTrue(RUNNER.verify_staged_source(driver, info, staged))

    def test_timeout_and_failure_are_not_success(self):
        class FakeDriver:
            @staticmethod
            def command_logs_complete(result):
                return result.get("logs_complete", False)
        status, failure = RUNNER.classify_result({
            "stop_reason": "BUILD_TIMEOUT", "exit_code": None, "logs_complete": True
        }, FakeDriver)
        self.assertEqual((status, failure), ("SYNTHETIC_PROBE_BUILD_ABORTED_GUARD", "BUILD_TIMEOUT"))
        status, failure = RUNNER.classify_result({
            "stop_reason": None, "exit_code": 101, "logs_complete": True
        }, FakeDriver)
        self.assertEqual((status, failure), ("SYNTHETIC_PROBE_BUILD_FAILED", "COMMAND_EXIT_NONZERO"))
        status, failure = RUNNER.classify_result({
            "stop_reason": None, "exit_code": 0, "logs_complete": False
        }, FakeDriver)
        self.assertEqual((status, failure), ("SYNTHETIC_PROBE_BUILD_FAILED", "COMMAND_LOGS_INCOMPLETE"))

    def test_macos_host_refuses_before_source_or_output_access(self):
        args = SimpleNamespace(source_root=Path("/does/not/exist"),
            toolchain_manifest=Path("/missing"), toolchain_review=Path("/missing"),
            toolchain_manifest_sha256=None, toolchain_review_sha256=None,
            output=Path("/uncreated/output"))
        with self.assertRaisesRegex(RUNNER.Refusal, "HOST_MUST_BE_LINUX_X86_64"):
            RUNNER.run_build(args, platform_fn=lambda: ("darwin", "arm64"))

if __name__ == "__main__":
    unittest.main()
