# Current worker telemetry allocation ownership review

**Status:** finite current-binary source review; no concrete worker telemetry heap escape found; **not 64 MiB qualification or admission**.

- Source freeze: `a1af4df572783506fd95a7d48b71e75a13323ceb65e6367da03a231ee145b415`.
- Canonical build manifest: `950ed73a67a2868a5a117549507c79e8f9819b4626f7e8482b6b7176de7c3422` (x86_64, `BUILT_NOT_DEPLOYED`).
- Worker binary SHA-256: `629b8f2bd9dbdffbae47bee08cff3ecf58c4e8f1f3f180575e6820aa579eda21`; helper binary SHA-256: `09d5c286f7fddb13562171bb9d8b6817c88bf828219757751a24097d059e1a5d`; package SHA-256: `cb9316bc68704216cd2901c9033dc98d8f1392ecfda07655a89d3cad4bb0436c`.
- Allocation contract: `lambda-granular-v3-remote-helper-telemetry-allocation-v1`. The configured 64 MiB envelope consists of a 16 MiB worker fixed heap and a 40 MiB helper `RLIMIT_AS` cap, leaving 8 MiB unassigned. The 4 MiB producer arena is nested in the worker heap; the helper's 31 MiB Rust heap cap and shared ring mapping are nested in helper address space. The contract is **not** a physical RSS cap.

## Reviewed worker flow

The frozen config uses `telemetry_api` and requires an external extension. Bootstrap installs and initializes `ScopedGlobalAlloc` for a 16 MiB worker heap. Telemetry diagnostics are built in synchronous scopes across request/config setup, trace producer creation, plan and metric snapshots, input verification, auxiliary/output diagnostics, telemetry artifact serialization/IPC, cleanup, trace finalization, observation/completion construction, and response assembly. The scope starts after query cleanup awaits and continues through synchronous final assembly. Borrowed trace metadata/node registry operations enter scopes internally; event records use fixed-width ring storage. The external extension's chunk server is helper-owned in this configuration.

DataFusion planning/execution, Arrow batches, result materialization and compatibility rows, S3 input transfer, and encoded output buffers remain workload allocations outside telemetry scopes by design. Native DataFusion metric allocation/snapshot paths were separately covered by the freeze-bound current-v4 source review and its focused ownership test.

## Limits and exclusions

The Lambda runtime has already deserialized the event into `LambdaEvent<Value>` before the worker callback; typed request parsing is scoped after that. The runtime serializes/transports the returned response after the handler future, and the worker marks this as `NOT_INSTRUMENTED_OUTSIDE_HANDLER`. These runtime boundaries are not attributed to the worker fixed heap in this review. The worker scopes are synchronous and thread-local; query/runtime async execution is not wrapped wholesale. Native allocation and RSS conclusions do not follow from Rust GlobalAlloc ownership.

The process sampler at `evidence/qualification/memory-probe/candidate-helper-retest-x86-v3/candidate_process_sampler.py` (SHA-256 `e9f1295cf3405f5c2097828de1a019884e665b094bcd14eac986e35ba4789e64`) observes the helper process through `/proc`, maps and cgroup counters. It is not a worker allocator measurement. Helper SDK/TLS/runtime/native allocations belong to the helper's 40 MiB address-space boundary, not the worker 16 MiB heap.

This report is bounded to the reviewed frozen binary and listed source ranges. It does not prove every dependency/runtime telemetry allocation is scoped, establish a physical RSS cap, qualify the combined 64 MiB contract, or promote readiness/admission. Exact source hashes and ranges are recorded in `ownership-review.json`.
