#!/usr/bin/env python3
"""Prepare the exact cache delta subset that fits the fixed archive limits."""
import hashlib
import json
import os
import pathlib
import subprocess
from datetime import datetime, timezone

CAP = pathlib.Path(__file__).resolve().parents[2]
PARENT_REL = "Q/historical-inactive-artifact-preservation-v3/additional-roots-inventory-v1.json"
PARENT_SHA = "e93c26d9398215b3cb041cab63714f92dbb19ce274a201fb3623fe4727649745"
OUT_REL = "Q/historical-inactive-artifact-preservation-v3/additional-roots-inventory-v2.json"
EXCLUDED = {
    "path": "evidence/build/full-bootstrap-x86-v5/full-bootstrap-x86-v5.tar.gz",
    "bytes": 97060147,
    "sha256": "c21961eeb693e5984d90a92b648df2cc13ec9187cd6c451de8e3bb92fc243c1b",
}


def main() -> None:
    raw = (CAP / PARENT_REL).read_bytes()
    if hashlib.sha256(raw).hexdigest() != PARENT_SHA:
        raise RuntimeError("PARENT_ADDITIONAL_INVENTORY_DRIFT")
    parent = json.loads(raw)
    removed = [r for r in parent["members"] if r["path"] == EXCLUDED["path"]]
    if len(removed) != 1 or removed[0]["bytes"] != EXCLUDED["bytes"] or removed[0]["sha256"] != EXCLUDED["sha256"]:
        raise RuntimeError("V5_ARCHIVE_IDENTITY_MISMATCH")
    members = []
    release = []
    excluded_source = []
    for old in parent["members"]:
        if old["path"] == EXCLUDED["path"]:
            excluded_source.append(dict(old, release_eligible=False, retention_class="retained_local_not_archived"))
            continue
        row = dict(old)
        suffix = pathlib.PurePosixPath(row["path"]).suffix.lower()
        is_body = suffix in {".gz", ".zip", ".whl"} or suffix == ""
        if row["path"].endswith("source-closure-tools.tar.gz") or row["path"].endswith("LICENSE-APACHE"):
            is_body = False
        row["release_eligible"] = is_body
        row["retention_class"] = "inactive_generated_artifact_body" if is_body else "source_or_manifest_context"
        members.append(row)
        if is_body:
            release.append(row)
    members.sort(key=lambda x: x["path"])
    if len(members) != 242 or len(release) != 15 or len(excluded_source) != 1:
        raise RuntimeError("V2_DELTA_COUNTS_MISMATCH")
    proof_ref = parent["current_strict_ref"]
    strict_raw = (CAP / proof_ref["path"]).read_bytes()
    if hashlib.sha256(strict_raw).hexdigest() != proof_ref["sha256"]:
        raise RuntimeError("CURRENT_STRICT_RESULT_DRIFT")
    strict = json.loads(strict_raw)
    proof_paths = {r["path"] for r in strict["binding"]["proof_refs"]}
    member_paths = {r["path"] for r in members}
    if member_paths & proof_paths:
        raise RuntimeError("ADDITIONAL_CURRENT_STRICT_PROOF_OVERLAP")
    for start in range(0, len(members), 64):
        paths = [str(CAP / x["path"]) for x in members[start:start + 64]]
        result = subprocess.run(["lsof", "-t", *paths], capture_output=True, text=True, check=False)
        if result.returncode not in (0, 1) or result.stdout.strip():
            raise RuntimeError("ADDITIONAL_SOURCE_OPEN_HANDLE_OR_LSOF_FAILURE")
    logical = sum(x["bytes"] for x in members)
    release_bytes = sum(x["bytes"] for x in release)
    hashes: dict[str, int] = {}
    for row in members:
        hashes.setdefault(row["sha256"], row["bytes"])
    doc = dict(parent)
    doc.update({
        "schema_version": "historical-inactive-additional-artifact-roots-inventory-v2",
        "status": "READ_ONLY_ADDITIONAL_SUBSET_PREPARED_NOT_UPLOADED_NOT_RELEASED",
        "created_v2_utc": datetime.now(timezone.utc).isoformat(),
        "parent_additional_inventory_ref": {"path": PARENT_REL, "bytes": len(raw), "sha256": PARENT_SHA},
        "members": members,
        "member_count": len(members),
        "logical_bytes": logical,
        "archive_combined_raw_logical_bytes": 3011223351 + logical,
        "allocated_bytes_4k_estimate": sum(((x["bytes"] + 4095) // 4096) * 4096 for x in members),
        "unique_hash_count": len(hashes),
        "unique_body_bytes": sum(hashes.values()),
        "release_eligible_body_count": len(release),
        "release_eligible_body_bytes": release_bytes,
        "excluded_and_retained_local": excluded_source,
        "excluded": list(parent.get("excluded", [])) + [dict(EXCLUDED, reason="older V5 bundle retained locally to stay within fixed compressed archive limit")],
        "archive_limit_bytes": 4 * 1024**3,
        "archive_per_object_compressed_limit_bytes": 2 * 1024**3,
        "upload_performed": False,
        "local_removal_performed": False,
    })
    out = CAP / OUT_REL
    out.parent.mkdir(parents=True, exist_ok=True)
    encoded = (json.dumps(doc, sort_keys=True, indent=2) + "\n").encode()
    tmp = out.with_suffix(out.suffix + ".tmp")
    with tmp.open("xb") as f:
        f.write(encoded)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, out)
    dfd = os.open(out.parent, os.O_RDONLY)
    try:
        os.fsync(dfd)
    finally:
        os.close(dfd)
    print(json.dumps({"path": OUT_REL, "bytes": len(encoded), "sha256": hashlib.sha256(encoded).hexdigest(),
                      "members": len(members), "logical_bytes": logical, "release_eligible_count": len(release),
                      "release_eligible_bytes": release_bytes, "retained_locally_not_archived": EXCLUDED,
                      "status": doc["status"]}, sort_keys=True))


if __name__ == "__main__":
    main()
