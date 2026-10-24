# Telemetry allocation ownership review: bounded drain v1

**Status:** `SOURCE_SCOPE_REVIEW_CURRENT_FREEZE_NOT_QUALIFICATION`  
**Source freeze SHA-256:** `a1e6b5b1be3556b473d8ab41e8d658ef2fc79d39b7fc33c7b9719c7b38f5fac1`  
**Build manifest SHA-256:** `b994bc8910adb65464bffa6423f941521fa26aafcc7bfd4cdccff79761b928da`  
**Worker package SHA-256:** `360f1aab8c5c88406e13edb7bd87c86c6355a971fa72f96fef401cfff9c2f687`  
**Telemetry layer SHA-256:** `28ceb340f805bd893bb45d17f8e447d33bdafa2c9b1bce12e44a4f0532b17201`  
**Architecture:** `x86_64`

This evidence-only review is bound to the current frozen source and build. It does not modify the canonical allocation qualification receipt and does not qualify the package for readiness or deployment. The inspected current source files match their archived freeze hashes. No tests, build, VM run, or cloud action was performed for this review.

## What the source bounds

- The worker installs and initializes a 16 MiB scoped fixed heap before runtime entry. The 4 MiB remote producer arena is created inside that scope, so its backing allocation is nested in the worker heap. Scoped heap exhaustion has no `System` fallback.
- The helper creates a 12 MiB telemetry arena. The bounded remote-drain FIFO reserves 16,384 × 176-byte records, or 2,883,584 bytes (2.75 MiB), from that same arena. Its allocation failure propagates before writer startup. The existing 8 MiB chunk staging and bounded indexes share the arena.
- The external helper installs the 31 MiB Rust `GlobalAlloc` cap and sets/reads back a 40 MiB `RLIMIT_AS` before entering its runtime. The new drain actor requests a 512 KiB stack. That stack is outside the Rust allocation counter but inside helper `RLIMIT_AS`. These limits are nested; neither asserts an RSS cap.
- The drain path uses fixed-size records and bounded queue slots. Its failure, cancellation, deadline, abandoned-reservation, panic, and drain-completion paths are reflected in incomplete/failure state.

## Remaining ownership qualifications

- The prior scope clarification explicitly keeps DataFusion query workload allocations, Lambda input-body parsing, and runtime network transport outside the worker telemetry heap. `AllocationScope` is thread-local and `!Send`; `ScopedFuture` scopes each poll. The new drain queue is helper-side and does not add a worker async allocation path. This review does not expand the approved claim to whole-worker-process allocations.
- The approved accounting contract charges the shared physical `MAP_SHARED` backing once to the helper address-space ceiling within the 56 MiB additive envelope, leaving 8 MiB unassigned. Each process has a virtual mapping, but the physical shared backing is not duplicated. The worker 16 MiB heap is scoped telemetry allocation enforcement, not a whole-process address-space limit. This is the established policy interpretation and is not a new drain-queue escape.
- The helper Rust counter does not include native allocator calls, direct `mmap`, thread stacks, allocator fragmentation, or RSS. `RLIMIT_AS` limits address-space growth, but this source review does not measure all SDK/TLS/runtime/native paths under pressure.
- Lambda response construction and JSON serialization have scoped runtime paths, but that source evidence does not cover every async transport/runtime allocation.
- A stale module comment says the fixed heap is not installed by the worker or exporter; the current bootstrap does install it. This is documentation-only.

## Qualification state

The historical canonical receipt defines a finite 56 MiB additive enforcement envelope, charging the shared ring once to helper address space and leaving 8 MiB unassigned; it does not claim RSS, synchronized whole-process memory, full-cap saturation, or main-campaign admission. Its source/build/package identities predate the current binaries, so it cannot qualify this build. The current paired Q3/Q9 archive audit is functional/archive evidence only. Fresh pinned-x86 pressure/runtime evidence must still bind to the current freeze, build manifest, package, layer, architecture, protocol and limits; exercise simultaneous producer/helper pressure and incomplete-on-failure behavior; and include the requested SDK/TLS/runtime/native helper observations within the existing contract. No new RSS or whole-worker-process requirement is inferred here.

Machine-readable details and exact inspected source hashes are in [source-ownership-review.json](source-ownership-review.json).
