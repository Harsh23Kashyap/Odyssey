import json
import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

CANDIDATE = Path(__file__).resolve().parent
HARNESS = CANDIDATE / "native-helper-test-harness"
ROOT = Path(__file__).resolve().parents[3]
FLOOR = 51_539_607_552
STOP_MARGIN = 512 * 1024 * 1024
START_MARGIN = 1024 * 1024 * 1024
MAX_SECONDS = 1800
LOG = CANDIDATE / "helper-test-cargo.log"
RESULT = CANDIDATE / "helper-test-result.json"

def free_bytes():
    return shutil.disk_usage(ROOT).free

def stop_process_group(proc):
    try:
        os.killpg(proc.pid, signal.SIGTERM)
    except ProcessLookupError:
        return proc.wait()
    try:
        return proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        return proc.wait()

if (HARNESS / "target").exists() or LOG.exists() or RESULT.exists():
    raise SystemExit("refusing reused harness target, log, or result path")
before = free_bytes()
if before < FLOOR + START_MARGIN:
    raise SystemExit(f"refusing start without floor plus 1 GiB: free={before}")

command = [
    "cargo", "test", "--offline", "--locked", "--features", "lambda",
    "--bin", "telemetry-extension", "remote_trace_session::tests::", "--", "--test-threads=1",
]
env = os.environ.copy()
env["CARGO_BUILD_JOBS"] = "1"
env["CARGO_TARGET_DIR"] = str(HARNESS / "target")
log_path = LOG
log = log_path.open("w")
proc = subprocess.Popen(command, cwd=HARNESS, env=env, stdout=log, stderr=subprocess.STDOUT,
                        text=True, start_new_session=True)
minimum = before
stopped_for_margin = False
timed_out = False
started = time.monotonic()
while proc.poll() is None:
    free = free_bytes()
    minimum = min(minimum, free)
    if free < FLOOR + STOP_MARGIN:
        stopped_for_margin = True
        stop_process_group(proc)
        break
    if time.monotonic() - started >= MAX_SECONDS:
        timed_out = True
        stop_process_group(proc)
        break
    time.sleep(0.1)
proc.wait()
log.close()
after = free_bytes()
result = {
    "classification": "DIAGNOSTIC_MINIMAL_HELPER_TEST_ONLY_NOT_CANONICAL_RELEASE_QUALIFICATION",
    "command": command,
    "cwd": str(HARNESS),
    "cargo_target_dir": env["CARGO_TARGET_DIR"],
    "cargo_build_jobs": 1,
    "start_new_session_process_group": True,
    "exit_code": proc.returncode,
    "disk_floor_bytes": FLOOR,
    "stop_margin_bytes": STOP_MARGIN,
    "start_margin_bytes": START_MARGIN,
    "max_seconds": MAX_SECONDS,
    "free_before_bytes": before,
    "free_min_sampled_bytes": minimum,
    "free_after_bytes": after,
    "stopped_for_margin": stopped_for_margin,
    "timed_out": timed_out,
    "terminal_reason": "DISK_MARGIN_STOP" if stopped_for_margin else "HOST_TIMEOUT_1800S" if timed_out else "CARGO_EXIT",
    "host_supervision_outcome": "DiskMarginExceeded" if stopped_for_margin else "HostTestTimedOut" if timed_out else "CargoExited",
    "log": str(log_path),
    "full_canonical_release_build_required": True,
}
(CANDIDATE / "helper-test-result.json").write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
sys.stdout.write("HELPER_TEST_GUARD=" + json.dumps(result, sort_keys=True) + "\n")
if stopped_for_margin:
    raise SystemExit("cargo stopped at operational disk margin; no test result claim")
if timed_out:
    raise SystemExit("host supervision reached 1800-second deadline; no test result claim")
raise SystemExit(proc.returncode or 0)
