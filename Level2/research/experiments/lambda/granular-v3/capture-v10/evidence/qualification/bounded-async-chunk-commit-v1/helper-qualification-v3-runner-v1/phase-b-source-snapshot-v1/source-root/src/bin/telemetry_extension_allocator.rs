//! Requested-byte cap for Rust global allocations in the standalone extension.
//!
//! This observes allocations made through Rust's `GlobalAlloc` interface. It
//! does not count native `malloc`/`mmap`, stacks, allocator fragmentation, or
//! process RSS. The configured limit is therefore a Rust-allocation budget,
//! not a physical-memory limit.

use std::alloc::{GlobalAlloc, Layout, System};
use std::sync::atomic::{AtomicU64, AtomicUsize, Ordering};

pub const DEFAULT_CAP_BYTES: usize = 31 * 1024 * 1024;
const MAX_CAP_BYTES: usize = DEFAULT_CAP_BYTES;
pub const CAP_ENV: &str = "GRANULAR_TELEMETRY_RUST_ALLOC_CAP_BYTES";

pub struct CappedSystemAllocator {
    limit: AtomicUsize,
    live: AtomicUsize,
    high_water: AtomicUsize,
    denied_allocations: AtomicU64,
}

impl CappedSystemAllocator {
    pub const fn new(limit: usize) -> Self {
        Self {
            limit: AtomicUsize::new(limit),
            live: AtomicUsize::new(0),
            high_water: AtomicUsize::new(0),
            denied_allocations: AtomicU64::new(0),
        }
    }

    /// Change the cap before starting worker threads. Existing live bytes must
    /// fit under the new cap. Production starts with the maximum cap already
    /// active, then this may lower it from the environment.
    pub fn set_limit_before_threads(&self, limit: usize) -> Result<(), &'static str> {
        if limit == 0 || limit > MAX_CAP_BYTES {
            return Err("Rust allocator cap must be in 1..=31 MiB");
        }
        if self.live.load(Ordering::Acquire) > limit {
            return Err("Rust allocator cap is below current live allocation bytes");
        }
        self.limit.store(limit, Ordering::Release);
        Ok(())
    }

    pub fn snapshot(&self) -> AllocatorSnapshot {
        AllocatorSnapshot {
            cap_bytes: self.limit.load(Ordering::Acquire),
            live_bytes: self.live.load(Ordering::Acquire),
            high_water_bytes: self.high_water.load(Ordering::Acquire),
            denied_allocations: self.denied_allocations.load(Ordering::Acquire),
        }
    }

    /// Write the current accounting without heap formatting. The report's
    /// own bytes therefore do not change the high-water value being reported.
    pub fn write_report(&self, boundary: &str) {
        let snapshot = self.snapshot();
        let mut buffer = [0u8; 384];
        let mut len = 0;
        append(
            &mut buffer,
            &mut len,
            b"GRANULAR_TELEMETRY_RUST_ALLOCATOR boundary=",
        );
        append(
            &mut buffer,
            &mut len,
            &boundary.as_bytes()[..boundary.len().min(64)],
        );
        append(&mut buffer, &mut len, b" cap_bytes=");
        append_number(&mut buffer, &mut len, snapshot.cap_bytes);
        append(&mut buffer, &mut len, b" live_bytes=");
        append_number(&mut buffer, &mut len, snapshot.live_bytes);
        append(&mut buffer, &mut len, b" high_water_bytes=");
        append_number(&mut buffer, &mut len, snapshot.high_water_bytes);
        append(&mut buffer, &mut len, b" denied_allocations=");
        append_number(&mut buffer, &mut len, snapshot.denied_allocations as usize);
        append(&mut buffer, &mut len, b" coverage=rust_global_alloc_only\n");
        #[cfg(unix)]
        unsafe {
            let _ = libc::write(libc::STDERR_FILENO, buffer.as_ptr().cast(), len);
        }
    }

    fn reserve(&self, amount: usize) -> bool {
        if amount == 0 {
            return true;
        }
        let mut old = self.live.load(Ordering::Acquire);
        loop {
            let Some(next) = old
                .checked_add(amount)
                .filter(|next| *next <= self.limit.load(Ordering::Acquire))
            else {
                self.denied_allocations.fetch_add(1, Ordering::Relaxed);
                self.write_failure_report(AllocationFailureKind::RequestedByteCap, amount);
                return false;
            };
            match self
                .live
                .compare_exchange_weak(old, next, Ordering::AcqRel, Ordering::Acquire)
            {
                Ok(_) => {
                    self.high_water.fetch_max(next, Ordering::AcqRel);
                    return true;
                }
                Err(actual) => old = actual,
            }
        }
    }

    fn release(&self, amount: usize) {
        if amount != 0 {
            let previous = self.live.fetch_sub(amount, Ordering::AcqRel);
            debug_assert!(
                previous >= amount,
                "allocator live-byte accounting underflow"
            );
        }
    }

    fn write_failure_report(&self, kind: AllocationFailureKind, requested_bytes: usize) {
        let snapshot = self.snapshot();
        let (vm_size_available, vm_size_bytes) = current_vm_size();
        let (buffer, len) = format_failure_report(
            kind,
            requested_bytes,
            snapshot,
            vm_size_available,
            vm_size_bytes,
        );
        #[cfg(unix)]
        unsafe {
            let _ = libc::write(libc::STDERR_FILENO, buffer.as_ptr().cast(), len);
        }
    }
}

fn format_failure_report(
    kind: AllocationFailureKind,
    requested_bytes: usize,
    snapshot: AllocatorSnapshot,
    vm_size_available: bool,
    vm_size_bytes: usize,
) -> ([u8; 512], usize) {
    let mut buffer = [0u8; 512];
    let mut len = 0;
    append(
        &mut buffer,
        &mut len,
        b"GRANULAR_TELEMETRY_ALLOC_FAILURE kind=",
    );
    append(&mut buffer, &mut len, kind.as_bytes());
    append(&mut buffer, &mut len, b" requested_bytes=");
    append_number(&mut buffer, &mut len, requested_bytes);
    append(&mut buffer, &mut len, b" cap_bytes=");
    append_number(&mut buffer, &mut len, snapshot.cap_bytes);
    append(&mut buffer, &mut len, b" live_bytes=");
    append_number(&mut buffer, &mut len, snapshot.live_bytes);
    append(&mut buffer, &mut len, b" high_water_bytes=");
    append_number(&mut buffer, &mut len, snapshot.high_water_bytes);
    append(&mut buffer, &mut len, b" denied_allocations=");
    append_number(&mut buffer, &mut len, snapshot.denied_allocations as usize);
    append(&mut buffer, &mut len, b" vm_size_available=");
    append_number(&mut buffer, &mut len, usize::from(vm_size_available));
    append(&mut buffer, &mut len, b" vm_size_bytes=");
    append_number(&mut buffer, &mut len, vm_size_bytes);
    append(&mut buffer, &mut len, b"\n");
    (buffer, len)
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
enum AllocationFailureKind {
    RequestedByteCap,
    UnderlyingSystemFailure,
}

impl AllocationFailureKind {
    fn as_bytes(self) -> &'static [u8] {
        match self {
            Self::RequestedByteCap => b"REQUESTED_BYTE_CAP",
            Self::UnderlyingSystemFailure => b"UNDERLYING_SYSTEM_FAILURE",
        }
    }
}

#[cfg(target_os = "linux")]
fn current_vm_size() -> (bool, usize) {
    const STATUS: &[u8] = b"/proc/self/status\0";
    let fd = unsafe { libc::open(STATUS.as_ptr().cast(), libc::O_RDONLY | libc::O_CLOEXEC) };
    if fd < 0 {
        return (false, 0);
    }
    let mut bytes = [0u8; 4096];
    let count = unsafe { libc::read(fd, bytes.as_mut_ptr().cast(), bytes.len()) };
    unsafe { libc::close(fd) };
    if count <= 0 {
        return (false, 0);
    }
    parse_vm_size(&bytes[..count as usize]).map_or((false, 0), |value| (true, value))
}

#[cfg(not(target_os = "linux"))]
fn current_vm_size() -> (bool, usize) {
    (false, 0)
}

fn parse_vm_size(status: &[u8]) -> Option<usize> {
    for line in status.split(|byte| *byte == b'\n') {
        let Some(value) = line.strip_prefix(b"VmSize:") else {
            continue;
        };
        let value = trim_ascii(value);
        let Some(digits) = value.strip_suffix(b" kB") else {
            return None;
        };
        if digits.is_empty() {
            return None;
        }
        let kib = digits.iter().try_fold(0usize, |number, byte| {
            if !byte.is_ascii_digit() {
                return None;
            }
            number
                .checked_mul(10)?
                .checked_add((*byte - b'0') as usize)
        })?;
        return kib.checked_mul(1024);
    }
    None
}

fn trim_ascii(mut value: &[u8]) -> &[u8] {
    while value.first().is_some_and(u8::is_ascii_whitespace) {
        value = &value[1..];
    }
    while value.last().is_some_and(u8::is_ascii_whitespace) {
        value = &value[..value.len() - 1];
    }
    value
}

fn append(buffer: &mut [u8], length: &mut usize, bytes: &[u8]) {
    let count = bytes.len().min(buffer.len().saturating_sub(*length));
    buffer[*length..*length + count].copy_from_slice(&bytes[..count]);
    *length += count;
}

fn append_number(buffer: &mut [u8], length: &mut usize, mut value: usize) {
    let mut digits = [0u8; 20];
    let mut count = 0;
    loop {
        digits[count] = b'0' + (value % 10) as u8;
        count += 1;
        value /= 10;
        if value == 0 {
            break;
        }
    }
    while count != 0 {
        count -= 1;
        append(buffer, length, &digits[count..count + 1]);
    }
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct AllocatorSnapshot {
    pub cap_bytes: usize,
    pub live_bytes: usize,
    pub high_water_bytes: usize,
    pub denied_allocations: u64,
}

unsafe impl GlobalAlloc for CappedSystemAllocator {
    unsafe fn alloc(&self, layout: Layout) -> *mut u8 {
        if !self.reserve(layout.size()) {
            return std::ptr::null_mut();
        }
        let pointer = unsafe { System.alloc(layout) };
        if pointer.is_null() {
            self.release(layout.size());
            self.denied_allocations.fetch_add(1, Ordering::Relaxed);
            self.write_failure_report(
                AllocationFailureKind::UnderlyingSystemFailure,
                layout.size(),
            );
        }
        pointer
    }

    unsafe fn alloc_zeroed(&self, layout: Layout) -> *mut u8 {
        if !self.reserve(layout.size()) {
            return std::ptr::null_mut();
        }
        let pointer = unsafe { System.alloc_zeroed(layout) };
        if pointer.is_null() {
            self.release(layout.size());
            self.denied_allocations.fetch_add(1, Ordering::Relaxed);
            self.write_failure_report(
                AllocationFailureKind::UnderlyingSystemFailure,
                layout.size(),
            );
        }
        pointer
    }

    unsafe fn dealloc(&self, pointer: *mut u8, layout: Layout) {
        unsafe { System.dealloc(pointer, layout) };
        self.release(layout.size());
    }

    unsafe fn realloc(&self, pointer: *mut u8, old_layout: Layout, new_size: usize) -> *mut u8 {
        let old_size = old_layout.size();
        if new_size > old_size {
            let increase = new_size - old_size;
            if !self.reserve(increase) {
                return std::ptr::null_mut();
            }
            let pointer = unsafe { System.realloc(pointer, old_layout, new_size) };
            if pointer.is_null() {
                self.release(increase);
                self.denied_allocations.fetch_add(1, Ordering::Relaxed);
                self.write_failure_report(AllocationFailureKind::UnderlyingSystemFailure, new_size);
            }
            pointer
        } else {
            let pointer = unsafe { System.realloc(pointer, old_layout, new_size) };
            if !pointer.is_null() {
                self.release(old_size - new_size);
            } else {
                self.denied_allocations.fetch_add(1, Ordering::Relaxed);
                self.write_failure_report(AllocationFailureKind::UnderlyingSystemFailure, new_size);
            }
            pointer
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn layout(size: usize, alignment: usize) -> Layout {
        Layout::from_size_align(size, alignment).unwrap()
    }

    #[test]
    fn failure_diagnostic_identifies_cap_and_system_failure_without_heap_formatting() {
        let snapshot = AllocatorSnapshot {
            cap_bytes: 31 * 1024 * 1024,
            live_bytes: 4096,
            high_water_bytes: 8192,
            denied_allocations: 3,
        };
        for (kind, expected) in [
            (
                AllocationFailureKind::RequestedByteCap,
                "REQUESTED_BYTE_CAP",
            ),
            (
                AllocationFailureKind::UnderlyingSystemFailure,
                "UNDERLYING_SYSTEM_FAILURE",
            ),
        ] {
            let (buffer, len) = format_failure_report(kind, 65543, snapshot, true, 123_904);
            let report = std::str::from_utf8(&buffer[..len]).unwrap();
            assert!(report.contains(&format!("kind={expected}")));
            assert!(report.contains("requested_bytes=65543"));
            assert!(report.contains("cap_bytes=32505856"));
            assert!(report.contains("live_bytes=4096"));
            assert!(report.contains("high_water_bytes=8192"));
            assert!(report.contains("vm_size_available=1 vm_size_bytes=123904"));
        }
    }

    #[test]
    fn vm_size_parser_skips_other_status_fields_and_rejects_malformed_values() {
        assert_eq!(
            parse_vm_size(b"Name:\ttest\nVmPeak:\t20 kB\nVmSize:\t123 kB\n"),
            Some(123 * 1024)
        );
        assert_eq!(parse_vm_size(b"VmSize:\tnope kB\n"), None);
        assert_eq!(
            parse_vm_size(b"VmSize:\t999999999999999999999999 kB\n"),
            None
        );
    }

    #[test]
    fn tracks_alloc_zeroed_dealloc_and_high_water() {
        let allocator = CappedSystemAllocator::new(64);
        unsafe {
            let first = allocator.alloc(layout(16, 8));
            assert!(!first.is_null());
            let zeroed = allocator.alloc_zeroed(layout(24, 8));
            assert!(!zeroed.is_null());
            assert!(std::slice::from_raw_parts(zeroed, 24)
                .iter()
                .all(|byte| *byte == 0));
            let snapshot = allocator.snapshot();
            assert_eq!(snapshot.live_bytes, 40);
            assert_eq!(snapshot.high_water_bytes, 40);
            allocator.dealloc(first, layout(16, 8));
            assert_eq!(allocator.snapshot().live_bytes, 24);
            allocator.dealloc(zeroed, layout(24, 8));
            assert_eq!(allocator.snapshot().live_bytes, 0);
            assert_eq!(allocator.snapshot().high_water_bytes, 40);
        }
    }

    #[test]
    fn realloc_growth_and_shrink_update_live_bytes() {
        let allocator = CappedSystemAllocator::new(64);
        unsafe {
            let pointer = allocator.alloc(layout(16, 8));
            assert!(!pointer.is_null());
            let grown = allocator.realloc(pointer, layout(16, 8), 40);
            assert!(!grown.is_null());
            assert_eq!(allocator.snapshot().live_bytes, 40);
            let shrunk = allocator.realloc(grown, layout(40, 8), 8);
            assert!(!shrunk.is_null());
            assert_eq!(allocator.snapshot().live_bytes, 8);
            allocator.dealloc(shrunk, layout(8, 8));
            assert_eq!(allocator.snapshot().live_bytes, 0);
            assert_eq!(allocator.snapshot().high_water_bytes, 40);
        }
    }

    #[test]
    fn cap_exhaustion_fails_closed_and_failed_realloc_preserves_old_allocation() {
        let allocator = CappedSystemAllocator::new(32);
        unsafe {
            let pointer = allocator.alloc(layout(24, 8));
            assert!(!pointer.is_null());
            assert!(allocator.alloc(layout(9, 8)).is_null());
            let failed_growth = allocator.realloc(pointer, layout(24, 8), 40);
            assert!(failed_growth.is_null());
            assert_eq!(allocator.snapshot().live_bytes, 24);
            assert_eq!(allocator.snapshot().denied_allocations, 2);
            allocator.dealloc(pointer, layout(24, 8));
            assert_eq!(allocator.snapshot().live_bytes, 0);
        }
    }

    #[test]
    fn configurable_cap_cannot_exceed_slice_or_drop_below_live_bytes() {
        let allocator = CappedSystemAllocator::new(DEFAULT_CAP_BYTES);
        unsafe {
            let pointer = allocator.alloc(layout(16, 8));
            assert!(!pointer.is_null());
            assert!(allocator.set_limit_before_threads(8).is_err());
            assert!(allocator
                .set_limit_before_threads(MAX_CAP_BYTES + 1)
                .is_err());
            allocator.set_limit_before_threads(32).unwrap();
            assert_eq!(allocator.snapshot().cap_bytes, 32);
            allocator.dealloc(pointer, layout(16, 8));
        }
    }

    #[test]
    fn remote_helper_contract_keeps_rust_cap_nested_and_proof_external() {
        let contract: serde_json::Value = serde_json::from_str(include_str!(
            "../../config/telemetry-allocation-contract-v2.json"
        ))
        .unwrap();
        let worker = contract["worker_arena_cap_bytes"].as_u64().unwrap();
        let helper = contract["helper_process_rlimit_as_bytes"].as_u64().unwrap();
        let rust_cap = contract["external_extension_rust_heap_cap_bytes"]
            .as_u64()
            .unwrap();
        let headroom = contract["unassigned_headroom_bytes"].as_u64().unwrap();
        let total = contract["combined_allocation_cap_bytes"].as_u64().unwrap();
        assert_eq!(worker + helper + headroom, total);
        assert_eq!(worker, 16 * 1024 * 1024);
        assert_eq!(contract["worker_producer_arena_bytes"], 4 * 1024 * 1024);
        assert_eq!(rust_cap, DEFAULT_CAP_BYTES as u64);
        assert_eq!(helper, 40 * 1024 * 1024);
        assert_eq!(contract["shared_ring_mapping_bytes"], 1_052_672);
        assert_eq!(contract["trace_protocol_version"], 1);
        assert_eq!(contract["ring_slots"], 4096);
        assert_eq!(contract["ring_record_bytes"], 176);
        assert_eq!(total, 64 * 1024 * 1024);
        assert_eq!(contract["accounting_envelope_bytes"], 56 * 1024 * 1024);
        assert_eq!(contract["qualification_policy"], "REQUIRED_BEFORE_READINESS_DEPLOYMENT");
        assert_eq!(contract["qualification_receipt_path"], "evidence/qualification/telemetry-allocation-x86.json");
        assert!(contract.get("status").is_none());
        assert!(contract.get("qualification_receipt").is_none());
        assert_eq!(contract["physical_rss_hard_cap"], false);
    }
}
