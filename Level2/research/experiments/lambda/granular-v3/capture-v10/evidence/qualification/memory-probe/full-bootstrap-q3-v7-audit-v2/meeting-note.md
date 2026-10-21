# SF1 Q3 local join example — bounded meeting note

This is an exact-package, local no-NIC functional example for the frozen Q3-SF1 request. It is a cold fixture, `benchmark_eligible=false`; it does not measure AWS performance or qualify a warm benchmark row. Query correctness matched the frozen ten-row result reference. Full archive, input object, trace, request, query, package, source, and helper evidence is summarized in [the v2 audit report](audit-report.json). The captured trace is complete (19 chunks, 200,367 events).

## The two joins

The captured post-planning snapshot contains `HashJoinExec` node 8 (parent 7) and node 11 (parent 10); the set of IDs on `join.*` trace events is exactly `{8, 11}`. Node 8's output schema includes lineitem columns and maps to the outer orders-lineitem join. Node 11's output schema carries order key, order date, and ship priority and maps to the inner customer-orders join. Both nodes have two output partitions. Node and parent evidence is in [the v2 node mapping report](trace-join-plan-mapping.json).

The native DataFusion operator snapshot reports output rows by partition: node 11 emits 82,631 and 64,495 rows (147,126 total); node 8 emits 15,977 and 14,542 rows (30,519 total). These are per-operator outputs before the later aggregate, sort, and limit. The final query result has ten rows. [The v3 supplemental mapping](../full-bootstrap-q3-v7-audit-v3/trace-join-plan-mapping.json) keeps native metric values attached to each node and partition, and separately aggregates source-verified custom counters. Elapsed-time metrics overlap and are not additive query wall time.

The worker also emits custom granular-trace hooks. The frozen source patch defines `join.build.rows_keys.value_a` as `batch.num_rows()` and `.value_b` as the number of join-key arrays; `join.probe.hash_matches.value_a` is `build_indices.len()` and `.value_b` is `hashes_buffer.len()`; `join.probe.candidate_pairs.value_a` is `indices_left.len()` and `.value_b` is the number of left arrays. These are custom instrumentation fields, not native DataFusion metric names. Their node IDs match the captured HashJoinExec nodes, but their trace-context partition IDs can differ from the native operator metric partition (node 11 build rows are tagged trace partition 1 while native `build_input_rows` is on metric partition 0). Do not present these hook partitions as native metric partitions.

## Scope and provenance

This local example is separate from the incomplete earlier Q3 capture and does not repair or replace it. The parent [canonical engineering journal](../../../../../ENGINEERING-JOURNAL.md) tracks the broader phase and gates. This note only interprets the successful Q3 v7 local observation.

Snapshot [manifest](source-snapshot/manifest.json) records exact hashes for the v2 audit scripts, v3 supplement script, and reports. Future audit changes belong in a new versioned output.
