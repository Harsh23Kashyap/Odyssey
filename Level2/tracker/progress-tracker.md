# Level 2 — Progress Tracker

**Project:** DataFusion runtime cost model (TPC-H + instrumentation)

**Started:** July 2026

**Legend:** `[ ]` not started · `[~]` in progress · `[x]` done · `[-]` skipped/deferred

**Last updated:** _fill in when you complete a step_

---

## How to use this tracker

1. Mark the smallest unit you finished (sub-step), then roll up to parent steps.
2. Add a one-line note + date under any `[x]` item when useful.
3. Do not start Phase 0 tasks until you explicitly pick them up—this file is the source of truth for what remains.

---

## Summary dashboard

| Phase | Week | Milestone | Status | Deliverable path |
| ----- | ---- | --------- | ------ | ---------------- |
| 0 | 1 | Literature & design | `[ ]` | `Level2/deliverables/phase0/` |
| 1 | 2 | TPC-H datasets | `[ ]` | `Level2/deliverables/phase1/` |
| 2 | 3 | Metrics study | `[ ]` | `Level2/deliverables/phase2/` |
| 3 | 4 | Instrumentation | `[ ]` | `Level2/deliverables/phase3/` |
| 4 | 5 | Benchmark runs | `[ ]` | `Level2/deliverables/phase4/` |
| 5 | 6 | EDA | `[ ]` | `Level2/deliverables/phase5/` |
| 6 | 7 | Baseline model | `[ ]` | `Level2/deliverables/phase6/` |
| 7 | 8 | Improved model | `[ ]` | `Level2/deliverables/phase7/` |
| 8 | 9 | Validation | `[ ]` | `Level2/deliverables/phase8/` |
| 9 | 10 | Optimization | `[ ]` | `Level2/deliverables/phase9/` |
| 10 | 10+ | Final report | `[ ]` | `Level2/deliverables/phase10/` |

---

## Phase 0 — Literature Review & Experiment Design (Week 1)

**Deliverables folder:** `Level2/deliverables/phase0/`

### 0.1 OREC paper review

- [ ] Locate and download the cited OREC paper
- [ ] First read-through (skim structure)
- [ ] Second read-through (methodology focus)
- [ ] Extract: overall methodology
- [ ] Extract: evaluation setup
- [ ] Extract: benchmark configuration
- [ ] Extract: hardware assumptions
- [ ] Extract: regression methodology
- [ ] Extract: features used in model
- [ ] Extract: limitations and threats to validity
- [ ] Write 3–5 page research summary → `orec-research-summary.md`
- [ ] Mentor review / self-review pass on summary

### 0.2 Representative queries

- [ ] Identify which paper defines the five representative queries
- [ ] Document why those queries were selected
- [ ] Map each to TPC-H query ID(s)
- [ ] For query 1: capture SQL, purpose, operators table row
- [ ] For query 2: capture SQL, purpose, operators table row
- [ ] For query 3: capture SQL, purpose, operators table row
- [ ] For query 4: capture SQL, purpose, operators table row
- [ ] For query 5: capture SQL, purpose, operators table row
- [ ] Publish representative query list → `representative-queries.md`

### 0.3 TPC-H study

- [ ] Read TPC-H specification overview
- [ ] Document schema (all 8 tables)
- [ ] Document table relationships (FK diagram or prose)
- [ ] Document scale factors (SF1, SF10, etc.)
- [ ] Notes: `lineitem`
- [ ] Notes: `orders`
- [ ] Notes: `customer`
- [ ] Notes: `supplier`
- [ ] Notes: `nation`
- [ ] Notes: `region`
- [ ] Notes: `part`
- [ ] Notes: `partsupp`
- [ ] Complete TPC-H notes → `tpch-notes.md`

### 0.4 DataFusion execution pipeline

- [ ] Read: Logical plan → optimizer → physical plan flow
- [ ] Read: `ExecutionPlan` trait and operator types
- [ ] Read: `RecordBatch` / `RecordBatchStream`
- [ ] Read: `MetricsSet` / `BaselineMetrics`
- [ ] Document where execution time is recorded today
- [ ] Architecture notes → `datafusion-architecture-notes.md`

### Phase 0 exit checklist

- [ ] All four deliverable files exist under `phase0/`
- [ ] Representative query list approved (self or mentor)
- [ ] Ready to start Phase 1 dataset generation

---

## Phase 1 — Benchmark Infrastructure (Week 2)

**Deliverables folder:** `Level2/deliverables/phase1/`

### 1.1 tpchgen-rs setup

- [ ] Clone / vendor `tpchgen-rs` decision recorded
- [ ] Install / build tpchgen-rs successfully
- [ ] Smoke test: generate SF1 sample
- [ ] Document install steps → `tpchgen-setup.md`

### 1.2 Dataset generation

- [ ] SF1 Parquet (Snappy)
- [ ] SF2 Parquet (Snappy)
- [ ] SF5 Parquet (Snappy)
- [ ] SF10 Parquet (Snappy)
- [ ] SF15 Parquet (Snappy)
- [ ] SF20 Parquet (Snappy)
- [ ] SF24 Parquet (Snappy) — optional

### 1.3 Dataset catalog

For **each** scale factor, record in `dataset-catalog.csv` (or `.md`):

- [ ] Rows per table (or aggregate)
- [ ] Column counts
- [ ] On-disk Parquet size
- [ ] Row group count / size policy
- [ ] Compression codec
- [ ] Generation wall time
- [ ] Storage path on disk

### Phase 1 exit checklist

- [ ] All target SFs generated without swap thrashing (≤24 GB RAM)
- [ ] `dataset-catalog` complete
- [ ] Reproducible gen command documented

---

## Phase 2 — Understand DataFusion Metrics (Week 3)

**Deliverables folder:** `Level2/deliverables/phase2/`

### 2.1 Code exploration

- [ ] Find where DataFusion records execution time
- [ ] Map `MetricsSet` usage across scan/filter/join/sort
- [ ] Map `BaselineMetrics` fields relevant to latency
- [ ] Trace one query end-to-end in debugger or logs
- [ ] List existing counters (not yet custom instrumentation)

### 2.2 Design document

- [ ] Define timestamp boundaries (read/decode/scan/…/write)
- [ ] Choose output format (CSV vs JSON vs structured log)
- [ ] Define schema for per-query metric export
- [ ] Define verification: component sum ≈ end-to-end
- [ ] Instrumentation design → `instrumentation-design.md`

### Phase 2 exit checklist

- [ ] Design reviewed before any DataFusion fork/patch
- [ ] Open questions list empty or explicitly deferred

---

## Phase 3 — Instrument DataFusion (Week 4)

**Deliverables folder:** `Level2/deliverables/phase3/`

### 3.1 Implementation

- [ ] Read Start / Read End
- [ ] Decode Start / Decode End
- [ ] Scan Start / Scan End
- [ ] Filter Start / Filter End
- [ ] Projection Start / Projection End
- [ ] Join Start / Join End
- [ ] Aggregate Start / Aggregate End
- [ ] Sort Start / Sort End
- [ ] Write Start / Write End
- [ ] Export path: CSV or JSON per query run
- [ ] Record DataFusion commit hash in `instrumentation-changelog.md`

### 3.2 Verification

- [ ] Single-query smoke: components sum to total within tolerance
- [ ] Document tolerance and known gaps
- [ ] Build instructions → `instrumented-build.md`

### Phase 3 exit checklist

- [ ] Instrumented binary builds and runs representative query 1
- [ ] Verification note signed off

---

## Phase 4 — Execute Representative Queries (Week 5)

**Deliverables folder:** `Level2/deliverables/phase4/`

### 4.1 Benchmark matrix

For each **query × scale factor** cell:

| | SF1 | SF2 | SF5 | SF10 | SF15 | SF20 |
|---|:---:|:---:|:---:|:----:|:----:|:----:|
| Q1 | `[ ]` | `[ ]` | `[ ]` | `[ ]` | `[ ]` | `[ ]` |
| Q2 | `[ ]` | `[ ]` | `[ ]` | `[ ]` | `[ ]` | `[ ]` |
| Q3 | `[ ]` | `[ ]` | `[ ]` | `[ ]` | `[ ]` | `[ ]` |
| Q4 | `[ ]` | `[ ]` | `[ ]` | `[ ]` | `[ ]` | `[ ]` |
| Q5 | `[ ]` | `[ ]` | `[ ]` | `[ ]` | `[ ]` | `[ ]` |

Per cell (when running):

- [ ] 10 iterations executed (single-threaded)
- [ ] Median end-to-end latency recorded
- [ ] P95 end-to-end latency recorded
- [ ] Std dev recorded
- [ ] Operator-level timings exported

### 4.2 Master dataset

- [ ] Combine runs into `master-benchmark-dataset.csv`
- [ ] Run manifest / config YAML archived
- [ ] Hardware snapshot recorded (CPU, RAM, OS, disk)

### Phase 4 exit checklist

- [ ] Full matrix complete or gaps documented with reason
- [ ] Master dataset validated (no missing runs)

---

## Phase 5 — Exploratory Data Analysis (Week 6)

**Deliverables folder:** `Level2/deliverables/phase5/`

- [ ] Notebook created → `eda.ipynb` (or equivalent)
- [ ] Plot: runtime vs scale factor
- [ ] Plot: decode vs dataset size
- [ ] Plot: read vs dataset size
- [ ] Plot: operator contribution breakdown
- [ ] Plot: compression impact (if varied)
- [ ] Analysis: variance and outliers
- [ ] Analysis: correlation matrix
- [ ] Answer: does runtime stay linear with SF?
- [ ] Answer: which operator dominates?
- [ ] Answer: how important is decode?
- [ ] Answer: does compression matter?
- [ ] EDA summary paragraph for mentor

---

## Phase 6 — First Cost Model (Week 7)

**Deliverables folder:** `Level2/deliverables/phase6/`

- [ ] Define features: Read, Processing, Write (3 coefficients)
- [ ] Train/test split documented
- [ ] Fit linear regression
- [ ] Compute R²
- [ ] Compute RMSE
- [ ] Compute MAPE
- [ ] Residual plots generated
- [ ] Baseline model artifact saved (coefficients JSON)
- [ ] Short model report → `baseline-cost-model.md`

---

## Phase 7 — Improve Model (Week 8)

**Deliverables folder:** `Level2/deliverables/phase7/`

- [ ] Decide if Phase 6 error is acceptable; if not, proceed
- [ ] Feature candidates evaluated one at a time (or ablation table)
- [ ] Compare: linear vs ridge vs lasso
- [ ] Optional: polynomial features tested
- [ ] Select final feature set (smallest that explains variance)
- [ ] Improved model artifact + report → `improved-cost-model.md`

---

## Phase 8 — Validation (Week 9)

**Deliverables folder:** `Level2/deliverables/phase8/`

- [ ] Holdout evaluation on TPC-H runs
- [ ] R² / RMSE / MAPE on holdout
- [ ] Residual distribution plot
- [ ] Worst-case error cases documented
- [ ] Load Level 1 synthetic model predictions for comparison
- [ ] Trend comparison: instrumented vs end-to-end synthetic model
- [ ] Validation report → `validation-report.md`

---

## Phase 9 — Optimization Experiments (Week 10)

**Deliverables folder:** `Level2/deliverables/phase9/`

- [ ] Compression experiment (if not done earlier)
- [ ] Operator bottleneck summary
- [ ] Row group count sweep (optional)
- [ ] Parallelism experiment (optional)
- [ ] Memory / scaling notes
- [ ] Recommendations → `optimization-recommendations.md`

---

## Phase 10 — Final Research Report

**Deliverables folder:** `Level2/deliverables/phase10/`

- [ ] Introduction
- [ ] Motivation
- [ ] Related work (OREC + TPC-H literature)
- [ ] Methodology
- [ ] TPC-H benchmark setup
- [ ] Instrumentation description
- [ ] Experimental setup
- [ ] Results
- [ ] Regression model section
- [ ] Validation
- [ ] Limitations
- [ ] Future work
- [ ] All figures exported (latency, coefficients, pred vs actual, residuals)
- [ ] Final PDF/HTML → `final-research-report.pdf`

---

## Parallel workstreams (check weekly)

### Documentation

- [ ] Research log file created → `Level2/research-log.md`
- [ ] Hardware specs documented once
- [ ] Software versions pinned (Rust, DataFusion, tpchgen-rs)
- [ ] Instrumentation changelog maintained

### Experiment automation

- [ ] Dataset generation script
- [ ] Benchmark runner script (10 iterations, median/P95)
- [ ] Metric extraction → CSV pipeline
- [ ] Plot/report automation

### Version control

- [ ] Branch strategy documented (e.g. `level2/instrumentation`)
- [ ] First milestone tag after Phase 3
- [ ] Benchmark config checked into repo

### Reproducibility

- [ ] Random seeds fixed where applicable
- [ ] `system-config.md` (CPU, RAM, OS, disk)
- [ ] One documented “replay” command from raw data to report

---

## Session log (optional)

| Date | What was completed | Tracker IDs | Notes |
| ---- | ------------------- | ----------- | ----- |
| | | | |

---

## References

* Meeting notes: `Level2/meeting-notes/2026-07-datafusion-cost-model-experiment-review.md`
* Full roadmap: `Level2/roadmap/datafusion-cost-model-research-roadmap.md`
* Level 1 baseline (synthetic 704 pairs): `Level1/docs/output/reports/`
