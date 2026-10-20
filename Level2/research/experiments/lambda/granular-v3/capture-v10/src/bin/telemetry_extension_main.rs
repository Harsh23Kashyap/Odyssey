//! External Lambda telemetry exporter entry point.
//!
//! The global allocator is attached here rather than in the shared extension
//! module because `bootstrap` also includes that module for its internal
//! extension implementation.

#[path = "telemetry_extension.rs"]
mod implementation;
#[path = "telemetry_process_limit.rs"]
mod telemetry_process_limit;

#[cfg(not(test))]
#[global_allocator]
static TELEMETRY_ALLOCATOR: implementation::telemetry_extension_allocator::CappedSystemAllocator =
    implementation::telemetry_extension_allocator::CappedSystemAllocator::new(
        implementation::telemetry_extension_allocator::DEFAULT_CAP_BYTES,
    );

#[cfg(test)]
static TELEMETRY_ALLOCATOR: implementation::telemetry_extension_allocator::CappedSystemAllocator =
    implementation::telemetry_extension_allocator::CappedSystemAllocator::new(
        implementation::telemetry_extension_allocator::DEFAULT_CAP_BYTES,
    );

fn main() {
    if let Err(error) = telemetry_process_limit::initialize() {
        eprintln!("GRANULAR_TELEMETRY_EXTENSION_FAILED address-space cap: {error}");
        std::process::exit(1);
    }
    let result = implementation::run_standalone(&TELEMETRY_ALLOCATOR);
    if let Err(error) = result {
        eprintln!("GRANULAR_TELEMETRY_EXTENSION_FAILED {error:#}");
        std::process::exit(1);
    }
}
