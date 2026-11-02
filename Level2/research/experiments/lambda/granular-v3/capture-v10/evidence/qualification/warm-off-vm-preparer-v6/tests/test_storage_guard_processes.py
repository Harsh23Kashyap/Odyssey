"""Bounded process-level tests using only test-owned local process groups."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
import storage_guard


class StorageGuardProcessTests(unittest.TestCase):
    def args(self, work, command):
        return type("Args", (), {
            "floor_bytes": 48 * 1024**3,
            "start_headroom_bytes": 1024**3,
            "stop_headroom_bytes": 512 * 1024**2,
            "poll_ms": 100,
            "work": work,
            "root": work,
            "receipt": Path("receipt.json"),
            "cancel_receipt": Path("cancel.json"),
            "stdout": Path("stdout.log"),
            "stderr": Path("stderr.log"),
            "command": command,
        })()

    def wait_for(self, path, deadline):
        while time.monotonic() < deadline:
            if path.exists():
                return
            time.sleep(0.01)
        self.fail(f"timed out waiting for test-owned process marker {path.name}")

    def test_below_margin_terminates_owned_parent_and_grandchild(self):
        with tempfile.TemporaryDirectory(prefix="storage-guard-test-") as tmp:
            work = Path(tmp)
            parent = work / "parent.py"
            child = work / "grandchild.py"
            child.write_text(
                "import os,signal,sys,time\n"
                "from pathlib import Path\n"
                "marker=Path(sys.argv[1])\n"
                "signal.signal(signal.SIGTERM, lambda *_: (marker.write_text('term'), sys.exit(0)))\n"
                "marker.with_suffix('.pid').write_text(str(os.getpid()))\n"
                "time.sleep(2)\n", encoding="utf-8")
            parent.write_text(
                "import os,signal,subprocess,sys,time\n"
                "from pathlib import Path\n"
                "root=Path(sys.argv[1])\n"
                "signal.signal(signal.SIGTERM, lambda *_: (root.joinpath('parent.term').write_text('term'), sys.exit(0)))\n"
                "p=subprocess.Popen([sys.executable,str(root/'grandchild.py'),str(root/'grandchild.marker')])\n"
                "root.joinpath('parent.pid').write_text(f'{os.getpid()} {os.getpgrp()}')\n"
                "root.joinpath('ready').write_text('ready')\n"
                "time.sleep(2)\n", encoding="utf-8")
            floor = 48 * 1024**3
            high = floor + 1024**3
            low = floor + 512 * 1024**2 - 1
            calls = 0

            def free_bytes():
                nonlocal calls
                calls += 1
                if calls <= 2:
                    return high
                self.wait_for(work / "ready", time.monotonic() + 1.5)
                self.wait_for(work / "grandchild.pid", time.monotonic() + 1.5)
                return low

            started = time.monotonic()
            rc = storage_guard.run(
                self.args(work, [sys.executable, str(parent), str(work)]),
                free_bytes_fn=free_bytes, terminate_grace_seconds=1)
            self.assertLess(time.monotonic() - started, 3.0)
            self.assertEqual(rc, 124)
            cancel = json.loads((work / "cancel.json").read_text())
            receipt = json.loads((work / "receipt.json").read_text())
            self.assertEqual(cancel["status"], "CANCELLED_STORAGE_FLOOR")
            self.assertIs(cancel["storage_threshold_crossed"], True)
            self.assertEqual(cancel["cancel_free_bytes"], low)
            self.assertEqual(receipt["termination_signal"], "SIGTERM")
            self.assertTrue((work / "parent.term").exists())
            self.assertTrue((work / "grandchild.marker").exists())
            parent_pid = int((work / "parent.pid").read_text().split()[0])
            grandchild_pid = int((work / "grandchild.pid").read_text())
            self.assertEqual(receipt["child_process_group"], parent_pid)
            deadline = time.monotonic() + 0.5
            for pid in (parent_pid, grandchild_pid):
                while time.monotonic() < deadline:
                    result = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)],
                                            capture_output=True, text=True, timeout=0.2)
                    state = result.stdout.strip()
                    if not state or state.startswith("Z"):
                        break
                    time.sleep(0.01)
                self.assertTrue(not state or state.startswith("Z"), f"owned pid {pid} still running: {state}")

    def test_normal_child_exit_has_no_storage_cancel_receipt(self):
        with tempfile.TemporaryDirectory(prefix="storage-guard-normal-") as tmp:
            work = Path(tmp)
            floor = 48 * 1024**3
            rc = storage_guard.run(
                self.args(work, [sys.executable, "-c", "print('normal-exit')"]),
                free_bytes_fn=lambda: floor + 1024**3)
            self.assertEqual(rc, 0)
            receipt = json.loads((work / "receipt.json").read_text())
            self.assertEqual(receipt["status"], "PROCESS_EXITED")
            self.assertFalse((work / "cancel.json").exists())
            self.assertIn("normal-exit", (work / "stdout.log").read_text())

    def test_residual_grandchild_is_killed_after_leader_exits(self):
        with tempfile.TemporaryDirectory(prefix="storage-guard-residual-") as tmp:
            work = Path(tmp)
            child = work / "stubborn.py"
            child.write_text(
                "import os,signal,sys,time\n"
                "from pathlib import Path\n"
                "root=Path(sys.argv[1])\n"
                "signal.signal(signal.SIGTERM, signal.SIG_IGN)\n"
                "root.joinpath('stubborn.pid').write_text(str(os.getpid()))\n"
                "root.joinpath('stubborn.ready').write_text('ready')\n"
                "time.sleep(2)\n", encoding="utf-8")
            parent = work / "leader.py"
            parent.write_text(
                "import os,signal,subprocess,sys,time\n"
                "from pathlib import Path\n"
                "root=Path(sys.argv[1])\n"
                "p=subprocess.Popen([sys.executable,str(root/'stubborn.py'),str(root)])\n"
                "root.joinpath('leader.pid').write_text(str(os.getpid()))\n"
                "signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))\n"
                "root.joinpath('leader.ready').write_text('ready')\n"
                "time.sleep(2)\n", encoding="utf-8")
            floor = 48 * 1024**3
            calls = 0

            def free_bytes():
                nonlocal calls
                calls += 1
                if calls <= 2:
                    return floor + 1024**3
                self.wait_for(work / "leader.ready", time.monotonic() + 1.0)
                self.wait_for(work / "stubborn.ready", time.monotonic() + 1.0)
                return floor + 512 * 1024**2 - 1

            started = time.monotonic()
            rc = storage_guard.run(
                self.args(work, [sys.executable, str(parent), str(work)]),
                free_bytes_fn=free_bytes, terminate_grace_seconds=0.5)
            self.assertLess(time.monotonic() - started, 3.0)
            self.assertEqual(rc, 124)
            receipt = json.loads((work / "receipt.json").read_text())
            self.assertEqual(receipt["termination_signal"], "SIGKILL")
            leader_pid = int((work / "leader.pid").read_text())
            stubborn_pid = int((work / "stubborn.pid").read_text())
            self.assertEqual(receipt["child_process_group"], leader_pid)
            deadline = time.monotonic() + 0.5
            for pid in (leader_pid, stubborn_pid):
                while time.monotonic() < deadline:
                    result = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)],
                                            capture_output=True, text=True, timeout=0.2)
                    state = result.stdout.strip()
                    if not state or state.startswith("Z"):
                        break
                    time.sleep(0.01)
                self.assertTrue(not state or state.startswith("Z"), f"owned pid {pid} still running: {state}")


if __name__ == "__main__":
    unittest.main()
