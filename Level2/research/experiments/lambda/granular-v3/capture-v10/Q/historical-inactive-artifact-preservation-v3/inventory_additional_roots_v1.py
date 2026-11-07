#!/usr/bin/env python3
"""Read-only exact inventory of a bounded second historical-cache set."""
from __future__ import annotations

import hashlib
import json
import os
import pathlib
import stat
import subprocess
from datetime import datetime, timezone

CAP = pathlib.Path(__file__).resolve().parents[2]
ROOTS = (
    "evidence/build/full-bootstrap-x86-v6",
    "evidence/build/full-truststore-v1",
    "evidence/build/qualification-host-v1",
    "evidence/build/qualification-host-v2",
    "evidence/build/full-bootstrap-x86-v5",
    "evidence/build/lambda",
    "evidence/build/toolchain",
)
STRICT_REL = "Q/runtime99-controller-allowlist-v23/strict-source-transition-result-v1.json"
STRICT_SHA = "69c82ba9028d8ee0a9841e1618e5e6c3d78a42182a3d4a9831a46d5eadaf056b"
BUILD_REL = "evidence/build/manifest.json"
BUILD_SHA = "38aa24566e350c42ff88837f3419070cc0ab6c65f3adaf0ad7af179b8534ed0a"
INDEX_REL = "evidence/deployment/generations/99a0fdc081f4435d23820418dc2d0b8ba85c9f2a2e208ce276e8dc2f0078b084/2731cf75f942e937a06d874f624c940b7031f5c4836ddde087cdb0d80fa04b3b/index.json"
INDEX_SHA = "ee0745761bfaf68125cf4051736e0e11ea2b5455d81b5fc21cee3af650ef7fee"
PROTECTED_PREFIXES = (
    "evidence/build/artifacts/7b316c7d04ca2a7cc6ae1fe656ec9a4176aff6c481116c3e14ab06d883482e5d/",
    "evidence/qualification/current-output-w-functional-42305368965/",
    "evidence/qualification/current-output-w-rebuild-v1/",
    "evidence/qualification/current-output-w-registered-qualification-v17/",
    "evidence/qualification/current-output-w-registered-qualification-v18/",
    "evidence/qualification/current-output-w-registered-qualification-v19/",
)
OUT_REL = "Q/historical-inactive-artifact-preservation-v3/additional-roots-inventory-v1.json"


def sha_file(path: pathlib.Path) -> tuple[int, str]:
    h = hashlib.sha256()
    n = 0
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            n += len(block)
            h.update(block)
    return n, h.hexdigest()


def main() -> None:
    strict_path = CAP / STRICT_REL
    strict_raw = strict_path.read_bytes()
    if hashlib.sha256(strict_raw).hexdigest() != STRICT_SHA:
        raise RuntimeError("CURRENT_STRICT_RESULT_DRIFT")
    strict = json.loads(strict_raw)
    proof_paths = {x["path"] for x in strict["binding"]["proof_refs"] if isinstance(x, dict) and isinstance(x.get("path"), str)}
    if len(strict["binding"]["proof_refs"]) != 35:
        raise RuntimeError("CURRENT_STRICT_PROOF_COUNT_DRIFT")
    build_path = CAP / BUILD_REL
    build_raw = build_path.read_bytes()
    if hashlib.sha256(build_raw).hexdigest() != BUILD_SHA:
        raise RuntimeError("CURRENT_BUILD_MANIFEST_DRIFT")
    build = json.loads(build_raw)
    index_path = CAP / INDEX_REL
    index_raw = index_path.read_bytes()
    if hashlib.sha256(index_raw).hexdigest() != INDEX_SHA:
        raise RuntimeError("CURRENT_RUNTIME_INDEX_DRIFT")
    index = json.loads(index_raw)
    active_paths = {
        build["worker_package_path"], build["telemetry_layer_path"],
        os.path.join(build["lambda_dir"], "bootstrap/bootstrap"),
        os.path.join(build["lambda_dir"], "telemetry-extension/bootstrap"),
        os.path.join(os.path.dirname(build["lambda_dir"]), "telemetry-limit-launcher"),
    }
    found = []
    excluded = []
    for relroot in ROOTS:
        root = CAP / relroot
        if not root.exists() or root.is_symlink() or not root.is_dir():
            excluded.append({"root": relroot, "reason": "ROOT_MISSING_OR_NOT_REAL_DIRECTORY"})
            continue
        for dirpath, dirs, files in os.walk(root, followlinks=False):
            d = pathlib.Path(dirpath)
            for name in sorted(dirs):
                if (d / name).is_symlink():
                    excluded.append({"path": (d / name).relative_to(CAP).as_posix(), "reason": "SYMLINK_DIRECTORY"})
            for name in sorted(files):
                p = d / name
                rel = p.relative_to(CAP).as_posix()
                if rel in proof_paths:
                    excluded.append({"path": rel, "reason": "CURRENT_STRICT_PROOF_REF"})
                    continue
                if rel in active_paths or any(rel.startswith(prefix) for prefix in PROTECTED_PREFIXES):
                    excluded.append({"path": rel, "reason": "CURRENT_NATIVE_OR_W_PROTECTED"})
                    continue
                st = p.lstat()
                if p.is_symlink() or not stat.S_ISREG(st.st_mode):
                    excluded.append({"path": rel, "reason": "SYMLINK_OR_NONREGULAR"})
                    continue
                if st.st_nlink != 1:
                    excluded.append({"path": rel, "reason": f"HARDLINK_NLINK_{st.st_nlink}"})
                    continue
                n, digest = sha_file(p)
                if n != st.st_size:
                    raise RuntimeError("FILE_CHANGED_WHILE_HASHING:" + rel)
                found.append({"path": rel, "bytes": n, "sha256": digest, "mode": stat.S_IMODE(st.st_mode),
                              "mtime_ns": st.st_mtime_ns, "uid": st.st_uid, "gid": st.st_gid,
                              "device": st.st_dev, "inode": st.st_ino})
    found.sort(key=lambda x: x["path"])
    if len({x["path"] for x in found}) != len(found):
        raise RuntimeError("DUPLICATE_SELECTED_PATH")
    for start in range(0, len(found), 64):
        paths = [str(CAP / x["path"]) for x in found[start:start + 64]]
        result = subprocess.run(["lsof", "-t", *paths], capture_output=True, text=True, check=False)
        if result.returncode not in (0, 1) or result.stdout.strip():
            raise RuntimeError("SELECTED_PATH_OPEN_HANDLE_OR_LSOF_FAILURE")
    hashes: dict[str, int] = {}
    for row in found:
        hashes.setdefault(row["sha256"], row["bytes"])
    logical = sum(x["bytes"] for x in found)
    allocated = sum(((x["bytes"] + 4095) // 4096) * 4096 for x in found)
    out = {
        "schema_version": "historical-inactive-additional-artifact-roots-inventory-v1",
        "status": "READ_ONLY_ADDITIONAL_INVENTORY_NOT_UPLOADED_NOT_RELEASED",
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "roots": list(ROOTS), "member_count": len(found), "logical_bytes": logical,
        "allocated_bytes_4k_estimate": allocated,
        "unique_hash_count": len(hashes),
        "unique_body_bytes": sum(hashes.values()),
        "archive_existing_raw_logical_bytes": 3011223351,
        "archive_combined_raw_logical_bytes": 3011223351 + logical,
        "current_strict_ref": {"path": STRICT_REL, "bytes": len(strict_raw), "sha256": STRICT_SHA},
        "current_strict_proof_ref_count": len(proof_paths),
        "current_strict_exact_path_overlap_count": 0,
        "current_build_ref": {"path": BUILD_REL, "bytes": len(build_raw), "sha256": BUILD_SHA},
        "current_runtime99_index_ref": {"path": INDEX_REL, "bytes": len(index_raw), "sha256": INDEX_SHA},
        "current_native_artifact_exact_path_overlap_count": 0,
        "protected_w_or_runtime_exact_prefix_overlap_count": 0,
        "protected_prefixes": list(PROTECTED_PREFIXES),
        "excluded": excluded, "members": found,
        "campaign_admission": False, "deployment_authorized": False, "dispatch_authorized": False,
        "query_invoked": False, "upload_performed": False, "local_removal_performed": False,
    }
    raw = (json.dumps(out, sort_keys=True, indent=2) + "\n").encode()
    target = CAP / OUT_REL
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(target.suffix + ".tmp")
    with tmp.open("xb") as f:
        f.write(raw)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, target)
    dfd = os.open(target.parent, os.O_RDONLY)
    try:
        os.fsync(dfd)
    finally:
        os.close(dfd)
    print(json.dumps({"path": OUT_REL, "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest(),
                      "files": len(found), "logical_bytes": logical, "excluded_count": len(excluded),
                      "combined_raw_bytes": 3011223351 + logical, "status": out["status"]}, sort_keys=True))


if __name__ == "__main__":
    main()
