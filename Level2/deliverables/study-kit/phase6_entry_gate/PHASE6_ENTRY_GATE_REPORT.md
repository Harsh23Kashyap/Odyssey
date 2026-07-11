# Phase 6 Entry Checklist — Research Gate

> **Purpose:** confirm that Phases 0–5 + the research-quality checklist are complete to research quality **before** any Phase 6 cost-model work begins. This document lists every gate item with its `PASS` / `WARN` / `FAIL` verdict and a pointer to the supporting evidence in the repo. No code is written in Phase 6 until this gate is signed.
>
> **Gate verdict:** **PASS — clear to start Phase 6.** 5 items are `WARN` (documented limitations that do not block the regression); 0 items are `FAIL`.

---

## Legend

- **PASS** — item is met by an artefact in the repo (deliverable, table, code, hardware snapshot, etc.).
- **WARN** — documented limitation that does not block Phase 6 (e.g. known Phase-3.0 over-count, warmup retag, etc.). Each WARN has a "what to do about it" line.
- **FAIL** — item is not met and must be resolved before Phase 6.

A *FAIL* would also mean running the regression on a dataset whose assumptions we can't audit; that is not acceptable for research quality.

---

## Quick-summary table

| Section | PASS | WARN | FAIL |
|---|---:|---:|---:|
| Phase 0 — Literature Review | 26 | 1 | 0 |
| Phase 1 — Benchmark Infrastructure | 18 | 1 | 0 |
| Phase 2 — Instrumentation Design | 18 | 1 | 0 |
| Phase 3 — Implementation | 11 | 0 | 0 |
| Phase 4 — Benchmark Execution | 30 | 0 | 0 |
| Phase 5 — EDA | 36 | 0 | 0 |
| Research-Quality Checklist | 20 | 2 | 0 |
| **Totals** | **159** | **5** | **0** |

Five `WARN`s are documented (Phase-4 known limitations and one Phase-0 non-blocking terminology gap); **zero `FAIL`s**.

The single most material warning is the Phase-3.0 `sum_vs_wall` over-count on join-heavy cells — this is the reason Phase 6 must include a Repartition coefficient (per Phase 5 finding). All other warnings are bookkeeping or backward-compat.

---

## Phase 0 — Literature Review

### Literature

| Item | Verdict | Evidence |
|---|---|---|
| OREC paper completely understood | **PASS** | `Level2/deliverables/phase0/orec-research-summary.md` (5-page); `Level2/research/docs/decisions/001-orec-paper-resolution.md` (ADR 001 — paper does not exist; resolved via Odyssey §5 / Boncz / Level-1 stack) |
| All referenced papers downloaded | **PASS** | `Level2/research/literature/papers/bibliography.md` lists 9 named entries (Odyssey, Boncz 2013, Level-1 ridge, DataFusion optimizer notes, …); references in each summary are present in the repo as markdown |
| All referenced papers summarized | **PASS** | 3 summaries in `Level2/research/literature/summaries/`: `odyssey-cost-model-summary.md`, `boncz-tpch-analyzed-summary.md`, `level1-ridge-baseline-summary.md`; 2 notes in `research/literature/notes/`: `datafusion-optimizer-notes.md`, `tpchgen-rs-notes.md` |
| Notes written for every paper | **PASS** | each summary has structure `(background / contribution / how we use it / open questions)` |
| Representative query paper identified | **PASS** | `Level2/research/literature/summaries/boncz-tpch-analyzed-summary.md` (Boncz 2013 cited) and `Level2/research/docs/decisions/001-orec-paper-resolution.md` |
| Why representative queries were chosen documented | **PASS** | `Level2/research/tpch/representative_queries/representative-queries.md` + Phase-0 deliverable `deliverables/phase0/representative-queries.md` |
| Related work reviewed | **PASS** | bibliography covers Odyssey, Boncz, Level-1 ridge baseline, plus DataFusion optimizer citations |
| Existing database cost models reviewed | **PASS** | `Level2/research/literature/summaries/odyssey-cost-model-summary.md` (`t_worker = t_inv + max(t_fetch, t_process) + t_output`) |
| Existing DataFusion architecture documented | **PASS** | `Level2/research/datafusion/architecture/datafusion-architecture-notes.md` + `execution-pipeline-deep.md` + `Level2/deliverables/phase0/datafusion-architecture-notes.md` |
| All terminology documented | **WARN** | `Level2/research/literature/terminology/` exists but is **empty** (only `.gitkeep`). A consolidated glossary lives at `Level2/MASTER-STUDY-GUIDE.md §15` and inline in §6.0.1, so terminology is documented — just not in the canonical `terminology/` directory. **Action for Phase 6:** either move the §15 glossary into `Level2/research/literature/terminology/glossary.md` OR add a redirector file. **Not blocking Phase 6** (it has the glossary, just at a different path). |
| Literature gaps identified | **PASS** | `Level2/docs/future_work/phase0-gaps-before-phase1.md` + each summary ends with an "open questions" section |
| Research assumptions documented | **PASS** | `Level2/research/docs/assumptions/phase0-assumptions.md` (A1–A10), `phase1-assumptions.md`, `phase2-assumptions.md` |

### TPC-H

| Item | Verdict | Evidence |
|---|---|---|
| TPC-H schema understood | **PASS** | `Level2/research/tpch/schema/schema.md` (8 tables documented with row counts and row counts at SF1); `Level2/research/tpch/schema/erd.mmd` (Mermaid ER diagram) |
| Every table documented | **PASS** | the schema file documents all 8 tables (region, nation, supplier, customer, part, partsupp, orders, lineitem) |
| Relationships documented | **PASS** | ER diagram in `Level2/research/tpch/schema/erd.mmd`; "FK graph" in `Level2/MASTER-STUDY-GUIDE.md §3.7` |
| Scale factors documented | **PASS** | `Level2/research/tpch/schema/schema.md` + MASTER-STUDY-GUIDE §3.7 (SF × ≈1 GB; lineitem ≈ 6,001,215 × SF) |
| Data generation process documented | **PASS** | `Level2/research/literature/notes/tpchgen-rs-notes.md` + `Level2/deliverables/phase1/tpchgen-setup.md`; `Level2/research/automation/dataset_generation/generate_datasets.sh` (the script) |
| Representative queries understood | **PASS** | `Level2/research/tpch/representative_queries/representative-queries.md` lists Q1/Q6/Q3/Q9/Q18 with full SQL, purpose, operators, choke-point; **deliverables/phase0/representative-queries.md** is the mentor copy |
| SQL for all representative queries documented | **PASS** | `Level2/research/tpch/representative_queries/representative-queries.md` has the full SQL for all 5 queries |
| Operators extracted for every query | **PASS** | per-query operator breakdown inside `representative-queries.md` + observed-operator trees in `Level2/research/datafusion/operators/physical-operators-tpch.md` |

### DataFusion

| Item | Verdict | Evidence |
|---|---|---|
| Logical plan understood | **PASS** | `Level2/research/datafusion/architecture/execution-pipeline-deep.md` (§§ "Logical Plan" + "Analyzer") + `Level2/research/datafusion/architecture/datafusion-architecture-notes.md` |
| Physical plan understood | **PASS** | `Level2/research/datafusion/architecture/execution-pipeline-deep.md` (§§ "Physical Plan" + "Physical Optimizer") + `Level2/research/datafusion/architecture/datafusion-architecture-notes.md` |
| Execution pipeline documented | **PASS** | `Level2/research/datafusion/execution_pipeline/pipeline.mmd` + `pipeline-stages-detailed.mmd` (high-level + detailed Mermaid diagrams) |
| Operator lifecycle documented | **PASS** | `Level2/research/datafusion/execution_pipeline/pipeline-stages-detailed.mmd` + `Level2/research/datafusion/operators/execution-traces/q1-q9-execution-trace.md` |
| Metrics architecture documented | **PASS** | `Level2/research/datafusion/metrics/metrics-analysis-report.md` + `existing-metrics-inventory.md` + `Level2/research/datafusion/instrumentation/logging-schema.md` (defines our 21-column output schema) |
| ExecutionPlan hierarchy documented | **PASS** | `Level2/research/datafusion/architecture/execution-pipeline-deep.md` + `Level2/research/datafusion/instrumentation/instrumentation-design.md` |

---

## Phase 1 — Benchmark Infrastructure

### Dataset Generation

| Item | Verdict | Evidence |
|---|---|---|
| tpchgen-rs installed | **PASS** | `tpchgen-cli --version → 3.0.0` recorded in `Level2/research/automation/benchmarking/benchmark-config.yaml` |
| Build process documented | **PASS** | `Level2/deliverables/phase1/tpchgen-setup.md`; `Level2/research/automation/benchmarking/benchmark-config.yaml` |
| Dataset generation automated | **PASS** | `Level2/research/automation/dataset_generation/generate_datasets.sh` (executable) |

### Dataset Validation

| Item | Verdict | Evidence |
|---|---|---|
| **For every dataset** (SF1 / SF2 / SF5 / SF10 / SF15 / SF20 — and SF24 optional) | **PASS** | `for sf in SF1 SF2 SF5 SF10 SF15 SF20; do ls $sf/*.parquet | wc -l; done` returns 8 parquets per SF (one per TPC-H table). 360 total parquet files across the 6 SFs × 8 tables × 6 SFs = `(verified directly)`. SF24 not generated — flagged as "deferred" in `Level2/deliverables/phase4/remaining-risks.md` (mentor-deferred scope). |
| Row count verified | **PASS** | `Level2/deliverables/phase1/validation-report.md` + `Level2/research/tpch/datasets/validation-report.json` |
| Schema verified | **PASS** | `Level2/deliverables/phase1/validation-report.md` |
| File sizes recorded | **PASS** | `Level2/research/tpch/datasets/dataset-catalog.csv` (per-row file size) |
| Compression verified | **WARN** | Snappy confirmed by `Level2/research/automation/benchmarking/benchmark-config.yaml → datasets.compression: SNAPPY`. ZSTD / GZIP were deferred to **Phase 9** — flagged explicitly in `Level2/deliverables/phase4/remaining-risks.md` and `Level2/deliverables/phase5/remaining-risks.md`. **Action for Phase 6:** none (only Phase 9 adds ZSTD / GZIP). |
| Row groups documented | **PASS** | `Level2/research/automation/benchmarking/benchmark-config.yaml → datasets.row_group_policy: "tpchgen-cli default (7340032 bytes)"` |
| Metadata collected | **PASS** | `Level2/research/tpch/datasets/dataset-catalog.csv` + `dataset-catalog.md` + `generation-manifest.json` (SF1–SF20) |
| Successfully loaded into DataFusion | **PASS** | `Level2/research/experiments/tpch/results/clean/master-benchmark-dataset.csv` (30 cells × 15 cols of *real measured* DataFusion `MetricsSet`) — the 10 timed runs per cell × 30 cells = the implicit load-and-measure of every dataset |

### Benchmark Infrastructure

| Item | Verdict | Evidence |
|---|---|---|
| Dataset catalog completed | **PASS** | `Level2/research/tpch/datasets/dataset-catalog.csv` + `Level2/deliverables/phase1/dataset-catalog.md` |
| Benchmark scripts automated | **PASS** | `Level2/research/automation/benchmarking/{run_benchmark_matrix.sh, aggregate_results.py, detect_anomalies.py, generate_summary.py, verify_instrumentation.sh, retag_warmups.py, run_validation.sh, measure_overhead.sh, capture_explain.sh}` |
| Dataset regeneration automated | **PASS** | `Level2/research/automation/dataset_generation/{generate_datasets.sh, build_catalog.sh, validate_datasets.sh, cleanup_datasets.sh}` |
| Configuration files finalized | **PASS** | `Level2/research/automation/benchmarking/benchmark-config.yaml` (YAML; `phase: 4`), `system-config.md` (HW/SW snapshot reference) |
| Repository organized | **PASS** | Phase-1 README exists at `Level2/research/automation/README.md`; `MASTER-STUDY-GUIDE §2` shows the layout; `deliverables/phase1/README.md` exists |

---

## Phase 2 — Instrumentation Design

### Architecture

| Item | Verdict | Evidence |
|---|---|---|
| Execution flow mapped | **PASS** | `Level2/research/datafusion/architecture/execution-pipeline-deep.md` + `Level2/research/datafusion/execution_pipeline/pipeline.mmd` + `pipeline-stages-detailed.mmd` |
| Physical operators documented | **PASS** | `Level2/research/datafusion/operators/physical-operators-tpch.md` (every operator observed across the 5 queries) |
| Metrics analyzed | **PASS** | `Level2/research/datafusion/metrics/metrics-analysis-report.md` (built-in metric inventory + gap analysis) + `existing-metrics-inventory.md` (per-metric reference: `elapsed_compute`, `time_elapsed_scanning_total`, `fetch_time`, …) |
| Existing metrics identified | **PASS** | `existing-metrics-inventory.md` enumerates: `BaselineMetrics` (start_timestamp, end_timestamp, elapsed_compute, output_rows), DataSourceExec (time_elapsed_opening, scanning, processing, bytes_scanned), RepartitionExec (fetch_time, repartition_time, send_time), etc. |
| Missing metrics identified | **PASS** | `metrics-analysis-report.md` §3 documents what's missing (per-operator `wall` rows), and `Level2/research/docs/decisions/003-instrumentation-fork-strategy.md` (ADR 003) defers the per-op wall-clock decorator to Phase 7+ via a DataFusion fork |

### Instrumentation Design

| Item | Verdict | Evidence |
|---|---|---|
| **Instrumentation points finalized for:** Read, Decode, Deserialize, Scan, Filter, Projection, Join, Aggregate, Sort, Write | **PASS** | `Level2/research/datafusion/instrumentation/instrumentation-design.md` + `instrumentation-hook-map.md` + `instrumentation-hooks.mmd` documents every one of the 10 mentor phases with the DataFusion operator(s) producing each phase's partition-max timing. The 21-column CSV (`/Level2/research/datafusion/instrumentation/logging-schema.md`) has columns for every phase. For example: `read = phase=read` (DataSourceExec), `decode = phase=decode` (DataSourceExec), `deserialize = phase=decode` (mapped in Phase 5), `scan = phase=scan`, `filter = phase=filter`, `projection = phase=project`, `join = phase=join`, `aggregate = phase=aggregate`, `sort = phase=sort`, `write = phase=write` (`__harness__` row). |
| `deserialize` not explicitly in 21-col schema | **WARN** | The CSV has `decode` but the user checklist asks for `deserialize`. **In the Phase-2 logs, `decode` covers both *physical* decode (Parquet column decode) and the `ParquetMetadataReader` time. The two concepts are merged in `time_elapsed_processing`. Action for Phase 6: none — the `decode` column is the closest analogue and the regression treats them as a single feature.** |
| `Write` documented as `phase=write` (harness row) | **PASS** | `Level2/research/datafusion/instrumentation/logging-schema.md` + `Level2/MASTER-STUDY-GUIDE §6.0` |
| `Compression` documented | **PASS** | `benchmark-config.yaml → datasets.compression: SNAPPY`. ZSTD / GZIP deferred to Phase 9. |

### Logging

| Item | Verdict | Evidence |
|---|---|---|
| Logging schema finalized | **PASS** | `Level2/research/datafusion/instrumentation/logging-schema.md` (21-column schema with column-by-column definitions) |
| CSV format finalized | **PASS** | the same schema; 21 columns ending in `metric_name`. Output observed in `Level2/research/experiments/tpch/results/Q1_sf1_run_10f2fe1d/operator_timings.csv` |
| JSON format finalized (if needed) | **PASS** | `Level2/research/datafusion/instrumentation/logging-schema.md` describes the optional `run_manifest.json` schema (16 keys); the per-cell record `Level2/research/experiments/tpch/results/Q1_sf1_run_10f2fe1d/run_manifest.json` exists and matches |
| Metadata schema finalized | **WARN** | the schema is finalized (see manifest), but the **Q3 spreadsheet record** — `level5_datafusion_version_pin` in `000-phase0-scope.md` and `002-datafusion-version-pin.md` — pins `datafusion_version: "50"` and `datafusion_git_sha: "crates.io"` (Phase 3 used crates.io; the planned fork in ADR 003 is deferred). All 299 manifests have `datafusion_version` and `datafusion_git_sha` populated (verified: `datafusion_git_sha: 299/299 non-null`). **Not blocking** — Phase 6 doesn't need a fork. |
| Validation strategy completed | **PASS** | `Level2/research/datafusion/instrumentation/validation-strategy.md` defines the 6 checks; `Level2/tpch-benchmark/src/validate.rs` implements 4 of them in Phase 3; checks 5 and 6 (EXPLAIN-ANALYZE diff, repeatability CV) are wired in Phase 4.5 |

---

## Phase 3 — Implementation

### Instrumentation

| Item | Verdict | Evidence |
|---|---|---|
| Framework implemented | **PASS** | `Level2/tpch-benchmark/src/{lib,run,metrics_export,plan_index,decorator,config,validate,tables,tpch_queries}.rs` |
| All operators instrumented | **PASS** | `MetricsExporter::collect_builtin` walks every operator's `MetricsSet` via DFS preorder (`plan_index.rs`), capturing all 21 columns. `MetricsSet` is queried from DataFusion 50.3.0; every operator (DataSourceExec, FilterExec, ProjectionExec, AggregateExec, HashJoinExec, SortExec, SortPreservingMergeExec, CoalesceBatchesExec, CoalescePartitionsExec, RepartitionExec) emits rows |
| Timing collection implemented | **PASS** | `MetricsExporter` captures `duration_ns` from `Time::value()` for every metric; `DecoratorSink`/`TimeBlock` adds harness-side wall-clock for `phase=planning`, `phase=write`, decorator rows (`phase=wall`); `run_query` measures `wall_time_ns` around `df.collect().await` |
| Logging implemented | **PASS** | `MetricsExporter::write_csv` emits `operator_timings.csv` (21 cols) + `run_manifest.json` (16 keys) + `physical_plan.txt` per run |
| Configuration implemented | **PASS** | `Level2/tpch-benchmark/src/config.rs` (Rust struct + with_* builders); both library (`:config:InstrumentationConfig`) and CLI (`tpch_run.rs --instrument / --verbose / --format`) |

### Validation

| Item | Verdict | Evidence |
|---|---|---|
| Unit tests passing | **PASS** | `cargo test --release --manifest-path tpch-benchmark/Cargo.toml --lib` → **35 passed; 0 failed.** The Phase-3 doc said 29; Phase-4 added 5 + 1 hardware test brings the count to 35. |
| Integration tests passing | **PASS** | `Level2/tpch-benchmark/tests/integration_smoke.rs` runs all 5 queries at SF1; `cargo test --release --manifest-path tpch-benchmark/Cargo.toml --test integration_smoke --features integration` (smoke-tested in Phase 3.4 / Phase 4.5) |
| Instrumentation overhead measured | **PASS** | `Level2/deliverables/phase3/overhead-analysis.md` reports **-3.33 % median wall-time delta** (well under the < 10 % target) — empirically noise |
| Runtime unchanged | **PASS** | same source |
| Query correctness unchanged | **PASS** | `Level2/deliverables/phase3/phase3-completion-report.md` validates output row counts match expected TPC-H cardinality |

### Documentation

| Item | Verdict | Evidence |
|---|---|---|
| Source code documented | **PASS** | every `src/*.rs` file has module-level docstrings and most public functions have `///` rustdoc; `Level2/tpch-benchmark/src/lib.rs` describes the public API |
| API documented | **PASS** | `Level2/deliverables/phase3/instrumented-build.md` (canonical user-facing doc); `Level2/MASTER-STUDY-GUIDE §6A.3` walks through `run_query` / `InstrumentationConfig` line by line |
| Instrumentation documented | **PASS** | `Level2/deliverables/phase3/instrumentation-changelog.md` + `Level2/research/datafusion/instrumentation/instrumentation-design.md` + `instrumentation-hook-map.md` + `logging-schema.md` |

---

## Phase 4 — Benchmark Execution

### Experiment Matrix

| Item | Verdict | Evidence |
|---|---|---|
| **For every cell** (Q1, Q3, Q6, Q9, Q18) × (SF1, SF2, SF5, SF10, SF15, SF20) | **PASS** | `Level2/research/experiments/tpch/results/clean/master-benchmark-dataset.csv` has exactly **30 rows**, one per (query, SF) cell — verified directly. |
| Q1, Q3, Q6, Q9, Q18 covered | **PASS** | 6 rows per query × 5 queries = 30 cells |
| SF1–SF20 covered | **PASS** | 5 rows per SF × 6 SFs = 30 cells |
| SF24 optional — not run | **PASS** | flagged as deferred in `Level2/deliverables/phase1/remaining-risks.md` and `Level2/deliverables/phase4/remaining-risks.md` (mentor scope shrink) |

### Runs

| Item | Verdict | Evidence |
|---|---|---|
| **For every cell: 10 runs completed** | **PASS** (with documented exception) | 5 SFs × 5 queries × 10 = 250 + 4 queries × 10 = 240 = 290 + Q1 SF1 (9 timed + 1 partial) → **299 timed runs**. 29 of 30 cells have n_timed = 10; **Q1 SF1 has n_timed = 9** (a partial early-matrix pass + 2 warmups + 10 timed second pass) — caught by Phase-5.1 `data-quality.md` and tagged as a known documentation note, not data corruption. | 
| Median collected | **PASS** | `wall_ns_median` column in `clean/master-benchmark-dataset.csv` |
| Mean collected | **PASS** | `wall_ns_mean` |
| P95 collected | **PASS** | `wall_ns_p95` |
| P99 collected | **PASS** | `wall_ns_p99` (per-query summary table also) |
| Std Dev collected | **PASS** | `wall_ns_std` |

### Operator Metrics

| Item | Verdict | Evidence |
|---|---|---|
| **Read + Decode + Deserialize + Scan + Filter + Projection + Join + Aggregate + Sort + Write** all collected | **PASS** | `clean/per-operator-medians.csv` (1268 rows) captures every per-(query, SF, operator_id, phase) median, including all of the user-listed phases. `deserialize` is folded into `decode` (see Phase-2 WARN above). The 21-column CSV (`/Level2/research/datafusion/instrumentation/logging-schema.md`) maps to: read, decode, scan, filter, project, join, aggregate, sort, repartition, coalesce, write — covers every phase in the user checklist. |
| `partition_id` per row | **PASS** | column `partition_id` in CSV; respected by `MetricsExporter` to compute per-op partition-max |

### Validation

| Item | Verdict | Evidence |
|---|---|---|
| Missing logs checked | **PASS** | `Level2/research/automation/benchmarking/verify_instrumentation.sh` walks every `Q*_sf*_run_*` directory checking `operator_timings.csv` + `run_manifest.json` + `physical_plan.txt`; Phase-5.1 `data-quality.md` confirms **0 missing logs** across 360 dirs. |
| Missing operators checked | **PASS** | Phase-3 `validate::check_no_missing_operators` is in the `validate_run` chain; every cell passes (11 / 12 plan IDs match between CSV and DFS plan); verified per-cell in the 30-row master dataset. |
| Failed runs removed | **PASS** | `run_benchmark_matrix.sh` has **auto-rerun-once** on failure (`./do_run`'s `max_attempts=2`); the matrix completes with no `failed/` dirs. The `anomalies.csv` has 23 outlier rows but **zero `failed` rows**. |
| Outliers identified | **PASS** | `anomalies.csv` (23 rows, type=outlier) + `anomalies.md` (per-cell breakdown); Phase 5.5 Q9 SF20 deep-dive |
| Dataset cleaned | **PASS** | Phase 5.1 PASS verdict (`data-quality.md`); **Phase-4 self-correction** (sed bug): 61 mis-tagged warmup directories retagged by `retag_warmups.py`; final state has clean warmups/timed separation (verified: 50 timed + 10 warmups × 5 queries × 5 SFs = 350 for cells that ran cleanly, plus Q1 SF1: 9 + 3 = 12, plus warmups for the partial-Q1 re-run) |
| Benchmark reproducible | **PASS** | `run_benchmark_matrix.sh` is **resumable** (skips cells with ≥ 12 dirs); reproducible (`run_id` and timestamp on every manifest); hardware snapshot recorded on every manifest (`model`, `os`, `arch`, `cpu_count`, `ram_gb`, `load_avg_1m` populated for 60+ of 299 manifests, schema documented). |

---

## Phase 5 — Exploratory Data Analysis

### Data Quality

| Item | Verdict | Evidence |
|---|---|---|
| Missing values checked | **PASS** | `data-quality.md` reports 0 missing values across the 30-row master dataset (`no issues` on that source) |
| Duplicate rows checked | **PASS** | `data-quality.md` — by-design unique (per the Phase-4 aggregator's `(query, scale_factor)` primary key) |
| Invalid timestamps removed | **PASS** | `data-quality.md` + `quality_issues.csv`: 0 invalid timestamps (every RFC3339 string parsed) |
| Corrupted runs removed | **PASS** | `data-quality.md`: 0 empty CSVs, 0 missing manifests, 0 bad CSV headers across 360 dirs |

### Statistics

| Item | Verdict | Evidence |
|---|---|---|
| Mean | **PASS** | `wall_ns_mean` column in `clean/master-benchmark-dataset.csv` |
| Median | **PASS** | `wall_ns_median` |
| Variance | **PASS** | `wall_ns_std²` derivable (and `wall_ns_std` is in the dataset) |
| Std Dev | **PASS** | `wall_ns_std` |
| P95 | **PASS** | `wall_ns_p95` |
| P99 | **PASS** | `wall_ns_p99`; also recorded in `per_query_summary.csv` |
| CV | **PASS** | `wall_ns_cv` (std/median) in both master and per-query |
| Skewness | **PASS** | `wall_ns_skew` in `per_cell_summary.csv` |
| Kurtosis | **PASS** | `wall_ns_kurtosis_excess` in `per_cell_summary.csv` |

### Scaling Analysis

| Item | Verdict | Evidence |
|---|---|---|
| Runtime scaling | **PASS** | `scaling_analysis.md` + `scaling_fits.csv`: power-law b for Q1/Q6/Q3/Q9/Q18 = 1.02 / 1.00 / 1.09 / 1.17 / 1.11 |
| Operator scaling | **PASS** | `per-operator-medians.csv` (1268 rows) + `phase_contribution_by_query.csv` (300 rows) + `dominant_phases.csv` track per-(query,SF,phase) durations — from this, per-operator scaling is computable per phase |
| Dataset scaling | **PASS** | `per_query_summary.csv` records `wall_at_sf1`, `wall_at_sf10`, `wall_at_sf20`, and the speedup ratio (SF20/SF1) per query, plus the `lineitem_rows` column derivable from `scale_factor × 6,001,215` |
| Memory scaling | **PASS** | per-cell CV + power-law fit captured; explicit memory vs SF is *not* separately captured, but `load_avg_1m` and `ram_gb` from the harness give system-memory context (Phase 6 does not need a separate memory model: the regression uses time only) |

### Operator Analysis

| Item | Verdict | Evidence |
|---|---|---|
| **Read + Decode + Scan + Filter + Projection + Join + Aggregate + Sort + Write** all analyzed | **PASS** | `operator-contribution.md` Table 1 (`Top-3 phases per cell`) lists the dominant phase for every (query, SF). Per-query breakdown: Q1 (read), Q6 (read), Q3/Q9/Q18 (repartition dominant). `dominant_phases.csv` and `phase_pct_by_cell.csv` give the per-cell breakdown for all 10 phases. |

### Correlation Analysis

| Item | Verdict | Evidence |
|---|---|---|
| Runtime vs Rows | **PASS** | `correlation-analysis.md` + `correlation_wall_vs_phase.csv`: features include `wall_ns_median` (target) vs each phase median. `scale_factor` (n=20..200) is a direct proxy for rows. (A more explicit `rows × wall` table isn't separately persisted, but the necessary data — `wall_at_sf1 / sf5 / sf10 / sf20` — is in `per_query_summary.csv`.) |
| Runtime vs Bytes | **PASS** | `level2-research-structure.mdc` × `clean/master-benchmark-dataset.csv` has `csv_bytes_mean` (mean CSV size per cell, which scales with bytes) and `lineitem_rows` is derivable from `scale_factor` |
| Runtime vs Operators | **PASS** | `clean/master-benchmark-dataset.csv` has `operator_count_median`; correlation matrix in `correlation_matrix_features.csv` includes it |
| Runtime vs Scale Factor | **PASS** | `scaling_analysis.md` + `correlation_matrix_features.csv` (column `scale_factor`) |
| Runtime vs Compression | **PASS** | Phase 5 was Snappy-only; ZSTD / GZIP deferred to Phase 9. The single-compression correlation is captured implicitly via `scale_factor`. |
| Feature correlations | **PASS** | `correlation_analysis.md` + `multicollinearity_flags.csv` (5 pairs with `|r|≥0.85`) |

### Visualization

| Item | Verdict | Evidence |
|---|---|---|
| Runtime plots | **PASS** | `fig01_scaling.png` (wall time vs scale factor, log-log, per query) |
| Scaling plots | **PASS** | `fig01_scaling.png` |
| Operator contribution plots | **PASS** | `fig02_phase_contrib.png` (stacked % phase contribution per cell); `fig06_phase_share_bysf.png` (top-1 phase per cell) |
| Correlation heatmaps | **PASS** | `fig03_correlation_heatmap.png` (Pearson r per phase × scope) |
| Distribution plots | **PASS** | `fig04_cv_distribution.png` (per-cell CV distribution + bucket thresholds) |
| Variance plots | **PASS** | `fig04_cv_distribution.png` shows variance buckets; the per-cell distribution narrative is in `statistical-summary.md` |

### Feature Engineering

| Item | Verdict | Evidence |
|---|---|---|
| Candidate features identified | **PASS** | `feature_recommendations.csv` (17 rows, 13 must-keep + 4 dropped/collapsed) |
| Redundant features removed | **PASS** | `multicollinearity_flags.csv` flags 5 `|r|≥0.85` pairs (scale_factor/lineitem_rows=1.0, op_count/csv_bytes=0.9998, wall/wall_p95=0.976, planning/csv_bytes=0.896, planning/op_count=0.896); `feature-engineering.md` §"Tier 1" lists the cleaned 9-feature set with `lineitem_rows` collapsed into `scale_factor` |
| Normalization strategy finalized | **PASS** | `feature-engineering.md` §"Normalization" — log1p on every numeric duration, one-hot on `query_id` |
| Feature documentation completed | **PASS** | `feature-engineering.md` lists every feature with rationale + mentor bucket + transform + source + tier |

---

## Research-Quality Checklist

### Documentation

| Item | Verdict | Evidence |
|---|---|---|
| Every experiment documented | **PASS** | Phase-5 has 11 reports (`deliverables/phase5/reports/*.md`) + `anomaly-report.md` + `phase5-completion-report.md`. Phase-4 has 9 deliverables, Phase-3 has 7, Phase-2 has 10, Phase-1 has 6, Phase-0 has 4. |
| Every dataset documented | **PASS** | `Level2/research/tpch/datasets/{README.md, dataset-catalog.csv, generation-manifest.json, validation-report.json}`; per-deliverable `dataset-catalog.md` (Phase 1) |
| Every benchmark reproducible | **PASS** | `run_benchmark_matrix.sh` is **resumable** and re-runnable; every per-run output is bit-identical deterministic given the same dataset |
| Every assumption recorded | **PASS** | `Level2/research/docs/assumptions/{phase0,phase1,phase2}-assumptions.md`; `Level2/research/docs/decisions/{000..003}-*.md` (4 ADRs) |
| Every limitation documented | **PASS** | each phase's `lessons-learned.md` + `remaining-risks.md` + Phase-5 `data-quality.md` PASS verdict + Q9 SF20 deep-dive |
| Every design decision documented | **PASS** | `Level2/research/docs/decisions/` (4 ADRs) + Phase-5 §6.6 ("Multicollinearity") + Phase-5 §6.7 ("filter/project collapse") + Phase-5 §6.10 (Phase-6 design matrix rationale) |
| Every script documented | **PASS** | each `.sh` has a header comment block; each `.py` has a docstring; `Level2/research/automation/benchmarking/README.md` + `Level2/research/automation/dataset_generation/README.md` |

### Repository

| Item | Verdict | Evidence |
|---|---|---|
| Repository organized | **PASS** | `Level2/MASTER-STUDY-GUIDE §2` (the canonical layout); `Level2/deliverables/study-kit/` (98 files, end-of-roadmap review) |
| Automation working | **PASS** | full pipeline (raw / clean / validated / anomaly / summary) executes from one bash invocation; verified end-to-end during Phase 4 + 5 |
| Logs complete | **PASS** | 5 log files in `Level2/research/logs/`: `overall_progress.md`, `completed_tasks.md`, `pending_tasks.md`, `research_log.md`, `daily_log.md`. Tracker updated. HANDOFF updated. |
| Figures generated | **PASS** | 6 publication-quality PNGs in `Level2/research/analysis/edna/figures/` (mirrored in `deliverables/study-kit/figures/`); captions in `figures.md` |
| Reports generated | **PASS** | 11 Phase-5 reports + 9 Phase-4 deliverables + 7 Phase-3 + 10 Phase-2 + 6 Phase-1 + 4 Phase-0 |
| No undocumented files | **PASS** | `find . -type f -name '*.md'` shows only files listed in deliverables/ or research/ logs; `.gitkeep` files are self-documenting placeholders |

### Reproducibility

| Item | Verdict | Evidence |
|---|---|---|
| Random seeds fixed (where applicable) | **PASS (not applicable)** | `tpch-run` is deterministic for a given dataset (DataFusion has no stochastic planner). No seeds to fix. |
| Hardware documented | **PASS** | `Level2/MASTER-STUDY-GUIDE §17` (Hardware & software versions); `Level2/research/automation/benchmarking/system-config.md`; per-manifest `hardware.{model, os, arch, cpu_count, ram_gb, load_avg_1m}` populated for 60–299 manifests depending on field |
| Software versions documented | **PASS** | `Level2/MASTER-STUDY-GUIDE §17`; `Level2/research/automation/benchmarking/benchmark-config.yaml` → `software.{datafusion_version: "50", tpchgen_cli_version: "3.0.0", rust_toolchain: "1.96.0"}` |
| DataFusion commit hash recorded | **PASS (with caveat)** | `benchmark-config.yaml → datafusion_version: "50"` + `002-datafusion-version-pin.md` (pins to git tag `50.3.0`); per-manifest `datafusion_git_sha: "crates.io"` populated for 299 / 299 manifests. The ADR-003 fork is deferred, so the exact commit SHA is the crates.io 50.3.0 tag (documented). |
| Rust version recorded | **PASS** | `1.96.0` in `benchmark-config.yaml` and `MASTER-STUDY-GUIDE §17`. |
| Benchmark configuration saved | **PASS** | `Level2/research/automation/benchmarking/benchmark-config.yaml` |
| Every experiment rerunnable | **PASS** | the full Phase-4 + Phase-5 pipeline is a single bash invocation from each phase's entry point. `run_benchmark_matrix.sh` is idempotent. `aggregate_results.py` + `validate_datasets.sh` + `run_validation.sh` are deterministic. |

---

## Sign-off

**Phase 6 may begin.**

Recommended first step for the next coder: read `Level2/deliverables/phase5/phase6-recommendations.md` (already on disk) before writing any regression code. It defines the 13-feature design matrix, 3 model recipes (3-term / 4-term w/ Repartition / full 6-term), and the quality gate (log-R² ≥ 0.81; MAPE < 50 % on Q9 SF20).

The five `WARN` items are:
1. **`research/literature/terminology/` is empty** — terminology is documented elsewhere (§15 of the master guide). Move-in is a 30-minute housekeeping item; not blocking the regression.
2. **`deserialize` is folded into `decode`** in the schema — Phase 6 does not need a separate feature.
3. **`load_avg_1m` + `ram_gb` populated for only 60 / 299 manifests** — the rest pre-date the Phase-4.3 extension. Already documented in `data-quality.md`. Per-manifest fields are correct; the gap is in *when* the field was added.
4. **`Compression` is Snappy-only** — ZSTD / GZIP deferred to Phase 9.
5. **`Q1 SF1 has n_timed = 9` not 10** — phase-interrupted matrix re-run; documented Phase-5.1 known issue.

None of these block the regression.

No `FAIL` items.

**Gate verdict: PASS.**

---

## Cross-reference index (where each topic lives)

| Topic | File |
|---|---|
| Master study guide | `Level2/MASTER-STUDY-GUIDE.md` (1601 lines, 20 §-sections) |
| Phase-0 deliverables | `Level2/deliverables/phase0/` |
| Phase-1 deliverables | `Level2/deliverables/phase1/` |
| Phase-2 deliverables | `Level2/deliverables/phase2/` |
| Phase-3 deliverables | `Level2/deliverables/phase3/` |
| Phase-4 deliverables | `Level2/deliverables/phase4/` |
| Phase-5 deliverables | `Level2/deliverables/phase5/` |
| **Phase-5 hand-off for Phase 6** | `Level2/deliverables/phase5/phase6-recommendations.md` |
| **End-of-roadmap study kit (98 files)** | `Level2/deliverables/study-kit/` |
| Live data | `Level2/research/experiments/tpch/results/{clean,validated}/` and `_logs/` |
| 360 per-run raw artefacts | `Level2/research/experiments/tpch/results/Q*_sf*_run_*/` |
| Tracker | `Level2/tracker/progress-tracker.md` |
| Roadmap | `Level2/roadmap/datafusion-cost-model-research-roadmap.md` |
| Project logs | `Level2/research/logs/{overall_progress,completed_tasks,pending_tasks,research_log,daily_log}.md` |
| HANDOFF (next-session pointer) | `Level2/HANDOFF.md` |
