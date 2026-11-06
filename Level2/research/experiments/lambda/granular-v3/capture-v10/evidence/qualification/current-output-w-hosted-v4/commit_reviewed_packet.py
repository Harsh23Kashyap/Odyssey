"""Commit only the reviewed W source, immutable fixtures and finite workflow."""
from pathlib import Path
import subprocess

here = Path(__file__).resolve().parent
root = here.parents[2]
repo = root.parents[5]
def git(*args):
    return subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, text=True).stdout.strip()
assert git("branch", "--show-current") == "codex/lambda-granular-v3-r10"
assert git("rev-parse", "HEAD") == "a63ffba657729c092f7c5856ee77b5bdf53f192d"
assert not git("diff", "--cached", "--name-only")
groups = [
    ("Preserve immutable runtime99 inputs for output qualification", [p for p in (here / "immutable-current99").rglob("*") if p.is_file()]),
    ("Restore the complete frozen Arrow output-worker interface", [p for p in (here.parent / "current-output-w-rebuild-v1/source-overlay-v3").rglob("*") if p.is_file()]),
    ("Build and qualify the complete output worker with request regressions", [p for p in here.iterdir() if p.is_file()] + [p for p in (here / "templates").rglob("*") if p.is_file()] + [repo / ".github/workflows/edinburgh-granular-v3-output-w-native-v4.yml"]),
]
for message, files in groups:
    paths = sorted(str(p.relative_to(repo)) for p in files)
    git("add", "-f", "--", *paths)
    staged = git("diff", "--cached", "--name-only").splitlines()
    assert set(staged) <= set(paths) and staged, staged
    print(git("-c", "core.editor=true", "commit", "-m", message))
print("final_head", git("rev-parse", "HEAD"))
