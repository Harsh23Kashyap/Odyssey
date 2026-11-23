# Next phase: finer-grained DataFusion measurements on AWS Lambda

## Purpose

I’m preparing the next measurement phase around the Lambda setup we discussed: DataFusion runs in a Lambda worker, the Parquet inputs are read from S3, scale factor stays at or below 10, and Lambda memory is the resource setting we vary.

The previous measurements provide broad timings. This next pass adds detail inside those timings, especially inside query processing, so we can investigate where time is spent and compare model equations later using the same saved runs.

## Proposed benchmark

- Run Q1, Q3, Q6, Q9 and Q18 at scale factors 1, 2, 5 and 10.
- Vary Lambda memory across 1,769, 3,072, 6,144 and 10,240 MB as the resource proxy.
- Compare target partition settings of 1 and 2.
- This is 160 query/scale/memory/partition configurations in each measurement block.
- Keep separate discovery and confirmation data. Freeze a model using discovery data before evaluating it on confirmation data. Preserve a sealed reserve for one later model evaluation.

## What we will time

We will keep the end-to-end and broad stage timings, while adding finer measurements where the runtime exposes a defensible boundary:

1. **Invocation and setup:** handler boundary, runtime setup, request parsing, workspace setup, and available AWS initialization and duration records.
2. **S3 input:** each object transfer, retries, response-body reads, local writes, checksum verification, and total fetch wall time.
3. **DataFusion setup:** table registration, SQL planning, physical-plan creation, and the plan and estimates available before execution.
4. **Parquet scan:** metadata and row-group selection, page reads, direct codec decompression, value decoding, and Arrow batch construction.
5. **Query processing:** operator and partition events for scans, filters, projections, joins, aggregations, sorts, repartitioning, and spills, including available row, byte and memory counters.
6. **Results and finalization:** result validation, serialization, trace writing, cleanup, and the application handler total.

Operator and partition work can overlap. We will retain those timings for diagnosis and modeling, but only add disjoint outer wall-time stages when calculating a total.

## How the evidence will be used

Each attempt will retain its configuration, SQL, input, plan and build identities, pre-execution features, prediction where applicable, detailed trace, final outcome, and any failure. This should let us test different features and equations offline without rerunning the same workload each time. A later model may use more coefficients if discovery evidence supports the added complexity; the confirmation data will remain untouched until the candidate is frozen.

We will also run a small set of controlled operator and output-writing probes. These help separate effects such as filter selectivity, join work, sorting, spilling and result writing that the five benchmark queries may combine.

## Rough runtime planning

A versioned offline forecast currently estimates about **220 hours of serial Lambda invocation time** for the no-failure attempt plan. It uses historical v2 medians for the 160 matching main cells and assigns the 900-second Lambda maximum to 140 auxiliary/fault cells without a historical timing match. This is a planning scenario, not a promised calendar duration; it excludes engineering time, pauses, AWS delays and new R10 timing effects. The full-trace archive-size scenarios are also estimates, not measured R10 trace sizes.

## Checks before the full campaign

Before dispatching the new benchmark, I will finish the local instrumentation work and verify that the timing boundaries, trace completeness, result correctness, and memory limits behave as intended. I will compare instrumented and uninstrumented runs to measure tracing overhead. If a timing boundary or memory limit cannot be validated, I will label it as unavailable and keep the campaign gated until the design is corrected.

## Current status

Updated 23 November 2026 against the engineering journal. A targeted auditor connection change has passed 1,009 Python tests and 490 fresh native tests, followed by source freezing and a verified controller-only build transition. It enables short, client-scoped TCP keepalive probes on both auditor Lambda clients. The native worker and telemetry artifacts are unchanged. Normal admission refresh has completed. The overhead controller is producing accepted cloud outcomes, and two auditor sessions have completed with valid Lambda terminal responses and independently reverified END documents (four and two verified jobs, respectively, with no partial jobs). These are observed successful sessions, not a universal reliability guarantee. The documented allocation/address-space contracts do not establish an isolated physical-RSS bound for every runtime path.

Readiness, stress, calibration and controlled-fault evidence are preserved. Instrumentation-overhead capture remains incomplete. Three additional retained cohorts completed on 23 November: Q3/SF1/1,769 MB/N2/tracing on, Q3/SF5/3,072 MB/N2/tracing on, and Q18/SF5/6,144 MB/N2/tracing off. Two subsequent auditor terminal-response failures were reconciled using the original preserved worker responses, without query retries or charge refunds. Since the connection repair, five more cohorts have been verified: Q1/SF10/10,240 MB/N1/tracing on, Q9/SF2/6,144 MB/N2/tracing off, Q9/SF1/10,240 MB/N2/tracing off, Q1/SF1/3,072 MB/N1/tracing on, and Q9/SF2/6,144 MB/N2/tracing on. Normal overhead continuation remains live. The latest closed overhead ledger prefix through byte 859,096,344 has a verified remote archive and full local decode; this is partial preservation, not full campaign closure.
The owner-reviewed Q18/SF10/1,769 MB/N2 tracing-off and tracing-on cells remain unavailable. Report the one missing matched comparison and absence of a valid tracing-on cohort; infer neither OOM nor physical infeasibility. An earlier administrative auditor-session terminal record also remains unresolved and charged; do not present it as terminal success. Its independently verified per-job evidence and recovered query outcome have distinct scopes.

The approved shared attempt ceilings remain readiness 231, stress 69, calibration 899 and overhead 2,291, with global ceiling 15,584. All earlier charges remain counted. These ceilings and the test counts do not measure research completion.

The 124-cell measured auxiliary suite, 160-configuration discovery campaign, new model fitting and freezing, confirmation, reserve capture/integrity, full archive closure, network-disabled analysis replay, report and exact-resource cleanup remain incomplete. Auxiliary preparation bindings have been verified; that is not measured auxiliary coverage. No reserve inspection or unsealing is authorized or performed by this continuation. No refreshed overall percentage or defensible completion date is claimed here. The engineering journal retains the historical reserve search-scope uncertainty.

### Earlier status, preserved from the previous version


The parent instrument has local pinned-x86 telemetry-allocation qualification. Its preserved source closure has passed full content-hash verification. The controller successor is still being integrated; source freeze, build reuse, deployed readiness, overhead qualification, and main campaign admission remain pending. A 698-test Python run passed before the latest integration and approved-budget edits; the combined local qualification must run on the final source.

The approved shared attempt ceilings are readiness 231, stress 69, calibration 899, and overhead 2,291. All earlier charges remain counted and the global ceiling stays 15,584. Separate per-cell approvals permit a fresh readiness/stress/calibration sweep and restore the two previously used overhead cells. These limits do not represent completed measurements.

Discovery, new fitting, confirmation, and reserve capture have not started. The reserve remains unopened. No overall completion percentage or refreshed remaining-time estimate is claimed.

### Previous status, retained verbatim

The new R10 campaign has not run on Lambda. Its instrumentation and local qualification are still in progress. The strict 64 MiB total telemetry-memory requirement is not yet demonstrated, so deployment and benchmark dispatch remain gated. This note describes the planned work; it does not report new campaign results.

The full engineering record, including implementation details, commands, checks, decisions and limitations, is in [ENGINEERING-JOURNAL.md](ENGINEERING-JOURNAL.md).


### Latest checkpoint — 23 November 2026

The controller stopped at the required failure-review gate for `Q18-sf10-m1769-n1-off` after a definite Extension.Crash. Its two attempts remain charged and excluded; the crash does not establish OOM. The original N2 dispositions do not apply. Incident preservation and a two-reviewer assessment are complete; an exact within-cap recovery protocol still needs implementation qualification before any further dispatch. No automatic future exception is granted. Two additional completed control cohorts (`Q1-sf10-m10240-n1-off` and `Q3-sf2-m10240-n1-off`) have each passed scoped verification of three retained measurements. The closed ledger is remotely preserved through byte 862353032. Full auxiliary/main campaigns and final analysis remain incomplete.


### 2026-11-23 — Normal overhead continuation restarted

All fifteen current admission receipts passed. Deployment action `584aa0e7f5c14a319558552812022e4b` verified the four existing runtime functions; native generation remains unchanged. Action `46ac2631293949978fd66ed3bfb7b97a` renewed only nine existing recorder-loss source bindings. Action `b5bca9dfdf1249b085beab0f42cd9335` activated only the delegated exact N1 incident review with the original ledger unchanged. The auxiliary handoff was rechecked successfully: 191 preparation artifacts bound, no measured auxiliary coverage claimed.

Normal serial overhead controller started in exec session 78367 after those checks; its startup was pending at this observation, with no new query dispatch yet observed. No original invocation was retried. Existing attempt limits, unavailable dispositions and scientific coverage remain unchanged. New same-cell failure still requires fresh review. Source qualification and preservation were pushed in commit `874ebaf6c`; full campaign and final analysis remain incomplete.
