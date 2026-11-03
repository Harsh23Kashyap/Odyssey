"""Prepare a copied, fault-harness-only V7 bundle; never launches QEMU or cloud work."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import time

ROOT = Path(__file__).resolve().parents[4]
HERE = Path(__file__).resolve().parent
SOURCE_BUNDLE = ROOT / "evidence/qualification/repaired-instrument-warm-protocol-v2/input-bundle-actual-v7"
PATCHED_HARNESS = HERE / "source/pressure_fixture.py"
DEST = HERE / "input-bundle-faultfix-v1"
FLOOR_BYTES = 51539607552
PREPARE_HEADROOM = 3 * 1024**3
MAX_FILES = 2048
MAX_MANIFEST = 2 * 1024 * 1024


def sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def require(ok: bool, code: str) -> None:
    if not ok:
        raise RuntimeError(code)


def prepare() -> dict:
    require(shutil.disk_usage(ROOT).free >= FLOOR_BYTES + PREPARE_HEADROOM,
            "DISK_FLOOR_PLUS_3_GIB")
    require(not DEST.exists() and not DEST.is_symlink(), "BUNDLE_DESTINATION_EXISTS")
    require(PATCHED_HARNESS.is_file() and not PATCHED_HARNESS.is_symlink(), "PATCHED_HARNESS_MISSING")
    source_manifest_path = SOURCE_BUNDLE / "input-manifest.json"
    source_manifest = json.loads(source_manifest_path.read_text())
    require(source_manifest.get("status") == "INPUT_BUNDLE_STAGED_NOT_RUN",
            "SOURCE_BUNDLE_NOT_STAGED")
    source_rows = source_manifest.get("files")
    require(isinstance(source_rows, list) and 0 < len(source_rows) <= MAX_FILES,
            "SOURCE_BUNDLE_ROWS")
    expected = {}
    for row in source_rows:
        rel = row.get("path")
        require(isinstance(rel, str) and rel not in expected
                and not Path(rel).is_absolute() and ".." not in Path(rel).parts,
                "SOURCE_BUNDLE_PATH")
        expected[rel] = row
    source_paths = [p for p in SOURCE_BUNDLE.rglob("*") if p.is_file()]
    require(len(source_paths) == len(expected) + 1, "SOURCE_BUNDLE_FILESET")
    require(all(not p.is_symlink() and stat.S_ISREG(p.lstat().st_mode) for p in source_paths),
            "SOURCE_BUNDLE_FILE_TYPE")
    require(sha(source_manifest_path) == "12d6c206f1206f8b7399ce7d4672373724e65013b3570acba6f6c79a43eae11d",
            "SOURCE_V7_MANIFEST_SHA")
    shutil.copytree(SOURCE_BUNDLE, DEST, symlinks=False, copy_function=shutil.copy2)
    shutil.copy2(PATCHED_HARNESS, DEST / "pressure_fixture.py")
    dest_manifest_path = DEST / "input-manifest.json"
    manifest = json.loads(dest_manifest_path.read_text())
    harness_row = next((row for row in manifest["files"] if row["path"] == "pressure_fixture.py"), None)
    require(harness_row is not None, "HARNESS_NOT_IN_BUNDLE_MANIFEST")
    harness_row["bytes"] = (DEST / "pressure_fixture.py").stat().st_size
    harness_row["sha256"] = sha(DEST / "pressure_fixture.py")
    manifest["files"] = sorted(manifest["files"], key=lambda row: row["path"])
    manifest["staged_payload_bytes"] = sum(row["bytes"] for row in manifest["files"])
    manifest["derived_from_input_bundle_manifest_sha256"] = sha(source_manifest_path)
    manifest["fault_harness_source_sha256"] = sha(PATCHED_HARNESS)
    manifest["fault_harness_scope"] = ["trace_cap", "collector_sink_failure"]
    raw = (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode()
    require(len(raw) <= MAX_MANIFEST, "DERIVED_MANIFEST_SIZE")
    temp = dest_manifest_path.with_suffix(".json.partial")
    with temp.open("xb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temp, dest_manifest_path)
    dfd = os.open(DEST, os.O_RDONLY)
    try:
        os.fsync(dfd)
    finally:
        os.close(dfd)
    seen = {p.relative_to(DEST).as_posix() for p in DEST.rglob("*") if p.is_file()}
    require(seen == set(expected) | {"input-manifest.json"}, "DERIVED_BUNDLE_FILESET")
    for rel, row in expected.items():
        path = DEST / rel
        actual = path.stat()
        if rel == "pressure_fixture.py":
            require(actual.st_size == harness_row["bytes"] and sha(path) == harness_row["sha256"],
                    "FIXED_HARNESS_MEMBER_HASH")
        else:
            require(actual.st_size == row["bytes"] and sha(path) == row["sha256"],
                    "COPIED_SOURCE_MEMBER_CHANGED:" + rel)
    parsed = json.loads(dest_manifest_path.read_text())
    require(parsed.get("status") == "INPUT_BUNDLE_STAGED_NOT_RUN"
            and parsed.get("source_freeze_sha256") == source_manifest.get("source_freeze_sha256")
            and parsed.get("build_manifest_sha256") == source_manifest.get("build_manifest_sha256")
            and parsed.get("helper_sha256") == source_manifest.get("helper_sha256")
            and parsed.get("launcher_sha256") == source_manifest.get("launcher_sha256")
            and parsed.get("probe_sha256") == source_manifest.get("probe_sha256"),
            "PRODUCTION_IDENTITY_CHANGED")
    return {
        "status": "FAULT_FIX_BUNDLE_PREPARED_NOT_RUN",
        "source_bundle_manifest_sha256": sha(source_manifest_path),
        "derived_bundle_path": DEST.relative_to(ROOT).as_posix(),
        "derived_bundle_manifest_sha256": sha(dest_manifest_path),
        "derived_file_count": len(parsed["files"]),
        "derived_payload_bytes": parsed["staged_payload_bytes"],
        "fault_harness_source_sha256": sha(PATCHED_HARNESS),
        "production_identity_unchanged": True,
        "qemu_or_cloud_started": False,
        "created_utc_ns": time.time_ns(),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--prepare", action="store_true")
    args = parser.parse_args()
    if not args.prepare:
        print(json.dumps({"status": "DRY_SOURCE_ONLY_NOT_PREPARED",
                          "qemu_or_cloud_started": False}, sort_keys=True))
        return 0
    print(json.dumps(prepare(), sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
