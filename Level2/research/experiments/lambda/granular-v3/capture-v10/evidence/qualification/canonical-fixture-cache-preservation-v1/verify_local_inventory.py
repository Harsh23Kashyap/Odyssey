"""Hash candidate fixture copies after a fresh canonical input range proof."""
import hashlib
import json
import os
import stat
from pathlib import Path

ROOT = Path.cwd().resolve()
OUT = ROOT / "evidence/qualification/canonical-fixture-cache-preservation-v1"
INVENTORY = OUT / "inventory.json"
PROOF = OUT / "remote-proof.json"


def sha_file(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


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


inventory = json.loads(INVENTORY.read_bytes())
proof = json.loads(PROOF.read_bytes())
assert inventory["status"] == "FIXED_CANONICAL_FIXTURE_COPY_INVENTORY_HASH_PENDING"
assert proof["status"] == inventory["remote_range_proof_status_required"]
assert proof["single_full_get"] is False and proof["deleted"] is False
assert proof["sha256"] == "fb17456ab8b1da1c2c6563f72b7253fac9aa9a5de226bd79b41a2c5fe782c151"
assert proof["bytes"] == 231669547
assert proof["dataset_manifest_sha256"] == inventory["dataset_manifest_sha256"]
assert (proof["bucket"], proof["key"]) == (
    "harsh-lambda-full-v1-356764711652",
    "inputs/378aa63a88b12a968e2ac336cd841928a449cc3e3bb9e2b8c53966417c3b296b/sf1/lineitem.parquet")

verified = []
for row in inventory["files"]:
    path = ROOT / row["path"]
    assert not path.is_symlink() and path.is_file()
    st = path.stat()
    assert stat.S_ISREG(st.st_mode) and st.st_uid == os.getuid() and st.st_nlink == 1
    original = row["metadata"]
    assert (st.st_dev, st.st_ino, st.st_size, stat.S_IMODE(st.st_mode),
            st.st_mtime_ns, st.st_ctime_ns, st.st_uid, st.st_gid, st.st_nlink) == (
        original["dev"], original["inode"], row["bytes"], original["mode"],
        original["mtime_ns"], original["ctime_ns"], original["uid"], original["gid"], original["nlink"])
    actual = sha_file(path)
    assert actual == row["expected_sha256"] == proof["sha256"]
    verified.append({"path": row["path"], "bytes": st.st_size, "sha256": actual,
                     "dev": st.st_dev, "inode": st.st_ino,
                     "source_manifest_member": row["source_manifest_member"],
                     "canonical_remote": row["canonical_remote"]})

write(OUT / "local-copy-verification.json", {
    "schema_version": 1,
    "status": "ALL_FIXED_LOCAL_LINEITEM_COPIES_MATCH_FRESH_CANONICAL_RANGE_SHA",
    "range_proof_path": str(PROOF.relative_to(ROOT)),
    "range_proof_sha256": hashlib.sha256(PROOF.read_bytes()).hexdigest(),
    "single_full_get": False,
    "deletion_authorized": False,
    "restore_before_fixture_reuse": True,
    "files": verified,
    "logical_bytes": sum(row["bytes"] for row in verified),
})
print("ALL_FIXED_LOCAL_LINEITEM_COPIES_MATCH_FRESH_CANONICAL_RANGE_SHA", len(verified))
