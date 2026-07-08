# DataFusion Cost Model Research Roadmap

**Horizon:** ~8–10 weeks (compressible or expandable)
**Status:** Phases 0, 1, 2, 3, 4, 5, 6 ✅ **complete** · Phase 7 ⏳ **next, not started** · Phases 8–10 ⏳ pending
**Last updated:** 2026-07-06 (Phase 6 complete; cost model A_3term_mentor at `Level2/research/models/regression/`)

**Final goal:** Develop a lightweight analytical cost model capable of accurately predicting **Apache DataFusion** query execution time using operator-level metrics collected through instrumentation, validated using the **TPC-H benchmark**.

> **End-of-roadmap study aid:** for the consolidated Phases 0–5 review, see `Level2/deliverables/study-kit/` (98 files; now also includes a Phase 6 mirror in `study-kit/phase6/`). Begin with `key_knowledge_summary.md` (1-page distillation). Master study guide §18 also references it.

---

## Phase 0 — Literature Review & Experiment Design (Week 1) ✅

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

**Confirmed (2026-07-03):** **Q1, Q6, Q3, Q9, Q18** — see [`Level2/deliverables/phase0/representative-queries.md`](../deliverables/phase0/representative-queries.md). Source: Boncz et al. 2013 (*TPC-H Analyzed*), cited as Odyssey ref. [17].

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

## Phase 1 — Benchmark Infrastructure (Week 2) ✅

### Goal

Create reproducible benchmark datasets.

### Tasks

* Install [tpchgen-rs](https://github.com/clflushopt/tpchgen-rs)
* Generate datasets at SF1, SF2, SF5, SF10, SF15, SF20 (optional SF24)
* For each scale factor: Parquet, Snappy compressed
* Record per dataset: rows, columns, Parquet size, row groups, compression, generation time

**Deliverable:** Benchmark dataset repository / catalog.

---

## Phase 2 — Understand DataFusion Metrics (Week 3) ✅

### Goal

Understand existing metrics before modifying DataFusion.

Study MetricsSet, BaselineMetrics, ExecutionPlan, RecordBatchStream. Document current timing, counters, operator metrics.

**Deliverable:** Instrumentation design document.

---

## Phase 3 — Instrument DataFusion (Week 4) ✅

### Goal

Collect operator-level timing.

Add timestamps: Read, Decode, Scan, Filter, Projection, Join, Aggregate, Sort, Write (start/end each).

Output CSV/JSON/log per query. Verify sums match end-to-end runtime.

**Deliverable:** Instrumented DataFusion build.

---

## Phase 4 — Execute Representative Queries (Week 5) ✅

### Goal

Collect high-quality benchmark data.

Run 5 representative queries × SF1, SF2, SF5, SF10, SF15, SF20. Ten runs each. Collect median, P95, std dev, operator timings.

**Deliverable:** Master benchmark dataset.

---

## Phase 5 — Exploratory Data Analysis (Week 6) ✅

### Goal

Understand the data.

> **Phase 5 self-discovered bug:** the matrix executor's `sed` regex silently failed warmup-renaming on zsh's BSD sed. Fixed via `retag_warmups.py` (61 mis-tagged directories retagged). Documented in `deliverables/phase5/lessons-learned.md`.

> **Phase 5 top finding:** Repartition dominates join-heavy queries (Pearson r = 0.80 with wall; +267 % mean drift on Q9 SF20 outliers; Q9 b = 1.173 power-law exponent). Phase 6 must include a Repartition term.

Visualize runtime vs scale factor, decode vs size, read vs size, operator contribution, compression. Study variance, outliers, correlations.

**Deliverable:** EDA notebook.

---

## Phase 6 — First Cost Model (Week 7) ✅ **complete**

### Goal (delivered)

Build simplest possible regression.

Start with the **mentor 3-term form** `Runtime ≈ β_read · T_read + β_proc · T_processing + β_write · T_write`, then add a **Repartition term** (4-coefficient form) per Phase-5 finding that Repartition dominates join-heavy queries. Train linear regression on log1p. Evaluate R², RMSE, MAPE, residual plots.

**What Phase 6 actually delivered** (2026-07-06):
- **Primary model: A_3term_mentor** — `log1p(wall) = 0.39 + 0.99·log1p(read) − 0.006·log1p(processing_sum)`.
- LOOQ CV: log-R² = 0.989 ± 0.011, MAPE = 9.9 ± 6.1 %. Q1 holdout: log-R² = 0.994, MAPE = 6.6 %. All 30 cells within Phase-5's < 50 % MAPE hard constraint.
- **13 Python 3.11 scripts** at `Level2/research/models/regression/code/` (`build_dataset.py` + `01..10_cost_equation.py` + `train.py` + `infer.py` + `validation_protocol.py`).
- **Modelling dataset** at `Level2/research/models/regression/data/modeling_dataset.csv` (30 rows × 19 cols). Per-cell per-phase medians computed from per-run CSVs (the `per-operator-medians.csv` table is across-SF; Phase-6 `build_dataset.py` does the right thing).
- **20 mentor deliverables** at `Level2/deliverables/phase6/` + mirror in `Level2/deliverables/study-kit/phase6/`.
- **Important caveat** (documented in `cost-equation.md`): `log_read` and `log_processing_sum` are correlated at r = 0.81. β_read is robust; β_proc is biased toward zero. For cost attribution, use a 1-feature `log_wall ~ log_read` baseline.
- **Why not 4-term / 6-term / Lasso / Ridge?** All 4 alternatives overfit on 30 cells (LOOQ log-R² = -2 to -74 on Q1 / Q6 holdouts because those queries have `log_repartition` = 0 and the model can't extrapolate). The 3-term form's `processing_sum` smooths this sparsity. Phase 7 should augment the sample to 60+ cells before re-fitting the regularised variants.

**Deliverables:** `Level2/deliverables/phase6/` (20 files including `cost-equation.md`, `model-comparison.md`, `REPRODUCIBILITY.md`, `lessons-learned.md`, `phase7-validation-roadmap.md`, etc.) + `Level2/deliverables/study-kit/phase6/` (mirror).

---

## Phase 7 — Improve Model (Week 8) ⏳ **next**

### Goal

Validate the Phase 6 cost model (Model A_3term_mentor) and improve it where the data permits.

**Phase 6 hand-off caveats** (carried into Phase 7):
- 30 cells is the limiting factor; the regularised variants (Lasso, Ridge, 4-term, 6-term) all overfit on 30 cells because Q1 / Q6 holdouts have `log_repartition` = 0 and the model can't extrapolate.
- Augment the sample to 60+ cells before re-fitting.
- Use sample-weighted fit (1 / CV²) to downweight Q9 SF20 + Q18 SF15 (the two highest-CV cells).
- Try mixed-effects with `query_id` as a group random effect (via `statsmodels.formula.api.mixedlm`).
- Compare per-query regression R²s to global R²; if per-query wins, the global model is missing query-specific structure.

**Inputs from Phase 6** (do not re-derive):
- Primary model A_3term_mentor at `Level2/research/models/regression/code/01_baseline_3term.py` (or rerun with `--hold-out Q9`).
- Comparison table at `tables/06_model_comparison.csv`.
- Phase 7 roadmap at `Level2/research/models/regression/reports/12_phase7_validation_roadmap.md`.

**Deliverable:** Validation report (`deliverables/phase7/validation-report.md`).

---

## Phase 8 — Validation (Week 9) ⏳ pending

### Goal

Validate model quality.

Compare prediction vs actual. Metrics: R², RMSE, MAPE, residual distribution, worst-case error. Compare instrumented model vs Level 1 synthetic end-to-end model (target: log-R² ≥ 0.81).

**Phase-5 specific checks:** Q9 SF20 is the worst-case cell (CV = 0.216). The validation must report MAPE specifically on Q9 SF20; the Q9 SF20 case-study markdown is the precedent set in `deliverables/phase5/q9-sf20-deepdive.md`.

**Deliverable:** Validation report.

---

## Phase 9 — Optimization Experiments (Week 10) ⏳ pending

### Goal

Understand optimization opportunities.

Investigate compression variants (Snappy → ZSTD / GZIP), bottlenecks, row group count, parallelism, memory, scaling. Optional: multi-threaded execution.

**Phase-5 carry-over:** Phase 5 is Snappy-only. ZSTD and GZIP datasets are the first item on Phase 9's agenda — re-run the matrix with the alternative compressions and feed the cost model the new tiers.

**Deliverable:** Optimization recommendations.

---

## Phase 10 — Final Research Report ⏳ pending

### Goal

Produce publishable research.

Sections: introduction, motivation, related work, methodology, TPC-H benchmark, instrumentation, experimental setup, results, regression model, validation, limitations, future work. Figures: latency plots, coefficient tables, prediction vs actual, residuals.

**Phase-5 carry-over:** the 6 publication-quality PNGs (`fig01_scaling.png` … `fig06_phase_share_bysf.png`) in `Level2/research/analysis/edna/figures/` (mirrored in `Level2/deliverables/study-kit/figures/`) are the Phase-10 baseline figures — re-render with model overlays (Phase 6 produces predicted-vs-actual; Phase 8 produces validation).

**Deliverable:** Final paper/report.

---

## Parallel tasks (ongoing)

* **Documentation:** research log, hardware/software versions, DataFusion commit hashes, instrumentation changelog
* **Experiment automation:** dataset gen, benchmark runs, metric extraction, plotting
* **Version control:** branches for instrumentation, tagged milestones, reproducible configs
* **Reproducibility:** fixed seeds, system config recorded, rerunnable experiments

---

## Milestone timeline

| Week | Milestone | Status | Deliverable |
| ---- | --------- | ------ | ----------- |
| 1 | Literature review | ✅ done | OREC summary, representative queries, DataFusion architecture notes |
| 2 | Benchmark setup | ✅ done | TPC-H datasets (SF1–SF24), dataset catalog |
| 3 | Metrics study | ✅ done | Instrumentation design document |
| 4 | Instrumentation | ✅ done | Instrumented DataFusion with operator-level timings |
| 5 | Benchmark execution | ✅ done | Complete benchmark dataset across representative queries |
| 6 | Data analysis | ✅ done | Exploratory analysis (10 findings) + 6 PNGs + Phase-4 self-correction |
| 6.5 | End-of-roadmap study kit | ✅ done | `Level2/deliverables/study-kit/` (98 files) |
| 7 | Baseline model | ⏳ next | Simple regression model with evaluation metrics |
| 8 | Model refinement | ⏳ pending | Enhanced regression model with additional features |
| 9 | Validation | ⏳ pending | Prediction accuracy report and comparison with synthetic model |
| 10 | Finalization | ⏳ pending | Research report, visualizations, and future work plan |

---

## Research workflow (mentor-aligned)

Understand the literature → build reproducible infrastructure → collect trustworthy measurements → model → validate → analyze → document.

---

## End-of-roadmap study kit (consolidated Phases 0–5 review)

For the consolidated Phases 0–5 review (single-folder reading), see **`Level2/deliverables/study-kit/`** (98 files, 2.4 MB):

- `README.md` — entry point + 5-/30-/90-min reading plans
- `key_knowledge_summary.md` — **1-page** distillation of every finding
- `study_index.md` — every artefact indexed by topic / extension / durability
- `MASTER-STUDY-GUIDE-snapshot.md` — full canonical study guide as one file
- `figures/` — 6 publication-quality PNGs + captions
- `tables/` — 19 CSVs (Phase-5 analyses + Phase-4 canonical datasets)
- `phase0..5/` — every mentor-facing markdown (≈ 60 files)
- `reports/` — 11 Phase-5 per-objective analysis reports
- `raw-samples/` — 3 representative per-run directories + `manifest-schema.md`

`MASTER-STUDY-GUIDE.md` §18 also points at this kit.
