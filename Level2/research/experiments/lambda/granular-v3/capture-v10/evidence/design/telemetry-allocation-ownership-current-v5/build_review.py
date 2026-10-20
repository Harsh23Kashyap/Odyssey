#!/usr/bin/env python3
"""Build an evidence-only, freeze-bound ownership review for the current worker."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
OUT = Path(__file__).resolve().parent
FREEZE_SHA = "a1af4df572783506fd95a7d48b71e75a13323ceb65e6367da03a231ee145b415"
BUILD_SHA = "950ed73a67a2868a5a117549507c79e8f9819b4626f7e8482b6b7176de7c3422"
CONTRACT = "config/telemetry-allocation-contract-v2.json"
CAMPAIGN = "config/campaign.json"

# Ranges are inclusive, one-based source lines. Files listed here were checked
# against the frozen source manifest before being included in the review.
READS = {
    "config/campaign.json": ["platform_capture and runtime configuration"],
    CONTRACT: ["1-64"],
    "src/telemetry_allocations.rs": ["1-22"],
    "src/bin/bootstrap.rs": ["37-40", "540-840", "841-1078", "1083-1253"],
    "src/bin/worker_remote_trace.rs": ["110-238", "240-460", "462-503", "505-610"],
    "src/worker_chunk_ipc.rs": ["1-80", "199-378", "381-510", "597-730"],
    "src/auxiliary_output.rs": ["1-270"],
    "src/lib.rs": ["120-149", "540-588", "821-905", "930-1033"],
    "src/s3.rs": ["1-1007"],
    "src/input_verification.rs": ["1-281"],
    "src/auxiliary.rs": ["330-460", "650-885", "890-1090"],
    "src/resources.rs": ["1-390"],
    "src/memory.rs": ["30-44"],
    "crates/telemetry-fixed-heap/src/lib.rs": ["722-875", "1014-1057"],
    "crates/granular-trace/src/arena.rs": ["1-160"],
    "crates/granular-trace/src/lib.rs": ["13-20", "1765-1890", "1957-1989", "2049-2195", "2266-2284", "2689-2715"],
    "src/bin/telemetry_extension.rs": ["1470-1477", "1590-1612"],
    "src/bin/telemetry_extension_allocator.rs": ["1-120"],
    "src/bin/telemetry_extension_main.rs": ["1-80"],
    "src/bin/telemetry_process_limit.rs": ["1-132"],
    "src/bin/telemetry_limit_launcher.c": ["1-184"],
    "vendor/datafusion-physical-plan-50.3.0/src/metrics/value.rs": ["62-210", "370-450", "546-637"],
    "vendor/datafusion-physical-plan-50.3.0/src/metrics/builder.rs": ["66-103", "168-213"],
    "vendor/datafusion-physical-plan-50.3.0/src/metrics/mod.rs": ["50-112", "145-195", "278-401"],
    "vendor/datafusion-physical-plan-50.3.0/src/repartition/mod.rs": ["520-539"],
    "vendor/datafusion-datasource-parquet-50.3.0/src/metrics.rs": ["77-165"],
}


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def main() -> None:
    freeze_path = ROOT / "evidence/source/freeze.json"
    freeze_bytes = freeze_path.read_bytes()
    if sha(freeze_bytes) != FREEZE_SHA:
        raise SystemExit("current source freeze changed")
    freeze = json.loads(freeze_bytes)
    frozen = {row["path"]: row for row in freeze["artifacts"] if "path" in row}
    ledger = []
    for rel, ranges in READS.items():
        path = ROOT / rel
        data = path.read_bytes()
        digest = sha(data)
        row = frozen.get(rel)
        if row is None or row.get("sha256") != digest or row.get("bytes") != len(data):
            raise SystemExit(f"reviewed source differs from frozen manifest: {rel}")
        ledger.append({
            "path": rel,
            "sha256": digest,
            "bytes": len(data),
            "line_count": data.count(b"\n") + int(bool(data) and not data.endswith(b"\n")),
            "reviewed_ranges": ranges,
            "freeze_archived_path": row["archived_path"],
        })

    manifest_path = ROOT / "evidence/build/manifest.json"
    manifest_bytes = manifest_path.read_bytes()
    if sha(manifest_bytes) != BUILD_SHA:
        raise SystemExit("canonical build manifest changed")
    manifest = json.loads(manifest_bytes)
    if manifest.get("source_freeze_sha256") != FREEZE_SHA:
        raise SystemExit("canonical build is bound to another source freeze")
    contract = json.loads((ROOT / CONTRACT).read_bytes())
    campaign = json.loads((ROOT / CAMPAIGN).read_bytes())
    if campaign["platform_capture"]["mode"] != "telemetry_api" or campaign["platform_capture"]["external_extension"] != "REQUIRED_EXTERNAL_PROCESS":
        raise SystemExit("frozen production topology changed")

    sampler_path = ROOT / "evidence/qualification/memory-probe/candidate-helper-retest-x86-v3/candidate_process_sampler.py"
    sampler_bytes = sampler_path.read_bytes()
    payload = {
        "schema_version": 1,
        "review_id": "telemetry-allocation-ownership-current-v5",
        "status": "FINITE_CURRENT_WORKER_SOURCE_REVIEW_NO_ESCAPE_FOUND_NOT_64MIB_QUALIFICATION",
        "review_type": "READ_ONLY_SOURCE_OWNERSHIP_REVIEW",
        "source_freeze": {"path": "evidence/source/freeze.json", "sha256": FREEZE_SHA, "bytes": len(freeze_bytes), "artifact_rows": len(freeze["artifacts"])},
        "canonical_build": {
            "manifest_path": "evidence/build/manifest.json",
            "manifest_sha256": BUILD_SHA,
            "build_action_id": "e38f269d14b84c28b48c5722c81b1486",
            "architecture": manifest.get("architecture"),
            "package_sha256": manifest.get("package_sha256"),
            "worker_sha256": manifest.get("bootstrap_sha256"),
            "helper_sha256": manifest.get("extension_sha256"),
            "launcher_sha256": manifest.get("launcher_sha256"),
            "source_freeze_sha256": manifest.get("source_freeze_sha256"),
            "deployment_status": "BUILT_NOT_DEPLOYED",
        },
        "contract": {
            "path": CONTRACT,
            "sha256": sha((ROOT / CONTRACT).read_bytes()),
            "contract_id": contract["contract_id"],
            "total_envelope_bytes": contract["combined_allocation_cap_bytes"],
            "accounting_envelope_bytes": contract["accounting_envelope_bytes"],
            "worker_fixed_heap_bytes": contract["worker_arena_cap_bytes"],
            "worker_producer_arena_bytes_nested": contract["worker_producer_arena_bytes"],
            "helper_rlimit_as_bytes": contract["helper_process_rlimit_as_bytes"],
            "helper_rust_heap_cap_bytes_nested": contract["external_extension_rust_heap_cap_bytes"],
            "helper_shared_ring_mapping_bytes_nested": contract["shared_ring_mapping_bytes"],
            "unassigned_headroom_bytes": contract["unassigned_headroom_bytes"],
            "physical_rss_hard_cap": contract["physical_rss_hard_cap"],
        },
        "frozen_topology": {
            "campaign_sha256": sha((ROOT / CAMPAIGN).read_bytes()),
            "capture_mode": campaign["platform_capture"]["mode"],
            "external_extension": campaign["platform_capture"]["external_extension"],
            "worker_chunk_server_owner": "external telemetry extension process in frozen configuration; not worker 16 MiB heap",
        },
        "verdict": {
            "concrete_worker_telemetry_heap_escape_found": False,
            "statement": "No concrete telemetry-owned Rust heap allocation outside the worker fixed heap was identified in the reviewed current-binary paths. This is finite source-path evidence, not a complete allocation-site proof or a 64 MiB qualification.",
            "reviewed_paths": [
                "worker startup, typed request and config diagnostics, trace producer creation, and request lifecycle setup",
                "synchronous plan/metric snapshot and input-verification diagnostics",
                "auxiliary/output diagnostics and telemetry artifact serialization/IPC",
                "handler completion, cleanup, trace finalization, observation assembly, completion artifact and response construction",
                "remote trace metadata/node recording and fixed-width ring event emission",
                "in-tree DataFusion native metric constructors, snapshots, dynamic Parquet labels and repartition labels as covered by current-v4 review",
            ],
            "workload_allocations_outside_telemetry_heap_by_design": [
                "DataFusion logical/physical plan construction and query execution",
                "Arrow record batches and result materialization/validation/compatibility result rows",
                "S3 input body transfer and encoded output buffers",
            ],
            "sampler": {
                "path": "evidence/qualification/memory-probe/candidate-helper-retest-x86-v3/candidate_process_sampler.py",
                "sha256": sha(sampler_bytes),
                "role": "read-only helper process /proc, maps and cgroup sampler; helper evidence, not a worker allocator or worker heap measurement",
            },
            "runtime_scope_limitations": [
                "Lambda runtime JSON event deserialization precedes the handler callback; typed Request parsing is scoped after that runtime operation.",
                "Lambda runtime response serialization/transport follows the handler future and is explicitly reported as NOT_INSTRUMENTED_OUTSIDE_HANDLER.",
                "Worker allocation scopes are synchronous and thread-local; async query/runtime execution is not wrapped in AllocationScope.",
                "Native malloc/mmap, allocator fragmentation and physical RSS are not established by the worker Rust GlobalAlloc fixed heap.",
            ],
            "excluded_alternate_or_nonproduction_paths": [
                "internal telemetry collector configuration branch; frozen config uses external telemetry_api extension",
                "src/worker_telemetry_allocator.rs experimental allocator; not installed by production bootstrap",
                "helper-owned AWS SDK/TLS/runtime/native allocations; bounded by helper process controls and must be assessed as helper evidence, not worker-heap bytes",
            ],
        },
        "reviewed_source_files": ledger,
        "prior_native_metric_review": {
            "path": "evidence/design/telemetry-allocation-ownership-current-v4/ownership-review.json",
            "sha256": sha((ROOT / "evidence/design/telemetry-allocation-ownership-current-v4/ownership-review.json").read_bytes()),
            "scope": "native DataFusion metric constructors/storage/snapshots and tracing memory-pool wrapper; focused test receipt is prior evidence, not this review's runtime qualification",
        },
        "not_proven": [
            "That every possible telemetry allocation site in all dependencies or all runtime code is scoped.",
            "That Lambda runtime event parsing/response transport allocations are telemetry-owned or included in worker heap accounting.",
            "That helper SDK/TLS/native allocations meet the process envelope under every workload; this review only locates them in helper ownership boundary.",
            "A physical RSS cap, full joint 64 MiB allocation qualification, or readiness/admission eligibility.",
        ],
    }
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "ownership-review.json").write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n")
    md = f"""# Current worker telemetry allocation ownership review

**Status:** finite current-binary source review; no concrete worker telemetry heap escape found; **not 64 MiB qualification or admission**.

- Source freeze: `{FREEZE_SHA}`.
- Canonical build manifest: `{BUILD_SHA}` (x86_64, `BUILT_NOT_DEPLOYED`).
- Worker binary SHA-256: `{manifest['bootstrap_sha256']}`; helper binary SHA-256: `{manifest['extension_sha256']}`; package SHA-256: `{manifest['package_sha256']}`.
- Allocation contract: `{contract['contract_id']}`. The configured 64 MiB envelope consists of a 16 MiB worker fixed heap and a 40 MiB helper `RLIMIT_AS` cap, leaving 8 MiB unassigned. The 4 MiB producer arena is nested in the worker heap; the helper's 31 MiB Rust heap cap and shared ring mapping are nested in helper address space. The contract is **not** a physical RSS cap.

## Reviewed worker flow

The frozen config uses `telemetry_api` and requires an external extension. Bootstrap installs and initializes `ScopedGlobalAlloc` for a 16 MiB worker heap. Telemetry diagnostics are built in synchronous scopes across request/config setup, trace producer creation, plan and metric snapshots, input verification, auxiliary/output diagnostics, telemetry artifact serialization/IPC, cleanup, trace finalization, observation/completion construction, and response assembly. The scope starts after query cleanup awaits and continues through synchronous final assembly. Borrowed trace metadata/node registry operations enter scopes internally; event records use fixed-width ring storage. The external extension's chunk server is helper-owned in this configuration.

DataFusion planning/execution, Arrow batches, result materialization and compatibility rows, S3 input transfer, and encoded output buffers remain workload allocations outside telemetry scopes by design. Native DataFusion metric allocation/snapshot paths were separately covered by the freeze-bound current-v4 source review and its focused ownership test.

## Limits and exclusions

The Lambda runtime has already deserialized the event into `LambdaEvent<Value>` before the worker callback; typed request parsing is scoped after that. The runtime serializes/transports the returned response after the handler future, and the worker marks this as `NOT_INSTRUMENTED_OUTSIDE_HANDLER`. These runtime boundaries are not attributed to the worker fixed heap in this review. The worker scopes are synchronous and thread-local; query/runtime async execution is not wrapped wholesale. Native allocation and RSS conclusions do not follow from Rust GlobalAlloc ownership.

The process sampler at `evidence/qualification/memory-probe/candidate-helper-retest-x86-v3/candidate_process_sampler.py` (SHA-256 `{sha(sampler_bytes)}`) observes the helper process through `/proc`, maps and cgroup counters. It is not a worker allocator measurement. Helper SDK/TLS/runtime/native allocations belong to the helper's 40 MiB address-space boundary, not the worker 16 MiB heap.

This report is bounded to the reviewed frozen binary and listed source ranges. It does not prove every dependency/runtime telemetry allocation is scoped, establish a physical RSS cap, qualify the combined 64 MiB contract, or promote readiness/admission. Exact source hashes and ranges are recorded in `ownership-review.json`.
"""
    (OUT / "ownership-review.md").write_text(md)
    print(json.dumps({"review": str(OUT / "ownership-review.json"), "markdown": str(OUT / "ownership-review.md"), "source_files": len(ledger), "freeze_sha256": FREEZE_SHA, "build_manifest_sha256": BUILD_SHA, "status": payload["status"]}, sort_keys=True))


if __name__ == "__main__":
    main()
