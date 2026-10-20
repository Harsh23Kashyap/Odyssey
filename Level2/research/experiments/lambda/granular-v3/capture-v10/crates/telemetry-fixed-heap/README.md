# telemetry-fixed-heap

An isolated allocator foundation. It creates one exact page-multiple anonymous
mapping and never grows it. Free-list headers, allocation headers, alignment
padding, the spin lock, and live/peak/denial counters live inside that mapping.
`FixedHeap::allocate` returns a fallible RAII handle; exhaustion returns an
error and never falls back to `System`. The optional `ScopedGlobalAlloc` routes
unscoped operations to `System`, routes scoped allocations to the fixed heap,
and identifies heap-owned pointers by address when they are freed or reallocated
after their allocation scope has ended.

The capacity is caller-configured and must be an exact page multiple. This crate
is not connected to the worker or exporter, does not establish a 15 MiB policy,
and does not show that native allocations bypassing Rust `GlobalAlloc` are
covered. It is not a process RSS or cgroup memory limit.

## Verification

Commands run from `capture-v10` on 2026-10-20:

```text
cargo generate-lockfile --manifest-path crates/telemetry-fixed-heap/Cargo.toml --offline
cargo fmt --manifest-path crates/telemetry-fixed-heap/Cargo.toml
cargo test --manifest-path crates/telemetry-fixed-heap/Cargo.toml --offline
cargo run --manifest-path crates/telemetry-fixed-heap/Cargo.toml --offline --bin heap_qualify -- --run
```

Result: 9 unit tests and 1 compile-fail doctest passed. Coverage includes exact
page-capacity checks, metadata-footprint accounting, high alignment, charged
versus requested bytes, zero-initialized safe handles, fragmented free
coalescing, failed growth preserving the old allocation, in-place shrinking,
concurrent use, cross-thread free, scoped no-fallback behavior, and freeing
scoped allocations after scope exit.

The standalone qualification binary uses this crate as its process
`#[global_allocator]`, but it runs only when invoked explicitly with `--run`.
It checks an unscoped `System` baseline, scoped `Vec`/`Box`/`String` allocation,
cross-thread free after scope exit, an allocation performed during
`ScopedFuture::poll`, a direct fallible `GlobalAlloc` exhaustion probe, and
eight rounds that fill the arena with 8 KiB blocks, check payload sentinels,
receive null on exhaustion, free every block, and verify zero live bytes before
repeating. No formatting or infallible allocation occurs while the heap is
full. Its successful local output on 2026-10-20 reported an 8,388,608-byte cap,
56 bytes of fixed in-map metadata, 8,323,072 requested peak bytes, 8,388,104
charged peak bytes (999 permille of cap), 1,016 blocks in each round, zero
requested and charged live bytes at exit, and nine denied allocations. All
behavior checks passed. `/proc/self/status` was unavailable on that host, so
the optional VmSize observation was `null`.

This is a local allocator qualification only. The binary does not exercise
worker/exporter production paths, establish an AWS or Linux deployment result,
measure RSS/cgroup usage, or cover native allocations that bypass Rust
`GlobalAlloc`.
