import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

candidate = Path(__file__).resolve().parent
root = Path(__file__).resolve().parents[3]
closure = candidate / "native-test-closure-v1"
floor = 51_539_607_552
target_binary = root / "target/debug/telemetry-extension"
before_binary = target_binary.read_bytes() if target_binary.exists() else None
before_free = shutil.disk_usage(root).free
if before_free <= floor:
    raise SystemExit(f"refusing build: free bytes {before_free} at/below floor {floor}")

env = os.environ.copy()
env["CARGO_TARGET_DIR"] = str(root / "target")
cmd = ["cargo", "test", "--offline", "--locked", "--features", "lambda", "--bin", "telemetry-extension"]
log_path = candidate / "native-test-cargo.log"
log = log_path.open("w")
proc = subprocess.Popen(cmd, cwd=closure, env=env, stdout=log, stderr=subprocess.STDOUT, text=True)
minimum = before_free
breached = False
while proc.poll() is None:
    free = shutil.disk_usage(root).free
    minimum = min(minimum, free)
    if free <= floor:
        breached = True
        proc.terminate()
        try:
            proc.wait(timeout=8)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
        break
    time.sleep(0.5)
proc.wait()
log.close()
sys.stdout.write(log_path.read_text(errors="replace"))
after_free = shutil.disk_usage(root).free
after_binary = target_binary.read_bytes() if target_binary.exists() else None
result = {
    "command": cmd,
    "cwd": str(closure),
    "exit_code": proc.returncode,
    "disk_floor_bytes": floor,
    "free_before_bytes": before_free,
    "free_min_observed_bytes": minimum,
    "free_after_bytes": after_free,
    "floor_breached": breached,
    "production_binary_path": str(target_binary),
    "production_binary_sha256_unchanged": before_binary == after_binary,
}
(candidate / "native-test-result.json").write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
print("NATIVE_TEST_GUARD_RESULT=" + json.dumps(result, sort_keys=True))
raise SystemExit(1 if breached else (proc.returncode or 0))
