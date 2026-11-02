//! Fixed-capacity byte arena for telemetry-owned payload storage.
//!
//! This is the foundation for the strict telemetry allocation boundary. It
//! deliberately exposes no growable collection API: all bytes must be admitted
//! before a caller writes them, and exhaustion is a typed, allocation-free
//! error. The arena does not make ordinary `String`, `Vec`, serde, or SDK
//! allocations bounded; those call sites must be migrated before the campaign
//! can claim the complete 64 MiB policy.

use std::{
    alloc::{alloc_zeroed, dealloc, Layout},
    marker::PhantomData,
    ptr::NonNull,
    sync::atomic::{AtomicUsize, Ordering},
    sync::Arc,
};

pub const APPROVED_ARENA_BYTES: usize = 64 * 1024 * 1024;
const ARENA_METADATA_RESERVE_BYTES: usize = 4096;
const FAILED_BIT: usize = 1usize << (usize::BITS - 1);
const CURSOR_MASK: usize = !FAILED_BIT;

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum ArenaError {
    InvalidCapacity,
    InvalidAlignment,
    ZeroSizedAllocation,
    Exhausted,
}

/// One fixed backing allocation with a lock-free monotonic bump cursor.
///
/// `new` makes exactly one backing allocation of `capacity` bytes. Allocation
/// requests are rounded up for alignment and never grow that backing block.
/// Allocations live until the arena is dropped. `used_bytes` includes alignment
/// padding, making it a conservative accounting figure for payload storage.
#[derive(Debug)]
pub struct TelemetryArena {
    base: NonNull<u8>,
    layout: Layout,
    state: AtomicUsize,
}

/// Keeps the arena alive for an allocation stored by a long-lived component.
/// Only raw pointers are exposed; callers must establish synchronization and
/// disjoint access before dereferencing the block.
#[derive(Debug)]
pub struct ArenaBlock {
    arena: Arc<TelemetryArena>,
    ptr: NonNull<u8>,
    len: usize,
    _not_mutably_borrowed: PhantomData<*mut u8>,
}

unsafe impl Send for ArenaBlock {}
// ArenaBlock exposes immutable safe slices and exclusive `&mut` slices. Its
// raw mutable pointer accessor requires unsafe dereference by callers; shared
// blocks in MetadataMap are immutable after publication.
unsafe impl Sync for ArenaBlock {}

unsafe impl Send for TelemetryArena {}
unsafe impl Sync for TelemetryArena {}

impl TelemetryArena {
    pub fn approved() -> Result<Self, ArenaError> {
        Self::new(APPROVED_ARENA_BYTES - ARENA_METADATA_RESERVE_BYTES)
    }

    pub fn new(capacity: usize) -> Result<Self, ArenaError> {
        if capacity == 0 || capacity > APPROVED_ARENA_BYTES {
            return Err(ArenaError::InvalidCapacity);
        }
        let layout =
            Layout::from_size_align(capacity, 64).map_err(|_| ArenaError::InvalidCapacity)?;
        // SAFETY: `layout` is nonzero and valid. The pointer is checked before
        // constructing the arena, and deallocated with the identical layout.
        // Zero initialization makes the entire returned byte range valid for
        // `&mut [u8]`, including bytes not yet written by a caller.
        let base = NonNull::new(unsafe { alloc_zeroed(layout) }).ok_or(ArenaError::Exhausted)?;
        Ok(Self {
            base,
            layout,
            state: AtomicUsize::new(0),
        })
    }

    pub fn capacity(&self) -> usize {
        self.layout.size()
    }

    pub fn used_bytes(&self) -> usize {
        self.state.load(Ordering::Acquire) & CURSOR_MASK
    }

    pub fn is_failed(&self) -> bool {
        self.state.load(Ordering::Acquire) & FAILED_BIT != 0
    }

    /// Reserve a uniquely owned mutable byte slice before writing telemetry.
    /// Failed requests permanently mark this arena as exhausted; callers must
    /// stop detailed capture and surface an incomplete-trace outcome.
    pub fn allocate(&self, size: usize, alignment: usize) -> Result<&mut [u8], ArenaError> {
        if size == 0 {
            self.mark_failed();
            return Err(ArenaError::ZeroSizedAllocation);
        }
        if self.is_failed() {
            return Err(ArenaError::Exhausted);
        }
        if !alignment.is_power_of_two() {
            self.mark_failed();
            return Err(ArenaError::InvalidAlignment);
        }
        let mut old = self.state.load(Ordering::Acquire);
        loop {
            if old & FAILED_BIT != 0 {
                return Err(ArenaError::Exhausted);
            }
            let cursor = old & CURSOR_MASK;
            let base = self.base.as_ptr() as usize;
            let aligned_address = base
                .checked_add(cursor)
                .and_then(|value| value.checked_add(alignment - 1))
                .map(|value| value & !(alignment - 1));
            let Some(start) = aligned_address.and_then(|address| address.checked_sub(base)) else {
                self.mark_failed();
                return Err(ArenaError::Exhausted);
            };
            let Some(end) = start.checked_add(size) else {
                self.mark_failed();
                return Err(ArenaError::Exhausted);
            };
            if end > self.capacity() {
                self.mark_failed();
                return Err(ArenaError::Exhausted);
            }
            match self
                .state
                .compare_exchange_weak(old, end, Ordering::AcqRel, Ordering::Acquire)
            {
                Ok(_) => {
                    // SAFETY: the successful CAS uniquely claims [start, end),
                    // which is within the backing allocation. Concurrent calls
                    // can only claim disjoint ranges. The returned borrow is
                    // tied to `&self`, and the arena cannot be dropped while it
                    // is live.
                    let ptr = unsafe { self.base.as_ptr().add(start) };
                    return Ok(unsafe { std::slice::from_raw_parts_mut(ptr, size) });
                }
                Err(actual) => old = actual,
            }
        }
    }

    fn mark_failed(&self) {
        self.state.fetch_or(FAILED_BIT, Ordering::AcqRel);
    }

    pub fn allocate_block(
        self: &Arc<Self>,
        size: usize,
        alignment: usize,
    ) -> Result<ArenaBlock, ArenaError> {
        let bytes = self.allocate(size, alignment)?;
        let ptr = NonNull::new(bytes.as_mut_ptr()).ok_or(ArenaError::Exhausted)?;
        let len = bytes.len();
        Ok(ArenaBlock {
            arena: self.clone(),
            ptr,
            len,
            _not_mutably_borrowed: PhantomData,
        })
    }
}

impl ArenaBlock {
    pub fn len(&self) -> usize {
        self.len
    }

    pub fn is_empty(&self) -> bool {
        self.len == 0
    }

    pub fn as_mut_ptr(&self) -> *mut u8 {
        let _keep_arena_alive = &self.arena;
        self.ptr.as_ptr()
    }

    /// Borrow the initialized bytes retained by this arena allocation.
    pub fn as_slice(&self) -> &[u8] {
        // SAFETY: arena allocations are zero-initialized and the block remains
        // alive through `self.arena`. Mutation requires unsafe pointer access.
        unsafe { std::slice::from_raw_parts(self.ptr.as_ptr(), self.len) }
    }

    /// Mutably borrow this allocation for one bounded write.
    pub fn as_mut_slice(&mut self) -> &mut [u8] {
        // SAFETY: the exclusive borrow of this non-Clone block is the only
        // safe mutable access path; the arena allocation is initialized.
        unsafe { std::slice::from_raw_parts_mut(self.ptr.as_ptr(), self.len) }
    }
}

impl Drop for TelemetryArena {
    fn drop(&mut self) {
        // SAFETY: `base` was allocated with this exact layout in `new`.
        unsafe { dealloc(self.base.as_ptr(), self.layout) };
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::{sync::Mutex, thread};

    #[test]
    fn admits_only_within_fixed_capacity_and_fails_closed() {
        let arena = TelemetryArena::new(64).unwrap();
        let first = arena.allocate(48, 8).unwrap();
        assert!(first.iter().all(|byte| *byte == 0));
        first.fill(0xA5);
        assert_eq!(arena.used_bytes(), 48);
        assert_eq!(arena.allocate(17, 1).unwrap_err(), ArenaError::Exhausted);
        assert!(arena.is_failed());
        assert_eq!(arena.used_bytes(), 48);
    }

    #[test]
    fn zero_sized_allocations_are_rejected_and_failure_is_sticky() {
        let arena = TelemetryArena::new(64).unwrap();
        assert_eq!(
            arena.allocate(0, 1).unwrap_err(),
            ArenaError::ZeroSizedAllocation
        );
        assert!(arena.is_failed());
        assert_eq!(arena.allocate(1, 1).unwrap_err(), ArenaError::Exhausted);
        assert_eq!(arena.used_bytes(), 0);
    }

    #[test]
    fn failed_reservation_races_are_linearized_and_no_later_allocation_succeeds() {
        use std::sync::{Arc, Barrier};
        let arena = Arc::new(TelemetryArena::new(64).unwrap());
        let barrier = Arc::new(Barrier::new(9));
        thread::scope(|scope| {
            let arena_for_failer = arena.clone();
            let barrier_for_failer = barrier.clone();
            scope.spawn(move || {
                barrier_for_failer.wait();
                let _ = arena_for_failer.allocate(65, 1);
            });
            for _ in 0..8 {
                let arena_for_worker = arena.clone();
                let barrier_for_worker = barrier.clone();
                scope.spawn(move || {
                    barrier_for_worker.wait();
                    let _ = arena_for_worker.allocate(8, 1);
                });
            }
        });
        assert!(arena.is_failed());
        let committed_at_failure = arena.used_bytes();
        assert!(committed_at_failure <= 64);
        assert_eq!(arena.allocate(1, 1).unwrap_err(), ArenaError::Exhausted);
        assert_eq!(arena.used_bytes(), committed_at_failure);
    }

    #[test]
    fn aligns_each_admitted_slice() {
        let arena = TelemetryArena::new(128).unwrap();
        let _prefix = arena.allocate(3, 1).unwrap();
        let aligned = arena.allocate(16, 16).unwrap();
        assert_eq!((aligned.as_ptr() as usize) % 16, 0);
        assert_eq!(arena.used_bytes(), 32);
    }

    #[test]
    fn concurrent_allocations_are_disjoint_and_never_exceed_capacity() {
        const THREADS: usize = 8;
        const EACH: usize = 32;
        const CAPACITY: usize = THREADS * EACH;
        let arena = TelemetryArena::new(CAPACITY).unwrap();
        let addresses = Mutex::new(Vec::new());
        thread::scope(|scope| {
            for _ in 0..THREADS {
                let addresses = &addresses;
                let arena = &arena;
                scope.spawn(move || {
                    let bytes = arena.allocate(EACH, 1).unwrap();
                    addresses.lock().unwrap().push(bytes.as_ptr() as usize);
                });
            }
        });
        let mut ranges = addresses
            .into_inner()
            .unwrap()
            .into_iter()
            .map(|start| (start, start + EACH))
            .collect::<Vec<_>>();
        ranges.sort_unstable();
        assert_eq!(ranges.len(), THREADS);
        assert!(ranges.windows(2).all(|pair| pair[0].1 <= pair[1].0));
        assert_eq!(arena.used_bytes(), CAPACITY);
        assert!(arena.allocate(1, 1).is_err());
    }
}
