"""Vendor the recorder crate's independent lockfile into the shared closure."""
from pathlib import Path
import sys

from actions import run_action, subprocess_checked

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "vendor" / "registry-recorder-lock"


def run(directory):
    OUT.mkdir(parents=True, exist_ok=True)
    subprocess_checked(
        ["cargo", "vendor", "--manifest-path", "crates/granular-trace/Cargo.toml",
         "--locked", "--versioned-dirs", str(OUT)],
        ROOT, directory, "cargo-vendor-recorder-lock")
    return {"vendor_directory": str(OUT.relative_to(ROOT))}


if __name__ == "__main__":
    run_action(ROOT, "vendor-recorder-standalone-lock",
               [sys.executable, str(Path(__file__).resolve())], run,
               inputs=[ROOT / "Cargo.lock", ROOT / "crates/granular-trace/Cargo.lock",
                       ROOT / "crates/granular-trace/Cargo.toml"],
               why="Close offline dependency coverage for the recorder crate's independent lockfile.")
