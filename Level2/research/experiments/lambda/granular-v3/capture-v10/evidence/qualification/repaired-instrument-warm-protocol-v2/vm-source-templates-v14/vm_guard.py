#!/usr/bin/env python3
"""Bound one QEMU host invocation and retain a truthful termination receipt.

This wrapper records the host process lifecycle only. A zero exit code does not
mean that guest qualification passed; the guest result archive is authoritative.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import tempfile
import time
from typing import Any


MAX_ALLOWED_SECONDS = 5400
QMP_READ_LIMIT = 64 * 1024
QMP_CONNECT_TIMEOUT = 3.0
QMP_COMMAND_TIMEOUT = 5.0
QMP_MAX_INTERLEAVED_EVENTS = 32
POWERDOWN_GRACE_SECONDS = 60.0
QUIT_GRACE_SECONDS = 10.0
KILL_GRACE_SECONDS = 10.0


def utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def atomic_json(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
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


def redacted_argv(argv: list[str]) -> list[str]:
    """Keep command identity while masking conventional credential arguments."""
    result: list[str] = []
    hide_next = False
    sensitive = re.compile(r"(?i)(password|passwd|token|secret|credential|access.?key|private.?key)")
    for arg in argv:
        if hide_next:
            result.append("<redacted>")
            hide_next = False
            continue
        if arg.startswith("-") and sensitive.search(arg):
            result.append(arg)
            if "=" in arg:
                result[-1] = arg.split("=", 1)[0] + "=<redacted>"
            else:
                hide_next = True
            continue
        if "=" in arg and sensitive.search(arg.split("=", 1)[0]):
            result.append(arg.split("=", 1)[0] + "=<redacted>")
            continue
        result.append(arg)
    return result


def qmp_socket_path(work: Path, pointer_file: Path) -> tuple[Path, str]:
    candidate = pointer_file.absolute()
    if candidate.is_symlink():
        raise ValueError("QMP path pointer must not be a symlink")
    pointer = candidate.resolve(strict=True)
    try:
        pointer.relative_to(work)
    except ValueError as exc:
        raise ValueError("QMP path pointer must be inside WORK") from exc
    if pointer.is_symlink() or not pointer.is_file():
        raise ValueError("QMP path pointer must be a regular non-symlink file")
    raw = pointer.read_text(encoding="utf-8")
    if not raw.endswith("\n") or raw.count("\n") != 1:
        raise ValueError("QMP path pointer must contain exactly one newline-terminated path")
    qmp_path = raw[:-1]
    if (not qmp_path.startswith("/tmp/edinburgh-qual-") or not qmp_path.endswith(".sock")
            or len(qmp_path.encode("utf-8")) >= 100 or "/../" in qmp_path):
        raise ValueError("QMP path must be a short /tmp/edinburgh-qual-*.sock Unix socket path")
    return pointer, qmp_path


def qmp_exchange(path: str, command: dict[str, Any]) -> dict[str, Any]:
    """Connect only to a filesystem Unix socket and return one bounded reply."""
    client = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    client.settimeout(QMP_CONNECT_TIMEOUT)
    try:
        client.connect(path)
        greeting = recv_qmp_line(client)
        client.settimeout(QMP_COMMAND_TIMEOUT)
        client.sendall(b'{"execute":"qmp_capabilities"}\r\n')
        capability_reply, capability_events = recv_qmp_response(client)
        client.sendall((json.dumps(command, separators=(",", ":")) + "\r\n").encode("utf-8"))
        command_reply, command_events = recv_qmp_response(client)
        return {
            "socket_path": path,
            "greeting": parse_qmp_json(greeting),
            "capabilities": capability_reply,
            "command": command,
            "response": command_reply,
            "interleaved_events": capability_events + command_events,
        }
    finally:
        client.close()


def recv_qmp_line(client: socket.socket) -> bytes:
    data = bytearray()
    while len(data) < QMP_READ_LIMIT:
        byte = client.recv(1)
        if not byte:
            raise ConnectionError("QMP closed connection before a complete response line")
        if byte == b"\n":
            return bytes(data).strip()
        data.extend(byte)
    raise ValueError("QMP response exceeded bounded line length")


def recv_qmp_response(client: socket.socket) -> tuple[Any, list[Any]]:
    events: list[Any] = []
    total_bytes = 0
    for _ in range(QMP_MAX_INTERLEAVED_EVENTS + 1):
        raw = recv_qmp_line(client)
        total_bytes += len(raw)
        if total_bytes > QMP_READ_LIMIT:
            raise ValueError("QMP response and interleaved events exceeded aggregate bound")
        decoded = parse_qmp_json(raw)
        if isinstance(decoded, dict) and ("return" in decoded or "error" in decoded):
            return decoded, events
        events.append(decoded)
    raise ValueError("QMP sent too many interleaved events without a command response")


def parse_qmp_json(raw: bytes) -> Any:
    return json.loads(raw.decode("utf-8"))


def qmp_command(path: str, execute: str) -> dict[str, Any]:
    return qmp_exchange(path, {"execute": execute})


def wait_until_exit(proc: subprocess.Popen[bytes], seconds: float) -> int | None:
    try:
        return proc.wait(timeout=max(0.0, seconds))
    except subprocess.TimeoutExpired:
        return None


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--phase", required=True, help="unique run phase label, such as provision or offline")
    parser.add_argument("--work", required=True, type=Path, help="existing per-run WORK directory")
    parser.add_argument("--max-seconds", required=True, type=int, help="hard host-process deadline (1..5400 seconds)")
    parser.add_argument("--qmp-path-file", required=True, type=Path, help="WORK file containing the short QMP Unix socket path")
    parser.add_argument("--receipt", type=Path, help="receipt path; defaults to WORK/host-guard-PHASE.json")
    parser.add_argument("--stdout", type=Path, help="stdout log path; defaults to WORK/host-guard-PHASE.stdout.log")
    parser.add_argument("--stderr", type=Path, help="stderr log path; defaults to WORK/host-guard-PHASE.stderr.log")
    parser.add_argument("command", nargs=argparse.REMAINDER, help="command argv after --")
    return parser


def run(args: argparse.Namespace) -> int:
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", args.phase):
        raise ValueError("phase must be a short filename-safe label")
    if not 1 <= args.max_seconds <= MAX_ALLOWED_SECONDS:
        raise ValueError(f"--max-seconds must be between 1 and {MAX_ALLOWED_SECONDS}")
    work = args.work.resolve(strict=True)
    if not work.is_dir():
        raise ValueError("WORK must be an existing directory")
    pointer = args.qmp_path_file if args.qmp_path_file.is_absolute() else work / args.qmp_path_file
    pointer, qmp_path = qmp_socket_path(work, pointer)
    command = list(args.command)
    if command and command[0] == "--":
        command.pop(0)
    if not command or not command[0]:
        raise ValueError("supply a command after --")

    receipt_path = (args.receipt or work / f"host-guard-{args.phase}.json").resolve()
    stdout_path = (args.stdout or work / f"host-guard-{args.phase}.stdout.log").resolve()
    stderr_path = (args.stderr or work / f"host-guard-{args.phase}.stderr.log").resolve()
    output_paths = (receipt_path, stdout_path, stderr_path)
    if len(set(output_paths)) != len(output_paths):
        raise ValueError("receipt and log paths must be distinct")
    for path in output_paths:
        if path.exists():
            raise FileExistsError(f"refusing to overwrite existing host guard output: {path}")
    for path in output_paths:
        path.parent.mkdir(parents=True, exist_ok=True)

    started_wall = utc_now()
    started_monotonic_ns = time.monotonic_ns()
    status: dict[str, Any] = {
        "schema_version": 1,
        "phase": args.phase,
        "status": "STARTED",
        "scope": "host QEMU wrapper lifecycle only; guest pass/fail is not inferred from this process status",
        "started_utc": started_wall,
        "ended_utc": None,
        "duration_monotonic_ns": None,
        "host_pid": None,
        "process_exit_code": None,
        "process_reaped": None,
        "max_seconds": args.max_seconds,
        "deadline_seconds": args.max_seconds,
        "command_argv": redacted_argv(command),
        "qmp_path_file": str(pointer),
        "qmp_socket_path": qmp_path,
        "qmp_responses": [],
        "termination_actions": [],
        "stdout_log": str(stdout_path),
        "stderr_log": str(stderr_path),
    }
    # Reserve all three paths before launch so retries cannot clobber evidence.
    with open(stdout_path, "xb") as stdout_log, open(stderr_path, "xb") as stderr_log:
        stdout_log.flush()
        stderr_log.flush()
        os.fsync(stdout_log.fileno())
        os.fsync(stderr_log.fileno())
        atomic_json(receipt_path, status)
        proc: subprocess.Popen[bytes] | None = None
        try:
            proc = subprocess.Popen(command, cwd=work, stdout=stdout_log, stderr=stderr_log)
            status["host_pid"] = proc.pid
            status["status"] = "RUNNING"
            atomic_json(receipt_path, status)
            exit_code = wait_until_exit(proc, args.max_seconds)
            if exit_code is None:
                status["status"] = "DEADLINE_EXCEEDED_SHUTDOWN_REQUESTED"
                status["termination_actions"].append({"action": "deadline_reached", "at_utc": utc_now()})
                atomic_json(receipt_path, status)
                for label, execute in (("system_powerdown", "system_powerdown"),):
                    try:
                        response = qmp_command(qmp_path, execute)
                        response["action"] = label
                        response["at_utc"] = utc_now()
                        status["qmp_responses"].append(response)
                    except Exception as error:  # Preserve failed QMP evidence and continue bounded escalation.
                        status["qmp_responses"].append({"action": label, "error": f"{type(error).__name__}: {error}", "at_utc": utc_now()})
                status["termination_actions"].append({"action": "qmp_system_powerdown", "at_utc": utc_now()})
                atomic_json(receipt_path, status)
                exit_code = wait_until_exit(proc, POWERDOWN_GRACE_SECONDS)
                if exit_code is None:
                    try:
                        response = qmp_command(qmp_path, "quit")
                        response["action"] = "quit"
                        response["at_utc"] = utc_now()
                        status["qmp_responses"].append(response)
                    except Exception as error:
                        status["qmp_responses"].append({"action": "quit", "error": f"{type(error).__name__}: {error}", "at_utc": utc_now()})
                    status["termination_actions"].append({"action": "qmp_quit_after_powerdown_grace", "at_utc": utc_now()})
                    atomic_json(receipt_path, status)
                    exit_code = wait_until_exit(proc, QUIT_GRACE_SECONDS)
                if exit_code is None:
                    status["termination_actions"].append({"action": "popen_handle_kill_after_qmp_escalation", "at_utc": utc_now()})
                    atomic_json(receipt_path, status)
                    proc.kill()
                    exit_code = wait_until_exit(proc, KILL_GRACE_SECONDS)
                status["status"] = "FAILED_DEADLINE"
            else:
                status["status"] = "PROCESS_EXITED" if exit_code == 0 else "PROCESS_EXITED_NONZERO"
            status["process_exit_code"] = exit_code
        except BaseException as error:
            status["status"] = "HOST_WRAPPER_ERROR"
            status["error"] = f"{type(error).__name__}: {error}"
            if proc is not None and proc.poll() is None:
                status["termination_actions"].append({"action": "popen_handle_kill_after_wrapper_error", "at_utc": utc_now()})
                proc.kill()
                status["process_exit_code"] = proc.wait(timeout=KILL_GRACE_SECONDS)
            raise
        finally:
            if proc is not None and status["process_exit_code"] is None:
                status["process_exit_code"] = proc.poll()
            if proc is not None:
                status["process_reaped"] = proc.poll() is not None
            status["ended_utc"] = utc_now()
            status["duration_monotonic_ns"] = time.monotonic_ns() - started_monotonic_ns
            stdout_log.flush()
            stderr_log.flush()
            os.fsync(stdout_log.fileno())
            os.fsync(stderr_log.fileno())
            atomic_json(receipt_path, status)
    if status["status"] == "FAILED_DEADLINE":
        return 124
    if status["status"] == "HOST_WRAPPER_ERROR":
        return 125
    return 0 if status["process_exit_code"] == 0 else 1


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    try:
        return run(args)
    except Exception as error:
        print(f"vm_guard: {type(error).__name__}: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
