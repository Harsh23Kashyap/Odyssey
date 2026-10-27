# Real readiness example: how Q3 builds and probes two hash joins

Evidence-only draft for integration by the main engineer. This is a measured readiness invocation, not a discovery/confirmation model result. No new query was run to prepare this explanation. No reserve was accessed.

## The actual invocation

- Cell: `Q3-sf10-m10240-n1` (TPC-H Q3, scale factor 10, 10,240 MB Lambda memory, one target partition).
- Attempt: `b0fe236c-7545-4a24-b069-89aca8d5e700`.
- AWS request: `ac34e633-b9d7-44ea-97d7-ea05ff291064`.
- The selected compact observation says `benchmark_eligible=true`, with no qualification errors. Its recorded result/capture checks are evidence for this attempt; they do not establish campaign completion.
- Original compact ledger: `capture-v10/evidence/raw/readiness.jsonl`, line 72 at extraction. The ledger may grow; the exact selected row is preserved in `selected-readiness-row.json` (SHA-256 `36b7ab8ab60559cd8f482cc7a61a21d7efe05fffe585ba11eec1b97e23e3805c`). Full absolute source paths, extraction-time ledger hash and source hashes are in `provenance.json`.

## What the query is doing

The saved physical plan first filters customers to the BUILDING market segment and orders to dates before 15 March 1995. Node 6 joins these on customer key. Node 4 then joins those qualifying orders with line items shipped after that date, on order key. Later aggregation/sorting identifies the query's top results. These are the actual plan predicates, not hypothetical rows.

```text
BUILDING customers ── build hash table (node 6)
                               ↑ probe with qualifying orders
                               ↓ 1,461,923 matching rows
                    build hash table (node 4)
                               ↑ probe with qualifying line items
                               ↓ 302,114 matching rows
                    later aggregation / top results
```

Both joins use `CollectLeft`, `Inner`, partition 0. The saved plan shows customer input on the left of node 6, and the intermediate order result on the left of node 4. In this plan the left input is the build side.

## Real saved numbers

A second is 1,000,000,000 nanoseconds. Durations below are the native named metrics, retained as exact integers; they are not reconstructed from wall time.

| Saved metric | Node 6: customers → orders | Node 4: qualifying orders → line items |
|---|---:|---:|
| `build_input_rows` | 300,276 rows | 1,461,923 rows |
| `build_input_batches` | 36 batches | 155 batches |
| `input_rows` (probe side) | 7,289,442 rows | 32,334,250 rows |
| `input_batches` (probe side) | 617 batches | 3,665 batches |
| `output_rows` | 1,461,923 rows | 302,114 rows |
| `build_time` | 120,247,936 ns = 0.120247936 s | 1,757,717,059 ns = 1.757717059 s |
| `join_time` | 201,705,352 ns = 0.201705352 s | 774,062,546 ns = 0.774062546 s |
| `build_mem_used` | 11,315,176 bytes | 59,042,408 bytes |

The raw exporter labels row counters as `native_count` and build memory as `native_gauge`. The pinned source explicitly defines those quantities as rows and bytes; those interpretations are recorded here rather than changing the raw schema. Memory is the native build-side accounting gauge, not the process peak RSS or all Lambda memory.

**How to explain it:** “For the first join, DataFusion put 300,276 qualifying customers into its build side. It then consumed 7,289,442 qualifying order rows on the probe side, finding 1,461,923 matches. That intermediate result became the larger build side of the second join. We saved each join's build and probe-processing timings and row counts, so we can investigate the difference later without rerunning this query.”

## What the timing boundaries mean

`BuildProbeJoinMetrics` in the pinned `joins/utils.rs:1315` defines `build_time` as collecting the build side, and `join_time` as joining probe batches to it. `hash_join/stream.rs:371` starts a timer around polling the shared build future. This is accumulated elapsed work at that boundary; it includes work reached through that poll and must not be advertised as pure hash insertion or an independent full wall interval. Finer build/key/hash/insert trace hooks exist but are not decoded by this compact example.

`hash_join/stream.rs:446` times probe batch processing. The same native metric is also used in unmatched-build final processing at line 585, although this example's plan is an inner join. Thus the safe native label is **join/probe-processing elapsed work**, not network wait, pure lookup time or OS CPU time.

Whole query collection took **8,695,797,082 ns (8.695797082 s)**. The declared full application-future target took **75,479,360,043 ns (75.479360043 s)**. These are different outer boundaries. The legacy worker-prefix checkpoint is earlier and is not the full handler target.

Do not add all join, codec, decoder and operator durations to query wall time. Parent operators call children; asynchronous tasks can overlap. Do not add `elapsed_compute` to `build_time` and `join_time`: the source's drop implementation itself adds these components into the baseline metric. The saved baseline values can include further baseline contributions; this draft makes no unsupported reconciliation or CPU claim.

## What this compact package does and does not show about Parquet

The observation's trace-identity audit reports 18,648 distinct pages and completed identity coverage. That establishes saved coverage, not a per-page duration. Event counts for `parquet.codec.decompress` are not elapsed times, and begin/end events are not automatically one event per call.

A trustworthy individual-page example still needs the corresponding immutable raw trace chunk bytes, their verified index and the trace decoder. Decode a page identity with compressed/uncompressed sizes, codec identity, matching decompressor start/end events and level/value/Arrow nesting. Preserve producer/clock identity and reject incomplete spans. Those raw bytes may require approved bounded-cache rehydration from the archive; this task made no AWS calls and did not claim they were locally decoded. No fresh benchmark run is required if the archived chunks pass verification.

## Provenance and checks

- `selected-readiness-row.json`: exact accepted source row (newline terminated).
- `join-metrics.json`: all native metrics for nodes 4 and 6; SHA-256 `5067c165f7502239c22da204d98236f724ff5468a7828a558897a443203a74ba`.
- `physical-plan.txt`: exact saved plan; SHA-256 `d28a3c66ea4362094639f4669fa376bb56ccd1ba1406b786027672feeee703e0`.
- `source-snapshots/`: exact local pinned source bytes used to interpret the metrics. Their absolute original paths and SHA-256 identities are in `provenance.json`. These are source-reading evidence; the draft does not independently certify their binary provenance.
- Read journal lines 460–484 and searched the guide for this attempt. Those selected ranges include an earlier real Q3/SF2 nested-hook example. This task did not claim a full journal or guide read, and did not modify either.
- Arithmetic and exact metric extraction checked against the immutable selected row; see `checks.json`.
