#!/usr/bin/env python3
"""Read-only inventory of inactive build artifact trees for later review.

This does not archive, upload, or remove any source. It hashes only files under
evidence/build/artifacts and the exact historical build manifests that name
those artifact trees. The current runtime99 artifact directory is excluded.
"""
from __future__ import annotations

import hashlib
import json
import os
import pathlib
import stat
import subprocess
import sys
from collections import defaultdict
from datetime import datetime, timezone

CAP = pathlib.Path(__file__).resolve().parents[2]
ARTIFACTS_REL = "evidence/build/artifacts"
HISTORY_REL = "evidence/build/history"
CURRENT_ID = "7b316c7d04ca2a7cc6ae1fe656ec9a4176aff6c481116c3e14ab06d883482e5d"
STRICT_REL = "Q/runtime99-controller-allowlist-v23/strict-source-transition-result-v1.json"
STRICT_SHA = "69c82ba9028d8ee0a9841e1618e5e6c3d78a42182a3d4a9831a46d5eadaf056b"
BUILD_REL = "evidence/build/manifest.json"
BUILD_SHA = "38aa24566e350c42ff88837f3419070cc0ab6c65f3adaf0ad7af179b8534ed0a"
INDEX_REL = "evidence/deployment/generations/99a0fdc081f4435d23820418dc2d0b8ba85c9f2a2e208ce276e8dc2f0078b084/2731cf75f942e937a06d874f624c940b7031f5c4836ddde087cdb0d80fa04b3b/index.json"
INDEX_SHA = "ee0745761bfaf68125cf4051736e0e11ea2b5455d81b5fc21cee3af650ef7fee"
OUTPUT_REL = "Q/historical-inactive-artifact-preservation-v1/inventory-v1.json"
CHUNK = 1024 * 1024


def digest_file(path: pathlib.Path) -> tuple[int, str]:
    h = hashlib.sha256()
    size = 0
    with path.open("rb") as src:
        while True:
            block = src.read(CHUNK)
            if not block:
                break
            h.update(block)
            size += len(block)
    return size, h.hexdigest()


def ref(path: pathlib.Path) -> dict:
    raw = path.read_bytes()
    return {"path": path.relative_to(CAP).as_posix(), "bytes": len(raw),
            "sha256": hashlib.sha256(raw).hexdigest()}


def require_ref(rel: str, expected_sha: str) -> tuple[dict, dict]:
    path = CAP / rel
    if path.is_symlink() or not path.is_file():
        raise RuntimeError("PINNED_REF_NOT_REGULAR:" + rel)
    actual = ref(path)
    if actual["sha256"] != expected_sha:
        raise RuntimeError("PINNED_REF_DRIFT:" + rel)
    return json.loads(path.read_bytes()), actual


def selected_metadata(selected_ids: set[str], forbidden_refs: set[str]) -> list[pathlib.Path]:
    out: list[pathlib.Path] = []
    for path in sorted((CAP / HISTORY_REL).glob("manifest.json.*.json")):
        rel = path.relative_to(CAP).as_posix()
        if rel in forbidden_refs or path.is_symlink() or not path.is_file():
            continue
        try:
            doc = json.loads(path.read_bytes())
        except Exception:
            continue
        referenced: set[str] = set()
        for key in ("worker_package_path", "telemetry_layer_path", "lambda_dir"):
            value = doc.get(key)
            if isinstance(value, str) and value.startswith(ARTIFACTS_REL + "/"):
                components = value.split("/")
                if len(components) >= 4:
                    referenced.add(components[3])
        if referenced and referenced.issubset(selected_ids):
            out.append(path)
    return out


def assert_no_open_handles(paths: list[pathlib.Path]) -> None:
    for start in range(0, len(paths), 64):
        proc = subprocess.run(["lsof", "-t", *map(str, paths[start:start + 64])],
                              capture_output=True, text=True, check=False)
        if proc.returncode not in (0, 1):
            raise RuntimeError("LSOF_CHECK_FAILED")
        if proc.stdout.strip():
            raise RuntimeError("OPEN_HANDLE_FOUND_IN_INACTIVE_ARTIFACT_SELECTION")


def stat_row(path: pathlib.Path) -> dict:
    rel = path.relative_to(CAP).as_posix()
    if path.is_symlink():
        raise RuntimeError("SYMLINK_REFUSED:" + rel)
    st = path.lstat()
    if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1:
        raise RuntimeError("NONPRIVATE_REGULAR_FILE_REFUSED:" + rel)
    size, sha = digest_file(path)
    after = path.lstat()
    before_tuple = (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_mode, st.st_uid, st.st_gid, st.st_nlink)
    after_tuple = (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns, after.st_mode, after.st_uid, after.st_gid, after.st_nlink)
    if before_tuple != after_tuple or size != st.st_size:
        raise RuntimeError("SOURCE_CHANGED_WHILE_INVENTORY_HASHING:" + rel)
    return {"path": rel, "bytes": size, "sha256": sha, "mode": stat.S_IMODE(st.st_mode),
            "uid": st.st_uid, "gid": st.st_gid, "mtime_ns": st.st_mtime_ns,
            "device": st.st_dev, "inode": st.st_ino, "allocated_bytes_estimate": st.st_blocks * 512}


def main() -> None:
    strict, strict_ref = require_ref(STRICT_REL, STRICT_SHA)
    build, build_ref = require_ref(BUILD_REL, BUILD_SHA)
    index, index_ref = require_ref(INDEX_REL, INDEX_SHA)
    if strict.get("status") != "QUALIFIED_NATIVE_RUNTIME99_CONTROLLER_SOURCE_TRANSITION":
        raise RuntimeError("CURRENT_STRICT_STATUS_MISMATCH")
    if build.get("source_freeze_sha256") != "c0c072092a217efc6bf4edbcf8cbc90fcc6d0f4d18358edf190321114ae66e4c":
        raise RuntimeError("CURRENT_BUILD_FREEZE_MISMATCH")
    active_paths = {build.get("worker_package_path"), build.get("telemetry_layer_path"), build.get("lambda_dir")}
    active_dir = CAP / ARTIFACTS_REL / CURRENT_ID
    if not active_dir.is_dir() or active_dir.is_symlink():
        raise RuntimeError("CURRENT_ARTIFACT_DIR_MISSING")
    if not active_paths or any(not p or CURRENT_ID not in p for p in active_paths):
        raise RuntimeError("CURRENT_BUILD_ARTIFACT_PATH_MISMATCH")
    if index.get("generation", {}).get("source_freeze_sha256") != "99a0fdc081f4435d23820418dc2d0b8ba85c9f2a2e208ce276e8dc2f0078b084":
        raise RuntimeError("CURRENT_RUNTIME_INDEX_PARENT_MISMATCH")
    active_function_builds = {row.get("package_sha256") for row in index.get("functions", [])}
    if active_function_builds != {build.get("package_sha256")}:
        raise RuntimeError("CURRENT_RUNTIME_PACKAGE_SET_MISMATCH")

    proof_refs = strict.get("binding", {}).get("proof_refs", [])
    forbidden_refs = {row["path"] for row in proof_refs if isinstance(row, dict) and isinstance(row.get("path"), str)}
    all_dirs = sorted((CAP / ARTIFACTS_REL).iterdir())
    selected_dirs = []
    excluded_hardlink_dirs = []
    for directory in all_dirs:
        if not directory.is_dir() or directory.is_symlink() or directory.name == CURRENT_ID:
            continue
        hardlinks = []
        for base, dirs, names in os.walk(directory, followlinks=False):
            dirs[:] = [name for name in dirs if name not in {"reserve", "sealed-reserve"} and not (pathlib.Path(base) / name).is_symlink()]
            for name in names:
                path = pathlib.Path(base) / name
                if path.is_symlink():
                    raise RuntimeError("ARTIFACT_SYMLINK_REFUSED:" + path.relative_to(CAP).as_posix())
                if path.is_file() and path.lstat().st_nlink != 1:
                    hardlinks.append({"path": path.relative_to(CAP).as_posix(), "nlink": path.lstat().st_nlink,
                                      "bytes": path.lstat().st_size})
        if hardlinks:
            excluded_hardlink_dirs.append({"artifact_id": directory.name, "reason": "CONTAINS_HARDLINKED_FILE",
                                           "files": hardlinks})
        else:
            selected_dirs.append(directory)
    selected_ids = {p.name for p in selected_dirs}
    files: list[pathlib.Path] = []
    for directory in selected_dirs:
        for base, dirs, names in os.walk(directory, followlinks=False):
            dirs[:] = [name for name in dirs if name not in {"reserve", "sealed-reserve"} and not (pathlib.Path(base) / name).is_symlink()]
            for name in names:
                path = pathlib.Path(base) / name
                if path.is_symlink():
                    raise RuntimeError("ARTIFACT_SYMLINK_REFUSED:" + path.relative_to(CAP).as_posix())
                if path.is_file():
                    files.append(path)
    metadata = selected_metadata(selected_ids, forbidden_refs)
    all_paths = sorted(set(files + metadata))
    assert_no_open_handles(all_paths)
    rows = [stat_row(path) for path in all_paths]
    artifact_rows = [row for row in rows if row["path"].startswith(ARTIFACTS_REL + "/")]
    metadata_rows = [row for row in rows if row["path"].startswith(HISTORY_REL + "/")]
    ids_by_hash: dict[str, list[dict]] = defaultdict(list)
    for row in artifact_rows:
        ids_by_hash[row["sha256"]].append(row)
    unique_bytes = sum(max(row["bytes"] for row in group) for group in ids_by_hash.values())
    logical_bytes = sum(row["bytes"] for row in rows)
    allocated_estimate = sum(row["allocated_bytes_estimate"] for row in rows)
    data = {
        "schema_version": "historical-inactive-build-artifact-inventory-v1",
        "status": "READ_ONLY_INVENTORY_ONLY_NOT_ARCHIVED_NOT_UPLOADED_NOT_RELEASE_AUTHORITY",
        "scope": {"artifact_root": ARTIFACTS_REL, "selected_artifact_dirs": sorted(selected_ids),
                  "excluded_current_runtime99_artifact_dir": CURRENT_ID,
                  "excluded_hardlinked_artifact_dirs": excluded_hardlink_dirs,
                  "included_metadata_root": HISTORY_REL,
                  "source_objects_included": False, "raw_measurement_data_included": False,
                  "reserve_paths_included": False, "current_w_artifacts_included": False},
        "basis_refs": {"current_strict_result": strict_ref, "current_build_manifest": build_ref,
                       "current_runtime99_index": index_ref},
        "counts": {"artifact_dirs": len(selected_dirs), "artifact_files": len(artifact_rows),
                   "historical_manifest_files": len(metadata_rows), "all_files": len(rows),
                   "unique_artifact_body_hashes": len(ids_by_hash), "duplicate_artifact_bodies": len(artifact_rows)-len(ids_by_hash)},
        "size_estimates": {"logical_bytes": logical_bytes, "artifact_logical_bytes": sum(row["bytes"] for row in artifact_rows),
                           "historical_metadata_logical_bytes": sum(row["bytes"] for row in metadata_rows),
                           "unique_artifact_body_bytes": unique_bytes,
                           "duplicate_logical_bytes": sum(row["bytes"] for row in artifact_rows)-unique_bytes,
                           "allocated_blocks_estimate_bytes": allocated_estimate,
                           "compression_size": "NOT_MEASURED",
                           "compressed_archive_limit_bytes": 1_073_741_824,
                           "raw_archive_limit_bytes": 4_294_967_296},
        "excluded_strict_proof_ref_paths": sorted(forbidden_refs),
        "files": rows,
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "campaign_admission": False, "deployment_authorized": False, "dispatch_authorized": False,
        "query_invoked": False, "upload_performed": False, "local_removal_performed": False,
    }
    out = CAP / OUTPUT_REL
    if out.exists():
        raise RuntimeError("INVENTORY_OUTPUT_ALREADY_EXISTS")
    raw = (json.dumps(data, sort_keys=True, indent=2) + "\n").encode()
    out.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(out, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        view = memoryview(raw)
        while view:
            n = os.write(fd, view)
            if n <= 0:
                raise OSError("SHORT_WRITE")
            view = view[n:]
        os.fsync(fd)
    finally:
        os.close(fd)
    print(json.dumps({"status": data["status"], "path": OUTPUT_REL, "bytes": len(raw),
                      "sha256": hashlib.sha256(raw).hexdigest(), "artifact_logical_bytes": data["size_estimates"]["artifact_logical_bytes"],
                      "allocated_blocks_estimate_bytes": allocated_estimate, "artifact_dirs": len(selected_dirs),
                      "artifact_files": len(artifact_rows), "open_handles": 0}, sort_keys=True))


if __name__ == "__main__":
    main()
