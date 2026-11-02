import hashlib
import json
import os
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
HARNESS = ROOT / "evidence/qualification/remote-trace-session-lifecycle-candidate-v2/native-helper-test-harness"
SOURCE = ROOT / "crates"
names = ("granular-trace", "telemetry-fixed-heap", "telemetry-shared-ring")

def sha(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()

inventory = []
dirs = []
for name in names:
    target = HARNESS / "crates" / name / "target"
    source_target = SOURCE / name / "target"
    if not target.is_dir() or target.is_symlink() or not source_target.is_dir():
        raise SystemExit(f"expected private copied target/source target dirs: {target}")
    dirs.append(target)
    for current, subdirs, files in os.walk(target, followlinks=False):
        for subdir in subdirs:
            child = Path(current) / subdir
            if child.is_symlink():
                raise SystemExit(f"unexpected symlink in disposable target cache: {child}")
        for filename in files:
            copied = Path(current) / filename
            if copied.is_symlink():
                raise SystemExit(f"unexpected symlink in disposable target cache: {copied}")
            rel = copied.relative_to(target)
            original = source_target / rel
            if not original.is_file():
                raise SystemExit(f"source counterpart missing: {original}")
            copied_stat = copied.stat()
            source_stat = original.stat()
            copied_hash = sha(copied)
            if copied_hash != sha(original):
                raise SystemExit(f"copied target content differs from source counterpart: {copied}")
            if (copied_stat.st_dev, copied_stat.st_ino) == (source_stat.st_dev, source_stat.st_ino):
                raise SystemExit(f"copied target file aliases source inode; refusing delete: {copied}")
            inventory.append({
                "path": str(copied.relative_to(ROOT)),
                "source_counterpart": str(original.relative_to(ROOT)),
                "bytes": copied_stat.st_size,
                "mode": oct(copied_stat.st_mode & 0o777),
                "dev": copied_stat.st_dev,
                "inode": copied_stat.st_ino,
                "source_inode": source_stat.st_ino,
                "sha256": copied_hash,
            })

receipt = {
    "classification": "DISPOSABLE_COPIED_COMPILER_TARGET_CACHE_ONLY",
    "harness": str(HARNESS),
    "source_crate_targets_preserved": True,
    "target_dirs": [str(p.relative_to(ROOT)) for p in dirs],
    "files": inventory,
    "logical_bytes": sum(item["bytes"] for item in inventory),
}
receipt_path = HARNESS / "source-history/copied-crate-target-cache-inventory.json"
receipt_path.parent.mkdir(parents=True, exist_ok=True)
receipt_path.write_text(json.dumps(receipt, indent=2, sort_keys=True) + "\n")
for target in dirs:
    shutil.rmtree(target)
if any(p.exists() for p in dirs):
    raise SystemExit("one or more disposable target dirs remain")
for name in names:
    if not (SOURCE / name / "target").is_dir():
        raise SystemExit(f"source target unexpectedly missing: {SOURCE / name / 'target'}")
receipt["removed_paths_absent"] = True
receipt["source_target_dirs_still_present"] = True
receipt_path.write_text(json.dumps(receipt, indent=2, sort_keys=True) + "\n")
print(json.dumps({"receipt": str(receipt_path), "files": len(inventory), "logical_bytes": receipt["logical_bytes"]}, sort_keys=True))
