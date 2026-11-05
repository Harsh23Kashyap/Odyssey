# Synthetic probe build runner candidate

This package contains a source-only runner for building the 50,000-event synthetic remote-trace probe from the complete reviewed Rust workspace. It does not build the production worker/helper, execute a query, or establish production admission.

The runner verifies the reviewed workspace source candidate, source review, freeze/build identities, synthetic-probe derivation review, and the reviewed hosted native-build driver before copying the full source closure to a new separate directory. It overlays exactly `src/bin/remote_trace_probe.rs` with the root-reviewed two-change synthetic source and verifies staged destination bytes before Cargo starts.

The future command is fixed to:

```text
cargo build --offline --locked --target x86_64-unknown-linux-gnu --bin remote-trace-probe -j 2
```

The runner strips inherited compiler flags through the reviewed hosted driver, sets `CARGO_PROFILE_DEV_DEBUG=0` and `CARGO_INCREMENTAL=0`, and uses a fresh private target directory. It preserves the reviewed workspace `Cargo.lock`. The Linux host gate requires x86_64, at least 10 GiB free before staging, and stops work below 2 GiB. The build phase is capped at 85 minutes and the complete operation, including final checks, at 105 minutes.

The current candidate is deliberately non-runnable. There is no actual root-reviewed Linux toolchain manifest/review or probe ELF yet. A later candidate version must pin the resulting toolchain review and separately reviewed execution authority before any build can start. The local tests exercise command construction, source-copy and overlay logic, source immutability, timeout/failure classification, and the refusal path. They never invoke Cargo.
