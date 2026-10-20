//! Qualification utility for reading an explicitly identified Linux process.
#[path = "../resources.rs"]
mod resources;

fn elapsed(start: std::time::Instant) -> u64 {
    start.elapsed().as_nanos().min(u64::MAX as u128) as u64
}

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let mut args = std::env::args().skip(1);
    if args.next().as_deref() == Some("--sample") {
        let pid = args.next().ok_or("target PID required")?.parse::<u32>()?;
        let target = resources::TargetIdentity {
            pid,
            start_ticks: args
                .next()
                .ok_or("expected target start ticks required")?
                .parse()?,
        };
        let output = std::path::PathBuf::from(args.next().ok_or("output path required")?);
        let duration_ms = args
            .next()
            .ok_or("duration milliseconds required")?
            .parse::<u64>()?;
        if args.next().is_some() || duration_ms > 10_000 {
            return Err("usage: target-process-probe --sample PID EXPECTED_START_TICKS OUTPUT_PATH DURATION_MS (0..=10000)".into());
        }
        let sampler = resources::TargetSampler::start_for_target(output, target)?;
        std::thread::sleep(std::time::Duration::from_millis(duration_ms));
        let summary = sampler.finish()?;
        serde_json::to_writer(std::io::stdout().lock(), &summary)?;
        println!();
        return Ok(());
    }
    let Some(pid) = std::env::args().nth(1) else {
        return Err("usage: target-process-probe PID [EXPECTED_START_TICKS] | --sample PID EXPECTED_START_TICKS OUTPUT_PATH DURATION_MS".into());
    };
    let pid = pid.parse::<u32>()?;
    // The first argument was consumed while checking for the periodic mode.
    let mut args = std::env::args().skip(2);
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
