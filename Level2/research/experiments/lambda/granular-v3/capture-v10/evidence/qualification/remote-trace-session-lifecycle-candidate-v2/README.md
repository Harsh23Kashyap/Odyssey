# Remote trace session lifecycle candidate v2

This isolated source candidate follows the independent source-only review of candidate v1. Candidate v1 and its review are preserved unchanged.

The owner now begins a bounded drain when the existing shutdown flag is set or the control channel disconnects. On Lambda shutdown it uses the remaining `Shared::deadline_remaining()` window; on control-channel disconnect without a shutdown event it uses the helper's existing four-second pre-shutdown bound. It processes runtime completion and worker results during that window, and joins only handles already reported finished. If owned threads or lifecycle completion remain at the deadline, the owner records `TRACE_SESSION_SHUTDOWN_DEADLINE_UNJOINED_THREADS`, marks the active session incomplete, and exits without claiming complete cleanup. No new timeout, allocator limit, telemetry cap, or instrumentation change is introduced.

For `Begin`, the owner waits only to reap a prior session after its receipt outcome has been observed. If that receipt is still in progress, the active session remains non-replaceable and `Begin` returns `TRACE_SESSION_ALREADY_ACTIVE`.

Focused Rust tests cover a delayed worker completing inside the shutdown window, finite deadline exit while work remains, and rejection of replacement while receipt completion is pending. These tests have not been compiled or run. The candidate is not a release, deployment, or runtime result.

The source-only diagnostic harness is in `native-helper-test-harness/`. It uses the actual telemetry-extension entry, collector, S3, resource, allocator, and process-limit modules, with only the two candidate source substitutions. Its small library shim contains the exact `traced`, `sha256`, `elapsed`, and `InputFile` source slices needed by the actual S3 module. It excludes DataFusion, Arrow, Parquet, and Clap; the generated offline lock resolves only package IDs already present in the pinned project lock. The harness uses debug-free, nonincremental test profiles and a guarded single-job runner. It is not the canonical release build, and remains uncompiled pending independent review.
