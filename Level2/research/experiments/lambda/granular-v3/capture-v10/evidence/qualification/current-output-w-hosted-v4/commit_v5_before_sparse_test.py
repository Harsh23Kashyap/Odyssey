"""Commit the reviewed checkout correction locally; do not push or launch."""
from pathlib import Path
import subprocess
import re

here = Path(__file__).resolve().parent
root = here.parents[2]
repo = root.parents[5]
def git(*args):
    return subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, text=True).stdout.strip()
assert git("branch", "--show-current") == "codex/lambda-granular-v3-r10"
assert git("rev-parse", "HEAD") == "2f3330f49272419f00e44d9b3983e4891b4fbb17"
assert not git("diff", "--cached", "--name-only")
files = [here / n for n in ["output-w-native-candidate-v5.yml", "recursive-sparse-audit-v5.json", "root-execution-review-v5.json", "issue_root_review_v5.py", "test_actual_sparse_preflight.py", "actual-sparse-old-v4-negative.json", Path(__file__).name]]
files += [repo / ".github/workflows/edinburgh-granular-v3-output-w-native-v4.yml"]
files += [p for p in (root / "evidence/actions/32c96d3a58384450897a906f14f11aee").iterdir() if p.is_file()]
for p in files:
    assert p.is_file() and not p.is_symlink(), str(p)
    assert not re.search(rb"(?:AKIA|ASIA)[A-Z0-9]{16}|[?&]X-Amz-Signature=[0-9a-f]{32}|-----BEGIN [A-Z ]*PRIVATE KEY-----|gh[pousr]_[A-Za-z0-9]{20,}", p.read_bytes()), str(p)
paths = sorted(str(p.relative_to(repo)) for p in files)
git("add", "-f", "--", *paths)
assert set(git("diff", "--cached", "--name-only").splitlines()) <= set(paths)
print(git("-c", "core.editor=true", "commit", "-m", "Include every referenced manifest in the output-worker sparse checkout"))
print("local_commit_not_pushed", git("rev-parse", "HEAD"))
