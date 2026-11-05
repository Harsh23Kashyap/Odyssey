//! A fixed-size, mmap-backed heap for bounded telemetry allocations.
//!
//! The mapping never grows. Allocations and free-list metadata live in the
//! mapping itself; allocation failure is reported without falling back to
//! `System`. This crate is a foundation only and is not installed by the
//! worker or exporter in this repository.

use std::{
    alloc::{GlobalAlloc, Layout, System},
    cell::Cell,
    future::Future,
    marker::PhantomData,
    mem::{align_of, size_of},
    ops::{Deref, DerefMut},
    pin::Pin,
    ptr::{self, NonNull},
    rc::Rc,
    sync::{
        atomic::{AtomicBool, Ordering},
        OnceLock,
    },
    task::{Context, Poll},
};

const NONE: usize = usize::MAX;
const FREE: u32 = 0x4652_4545;
const USED: u32 = 0x5553_4544;
const ALLOCATION_MAGIC: u64 = 0x5445_4C45_4845_4150;

#[repr(C)]
#[derive(Clone, Copy)]
struct BlockHeader {
    span: usize,
    previous_free: usize,
    next_free: usize,
    state: u32,
    _reserved: u32,
}

#[repr(C)]
#[derive(Clone, Copy)]
struct AllocationHeader {
    magic: u64,
    block_offset: usize,
    requested: usize,
    charged: usize,
}

const BLOCK_HEADER_BYTES: usize = size_of::<BlockHeader>();
const ALLOCATION_HEADER_BYTES: usize = size_of::<AllocationHeader>();
const BLOCK_ALIGN: usize = align_of::<BlockHeader>();
const MIN_BLOCK_SPAN: usize = BLOCK_HEADER_BYTES + ALLOCATION_HEADER_BYTES + BLOCK_ALIGN;

#[repr(C)]
struct HeapMeta {
    free_head: usize,
    requested_live: usize,
    requested_peak: usize,
    charged_live: usize,
    charged_peak: usize,
    denied: usize,
}

const fn align_up_const(value: usize, alignment: usize) -> usize {
    (value + alignment - 1) & !(alignment - 1)
}
const META_OFFSET: usize = align_up_const(size_of::<AtomicBool>(), align_of::<HeapMeta>());
const BLOCKS_OFFSET: usize = align_up_const(META_OFFSET + size_of::<HeapMeta>(), BLOCK_ALIGN);

#[derive(Debug, Clone, Copy, Eq, PartialEq)]
pub enum HeapError {
    InvalidCapacity,
    MappingFailed,
    InvalidLayout,
    Exhausted,
    CorruptHeap,
    AlreadyInitialized,
}

impl std::fmt::Display for HeapError {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.write_str(match self {
            Self::InvalidCapacity => "heap capacity must be a page-multiple and hold metadata",
            Self::MappingFailed => "fixed heap mapping failed",
            Self::InvalidLayout => "invalid allocation size or alignment",
            Self::Exhausted => "fixed heap exhausted",
            Self::CorruptHeap => "fixed heap metadata is corrupt",
            Self::AlreadyInitialized => "fixed heap is already initialized",
        })
    }
}

impl std::error::Error for HeapError {}

#[derive(Clone, Copy, Debug, Default, Eq, PartialEq)]
pub struct HeapSnapshot {
    pub capacity_bytes: usize,
    pub fixed_metadata_bytes: usize,
    pub allocatable_bytes: usize,
    pub requested_live_bytes: usize,
    pub requested_peak_bytes: usize,
    pub charged_live_bytes: usize,
    pub charged_peak_bytes: usize,
    pub denied_allocations: usize,
}

/// Owns one exact, page-multiple virtual mapping. All heap metadata resides in
/// the mapping. A handle borrows the heap, preventing unmapping while live.
pub struct FixedHeap {
    base: NonNull<u8>,
    capacity: usize,
}

struct HeapLock<'a>(&'a AtomicBool);

impl Drop for HeapLock<'_> {
    fn drop(&mut self) {
        self.0.store(false, Ordering::Release);
    }
}

unsafe impl Send for FixedHeap {}
unsafe impl Sync for FixedHeap {}

impl FixedHeap {
    #[cfg(unix)]
    pub fn new(capacity_bytes: usize) -> Result<Self, HeapError> {
        let page = unsafe { libc::sysconf(libc::_SC_PAGESIZE) };
        if page <= 0 {
            return Err(HeapError::InvalidCapacity);
        }
        let page = page as usize;
        if capacity_bytes < BLOCKS_OFFSET + MIN_BLOCK_SPAN
            || capacity_bytes > isize::MAX as usize
            || capacity_bytes % page != 0
            || capacity_bytes % BLOCK_ALIGN != 0
        {
            return Err(HeapError::InvalidCapacity);
        }
        let flags = libc::MAP_PRIVATE | libc::MAP_ANON;
        let raw = unsafe {
            libc::mmap(
                ptr::null_mut(),
                capacity_bytes,
                libc::PROT_READ | libc::PROT_WRITE,
                flags,
                -1,
                0,
            )
        };
        if raw == libc::MAP_FAILED {
            return Err(HeapError::MappingFailed);
        }
        let Some(base) = NonNull::new(raw.cast::<u8>()) else {
            // A successful mapping at address zero is unusual but valid on
            // some configurations. Release it before reporting that this
            // allocator cannot represent its base with NonNull.
            unsafe {
                let _ = libc::munmap(raw, capacity_bytes);
            }
            return Err(HeapError::MappingFailed);
        };
        let heap = Self {
            base,
            capacity: capacity_bytes,
        };
        unsafe {
            heap.base
                .as_ptr()
                .cast::<AtomicBool>()
                .write(AtomicBool::new(false));
            heap.meta_mut().write(HeapMeta {
                free_head: BLOCKS_OFFSET,
                requested_live: 0,
                requested_peak: 0,
                charged_live: 0,
                charged_peak: 0,
                denied: 0,
            });
            heap.header_mut(BLOCKS_OFFSET).write(BlockHeader {
                span: capacity_bytes - BLOCKS_OFFSET,
                previous_free: NONE,
                next_free: NONE,
                state: FREE,
                _reserved: 0,
            });
        }
        Ok(heap)
    }

    #[cfg(not(unix))]
    pub fn new(_: usize) -> Result<Self, HeapError> {
        Err(HeapError::MappingFailed)
    }

    pub fn capacity(&self) -> usize {
        self.capacity
    }

    pub fn snapshot(&self) -> HeapSnapshot {
        let _guard = self.lock();
        let state = self.meta();
        HeapSnapshot {
            capacity_bytes: self.capacity,
            fixed_metadata_bytes: BLOCKS_OFFSET,
            allocatable_bytes: self.capacity - BLOCKS_OFFSET,
            requested_live_bytes: state.requested_live,
            requested_peak_bytes: state.requested_peak,
            charged_live_bytes: state.charged_live,
            charged_peak_bytes: state.charged_peak,
            denied_allocations: state.denied,
        }
    }

    pub fn allocate(&self, size: usize, alignment: usize) -> Result<Allocation<'_>, HeapError> {
        let ptr = self.allocate_raw(size, alignment)?;
        // The safe handle exposes a byte slice immediately. Initialize it
        // before constructing that handle; raw GlobalAlloc allocations remain
        // intentionally uninitialized per the allocator contract.
        unsafe { ptr::write_bytes(ptr.as_ptr(), 0, size) };
        Ok(Allocation {
            heap: self,
            ptr,
            size,
            alignment,
        })
    }

    fn base_addr(&self) -> usize {
        self.base.as_ptr() as usize
    }

    fn lock(&self) -> HeapLock<'_> {
        let lock = unsafe { &*self.base.as_ptr().cast::<AtomicBool>() };
        while lock
            .compare_exchange_weak(false, true, Ordering::Acquire, Ordering::Relaxed)
            .is_err()
        {
            std::hint::spin_loop();
        }
        HeapLock(lock)
    }

    fn meta(&self) -> &HeapMeta {
        unsafe { &*self.base.as_ptr().add(META_OFFSET).cast::<HeapMeta>() }
    }

    unsafe fn meta_mut(&self) -> *mut HeapMeta {
        self.base.as_ptr().add(META_OFFSET).cast::<HeapMeta>()
    }

    fn header(&self, offset: usize) -> &BlockHeader {
        unsafe { &*self.base.as_ptr().add(offset).cast::<BlockHeader>() }
    }

    unsafe fn header_mut(&self, offset: usize) -> *mut BlockHeader {
        unsafe { self.base.as_ptr().add(offset).cast::<BlockHeader>() }
    }

    fn owns(&self, pointer: *const u8) -> bool {
        let pointer = pointer as usize;
        pointer >= self.base_addr() && pointer < self.base_addr().saturating_add(self.capacity)
    }

    fn allocate_raw(&self, size: usize, alignment: usize) -> Result<NonNull<u8>, HeapError> {
        if size == 0 || !alignment.is_power_of_two() {
            self.record_denied();
            return Err(HeapError::InvalidLayout);
        }
        let _guard = self.lock();
        let state = unsafe { &mut *self.meta_mut() };
        let mut current = state.free_head;
        while current != NONE {
            if current < BLOCKS_OFFSET || current % BLOCK_ALIGN != 0 || current >= self.capacity {
                return deny(state, HeapError::CorruptHeap);
            }
            let header = *self.header(current);
            if header.state != FREE || header.span < MIN_BLOCK_SPAN {
                return deny(state, HeapError::CorruptHeap);
            }
            let Some(block_end) = current.checked_add(header.span) else {
                return deny(state, HeapError::CorruptHeap);
            };
            if block_end > self.capacity {
                return deny(state, HeapError::CorruptHeap);
            }
            let minimum_payload = current
                .checked_add(BLOCK_HEADER_BYTES)
                .and_then(|n| n.checked_add(ALLOCATION_HEADER_BYTES));
            let Some(minimum_payload) = minimum_payload else {
                return deny(state, HeapError::InvalidLayout);
            };
            let Some(absolute_min) = self.base_addr().checked_add(minimum_payload) else {
                return deny(state, HeapError::InvalidLayout);
            };
            let Some(aligned_absolute) = align_up(absolute_min, alignment) else {
                return deny(state, HeapError::InvalidLayout);
            };
            let Some(payload_offset) = aligned_absolute.checked_sub(self.base_addr()) else {
                return deny(state, HeapError::InvalidLayout);
            };
            let Some(raw_end) = payload_offset.checked_add(size) else {
                return deny(state, HeapError::InvalidLayout);
            };
            let Some(needed_end) = align_up(raw_end, BLOCK_ALIGN) else {
                return deny(state, HeapError::InvalidLayout);
            };
            if needed_end > block_end {
                current = header.next_free;
                continue;
            }
            let mut used_span = needed_end - current;
            let remainder = header.span - used_span;
            if remainder < MIN_BLOCK_SPAN {
                used_span = header.span;
            }
            remove_free(state, self, current, header);
            if used_span < header.span {
                let split = current + used_span;
                unsafe {
                    self.header_mut(split).write(BlockHeader {
                        span: header.span - used_span,
                        previous_free: NONE,
                        next_free: NONE,
                        state: FREE,
                        _reserved: 0,
                    });
                }
                insert_free(state, self, split)?;
            }
            unsafe {
                self.header_mut(current).write(BlockHeader {
                    span: used_span,
                    previous_free: NONE,
                    next_free: NONE,
                    state: USED,
                    _reserved: 0,
                });
                let allocation_header = self
                    .base
                    .as_ptr()
                    .add(payload_offset - ALLOCATION_HEADER_BYTES)
                    .cast::<AllocationHeader>();
                allocation_header.write_unaligned(AllocationHeader {
                    magic: ALLOCATION_MAGIC,
                    block_offset: current,
                    requested: size,
                    charged: used_span,
                });
            }
            state.requested_live = state
                .requested_live
                .checked_add(size)
                .ok_or(HeapError::CorruptHeap)?;
            state.requested_peak = state.requested_peak.max(state.requested_live);
            state.charged_live = state
                .charged_live
                .checked_add(used_span)
                .ok_or(HeapError::CorruptHeap)?;
            state.charged_peak = state.charged_peak.max(state.charged_live);
            return NonNull::new(unsafe { self.base.as_ptr().add(payload_offset) })
                .ok_or(HeapError::CorruptHeap);
        }
        state.denied = state.denied.saturating_add(1);
        Err(HeapError::Exhausted)
    }

    fn record_denied(&self) {
        let _guard = self.lock();
        let state = unsafe { &mut *self.meta_mut() };
        state.denied = state.denied.saturating_add(1);
    }

    fn allocation_header(&self, pointer: *mut u8) -> Result<AllocationHeader, HeapError> {
        if !self.owns(pointer) || (pointer as usize) < self.base_addr() + ALLOCATION_HEADER_BYTES {
            return Err(HeapError::CorruptHeap);
        }
        let header_ptr = unsafe {
            pointer
                .sub(ALLOCATION_HEADER_BYTES)
                .cast::<AllocationHeader>()
        };
        let header = unsafe { header_ptr.read_unaligned() };
        let Some(block_end) = header.block_offset.checked_add(header.charged) else {
            return Err(HeapError::CorruptHeap);
        };
        let Some(payload_end) = (pointer as usize)
            .checked_sub(self.base_addr())
            .and_then(|offset| offset.checked_add(header.requested))
        else {
            return Err(HeapError::CorruptHeap);
        };
        if header.magic != ALLOCATION_MAGIC
            || header.charged < MIN_BLOCK_SPAN
            || block_end > self.capacity
            || header.block_offset < BLOCKS_OFFSET
            || header.block_offset % BLOCK_ALIGN != 0
            || header.block_offset + BLOCK_HEADER_BYTES + ALLOCATION_HEADER_BYTES
                > (pointer as usize).saturating_sub(self.base_addr())
            || payload_end > block_end
        {
            return Err(HeapError::CorruptHeap);
        }
        Ok(header)
    }

    fn free_raw(&self, pointer: *mut u8, expected_size: Option<usize>) -> Result<(), HeapError> {
        let allocation = self.allocation_header(pointer)?;
        if expected_size.is_some_and(|size| size != allocation.requested) {
            return Err(HeapError::CorruptHeap);
        }
        let _guard = self.lock();
        let state = unsafe { &mut *self.meta_mut() };
        let block = *self.header(allocation.block_offset);
        if block.state != USED || block.span != allocation.charged {
            state.denied = state.denied.saturating_add(1);
            return Err(HeapError::CorruptHeap);
        }
        state.requested_live = state.requested_live.saturating_sub(allocation.requested);
        state.charged_live = state.charged_live.saturating_sub(allocation.charged);
        unsafe {
            pointer
                .sub(ALLOCATION_HEADER_BYTES)
                .cast::<AllocationHeader>()
                .write_unaligned(AllocationHeader {
                    magic: 0,
                    ..allocation
                });
            self.header_mut(allocation.block_offset).write(BlockHeader {
                span: allocation.charged,
                previous_free: NONE,
                next_free: NONE,
                state: FREE,
                _reserved: 0,
            });
        }
        insert_free(state, self, allocation.block_offset)?;
        Ok(())
    }

    fn reallocate_raw(
        &self,
        pointer: *mut u8,
        new_size: usize,
        alignment: usize,
    ) -> Result<NonNull<u8>, HeapError> {
        if new_size == 0 {
            self.record_denied();
            return Err(HeapError::InvalidLayout);
        }
        let old = self.allocation_header(pointer)?;
        if new_size == old.requested {
            return NonNull::new(pointer).ok_or(HeapError::CorruptHeap);
        }
        if new_size < old.requested {
            self.shrink_raw(pointer, old, new_size)?;
            return NonNull::new(pointer).ok_or(HeapError::CorruptHeap);
        }
        let replacement = self.allocate_raw(new_size, alignment)?;
        unsafe {
            ptr::copy_nonoverlapping(pointer, replacement.as_ptr(), old.requested.min(new_size));
        }
        if let Err(error) = self.free_raw(pointer, Some(old.requested)) {
            let _ = self.free_raw(replacement.as_ptr(), Some(new_size));
            return Err(error);
        }
        Ok(replacement)
    }

    fn shrink_raw(
        &self,
        pointer: *mut u8,
        allocation: AllocationHeader,
        new_size: usize,
    ) -> Result<(), HeapError> {
        let _guard = self.lock();
        let state = unsafe { &mut *self.meta_mut() };
        let block = *self.header(allocation.block_offset);
        if block.state != USED || block.span != allocation.charged {
            state.denied = state.denied.saturating_add(1);
            return Err(HeapError::CorruptHeap);
        }
        let payload_offset = (pointer as usize)
            .checked_sub(self.base_addr())
            .ok_or(HeapError::CorruptHeap)?;
        let new_end = align_up(
            payload_offset
                .checked_add(new_size)
                .ok_or(HeapError::InvalidLayout)?,
            BLOCK_ALIGN,
        )
        .ok_or(HeapError::InvalidLayout)?;
        let new_span = new_end
            .checked_sub(allocation.block_offset)
            .ok_or(HeapError::CorruptHeap)?;
        let remainder = allocation.charged.saturating_sub(new_span);
        let retained_span = if remainder >= MIN_BLOCK_SPAN {
            new_span
        } else {
            allocation.charged
        };
        state.requested_live = state
            .requested_live
            .saturating_sub(allocation.requested - new_size);
        state.charged_live = state
            .charged_live
            .saturating_sub(allocation.charged - retained_span);
        unsafe {
            self.base
                .as_ptr()
                .add(payload_offset - ALLOCATION_HEADER_BYTES)
                .cast::<AllocationHeader>()
                .write_unaligned(AllocationHeader {
                    requested: new_size,
                    charged: retained_span,
                    ..allocation
                });
            (*self.header_mut(allocation.block_offset)).span = retained_span;
        }
        if retained_span < allocation.charged {
            let tail_offset = allocation.block_offset + retained_span;
            unsafe {
                self.header_mut(tail_offset).write(BlockHeader {
                    span: allocation.charged - retained_span,
                    previous_free: NONE,
                    next_free: NONE,
                    state: FREE,
                    _reserved: 0,
                });
            }
            insert_free(state, self, tail_offset)?;
        }
        Ok(())
    }
}

impl Drop for FixedHeap {
    fn drop(&mut self) {
        #[cfg(unix)]
        unsafe {
            let _ = libc::munmap(self.base.as_ptr().cast(), self.capacity);
        }
    }
}

/// Unique mutable allocation handle. Drop returns its whole charged block to
/// the coalescing free list. The requested slice is exactly `size` bytes.
pub struct Allocation<'a> {
    heap: &'a FixedHeap,
    ptr: NonNull<u8>,
    size: usize,
    alignment: usize,
}

unsafe impl Send for Allocation<'_> {}

impl Allocation<'_> {
    pub fn charged_bytes(&self) -> usize {
        self.heap
            .allocation_header(self.ptr.as_ptr())
            .map(|header| header.charged)
            .unwrap_or(0)
    }

    pub fn reallocate(&mut self, new_size: usize) -> Result<(), HeapError> {
        let old_size = self.size;
        let next = self
            .heap
            .reallocate_raw(self.ptr.as_ptr(), new_size, self.alignment)?;
        if new_size > old_size {
            // Only the RAII API promises initialized bytes. The raw allocator
            // adapter retains GlobalAlloc's uninitialized growth semantics.
            unsafe {
                ptr::write_bytes(next.as_ptr().add(old_size), 0, new_size - old_size);
            }
        }
        self.ptr = next;
        self.size = new_size;
        Ok(())
    }
}

impl Deref for Allocation<'_> {
    type Target = [u8];
    fn deref(&self) -> &Self::Target {
        unsafe { std::slice::from_raw_parts(self.ptr.as_ptr(), self.size) }
    }
}

impl DerefMut for Allocation<'_> {
    fn deref_mut(&mut self) -> &mut Self::Target {
        unsafe { std::slice::from_raw_parts_mut(self.ptr.as_ptr(), self.size) }
    }
}

impl Drop for Allocation<'_> {
    fn drop(&mut self) {
        let _ = self.heap.free_raw(self.ptr.as_ptr(), Some(self.size));
    }
}

fn align_up(value: usize, alignment: usize) -> Option<usize> {
    value
        .checked_add(alignment - 1)
        .map(|n| n & !(alignment - 1))
}

fn deny<T>(state: &mut HeapMeta, error: HeapError) -> Result<T, HeapError> {
    state.denied = state.denied.saturating_add(1);
    Err(error)
}

fn remove_free(state: &mut HeapMeta, heap: &FixedHeap, offset: usize, header: BlockHeader) {
    if header.previous_free == NONE {
        state.free_head = header.next_free;
    } else {
        unsafe { (*heap.header_mut(header.previous_free)).next_free = header.next_free };
    }
    if header.next_free != NONE {
        unsafe { (*heap.header_mut(header.next_free)).previous_free = header.previous_free };
    }
    unsafe {
        (*heap.header_mut(offset)).previous_free = NONE;
        (*heap.header_mut(offset)).next_free = NONE;
    }
}

fn insert_free(state: &mut HeapMeta, heap: &FixedHeap, offset: usize) -> Result<(), HeapError> {
    let mut next = state.free_head;
    let mut previous = NONE;
    while next != NONE && next < offset {
        previous = next;
        next = heap.header(next).next_free;
    }
    let mut header = *heap.header(offset);
    if header.state != FREE || header.span < MIN_BLOCK_SPAN {
        return Err(HeapError::CorruptHeap);
    }
    header.previous_free = previous;
    header.next_free = next;
    unsafe { heap.header_mut(offset).write(header) };
    if previous == NONE {
        state.free_head = offset;
    } else {
        unsafe { (*heap.header_mut(previous)).next_free = offset };
    }
    if next != NONE {
        unsafe { (*heap.header_mut(next)).previous_free = offset };
    }

    // Coalesce with the lower-address free neighbor, then the higher one.
    if previous != NONE {
        let previous_header = *heap.header(previous);
        if previous.checked_add(previous_header.span) == Some(offset) {
            let merged_span = previous_header
                .span
                .checked_add(header.span)
                .ok_or(HeapError::CorruptHeap)?;
            unsafe {
                (*heap.header_mut(previous)).span = merged_span;
                (*heap.header_mut(previous)).next_free = next;
                if next != NONE {
                    (*heap.header_mut(next)).previous_free = previous;
                }
            }
            unsafe { heap.header_mut(offset).write(BlockHeader::empty()) };
            header = *heap.header(previous);
            let _ = header;
            return coalesce_next(state, heap, previous);
        }
    }
    coalesce_next(state, heap, offset)
}

fn coalesce_next(state: &mut HeapMeta, heap: &FixedHeap, offset: usize) -> Result<(), HeapError> {
    let mut header = *heap.header(offset);
    let next = header.next_free;
    if next != NONE && offset.checked_add(header.span) == Some(next) {
        let next_header = *heap.header(next);
        if next_header.state != FREE {
            return Err(HeapError::CorruptHeap);
        }
        header.span = header
            .span
            .checked_add(next_header.span)
            .ok_or(HeapError::CorruptHeap)?;
        header.next_free = next_header.next_free;
        unsafe {
            heap.header_mut(offset).write(header);
            if header.next_free != NONE {
                (*heap.header_mut(header.next_free)).previous_free = offset;
            }
            heap.header_mut(next).write(BlockHeader::empty());
        }
        if state.free_head == next {
            state.free_head = offset;
        }
    }
    Ok(())
}

impl BlockHeader {
    fn empty() -> Self {
        Self {
            span: 0,
            previous_free: NONE,
            next_free: NONE,
            state: 0,
            _reserved: 0,
        }
    }
}

thread_local! {
    static TELEMETRY_SCOPE_DEPTH: Cell<u32> = const { Cell::new(0) };
}

/// Scope allocations on the current thread. This guard is !Send, so its TLS
/// depth cannot be transferred to a different executor thread.
///
/// ```compile_fail
/// use telemetry_fixed_heap::AllocationScope;
/// fn assert_send<T: Send>() {}
/// assert_send::<AllocationScope>();
/// ```
pub struct AllocationScope {
    _not_send: PhantomData<Rc<()>>,
}

impl AllocationScope {
    pub fn enter() -> Self {
        TELEMETRY_SCOPE_DEPTH.with(|depth| depth.set(depth.get().saturating_add(1)));
        Self {
            _not_send: PhantomData,
        }
    }
}

impl Drop for AllocationScope {
    fn drop(&mut self) {
        let _ = TELEMETRY_SCOPE_DEPTH.try_with(|depth| depth.set(depth.get().saturating_sub(1)));
    }
}

/// Polls the inner future under a telemetry allocation scope. The guard is
/// created and dropped within each poll and never crosses an await point.
pub struct ScopedFuture<F> {
    inner: F,
}

impl<F> ScopedFuture<F> {
    pub fn new(inner: F) -> Self {
        Self { inner }
    }
}

impl<F: Future> Future for ScopedFuture<F> {
    type Output = F::Output;
    fn poll(self: Pin<&mut Self>, cx: &mut Context<'_>) -> Poll<Self::Output> {
        let this = unsafe { self.get_unchecked_mut() };
        let _scope = AllocationScope::enter();
        unsafe { Pin::new_unchecked(&mut this.inner) }.poll(cx)
    }
}

/// Optional `GlobalAlloc` adapter. Unscoped allocations use `System`; scoped
/// allocations require an initialized fixed heap and never fall back to it.
pub struct ScopedGlobalAlloc {
    heap: OnceLock<FixedHeap>,
}

impl ScopedGlobalAlloc {
    pub const fn new() -> Self {
        Self {
            heap: OnceLock::new(),
        }
    }

    pub fn initialize(&'static self, capacity: usize) -> Result<&'static FixedHeap, HeapError> {
        self.heap
            .set(FixedHeap::new(capacity)?)
            .map_err(|_| HeapError::AlreadyInitialized)?;
        Ok(self.heap.get().expect("heap set above"))
    }

    pub fn heap(&self) -> Option<&FixedHeap> {
        self.heap.get()
    }

    /// Returns whether a pointer is inside the fixed mapping. Useful for
    /// qualification and diagnostics; it does not validate allocation state.
    pub fn owns_pointer(&self, pointer: *const u8) -> bool {
        self.heap.get().is_some_and(|heap| heap.owns(pointer))
    }

    fn scoped() -> bool {
        TELEMETRY_SCOPE_DEPTH
            .try_with(|depth| depth.get() != 0)
            // TLS teardown must not turn an otherwise scoped allocation into
            // an untracked System allocation.
            .unwrap_or(true)
    }
}

impl Default for ScopedGlobalAlloc {
    fn default() -> Self {
        Self::new()
    }
}

unsafe impl GlobalAlloc for ScopedGlobalAlloc {
    unsafe fn alloc(&self, layout: Layout) -> *mut u8 {
        if Self::scoped() {
            return self
                .heap
                .get()
                .and_then(|heap| heap.allocate_raw(layout.size(), layout.align()).ok())
                .map_or(ptr::null_mut(), NonNull::as_ptr);
        }
        unsafe { System.alloc(layout) }
    }

    unsafe fn alloc_zeroed(&self, layout: Layout) -> *mut u8 {
        if Self::scoped() {
            let Some(pointer) = self
                .heap
                .get()
                .and_then(|heap| heap.allocate_raw(layout.size(), layout.align()).ok())
            else {
                return ptr::null_mut();
            };
            unsafe { ptr::write_bytes(pointer.as_ptr(), 0, layout.size()) };
            return pointer.as_ptr();
        }
        unsafe { System.alloc_zeroed(layout) }
    }

    unsafe fn dealloc(&self, pointer: *mut u8, layout: Layout) {
        if let Some(heap) = self.heap.get().filter(|heap| heap.owns(pointer)) {
            let _ = heap.free_raw(pointer, Some(layout.size()));
        } else {
            unsafe { System.dealloc(pointer, layout) };
        }
    }

    unsafe fn realloc(&self, pointer: *mut u8, layout: Layout, new_size: usize) -> *mut u8 {
        if let Some(heap) = self.heap.get().filter(|heap| heap.owns(pointer)) {
            if new_size == 0 {
                let _ = heap.free_raw(pointer, Some(layout.size()));
                return ptr::null_mut();
            }
            return heap
                .reallocate_raw(pointer, new_size, layout.align())
                .map_or(ptr::null_mut(), NonNull::as_ptr);
        }
        if new_size == 0 {
            unsafe { System.dealloc(pointer, layout) };
            return ptr::null_mut();
        }
        if Self::scoped() {
            let Some(heap) = self.heap.get() else {
                return ptr::null_mut();
            };
            let Ok(replacement) = heap.allocate_raw(new_size, layout.align()) else {
                return ptr::null_mut();
            };
            unsafe {
                ptr::copy_nonoverlapping(pointer, replacement.as_ptr(), layout.size().min(new_size))
            };
            unsafe { System.dealloc(pointer, layout) };
            replacement.as_ptr()
        } else {
            unsafe { System.realloc(pointer, layout, new_size) }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::{sync::Arc, thread};

    fn page() -> usize {
        unsafe { libc::sysconf(libc::_SC_PAGESIZE) as usize }
    }

    fn heap(pages: usize) -> FixedHeap {
        FixedHeap::new(page() * pages).unwrap()
    }

    #[test]
    fn requires_exact_page_multiple_and_reports_mapping_capacity() {
        let p = page();
        assert!(matches!(
            FixedHeap::new(p + 1),
            Err(HeapError::InvalidCapacity)
        ));
        let heap = FixedHeap::new(p).unwrap();
        assert_eq!(heap.capacity(), p);
        let snapshot = heap.snapshot();
        assert_eq!(snapshot.fixed_metadata_bytes, BLOCKS_OFFSET);
        assert_eq!(
            snapshot.allocatable_bytes + snapshot.fixed_metadata_bytes,
            p
        );
    }

    #[test]
    fn checked_size_arithmetic_denies_without_corrupting_the_free_list() {
        let heap = heap(2);
        assert!(matches!(
            heap.allocate(usize::MAX, 16),
            Err(HeapError::InvalidLayout)
        ));
        assert_eq!(heap.snapshot().denied_allocations, 1);
        let allocation = heap.allocate(64, 16).unwrap();
        assert_eq!(allocation.len(), 64);
    }

    #[test]
    fn safe_handles_zero_new_and_reused_bytes_including_growth_tail() {
        let heap = heap(2);
        let mut first = heap.allocate(96, 8).unwrap();
        assert!(first.iter().all(|byte| *byte == 0));
        first.fill(0xA5);
        drop(first);

        let mut reused = heap.allocate(96, 8).unwrap();
        assert!(reused.iter().all(|byte| *byte == 0));
        reused.fill(0x3C);
        reused.reallocate(160).unwrap();
        assert!(reused[..96].iter().all(|byte| *byte == 0x3C));
        assert!(reused[96..].iter().all(|byte| *byte == 0));
    }

    #[test]
    fn honors_large_alignment_and_reports_charged_bytes() {
        let heap = heap(8);
        let alignment = page() * 2;
        let allocation = heap.allocate(137, alignment).unwrap();
        assert_eq!((allocation.as_ptr() as usize) % alignment, 0);
        assert!(
            allocation.charged_bytes()
                >= allocation.len() + BLOCK_HEADER_BYTES + ALLOCATION_HEADER_BYTES
        );
        let snapshot = heap.snapshot();
        assert_eq!(snapshot.requested_live_bytes, 137);
        assert_eq!(snapshot.charged_live_bytes, allocation.charged_bytes());
        assert!(snapshot.charged_peak_bytes <= heap.capacity());
    }

    #[test]
    fn frees_coalesce_fragmented_neighbors() {
        let heap = heap(4);
        let first = heap.allocate(300, 16).unwrap();
        let second = heap.allocate(300, 16).unwrap();
        let third = heap.allocate(300, 16).unwrap();
        drop(first);
        drop(third);
        drop(second);
        let large = heap.allocate(heap.capacity() / 2, 16).unwrap();
        assert_eq!(large.len(), heap.capacity() / 2);
    }

    #[test]
    fn failed_growth_preserves_old_allocation_and_shrink_succeeds() {
        let heap = heap(2);
        let full_size =
            heap.capacity() - BLOCKS_OFFSET - BLOCK_HEADER_BYTES - ALLOCATION_HEADER_BYTES;
        let mut allocation = heap.allocate(full_size, 8).unwrap();
        allocation.fill(0xA5);
        let before = allocation.to_vec();
        assert_eq!(
            allocation.reallocate(heap.capacity()).unwrap_err(),
            HeapError::Exhausted
        );
        assert_eq!(&*allocation, before.as_slice());
        allocation.reallocate(128).unwrap();
        assert_eq!(&allocation[..], &before[..128]);
        assert_eq!(heap.snapshot().requested_live_bytes, 128);
    }

    #[test]
    fn allocations_are_thread_safe_and_can_be_freed_on_another_thread() {
        let heap = Arc::new(heap(32));
        let allocation = heap.allocate(64, 8).unwrap();
        thread::scope(|scope| {
            scope.spawn(move || drop(allocation));
            for _ in 0..4 {
                let heap = heap.clone();
                scope.spawn(move || {
                    for _ in 0..128 {
                        let mut value = heap.allocate(128, 64).unwrap();
                        value.fill(7);
                    }
                });
            }
        });
        assert_eq!(heap.snapshot().requested_live_bytes, 0);
        assert_eq!(heap.snapshot().charged_live_bytes, 0);
    }

    #[test]
    fn scoped_future_scopes_each_poll() {
        let heap = heap(4);
        let allocation = heap.allocate(16, 8).unwrap();
        assert_eq!(allocation.len(), 16);
        let mut future = Box::pin(ScopedFuture::new(std::future::ready(42)));
        let waker = std::task::Waker::noop();
        let mut context = Context::from_waker(waker);
        assert_eq!(future.as_mut().poll(&mut context), Poll::Ready(42));
    }

    static TEST_ALLOCATOR: ScopedGlobalAlloc = ScopedGlobalAlloc::new();

    #[test]
    fn global_adapter_uses_fixed_heap_only_inside_scope_and_frees_across_scope() {
        let heap = TEST_ALLOCATOR.initialize(page() * 2).unwrap();
        let layout = Layout::from_size_align(128, 64).unwrap();
        let tracked = {
            let _scope = AllocationScope::enter();
            unsafe { GlobalAlloc::alloc(&TEST_ALLOCATOR, layout) }
        };
        assert!(!tracked.is_null());
        assert!(heap.owns(tracked));
        assert_eq!(heap.snapshot().requested_live_bytes, 128);
        // The pointer's owner, rather than the current TLS scope, selects the
        // deallocator. This deliberately frees it after the scope has ended.
        unsafe { GlobalAlloc::dealloc(&TEST_ALLOCATOR, tracked, layout) };
        assert_eq!(heap.snapshot().requested_live_bytes, 0);

        let untracked = unsafe { GlobalAlloc::alloc(&TEST_ALLOCATOR, layout) };
        assert!(!untracked.is_null());
        assert!(!heap.owns(untracked));
        unsafe { GlobalAlloc::dealloc(&TEST_ALLOCATOR, untracked, layout) };

        let mut future_pointer = ptr::null_mut();
        let inner = std::future::poll_fn(|_| {
            future_pointer = unsafe { GlobalAlloc::alloc(&TEST_ALLOCATOR, layout) };
            Poll::Ready(())
        });
        let mut future = std::pin::pin!(ScopedFuture::new(inner));
        let waker = std::task::Waker::noop();
        let mut context = Context::from_waker(waker);
        assert!(future.as_mut().poll(&mut context).is_ready());
        assert!(!future_pointer.is_null());
        assert!(heap.owns(future_pointer));
        unsafe { GlobalAlloc::dealloc(&TEST_ALLOCATOR, future_pointer, layout) };

        let oversized = Layout::from_size_align(page() * 4, 16).unwrap();
        let denied = {
            let _scope = AllocationScope::enter();
            unsafe { GlobalAlloc::alloc(&TEST_ALLOCATOR, oversized) }
        };
        assert!(denied.is_null(), "scoped exhaustion must not use System");
        assert_eq!(heap.snapshot().denied_allocations, 1);
    }
}
