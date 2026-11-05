//! Local protocol probe for the worker-side remote trace path.
//!
//! The process deliberately remains alive after trace-index acknowledgement so
//! the fixture can send the matching runtimeDone event and verify helper-side
//! sampling, journals, receipt, and cleanup.

#[path = "../worker_chunk_ipc.rs"]
mod worker_chunk_ipc;
#[path = "worker_remote_trace.rs"]
mod worker_remote_trace;

use anyhow::{Context, Result, bail};
use edinburgh_granular_v3::resources;
use edinburgh_granular_v3::telemetry_allocations::{
    ScopedGlobalAlloc, WORKER_TELEMETRY_HEAP_BYTES, with_scope,
};
use granular_trace::Outcome;
use serde::Serialize;
use std::{
    io::{self, BufRead, Write},
    process,
};
use worker_chunk_ipc::TraceFault;

#[global_allocator]
static WORKER_ALLOCATOR: ScopedGlobalAlloc = ScopedGlobalAlloc::new();

const EVENT_COUNT: u64 = 50_000;
const TRACE_CAP_FAULT_EVENT_COUNT: u64 = 50_000;

#[derive(Serialize)]
struct FixtureMetadata {
    fixture: &'static str,
    event_count: u64,
    payload: &'static str,
}

fn main() -> Result<()> {
    WORKER_ALLOCATOR.initialize(WORKER_TELEMETRY_HEAP_BYTES)?;
    let mut args = std::env::args().skip(1);
    let base_attempt_id = args.next().context("expected attempt id")?;
    let base_request_id = args.next().context("expected AWS request id")?;
    let base_artifact_prefix = args.next().context("expected artifact prefix")?;
    let mut requested_rounds = None;
    let mut requested_fault = None;
    while let Some(argument) = args.next() {
        match argument.as_str() {
            "--rounds" if requested_rounds.is_none() => {
                requested_rounds = Some(
                    args.next()
                        .context("missing --rounds count")?
                        .parse()
                        .context("invalid --rounds count")?,
                );
            }
            "--fault-case" if requested_fault.is_none() => {
                let value = args.next().context("missing --fault-case value")?;
                requested_fault = Some(match value.as_str() {
                    "trace_cap" => TraceFault::TraceCap,
                    "collector_sink_failure" => TraceFault::CollectorSinkFailure,
                    _ => bail!("fault case must be trace_cap or collector_sink_failure"),
                });
            }
            _ => bail!("expected optional --rounds COUNT and --fault-case CASE"),
        }
    }
    let fault_case = requested_fault;
    if fault_case.is_some() {
        worker_chunk_ipc::validate_trace_fault_prefix(&base_artifact_prefix, fault_case)?;
    }
    let rounds = requested_rounds.unwrap_or(1usize);
    if !(1..=8).contains(&rounds) {
        bail!("rounds must be 1..8")
    }
    let pid = process::id();
    let identity = resources::discover_target_identity(pid)?;

    for round in 1..=rounds {
        let (attempt_id, request_id, artifact_prefix) = if round == 1 {
            (
                base_attempt_id.clone(),
                base_request_id.clone(),
                base_artifact_prefix.clone(),
            )
        } else {
            (
                format!("{base_attempt_id}-r{round}"),
                format!("{base_request_id}-r{round}"),
                format!("{base_artifact_prefix}/round-{round}"),
            )
        };
        let result = with_scope(|| -> Result<_> {
            let trace = worker_remote_trace::RemoteTrace::begin_with_fault(
                &attempt_id,
                &request_id,
                &artifact_prefix,
                true,
                pid,
                identity.start_ticks,
                fault_case,
            )?;
            let context = trace.context();
            let event_count = if fault_case == Some(TraceFault::TraceCap) {
                TRACE_CAP_FAULT_EVENT_COUNT
            } else {
                EVENT_COUNT
            };
            let event_name = match fault_case {
                Some(TraceFault::TraceCap) => "fault.trace_cap.synthetic",
                Some(TraceFault::CollectorSinkFailure) => "fault.collector_sink_failure.synthetic",
                None => "qualification.local_remote_event",
            };
            for ordinal in 0..event_count {
                context.event(event_name, Outcome::Returned, ordinal, 176);
            }
            let metadata = FixtureMetadata {
                fixture: "PHASE_B_SYNTHETIC_MULTICHUNK_PROBE",
                event_count,
                payload: "bounded representative metadata retained by worker recorder",
            };
            let metadata_key = if round == 1 {
                "qualification/local_remote_metadata".to_string()
            } else {
                format!("qualification/local_remote_metadata/round-{round}")
            };
            context.metadata_ref(metadata_key, &metadata);
            drop(context);
            Ok((trace.finish(), event_count))
        })?;

        let (result, event_count) = result;
        let complete = result.complete;
        let status = serde_json::json!({
            "round": round,
            "rounds": rounds,
            "event_count": event_count,
            "attempted_event_count": event_count,
            "written_event_count": result.index["written_events"],
            "fault_case": fault_case.map(TraceFault::as_str),
            "expected_incomplete": fault_case.is_some(),
            "expected_incomplete_observed": fault_case.is_some() && !complete,
            "attempt_id": attempt_id,
            "request_id": request_id,
            "artifact_prefix": artifact_prefix,
            "worker_pid": pid,
            "worker_start_ticks": identity.start_ticks,
            "trace_status": &result.status,
            "trace_complete": complete,
            "archive_complete": result.archive_complete,
            "index": &result.index,
            "helper_manifest": &result.helper_manifest,
            "upload_status": &result.upload_status,
            "failure": &result.failure,
        });
        drop(result);
        let heap = WORKER_ALLOCATOR
            .heap()
            .context("worker fixed heap unavailable")?
            .snapshot();
        let mut status = status;
        status["heap"] = serde_json::json!({
            "capacity_bytes": heap.capacity_bytes,
            "requested_peak_bytes": heap.requested_peak_bytes,
            "charged_peak_bytes": heap.charged_peak_bytes,
            "denied_allocations": heap.denied_allocations,
        });
        println!("WORKER_FINISHED {}", status);
        io::stdout().flush()?;
        if !complete && fault_case.is_none() {
            bail!("remote trace round {round} did not reach complete status")
        }
        if rounds == 1 {
            println!("WORKER_WAITING_FOR_RUNTIME_DONE");
        } else {
            println!("WORKER_WAITING_FOR_RUNTIME_DONE round={round}");
        }
        io::stdout().flush()?;
        let mut line = String::new();
        io::stdin().lock().read_line(&mut line)?;
        let release = line.trim();
        if release != format!("RUNTIME_DONE {round}") && !(rounds == 1 && release == "RUNTIME_DONE")
        {
            bail!("fixture did not release worker after matching runtimeDone round {round}")
        }
    }
    Ok(())
}
