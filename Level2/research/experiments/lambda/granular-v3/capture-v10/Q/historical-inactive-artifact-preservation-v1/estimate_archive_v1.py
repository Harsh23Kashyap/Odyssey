#!/usr/bin/env python3
"""Measure deterministic tar.gz size without writing an archive or network I/O."""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import pathlib

CAP = pathlib.Path(__file__).resolve().parents[2]
INVENTORY_REL = "Q/historical-inactive-artifact-preservation-v1/inventory-v1.json"
INVENTORY_SHA = "7c5140fb56a10246d6e4efa84108a364e14fc73395b4053beee2f4e831f42e9b"
UPLOADER_REL = "Q/retired-build-cache-retention-v1/v2/stream_retired_build_caches.py"
UPLOADER_SHA = "6a1ba852676f402ad4c1a6ff6560c9011ec4b7860109438b39d73f8efd09756d"
MAX_ARCHIVE = 1_073_741_824
OUT_REL = "Q/historical-inactive-artifact-preservation-v1/compression-estimate-v1.json"


def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


class CountingSink:
    def __init__(self):
        self.bytes_written = 0

    def write(self, data: bytes) -> int:
        self.bytes_written += len(data)
        return len(data)


def main() -> None:
    inv_path = CAP / INVENTORY_REL
    inv_raw = inv_path.read_bytes()
    if sha(inv_raw) != INVENTORY_SHA:
        raise RuntimeError("INVENTORY_DRIFT")
    inventory = json.loads(inv_raw)
    module_path = CAP / UPLOADER_REL
    module_raw = module_path.read_bytes()
    if sha(module_raw) != UPLOADER_SHA:
        raise RuntimeError("PINNED_TAR_PRODUCER_DRIFT")
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader("pinned_archive_tar_producer", loader=None))
    module.__file__ = str(module_path)
    exec(compile(module_raw, str(module_path), "exec"), module.__dict__)
    members = []
    for row in inventory["files"]:
        if not row["path"].startswith(("evidence/build/artifacts/", "evidence/build/history/")):
            raise RuntimeError("INVENTORY_PATH_SCOPE_MISMATCH")
        members.append({key: row[key] for key in ("path", "bytes", "sha256", "mode", "uid", "gid", "mtime_ns", "device", "inode")})
    manifest = {"schema_version": "historical-inactive-build-artifact-preservation-manifest-v1",
        "status": "INVENTORY_ONLY_NOT_UPLOADED_NOT_RELEASE_AUTHORITY",
        "selection": inventory["scope"]["selected_artifact_dirs"],
        "member_count": len(members), "logical_bytes": sum(row["bytes"] for row in members),
        "members": members, "current_strict_result_ref": inventory["basis_refs"]["current_strict_result"],
        "current_build_manifest_ref": inventory["basis_refs"]["current_build_manifest"],
        "current_runtime_index_ref": inventory["basis_refs"]["current_runtime99_index"],
        "created_utc": "2026-11-07T00:00:00+00:00"}
    sink = CountingSink()
    module.stream_tar(manifest, sink)
    summary = {"schema_version": "historical-inactive-artifact-compression-probe-v1",
        "status": "COMPRESSED_SIZE_MEASURED_TO_COUNTING_SINK_NO_ARCHIVE_WRITTEN",
        "inventory_ref": {"path": INVENTORY_REL, "bytes": len(inv_raw), "sha256": INVENTORY_SHA},
        "tar_producer_ref": {"path": UPLOADER_REL, "bytes": len(module_raw), "sha256": UPLOADER_SHA},
        "member_count": len(members), "logical_bytes": manifest["logical_bytes"],
        "compressed_bytes": sink.bytes_written, "compressed_limit_bytes": MAX_ARCHIVE,
        "within_compressed_limit": sink.bytes_written <= MAX_ARCHIVE,
        "archive_written": False, "upload_performed": False, "local_removal_performed": False,
        "campaign_admission": False, "deployment_authorized": False, "dispatch_authorized": False,
        "query_invoked": False}
    out = CAP / OUT_REL
    if out.exists():
        raise RuntimeError("COMPRESSION_PROBE_OUTPUT_EXISTS")
    raw = (json.dumps(summary, sort_keys=True, indent=2) + "\n").encode()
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
    print(json.dumps({"status": summary["status"], "member_count": len(members),
                      "logical_bytes": manifest["logical_bytes"], "compressed_bytes": sink.bytes_written,
                      "within_compressed_limit": summary["within_compressed_limit"],
                      "path": OUT_REL, "sha256": sha(raw)}, sort_keys=True))


if __name__ == "__main__":
    main()
