#!/usr/bin/env python3
"""Bounded reclaim of largest inactive Cargo objects in capture-v10.

The reviewed V3 routine is adapted only to use a fresh evidence directory and
the current 3 GiB / 50 GiB stopping thresholds. It selects regular .o/.rlib
files from four explicit Cargo target roots, hashes each immediately before
unlink, checks compiler inactivity at every deletion boundary, and keeps a
durable per-file receipt prefix. It does not remove executables, evidence,
source, or package inputs.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import time


ROOT = Path(__file__).resolve().parents[4]
OUTPUT_DIR = Path(__file__).resolve().parent / "run-003-output"
MIN_RECLAIM_BYTES = 3 * 1024**3
STOP_FREE_BYTES = 50 * 1024**3
MIN_FREE_GUARD_BYTES = 48 * 1024**3
ALLOWED_SUFFIXES = {".o", ".rlib"}
BUILD_COMMS = {
    "cargo", "cargo-lambda", "rustc", "zig", "cc", "gcc", "clang",
    "clang++", "cc1", "cc1plus", "rust-lld", "ld", "ld64", "lld",
    "ld.lld", "cmake", "ninja", "make", "xcodebuild",
}
TARGET_RELATIVE_PATHS = (
    "target",
    "crates/granular-trace/target",
    "crates/telemetry-fixed-heap/target",
    "crates/telemetry-shared-ring/target",
)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def check_no_build_processes(where: str) -> None:
    result = subprocess.run(["ps", "-axo", "pid=,comm="], check=True,
                            capture_output=True, text=True)
    active = []
    for line in result.stdout.splitlines():
        fields = line.strip().split(None, 1)
        if len(fields) == 2 and Path(fields[1]).name in BUILD_COMMS:
            active.append({"pid": fields[0], "comm": fields[1]})
    if active:
        raise RuntimeError(f"build process active at {where}: {active!r}")


def checked_targets() -> list[Path]:
    targets = []
    for relative in TARGET_RELATIVE_PATHS:
        original = ROOT / relative
        if original.is_symlink() or not original.is_dir():
            raise RuntimeError(f"expected explicit non-symlink Cargo target directory: {original}")
        target = original.resolve(strict=True)
        target.relative_to(ROOT)
        targets.append(target)
    return targets


def gate_outputs_are_outside(targets: list[Path]) -> int:
    checked = 0
    gates = ROOT / "evidence/gates"
    for gate_path in sorted(gates.glob("*.json")):
        if gate_path.is_symlink() or not gate_path.is_file() or gate_path.stat().st_size > 8 * 1024**2:
            raise RuntimeError(f"gate receipt must be bounded regular JSON: {gate_path}")
        gate = json.loads(gate_path.read_bytes())
        receipt_rel = gate.get("receipt_path")
        if not isinstance(receipt_rel, str):
            continue
        receipt_path = (ROOT / receipt_rel).resolve(strict=True)
        if receipt_path.is_symlink() or not receipt_path.is_file() or receipt_path.stat().st_size > 8 * 1024**2:
            raise RuntimeError(f"gate receipt target is not bounded regular JSON: {receipt_path}")
        receipt = json.loads(receipt_path.read_bytes())
        for row in receipt.get("outputs", []):
            output_rel = row.get("path") if isinstance(row, dict) else None
            if not isinstance(output_rel, str):
                continue
            output_path = (ROOT / output_rel).resolve(strict=True)
            if any(output_path == target or target in output_path.parents for target in targets):
                raise RuntimeError(f"gate references a selected target tree: {output_path}")
            checked += 1
    return checked


def candidate_inventory(targets: list[Path]) -> list[dict]:
    rows = []
    for target in targets:
        for path in target.rglob("*"):
            if path.suffix not in ALLOWED_SUFFIXES:
                continue
            if path.is_symlink() or not path.is_file():
                raise RuntimeError(f"eligible extension is not a regular file: {path}")
            resolved = path.resolve(strict=True)
            resolved.relative_to(target)
            if any(parent.is_symlink() for parent in path.parents if parent != target.parent):
                raise RuntimeError(f"eligible path traverses a symlink: {path}")
            rows.append({"path": path.relative_to(ROOT).as_posix(),
                         "bytes": path.stat().st_size})
    rows.sort(key=lambda row: (-row["bytes"], row["path"]))
    return rows


def write_new_json(path: Path, value: dict) -> None:
    raw = (json.dumps(value, indent=2, sort_keys=True) + "\n").encode()
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true",
                        help="unlink only selected hash-verified .o/.rlib intermediates")
    args = parser.parse_args()

    check_no_build_processes("initial preflight")
    targets = checked_targets()
    gate_outputs_checked = gate_outputs_are_outside(targets)
    rows = candidate_inventory(targets)
    selected = []
    selected_bytes = 0
    for row in rows:
        if selected_bytes >= MIN_RECLAIM_BYTES:
            break
        selected.append(row)
        selected_bytes += row["bytes"]

    free_before = shutil.disk_usage(ROOT).free
    plan = {
        "scope": "four explicit capture-v10 Cargo target trees; regular .o/.rlib only",
        "target_roots": [target.relative_to(ROOT).as_posix() for target in targets],
        "eligible_files": len(rows),
        "eligible_logical_bytes": sum(row["bytes"] for row in rows),
        "selected_largest_first": len(selected),
        "selected_logical_bytes": selected_bytes,
        "gate_output_references_checked": gate_outputs_checked,
        "free_bytes_before": free_before,
        "stop_after_logical_reclaim_bytes": MIN_RECLAIM_BYTES,
        "stop_if_actual_free_exceeds_bytes": STOP_FREE_BYTES,
        "minimum_actual_free_guard_bytes": MIN_FREE_GUARD_BYTES,
        "deletion_requested": args.apply,
        "excluded": [".rmeta", "ELF and other binaries", "evidence/raw outputs", "source/package inputs", "other target trees"],
    }
    if not args.apply:
        print(json.dumps(plan, sort_keys=True))
        return 0
    if not selected or selected_bytes < MIN_RECLAIM_BYTES:
        raise RuntimeError("eligible object files cannot meet the 3 GiB minimum reclaim")
    if OUTPUT_DIR.exists() or OUTPUT_DIR.is_symlink():
        raise RuntimeError(f"receipt directory must be fresh: {OUTPUT_DIR}")

    check_no_build_processes("immediately before deletion")
    OUTPUT_DIR.mkdir(parents=True, mode=0o700, exist_ok=False)
    inventory_raw = (json.dumps(rows, sort_keys=True, separators=(",", ":")) + "\n").encode()
    write_new_json(OUTPUT_DIR / "inventory.json", {
        **plan,
        "inventory_rows": rows,
        "inventory_sha256": hashlib.sha256(inventory_raw).hexdigest(),
        "created_unix_ns": time.time_ns(),
        "status": "SIZE_INVENTORY_BEFORE_HASHED_UNLINKS",
    })

    removed_bytes = 0
    removed_count = 0
    actual_free = free_before
    unlinks_path = OUTPUT_DIR / "unlink-receipts.jsonl"
    with unlinks_path.open("xb") as receipts:
        for ordinal, row in enumerate(selected, 1):
            check_no_build_processes(f"before unlink {ordinal}")
            path = ROOT / row["path"]
            expected_target = next((target for target in targets
                                    if path.resolve(strict=False).is_relative_to(target)), None)
            if (expected_target is None or path.is_symlink() or not path.is_file()
                    or path.stat().st_size != row["bytes"]):
                raise RuntimeError(f"selected file changed type/path/size: {row['path']}")
            digest = sha256_file(path)
            path.unlink()
            receipt = {"ordinal": ordinal, **row, "sha256_before_unlink": digest,
                       "status": "UNLINKED_HASHED_REGULAR_INTERMEDIATE"}
            receipts.write((json.dumps(receipt, sort_keys=True) + "\n").encode())
            receipts.flush()
            os.fsync(receipts.fileno())
            removed_count += 1
            removed_bytes += row["bytes"]
            actual_free = shutil.disk_usage(ROOT).free
            if removed_bytes >= MIN_RECLAIM_BYTES or actual_free > STOP_FREE_BYTES:
                break

    check_no_build_processes("after deletion")
    actual_free = shutil.disk_usage(ROOT).free
    result = {
        "status": "RECLAIM_COMPLETED" if actual_free > MIN_FREE_GUARD_BYTES else "GUARD_FAILED",
        "scope": plan["scope"],
        "removed_files": removed_count,
        "removed_logical_bytes": removed_bytes,
        "free_bytes_before": free_before,
        "free_bytes_after": actual_free,
        "minimum_actual_free_guard_bytes": MIN_FREE_GUARD_BYTES,
        "actual_free_guard_pass": actual_free > MIN_FREE_GUARD_BYTES,
        "stop_free_bytes": STOP_FREE_BYTES,
        "gate_output_references_checked": gate_outputs_checked,
        "compiler_process_check": "none before/after; rechecked before each unlink",
        "inventory_path": str(OUTPUT_DIR / "inventory.json"),
        "unlink_receipts_path": str(unlinks_path),
    }
    write_new_json(OUTPUT_DIR / "result.json", result)
    print(json.dumps(result, sort_keys=True))
    if actual_free <= MIN_FREE_GUARD_BYTES:
        raise RuntimeError("actual free space did not exceed the 48 GiB guard")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
