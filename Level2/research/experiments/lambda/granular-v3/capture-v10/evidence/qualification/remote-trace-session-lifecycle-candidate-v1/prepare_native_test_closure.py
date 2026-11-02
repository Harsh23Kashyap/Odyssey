import hashlib
import json
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
CANDIDATE = Path(__file__).resolve().parent
DEST = CANDIDATE / "native-test-closure-v1"

def sha(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()

if DEST.exists():
    raise SystemExit(f"refusing existing closure: {DEST}")
if shutil.disk_usage(ROOT).free < 51_539_607_552:
    raise SystemExit("disk floor already breached")

DEST.mkdir()
for name in ("src", "crates", ".cargo"):
    shutil.copytree(ROOT / name, DEST / name)
for name in ("Cargo.toml", "Cargo.lock"):
    shutil.copy2(ROOT / name, DEST / name)

# The frozen vendor tree is referenced by symlink; its manifest and the
# canonical source-freeze record are pinned below, and Cargo runs offline.
(DEST / "vendor").symlink_to(ROOT / "vendor", target_is_directory=True)
shutil.copy2(CANDIDATE / "source/remote_trace_session.rs", DEST / "src/bin/remote_trace_session.rs")
shutil.copy2(CANDIDATE / "source/worker_chunk_ipc.rs", DEST / "src/worker_chunk_ipc.rs")

manifest = {
    "classification": "ISOLATED_NATIVE_TEST_CLOSURE_NOT_PRODUCTION",
    "candidate": CANDIDATE.name,
    "root": str(ROOT),
    "target_dir_reused": str(ROOT / "target"),
    "vendor_reference": str(ROOT / "vendor"),
    "vendor_mode": "symlink_to_frozen_source_tree",
    "freeze_record": {"path": str(ROOT / "evidence/source/freeze.json"), "sha256": sha(ROOT / "evidence/source/freeze.json")},
    "vendor_source_manifest": {"path": str(ROOT / "evidence/source/objects/db95fca02b22d87cf95db95d55df63baf22eda770f470aa329148678bf0dedbc"), "sha256": "db95fca02b22d87cf95db95d55df63baf22eda770f470aa329148678bf0dedbc"},
    "substitutions": {
        "src/bin/remote_trace_session.rs": sha(DEST / "src/bin/remote_trace_session.rs"),
        "src/worker_chunk_ipc.rs": sha(DEST / "src/worker_chunk_ipc.rs"),
    },
    "copied_root_inputs": {name: sha(DEST / name) for name in ("Cargo.toml", "Cargo.lock")},
    "disk_floor_bytes": 51539607552,
    "network": "cargo --offline --locked; no dependency fetch",
}
(DEST / "closure-manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")
print(json.dumps({"closure": str(DEST), "manifest_sha256": sha(DEST / "closure-manifest.json"), "free_bytes": shutil.disk_usage(ROOT).free}, sort_keys=True))
