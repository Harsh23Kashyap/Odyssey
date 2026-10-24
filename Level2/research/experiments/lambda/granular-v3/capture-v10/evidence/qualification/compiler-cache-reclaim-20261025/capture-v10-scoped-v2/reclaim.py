#!/usr/bin/env python3
"""Reclaim only hash-matched Cargo object intermediates from capture-v10.

The default invocation prints a preflight plan and does not delete files. To
apply, pass --apply after reviewing the selected roots and projected free
space. The script never removes executables, archives other than .rlib,
evidence artifacts, source/package inputs, or files outside the four explicit
Cargo target directories below.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time


ROOT = Path(__file__).resolve().parents[4]
OUTPUT_DIR = Path(__file__).resolve().parent / "run-001-output"
MIN_FREE_BYTES = 48 * 1024**3
ALLOWED_SUFFIXES = {".o", ".rlib", ".rmeta"}
COMPILER_OR_BUILD_COMMS = {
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


def compiler_processes() -> list[dict[str, str]]:
    result = subprocess.run(
        ["ps", "-axo", "pid=,comm="], check=True, capture_output=True, text=True
    )
    found = []
    for line in result.stdout.splitlines():
        fields = line.strip().split(None, 1)
        if len(fields) != 2:
            continue
        pid, comm = fields
        if Path(comm).name in COMPILER_OR_BUILD_COMMS:
            found.append({"pid": pid, "comm": comm})
    return found


def check_no_compilers(boundary: str) -> None:
    active = compiler_processes()
    if active:
        raise RuntimeError(f"active compiler/build process at {boundary}: {active!r}")


def checked_targets() -> list[Path]:
    targets = []
    for relative in TARGET_RELATIVE_PATHS:
        path = ROOT / relative
        if path.is_symlink() or not path.is_dir():
            raise RuntimeError(f"expected explicit non-symlink Cargo target directory: {path}")
        resolved = path.resolve(strict=True)
        resolved.relative_to(ROOT)
        targets.append(resolved)
    return targets


def gate_outputs_are_outside(targets: list[Path]) -> None:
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


def inventory(targets: list[Path]) -> list[dict]:
    rows = []
    for target in targets:
        for path in sorted(target.rglob("*")):
            if path.suffix not in ALLOWED_SUFFIXES:
                continue
            if path.is_symlink() or not path.is_file():
                raise RuntimeError(f"selected compiler intermediate is not a regular file: {path}")
            resolved = path.resolve(strict=True)
            resolved.relative_to(target)
            stat = path.stat()
            rows.append({
                "path": path.relative_to(ROOT).as_posix(),
                "bytes": stat.st_size,
                "sha256": sha256_file(path),
            })
    rows.sort(key=lambda row: row["path"])
    return rows


def write_new_json(path: Path, value: dict) -> None:
    encoded = (json.dumps(value, indent=2, sort_keys=True) + "\n").encode()
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(encoded)
            stream.flush()
            os.fsync(stream.fileno())
    except BaseException:
        try:
            os.close(descriptor)
        except OSError:
            pass
        raise


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true",
                        help="delete only inventory rows after all preflight checks pass")
    args = parser.parse_args()

    check_no_compilers("initial preflight")
    targets = checked_targets()
    gate_outputs_are_outside(targets)
    rows = inventory(targets)
    reclaim_bytes = sum(row["bytes"] for row in rows)
    free_before = shutil.disk_usage(ROOT).free
    projected_free = free_before + reclaim_bytes
    plan = {
        "scope": "capture-v10 explicit Cargo target trees; regular .o/.rlib/.rmeta only",
        "target_roots": [path.relative_to(ROOT).as_posix() for path in targets],
        "files": len(rows),
        "logical_reclaim_bytes": reclaim_bytes,
        "free_bytes_before": free_before,
        "projected_free_bytes_after": projected_free,
        "minimum_free_bytes_required": MIN_FREE_BYTES,
        "projected_guard_pass": projected_free > MIN_FREE_BYTES,
        "compiler_process_check": "none at initial preflight",
        "deletion_requested": args.apply,
        "excluded": ["gate outputs", "evidence/raw artifacts", "ELF/binaries", "source and package inputs", "all other file suffixes"],
    }
    if not args.apply:
        print(json.dumps(plan, sort_keys=True))
        return 0
    if not rows:
        raise RuntimeError("no eligible compiler intermediates found")
    if projected_free <= MIN_FREE_BYTES:
        raise RuntimeError("projected free space would not exceed the 48 GiB guard")
    if OUTPUT_DIR.exists() or OUTPUT_DIR.is_symlink():
        raise RuntimeError(f"reclaim receipt directory must be fresh: {OUTPUT_DIR}")

    # Recheck compiler activity and inventory identities before any removal.
    check_no_compilers("immediately before deletion")
    OUTPUT_DIR.mkdir(parents=True, mode=0o700, exist_ok=False)
    write_new_json(OUTPUT_DIR / "inventory.json", {
        **plan,
        "inventory_rows": rows,
        "inventory_sha256": hashlib.sha256(
            (json.dumps(rows, sort_keys=True, separators=(",", ":")) + "\n").encode()
        ).hexdigest(),
        "created_unix_ns": time.time_ns(),
        "status": "HASHED_INVENTORY_BEFORE_UNLINK",
    })

    unlinks_path = OUTPUT_DIR / "unlink-receipts.jsonl"
    removed_bytes = 0
    with unlinks_path.open("xb") as receipts:
        for ordinal, row in enumerate(rows, 1):
            check_no_compilers(f"before unlink {ordinal}")
            path = ROOT / row["path"]
            if path.is_symlink() or not path.is_file():
                raise RuntimeError(f"file changed type before unlink: {row['path']}")
            if (path.stat().st_size != row["bytes"]
                    or sha256_file(path) != row["sha256"]):
                raise RuntimeError(f"file identity changed before unlink: {row['path']}")
            path.unlink()
            receipt = {"ordinal": ordinal, **row, "status": "UNLINKED_HASH_MATCHED"}
            receipts.write((json.dumps(receipt, sort_keys=True) + "\n").encode())
            receipts.flush()
            os.fsync(receipts.fileno())
            removed_bytes += row["bytes"]

    check_no_compilers("after deletion")
    free_after = shutil.disk_usage(ROOT).free
    result = {
        "status": "RECLAIM_COMPLETED" if free_after > MIN_FREE_BYTES else "GUARD_FAILED",
        "scope": plan["scope"],
        "removed_files": len(rows),
        "removed_logical_bytes": removed_bytes,
        "free_bytes_before": free_before,
        "free_bytes_after": free_after,
        "minimum_free_bytes_required": MIN_FREE_BYTES,
        "guard_pass": free_after > MIN_FREE_BYTES,
        "compiler_process_check": "none before and after; rechecked before each unlink",
        "inventory_path": str(OUTPUT_DIR / "inventory.json"),
        "unlink_receipts_path": str(unlinks_path),
    }
    write_new_json(OUTPUT_DIR / "result.json", result)
    print(json.dumps(result, sort_keys=True))
    if free_after <= MIN_FREE_BYTES:
        raise RuntimeError("actual free space did not exceed the 48 GiB guard")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
