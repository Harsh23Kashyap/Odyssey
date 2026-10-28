# Output fixture digest bounded-row candidate

This is a source-only experiment based on archived-r3. It is not applied to the frozen source candidate, package, bootstrap ELF, deployment package, or any campaign gate. The archived-r3 output worker remains the exact r5 worker and is not qualified by this patch.

## Failure evidence and source diagnosis

In output Linux run r5, the actual x86_64 AL2023 worker completed W1000 IPC and Parquet and then aborted before responding to W10000 IPC with `memory allocation of 16 bytes failed`. The saved W1000 observations report the 16 MiB worker heap with a process-lifetime charged peak of about 14.5 MiB and zero denied allocations at those observation boundaries. The guest cgroup samples were below 100 MiB current with a 2 GiB max. There is no observation after the abort, so the exact failed allocator request and its post-failure counters are unavailable.

The source path explains a likely bounded-heap exhaustion: `StreamingDigest::new` creates `SortedHashes`, whose `Vec::with_capacity` reserves 8 MiB. Then `StreamingDigest::batch` calls `rows(batch)`, which serializes the entire Arrow batch to JSON and parses it into an owned `Vec<BTreeMap<String, Value>>`, while the digest/sort buffer is live. That happens inside the fixed telemetry-allocation scope. Larger fixture batches therefore add row-map and JSON temporaries on top of a process already close to the 16 MiB ceiling. This diagnosis is source-supported and consistent with the failure; it is not proof of the precise failed allocation because the aborted request emitted no observation.

## Candidate change

The diff processes each input RecordBatch through slices no larger than the existing 128-row round-trip window. It calls the same `rows` conversion and computes the same typed cells, row hashes, ordered hash, sums, sorted hashes, count and batch-array bytes. It preserves original input-batch accounting and does not change the fixed 16 MiB heap, trace configuration, row digest algorithm, fixture SQL, serialization format, or full trace capture. The intent is to cap transient owned-row materialization rather than alter telemetry limits.

## Required evidence before use

This patch is not compiled or tested in a native binary. Before any candidate build or qualification, integrate it as a new output-only source candidate and prove:

- Rust unit tests compare every digest field before/after for duplicate rows, nulls/decimals, multiple input batches, and boundaries around 128 rows.
- Full source closure and package identities are regenerated; archived-r3 remains immutable.
- The exact resulting ELF completes all six actual AL2023 fixture cases (1000/10000/100000 rows × IPC/Parquet) in one worker/helper process, with full traces and the original 16 MiB heap unchanged.
- Root independently validates all output observations, trace archives, and failure coverage. No performance or Lambda-memory claim follows from local functional qualification.

No source build, VM, AWS, or campaign action was performed for this candidate.

The candidate includes an added 300-row unit test that compares logical digest fields for one 300-row input batch versus three 100-row batches. It checks `batch_array_bytes_sum` independently against the actual physical array-memory sum for each partitioning and preserves the `batches` count semantics. The first reported candidate version is preserved at `history/digest-window-r1/`; the current source/test subject is the candidate file under `candidate/auxiliary.rs`.
