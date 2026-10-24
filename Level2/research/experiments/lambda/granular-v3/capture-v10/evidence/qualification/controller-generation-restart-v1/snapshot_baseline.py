#!/usr/bin/env python3
"""Create an immutable local baseline for a controller-only generation restart.

Preparation utility only. It performs no AWS calls and does not edit canonical
freeze, build, qualification, deployment, gate, or source files. It is not run
as part of authoring this file.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import tempfile
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
BASELINE = HERE / "baseline"
SOURCES = {
    "source_freeze": Path("evidence/source/freeze.json"),
    "build_manifest": Path("evidence/build/manifest.json"),
    "qualification": Path("evidence/qualification/telemetry-allocation-x86.json"),
    "generation_index": Path(
        "evidence/deployment/generations/a1e6b5b1be3556b473d8ab41e8d658ef2fc79d39b7fc33c7b9719c7b38f5fac1/"
        "b994bc8910adb65464bffa6423f941521fa26aafcc7bfd4cdccff79761b928da/index.json"
    ),
}
SNAPSHOT_NAMES = {
    "source_freeze": "source-freeze.json",
    "build_manifest": "build-manifest.json",
    "qualification": "telemetry-allocation-x86.json",
    "generation_index": "generation-index.json",
}


def require(ok: bool, code: str) -> None:
    if not ok:
        raise RuntimeError(code)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def contained_regular(relative: Path) -> Path:
    require(not relative.is_absolute() and ".." not in relative.parts,
            "BASELINE_SOURCE_PATH_INVALID")
    path = ROOT
    for part in relative.parts:
        path = path / part
        require(not path.is_symlink(), "BASELINE_SOURCE_SYMLINK:" + str(relative))
    require(path.is_file(), "BASELINE_SOURCE_MISSING:" + str(relative))
    return path


def load_json(path: Path, code: str) -> Any:
    try:
        return json.loads(path.read_text())
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise RuntimeError(code) from exc


def preflight() -> dict[str, dict[str, Any]]:
    paths = {key: contained_regular(relative) for key, relative in SOURCES.items()}
    freeze = load_json(paths["source_freeze"], "BASELINE_FREEZE_INVALID")
    manifest = load_json(paths["build_manifest"], "BASELINE_BUILD_MANIFEST_INVALID")
    qualification = load_json(paths["qualification"], "BASELINE_QUALIFICATION_INVALID")
    generation = load_json(paths["generation_index"], "BASELINE_GENERATION_INDEX_INVALID")

    freeze_sha = sha256(paths["source_freeze"])
    manifest_sha = sha256(paths["build_manifest"])
    require(isinstance(manifest, dict)
            and manifest.get("source_freeze_sha256") == freeze_sha,
            "BASELINE_BUILD_NOT_BOUND_TO_CURRENT_FREEZE")
    require(isinstance(qualification, dict)
            and qualification.get("outcome") == "PASS"
            and qualification.get("qualification_stage") == "LOCAL_PINNED_X86_READINESS"
            and qualification.get("source_freeze_sha256") == freeze_sha
            and qualification.get("build_manifest_sha256") == manifest_sha,
            "BASELINE_QUALIFICATION_BINDING_INVALID")
    identity = generation.get("generation") if isinstance(generation, dict) else None
    functions = generation.get("functions") if isinstance(generation, dict) else None
    require(isinstance(identity, dict)
            and identity.get("source_freeze_sha256") == freeze_sha
            and identity.get("build_manifest_sha256") == manifest_sha
            and identity.get("worker_package_sha256") == manifest.get("package_sha256")
            and identity.get("telemetry_layer_sha256") == manifest.get("telemetry_layer_sha256")
            and generation.get("telemetry_extension_status") == "DEPLOYED"
            and isinstance(functions, list) and len(functions) == 4
            and all(isinstance(row, dict) for row in functions),
            "BASELINE_GENERATION_BINDING_INVALID")

    return {
        key: {
            "original_path": relative.as_posix(),
            "snapshot_name": SNAPSHOT_NAMES[key],
            "bytes": paths[key].stat().st_size,
            "sha256": sha256(paths[key]),
        }
        for key, relative in SOURCES.items()
    }


def snapshot() -> Path:
    require(not BASELINE.exists() and not BASELINE.is_symlink(),
            "BASELINE_DESTINATION_ALREADY_EXISTS")
    entries = preflight()
    staging = Path(tempfile.mkdtemp(prefix=".baseline-staging-", dir=HERE))
    try:
        for key, entry in entries.items():
            source = ROOT / entry["original_path"]
            target = staging / entry["snapshot_name"]
            shutil.copyfile(source, target)
            require(target.stat().st_size == entry["bytes"] and sha256(target) == entry["sha256"],
                    "BASELINE_SNAPSHOT_COPY_MISMATCH:" + key)
        index = {
            "schema_version": 1,
            "status": "IMMUTABLE_PRE_RESTART_BASELINE",
            "claim_scope": "LOCAL_SNAPSHOTS_ONLY_NO_DEPLOYMENT_REUSE_OR_QUALIFICATION_REBIND",
            "entries": [entries[key] for key in SOURCES],
        }
        index_path = staging / "index.json"
        with index_path.open("x") as stream:
            stream.write(json.dumps(index, indent=2, sort_keys=True) + "\n")
            stream.flush()
            os.fsync(stream.fileno())
        require(not BASELINE.exists(), "BASELINE_DESTINATION_ALREADY_EXISTS")
        os.rename(staging, BASELINE)
        return BASELINE / "index.json"
    except BaseException:
        if staging.exists():
            shutil.rmtree(staging)
        raise


if __name__ == "__main__":
    print(snapshot())
