//! Isolated current-source warm protocol pressure probe; not canonical production source.
#[path = "/Users/harshkashyap/Projects/Research/University of Edinburgh/Level2/research/experiments/lambda/granular-v3/capture-v10/src/worker_chunk_ipc.rs"]
mod worker_chunk_ipc;
#[path = "/Users/harshkashyap/Projects/Research/University of Edinburgh/Level2/research/experiments/lambda/granular-v3/capture-v10/src/bin/worker_remote_trace.rs"]
mod worker_remote_trace;
use anyhow::{bail, Context, Result};
use std::{fs::File, io::{self, BufRead, Read, Write}};
use telemetry_fixed_heap::{AllocationScope, ScopedGlobalAlloc};
use worker_chunk_ipc::TraceFault;
#[global_allocator]
static WORKER_ALLOCATOR: ScopedGlobalAlloc = ScopedGlobalAlloc::new();
const HEAP_CAP: usize = 16 * 1024 * 1024;
const PRESSURE_BYTES: usize = 10 * 1024 * 1024;
const MIN_LIVE: usize = 12 * 1024 * 1024;
const EVENT_COUNT: u64 = 50_000;
const MAX_ROUNDS: u32 = 20;
fn main() -> Result<()> {
 if std::env::args().nth(1).as_deref()==Some("--fail-closed-exhaustion") { return fail_closed_exhaustion(); }
 if !cfg!(target_os="linux") { bail!("diagnostic probe is Linux-only") }
 WORKER_ALLOCATOR.initialize(HEAP_CAP)?;
 let mut a=std::env::args().skip(1);
 let base_attempt=a.next().context("missing attempt id")?; let base_request=a.next().context("missing request id")?; let base_prefix=a.next().context("missing artifact prefix")?;
 if a.next().as_deref()!=Some("--trace-mode") { bail!("expected --trace-mode") }
 let trace_mode=a.next().context("missing trace mode")?; let enabled=match trace_mode.as_str(){"on"=>true,"off"=>false,_=>bail!("trace mode must be on or off")};
 if a.next().as_deref()!=Some("--rounds"){bail!("expected --rounds N")};let rounds:u32=a.next().context("missing rounds")?.parse()?;
 let mut fault=None;let mut fresh=false;
 while let Some(flag)=a.next(){match flag.as_str(){"--fault-case"=>{fault=Some(match a.next().context("missing fault case")?.as_str(){"trace_cap"=>TraceFault::TraceCap,"collector_sink_failure"=>TraceFault::CollectorSinkFailure,_=>bail!("unknown fault case")})},"--fresh-process"=>fresh=true,_=>bail!("unknown argument {flag}")}}
 if !(1..=MAX_ROUNDS).contains(&rounds) || (fault.is_some()&&rounds!=1) || (fresh&&rounds!=1){bail!("invalid rounds/fault/fresh arguments")}
 let pid=std::process::id();let start=own_start_ticks()?;
 for round in 1..=rounds {
  let (attempt,request,prefix)=identity(&base_attempt,&base_request,&base_prefix,round)?;
  let trace=with_scope(||worker_remote_trace::RemoteTrace::begin_with_fault(&attempt,&request,&prefix,enabled,pid,start,fault))?;
  let pressure=with_scope(||->Result<Vec<u8>>{let mut b=Vec::new();b.try_reserve_exact(PRESSURE_BYTES).context("PRESSURE_ADMISSION_FAILED")?;b.resize(PRESSURE_BYTES,0x5a);Ok(b)})?;
  let before=WORKER_ALLOCATOR.heap().context("worker heap missing")?.snapshot();
  if pressure.len()!=PRESSURE_BYTES||!WORKER_ALLOCATOR.owns_pointer(pressure.as_ptr())||before.capacity_bytes!=HEAP_CAP||before.charged_live_bytes<MIN_LIVE||before.denied_allocations!=0{bail!("PRESSURE_PRECONDITION_FAILED")}
  println!("SUPPLEMENTAL_PRESSURE_HELD pid={pid} start_ticks={start} pressure_bytes={} synthetic=true worker_charged_live_bytes={} worker_charged_peak_bytes={} worker_capacity_bytes={} denied_allocations={} event_count={} round={} rounds={}",pressure.len(),before.charged_live_bytes,before.charged_peak_bytes,before.capacity_bytes,before.denied_allocations,if enabled{EVENT_COUNT}else{0},round,rounds);io::stdout().flush()?;
  let mut line=String::new();io::stdin().lock().read_line(&mut line)?;if line.trim()!="START_PRODUCTION"{bail!("fixture did not release round")}
  let attempted=if fault==Some(TraceFault::CollectorSinkFailure){1_000}else if enabled{EVENT_COUNT}else{0};
  if enabled {let ctx=trace.context();for n in 0..attempted{ctx.event("supplemental.warm20_pressure.synthetic",granular_trace::Outcome::Returned,n,176);}if fault.is_none(){let metadata=with_scope(||format!("round-{round}-{}","m".repeat(128*1024-16)));ctx.metadata_ref("supplemental-pressure-bounded-metadata",&metadata);drop(metadata);}drop(ctx);}
  let result=with_scope(move||trace.finish());drop(pressure);let after=WORKER_ALLOCATOR.heap().context("worker heap missing after finish")?.snapshot();
  let written=result.index.get("written_events").and_then(|v|v.as_u64()).unwrap_or(0);
  if !enabled && written!=0 {bail!("TRACE_OFF_RECORDED_EVENTS")}
  let value=serde_json::json!({"round":round,"rounds":rounds,"requested_rounds":rounds,"trace_mode":trace_mode,"enabled":enabled,"fresh_process":fresh,"attempt_id":attempt,"request_id":request,"artifact_prefix":prefix,"worker_pid":pid,"worker_start_ticks":start,"trace_complete":result.trace_complete,"trace_status":result.status,"archive_complete":result.archive_complete,"status":result.status,"written_event_count":written,"attempted_event_count":attempted,"fault_case":fault.map(TraceFault::as_str),"heap":{"capacity_bytes":after.capacity_bytes,"charged_peak_bytes":after.charged_peak_bytes,"denied_allocations":after.denied_allocations},"pressure_bytes":PRESSURE_BYTES,"charged_live_before_finish_bytes":before.charged_live_bytes,"charged_live_after_drop_bytes":after.charged_live_bytes});
  println!("WORKER_FINISHED {value}");io::stdout().flush()?;if rounds==1{println!("WORKER_WAITING_FOR_RUNTIME_DONE")}else{println!("WORKER_WAITING_FOR_RUNTIME_DONE round={round}")}io::stdout().flush()?;
  let mut done=String::new();io::stdin().lock().read_line(&mut done)?;if done.trim()!=format!("RUNTIME_DONE {round}"){bail!("fixture did not release runtime boundary")}
  if fault.is_none()&&!result.complete{bail!("unexpected incomplete trace {}",result.status)}
 }
 Ok(())
}
fn identity(a:&str,r:&str,p:&str,n:u32)->Result<(String,String,String)>{if n==1{return Ok((a.into(),r.into(),p.into()))}Ok((format!("{a}-r{n}"),format!("{r}-r{n}"),format!("{p}/round-{n}")))}
fn own_start_ticks()->Result<u64>{let mut f=File::open("/proc/self/stat")?;let mut b=[0u8;4096];let n=f.read(&mut b)?;let b=&b[..n];let close=b.iter().rposition(|x|*x==b')').context("proc stat comm terminator missing")?;let raw=b[close+1..].split(u8::is_ascii_whitespace).filter(|x|!x.is_empty()).nth(19).context("starttime missing")?;Ok(std::str::from_utf8(raw)?.parse()?)}
fn with_scope<T>(f:impl FnOnce()->T)->T{let _scope=AllocationScope::enter();f()}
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
