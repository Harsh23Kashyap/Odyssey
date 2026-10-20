//! Local protocol probe for the worker-side remote trace path.
//!
//! The process deliberately remains alive after trace-index acknowledgement so
//! the fixture can send the matching runtimeDone event and verify helper-side
//! sampling, journals, receipt, and cleanup.

#[path = "../worker_chunk_ipc.rs"]
mod worker_chunk_ipc;
#[path = "worker_remote_trace.rs"]
mod worker_remote_trace;

use anyhow::{bail, Context, Result};
use edinburgh_granular_v3::resources;
use edinburgh_granular_v3::telemetry_allocations::{
    with_scope, ScopedGlobalAlloc, WORKER_TELEMETRY_HEAP_BYTES,
};
use granular_trace::Outcome;
use serde::Serialize;
use std::{
    io::{self, BufRead, Write},
    process,
};

#[global_allocator]
static WORKER_ALLOCATOR: ScopedGlobalAlloc = ScopedGlobalAlloc::new();

const EVENT_COUNT: u64 = 1_000;

#[derive(Serialize)]
struct FixtureMetadata {
    fixture: &'static str,
    event_count: u64,
    payload: &'static str,
}

fn main() -> Result<()> {
    WORKER_ALLOCATOR.initialize(WORKER_TELEMETRY_HEAP_BYTES)?;
    let mut args = std::env::args().skip(1);
    let attempt_id = args.next().context("expected attempt id")?;
    let request_id = args.next().context("expected AWS request id")?;
    let artifact_prefix = args.next().context("expected artifact prefix")?;
    if args.next().is_some() {
        bail!("unexpected extra arguments")
    }
    let pid = process::id();
    let identity = resources::discover_target_identity(pid)?;

    let result = with_scope(|| -> Result<_> {
        let trace = worker_remote_trace::RemoteTrace::begin(
            &attempt_id,
            &request_id,
            &artifact_prefix,
            true,
            pid,
            identity.start_ticks,
        )?;
        let context = trace.context();
        for ordinal in 0..EVENT_COUNT {
            context.event(
                "qualification.local_remote_event",
                Outcome::Returned,
                ordinal,
                176,
            );
        }
        let metadata = FixtureMetadata {
            fixture: "LOCAL_REMOTE_PROTOCOL_FIXTURE",
            event_count: EVENT_COUNT,
            payload: "bounded representative metadata retained by worker recorder",
        };
        context.metadata_ref("qualification/local_remote_metadata", &metadata);
        drop(context);
        Ok(trace.finish())
    })?;

    let heap = WORKER_ALLOCATOR
        .heap()
        .context("worker fixed heap unavailable")?
        .snapshot();
    let status = serde_json::json!({
        "event_count": EVENT_COUNT,
        "worker_pid": pid,
        "worker_start_ticks": identity.start_ticks,
        "trace_status": result.status,
        "trace_complete": result.complete,
        "index": result.index,
        "failure": result.failure,
        "heap": {
            "capacity_bytes": heap.capacity_bytes,
            "requested_peak_bytes": heap.requested_peak_bytes,
            "charged_peak_bytes": heap.charged_peak_bytes,
            "denied_allocations": heap.denied_allocations,
        },
    });
    println!("WORKER_FINISHED {}", status);
    io::stdout().flush()?;
    if !result.complete {
        bail!("remote trace did not reach complete status")
    }
    println!("WORKER_WAITING_FOR_RUNTIME_DONE");
    io::stdout().flush()?;
    let mut line = String::new();
    io::stdin().lock().read_line(&mut line)?;
    if line.trim() != "RUNTIME_DONE" {
        bail!("fixture did not release worker after matching runtimeDone")
    }
    Ok(())
}
