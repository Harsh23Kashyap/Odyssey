#!/usr/bin/env python3
"""Launch one command in a private process group under a bounded disk floor."""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import time


MIB = 1024 * 1024
GIB = 1024 * MIB
MAX_TERMINATE_SECONDS = 15


def utc_now():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def atomic_json(path: Path, value: dict):
    fd, temp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(value, stream, indent=2, sort_keys=True)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp_name, path)
        dir_fd = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(dir_fd)
        finally:
            os.close(dir_fd)
    except BaseException:
        try:
            os.unlink(temp_name)
        except FileNotFoundError:
            pass
        raise


def start_allowed(free_bytes: int, floor_bytes: int, start_headroom_bytes: int) -> bool:
    return free_bytes >= floor_bytes + start_headroom_bytes


def stop_required(free_bytes: int, floor_bytes: int, stop_headroom_bytes: int) -> bool:
    return free_bytes < floor_bytes + stop_headroom_bytes


def terminate_group(proc: subprocess.Popen, grace_seconds: int = MAX_TERMINATE_SECONDS):
    """Stop only the new session/process group created for the guarded command."""
    pgid = proc.pid
    try:
        os.killpg(pgid, signal.SIGTERM)
    except ProcessLookupError:
        pass

    # The group leader may exit while a descendant ignores SIGTERM. Keep
    # checking the owned group itself through the grace window, rather than
    # treating leader exit as proof that all launched work stopped.
    deadline = time.monotonic() + grace_seconds
    while time.monotonic() < deadline:
        proc.poll()  # Reap the leader when it exits; descendants remain grouped.
        try:
            os.killpg(pgid, 0)
        except ProcessLookupError:
            return proc.wait(timeout=max(0.1, grace_seconds)), "SIGTERM"
        time.sleep(min(0.02, max(0.0, deadline - time.monotonic())))

    # At the deadline, kill any residual member even when the leader has
    # already exited and been reaped.
    try:
        os.killpg(pgid, signal.SIGKILL)
    except ProcessLookupError:
        sent = "SIGTERM"
    else:
        sent = "SIGKILL"
    if proc.poll() is None:
        return proc.wait(timeout=max(0.1, grace_seconds)), sent
    return proc.returncode, sent


def run(args, free_bytes_fn=None, terminate_grace_seconds=MAX_TERMINATE_SECONDS):
    if args.floor_bytes <= 0 or args.stop_headroom_bytes < 0 or args.start_headroom_bytes <= args.stop_headroom_bytes:
        raise ValueError("require positive floor and start headroom greater than nonnegative stop headroom")
    if args.poll_ms != 100:
        raise ValueError("this guarded run pins a 100 ms free-space polling interval")
    if args.start_headroom_bytes != GIB or args.stop_headroom_bytes != 512 * MIB:
        raise ValueError("this guarded run pins 1 GiB launch and 512 MiB cancellation headroom")
    work = args.work.resolve(strict=True)
    root = args.root.resolve(strict=True)
    if not work.is_dir() or not root.is_dir():
        raise ValueError("--work and --root must be existing directories")
    command = list(args.command)
    if command and command[0] == "--":
        command.pop(0)
    if not command:
        raise ValueError("a command argv is required after --")
    receipt = args.receipt if args.receipt.is_absolute() else work / args.receipt
    cancel = args.cancel_receipt if args.cancel_receipt.is_absolute() else work / args.cancel_receipt
    stdout_path = args.stdout if args.stdout.is_absolute() else work / args.stdout
    stderr_path = args.stderr if args.stderr.is_absolute() else work / args.stderr
    for path in (receipt, cancel, stdout_path, stderr_path):
        if path.exists() or path.is_symlink():
            raise FileExistsError(f"refusing existing storage guard output: {path}")
        path.parent.mkdir(parents=True, exist_ok=True)

    read_free_bytes = free_bytes_fn or (lambda: shutil.disk_usage(root).free)

    started = utc_now()
    start_free = read_free_bytes()
    state = {"schema_version": 1, "status": "NOT_STARTED",
             "scope": "outer disk guard; only child process group is terminated",
             "root": str(root), "work": str(work), "floor_bytes": args.floor_bytes,
             "start_headroom_bytes": args.start_headroom_bytes,
             "stop_headroom_bytes": args.stop_headroom_bytes,
             "stop_threshold_bytes": args.floor_bytes + args.stop_headroom_bytes,
             "poll_ms": args.poll_ms, "started_utc": started,
             "start_free_bytes": start_free, "last_free_bytes": start_free,
             "command_argv": command, "child_pid": None, "child_process_group": None,
             "process_exit_code": None, "storage_cancelled": False,
             "cancel_reason": None, "termination_signal": None,
             "ended_utc": None, "duration_monotonic_ns": None}
    start_ns = time.monotonic_ns()

    if not start_allowed(start_free, args.floor_bytes, args.start_headroom_bytes):
        state["status"] = "BLOCKED_BELOW_START_HEADROOM"
        state["cancel_reason"] = "free space below floor plus 1 GiB before launch"
        state["ended_utc"] = utc_now()
        state["duration_monotonic_ns"] = time.monotonic_ns() - start_ns
        atomic_json(cancel, {**state, "storage_threshold_crossed": False})
        atomic_json(receipt, state)
        return 125

    with stdout_path.open("xb") as stdout, stderr_path.open("xb") as stderr:
        stdout.flush()
        stderr.flush()
        os.fsync(stdout.fileno())
        os.fsync(stderr.fileno())
        proc = None
        state["status"] = "STARTING"
        atomic_json(receipt, state)
        try:
            launch_free = read_free_bytes()
            state["last_free_bytes"] = launch_free
            state["prelaunch_free_bytes"] = launch_free
            if not start_allowed(launch_free, args.floor_bytes, args.start_headroom_bytes):
                state.update({"status": "BLOCKED_BELOW_START_HEADROOM",
                              "cancel_reason": "free space fell below floor plus 1 GiB before child launch",
                              "ended_utc": utc_now()})
                atomic_json(cancel, {**state, "storage_threshold_crossed": False})
                return 125
            proc = subprocess.Popen(command, cwd=work, stdin=subprocess.DEVNULL,
                                    stdout=stdout, stderr=stderr, start_new_session=True)
            state.update({"status": "RUNNING", "child_pid": proc.pid,
                          "child_process_group": proc.pid})
            atomic_json(receipt, state)
            while proc.poll() is None:
                free = read_free_bytes()
                state["last_free_bytes"] = free
                if stop_required(free, args.floor_bytes, args.stop_headroom_bytes):
                    state.update({"status": "CANCELLED_STORAGE_FLOOR",
                                  "storage_cancelled": True,
                                  "cancel_reason": "free space crossed below 48 GiB plus 512 MiB",
                                  "cancel_free_bytes": free,
                                  "cancelled_utc": utc_now()})
                    atomic_json(cancel, {**state, "storage_threshold_crossed": True})
                    code, sent = terminate_group(proc, terminate_grace_seconds)
                    state.update({"process_exit_code": code, "termination_signal": sent})
                    break
                time.sleep(args.poll_ms / 1000)
            else:
                state["status"] = "PROCESS_EXITED" if proc.returncode == 0 else "PROCESS_EXITED_NONZERO"
                state["process_exit_code"] = proc.returncode
            if state["status"] == "RUNNING":
                state["status"] = "PROCESS_EXITED" if proc.returncode == 0 else "PROCESS_EXITED_NONZERO"
                state["process_exit_code"] = proc.returncode
        except KeyboardInterrupt:
            state.update({"status": "CANCELLED_OPERATOR_INTERRUPT",
                          "cancel_reason": "storage guard received KeyboardInterrupt",
                          "cancelled_utc": utc_now()})
            try:
                atomic_json(cancel, {**state, "storage_threshold_crossed": False})
            finally:
                if proc is not None and proc.poll() is None:
                    code, sent = terminate_group(proc, terminate_grace_seconds)
                    state.update({"process_exit_code": code, "termination_signal": sent})
        except BaseException as error:
            if proc is None:
                state.update({"status": "FAILED_TO_START",
                              "cancel_reason": f"{type(error).__name__}: {error}"})
            else:
                state.update({"status": "CANCELLED_GUARD_ERROR",
                              "cancel_reason": f"{type(error).__name__}: {error}",
                              "cancelled_utc": utc_now()})
            try:
                if proc is not None:
                    atomic_json(cancel, {**state, "storage_threshold_crossed": False})
            finally:
                if proc is not None and proc.poll() is None:
                    code, sent = terminate_group(proc, terminate_grace_seconds)
                    state.update({"process_exit_code": code, "termination_signal": sent})
            raise
        finally:
            state["last_free_bytes"] = read_free_bytes()
            state["ended_utc"] = utc_now()
            state["duration_monotonic_ns"] = time.monotonic_ns() - start_ns
            atomic_json(receipt, state)
    if state["status"] == "BLOCKED_BELOW_START_HEADROOM":
        return 125
    if state["status"].startswith("CANCELLED"):
        return 124
    return 0 if state["process_exit_code"] == 0 else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", required=True, type=Path)
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--floor-bytes", required=True, type=int)
    parser.add_argument("--start-headroom-bytes", type=int, default=GIB)
    parser.add_argument("--stop-headroom-bytes", type=int, default=512 * MIB)
    parser.add_argument("--poll-ms", type=int, default=100)
    parser.add_argument("--receipt", type=Path, default=Path("storage-guard-receipt.json"))
    parser.add_argument("--cancel-receipt", type=Path, default=Path("storage-cancel-receipt.json"))
    parser.add_argument("--stdout", type=Path, default=Path("storage-guard-command.stdout.log"))
    parser.add_argument("--stderr", type=Path, default=Path("storage-guard-command.stderr.log"))
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    try:
        return run(args)
    except Exception as error:
        print(f"storage_guard: {type(error).__name__}: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
