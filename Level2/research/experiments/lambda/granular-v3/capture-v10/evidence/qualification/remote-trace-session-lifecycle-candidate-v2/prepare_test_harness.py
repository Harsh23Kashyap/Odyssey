import hashlib
import json
import shutil
import subprocess
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
CANDIDATE = Path(__file__).resolve().parent
TEMPLATE = ROOT / "evidence/qualification/remote-trace-session-lifecycle-candidate-v1/native-helper-test-template"
DEST = CANDIDATE / "native-helper-test-harness"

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
if shutil.disk_usage(ROOT).free < 51_539_607_552 + 1_073_741_824:
    raise SystemExit("refusing preparation without floor plus 1 GiB headroom")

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
    "src/s3.rs": ROOT / "src/s3.rs",
    "src/resources.rs": ROOT / "src/resources.rs",
    "src/resources/target_process.rs": ROOT / "src/resources/target_process.rs",
}
for rel, src in files.items():
    dst = DEST / rel
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)
for name in ("granular-trace", "telemetry-fixed-heap", "telemetry-shared-ring"):
    shutil.copytree(ROOT / "crates" / name, DEST / "crates" / name, ignore=shutil.ignore_patterns("target"))
(DEST / "source-history").mkdir()
root_lib = (ROOT / "src/lib.rs").read_text()
def source_slice(start, end):
    begin = root_lib.index(start)
    finish = root_lib.index(end, begin)
    return root_lib[begin:finish], root_lib.count("\n", 0, begin) + 1, root_lib.count("\n", 0, finish)
traced_block, traced_start, traced_end = source_slice("pub async fn traced<F: std::future::Future>", "pub const PLAN_CANONICALIZATION_VERSION")
elapsed_block, elapsed_start, elapsed_end = source_slice("pub fn elapsed(start: Instant) -> u64 {", "/// Preserve concrete resource failures")
input_start = root_lib.rfind("#[derive(Clone, Debug, Serialize, Deserialize)]", 0, root_lib.index("pub struct InputFile {"))
input_end = root_lib.index("pub fn input_identity(inputs: &[InputFile])", input_start)
input_block = root_lib[input_start:input_end]
helper_refs = {
    "source": "src/lib.rs", "source_sha256": hashlib.sha256(root_lib.encode()).hexdigest(),
    "slices": {
        "traced_and_sha256": {"line_start": traced_start, "line_end": traced_end, "sha256": hashlib.sha256(traced_block.encode()).hexdigest()},
        "elapsed": {"line_start": elapsed_start, "line_end": elapsed_end, "sha256": hashlib.sha256(elapsed_block.encode()).hexdigest()},
        "InputFile": {"line_start": root_lib.count("\n", 0, input_start) + 1, "line_end": root_lib.count("\n", 0, input_end), "sha256": hashlib.sha256(input_block.encode()).hexdigest()},
    },
    "actual_s3_module": {"path": "src/s3.rs", "sha256": sha_file(ROOT / "src/s3.rs")},
}
template_lib = (DEST / "src/lib.rs").read_text()
if any(block not in template_lib for block in (traced_block, elapsed_block, input_block)):
    raise SystemExit("template lib is not byte-faithful for required helper source slices")
(DEST / "source-history/root-helper-source-slices.json").write_text(json.dumps(helper_refs, indent=2, sort_keys=True) + "\n")
(DEST / ".cargo").mkdir()
shutil.copy2(ROOT / ".cargo/config.toml", DEST / ".cargo/config.toml")
(DEST / "vendor").symlink_to(ROOT / "vendor", target_is_directory=True)
shutil.copy2(ROOT / "Cargo.lock", DEST / "Cargo.lock")

# Metadata-only synchronization starts from the frozen lock to retain its
# available versions; this does not call rustc or create target artifacts.
meta = subprocess.run([
    "cargo", "metadata", "--offline", "--manifest-path", str(DEST / "Cargo.toml"), "--format-version", "1"
], cwd=DEST, text=True, capture_output=True)
(DEST / "metadata.stdout.json").write_text(meta.stdout)
(DEST / "metadata.stderr.txt").write_text(meta.stderr)
if meta.returncode:
    raise SystemExit(f"offline metadata/lock sync failed ({meta.returncode}); see retained stderr")

original = tomllib.loads((ROOT / "Cargo.lock").read_text())
harness = tomllib.loads((DEST / "Cargo.lock").read_text())
def package_id(p):
    return (p["name"], p["version"], p.get("source"))
orig_ids = {package_id(p) for p in original["package"]}
new_ids = {package_id(p) for p in harness["package"]}
extra = sorted(new_ids - orig_ids)
if extra:
    raise SystemExit(f"harness resolved package IDs absent from frozen lock: {extra}")

manifest = {
    "classification": "MINIMAL_TEST_HARNESS_SOURCE_AND_OFFLINE_LOCK_ONLY_NOT_COMPILED",
    "package_controls": {"autolib": False, "autobins": False, "explicit_bin": "telemetry-extension", "required_feature": "lambda"},
    "test_profile": {"dev_debug": 0, "test_debug": 0, "dev_incremental": False, "test_incremental": False, "cargo_build_jobs": 1},
    "root": str(ROOT),
    "harness": str(DEST),
    "source_files": {rel: sha_file(DEST / rel) for rel in files},
    "generated_minimal_lib_sha256": sha_file(DEST / "src/lib.rs"),
    "root_helper_source_slices": helper_refs,
    "crate_source_files": {name: tree_hashes(DEST / "crates" / name) for name in ("granular-trace", "telemetry-fixed-heap", "telemetry-shared-ring")},
    "cargo_toml_sha256": sha_file(DEST / "Cargo.toml"),
    "cargo_lock_sha256": sha_file(DEST / "Cargo.lock"),
    "vendor_reference": str(ROOT / "vendor"),
    "vendor_source_manifest_sha256": "db95fca02b22d87cf95db95d55df63baf22eda770f470aa329148678bf0dedbc",
    "original_lock_sha256": sha_file(ROOT / "Cargo.lock"),
    "resolved_package_ids_subset_of_frozen_lock": True,
    "resolved_package_ids": len(new_ids),
    "frozen_lock_package_ids": len(orig_ids),
    "resolved_package_ids_sorted": [" ".join(str(x) for x in item) for item in sorted(new_ids)],
    "omitted_direct_dependencies": ["datafusion", "arrow-json", "parquet", "clap", "lambda_runtime", "ureq", "futures", "chrono"],
    "compiled": False,
    "disk_floor_bytes": 51539607552,
}
(DEST / "harness-manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")
print(json.dumps({"harness": str(DEST), "resolved_package_ids": len(new_ids), "frozen_lock_package_ids": len(orig_ids), "lock_sha256": manifest["cargo_lock_sha256"]}, sort_keys=True))
