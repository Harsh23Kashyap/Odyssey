//! Shared reservation ledger for code-owned telemetry buffers.
//!
//! This is a logical capacity guard, not a process allocator or RSS limit. A
//! lease must be held for the lifetime of the corresponding bounded component.
//! Allocations inside stock runtimes/SDKs and serde internals remain outside a
//! hard physical-memory guarantee; see config/telemetry-memory-pool-v1.json.

use std::{
    io,
    sync::{
        atomic::{AtomicUsize, Ordering},
        Arc,
    },
};

pub const MIB: usize = 1024 * 1024;
pub const TOTAL_BYTES: usize = 64 * MIB;
pub const RECORDER_BYTES: usize = 32 * MIB;
pub const COLLECTOR_STATE_BYTES: usize = 8 * MIB;
pub const PARSER_BYTES: usize = 12 * MIB;
pub const PLATFORM_UPLOAD_BYTES: usize = 8 * MIB;
pub const SAMPLER_BYTES: usize = 2 * MIB;
pub const RESULT_INDEX_BYTES: usize = 1 * MIB;
pub const SAFETY_RESERVE_BYTES: usize = 1 * MIB;

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
#[repr(usize)]
pub enum PoolClass {
    Recorder = 0,
    CollectorState = 1,
    Parser = 2,
    PlatformUpload = 3,
    Sampler = 4,
    ResultIndex = 5,
}

const CLASS_CAPS: [usize; 6] = [
    RECORDER_BYTES,
    COLLECTOR_STATE_BYTES,
    PARSER_BYTES,
    PLATFORM_UPLOAD_BYTES,
    SAMPLER_BYTES,
    RESULT_INDEX_BYTES,
];

#[derive(Debug)]
pub struct TelemetryMemoryPool {
    total_limit: usize,
    usable_limit: usize,
    used: AtomicUsize,
    peak_used: AtomicUsize,
    per_class: [AtomicUsize; 6],
    peak_per_class: [AtomicUsize; 6],
}

impl TelemetryMemoryPool {
    pub fn approved_v1() -> io::Result<Arc<Self>> {
        let sum = CLASS_CAPS
            .iter()
            .try_fold(SAFETY_RESERVE_BYTES, |a, b| a.checked_add(*b));
        if sum != Some(TOTAL_BYTES) {
            return Err(io::Error::new(
                io::ErrorKind::InvalidData,
                "telemetry pool manifest arithmetic mismatch",
            ));
        }
        Ok(Arc::new(Self {
            total_limit: TOTAL_BYTES,
            usable_limit: TOTAL_BYTES - SAFETY_RESERVE_BYTES,
            used: AtomicUsize::new(0),
            peak_used: AtomicUsize::new(0),
            per_class: std::array::from_fn(|_| AtomicUsize::new(0)),
            peak_per_class: std::array::from_fn(|_| AtomicUsize::new(0)),
        }))
    }

    pub fn reserve(self: &Arc<Self>, class: PoolClass, bytes: usize) -> io::Result<PoolLease> {
        let class_used = &self.per_class[class as usize];
        let class_cap = CLASS_CAPS[class as usize];
        let mut old_class = class_used.load(Ordering::Acquire);
        loop {
            let next = old_class
                .checked_add(bytes)
                .filter(|n| *n <= class_cap)
                .ok_or_else(|| {
                    io::Error::new(
                        io::ErrorKind::OutOfMemory,
                        "telemetry class reservation exhausted",
                    )
                })?;
            match class_used.compare_exchange_weak(
                old_class,
                next,
                Ordering::AcqRel,
                Ordering::Acquire,
            ) {
                Ok(_) => break,
                Err(actual) => old_class = actual,
            }
        }

        let mut old_total = self.used.load(Ordering::Acquire);
        loop {
            let Some(next) = old_total
                .checked_add(bytes)
                .filter(|n| *n <= self.usable_limit)
            else {
                class_used.fetch_sub(bytes, Ordering::AcqRel);
                return Err(io::Error::new(
                    io::ErrorKind::OutOfMemory,
                    "shared telemetry reservation exhausted",
                ));
            };
            match self.used.compare_exchange_weak(
                old_total,
                next,
                Ordering::AcqRel,
                Ordering::Acquire,
            ) {
                Ok(_) => {
                    let class_now = class_used.load(Ordering::Acquire);
                    self.peak_per_class[class as usize].fetch_max(class_now, Ordering::AcqRel);
                    self.peak_used.fetch_max(next, Ordering::AcqRel);
                    break;
                }
                Err(actual) => old_total = actual,
            }
        }
        Ok(PoolLease {
            pool: self.clone(),
            class,
            bytes,
        })
    }

    pub fn snapshot(&self) -> PoolSnapshot {
        let names = class_names();
        let mut reserved_by_class = std::collections::BTreeMap::new();
        let mut peak_by_class = std::collections::BTreeMap::new();
        let mut limit_by_class = std::collections::BTreeMap::new();
        for (i, name) in names.into_iter().enumerate() {
            reserved_by_class.insert(name.to_owned(), self.per_class[i].load(Ordering::Acquire));
            peak_by_class.insert(
                name.to_owned(),
                self.peak_per_class[i].load(Ordering::Acquire),
            );
            limit_by_class.insert(name.to_owned(), CLASS_CAPS[i]);
        }
        PoolSnapshot {
            schema_version: 1,
            total_limit_bytes: self.total_limit,
            usable_limit_bytes: self.usable_limit,
            reserved_bytes: self.used.load(Ordering::Acquire),
            peak_reserved_bytes: self.peak_used.load(Ordering::Acquire),
            reserved_by_class,
            peak_by_class,
            limit_by_class,
            safety_reserve_bytes: SAFETY_RESERVE_BYTES,
            physical_rss_cap: false,
        }
    }
}

const fn class_names() -> [&'static str; 6] {
    [
        "recorder",
        "internal_collector_state",
        "telemetry_parse",
        "platform_upload",
        "sampler",
        "result_index",
    ]
}

pub struct PoolLease {
    pool: Arc<TelemetryMemoryPool>,
    class: PoolClass,
    bytes: usize,
}
impl PoolLease {
    pub fn bytes(&self) -> usize {
        self.bytes
    }
}
impl Drop for PoolLease {
    fn drop(&mut self) {
        self.pool.per_class[self.class as usize].fetch_sub(self.bytes, Ordering::AcqRel);
        self.pool.used.fetch_sub(self.bytes, Ordering::AcqRel);
    }
}

#[derive(Clone, Debug, serde::Serialize, serde::Deserialize)]
pub struct PoolSnapshot {
    pub schema_version: u32,
    pub total_limit_bytes: usize,
    pub usable_limit_bytes: usize,
    pub reserved_bytes: usize,
    pub peak_reserved_bytes: usize,
    pub reserved_by_class: std::collections::BTreeMap<String, usize>,
    pub peak_by_class: std::collections::BTreeMap<String, usize>,
    pub limit_by_class: std::collections::BTreeMap<String, usize>,
    pub safety_reserve_bytes: usize,
    pub physical_rss_cap: bool,
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn approved_caps_sum_to_64_mib_and_leave_safety_reserve() {
        assert_eq!(
            CLASS_CAPS.iter().sum::<usize>() + SAFETY_RESERVE_BYTES,
            TOTAL_BYTES
        );
        let pool = TelemetryMemoryPool::approved_v1().unwrap();
        assert_eq!(
            pool.snapshot().usable_limit_bytes,
            TOTAL_BYTES - SAFETY_RESERVE_BYTES
        );
    }

    #[test]
    fn aggregate_and_per_class_exhaustion_fail_closed_and_release() {
        let pool = TelemetryMemoryPool::approved_v1().unwrap();
        let _recorder = pool.reserve(PoolClass::Recorder, RECORDER_BYTES).unwrap();
        assert!(pool.reserve(PoolClass::Recorder, 1).is_err());
        let _state = pool
            .reserve(PoolClass::CollectorState, COLLECTOR_STATE_BYTES)
            .unwrap();
        let _parser = pool.reserve(PoolClass::Parser, PARSER_BYTES).unwrap();
        let _uploader = pool
            .reserve(PoolClass::PlatformUpload, PLATFORM_UPLOAD_BYTES)
            .unwrap();
        let _sampler = pool.reserve(PoolClass::Sampler, SAMPLER_BYTES).unwrap();
        let _index = pool
            .reserve(PoolClass::ResultIndex, RESULT_INDEX_BYTES)
            .unwrap();
        assert_eq!(
            pool.snapshot().reserved_bytes,
            TOTAL_BYTES - SAFETY_RESERVE_BYTES
        );
        assert!(pool.reserve(PoolClass::Sampler, 1).is_err());
    }

    #[test]
    fn remote_helper_accounting_manifest_is_distinct_from_legacy_pool_classes() {
        let manifest: serde_json::Value = serde_json::from_str(include_str!(
            "../../../config/telemetry-memory-pool-v1.json"
        ))
        .unwrap();
        let rows = manifest["classes"].as_array().unwrap();
        let mut limits = std::collections::BTreeMap::new();
        for row in rows {
            limits.insert(
                row["id"].as_str().unwrap().to_owned(),
                row["limit_bytes"].as_u64().unwrap() as usize,
            );
        }
        assert_eq!(manifest["schema_version"], 2);
        assert_eq!(limits["worker_fixed_heap"], 16 * MIB);
        assert_eq!(limits["helper_rlimit_as"], 40 * MIB);
        assert_eq!(limits["unassigned_headroom"], 8 * MIB);
        assert_eq!(limits.values().sum::<usize>(), TOTAL_BYTES);
        assert_eq!(
            manifest["accounting_model"]["producer_arena_bytes"],
            4 * MIB
        );
        assert_eq!(
            manifest["accounting_model"]["helper_rust_global_alloc_cap_bytes"],
            31 * MIB
        );
        assert_eq!(
            manifest["accounting_model"]["shared_ring_mapping_bytes"],
            1_052_672
        );
        assert_eq!(manifest["strict_64_mib_allocation_gate"], "NOT_MET");
        assert_eq!(manifest["producer_wait_ms"], 100);
    }

    #[test]
    fn peak_reservations_survive_component_release_for_final_trace_summary() {
        let pool = TelemetryMemoryPool::approved_v1().unwrap();
        {
            let _sampler = pool.reserve(PoolClass::Sampler, SAMPLER_BYTES).unwrap();
            assert_eq!(pool.snapshot().reserved_bytes, SAMPLER_BYTES);
        }
        let snapshot = pool.snapshot();
        assert_eq!(snapshot.reserved_bytes, 0);
        assert_eq!(snapshot.peak_reserved_bytes, SAMPLER_BYTES);
        assert_eq!(snapshot.peak_by_class["sampler"], SAMPLER_BYTES);
    }
}
