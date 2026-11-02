import hashlib
import json
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
CANDIDATE = Path(__file__).resolve().parent
H = CANDIDATE / "native-helper-test-harness"

def sha(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()

def hashes(path):
    return {str(p.relative_to(path)): sha(p) for p in sorted(path.rglob("*")) if p.is_file() and "target" not in p.relative_to(path).parts}

original = tomllib.loads((ROOT / "Cargo.lock").read_text())
harness = tomllib.loads((H / "Cargo.lock").read_text())
def package_id(p):
    return (p["name"], p["version"], p.get("source"))
orig_ids = {package_id(p) for p in original["package"]}
new_ids = {package_id(p) for p in harness["package"]}
extra = sorted(new_ids - orig_ids)
if extra:
    raise SystemExit(f"package IDs outside frozen lock: {extra}")
source_files = {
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
for rel, source in source_files.items():
    if sha(H / rel) != sha(source):
        raise SystemExit(f"harness source mismatch: {rel}")
if any((H / "crates" / name / "target").exists() for name in ("granular-trace", "telemetry-fixed-heap", "telemetry-shared-ring")):
    raise SystemExit("copied crate target cache must not be present in test harness")
root_lib = (ROOT / "src/lib.rs").read_text()
harness_lib = (H / "src/lib.rs").read_text()
slice_specs = {
    "traced_and_sha256": ("pub async fn traced<F: std::future::Future>", "pub const PLAN_CANONICALIZATION_VERSION"),
    "elapsed": ("pub fn elapsed(start: Instant) -> u64 {", "/// Preserve concrete resource failures"),
}
for key, (begin, end) in slice_specs.items():
    start = root_lib.index(begin)
    stop = root_lib.index(end, start)
    if root_lib[start:stop] not in harness_lib:
        raise SystemExit(f"exact helper source bytes missing from harness: {key}")
input_start = root_lib.rfind("#[derive(Clone, Debug, Serialize, Deserialize)]", 0, root_lib.index("pub struct InputFile {"))
input_stop = root_lib.index("pub fn input_identity(inputs: &[InputFile])", input_start)
if root_lib[input_start:input_stop] not in harness_lib:
    raise SystemExit("exact InputFile source bytes missing from harness")
if (H / "target").exists():
    raise SystemExit("unexpected target output exists; harness must remain uncompiled")
if (H / "vendor").resolve() != (ROOT / "vendor").resolve():
    raise SystemExit("vendor reference mismatch")

manifest = {
    "classification": "MINIMAL_TEST_HARNESS_SOURCE_AND_OFFLINE_LOCK_ONLY_NOT_COMPILED",
    "package_controls": {"autolib": False, "autobins": False, "explicit_bin": "telemetry-extension", "required_feature": "lambda"},
    "test_profile": {"dev_debug": 0, "test_debug": 0, "dev_incremental": False, "test_incremental": False, "cargo_build_jobs": 1},
    "host_test_runner": {
        "path": str(CANDIDATE / "run_helper_tests_guarded.py"),
        "sha256": sha(CANDIDATE / "run_helper_tests_guarded.py"),
        "process_group": True,
        "target_dir_explicit": True,
        "refuses_existing_target_log_result": True,
        "max_seconds": 1800,
        "stop_margin_bytes": 536870912,
        "minimum_start_headroom_bytes": 1073741824,
    },
    "root": str(ROOT),
    "harness": str(H),
    "source_files": {rel: sha(H / rel) for rel in source_files},
    "generated_minimal_lib_sha256": sha(H / "src/lib.rs"),
    "root_helper_source_slices": json.loads((H / "source-history/root-helper-source-slices.json").read_text()),
    "crate_source_files": {name: hashes(H / "crates" / name) for name in ("granular-trace", "telemetry-fixed-heap", "telemetry-shared-ring")},
    "cargo_toml_sha256": sha(H / "Cargo.toml"),
    "cargo_lock_sha256": sha(H / "Cargo.lock"),
    "vendor_reference": str(ROOT / "vendor"),
    "vendor_source_manifest_sha256": "db95fca02b22d87cf95db95d55df63baf22eda770f470aa329148678bf0dedbc",
    "original_lock_sha256": sha(ROOT / "Cargo.lock"),
    "resolved_package_ids_subset_of_frozen_lock": True,
    "resolved_package_ids": len(new_ids),
    "frozen_lock_package_ids": len(orig_ids),
    "resolved_package_ids_sorted": [" ".join(str(x) for x in item) for item in sorted(new_ids)],
    "omitted_direct_dependencies": ["datafusion", "arrow-json", "parquet", "clap", "lambda_runtime", "ureq", "futures", "chrono"],
    "compiled": False,
    "disk_floor_bytes": 51539607552,
}
(H / "harness-manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")
print(json.dumps({"package_ids": len(new_ids), "original_ids": len(orig_ids), "lock_sha256": manifest["cargo_lock_sha256"], "manifest_sha256": sha(H / "harness-manifest.json")}, sort_keys=True))
