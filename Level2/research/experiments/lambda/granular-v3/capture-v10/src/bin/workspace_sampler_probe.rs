//! Qualification utility: serialize the production workspace sampler record.
#[path = "../resources.rs"]
mod resources;
fn elapsed(start: std::time::Instant) -> u64 {
    start.elapsed().as_nanos().min(u64::MAX as u128) as u64
}
fn main() -> Result<(), Box<dyn std::error::Error>> {
    let path = std::env::args_os()
        .nth(1)
        .ok_or("workspace path required")?;
    resources::write_workspace_snapshot(std::path::Path::new(&path), std::io::stdout().lock())?;
    Ok(())
}
