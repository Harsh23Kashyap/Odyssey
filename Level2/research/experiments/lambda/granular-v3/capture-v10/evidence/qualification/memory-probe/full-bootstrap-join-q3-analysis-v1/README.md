# Local SF1 Q3 join: run-005 raw analysis

- Archive SHA-256: `13c896a549bb73dc6d263d496582cecf44173eafa392bf28094b96e907a080a3 ` (582692 bytes); archive receipt status: `RESULTS_ARCHIVED_WITH_FAILURE`.
- Identity: `Q3-sf1-m10240-n2`, build `cb9316bc68704216cd2901c9033dc98d8f1392ecfda07655a89d3cad4bb0436c`, SQL `3fca65939a0d0ed74dee1addf39b74657c017da11cd404eaf8fc147c14e61ecd`.
- Inputs: customer 150,000 rows / 13,922,989 bytes, lineitem 6,001,215 rows / 231,669,547 bytes, orders 1,500,000 rows / 63,488,225 bytes.
- Query completed and matched the frozen Q3 SF1 reference exactly: 10 output rows; `query_success=true`, `correctness_success=true`.
- Native metrics contain 2 HashJoinExec nodes. See `analysis-report.json` for per-partition input/output rows, build and join work metrics.
- Timings: query collect 1.845s; application handler 17.426s. These are one local fixture observation, not benchmark evidence.
- Capture is incomplete: `INCOMPLETE`, trace_complete=false, benchmark_eligible=False. Trace reasons: REMOTE_PRODUCER_INCOMPLETE, CONTROL_MEMORY_BUDGET_EXCEEDED, EVENT_COUNT_MISMATCH. Container ended with: helper receipt is not fully complete.
- Verified all 32 uploaded S3 object bodies (4,962,843 bytes) by size, SHA-256 and MD5 ETag; verified all 3 input GET metadata rows.
- Output locator note: run-005 receipt and archive path agree at `/Users/harshkashyap/Projects/Research/University of Edinburgh/Level2/research/experiments/lambda/granular-v3/capture-v10/evidence/qualification/memory-probe/full-bootstrap-join-q3-v1-prepared/run-005/output-share`; prior run-004 receipt points to sibling `/Users/harshkashyap/Projects/Research/University of Edinburgh/Level2/research/experiments/lambda/granular-v3/capture-v10/evidence/qualification/memory-probe/full-bootstrap-join-q3-v1-prepared/output-share`. Use the run-specific run-005 archive path. This is metadata only and unrelated to the telemetry budget failure.

## Interpretation

This demonstrates that the exact frozen worker executed the real three-table Q3 SF1 join, produced the reference-correct top 10, and reported native per-partition HashJoinExec metrics. It does not qualify capture: helper capture is incomplete due to `CONTROL_MEMORY_BUDGET_EXCEEDED`, so exclude this run from readiness, overhead, or performance cohorts.
