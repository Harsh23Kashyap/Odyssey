import json
import hashlib
import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

CANDIDATE = Path(__file__).resolve().parent
HARNESS = CANDIDATE / "native-helper-test-harness-v3"
TARGET_CACHE = CANDIDATE / "native-helper-test-harness/target"
TARGET_CACHE_REFERENCE = HARNESS / "source-history/v2-target-cache-reference.json"
TARGET_CACHE_REFERENCE_SHA256 = "df82061e1b8252d502da74796df7136027fdba0d08065ad284bf40ff9badff9e"
PRIOR_V2_RESULT_SHA256 = "fe082a6ac74aecdbc63a3d6903380cffcbe57165319118d52761360d50f151d8"
TARGET_CACHE_INDEX_SHA256 = "4fe660395bc1014729de264d0575db1b6c243972dac7a3e4d9a2a16ba5cc9ceb"
ROOT = Path(__file__).resolve().parents[3]
FLOOR = 51_539_607_552
STOP_MARGIN = 512 * 1024 * 1024
START_MARGIN = 768 * 1024 * 1024
COLD_BUILD_START_MARGIN = 1024 * 1024 * 1024
MAX_SECONDS = 1800
LOG = CANDIDATE / "helper-test-v3-cargo.log"
RESULT = CANDIDATE / "helper-test-v3-result.json"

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

if not TARGET_CACHE.is_dir():
    raise SystemExit(f"approved prior compiler cache missing: {TARGET_CACHE}")
reference_bytes = TARGET_CACHE_REFERENCE.read_bytes()
if hashlib.sha256(reference_bytes).hexdigest() != TARGET_CACHE_REFERENCE_SHA256:
    raise SystemExit("prior target-cache reference changed")
reference = json.loads(reference_bytes)
prior_result = Path(reference["prior_v2_result_path"])
if hashlib.sha256(prior_result.read_bytes()).hexdigest() != PRIOR_V2_RESULT_SHA256:
    raise SystemExit("prior v2 failed-build result changed")
if reference["prior_v2_result_sha256"] != PRIOR_V2_RESULT_SHA256:
    raise SystemExit("target-cache reference is not bound to expected v2 result")
if reference["target_index_sha256"] != TARGET_CACHE_INDEX_SHA256:
    raise SystemExit("target-cache reference index pin changed")
target_stat = TARGET_CACHE.stat()
if (str(TARGET_CACHE) != reference["target_cache_path"] or
        target_stat.st_dev != reference["target_cache_dev"] or
        target_stat.st_ino != reference["target_cache_inode"]):
    raise SystemExit("approved prior target cache identity changed")
if (HARNESS / "target").exists() or LOG.exists() or RESULT.exists():
    raise SystemExit("refusing reused v3 output path")
before = free_bytes()
if before < FLOOR + START_MARGIN:
    raise SystemExit(f"refusing cached-completion start without floor plus 768 MiB: free={before}")

command = [
    "cargo", "test", "--offline", "--locked", "--features", "lambda",
    "--bin", "telemetry-extension", "remote_trace_session::tests::", "--", "--test-threads=1",
]
env = os.environ.copy()
env["CARGO_BUILD_JOBS"] = "1"
env["CARGO_TARGET_DIR"] = str(TARGET_CACHE)
log = LOG.open("w")
proc = subprocess.Popen(
    command, cwd=HARNESS, env=env, stdout=log, stderr=subprocess.STDOUT,
    text=True, start_new_session=True,
)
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
    "classification": "CACHED_COMPLETION_DIAGNOSTIC_MINIMAL_HELPER_TEST_ONLY_NOT_CANONICAL_RELEASE_QUALIFICATION",
    "command": command,
    "cwd": str(HARNESS),
    "target_cache": str(TARGET_CACHE),
    "target_cache_source_revision": "failed-v2-build-cache-only",
    "target_cache_reference": str(TARGET_CACHE_REFERENCE),
    "target_cache_reference_sha256": TARGET_CACHE_REFERENCE_SHA256,
    "target_cache_index_sha256": TARGET_CACHE_INDEX_SHA256,
    "prior_v2_result_sha256": PRIOR_V2_RESULT_SHA256,
    "cache_reuse_scope": "verified compiled dependency cache only; no sources or test results reused",
    "cargo_build_jobs": 1,
    "start_new_session_process_group": True,
    "exit_code": proc.returncode,
    "disk_floor_bytes": FLOOR,
    "stop_margin_bytes": STOP_MARGIN,
    "start_margin_bytes": START_MARGIN,
    "cold_new_build_start_margin_bytes": COLD_BUILD_START_MARGIN,
    "max_seconds": MAX_SECONDS,
    "free_before_bytes": before,
    "free_min_sampled_bytes": minimum,
    "free_after_bytes": after,
    "stopped_for_margin": stopped_for_margin,
    "timed_out": timed_out,
    "terminal_reason": "DISK_MARGIN_STOP" if stopped_for_margin else "HOST_TIMEOUT_1800S" if timed_out else "CARGO_EXIT",
    "host_supervision_outcome": "DiskMarginExceeded" if stopped_for_margin else "HostTestTimedOut" if timed_out else "CargoExited",
    "log": str(LOG),
    "full_canonical_release_build_required": True,
}
RESULT.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
sys.stdout.write("HELPER_TEST_V3_GUARD=" + json.dumps(result, sort_keys=True) + "\n")
if stopped_for_margin:
    raise SystemExit("cargo stopped at operational disk margin; no test result claim")
if timed_out:
    raise SystemExit("host supervision reached 1800-second deadline; no test result claim")
raise SystemExit(proc.returncode or 0)
