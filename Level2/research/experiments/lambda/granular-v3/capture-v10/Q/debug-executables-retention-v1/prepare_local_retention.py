#!/usr/bin/env python3
"""Prepare a local-only, one-file manifest and identity proof for root review."""
from __future__ import annotations

import hashlib
import json
import sys
import tarfile
from pathlib import Path

CAP = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(CAP / "python"))
from actions import atomic_create_json, digest
from archive import create_manifest, verify_manifest

Q = CAP / "Q/debug-executables-retention-v1"
ARCHIVE_REL = "evidence/build/local-native-cache-compression-r1/macos-debug-executables.tar.gz"
OLD_MANIFEST_REL = "evidence/build/local-native-cache-compression-r1/manifest.json"
OUT = Q / "prepared-v1"
EXPECTED_ARCHIVE = {
    "bytes": 123579858,
    "sha256": "bf72f400c5c76e82f9619cfef7eeb36c1cecd20fea1fa564ba3fffae21bca2db",
    "mtime_ns": 1793214082159350826,
    "mode": 0o644,
    "uid": 501,
    "gid": 20,
}
EXPECTED_MEMBERS = {
    "target/debug/bootstrap": (266932936, 0o755, "84e0677fb293a44a51907161e2bbb6c0e983fb5425f896e602becc689cb0326e"),
    "target/debug/remote-query-probe": (213882240, 0o755, "6129aceb9d582a0f6f5a637f0ac9c09a25ee3046e361747c08dc395bf3849a2f"),
}


def check_tar(path: Path) -> list[dict]:
    rows = []
    with tarfile.open(path, "r:gz") as archive:
        members = archive.getmembers()
        if len(members) != len(EXPECTED_MEMBERS):
            raise ValueError("TAR_MEMBER_COUNT_MISMATCH")
        if {item.name for item in members} != set(EXPECTED_MEMBERS):
            raise ValueError("TAR_MEMBER_SET_MISMATCH")
        for item in members:
            expected_bytes, expected_mode, expected_sha = EXPECTED_MEMBERS[item.name]
            if not item.isfile() or item.issym() or item.islnk() or item.size != expected_bytes or item.mode != expected_mode:
                raise ValueError("TAR_MEMBER_METADATA_MISMATCH:" + item.name)
            body = archive.extractfile(item)
            if body is None:
                raise ValueError("TAR_MEMBER_BODY_MISSING:" + item.name)
            sha = hashlib.sha256(); count = 0
            while chunk := body.read(1024 * 1024):
                count += len(chunk); sha.update(chunk)
            if count != expected_bytes or sha.hexdigest() != expected_sha:
                raise ValueError("TAR_MEMBER_CONTENT_MISMATCH:" + item.name)
            rows.append({"member": item.name, "bytes": count, "mode": item.mode,
                         "sha256": sha.hexdigest(), "verified": True})
    return rows


def main() -> None:
    if OUT.exists():
        raise FileExistsError("REFUSING_TO_OVERWRITE_PREPARATION_OUTPUT")
    archive = CAP / ARCHIVE_REL
    st = archive.stat()
    actual = {"bytes": st.st_size, "sha256": digest(archive), "mtime_ns": st.st_mtime_ns,
              "mode": st.st_mode & 0o7777, "uid": st.st_uid, "gid": st.st_gid}
    if actual != EXPECTED_ARCHIVE:
        raise ValueError("ARCHIVE_IDENTITY_CHANGED:" + json.dumps(actual, sort_keys=True))
    member_rows = check_tar(archive)
    old_manifest = CAP / OLD_MANIFEST_REL
    old_manifest_sha = digest(old_manifest)
    manifest_path = OUT / "manifest.json"
    OUT.mkdir(parents=True, exist_ok=False)
    manifest = create_manifest(CAP, [ARCHIVE_REL], manifest_path, integrity_only=True)
    verified = verify_manifest(CAP, manifest_path, integrity_only=True)
    if manifest["file_count"] != 1 or manifest["total_bytes"] != EXPECTED_ARCHIVE["bytes"]:
        raise ValueError("ONE_FILE_MANIFEST_EXPECTED")
    if manifest["files"] != [{"path": ARCHIVE_REL, **{"bytes": EXPECTED_ARCHIVE["bytes"],
            "sha256": EXPECTED_ARCHIVE["sha256"]}}]:
        raise ValueError("PREPARED_MANIFEST_CONTENT_MISMATCH")
    proof = {
        "schema": "debug-executables-local-retention-preparation-v1",
        "status": "LOCAL_MANIFEST_AND_FULL_ARCHIVE_MEMBERS_VERIFIED_NO_REMOTE_ACTION",
        "archive": {"path": ARCHIVE_REL, **actual},
        "existing_manifest": {"path": OLD_MANIFEST_REL, "sha256": old_manifest_sha,
                              "status": "UNCHANGED_NOT_OVERWRITTEN"},
        "new_manifest": {"path": str(manifest_path.relative_to(CAP)),
                         "bytes": manifest_path.stat().st_size, "sha256": digest(manifest_path),
                         "files": manifest["file_count"], "total_bytes": manifest["total_bytes"],
                         "verify_result": verified},
        "tar_members": member_rows,
        "checked_source_modules": {
            "python/archive.py": {"bytes": (CAP / "python/archive.py").stat().st_size,
                                  "sha256": digest(CAP / "python/archive.py")},
            "python/archive_upload.py": {"bytes": (CAP / "python/archive_upload.py").stat().st_size,
                                         "sha256": digest(CAP / "python/archive_upload.py")},
            "python/remote_archive.py": {"bytes": (CAP / "python/remote_archive.py").stat().st_size,
                                         "sha256": digest(CAP / "python/remote_archive.py")},
            "Q/debug-executables-retention-v1/prepare_local_retention.py": {
                "bytes": Path(__file__).stat().st_size, "sha256": digest(Path(__file__))},
        },
        "remote_upload": False,
        "local_removal": False,
    }
    atomic_create_json(OUT / "preparation-proof.json", proof)
    print(json.dumps({"status": proof["status"], "manifest": proof["new_manifest"],
                      "proof": str((OUT / "preparation-proof.json").relative_to(CAP)),
                      "proof_sha256": digest(OUT / "preparation-proof.json")}, sort_keys=True))


if __name__ == "__main__":
    main()
