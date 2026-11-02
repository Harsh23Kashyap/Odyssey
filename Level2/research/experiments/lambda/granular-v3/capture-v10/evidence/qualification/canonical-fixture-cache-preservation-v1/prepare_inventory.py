"""Pin a fixed inventory of canonical lineitem fixture copies; never hash/delete."""
import hashlib
import json
import os
import stat
from pathlib import Path

ROOT = Path.cwd().resolve()
OUT = ROOT / "evidence/qualification/canonical-fixture-cache-preservation-v1"
POLICY = json.loads((OUT / "source-policy.json").read_bytes())
EXPECTED_SHA = POLICY["expected_sha256"]
EXPECTED_BYTES = POLICY["expected_bytes"]

# Exhaustive fixed candidate list from the two permitted qualification trees.
# Each row includes the small source manifest that binds this copy to SF1.
FIXED = (
    ("evidence/qualification/memory-probe/full-bootstrap-join-q3-v1/input/lineitem.parquet",
     "evidence/qualification/memory-probe/full-bootstrap-join-q3-v1/preparation-manifest.json",
     "input/lineitem.parquet", "evidence/qualification/memory-probe/full-bootstrap-join-q3-v1/fixture-plan.json", "fixture-plan"),
    ("evidence/qualification/memory-probe/full-bootstrap-x86-v1/input/lineitem.parquet",
     "evidence/qualification/memory-probe/full-bootstrap-x86-v1/preparation-manifest.json",
     "input/lineitem.parquet", "evidence/qualification/memory-probe/full-bootstrap-x86-v1/fixture-plan.json", "fixture-plan"),
    ("evidence/qualification/platform-group-allocation-v1/checksum-requalification-v1/query-fixtures-001/q3/fixture/input/lineitem.parquet",
     "evidence/qualification/platform-group-allocation-v1/checksum-requalification-v1/query-fixtures-001/q3/fixture/preparation-manifest.json",
     "input/lineitem.parquet", "evidence/qualification/platform-group-allocation-v1/checksum-requalification-v1/query-fixtures-001/q3/fixture/identity-lock.json", "identity-lock"),
    ("evidence/qualification/platform-group-allocation-v1/checksum-requalification-v1/query-fixtures-001/q9/fixture/input/lineitem.parquet",
     "evidence/qualification/platform-group-allocation-v1/checksum-requalification-v1/query-fixtures-001/q9/fixture/preparation-manifest.json",
     "input/lineitem.parquet", "evidence/qualification/platform-group-allocation-v1/checksum-requalification-v1/query-fixtures-001/q9/fixture/identity-lock.json", "identity-lock"),
    ("evidence/qualification/platform-group-allocation-v1/helper-small-arena-v1/query-fixtures-002/q3/fixture/input/lineitem.parquet",
     "evidence/qualification/platform-group-allocation-v1/helper-small-arena-v1/query-fixtures-002/q3/fixture/preparation-manifest.json",
     "input/lineitem.parquet", "evidence/qualification/platform-group-allocation-v1/helper-small-arena-v1/query-fixtures-002/q3/fixture/identity-lock.json", "identity-lock"),
    ("evidence/qualification/platform-group-allocation-v1/helper-small-arena-v1/query-fixtures-002/q9/fixture/input/lineitem.parquet",
     "evidence/qualification/platform-group-allocation-v1/helper-small-arena-v1/query-fixtures-002/q9/fixture/preparation-manifest.json",
     "input/lineitem.parquet", "evidence/qualification/platform-group-allocation-v1/helper-small-arena-v1/query-fixtures-002/q9/fixture/identity-lock.json", "identity-lock"),
    ("evidence/qualification/platform-group-allocation-v1/worker-fixtures/q3-004/fixture/input/lineitem.parquet",
     "evidence/qualification/platform-group-allocation-v1/worker-fixtures/q3-004/fixture/preparation-manifest.json",
     "input/lineitem.parquet", "evidence/qualification/platform-group-allocation-v1/worker-fixtures/q3-004/fixture/identity-lock.json", "identity-lock"),
    ("evidence/qualification/platform-group-allocation-v1/worker-fixtures/q9-001/fixture/input/lineitem.parquet",
     "evidence/qualification/platform-group-allocation-v1/worker-fixtures/q9-001/fixture/preparation-manifest.json",
     "input/lineitem.parquet", "evidence/qualification/platform-group-allocation-v1/worker-fixtures/q9-001/fixture/identity-lock.json", "identity-lock"),
)


def sha_bytes(raw):
    return hashlib.sha256(raw).hexdigest()


def write(path, value):
    with path.open("x") as f:
        json.dump(value, f, indent=2, sort_keys=True, default=str)
        f.write("\n")
        f.flush()
        os.fsync(f.fileno())
    fd = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def no_symlink_components(path):
    rel = path.relative_to(ROOT)
    cursor = ROOT
    for part in rel.parts:
        cursor = cursor / part
        assert not cursor.is_symlink()


def lineitem_bindings(value):
    """Find exact canonical lineitem manifest-row copies in a small fixture plan."""
    found = []
    if isinstance(value, dict):
        # Fixture plans keep the dataset manifest row and its byte count in
        # sibling fields: input_bindings[*].manifest_row + .identity, or
        # input_copy.manifest_row + copied_lineitem_identity/source_lineitem_identity.
        # Bind both together instead of assuming the manifest row itself has a
        # size field (the canonical dataset manifest separately supplies size).
        manifest_row = value.get("manifest_row")
        if isinstance(manifest_row, dict):
            identities = [child for key, child in value.items()
                          if key.endswith("identity") and isinstance(child, dict)]
            if (manifest_row.get("table") == "lineitem"
                    and manifest_row.get("scale_factor") == 1
                    and manifest_row.get("s3_key") == "sf1/lineitem.parquet"
                    and manifest_row.get("sha256") == EXPECTED_SHA
                    and manifest_row.get("local_path") == POLICY["expected_source_local_path"]
                    and any(identity.get("bytes") == EXPECTED_BYTES
                            and identity.get("sha256") == EXPECTED_SHA for identity in identities)):
                found.append(manifest_row)
        for child in value.values():
            found.extend(lineitem_bindings(child))
    elif isinstance(value, list):
        for child in value:
            found.extend(lineitem_bindings(child))
    return found


assert not (OUT / "inventory.json").exists()
allowed = tuple((ROOT / p).resolve() for p in POLICY["local_copy_scope"])
rows = []
seen = set()
for rel, manifest_rel, member_path, provenance_rel, provenance_kind in FIXED:
    path = ROOT / rel
    manifest_path = ROOT / manifest_rel
    provenance_path = ROOT / provenance_rel
    no_symlink_components(path)
    no_symlink_components(manifest_path)
    no_symlink_components(provenance_path)
    assert not path.is_symlink() and path.is_file()
    assert not manifest_path.is_symlink() and manifest_path.is_file()
    resolved = path.resolve(strict=True)
    assert any(resolved.is_relative_to(scope) for scope in allowed)
    assert rel not in seen
    seen.add(rel)
    st = path.stat()
    assert stat.S_ISREG(st.st_mode) and st.st_uid == os.getuid() and st.st_nlink == 1
    assert st.st_size == EXPECTED_BYTES
    manifest_raw = manifest_path.read_bytes()
    manifest = json.loads(manifest_raw)
    matches = [r for r in manifest["files"] if r["path"] == member_path]
    assert len(matches) == 1
    row = matches[0]
    assert (row["bytes"], row["sha256"]) == (EXPECTED_BYTES, EXPECTED_SHA)
    provenance_raw = provenance_path.read_bytes()
    provenance = json.loads(provenance_raw)
    if provenance_kind == "identity-lock":
        binding = provenance["input_bindings"]["lineitem"]
        assert provenance["dataset_manifest_sha256"] == POLICY["dataset_manifest_sha256"]
        assert (binding["bytes"], binding["sha256"], binding["path"]) == (
            EXPECTED_BYTES, EXPECTED_SHA, POLICY["expected_source_local_path"])
    else:
        assert provenance["input_copy"]["dataset_manifest_identity"]["sha256"] == POLICY["dataset_manifest_sha256"]
        bindings = lineitem_bindings(provenance)
        assert bindings, "FIXTURE_PLAN_LINEITEM_SOURCE_BINDING_MISSING"
    rows.append({
        "path": rel,
        "bytes": st.st_size,
        "expected_sha256": EXPECTED_SHA,
        "current_local_sha256": None,
        "metadata": {
            "dev": st.st_dev, "inode": st.st_ino, "mode": stat.S_IMODE(st.st_mode),
            "mtime_ns": st.st_mtime_ns, "ctime_ns": st.st_ctime_ns,
            "uid": st.st_uid, "gid": st.st_gid, "nlink": st.st_nlink,
            "allocated_bytes": getattr(st, "st_blocks", 0) * 512,
        },
        "source_path": POLICY["expected_source_local_path"],
        "source_manifest_member": {"path": manifest_rel, "sha256": sha_bytes(manifest_raw),
                                    "member_path": member_path},
        "origin_binding": {"path": provenance_rel, "sha256": sha_bytes(provenance_raw),
                           "kind": provenance_kind},
        "canonical_remote": {
            "bucket": POLICY["expected_bucket"], "key": POLICY["expected_key"],
            "version_id": POLICY["expected_version_id"],
            "sha256": EXPECTED_SHA, "bytes": EXPECTED_BYTES,
            "restore_before_fixture_reuse": True,
        },
    })

assert len(rows) == len(FIXED) <= POLICY["max_local_copies"]
total = sum(row["bytes"] for row in rows)
goal = 2 * 1024**3
record = {
    "schema_version": 1,
    "status": "FIXED_CANONICAL_FIXTURE_COPY_INVENTORY_HASH_PENDING",
    "scope": "lineitem.parquet only under memory-probe and platform-group-allocation-v1",
    "dataset_manifest_path": POLICY["dataset_manifest_path"],
    "dataset_manifest_sha256": POLICY["dataset_manifest_sha256"],
    "remote_range_proof_required": "remote-proof.json",
    "remote_range_proof_status_required": "FRESH_CANONICAL_INPUT_RANGE_SHA256_VERIFIED_NOT_SINGLE_FULL_GET",
    "local_hash_verification_required_before_review": True,
    "restore_before_fixture_reuse": True,
    "deletion_authorized": False,
    "count": len(rows), "logical_bytes": total,
    "allocated_bytes": sum(row["metadata"]["allocated_bytes"] for row in rows),
    "requested_build_room_bytes": goal,
    "logical_capacity_shortfall_bytes": max(0, goal - total),
    "files": rows,
}
write(OUT / "inventory.json", record)
print("FIXED_CANONICAL_FIXTURE_COPY_INVENTORY_HASH_PENDING", len(rows), total,
      record["logical_capacity_shortfall_bytes"])
