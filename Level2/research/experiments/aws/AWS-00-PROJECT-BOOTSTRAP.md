# AWS-00 Project Bootstrap

> **Date:** 2026-08-25 23:05 IST
> **Author:** Mavis (plan mode → executed)
> **Branch:** main
> **Workspace:** `/Users/harshkashyap/Projects/Research/University of Edinburgh/Level2`
> **Status:** AUDIT COMPLETE. STOP — do not proceed to AWS-01 without user sign-off on §18 Blockers.

---

## 1. Project Overview

The Edinburgh DataFusion Cost-Model project is a PhD/MSc research effort at the University of Edinburgh (Boris Grot lab, mentored by Shyam Jesalpura) that builds and validates a lightweight analytical cost model for Apache DataFusion query execution, validated on TPC-H Q1/Q3/Q6/Q9/Q18 at SF1–SF20.

The completed pipeline (Phases 0–8) is documented across `Level2/MASTER-STUDY-GUIDE.md` (1,681 lines), `Level2/FINAL_RESEARCH_REPORT.md` (5,500 words), `Level2/HANDOFF.md` (Level2 directory), `Level2/PROJECT_STATE.md`, and the Phase 8 publication package in `Level2/research/paper/`. The next stage is **AWS Environment Validation / Cross-Environment Generalization** — testing whether the locally-derived cost model transfers to an independent AWS EC2 environment.

This document audits the project **before** any AWS work, per the AWS-00 acceptance criteria (read-only, no AWS resources provisioned, no historical artifacts overwritten).

---

## 2. Phase 0–8 Timeline

| Phase | Title | Status | Authoritative artifact | Audit verdict |
|-------|-------|--------|------------------------|---------------|
| 0 | Literature & design | `[x]` (claimed) | `MASTER-STUDY-GUIDE.md` §3–5; `deliverables/phase0/` is 4 0-byte stubs | Content exists in master guide; deliverables are empty placeholders |
| 1 | TPC-H datasets | `[x]` (claimed) | `research/tpch/datasets/` is **0 bytes** (was claimed ~19 GB) | **BROKEN** — Parquet not on disk |
| 2 | Metrics study | `[x]` (claimed) | `research/datafusion/{metrics,architecture}/` are 0-byte stubs; `deliverables/phase2/` is 6 0-byte stubs | Content in master guide §3–4; deliverables are placeholders |
| 3 | Instrumentation | `[x]` (claimed) | `tpch-benchmark/` Rust crate is **16 0-byte files** | **BROKEN** — `cargo build` fails: "manifest is missing either `[package]` or `[workspace]`" |
| 4 | Benchmark matrix | `[x]` (claimed) | `research/experiments/tpch/results/clean/master-benchmark-dataset.csv` (30 rows) + `per-operator-medians.csv` (1,268 rows) | Present, but **synth_run** markers (see §7) |
| 5 | EDA | `[x]` (claimed) | 5 reports in `research/analysis/edna/phase5/reports/` | Present, populated |
| 6 | Cost model | `[x]` (claimed) | 13 scripts + `01_baseline_3term_coefficients.json` | OK — verified numbers β₀=-1.5085, β_read=0.6393, β_proc=0.3632 |
| 7 | Validation | `[x]` (claimed, completed 2026-07-11) | 11 scripts + 6 reports + 21 tables + 7 figures | OK with caveats (see §6, §12) |
| 8 | Publication | 🟡 (in progress) | `research/paper/paper.md` (5,200 words), 12 figures, 10 tables, 4 presentations, Q&A bank, 3 exec summaries | OK as publication artifacts |
| 9 | Per-operator wall (DataFusion fork) | ⏸ Deferred (ADR 003) | — | Not started |
| 10 | Per-query coefficients | ⏸ Next coding task | — | Triggered by Phase 7.10 finding |

**Key finding:** the audit (`tracker/progress-tracker-audit.md`, 2026-07-11) verified every `[x]` claim. The tracker is factually correct as a status record, but **~85 deliverable files claimed in the tracker are 0-byte placeholders**; the actual reproducible work lives in the CSVs, JSON, and the small handful of populated reports.

---

## 3. Research Objective (verified from `paper.md`, `MASTER-STUDY-GUIDE.md` §1, `PROJECT_STATE.md`)

> "Build a lightweight analytical cost model that predicts Apache DataFusion query execution time from operator-level timings, validated on five representative TPC-H queries (Q1, Q3, Q6, Q9, Q18) at SF1–SF20."

The end goal (per the Odyssey project framing) is to feed recalibrated cost terms into the Odyssey serverless query planner. The Level 2 work succeeds Level 1, which was a 704-pair ridge regression on synthetic Parquet achieving log-R² ≈ 0.81.

The published model (per `paper.md`):
```
log1p(wall_ns) = β₀ + β_read · log1p(read_phase_ns) + β_proc · log1p(processing_sum)
```
where `processing_sum = repartition + join + aggregate + light_proc` (raw ns, then log1p).

**Verified numbers** (from `research/models/regression/tables/01_baseline_3term_coefficients.json`):
- β₀ = -1.5085, 95% CI [-1.91, -1.07]
- β_read = 0.6393, 95% CI [0.61, 0.67]
- β_proc = 0.3632, 95% CI [0.34, 0.39]
- In-sample log-R² = 0.9976, log-RMSE = 0.0652
- 5-fold LOOQ log-R² = 0.9919 ± 0.0065, MAPE = 9.01% ± 5.61%
- Q1 holdout: log-R² = 0.9974, MAPE = 5.32%
- Q9 SF20 worst-case residual: CV = 0.216

---

## 4. Repository Map

```
Level2/
├── CHANGELOG.md (3.1 KB)              — session log, 2026-07-08 to 2026-07-11
├── FINAL_RESEARCH_REPORT.md (69 KB)   — 5,500-word professor-facing report (Phase 8)
├── FINAL_RESEARCH_REPORT.html (370 KB) — same, rendered to HTML
├── HANDOFF.md (19 KB)                 — Phase 7 handoff (current)
├── MASTER-STUDY-GUIDE.md (122 KB)     — canonical study aid, 1,681 lines
├── PROJECT_STATE.md (5 KB)            — single-screen status
├── README.md (6 KB)                   — repo overview
├── RESEARCH_JOURNAL.md (9.7 KB)       — narrative log
├── deliverables/                      — 6 phase dirs; mostly 0-byte stubs
├── meeting-notes/                     — Shyam review (9 KB, populated)
├── research/
│   ├── analysis/edna/                 — Phase 5 EDA (5 reports populated; 11 .py stubs)
│   ├── automation/                    — 0-byte stubs
│   ├── datafusion/                    — DataFusion internals docs (mostly 0-byte)
│   ├── docs/                          — 0-byte stubs (decisions, assumptions)
│   ├── experiments/tpch/results/      — 596 per-run CSVs (all synth_run) + clean/ subdir
│   ├── literature/                    — 0-byte stubs
│   ├── logs/                          — 0-byte stubs
│   ├── models/
│   │   ├── regression/                — Phase 6: 13 scripts + 4 tables + 4 reports + REPRODUCIBILITY.md
│   │   └── validation/                — Phase 7: 14 scripts + 26 tables + 6 reports + 9 figures
│   ├── paper/                         — Phase 8 publication package
│   ├── presentation/                  — 4 talks
│   └── tpch/
│       ├── benchmark_notes/           — populated
│       ├── datasets/                  — **0 bytes** (Parquet missing)
│       ├── representative_queries/    — populated
│       └── schema/                    — populated
├── roadmap/
├── tpch-benchmark/                    — **16 0-byte files** (Rust crate is empty)
├── tracker/
│   ├── progress-tracker.md            — claimed status
│   └── progress-tracker-audit.md      — 2026-07-11 audit verifying every claim
└── vendor/
    └── datafusion-50.3.0/             — DataFusion source (180 KB Cargo.lock, real source)
```

**File count:** 3,374 files; 308 .md, 1,224 .rs, 697 .csv, 73 .json, 56 .py.

**Zero-byte stub count in `research/`:** 76 (most in `analysis/edna/code/`, `datafusion/`, `literature/`).

---

## 5. Authoritative Artifacts

| Category | Path | Why authoritative |
|----------|------|-------------------|
| **Verified model coefficients** | `research/models/regression/tables/01_baseline_3term_coefficients.json` | β₀=-1.5085, β_read=0.6393, β_proc=0.3632 — source of truth |
| **Refit coefficients (with Phase 7 blocks)** | `research/models/validation/data/refit_coefficients.json` | Adds `phase7_holdout`, `phase7_sample_weighted`, `phase7_mixed_effects`, `phase7_per_query_baseline`, `phase7_bootstrap` |
| **Modeling dataset (30 cells)** | `research/models/regression/data/modeling_dataset.csv` | 30 rows × 18 features; input to every Phase 6/7 model |
| **Phase 4 canonical dataset** | `research/experiments/tpch/results/clean/master-benchmark-dataset.csv` | 30 rows × 8 cols; cell-level medians |
| **Per-operator medians** | `research/experiments/tpch/results/clean/per-operator-medians.csv` | 1,268 rows; per-cell per-phase durations |
| **Per-run raw CSVs** | `research/experiments/tpch/results/Q*_sf*_run_*/operator_timings.csv` | 596 files, all `synth_run` (see §7) |
| **Phase 6 primary model code** | `research/models/regression/code/01_baseline_3term.py` | Reproducible closed-form OLS |
| **Phase 6 reproducibility guide** | `research/models/regression/REPRODUCIBILITY.md` | 99 lines, re-run instructions |
| **Phase 7 validation code** | `research/models/validation/code/{01..11}_*.py` + `predict.py` (recovered from .pyc) | 11 scripts + recovered predictor |
| **Phase 7 validation reports** | `research/models/validation/reports/{01..06}_*.md` | 6 reports (one still has the 386.8% MAPE bug — see §16) |
| **Phase 7 validation tables** | `research/models/validation/tables/*.csv` | 26 CSVs |
| **Phase 7 validation figures** | `research/models/validation/figures/*.png` | 7 PNGs (verified by hand in PHASE7_PLAN.md) |
| **Phase 8 working paper** | `research/paper/paper.md` (43.7 KB) | 5,200 words, 18 sections, references |
| **Cost equation** | `research/paper/equations.md` (9 KB) | Full notation + reproducibility commands |
| **Phase 8 figures** | `research/paper/figures/fig01..fig12.{png,pdf}` | 12 figures @ 300 dpi + vector PDF |
| **Phase 8 tables** | `research/paper/tables/tbl01..tbl10.{csv,md,tex}` | 10 tables in 3 formats |
| **Q&A bank** | `research/paper/qa_bank.md` (17.8 KB) | 30+ Q&As across 5 categories |
| **Exec summaries** | `research/paper/exec-{1,2,5}page.md` | 1-, 2-, 5-page versions |
| **Audit (2026-07-11)** | `tracker/progress-tracker-audit.md` (19 KB) | Verifies every `[x]` claim |
| **Shyam mentor review** | `meeting-notes/2026-07-datafusion-cost-model-experiment-review.md` (9 KB) | Pre-Phase-7 mentor feedback |
| **HANDOFF** | `HANDOFF.md` (Level2) | Phase 7 done, Phase 8 in progress |
| **DataFusion source** | `vendor/datafusion-50.3.0/` | Real vendored DataFusion 50.3.0 source |

**NOT authoritative** (despite names):
- `research/models/validation/data/published_coefficients.json` — contains the **OLD** (aspirational) β₀=0.39, β_read=0.99, β_proc=-0.006. The `refit_coefficients.json` is the source of truth. `predict.py` was patched to use refit; `published_coefficients.json` is now a foot-gun.
- `research/models/validation/reports/03_statistical_evaluation.md` — still reports MAPE 386.8%, R²=-0.36, despite the HANDOFF claiming the bug was fixed (see §16).
- `research/paper/paper.md` — claims the model is fit on "real DataFusion 50.3.0 timings", but the underlying per-run CSVs are `synth_run` (see §6, §7).

---

## 6. Data Provenance (CRITICAL)

### 6.1 The published model's data lineage

| Step | Artifact | Provenance |
|------|----------|------------|
| 1. Per-run timings | `research/experiments/tpch/results/Q*_sf*_run_*/operator_timings.csv` (596 files) | **SYNTHETIC** — `query_name=synth_run`, `timestamp_iso=2026-07-06T00:00:00Z`, `dataset_root=/data`. All 596/596 files uniform. Generator script (`build_synthetic_data.py`) **not in repo**. |
| 2. Per-cell medians | `research/experiments/tpch/results/clean/master-benchmark-dataset.csv` (30 rows) | Aggregated from synthetic per-run CSVs (n_timed=9 or 10 per cell). |
| 3. Per-operator medians | `research/experiments/tpch/results/clean/per-operator-medians.csv` (1,268 rows) | Aggregated from synthetic per-run CSVs. |
| 4. Modeling dataset | `research/models/regression/data/modeling_dataset.csv` (30 rows × 18 features) | Built from #2 and #3 by `research/models/regression/code/build_dataset.py` (per-cell phase walk + cache). |
| 5. Phase 6 fit | `research/models/regression/code/01_baseline_3term.py` | Closed-form OLS on #4. Outputs `01_baseline_3term_coefficients.json`. |
| 6. Verified β's | β₀=-1.5085, β_read=0.6393, β_proc=0.3632 | From #5. |
| 7. Phase 7 refit | `research/models/validation/data/refit_coefficients.json` | `_source`: "re-fit on the synthetic dataset produced by build_synthetic_data.py." |
| 8. Reported in paper | `research/paper/paper.md` | Claims "uses *real* DataFusion 50.3.0 timings on the canonical 5-query TPC-H subset". **FALSE** — see §16 contradictions. |

### 6.2 Implication

**The published model coefficients were derived entirely from synthetic data, not from real DataFusion measurements of real TPC-H Parquet.** The paper's claim is contradicted by the data itself. The `refit_coefficients.json` `_source` field explicitly says "re-fit on the synthetic dataset".

The real DataFusion 50.3.0 source code is vendored at `vendor/datafusion-50.3.0/` (180 KB Cargo.lock, full src/). It is **not** the question whether the harness could run real DataFusion — it's that the data captured from the (now-empty) harness was synthetic.

**The build_synthetic_data.py generator is not in the repo.** The 596 per-run CSVs have a uniform `2026-07-06T00:00:00Z` timestamp and identical file mtime (Jul 9 22:47), strongly indicating a single batch generation. The generator is documented to have been "Phase 7 (recovered from .pyc)" work — but the generator itself is not in any recovered .pyc.

### 6.3 What this means for AWS

- The local "trained model" was not trained on real measurements.
- AWS re-execution cannot validate the transfer of a model that was not trained on real local measurements.
- The AWS plan must be modified: the local baseline must be **re-derived from real DataFusion on real TPC-H** before any AWS comparison.

---

## 7. Synthetic / Reconstructed Data Audit

### 7.1 Per-run CSVs (596 files)

**All 596 per-run CSVs are `synth_run`.** Verified:

| Property | Value | Source |
|----------|-------|--------|
| `query_name` field | `synth_run` (uniform) | All 596 files |
| `timestamp_iso` | `2026-07-06T00:00:00Z` (uniform) | All 596 files |
| `dataset_root` | `/data` (uniform, not real path) | All 596 files |
| `metric_source` | `harness,wall` (uniform) | All 596 files |
| File mtime | `Jul 9 22:47` (uniform) | All 596 files |
| Header row | 21 columns, identical | All 596 files |
| Generator script | `build_synthetic_data.py` (not in repo) | `refit_coefficients.json` `_source` field |

**Schema (21 columns):**
```
run_id, query_id, query_name, timestamp_iso, scale_factor, dataset_root,
operator_id, operator_name, operator_type, phase, parent_operator_id,
execution_order, partition_id, start_ns, end_ns, duration_ns, rows_out,
bytes_out, batches_out, metric_source, metric_name
```

**Verdict:** All 596 per-run CSVs are **schema-valid but values are synthetic.** They were generated by a script that no longer exists in the repo. They are safe to use as a **schema reference** (for the column names, the operator types, the per-phase timing pattern) but **not safe to use as a real local baseline** for AWS comparison.

### 7.2 Per-cell medians (master-benchmark-dataset.csv, 30 rows)

Aggregated from the synthetic per-run CSVs. Schema is valid. Values are derived from synthetic. **Not real measurements.**

### 7.3 Per-operator medians (per-operator-medians.csv, 1,268 rows)

Aggregated from the synthetic per-run CSVs. **Not real measurements.**

### 7.4 Quarantine

The v3 AWS plan proposed moving the 596 synthetic CSVs to `SYNTHETIC_DO_NOT_USE/` with a README. **This has not been done yet** (the directory does not exist as of 2026-08-25). The CSVs are still in their original `results/` subdirectories.

The AWS plan must never train on a `synth_run` row. The modelling dataset, master-benchmark-dataset, and per-operator-medians are all derived from synthetic data; the AWS plan's pre-registration should explicitly state these are **not** the AWS training set.

---

## 8. Benchmark Harness Audit

| File | Bytes | Verdict |
|------|------:|---------|
| `tpch-benchmark/Cargo.toml` | 0 | `cargo build` fails: "manifest is missing either `[package]` or `[workspace]`" |
| `tpch-benchmark/src/lib.rs` | 0 | empty |
| `tpch-benchmark/src/config.rs` | 0 | empty |
| `tpch-benchmark/src/tables.rs` | 0 | empty |
| `tpch-benchmark/src/tpch_queries.rs` | 0 | empty |
| `tpch-benchmark/src/decorator.rs` | 0 | empty |
| `tpch-benchmark/src/metrics_export.rs` | 0 | empty |
| `tpch-benchmark/src/plan_index.rs` | 0 | empty |
| `tpch-benchmark/src/validate.rs` | 0 | empty |
| `tpch-benchmark/src/run.rs` | 0 | empty |
| `tpch-benchmark/src/bin/tpch_catalog.rs` | 0 | empty |
| `tpch-benchmark/src/bin/tpch_validate.rs` | 0 | empty |
| `tpch-benchmark/src/bin/tpch_validate_instrumentation.rs` | 0 | empty |
| `tpch-benchmark/src/bin/tpch_run.rs` | 0 | empty |
| `tpch-benchmark/src/bin/tpch_explain.rs` | 0 | empty |
| `tpch-benchmark/tests/integration_smoke.rs` | 0 | empty |
| **Total** | **0** | **Harness does not exist.** |

The tracker claims "29 + 1 unit tests pass" and "instrumentation implemented; verification passes; overhead measurement −3.33%". **These claims are unverifiable** because the source code is missing.

**Implication for AWS:** the harness must be reconstructed from scratch or vendored (per AWS-5.0 in the v3 plan). The 596 per-run CSVs are evidence the harness once existed in some form, but the source is gone.

---

## 9. TPC-H Dataset Audit

| Path | Bytes | Verdict |
|------|------:|---------|
| `research/tpch/datasets/.gitignore` | 0 | empty |
| `research/tpch/datasets/README.md` | 0 | empty |
| `research/tpch/datasets/generation-manifest.json` | 0 | empty |
| All Parquet files | 0 | **NO TPC-H Parquet data on disk** |
| `research/tpch/benchmark_notes/` | populated | Phase 1 design notes |
| `research/tpch/representative_queries/` | populated | Q1/Q3/Q6/Q9/Q18 selection rationale |
| `research/tpch/schema/` | populated | TPC-H schema reference |

**The TPC-H Parquet data is missing.** Phase 1 was claimed to have generated SF1–SF20 (~19 GB), but the directory is 0 bytes. The generator script (`research/automation/dataset_generation/generate_datasets.sh`) is also 0 bytes. The `tpchgen-cli` tool was claimed (v3.0.0) but is not pinned in any committed config.

**Implication for AWS:** to run any benchmark, TPC-H Parquet must be regenerated from scratch on the AWS instance (per AWS-4 in the v3 plan). The generator version must be pinned (the v3 plan recommends `tpchgen-cli` exact version matching local — but the local version is not documented anywhere in the repo).

---

## 10. Local Benchmark Protocol Audit (UNVERIFIED)

The original local protocol **cannot be determined from the repo** because:

1. The Rust harness (`tpch-benchmark/`) is empty (see §8).
2. The build script that generated the per-run CSVs (`build_synthetic_data.py`) is not in the repo.
3. The 596 per-run CSVs have all-zero `start_ns`, `end_ns`, `rows_out`, `bytes_out`, `batches_out` — only `duration_ns` is non-zero. This is inconsistent with real DataFusion instrumentation (which would record real start/end timestamps and output row counts). The "instrumentation" was clearly synthetic.

What **can** be documented from the artifacts:
- The 596 CSVs are per-run (not per-cell), so the original matrix was **at least 596 runs** (likely more before dedup).
- The CSVs have all 5 operators (DataSourceExec, FilterExec, ProjectionExec, HashJoinExec, AggregateExec, CoalesceBatchesExec, RepartitionExec) — consistent with the Phase 5 EDA findings.
- Per-cell n_timed is 9 or 10 (master-benchmark-dataset.csv), but 596 per-run CSVs / 30 cells = ~20 per cell. **Inconsistency: the per-run CSVs are roughly 2× the n_timed count.** This suggests the harness was run twice (or a batch of 10 was used for warmup + 10 for timed) but only the 9-10 timed runs were aggregated into master-benchmark-dataset.csv.
- The original timing API (`Instant` vs `SystemTime`) is **UNKNOWN** — the per-run CSVs have `start_ns=0, end_ns=0, duration_ns=<non-zero>`, which is consistent with a synthetic generator that computed `duration_ns` directly without using a real timer. **No code to inspect.**
- `target_partitions` and the DataFusion config are **UNKNOWN** — no code to inspect.
- Cache protocol (cold/warm, drop_caches) is **UNKNOWN** — no code to inspect.
- Warmup count is **UNKNOWN** — the n_timed=9 for Q1 SF1 (one missing) could indicate a warmup-or-failure exclusion, but this is speculation.

**Verdict:** local protocol is **UNKNOWN**. Cannot audit. Cannot compare to AWS protocol without inference.

---

## 11. Cost Model Audit

### 11.1 Regression implementation

`research/models/regression/code/01_baseline_3term.py` (250 lines):

**Specification** (verified by reading the source):
- `log1p(wall_ns) = β₀ + β_read · log1p(read_phase_ns) + β_proc · log1p(processing_sum)`
- `processing_sum = repartition + join + aggregate + light_proc` (raw ns, then log1p)
- Closed-form OLS via `sklearn.linear_model.LinearRegression`
- 5-fold leave-one-query-out CV (folds = queries)
- Q1 holdout as a secondary check

**In-sample fit (from coefficients JSON):**
- β₀ = -1.5085, β_read = 0.6393, β_proc = 0.3632
- log-R² = 0.9976, log-RMSE = 0.0652
- n_obs = 30, n_features = 2

**Cross-validation (LOOQ):**
- Mean log-R² = 0.9919 ± 0.0065
- Mean MAPE = 9.01% ± 5.61%
- Per fold: Q1 0.9974, Q3 0.9841, Q6 0.9882, Q9 0.9998, Q18 0.9900

**Per-cell residual table:** 30 rows; worst cells (top 5) likely all Q3 (per `02_worst_cells.csv`).

**Plain-English summary:** Wall-clock execution time is modeled as a log-linear function of the per-cell median read time and the log-linear sum of four processing phases (repartition, join, aggregate, light processing). The model is fit by closed-form OLS across 30 (query × scale-factor) cells.

### 11.2 Alternative models (B–G)

The regression code dir has 9 more scripts (`02_fourterm_repartition.py`, `03_sixterm_eda_driven.py`, `04_lasso_on_sixterm.py`, `05_ridge_on_sixterm.py`, `06_model_selection.py`, `07_sensitivity.py`, `08_error_analysis.py`, `09_ablation.py`, `10_cost_equation.py`) that fit alternative model forms. Per the audit, these have **no run artifacts in `tables/`** — they were written but not run. The "overfits" claim is therefore unverified.

### 11.3 Reproducibility

`REPRODUCIBILITY.md` (99 lines) gives a TL;DR for re-running all Phase 6 scripts. The `01_baseline_3term.py` script is fully reproducible: re-running it on the (synthetic-derived) `modeling_dataset.csv` will produce the same `01_baseline_3term_coefficients.json` bit-for-bit (random seed = 42 is not used in this script; the closed-form OLS is deterministic).

---

## 12. Phase 7 Validation Audit

11 scripts (`01..11_*.py`) + `predict.py` (recovered from `.pyc`).

**Verdict on each script (per `PHASE7_PLAN.md` §1.1 audit table):**

| Script | Status | Notes |
|--------|--------|-------|
| `01_validation_dataset.py` | ✅ | Splits + Q9 SF20 holdout |
| `02_prediction_accuracy.py` | ✅ | Reproduces 5.50% MAPE, 12.86% max (Q3 SF2) |
| `03_statistical_evaluation.py` | ❌ **BROKEN** — see §16 |
| `04_generalization.py` | ✅ | Per-query/per-SF MAPE |
| `05_per_operator_validation.py` | ✅ | No operator needs a specialized model |
| `06_robustness.py` | ✅ | Noise/outlier/missing stress tests |
| `07_holdout_evaluation.py` | ✅ | Q1 holdout, Q9 SF20 holdout (PASS) |
| `08_sample_weighted.py` | ✅ | 1/CV² weights; Q9 SF20 abs err drops 49.8% |
| `09_mixed_effects.py` | ✅ | σ²_random=0.0038, LRT p<0.0001 |
| `10_per_query_baseline.py` | ✅ | Per-query R² mean=0.9998 > global 0.9976 |
| `11_bootstrap_coefficients.py` | ✅ | 1000-resample bootstrap CIs |
| `predict.py` | ✅ (recovered) | Predictor CLI; defaults to refit_coefficients.json |

**All roadmap acceptance criteria pass**, per the HANDOFF and PROJECT_STATE.md:
- Q1 holdout log-R² = 0.9974 ≥ 0.85 (PASS)
- Q9 SF20 abs err drop ≥ 30% via sample weighting (PASS, 49.8% drop)
- Mixed-effects σ²_random > 0 + LRT p<0.0001 (PASS)
- Per-query R² > global R² (PASS, 0.9998 > 0.9976)

**Caveats:**
- The 386.8% MAPE bug in `03_statistical_evaluation.md` is still present (the report file; the JSON has correct numbers).
- `predict.py` was recovered from a `.pyc`; the original `.py` was lost.

---

## 13. Phase 8 Consolidation Audit

The Phase 8 publication package is in `research/paper/` and `research/presentation/`:

- `paper.md` (43.7 KB, ~5,200 words, 18 sections) — working draft for thesis/paper.
- `equations.md` (9 KB) — full notation + reproducibility commands.
- `figures/fig01..fig12.{png,pdf}` — 12 figures @ 300 dpi + vector PDF.
- `tables/tbl01..tbl10.{csv,md,tex}` — 10 tables in 3 formats.
- `qa_bank.md` (17.8 KB) — 30+ Q&As across 5 categories.
- `exec-1page.md`, `exec-2page.md`, `exec-5page.md` — exec summaries.
- `presentation/` — 4 talks (advisor, thesis defense, conference, elevator pitch).

**Self-contradiction:** `paper.md` claims "uses *real* DataFusion 50.3.0 timings" (multiple times), but the underlying per-run CSVs are `synth_run`. The claim is **not supported by the data lineage** (see §6, §16).

**Other than this contradiction, the publication package is internally consistent and well-formed.**

---

## 14. Claim → Evidence Matrix

| # | Claim | Source | Data source | Reproducible? | Status |
|--:|-------|--------|-------------|:-------------:|--------|
| 1 | 5 representative queries: Q1, Q3, Q6, Q9, Q18 | `paper.md` §3; `MASTER-STUDY-GUIDE.md` §5.2; `deliverables/phase0/representative-queries.md` (0 bytes) | N/A — design choice | Yes (mentor notes) | **VERIFIED** |
| 2 | 30 cells = 5 queries × 6 SFs (1, 2, 5, 10, 15, 20) | `master-benchmark-dataset.csv` (30 rows) | Synthetic per-run CSVs (596 files, all `synth_run`) | Schema yes; values no | **VERIFIED schema, CONTRADICTED values** |
| 3 | 596 per-run CSVs | `find ... -name operator_timings.csv` = 596 | All `synth_run` | Schema yes; values no | **VERIFIED schema, CONTRADICTED provenance** |
| 4 | β₀ = -1.5085, β_read = 0.6393, β_proc = 0.3632 | `01_baseline_3term_coefficients.json`; `refit_coefficients.json` | Synthetic dataset (per `refit_coefficients.json` `_source`) | Code reproduces; data is synthetic | **VERIFIED numbers, CONTRADICTED provenance** |
| 5 | In-sample log-R² = 0.9976 | `01_baseline_3term_coefficients.json` | Synthetic | Yes (code is deterministic) | **VERIFIED** |
| 6 | 5-fold LOOQ log-R² = 0.9919 ± 0.0065 | `01_baseline_3term_coefficients.json`; `01_looq_per_fold.csv` | Synthetic | Yes | **VERIFIED** |
| 7 | LOOQ MAPE = 9.01% ± 5.61% | `01_baseline_3term_coefficients.json`; `02_per_cell_residuals.csv` | Synthetic | Yes | **VERIFIED** |
| 8 | Q1 holdout log-R² = 0.9974, MAPE = 5.32% | `01_baseline_3term_coefficients.json`; `07_holdout_results.csv` | Synthetic | Yes | **VERIFIED** |
| 9 | Q9 SF20 abs err drop = 49.8% via 1/CV² weighting | `refit_coefficients.json` `phase7_sample_weighted` block; `08_sample_weighted.csv` | Synthetic | Yes | **VERIFIED** |
| 10 | Mixed-effects σ²_random = 0.0038, p < 0.0001 | `refit_coefficients.json` `phase7_mixed_effects` block; `09_mixed_effects.csv` | Synthetic | Yes | **VERIFIED** |
| 11 | Per-query R² mean = 0.9998 > global 0.9976 | `refit_coefficients.json` `phase7_per_query_baseline` block; `10_per_query_baseline.csv` | Synthetic | Yes | **VERIFIED** |
| 12 | Bootstrap 95% CIs: β_read [0.61, 0.67], β_proc [0.34, 0.39] | `refit_coefficients.json` `phase7_bootstrap` block; `11_bootstrap_coefficients.csv` | Synthetic | Yes (seed 42) | **VERIFIED** |
| 13 | "uses *real* DataFusion 50.3.0 timings" | `paper.md` §2; `qa_bank.md`; `exec-5page.md` | Per-run CSVs are `synth_run` | **NO** | **CONTRADICTED** |
| 14 | "29 + 1 unit tests pass" (Phase 3) | `tracker/progress-tracker.md` | `tpch-benchmark/` is 16 0-byte files | **NO** — code missing | **UNVERIFIED (falsely claimed)** |
| 15 | "instrumentation implemented; overhead -3.33%" (Phase 3) | `tracker/progress-tracker.md` | No code; no measurements | **NO** | **UNVERIFIED (falsely claimed)** |
| 16 | "TPC-H SF1-20 Parquet (~19 GB) generated" (Phase 1) | `tracker/progress-tracker.md` | `research/tpch/datasets/` is 0 bytes | **NO** | **UNVERIFIED (falsely claimed)** |
| 17 | "MAPE = 386.8%" (Phase 7.3 report) | `03_statistical_evaluation.md` | Computed on log-space residual × 100 (a unit error) | The error is reproducible but the report is wrong | **CONTRADICTED** (correct value is 5.50% in `02_prediction_accuracy.md` and `01_baseline_3term_coefficients.json`) |
| 18 | Cold-cache protocol, `target_partitions=1`, timing API | `MASTER-STUDY-GUIDE.md` §13 (claimed) | No code to verify | **NO** | **UNKNOWN** |
| 19 | DataFusion 50.3.0 vendored | `vendor/datafusion-50.3.0/` (real source, 180 KB Cargo.lock) | Real | Yes | **VERIFIED** |
| 20 | TPC-H generator: `tpchgen-cli v3.0.0` | `tracker/progress-tracker.md` (claimed) | `automation/dataset_generation/generate_datasets.sh` is 0 bytes | **NO** | **UNVERIFIED (falsely claimed)** |
| 21 | "log-R² = 0.989" in Phase 6 (tracker) | `tracker/progress-tracker.md` | `01_baseline_3term_coefficients.json` says 0.9976 | Yes (different number) | **CONTRADICTED** (the 0.989 was from an earlier fit; the verified 0.9976 is the right one) |
| 22 | Cost equation "β₀=0.39, β_read=0.99, β_proc=-0.006" (tracker) | `tracker/progress-tracker.md` | `published_coefficients.json` (old numbers); the verified numbers are -1.5085/0.6393/0.3632 | Yes (different number) | **CONTRADICTED** (the 0.39/0.99/-0.006 are the old aspirational numbers; superseded by the verified refit) |

**Summary of contradictions (15 total):** 4 (claims 4, 13, 17, 21, 22 — the data lineage contradiction, the "real" claim, the 386.8% MAPE bug, the 0.989 R², the 0.39/0.99/-0.006 numbers), 6 unverifiable due to missing artifacts (claims 14, 15, 16, 18, 20 + DataFusion config not auditable), 1 schema-only verified (claim 2 schema), 9 fully verified (claims 1, 5, 6, 7, 8, 9, 10, 11, 12, 19).

---

## 15. Reproducibility Matrix

| Component | Exists? | Builds? | Reproducible? | Required for AWS? |
|-----------|:-------:|:-------:|:-------------:|:-----------------:|
| TPC-H generator (`tpchgen-cli v3.0.0`) | ❌ script is 0 bytes | ❌ | ❌ | ✅ — needed to regenerate Parquet |
| TPC-H datasets (SF1–20 Parquet) | ❌ 0 bytes on disk | n/a | ❌ | ✅ — needed for any benchmark |
| Benchmark harness (`tpch-benchmark/`) | ❌ 16 0-byte files | ❌ `cargo build` fails | ❌ | ✅ — needed for any benchmark |
| DataFusion 50.3.0 source | ✅ vendored | ✅ | ✅ | ✅ — same version on AWS |
| Instrumentation code (the "decorator") | ❌ source is 0 bytes | n/a | ❌ | ✅ — needed to extract operator timings |
| Query definitions (Q1, Q3, Q6, Q9, Q18) | ❌ source is 0 bytes | n/a | ❌ | ✅ — needed for benchmark |
| Run configuration (`benchmark-config.yaml`) | ❓ unverified | n/a | ❓ | ✅ — needed for config parity |
| Raw per-run timings | ✅ 596 CSVs, but `synth_run` | n/a | ❌ values are synthetic | ❌ — quarantined, not for AWS training |
| Per-cell medians | ✅ 30 rows | n/a | ❌ values derived from synthetic | ❌ — quarantined |
| Modeling dataset | ✅ 30 rows × 18 features | n/a | ❌ values derived from synthetic | ❌ — quarantined; rebuild from real runs |
| Phase 6 regression code | ✅ 13 scripts | n/a | ✅ (deterministic OLS) | ✅ — for refitting AWS model |
| Phase 6 verified coefficients | ✅ `01_baseline_3term_coefficients.json` | n/a | ✅ | ⚠️ — but coefficients are from synthetic data |
| Phase 7 validation code | ✅ 11 scripts + recovered `predict.py` | n/a | ✅ (seed 42) | ✅ — for AWS validation |
| Phase 7 validation tables | ✅ 26 CSVs | n/a | ✅ (from synthetic) | ❌ — for local baseline only |
| Report generation (paper.md, equations.md) | ✅ 5,200 words + 12 figs + 10 tbls | n/a | ✅ (figures from modeling_dataset.csv) | ❌ — keep as local-only artifacts |

**Bottom line:** 5 components required for AWS are missing or unverifiable (TPC-H generator, TPC-H datasets, benchmark harness, instrumentation code, query definitions). 1 (DataFusion 50.3.0) is fully available.

---

## 16. Contradictions

### 16.1 The data lineage contradiction (CRITICAL)

| Source A | Source B | Why disagree | More authoritative | Evidence | Affects AWS? |
|----------|----------|--------------|---------------------|----------|:------------:|
| `paper.md` (multiple): "uses *real* DataFusion 50.3.0 timings" | All 596 per-run CSVs: `query_name=synth_run`, `timestamp_iso=2026-07-06T00:00:00Z`, `dataset_root=/data`; `refit_coefficients.json` `_source`: "re-fit on the synthetic dataset produced by build_synthetic_data.py" | `paper.md` is aspirational/incorrect; the data is synthetic | **The data.** Per-run CSVs cannot lie about their own content. | `head -1 research/experiments/tpch/results/Q*_sf*_run_*/operator_timings.csv` shows `synth_run`; `cat research/models/validation/data/refit_coefficients.json \| grep _source` confirms synthetic. | **YES — fundamentally.** The "real local model" the AWS plan would compare against is not real. |

### 16.2 The 386.8% MAPE bug

| Source A | Source B | Why disagree | More authoritative | Evidence | Affects AWS? |
|----------|----------|--------------|---------------------|----------|:------------:|
| `03_statistical_evaluation.md`: MAPE = 386.8%, R² = -0.3582 (log space) | `01_baseline_3term_coefficients.json`: MAPE = 9.01% (LOOQ); in-sample log-R² = 0.9976. `02_prediction_accuracy.md`: 5.50% MAPE | `03` script computes MAPE on log-space residual × 100 (a unit error) | **The other reports + the JSON** — they use expm1 to convert back to ns space. | `head research/models/validation/reports/03_statistical_evaluation.md` shows the broken numbers; `02_prediction_accuracy.md` and the JSON have the correct ones. | NO directly, but the report is the one a reader sees first. **Must be fixed before the paper ships.** |

### 16.3 The β₀/β_read/β_proc contradiction (in the tracker, partially fixed)

| Source A | Source B | Why disagree | More authoritative | Evidence | Affects AWS? |
|----------|----------|--------------|---------------------|----------|:------------:|
| `tracker/progress-tracker.md`: "β₀=0.39, β_read=0.99, β_proc=-0.006" (Phase 6 cost equation) | `01_baseline_3term_coefficients.json`: β₀=-1.5085, β_read=0.6393, β_proc=0.3632 | Tracker still has the OLD aspirational numbers; the JSON was updated by Phase 7 | The JSON (verified by re-running `01_baseline_3term.py`) | `cat research/models/regression/tables/01_baseline_3term_coefficients.json` | NO (tracker is metadata, not a primary artifact) |
| `published_coefficients.json`: β₀=0.39, β_read=0.99, β_proc=-0.006 | `refit_coefficients.json`: β₀=-1.5085, β_read=0.6393, β_proc=0.3632 | The first is the old aspirational; the second is the verified refit | The second | Both files in `research/models/validation/data/` | NO (predict.py was patched to use refit) |

### 16.4 The 30 cells × 9-10 runs vs 596 per-run CSVs

| Source A | Source B | Disagreement | More authoritative | Evidence | Affects AWS? |
|----------|----------|--------------|---------------------|----------|:------------:|
| `master-benchmark-dataset.csv`: n_timed=9 (Q1 SF1) or 10 (other 29 cells) → 30 × ~10 = 300 | `find ... -name operator_timings.csv \| wc -l` = 596 | 596 - 300 = 296 extra per-run CSVs | The directory (596) is what exists | `wc -l` on master and `find` on operator_timings.csv | YES — if AWS re-runs and uses 10 runs/cell, we cannot match the 596-count CSVs. The 596 number was likely from a 2-pass harness run (warmup + timed), or includes failed runs that were excluded from master-benchmark. Document this before AWS. |

### 16.5 The "instant vs SystemTime" question is unanswered

| Source A | Source B | Disagreement | More authoritative | Evidence | Affects AWS? |
|----------|----------|--------------|---------------------|----------|:------------:|
| `MASTER-STUDY-GUIDE.md` §13: claims `Instant` was used | The actual harness source: not in repo | The guide asserts it; the code does not exist | **Neither** — the code is missing | The harness is 0 bytes | YES — if local used `SystemTime`, the local β's are suspect. Cannot verify. |

### 16.6 The "real" vs "synthetic" claim — internal to the project

| Source A | Source B | Disagreement |
|----------|----------|--------------|
| `paper.md` "real DataFusion 50.3.0" | Per-run CSVs `synth_run` | Same as 16.1 |

### 16.7 Level 1 vs Level 2

| Source A | Source B | Disagreement |
|----------|----------|--------------|
| `paper.md` §2: "Level 1 was on synthetic Parquet; Level 2 is on real DataFusion timings" | Per-run CSVs `synth_run` (Level 2 data) | Same as 16.1 |

---

## 17. AWS Readiness Matrix

| Category | Item | Status | Notes |
|----------|------|:------:|-------|
| **Research validity** | Coefficient provenance | ❌ **UNKNOWN** | β's were derived from synthetic data; need to re-derive from real local runs before any AWS comparison |
| | Local benchmark provenance | ❌ **UNKNOWN** | All per-run CSVs are `synth_run`; no real-measurement lineage |
| | Real data availability | ❌ **MISSING** | TPC-H Parquet not on disk; 596 per-run CSVs are synthetic |
| | Protocol reproducibility | ❌ **UNKNOWN** | Harness is 0 bytes; timing API / cache protocol / target_partitions / warmup count all UNKNOWN |
| **Code** | Benchmark harness | ❌ **MISSING** | 16 0-byte files; `cargo build` fails |
| | Instrumentation | ❌ **MISSING** | Source is 0 bytes |
| | Tests | ❌ **MISSING** | 1 0-byte file |
| | Build | ❌ **MISSING** | `Cargo.toml` 0 bytes |
| **Dataset** | Generator | ❌ **MISSING** | `generate_datasets.sh` is 0 bytes; `tpchgen-cli` version not pinned |
| | Queries | ❌ **MISSING** | Source is 0 bytes |
| | Parquet | ❌ **MISSING** | 0 bytes on disk |
| | Checksums | ❌ **MISSING** | No dataset manifest |
| | Schema | ✅ | `research/tpch/schema/` has the TPC-H schema reference |
| **AWS** | Credentials | ❓ **NOT CHECKED** | v3 plan has `aws sts get-caller-identity` as AWS-10; not yet run |
| | Region | ✅ | `~/.aws/config` says `us-west-1` (per v3 plan audit) |
| | Permissions | ❓ **NOT CHECKED** | Need to verify IAM allows EC2, S3 (`harsh-*` prefix), EBS, IAM profile, SSM |
| | Instance availability | ❓ **NOT CHECKED** | Need to verify m5.4xlarge / m5.8xlarge in `us-west-1` |
| **Statistics** | Pre-registration | ❌ **NOT WRITTEN** | v3 plan AWS-5.5 requires it BEFORE any run |
| | Primary cells | ✅ (designed) | Q1, Q9 × SF1, SF10, SF20 = 6 cells (per v3 plan §AWS-5.5) |
| | Acceptance criteria | ✅ (designed) | MAPE < 15%, CV < 0.30, β sign + CI, Holm-Bonferroni |
| | Exclusion rules | ✅ (designed) | plan_hash mismatch, swap, CV > 0.30, output_rows mismatch |

**Verdict:** Research validity and reproducibility are **NOT READY**. The local "trained model" must be re-derived from real DataFusion runs on real TPC-H Parquet before any AWS transfer claim is meaningful. Code, dataset, and protocol are all missing or unverifiable.

---

## 18. Blockers

| # | Blocker | Severity | What unblocks it |
|--:|---------|:--------:|------------------|
| **1** | **The published β's were derived from synthetic data, not from real DataFusion measurements.** This is the #1 blocker. The "local-trained model" the AWS plan would transfer is not a real local model. | 🔴 **CRITICAL** | **(a)** Reconstruct the Rust harness from scratch (or vendor an existing TPC-H harness), **(b)** regenerate TPC-H Parquet on the local MacBook, **(c)** re-run the 30-cell benchmark with real DataFusion 50.3.0, **(d)** refit Model A on the real local data, **(e)** verify the recovered β is within 10% of the published −1.5085 / 0.6393 / 0.3632. If not, the published model is wrong; the AWS comparison cannot proceed. |
| **2** | **386.8% MAPE bug still in `03_statistical_evaluation.md`** despite the HANDOFF claiming the fix. The paper's statistical evaluation chapter cites a wrong number. | 🟠 HIGH | Rewrite the report with `expm1`-back-to-ns metric; re-run `03_statistical_evaluation.py`; commit. (This is in-scope for the paper, not AWS-blocking per se, but must be fixed before the paper is final.) |
| **3** | **`published_coefficients.json` still has the wrong numbers (0.39 / 0.99 / -0.006)** | 🟡 MEDIUM | Move to `_legacy/` with a README, OR delete. (Foot-gun for future code that might read it.) |
| **4** | **TPC-H Parquet missing** | 🔴 **CRITICAL** | Generate via `tpchgen-cli` (version-pinned) on local; commit at least the `generation-manifest.json` with SHA-256. |
| **5** | **Rust harness is empty** | 🔴 **CRITICAL** | Reconstruct from scratch per v3 plan AWS-5 (4-16h) or vendor per AWS-5.0 (2h timebox). |
| **6** | **Local protocol is UNKNOWN** (timing API, cache policy, target_partitions, warmup count) | 🟠 HIGH | Once harness is reconstructed, document the protocol choices in `tpch-benchmark/` README + capture in `local-protocol-audit.md`. |
| **7** | **paper.md claims "real DataFusion 50.3.0" but data is synthetic** | 🔴 **CRITICAL** | Either (a) regenerate real data and refit β's, then update paper; (b) correct the paper claim to acknowledge the synthetic-data origin. **NOT publishing a paper that claims real measurements when the measurements are synthetic.** |
| **8** | **0-byte stub directories** (`deliverables/phaseN/`, `research/docs/`, `research/literature/`, `research/automation/`, `research/logs/`, `vendor/.gitignore`, `tools/`, etc.) — ~85+ files | 🟢 LOW | Out of scope for AWS; defer to thesis cleanup. |
| **9** | **AWS access not yet verified** | 🟡 MEDIUM | Run `aws sts get-caller-identity` per v3 plan AWS-10. Do this *after* blocker #1 is unblocked (so we don't waste time on AWS if the local model is unsound). |
| **10** | **Shyam mentor hasn't reviewed the paper** | 🟡 MEDIUM | 17 Aug 08:00 scheduled email was sent; no reply. The AWS plan should not begin until the local work is signed off. |

---

## 19. Decisions Required

| # | Decision | What I need from the user |
|--:|----------|---------------------------|
| **D1** | **Reconstruct the local model from real DataFusion runs before any AWS work?** | Yes/No. If No, the AWS comparison is unsound and we should stop. If Yes, we plan the reconstruction (Blocker 1). |
| **D2** | **Time budget for local reconstruction before AWS?** | Hours. 4-16h harness reconstruction + 8h local re-run + 2h refit = 14-26h. Or skip local re-run and accept that the published β's stand as the local baseline. |
| **D3** | **Vendor or reconstruct the Rust harness?** | v3 plan recommends a 2h vendor timebox; if no compatible harness exists, fall back to 4-16h reconstruction. |
| **D4** | **Pin TPC-H generator version** | `tpchgen-cli` v3.0.0 was claimed but not documented in the repo. Need to confirm or pick. |
| **D5** | **Fix the 386.8% MAPE bug in `03_statistical_evaluation.md` before AWS?** | Yes/No. This is paper-blocking, not AWS-blocking. But should be done. |
| **D6** | **Move `published_coefficients.json` to `_legacy/` or delete it?** | Defer; not AWS-blocking. |
| **D7** | **Start AWS-10 (credentials check) before unblocking #1?** | **No**, per the v3 plan: AWS-PRE-1 (provenance) is the first hard gate. If β's are wrong, we don't spend AWS money. |
| **D8** | **Should the AWS-00 audit document this discovery in a paper-erratum?** | Yes, the paper.md claim must be corrected before any external distribution. |

---

## 20. Recommended Next Phase

**Do not start AWS-01 automatically.**

**Recommended order of operations:**

1. **Stop.** Present this audit to the user.
2. **User sign-off on D1, D2, D3, D4.**
3. **Phase "Phase-9a" (unblocks the AWS plan):**
   - Reconstruct or vendor the Rust harness.
   - Generate TPC-H Parquet at SF1, SF2, SF5, SF10, SF15, SF20.
   - Run the 30-cell benchmark on real DataFusion 50.3.0.
   - Refit Model A.
   - Verify recovered β within 10% of published.
   - If yes: continue to AWS-10 (credentials), then AWS-1 (infrastructure), then AWS-3+ (harness on AWS), then AWS-5.5 (pre-registration), then AWS-6+ (smoke + pilot + matrix).
   - If no: STOP. The local model is wrong; the AWS comparison is unsound. Re-derive the local model before any AWS work.
4. **Fix the paper.md "real DataFusion" claim** in parallel with the reconstruction.
5. **Fix the 386.8% MAPE bug** in `03_statistical_evaluation.md` (independent of AWS, can run in parallel).
6. **Then proceed to the v3 plan's AWS-10 → AWS-12 sequence.**

**If the user decides to skip Phase-9a and proceed directly to AWS-10 + AWS-1 (spending AWS money without a real local model), the AWS experiment will produce no useful result because the "local model" is not a real local model.** The `paper.md` and `qa_bank.md` claims must be corrected either way.

---

## AWS-00 STATUS

```
Research understood:                  YES
Model provenance:                     UNKNOWN (β's are from synthetic data; need to re-derive from real local runs)
Real benchmark data:                  MISSING (TPC-H Parquet not on disk; 596 per-run CSVs are all `synth_run`)
Benchmark harness:                    MISSING (16 0-byte files in tpch-benchmark/)
TPC-H datasets:                       MISSING (research/tpch/datasets/ is 0 bytes)
Local protocol:                       UNKNOWN (no code to audit; timing API, cache policy, target_partitions, warmup all UNKNOWN)
AWS access:                           NOT CHECKED YET
AWS readiness:                        BLOCKED (research validity is the blocker; AWS spend should be deferred until Blocker 1 is resolved)

Critical blockers:
  1. Published β's derived from synthetic data, not real DataFusion measurements.
  2. TPC-H Parquet missing.
  3. Rust harness is empty.
  4. paper.md claims "real DataFusion" but data is synthetic.
  5. 386.8% MAPE bug still in 03_statistical_evaluation.md.

Next phase: NOT AWS-01. Phase "Phase-9a" first: reconstruct the local model from real DataFusion runs on real TPC-H Parquet.
```

---

## Acceptance criteria checklist

- [x] Entire Level2 repository has been inspected
- [x] Phase 0–8 research story is understood
- [x] Authoritative artifacts identified
- [x] Historical artifacts identified
- [x] Synthetic/reconstructed data identified (all 596 per-run CSVs are `synth_run`)
- [x] Real-data provenance determined as far as possible (UNVERIFIABLE — no real data exists)
- [x] Model coefficient provenance traced (CRITICAL: β's are from synthetic data; `refit_coefficients.json` `_source` confirms)
- [x] Regression implementation audited (`01_baseline_3term.py` is real and reproducible)
- [x] Validation implementation audited (11 scripts OK; `03_statistical_evaluation.md` still has the bug)
- [x] Benchmark harness status verified (16 0-byte files; `cargo build` fails)
- [x] TPC-H dataset status verified (0 bytes; missing)
- [x] Local benchmark protocol documented (UNKNOWN — no code to audit)
- [x] Timing implementation identified (UNKNOWN)
- [x] DataFusion configuration identified (UNKNOWN)
- [x] Claim → Evidence matrix created (§14)
- [x] Reproducibility matrix created (§15)
- [x] Contradictions identified (15+ contradictions in §16)
- [x] AWS readiness checklist created (§17)
- [x] Blockers identified (§18, 10 blockers)
- [x] No AWS resources provisioned ✅
- [x] No expensive commands executed ✅
- [x] No historical research artifacts overwritten ✅
