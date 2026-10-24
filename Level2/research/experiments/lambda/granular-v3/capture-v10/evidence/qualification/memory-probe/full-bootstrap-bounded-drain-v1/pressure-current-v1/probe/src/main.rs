//! Supplemental worker pressure probe. This is not the frozen production probe.
//! It keeps a fallible, explicitly synthetic heap allocation live across a real
//! RemoteTrace::finish while the unchanged helper uploads the resulting chunk.

#[path = "../../../../../../../src/worker_chunk_ipc.rs"]
mod worker_chunk_ipc;
#[path = "../../../../../../../src/bin/worker_remote_trace.rs"]
mod worker_remote_trace;

use anyhow::{bail, Context, Result};
use granular_trace::Outcome;
use std::{
    fs::File,
    io::{self, BufRead, Read, Write},
};
use telemetry_fixed_heap::{AllocationScope, ScopedGlobalAlloc};

#[global_allocator]
static WORKER_ALLOCATOR: ScopedGlobalAlloc = ScopedGlobalAlloc::new();

const HEAP_CAP: usize = 16 * 1024 * 1024;
const SYNTHETIC_PRESSURE_BYTES: usize = 10 * 1024 * 1024;
const MIN_PRESSURE_CHARGED_LIVE: usize = 12 * 1024 * 1024;
const EVENT_COUNT: u64 = 50_000;

fn main() -> Result<()> {
    if std::env::args().nth(1).as_deref() == Some("--fail-closed-exhaustion") {
        return fail_closed_exhaustion();
    }
    if !cfg!(target_os = "linux") {
        bail!("supplemental pressure probe is Linux-only")
    }
    WORKER_ALLOCATOR.initialize(HEAP_CAP)?;
    let mut args = std::env::args().skip(1);
    let attempt = args.next().context("missing attempt id")?;
    let request = args.next().context("missing runtime request id")?;
    let prefix = args.next().context("missing artifact prefix")?;
    if let Some(flag) = args.next() {
        if flag != "--rounds" || args.next().as_deref() != Some("1") || args.next().is_some() {
            bail!("supplemental pressure probe supports only --rounds 1")
        }
    }

    let pid = std::process::id();
    let start_ticks = own_start_ticks()?;
    let trace = with_scope(|| {
        worker_remote_trace::RemoteTrace::begin(&attempt, &request, &prefix, true, pid, start_ticks)
    })?;

    // This byte vector is an explicit synthetic pressure supplement, not
    // recorder payload. try_reserve_exact verifies fail-closed admission.
    let pressure = with_scope(|| -> Result<Vec<u8>> {
        let mut bytes = Vec::new();
        bytes
            .try_reserve_exact(SYNTHETIC_PRESSURE_BYTES)
            .context("SUPPLEMENTAL_PRESSURE_ADMISSION_FAILED")?;
        bytes.resize(SYNTHETIC_PRESSURE_BYTES, 0x5a);
        Ok(bytes)
    })?;

    let heap = WORKER_ALLOCATOR
        .heap()
        .context("worker fixed heap missing")?
        .snapshot();
    if pressure.len() != SYNTHETIC_PRESSURE_BYTES
        || pressure.first() != Some(&0x5a)
        || pressure.last() != Some(&0x5a)
        || !WORKER_ALLOCATOR.owns_pointer(pressure.as_ptr())
        || heap.capacity_bytes != HEAP_CAP
        || heap.charged_live_bytes < MIN_PRESSURE_CHARGED_LIVE
        || heap.charged_live_bytes > heap.capacity_bytes
        || heap.denied_allocations != 0
    {
        bail!("SUPPLEMENTAL_PRESSURE_PRECONDITION_FAILED")
    }
    writeln!(
        io::stdout().lock(),
        "SUPPLEMENTAL_PRESSURE_HELD pid={} start_ticks={} pressure_bytes={} synthetic=true worker_charged_live_bytes={} worker_charged_peak_bytes={} worker_capacity_bytes={} denied_allocations={} event_count={}",
        pid,
        start_ticks,
        pressure.len(),
        heap.charged_live_bytes,
        heap.charged_peak_bytes,
        heap.capacity_bytes,
        heap.denied_allocations,
        EVENT_COUNT,
    )?;
    io::stdout().flush()?;
    let mut release_line = String::new();
    io::stdin().lock().read_line(&mut release_line)?;
    if release_line.trim() != "START_PRODUCTION" {
        bail!("fixture did not release pressure hold into producer workload")
    }

    let context = trace.context();
    for ordinal in 0..EVENT_COUNT {
        context.event(
            "supplemental.simultaneous_pressure.synthetic",
            Outcome::Returned,
            ordinal,
            176,
        );
    }
    let metadata = with_scope(|| "m".repeat(128 * 1024));
    context.metadata_ref("supplemental-pressure-bounded-metadata", &metadata);
    drop(metadata);
    drop(context);

    // The ballast remains live while finish waits for the unchanged helper's
    // chunk PUT acknowledgement and terminal trace status.
    let result = with_scope(move || trace.finish());
    let complete = result.complete;
    drop(pressure);
    let after = WORKER_ALLOCATOR
        .heap()
        .context("worker fixed heap missing after trace")?
        .snapshot();
    let status = serde_json::json!({
        "round": 1,
        "rounds": 1,
        "attempt_id": attempt,
        "request_id": request,
        "artifact_prefix": prefix,
        "worker_pid": pid,
        "worker_start_ticks": start_ticks,
        "trace_complete": result.trace_complete,
        "trace_status": result.status,
        "archive_complete": result.archive_complete,
        "written_event_count": result.index.get("written_events").and_then(|v| v.as_u64()).unwrap_or(0),
        "attempted_event_count": EVENT_COUNT,
        "fault_case": null,
        "heap": {
            "capacity_bytes": after.capacity_bytes,
            "requested_peak_bytes": after.requested_peak_bytes,
            "charged_peak_bytes": after.charged_peak_bytes,
            "denied_allocations": after.denied_allocations,
        },
        "supplemental_pressure": {
            "bytes": SYNTHETIC_PRESSURE_BYTES,
            "charged_live_before_finish_bytes": heap.charged_live_bytes,
            "charged_peak_before_finish_bytes": heap.charged_peak_bytes,
            "charged_live_after_drop_bytes": after.charged_live_bytes,
            "threshold_bytes": MIN_PRESSURE_CHARGED_LIVE,
        }
    });
    writeln!(io::stdout().lock(), "WORKER_FINISHED {status}")?;
    io::stdout().flush()?;
    if !complete {
        bail!("supplemental trace was incomplete: {}", result.status)
    }
    writeln!(io::stdout().lock(), "WORKER_WAITING_FOR_RUNTIME_DONE")?;
    io::stdout().flush()?;
    let mut line = String::new();
    io::stdin().lock().read_line(&mut line)?;
    if line.trim() != "RUNTIME_DONE" {
        bail!("fixture did not release after exact runtimeDone")
    }
    Ok(())
}

fn fail_closed_exhaustion() -> Result<()> {
    WORKER_ALLOCATOR.initialize(HEAP_CAP)?;
    let requested = HEAP_CAP + 1024 * 1024;
    let mut bytes = Vec::<u8>::new();
    let outcome = with_scope(|| bytes.try_reserve_exact(requested));
    let heap = WORKER_ALLOCATOR
        .heap()
        .context("fixed heap missing after exhaustion check")?
        .snapshot();
    if outcome.is_ok() || heap.denied_allocations == 0 || heap.charged_live_bytes > HEAP_CAP {
        bail!("SUPPLEMENTAL_FALLIBLE_EXHAUSTION_NOT_OBSERVED")
    }
    println!(
        "SUPPLEMENTAL_FALLIBLE_EXHAUSTION observed=true requested_bytes={requested} denied_allocations={} charged_peak_bytes={} capacity_bytes={} fallback_behavior=IN_SCOPE_NULL_NO_SYSTEM_FALLBACK_SOURCE_BOUND scope=synthetic_test_only",
        heap.denied_allocations,
        heap.charged_peak_bytes,
        heap.capacity_bytes,
    );
    io::stdout().flush()?;
    Ok(())
}

fn own_start_ticks() -> Result<u64> {
    let mut file = File::open("/proc/self/stat")?;
    let mut bytes = [0u8; 4096];
    let count = file.read(&mut bytes)?;
    let bytes = &bytes[..count];
    let close = bytes
        .iter()
        .rposition(|byte| *byte == b')')
        .context("proc stat comm terminator missing")?;
    let raw = bytes[close + 1..]
        .split(u8::is_ascii_whitespace)
        .filter(|field| !field.is_empty())
        .nth(19)
        .context("proc stat starttime missing")?;
    Ok(std::str::from_utf8(raw)?.parse()?)
}

fn with_scope<T>(operation: impl FnOnce() -> T) -> T {
    let _scope = AllocationScope::enter();
    operation()
}
