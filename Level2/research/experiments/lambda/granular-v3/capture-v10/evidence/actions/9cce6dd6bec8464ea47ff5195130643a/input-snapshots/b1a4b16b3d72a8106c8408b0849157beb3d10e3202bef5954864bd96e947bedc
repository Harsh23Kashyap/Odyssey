"""Merge independently versioned Cargo vendor directories without overwrites."""
from pathlib import Path
import hashlib
import shutil
import sys

from actions import run_action

ROOT = Path(__file__).resolve().parents[1]
MAIN = ROOT / "vendor/registry-vendored"
EXTRA = ROOT / "vendor/registry-recorder-lock"


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def run(_directory):
    added = []
    identical = []
    for source in sorted(EXTRA.iterdir()):
        target = MAIN / source.name
        if not target.exists():
            shutil.copytree(source, target)
            added.append(source.name)
            continue
        source_files = sorted(p.relative_to(source) for p in source.rglob("*") if p.is_file())
        target_files = sorted(p.relative_to(target) for p in target.rglob("*") if p.is_file())
        if source_files != target_files or any(digest(source / p) != digest(target / p) for p in source_files):
            raise ValueError(f"VENDOR_VERSION_COLLISION_DIFFERS: {source.name}")
        identical.append(source.name)
    return {"added_packages": added, "identical_existing_packages": identical}


if __name__ == "__main__":
    run_action(ROOT, "merge-recorder-vendor-closure",
               [sys.executable, str(Path(__file__).resolve())], run,
               inputs=[ROOT / "Cargo.lock", ROOT / "crates/granular-trace/Cargo.lock",
                       ROOT / "evidence/actions/5dab893a3ed14416bbf9ca01f74033e6/terminal.json"],
               why="Combine lockfile-specific Cargo sources into the single configured offline vendor directory.")
