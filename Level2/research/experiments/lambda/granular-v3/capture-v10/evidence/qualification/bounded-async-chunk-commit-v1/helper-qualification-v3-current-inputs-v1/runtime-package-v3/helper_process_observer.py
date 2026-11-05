"""Bounded Linux /proc observer for the helper child started by the launcher."""
from __future__ import annotations

import json
import pathlib
import re
import threading
import time

MIB = 1024 * 1024
DEFAULT_ADDRESS_SPACE_CAP = 40 * MIB
MAX_PROC_BYTES = 64 * 1024
MAX_SAMPLES = 20_000
PROC_FIELDS = ("VmPeak", "VmHWM", "VmRSS")


class ProcessObservationError(RuntimeError):
    pass


def _read_capped(path: pathlib.Path, limit: int = MAX_PROC_BYTES) -> str:
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    if len(data) > limit:
        raise ProcessObservationError(f"PROC_FILE_EXCEEDS_CAP:{path.name}")
    return data.decode("ascii", "strict")


def read_proc_state_ticks(proc_root: pathlib.Path, pid: int) -> tuple[str, int]:
    raw = _read_capped(proc_root / str(pid) / "stat", 16 * 1024)
    close = raw.rfind(")")
    if close < 0:
        raise ProcessObservationError("PROC_STAT_MISSING_FINAL_PAREN")
    fields = raw[close + 1:].strip().split()
    # The tail starts at proc stat field 3 (state); starttime is field 22.
    if len(fields) <= 19 or len(fields[0]) != 1:
        raise ProcessObservationError("PROC_STAT_SHAPE")
    if fields[0] not in {"R", "S", "D", "Z", "T", "t", "X", "x", "K", "W", "P", "I"}:
        raise ProcessObservationError("PROC_STAT_STATE")
    try:
        value = int(fields[19])
    except ValueError as error:
        raise ProcessObservationError("PROC_STAT_START_TICKS") from error
    if value <= 0:
        raise ProcessObservationError("PROC_STAT_START_TICKS_NONPOSITIVE")
    return fields[0], value


def read_start_ticks(proc_root: pathlib.Path, pid: int) -> int:
    return read_proc_state_ticks(proc_root, pid)[1]


def parse_status(raw: str) -> dict[str, int]:
    values: dict[str, int] = {}
    for line in raw.splitlines():
        key, sep, rest = line.partition(":")
        if not sep or key not in PROC_FIELDS:
            continue
        fields = rest.split()
        if len(fields) != 2 or fields[1] != "kB":
            raise ProcessObservationError(f"PROC_STATUS_UNIT:{key}")
        try:
            value = int(fields[0]) * 1024
        except ValueError as error:
            raise ProcessObservationError(f"PROC_STATUS_VALUE:{key}") from error
        if value < 0:
            raise ProcessObservationError(f"PROC_STATUS_NEGATIVE:{key}")
        values[key] = value
    if set(values) != set(PROC_FIELDS):
        raise ProcessObservationError("PROC_STATUS_REQUIRED_FIELDS_MISSING")
    return values


def parse_address_space_limit(raw: str, expected_bytes: int = DEFAULT_ADDRESS_SPACE_CAP) -> dict[str, int]:
    matches = []
    for line in raw.splitlines():
        if line.startswith("Max address space"):
            fields = line.split()
            if len(fields) != 6 or fields[:3] != ["Max", "address", "space"] or fields[5] != "bytes":
                raise ProcessObservationError("PROC_LIMITS_ADDRESS_SPACE_SHAPE")
            try:
                soft, hard = int(fields[3]), int(fields[4])
            except ValueError as error:
                raise ProcessObservationError("PROC_LIMITS_ADDRESS_SPACE_VALUE") from error
            matches.append((soft, hard))
    if len(matches) != 1:
        raise ProcessObservationError("PROC_LIMITS_ADDRESS_SPACE_COUNT")
    soft, hard = matches[0]
    if soft != expected_bytes or hard != expected_bytes:
        raise ProcessObservationError("PROC_LIMITS_ADDRESS_SPACE_MISMATCH")
    return {"soft_bytes": soft, "hard_bytes": hard}


def snapshot_process(proc_root: pathlib.Path, pid: int, expected_start_ticks: int,
                    expected_cap_bytes: int = DEFAULT_ADDRESS_SPACE_CAP) -> dict:
    before = read_start_ticks(proc_root, pid)
    if before != expected_start_ticks:
        raise ProcessObservationError("HELPER_PID_REUSED_BEFORE_SAMPLE")
    status = parse_status(_read_capped(proc_root / str(pid) / "status"))
    limits = parse_address_space_limit(
        _read_capped(proc_root / str(pid) / "limits"), expected_cap_bytes)
    after = read_start_ticks(proc_root, pid)
    if after != expected_start_ticks:
        raise ProcessObservationError("HELPER_PID_REUSED_DURING_SAMPLE")
    return {
        "monotonic_ns": time.monotonic_ns(),
        "pid": pid,
        "start_ticks": expected_start_ticks,
        "status_bytes": status,
        "rlimit_as": limits,
    }


def validate_summary(summary: dict, expected_cap_bytes: int = DEFAULT_ADDRESS_SPACE_CAP,
                     required_rounds: tuple[int, ...] = (1, 2),
                     require_expected_exit: bool = False) -> None:
    if not isinstance(summary, dict) or summary.get("status") != "HELPER_PROCESS_SAMPLING_COMPLETE":
        raise ProcessObservationError("HELPER_SAMPLE_STATUS")
    if type(summary.get("pid")) is not int or summary["pid"] <= 0:
        raise ProcessObservationError("HELPER_SAMPLE_PID")
    if type(summary.get("start_ticks")) is not int or summary["start_ticks"] <= 0:
        raise ProcessObservationError("HELPER_SAMPLE_START_TICKS")
    samples = summary.get("samples")
    if type(samples) is not list or len(samples) < 2 or len(samples) > MAX_SAMPLES:
        raise ProcessObservationError("HELPER_SAMPLE_COUNT")
    if summary.get("errors") != []:
        raise ProcessObservationError("HELPER_SAMPLE_ERRORS")
    if type(summary.get("sample_count")) is not int or summary["sample_count"] != len(samples):
        raise ProcessObservationError("HELPER_SAMPLE_COUNT_RECEIPT")
    previous_ns = 0
    for sample in samples:
        if not isinstance(sample, dict):
            raise ProcessObservationError("HELPER_SAMPLE_ROW")
        timestamp = sample.get("monotonic_ns")
        if type(timestamp) is not int or timestamp <= previous_ns:
            raise ProcessObservationError("HELPER_SAMPLE_MONOTONIC_ORDER")
        previous_ns = timestamp
        if (type(sample.get("pid")) is not int or sample["pid"] != summary["pid"]
                or type(sample.get("start_ticks")) is not int
                or sample["start_ticks"] != summary["start_ticks"]):
            raise ProcessObservationError("HELPER_SAMPLE_IDENTITY")
        status = sample.get("status_bytes")
        if not isinstance(status, dict) or set(status) != set(PROC_FIELDS):
            raise ProcessObservationError("HELPER_SAMPLE_STATUS_FIELDS")
        for field in PROC_FIELDS:
            if type(status.get(field)) is not int or status[field] < 0:
                raise ProcessObservationError(f"HELPER_SAMPLE_STATUS_VALUE:{field}")
        if status["VmPeak"] <= 0 or status["VmPeak"] > expected_cap_bytes:
            raise ProcessObservationError("HELPER_SAMPLE_VMPeAK_OUTSIDE_RLIMIT")
        if status["VmHWM"] <= 0 or status["VmRSS"] <= 0:
            raise ProcessObservationError("HELPER_SAMPLE_RSS_MISSING")
        if sample.get("rlimit_as") != {
                "soft_bytes": expected_cap_bytes, "hard_bytes": expected_cap_bytes}:
            raise ProcessObservationError("HELPER_SAMPLE_LIMIT")
    reported_peaks = summary.get("max_status_bytes")
    if not isinstance(reported_peaks, dict):
        raise ProcessObservationError("HELPER_SAMPLE_PEAKS_MISSING")
    actual_peaks = {
        field: max(sample["status_bytes"][field] for sample in samples)
        for field in PROC_FIELDS
    }
    if reported_peaks != actual_peaks:
        raise ProcessObservationError("HELPER_SAMPLE_PEAKS_MISMATCH")
    if (not required_rounds or any(type(number) is not int or number < 1
                                   for number in required_rounds)):
        raise ProcessObservationError("HELPER_SAMPLE_ROUND_POLICY")
    markers = summary.get("markers")
    if type(markers) is not list:
        raise ProcessObservationError("HELPER_SAMPLE_MARKERS_SHAPE")
    names = set()
    previous_marker_sample = -1
    previous_marker_ns = 0
    indexes = {}
    for marker in markers:
        if not isinstance(marker, dict):
            raise ProcessObservationError("HELPER_SAMPLE_MARKER_ROW")
        name = marker.get("name")
        if not isinstance(name, str) or not name or len(name) > 80 or name in names:
            raise ProcessObservationError("HELPER_SAMPLE_MARKER_NAME")
        names.add(name)
        index = marker.get("sample_index")
        timestamp = marker.get("monotonic_ns")
        if type(index) is not int or not 0 <= index < len(samples):
            raise ProcessObservationError("HELPER_SAMPLE_MARKER_INDEX")
        if index <= previous_marker_sample:
            raise ProcessObservationError("HELPER_SAMPLE_MARKER_NOT_FRESH")
        if type(timestamp) is not int or timestamp < samples[index]["monotonic_ns"]:
            raise ProcessObservationError("HELPER_SAMPLE_MARKER_TIMESTAMP")
        if timestamp <= previous_marker_ns:
            raise ProcessObservationError("HELPER_SAMPLE_MARKER_TIME_ORDER")
        indexes[name] = index
        previous_marker_sample = index
        previous_marker_ns = timestamp
    for round_number in required_rounds:
        required = (f"round_{round_number}_runtime_done_sent",
                    f"round_{round_number}_receipt_received",
                    f"round_{round_number}_artifacts_validated")
        if not all(name in names for name in required):
            raise ProcessObservationError("HELPER_SAMPLE_MISSING_FINALIZATION_MARKER")
        if not indexes[required[0]] < indexes[required[1]] < indexes[required[2]]:
            raise ProcessObservationError("HELPER_SAMPLE_MARKER_ORDER")
    expected = summary.get("expected_shutdown")
    terminal = summary.get("terminal_availability")
    if require_expected_exit:
        if not isinstance(expected, dict) or expected.get("announced") is not True:
            raise ProcessObservationError("HELPER_EXPECTED_EXIT_ANNOUNCEMENT_MISSING")
        if expected.get("required_rounds") != list(required_rounds) or expected.get("all_required_markers_present") is not True:
            raise ProcessObservationError("HELPER_EXPECTED_EXIT_MARKER_BINDING")
        if type(expected.get("announced_monotonic_ns")) is not int or expected["announced_monotonic_ns"] <= previous_marker_ns:
            raise ProcessObservationError("HELPER_EXPECTED_EXIT_ANNOUNCEMENT_ORDER")
        if not isinstance(terminal, dict) or terminal.get("status") != "EXPECTED_HELPER_EXIT_OBSERVED":
            raise ProcessObservationError("HELPER_EXPECTED_EXIT_TERMINAL_MISSING")
        if (terminal.get("kind") not in {"PROC_ENTRY_ABSENT", "PROC_STATE_Z"}
                or terminal.get("pid") != summary["pid"]
                or terminal.get("start_ticks") != summary["start_ticks"]
                or terminal.get("identity_verified") is not True
                or terminal.get("observed_after_announcement") is not True
                or terminal.get("memory_metrics_availability") != "NOT_APPLICABLE"
                or terminal.get("parent_exit_verified") is not True
                or terminal.get("parent_exit_code") != 0
                or terminal.get("announcement_monotonic_ns") != expected["announced_monotonic_ns"]
                or type(terminal.get("observed_monotonic_ns")) is not int
                or terminal["observed_monotonic_ns"] < expected["announced_monotonic_ns"]):
            raise ProcessObservationError("HELPER_EXPECTED_EXIT_TERMINAL_BINDING")
        if any(key in terminal for key in
               ("status_bytes", "rlimit_as", "VmPeak", "VmHWM", "VmRSS")):
            raise ProcessObservationError("HELPER_EXPECTED_EXIT_FABRICATED_SAMPLE")
    elif expected is not None or terminal is not None:
        raise ProcessObservationError("HELPER_EXPECTED_EXIT_UNEXPECTED")


class HelperProcessSampler:
    """Samples one launcher/helper PID, verifying Linux start ticks each time."""

    def __init__(self, pid: int, proc_root: pathlib.Path = pathlib.Path("/proc"),
                 interval_seconds: float = 0.01, max_samples: int = MAX_SAMPLES,
                 expected_cap_bytes: int = DEFAULT_ADDRESS_SPACE_CAP):
        if type(pid) is not int or pid <= 0:
            raise ValueError("helper PID must be positive")
        if not 0 < interval_seconds <= 1:
            raise ValueError("sampling interval out of range")
        if not 2 <= max_samples <= MAX_SAMPLES:
            raise ValueError("sample count cap out of range")
        self.pid = pid
        self.proc_root = pathlib.Path(proc_root)
        self.interval_seconds = interval_seconds
        self.max_samples = max_samples
        self.expected_cap_bytes = expected_cap_bytes
        self.start_ticks = read_start_ticks(self.proc_root, pid)
        self.samples: list[dict] = []
        self.markers: list[dict] = []
        self._marker_names: set[str] = set()
        self.errors: list[str] = []
        self.expected_shutdown: dict | None = None
        self.terminal_availability: dict | None = None
        self.pending_expected_exit: dict | None = None
        self.parent_exit_verified = False
        self.parent_exit_code: int | None = None
        self._lock = threading.Lock()
        self._stop = threading.Event()
        first = snapshot_process(self.proc_root, pid, self.start_ticks, expected_cap_bytes)
        self.samples.append(first)
        self._thread = threading.Thread(target=self._run, name="phase-b-helper-proc-sampler", daemon=True)
        self._thread.start()

    def _record_expected_terminal_locked(self, kind: str, evidence: str) -> None:
        assert self.expected_shutdown is not None
        self.terminal_availability = {
            "status": "EXPECTED_HELPER_EXIT_OBSERVED",
            "kind": kind,
            "evidence": evidence,
            "pid": self.pid,
            "start_ticks": self.start_ticks,
            "identity_verified": True,
            "observed_after_announcement": True,
            "announcement_monotonic_ns": self.expected_shutdown["announced_monotonic_ns"],
            "observed_monotonic_ns": time.monotonic_ns(),
            "memory_metrics_availability": "NOT_APPLICABLE",
            "parent_exit_verified": self.parent_exit_verified,
            "parent_exit_code": self.parent_exit_code,
        }
        self._stop.set()

    def _sample_locked(self) -> bool:
        if len(self.samples) >= self.max_samples:
            if "HELPER_SAMPLE_CAP_REACHED" not in self.errors:
                self.errors.append("HELPER_SAMPLE_CAP_REACHED")
            return False
        try:
            state, ticks = read_proc_state_ticks(self.proc_root, self.pid)
        except FileNotFoundError:
            if self.expected_shutdown is not None and self.samples:
                self._record_expected_terminal_locked(
                    "PROC_ENTRY_ABSENT", "PID_AND_START_TICKS_VERIFIED_IN_PRIOR_SAMPLE")
                return False
            self.errors.append("HELPER_PROCESS_EXITED_BEFORE_EXPECTED_SHUTDOWN")
            self._stop.set()
            return False
        except (OSError, ProcessObservationError) as error:
            self.errors.append(f"HELPER_PROCESS_OBSERVATION_UNAVAILABLE:{error}")
            self._stop.set()
            return False
        if ticks != self.start_ticks:
            self.errors.append("HELPER_PID_REUSED_DURING_SAMPLE")
            self._stop.set()
            return False
        if state == "Z":
            if self.expected_shutdown is not None:
                self._record_expected_terminal_locked(
                    "PROC_STATE_Z", "PROC_STAT_PID_AND_START_TICKS_VERIFIED")
            else:
                self.errors.append("HELPER_BECAME_ZOMBIE_BEFORE_EXPECTED_SHUTDOWN")
                self._stop.set()
            return False
        try:
            self.samples.append(snapshot_process(
                self.proc_root, self.pid, self.start_ticks, self.expected_cap_bytes))
            return True
        except FileNotFoundError:
            # The proc stat read immediately above verified PID/start ticks;
            # disappearance before status/limits is accepted only after the
            # expected-shutdown announcement.
            if self.expected_shutdown is not None:
                self._record_expected_terminal_locked(
                    "PROC_ENTRY_ABSENT", "PID_AND_START_TICKS_VERIFIED_BEFORE_PROC_EXIT")
                return False
            self.errors.append("HELPER_PROCESS_EXITED_BEFORE_EXPECTED_SHUTDOWN")
            self._stop.set()
            return False
        except ProcessObservationError as error:
            if (self.expected_shutdown is not None
                    and str(error) == "PROC_STATUS_REQUIRED_FIELDS_MISSING"):
                try:
                    state_after, ticks_after = read_proc_state_ticks(self.proc_root, self.pid)
                except FileNotFoundError:
                    self.pending_expected_exit = {
                        "kind": "PROC_ENTRY_ABSENT",
                        "evidence": "PRESTATUS_PID_AND_START_TICKS_VERIFIED;AWAITING_PARENT_EXIT",
                        "pid": self.pid, "start_ticks": self.start_ticks,
                    }
                    self._stop.set()
                    return False
                except (OSError, ProcessObservationError) as recheck_error:
                    self.errors.append(f"HELPER_PROCESS_RECHECK_UNAVAILABLE:{recheck_error}")
                    self._stop.set()
                    return False
                if ticks_after != self.start_ticks:
                    self.errors.append("HELPER_PID_REUSED_DURING_STATUS_RACE")
                    self._stop.set()
                    return False
                if state_after == "Z":
                    self._record_expected_terminal_locked(
                        "PROC_STATE_Z", "STATUS_FIELDS_DISAPPEARED;PROC_STAT_RECONFIRMED_Z_AND_START_TICKS")
                    return False
                self.errors.append("PROC_STATUS_REQUIRED_FIELDS_MISSING_WHILE_PROCESS_LIVE")
                self._stop.set()
                return False
            self.errors.append(f"HELPER_PROCESS_OBSERVATION_UNAVAILABLE:{error}")
            self._stop.set()
            return False
        except OSError as error:
            self.errors.append(f"HELPER_PROCESS_OBSERVATION_UNAVAILABLE:{error}")
            self._stop.set()
            return False

    def confirm_parent_exit(self, pid: int, returncode: int) -> None:
        with self._lock:
            if self.expected_shutdown is None:
                self.errors.append("HELPER_PARENT_EXIT_WITHOUT_EXPECTED_ANNOUNCEMENT")
                self._stop.set()
                return
            if type(pid) is not int or pid != self.pid:
                self.errors.append("HELPER_PARENT_EXIT_PID_MISMATCH")
                self._stop.set()
                return
            if type(returncode) is not int:
                self.errors.append("HELPER_PARENT_EXIT_CODE_INVALID")
                self._stop.set()
                return
            self.parent_exit_code = returncode
            self.parent_exit_verified = returncode == 0
            if self.terminal_availability is not None:
                self.terminal_availability["parent_exit_verified"] = self.parent_exit_verified
                self.terminal_availability["parent_exit_code"] = returncode
            if returncode != 0:
                self.errors.append("HELPER_PARENT_EXIT_NONZERO")
                self._stop.set()
                return
            if self.pending_expected_exit is not None:
                pending = self.pending_expected_exit
                self._record_expected_terminal_locked(
                    pending["kind"], pending["evidence"] + ";PARENT_EXIT_CODE_0_VERIFIED")

    def _run(self) -> None:
        while not self._stop.wait(self.interval_seconds):
            with self._lock:
                if self._stop.is_set():
                    return
                self._sample_locked()

    def mark(self, name: str) -> None:
        if not isinstance(name, str) or not name or len(name) > 80:
            raise ValueError("invalid helper observation marker")
        with self._lock:
            if name in self._marker_names:
                raise ProcessObservationError("HELPER_SAMPLE_MARKER_DUPLICATE")
            if not self._sample_locked():
                raise ProcessObservationError("HELPER_SAMPLE_MARKER_WITHOUT_FRESH_SAMPLE")
            sample_index = len(self.samples) - 1
            if self.markers and sample_index <= self.markers[-1]["sample_index"]:
                raise ProcessObservationError("HELPER_SAMPLE_MARKER_NOT_FRESH")
            marker_ns = time.monotonic_ns()
            if marker_ns < self.samples[sample_index]["monotonic_ns"]:
                marker_ns = self.samples[sample_index]["monotonic_ns"]
            self.markers.append({
                "name": name,
                "monotonic_ns": marker_ns,
                "sample_index": sample_index,
            })
            self._marker_names.add(name)

    def announce_expected_exit(self, required_rounds: tuple[int, ...]) -> dict:
        rounds = tuple(required_rounds)
        if not rounds or any(type(number) is not int or number < 1 for number in rounds):
            raise ProcessObservationError("HELPER_EXPECTED_EXIT_ROUND_POLICY")
        with self._lock:
            if self.expected_shutdown is not None:
                raise ProcessObservationError("HELPER_EXPECTED_EXIT_ANNOUNCED_TWICE")
            if self.errors or self._stop.is_set():
                raise ProcessObservationError("HELPER_EXPECTED_EXIT_ANNOUNCED_AFTER_OBSERVER_FAILURE")
            expected_names = [
                name for number in rounds for name in (
                    f"round_{number}_runtime_done_sent",
                    f"round_{number}_receipt_received",
                    f"round_{number}_artifacts_validated",
                )
            ]
            if any(name not in self._marker_names for name in expected_names):
                raise ProcessObservationError("HELPER_EXPECTED_EXIT_BEFORE_REQUIRED_MARKERS")
            if not self._sample_locked():
                raise ProcessObservationError("HELPER_EXPECTED_EXIT_PREANNOUNCEMENT_SAMPLE_FAILED")
            self.expected_shutdown = {
                "announced": True,
                "announced_monotonic_ns": time.monotonic_ns(),
                "required_rounds": list(rounds),
                "required_markers": expected_names,
                "all_required_markers_present": True,
            }
            return dict(self.expected_shutdown)

    def stop(self, timeout_seconds: float = 5.0) -> dict:
        self._stop.set()
        self._thread.join(timeout=timeout_seconds)
        if self._thread.is_alive():
            self.errors.append("HELPER_SAMPLER_THREAD_DID_NOT_STOP")
        with self._lock:
            if self.expected_shutdown is not None and self.terminal_availability is None and not self.errors:
                self._sample_locked()
                if self.terminal_availability is None and not self.errors:
                    self.errors.append("HELPER_EXPECTED_EXIT_NOT_OBSERVED")
            if (self.expected_shutdown is not None and self.terminal_availability is not None
                    and not self.parent_exit_verified and not self.errors):
                self.errors.append("HELPER_PARENT_EXIT_NOT_VERIFIED")
            samples = list(self.samples)
            markers = list(self.markers)
            errors = list(self.errors)
            expected_shutdown = dict(self.expected_shutdown) if self.expected_shutdown is not None else None
            terminal_availability = dict(self.terminal_availability) if self.terminal_availability is not None else None
        peaks = {
            field: max((sample["status_bytes"][field] for sample in samples), default=0)
            for field in PROC_FIELDS
        }
        return {
            "status": "HELPER_PROCESS_SAMPLING_COMPLETE" if not errors else "HELPER_PROCESS_SAMPLING_FAILED",
            "pid": self.pid,
            "start_ticks": self.start_ticks,
            "expected_rlimit_as_bytes": self.expected_cap_bytes,
            "sample_interval_seconds": self.interval_seconds,
            "sample_count": len(samples),
            "samples": samples,
            "markers": markers,
            "max_status_bytes": peaks,
            "errors": errors,
            "expected_shutdown": expected_shutdown,
            "terminal_availability": terminal_availability,
        }
