"""Bounded observation of the real worker and helper during one local TLS PUT."""

import threading
import time

from pressure_fixture import proc_memory_sample


class PressureWindow:
    def __init__(self, artifact_prefix):
        self.key = artifact_prefix + "/trace/chunk-00000000.gtrace"
        self._ready = threading.Event()
        self._lock = threading.Lock()
        self.samples = []
        self.response_hold_ns = None

    def bind(self, worker_pid, helper_pid):
        if worker_pid == helper_pid:
            raise ValueError("worker and helper must be separate processes")
        self.worker_pid = worker_pid
        self.helper_pid = helper_pid
        self._ready.set()

    def before_put_ack(self, key):
        if key != self.key:
            return
        with self._lock:
            if self.response_hold_ns is not None:
                return
            if not self._ready.wait(2):
                raise RuntimeError("production processes were not bound before trace PUT")
            started = time.monotonic_ns()
            for _ in range(5):
                worker = proc_memory_sample(self.worker_pid)
                helper = proc_memory_sample(self.helper_pid)
                self.samples.append({"worker": worker, "helper": helper})
                time.sleep(0.1)
            self.response_hold_ns = time.monotonic_ns() - started

    def report(self):
        if self.response_hold_ns is None or len(self.samples) != 5:
            raise ValueError("first trace PUT did not provide a complete pressure observation")
        if self.response_hold_ns < 400_000_000:
            raise ValueError("held trace PUT interval was too short")
        for role, pid, executable in (
            ("worker", self.worker_pid, "/input/bootstrap"),
            ("helper", self.helper_pid, "/opt/granular-telemetry/telemetry-extension"),
        ):
            observations = [row[role] for row in self.samples]
            identities = {(row["pid"], row["start_ticks"], row["exe"]) for row in observations}
            if len(identities) != 1 or any(row["pid"] != pid or row["exe"] != executable
                                          or row["start_ticks"] <= 0 for row in observations):
                raise ValueError(f"{role} identity changed during the held PUT")
        if any(row["helper"]["vmsize_kib"] > 40 * 1024 for row in self.samples):
            raise ValueError("helper VmSize exceeded the configured address-space limit")
        return {
            "put_key": self.key,
            "response_hold_ns": self.response_hold_ns,
            "samples": self.samples,
            "scope": "Live worker and helper process samples during the held local TLS trace PUT",
        }
