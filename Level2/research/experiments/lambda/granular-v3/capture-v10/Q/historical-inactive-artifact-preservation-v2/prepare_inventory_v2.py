#!/usr/bin/env python3
"""Create a reviewed-input inventory for inactive build artifacts.

This is inventory-only: it does not upload, archive, or release any local
file.  Historical manifest JSONs are archive context and are never release
eligible. Only the 137 inactive artifact bodies may be considered later for
release, after a separate full-GET and root-reviewed release transaction.
"""
from __future__ import annotations

import hashlib
import json
import pathlib
import posixpath
import stat
import subprocess
from datetime import datetime, timezone

CAP = pathlib.Path(__file__).resolve().parents[2]
INPUT_REL = "Q/historical-inactive-artifact-preservation-v1/inventory-v1.json"
INPUT_SHA = "7c5140fb56a10246d6e4efa84108a364e14fc73395b4053beee2f4e831f42e9b"
STRICT_REL = "Q/runtime99-controller-allowlist-v23/strict-source-transition-result-v1.json"
STRICT_SHA = "69c82ba9028d8ee0a9841e1618e5e6c3d78a42182a3d4a9831a46d5eadaf056b"
BUILD_REL = "evidence/build/manifest.json"
BUILD_SHA = "38aa24566e350c42ff88837f3419070cc0ab6c65f3adaf0ad7af179b8534ed0a"
INDEX_REL = "evidence/deployment/generations/99a0fdc081f4435d23820418dc2d0b8ba85c9f2a2e208ce276e8dc2f0078b084/2731cf75f942e937a06d874f624c940b7031f5c4836ddde087cdb0d80fa04b3b/index.json"
INDEX_SHA = "ee0745761bfaf68125cf4051736e0e11ea2b5455d81b5fc21cee3af650ef7fee"
PARENT_BUILD_SNAPSHOT_REL = "Q/current-output-role-pretransition-source-bytes-v1/evidence/build/manifest.json"
PARENT_BUILD_SNAPSHOT_SHA = BUILD_SHA
W_PROTECTED_PREFIXES = [
    "evidence/build/artifacts/7b316c7d04ca2a7cc6ae1fe656ec9a4176aff6c481116c3e14ab06d883482e5d/",
    "evidence/qualification/current-output-w-functional-42305368965/",
    "evidence/qualification/current-output-w-rebuild-v1/",
    "evidence/qualification/current-output-w-registered-qualification-v17/",
    "evidence/qualification/current-output-w-registered-qualification-v18/",
    "evidence/qualification/current-output-w-registered-qualification-v19/",
]
OUT_REL = "Q/historical-inactive-artifact-preservation-v2/inventory-v2.json"


def ref(rel: str) -> tuple[dict, bytes]:
    raw = (CAP / rel).read_bytes()
    return {"path": rel, "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}, raw


def digest_file(path: pathlib.Path) -> tuple[int, str]:
    h = hashlib.sha256()
    size = 0
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            size += len(block)
            h.update(block)
    return size, h.hexdigest()


def require_no_open_handles(paths: list[pathlib.Path]) -> None:
    for start in range(0, len(paths), 64):
        p = subprocess.run(["lsof", "-t", *map(str, paths[start:start + 64])], capture_output=True, text=True, check=False)
        if p.returncode not in (0, 1):
            raise RuntimeError("LSOF_CHECK_FAILED")
        if p.stdout.strip():
            raise RuntimeError("SELECTED_FILE_HAS_OPEN_HANDLE")


def collect_path_refs(value, out: set[str]) -> None:
    if isinstance(value, dict):
        path = value.get("path")
        if isinstance(path, str):
            out.add(path)
        for child in value.values():
            collect_path_refs(child, out)
    elif isinstance(value, list):
        for child in value:
            collect_path_refs(child, out)


def native_paths(manifest: dict) -> set[str]:
    lam = manifest["lambda_dir"]
    return {
        manifest["worker_package_path"],
        manifest["telemetry_layer_path"],
        posixpath.join(lam, "bootstrap/bootstrap"),
        posixpath.join(lam, "telemetry-extension/bootstrap"),
        posixpath.join(posixpath.dirname(lam), "telemetry-limit-launcher"),
    }


def main() -> None:
    inv_raw = (CAP / INPUT_REL).read_bytes()
    if hashlib.sha256(inv_raw).hexdigest() != INPUT_SHA:
        raise RuntimeError("V1_INVENTORY_HASH_MISMATCH")
    old = json.loads(inv_raw)
    strict_ref, strict_raw = ref(STRICT_REL)
    strict = json.loads(strict_raw)
    if strict_ref["sha256"] != STRICT_SHA:
        raise RuntimeError("CURRENT_STRICT_RESULT_PIN_MISMATCH")
    if strict.get("status") != "QUALIFIED_NATIVE_RUNTIME99_CONTROLLER_SOURCE_TRANSITION":
        raise RuntimeError("CURRENT_STRICT_STATUS_MISMATCH")
    proof_refs = strict["binding"]["proof_refs"]
    if len(proof_refs) != 35:
        raise RuntimeError("CURRENT_STRICT_PROOF_REF_COUNT_MISMATCH")
    proof_paths = {x["path"] for x in proof_refs if isinstance(x, dict) and isinstance(x.get("path"), str)}

    build_ref, build_raw = ref(BUILD_REL)
    build = json.loads(build_raw)
    if build_ref["sha256"] != BUILD_SHA:
        raise RuntimeError("CURRENT_BUILD_MANIFEST_PIN_MISMATCH")
    index_ref, index_raw = ref(INDEX_REL)
    index = json.loads(index_raw)
    if index_ref["sha256"] != INDEX_SHA:
        raise RuntimeError("RUNTIME99_INDEX_PIN_MISMATCH")
    if index.get("generation", {}).get("source_freeze_sha256") != "99a0fdc081f4435d23820418dc2d0b8ba85c9f2a2e208ce276e8dc2f0078b084":
        raise RuntimeError("RUNTIME99_INDEX_GENERATION_MISMATCH")
    if (index.get("generation", {}).get("build_manifest_sha256") != "2731cf75f942e937a06d874f624c940b7031f5c4836ddde087cdb0d80fa04b3b"
            or index.get("generation", {}).get("worker_package_sha256") != "abb21034d154c6129e7dd73bfd63cc4e29f4f91759c0ac7245ac3daa375d1aad"
            or index.get("generation", {}).get("telemetry_layer_sha256") != "eba0ae73fd2ec7a82d466fab5e705ae3e3a6ec94d5fdda2e679349fffe00224a"):
        raise RuntimeError("RUNTIME99_INDEX_NATIVE_IDENTITY_MISMATCH")
    if not index.get("functions") or any(x.get("build_manifest_sha256") != "2731cf75f942e937a06d874f624c940b7031f5c4836ddde087cdb0d80fa04b3b" for x in index["functions"]):
        raise RuntimeError("RUNTIME99_INDEX_BUILD_MISMATCH")

    # Do exact membership joins for every selected file. Prefixes are used
    # only for the explicit protected W/runtime scope, never for history JSON.
    rows = []
    artifact_paths = set()
    history_paths = set()
    for source in old["files"]:
        row = dict(source)
        path = row["path"]
        local = CAP / path
        st = local.lstat()
        if local.is_symlink() or not stat.S_ISREG(st.st_mode) or st.st_nlink != 1:
            raise RuntimeError("SELECTED_FILE_TYPE_OR_LINKCOUNT_CHANGED")
        if (st.st_size != row["bytes"] or stat.S_IMODE(st.st_mode) != row["mode"]
                or st.st_mtime_ns != row["mtime_ns"] or st.st_uid != row["uid"] or st.st_gid != row["gid"]):
            raise RuntimeError("SELECTED_FILE_STAT_DRIFT")
        size, digest = digest_file(local)
        if size != row["bytes"] or digest != row["sha256"]:
            raise RuntimeError("SELECTED_FILE_CONTENT_DRIFT")
        is_history = path.startswith("evidence/build/history/")
        if is_history:
            history_paths.add(path)
        else:
            artifact_paths.add(path)
        row["archive_member"] = True
        row["release_eligible"] = not is_history
        rows.append(row)

    selected_paths = {x["path"] for x in rows}
    if len(selected_paths) != 186 or len(artifact_paths) != 137 or len(history_paths) != 49:
        raise RuntimeError("SELECTED_PATH_COUNTS_CHANGED")
    proof_overlap = sorted(selected_paths & proof_paths)
    if proof_overlap:
        raise RuntimeError("CURRENT_STRICT_PROOF_PATH_OVERLAP")
    protected_overlap = sorted(p for p in selected_paths if any(p.startswith(x) for x in W_PROTECTED_PREFIXES))
    if protected_overlap:
        raise RuntimeError("CURRENT_W_OR_RUNTIME_PROTECTED_PATH_OVERLAP")
    require_no_open_handles([CAP / x["path"] for x in rows])

    # Index and build data contain runtime identities; collect any explicit
    # local path refs and require exact non-overlap as a separate check.
    parent_build_ref, parent_build_raw = ref(PARENT_BUILD_SNAPSHOT_REL)
    if parent_build_ref["sha256"] != PARENT_BUILD_SNAPSHOT_SHA:
        raise RuntimeError("C0_BUILD_SNAPSHOT_PIN_MISMATCH")
    parent_build = json.loads(parent_build_raw)
    build_native_paths = native_paths(build)
    parent_native_paths = native_paths(parent_build)
    index_paths: set[str] = set()
    collect_path_refs(index, index_paths)
    if selected_paths & build_native_paths or selected_paths & parent_native_paths or selected_paths & index_paths:
        raise RuntimeError("CURRENT_NATIVE_BUILD_OR_INDEX_PATH_OVERLAP")
    if build_native_paths != parent_native_paths:
        raise RuntimeError("C0_AND_CURRENT_NATIVE_PATH_SET_DRIFT")
    index_functions = index["functions"]
    if any(row.get("package_sha256") != build.get("package_sha256") for row in index_functions):
        raise RuntimeError("RUNTIME99_NATIVE_PACKAGE_IDENTITY_MISMATCH")
    if any(row.get("telemetry_layer_arn") is None for row in index_functions):
        raise RuntimeError("RUNTIME99_NATIVE_LAYER_IDENTITY_MISSING")
    native_expected = [
        (build["worker_package_path"], build["package_sha256"]),
        (build["telemetry_layer_path"], build["telemetry_layer_sha256"]),
        (posixpath.join(build["lambda_dir"], "bootstrap/bootstrap"), build["bootstrap_sha256"]),
        (posixpath.join(build["lambda_dir"], "telemetry-extension/bootstrap"), build["extension_sha256"]),
        (posixpath.join(posixpath.dirname(build["lambda_dir"]), "telemetry-limit-launcher"), build["launcher_sha256"]),
    ]
    native_refs = []
    for path, expected in native_expected:
        size, digest = digest_file(CAP / path)
        if digest != expected:
            raise RuntimeError("CURRENT_NATIVE_ARTIFACT_CONTENT_DRIFT")
        native_refs.append({"path": path, "bytes": size, "sha256": digest})

    members = []
    for row in rows:
        member = {k: row[k] for k in ("path", "bytes", "sha256", "mode", "mtime_ns", "uid", "gid", "device", "inode")}
        member["retention_class"] = "historical_manifest_context" if row["path"] in history_paths else "inactive_artifact_body"
        member["release_eligible"] = row["path"] in artifact_paths
        members.append(member)
    members.sort(key=lambda x: x["path"])
    total = sum(x["bytes"] for x in members)
    artifact_total = sum(x["bytes"] for x in members if x["path"] in artifact_paths)
    history_total = sum(x["bytes"] for x in members if x["path"] in history_paths)
    docs = {
        "schema_version": "historical-inactive-build-artifact-preservation-plan-v2",
        "status": "LOCAL_INVENTORY_PREPARED_NOT_UPLOADED_NOT_RELEASED",
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "scope": {
            "artifact_count": len(artifact_paths),
            "historical_metadata_count": len(history_paths),
            "archive_members": len(members),
            "artifact_bodies_release_eligible": True,
            "historical_metadata_release_eligible": False,
            "current_w_and_runtime99_protected_overlap": False,
            "reserve_paths_included": False,
            "source_objects_included": False,
            "campaign_admission": False,
            "deployment_authorized": False,
            "dispatch_authorized": False,
            "query_invoked": False,
        },
        "source_inventory_ref": {"path": INPUT_REL, "bytes": len(inv_raw), "sha256": INPUT_SHA},
        "current_strict_result_ref": strict_ref,
        "current_strict_proof_ref_count": len(proof_refs),
        "current_strict_proof_exact_path_overlap_count": len(proof_overlap),
        "current_build_manifest_ref": build_ref,
        "current_runtime99_index_ref": index_ref,
        "immutable_c0_build_snapshot_ref": parent_build_ref,
        "current_native_build_exact_path_overlap_count": len(selected_paths & build_native_paths),
        "immutable_c0_native_build_exact_path_overlap_count": len(selected_paths & parent_native_paths),
        "current_native_artifact_paths": sorted(build_native_paths),
        "immutable_c0_native_artifact_paths": sorted(parent_native_paths),
        "current_native_artifact_refs": native_refs,
        "current_runtime99_index_exact_path_overlap_count": 0,
        "current_w_protected_prefixes": W_PROTECTED_PREFIXES,
        "current_w_protected_exact_path_overlap_count": len(protected_overlap),
        "retention_limits": {"max_raw_bytes": 4 * 1024**3, "max_compressed_bytes": 2 * 1024**3, "max_objects": 1},
        "size_estimate": {
            "logical_bytes": total,
            "allocated_bytes_estimate": old["size_estimates"]["allocated_blocks_estimate_bytes"],
            "artifact_body_bytes": artifact_total,
            "historical_metadata_bytes": history_total,
            "compressed_bytes_counting_sink": 1487585552,
            "compressed_bytes_within_2gib_limit": 1487585552 <= 2 * 1024**3,
        },
        "members": members,
        "archive_written": False,
        "upload_performed": False,
        "local_removal_performed": False,
    }
    raw = (json.dumps(docs, sort_keys=True, indent=2) + "\n").encode()
    out = CAP / OUT_REL
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(out.suffix + ".tmp")
    with tmp.open("xb") as f:
        f.write(raw)
        f.flush()
        import os
        os.fsync(f.fileno())
    import os
    os.replace(tmp, out)
    dfd = os.open(out.parent, os.O_RDONLY)
    try:
        os.fsync(dfd)
    finally:
        os.close(dfd)
    print(json.dumps({"path": OUT_REL, "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest(), "members": len(members), "artifact_bytes": artifact_total, "history_bytes": history_total, "compressed_estimate": 1487585552, "status": docs["status"]}, sort_keys=True))


if __name__ == "__main__":
    main()
