# DataFusion Cost Model Research Roadmap

**Horizon:** ~8–10 weeks (compressible or expandable)

**Final goal:** Develop a lightweight analytical cost model capable of accurately predicting **Apache DataFusion** query execution time using operator-level metrics collected through instrumentation, validated using the **TPC-H benchmark**.

---

## Phase 0 — Literature Review & Experiment Design (Week 1)

### Goal

Understand existing work before writing code.

### Tasks

#### 1. Read the cited OREC paper thoroughly

Extract:

* overall methodology
* evaluation setup
* benchmark configuration
* hardware assumptions
* regression methodology
* features used
* limitations

**Deliverable:** A 3–5 page research summary.

#### 2. Find the representative queries

Locate:

* Which paper defines them
* Why these queries were selected
* Which TPC-H queries they correspond to

Document for every representative query:

* SQL
* purpose
* operators used

Example columns: Query | Purpose | Scan | Filter | Join | Hash Aggregate | Sort

#### 3. Study TPC-H

Understand schema, tables, relationships, scale factors, query semantics.

Tables: LineItem, Orders, Customer, Supplier, Nation, Region, Part, PartSupp.

**Deliverable:** Complete TPC-H notes.

#### 4. Study DataFusion execution pipeline

```
Logical Plan → Optimizer → Physical Plan → ExecutionPlan → Operators → Metrics
```

Learn: ExecutionPlan, RecordBatch, MetricsSet, BaselineMetrics, operator execution.

**Deliverable:** Architecture notes.

### Phase 0 deliverables

* Representative query list
* OREC summary
* DataFusion architecture notes

---

## Phase 1 — Benchmark Infrastructure (Week 2)

### Goal

Create reproducible benchmark datasets.

### Tasks

* Install [tpchgen-rs](https://github.com/clflushopt/tpchgen-rs)
* Generate datasets at SF1, SF2, SF5, SF10, SF15, SF20 (optional SF24)
* For each scale factor: Parquet, Snappy compressed
* Record per dataset: rows, columns, Parquet size, row groups, compression, generation time

**Deliverable:** Benchmark dataset repository / catalog.

---

## Phase 2 — Understand DataFusion Metrics (Week 3)

### Goal

Understand existing metrics before modifying DataFusion.

Study MetricsSet, BaselineMetrics, ExecutionPlan, RecordBatchStream. Document current timing, counters, operator metrics.

**Deliverable:** Instrumentation design document.

---

## Phase 3 — Instrument DataFusion (Week 4)

### Goal

Collect operator-level timing.

Add timestamps: Read, Decode, Scan, Filter, Projection, Join, Aggregate, Sort, Write (start/end each).

Output CSV/JSON/log per query. Verify sums match end-to-end runtime.

**Deliverable:** Instrumented DataFusion build.

---

## Phase 4 — Execute Representative Queries (Week 5)

### Goal

Collect high-quality benchmark data.

Run 5 representative queries × SF1, SF2, SF5, SF10, SF15, SF20. Ten runs each. Collect median, P95, std dev, operator timings.

**Deliverable:** Master benchmark dataset.

---

## Phase 5 — Exploratory Data Analysis (Week 6)

### Goal

Understand the data.

Visualize runtime vs scale factor, decode vs size, read vs size, operator contribution, compression. Study variance, outliers, correlations.

**Deliverable:** EDA notebook.

---

## Phase 6 — First Cost Model (Week 7)

### Goal

Build simplest possible regression.

Start with: `Runtime = Read × Processing × Write`. Train linear regression. Evaluate R², RMSE, MAPE, residual plots.

**Deliverable:** Baseline cost model.

---

## Phase 7 — Improve Model (Week 8)

### Goal

Increase complexity only if needed.

Potential features: operator type, compression, row/column count, operator count, join/aggregation count, sort presence, predicate count, estimated cardinality.

Compare: linear, ridge, lasso, polynomial (optional).

**Deliverable:** Improved cost model.

---

## Phase 8 — Validation (Week 9)

### Goal

Validate model quality.

Compare prediction vs actual. Metrics: R², RMSE, MAPE, residual distribution, worst-case error. Compare instrumented model vs Level 1 synthetic end-to-end model.

**Deliverable:** Validation report.

---

## Phase 9 — Optimization Experiments (Week 10)

### Goal

Understand optimization opportunities.

Investigate compression, bottlenecks, row group count, parallelism, memory, scaling. Optional: multi-threaded execution.

**Deliverable:** Optimization recommendations.

---

## Phase 10 — Final Research Report

### Goal

Produce publishable research.

Sections: introduction, motivation, related work, methodology, TPC-H benchmark, instrumentation, experimental setup, results, regression model, validation, limitations, future work. Figures: latency plots, coefficient tables, prediction vs actual, residuals.

**Deliverable:** Final paper/report.

---

## Parallel tasks (ongoing)

* **Documentation:** research log, hardware/software versions, DataFusion commit hashes, instrumentation changelog
* **Experiment automation:** dataset gen, benchmark runs, metric extraction, plotting
* **Version control:** branches for instrumentation, tagged milestones, reproducible configs
* **Reproducibility:** fixed seeds, system config recorded, rerunnable experiments

---

## Milestone timeline

| Week | Milestone | Deliverable |
| ---- | --------- | ----------- |
| 1 | Literature review | OREC summary, representative queries, DataFusion architecture notes |
| 2 | Benchmark setup | TPC-H datasets (SF1–SF24), dataset catalog |
| 3 | Metrics study | Instrumentation design document |
| 4 | Instrumentation | Instrumented DataFusion with operator-level timings |
| 5 | Benchmark execution | Complete benchmark dataset across representative queries |
| 6 | Data analysis | Exploratory analysis notebook and performance insights |
| 7 | Baseline model | Simple regression model with evaluation metrics |
| 8 | Model refinement | Enhanced regression model with additional features |
| 9 | Validation | Prediction accuracy report and comparison with synthetic model |
| 10 | Finalization | Research report, visualizations, and future work plan |

---

## Research workflow (mentor-aligned)

Understand the literature → build reproducible infrastructure → collect trustworthy measurements → model → validate → analyze → document.
