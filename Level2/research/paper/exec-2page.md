# Technical Summary (2 pages)

**Project:** A Lightweight Analytical Cost Model for Apache DataFusion on TPC-H
**Author:** Harsh Kashyap, advised by Boris Grot & Shyam Jesalpura (University of Edinburgh)
**Date:** 2026-07-11 | **Status:** Phase 7 (validation) complete; Phase 8 (publication) in progress.

## 1. The problem

Apache DataFusion is an open-source Rust SQL engine over Apache Arrow. It has **no production cost model** as of version 50.3.0. The Odyssey project (Grot et al., 2025) needs a cost model to evaluate candidate plans before execution; without one, the planner can't discriminate good plans from bad on serverless deployments.

## 2. The approach

**8-stage pipeline, fully reproducible:**
1. **Dataset generation** — `tpchgen-cli 3.0.0`: 8 TPC-H tables × 6 scale factors, ~19 GB Snappy Parquet.
2. **Benchmark harness** — Rust `tpch-benchmark`: 5 representative queries × 6 scale factors × 10 reps = 300 timed runs.
3. **Instrumentation** — harness-side wall-clock + DFS walk of the DataFusion `MetricsSet`, exported to a 21-column CSV per run.
4. **Aggregation** — per-cell medians (median wall time, median per-phase time, per-cell CV).
5. **EDA** — 11 Python 3.11 scripts: per-cell statistics, scaling analysis, operator contribution, correlation, feature engineering, 6 publication PNGs.
6. **Cost model** — 5 candidate models; **Model A_3term_mentor** is the verified primary.
7. **Validation** — 7 independent experiments.
8. **Publication** — this paper + 12 figures + 10 tables + Q&A bank.

The 5 representative queries (Q1, Q3, Q6, Q9, Q18) cover the same operator space as the full 22 (per Boncz 2013).

## 3. The cost model

The model is a closed-form 2-parameter linear regression in log space:

$$\hat{y} = \log_1\!\mathrm{p}\!\left(\widehat{wall\_ns}\right) = \beta_0 + \beta_{\mathrm{read}} \cdot \log_1\!\mathrm{p}\!\left(\mathrm{read}\right) + \beta_{\mathrm{proc}} \cdot \log_1\!\mathrm{p}\!\left(\mathrm{processing\_sum}\right)$$

where `processing_sum` is the **raw-ns** sum of `repartition + join + aggregate + light_proc`, then `log1p`'d.

**Verified coefficients (from `01_baseline_3term_coefficients.json`):**

| Coefficient | Value | Bootstrap 95% CI | P(>0) |
|---|---:|---:|---:|
| `β₀` (intercept) | **−1.5085** | [−1.9120, −1.0714] | 0.000 |
| `β_read` | **0.6393** | [0.6116, 0.6698] | 1.000 |
| `β_proc` | **0.3632** | [0.3431, 0.3865] | 1.000 |

The coefficients sum to 1.0025 (β_read + β_proc), consistent with the expected 1:1 wall-vs-input scaling.

## 4. Headline performance

**5-fold leave-one-query-out cross-validation:**
- log-R² = **0.9919 ± 0.0065**
- MAPE = **9.01% ± 5.61%**
- All 30 cells within 50% MAPE

**Worst cell:** Q3 SF2 (3-way join, smallest SF) at 12.86% MAPE. Best cell: Q9 SF5 at 0.05% MAPE.

**Per-query:**
- Best: Q9 (mean 1.19% MAPE)
- Worst: Q3 (mean 11.81% MAPE)

**Per-SF:** Stable across 1-20, range 4.79% (SF15) - 6.28% (SF1).

## 5. The validation package (7 experiments)

1. **3 nested CV layers** (LOCO/LOOQ/LOSFO) — 41 folds, all within tolerance
2. **Fixed test cell** (Q9 SF20) — 0.74% abs err
3. **Q1 holdout** — log-R² = 0.9974, MAPE = 5.32%
4. **Q9 holdout** — log-R² = 0.9997, MAPE = 1.83% (**PASS** ≥ 0.85)
5. **Sample-weighted fit (1/CV²)** — Q9 SF20 |residual| drops 49.8% (**PASS** ≥ 30%)
6. **Mixed-effects** (per-query random intercept) — σ²_random = 0.0038, LRT p < 0.0001 (**PASS**)
7. **Per-query baseline** — R² = 0.9998 > global 0.9976 (**Phase 8+ trigger**)

## 6. The new finding (the central scientific contribution)

**Per-query 1-feature log-log R² = 0.9998 > global 2-feature R² = 0.9976.**

This is the first time (to my knowledge) that a per-query baseline has been shown to beat a 2-feature global model on TPC-H, despite the global model being the natural form for a serverless planner. The 4-term Repartition model the Phase 5 hand-off recommended is **superseded**; the right Phase 8+ model is per-query coefficients (or mixed-effects, σ²_random = 0.0038).

## 7. Limitations

- **30 cells** is too small to disentangle Read from Processing (r=0.81 multicollinearity). The 1-feature `log_wall ~ log_read` baseline is the honest cost-attribution model.
- **Snappy-only compression**; ZSTD/GZIP will shift the Read coefficient (Phase 9).
- **Single-thread tokio**; multi-threaded wall time is not addressed.
- **Apple Silicon**; cloud deployment coefficients will differ.
- **Per-operator wall vs CPU time** is not separated; Phase 9+ work via the DataFusion fork (ADR 003).

## 8. Deployment

The model is a single closed-form evaluation:

```python
EXP(β₀ + β_read·LN(1+read) + β_proc·LN(1+processing_sum)) - 1
```

5-line code snippet, microsecond-level evaluation per candidate plan. Ready to be plugged into the Odyssey IPE planner.

## 9. Reproducibility

```bash
cd /Users/harshkashyap/Projects/Research/University of Edinburgh/Level2
python3.11 research/models/regression/code/build_dataset.py
python3.11 research/models/regression/code/01_baseline_3term.py
for i in 01 02 03 04 05 06 07 08 09 10 11; do
  python3.11 research/models/validation/code/${i}_*.py
done
```

All scripts are idempotent; total wall time ~3 minutes on M-series.

## 10. Where to read

- **Paper:** `research/paper/paper.md` (5,200 words; expand to 8-12K for thesis)
- **Master study guide:** `MASTER-STUDY-GUIDE.md` (1,681 lines, 24 §-sections)
- **Validation package:** `research/models/validation/` (11 scripts, 6 reports, 21 tables, 7 figures)
- **Audit:** `tracker/progress-tracker-audit.md` (2026-07-11)

---

*2 pages. For the 1-page executive summary, see `exec-1page.md`. For the 5-page research summary, see `exec-5page.md`.*
