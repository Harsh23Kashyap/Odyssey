# Allocation scope clarification

This additive supplement is bound to source freeze `1f9c308dd76e21cac6206e57ce91d3a978158faa35f459c6c9ea84c127a7948f` and build manifest `aa591fec9af9082f813bf0d35f499d15d5a060e872332d36c1ee28cc3fc8cdf3`. `scope-clarification.json` lists hashes and archived source-object paths for each file used. It clarifies the current v6 review; it does not change production source or rewrite the prior report.

## Helper exporter versus worker Lambda runtime

The frozen contract requests the telemetry exporter's AWS SDK, TLS, and runtime allocations. Those components run in the external telemetry-extension process: its uploader initializes a Tokio runtime and AWS S3 client. Its 31 MiB Rust `GlobalAlloc` cap covers Rust allocations through that allocator, including SDK/TLS/runtime Rust allocations. The 40 MiB `RLIMIT_AS` is a cap on the helper process address space, so it also bounds native mappings and thread mappings; the 31 MiB Rust cap is nested within it. This is not a physical RSS cap, and the source/configuration mapping does not itself qualify the helper under saturation.

The worker's application Lambda runtime is a separate boundary. In the vendored runtime, buffered success and error response request preparation and JSON serialization enter `AllocationScope`; the v9 loopback runtime-response probe observed both response POSTs and fixed-heap allocation growth with zero denied allocations. The runtime API network send occurs after request construction. On the input side, invocation-body collection and JSON payload deserialization occur before the handler and without a scope; `bootstrap` then separately scopes conversion from `Value` to the typed worker request. Input parsing is outside the contract's worker-telemetry allocation scope, but still contributes to worker process memory. Do not generalize the response serialization result to all Lambda-runtime or network allocations.

## Query workload and telemetry callsites

DataFusion query execution, Arrow batches, result rows, S3 query-input transfer, and the underlying workload memory pool are outside the 16 MiB worker telemetry heap by design. The ownership test explicitly leaves result-row payload pointers outside the fixed heap while selected telemetry diagnostics and DataFusion metrics are in it. This is an ownership split; it does not say the query workload is free or included in the 64 MiB telemetry envelope.

The v6 note about the legacy `event(name, Value)` API was limited to worker `src` callsites. This supplement checked vendored production callers too: there are six planner/analyzer event hooks and one spill-file identity hook. Each constructs its JSON value and invokes `event` inside `telemetry_allocations`; `event` then calls `metadata_ref`, which also enters an allocation scope. These known callsites do not show the caller-created-Value gap described for an arbitrary external caller.

## Admission meaning

No concrete source-level escape from the requested helper process caps or the inspected worker telemetry scopes was found in these paths. This finite source review does not prove every allocation site, AWS behavior, combined 64 MiB qualification, no-denial saturation behavior, or RSS. `BACKPRESSURE_TIMEOUT` remains a protocol pressure result and is not evidence of allocator denial.
