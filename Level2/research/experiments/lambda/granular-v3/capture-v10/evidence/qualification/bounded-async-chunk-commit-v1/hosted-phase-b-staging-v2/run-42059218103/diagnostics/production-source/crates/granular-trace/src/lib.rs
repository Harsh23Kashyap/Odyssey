//! Loss-accounted, invocation-scoped instrumentation. No global current invocation.
//!
//! Context is installed only during a synchronous call or one Future::poll.
//! Child futures carry an explicit context and restore TLS before yielding.
//! Disk writer and uploader threads never enter a trace context, preventing exporter recursion.

use serde::{
    ser::{Error as _, SerializeMap},
    Deserialize, Serialize, Serializer,
};
pub use serde_json;

/// Charge synchronous telemetry wrapper construction to the worker telemetry heap.
/// The scope must end before executing or polling the wrapped workload.
pub fn telemetry_allocations<T>(build: impl FnOnce() -> T) -> T {
    let _scope = telemetry_fixed_heap::AllocationScope::enter();
    build()
}

use sha2::{Digest, Sha256};
use std::{
    borrow::Borrow,
    cell::RefCell,
    collections::BTreeMap,
    future::Future,
    io::{self, Write},
    marker::PhantomData,
    path::{Path, PathBuf},
    pin::Pin,
    rc::Rc,
    sync::{
        atomic::{AtomicBool, AtomicU64, AtomicUsize, Ordering},
        mpsc, Arc, Condvar, Mutex,
    },
    task::{Context, Poll},
    thread,
    time::{Duration, Instant, SystemTime, UNIX_EPOCH},
};

use crate::arena::{ArenaBlock, TelemetryArena};
use telemetry_shared_ring::{publish as publish_remote, Consumer, Pop, PublishError, Ring};

pub mod arena;
mod memory_pool;
pub mod wire;
pub use memory_pool::{
    PoolClass, PoolLease, PoolSnapshot, TelemetryMemoryPool, COLLECTOR_STATE_BYTES, PARSER_BYTES,
    PLATFORM_UPLOAD_BYTES, RECORDER_BYTES, RESULT_INDEX_BYTES, SAFETY_RESERVE_BYTES, SAMPLER_BYTES,
    TOTAL_BYTES,
};

const MAGIC: &[u8; 8] = b"GTRACE3\0";
pub const RECORD_BYTES: usize = 176;
pub const ABSENT: u64 = u64::MAX;

/// Bound the writer's retained index/control state independently of byte-spool
/// limits. At exhaustion the trace is explicitly marked incomplete.
const MAX_CHUNKS: usize = 2048;
const MAX_BOUNDARIES: usize = 1024;
const MAX_REMOTE_BOUNDARY_NAME_BYTES: usize = 256;
const MAX_NODE_REGISTRY_ENTRIES: usize = 4096;
const MAX_FAILURE_REASONS: usize = 32;
const FAILURE_REASON_BYTES: usize = 256;
const MAX_METADATA_ENTRIES: usize = 4096;
const MAX_METADATA_KEY_BYTES: usize = 512;
const INLINE_METADATA_KEY_BYTES: usize = 64;
const MAX_METADATA_ENTRY_BYTES: usize = 256 * 1024;
// Account for the key representation, Arc control block and conservative
// ordered-map node/link overhead in the live control ledger. This is a policy
// charge, not evidence that all allocator/RSS overhead is hard-capped.
const METADATA_ENTRY_CONTROL_OVERHEAD: usize = 1024;
const CHUNK_CONTROL_ENTRY_RESERVE: usize = 512;
const UPLOAD_ACK_MAX_BYTES: usize = 512;
const CHUNK_FILENAME_BYTES: usize = 32;
const CHUNK_SHA256_BYTES: usize = 64;
const TRACE_INDEX_FILE_MAX_BYTES: u64 = 16 * 1024 * 1024;
/// Fixed helper-side handoff between the sole shared-ring consumer and the
/// disk/index writer. Payload slots live in the same bounded telemetry arena.
const REMOTE_DRAIN_QUEUE_CAPACITY: usize = 4_096;
const REMOTE_ADMISSION_CLOSED: u64 = 1 << 63;
const REMOTE_ADMISSION_COUNT_MASK: u64 = !REMOTE_ADMISSION_CLOSED;

fn reserve_fixed<T>(items: usize) -> io::Result<Vec<T>> {
    let mut output = Vec::new();
    output.try_reserve_exact(items).map_err(|error| {
        io::Error::new(
            io::ErrorKind::OutOfMemory,
            format!("bounded telemetry index allocation failed: {error}"),
        )
    })?;
    Ok(output)
}

fn ensure_capacity(current: usize, maximum: usize, name: &str) -> io::Result<()> {
    if current >= maximum {
        Err(io::Error::new(
            io::ErrorKind::OutOfMemory,
            format!("bounded telemetry {name} capacity exhausted"),
        ))
    } else {
        Ok(())
    }
}

fn max_chunk_entries(config: &TraceConfig, has_sink: bool) -> usize {
    let live_control_budget = config.control_reserve_bytes / 3;
    let fixed_index_budget = config
        .control_reserve_bytes
        .saturating_sub(live_control_budget)
        .saturating_add(if has_sink {
            config.sink_reserve_bytes
        } else {
            0
        });
    let fixed_per_entry = std::mem::size_of::<ChunkRecord>()
        + std::mem::size_of::<ChunkControlRecord>()
        + if has_sink {
            std::mem::size_of::<String>()
                + std::mem::size_of::<UploadRecord>()
                + UPLOAD_ACK_MAX_BYTES
        } else {
            0
        };
    let live_per_entry = CHUNK_CONTROL_ENTRY_RESERVE
        + if has_sink {
            UPLOAD_AUDIT_RESERVE + UPLOAD_ACK_MAX_BYTES + 128
        } else {
            0
        };
    let by_fixed = fixed_index_budget / fixed_per_entry.max(1);
    let upload_descriptor_budget = if has_sink {
        (upload_capacity(config) + 2) * UPLOAD_DESCRIPTOR_RESERVE
    } else {
        0
    };
    let by_live =
        live_control_budget.saturating_sub(upload_descriptor_budget) / live_per_entry.max(1);
    MAX_CHUNKS.min(by_fixed).min(by_live)
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct TraceConfig {
    pub enabled: bool,
    pub memory_budget_bytes: usize,
    /// Shared process telemetry reservation ledger. The ledger accounts for
    /// bounded project-owned capacities; it is not a physical RSS limiter.
    #[serde(skip)]
    pub telemetry_pool: Option<std::sync::Arc<TelemetryMemoryPool>>,
    pub chunk_bytes: usize,
    pub control_reserve_bytes: usize,
    pub sink_reserve_bytes: usize,
    pub spool_cap_bytes: u64,
    pub total_cap_bytes: u64,
    pub flush_interval_ms: u64,
    pub producer_wait_ms: u64,
    pub thread_cpu: bool,
    pub invocation_id: String,
    #[cfg(test)]
    #[serde(skip)]
    test_seal_gate: Option<Arc<TestSealGate>>,
    #[cfg(test)]
    #[serde(skip)]
    test_remote_admission_gate: Option<Arc<TestAdmissionGate>>,
}
impl Default for TraceConfig {
    fn default() -> Self {
        Self {
            enabled: true,
            memory_budget_bytes: 32 << 20,
            telemetry_pool: None,
            chunk_bytes: 8 << 20,
            control_reserve_bytes: 8 << 20,
            sink_reserve_bytes: 8 << 20,
            spool_cap_bytes: 512 << 20,
            total_cap_bytes: 16 << 30,
            flush_interval_ms: 1000,
            producer_wait_ms: 100,
            thread_cpu: true,
            invocation_id: String::new(),
            #[cfg(test)]
            test_seal_gate: None,
            #[cfg(test)]
            test_remote_admission_gate: None,
        }
    }
}

// Invocation-local test barrier; absent from production builds and serialized configuration.
#[cfg(test)]
#[derive(Debug)]
struct TestSealGate {
    ordinal: u64,
    entered: Mutex<Option<mpsc::SyncSender<()>>>,
    release: Mutex<mpsc::Receiver<()>>,
}

#[cfg(test)]
#[derive(Debug)]
struct TestAdmissionGate {
    entered: Mutex<Option<mpsc::SyncSender<()>>>,
    release: Mutex<mpsc::Receiver<()>>,
}

#[derive(Clone, Copy, Debug, Default, Serialize, Deserialize)]
pub struct Ids {
    pub node: Option<u64>,
    pub partition: Option<u64>,
    pub task: Option<u64>,
    pub file: Option<u64>,
    pub row_group: Option<u64>,
    pub column: Option<u64>,
    pub page: Option<u64>,
    pub batch: Option<u64>,
}
impl Ids {
    pub fn overlay(self, other: Self) -> Self {
        Self {
            node: other.node.or(self.node),
            partition: other.partition.or(self.partition),
            task: other.task.or(self.task),
            file: other.file.or(self.file),
            row_group: other.row_group.or(self.row_group),
            column: other.column.or(self.column),
            page: other.page.or(self.page),
            batch: other.batch.or(self.batch),
        }
    }
}

#[repr(u64)]
#[derive(Clone, Copy, Debug)]
pub enum Kind {
    Begin = 1,
    End = 2,
    Instant = 3,
    Counter = 4,
    Poll = 5,
}
#[repr(u64)]
#[derive(Clone, Copy, Debug)]
pub enum Outcome {
    Enter = 0,
    Returned = 1,
    Ok = 2,
    Error = 3,
    Cancelled = 4,
    Pending = 5,
    Batch = 6,
    Eof = 7,
    Panicked = 8,
}

#[derive(Clone, Copy)]
struct Event {
    sequence: u64,
    offset_ns: u64,
    thread_id: u64,
    span: u64,
    parent: u64,
    boundary: &'static str,
    kind: Kind,
    outcome: Outcome,
    ids: Ids,
    value_a: u64,
    value_b: u64,
    cpu_ns: u64,
    duration_ns: u64,
}
impl Event {
    fn record(self) -> wire::EventRecord {
        wire::EventRecord {
            sequence: self.sequence,
            offset_ns: self.offset_ns,
            thread_id: self.thread_id,
            span: self.span,
            parent: self.parent,
            boundary_id: boundary_id(self.boundary),
            kind: self.kind as u64,
            outcome: self.outcome as u64,
            ids: [
                self.ids.node.unwrap_or(ABSENT),
                self.ids.partition.unwrap_or(ABSENT),
                self.ids.task.unwrap_or(ABSENT),
                self.ids.file.unwrap_or(ABSENT),
                self.ids.row_group.unwrap_or(ABSENT),
                self.ids.column.unwrap_or(ABSENT),
                self.ids.page.unwrap_or(ABSENT),
                self.ids.batch.unwrap_or(ABSENT),
            ],
            value_a: self.value_a,
            value_b: self.value_b,
            cpu_ns: self.cpu_ns,
            duration_ns: self.duration_ns,
            reserved: [0, 0],
        }
    }

    fn append(self, out: &mut [u8], offset: &mut usize) {
        let record = self.record();
        let end = *offset + RECORD_BYTES;
        record.encode_into(
            (&mut out[*offset..end])
                .try_into()
                .expect("event record slice"),
        );
        *offset = end;
    }
}

/// Fixed chunk staging allocated from the same bounded arena as the event ring.
/// Only the writer thread mutates it; uploader threads read the sealed file.
struct TraceChunkBuffer {
    _storage: ArenaBlock,
    ptr: std::ptr::NonNull<u8>,
    capacity: usize,
    len: usize,
}

// The arena allocation is exclusively owned while moved between the encoder
// and the single bounded committer; no shared mutable aliases exist.
unsafe impl Send for TraceChunkBuffer {}

/// Fixed-capacity array whose records live in the invocation arena. T must be
/// Copy so dropping the array never needs to walk or free arena elements.
struct ArenaArray<T: Copy> {
    _storage: ArenaBlock,
    ptr: std::ptr::NonNull<T>,
    capacity: usize,
    len: usize,
}

// The array owns a disjoint arena region and is only accessed by its owning
// writer thread or behind a Mutex. It is not Sync; moving it to a writer thread
// is safe because T is Copy and its raw storage is never aliased mutably.
unsafe impl<T: Copy + Send> Send for ArenaArray<T> {}

impl<T: Copy> ArenaArray<T> {
    fn new(arena: &Arc<TelemetryArena>, capacity: usize) -> io::Result<Self> {
        let bytes = capacity
            .checked_mul(std::mem::size_of::<T>())
            .filter(|bytes| *bytes > 0)
            .ok_or_else(|| io::Error::other("invalid arena index capacity"))?;
        let storage = arena
            .allocate_block(bytes, std::mem::align_of::<T>())
            .map_err(|_| io::Error::other("telemetry arena exhausted allocating index"))?;
        let ptr = std::ptr::NonNull::new(storage.as_mut_ptr().cast::<T>())
            .ok_or_else(|| io::Error::other("null arena index storage"))?;
        Ok(Self {
            _storage: storage,
            ptr,
            capacity,
            len: 0,
        })
    }

    fn len(&self) -> usize {
        self.len
    }

    fn push(&mut self, value: T) -> io::Result<()> {
        if self.len >= self.capacity {
            return Err(io::Error::other("arena index capacity exhausted"));
        }
        // SAFETY: len is below capacity, the arena block is aligned for T,
        // and each slot is written exactly once before it enters as_slice().
        unsafe { self.ptr.as_ptr().add(self.len).write(value) };
        self.len += 1;
        Ok(())
    }

    fn as_slice(&self) -> &[T] {
        // SAFETY: the first `len` slots were initialized by push; storage
        // remains alive in `_storage`.
        unsafe { std::slice::from_raw_parts(self.ptr.as_ptr(), self.len) }
    }
}

/// Fixed-capacity metadata slots whose keys and values are stored in-place in
/// the recorder arena. The public summary is materialized into its historical
/// ordered map only when recording finishes.
struct ArenaMetadataRegistry {
    _storage: ArenaBlock,
    ptr: std::ptr::NonNull<Option<(MetadataKey, MetadataValue)>>,
    capacity: usize,
    len: usize,
}

unsafe impl Send for ArenaMetadataRegistry {}

impl ArenaMetadataRegistry {
    fn new(arena: &Arc<TelemetryArena>, control_reserve_bytes: usize) -> io::Result<Self> {
        let slot_size = std::mem::size_of::<Option<(MetadataKey, MetadataValue)>>();
        // Each retained entry is already charged at least this amount by
        // reserve_control. The arena slots back the key/control portion of
        // that existing charge, so they must fit within the same reserve.
        let minimum_entry_cost = std::mem::size_of::<MetadataKey>()
            .saturating_add(METADATA_ENTRY_CONTROL_OVERHEAD)
            .saturating_add(1);
        let capacity = MAX_METADATA_ENTRIES.min(control_reserve_bytes / minimum_entry_cost);
        if capacity == 0 {
            return Err(io::Error::new(
                io::ErrorKind::InvalidInput,
                "control reserve cannot hold one metadata registry slot",
            ));
        }
        let bytes = capacity
            .checked_mul(slot_size)
            .ok_or_else(|| io::Error::other("metadata registry capacity overflow"))?;
        let storage = arena
            .allocate_block(
                bytes,
                std::mem::align_of::<Option<(MetadataKey, MetadataValue)>>(),
            )
            .map_err(|_| {
                io::Error::other("telemetry arena exhausted allocating metadata registry")
            })?;
        let ptr: std::ptr::NonNull<Option<(MetadataKey, MetadataValue)>> =
            std::ptr::NonNull::new(storage.as_mut_ptr().cast())
                .ok_or_else(|| io::Error::other("null metadata registry storage"))?;
        for index in 0..capacity {
            // SAFETY: the arena block is aligned and sized for every slot.
            unsafe { ptr.as_ptr().add(index).write(None) };
        }
        Ok(Self {
            _storage: storage,
            ptr,
            capacity,
            len: 0,
        })
    }

    fn slots(&self) -> &[Option<(MetadataKey, MetadataValue)>] {
        // SAFETY: all slots are initialized at construction and registry
        // access is serialized by Shared::metadata's mutex.
        unsafe { std::slice::from_raw_parts(self.ptr.as_ptr(), self.capacity) }
    }

    fn slots_mut(&mut self) -> &mut [Option<(MetadataKey, MetadataValue)>] {
        // SAFETY: all slots are initialized and the caller has exclusive
        // access through Shared::metadata's mutex.
        unsafe { std::slice::from_raw_parts_mut(self.ptr.as_ptr(), self.capacity) }
    }

    fn len(&self) -> usize {
        self.len
    }

    fn capacity(&self) -> usize {
        self.capacity
    }

    fn get(&self, key: &MetadataKey) -> Option<&MetadataValue> {
        self.slots()
            .iter()
            .flatten()
            .find_map(|(candidate, value)| (candidate == key).then_some(value))
    }

    fn get_str(&self, key: &str) -> Option<&MetadataValue> {
        self.slots()
            .iter()
            .flatten()
            .find_map(|(candidate, value)| (candidate.as_str() == key).then_some(value))
    }

    fn contains_key(&self, key: &MetadataKey) -> bool {
        self.get(key).is_some()
    }

    fn contains_key_str(&self, key: &str) -> bool {
        self.get_str(key).is_some()
    }

    fn insert(&mut self, key: MetadataKey, value: MetadataValue) -> bool {
        if let Some(slot) = self
            .slots_mut()
            .iter_mut()
            .find(|slot| slot.as_ref().is_some_and(|(existing, _)| existing == &key))
        {
            *slot = Some((key, value));
            return true;
        }
        if let Some(slot) = self.slots_mut().iter_mut().find(|slot| slot.is_none()) {
            *slot = Some((key, value));
            self.len += 1;
            return true;
        }
        false
    }

    fn into_ordered_map(&mut self) -> BTreeMap<MetadataKey, MetadataValue> {
        let mut entries = BTreeMap::new();
        for slot in self.slots_mut() {
            if let Some((key, value)) = slot.take() {
                entries.insert(key, value);
            }
        }
        self.len = 0;
        entries
    }
}

impl Drop for ArenaMetadataRegistry {
    fn drop(&mut self) {
        for slot in self.slots_mut() {
            // Entries are normally moved into the terminal map. If recording
            // fails earlier, drop retained owned Values and Arc handles here.
            *slot = None;
        }
    }
}

#[derive(Clone, Copy)]
struct FailureReason {
    len: u16,
    bytes: [u8; FAILURE_REASON_BYTES],
}

impl FailureReason {
    fn new(value: &str) -> Option<Self> {
        if value.len() > FAILURE_REASON_BYTES || value.len() > u16::MAX as usize {
            return None;
        }
        let mut bytes = [0; FAILURE_REASON_BYTES];
        bytes[..value.len()].copy_from_slice(value.as_bytes());
        Some(Self {
            len: value.len() as u16,
            bytes,
        })
    }

    fn as_str(&self) -> &str {
        // Values are copied from valid UTF-8 strings and never truncated.
        std::str::from_utf8(&self.bytes[..self.len as usize]).expect("stored reason is UTF-8")
    }
}

struct FailureReasonTable {
    entries: ArenaArray<FailureReason>,
    overflowed: bool,
}

impl FailureReasonTable {
    fn new(arena: &Arc<TelemetryArena>) -> io::Result<Self> {
        Self::with_capacity(arena, MAX_FAILURE_REASONS)
    }

    fn with_capacity(arena: &Arc<TelemetryArena>, capacity: usize) -> io::Result<Self> {
        Ok(Self {
            entries: ArenaArray::new(arena, capacity)?,
            overflowed: false,
        })
    }

    fn record(&mut self, value: &str) -> io::Result<()> {
        if self
            .entries
            .as_slice()
            .iter()
            .any(|entry| entry.as_str() == value)
        {
            return Ok(());
        }
        if self.entries.len() >= self.entries.capacity.saturating_sub(1)
            || value.len() > FAILURE_REASON_BYTES
        {
            if !self.overflowed {
                self.overflowed = true;
                let marker = FailureReason::new(if value.len() > FAILURE_REASON_BYTES {
                    "FAILURE_REASON_TEXT_CAP_EXCEEDED"
                } else {
                    "FAILURE_REASON_INDEX_CAP_EXCEEDED"
                })
                .expect("constant failure marker fits");
                self.entries.push(marker)?;
            }
            return Ok(());
        }
        self.entries
            .push(FailureReason::new(value).expect("length checked"))
    }

    fn to_strings(&self) -> io::Result<Vec<String>> {
        let mut result = Vec::new();
        result
            .try_reserve_exact(self.entries.len())
            .map_err(io::Error::other)?;
        result.extend(
            self.entries
                .as_slice()
                .iter()
                .map(|entry| entry.as_str().to_owned()),
        );
        Ok(result)
    }

    #[cfg(test)]
    fn is_empty(&self) -> bool {
        self.entries.len() == 0
    }

    #[cfg(test)]
    fn iter(&self) -> impl Iterator<Item = &str> {
        self.entries.as_slice().iter().map(FailureReason::as_str)
    }
}

#[derive(Clone, Copy, Default)]
struct NodeSlot {
    address: usize,
    id: u64,
}

struct NodeRegistry {
    slots: ArenaArray<NodeSlot>,
    len: usize,
}

impl NodeRegistry {
    fn with_capacity(arena: &Arc<TelemetryArena>, capacity: usize) -> io::Result<Self> {
        Ok(Self {
            slots: ArenaArray::new(arena, capacity)?,
            len: 0,
        })
    }

    fn find_index(&self, address: usize) -> Option<usize> {
        self.slots
            .as_slice()
            .iter()
            .position(|entry| entry.address == address)
    }

    fn get(&self, address: usize) -> Option<u64> {
        self.find_index(address)
            .map(|index| self.slots.as_slice()[index].id)
    }

    fn insert(&mut self, address: usize, id: u64) -> Result<(), ()> {
        if self.get(address).is_some() {
            return Ok(());
        }
        if self.len >= self.slots.capacity {
            return Err(());
        }
        // Store as a dense bounded array. Lookup is linear over at most 4096
        // entries; this avoids a second hash-table index/allocation.
        self.slots.push(NodeSlot { address, id }).map_err(|_| ())?;
        self.len += 1;
        Ok(())
    }
}

#[derive(Clone, Copy)]
struct BoundaryEntry {
    id: u64,
    name: &'static str,
}

struct BoundaryTable {
    entries: ArenaArray<BoundaryEntry>,
}

#[derive(Clone, Copy)]
struct RemoteBoundaryEntry {
    id: u64,
    len: u16,
    name: [u8; MAX_REMOTE_BOUNDARY_NAME_BYTES],
}

struct RemoteBoundaryTable {
    entries: ArenaArray<RemoteBoundaryEntry>,
}

struct BoundaryIdTable {
    ids: ArenaArray<u64>,
}

impl BoundaryIdTable {
    fn new(arena: &Arc<TelemetryArena>, capacity: usize) -> io::Result<Self> {
        Ok(Self {
            ids: ArenaArray::new(arena, capacity)?,
        })
    }

    fn insert(&mut self, id: u64) -> Result<(), ()> {
        if self.ids.as_slice().contains(&id) {
            return Ok(());
        }
        self.ids.push(id).map_err(|_| ())
    }
}

impl RemoteBoundaryTable {
    fn new(arena: &Arc<TelemetryArena>, capacity: usize) -> io::Result<Self> {
        Ok(Self {
            entries: ArenaArray::new(arena, capacity)?,
        })
    }

    fn insert_or_check(&mut self, id: u64, name: &'static str) -> Result<(), BoundaryInsertError> {
        if let Some(entry) = self.entries.as_slice().iter().find(|entry| entry.id == id) {
            return if entry.len as usize == name.len()
                && entry.name[..entry.len as usize] == *name.as_bytes()
            {
                Ok(())
            } else {
                Err(BoundaryInsertError::Collision)
            };
        }
        if name.len() > MAX_REMOTE_BOUNDARY_NAME_BYTES {
            return Err(BoundaryInsertError::Full);
        }
        let mut entry = RemoteBoundaryEntry {
            id,
            len: name.len() as u16,
            name: [0; MAX_REMOTE_BOUNDARY_NAME_BYTES],
        };
        entry.name[..name.len()].copy_from_slice(name.as_bytes());
        self.entries
            .push(entry)
            .map_err(|_| BoundaryInsertError::Full)
    }

    fn to_map(&self) -> BTreeMap<u64, String> {
        self.entries
            .as_slice()
            .iter()
            .map(|entry| {
                let name = std::str::from_utf8(&entry.name[..entry.len as usize])
                    .expect("boundary names originate as UTF-8");
                (entry.id, name.to_owned())
            })
            .collect()
    }
}

impl BoundaryTable {
    fn with_capacity(arena: &Arc<TelemetryArena>, capacity: usize) -> io::Result<Self> {
        Ok(Self {
            entries: ArenaArray::new(arena, capacity)?,
        })
    }

    fn insert_or_check(&mut self, id: u64, name: &'static str) -> Result<(), BoundaryInsertError> {
        if let Some(entry) = self.entries.as_slice().iter().find(|entry| entry.id == id) {
            return if entry.name == name {
                Ok(())
            } else {
                Err(BoundaryInsertError::Collision)
            };
        }
        self.entries
            .push(BoundaryEntry { id, name })
            .map_err(|_| BoundaryInsertError::Full)
    }

    fn to_map(&self) -> BTreeMap<u64, String> {
        self.entries
            .as_slice()
            .iter()
            .map(|entry| (entry.id, entry.name.to_owned()))
            .collect()
    }
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
enum BoundaryInsertError {
    Collision,
    Full,
}

/// Compact chunk index entry: bounded inline name/hash bytes plus counters.
/// Public String-based ChunkRecord values are materialized only once, at seal.
#[derive(Clone, Copy)]
struct ChunkIndexEntry {
    ordinal: u64,
    filename_len: u8,
    filename: [u8; CHUNK_FILENAME_BYTES],
    bytes: u64,
    sha256: [u8; CHUNK_SHA256_BYTES],
    events: u64,
    first_sequence: u64,
    last_sequence: u64,
}

impl ChunkIndexEntry {
    fn from_record(record: &ChunkRecord) -> io::Result<Self> {
        if record.filename.len() > CHUNK_FILENAME_BYTES || record.sha256.len() != CHUNK_SHA256_BYTES
        {
            return Err(io::Error::other("chunk index field exceeds inline limit"));
        }
        let mut filename = [0; CHUNK_FILENAME_BYTES];
        filename[..record.filename.len()].copy_from_slice(record.filename.as_bytes());
        let mut sha256 = [0; CHUNK_SHA256_BYTES];
        sha256.copy_from_slice(record.sha256.as_bytes());
        Ok(Self {
            ordinal: record.ordinal,
            filename_len: record.filename.len() as u8,
            filename,
            bytes: record.bytes,
            sha256,
            events: record.events,
            first_sequence: record.first_sequence,
            last_sequence: record.last_sequence,
        })
    }

    fn to_record(self) -> io::Result<ChunkRecord> {
        let filename = std::str::from_utf8(&self.filename[..usize::from(self.filename_len)])
            .map_err(io::Error::other)?;
        let sha256 = std::str::from_utf8(&self.sha256).map_err(io::Error::other)?;
        let mut filename_string = String::new();
        filename_string
            .try_reserve_exact(filename.len())
            .map_err(io::Error::other)?;
        filename_string.push_str(filename);
        let mut sha256_string = String::new();
        sha256_string
            .try_reserve_exact(sha256.len())
            .map_err(io::Error::other)?;
        sha256_string.push_str(sha256);
        Ok(ChunkRecord {
            ordinal: self.ordinal,
            filename: filename_string,
            bytes: self.bytes,
            sha256: sha256_string,
            events: self.events,
            first_sequence: self.first_sequence,
            last_sequence: self.last_sequence,
        })
    }
}

impl TraceChunkBuffer {
    fn new(arena: &Arc<TelemetryArena>, capacity: usize) -> io::Result<Self> {
        let storage = arena
            .allocate_block(capacity, 8)
            .map_err(|_| io::Error::other("telemetry arena exhausted allocating chunk buffer"))?;
        let ptr = std::ptr::NonNull::new(storage.as_mut_ptr())
            .ok_or_else(|| io::Error::other("null trace chunk buffer"))?;
        let mut buffer = Self {
            _storage: storage,
            ptr,
            capacity,
            len: 0,
        };
        buffer.reset();
        Ok(buffer)
    }

    fn as_slice(&self) -> &[u8] {
        // SAFETY: this writer-owned buffer is initialized through `len`, and
        // the allocation remains alive in `_storage`.
        unsafe { std::slice::from_raw_parts(self.ptr.as_ptr(), self.len) }
    }

    fn append_record(&mut self, record: wire::EventRecord) -> io::Result<()> {
        if self.len + RECORD_BYTES > self.capacity {
            return Err(io::Error::other("trace event exceeds fixed chunk capacity"));
        }
        // SAFETY: capacity was admitted up front and the writer is the sole
        // mutable owner; append writes exactly one fixed-size record.
        let out = unsafe { std::slice::from_raw_parts_mut(self.ptr.as_ptr(), self.capacity) };
        let start = self.len;
        let end = start + RECORD_BYTES;
        record.encode_into(
            (&mut out[start..end])
                .try_into()
                .expect("event record slice"),
        );
        self.len = end;
        Ok(())
    }

    fn append(&mut self, event: Event) -> io::Result<()> {
        self.append_record(event.record())
    }

    fn reset(&mut self) {
        // SAFETY: the fixed arena allocation is exclusively owned by the
        // writer and `MAGIC` is smaller than the admitted buffer.
        unsafe {
            std::ptr::copy_nonoverlapping(MAGIC.as_ptr(), self.ptr.as_ptr(), MAGIC.len());
        }
        self.len = MAGIC.len();
    }
}

#[derive(Default)]
struct EventQueueState {
    head: usize,
    tail: usize,
    len: usize,
    closed: bool,
}

enum EventPop {
    Event(Event),
    Timeout,
    Closed,
}

enum WriterSource {
    Local,
    Remote {
        ring: Ring,
        queue: Arc<RemoteDrainQueue>,
        deadlines: Arc<RemoteDeadlines>,
    },
}

struct WriterEvent {
    record: wire::EventRecord,
    local_boundary: Option<&'static str>,
    queue_age_ns: Option<u64>,
}

enum WriterPoll {
    Event(WriterEvent),
    Idle,
    Drained,
    Incomplete(&'static str),
    Abandoned,
}

impl WriterSource {
    fn poll(&mut self, shared: &Shared) -> io::Result<WriterPoll> {
        match self {
            Self::Local => match shared
                .queue
                .as_ref()
                .expect("local recorder writer queue")
                .pop_timeout(Duration::from_millis(
                    shared.config.flush_interval_ms.min(50),
                ))? {
                EventPop::Event(event) => Ok(WriterPoll::Event(WriterEvent {
                    record: event.record(),
                    local_boundary: Some(event.boundary),
                    queue_age_ns: Some(ns(shared.start.elapsed()).saturating_sub(event.offset_ns)),
                })),
                EventPop::Timeout => Ok(WriterPoll::Idle),
                EventPop::Closed => Ok(WriterPoll::Drained),
            },
            Self::Remote { queue, .. } => match queue.pop_timeout(Duration::from_millis(
                shared.config.flush_interval_ms.min(50),
            )) {
                RemoteDrainPop::Record(bytes) => Ok(WriterPoll::Event(WriterEvent {
                    record: wire::EventRecord::decode(&bytes),
                    local_boundary: None,
                    queue_age_ns: None,
                })),
                RemoteDrainPop::Timeout => Ok(WriterPoll::Idle),
                RemoteDrainPop::Drained => Ok(WriterPoll::Drained),
                RemoteDrainPop::Incomplete(reason) => Ok(WriterPoll::Incomplete(reason)),
            },
        }
    }

    fn is_remote(&self) -> bool {
        matches!(self, Self::Remote { .. })
    }

    fn deadline_reached(&mut self) -> bool {
        match self {
            Self::Remote {
                queue, deadlines, ..
            } => queue.deadline_expired() || deadlines.failure_reason().is_some(),
            Self::Local => false,
        }
    }

    fn deadline_failure_reason(&self) -> &'static str {
        match self {
            Self::Remote {
                queue, deadlines, ..
            } if queue.deadline_reason().is_some() => queue.deadline_reason().unwrap(),
            Self::Remote { deadlines, .. } => deadlines
                .failure_reason()
                .unwrap_or("REMOTE_RING_DRAIN_TIMEOUT"),
            Self::Local => "LOCAL_WRITER_TIMEOUT",
        }
    }

    fn ring_snapshot(&self) -> Option<telemetry_shared_ring::Snapshot> {
        match self {
            Self::Remote { ring, .. } => Some(ring.snapshot()),
            Self::Local => None,
        }
    }

    fn ring_mapped_bytes(&self) -> Option<usize> {
        match self {
            Self::Remote { ring, .. } => Some(ring.mapped_bytes()),
            Self::Local => None,
        }
    }

    fn queue_capacity(&self, shared: &Shared) -> usize {
        match self {
            Self::Remote { queue, .. } => queue.capacity,
            Self::Local => shared.queue_capacity,
        }
    }

    fn queue_high_water(&self, shared: &Shared) -> usize {
        match self {
            Self::Remote { queue, .. } => queue.high_water(),
            Self::Local => shared.queue_high.load(Ordering::Relaxed),
        }
    }

    fn queue_kind(&self) -> &'static str {
        match self {
            Self::Remote { .. } => "helper_internal_remote_drain_fifo",
            Self::Local => "local_recorder_event_queue",
        }
    }

    fn remote_drain_costs(&self) -> Option<RemoteDrainQueueCosts> {
        match self {
            Self::Remote { queue, .. } => Some(queue.costs()),
            Self::Local => None,
        }
    }
}

struct EventQueue {
    _storage: ArenaBlock,
    slots: std::ptr::NonNull<Event>,
    capacity: usize,
    state: Mutex<EventQueueState>,
    changed: Condvar,
}

#[derive(Default)]
struct RemoteDrainQueueState {
    head: usize,
    tail: usize,
    len: usize,
    terminal: Option<RemoteDrainTerminal>,
    cancelled: bool,
    high_water: usize,
    full_wait_count: u64,
    full_wait_ns: u64,
    full_wait_max_ns: u64,
    elapsed_ns: u64,
    thread_cpu_ns: Option<u64>,
    started_at: Option<Instant>,
    status: RemoteDrainQueueStatus,
}

#[derive(Clone, Copy, Default, PartialEq, Eq)]
enum RemoteDrainQueueStatus {
    #[default]
    NotStarted,
    InProgress,
    CancellationRequested,
    Complete,
    Incomplete,
    Cancelled,
}

impl RemoteDrainQueueStatus {
    fn as_str(self) -> &'static str {
        match self {
            Self::NotStarted => "NOT_STARTED",
            Self::InProgress => "IN_PROGRESS",
            Self::CancellationRequested => "CANCELLATION_REQUESTED",
            Self::Complete => "COMPLETE",
            Self::Incomplete => "INCOMPLETE",
            Self::Cancelled => "CANCELLED",
        }
    }
}

#[derive(Clone, Copy)]
enum RemoteDrainTerminal {
    Drained,
    Incomplete(&'static str),
}

enum RemoteDrainPop {
    Record([u8; RECORD_BYTES]),
    Timeout,
    Drained,
    Incomplete(&'static str),
}

/// A fixed FIFO of raw worker wire records. The mutex protects both the slot
/// bytes and indices; no disk work runs while it is held.
struct RemoteDrainQueue {
    _storage: ArenaBlock,
    slots: std::ptr::NonNull<u8>,
    capacity: usize,
    state: Mutex<RemoteDrainQueueState>,
    readable: Condvar,
    writable: Condvar,
    deadline_expired: AtomicBool,
}

// SAFETY: all reads and writes to the disjoint arena slots are serialized by
// `state`; the backing ArenaBlock remains alive for the queue's lifetime.
unsafe impl Send for RemoteDrainQueue {}
// SAFETY: methods only access slots while holding the queue mutex.
unsafe impl Sync for RemoteDrainQueue {}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
pub struct RemoteDrainQueueCosts {
    /// Actor lifecycle state at the instant this snapshot was taken.
    #[serde(default = "remote_drain_status_not_recorded")]
    pub status: String,
    /// True when elapsed time is only a snapshot lower bound or the actor did
    /// not complete a full ring drain.
    #[serde(default)]
    pub partial: bool,
    pub scope: String,
    pub capacity: usize,
    pub high_water: usize,
    pub full_wait_count: u64,
    pub full_wait_ns: u64,
    pub full_wait_max_ns: u64,
    pub drain_thread_elapsed_ns: u64,
    pub drain_thread_cpu_ns: Option<u64>,
}

fn remote_drain_status_not_recorded() -> String {
    "NOT_RECORDED".into()
}

impl RemoteDrainQueue {
    fn new(arena: &Arc<TelemetryArena>, capacity: usize) -> io::Result<Self> {
        let bytes = capacity
            .checked_mul(RECORD_BYTES)
            .filter(|bytes| *bytes > 0)
            .ok_or_else(|| io::Error::other("invalid remote drain queue capacity"))?;
        let storage = arena
            .allocate_block(bytes, std::mem::align_of::<u64>())
            .map_err(|_| {
                io::Error::other("telemetry arena exhausted allocating remote drain queue")
            })?;
        let slots = std::ptr::NonNull::new(storage.as_mut_ptr())
            .ok_or_else(|| io::Error::other("null remote drain queue storage"))?;
        Ok(Self {
            _storage: storage,
            slots,
            capacity,
            state: Mutex::new(RemoteDrainQueueState::default()),
            readable: Condvar::new(),
            writable: Condvar::new(),
            deadline_expired: AtomicBool::new(false),
        })
    }

    fn lock(&self) -> std::sync::MutexGuard<'_, RemoteDrainQueueState> {
        self.state
            .lock()
            .unwrap_or_else(std::sync::PoisonError::into_inner)
    }

    fn push_record(
        &self,
        record: &[u8; RECORD_BYTES],
        mut deadline_failure: impl FnMut() -> Option<&'static str>,
    ) -> Result<(), ()> {
        let mut state = self.lock();
        let mut waited_since = None;
        while state.len == self.capacity {
            if state.cancelled || state.terminal.is_some() {
                Self::record_full_wait(&mut state, &mut waited_since);
                return Err(());
            }
            if let Some(reason) = deadline_failure() {
                state.terminal = Some(RemoteDrainTerminal::Incomplete(reason));
                self.deadline_expired.store(true, Ordering::Release);
                self.readable.notify_all();
                Self::record_full_wait(&mut state, &mut waited_since);
                return Err(());
            }
            waited_since.get_or_insert_with(Instant::now);
            let waited = self
                .writable
                .wait_timeout(state, Duration::from_millis(10))
                .unwrap_or_else(std::sync::PoisonError::into_inner);
            state = waited.0;
        }
        if state.cancelled || state.terminal.is_some() {
            Self::record_full_wait(&mut state, &mut waited_since);
            return Err(());
        }
        if let Some(reason) = deadline_failure() {
            state.terminal = Some(RemoteDrainTerminal::Incomplete(reason));
            self.deadline_expired.store(true, Ordering::Release);
            self.readable.notify_all();
            Self::record_full_wait(&mut state, &mut waited_since);
            return Err(());
        }
        Self::record_full_wait(&mut state, &mut waited_since);
        let index = state.tail;
        // SAFETY: this slot is not occupied because len < capacity. The lock
        // excludes the consumer until the full record has been copied.
        unsafe {
            std::ptr::copy_nonoverlapping(
                record.as_ptr(),
                self.slots.as_ptr().add(index * RECORD_BYTES),
                RECORD_BYTES,
            );
        }
        state.tail = (state.tail + 1) % self.capacity;
        state.len += 1;
        state.high_water = state.high_water.max(state.len);
        self.readable.notify_one();
        Ok(())
    }

    fn record_full_wait(state: &mut RemoteDrainQueueState, waited_since: &mut Option<Instant>) {
        if let Some(started) = waited_since.take() {
            let elapsed = ns(started.elapsed());
            state.full_wait_count = state.full_wait_count.saturating_add(1);
            state.full_wait_ns = state.full_wait_ns.saturating_add(elapsed);
            state.full_wait_max_ns = state.full_wait_max_ns.max(elapsed);
        }
    }

    fn pop_timeout(&self, timeout: Duration) -> RemoteDrainPop {
        let deadline = Instant::now() + timeout;
        let mut state = self.lock();
        loop {
            if state.len != 0 {
                let mut record = [0u8; RECORD_BYTES];
                let index = state.head;
                // SAFETY: len > 0 guarantees this head slot contains one
                // published record. The lock excludes the producer.
                unsafe {
                    std::ptr::copy_nonoverlapping(
                        self.slots.as_ptr().add(index * RECORD_BYTES),
                        record.as_mut_ptr(),
                        RECORD_BYTES,
                    );
                }
                state.head = (state.head + 1) % self.capacity;
                state.len -= 1;
                self.writable.notify_one();
                return RemoteDrainPop::Record(record);
            }
            if let Some(terminal) = state.terminal {
                return match terminal {
                    RemoteDrainTerminal::Drained => RemoteDrainPop::Drained,
                    RemoteDrainTerminal::Incomplete(reason) => RemoteDrainPop::Incomplete(reason),
                };
            }
            if state.cancelled {
                return RemoteDrainPop::Incomplete("REMOTE_DRAIN_CANCELLED");
            }
            let remaining = deadline.saturating_duration_since(Instant::now());
            if remaining.is_zero() {
                return RemoteDrainPop::Timeout;
            }
            let waited = self
                .readable
                .wait_timeout(state, remaining)
                .unwrap_or_else(std::sync::PoisonError::into_inner);
            state = waited.0;
            if waited.1.timed_out() && state.len == 0 && state.terminal.is_none() {
                return RemoteDrainPop::Timeout;
            }
        }
    }

    fn finish(&self, terminal: RemoteDrainTerminal, elapsed_ns: u64, thread_cpu_ns: Option<u64>) {
        let mut state = self.lock();
        if state.terminal.is_none() {
            state.terminal = Some(terminal);
        }
        state.elapsed_ns = elapsed_ns;
        state.thread_cpu_ns = thread_cpu_ns;
        state.status = match terminal {
            RemoteDrainTerminal::Drained => RemoteDrainQueueStatus::Complete,
            RemoteDrainTerminal::Incomplete(_) => RemoteDrainQueueStatus::Incomplete,
        };
        if matches!(terminal, RemoteDrainTerminal::Incomplete(_)) {
            self.deadline_expired.store(true, Ordering::Release);
        }
        self.readable.notify_all();
        self.writable.notify_all();
    }

    fn cancel(&self) {
        let mut state = self.lock();
        state.cancelled = true;
        if matches!(
            state.status,
            RemoteDrainQueueStatus::NotStarted | RemoteDrainQueueStatus::InProgress
        ) {
            state.status = RemoteDrainQueueStatus::CancellationRequested;
        }
        self.readable.notify_all();
        self.writable.notify_all();
    }

    fn deadline_expired(&self) -> bool {
        self.deadline_expired.load(Ordering::Acquire)
    }

    fn deadline_reason(&self) -> Option<&'static str> {
        match self.lock().terminal {
            Some(RemoteDrainTerminal::Incomplete(reason)) => Some(reason),
            _ => None,
        }
    }

    fn high_water(&self) -> usize {
        self.lock().high_water
    }

    fn is_cancelled(&self) -> bool {
        self.lock().cancelled
    }

    fn costs(&self) -> RemoteDrainQueueCosts {
        let state = self.lock();
        let running = matches!(
            state.status,
            RemoteDrainQueueStatus::InProgress | RemoteDrainQueueStatus::CancellationRequested
        );
        let elapsed_ns = if running {
            state
                .started_at
                .map(|started| ns(started.elapsed()))
                .unwrap_or(state.elapsed_ns)
        } else {
            state.elapsed_ns
        };
        RemoteDrainQueueCosts {
            status: state.status.as_str().to_owned(),
            partial: running
                || matches!(
                    state.status,
                    RemoteDrainQueueStatus::Incomplete | RemoteDrainQueueStatus::Cancelled
                ),
            scope: "helper_internal_raw_wire_fifo; excludes shared_ring_mapping_bytes".into(),
            capacity: self.capacity,
            high_water: state.high_water,
            full_wait_count: state.full_wait_count,
            full_wait_ns: state.full_wait_ns,
            full_wait_max_ns: state.full_wait_max_ns,
            drain_thread_elapsed_ns: elapsed_ns,
            drain_thread_cpu_ns: if running { None } else { state.thread_cpu_ns },
        }
    }

    fn mark_started(&self) {
        let mut state = self.lock();
        if state.started_at.is_none() {
            state.started_at = Some(Instant::now());
            state.status = if state.cancelled {
                RemoteDrainQueueStatus::CancellationRequested
            } else {
                RemoteDrainQueueStatus::InProgress
            };
        }
    }

    fn finish_cancelled(&self, elapsed_ns: u64, thread_cpu_ns: Option<u64>) {
        let mut state = self.lock();
        if state.status == RemoteDrainQueueStatus::CancellationRequested {
            state.elapsed_ns = elapsed_ns;
            state.thread_cpu_ns = thread_cpu_ns;
            state.status = RemoteDrainQueueStatus::Cancelled;
        }
    }
}

fn drain_remote_ring(
    mut consumer: Consumer,
    queue: Arc<RemoteDrainQueue>,
    deadlines: Arc<RemoteDeadlines>,
    shared: Arc<Shared>,
) {
    queue.mark_started();
    let started = Instant::now();
    let cpu_started = thread_cpu_ns();
    let terminal = loop {
        if queue.is_cancelled() {
            break None;
        }
        if let Some(reason) = deadlines.failure_reason() {
            shared.fail(reason);
            break Some(RemoteDrainTerminal::Incomplete(reason));
        }
        match consumer.try_pop() {
            Pop::Record(record) => {
                if queue
                    .push_record(&record, || deadlines.failure_reason())
                    .is_err()
                {
                    if let Some(reason) = queue.deadline_reason() {
                        shared.fail(reason);
                        break Some(RemoteDrainTerminal::Incomplete(reason));
                    }
                    break None;
                }
            }
            Pop::Abandoned => shared.fail("REMOTE_RING_ABANDONED_RESERVATION"),
            Pop::Drained => break Some(RemoteDrainTerminal::Drained),
            Pop::Empty | Pop::PendingReservation => {
                thread::sleep(Duration::from_micros(100));
            }
        }
    };
    let elapsed_ns = ns(started.elapsed());
    let cpu_ns = cpu_started
        .zip(thread_cpu_ns())
        .and_then(|(before, after)| after.checked_sub(before));
    if let Some(terminal) = terminal {
        queue.finish(terminal, elapsed_ns, cpu_ns);
    } else if queue.is_cancelled() {
        queue.finish_cancelled(elapsed_ns, cpu_ns);
    }
}

struct RemoteDrainWorker {
    queue: Arc<RemoteDrainQueue>,
    handle: Option<thread::JoinHandle<()>>,
}

impl RemoteDrainWorker {
    fn cancel_and_join(&mut self) -> io::Result<()> {
        self.queue.cancel();
        if let Some(handle) = self.handle.take() {
            handle
                .join()
                .map_err(|_| io::Error::other("remote drain thread panicked"))?;
        }
        Ok(())
    }
}

impl Drop for RemoteDrainWorker {
    fn drop(&mut self) {
        let _ = self.cancel_and_join();
    }
}

struct RemoteDeadlines {
    ring: Ring,
    active_deadline: Instant,
    drain_deadline: Mutex<Option<Instant>>,
    drain_timeout: Duration,
}

impl RemoteDeadlines {
    fn failure_reason(&self) -> Option<&'static str> {
        let now = Instant::now();
        if now >= self.active_deadline {
            return Some("REMOTE_RING_ACTIVE_TIMEOUT");
        }
        if self.ring.snapshot().producer_closed {
            let mut deadline = self
                .drain_deadline
                .lock()
                .unwrap_or_else(std::sync::PoisonError::into_inner);
            if deadline.is_none() {
                *deadline = now.checked_add(self.drain_timeout);
            }
            if deadline.is_some_and(|value| now >= value) {
                let snapshot = self.ring.snapshot();
                return Some(
                    if snapshot.reserved > snapshot.committed.saturating_add(snapshot.abandoned) {
                        "REMOTE_RING_PENDING_RESERVATION"
                    } else {
                        "REMOTE_RING_DRAIN_TIMEOUT"
                    },
                );
            }
        }
        None
    }
}

// All slot access occurs while `state` is locked. The slots are disjoint within
// the arena block and Event is Copy with no destructor.
unsafe impl Send for EventQueue {}
unsafe impl Sync for EventQueue {}

impl EventQueue {
    fn new(arena: &Arc<TelemetryArena>, capacity: usize) -> io::Result<Self> {
        let bytes = capacity
            .checked_mul(std::mem::size_of::<Event>())
            .filter(|size| *size > 0)
            .ok_or_else(|| {
                io::Error::new(io::ErrorKind::InvalidInput, "invalid event ring size")
            })?;
        let storage = arena
            .allocate_block(bytes, std::mem::align_of::<Event>())
            .map_err(|_| io::Error::other("telemetry arena exhausted allocating event ring"))?;
        let slots = std::ptr::NonNull::new(storage.as_mut_ptr().cast::<Event>())
            .ok_or_else(|| io::Error::other("null event ring storage"))?;
        Ok(Self {
            _storage: storage,
            slots,
            capacity,
            state: Mutex::new(EventQueueState::default()),
            changed: Condvar::new(),
        })
    }

    fn try_push(&self, event: Event) -> Result<(), Event> {
        let Ok(mut state) = self.state.lock() else {
            return Err(event);
        };
        if state.closed || state.len == self.capacity {
            return Err(event);
        }
        // SAFETY: state lock gives exclusive access; tail is in range and the
        // slot is not occupied while len < capacity.
        unsafe { self.slots.as_ptr().add(state.tail).write(event) };
        state.tail = (state.tail + 1) % self.capacity;
        state.len += 1;
        self.changed.notify_one();
        Ok(())
    }

    fn pop_timeout(&self, timeout: Duration) -> io::Result<EventPop> {
        let deadline = Instant::now() + timeout;
        let mut state = self
            .state
            .lock()
            .map_err(|_| io::Error::other("event ring lock poisoned"))?;
        loop {
            if state.len > 0 {
                let index = state.head;
                // SAFETY: the state lock proves this head slot contains an
                // initialized Event admitted by try_push and not yet popped.
                let event = unsafe { self.slots.as_ptr().add(index).read() };
                state.head = (state.head + 1) % self.capacity;
                state.len -= 1;
                return Ok(EventPop::Event(event));
            }
            if state.closed {
                return Ok(EventPop::Closed);
            }
            let remaining = deadline.saturating_duration_since(Instant::now());
            if remaining.is_zero() {
                return Ok(EventPop::Timeout);
            }
            let (next, result) = self
                .changed
                .wait_timeout(state, remaining)
                .map_err(|_| io::Error::other("event ring lock poisoned"))?;
            state = next;
            if result.timed_out() && state.len == 0 {
                return Ok(EventPop::Timeout);
            }
        }
    }

    fn close(&self) {
        if let Ok(mut state) = self.state.lock() {
            state.closed = true;
            self.changed.notify_all();
        }
    }

    fn is_closed(&self) -> bool {
        self.state.lock().map(|state| state.closed).unwrap_or(true)
    }
}

/// Stable identifier; collisions are detected and fail capture in the writer.
pub fn boundary_id(name: &str) -> u64 {
    name.bytes().fold(0xcbf29ce484222325, |h, b| {
        (h ^ u64::from(b)).wrapping_mul(0x100000001b3)
    })
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct ChunkRecord {
    pub ordinal: u64,
    pub filename: String,
    pub bytes: u64,
    pub sha256: String,
    pub events: u64,
    pub first_sequence: u64,
    pub last_sequence: u64,
}

/// Called only by the single dedicated uploader, independently of the disk writer.
/// Implementations must honor the reserved sink-buffer budget, bound each call with
/// finite transport timeouts, and never invoke instrumented workload clients.
/// Cancellation stops pending descriptors after the current bounded call returns.
pub trait ChunkSink: Send + 'static {
    /// Return a durable reference after verifying remote acceptance. A successful
    /// sink ACK permits deletion of the local chunk. Local-only mode uses no sink.
    fn persist(&mut self, path: &Path, chunk: &ChunkRecord) -> io::Result<String>;
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct UploadRecord {
    pub ordinal: u64,
    pub queued_offset_ns: u64,
    pub start_offset_ns: u64,
    pub persist_end_offset_ns: u64,
    pub persist_duration_ns: u64,
    pub ack_durable_offset_ns: Option<u64>,
    pub ack_journal_duration_ns: Option<u64>,
    pub delete_end_offset_ns: Option<u64>,
    pub delete_duration_ns: Option<u64>,
    pub uploader_thread_id: u64,
    pub outcome: String,
    pub error: Option<String>,
}

/// Per durable chunk; collector accounting never re-enters the workload recorder.
#[derive(Clone, Copy, Debug, Default, Serialize, Deserialize)]
pub struct ChunkControlRecord {
    pub ordinal: u64,
    pub writer_thread_id: u64,
    pub first_buffered_offset_ns: u64,
    pub seal_start_offset_ns: u64,
    pub durable_offset_ns: u64,
    pub actual_buffer_age_ns: u64,
    pub event_encoding_calls: u64,
    pub event_encoding_ns: u64,
    pub max_event_encoding_ns: u64,
    /// Legacy schema-3 numeric field. Remote captures use zero when queue age
    /// cannot be measured across processes and set the availability field false.
    #[serde(default)]
    pub max_observed_event_queue_age_ns: u64,
    #[serde(default)]
    pub max_observed_event_queue_age_available: Option<bool>,
    pub file_create_ns: u64,
    pub file_write_ns: u64,
    pub file_sync_ns: u64,
    pub file_close_ns: u64,
    pub chunk_hash_ns: u64,
    pub index_encode_write_sync_ns: u64,
    pub directory_sync_ns: u64,
}

struct CappedWriter<'a, W> {
    inner: &'a mut W,
    remaining: u64,
}

impl<W: Write> Write for CappedWriter<'_, W> {
    fn write(&mut self, bytes: &[u8]) -> io::Result<usize> {
        if bytes.len() as u64 > self.remaining {
            return Err(io::Error::other(
                "trace index serialization byte cap exceeded",
            ));
        }
        self.inner.write_all(bytes)?;
        self.remaining -= bytes.len() as u64;
        Ok(bytes.len())
    }

    fn flush(&mut self) -> io::Result<()> {
        self.inner.flush()
    }
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
pub struct ChunkCommitterCosts {
    pub scope: String,
    pub request_channel_capacity: usize,
    pub in_flight_commit_limit: usize,
    pub result_channel_capacity: usize,
    pub in_flight_commit_high_water: usize,
    pub chunk_buffer_count: usize,
    pub chunk_buffer_capacity_bytes: usize,
    pub committed_chunks: u64,
    pub writer_wait_count: u64,
    pub writer_wait_ns: u64,
    pub writer_wait_max_ns: u64,
    pub thread_elapsed_ns: u64,
    pub thread_cpu_ns: Option<u64>,
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
pub struct CollectorCosts {
    pub clock_domain: String,
    pub accounting: String,
    pub writer_thread_cpu_ns: Option<u64>,
    pub uploader_thread_cpu_ns: Option<u64>,
    pub writer_elapsed_ns: u64,
    pub final_uploader_join_ns: u64,
    /// Helper-internal bounded handoff costs. This is distinct from the
    /// shared worker ring mapping and worker-side producer wait metrics.
    #[serde(default)]
    pub remote_drain_queue: Option<RemoteDrainQueueCosts>,
    #[serde(default)]
    pub chunk_committer: Option<ChunkCommitterCosts>,
    pub chunks: Vec<ChunkControlRecord>,
}

/// Compact key storage for live metadata. Most keys fit inline; longer keys
/// retain their exact UTF-8 bytes in the producer arena. This keeps the slot
/// table independent of the 512-byte maximum while preserving lexical order.
#[derive(Clone, Debug)]
enum MetadataKey {
    Inline {
        len: u8,
        bytes: [u8; INLINE_METADATA_KEY_BYTES],
    },
    Arena(Arc<ArenaBlock>),
    /// Historical summaries had no key-length limit. Keep those keys readable
    /// while live instrumentation continues to reject keys above 512 bytes.
    Owned(String),
}

impl MetadataKey {
    fn valid_live_bytes(bytes: &[u8]) -> bool {
        bytes.len() <= MAX_METADATA_KEY_BYTES && std::str::from_utf8(bytes).is_ok()
    }

    fn from_live_bytes(
        arena: &Arc<TelemetryArena>,
        bytes: &[u8],
    ) -> Result<Option<Self>, crate::arena::ArenaError> {
        if !Self::valid_live_bytes(bytes) {
            return Ok(None);
        }
        if bytes.len() <= INLINE_METADATA_KEY_BYTES {
            let mut inline = [0; INLINE_METADATA_KEY_BYTES];
            inline[..bytes.len()].copy_from_slice(bytes);
            return Ok(Some(Self::Inline {
                len: bytes.len() as u8,
                bytes: inline,
            }));
        }
        let mut block = arena.allocate_block(bytes.len(), 1)?;
        block.as_mut_slice().copy_from_slice(bytes);
        Ok(Some(Self::Arena(Arc::new(block))))
    }

    fn inline_probe(bytes: &[u8]) -> Option<Self> {
        if bytes.len() > INLINE_METADATA_KEY_BYTES || std::str::from_utf8(bytes).is_err() {
            return None;
        }
        let mut inline = [0; INLINE_METADATA_KEY_BYTES];
        inline[..bytes.len()].copy_from_slice(bytes);
        Some(Self::Inline {
            len: bytes.len() as u8,
            bytes: inline,
        })
    }

    fn control_storage_bytes_for_len(len: usize) -> usize {
        let compact = std::mem::size_of::<Self>();
        if len <= INLINE_METADATA_KEY_BYTES {
            compact
        } else {
            compact.saturating_add(len)
        }
    }

    fn control_storage_bytes(&self) -> usize {
        match self {
            Self::Inline { .. } => std::mem::size_of::<Self>(),
            Self::Arena(bytes) => std::mem::size_of::<Self>().saturating_add(bytes.len()),
            Self::Owned(value) => {
                std::mem::size_of::<Self>().saturating_add(value.capacity().saturating_add(1))
            }
        }
    }

    fn from_historical_string(value: String) -> Self {
        Self::inline_probe(value.as_bytes()).unwrap_or(Self::Owned(value))
    }

    fn as_str(&self) -> &str {
        match self {
            Self::Inline { len, bytes } => {
                // SAFETY: construction validates UTF-8 and deserialization uses
                // the same constructor.
                unsafe { std::str::from_utf8_unchecked(&bytes[..usize::from(*len)]) }
            }
            Self::Arena(bytes) => {
                // SAFETY: live construction validates UTF-8 before retaining
                // this immutable arena block.
                unsafe { std::str::from_utf8_unchecked(bytes.as_slice()) }
            }
            Self::Owned(value) => value,
        }
    }
}

impl PartialEq for MetadataKey {
    fn eq(&self, other: &Self) -> bool {
        self.as_str() == other.as_str()
    }
}
impl Eq for MetadataKey {}

impl Borrow<str> for MetadataKey {
    fn borrow(&self) -> &str {
        self.as_str()
    }
}

/*
 * Keep ordering by the JSON key text to preserve the historical BTreeMap
 * serialization order even when an old key uses the owned compatibility path.
 */
impl Ord for MetadataKey {
    fn cmp(&self, other: &Self) -> std::cmp::Ordering {
        self.as_str().cmp(other.as_str())
    }
}
impl PartialOrd for MetadataKey {
    fn partial_cmp(&self, other: &Self) -> Option<std::cmp::Ordering> {
        Some(self.cmp(other))
    }
}

#[derive(Clone, Debug)]
enum MetadataValue {
    /// Compatibility path for the existing owned API.
    Owned(serde_json::Value),
    /// Compact JSON serialized directly into this invocation's recorder arena.
    Arena(Arc<ArenaBlock>),
}

impl MetadataValue {
    fn equals_value(&self, value: &serde_json::Value) -> bool {
        match self {
            Self::Owned(existing) => existing == value,
            Self::Arena(bytes) => serde_json::from_slice::<serde_json::Value>(bytes.as_slice())
                .is_ok_and(|existing| existing == *value),
        }
    }

    /// Compare a bounded serialized value using serde_json's historical
    /// semantic equality (object key order is ignored). The caller enforces
    /// `MAX_METADATA_ENTRY_BYTES` before this can be reached.
    fn equals_json_bytes(&self, bytes: &[u8]) -> bool {
        if let Self::Arena(existing) = self {
            if existing.as_slice() == bytes {
                return true;
            }
        }
        serde_json::from_slice::<serde_json::Value>(bytes)
            .is_ok_and(|value| self.equals_value(&value))
    }
}

struct JsonCompareWriter<'a> {
    expected: &'a [u8],
    offset: usize,
    equal: bool,
}

impl Write for JsonCompareWriter<'_> {
    fn write(&mut self, bytes: &[u8]) -> io::Result<usize> {
        let end = self.offset.saturating_add(bytes.len());
        if end > self.expected.len() || self.expected.get(self.offset..end) != Some(bytes) {
            self.equal = false;
        }
        self.offset = end;
        Ok(bytes.len())
    }

    fn flush(&mut self) -> io::Result<()> {
        Ok(())
    }
}

fn serializes_identically<T: Serialize + ?Sized>(value: &T, expected: &[u8]) -> bool {
    let mut writer = JsonCompareWriter {
        expected,
        offset: 0,
        equal: true,
    };
    serde_json::to_writer(&mut writer, value).is_ok()
        && writer.equal
        && writer.offset == expected.len()
}

impl Serialize for MetadataValue {
    fn serialize<S: Serializer>(&self, serializer: S) -> Result<S::Ok, S::Error> {
        match self {
            Self::Owned(value) => value.serialize(serializer),
            Self::Arena(bytes) => {
                let text = std::str::from_utf8(bytes.as_slice()).map_err(S::Error::custom)?;
                let raw: &serde_json::value::RawValue =
                    serde_json::from_str(text).map_err(S::Error::custom)?;
                raw.serialize(serializer)
            }
        }
    }
}

/// Metadata with the same JSON-object wire representation as the historical
/// `BTreeMap<String, Value>`. Live borrowed entries keep raw JSON in the arena;
/// deserialized entries remain owned Values for compatibility.
#[derive(Clone, Debug, Default)]
pub struct MetadataMap {
    entries: BTreeMap<MetadataKey, MetadataValue>,
}

impl MetadataMap {
    pub fn contains_key(&self, key: &str) -> bool {
        self.entries.contains_key(key)
    }

    pub fn len(&self) -> usize {
        self.entries.len()
    }

    pub fn is_empty(&self) -> bool {
        self.entries.is_empty()
    }
}

impl Serialize for MetadataMap {
    fn serialize<S: Serializer>(&self, serializer: S) -> Result<S::Ok, S::Error> {
        let mut map = serializer.serialize_map(Some(self.entries.len()))?;
        for (key, value) in &self.entries {
            map.serialize_entry(key.as_str(), value)?;
        }
        map.end()
    }
}

impl<'de> Deserialize<'de> for MetadataMap {
    fn deserialize<D: serde::Deserializer<'de>>(deserializer: D) -> Result<Self, D::Error> {
        let owned = BTreeMap::<String, serde_json::Value>::deserialize(deserializer)?;
        let mut entries = BTreeMap::new();
        for (key, value) in owned {
            let key = MetadataKey::from_historical_string(key);
            entries.insert(key, MetadataValue::Owned(value));
        }
        Ok(Self { entries })
    }
}

struct KeyBuffer {
    bytes: [u8; MAX_METADATA_KEY_BYTES],
    len: usize,
}
impl KeyBuffer {
    fn new() -> Self {
        Self {
            bytes: [0; MAX_METADATA_KEY_BYTES],
            len: 0,
        }
    }
    fn as_bytes(&self) -> &[u8] {
        &self.bytes[..self.len]
    }
    fn as_str(&self) -> &str {
        // `KeyBuffer` is written through `fmt::Write::write_str`, so its bytes
        // are valid UTF-8 by construction.
        unsafe { std::str::from_utf8_unchecked(self.as_bytes()) }
    }
}
impl std::fmt::Write for KeyBuffer {
    fn write_str(&mut self, value: &str) -> std::fmt::Result {
        let end = self.len.checked_add(value.len()).ok_or(std::fmt::Error)?;
        if end > self.bytes.len() {
            return Err(std::fmt::Error);
        }
        self.bytes[self.len..end].copy_from_slice(value.as_bytes());
        self.len = end;
        Ok(())
    }
}

#[derive(Default)]
struct CountingWriter {
    bytes: usize,
    limit: usize,
}
impl Write for CountingWriter {
    fn write(&mut self, bytes: &[u8]) -> io::Result<usize> {
        let next = self
            .bytes
            .checked_add(bytes.len())
            .filter(|next| *next <= self.limit)
            .ok_or_else(|| io::Error::other("metadata serialization cap exceeded"))?;
        self.bytes = next;
        Ok(bytes.len())
    }
    fn flush(&mut self) -> io::Result<()> {
        Ok(())
    }
}

struct ArenaSliceWriter<'a> {
    bytes: &'a mut [u8],
    offset: usize,
}
impl Write for ArenaSliceWriter<'_> {
    fn write(&mut self, input: &[u8]) -> io::Result<usize> {
        let end = self
            .offset
            .checked_add(input.len())
            .filter(|end| *end <= self.bytes.len())
            .ok_or_else(|| io::Error::other("metadata arena slice exhausted"))?;
        self.bytes[self.offset..end].copy_from_slice(input);
        self.offset = end;
        Ok(input.len())
    }
    fn flush(&mut self) -> io::Result<()> {
        Ok(())
    }
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct TraceSummary {
    pub schema_version: u32,
    pub invocation_id: String,
    pub enabled: bool,
    pub complete: bool,
    pub failure_reasons: Vec<String>,
    pub attempted_events: u64,
    #[serde(default)]
    pub encoded_events: u64,
    pub written_events: u64,
    #[serde(default)]
    pub writer_pipeline_schema_version: u8,
    #[serde(default)]
    pub written_events_scope: String,
    pub rejected_events: u64,
    pub open_spans: u64,
    pub producer_wait_count: u64,
    pub producer_wait_ns: u64,
    pub producer_max_wait_ns: u64,
    pub clock_origin_unix_ns: String,
    /// Whether the event offsets in the capture can be anchored to a known
    /// worker monotonic/UTC origin. Empty origins are unavailable, not local.
    #[serde(default)]
    pub event_clock_origin_available: bool,
    pub record_bytes: usize,
    pub configured_memory_budget_bytes: usize,
    /// Reservation ledger snapshot. The recorder reservation represents the
    /// same fixed arena backing reported below; do not add the two numbers.
    /// Other classes remain logical reservations until their allocations are
    /// migrated, so this is not proof of the aggregate 64 MiB heap bound.
    #[serde(default)]
    pub telemetry_pool: Option<PoolSnapshot>,
    /// Capacity of this invocation's actual recorder arena allocation. Its
    /// bytes are covered by the Recorder pool reservation, not additional to it.
    #[serde(default)]
    pub telemetry_arena_capacity_bytes: usize,
    /// Bump-allocation high water for arena-backed ring, chunk/index, and
    /// registry records; excludes terminal output materialization and other
    /// telemetry-owned heaps.
    #[serde(default)]
    pub telemetry_arena_used_bytes: usize,
    /// Remote worker-side fixed arena and shared map are reported separately
    /// from this helper process's arena; they are not added to helper RSS here.
    #[serde(default)]
    pub remote_producer_arena_bytes: Option<usize>,
    #[serde(default)]
    pub shared_ring_mapping_bytes: Option<usize>,
    /// None only when reading an older archive that did not record this policy.
    #[serde(default)]
    pub configured_producer_wait_ms: Option<u64>,
    pub queue_capacity: usize,
    /// Identifies the queue represented by queue_capacity/high-water fields.
    #[serde(default)]
    pub queue_kind: String,
    #[serde(default)]
    pub bounded_chunk_index_capacity: usize,
    /// Fixed arena-backed slots available to live metadata retention.
    #[serde(default)]
    pub bounded_metadata_registry_capacity: usize,
    /// High-water includes producer reservations and a popped event awaiting the writer's
    /// counter decrement. It is not exact stored queue occupancy. The queue itself remains
    /// bounded to queue_capacity even when this diagnostic exceeds that capacity.
    pub queue_high_water_events: usize,
    /// False means this helper-side remote FIFO reports exact stored occupancy;
    /// true means the local recorder counter includes producer reservations and
    /// an event popped before its writer-side counter decrement.
    #[serde(default)]
    pub queue_high_water_includes_inflight_reservations: Option<bool>,
    pub local_spool_high_water_bytes: u64,
    pub sink_duration_ns: u64,
    pub sink_acknowledgements: Vec<String>,
    #[serde(default)]
    pub sink_uploads: Vec<UploadRecord>,
    #[serde(default)]
    pub upload_queue_capacity: usize,
    #[serde(default)]
    pub upload_descriptor_reservation_bytes: usize,
    #[serde(default)]
    pub control_reserved_bytes: usize,
    #[serde(default)]
    pub local_spool_remaining_bytes: u64,
    #[serde(default)]
    pub collector_costs: CollectorCosts,
    pub chunks: Vec<ChunkRecord>,
    pub boundaries: BTreeMap<u64, String>,
    pub metadata: MetadataMap,
}
struct Shared {
    config: TraceConfig,
    start: Instant,
    unix_ns: String,
    queue: Option<Arc<EventQueue>>,
    remote_ring: Option<Ring>,
    remote_boundaries: Mutex<Option<RemoteBoundaryTable>>,
    arena: Arc<TelemetryArena>,
    failed: AtomicBool,
    sealed: AtomicBool,
    active_producers: AtomicUsize,
    remote_admission_gate: AtomicU64,
    remote_mutations_aborted: AtomicBool,
    upload_cancelled: AtomicBool,
    spool_bytes: AtomicU64,
    spool_high: AtomicU64,
    sequence: AtomicU64,
    span: AtomicU64,
    open: AtomicU64,
    rejected: AtomicU64,
    queued: AtomicUsize,
    queue_high: AtomicUsize,
    wait_count: AtomicU64,
    wait_ns: AtomicU64,
    max_wait_ns: AtomicU64,
    reasons: Mutex<FailureReasonTable>,
    metadata: Mutex<ArenaMetadataRegistry>,
    metadata_bytes: AtomicUsize,
    queue_capacity: usize,
    max_chunks: usize,
    boundary_capacity: usize,
    nodes: Mutex<NodeRegistry>,
    next_dynamic_node: AtomicU64,
    _pool_lease: Option<PoolLease>,
}

struct ActiveProducer<'a> {
    shared: &'a Shared,
    counted: bool,
    remote_gate: bool,
}

impl Drop for ActiveProducer<'_> {
    fn drop(&mut self) {
        if self.counted {
            self.shared.active_producers.fetch_sub(1, Ordering::AcqRel);
        }
        if self.remote_gate {
            self.shared
                .remote_admission_gate
                .fetch_sub(1, Ordering::AcqRel);
        }
    }
}

impl Shared {
    fn fail(&self, reason: &str) {
        self.failed.store(true, Ordering::Release);
        if let Some(ring) = &self.remote_ring {
            ring.mark_incomplete();
        }
        if let Ok(mut reasons) = self.reasons.lock() {
            if reasons.record(reason).is_err() {
                // Failure reporting itself exhausted its fixed arena storage.
                // The primary failed bit remains authoritative.
                self.failed.store(true, Ordering::Release);
            }
        }
    }

    fn fail_after_seal(&self, reason: &str) {
        self.failed.store(true, Ordering::Release);
        if let Some(ring) = &self.remote_ring {
            ring.mark_incomplete();
        }
        if let Ok(mut reasons) = self.reasons.try_lock() {
            let _ = reasons.record(reason);
        }
    }

    fn remote_mutation_aborted(&self, reason: &str) -> bool {
        if self.remote_ring.is_some() && self.remote_mutations_aborted.load(Ordering::Acquire) {
            self.fail_after_seal(reason);
            true
        } else {
            false
        }
    }
    fn reserve_control(&self, bytes: usize) -> bool {
        // At most one third is live bookkeeping; another third covers final index
        // cloning and the final third is retained for failure/control/sampler work.
        let limit = self.config.control_reserve_bytes / 3;
        let result = self
            .metadata_bytes
            .fetch_update(Ordering::AcqRel, Ordering::Relaxed, |old| {
                old.checked_add(bytes).filter(|&new| new <= limit)
            });
        if result.is_err() {
            self.fail("CONTROL_MEMORY_BUDGET_EXCEEDED");
            false
        } else {
            true
        }
    }
}
fn value_cost(value: &serde_json::Value, ceiling: usize) -> Option<usize> {
    let mut cost = 256usize;
    let mut add = |bytes: usize| {
        cost = cost.checked_add(bytes)?;
        (cost <= ceiling).then_some(())
    };
    match value {
        serde_json::Value::String(s) => add(s.capacity())?,
        serde_json::Value::Array(values) => {
            for value in values {
                add(value_cost(value, ceiling)?)?;
            }
        }
        serde_json::Value::Object(values) => {
            for (key, value) in values {
                add(key.capacity())?;
                add(value_cost(value, ceiling)?)?;
            }
        }
        _ => {}
    }
    Some(cost)
}

#[derive(Clone)]
pub struct TraceContext {
    shared: Arc<Shared>,
    ids: Ids,
    parent: u64,
}
impl std::fmt::Debug for TraceContext {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.debug_struct("TraceContext")
            .field("invocation", &self.shared.config.invocation_id)
            .field("ids", &self.ids)
            .finish()
    }
}
thread_local! {static CURRENT:RefCell<Option<TraceContext>>=const {RefCell::new(None)};}
pub fn current() -> Option<TraceContext> {
    CURRENT.with(|c| c.borrow().clone())
}

pub struct EnterGuard {
    previous: Option<TraceContext>,
    _not_send: PhantomData<Rc<()>>,
}
impl Drop for EnterGuard {
    fn drop(&mut self) {
        let prior = self.previous.take();
        CURRENT.with(|c| *c.borrow_mut() = prior);
    }
}
impl TraceContext {
    pub fn enabled(&self) -> bool {
        self.shared.config.enabled
            && !self.shared.failed.load(Ordering::Acquire)
            && !self.shared.sealed.load(Ordering::Acquire)
    }
    pub fn invocation_id(&self) -> &str {
        &self.shared.config.invocation_id
    }
    pub fn enter(&self) -> EnterGuard {
        EnterGuard {
            previous: CURRENT.with(|c| {
                c.replace(if self.enabled() {
                    Some(self.clone())
                } else {
                    None
                })
            }),
            _not_send: PhantomData,
        }
    }
    pub fn with_ids(&self, ids: Ids) -> Self {
        Self {
            shared: self.shared.clone(),
            ids: self.ids.overlay(ids),
            parent: self.parent,
        }
    }
    /// Allocate a unique identity within this invocation without retaining a map.
    pub fn allocate_identity(&self) -> u64 {
        self.shared.span.fetch_add(1, Ordering::Relaxed)
    }
    /// Replace scope IDs explicitly, including clearing non-applicable finer scopes.
    pub fn with_exact_ids(&self, ids: Ids) -> Self {
        Self {
            shared: self.shared.clone(),
            ids,
            parent: self.parent,
        }
    }
    pub fn ids(&self) -> Ids {
        self.ids
    }
    pub fn child_task(&self) -> Self {
        self.with_ids(Ids {
            task: Some(self.shared.span.fetch_add(1, Ordering::Relaxed)),
            ..Ids::default()
        })
    }
    pub fn mark_incomplete(&self, reason: &str) {
        if self.shared.remote_ring.is_none() {
            self.shared.fail(reason);
            return;
        }
        let Some(_active) = self.admit_remote_mutation("MARK_INCOMPLETE_AFTER_SEAL") else {
            return;
        };
        self.shared.fail(reason);
    }
    /// Legacy owned metadata path. The caller has already allocated `String`
    /// and `Value` before this method can enforce its retention caps; it is not
    /// part of the strict arena-backed metadata path.
    pub fn metadata(&self, key: impl Into<String>, value: serde_json::Value) {
        let _allocations = telemetry_fixed_heap::AllocationScope::enter();
        let Some(_active) = self.admit_remote_mutation("METADATA_AFTER_SEAL") else {
            return;
        };
        let key = key.into();
        if !MetadataKey::valid_live_bytes(key.as_bytes()) {
            self.shared.fail("METADATA_KEY_CAP_EXCEEDED");
            return;
        }
        // Reject oversized retained payloads before adding them to the shared index.
        // The caller may already own the input Value; this bound controls recorder retention.
        let Some(value_bytes) = value_cost(&value, MAX_METADATA_ENTRY_BYTES) else {
            self.shared.fail("METADATA_VALUE_CAP_EXCEEDED");
            return;
        };
        if self.shared.remote_mutation_aborted("METADATA_AFTER_SEAL") {
            return;
        }
        let size = MetadataKey::control_storage_bytes_for_len(key.len())
            .saturating_add(value_bytes)
            .saturating_add(METADATA_ENTRY_CONTROL_OVERHEAD);
        if size > MAX_METADATA_ENTRY_BYTES {
            self.shared.fail("METADATA_VALUE_CAP_EXCEEDED");
            return;
        }
        if let Ok(map) = self.shared.metadata.lock() {
            if map
                .get_str(&key)
                .is_some_and(|existing| existing.equals_value(&value))
            {
                return;
            }
            if !map.contains_key_str(&key) && map.len() >= map.capacity() {
                self.shared.fail("METADATA_ENTRY_CAP_EXCEEDED");
                return;
            }
        }
        if !self.shared.reserve_control(size) {
            return;
        }
        let key = match MetadataKey::from_live_bytes(&self.shared.arena, key.as_bytes()) {
            Ok(Some(key)) => key,
            Ok(None) => {
                self.shared.fail("METADATA_KEY_CAP_EXCEEDED");
                return;
            }
            Err(_) => {
                self.shared.fail("METADATA_ARENA_EXHAUSTED");
                return;
            }
        };
        if let Ok(mut m) = self.shared.metadata.lock() {
            if !m.insert(key, MetadataValue::Owned(value)) {
                self.shared.fail("METADATA_ENTRY_CAP_EXCEEDED");
            }
        } else {
            self.shared.fail("METADATA_LOCK_POISONED");
        }
    }

    /// Record borrowed metadata without constructing a caller-owned JSON
    /// `Value` or heap `String` key. The key is formatted into a fixed stack
    /// buffer; a counting pass establishes the exact payload size, then a
    /// second pass writes JSON directly into this recorder's arena.
    ///
    /// Exact serialized duplicates use a bounded, allocation-free byte compare.
    /// If serialization differs, the legacy semantic fallback parses JSON Values
    /// so object key ordering and serde_json numeric equality remain unchanged.
    /// The final TraceSummary retains the arena bytes and serializes them as
    /// raw JSON, preserving the historical object-shaped wire schema.
    pub fn metadata_ref<K, T>(&self, key: K, value: &T)
    where
        K: std::fmt::Display,
        T: Serialize + ?Sized,
    {
        let _allocations = telemetry_fixed_heap::AllocationScope::enter();
        let Some(_active) = self.admit_remote_mutation("METADATA_AFTER_SEAL") else {
            return;
        };
        let mut key_buffer = KeyBuffer::new();
        if std::fmt::write(&mut key_buffer, format_args!("{key}")).is_err() {
            self.shared.fail("METADATA_KEY_CAP_EXCEEDED");
            return;
        }
        if !MetadataKey::valid_live_bytes(key_buffer.as_bytes()) {
            self.shared.fail("METADATA_KEY_CAP_EXCEEDED");
            return;
        }

        let value_limit = MAX_METADATA_ENTRY_BYTES
            .saturating_sub(key_buffer.len)
            .saturating_sub(256);
        let mut counting = CountingWriter {
            bytes: 0,
            limit: value_limit,
        };
        if serde_json::to_writer(&mut counting, value).is_err() || counting.bytes == 0 {
            self.shared.fail("METADATA_VALUE_CAP_EXCEEDED");
            return;
        }
        if self.shared.remote_mutation_aborted("METADATA_AFTER_SEAL") {
            return;
        }
        let retained_size = MetadataKey::control_storage_bytes_for_len(key_buffer.len)
            .saturating_add(counting.bytes)
            .saturating_add(METADATA_ENTRY_CONTROL_OVERHEAD);
        if retained_size > MAX_METADATA_ENTRY_BYTES {
            self.shared.fail("METADATA_VALUE_CAP_EXCEEDED");
            return;
        }

        // Fast path for an already-recorded key. We count first so that a
        // compatibility Value fallback is bounded by the metadata byte cap.
        let existing = match self.shared.metadata.lock() {
            Ok(map) => map.get_str(key_buffer.as_str()).cloned(),
            Err(_) => {
                self.shared.fail("METADATA_LOCK_POISONED");
                return;
            }
        };
        if let Some(existing) = existing {
            if let MetadataValue::Arena(bytes) = &existing {
                if serializes_identically(value, bytes.as_slice()) {
                    return;
                }
            }
            if serde_json::to_value(value).is_ok_and(|candidate| existing.equals_value(&candidate))
            {
                return;
            }
        }

        {
            let map = match self.shared.metadata.lock() {
                Ok(map) => map,
                Err(_) => {
                    self.shared.fail("METADATA_LOCK_POISONED");
                    return;
                }
            };
            if !map.contains_key_str(key_buffer.as_str()) && map.len() >= map.capacity() {
                self.shared.fail("METADATA_ENTRY_CAP_EXCEEDED");
                return;
            }
        }
        if !self.shared.reserve_control(retained_size) {
            return;
        }

        let key = match MetadataKey::from_live_bytes(&self.shared.arena, key_buffer.as_bytes()) {
            Ok(Some(key)) => key,
            Ok(None) => {
                self.shared.fail("METADATA_KEY_CAP_EXCEEDED");
                return;
            }
            Err(_) => {
                self.shared.fail("METADATA_ARENA_EXHAUSTED");
                return;
            }
        };

        let mut block = match self.shared.arena.allocate_block(counting.bytes, 1) {
            Ok(block) => block,
            Err(_) => {
                self.shared.fail("METADATA_ARENA_EXHAUSTED");
                return;
            }
        };
        let mut writer = ArenaSliceWriter {
            bytes: block.as_mut_slice(),
            offset: 0,
        };
        if serde_json::to_writer(&mut writer, value).is_err() || writer.offset != counting.bytes {
            self.shared.fail("METADATA_SERIALIZATION_FAILED");
            return;
        }
        drop(writer);

        if self.shared.remote_mutation_aborted("METADATA_AFTER_SEAL") {
            return;
        }

        match self.shared.metadata.lock() {
            Ok(mut map) => {
                if let Some(previous) = map.get(&key) {
                    if previous.equals_json_bytes(block.as_slice()) {
                        return;
                    }
                } else if map.len() >= map.capacity() {
                    self.shared.fail("METADATA_ENTRY_CAP_EXCEEDED");
                    return;
                }
                if !map.insert(key, MetadataValue::Arena(Arc::new(block))) {
                    self.shared.fail("METADATA_ENTRY_CAP_EXCEEDED");
                }
            }
            Err(_) => self.shared.fail("METADATA_LOCK_POISONED"),
        }
    }
    pub fn register_node(&self, address: usize, id: u64) {
        let _allocations = telemetry_fixed_heap::AllocationScope::enter();
        let Some(_active) = self.admit_remote_mutation("NODE_REGISTRY_AFTER_SEAL") else {
            return;
        };
        if let Ok(mut m) = self.shared.nodes.lock() {
            if m.insert(address, id).is_err() {
                self.shared.fail("NODE_REGISTRY_CAP_EXCEEDED");
            }
        } else {
            self.shared.fail("NODE_REGISTRY_LOCK_POISONED");
        }
    }
    pub fn node_for(&self, address: usize) -> u64 {
        let _allocations = telemetry_fixed_heap::AllocationScope::enter();
        let Some(_active) = self.admit_remote_mutation("NODE_REGISTRY_AFTER_SEAL") else {
            return ABSENT;
        };
        let mut map = self.shared.nodes.lock().expect("node registry lock");
        if let Some(id) = map.get(address) {
            return id;
        }
        let id = self
            .shared
            .next_dynamic_node
            .fetch_add(1, Ordering::Relaxed);
        if map.insert(address, id).is_err() {
            self.shared.fail("NODE_REGISTRY_CAP_EXCEEDED");
            ABSENT
        } else {
            id
        }
    }
    fn offset(&self) -> u64 {
        ns(self.shared.start.elapsed())
    }

    fn admit_remote_mutation(&self, late_reason: &str) -> Option<ActiveProducer<'_>> {
        if self.shared.remote_ring.is_none() {
            return Some(ActiveProducer {
                shared: &self.shared,
                counted: false,
                remote_gate: false,
            });
        }
        if !self.admit_remote_operation() {
            self.shared.fail_after_seal(late_reason);
            return None;
        }
        Some(ActiveProducer {
            shared: &self.shared,
            counted: false,
            remote_gate: true,
        })
    }

    fn admit_remote_operation(&self) -> bool {
        let mut observed = self.shared.remote_admission_gate.load(Ordering::Acquire);
        let mut test_pause_used = false;
        loop {
            if observed & REMOTE_ADMISSION_CLOSED != 0
                || observed & REMOTE_ADMISSION_COUNT_MASK == REMOTE_ADMISSION_COUNT_MASK
            {
                return false;
            }
            #[cfg(test)]
            if !test_pause_used {
                test_pause_used = true;
                if let Some(gate) = &self.shared.config.test_remote_admission_gate {
                    if let Some(entered) = gate.entered.lock().unwrap().take() {
                        let _ = entered.send(());
                        let _ = gate
                            .release
                            .lock()
                            .unwrap()
                            .recv_timeout(Duration::from_secs(5));
                    }
                }
            }
            #[cfg(not(test))]
            let _ = &mut test_pause_used;
            match self.shared.remote_admission_gate.compare_exchange_weak(
                observed,
                observed + 1,
                Ordering::AcqRel,
                Ordering::Acquire,
            ) {
                Ok(_) => return true,
                Err(actual) => observed = actual,
            }
        }
    }
    fn emit(
        &self,
        boundary: &'static str,
        kind: Kind,
        outcome: Outcome,
        span: u64,
        a: u64,
        b: u64,
        cpu: u64,
        duration: u64,
    ) {
        if !self.shared.config.enabled {
            return;
        }
        if self.shared.remote_ring.is_some() {
            let Some(_active) = self.admit_remote_mutation("EVENT_AFTER_SEAL") else {
                self.shared.sequence.fetch_add(1, Ordering::Relaxed);
                self.shared.rejected.fetch_add(1, Ordering::Relaxed);
                return;
            };
            self.emit_admitted(boundary, kind, outcome, span, a, b, cpu, duration);
        } else {
            if self.shared.sealed.load(Ordering::Acquire) {
                self.shared.sequence.fetch_add(1, Ordering::Relaxed);
                self.shared.fail_after_seal("EVENT_AFTER_SEAL");
                self.shared.rejected.fetch_add(1, Ordering::Relaxed);
                return;
            }
            self.shared.active_producers.fetch_add(1, Ordering::AcqRel);
            let _active = ActiveProducer {
                shared: &self.shared,
                counted: true,
                remote_gate: false,
            };
            if self.shared.sealed.load(Ordering::Acquire) {
                self.shared.sequence.fetch_add(1, Ordering::Relaxed);
                self.shared.fail_after_seal("EVENT_AFTER_SEAL");
                self.shared.rejected.fetch_add(1, Ordering::Relaxed);
                return;
            }
            self.emit_admitted(boundary, kind, outcome, span, a, b, cpu, duration);
        }
    }

    fn emit_admitted(
        &self,
        boundary: &'static str,
        kind: Kind,
        outcome: Outcome,
        span: u64,
        a: u64,
        b: u64,
        cpu: u64,
        duration: u64,
    ) {
        let sequence = self.shared.sequence.fetch_add(1, Ordering::Relaxed);
        if self.shared.sealed.load(Ordering::Acquire) {
            self.shared.fail("EVENT_AFTER_SEAL");
            self.shared.rejected.fetch_add(1, Ordering::Relaxed);
            return;
        }
        if self.shared.failed.load(Ordering::Acquire) {
            self.shared.rejected.fetch_add(1, Ordering::Relaxed);
            return;
        }
        let mut event = Event {
            sequence,
            offset_ns: self.offset(),
            thread_id: thread_id(),
            span,
            parent: self.parent,
            boundary,
            kind,
            outcome,
            ids: self.ids,
            value_a: a,
            value_b: b,
            cpu_ns: cpu,
            duration_ns: duration,
        };
        let start = Instant::now();
        let mut waited = false;
        if let Some(ring) = &self.shared.remote_ring {
            let boundary_result = self
                .shared
                .remote_boundaries
                .lock()
                .map_err(|_| BoundaryInsertError::Full)
                .and_then(|mut registry| {
                    registry
                        .as_mut()
                        .ok_or(BoundaryInsertError::Full)?
                        .insert_or_check(boundary_id(event.boundary), event.boundary)
                });
            if let Err(error) = boundary_result {
                self.shared.fail(match error {
                    BoundaryInsertError::Collision => "BOUNDARY_ID_COLLISION",
                    BoundaryInsertError::Full => "TRACE_BOUNDARY_DICTIONARY_CAP_EXCEEDED",
                });
                self.shared.rejected.fetch_add(1, Ordering::Relaxed);
                return;
            }
            let mut encoded = [0u8; RECORD_BYTES];
            event.record().encode_into(&mut encoded);
            let wait = Duration::from_millis(self.shared.config.producer_wait_ms);
            match publish_remote(ring, &encoded, wait) {
                Ok(receipt) => {
                    if receipt.retries != 0 {
                        self.shared.wait_count.fetch_add(1, Ordering::Relaxed);
                        let duration = ns(receipt.elapsed);
                        self.shared.wait_ns.fetch_add(duration, Ordering::Relaxed);
                        self.shared
                            .max_wait_ns
                            .fetch_max(duration, Ordering::Relaxed);
                    }
                }
                Err(PublishError::Full(receipt)) => {
                    self.shared.fail("PRODUCER_BACKPRESSURE_TIMEOUT");
                    self.shared.rejected.fetch_add(1, Ordering::Relaxed);
                    if receipt.retries != 0 {
                        let duration = ns(receipt.elapsed);
                        self.shared.wait_count.fetch_add(1, Ordering::Relaxed);
                        self.shared.wait_ns.fetch_add(duration, Ordering::Relaxed);
                        self.shared
                            .max_wait_ns
                            .fetch_max(duration, Ordering::Relaxed);
                    }
                }
                Err(PublishError::Closed) => {
                    self.shared
                        .fail(if self.shared.sealed.load(Ordering::Acquire) {
                            "EVENT_AFTER_SEAL"
                        } else {
                            "WRITER_DISCONNECTED"
                        });
                    self.shared.rejected.fetch_add(1, Ordering::Relaxed);
                }
                Err(PublishError::CorruptSlot) => {
                    self.shared.fail("REMOTE_RING_CORRUPT");
                    self.shared.rejected.fetch_add(1, Ordering::Relaxed);
                }
                Err(PublishError::InvalidWait) => {
                    self.shared.fail("REMOTE_RING_INVALID_WAIT");
                    self.shared.rejected.fetch_add(1, Ordering::Relaxed);
                }
            }
            return;
        }
        loop {
            // Reservation precedes send: receiver can never decrement below zero.
            let queued = self.shared.queued.fetch_add(1, Ordering::Relaxed) + 1;
            let queue = self.shared.queue.as_ref().expect("local recorder queue");
            match queue.try_push(event) {
                Ok(()) => {
                    self.shared.queue_high.fetch_max(queued, Ordering::Relaxed);
                    break;
                }
                Err(e) if !queue.is_closed() => {
                    self.shared.queued.fetch_sub(1, Ordering::Relaxed);
                    event = e;
                    waited = true;
                }
                Err(_) => {
                    self.shared.queued.fetch_sub(1, Ordering::Relaxed);
                    self.shared.fail("WRITER_DISCONNECTED");
                    self.shared.rejected.fetch_add(1, Ordering::Relaxed);
                    break;
                }
            }
            if start.elapsed() >= Duration::from_millis(self.shared.config.producer_wait_ms)
                || self.shared.failed.load(Ordering::Acquire)
            {
                self.shared.fail("PRODUCER_BACKPRESSURE_TIMEOUT");
                self.shared.rejected.fetch_add(1, Ordering::Relaxed);
                break;
            }
            thread::sleep(Duration::from_micros(100));
        }
        if waited {
            let duration = ns(start.elapsed());
            self.shared.wait_count.fetch_add(1, Ordering::Relaxed);
            self.shared.wait_ns.fetch_add(duration, Ordering::Relaxed);
            self.shared
                .max_wait_ns
                .fetch_max(duration, Ordering::Relaxed);
        }
    }
    pub fn event(&self, name: &'static str, outcome: Outcome, a: u64, b: u64) {
        self.emit(name, Kind::Instant, outcome, 0, a, b, ABSENT, 0);
    }
    pub fn counter(&self, name: &'static str, a: u64, b: u64) {
        self.emit(name, Kind::Counter, Outcome::Returned, 0, a, b, ABSENT, 0);
    }
    pub fn span(&self, name: &'static str) -> SpanGuard {
        let id = self.shared.span.fetch_add(1, Ordering::Relaxed);
        self.shared.open.fetch_add(1, Ordering::Relaxed);
        self.emit(name, Kind::Begin, Outcome::Enter, id, 0, 0, ABSENT, 0);
        let mut child = self.clone();
        child.parent = id;
        let enter = child.enter();
        SpanGuard {
            ctx: self.clone(),
            name,
            id,
            start: Instant::now(),
            cpu: if self.shared.config.thread_cpu {
                thread_cpu_ns()
            } else {
                None
            },
            thread: thread_id(),
            outcome: Outcome::Returned,
            a: 0,
            b: 0,
            enter: Some(enter),
        }
    }
    pub fn instrument<F: Future>(&self, name: &'static str, future: F) -> Instrumented<F> {
        let id = self.shared.span.fetch_add(1, Ordering::Relaxed);
        let start = if self.shared.config.enabled {
            self.shared.open.fetch_add(1, Ordering::Relaxed);
            self.emit(name, Kind::Begin, Outcome::Enter, id, 0, 0, ABSENT, 0);
            Some(Instant::now())
        } else {
            None
        };
        Instrumented {
            inner: future,
            ctx: self.clone(),
            name,
            id,
            start,
            finished: false,
        }
    }
}

pub fn span(name: &'static str) -> Option<SpanGuard> {
    current().filter(|c| c.enabled()).map(|c| c.span(name))
}
pub fn counter(name: &'static str, a: u64, b: u64) {
    if let Some(c) = current() {
        c.counter(name, a, b);
    }
}
pub fn measure<T, E>(name: &'static str, f: impl FnOnce() -> Result<T, E>) -> Result<T, E> {
    let mut timing = span(name);
    let result = f();
    if result.is_err() {
        if let Some(timing) = timing.as_mut() {
            timing.error();
        }
    }
    result
}
/// Cold-boundary metadata only; hot paths should use fixed-width counters/IDs.
pub fn event(name: &'static str, fields: serde_json::Value) {
    if let Some(c) = current() {
        let sequence = c.shared.sequence.load(Ordering::Relaxed);
        c.metadata_ref(format_args!("{name}/{sequence}"), &fields);
        c.event(name, Outcome::Returned, 0, 0);
    }
}
pub async fn instrument_current<F: Future>(name: &'static str, future: F) -> F::Output {
    match current() {
        Some(c) => c.instrument(name, future).await,
        None => future.await,
    }
}
pub async fn instrument_current_with_ids<F: Future>(
    name: &'static str,
    ids: Ids,
    future: F,
) -> F::Output {
    match current() {
        Some(c) => c.with_ids(ids).instrument(name, future).await,
        None => future.await,
    }
}
pub async fn instrument_optional<F: Future>(
    context: Option<TraceContext>,
    name: &'static str,
    future: F,
) -> F::Output {
    match context {
        Some(c) => c.instrument(name, future).await,
        None => future.await,
    }
}
pin_project_lite::pin_project! {pub struct ContextStream<S>{#[pin]inner:S,context:Option<TraceContext>,name:&'static str}}
pub fn contextual_stream<S>(name: &'static str, inner: S) -> ContextStream<S> {
    ContextStream {
        inner,
        context: current(),
        name,
    }
}
impl<S: futures_core::Stream> futures_core::Stream for ContextStream<S> {
    type Item = S::Item;
    fn poll_next(self: Pin<&mut Self>, cx: &mut Context<'_>) -> Poll<Option<Self::Item>> {
        let this = self.project();
        let context = this.context.as_ref().map(|saved| {
            current()
                .filter(|c| c.invocation_id() == saved.invocation_id())
                .unwrap_or_else(|| saved.clone())
                .with_ids(saved.ids())
        });
        let mut scope = context.as_ref().map(|c| c.span(this.name));
        let result = this.inner.poll_next(cx);
        if let Some(s) = scope.as_mut() {
            s.outcome(match &result {
                Poll::Pending => Outcome::Pending,
                Poll::Ready(None) => Outcome::Eof,
                _ => Outcome::Returned,
            });
        }
        result
    }
}

pub struct SpanGuard {
    ctx: TraceContext,
    name: &'static str,
    id: u64,
    start: Instant,
    cpu: Option<u64>,
    thread: u64,
    outcome: Outcome,
    a: u64,
    b: u64,
    enter: Option<EnterGuard>,
}
impl SpanGuard {
    pub fn outcome(&mut self, outcome: Outcome) {
        self.outcome = outcome;
    }
    pub fn error(&mut self) {
        self.outcome = Outcome::Error;
    }
    pub fn values(&mut self, a: u64, b: u64) {
        self.a = a;
        self.b = b;
    }
}
impl Drop for SpanGuard {
    fn drop(&mut self) {
        self.enter.take();
        let cpu = if self.thread == thread_id() {
            self.cpu
                .zip(thread_cpu_ns())
                .map(|(a, b)| b.saturating_sub(a))
                .unwrap_or(ABSENT)
        } else {
            ABSENT
        };
        let outcome = if thread::panicking() {
            Outcome::Panicked
        } else {
            self.outcome
        };
        self.ctx.emit(
            self.name,
            Kind::End,
            outcome,
            self.id,
            self.a,
            self.b,
            cpu,
            ns(self.start.elapsed()),
        );
        self.ctx.shared.open.fetch_sub(1, Ordering::Relaxed);
    }
}

pin_project_lite::pin_project! {
    pub struct Instrumented<F> {
        #[pin] inner:F,
        ctx:TraceContext,name:&'static str,id:u64,start:Option<Instant>,finished:bool,
    }
    impl<F> PinnedDrop for Instrumented<F> {
        fn drop(this:Pin<&mut Self>) {
            let this=this.project();
            if this.start.is_some() && !*this.finished {
                this.ctx.emit(this.name,Kind::End,if thread::panicking(){Outcome::Panicked}else{Outcome::Cancelled},*this.id,0,0,ABSENT,ns(this.start.unwrap().elapsed()));
                this.ctx.shared.open.fetch_sub(1,Ordering::Relaxed);
            }
        }
    }
}
impl<F: Future> Future for Instrumented<F> {
    type Output = F::Output;
    fn poll(self: Pin<&mut Self>, cx: &mut Context<'_>) -> Poll<Self::Output> {
        let this = self.project();
        if !this.ctx.shared.config.enabled {
            let _entered = this.ctx.enter();
            return this.inner.poll(cx);
        }
        if this.start.is_none() {
            *this.start = Some(Instant::now());
            this.ctx.shared.open.fetch_add(1, Ordering::Relaxed);
            this.ctx.emit(
                this.name,
                Kind::Begin,
                Outcome::Enter,
                *this.id,
                0,
                0,
                ABSENT,
                0,
            );
        }
        let mut child = this.ctx.clone();
        child.parent = *this.id;
        let _entered = child.enter();
        let poll_start = Instant::now();
        let poll_cpu = if this.ctx.shared.config.thread_cpu {
            thread_cpu_ns()
        } else {
            None
        };
        let result = this.inner.poll(cx);
        let poll_duration = ns(poll_start.elapsed());
        let poll_cpu = poll_cpu
            .zip(thread_cpu_ns())
            .map(|(a, b)| b.saturating_sub(a))
            .unwrap_or(ABSENT);
        let outcome = if result.is_ready() {
            Outcome::Returned
        } else {
            Outcome::Pending
        };
        // A single poll is synchronous on this thread. Whole-future CPU remains absent.
        child.emit(
            "async.poll",
            Kind::Poll,
            outcome,
            *this.id,
            0,
            0,
            poll_cpu,
            poll_duration,
        );
        if result.is_ready() {
            *this.finished = true;
            this.ctx.emit(
                this.name,
                Kind::End,
                Outcome::Returned,
                *this.id,
                0,
                0,
                ABSENT,
                ns(this.start.unwrap().elapsed()),
            );
            this.ctx.shared.open.fetch_sub(1, Ordering::Relaxed);
        }
        result
    }
}

pub struct Recorder {
    ctx: TraceContext,
    writer: Option<thread::JoinHandle<io::Result<TraceSummary>>>,
    directory: PathBuf,
}

/// Bounded producer-side configuration for a remote ring-backed trace.
/// `producer_arena_bytes` covers the producer's registries and retained
/// metadata arena; it is independent of the shared ring mapping capacity.
/// These capacities do not hard-cap allocator use by serde, `Arc`, or caller
/// code, so this backend is not yet qualified as a whole-worker heap limit.
#[derive(Clone, Debug)]
pub struct RemoteProducerConfig {
    pub invocation_id: String,
    pub enabled: bool,
    pub control_reserve_bytes: usize,
    pub node_capacity: usize,
    pub boundary_capacity: usize,
    pub producer_wait_ms: u64,
    pub finalization_wait_ms: u64,
    pub thread_cpu: bool,
    #[cfg(test)]
    pub(crate) test_admission_gate: Option<Arc<TestAdmissionGate>>,
}

/// Clock anchors captured in the worker. The helper must not substitute its
/// own monotonic clock when interpreting event offsets.
#[derive(Clone, Debug)]
pub struct RemoteClockOrigin {
    pub monotonic: Instant,
    pub unix_epoch_ns: String,
}

/// Producer-side close result. This records the producer's state only; it does
/// not assert that a helper consumed records, wrote chunks, or made data durable.
#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct RemoteProducerFinalization {
    pub schema_version: u32,
    pub invocation_id: String,
    pub enabled: bool,
    /// The producer ring was atomically closed at this snapshot.
    pub admissions_closed: bool,
    /// No producer operation was still in flight when this snapshot was taken.
    pub active_producers_drained_at_seal: bool,
    pub complete_at_seal: bool,
    pub helper_processing_pending: bool,
    pub failure_reasons: Vec<String>,
    pub attempted_events: u64,
    pub committed_events: u64,
    pub rejected_events: u64,
    pub open_spans: u64,
    pub producer_wait_count: u64,
    pub producer_wait_ns: u64,
    pub producer_max_wait_ns: u64,
    pub configured_producer_wait_ms: u64,
    pub clock_origin_unix_ns: String,
    pub configured_producer_arena_bytes: usize,
    pub shared_ring_mapping_bytes: usize,
    pub ring_capacity: u32,
    pub ring_reserved: u64,
    pub ring_consumed: u64,
    pub ring_abandoned: u64,
    pub ring_closed: bool,
    pub ring_overflow: bool,
    pub ring_incomplete: bool,
    pub boundaries: BTreeMap<u64, String>,
    pub metadata: MetadataMap,
}

impl RemoteProducer {
    /// Build a producer that sends fixed 176-byte records to a precreated ring.
    /// No writer queue, chunk/index buffers, capture directory, or worker thread
    /// is created by this constructor. The arena bounds recorder-owned backing
    /// storage, but does not impose a hard cap on all worker allocator traffic.
    pub fn new(
        ring: Ring,
        clock_origin: RemoteClockOrigin,
        producer_arena_bytes: usize,
        config: RemoteProducerConfig,
    ) -> io::Result<Self> {
        if config.invocation_id.is_empty()
            || config.invocation_id.len() > 256
            || producer_arena_bytes == 0
            || config.control_reserve_bytes == 0
            || config.control_reserve_bytes > producer_arena_bytes
            || config.node_capacity == 0
            || config.node_capacity > MAX_NODE_REGISTRY_ENTRIES
            || config.boundary_capacity == 0
            || config.boundary_capacity > MAX_BOUNDARIES
            || config.producer_wait_ms > 100
            || config.finalization_wait_ms == 0
            || config.finalization_wait_ms > 900_000
            || clock_origin.unix_epoch_ns.is_empty()
            || clock_origin.unix_epoch_ns.len() > 32
            || !clock_origin
                .unix_epoch_ns
                .bytes()
                .all(|byte| byte.is_ascii_digit())
            || Instant::now()
                .checked_add(Duration::from_millis(config.finalization_wait_ms))
                .is_none()
        {
            return Err(io::Error::new(
                io::ErrorKind::InvalidInput,
                "invalid remote producer bounds or clock configuration",
            ));
        }
        let arena = Arc::new(
            TelemetryArena::new(producer_arena_bytes)
                .map_err(|_| io::Error::other("remote producer arena allocation failed"))?,
        );
        let reasons = FailureReasonTable::new(&arena)?;
        let nodes = NodeRegistry::with_capacity(&arena, config.node_capacity)?;
        let metadata = ArenaMetadataRegistry::new(&arena, config.control_reserve_bytes)?;
        let boundaries = RemoteBoundaryTable::new(&arena, config.boundary_capacity)?;
        let trace_config = TraceConfig {
            enabled: config.enabled,
            memory_budget_bytes: producer_arena_bytes,
            telemetry_pool: None,
            chunk_bytes: RECORD_BYTES + 8,
            control_reserve_bytes: config.control_reserve_bytes,
            sink_reserve_bytes: 0,
            spool_cap_bytes: 0,
            total_cap_bytes: 0,
            flush_interval_ms: 1,
            producer_wait_ms: config.producer_wait_ms,
            thread_cpu: config.thread_cpu,
            invocation_id: config.invocation_id.clone(),
            #[cfg(test)]
            test_seal_gate: None,
            #[cfg(test)]
            test_remote_admission_gate: config.test_admission_gate.clone(),
        };
        let shared = Arc::new(Shared {
            config: trace_config,
            start: clock_origin.monotonic,
            unix_ns: clock_origin.unix_epoch_ns,
            queue: None,
            remote_ring: Some(ring),
            remote_boundaries: Mutex::new(Some(boundaries)),
            arena,
            failed: AtomicBool::new(false),
            sealed: AtomicBool::new(false),
            active_producers: AtomicUsize::new(0),
            remote_admission_gate: AtomicU64::new(0),
            remote_mutations_aborted: AtomicBool::new(false),
            upload_cancelled: AtomicBool::new(false),
            spool_bytes: AtomicU64::new(0),
            spool_high: AtomicU64::new(0),
            sequence: AtomicU64::new(0),
            span: AtomicU64::new(1),
            open: AtomicU64::new(0),
            rejected: AtomicU64::new(0),
            queued: AtomicUsize::new(0),
            queue_high: AtomicUsize::new(0),
            wait_count: AtomicU64::new(0),
            wait_ns: AtomicU64::new(0),
            max_wait_ns: AtomicU64::new(0),
            reasons: Mutex::new(reasons),
            metadata: Mutex::new(metadata),
            metadata_bytes: AtomicUsize::new(0),
            queue_capacity: 0,
            max_chunks: 0,
            boundary_capacity: config.boundary_capacity,
            nodes: Mutex::new(nodes),
            next_dynamic_node: AtomicU64::new(1 << 63),
            _pool_lease: None,
        });
        Ok(Self {
            ctx: TraceContext {
                shared,
                ids: Ids::default(),
                parent: 0,
            },
            configured_arena_bytes: producer_arena_bytes,
            finalization_wait: Duration::from_millis(config.finalization_wait_ms),
            sealed: false,
        })
    }

    pub fn context(&self) -> TraceContext {
        self.ctx.clone()
    }

    pub fn seal(mut self) -> io::Result<RemoteProducerFinalization> {
        let shared = &self.ctx.shared;
        shared
            .remote_admission_gate
            .fetch_or(REMOTE_ADMISSION_CLOSED, Ordering::AcqRel);
        shared.sealed.store(true, Ordering::Release);
        let ring = shared
            .remote_ring
            .as_ref()
            .expect("remote producer has a ring");
        ring.close_producers();
        let deadline = Instant::now()
            .checked_add(self.finalization_wait)
            .ok_or_else(|| io::Error::new(io::ErrorKind::InvalidInput, "seal deadline overflow"))?;
        while shared.remote_admission_gate.load(Ordering::Acquire) & REMOTE_ADMISSION_COUNT_MASK
            != 0
            && Instant::now() < deadline
        {
            thread::yield_now();
        }
        if shared.remote_admission_gate.load(Ordering::Acquire) & REMOTE_ADMISSION_COUNT_MASK != 0 {
            shared.failed.store(true, Ordering::Release);
            shared
                .remote_mutations_aborted
                .store(true, Ordering::Release);
            ring.mark_incomplete();
            self.sealed = true;
            return Err(io::Error::new(
                io::ErrorKind::TimedOut,
                "remote producer did not quiesce before finalization deadline",
            ));
        }
        let open_spans = shared.open.load(Ordering::Relaxed);
        if open_spans != 0 {
            shared.fail("OPEN_SPANS_AT_SEAL");
        }
        let snapshot = ring.snapshot();
        let mut boundary_guard = lock_until(&shared.remote_boundaries, deadline)?;
        let mut metadata_guard = lock_until(&shared.metadata, deadline)?;
        let reason_guard = lock_until(&shared.reasons, deadline)?;
        let boundaries = boundary_guard
            .take()
            .expect("remote boundary registry exists")
            .to_map();
        let metadata = metadata_guard.into_ordered_map();
        let failure_reasons = reason_guard.to_strings()?;
        let ring_mapping_bytes = ring.mapped_bytes();
        let active_producers_drained_at_seal =
            shared.remote_admission_gate.load(Ordering::Acquire) & REMOTE_ADMISSION_COUNT_MASK == 0;
        let finalization = RemoteProducerFinalization {
            schema_version: 1,
            invocation_id: shared.config.invocation_id.clone(),
            enabled: shared.config.enabled,
            admissions_closed: snapshot.producer_closed,
            active_producers_drained_at_seal,
            complete_at_seal: active_producers_drained_at_seal
                && !shared.failed.load(Ordering::Acquire)
                && !snapshot.incomplete,
            helper_processing_pending: true,
            failure_reasons,
            attempted_events: shared.sequence.load(Ordering::Relaxed),
            committed_events: snapshot.committed,
            rejected_events: shared.rejected.load(Ordering::Relaxed),
            open_spans,
            producer_wait_count: shared.wait_count.load(Ordering::Relaxed),
            producer_wait_ns: shared.wait_ns.load(Ordering::Relaxed),
            producer_max_wait_ns: shared.max_wait_ns.load(Ordering::Relaxed),
            configured_producer_wait_ms: self.ctx.shared.config.producer_wait_ms,
            clock_origin_unix_ns: shared.unix_ns.clone(),
            configured_producer_arena_bytes: self.configured_arena_bytes,
            shared_ring_mapping_bytes: ring_mapping_bytes,
            ring_capacity: snapshot.capacity,
            ring_reserved: snapshot.reserved,
            ring_consumed: snapshot.consumed,
            ring_abandoned: snapshot.abandoned,
            ring_closed: snapshot.producer_closed,
            ring_overflow: snapshot.overflow,
            ring_incomplete: snapshot.incomplete || shared.failed.load(Ordering::Acquire),
            boundaries,
            metadata: MetadataMap { entries: metadata },
        };
        self.sealed = true;
        Ok(finalization)
    }
}

pub struct RemoteProducer {
    ctx: TraceContext,
    configured_arena_bytes: usize,
    finalization_wait: Duration,
    sealed: bool,
}

fn lock_until<'a, T>(
    mutex: &'a Mutex<T>,
    deadline: Instant,
) -> io::Result<std::sync::MutexGuard<'a, T>> {
    loop {
        match mutex.try_lock() {
            Ok(guard) => return Ok(guard),
            Err(std::sync::TryLockError::Poisoned(_)) => {
                return Err(io::Error::other("remote producer registry poisoned"));
            }
            Err(std::sync::TryLockError::WouldBlock) if Instant::now() >= deadline => {
                return Err(io::Error::new(
                    io::ErrorKind::TimedOut,
                    "remote producer registry lock deadline exceeded",
                ));
            }
            Err(std::sync::TryLockError::WouldBlock) => thread::yield_now(),
        }
    }
}

impl Drop for RemoteProducer {
    fn drop(&mut self) {
        if !self.sealed {
            self.ctx
                .shared
                .remote_mutations_aborted
                .store(true, Ordering::Release);
            self.ctx
                .shared
                .remote_admission_gate
                .fetch_or(REMOTE_ADMISSION_CLOSED, Ordering::AcqRel);
            self.ctx
                .shared
                .fail_after_seal("REMOTE_PRODUCER_DROPPED_WITHOUT_SEAL");
            self.ctx.shared.sealed.store(true, Ordering::Release);
            if let Some(ring) = &self.ctx.shared.remote_ring {
                ring.close_producers();
            }
        }
    }
}

/// Explicit helper-side capacities and finite deadlines for the remote writer.
/// Its arena is independent of the worker producer arena and shared ring map.
#[derive(Clone, Debug)]
pub struct RemoteWriterConfig {
    pub invocation_id: String,
    pub enabled: bool,
    pub helper_arena_bytes: usize,
    pub chunk_bytes: usize,
    pub control_reserve_bytes: usize,
    pub sink_reserve_bytes: usize,
    pub spool_cap_bytes: u64,
    pub total_cap_bytes: u64,
    pub max_chunks: usize,
    pub flush_interval_ms: u64,
    pub drain_timeout_ms: u64,
    pub active_timeout_ms: u64,
    pub finalization_wait_ms: u64,
    pub thread_cpu: bool,
}

/// Synchronous helper-side consumer that reuses the Recorder's durable writer,
/// chunk journal, index, and optional uploader path.
pub struct RemoteWriter {
    ring: Ring,
    config: RemoteWriterConfig,
    #[cfg(test)]
    test_seal_gate: Option<Arc<TestSealGate>>,
    #[cfg(test)]
    test_drain_capacity: Option<usize>,
}

impl RemoteWriter {
    pub fn new(ring: Ring, config: RemoteWriterConfig) -> io::Result<Self> {
        if config.invocation_id.is_empty()
            || config.invocation_id.len() > 256
            || config.helper_arena_bytes == 0
            || config.chunk_bytes < RECORD_BYTES + MAGIC.len()
            || config.control_reserve_bytes == 0
            || config.max_chunks == 0
            || config.max_chunks > MAX_CHUNKS
            || config.flush_interval_ms == 0
            || config.drain_timeout_ms == 0
            || config.active_timeout_ms == 0
            || config.finalization_wait_ms == 0
            || config.drain_timeout_ms > 900_000
            || config.active_timeout_ms > 900_000
            || config.finalization_wait_ms > 900_000
            || Instant::now()
                .checked_add(Duration::from_millis(config.drain_timeout_ms))
                .is_none()
            || Instant::now()
                .checked_add(Duration::from_millis(config.active_timeout_ms))
                .is_none()
            || Instant::now()
                .checked_add(Duration::from_millis(config.finalization_wait_ms))
                .is_none()
        {
            return Err(io::Error::new(
                io::ErrorKind::InvalidInput,
                "invalid remote writer limits or deadlines",
            ));
        }
        Ok(Self {
            ring,
            config,
            #[cfg(test)]
            test_seal_gate: None,
            #[cfg(test)]
            test_drain_capacity: None,
        })
    }

    #[cfg(test)]
    fn with_test_seal_gate(mut self, gate: Arc<TestSealGate>) -> Self {
        self.test_seal_gate = Some(gate);
        self
    }

    #[cfg(test)]
    fn with_test_drain_capacity(mut self, capacity: usize) -> Self {
        self.test_drain_capacity = Some(capacity);
        self
    }

    /// Number of chunk entries this writer can actually retain after applying
    /// the fixed control, index, and optional upload budgets.
    pub fn effective_chunk_capacity(&self, has_sink: bool) -> usize {
        max_chunk_entries(&self.trace_config(), has_sink).min(self.config.max_chunks)
    }

    fn trace_config(&self) -> TraceConfig {
        TraceConfig {
            enabled: self.config.enabled,
            memory_budget_bytes: self.config.helper_arena_bytes,
            telemetry_pool: None,
            chunk_bytes: self.config.chunk_bytes,
            control_reserve_bytes: self.config.control_reserve_bytes,
            sink_reserve_bytes: self.config.sink_reserve_bytes,
            spool_cap_bytes: self.config.spool_cap_bytes,
            total_cap_bytes: self.config.total_cap_bytes,
            flush_interval_ms: self.config.flush_interval_ms,
            producer_wait_ms: 0,
            thread_cpu: self.config.thread_cpu,
            invocation_id: self.config.invocation_id.clone(),
            #[cfg(test)]
            test_seal_gate: self.test_seal_gate.clone(),
            #[cfg(test)]
            test_remote_admission_gate: None,
        }
    }

    /// Drain the ring while waiting for the worker's serialized finalization
    /// control. A dropped sender, pending reservation, or deadline retains the
    /// durable prefix and yields an incomplete summary.
    pub fn run(
        self,
        finalization_rx: mpsc::Receiver<RemoteProducerFinalization>,
        directory: impl AsRef<Path>,
        sink: Option<Box<dyn ChunkSink>>,
    ) -> io::Result<TraceSummary> {
        self.run_inner(finalization_rx, directory.as_ref(), sink, None)
    }

    pub fn run_with_ready(
        self,
        finalization_rx: mpsc::Receiver<RemoteProducerFinalization>,
        directory: impl AsRef<Path>,
        sink: Option<Box<dyn ChunkSink>>,
        ready: mpsc::SyncSender<Result<(), String>>,
    ) -> io::Result<TraceSummary> {
        self.run_inner(finalization_rx, directory.as_ref(), sink, Some(ready))
    }

    fn run_inner(
        self,
        finalization_rx: mpsc::Receiver<RemoteProducerFinalization>,
        directory: &Path,
        sink: Option<Box<dyn ChunkSink>>,
        ready: Option<mpsc::SyncSender<Result<(), String>>>,
    ) -> io::Result<TraceSummary> {
        let config = self.trace_config();
        let drain_capacity = {
            #[cfg(test)]
            {
                self.test_drain_capacity
                    .unwrap_or(REMOTE_DRAIN_QUEUE_CAPACITY)
            }
            #[cfg(not(test))]
            {
                REMOTE_DRAIN_QUEUE_CAPACITY
            }
        };
        if drain_capacity == 0 {
            return Err(io::Error::new(
                io::ErrorKind::InvalidInput,
                "remote drain queue capacity must be positive",
            ));
        }
        let max_chunks = max_chunk_entries(&config, sink.is_some()).min(self.config.max_chunks);
        if max_chunks == 0 {
            return Err(io::Error::new(
                io::ErrorKind::InvalidInput,
                "helper arena cannot hold one chunk index entry",
            ));
        }
        std::fs::create_dir_all(directory)?;
        std::fs::OpenOptions::new()
            .write(true)
            .create_new(true)
            .open(directory.join("capture.lock"))?;
        let arena = Arc::new(
            TelemetryArena::new(config.memory_budget_bytes)
                .map_err(|_| io::Error::other("remote helper arena allocation failed"))?,
        );
        let reasons = FailureReasonTable::new(&arena)?;
        let nodes = NodeRegistry::with_capacity(&arena, 1)?;
        let metadata = ArenaMetadataRegistry::new(&arena, config.control_reserve_bytes)?;
        let max_chunks = max_chunks.min(MAX_CHUNKS);
        let shared = Arc::new(Shared {
            config,
            start: Instant::now(),
            unix_ns: SystemTime::now()
                .duration_since(UNIX_EPOCH)
                .unwrap_or_default()
                .as_nanos()
                .to_string(),
            queue: None,
            remote_ring: Some(self.ring.clone()),
            remote_boundaries: Mutex::new(None),
            arena,
            failed: AtomicBool::new(false),
            sealed: AtomicBool::new(false),
            active_producers: AtomicUsize::new(0),
            remote_admission_gate: AtomicU64::new(0),
            remote_mutations_aborted: AtomicBool::new(false),
            upload_cancelled: AtomicBool::new(false),
            spool_bytes: AtomicU64::new(0),
            spool_high: AtomicU64::new(0),
            sequence: AtomicU64::new(0),
            span: AtomicU64::new(1),
            open: AtomicU64::new(0),
            rejected: AtomicU64::new(0),
            queued: AtomicUsize::new(0),
            queue_high: AtomicUsize::new(0),
            wait_count: AtomicU64::new(0),
            wait_ns: AtomicU64::new(0),
            max_wait_ns: AtomicU64::new(0),
            reasons: Mutex::new(reasons),
            metadata: Mutex::new(metadata),
            metadata_bytes: AtomicUsize::new(0),
            queue_capacity: drain_capacity,
            max_chunks,
            boundary_capacity: 1,
            nodes: Mutex::new(nodes),
            next_dynamic_node: AtomicU64::new(1 << 63),
            _pool_lease: None,
        });
        let consumer = self.ring.claim_consumer()?;
        let drain_queue = Arc::new(RemoteDrainQueue::new(&shared.arena, drain_capacity)?);
        let deadlines = Arc::new(RemoteDeadlines {
            ring: self.ring.clone(),
            active_deadline: Instant::now()
                .checked_add(Duration::from_millis(self.config.active_timeout_ms))
                .ok_or_else(|| {
                    io::Error::new(io::ErrorKind::InvalidInput, "active deadline overflow")
                })?,
            drain_deadline: Mutex::new(None),
            drain_timeout: Duration::from_millis(self.config.drain_timeout_ms),
        });
        let drain_shared = shared.clone();
        let drain_queue_thread = drain_queue.clone();
        let drain_deadlines = deadlines.clone();
        let handle = thread::Builder::new()
            .name("granular-trace-remote-drain".into())
            .stack_size(512 * 1024)
            .spawn(move || {
                let started = Instant::now();
                let cpu_started = thread_cpu_ns();
                let result = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| {
                    drain_remote_ring(
                        consumer,
                        drain_queue_thread.clone(),
                        drain_deadlines,
                        drain_shared.clone(),
                    );
                }));
                if result.is_err() {
                    drain_shared.fail("REMOTE_DRAIN_THREAD_PANICKED");
                    drain_queue_thread.finish(
                        RemoteDrainTerminal::Incomplete("REMOTE_DRAIN_THREAD_PANICKED"),
                        ns(started.elapsed()),
                        cpu_started
                            .zip(thread_cpu_ns())
                            .and_then(|(before, after)| after.checked_sub(before)),
                    );
                }
            })?;
        let mut drain_worker = RemoteDrainWorker {
            queue: drain_queue.clone(),
            handle: Some(handle),
        };
        let result = write_loop(
            shared,
            directory.to_path_buf(),
            sink,
            WriterSource::Remote {
                ring: self.ring,
                queue: drain_queue,
                deadlines,
            },
            Some(finalization_rx),
            Duration::from_millis(self.config.finalization_wait_ms),
            Some(self.config.invocation_id.clone()),
            ready,
        );
        drain_worker.cancel_and_join()?;
        result
    }
}

impl Recorder {
    pub fn start(config: TraceConfig, directory: impl AsRef<Path>) -> io::Result<Self> {
        Self::start_with_sink(config, directory, None)
    }
    pub fn start_with_sink(
        config: TraceConfig,
        directory: impl AsRef<Path>,
        sink: Option<Box<dyn ChunkSink>>,
    ) -> io::Result<Self> {
        if config.chunk_bytes < RECORD_BYTES + 8
            || config.flush_interval_ms == 0
            || config.producer_wait_ms > 100
            || config.invocation_id.is_empty()
            || (sink.is_some() && upload_capacity(&config) == 0)
        {
            return Err(io::Error::new(
                io::ErrorKind::InvalidInput,
                "invalid trace config (producer_wait_ms must be <= 100)",
            ));
        }
        let max_chunks = max_chunk_entries(&config, sink.is_some());
        if max_chunks == 0 {
            return Err(io::Error::new(
                io::ErrorKind::InvalidInput,
                "telemetry memory budget cannot hold one bounded trace index entry",
            ));
        }
        let pool_lease = match config.telemetry_pool.as_ref() {
            Some(pool) => Some(pool.reserve(PoolClass::Recorder, config.memory_budget_bytes)?),
            None => None,
        };
        // Each Recorder owns a fresh arena. Never share this monotonic allocator
        // across invocations: admitted slices are reclaimed only when the
        // recorder and all writer references are dropped.
        let arena = Arc::new(
            TelemetryArena::new(config.memory_budget_bytes)
                .map_err(|_| io::Error::other("recorder telemetry arena allocation failed"))?,
        );
        // Fixed registries are charged to the reserved control slice. Keep half
        // for indexes/other live controls, then split the remainder after the
        // failure table between node and boundary entries.
        let reason_bytes = MAX_FAILURE_REASONS * std::mem::size_of::<FailureReason>();
        let registry_budget = config.control_reserve_bytes / 2;
        let per_registry = registry_budget.saturating_sub(reason_bytes) / 2;
        let node_capacity =
            (per_registry / std::mem::size_of::<NodeSlot>()).min(MAX_NODE_REGISTRY_ENTRIES);
        let boundary_capacity =
            (per_registry / std::mem::size_of::<BoundaryEntry>()).min(MAX_BOUNDARIES);
        if node_capacity == 0 || boundary_capacity == 0 {
            return Err(io::Error::new(
                io::ErrorKind::InvalidInput,
                "control reserve cannot hold bounded failure, node, and boundary registries",
            ));
        }
        let reserved = config
            .chunk_bytes
            .checked_add(config.control_reserve_bytes)
            .and_then(|v| v.checked_add(config.sink_reserve_bytes))
            .ok_or_else(|| io::Error::new(io::ErrorKind::InvalidInput, "budget overflow"))?;
        let available = config
            .memory_budget_bytes
            .checked_sub(reserved)
            .ok_or_else(|| {
                io::Error::new(
                    io::ErrorKind::InvalidInput,
                    "memory budget smaller than reservations",
                )
            })?;
        // Conservatively reserve channel overhead in addition to the event value.
        let capacity = available / (std::mem::size_of::<Event>() + 64);
        if capacity == 0 {
            return Err(io::Error::new(
                io::ErrorKind::InvalidInput,
                "no event queue capacity",
            ));
        }
        std::fs::create_dir_all(directory.as_ref())?;
        let lock = directory.as_ref().join("capture.lock");
        std::fs::OpenOptions::new()
            .write(true)
            .create_new(true)
            .open(lock)?;
        let queue = Arc::new(EventQueue::new(&arena, capacity)?);
        let reasons = FailureReasonTable::new(&arena)?;
        let nodes = NodeRegistry::with_capacity(&arena, node_capacity)?;
        let metadata = ArenaMetadataRegistry::new(&arena, config.control_reserve_bytes)?;
        let shared = Arc::new(Shared {
            config: config.clone(),
            start: Instant::now(),
            unix_ns: SystemTime::now()
                .duration_since(UNIX_EPOCH)
                .unwrap_or_default()
                .as_nanos()
                .to_string(),
            queue: Some(queue),
            remote_ring: None,
            remote_boundaries: Mutex::new(None),
            arena,
            failed: AtomicBool::new(false),
            sealed: AtomicBool::new(false),
            active_producers: AtomicUsize::new(0),
            remote_admission_gate: AtomicU64::new(0),
            remote_mutations_aborted: AtomicBool::new(false),
            upload_cancelled: AtomicBool::new(false),
            spool_bytes: AtomicU64::new(0),
            spool_high: AtomicU64::new(0),
            sequence: AtomicU64::new(0),
            span: AtomicU64::new(1),
            open: AtomicU64::new(0),
            rejected: AtomicU64::new(0),
            queued: AtomicUsize::new(0),
            queue_high: AtomicUsize::new(0),
            wait_count: AtomicU64::new(0),
            wait_ns: AtomicU64::new(0),
            max_wait_ns: AtomicU64::new(0),
            reasons: Mutex::new(reasons),
            metadata: Mutex::new(metadata),
            metadata_bytes: AtomicUsize::new(0),
            queue_capacity: capacity,
            max_chunks,
            boundary_capacity,
            nodes: Mutex::new(nodes),
            next_dynamic_node: AtomicU64::new(1 << 63),
            _pool_lease: pool_lease,
        });
        let ctx = TraceContext {
            shared: shared.clone(),
            ids: Ids::default(),
            parent: 0,
        };
        let directory = directory.as_ref().to_path_buf();
        let writer_dir = directory.clone();
        let writer = thread::Builder::new()
            .name("granular-trace-writer".into())
            .stack_size(512 * 1024)
            .spawn(move || {
                write_loop(
                    shared,
                    writer_dir,
                    sink,
                    WriterSource::Local,
                    None,
                    Duration::ZERO,
                    None,
                    None,
                )
            })?;
        Ok(Self {
            ctx,
            writer: Some(writer),
            directory,
        })
    }
    pub fn context(&self) -> TraceContext {
        self.ctx.clone()
    }
    pub fn directory(&self) -> &Path {
        &self.directory
    }
    pub fn finish(mut self) -> io::Result<TraceSummary> {
        self.ctx.shared.sealed.store(true, Ordering::Release);
        self.ctx
            .shared
            .queue
            .as_ref()
            .expect("local recorder queue")
            .close();
        self.writer
            .take()
            .unwrap()
            .join()
            .map_err(|_| io::Error::other("trace writer panicked"))?
    }
}
impl Drop for Recorder {
    fn drop(&mut self) {
        if let Some(writer) = self.writer.take() {
            self.ctx.shared.fail("RECORDER_DROPPED_WITHOUT_FINISH");
            self.ctx
                .shared
                .upload_cancelled
                .store(true, Ordering::Release);
            self.ctx.shared.sealed.store(true, Ordering::Release);
            self.ctx
                .shared
                .queue
                .as_ref()
                .expect("local recorder queue")
                .close();
            let _ = writer.join();
        }
    }
}

// Queue entries hold descriptors only. Payloads remain in sealed local files.
// This reservation includes the channel slot, cloned descriptor and allocator slack.
const UPLOAD_DESCRIPTOR_RESERVE: usize = 512;
const UPLOAD_AUDIT_RESERVE: usize = 512;
struct UploadJob {
    chunk: ChunkRecord,
    queued_offset_ns: u64,
}
#[derive(Default)]
struct UploadResult {
    acknowledgements: Vec<String>,
    records: Vec<UploadRecord>,
    sink_ns: u64,
    thread_cpu_ns: Option<u64>,
}

struct ChunkCommitRequest {
    buffer: TraceChunkBuffer,
    ordinal: u64,
    bytes: u64,
    events: u64,
    first_sequence: u64,
    last_sequence: u64,
    progress: ChunkControlRecord,
}

struct ChunkCommitResult {
    buffer: TraceChunkBuffer,
    record: Option<ChunkRecord>,
    progress: ChunkControlRecord,
    error: Option<String>,
}

#[derive(Default)]
struct ChunkCommitThreadStats {
    committed_chunks: u64,
    elapsed_ns: u64,
    thread_cpu_ns: Option<u64>,
}

struct ChunkCommitter {
    request_tx: Option<mpsc::SyncSender<ChunkCommitRequest>>,
    result_rx: mpsc::Receiver<ChunkCommitResult>,
    handle: Option<thread::JoinHandle<ChunkCommitThreadStats>>,
    in_flight: bool,
    wait_count: u64,
    wait_ns: u64,
    wait_max_ns: u64,
    in_flight_high_water: usize,
}

impl ChunkCommitter {
    fn new(directory: PathBuf, shared: Arc<Shared>) -> io::Result<Self> {
        let (request_tx, request_rx) = mpsc::sync_channel::<ChunkCommitRequest>(0);
        let (result_tx, result_rx) = mpsc::sync_channel::<ChunkCommitResult>(1);
        let handle = thread::Builder::new()
            .name("granular-trace-committer".into())
            .stack_size(256 * 1024)
            .spawn(move || {
                let started = Instant::now();
                let cpu_started = thread_cpu_ns();
                let mut stats = ChunkCommitThreadStats::default();
                while let Ok(request) = request_rx.recv() {
                    let result = commit_chunk(&directory, &shared, request);
                    if result.error.is_none() {
                        stats.committed_chunks = stats.committed_chunks.saturating_add(1);
                    }
                    if result_tx.send(result).is_err() {
                        break;
                    }
                }
                stats.elapsed_ns = ns(started.elapsed());
                stats.thread_cpu_ns = cpu_started
                    .zip(thread_cpu_ns())
                    .and_then(|(before, after)| after.checked_sub(before));
                stats
            })?;
        Ok(Self {
            request_tx: Some(request_tx),
            result_rx,
            handle: Some(handle),
            in_flight: false,
            wait_count: 0,
            wait_ns: 0,
            wait_max_ns: 0,
            in_flight_high_water: 0,
        })
    }

    fn submit(&mut self, request: ChunkCommitRequest) -> io::Result<()> {
        if self.in_flight {
            return Err(io::Error::other("chunk committer already has a pending commit"));
        }
        let started = Instant::now();
        self.request_tx
            .as_ref()
            .ok_or_else(|| io::Error::other("chunk committer request channel is closed"))?
            .send(request)
            .map_err(|_| io::Error::other("chunk committer stopped before accepting commit"))?;
        self.in_flight = true;
        self.in_flight_high_water = 1;
        let elapsed = ns(started.elapsed());
        if elapsed > 0 {
            self.wait_count = self.wait_count.saturating_add(1);
            self.wait_ns = self.wait_ns.saturating_add(elapsed);
            self.wait_max_ns = self.wait_max_ns.max(elapsed);
        }
        Ok(())
    }

    fn receive(&mut self) -> io::Result<ChunkCommitResult> {
        if !self.in_flight {
            return Err(io::Error::other("chunk committer has no pending commit"));
        }
        let started = Instant::now();
        let result = match self.result_rx.try_recv() {
            Ok(result) => result,
            Err(mpsc::TryRecvError::Disconnected) => {
                self.in_flight = false;
                return Err(io::Error::other("chunk committer result channel disconnected"));
            }
            Err(mpsc::TryRecvError::Empty) => {
                let result = self
                    .result_rx
                    .recv()
                    .map_err(|_| io::Error::other("chunk committer result channel disconnected"))?;
                let elapsed = ns(started.elapsed());
                if elapsed > 0 {
                    self.wait_count = self.wait_count.saturating_add(1);
                    self.wait_ns = self.wait_ns.saturating_add(elapsed);
                    self.wait_max_ns = self.wait_max_ns.max(elapsed);
                }
                result
            }
        };
        self.in_flight = false;
        Ok(result)
    }

    fn finish(&mut self) -> io::Result<ChunkCommitterCosts> {
        if self.in_flight {
            return Err(io::Error::other("chunk committer must drain before finish"));
        }
        self.request_tx.take();
        let handle = self
            .handle
            .take()
            .ok_or_else(|| io::Error::other("chunk committer already joined"))?;
        let stats = handle
            .join()
            .map_err(|_| io::Error::other("chunk committer thread panicked"))?;
        Ok(ChunkCommitterCosts {
            scope: "single committer thread; zero-capacity rendezvous request channel; one in-flight commit credit; one result slot; two arena-owned chunk buffers; writer waits only when both buffers are occupied".into(),
            request_channel_capacity: 0,
            in_flight_commit_limit: 1,
            result_channel_capacity: 1,
            in_flight_commit_high_water: self.in_flight_high_water,
            chunk_buffer_count: 2,
            chunk_buffer_capacity_bytes: 0,
            committed_chunks: stats.committed_chunks,
            writer_wait_count: self.wait_count,
            writer_wait_ns: self.wait_ns,
            writer_wait_max_ns: self.wait_max_ns,
            thread_elapsed_ns: stats.elapsed_ns,
            thread_cpu_ns: stats.thread_cpu_ns,
        })
    }
}

impl Drop for ChunkCommitter {
    fn drop(&mut self) {
        self.request_tx.take();
        if let Some(handle) = self.handle.take() {
            let _ = handle.join();
        }
    }
}

fn commit_chunk(
    directory: &Path,
    shared: &Shared,
    request: ChunkCommitRequest,
) -> ChunkCommitResult {
    let ChunkCommitRequest {
        buffer,
        ordinal,
        bytes,
        events,
        first_sequence,
        last_sequence,
        mut progress,
    } = request;
    progress.writer_thread_id = thread_id();
    let mut record = None;
    let result = (|| -> io::Result<ChunkRecord> {
        let path = directory.join(format!("chunk-{ordinal:08}.gtrace"));
        let begin = Instant::now();
        let mut file = std::fs::OpenOptions::new()
            .write(true)
            .create_new(true)
            .open(&path)?;
        progress.file_create_ns = ns(begin.elapsed());
        let begin = Instant::now();
        file.write_all(buffer.as_slice())?;
        progress.file_write_ns = ns(begin.elapsed());

        #[cfg(test)]
        if let Some(gate) = &shared.config.test_seal_gate {
            if gate.ordinal == ordinal {
                if let Some(entered) = gate.entered.lock().unwrap().take() {
                    entered.send(()).map_err(io::Error::other)?;
                    gate.release
                        .lock()
                        .unwrap()
                        .recv_timeout(Duration::from_secs(5))
                        .map_err(io::Error::other)?;
                }
            }
        }

        let begin = Instant::now();
        file.sync_all()?;
        progress.file_sync_ns = ns(begin.elapsed());
        let begin = Instant::now();
        drop(file);
        progress.file_close_ns = ns(begin.elapsed());
        let begin = Instant::now();
        let sha256 = format!("{:x}", Sha256::digest(buffer.as_slice()));
        progress.chunk_hash_ns = ns(begin.elapsed());
        let filename = format!("chunk-{ordinal:08}.gtrace");
        let chunk = ChunkRecord {
            ordinal,
            filename,
            bytes,
            sha256,
            events,
            first_sequence,
            last_sequence,
        };

        // The durable index precedes publication of this chunk to the uploader.
        let journal_begin = Instant::now();
        let mut journal = std::fs::OpenOptions::new()
            .create(true)
            .append(true)
            .open(directory.join("chunks.jsonl"))?;
        serde_json::to_writer(&mut journal, &chunk)?;
        journal.write_all(b"\n")?;
        journal.sync_all()?;
        drop(journal);
        progress.index_encode_write_sync_ns = ns(journal_begin.elapsed());
        let begin = Instant::now();
        std::fs::File::open(directory)?.sync_all()?;
        progress.directory_sync_ns = ns(begin.elapsed());
        progress.durable_offset_ns = ns(shared.start.elapsed());
        Ok(chunk)
    })();
    let error = match result {
        Ok(chunk) => {
            record = Some(chunk);
            None
        }
        Err(error) => Some(error.to_string()),
    };
    ChunkCommitResult {
        buffer,
        record,
        progress,
        error,
    }
}

fn accept_committed_chunk(
    result: ChunkCommitResult,
    shared: &Shared,
    chunk_index: &mut ArenaArray<ChunkIndexEntry>,
    control_index: &mut ArenaArray<ChunkControlRecord>,
    upload_tx: &mut Option<mpsc::SyncSender<UploadJob>>,
) -> io::Result<TraceChunkBuffer> {
    let mut buffer = result.buffer;
    if let Some(error) = result.error {
        shared.fail("TRACE_WRITE_FAILED");
        return Err(io::Error::other(format!("trace commit failed: {error}")));
    }
    let chunk = result
        .record
        .ok_or_else(|| io::Error::other("chunk committer returned no durable record"))?;
    control_index.push(result.progress)?;
    chunk_index.push(ChunkIndexEntry::from_record(&chunk)?)?;
    if !shared.upload_cancelled.load(Ordering::Acquire) {
        if let Some(tx) = upload_tx {
            let job = UploadJob {
                chunk,
                queued_offset_ns: ns(shared.start.elapsed()),
            };
            match tx.try_send(job) {
                Ok(()) => {}
                Err(mpsc::TrySendError::Full(_)) => {
                    shared.fail("TRACE_UPLOAD_QUEUE_FULL");
                    shared.upload_cancelled.store(true, Ordering::Release);
                }
                Err(mpsc::TrySendError::Disconnected(_)) => {
                    shared.fail("TRACE_UPLOADER_DISCONNECTED");
                    shared.upload_cancelled.store(true, Ordering::Release);
                }
            }
        }
    }
    buffer.reset();
    Ok(buffer)
}

fn upload_capacity(config: &TraceConfig) -> usize {
    // Keep most of the control budget available for metadata, chunk indexes and ACKs.
    (config.control_reserve_bytes / (16 * UPLOAD_DESCRIPTOR_RESERVE)).min(128)
}
fn append_upload_journal(directory: &Path, value: &serde_json::Value) -> io::Result<()> {
    let mut journal = std::fs::OpenOptions::new()
        .create(true)
        .append(true)
        .open(directory.join("uploads.jsonl"))?;
    serde_json::to_writer(&mut journal, value)?;
    journal.write_all(b"\n")?;
    journal.sync_all()?;
    drop(journal);
    std::fs::File::open(directory)?.sync_all()
}
fn bounded_error(shared: &Shared, error: impl std::fmt::Display) -> String {
    const LIMIT: usize = 1024;
    if !shared.reserve_control(LIMIT + 64) {
        return "error detail unavailable: control budget exhausted".into();
    }
    struct BoundedText(String);
    impl std::fmt::Write for BoundedText {
        fn write_str(&mut self, value: &str) -> std::fmt::Result {
            let mut end = value.len().min(LIMIT - self.0.len());
            while !value.is_char_boundary(end) {
                end -= 1;
            }
            self.0.push_str(&value[..end]);
            Ok(())
        }
    }
    let mut text = BoundedText(String::with_capacity(LIMIT));
    let _ = std::fmt::write(&mut text, format_args!("{error}"));
    text.0
}
fn upload_loop(
    shared: Arc<Shared>,
    rx: mpsc::Receiver<UploadJob>,
    directory: PathBuf,
    mut sink: Box<dyn ChunkSink>,
) -> UploadResult {
    let cpu_start = thread_cpu_ns();
    let mut result = UploadResult::default();
    result.acknowledgements = match reserve_fixed(shared.max_chunks) {
        Ok(items) => items,
        Err(_) => {
            shared.fail("TRACE_UPLOAD_ACK_INDEX_ALLOCATION_FAILED");
            shared.upload_cancelled.store(true, Ordering::Release);
            return result;
        }
    };
    result.records = match reserve_fixed(shared.max_chunks) {
        Ok(items) => items,
        Err(_) => {
            shared.fail("TRACE_UPLOAD_RECORD_INDEX_ALLOCATION_FAILED");
            shared.upload_cancelled.store(true, Ordering::Release);
            return result;
        }
    };
    while let Ok(job) = rx.recv() {
        if shared.upload_cancelled.load(Ordering::Acquire) {
            break;
        }
        if !shared.reserve_control(UPLOAD_AUDIT_RESERVE) {
            shared.upload_cancelled.store(true, Ordering::Release);
            break;
        }
        let path = directory.join(&job.chunk.filename);
        let start_offset_ns = ns(shared.start.elapsed());
        let mut record = UploadRecord {
            ordinal: job.chunk.ordinal,
            queued_offset_ns: job.queued_offset_ns,
            start_offset_ns,
            persist_end_offset_ns: start_offset_ns,
            persist_duration_ns: 0,
            ack_durable_offset_ns: None,
            ack_journal_duration_ns: None,
            delete_end_offset_ns: None,
            delete_duration_ns: None,
            uploader_thread_id: thread_id(),
            outcome: "STARTED".into(),
            error: None,
        };
        let started = append_upload_journal(
            &directory,
            &serde_json::json!({"kind":"upload_start","clock":"invocation_monotonic_ns",
            "invocation_id":shared.config.invocation_id,"ordinal":job.chunk.ordinal,"sha256":job.chunk.sha256,
            "bytes":job.chunk.bytes,"queued_offset_ns":job.queued_offset_ns,"start_offset_ns":start_offset_ns}),
        );
        if let Err(error) = started {
            shared.fail("TRACE_UPLOAD_JOURNAL_FAILED");
            record.outcome = "START_JOURNAL_FAILED".into();
            record.error = Some(bounded_error(&shared, error));
        } else {
            let call_start = Instant::now();
            // A sink panic must not lose the sealed chunk or deadlock the writer.
            let persisted = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| {
                sink.persist(&path, &job.chunk)
            }));
            record.persist_duration_ns = ns(call_start.elapsed());
            record.persist_end_offset_ns = ns(shared.start.elapsed());
            result.sink_ns = result.sink_ns.saturating_add(record.persist_duration_ns);
            match persisted {
                Ok(Ok(ack)) => {
                    if ack.len() > UPLOAD_ACK_MAX_BYTES || ack.capacity() > UPLOAD_ACK_MAX_BYTES {
                        shared.fail("TRACE_UPLOAD_ACK_TOO_LARGE");
                        record.outcome = "ACK_TOO_LARGE".into();
                    } else if !shared.reserve_control(UPLOAD_ACK_MAX_BYTES + 128) {
                        record.outcome = "ACK_MEMORY_BUDGET_EXCEEDED".into();
                    } else {
                        let ack_start = Instant::now();
                        let acknowledged = append_upload_journal(
                            &directory,
                            &serde_json::json!({"kind":"upload_end","clock":"invocation_monotonic_ns",
                            "invocation_id":shared.config.invocation_id,"ordinal":job.chunk.ordinal,"outcome":"ACKNOWLEDGED",
                            "persist_end_offset_ns":record.persist_end_offset_ns,"persist_duration_ns":record.persist_duration_ns,
                            "remote_ack":ack}),
                        );
                        record.ack_journal_duration_ns = Some(ns(ack_start.elapsed()));
                        match acknowledged {
                            Ok(()) => {
                                record.ack_durable_offset_ns = Some(ns(shared.start.elapsed()));
                                result.acknowledgements.push(ack);
                                let delete_start = Instant::now();
                                match std::fs::remove_file(&path) {
                                    Ok(()) => {
                                        shared
                                            .spool_bytes
                                            .fetch_sub(job.chunk.bytes, Ordering::AcqRel);
                                        record.outcome = "ACKNOWLEDGED_AND_DELETED".into();
                                    }
                                    Err(error) => {
                                        shared.fail("TRACE_SPOOL_DELETE_FAILED");
                                        record.outcome = "ACKNOWLEDGED_DELETE_FAILED".into();
                                        record.error = Some(bounded_error(&shared, error));
                                    }
                                }
                                record.delete_duration_ns = Some(ns(delete_start.elapsed()));
                                record.delete_end_offset_ns = Some(ns(shared.start.elapsed()));
                            }
                            Err(error) => {
                                shared.fail("TRACE_UPLOAD_JOURNAL_FAILED");
                                record.outcome = "ACK_JOURNAL_FAILED".into();
                                record.error = Some(bounded_error(&shared, error));
                            }
                        }
                    }
                }
                Ok(Err(error)) => {
                    shared.fail("TRACE_SINK_FAILED");
                    record.outcome = "SINK_FAILED".into();
                    record.error = Some(bounded_error(&shared, error));
                }
                Err(_) => {
                    shared.fail("TRACE_SINK_PANICKED");
                    record.outcome = "SINK_PANICKED".into();
                    record.error = Some("sink panicked; sealed chunk retained".into());
                }
            }
        }
        let success = record.outcome == "ACKNOWLEDGED_AND_DELETED";
        if !success {
            // Failure receipts are best effort if the journal itself is unavailable.
            let _ = append_upload_journal(
                &directory,
                &serde_json::json!({"kind":"upload_end","clock":"invocation_monotonic_ns",
                "invocation_id":shared.config.invocation_id,"record":record}),
            );
            shared.upload_cancelled.store(true, Ordering::Release);
        }
        result.records.push(record);
        // Do not retry forever or drain a failed upload backlog through the network.
        if !success {
            break;
        }
    }
    result.thread_cpu_ns = cpu_start
        .zip(thread_cpu_ns())
        .and_then(|(a, b)| b.checked_sub(a));
    result
}

fn write_loop(
    shared: Arc<Shared>,
    directory: PathBuf,
    sink: Option<Box<dyn ChunkSink>>,
    mut source: WriterSource,
    finalization_rx: Option<mpsc::Receiver<RemoteProducerFinalization>>,
    finalization_wait: Duration,
    remote_invocation_id: Option<String>,
    ready: Option<mpsc::SyncSender<Result<(), String>>>,
) -> io::Result<TraceSummary> {
    let writer_begin = Instant::now();
    let writer_cpu_start = thread_cpu_ns();
    let has_sink = sink.is_some();
    let capacity = if has_sink {
        upload_capacity(&shared.config)
    } else {
        0
    };
    let descriptor_reservation = if has_sink {
        (capacity + 2) * UPLOAD_DESCRIPTOR_RESERVE
    } else {
        0
    };
    let (mut upload_tx, uploader) = if let Some(sink) = sink {
        if capacity == 0 || !shared.reserve_control(descriptor_reservation) {
            return Err(io::Error::other(
                "no upload descriptor capacity within control budget",
            ));
        }
        let (tx, rx) = mpsc::sync_channel(capacity);
        let state = shared.clone();
        let destination = directory.clone();
        let thread = thread::Builder::new()
            .name("granular-trace-uploader".into())
            .stack_size(512 * 1024)
            .spawn(move || upload_loop(state, rx, destination, sink))?;
        (Some(tx), Some(thread))
    } else {
        (None, None)
    };
    let remote_mode = source.is_remote();
    let mut bytes = TraceChunkBuffer::new(&shared.arena, shared.config.chunk_bytes)?;
    let mut spare_bytes = if remote_mode {
        Some(TraceChunkBuffer::new(&shared.arena, shared.config.chunk_bytes)?)
    } else {
        None
    };
    // Allocate bounded index storage once. The control budget determines the
    // capacity, and the vectors cannot grow beyond it during the query.
    let mut chunk_index = ArenaArray::<ChunkIndexEntry>::new(&shared.arena, shared.max_chunks)?;
    let mut control_index =
        ArenaArray::<ChunkControlRecord>::new(&shared.arena, shared.max_chunks)?;
    let mut progress = ChunkControlRecord::default();
    let mut boundaries = BoundaryTable::with_capacity(&shared.arena, shared.boundary_capacity)?;
    let mut remote_boundary_ids = if remote_mode {
        Some(BoundaryIdTable::new(&shared.arena, MAX_BOUNDARIES)?)
    } else {
        None
    };
    let mut chunk_committer = if remote_mode {
        Some(ChunkCommitter::new(directory.clone(), shared.clone())?)
    } else {
        None
    };
    let mut count = 0;
    let mut first = 0;
    let mut last = 0;
    let mut total_bytes = 0u64;
    let mut last_flush = Instant::now();
    let mut flush = |bytes: &mut TraceChunkBuffer,
                     count: &mut u64,
                     first: u64,
                     last: u64,
                     progress: &mut ChunkControlRecord|
     -> io::Result<()> {
        if *count == 0 {
            return Ok(());
        }
        if let Err(error) = ensure_capacity(chunk_index.len(), shared.max_chunks, "chunk index") {
            shared.fail("TRACE_CHUNK_INDEX_CAP_EXCEEDED");
            return Err(error);
        }
        let seal_start = ns(shared.start.elapsed());
        if remote_mode && spare_bytes.is_none() {
            let result = chunk_committer
                .as_mut()
                .ok_or_else(|| io::Error::other("remote chunk committer is missing"))?
                .receive()
                .map_err(|error| {
                    shared.fail("TRACE_COMMITTER_DISCONNECTED");
                    error
                })?;
            spare_bytes = Some(accept_committed_chunk(
                result,
                &shared,
                &mut chunk_index,
                &mut control_index,
                &mut upload_tx,
            )?);
        }
        if let Err(error) = ensure_capacity(chunk_index.len(), shared.max_chunks, "chunk index") {
            shared.fail("TRACE_CHUNK_INDEX_CAP_EXCEEDED");
            return Err(error);
        }
        let length = bytes.len as u64;
        if total_bytes
            .checked_add(length)
            .is_none_or(|v| v > shared.config.total_cap_bytes)
        {
            shared.fail("TRACE_STORAGE_CAP_EXCEEDED");
            return Err(io::Error::other("trace total storage cap exceeded"));
        }
        let reservation =
            shared
                .spool_bytes
                .fetch_update(Ordering::AcqRel, Ordering::Acquire, |old| {
                    old.checked_add(length)
                        .filter(|&new| new <= shared.config.spool_cap_bytes)
                });
        let previous = match reservation {
            Ok(v) => v,
            Err(_) => {
                shared.fail("TRACE_STORAGE_CAP_EXCEEDED");
                return Err(io::Error::other("trace local spool cap exceeded"));
            }
        };
        shared
            .spool_high
            .fetch_max(previous + length, Ordering::Relaxed);
        // A partial local write keeps its reservation, preventing cap under-accounting.
        total_bytes += length;
        let ordinal = chunk_index.len() as u64;
        let filename = format!("chunk-{ordinal:08}.gtrace");
        if !shared.reserve_control(CHUNK_CONTROL_ENTRY_RESERVE) {
            return Err(io::Error::other("chunk index memory budget exceeded"));
        }
        progress.ordinal = ordinal;
        progress.writer_thread_id = thread_id();
        progress.seal_start_offset_ns = seal_start;
        progress.actual_buffer_age_ns =
            seal_start.saturating_sub(progress.first_buffered_offset_ns);

        if remote_mode {
            let next_buffer = spare_bytes
                .take()
                .ok_or_else(|| io::Error::other("both bounded chunk buffers are occupied"))?;
            let commit_buffer = std::mem::replace(bytes, next_buffer);
            let request = ChunkCommitRequest {
                buffer: commit_buffer,
                ordinal,
                bytes: length,
                events: *count,
                first_sequence: first,
                last_sequence: last,
                progress: std::mem::take(progress),
            };
            let committer = chunk_committer
                .as_mut()
                .ok_or_else(|| io::Error::other("remote chunk committer is missing"))?;
            if let Err(error) = committer.submit(request) {
                shared.fail("TRACE_COMMITTER_SUBMIT_FAILED");
                return Err(error);
            }
            *count = 0;
            return Ok(());
        }

        let path = directory.join(&filename);
        #[cfg(test)]
        if !remote_mode {
            if let Some(gate) = &shared.config.test_seal_gate {
                if gate.ordinal == ordinal {
                    if let Some(entered) = gate.entered.lock().unwrap().take() {
                        entered.send(()).map_err(io::Error::other)?;
                        gate.release
                            .lock()
                            .unwrap()
                            .recv_timeout(Duration::from_secs(5))
                            .map_err(io::Error::other)?;
                    }
                }
            }
        }
        let begin = Instant::now();
        let mut file = std::fs::OpenOptions::new()
            .write(true)
            .create_new(true)
            .open(&path)?;
        progress.file_create_ns = ns(begin.elapsed());
        let begin = Instant::now();
        file.write_all(bytes.as_slice())?;
        progress.file_write_ns = ns(begin.elapsed());
        let begin = Instant::now();
        file.sync_all()?;
        progress.file_sync_ns = ns(begin.elapsed());
        let begin = Instant::now();
        drop(file);
        progress.file_close_ns = ns(begin.elapsed());
        let begin = Instant::now();
        let sha256 = format!("{:x}", Sha256::digest(bytes.as_slice()));
        progress.chunk_hash_ns = ns(begin.elapsed());
        let chunk = ChunkRecord {
            ordinal,
            filename,
            bytes: length,
            sha256,
            events: *count,
            first_sequence: first,
            last_sequence: last,
        };
        // Persist the index before publishing its descriptor to the uploader.
        let journal_begin = Instant::now();
        let mut journal = std::fs::OpenOptions::new()
            .create(true)
            .append(true)
            .open(directory.join("chunks.jsonl"))?;
        serde_json::to_writer(&mut journal, &chunk)?;
        journal.write_all(b"\n")?;
        journal.sync_all()?;
        drop(journal);
        progress.index_encode_write_sync_ns = ns(journal_begin.elapsed());
        let begin = Instant::now();
        std::fs::File::open(&directory)?.sync_all()?;
        progress.directory_sync_ns = ns(begin.elapsed());
        progress.durable_offset_ns = ns(shared.start.elapsed());
        control_index.push(std::mem::take(progress))?;
        chunk_index.push(ChunkIndexEntry::from_record(&chunk)?)?;
        if !shared.upload_cancelled.load(Ordering::Acquire) {
            if let Some(tx) = &upload_tx {
                let job = UploadJob {
                    chunk,
                    queued_offset_ns: ns(shared.start.elapsed()),
                };
                match tx.try_send(job) {
                    Ok(()) => {}
                    Err(mpsc::TrySendError::Full(_)) => {
                        shared.fail("TRACE_UPLOAD_QUEUE_FULL");
                        shared.upload_cancelled.store(true, Ordering::Release);
                    }
                    Err(mpsc::TrySendError::Disconnected(_)) => {
                        shared.fail("TRACE_UPLOADER_DISCONNECTED");
                        shared.upload_cancelled.store(true, Ordering::Release);
                    }
                }
            }
        }
        bytes.reset();
        *count = 0;
        Ok(())
    };
    if let Some(ready) = ready {
        let _ = ready.send(Ok(()));
    }
    let mut writer_error: Option<&'static str> = None;
    let mut drained = false;
    let mut consumed_events = 0u64;
    loop {
        if source.is_remote() && source.deadline_reached() {
            shared.fail(source.deadline_failure_reason());
            break;
        }
        match source.poll(&shared)? {
            WriterPoll::Event(event) => {
                if !source.is_remote() {
                    shared.queued.fetch_sub(1, Ordering::Relaxed);
                } else if remote_boundary_ids
                    .as_mut()
                    .expect("remote boundary ID table")
                    .insert(event.record.boundary_id)
                    .is_err()
                {
                    shared.fail("TRACE_BOUNDARY_DICTIONARY_CAP_EXCEEDED");
                    writer_error = Some("boundary dictionary capacity exhausted");
                    continue;
                }
                if writer_error.is_some() {
                    continue;
                }
                if let Some(name) = event.local_boundary {
                    let bid = boundary_id(name);
                    if let Err(error) = boundaries.insert_or_check(bid, name) {
                        match error {
                            BoundaryInsertError::Collision => {
                                shared.fail("BOUNDARY_ID_COLLISION");
                                writer_error = Some("boundary ID collision");
                            }
                            BoundaryInsertError::Full => {
                                shared.fail("TRACE_BOUNDARY_DICTIONARY_CAP_EXCEEDED");
                                writer_error = Some("boundary dictionary capacity exhausted");
                            }
                        }
                        continue;
                    }
                }
                if bytes.len + RECORD_BYTES > shared.config.chunk_bytes {
                    if flush(&mut bytes, &mut count, first, last, &mut progress).is_err() {
                        shared.fail("TRACE_WRITE_FAILED");
                        writer_error = Some("trace flush failed");
                        continue;
                    }
                    last_flush = Instant::now();
                }
                if count == 0 {
                    first = event.record.sequence;
                    progress.first_buffered_offset_ns = ns(shared.start.elapsed());
                }
                if let Some(age) = event.queue_age_ns {
                    progress.max_observed_event_queue_age_ns =
                        progress.max_observed_event_queue_age_ns.max(age);
                    progress.max_observed_event_queue_age_available = Some(true);
                } else if source.is_remote() {
                    progress.max_observed_event_queue_age_available = Some(false);
                }
                last = event.record.sequence;
                let encode_begin = Instant::now();
                if bytes.append_record(event.record).is_err() {
                    shared.fail("TRACE_CHUNK_BUFFER_CAP_EXCEEDED");
                    writer_error = Some("trace chunk buffer capacity exhausted");
                    continue;
                }
                let encode_ns = ns(encode_begin.elapsed());
                progress.event_encoding_calls += 1;
                progress.event_encoding_ns = progress.event_encoding_ns.saturating_add(encode_ns);
                progress.max_event_encoding_ns = progress.max_event_encoding_ns.max(encode_ns);
                count += 1;
                consumed_events += 1;
            }
            WriterPoll::Idle => {}
            WriterPoll::Abandoned => shared.fail("REMOTE_RING_ABANDONED_RESERVATION"),
            WriterPoll::Incomplete(reason) => {
                shared.fail(reason);
                break;
            }
            WriterPoll::Drained => {
                drained = true;
                break;
            }
        }
        if writer_error.is_none()
            && last_flush.elapsed() >= Duration::from_millis(shared.config.flush_interval_ms)
        {
            if flush(&mut bytes, &mut count, first, last, &mut progress).is_err() {
                shared.fail("TRACE_WRITE_FAILED");
                writer_error = Some("trace flush failed");
            }
            last_flush = Instant::now();
        }
        if !source.is_remote()
            && shared.sealed.load(Ordering::Acquire)
            && shared.queued.load(Ordering::Acquire) == 0
        {
            break;
        }
    }
    if writer_error.is_none() {
        if flush(&mut bytes, &mut count, first, last, &mut progress).is_err() {
            shared.fail("TRACE_WRITE_FAILED");
            writer_error = Some("trace flush failed");
        }
    }
    drop(flush);

    // A final chunk is visible to indexes and upload only after the committer
    // returns its successful file+journal+directory durability result.
    let mut chunk_committer_costs = None;
    if let Some(committer) = chunk_committer.as_mut() {
        if committer.in_flight {
            match committer.receive() {
                Ok(result) => match accept_committed_chunk(
                    result,
                    &shared,
                    &mut chunk_index,
                    &mut control_index,
                    &mut upload_tx,
                ) {
                    Ok(buffer) => spare_bytes = Some(buffer),
                    Err(error) => {
                        shared.fail("TRACE_WRITE_FAILED");
                        writer_error.get_or_insert("trace commit failed");
                        let _ = error;
                    }
                },
                Err(error) => {
                    shared.fail("TRACE_COMMITTER_DISCONNECTED");
                    writer_error.get_or_insert("trace committer disconnected");
                    let _ = error;
                }
            }
        }
        match committer.finish() {
            Ok(mut costs) => {
                costs.chunk_buffer_capacity_bytes = bytes.capacity
                    + spare_bytes.as_ref().map_or(0, |buffer| buffer.capacity);
                chunk_committer_costs = Some(costs);
            }
            Err(error) => {
                shared.fail("TRACE_COMMITTER_FAILED");
                writer_error.get_or_insert("trace committer failed");
                let _ = error;
            }
        }
    }
    // Closing the sole descriptor sender lets the uploader finish its finite queue.
    drop(upload_tx.take());
    let join_begin = Instant::now();
    let uploads = match uploader {
        Some(handle) => match handle.join() {
            Ok(v) => v,
            Err(_) => {
                shared.fail("TRACE_UPLOADER_PANICKED");
                UploadResult::default()
            }
        },
        None => UploadResult::default(),
    };
    let final_uploader_join_ns = ns(join_begin.elapsed());
    let mut remote_finalization = None;
    if source.is_remote() {
        if !drained {
            shared.fail("REMOTE_RING_NOT_DRAINED");
        }
        match finalization_rx {
            Some(receiver) => match receiver.recv_timeout(finalization_wait) {
                Ok(finalization) => remote_finalization = Some(finalization),
                Err(mpsc::RecvTimeoutError::Timeout) => {
                    shared.fail("REMOTE_FINALIZATION_TIMEOUT");
                }
                Err(mpsc::RecvTimeoutError::Disconnected) => {
                    shared.fail("REMOTE_FINALIZATION_MISSING");
                }
            },
            None => shared.fail("REMOTE_FINALIZATION_MISSING"),
        }
        if let Some(finalization) = &remote_finalization {
            let snapshot = source.ring_snapshot().expect("remote ring snapshot");
            if Some(finalization.invocation_id.as_str()) != remote_invocation_id.as_deref()
                || finalization.schema_version != 1
            {
                shared.fail("REMOTE_FINALIZATION_IDENTITY_MISMATCH");
            }
            if finalization.enabled != shared.config.enabled {
                shared.fail("REMOTE_FINALIZATION_ENABLED_MISMATCH");
            }
            if !finalization.complete_at_seal
                || !finalization.admissions_closed
                || !finalization.active_producers_drained_at_seal
                || finalization.ring_incomplete
                || finalization.ring_overflow
                || snapshot.incomplete
                || snapshot.overflow
                || !snapshot.producer_closed
                || snapshot.committed != finalization.committed_events
                || consumed_events != finalization.committed_events
                || finalization.attempted_events
                    != finalization
                        .committed_events
                        .saturating_add(finalization.rejected_events)
            {
                shared.fail("REMOTE_PRODUCER_INCOMPLETE");
            }
            if finalization.ring_capacity != snapshot.capacity
                || finalization.ring_reserved != snapshot.reserved
                || finalization.ring_consumed > snapshot.consumed
                || finalization.ring_abandoned != snapshot.abandoned
                || Some(finalization.shared_ring_mapping_bytes) != source.ring_mapped_bytes()
            {
                // The mapping size is validated by Ring::mapped_bytes in the
                // producer snapshot; no unrelated helper clock is involved.
                shared.fail("REMOTE_RING_SNAPSHOT_MISMATCH");
            }
            if let Some(ids) = &remote_boundary_ids {
                if ids
                    .ids
                    .as_slice()
                    .iter()
                    .any(|id| !finalization.boundaries.contains_key(id))
                    || finalization
                        .boundaries
                        .iter()
                        .any(|(id, name)| boundary_id(name) != *id)
                {
                    shared.fail("REMOTE_BOUNDARY_DICTIONARY_MISMATCH");
                }
            }
            for reason in &finalization.failure_reasons {
                shared.fail(reason);
            }
            shared
                .sequence
                .store(finalization.attempted_events, Ordering::Relaxed);
            shared
                .rejected
                .store(finalization.rejected_events, Ordering::Relaxed);
            shared
                .open
                .store(finalization.open_spans, Ordering::Relaxed);
            shared
                .wait_count
                .store(finalization.producer_wait_count, Ordering::Relaxed);
            shared
                .wait_ns
                .store(finalization.producer_wait_ns, Ordering::Relaxed);
            shared
                .max_wait_ns
                .store(finalization.producer_max_wait_ns, Ordering::Relaxed);
        } else {
            shared.sequence.store(consumed_events, Ordering::Relaxed);
        }
    }
    let open = shared.open.load(Ordering::Relaxed);
    if open != 0 {
        shared.fail("OPEN_SPANS_AT_SEAL");
    }
    if writer_error.is_some() {
        shared.fail("TRACE_WRITER_FAILED");
    }
    let attempted = shared.sequence.load(Ordering::Relaxed);
    let durable_events = chunk_index
        .as_slice()
        .iter()
        .map(|chunk| chunk.events)
        .sum::<u64>();
    if durable_events != attempted {
        shared.fail("EVENT_COUNT_MISMATCH");
    }
    if has_sink && uploads.acknowledgements.len() != chunk_index.len() {
        shared.fail("UNACKNOWLEDGED_TRACE_CHUNKS");
    }
    let mut chunks = Vec::new();
    chunks
        .try_reserve_exact(chunk_index.len())
        .map_err(io::Error::other)?;
    for entry in chunk_index.as_slice() {
        chunks.push((*entry).to_record()?);
    }
    let mut control_chunks = Vec::new();
    control_chunks
        .try_reserve_exact(control_index.len())
        .map_err(io::Error::other)?;
    control_chunks.extend_from_slice(control_index.as_slice());
    let metadata_registry_capacity = shared.metadata.lock().unwrap().capacity();
    let summary = TraceSummary {
        schema_version: 3,
        invocation_id: shared.config.invocation_id.clone(),
        enabled: shared.config.enabled,
        complete: !shared.failed.load(Ordering::Acquire),
        failure_reasons: shared.reasons.lock().unwrap().to_strings()?,
        attempted_events: attempted,
        encoded_events: consumed_events,
        written_events: durable_events,
        writer_pipeline_schema_version: 2,
        written_events_scope: "DURABLE_COMMITTED_CHUNK_PREFIX".into(),
        rejected_events: shared.rejected.load(Ordering::Relaxed),
        open_spans: open,
        producer_wait_count: shared.wait_count.load(Ordering::Relaxed),
        producer_wait_ns: shared.wait_ns.load(Ordering::Relaxed),
        producer_max_wait_ns: shared.max_wait_ns.load(Ordering::Relaxed),
        clock_origin_unix_ns: if source.is_remote() {
            remote_finalization
                .as_ref()
                .map(|finalization| finalization.clock_origin_unix_ns.clone())
                .unwrap_or_default()
        } else {
            shared.unix_ns.clone()
        },
        event_clock_origin_available: if source.is_remote() {
            remote_finalization
                .as_ref()
                .is_some_and(|finalization| !finalization.clock_origin_unix_ns.is_empty())
        } else {
            true
        },
        record_bytes: RECORD_BYTES,
        configured_memory_budget_bytes: shared.config.memory_budget_bytes,
        telemetry_pool: shared.config.telemetry_pool.as_ref().map(|pool| pool.snapshot()),
        telemetry_arena_capacity_bytes: shared.arena.capacity(),
        telemetry_arena_used_bytes: shared.arena.used_bytes(),
        remote_producer_arena_bytes: remote_finalization
            .as_ref()
            .map(|finalization| finalization.configured_producer_arena_bytes),
        shared_ring_mapping_bytes: source.ring_mapped_bytes().or_else(|| {
            remote_finalization
                .as_ref()
                .map(|finalization| finalization.shared_ring_mapping_bytes)
        }),
        configured_producer_wait_ms: if source.is_remote() {
            remote_finalization
                .as_ref()
                .map(|finalization| finalization.configured_producer_wait_ms)
        } else {
            Some(shared.config.producer_wait_ms)
        },
        queue_capacity: source.queue_capacity(&shared),
        queue_kind: source.queue_kind().to_owned(),
        bounded_chunk_index_capacity: shared.max_chunks,
        bounded_metadata_registry_capacity: metadata_registry_capacity,
        queue_high_water_events: source.queue_high_water(&shared),
        queue_high_water_includes_inflight_reservations: Some(!source.is_remote()),
        local_spool_high_water_bytes: shared.spool_high.load(Ordering::Relaxed),
        sink_duration_ns: uploads.sink_ns,
        sink_acknowledgements: uploads.acknowledgements,
        sink_uploads: uploads.records,
        upload_queue_capacity: capacity,
        upload_descriptor_reservation_bytes: descriptor_reservation,
        control_reserved_bytes: shared.metadata_bytes.load(Ordering::Relaxed),
        local_spool_remaining_bytes: shared.spool_bytes.load(Ordering::Relaxed),
        collector_costs: CollectorCosts {
            clock_domain: if source.is_remote() {
                format!("helper:{}", shared.config.invocation_id)
            } else {
                format!("worker:{}", shared.config.invocation_id)
            },
            accounting: "NONRECURSIVE_PER_CHUNK; encoder and committer thread costs are separate; per-chunk sync includes durable file, index, and directory work; final trace-index serialization/sync is outside this finite record".into(),
            writer_thread_cpu_ns: writer_cpu_start.zip(thread_cpu_ns()).and_then(|(a, b)| b.checked_sub(a)),
            uploader_thread_cpu_ns: uploads.thread_cpu_ns,
            writer_elapsed_ns: ns(writer_begin.elapsed()),
            final_uploader_join_ns,
            remote_drain_queue: source.remote_drain_costs(),
            chunk_committer: chunk_committer_costs,
            chunks: control_chunks,
        },
        chunks,
        boundaries: remote_finalization
            .as_ref()
            .map(|finalization| finalization.boundaries.clone())
            .unwrap_or_else(|| boundaries.to_map()),
        // Materialize the historical lexical map at finish; live registry
        // controls and keys remain in the arena during recording.
        metadata: remote_finalization
            .as_ref()
            .map(|finalization| finalization.metadata.clone())
            .unwrap_or_else(|| MetadataMap {
                entries: shared.metadata.lock().unwrap().into_ordered_map(),
            }),
    };
    let mut out = std::fs::OpenOptions::new()
        .write(true)
        .create_new(true)
        .open(directory.join("trace-index.json"))?;
    {
        let mut capped = CappedWriter {
            inner: &mut out,
            remaining: TRACE_INDEX_FILE_MAX_BYTES,
        };
        serde_json::to_writer_pretty(&mut capped, &summary)?;
        capped.write_all(b"\n")?;
    }
    out.sync_all()?;
    Ok(summary)
}
fn ns(duration: Duration) -> u64 {
    duration.as_nanos().min(u64::MAX as u128) as u64
}
fn thread_id() -> u64 {
    thread_local! {static ID:u64=native_thread_id();}
    ID.with(|id| *id)
}
fn native_thread_id() -> u64 {
    #[cfg(target_os = "linux")]
    {
        return unsafe { libc::syscall(libc::SYS_gettid) } as u64;
    }
    #[cfg(target_os = "macos")]
    {
        let mut id = 0u64;
        unsafe { libc::pthread_threadid_np(0, &mut id) };
        return id;
    }
    #[allow(unreachable_code)]
    {
        static NEXT: AtomicU64 = AtomicU64::new(1);
        NEXT.fetch_add(1, Ordering::Relaxed)
    }
}
pub fn thread_cpu_ns() -> Option<u64> {
    #[cfg(unix)]
    {
        let mut ts = libc::timespec {
            tv_sec: 0,
            tv_nsec: 0,
        };
        if unsafe { libc::clock_gettime(libc::CLOCK_THREAD_CPUTIME_ID, &mut ts) } == 0 {
            return Some(
                (ts.tv_sec as u64)
                    .saturating_mul(1_000_000_000)
                    .saturating_add(ts.tv_nsec as u64),
            );
        }
    }
    None
}
#[cfg(test)]
mod tests;
