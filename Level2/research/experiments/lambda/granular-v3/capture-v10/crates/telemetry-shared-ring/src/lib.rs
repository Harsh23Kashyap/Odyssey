//! Fixed-size POSIX mmap ring for already encoded 176-byte trace records.
//!
//! Core producer/consumer operations do not allocate. Mapping creation/opening
//! and errors may allocate and are outside that guarantee. This prototype is
//! not a whole-process memory cap or production-qualified transport.

use std::{
    cell::Cell,
    fs::{File, OpenOptions},
    io,
    mem::{align_of, size_of},
    path::Path,
    ptr::NonNull,
    sync::atomic::{AtomicU64, Ordering},
};

#[cfg(unix)]
use std::os::unix::fs::OpenOptionsExt;

pub const RECORD_BYTES: usize = 176;
pub const MAX_MAPPING_BYTES: usize = 16 * 1024 * 1024;
pub const MAX_PUBLISH_WAIT: std::time::Duration = std::time::Duration::from_millis(100);
const MAGIC: [u8; 8] = *b"TSRING01";
const VERSION: u32 = 1;
const CLOSED: u64 = 1 << 63;
const POSITION_MASK: u64 = !CLOSED;
const KIND_RECORD: u64 = 1;
const KIND_ABANDONED: u64 = 2;

#[repr(C, align(64))]
struct Header {
    magic: [u8; 8],
    version: u16,
    header_bytes: u16,
    capacity: u32,
    stride: u32,
    mapping_bytes: u32,
    head: AtomicU64,
    tail: AtomicU64,
    flags: AtomicU64,
    committed: AtomicU64,
    abandoned: AtomicU64,
}

#[repr(C, align(64))]
struct Slot {
    sequence: AtomicU64,
    kind: AtomicU64,
    payload: std::cell::UnsafeCell<[u8; RECORD_BYTES]>,
    padding: [u8; 64],
}

const _: () = assert!(size_of::<Header>() == 64);
const _: () = assert!(align_of::<Header>() == 64);
const _: () = assert!(size_of::<Slot>() == 256);
const _: () = assert!(align_of::<Slot>() == 64);

const FLAG_INCOMPLETE: u64 = 1;
const FLAG_OVERFLOW: u64 = 2;
const FLAG_CONSUMER_CLAIMED: u64 = 4;

struct Mapping {
    base: NonNull<u8>,
    bytes: usize,
    capacity: u32,
    _file: File,
}

unsafe impl Send for Mapping {}
// Payload access is serialized by each slot sequence: producer Release-publishes,
// consumer Acquire-reads and Release-recycles before the next producer write.
unsafe impl Sync for Slot {}
unsafe impl Sync for Mapping {}

impl Drop for Mapping {
    fn drop(&mut self) {
        #[cfg(unix)]
        unsafe {
            libc::munmap(self.base.as_ptr().cast(), self.bytes);
        }
    }
}

impl Mapping {
    fn header(&self) -> &Header {
        // Mapping is validated or initialized before constructing Ring.
        unsafe { &*self.base.as_ptr().cast::<Header>() }
    }

    fn slot(&self, index: usize) -> &Slot {
        let offset = size_of::<Header>() + index * size_of::<Slot>();
        unsafe { &*self.base.as_ptr().add(offset).cast::<Slot>() }
    }
}

/// A producer mapping. Clone opens no new mapping; clones share the same
/// process-local mapping and are safe for concurrent producers.
#[derive(Clone)]
pub struct Ring(std::sync::Arc<Mapping>);

/// Uniquely claimed consumer. It is intentionally non-Clone and non-Sync;
/// mutable access serializes consumer operations in-process, while the shared
/// header claim serializes them across processes.
pub struct Consumer {
    mapping: std::sync::Arc<Mapping>,
    _not_sync: std::marker::PhantomData<Cell<()>>,
}

#[derive(Debug)]
pub enum Pop {
    Record([u8; RECORD_BYTES]),
    Abandoned,
    Empty,
    PendingReservation,
    Drained,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct Snapshot {
    pub capacity: u32,
    pub reserved: u64,
    pub consumed: u64,
    pub committed: u64,
    pub abandoned: u64,
    pub producer_closed: bool,
    pub overflow: bool,
    pub incomplete: bool,
}

impl Ring {
    /// Exact page-rounded backing length, including header, slot padding and
    /// trailing page padding. Cloned handles share this same mapping.
    pub fn mapped_bytes(&self) -> usize {
        self.0.bytes
    }

    /// Create a new regular file and initialize a power-of-two slot count.
    ///
    /// # Safety
    /// The caller must ensure that no process or thread truncates this file,
    /// mutates its header/slot bytes outside this API, or changes its size while
    /// any mapping is alive. Violating this can cause data races or SIGBUS.
    pub unsafe fn create(path: impl AsRef<Path>, capacity: u32) -> io::Result<Self> {
        ensure_atomic_support()?;
        if capacity == 0 || !capacity.is_power_of_two() {
            return Err(invalid("capacity must be a nonzero power of two"));
        }
        let bytes = mapping_bytes(capacity)?;
        let mut options = OpenOptions::new();
        options.read(true).write(true).create_new(true);
        #[cfg(unix)]
        options
            .mode(0o600)
            .custom_flags(libc::O_NOFOLLOW | libc::O_CLOEXEC);
        let file = options.open(path)?;
        file.set_len(bytes as u64)?;
        let mut mapping = map_file(file, bytes, true)?;
        mapping.capacity = capacity;
        unsafe {
            std::ptr::write(
                mapping.base.as_ptr().cast::<Header>(),
                Header {
                    magic: MAGIC,
                    version: VERSION as u16,
                    header_bytes: size_of::<Header>() as u16,
                    capacity,
                    stride: size_of::<Slot>() as u32,
                    mapping_bytes: bytes as u32,
                    head: AtomicU64::new(0),
                    tail: AtomicU64::new(0),
                    flags: AtomicU64::new(0),
                    committed: AtomicU64::new(0),
                    abandoned: AtomicU64::new(0),
                },
            );
            for index in 0..capacity as usize {
                let offset = size_of::<Header>() + index * size_of::<Slot>();
                let slot = mapping.base.as_ptr().add(offset).cast::<Slot>();
                std::ptr::write(
                    slot,
                    Slot {
                        sequence: AtomicU64::new(index as u64),
                        kind: AtomicU64::new(0),
                        payload: std::cell::UnsafeCell::new([0; RECORD_BYTES]),
                        padding: [0; 64],
                    },
                );
            }
        }
        Ok(Self(std::sync::Arc::new(mapping)))
    }

    /// Open and validate an existing file-backed ring without following symlinks.
    ///
    /// # Safety
    /// The caller must ensure that all participants follow this ring protocol
    /// and that no process or thread truncates the file or modifies its
    /// header/slot bytes outside this API while mappings are alive. Violating
    /// this can cause data races or SIGBUS.
    pub unsafe fn open(path: impl AsRef<Path>) -> io::Result<Self> {
        ensure_atomic_support()?;
        let mut options = OpenOptions::new();
        options.read(true).write(true);
        #[cfg(unix)]
        options.custom_flags(libc::O_NOFOLLOW | libc::O_CLOEXEC);
        let file = options.open(path)?;
        let metadata = file.metadata()?;
        if !metadata.file_type().is_file() {
            return Err(invalid("mapping path is not a regular file"));
        }
        let len = usize::try_from(metadata.len()).map_err(|_| invalid("file too large"))?;
        if len < size_of::<Header>() || len > MAX_MAPPING_BYTES {
            return Err(invalid("mapping file size outside supported bounds"));
        }
        let mut mapping = map_file(file, len, false)?;
        let header = mapping.header();
        if header.magic != MAGIC
            || header.version != VERSION as u16
            || header.header_bytes as usize != size_of::<Header>()
            || header.stride as usize != size_of::<Slot>()
            || header.capacity == 0
            || !header.capacity.is_power_of_two()
            || header.mapping_bytes as usize != len
            || mapping_bytes(header.capacity)? != len
        {
            return Err(invalid("ring header is invalid or incompatible"));
        }
        mapping.capacity = header.capacity;
        Ok(Self(std::sync::Arc::new(mapping)))
    }

    pub fn try_reserve(&self) -> Result<Reservation, ReserveError> {
        let h = self.0.header();
        let capacity = self.0.capacity as u64;
        let mut observed = h.head.load(Ordering::Acquire);
        loop {
            if observed & CLOSED != 0 {
                return Err(ReserveError::Closed);
            }
            let position = observed & POSITION_MASK;
            let tail = h.tail.load(Ordering::Acquire);
            if position.saturating_sub(tail) >= capacity {
                return Err(ReserveError::Full);
            }
            let next = position.checked_add(1).ok_or(ReserveError::Closed)?;
            if next >= CLOSED {
                h.flags.fetch_or(FLAG_INCOMPLETE, Ordering::AcqRel);
                return Err(ReserveError::Closed);
            }
            let slot = self.0.slot((position % capacity) as usize);
            // Validate before advancing head so corruption cannot strand an
            // admitted position with no Reservation to resolve it.
            if slot.sequence.load(Ordering::Acquire) != position {
                let current = h.head.load(Ordering::Acquire);
                if current != observed {
                    observed = current;
                    continue;
                }
                h.flags.fetch_or(FLAG_INCOMPLETE, Ordering::AcqRel);
                return Err(ReserveError::CorruptSlot);
            }
            match h
                .head
                .compare_exchange_weak(observed, next, Ordering::AcqRel, Ordering::Acquire)
            {
                Ok(_) => {
                    return Ok(Reservation {
                        mapping: self.0.clone(),
                        position,
                        finished: false,
                    });
                }
                Err(actual) => observed = actual,
            }
        }
    }

    /// Atomically stop future admissions. Reservations already admitted remain
    /// visible as PendingReservation until committed or dropped.
    pub fn close_producers(&self) -> bool {
        let h = self.0.header();
        let mut head = h.head.load(Ordering::Acquire);
        loop {
            if head & CLOSED != 0 {
                return false;
            }
            match h.head.compare_exchange_weak(
                head,
                head | CLOSED,
                Ordering::AcqRel,
                Ordering::Acquire,
            ) {
                Ok(_) => return true,
                Err(actual) => head = actual,
            }
        }
    }

    /// Persist an incomplete capture without classifying the cause as capacity
    /// overflow (for example, a failed finalization handshake).
    pub fn mark_incomplete(&self) {
        self.0
            .header()
            .flags
            .fetch_or(FLAG_INCOMPLETE, Ordering::AcqRel);
    }

    /// Mark an admission failure as final after the caller's retry policy.
    /// A transient `ReserveError::Full` alone does not alter completeness.
    pub fn mark_overflow(&self) {
        self.0
            .header()
            .flags
            .fetch_or(FLAG_INCOMPLETE | FLAG_OVERFLOW, Ordering::AcqRel);
    }

    /// Claim the one consumer for this mapping. The atomic claim is shared by
    /// every process that opens the file.
    pub fn claim_consumer(&self) -> io::Result<Consumer> {
        let previous = self
            .0
            .header()
            .flags
            .fetch_or(FLAG_CONSUMER_CLAIMED, Ordering::AcqRel);
        if previous & FLAG_CONSUMER_CLAIMED != 0 {
            return Err(io::Error::new(
                io::ErrorKind::AlreadyExists,
                "ring consumer already claimed",
            ));
        }
        Ok(Consumer {
            mapping: self.0.clone(),
            _not_sync: std::marker::PhantomData,
        })
    }

    pub fn snapshot(&self) -> Snapshot {
        let h = self.0.header();
        let head = h.head.load(Ordering::Acquire);
        let flags = h.flags.load(Ordering::Acquire);
        Snapshot {
            capacity: self.0.capacity,
            reserved: head & POSITION_MASK,
            consumed: h.tail.load(Ordering::Acquire),
            committed: h.committed.load(Ordering::Acquire),
            abandoned: h.abandoned.load(Ordering::Acquire),
            producer_closed: head & CLOSED != 0,
            overflow: flags & FLAG_OVERFLOW != 0,
            incomplete: flags & FLAG_INCOMPLETE != 0,
        }
    }
}

/// Outcome of one bounded producer admission and publication attempt.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct PublishReceipt {
    /// Number of `Full` responses observed before the record was committed.
    pub retries: u64,
    /// Wall-clock time measured by a monotonic clock, including any scheduler
    /// overshoot from cooperative pauses. This is not a hard real-time bound.
    pub elapsed: std::time::Duration,
}

/// Failure to publish within the requested cooperative wait policy.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum PublishError {
    InvalidWait,
    Full(PublishReceipt),
    Closed,
    CorruptSlot,
}

fn wait_expired(ring: &Ring, retries: u64, started: std::time::Instant) -> PublishError {
    if ring.snapshot().producer_closed {
        return PublishError::Closed;
    }
    ring.mark_overflow();
    PublishError::Full(PublishReceipt {
        retries,
        elapsed: started.elapsed(),
    })
}

/// Publish one fixed-size record, retrying a full ring until the cooperative
/// wait budget expires. A final full result marks the ring incomplete and
/// overflowed. A transient full response does not. The configured budget is
/// limited to 100 ms; pauses are at most 100 μs or the time remaining, and the
/// nominal deadline is checked before each retry. OS scheduling can still
/// cause elapsed time to overshoot.
pub fn publish(
    ring: &Ring,
    payload: &[u8; RECORD_BYTES],
    wait_budget: std::time::Duration,
) -> Result<PublishReceipt, PublishError> {
    if wait_budget > MAX_PUBLISH_WAIT {
        return Err(PublishError::InvalidWait);
    }
    let started = std::time::Instant::now();
    let mut retries = 0u64;
    loop {
        // Permit the initial attempt even with a zero budget. Once an attempt
        // has observed Full, however, do not admit a new reservation after
        // the nominal deadline—even if a slot became free while descheduled.
        if retries > 0 && started.elapsed() >= wait_budget {
            return Err(wait_expired(ring, retries, started));
        }
        match ring.try_reserve() {
            Ok(reservation) => {
                reservation.commit(payload);
                return Ok(PublishReceipt {
                    retries,
                    elapsed: started.elapsed(),
                });
            }
            Err(ReserveError::Closed) => return Err(PublishError::Closed),
            Err(ReserveError::CorruptSlot) => return Err(PublishError::CorruptSlot),
            Err(ReserveError::Full) => {
                retries = retries.saturating_add(1);
                if started.elapsed() >= wait_budget {
                    return Err(wait_expired(ring, retries, started));
                }
                // Cooperative delay only; the scheduler may resume this
                // producer after the nominal deadline. Actual elapsed time is
                // reported on success and remains deliberately observable.
                let remaining = wait_budget.saturating_sub(started.elapsed());
                std::thread::sleep(remaining.min(std::time::Duration::from_micros(100)));
            }
        }
    }
}

impl Consumer {
    pub fn try_pop(&mut self) -> Pop {
        let h = self.mapping.header();
        let position = h.tail.load(Ordering::Acquire);
        let capacity = self.mapping.capacity as u64;
        let slot = self.mapping.slot((position % capacity) as usize);
        if slot.sequence.load(Ordering::Acquire) != position + 1 {
            let head = h.head.load(Ordering::Acquire);
            if position < head & POSITION_MASK {
                return Pop::PendingReservation;
            }
            return if head & CLOSED != 0 {
                Pop::Drained
            } else {
                Pop::Empty
            };
        }
        let kind = slot.kind.load(Ordering::Acquire);
        let result = match kind {
            KIND_RECORD => Pop::Record(unsafe { *slot.payload.get() }),
            KIND_ABANDONED => Pop::Abandoned,
            _ => {
                h.flags.fetch_or(FLAG_INCOMPLETE, Ordering::AcqRel);
                Pop::Abandoned
            }
        };
        slot.sequence.store(position + capacity, Ordering::Release);
        h.tail.store(position + 1, Ordering::Release);
        result
    }
}

impl Drop for Consumer {
    fn drop(&mut self) {
        self.mapping
            .header()
            .flags
            .fetch_and(!FLAG_CONSUMER_CLAIMED, Ordering::AcqRel);
    }
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum ReserveError {
    Full,
    Closed,
    CorruptSlot,
}

pub struct Reservation {
    mapping: std::sync::Arc<Mapping>,
    position: u64,
    finished: bool,
}

impl Reservation {
    pub fn commit(mut self, payload: &[u8; RECORD_BYTES]) {
        let h = self.mapping.header();
        let slot = self
            .mapping
            .slot((self.position % self.mapping.capacity as u64) as usize);
        unsafe {
            std::ptr::copy_nonoverlapping(
                payload.as_ptr(),
                slot.payload.get().cast::<u8>(),
                RECORD_BYTES,
            );
        }
        slot.kind.store(KIND_RECORD, Ordering::Relaxed);
        h.committed.fetch_add(1, Ordering::Relaxed);
        slot.sequence.store(self.position + 1, Ordering::Release);
        self.finished = true;
    }
}

impl Drop for Reservation {
    fn drop(&mut self) {
        if self.finished {
            return;
        }
        let h = self.mapping.header();
        let slot = self
            .mapping
            .slot((self.position % self.mapping.capacity as u64) as usize);
        slot.kind.store(KIND_ABANDONED, Ordering::Relaxed);
        h.abandoned.fetch_add(1, Ordering::Relaxed);
        h.flags.fetch_or(FLAG_INCOMPLETE, Ordering::AcqRel);
        slot.sequence.store(self.position + 1, Ordering::Release);
    }
}

fn ensure_atomic_support() -> io::Result<()> {
    if !cfg!(target_has_atomic = "64") {
        return Err(io::Error::new(
            io::ErrorKind::Unsupported,
            "64-bit atomics unavailable",
        ));
    }
    #[cfg(not(any(target_os = "linux", target_os = "macos")))]
    return Err(io::Error::new(
        io::ErrorKind::Unsupported,
        "only Linux and macOS POSIX mappings are supported",
    ));
    #[allow(unreachable_code)]
    Ok(())
}

fn mapping_bytes(capacity: u32) -> io::Result<usize> {
    let used = size_of::<Header>()
        .checked_add(
            (capacity as usize)
                .checked_mul(size_of::<Slot>())
                .ok_or_else(|| invalid("mapping size overflow"))?,
        )
        .ok_or_else(|| invalid("mapping size overflow"))?;
    #[cfg(unix)]
    let page = unsafe { libc::sysconf(libc::_SC_PAGESIZE) };
    #[cfg(not(unix))]
    let page = -1;
    if page <= 0 {
        return Err(io::Error::new(
            io::ErrorKind::Unsupported,
            "cannot determine native page size",
        ));
    }
    let page = page as usize;
    let bytes = used
        .checked_add(page - 1)
        .ok_or_else(|| invalid("mapping size overflow"))?
        / page
        * page;
    if bytes > MAX_MAPPING_BYTES {
        return Err(invalid("mapping exceeds 16 MiB"));
    }
    Ok(bytes)
}

fn map_file(file: File, bytes: usize, initialize: bool) -> io::Result<Mapping> {
    #[cfg(unix)]
    unsafe {
        let protection = libc::PROT_READ | libc::PROT_WRITE;
        let flags = libc::MAP_SHARED;
        let ptr = libc::mmap(
            std::ptr::null_mut(),
            bytes,
            protection,
            flags,
            std::os::fd::AsRawFd::as_raw_fd(&file),
            0,
        );
        if ptr == libc::MAP_FAILED {
            return Err(io::Error::last_os_error());
        }
        let base = NonNull::new(ptr.cast::<u8>()).ok_or_else(|| invalid("mmap returned null"))?;
        let mapping = Mapping {
            base,
            bytes,
            capacity: 0,
            _file: file,
        };
        if initialize {
            std::ptr::write_bytes(mapping.base.as_ptr(), 0, bytes);
        }
        Ok(mapping)
    }
    #[cfg(not(unix))]
    {
        let _ = (file, bytes, initialize);
        Err(io::Error::new(
            io::ErrorKind::Unsupported,
            "POSIX mmap unavailable",
        ))
    }
}

fn invalid(message: &'static str) -> io::Error {
    io::Error::new(io::ErrorKind::InvalidData, message)
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::{
        path::PathBuf,
        sync::{Arc, Barrier},
        thread,
    };

    static TEMP_ID: AtomicU64 = AtomicU64::new(0);

    fn create(path: &Path, capacity: u32) -> io::Result<Ring> {
        // SAFETY: tests use unique private temp paths and never truncate or
        // modify the backing file outside Ring while a mapping is alive.
        unsafe { Ring::create(path, capacity) }
    }

    fn open(path: &Path) -> io::Result<Ring> {
        // SAFETY: test mappings share the same private temp file and use only
        // the ring protocol; mutations occur only after all mappings are dropped.
        unsafe { Ring::open(path) }
    }

    struct Temp(PathBuf);
    impl Temp {
        fn new() -> Self {
            let nonce = TEMP_ID.fetch_add(1, Ordering::Relaxed);
            Self(
                std::env::temp_dir().join(format!("telemetry-ring-{}-{nonce}", std::process::id())),
            )
        }
    }
    impl Drop for Temp {
        fn drop(&mut self) {
            let _ = std::fs::remove_file(&self.0);
        }
    }

    fn record(value: u64) -> [u8; RECORD_BYTES] {
        let mut bytes = [0; RECORD_BYTES];
        bytes[..8].copy_from_slice(&value.to_le_bytes());
        bytes
    }

    #[test]
    fn full_ring_reuses_slots_without_losing_records() {
        let path = Temp::new();
        let ring = create(&path.0, 2).unwrap();
        let mut consumer = ring.claim_consumer().unwrap();
        ring.try_reserve().unwrap().commit(&record(1));
        ring.try_reserve().unwrap().commit(&record(2));
        assert_eq!(ring.try_reserve().err(), Some(ReserveError::Full));
        assert!(!ring.snapshot().incomplete);
        ring.mark_overflow();
        assert!(ring.snapshot().incomplete);
        assert!(ring.snapshot().overflow);
        assert!(
            matches!(consumer.try_pop(), Pop::Record(bytes) if u64::from_le_bytes(bytes[..8].try_into().unwrap()) == 1)
        );
        ring.try_reserve().unwrap().commit(&record(3));
        assert!(
            matches!(consumer.try_pop(), Pop::Record(bytes) if u64::from_le_bytes(bytes[..8].try_into().unwrap()) == 2)
        );
        assert!(
            matches!(consumer.try_pop(), Pop::Record(bytes) if u64::from_le_bytes(bytes[..8].try_into().unwrap()) == 3)
        );
    }

    #[test]
    fn dropped_reservation_publishes_abandoned_and_sticks_incomplete() {
        let path = Temp::new();
        let ring = create(&path.0, 2).unwrap();
        let mut consumer = ring.claim_consumer().unwrap();
        drop(ring.try_reserve().unwrap());
        assert!(matches!(consumer.try_pop(), Pop::Abandoned));
        let snapshot = ring.snapshot();
        assert_eq!(snapshot.abandoned, 1);
        assert!(snapshot.incomplete);
    }

    #[test]
    fn close_linearizes_with_admission_and_drains_existing_reservation() {
        let path = Temp::new();
        let ring = create(&path.0, 2).unwrap();
        let mut consumer = ring.claim_consumer().unwrap();
        let reservation = ring.try_reserve().unwrap();
        assert!(ring.close_producers());
        assert_eq!(ring.try_reserve().err(), Some(ReserveError::Closed));
        assert!(matches!(consumer.try_pop(), Pop::PendingReservation));
        reservation.commit(&record(7));
        assert!(matches!(consumer.try_pop(), Pop::Record(_)));
        assert!(matches!(consumer.try_pop(), Pop::Drained));
    }

    #[test]
    fn producer_close_race_never_admits_after_close() {
        for _ in 0..32 {
            let path = Temp::new();
            let ring = create(&path.0, 2).unwrap();
            let mut consumer = ring.claim_consumer().unwrap();
            let barrier = Arc::new(Barrier::new(2));
            let producer_ring = ring.clone();
            let producer_barrier = barrier.clone();
            let producer = thread::spawn(move || {
                producer_barrier.wait();
                producer_ring.try_reserve()
            });
            barrier.wait();
            ring.close_producers();
            let reservation = producer.join().unwrap();
            match reservation {
                Ok(reservation) => {
                    reservation.commit(&record(9));
                    assert_eq!(ring.snapshot().reserved, 1);
                    assert!(matches!(consumer.try_pop(), Pop::Record(_)));
                }
                Err(ReserveError::Closed) => {
                    assert_eq!(ring.snapshot().reserved, 0);
                    assert!(matches!(consumer.try_pop(), Pop::Drained));
                }
                other => panic!(
                    "unexpected reserve result: {}",
                    match other {
                        Ok(_) => "accepted".to_owned(),
                        Err(error) => format!("{error:?}"),
                    }
                ),
            }
            assert_eq!(ring.try_reserve().err(), Some(ReserveError::Closed));
        }
    }

    #[test]
    fn simultaneous_consumer_claims_allow_exactly_one() {
        let path = Temp::new();
        let ring = create(&path.0, 2).unwrap();
        let barrier = Arc::new(Barrier::new(2));
        let mut joins = Vec::new();
        for _ in 0..2 {
            let ring = ring.clone();
            let barrier = barrier.clone();
            joins.push(thread::spawn(move || {
                let claim = ring.claim_consumer();
                barrier.wait();
                claim.is_ok()
            }));
        }
        let successes = joins
            .into_iter()
            .map(|join| join.join().unwrap())
            .filter(|success| *success)
            .count();
        assert_eq!(successes, 1);
    }

    #[test]
    fn consumer_claim_is_shared_between_independent_mappings() {
        let path = Temp::new();
        let first = create(&path.0, 2).unwrap();
        let second = open(&path.0).unwrap();
        let claim = first.claim_consumer().unwrap();
        assert_eq!(
            second.claim_consumer().err().unwrap().kind(),
            io::ErrorKind::AlreadyExists
        );
        drop(claim);
        assert!(second.claim_consumer().is_ok());
    }

    #[test]
    fn refuses_position_that_would_collide_with_closed_bit() {
        let path = Temp::new();
        let ring = create(&path.0, 2).unwrap();
        ring.0.header().head.store(CLOSED - 1, Ordering::Release);
        ring.0.header().tail.store(CLOSED - 1, Ordering::Release);
        assert_eq!(ring.try_reserve().err(), Some(ReserveError::Closed));
        assert!(ring.snapshot().incomplete);
        assert_eq!(ring.snapshot().reserved, CLOSED - 1);
    }

    #[test]
    fn corrupt_slot_rejects_without_admitting_unresolvable_position() {
        let path = Temp::new();
        let ring = create(&path.0, 2).unwrap();
        ring.0.slot(0).sequence.store(9, Ordering::Release);
        assert_eq!(ring.try_reserve().err(), Some(ReserveError::CorruptSlot));
        assert_eq!(ring.snapshot().reserved, 0);
        let mut consumer = ring.claim_consumer().unwrap();
        assert!(matches!(consumer.try_pop(), Pop::Empty));
        assert!(ring.snapshot().incomplete);
    }

    #[test]
    fn empty_pending_and_drained_are_distinct() {
        let path = Temp::new();
        let ring = create(&path.0, 2).unwrap();
        let mut consumer = ring.claim_consumer().unwrap();
        assert!(matches!(consumer.try_pop(), Pop::Empty));
        let reservation = ring.try_reserve().unwrap();
        assert!(matches!(consumer.try_pop(), Pop::PendingReservation));
        drop(reservation);
        assert!(matches!(consumer.try_pop(), Pop::Abandoned));
        ring.close_producers();
        assert!(matches!(consumer.try_pop(), Pop::Drained));
    }

    #[test]
    fn multiple_producers_deliver_each_committed_record_once() {
        let path = Temp::new();
        let ring = create(&path.0, 32).unwrap();
        let mut consumer = ring.claim_consumer().unwrap();
        let producers = 4u64;
        let each = 2000u64;
        let barrier = Arc::new(Barrier::new(producers as usize + 1));
        let mut joins = Vec::new();
        for producer in 0..producers {
            let ring = ring.clone();
            let barrier = barrier.clone();
            joins.push(thread::spawn(move || {
                barrier.wait();
                for item in 0..each {
                    let reservation = loop {
                        match ring.try_reserve() {
                            Ok(reservation) => break reservation,
                            Err(ReserveError::Full) => thread::yield_now(),
                            Err(error) => panic!("unexpected reservation error: {error:?}"),
                        }
                    };
                    let mut bytes = [0; RECORD_BYTES];
                    bytes[..8].copy_from_slice(&(producer * each + item).to_le_bytes());
                    reservation.commit(&bytes);
                }
            }));
        }
        barrier.wait();
        let mut seen = vec![false; (producers * each) as usize];
        let mut count = 0;
        while count < seen.len() {
            match consumer.try_pop() {
                Pop::Record(bytes) => {
                    let value = u64::from_le_bytes(bytes[..8].try_into().unwrap()) as usize;
                    assert!(value < seen.len() && !seen[value]);
                    seen[value] = true;
                    count += 1;
                }
                Pop::Empty | Pop::PendingReservation => thread::yield_now(),
                other => panic!("unexpected consumer result: {other:?}"),
            }
        }
        for join in joins {
            join.join().unwrap();
        }
        assert!(seen.into_iter().all(|value| value));
        assert_eq!(ring.snapshot().committed, count as u64);
    }

    #[test]
    fn rejects_bad_sizes_truncated_header_and_symlink() {
        let path = Temp::new();
        assert!(create(&path.0, 3).is_err());
        assert!(create(&path.0, 1 << 16).is_err());
        std::fs::write(&path.0, [0u8; 20]).unwrap();
        assert!(open(&path.0).is_err());
        let actual = Temp::new();
        create(&actual.0, 2).unwrap();
        #[cfg(unix)]
        {
            std::fs::remove_file(&path.0).unwrap();
            std::os::unix::fs::symlink(&actual.0, &path.0).unwrap();
            assert!(open(&path.0).is_err());
        }
    }

    #[test]
    fn validates_header_and_reopens_existing_file() {
        let path = Temp::new();
        let ring = create(&path.0, 4).unwrap();
        ring.try_reserve().unwrap().commit(&record(42));
        let reopened = open(&path.0).unwrap();
        let mut consumer = reopened.claim_consumer().unwrap();
        assert!(matches!(consumer.try_pop(), Pop::Record(bytes) if bytes == record(42)));
        drop(consumer);
        drop(reopened);
        drop(ring);
        let mut bytes = std::fs::read(&path.0).unwrap();
        bytes[0] = b'X';
        std::fs::write(&path.0, bytes).unwrap();
        assert!(open(&path.0).is_err());
    }

    #[test]
    fn incomplete_flag_does_not_invent_capacity_overflow() {
        let path = Temp::new();
        let ring = create(&path.0, 2).unwrap();
        ring.mark_incomplete();
        let state = ring.snapshot();
        assert!(state.incomplete);
        assert!(!state.overflow);
        assert_eq!(state.reserved, 0);
        assert_eq!(
            ring.mapped_bytes(),
            std::fs::metadata(&path.0).unwrap().len() as usize
        );
    }

    #[test]
    fn zero_budget_full_marks_overflow_and_preserves_committed_prefix() {
        let path = Temp::new();
        let ring = create(&path.0, 1).unwrap();
        let mut consumer = ring.claim_consumer().unwrap();
        ring.try_reserve().unwrap().commit(&record(41));
        let failure = publish(&ring, &record(42), std::time::Duration::ZERO).unwrap_err();
        assert!(matches!(failure, PublishError::Full(receipt) if receipt.retries == 1));
        let snapshot = ring.snapshot();
        assert!(snapshot.overflow && snapshot.incomplete);
        assert_eq!(snapshot.committed, 1);
        assert!(matches!(consumer.try_pop(), Pop::Record(bytes) if bytes == record(41)));
    }

    #[test]
    fn invalid_wait_is_rejected_without_mutating_ring() {
        let path = Temp::new();
        let ring = create(&path.0, 2).unwrap();
        let before = ring.snapshot();
        assert_eq!(
            publish(
                &ring,
                &record(1),
                MAX_PUBLISH_WAIT + std::time::Duration::from_nanos(1)
            ),
            Err(PublishError::InvalidWait)
        );
        assert_eq!(ring.snapshot(), before);
    }

    #[test]
    fn delayed_consumer_frees_slot_for_retrying_producer_without_overflow() {
        let path = Temp::new();
        let ring = create(&path.0, 1).unwrap();
        ring.try_reserve().unwrap().commit(&record(51));
        let consumer_ring = ring.clone();
        let consumer = thread::spawn(move || {
            thread::sleep(std::time::Duration::from_millis(10));
            let mut consumer = consumer_ring.claim_consumer().unwrap();
            assert!(matches!(consumer.try_pop(), Pop::Record(bytes) if bytes == record(51)));
        });
        let _receipt = publish(&ring, &record(52), std::time::Duration::from_millis(80)).unwrap();
        consumer.join().unwrap();
        assert!(!ring.snapshot().overflow);
        assert!(!ring.snapshot().incomplete);
        let mut consumer = ring.claim_consumer().unwrap();
        assert!(matches!(consumer.try_pop(), Pop::Record(bytes) if bytes == record(52)));
    }

    #[test]
    fn closed_ring_has_distinct_failure_without_overflow() {
        let path = Temp::new();
        let ring = create(&path.0, 2).unwrap();
        ring.close_producers();
        assert_eq!(
            publish(&ring, &record(1), std::time::Duration::from_millis(5)),
            Err(PublishError::Closed)
        );
        assert!(!ring.snapshot().overflow);
    }

    #[test]
    fn corrupt_slot_has_distinct_failure_without_overflow() {
        let path = Temp::new();
        let ring = create(&path.0, 2).unwrap();
        ring.0.slot(0).sequence.store(9, Ordering::Release);
        assert_eq!(
            publish(&ring, &record(1), std::time::Duration::from_millis(5)),
            Err(PublishError::CorruptSlot)
        );
        assert!(ring.snapshot().incomplete);
        assert!(!ring.snapshot().overflow);
        assert_eq!(ring.snapshot().reserved, 0);
    }

    #[test]
    fn full_ring_without_consumer_returns_after_bounded_wait() {
        let path = Temp::new();
        let ring = create(&path.0, 1).unwrap();
        ring.try_reserve().unwrap().commit(&record(61));
        let failure =
            publish(&ring, &record(62), std::time::Duration::from_millis(10)).unwrap_err();
        assert!(matches!(failure, PublishError::Full(receipt)
            if receipt.retries > 1 && receipt.elapsed >= std::time::Duration::from_millis(10)
                && receipt.elapsed < std::time::Duration::from_secs(1)));
        let snapshot = ring.snapshot();
        assert!(snapshot.overflow && snapshot.incomplete);
        assert_eq!(snapshot.committed, 1);
    }
}
