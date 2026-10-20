//! Qualification utility for reading an explicitly identified Linux process.
#[path = "../resources.rs"]
mod resources;

fn elapsed(start: std::time::Instant) -> u64 {
    start.elapsed().as_nanos().min(u64::MAX as u128) as u64
}

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let mut args = std::env::args().skip(1);
    let pid = args.next().ok_or("target PID required")?.parse::<u32>()?;
    let target = match args.next() {
        Some(start) => resources::TargetIdentity {
            pid,
            start_ticks: start.parse()?,
        },
        None => resources::discover_target_identity(pid)?,
    };
    if args.next().is_some() {
        return Err("usage: target-process-probe PID [EXPECTED_START_TICKS]".into());
    }
    resources::write_target_process_snapshot(target, std::io::stdout().lock())?;
    Ok(())
}
