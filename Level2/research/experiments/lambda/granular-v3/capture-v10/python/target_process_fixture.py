"""Qualify PID-bound sampling against a real, separate Linux process."""

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import selectors
import subprocess
import sys
import time
import os


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    report = {"schema": "target-process-fixture/v2", "commands": [], "checks": [],
              "scope": "Separate-process sampler semantics, not helper integration or memory admission"}

    def save():
        (args.output / "report.json").write_text(json.dumps(report, indent=2) + "\n")

    def check(name, condition):
        report["checks"].append({"name": name, "passed": bool(condition)})
        save()
        if not condition:
            raise AssertionError(name)

    def probe(pid, start=None):
        argv = [str(args.binary), str(pid)] + ([] if start is None else [str(start)])
        row = {"argv": argv, "started_utc": datetime.now(timezone.utc).isoformat(), "status": "STARTED"}
        report["commands"].append(row)
        save()
        began = time.monotonic_ns()
        completed = subprocess.run(argv, capture_output=True, text=True, timeout=10)
        row.update(exit_code=completed.returncode, stdout=completed.stdout, stderr=completed.stderr,
                   elapsed_ns=time.monotonic_ns() - began, status="FINISHED")
        save()
        if completed.returncode != 0:
            raise AssertionError(f"probe failed: {completed.stderr}")
        return json.loads(completed.stdout)

    def periodic(pid, start, output_path, duration_ms):
        argv = [str(args.binary), "--sample", str(pid), str(start), str(output_path), str(duration_ms)]
        row = {"argv": argv, "started_utc": datetime.now(timezone.utc).isoformat(), "status": "STARTED"}
        report["commands"].append(row)
        save()
        began = time.monotonic_ns()
        completed = subprocess.run(argv, capture_output=True, text=True, timeout=15)
        row.update(exit_code=completed.returncode, stdout=completed.stdout, stderr=completed.stderr,
                   elapsed_ns=time.monotonic_ns() - began, status="FINISHED")
        save()
        if completed.returncode != 0:
            raise AssertionError(f"periodic probe failed: {completed.stderr}")
        return json.loads(completed.stdout)

    child = None
    try:
        # A bounded CPU task makes tick observations meaningful. Its memory is
        # workload data and belongs to a separate process, not this fixture.
        command = [sys.executable, "-c",
                   "import os,time; data=bytearray(1048576); os.write(1,b'READY\\n'); "
                   "deadline=time.monotonic()+8\nwhile time.monotonic()<deadline: data[0]=(data[0]+1)%256"]
        report["child_command"] = command
        report["child_state"] = "STARTED"
        report["child_started_utc"] = datetime.now(timezone.utc).isoformat()
        save()
        child = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        report["target_pid"] = child.pid
        save()
        with selectors.DefaultSelector() as selector:
            selector.register(child.stdout, selectors.EVENT_READ)
            if not selector.select(5):
                raise TimeoutError("target did not report readiness")
            check("target_ready", child.stdout.readline() == b"READY\n")
        first = probe(child.pid)
        check("target_is_live_and_distinct", child.poll() is None and child.pid != os.getpid())
        check("version_and_scope", first["schema_version"] == 4 and first["scope"] == "identified_target_process")
        check("target_identity_and_availability", first["pid"] == child.pid
              and first["availability"] == "MEASURED"
              and first["observed_start_ticks"] == first["expected_start_ticks"])
        fields = first["proc_stat"].rpartition(")")[2].split()
        check("raw_stat_agrees_with_identity", int(first["proc_stat"].split("(", 1)[0]) == child.pid
              and int(fields[19]) == first["expected_start_ticks"])
        status = dict(line.split(":", 1) for line in first["proc_status"].splitlines() if ":" in line)
        check("raw_status_is_target", int(status["Pid"]) == child.pid)
        check("target_fd_count", first["open_fds_availability"] == "MEASURED"
              and not first["open_fds_capped"] and first["open_fds"] >= 3)
        check("cpu_and_page_units", first["cpu"]["unit"] == "clock_ticks"
              and first["cpu"]["ticks_per_second"] == os.sysconf("SC_CLK_TCK")
              and first["memory"]["page_size_bytes"] == os.sysconf("SC_PAGESIZE"))
        check("memory_conversion", first["memory"]["resident_bytes"]
              == first["memory"]["resident_pages"] * os.sysconf("SC_PAGESIZE")
              and first["memory"]["resident_bytes"] > 0)
        check("collector_cgroup_not_substituted", first["cgroup_scope"] == "target_process_cgroup_not_read"
              and first["cgroup_availability"] == "NOT_READ")
        time.sleep(0.15)
        second = probe(child.pid, first["expected_start_ticks"])
        check("target_cpu_ticks_progress", second["availability"] == "MEASURED"
              and second["cpu"]["user_ticks"] + second["cpu"]["system_ticks"]
              > first["cpu"]["user_ticks"] + first["cpu"]["system_ticks"])
        mismatch = probe(child.pid, first["expected_start_ticks"] + 1)
        check("mismatched_incarnation_invalid", mismatch["availability"] == "INVALID"
              and mismatch["cpu"] is None and mismatch["memory"] is None)

        periodic_path = args.output / "periodic-live.jsonl"
        periodic_summary = periodic(child.pid, first["expected_start_ticks"], periodic_path, 350)
        periodic_rows = [json.loads(line) for line in periodic_path.read_text().splitlines()]
        check("periodic_live_multiple_samples", len(periodic_rows) >= 2
              and periodic_summary["samples"] == len(periodic_rows))
        check("periodic_live_target_and_sampler_are_distinct", all(
            row["schema_version"] == 4 and row["target"]["pid"] == child.pid
            and row["target"]["availability"] == "MEASURED"
            and row["sampler_pid"] != row["target"]["pid"]
            and row["sampler_pid"] == periodic_summary["sampler_pid"]
            and row["sampler_process"]["scope"] == "process_including_collector"
            for row in periodic_rows))
        check("periodic_target_units_and_incarnation", all(
            row["target"]["expected_start_ticks"] == first["expected_start_ticks"]
            and row["target"]["observed_start_ticks"] == first["expected_start_ticks"]
            and row["target"]["cpu"]["ticks_per_second"] == os.sysconf("SC_CLK_TCK")
            and row["target"]["memory"]["page_size_bytes"] == os.sysconf("SC_PAGESIZE")
            and row["target"]["memory"]["resident_bytes"]
                == row["target"]["memory"]["resident_pages"] * os.sysconf("SC_PAGESIZE")
            for row in periodic_rows))
        helper_pids = [int(dict(line.split(":", 1) for line in
                       row["sampler_process"]["proc_status"].splitlines() if ":" in line)["Pid"])
                       for row in periodic_rows]
        check("periodic_helper_raw_status_matches_sampler", all(
            pid == periodic_summary["sampler_pid"] and pid != child.pid for pid in helper_pids))
        offsets = [row["offset_ns"] for row in periodic_rows]
        check("periodic_clock_anchor_and_offsets", bool(periodic_summary["clock_domain"])
              and all(row["clock_domain"] == periodic_summary["clock_domain"]
                      and row["utc_anchor_ns"] == periodic_summary["utc_anchor_ns"]
                      for row in periodic_rows)
              and offsets == sorted(offsets))
        check("periodic_summary_flush_sync_complete", periodic_summary["flush_status"] == "OK"
              and periodic_summary["sync_status"] == "OK"
              and periodic_summary["complete"] is True
              and periodic_summary["termination_reason"] == "STOP_REQUESTED")
        child.terminate()
        child_stdout, child_stderr = child.communicate(timeout=5)
        report["child_stdout_suffix"] = child_stdout.decode("utf-8", "replace")
        report["child_stderr"] = child_stderr.decode("utf-8", "replace")
        report["child_state"] = "REAPED"
        reaped_path = args.output / "periodic-reaped.jsonl"
        reaped_summary = periodic(child.pid, first["expected_start_ticks"], reaped_path, 350)
        reaped_rows = [json.loads(line) for line in reaped_path.read_text().splitlines()]
        check("periodic_reaped_target_is_partial_without_self_fallback", len(reaped_rows) == 1
              and reaped_summary["samples"] == 1
              and reaped_rows[0]["target"]["availability"] == "INVALID"
              and reaped_rows[0]["target"]["cpu"] is None
              and reaped_rows[0]["target"]["memory"] is None
              and reaped_summary["termination_reason"] == "TARGET_UNAVAILABLE"
              and reaped_summary["availability"] == "PARTIAL_TARGET_UNAVAILABLE"
              and reaped_summary["complete"] is False)
        missing = probe(child.pid, first["expected_start_ticks"])
        check("exited_target_invalid_without_fabricated_zero", missing["availability"] == "INVALID"
              and missing["cpu"] is None and missing["memory"] is None)
        report["status"] = "PASSED"
    except Exception as error:
        report["status"] = "FAILED"
        report["error"] = f"{type(error).__name__}: {error}"
    finally:
        if child is not None and child.poll() is None:
            child.kill()
            child_stdout, child_stderr = child.communicate(timeout=5)
            report["child_stdout_suffix"] = child_stdout.decode("utf-8", "replace")
            report["child_stderr"] = child_stderr.decode("utf-8", "replace")
            report["child_state"] = "KILLED_AND_REAPED"
        if child is not None:
            if "child_stderr" not in report:
                child_stdout, child_stderr = child.communicate(timeout=5)
                report["child_stdout_suffix"] = child_stdout.decode("utf-8", "replace")
                report["child_stderr"] = child_stderr.decode("utf-8", "replace")
            report["child_exit_code"] = child.returncode
            report["child_ended_utc"] = datetime.now(timezone.utc).isoformat()
        save()
    print(json.dumps({"status": report["status"], "checks": len(report["checks"])}))
    return 0 if report["status"] == "PASSED" else 1


if __name__ == "__main__":
    sys.exit(main())
