from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import phase_b_orchestrator as runner  # noqa: E402
import phase_b_driver  # noqa: E402


def write_json(path: Path, value: dict):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, sort_keys=True) + "\n")
    return path


class OrchestratorTests(unittest.TestCase):
    def test_report_validation_distinguishes_fixture_success_from_fault_trace_incompleteness(self):
        healthy_round = {"uploaded_trace_index_validation": {
            "status": "PHASE_B_TRACE_INDEX_VALIDATED", "attempted_events": 50000,
            "encoded_events": 50000, "durable_events": 50000, "rejected_events": 0,
            "committed_chunks": 3}}
        healthy = {"complete": True, "fault_case": None, "sequential_rounds":
                   [healthy_round, healthy_round], "worker_identity_same_across_rounds": True,
                   "helper_pid_same_across_rounds": True, "sampler_clock_domains_distinct": True,
                   "helper_process_validation": {
                       "status": "PHASE_B_HELPER_MEMORY_OBSERVATION_VALIDATED",
                       "rlimit_as_bytes": 40 * 1024 * 1024,
                       "max_vm_peak_bytes": 30 * 1024 * 1024}}
        fault_round = {"uploaded_trace_index_validation": {
            "status": "PHASE_B_TRACE_INDEX_VALIDATED", "attempted_events": 50000,
            "encoded_events": 10000, "durable_events": 8000, "committed_chunks": 1},
            "late_receipt": {"status": "INCOMPLETE", "trace_complete": False,
                             "resources_complete": True, "archive_complete": True,
                             "final_workspace_cleanup": False},
            "retention_integrity": {"audit": {"complete": True}},
            "partial_workspace_retained": True}
        fault = {"complete": True, "fault_case": "trace_cap",
                 "sequential_rounds": [fault_round]}
        result = runner.validate_fixture_reports(healthy, fault)
        self.assertEqual(result["status"], "PHASE_B_HEALTHY_AND_FAULT_REPORTS_VALIDATED")
        fault["complete"] = False
        with self.assertRaisesRegex(runner.Refusal, "FAULT_FIXTURE_COMPLETION"):
            runner.validate_fixture_reports(healthy, fault)
        fault["complete"] = True
        fault_round["uploaded_trace_index_validation"]["durable_events"] = 10000
        with self.assertRaisesRegex(runner.Refusal, "FAULT_DURABLE_PREFIX"):
            runner.validate_fixture_reports(healthy, fault)

    def test_docker_argv_preserves_all_resource_and_isolation_caps(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            for rel in ("helper", "launcher", "probe", "package", "source", "overlay", "tls", "output"):
                (root / rel).mkdir()
            argv = runner.docker_run_argv(
                runner.CONTAINER_IMAGE_ID,
                helper=root / "helper", launcher=root / "launcher",
                probe=root / "probe", package=root / "package",
                source_root=root / "source", overlay=root / "overlay",
                tls_dir=root / "tls", output=root / "output", name="phase-b-test")
            joined = " ".join(argv)
            for exact in ("--network=none", "--read-only", "--memory=192m",
                          "--memory-swap=192m", "--cpus=2", "--pids-limit=96",
                          "--cap-drop=ALL", "--security-opt=no-new-privileges",
                          "--user=65534:65534", "--platform=linux/amd64",
                          "--tmpfs /tmp:rw,nosuid,nodev,size=96m",
                          "dst=/opt/granular-telemetry/telemetry-extension,readonly",
                          "dst=/qualification/telemetry-limit-launcher,readonly"):
                self.assertIn(exact, joined)
            self.assertEqual(argv.count("--network=none"), 1)
            self.assertIn("--fault-case trace_cap", argv[-1])
            self.assertIn("--rounds 2", argv[-1])
            self.assertNotIn("AWS_ACCESS_KEY_ID", joined)

    def test_missing_root_execution_review_refuses_before_output_creation(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            output = root / "future-output"
            with (mock.patch.object(runner, "require_privileged_outer_guest"),
                  mock.patch.object(phase_b_driver, "validate_reviewed_inputs",
                                   side_effect=phase_b_driver.Refusal("ROOT_REVIEW_REQUIRED"))):
                with self.assertRaisesRegex(phase_b_driver.Refusal, "ROOT_REVIEW_REQUIRED"):
                    runner.execute(root, root / "input.json", root / "execution.json",
                                   "future-output", ".", "overlay")
            self.assertFalse(output.exists())

    def test_execution_review_binds_candidate_inputs_policy_and_limits(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            input_review = write_json(root / "input-review.json", {"schema": "synthetic"})
            preflight = {
                "source_manifest": {"sha256": "a" * 64},
                "source_generation": {"sha256": "f" * 64},
                "new_helper": {"sha256": "b" * 64, "mode": 0o755},
                "launcher": {"sha256": "c" * 64, "mode": 0o755},
                "synthetic_probe_elf": {"sha256": "d" * 64, "mode": 0o755},
            }
            doc = {
                "schema": "phase-b-execution-review-v2",
                "status": "ROOT_REVIEWED_PHASE_B_EXECUTION_V2",
                "execution_allowed": True,
                "scope": "AL2023_LOCAL_PROTOCOL_ONLY_NO_QUERY_NO_CLOUD",
                "input_review_sha256": runner.sha_file(input_review),
                "candidate_sha256": runner.sha_file(phase_b_driver.CANDIDATE),
                "source_manifest_sha256": "a" * 64,
                "source_generation_sha256": "f" * 64,
                "production_source_root": ".",
                "runner_sha256": runner.sha_file(Path(runner.__file__)),
                "runner_policy_sha256": runner.sha_file(runner.POLICY),
                "helper_sha256": "b" * 64, "helper_mode": 0o755,
                "launcher_sha256": "c" * 64, "launcher_mode": 0o755,
                "probe_sha256": "d" * 64, "probe_mode": 0o755, "image_sha256": runner.IMAGE_SHA256,
                "overlay_manifest_sha256": runner.OVERLAY_SHA256,
                "image_id": runner.CONTAINER_IMAGE_ID,
                "healthy_rounds": 2, "healthy_events_per_round": 50000,
                "fault_case": "trace_cap", "fault_rounds": 1,
                "container_resources": {
                    "memory_bytes": 192 * 1024 * 1024,
                    "memory_swap_bytes": 192 * 1024 * 1024,
                    "cpus": 2, "pids": 96, "tmpfs_bytes": 96 * 1024 * 1024,
                    "user": "65534:65534", "network": "none",
                    "read_only_root": True, "cap_drop_all": True,
                    "no_new_privileges": True},
                "main_admission": False, "lambda_invocation": False,
                "overlay_members": [],
            }
            review_path = write_json(root / "execution-review.json", doc)
            result = runner.validate_execution_review(
                root, review_path, preflight, input_review, "a" * 64, ".")
            self.assertEqual(result["status"], doc["status"])
            doc["container_resources"]["memory_bytes"] += 1
            write_json(review_path, doc)
            with self.assertRaisesRegex(runner.Refusal, "RESOURCE_CONTRACT"):
                runner.validate_execution_review(root, review_path, preflight,
                                                 input_review, "a" * 64, ".")

    def test_production_source_tree_is_checked_against_exact_freeze_rows(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "source"
            source.mkdir()
            with mock.patch.object(runner, "PRODUCTION_SOURCE_PATHS", ("src/a.rs", "Cargo.lock")), \
                 mock.patch.object(runner, "OPTIONAL_PRODUCTION_SOURCE_PATHS", ("optional.rs",)):
                rows = []
                for rel, content in (("src/a.rs", b"code-a"), ("Cargo.lock", b"lock"),
                                     ("optional.rs", b"optional")):
                    path = source / rel
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(content)
                    rows.append({"path": rel, "bytes": len(content),
                                 "sha256": hashlib.sha256(content).hexdigest()})
                freeze = write_json(root / "freeze.json", {"status": "FROZEN", "artifacts": rows})
                ref = {"path": "freeze.json"}
                result = runner.verify_production_sources(root, source, ref)
                self.assertEqual(result["count"], 3)
                (source / "sealed-reserve").mkdir()
                (source / "sealed-reserve/private.json").write_text("not a source input")
                staged = root / "staged-source"
                stage_result = runner.stage_verified_source_tree(source, result["files"], staged)
                self.assertEqual(stage_result["file_count"], 3)
                self.assertFalse((staged / "sealed-reserve").exists())
                self.assertEqual((staged / "src/a.rs").read_bytes(), b"code-a")
                (source / "src/a.rs").write_bytes(b"changed")
                with self.assertRaisesRegex(runner.Refusal, "FROZEN_SOURCE_BYTES_MISMATCH"):
                    runner.verify_production_sources(root, source, ref)

    def test_overlay_must_exactly_match_review_and_manifest_members(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            overlay = root / "overlay"
            overlay.mkdir()
            content = b"python overlay member"
            member = overlay / "python" / "module.py"
            member.parent.mkdir()
            member.write_bytes(content)
            row = {"path": "python/module.py", "bytes": len(content),
                   "sha256": hashlib.sha256(content).hexdigest(), "mode": 0o644}
            manifest = write_json(overlay / "overlay-files.sha256.json", {"files": [row]})
            with mock.patch.object(runner, "OVERLAY_SHA256", runner.sha_file(manifest)):
                self.assertEqual(runner.verify_overlay(root, "overlay", [row]), overlay.resolve())
                (overlay / "extra.py").write_text("unexpected")
                with self.assertRaisesRegex(runner.Refusal, "EXTRA_OR_MISSING"):
                    runner.verify_overlay(root, "overlay", [row])

    def test_overlay_symlink_and_reserved_paths_refuse(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            overlay = root / "overlay"
            overlay.mkdir()
            target = root / "outside.py"
            target.write_text("x")
            (overlay / "evil.py").symlink_to(target)
            row = {"path": "evil.py", "bytes": target.stat().st_size,
                   "sha256": hashlib.sha256(target.read_bytes()).hexdigest(), "mode": 0o644}
            manifest = write_json(overlay / "overlay-files.sha256.json", {"files": [row]})
            with mock.patch.object(runner, "OVERLAY_SHA256", runner.sha_file(manifest)):
                with self.assertRaisesRegex(runner.Refusal, "NONREGULAR_MEMBER"):
                    runner.verify_overlay(root, "overlay", [row])
                with self.assertRaisesRegex(runner.Refusal, "PATH_COMPONENT_REJECTED"):
                    runner.safe_relative(root, "sealed-reserve/file", must_be_dir=False)

    def test_nonroot_guest_refuses_before_any_output_mutation(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            output = root / "future-output"
            with mock.patch.object(runner.os, "geteuid", return_value=501):
                with self.assertRaisesRegex(runner.Refusal, "ROOT_REQUIRED"):
                    runner.execute(root, root / "input-review.json", root / "execution-review.json",
                                   "future-output", ".", "overlay")
            self.assertFalse(output.exists())

    def test_export_permission_restore_makes_tree_host_readable_without_private_key(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "output"
            (root / "nested").mkdir(parents=True)
            (root / "nested/report.json").write_text("{}")
            with (mock.patch.object(runner.os, "geteuid", return_value=0),
                  mock.patch.object(runner.os, "getuid", return_value=0),
                  mock.patch.object(runner.os, "getgid", return_value=0),
                  mock.patch.dict(os.environ, {"SUDO_UID": "501", "SUDO_GID": "20"}),
                  mock.patch.object(runner.os, "chown") as chown):
                result = runner.restore_export_permissions(root)
            self.assertEqual(result["owner_uid"], 501)
            self.assertEqual(result["owner_gid"], 20)
            self.assertEqual(result["status"], "HOST_EXPORT_PERMISSIONS_RESTORED")
            self.assertEqual((root.stat().st_mode & 0o777), 0o750)
            self.assertEqual((root / "nested").stat().st_mode & 0o777, 0o750)
            self.assertEqual((root / "nested/report.json").stat().st_mode & 0o777, 0o640)
            self.assertGreaterEqual(chown.call_count, 3)

    def test_export_permission_restore_refuses_any_retained_tls_key(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "output"
            root.mkdir()
            (root / "server-key.pem").write_text("test key")
            with mock.patch.object(runner.os, "geteuid", return_value=0):
                with self.assertRaisesRegex(runner.Refusal, "TLS_PRIVATE_KEY_REMAINS"):
                    runner.restore_export_permissions(root)

    def test_unprivileged_mount_permissions_are_explicit(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            output, tls = root / "output", root / "tls"
            output.mkdir(); tls.mkdir()
            cert, key, setup = tls / "cert", tls / "key", tls / "setup"
            for path in (cert, key, setup):
                path.write_text("test")
            with mock.patch.object(runner.os, "chown") as chown:
                runner.set_fixture_permissions(output, tls, cert, key, setup)
            self.assertEqual(chown.call_count, 5)
            self.assertEqual((output.stat().st_mode & 0o777), 0o770)
            self.assertEqual((tls.stat().st_mode & 0o777), 0o700)
            self.assertEqual((key.stat().st_mode & 0o777), 0o600)
            self.assertEqual((cert.stat().st_mode & 0o777), 0o644)
            self.assertEqual((setup.stat().st_mode & 0o777), 0o644)

    def test_container_is_cleaned_after_run_error(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            calls = []
            def fake(command, **kwargs):
                calls.append(command)
                if command[0] == "docker" and command[1] == "run":
                    raise subprocess.TimeoutExpired(command, 1)
                return 0
            rc, cleanup = runner._run_container_with_cleanup(
                "docker", "phase-b-test", ["docker", "run", "--name", "phase-b-test"],
                root, fake)
            self.assertEqual(rc, 125)
            self.assertEqual(len(calls), 2)
            self.assertEqual(calls[-1], ["docker", "rm", "-f", "phase-b-test"])
            self.assertTrue(cleanup["attempted"])
            self.assertTrue(cleanup["succeeded"])

    def test_parent_exit_with_orphan_child_closes_owned_process_group(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            marker = root / "orphan-survived"
            child = ("import signal,time,pathlib; "
                     "signal.signal(signal.SIGTERM, signal.SIG_IGN); "
                     "time.sleep(1.5); pathlib.Path(" + repr(str(marker)) +
                     ").write_text('survived'); time.sleep(20)")
            parent = ("import subprocess,sys; "
                      "subprocess.Popen([sys.executable,'-c'," + repr(child) + "])")
            stdout, stderr = root / "stdout.log", root / "stderr.log"
            rc = runner._run([sys.executable, "-c", parent], timeout=5,
                             stdout_path=stdout, stderr_path=stderr, cap_bytes=4096)
            self.assertEqual(rc, 125)
            time.sleep(1.7)
            self.assertFalse(marker.exists())

    def test_bounded_subprocess_log_overflow_terminates_and_refuses(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            stdout, stderr = root / "stdout.log", root / "stderr.log"
            code = "import os; os.write(1, b'x' * 1000000)"
            result = runner._run([sys.executable, "-c", code], timeout=10,
                                 stdout_path=stdout, stderr_path=stderr, cap_bytes=512)
            self.assertEqual(result, 125)
            self.assertLessEqual(stdout.stat().st_size, 512)


if __name__ == "__main__":
    unittest.main()
