//! Worker telemetry allocation scopes for the installed fixed-mapping allocator.
//!
//! This routes Rust allocations in explicit synchronous telemetry regions into
//! the worker heap. It does not scope query execution, native malloc/mmap,
//! spawned tasks, or arbitrary SDK/runtime work. The helper process has a
//! separate address-space limit. Those boundaries still require joint
//! qualification before a combined 64 MiB claim is valid.

pub use telemetry_fixed_heap::{AllocationScope, ScopedFuture, ScopedGlobalAlloc};

/// Initial integration capacity, subject to saturation and full qualification.
/// This is one mapping, not an additional allowance for every invocation.
pub const WORKER_TELEMETRY_HEAP_BYTES: usize = 16 * 1024 * 1024;

/// Run a synchronous telemetry operation with allocation ownership retained
/// until its objects are freed, including after this scope exits. This only
/// enforces a heap boundary in executables that install and initialize
/// `ScopedGlobalAlloc`; library tests using System do not prove enforcement.
pub fn with_scope<T>(operation: impl FnOnce() -> T) -> T {
    let _scope = AllocationScope::enter();
    operation()
}
