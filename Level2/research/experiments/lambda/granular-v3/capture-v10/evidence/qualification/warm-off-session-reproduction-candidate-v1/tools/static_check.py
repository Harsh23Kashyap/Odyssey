"""Syntax and source-invariant checks only; does not build or run the fixture."""
from pathlib import Path
import ast
import hashlib
import json
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[4]
PACKET = ROOT / "evidence/qualification/warm-off-session-reproduction-candidate-v1"


def run(argv):
    subprocess.run(argv, cwd=ROOT, check=True)


fixture = PACKET / "fixture/warm_off_protocol_fixture.py"
ast.parse(fixture.read_text(), filename=str(fixture))
compare = PACKET / "tools/compare_reports.py"
ast.parse(compare.read_text(), filename=str(compare))
for path in (PACKET / "tools/allocator_failure_interval.py", PACKET / "tools/test_off_diagnostic.py"):
    ast.parse(path.read_text(), filename=str(path))
for shell in (
    PACKET / "tools/guest_al2023_warmoff_diagnostic_v1.sh",
    PACKET / "tools/launch_pressure.sh",
    PACKET / "tools/run_al2023_no_nic.sh",
):
    run(["bash", "-n", str(shell)])
run(["rustfmt", "--check", "--edition", "2021", str(PACKET / "probe/src/main.rs")])

probe = (PACKET / "probe/src/main.rs").read_text()
assert "worker_remote_trace::RemoteTrace::begin(" in probe
assert "                false,\n                pid,\n                start_ticks," in probe
assert "const HEAP_CAP: usize = 16 * 1024 * 1024;" in probe
assert "context.event(" not in probe and "metadata_ref(" not in probe
assert '"attempted_event_count": 0' in probe
guest = (PACKET / "tools/guest_al2023_warmoff_diagnostic_v1.sh").read_text()
assert "HELPER_SHA='197369b9434606ae21c5221d56aa7a613d9122f45bd9ef048c6773e6e2702219'" in guest
assert "f03b554ddc5dc4885ec7ebebab0c360d340cfcb302ef2adec22707d58800ec12" not in guest
assert "/diagnostic/probe/build-lambda/warm-off-session-probe/bootstrap" in guest
assert "compare_reports.py" in guest
assert "/diagnostic/tools:/candidate/source/python" in guest

inventory = json.loads((PACKET / "source-inventory.json").read_text())
assert inventory["status"] == "SOURCE_ONLY_NOT_BUILT_NOT_RUN"
pins = inventory["production_artifact_pins"]
assert pins["helper_sha256"] == "197369b9434606ae21c5221d56aa7a613d9122f45bd9ef048c6773e6e2702219"
assert pins["launcher_sha256"] == "13b78ffc7cca4c437eca8d863d86effc230761a7c8f14d1d5296ddccbb9875bb"
for item in inventory["packet_files"]:
    path = ROOT / item["path"]
    raw = path.read_bytes()
    assert len(raw) == item["bytes"] and hashlib.sha256(raw).hexdigest() == item["sha256"]
print("STATIC_SYNTAX_AND_SOURCE_INVARIANTS_OK; no build/tests/VM/runtime execution")
