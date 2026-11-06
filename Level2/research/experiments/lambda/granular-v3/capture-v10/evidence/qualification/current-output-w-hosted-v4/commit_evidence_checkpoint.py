"""Commit the exact sparse proof, retained failure/archive evidence and journal."""
from pathlib import Path
import subprocess
import re

here = Path(__file__).resolve().parent
root = here.parents[2]
repo = root.parents[5]
def git(*args):
    return subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, text=True).stdout.strip()
assert git("branch", "--show-current") == "codex/lambda-granular-v3-r10"
assert git("rev-parse", "HEAD") == "9b03d7a34000a46e0071b1e839dd2ef4f9bac3ad"
assert not git("diff", "--cached", "--name-only")
reuse = here.parent / "current-output-w-qualification-reuse-v1"
files = [root.parent / "ENGINEERING-JOURNAL.md", root.parents[4] / "reports/study-guide/edinburgh-study-guide.html"]
files += [here / name for name in ["actual-sparse-corrected-v5-positive.json", "record_v5_live_checkpoint.py", "live-run-42251752090-checkpoint-v1.json", "read-secret-setup-v4-before-v5-renewal.json", "prior-transport-reconciled-for-v5.json", "read-secret-setup-v4.json", Path(__file__).name]]
files += [reuse / name for name in ["record_verified_failure_checkpoint.py", "verified-interface-failure-checkpoint-v1.json", "evict_verified_duplicate_handoff.py", "verified-duplicate-handoff-cache-eviction-v1.json"]]
files += [reuse / "run-42244629873" / name for name in ["original-archive-preservation.json", "failure.json", "fixture/failure.json", "fixture/linux-fixture-request-Wipc-1000-m1769.response.json"]]
files += [p for p in (root / "evidence/actions/42f624f2300643bb84e1f8434e15c5cb").iterdir() if p.is_file()]
for p in files:
    assert p.is_file() and not p.is_symlink(), str(p)
    raw = p.read_bytes()
    assert not re.search(rb"(?:AKIA|ASIA)[A-Z0-9]{16}|[?&]X-Amz-Signature=[0-9a-f]{32}|gh[pousr]_[A-Za-z0-9]{20,}", raw), str(p)
    # The journal preserves synthetic PEM-header rejection tests, not PEM bodies.
    assert not re.search(rb"-----BEGIN [A-Z ]*PRIVATE KEY-----\r?\n[A-Za-z0-9+/=]{32,}", raw), str(p)
paths = sorted(str(p.relative_to(repo)) for p in files)
git("add", "-f", "--", *paths)
assert set(git("diff", "--cached", "--name-only").splitlines()) <= set(paths)
print(git("-c", "core.editor=true", "commit", "-m", "Record exact output preflight, archived failures and current research status"))
print("head", git("rev-parse", "HEAD"))
