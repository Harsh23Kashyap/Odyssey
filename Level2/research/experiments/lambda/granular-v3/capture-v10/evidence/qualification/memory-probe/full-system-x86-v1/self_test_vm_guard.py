#!/usr/bin/env python3
"""Reproducible, isolated unit tests for vm_guard; never launches QEMU."""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock


HERE = Path(__file__).resolve().parent
VM_GUARD_PATH = HERE / "vm_guard.py"


def load_vm_guard():
    spec = importlib.util.spec_from_file_location("edinburgh_vm_guard_selftest", VM_GUARD_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError("cannot load vm_guard.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


VM = load_vm_guard()


def ns(work: Path, phase: str, command: list[str], pointer: Path | None = None):
    return argparse.Namespace(
        phase=phase,
        work=work,
        max_seconds=3,
        qmp_path_file=pointer or Path("qmp-path.txt"),
        receipt=None,
        stdout=None,
        stderr=None,
        command=command,
    )


class VmGuardTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="vm-guard-selftest-")
        self.work = Path(self.temp.name)
        (self.work / "qmp-path.txt").write_text("/tmp/edinburgh-qual-selftest.sock\n", encoding="utf-8")

    def tearDown(self):
        self.temp.cleanup()

    def test_normal_fake_process_and_existing_output_refusal(self):
        command = [
            sys.executable,
            "-c",
            "from pathlib import Path; import sys; assert Path(sys.argv[1]).exists(); print('fake child observed prelaunch receipt')",
            str(self.work / "host-guard-normal.json"),
        ]
        args = ns(self.work, "normal", command)
        self.assertEqual(VM.run(args), 0)
        receipt = json.loads((self.work / "host-guard-normal.json").read_text(encoding="utf-8"))
        self.assertEqual(receipt["status"], "PROCESS_EXITED")
        self.assertEqual(receipt["process_exit_code"], 0)
        self.assertTrue(receipt["process_reaped"])
        self.assertIn("guest pass/fail is not inferred", receipt["scope"])
        self.assertIn("fake child observed prelaunch receipt", (self.work / "host-guard-normal.stdout.log").read_text(encoding="utf-8"))
        with self.assertRaises(FileExistsError):
            VM.run(args)

    def test_path_pointer_outside_work_rejected(self):
        outside = Path(self.temp.name).parent / f"vm-guard-pointer-{os.getpid()}.txt"
        try:
            outside.write_text("/tmp/edinburgh-qual-outside.sock\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                VM.run(ns(self.work, "outside", [sys.executable, "-c", "pass"], outside))
        finally:
            outside.unlink(missing_ok=True)

    def test_deadline_escalation_only_targets_owned_fake_child_and_stub_qmp(self):
        command = [sys.executable, "-c", "import time; time.sleep(30)"]
        args = ns(self.work, "deadline", command)
        calls = []

        def stub_qmp(path, execute):
            self.assertEqual(path, "/tmp/edinburgh-qual-selftest.sock")
            calls.append(execute)
            return {"socket_path": path, "command": {"execute": execute}, "response": {"return": {}}}

        with mock.patch.object(VM, "qmp_command", side_effect=stub_qmp), \
             mock.patch.object(VM, "POWERDOWN_GRACE_SECONDS", 0.01), \
             mock.patch.object(VM, "QUIT_GRACE_SECONDS", 0.01), \
             mock.patch.object(VM, "KILL_GRACE_SECONDS", 2.0):
            self.assertEqual(VM.run(args), 124)

        receipt = json.loads((self.work / "host-guard-deadline.json").read_text(encoding="utf-8"))
        self.assertEqual(calls, ["system_powerdown", "quit"])
        self.assertEqual(receipt["status"], "FAILED_DEADLINE")
        self.assertTrue(receipt["process_reaped"])
        self.assertIsNotNone(receipt["process_exit_code"])
        self.assertEqual([item["action"] for item in receipt["qmp_responses"]], calls)
        self.assertIn("popen_handle_kill_after_qmp_escalation", [item["action"] for item in receipt["termination_actions"]])

    def test_qmp_interleaved_event_mock(self):
        class FakeSocket:
            def __init__(self, content: bytes):
                self.content = bytearray(content)

            def recv(self, size: int) -> bytes:
                self.assert_one_byte(size)
                if not self.content:
                    return b""
                byte = bytes(self.content[:1])
                del self.content[:1]
                return byte

            @staticmethod
            def assert_one_byte(size):
                if size != 1:
                    raise AssertionError("QMP line reader must stay byte-bounded")

        fake = FakeSocket(
            b'{"event":{"name":"SHUTDOWN"}}\r\n'
            b'{"return":{}}\r\n'
        )
        response, events = VM.recv_qmp_response(fake)
        self.assertEqual(response, {"return": {}})
        self.assertEqual(events, [{"event": {"name": "SHUTDOWN"}}])


def utc_now():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def digest_file(path: Path) -> dict[str, object]:
    data = path.read_bytes()
    return {"path": path.name, "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def atomic_json(path: Path, value: dict[str, object]) -> None:
    temporary = path.with_name(path.name + ".partial")
    with temporary.open("x", encoding="utf-8") as stream:
        json.dump(value, stream, indent=2, sort_keys=True)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)


def run_recorded(output: Path) -> int:
    if output.exists():
        raise FileExistsError(f"refusing to reuse self-test evidence directory {output}")
    output.mkdir(parents=True)
    stdout_path = output / "stdout.log"
    stderr_path = output / "stderr.log"
    receipt_path = output / "receipt.json"
    started_ns = time.monotonic_ns()
    started = {
        "schema_version": 1,
        "phase": "vm-guard-self-test",
        "status": "STARTED",
        "started_utc": utc_now(),
        "host_pid": None,
        "command_argv": [sys.executable, str(Path(__file__).resolve()), "--worker"],
        "scope": "fake child processes and mocked QMP only; no QEMU or VM socket",
        "tests_source": digest_file(Path(__file__).resolve()),
        "vm_guard_source": digest_file(VM_GUARD_PATH),
        "stdout_log": str(stdout_path),
        "stderr_log": str(stderr_path),
    }
    with stdout_path.open("xb") as stdout, stderr_path.open("xb") as stderr:
        stdout.flush()
        stderr.flush()
        os.fsync(stdout.fileno())
        os.fsync(stderr.fileno())
        atomic_json(receipt_path, started)
        status = "FAILED"
        exit_code = None
        try:
            proc = subprocess.Popen(started["command_argv"], cwd=HERE, stdout=stdout, stderr=stderr)
            started["host_pid"] = proc.pid
            started["status"] = "RUNNING"
            atomic_json(receipt_path, started)
            try:
                exit_code = proc.wait(timeout=30)
            except subprocess.TimeoutExpired:
                proc.kill()
                exit_code = proc.wait(timeout=5)
                status = "FAILED_TEST_TIMEOUT"
            else:
                status = "SUCCEEDED" if exit_code == 0 else "FAILED"
        except BaseException as error:
            started["error"] = f"{type(error).__name__}: {error}"
            status = "FAILED_RUNNER_ERROR"
            raise
        finally:
            stdout.flush()
            stderr.flush()
            os.fsync(stdout.fileno())
            os.fsync(stderr.fileno())
            finished = dict(started)
            finished.update({
                "status": status,
                "ended_utc": utc_now(),
                "duration_monotonic_ns": time.monotonic_ns() - started_ns,
                "process_exit_code": exit_code,
                "stdout": digest_file(stdout_path),
                "stderr": digest_file(stderr_path),
            })
            atomic_json(receipt_path, finished)
    return 0 if status == "SUCCEEDED" else 1


def main() -> int:
    if sys.argv[1:] == ["--worker"]:
        suite = unittest.defaultTestLoader.loadTestsFromTestCase(VmGuardTests)
        result = unittest.TextTestRunner(stream=sys.stdout, verbosity=2).run(suite)
        return 0 if result.wasSuccessful() else 1
    if len(sys.argv) == 3 and sys.argv[1] == "--record-dir":
        try:
            return run_recorded(Path(sys.argv[2]).resolve())
        except Exception as error:
            print(f"self_test_vm_guard: {type(error).__name__}: {error}", file=sys.stderr)
            return 2
    print(f"usage: {Path(sys.argv[0]).name} --record-dir NEW_EVIDENCE_DIR", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
