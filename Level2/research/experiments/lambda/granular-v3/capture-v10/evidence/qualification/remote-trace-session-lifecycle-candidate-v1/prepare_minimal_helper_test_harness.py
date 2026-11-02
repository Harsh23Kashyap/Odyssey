import hashlib
import json
import shutil
import subprocess
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
CANDIDATE = Path(__file__).resolve().parent
TEMPLATE = CANDIDATE / "native-helper-test-template"
DEST = CANDIDATE / "native-helper-test-harness-v1"

def sha_file(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()

def tree_hashes(path):
    return {str(p.relative_to(path)): sha_file(p) for p in sorted(path.rglob("*")) if p.is_file()}

if DEST.exists():
    raise SystemExit(f"refusing existing harness path: {DEST}")
if shutil.disk_usage(ROOT).free < 51_539_607_552:
    raise SystemExit("refusing to prepare harness: disk floor breached")

shutil.copytree(TEMPLATE, DEST)
(DEST / "src/bin").mkdir(parents=True, exist_ok=True)
(DEST / "src/resources").mkdir(parents=True, exist_ok=True)
(DEST / "crates").mkdir()
files = {
    "src/bin/telemetry_extension_main.rs": ROOT / "src/bin/telemetry_extension_main.rs",
    "src/bin/telemetry_extension.rs": ROOT / "src/bin/telemetry_extension.rs",
    "src/bin/telemetry_extension_allocator.rs": ROOT / "src/bin/telemetry_extension_allocator.rs",
    "src/bin/telemetry_process_limit.rs": ROOT / "src/bin/telemetry_process_limit.rs",
    "src/bin/remote_trace_session.rs": CANDIDATE / "source/remote_trace_session.rs",
    "src/worker_chunk_ipc.rs": CANDIDATE / "source/worker_chunk_ipc.rs",
    "src/collector_s3.rs": ROOT / "src/collector_s3.rs",
    "src/resources.rs": ROOT / "src/resources.rs",
    "src/resources/target_process.rs": ROOT / "src/resources/target_process.rs",
}
for rel, src in files.items():
    dst = DEST / rel
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)
for name in ("granular-trace", "telemetry-fixed-heap", "telemetry-shared-ring"):
    shutil.copytree(ROOT / "crates" / name, DEST / "crates" / name)
(DEST / ".cargo").mkdir()
shutil.copy2(ROOT / ".cargo/config.toml", DEST / ".cargo/config.toml")
(DEST / "vendor").symlink_to(ROOT / "vendor", target_is_directory=True)

gen = subprocess.run(["cargo", "generate-lockfile", "--offline", "--manifest-path", str(DEST / "Cargo.toml")], cwd=DEST, text=True, capture_output=True)
(DEST / "lock-generation.stdout.txt").write_text(gen.stdout)
(DEST / "lock-generation.stderr.txt").write_text(gen.stderr)
if gen.returncode:
    raise SystemExit(f"offline lock generation failed ({gen.returncode}); see retained stderr")

original = tomllib.loads((ROOT / "Cargo.lock").read_text())
harness = tomllib.loads((DEST / "Cargo.lock").read_text())
orig_ids = {(p["name"], p["version"]) for p in original["package"]}
new_ids = {(p["name"], p["version"]) for p in harness["package"]}
extra = sorted(new_ids - orig_ids)
if extra:
    raise SystemExit(f"harness resolved packages absent from frozen lock: {extra}")

result = {
    "classification": "MINIMAL_TEST_HARNESS_SOURCE_AND_OFFLINE_LOCK_ONLY_NOT_COMPILED",
    "package_controls": {"autolib": False, "autobins": False, "explicit_bin": "telemetry-extension"},
    "root": str(ROOT),
    "harness": str(DEST),
    "source_files": {rel: sha_file(DEST / rel) for rel in files},
    "crate_source_files": {name: tree_hashes(DEST / "crates" / name) for name in ("granular-trace", "telemetry-fixed-heap", "telemetry-shared-ring")},
    "cargo_toml_sha256": sha_file(DEST / "Cargo.toml"),
    "cargo_lock_sha256": sha_file(DEST / "Cargo.lock"),
    "vendor_reference": str(ROOT / "vendor"),
    "vendor_source_manifest_sha256": "db95fca02b22d87cf95db95d55df63baf22eda770f470aa329148678bf0dedbc",
    "original_lock_sha256": sha_file(ROOT / "Cargo.lock"),
    "resolved_package_id_subset_of_frozen_lock": True,
    "resolved_package_ids": len(new_ids),
    "frozen_lock_package_ids": len(orig_ids),
    "resolved_package_ids_sorted": [f"{name} {version}" for name, version in sorted(new_ids)],
    "omitted_direct_dependencies": ["datafusion", "arrow-json", "parquet", "clap", "lambda_runtime", "aws-config", "ureq", "futures", "chrono", "base64"],
    "s3_stub_scope": "only library path helper; returns error and is not an execution target",
    "compiled": False,
    "disk_floor_bytes": 51539607552,
}
(DEST / "harness-manifest.json").write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
print(json.dumps({"harness": str(DEST), "resolved_package_ids": len(new_ids), "frozen_lock_package_ids": len(orig_ids), "lock_sha256": result["cargo_lock_sha256"]}, sort_keys=True))
