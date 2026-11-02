# Warm-off observed-shape follow-up candidate

Status: source-only, not prepared, built, or run. This candidate reuses the existing diagnostic probe ELF without rebuilding it and retains the unchanged production helper and 40 MiB address-space limit, 31 MiB helper allocator cap, 16 MiB worker heap, 8 MiB telemetry budget, and zero-event policy.

The warm runner adds a bounded 13-second hold after each successful Begin and before Seal, so the local helper sampler remains active for a window comparable to the observed 13.0-second AWS sample span. It uses the original 20 warm rounds and 2-round fresh-process control; only warm rounds are paced. Each successful round must retain the exact eight uploaded artifact kinds and reports actual artifact byte deltas against the last successful capture. Sample counts remain timing-dependent and are reported from actual records. On the first Begin failure, the runner stops the warm sequence and preserves that failed round; it does not continue to later Begin rounds.

The reference sizes are 12,256 B finalization, 17,752 B trace index, four zero-byte trace journals, 4,743 B helper-trace-artifacts manifest, and 679,486 B target-process JSONL with 131 samples across 13,000,063,942 ns. This candidate does not pad or synthesize helper artifacts or sampler rows. In particular, the offline fixture finalization/index metadata may remain smaller because it does not run the DataFusion query or its metadata-producing workload. Such differences are reported, not concealed.

The report comparator reads at most 32 MiB per report to accommodate the previously observed bounded maps report; it uses a bounded read and rejects oversized input. This changes only offline report-reading capacity and leaves helper/process memory policy unchanged.

No VM preparer or launch command is included. Root may adapt the existing guarded preparer after independent source review. The run002 raw evidence and all original candidates remain untouched.
