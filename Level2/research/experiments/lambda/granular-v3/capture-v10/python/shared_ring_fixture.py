#!/usr/bin/env python3
"""Run isolated cross-process qualification cases for telemetry-shared-ring.

This harness qualifies only the supplied ring CLI behavior. It does not inspect
or access cloud resources, campaign reserve data, or production Lambda state.
Each run creates a new output directory and snapshots the exact binary and
source bytes used. See the output manifest for every executed command/result.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import selectors
import subprocess
import sys
import time
from typing import Any


DEFAULT_TIMEOUT = 10.0
MAX_TIMEOUT = 120.0
WRITERS = 4
RECORDS_PER_WRITER = 8


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class Fixture:
    def __init__(self, binary: Path, output: Path, timeout: float, source_root: Path | None = None):
        self.binary = binary.resolve(strict=True)
        self.output = output.resolve()
        self.timeout = timeout
        self.commands: list[dict[str, Any]] = []
        self.cases: list[dict[str, Any]] = []
        if self.output.exists():
            if not self.output.is_dir() or any(self.output.iterdir()):
                raise FileExistsError(f"output must be new or an existing empty directory: {self.output}")
        else:
            self.output.mkdir(parents=True)
        self.snapshot_dir = self.output / "snapshot"
        self.snapshot_dir.mkdir()
        self.binary_snapshot = self.snapshot_dir / self.binary.name
        binary_bytes = self.binary.read_bytes()
        self.binary_snapshot.write_bytes(binary_bytes)
        crate = source_root.resolve(strict=True) if source_root is not None else Path(__file__).resolve().parents[1] / "crates" / "telemetry-shared-ring"
        if not crate.is_dir():
            raise FileNotFoundError(f"ring crate source root is not a directory: {crate}")
        repo = crate.parent.parent.parent
        sources = [crate / "Cargo.toml", crate / "src" / "lib.rs",
                   crate / "src" / "bin" / "ring_qualify.rs"]
        source_records = []
        for source in sources:
            data = source.read_bytes()
            rel = source.relative_to(repo)
            destination = self.snapshot_dir / rel
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(data)
            source_records.append({"path": str(rel), "snapshot": str(destination.relative_to(self.output)),
                                  "bytes": len(data), "sha256": sha256(data)})
        self.manifest: dict[str, Any] = {
            "schema": "shared-ring-qualification-fixture-v1",
            "scope": "isolated ring CLI behavior only; not production or 64 MiB qualification",
            "started_at": utc_now(),
            "binary": {"provided_path": str(self.binary),
                       "snapshot": str(self.binary_snapshot.relative_to(self.output)),
                       "bytes": len(binary_bytes), "sha256": sha256(binary_bytes)},
            "sources": source_records,
            "timeout_seconds": timeout,
            "cases": self.cases,
            "commands": self.commands,
            "result": "RUNNING",
        }
        self.save()

    def save(self) -> None:
        self.manifest["updated_at"] = utc_now()
        temp = self.output / "qualification.json.tmp"
        temp.write_text(json.dumps(self.manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        temp.replace(self.output / "qualification.json")
        with (self.output / "commands.jsonl").open("w", encoding="utf-8") as stream:
            for command in self.commands:
                stream.write(json.dumps(command, sort_keys=True) + "\n")

    def command(self, args: list[str], *, timeout: float | None = None,
                expect_code: int | tuple[int, ...] = 0, label: str) -> dict[str, Any]:
        limit = self.timeout if timeout is None else timeout
        started = utc_now()
        monotonic_start = time.monotonic()
        entry: dict[str, Any] = {"label": label, "argv": [str(self.binary), *args],
                                 "started_at": started, "timeout_seconds": limit}
        try:
            completed = subprocess.run([str(self.binary), *args], stdout=subprocess.PIPE,
                                       stderr=subprocess.PIPE, timeout=limit, check=False)
            stdout, stderr, code = completed.stdout, completed.stderr, completed.returncode
            timed_out = False
        except subprocess.TimeoutExpired as exc:
            stdout = exc.stdout or b""
            stderr = exc.stderr or b""
            code = None
            timed_out = True
        entry.update({"ended_at": utc_now(), "elapsed_seconds": round(time.monotonic() - monotonic_start, 6),
                      "exit_code": code, "timed_out": timed_out,
                      "stdout": stdout.decode("utf-8", "replace"),
                      "stderr": stderr.decode("utf-8", "replace"),
                      "stdout_sha256": sha256(stdout), "stderr_sha256": sha256(stderr)})
        accepted = (expect_code,) if isinstance(expect_code, int) else expect_code
        entry["expected_exit_codes"] = list(accepted)
        entry["passed"] = not timed_out and code in accepted
        self.commands.append(entry)
        self.save()
        return entry

    def case(self, name: str, passed: bool, details: dict[str, Any] | None = None) -> None:
        self.cases.append({"name": name, "passed": bool(passed), "details": details or {}, "at": utc_now()})
        self.save()

    def ring(self, name: str) -> Path:
        return self.output / f"{name}.ring"


def require(command: dict[str, Any], message: str) -> None:
    if not command["passed"]:
        raise RuntimeError(f"{message}: {command['label']} exited {command['exit_code']} "
                           f"timeout={command['timed_out']}; stderr={command['stderr']!r}")


def wait_for_claimed(process: subprocess.Popen[bytes], timeout: float) -> tuple[bytes, bytes]:
    """Read the flushed readiness line without blocking beyond the case timeout."""
    assert process.stdout is not None
    selector = selectors.DefaultSelector()
    selector.register(process.stdout, selectors.EVENT_READ)
    deadline = time.monotonic() + timeout
    captured = bytearray()
    try:
        while time.monotonic() < deadline:
            events = selector.select(max(0.0, deadline - time.monotonic()))
            if not events:
                break
            chunk = os.read(process.stdout.fileno(), 4096)
            if not chunk:
                break
            captured.extend(chunk)
            if b"claimed" in captured.lower():
                return bytes(captured), b""
    finally:
        selector.close()
    raise TimeoutError(f"consumer did not report claim within {timeout}s; stdout={captured!r}")


def record_popen(fx: Fixture, label: str, argv: list[str], process: subprocess.Popen[bytes],
                 started_at: str, start: float, stdout: bytes, stderr: bytes, code: int | None,
                 timed_out: bool = False) -> dict[str, Any]:
    entry = {"label": label, "argv": [str(fx.binary), *argv], "started_at": started_at,
             "ended_at": utc_now(), "elapsed_seconds": round(time.monotonic() - start, 6),
             "timeout_seconds": fx.timeout, "exit_code": code, "timed_out": timed_out,
             "stdout": stdout.decode("utf-8", "replace"), "stderr": stderr.decode("utf-8", "replace"),
             "stdout_sha256": sha256(stdout), "stderr_sha256": sha256(stderr),
             "expected_exit_codes": [0], "passed": not timed_out and code == 0}
    fx.commands.append(entry)
    fx.save()
    return entry


def run_cases(fx: Fixture) -> None:
    # Cross-process concurrent writers and content/checksum verification.
    path = fx.ring("cross_process")
    create = fx.command(["create", str(path), str(64)], label="cross-process-create")
    require(create, "ring create failed")
    processes = []
    for writer in range(WRITERS):
        argv = ["write-tagged", str(path), str(writer), str(RECORDS_PER_WRITER)]
        start_at, start = utc_now(), time.monotonic()
        p = subprocess.Popen([str(fx.binary), *argv], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        processes.append((writer, argv, p, start_at, start))
    writers_ok = True
    for writer, argv, process, start_at, start in processes:
        try:
            stdout, stderr = process.communicate(timeout=fx.timeout)
            code, timed_out = process.returncode, False
        except subprocess.TimeoutExpired:
            process.kill()
            stdout, stderr = process.communicate()
            code, timed_out = None, True
        entry = record_popen(fx, f"writer-{writer}", argv, process, start_at, start,
                             stdout, stderr, code, timed_out)
        writers_ok &= entry["passed"]
    require(fx.command(["close", str(path)], label="cross-process-close"), "cross-process close failed")
    verify = fx.command(["verify-tagged-read", str(path), str(WRITERS), str(RECORDS_PER_WRITER)],
                        label="cross-process-verify")
    cross_ok = writers_ok and verify["passed"] and "verified" in (verify["stdout"] + verify["stderr"]).lower()
    fx.case("four_concurrent_process_writers_tagged_checksum_verified", cross_ok,
            {"writers": WRITERS, "records_per_writer": RECORDS_PER_WRITER,
             "writer_commands_passed": writers_ok, "verifier": verify["stdout"],
             "reader_consumes_and_validates_records": True})

    # Full rejection: capacity four accepts four; fifth reservation is rejected.
    path = fx.ring("full_rejection")
    require(fx.command(["create", str(path), "4"], label="full-create"), "full ring create failed")
    full_write = fx.command(["write", str(path), "5"], expect_code=(1, 2), label="full-write-reject")
    reject_ok = not full_write["timed_out"] and "full" in (full_write["stdout"] + full_write["stderr"]).lower()
    close = fx.command(["close", str(path)], label="full-close")
    require(close, "full ring close failed")
    drain = fx.command(["read", str(path)], label="full-drain")
    full_ok = full_write["passed"] and reject_ok and drain["passed"] and "records=4" in drain["stdout"]
    fx.case("capacity_full_rejects_fifth_record_without_corrupting_prefix", full_ok,
            {"rejection_output": full_write["stderr"] or full_write["stdout"], "drain": drain["stdout"]})

    # Orderly abandonment resolves its admitted slot as an explicit tombstone.
    path = fx.ring("orderly_abandon")
    require(fx.command(["create", str(path), "8"], label="abandon-create"), "abandon ring create failed")
    abandon = fx.command(["abandon", str(path)], label="orderly-abandon")
    close = fx.command(["close", str(path)], label="abandon-close")
    drain = fx.command(["read", str(path)], label="abandon-drain")
    abandon_ok = abandon["passed"] and close["passed"] and drain["passed"] \
        and "abandoned=1" in drain["stdout"] and "producer_closed: true" in drain["stdout"].lower()
    fx.case("orderly_abandonment_is_counted_and_drains", abandon_ok,
            {"abandon": abandon["stdout"], "drain": drain["stdout"]})

    # A process crash after reservation leaves a pending position, never a false drain.
    path = fx.ring("producer_crash_pending")
    require(fx.command(["create", str(path), "8"], label="crash-create"), "crash ring create failed")
    crash = fx.command(["crash", str(path)], expect_code=(0, 70, 71), label="producer-crash")
    pending = fx.command(["read", str(path)], label="crash-pending-read")
    crash_ok = crash["passed"] and pending["passed"] \
        and "pending reservation" in pending["stdout"].lower() \
        and "stopping without claiming drain" in pending["stdout"].lower()
    fx.case("crashed_producer_leaves_pending_not_drained", crash_ok,
            {"crash_exit_code": crash["exit_code"], "reader": pending["stdout"]})

    # Exactly one consumer claim across processes.
    path = fx.ring("consumer_contention")
    require(fx.command(["create", str(path), "8"], label="consumer-create"), "consumer ring create failed")
    args = ["hold-consumer", str(path), "500"]
    started_at, start = utc_now(), time.monotonic()
    holder = subprocess.Popen([str(fx.binary), *args], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        readiness, _ = wait_for_claimed(holder, fx.timeout)
        contender = fx.command(["read", str(path)], expect_code=(1, 2), label="second-consumer-rejected")
        try:
            tail, holder_err = holder.communicate(timeout=fx.timeout)
            holder_code, timed_out = holder.returncode, False
        except subprocess.TimeoutExpired:
            holder.kill()
            tail, holder_err = holder.communicate()
            holder_code, timed_out = None, True
        holder_out = readiness + tail
    except Exception:
        holder.kill()
        holder.communicate()
        raise
    holder_entry = record_popen(fx, "consumer-holder", args, holder, started_at, start,
                                holder_out, holder_err, holder_code, timed_out)
    contention_text = (contender["stderr"] + contender["stdout"]).replace(" ", "").lower()
    contention_ok = holder_entry["passed"] and contender["passed"] \
        and contender["exit_code"] != 0 \
        and ("alreadyexists" in contention_text or "alreadyclaimed" in contention_text)
    fx.case("simultaneous_second_consumer_is_rejected", contention_ok,
            {"holder": holder_out.decode("utf-8", "replace"),
             "contender_exit": contender["exit_code"], "contender_stderr": contender["stderr"]})

    # Close with no pending slots yields a fully drained consumer.
    path = fx.ring("close_drain")
    require(fx.command(["create", str(path), "8"], label="drain-create"), "drain ring create failed")
    require(fx.command(["write", str(path), "3"], label="drain-write"), "drain writer failed")
    require(fx.command(["close", str(path)], label="drain-close"), "drain close failed")
    drained = fx.command(["read", str(path)], label="close-drain-read")
    fx.case("close_then_consumer_drains_committed_prefix", drained["passed"]
            and "records=3" in drained["stdout"] and "producer_closed: true" in drained["stdout"].lower(),
            {"reader": drained["stdout"]})

    # Header corruption and truncation must fail open before any consumer operation.
    path = fx.ring("malformed_mapping")
    require(fx.command(["create", str(path), "8"], label="malformed-create"), "malformed ring create failed")
    with path.open("r+b") as stream:
        stream.seek(0)
        stream.write(b"BROKEN!!")
    malformed = fx.command(["read", str(path)], expect_code=(1, 2), label="malformed-header-rejected")
    malformed_ok = malformed["passed"] and "invalid" in (malformed["stderr"] + malformed["stdout"]).lower()
    fx.case("malformed_mapping_header_is_rejected", malformed_ok,
            {"exit_code": malformed["exit_code"], "stderr": malformed["stderr"]})

    path = fx.ring("truncated_mapping")
    require(fx.command(["create", str(path), "8"], label="truncated-create"), "truncated ring create failed")
    path.write_bytes(path.read_bytes()[:-1])
    truncated = fx.command(["read", str(path)], expect_code=(1, 2), label="truncated-mapping-rejected")
    truncated_ok = truncated["passed"] and bool(truncated["stderr"] or truncated["stdout"])
    fx.case("truncated_mapping_is_rejected", truncated_ok,
            {"exit_code": truncated["exit_code"], "stderr": truncated["stderr"]})

    # Invalid budget is rejected before producer state changes.
    path = fx.ring("publish_invalid_budget")
    require(fx.command(["create", str(path), "4"], label="publish-invalid-create"),
            "invalid-budget ring create failed")
    invalid = fx.command(["publish", str(path), "1", "101"], expect_code=(2,),
                         label="publish-invalid-budget")
    invalid_text = invalid["stderr"] + invalid["stdout"]
    require(fx.command(["close", str(path)], label="publish-invalid-close"),
            "invalid-budget ring close failed")
    invalid_drain = fx.command(["read", str(path)], label="publish-invalid-readback")
    invalid_ok = invalid["passed"] and "publish failed: invalid_wait; max_wait_ms=100" in invalid_text \
        and invalid_drain["passed"] and "reserved: 0" in invalid_drain["stdout"] \
        and "committed: 0" in invalid_drain["stdout"] \
        and "overflow: false" in invalid_drain["stdout"] \
        and "incomplete: false" in invalid_drain["stdout"]
    fx.case("publish_budget_over_100ms_rejected_without_mutation", invalid_ok,
            {"diagnostic": invalid_text, "readback": invalid_drain["stdout"]})

    # A full ring expires at the requested wait, reports actual elapsed time,
    # marks overflow sticky, and leaves the committed prefix consumable.
    path = fx.ring("publish_full_deadline")
    require(fx.command(["create", str(path), "2"], label="publish-full-create"),
            "full-deadline ring create failed")
    require(fx.command(["write", str(path), "2"], label="publish-full-fill"),
            "full-deadline ring fill failed")
    expired = fx.command(["publish", str(path), "1", "20"], expect_code=(2,), timeout=1.0,
                         label="publish-full-expiry")
    elapsed_match = re.search(r"full retries=(\d+) elapsed_ns=(\d+)", expired["stderr"])
    require(fx.command(["close", str(path)], label="publish-full-close"),
            "full-deadline ring close failed")
    prefix = fx.command(["read", str(path)], label="publish-full-drain")
    expiry_ok = expired["passed"] and expired["elapsed_seconds"] < 1.0 \
        and elapsed_match is not None and int(elapsed_match.group(1)) > 0 \
        and int(elapsed_match.group(2)) >= 20_000_000 \
        and prefix["passed"] and "records=2" in prefix["stdout"] \
        and "overflow: true" in prefix["stdout"] and "incomplete: true" in prefix["stdout"]
    fx.case("publish_full_wait_reports_elapsed_marks_overflow_and_preserves_prefix", expiry_ok,
            {"elapsed_seconds": expired["elapsed_seconds"], "failure_diagnostic": expired["stderr"],
             "reported_retries": int(elapsed_match.group(1)) if elapsed_match else None,
             "reported_elapsed_ns": int(elapsed_match.group(2)) if elapsed_match else None,
             "drain": prefix["stdout"],
             "timing_is_observed_and_cooperative_not_a_hard_os_deadline": True})

    # Zero wait still allows immediate admissions into currently available slots.
    path = fx.ring("publish_zero_wait_available")
    require(fx.command(["create", str(path), "4"], label="publish-zero-create"),
            "zero-wait ring create failed")
    immediate = fx.command(["publish", str(path), "4", "0"], label="publish-zero-fill")
    require(fx.command(["close", str(path)], label="publish-zero-close"),
            "zero-wait ring close failed")
    immediate_drain = fx.command(["read", str(path)], label="publish-zero-drain")
    immediate_ok = immediate["passed"] and "publish complete count=4" in immediate["stdout"] \
        and "committed: 4" in immediate["stdout"] and "overflow: false" in immediate["stdout"] \
        and "incomplete: false" in immediate["stdout"] and immediate_drain["passed"] \
        and "records=4" in immediate_drain["stdout"]
    fx.case("publish_zero_wait_fills_available_slots", immediate_ok,
            {"publish": immediate["stdout"], "drain": immediate_drain["stdout"]})


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", required=True, type=Path, help="built ring_qualify executable")
    parser.add_argument("--output", required=True, type=Path, help="new, unique evidence directory")
    parser.add_argument("--source-root", type=Path,
                        help="read-only telemetry-shared-ring crate source directory; defaults to this repository")
    parser.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT,
                        help=f"per subprocess timeout in seconds (default {DEFAULT_TIMEOUT:g})")
    args = parser.parse_args()
    if not (0 < args.timeout <= MAX_TIMEOUT):
        parser.error(f"--timeout must be >0 and <= {MAX_TIMEOUT:g} seconds")
    try:
        fixture = Fixture(args.binary, args.output, args.timeout, args.source_root)
        run_cases(fixture)
        fixture.manifest["finished_at"] = utc_now()
        fixture.manifest["result"] = "PASS" if all(case["passed"] for case in fixture.cases) else "FAIL"
        fixture.save()
        print(json.dumps({"result": fixture.manifest["result"], "output": str(fixture.output),
                          "cases_passed": sum(case["passed"] for case in fixture.cases),
                          "cases_total": len(fixture.cases)}, sort_keys=True))
        return 0 if fixture.manifest["result"] == "PASS" else 1
    except Exception as error:
        if "fixture" in locals():
            fixture.manifest["finished_at"] = utc_now()
            fixture.manifest["result"] = "ERROR"
            fixture.manifest["error"] = f"{type(error).__name__}: {error}"
            fixture.save()
        print(f"shared_ring_fixture: {type(error).__name__}: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
