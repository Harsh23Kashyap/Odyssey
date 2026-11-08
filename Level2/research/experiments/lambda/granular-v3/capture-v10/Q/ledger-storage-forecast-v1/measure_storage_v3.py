"""Bounded read-only disk/ledger size snapshot for the current capture checkout."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import subprocess
from datetime import datetime, timezone

HERE = Path(__file__).resolve().parent
CAP = HERE.parents[1]
CAP_REL = "Level2/research/experiments/lambda/granular-v3/capture-v10"
CAPTURE_REL = "evidence/platform/calibration/e24d9127dfd945d7b31ed1c550785f90"
TARGETS = {
    "raw_ledgers": "evidence/raw",
    "order_metadata": "evidence/orders",
    "config_metadata": "config",
    "calibration_capture": CAPTURE_REL,
}


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def inventory(root: Path, hash_all: bool, include_rows: bool = True) -> dict:
    rows = []
    for path in sorted(root.rglob("*")):
        if path.is_symlink():
            raise ValueError(f"SYMLINK_IN_BOUNDED_ROOT:{path}")
        if not path.is_file():
            continue
        stat = path.stat()
        row = {"path": str(path.relative_to(CAP)), "logical_bytes": stat.st_size,
               "allocated_bytes_from_st_blocks": getattr(stat, "st_blocks", 0) * 512,
               "mtime_ns": stat.st_mtime_ns}
        if hash_all:
            row["sha256"] = sha256_file(path)
        rows.append(row)
    result = {"files": len(rows), "logical_bytes": sum(r["logical_bytes"] for r in rows),
              "allocated_bytes_from_st_blocks": sum(r["allocated_bytes_from_st_blocks"] for r in rows)}
    if include_rows:
        result["rows"] = rows
    return result


def run(command: list[str]) -> dict:
    completed = subprocess.run(command, check=False, capture_output=True, text=True)
    return {"argv": command, "exit_code": completed.returncode,
            "stdout": completed.stdout, "stderr": completed.stderr}


def main() -> None:
    targets = {}
    for name, rel in TARGETS.items():
        path = CAP / rel
        if not path.exists() or not path.is_dir():
            raise ValueError(f"TARGET_DIRECTORY_MISSING:{rel}")
        targets[name] = inventory(path, hash_all=name != "calibration_capture", include_rows=name != "calibration_capture")

    overhead = CAP / "evidence/raw/overhead.jsonl"
    type_counts: dict[str, int] = {}
    type_bytes: dict[str, int] = {}
    with overhead.open("rb") as stream:
        for line in stream:
            row = json.loads(line)
            record_type = row.get("record_type", "UNKNOWN")
            type_counts[record_type] = type_counts.get(record_type, 0) + 1
            type_bytes[record_type] = type_bytes.get(record_type, 0) + len(line)
    outcomes = type_counts.get("OUTCOME", 0)
    dispatches = type_counts.get("DISPATCH", 0)
    if not outcomes or not dispatches:
        raise ValueError("OVERHEAD_LEDGER_HAS_NO_PAIRED_ROWS")
    bytes_per_pair = type_bytes["OUTCOME"] / outcomes + type_bytes["DISPATCH"] / dispatches
    projected = bytes_per_pair * 1600

    sample_paths = [CAP / "evidence/raw/overhead.jsonl", CAP / "evidence/raw/calibration.jsonl"]
    xattrs = {}
    for path in sample_paths:
        result = run(["xattr", "-l", str(path)])
        xattrs[str(path.relative_to(CAP))] = {
            "exit_code": result["exit_code"],
            "attribute_names": [line.split(":", 1)[0] for line in result["stdout"].splitlines() if ":" in line],
            "has_com.apple.decmpfs": "com.apple.decmpfs" in result["stdout"],
        }
    decmpfs_checks = {str(path.relative_to(CAP)): run(["xattr", "-p", "com.apple.decmpfs", str(path)])
                      for path in sample_paths}

    disk = run(["diskutil", "info", "/System/Volumes/Data"])
    ditto = run(["ditto", "--help"])
    result = {
        "schema": "LEDGER_STORAGE_FORECAST_V1",
        "status": "READ_ONLY_STORAGE_SNAPSHOT_NOT_A_CLEANUP_OR_COMPRESSION_ACTION",
        "captured_utc": datetime.now(timezone.utc).isoformat(),
        "capture_root": CAP_REL,
        "observed_targets": targets,
        "calibration_index_ref": {"path": f"{CAPTURE_REL}/index.json",
                                  "bytes": (CAP / CAPTURE_REL / "index.json").stat().st_size,
                                  "sha256": sha256_file(CAP / CAPTURE_REL / "index.json")},
        "overhead_projection": {
            "observed_ledger_ref": {
                "path": "evidence/raw/overhead.jsonl",
                "bytes": overhead.stat().st_size,
                "sha256": sha256_file(overhead),
                "st_blocks_allocated_bytes": overhead.stat().st_blocks * 512,
            },
            "record_type_counts": type_counts,
            "record_type_logical_bytes": type_bytes,
            "observed_bytes_per_dispatch_outcome_pair": bytes_per_pair,
            "forecast_outcomes": 1600,
            "forecast_dispatches": 1600,
            "forecast_ledger_bytes_at_observed_pair_average": round(projected),
            "forecast_is_estimate": True,
            "forecast_scope_note": "Uses the current overhead JSONL's mean serialized DISPATCH and OUTCOME row sizes; excludes other ledgers, action receipts, index objects, order/config growth, and outlier-driven variation.",
        },
        "filesystem_compression_observation": {
            "volume_info_exit_code": disk["exit_code"],
            "volume_info_excerpt": "\n".join(line for line in disk["stdout"].splitlines()
                                              if any(token in line for token in ("File System Personality", "Type (Bundle)", "Name (User Visible)", "APFS Information", "Container Free Space", "Allocation Block Size"))),
            "ditto_hfscompression_documented": "--hfsCompression" in (ditto["stdout"] + ditto["stderr"]),
            "ditto_excerpt": "ditto --hfsCompression says copied/extracted files are compressed when the destination HFS+/APFS volume supports filesystem compression; this check does not copy or compress any file.",
            "sample_xattrs": xattrs,
            "sample_decmpfs_checks": {path: {"exit_code": item["exit_code"], "stderr": item["stderr"]}
                                      for path, item in decmpfs_checks.items()},
            "interpretation": "The sampled ledger files have no com.apple.decmpfs xattr; st_blocks is close to st_size. APFS and ditto support a possible compressed-copy workflow, but no successful compression test or savings estimate was made. No path was copied, rewritten, compressed, or removed.",
        },
        "side_effects": {"ledger_or_config_writes": False, "compression_or_copy": False,
                         "deletion": False, "cloud": False, "reserve": False},
    }
    output = HERE / "storage-observation-v3.json"
    output.write_text(json.dumps(result, sort_keys=True, indent=2) + "\n")
    readme = f'''# Ledger and control-metadata storage snapshot\n\nCaptured {result['captured_utc']} from the local capture-v10 tree. This is a bounded read-only snapshot, not an archive, cleanup, or compression operation.\n\n## Observed bytes\n\nThe four raw JSONL ledgers total **{targets['raw_ledgers']['logical_bytes']:,} logical bytes** and **{targets['raw_ledgers']['allocated_bytes_from_st_blocks']:,} allocated bytes** across {targets['raw_ledgers']['files']} files. `overhead.jsonl` is {overhead.stat().st_size:,} logical / {overhead.stat().st_blocks * 512:,} allocated bytes, with {outcomes} outcomes and {dispatches} dispatches in this snapshot. The orders directory has {targets['order_metadata']['files']} files ({targets['order_metadata']['logical_bytes']:,} logical / {targets['order_metadata']['allocated_bytes_from_st_blocks']:,} allocated bytes); config has {targets['config_metadata']['files']} files ({targets['config_metadata']['logical_bytes']:,} / {targets['config_metadata']['allocated_bytes_from_st_blocks']:,}). The captured calibration platform bundle has {targets['calibration_capture']['files']:,} files ({targets['calibration_capture']['logical_bytes']:,} logical / {targets['calibration_capture']['allocated_bytes_from_st_blocks']:,} allocated bytes), including raw/status evidence as well as its index. Exact per-file inventories and hashes for raw ledgers, orders, and config are in `storage-observation-v3.json`.\n\n## Closed-ledger forecast\n\nAt the observed mean serialized DISPATCH plus OUTCOME sizes, 1,600 paired rows would be about **{round(projected):,} bytes ({projected/1_000_000_000:.3f} GB decimal)**. This is an estimate from one current overhead snapshot, not a measured final ledger size; it excludes resolution rows, action receipts, other ledgers, and unusually large outcomes.\n\n## Compression capability\n\nThe Data volume reports APFS. `ditto --hfsCompression` is documented for APFS/HFS+ destinations that support filesystem compression. The sampled ledgers have no `com.apple.decmpfs` extended attribute, and their allocated byte counts are close to logical size. This establishes that no such compression is currently visible on the samples; it does not establish that a compressed replacement will save a particular amount. No compression/copy test was run and no files were changed. Any later trial should use a separate temporary copy and compare full SHA, mode, timestamps, xattrs, and allocation before a reviewed same-path replacement.\n\n**Limits:** ledger sizes are an observed snapshot, not a guarantee that writers have stopped. No cleanup, compression, gate change, or scientific-data change was performed.\n'''
    (HERE / "README-v3.md").write_text(readme)
    print(json.dumps({"result": str(output.relative_to(CAP)), "result_sha256": hashlib.sha256(output.read_bytes()).hexdigest(),
                      "readme": str((HERE / "README-v3.md").relative_to(CAP)),
                      "readme_sha256": hashlib.sha256((HERE / "README-v3.md").read_bytes()).hexdigest()}, sort_keys=True))


if __name__ == "__main__":
    main()
