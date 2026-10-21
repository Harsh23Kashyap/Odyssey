#!/usr/bin/env python3
"""Bind an additive scope clarification to exact frozen source objects."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
EXPECTED_FREEZE = "1f9c308dd76e21cac6206e57ce91d3a978158faa35f459c6c9ea84c127a7948f"
EXPECTED_BUILD = "aa591fec9af9082f813bf0d35f499d15d5a060e872332d36c1ee28cc3fc8cdf3"
EXPECTED = {
    "config/telemetry-allocation-contract-v2.json": "a3cc3cc9d0dc5da17849b20e0453ecb0b8ca1e46b5c36492497269a5062b130d",
    "src/telemetry_allocations.rs": "f111e7589559fb456250a28dd993929ac5f5edadfe1ba10e5d216534405ab7f2",
    "src/worker_telemetry_allocator.rs": "465aee19303b34b56c41dde4913bacde45ea44ec54cd2802c84662b482e5a9ec",
    "src/bin/bootstrap.rs": "78f4af29911236d913a5f6875f9fa390385fa5527c60484c004179c02a7f4c39",
    "src/bin/runtime_response_probe.rs": "3fb6eb549c0fb7f023b0d19dcb9be8c469ac5dcbd214ab46ac24bf3c7b545f2b",
    "src/bin/telemetry_extension.rs": "ccf52d82ebfe157aac377bb29126d9dc45866dbbe68eea14b9ace5ffe3b366f0",
    "src/bin/telemetry_extension_allocator.rs": "1c0b4fadc7350f5dc59747a667458706367fd8e70e4fdb1bb312264d19000502",
    "src/bin/telemetry_extension_main.rs": "fd0d95f5b5c5b2fe1de1829b31ce1db4164247a891c81d26338a7a7d2f47b0e5",
    "src/bin/telemetry_process_limit.rs": "0b0dd8fa3984ed44d2570b8050d137e1a2e669add6aa9148dc215e51254c929f",
    "vendor/lambda_runtime-0.14.4/src/requests.rs": "47b0143e269c99a17727bd2c30063a391f9a55e4130a27584d4b228a2a22c5a7",
    "vendor/lambda_runtime-0.14.4/src/runtime.rs": "1dd7019ff1e8cb2d31417c0e84bbf40dcab6dc9bb3c82845e05d17f7dfc11d50",
    "vendor/lambda_runtime-0.14.4/src/deserializer.rs": "250417a3137e8f4f6afa9a6dbcf9079bfa2a7891d2362887f1a3f45026a53583",
    "vendor/lambda_runtime-0.14.4/src/layers/api_client.rs": "07fa46c5c203323e4a04daeab8fe9eafd1b1fd2251536fd9fcd5181bde21c836",
    "tests/execute_result_allocator_ownership.rs": "7c447b36f5c5f87b4a0552084084ecf50612b08ba1dccab63d91b56a7efd5137",
    "vendor/datafusion-optimizer-50.3.0/src/analyzer/mod.rs": "25de9b82c52bd8a32046df51c13c887124827ca072706089a191d239f59ffaf1",
    "vendor/datafusion-optimizer-50.3.0/src/optimizer.rs": "632f11d5cdacb7969a18ae5cdfca05273bdb06fb1e41d030a549e947ff7f2f16",
    "vendor/datafusion-50.3.0/src/physical_planner.rs": "384f252f18ee49e18b4fa6d445b60c1e963488ca0d727acdb97fa568895a8b64",
    "vendor/datafusion-physical-plan-50.3.0/src/spill/mod.rs": "dd7bf1a1701c70151b1b0025380c9ff72fc66492c85651597b32493c26231085",
}


def digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def main() -> None:
    freeze = json.loads((ROOT / "evidence/source/freeze.json").read_text())
    frozen = {entry["path"]: entry for entry in freeze["artifacts"]}
    bindings = []
    for path, expected_sha in EXPECTED.items():
        entry = frozen.get(path)
        if not entry or entry["sha256"] != expected_sha:
            raise SystemExit(f"frozen inventory mismatch for {path}")
        archived = ROOT / entry["archived_path"]
        if digest(archived) != expected_sha:
            raise SystemExit(f"archived source bytes mismatch for {path}")
        bindings.append({
            "path": path,
            "sha256": expected_sha,
            "bytes": entry["bytes"],
            "archived_path": entry["archived_path"],
        })
    build_path = ROOT / "evidence/build/manifest.json"
    build = json.loads(build_path.read_text())
    if digest(build_path) != EXPECTED_BUILD or build.get("source_freeze_sha256") != EXPECTED_FREEZE:
        raise SystemExit("build/source binding mismatch")
    contract = json.loads((ROOT / "config/telemetry-allocation-contract-v2.json").read_text())
    if contract["contract_id"] != "lambda-granular-v3-remote-helper-telemetry-allocation-v1":
        raise SystemExit("unexpected allocation contract")

    report = {
        "schema_version": 1,
        "supplement_id": "telemetry-allocation-scope-clarification-current-v1",
        "status": "SOURCE_SCOPE_CLARIFICATION_NOT_QUALIFICATION",
        "source_freeze_sha256": EXPECTED_FREEZE,
        "build_manifest_sha256": EXPECTED_BUILD,
        "reviewed_source_bindings": bindings,
        "contract": {
            "contract_id": contract["contract_id"],
            "requested_scope": contract["requested_scope"],
            "allocation_cap_bytes": contract["combined_allocation_cap_bytes"],
            "accounting_envelope_bytes": contract["accounting_envelope_bytes"],
            "unassigned_headroom_bytes": contract["unassigned_headroom_bytes"],
            "worker_fixed_heap_bytes": contract["worker_arena_cap_bytes"],
            "helper_process_rlimit_as_bytes": contract["helper_process_rlimit_as_bytes"],
            "helper_rust_global_alloc_cap_bytes": contract["external_extension_rust_heap_cap_bytes"],
            "shared_ring_mapping_bytes": contract["shared_ring_mapping_bytes"],
            "physical_rss_hard_cap": contract["physical_rss_hard_cap"],
        },
        "scope_findings": [
            {
                "id": "helper-sdk-tls-runtime",
                "classification": "IN_REQUESTED_SCOPE_AND_PROCESS_BOUNDED_IN_SOURCE_CONFIGURATION",
                "finding": "The external telemetry extension creates its Tokio uploader runtime, loads aws_config, and constructs aws_sdk_s3 in the helper process. Its capped Rust GlobalAlloc therefore applies to SDK/TLS/runtime Rust allocation requests; the 40 MiB RLIMIT_AS wraps the helper process address space, including native mappings and thread mappings. The 31 MiB Rust cap is nested, not an extra allowance.",
                "limits": ["Source/configuration mapping is not a runtime stress qualification.", "Native allocations are bounded only by the process address-space ceiling, not the Rust allocator cap.", "RLIMIT_AS is not physical RSS; allocator fragmentation and AWS execution-environment RSS are not proven."],
                "source_ranges": ["src/bin/telemetry_extension.rs:1331-1333", "src/bin/telemetry_extension_main.rs:18-28", "src/bin/telemetry_extension_allocator.rs:1-12,154-207", "src/bin/telemetry_process_limit.rs:1-132", "config/telemetry-allocation-contract-v2.json: requested scope/cap semantics"],
            },
            {
                "id": "worker-lambda-runtime-boundaries",
                "classification": "SERIALIZATION_SCOPED_INPUT_BODY_PARSE_AND_NETWORK_IO_OUTSIDE_SCOPE",
                "finding": "The vendored runtime response path enters AllocationScope around buffered success/error request preparation and JSON serialization; the v9 loopback response probe observed both success and error POST bodies and measured worker-heap allocations with zero denied allocations. Conversely, invocation response-body collection and JSON payload deserialization occur before the handler and without an AllocationScope. The worker then separately scopes typed Request deserialization in bootstrap. Runtime API network I/O occurs after into_req returns and is not inside the serialization scope.",
                "runtime_probe": {
                    "source_freeze_sha256": EXPECTED_FREEZE,
                    "archive_sha256": "e2e8b3c16c497941cd2897a53fbbf1bd461549873a7274a521f5f643eb1a56a5",
                    "runtime_response_probe_sha256": "730f8792bb6777e20749ab12613e4b5cd3f24d0aa21117ab67d7711237f6ea91",
                    "success_response_bytes": 65567,
                    "error_response_bytes": 262262,
                    "worker_heap_peak_charged_bytes": 1049552,
                    "denied_allocations": 0,
                    "classification": "LOOPBACK_RUNTIME_SERIALIZATION_COMPONENT_ONLY",
                },
                "limits": ["This does not establish whole-worker Lambda runtime memory ownership.", "The input parse boundary is outside worker telemetry allocations as defined by this contract; it can still contribute to process memory.", "Network transport allocations are not established by the response serialization probe."],
                "source_ranges": ["vendor/lambda_runtime-0.14.4/src/requests.rs:71-85,159-186", "vendor/lambda_runtime-0.14.4/src/runtime.rs:165-178,309-350", "vendor/lambda_runtime-0.14.4/src/deserializer.rs:34-42", "vendor/lambda_runtime-0.14.4/src/layers/api_client.rs:59-71", "src/bin/bootstrap.rs:543-553,793-795,1143-1162", "src/bin/runtime_response_probe.rs:46-55,84-103,143-159"],
            },
            {
                "id": "query-runtime-vs-telemetry",
                "classification": "QUERY_WORKLOAD_OUTSIDE_WORKER_TELEMETRY_HEAP",
                "finding": "DataFusion query execution, Arrow batches, result rows, S3 input transfer, and workload-owned memory pool remain workload allocations. The focused ownership test intentionally proves workload result payload pointers are outside the fixed heap while telemetry diagnostic data and selected native DataFusion metric storage are inside. The GreedyMemoryPool remains the workload policy beneath the telemetry wrapper.",
                "limits": ["This test does not qualify arbitrary custom DataFusion objects or whole-query memory.", "Query execution allocations must not be described as covered by the 16 MiB worker telemetry heap."],
                "source_ranges": ["tests/execute_result_allocator_ownership.rs:12-96", "src/telemetry_allocations.rs:1-24", "src/worker_telemetry_allocator.rs:1-6"],
            },
            {
                "id": "legacy-event-callers",
                "classification": "PRODUCTION_CALLSITES_FOUND_AND_CALLER_VALUE_CONSTRUCTION_SCOPED",
                "finding": "The public event(name, Value) wrapper has production callsites in vendored planning/analyzer and spill instrumentation. The six planner/analyzer before/after callsites wrap the complete event invocation and json! construction in telemetry_allocations; spill.file.identity wraps id construction, event, and json! in telemetry_allocations too. The event wrapper itself calls metadata_ref, which also enters AllocationScope. Thus the known callsites do not exhibit the caller-owned Value gap for allocation construction.",
                "source_ranges": ["vendor/datafusion-optimizer-50.3.0/src/analyzer/mod.rs:152,156", "vendor/datafusion-optimizer-50.3.0/src/optimizer.rs:338,374", "vendor/datafusion-50.3.0/src/physical_planner.rs:2067,2084", "vendor/datafusion-physical-plan-50.3.0/src/spill/mod.rs:343-349", "crates/granular-trace/src/lib.rs:2387-2393,1910-1916"],
            },
        ],
        "disposition": {
            "concrete_in_scope_source_escape_found": False,
            "whole_combined_64_mib_runtime_qualification": False,
            "physical_rss_cap_proven": False,
            "admission_eligible": False,
            "pressure_backpressure_timeout_is_allocation_denial": False,
        },
    }
    out = HERE / "scope-clarification.json"
    out.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    print(json.dumps({
        "status": report["status"],
        "report_path": str(out.relative_to(ROOT)),
        "report_sha256": digest(out),
        "source_binding_count": len(bindings),
        "source_freeze_sha256": EXPECTED_FREEZE,
        "build_manifest_sha256": EXPECTED_BUILD,
        "concrete_in_scope_escape_found": False,
    }, indent=2))


if __name__ == "__main__":
    main()
