//! Diagnostic-only repeated trace-disabled worker protocol probe.
//! The pinned helper and its 40 MiB launcher are supplied unchanged.

#[path = "../../../platform-group-allocation-v1/al2023-analysis/warm20-run011-candidate/source/src/worker_chunk_ipc.rs"]
mod worker_chunk_ipc;
#[path = "../../../platform-group-allocation-v1/al2023-analysis/warm20-run011-candidate/source/src/bin/worker_remote_trace.rs"]
mod worker_remote_trace;

use anyhow::{bail, Context, Result};
use std::{
    fs::File,
    io::{self, BufRead, Read, Write},
};
use telemetry_fixed_heap::{AllocationScope, ScopedGlobalAlloc};

#[global_allocator]
static WORKER_ALLOCATOR: ScopedGlobalAlloc = ScopedGlobalAlloc::new();
const HEAP_CAP: usize = 16 * 1024 * 1024;
const MAX_ROUNDS: u32 = 20;

fn main() -> Result<()> {
    if !cfg!(target_os = "linux") {
        bail!("diagnostic probe is Linux-only")
    }
    WORKER_ALLOCATOR.initialize(HEAP_CAP)?;
    let mut args = std::env::args().skip(1);
    let base_attempt = args.next().context("missing attempt id")?;
    let base_request = args.next().context("missing runtime request id")?;
    let base_prefix = args.next().context("missing artifact prefix")?;
    if args.next().as_deref() != Some("--rounds") {
        bail!("expected --rounds N")
    }
    let rounds: u32 = args.next().context("missing rounds")?.parse()?;
    if !(2..=MAX_ROUNDS).contains(&rounds) || args.next().is_some() {
        bail!("warm off diagnostic rounds must be 2..={MAX_ROUNDS}")
    }
    let pid = std::process::id();
    let start_ticks = own_start_ticks()?;
    for round in 1..=rounds {
        let (attempt, request, prefix) =
            round_identity(&base_attempt, &base_request, &base_prefix, round);
        marker("OFF_BEFORE_BEGIN", round, pid, start_ticks)?;
        if read_command()? != format!("BEGIN {round}") {
            bail!("fixture did not release Begin for round {round}")
        }
        let trace = with_scope(|| {
            worker_remote_trace::RemoteTrace::begin(
                &attempt,
                &request,
                &prefix,
                false,
                pid,
                start_ticks,
            )
        });
        let trace = match trace {
            Ok(trace) => trace,
            Err(error) => {
                writeln!(
                    io::stdout().lock(),
                    "OFF_BEGIN_FAILED round={round} error={}",
                    error.to_string().replace('\n', " ")
                )?;
                io::stdout().flush()?;
                if read_command()? != format!("RUNTIME_DONE {round}") {
                    bail!("fixture did not release runtimeDone after Begin failure round {round}")
                }
                continue;
            }
        };
        marker("OFF_BEGIN_READY", round, pid, start_ticks)?;
        if read_command()? != format!("SEAL {round}") {
            bail!("fixture did not release Seal for round {round}")
        }
        // Trace disabled: intentionally emit no events and no metadata.
        let finished = with_scope(move || trace.finish());
        let written_event_count = finished
            .index
            .get("written_events")
            .and_then(|value| value.as_u64());
        let status = serde_json::json!({
            "round": round, "rounds": rounds, "attempt_id": attempt,
            "request_id": request, "artifact_prefix": prefix,
            "worker_pid": pid, "worker_start_ticks": start_ticks,
            "trace_enabled": false, "trace_complete": finished.trace_complete,
            "trace_status": finished.status, "archive_complete": finished.archive_complete,
            "written_event_count": written_event_count,
            "written_event_count_available": written_event_count.is_some(),
            "attempted_event_count": 0, "fault_case": null,
            "heap": {"capacity_bytes": HEAP_CAP}
        });
        writeln!(io::stdout().lock(), "OFF_SEALED round={round}")?;
        writeln!(io::stdout().lock(), "WORKER_FINISHED {status}")?;
        io::stdout().flush()?;
        if !finished.trace_complete {
            bail!(
                "disabled trace finalization incomplete in round {round}: {}",
                finished.status
            )
        }
        writeln!(
            io::stdout().lock(),
            "WORKER_WAITING_FOR_RUNTIME_DONE round={round}"
        )?;
        io::stdout().flush()?;
        if read_command()? != format!("RUNTIME_DONE {round}") {
            bail!("fixture did not release runtimeDone for round {round}")
        }
    }
    Ok(())
}

fn marker(name: &str, round: u32, pid: u32, start_ticks: u64) -> Result<()> {
    writeln!(
        io::stdout().lock(),
        "{name} round={round} pid={pid} start_ticks={start_ticks}"
    )?;
    io::stdout().flush()?;
    Ok(())
}

fn read_command() -> Result<String> {
    let mut line = String::new();
    io::stdin().lock().read_line(&mut line)?;
    Ok(line.trim().to_owned())
}

fn round_identity(
    base_attempt: &str,
    base_request: &str,
    base_prefix: &str,
    round: u32,
) -> (String, String, String) {
    if round == 1 {
        return (base_attempt.into(), base_request.into(), base_prefix.into());
    }
    (
        format!("{base_attempt}-r{round}"),
        format!("{base_request}-r{round}"),
        format!("{base_prefix}/round-{round}"),
    )
}

fn own_start_ticks() -> Result<u64> {
    let mut file = File::open("/proc/self/stat")?;
    let mut bytes = [0u8; 4096];
    let count = file.read(&mut bytes)?;
    let close = bytes[..count]
        .iter()
        .rposition(|byte| *byte == b')')
        .context("proc stat comm terminator missing")?;
    let raw = bytes[close + 1..count]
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
