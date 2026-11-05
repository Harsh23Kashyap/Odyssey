from pathlib import Path
import hashlib
import json
import os

ROOT = Path(__file__).resolve().parents[5]
SOURCE_DIR = ROOT / "evidence/qualification/repaired-instrument-linux-admission-v1/fault-recovery-v1/input-bundle-faultfix-v1"
OUT = Path(__file__).resolve().parent
PIN_REPLACEMENTS = {
    "pressure_fixture.py": {
        "0f600b9cf95860030e78cbe7e6185b48375ae82c8960982322393a0e19f6c039": "7b316c7d04ca2a7cc6ae1fe656ec9a4176aff6c481116c3e14ab06d883482e5d",
        "0e6407e2ea1166faad0e02eae50fda4177fc3460cc875f6a9ec7d57e12c01715": "4dcfc75e032868568a72e37f04247dacb9c52db8e90602a9c08f9483e6725f17",
        "cf372407df7d815064757de1f75ed003d020d5255f77b963f2da7583d00fdaaa": "5f176494d138ca3d12cede890a65ea8f47fd6fcad536cb27ebb5378a588ac506",
    },
    "run_matrix.py": {
        "0f600b9cf95860030e78cbe7e6185b48375ae82c8960982322393a0e19f6c039": "7b316c7d04ca2a7cc6ae1fe656ec9a4176aff6c481116c3e14ab06d883482e5d",
        "0e6407e2ea1166faad0e02eae50fda4177fc3460cc875f6a9ec7d57e12c01715": "4dcfc75e032868568a72e37f04247dacb9c52db8e90602a9c08f9483e6725f17",
        "8fbd1ad2b3e62b2ce728d6b416e423027529eacc7b89f10786154b59305bd1e9": "180feaee2d1a6281c99b9fc7b3c1fb70f69eba0ae54220e0c84d263548703430",
        "32*1024*1024": "512*1024*1024",
    },
}
EXPECTED_SOURCE_SHA = {
    "pressure_fixture.py": "152287c6900f2f83cfe1113a3524a2895edfda0bc880a30f1d6a152e6d2338fc",
    "run_matrix.py": "79047ba901246ccb93dfb572626c8c90b001907aa4467622b71d6b193b0094d9",
}
SCENARIOS = [
    "on-warm20", "off-warm20", "on-fresh1", "on-fresh2",
    "off-fresh1", "off-fresh2", "failure-trace_cap",
    "failure-collector_sink_failure",
]
def sha(data):
    return hashlib.sha256(data).hexdigest()
def rebind(name):
    src = SOURCE_DIR / name
    raw = src.read_bytes()
    if sha(raw) != EXPECTED_SOURCE_SHA[name]:
        raise SystemExit("PINNED_TEMPLATE_DRIFT:" + name)
    text = raw.decode("utf-8")
    for old, new in PIN_REPLACEMENTS[name].items():
        count = text.count(old)
        expected = 2 if name == "pressure_fixture.py" and old.startswith("cf3724") else 1
        if count != expected:
            raise SystemExit(f"PIN_OCCURRENCE_MISMATCH:{name}:{old}:{count}:{expected}")
        text = text.replace(old, new)
    dst = OUT / name
    dst.write_text(text, encoding="utf-8", newline="\n")
    os.chmod(dst, 0o644)
    return {"path": name, "sha256": sha(dst.read_bytes()), "bytes": dst.stat().st_size, "mode": 0o644}
def main():
    OUT.mkdir(parents=True, exist_ok=True)
    rows = [rebind(name) for name in PIN_REPLACEMENTS]
    candidate = {
      "schema": "current-native-pressure-qualification-candidate-v1",
      "status": "CANDIDATE_PREPARED_NOT_EXECUTED",
      "scope": "LOCAL_CURRENT_NATIVE_PRESSURE_AND_WARM_FIXTURE; campaign_admission=false; lambda_invoked=false",
      "bindings": {
        "source_freeze_sha256": "7b316c7d04ca2a7cc6ae1fe656ec9a4176aff6c481116c3e14ab06d883482e5d",
        "build_manifest_sha256": "4dcfc75e032868568a72e37f04247dacb9c52db8e90602a9c08f9483e6725f17",
        "worker_sha256": "52069d3bb97e1eaca3722fbbcf03eac34f348957a03b76ac2199fa6c20807ccf",
        "helper_sha256": "180feaee2d1a6281c99b9fc7b3c1fb70f69eba0ae54220e0c84d263548703430",
        "launcher_sha256": "171b69ce291245c2585ee45546f4e2e77bdbced1dd27a58ad0c16190d269989b",
        "probe_sha256": "c40750c7df38ba754c546adc193fc9765d06abc211ae72ae2a8c45d6f63bb2cc",
        "container_image_id": "sha256:5f176494d138ca3d12cede890a65ea8f47fd6fcad536cb27ebb5378a588ac506",
        "probe_archive_key": "campaigns/lambda-granular-v3-capture-r10/qualification/synthetic-probe-results/run-42042236120/artifact-13424251208.zip",
        "probe_archive_sha256": "7a1fef749600841d7f8dc803c586c8c2b0204a0963c5c9b2eb9c9efcc8e55c46",
        "probe_archive_bytes": 7831008,
        "probe_archive_etag": "d2142aa44c485c405f9f0f0e1d64085e",
        "pressure_recipe_source": "evidence/qualification/repaired-instrument-linux-admission-v1/fault-recovery-v1/input-bundle-faultfix-v1/pressure_fixture.py",
        "matrix_recipe_source": "evidence/qualification/repaired-instrument-linux-admission-v1/fault-recovery-v1/input-bundle-faultfix-v1/run_matrix.py"
      },
      "memory_accounting": {
        "worker_fixed_heap_bytes": 16777216,
        "producer_arena_bytes_nested_within_worker": 4194304,
        "helper_whole_process_rlimit_as_bytes": 41943040,
        "helper_allocator_and_ring_bytes_nested_within_helper": 32505856,
        "helper_chunk_arenas_bytes_nested_within_helper": 10485760,
        "accounted_bytes": 58720256,
        "unassigned_headroom_bytes": 8388608,
        "total_envelope_bytes": 67108864,
        "physical_rss_hard_cap": False
      },
      "fault_parameters": {"trace_cap": {"expected_events": 50000}, "collector_sink_failure": {"expected_events": 1000}},
      "scenario_ids": SCENARIOS,
      "output_limits": {"per_scenario_raw_bytes": 536870912, "samples_or_event_reduction": False},
      "candidate_files": rows
    }
    p = OUT / "candidate-v1.json"
    p.write_text(json.dumps(candidate, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": candidate["status"], "candidate_sha256": sha(p.read_bytes()), "files": rows, "scenarios": SCENARIOS}, sort_keys=True))
if __name__ == "__main__":
    main()
