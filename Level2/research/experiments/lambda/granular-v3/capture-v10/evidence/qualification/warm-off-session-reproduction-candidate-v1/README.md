# Trace-disabled warm-session reproduction candidate

**Status:** source candidate only; not built, not run, not qualification evidence.

This packet adapts the canonical AL2023 warm20 protocol fixture to exercise 20 sequential `enabled=false`, zero-event Begin/Seal attempts in one worker probe process and one unchanged helper process. It then runs a two-round fresh-helper/fresh-worker control. After each handshake the fixture samples the helper's bounded `/proc/<pid>/status` and `/proc/<pid>/maps`, preserving PID/start-tick identity, VmSize, VmRSS, thread count, map rows, map digest, and total mapped virtual bytes. The first Begin failure is retained with surrounding process-map samples while later rounds continue.

The helper ELF and static launcher remain the canonical warm20-run011 bytes: helper SHA-256 `197369b9434606ae21c5221d56aa7a613d9122f45bd9ef048c6773e6e2702219`; launcher SHA-256 `13b78ffc7cca4c437eca8d863d86effc230761a7c8f14d1d5296ddccbb9875bb`. The diagnostic worker probe is a separate binary built from `probe/src/main.rs`; it is not production code. The frozen candidate under `platform-group-allocation-v1/al2023-analysis/warm20-run011-candidate` is read-only input and was not changed.

The fixture inherits the exact existing policy: helper `RLIMIT_AS` 40 MiB (41,943,040 bytes), helper Rust global allocator cap 31 MiB (32,505,856 bytes), worker fixed heap 16 MiB, 8 MiB telemetry policy margin, and 100 ms producer wait. It keeps `MALLOC_ARENA_MAX=1`, as in the canonical fixture. There is no pressure allocation, event emission, metadata payload, or chunk PUT in these diagnostic rounds. Helper TLS/runtime activity and required per-session artifacts still occur.

The observed platform-tail allocator record that motivated this packet was reported as `UNDERLYING_SYSTEM_FAILURE requested_bytes=8388608 cap_bytes=32505856 live_bytes=975657 high_water_bytes=9985629 denied_allocations=1 vm_size_bytes=38199296`, with 3,743,744 bytes of headroom under the 40 MiB address-space limit. That record rules out the allocator's requested-byte cap as the denial kind; it does not include errno and by itself does not prove RLIMIT_AS caused the underlying system allocation failure. This fixture is intended to show whether the same warm off/zero-event lifecycle can reproduce allocator denial and whether process mappings grow between sessions.

## Build input

Build only in the already-approved pinned offline x86_64 Linux build environment. This command is included for later review; it has not been run here.

Use the pinned offline Cargo Lambda 1.9.2 and Zig 0.14.1 toolchain and its existing x86_64 build environment. The intended command follows the captured warm20 offline build recipe; paths below must resolve to the already pinned local tools and registry cache before any build:

```sh
env CARGO_BUILD_JOBS=1 \
  CARGO_TARGET_DIR="$PWD/evidence/qualification/warm-off-session-reproduction-candidate-v1/probe/target" \
  PATH="$CARGO_LAMBDA_BIN:$ZIG_BIN:$PATH" \
  cargo-lambda lambda build --release --locked --offline \
  --manifest-path evidence/qualification/warm-off-session-reproduction-candidate-v1/probe/Cargo.toml \
  --bin warm-off-session-probe --x86-64 --output-format Binary \
  --lambda-dir evidence/qualification/warm-off-session-reproduction-candidate-v1/probe/build-lambda \
  --compiler zig --jobs 1
```

The expected binary is `probe/build-lambda/warm-off-session-probe/bootstrap` and the guest wrapper should consume that path. The packet Cargo manifest references the pinned, unchanged `granular-trace`, fixed-heap, and shared-ring source under the canonical warm20-run011 candidate. Set `CARGO_LAMBDA_BIN` to the pinned `tools/cargo-lambda-v1.9.2` directory and `ZIG_BIN` to `tools/zig/0.14.1/ziglang`; the command has not been run.

## No-NIC AL2023 guest route

The guest wrapper retains the run011 candidate-manifest, helper, launcher, image, and Python overlay checks. `tools/seed-user-data.yaml` adds a read-only 9P mount for this diagnostic packet. The QEMU wrapper uses a fresh private qcow2 child of the actual sealed parent `evidence/qualification/memory-probe/full-system-x86-v1/run-003/offline-run.qcow2`, with `-snapshot`; guest disk writes are discarded and only the designated results share is writable. The existing offline run-003 parent seal is `1f765299...` and its image SHA is `5a0a0321...`; this parent carries the previously observed failed fixture history and is not a qualified clean baseline. The guest runs the pinned Docker image inside the full-system Linux guest; host networking is disabled. The fixture retains loopback-only Runtime, Telemetry, and TLS S3 mocks.

After the probe is built, prepare a unique work/output directory and seed ISO. Create a small private qcow2 child from the existing warm20-run003 parent image; do not copy or reuse a previous run's writable child. Then run the no-NIC full-system route with the unchanged run011 candidate/helper and pinned inputs. Example command (QMP socket and output directory must be unique):

```sh
PACKET=evidence/qualification/warm-off-session-reproduction-candidate-v1
ANALYSIS=evidence/qualification/platform-group-allocation-v1/al2023-analysis
RUN_WORK="$ANALYSIS/warm-off-run001-work"
OUTPUT="$ANALYSIS/warm-off-run001-output"
mkdir -m 700 "$RUN_WORK" "$OUTPUT"
# Use qemu-img to create a unique private child from the sealed run-003 parent.
# Create the user-data ISO with the verified macOS hdiutil makehybrid flow.
# The guarded host launch is intentionally left to a reviewed preparer; it must
# invoke the existing vm_guard.py with --max-seconds 1800 and a unique QMP path.
qemu-img create -f qcow2 -F qcow2 \
  -b evidence/qualification/memory-probe/full-system-x86-v1/run-003/offline-run.qcow2 \
  "$RUN_WORK/al2023-warm-off-run001.qcow2"
hdiutil makehybrid -o "$RUN_WORK/seed.iso" -iso -joliet -default-volume-name cidata "$RUN_WORK/seed"

```

The command is a future execution path, not an authorization or a claim of run completion. Root review and VM hydration remain separate gates.

## Reading the result

The guest-side `launch_pressure.sh` currently retains the canonical run label validation; the reviewed preparer must adapt its result namespace to `warm-off-runNNN` before launch. After execution, `warm-off-session/evidence.json` records every round, first Begin failure, helper allocator diagnostics and startup/shutdown snapshots, RLIMIT readback, and the map/status checkpoints. `fresh-process-control/evidence.json` supplies the cold-process comparison. Compare map rows and VmSize at `before_begin`, `begin_ready` or `begin_failed`, `sealed`, `receipt_settled`, and post-runtimeDone checkpoints. Do not sum process snapshots or call VmRSS a limit. The timestamps are independent observer samples; they do not identify allocator internals.

The result is a bounded lifecycle reproduction attempt. It is not a DataFusion query and does not contain the six real workload artifact-upload sizes; a pass without the production failure is a non-reproduction, not a fix. Even a reproduced denial is only evidence for this pinned helper/launcher and fixture conditions, not a complete memory-bound or deployment claim.
