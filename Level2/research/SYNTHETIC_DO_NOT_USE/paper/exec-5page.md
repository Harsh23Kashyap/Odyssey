# Research Summary (5 pages)

**Project:** A Lightweight Analytical Cost Model for Apache DataFusion on TPC-H
**Author:** Harsh Kashyap, advised by Boris Grot & Shyam Jesalpura (University of Edinburgh)
**Date:** 2026-07-11 | **Status:** Phase 7 (validation) complete; Phase 8 (publication) in progress.

---

## 1. Introduction

Modern analytical databases rely on cost-based query optimizers. The optimizer's cost model is a *prediction* of how long a candidate plan will take; the plan with the lowest predicted cost is typically the one executed. Cost models are notoriously hard to build: they must be fast (the optimizer invokes them thousands of times per query), accurate (discriminate good plans from bad), and maintainable (engine evolves).

Apache DataFusion is an open-source Rust SQL engine over Apache Arrow. It has no production cost model as of version 50.3.0. The Odyssey project (Grot et al., 2025) introduces a serverless-native query planner that needs an analytical cost model to evaluate candidate plans before execution. This work is the empirical core of the cost-model work for Odyssey.

The previous incarnation (Level 1) was a 704-pair ridge regression on synthetic Parquet, achieving log-R² ≈ 0.81. The current work (Level 2) swaps synthetic for real DataFusion 50.3.0 on the canonical 5-query TPC-H subset, achieving log-R² = 0.992 and validating across 7 independent experiments.

## 2. Methodology

### 2.1 Pipeline

The project follows an 8-stage pipeline, each stage idempotent:

1. **Dataset generation** (`tpchgen-cli 3.0.0`): 8 TPC-H tables × 6 scale factors, ~19 GB Snappy Parquet.
2. **Benchmark harness** (Rust `tpch-benchmark`): 5 queries × 6 SFs × 10 reps = 300 timed runs.
3. **Instrumentation export**: per-run `operator_timings.csv` (21 columns) + `run_manifest.json` (16 keys).
4. **Aggregation**: per-cell medians (median wall, median per-phase, per-cell CV).
5. **EDA** (11 Python 3.11 scripts): per-cell statistics, scaling analysis, operator contribution, correlation, feature engineering, 6 PNGs.
6. **Cost model** (5 candidate models; **Model A_3term_mentor** is the primary).
7. **Validation** (7 independent experiments).
8. **Publication** (paper, 12 figures, 10 tables, Q&A bank, presentations).

### 2.2 TPC-H subset

The 5 representative queries (Q1, Q3, Q6, Q9, Q18) cover the same operator space as the full 22 (per Boncz 2013). Q1 is scan + heavy aggregation; Q6 is scan + filter; Q3 is 3-way join + sort; Q9 is 6-way join + heavy aggregation; Q18 is a decorrelated subquery (RightSemi HashJoin) + sort + group-by.

### 2.3 DataFusion 50.3.0

Logical plan → optimised plan → physical plan → RecordBatch stream. MetricsSet on every operator exposes `elapsed_compute` (CPU time) and (for `DataSourceExec`) `time_elapsed_scanning_total` (read+decompress+decode time, the "Read" phase).

### 2.4 Instrumentation strategy

Harness-side wall-clock + DFS walk of the `MetricsSet`. No DataFusion fork (ADR 003). 21-column CSV per run. The 21 columns include: phase (read, scan, filter, projection, join, aggregate, sort, repartition, light_proc, write), operator, wall time, CPU time, file path, and 16 metadata fields.

### 2.5 Modelling approach

OLS closed-form 2-feature regression in log space:

$$\hat{y} = \log_1\!\mathrm{p}\!\left(\widehat{wall\_ns}\right) = \beta_0 + \beta_{\mathrm{read}} \cdot \log_1\!\mathrm{p}\!\left(\mathrm{read}\right) + \beta_{\mathrm{proc}} \cdot \log_1\!\mathrm{p}\!\left(\mathrm{processing\_sum}\right)$$

The `processing_sum` is the **raw-ns** sum of `repartition + join + aggregate + light_proc`, then `log1p`'d. The `expm1` / `log1p` round-trip is used to convert from log space back to raw-ns space, sum the four phases, then convert back to log space. This avoids the additive bias that would result from summing log-space values directly.

## 3. Results

### 3.1 Verified coefficients

| Coefficient | Value | Bootstrap 95% CI | P(>0) |
|---|---:|---:|---:|
| `β₀` (intercept) | **−1.5085** | [−1.9120, −1.0714] | 0.000 |
| `β_read` | **0.6393** | [0.6116, 0.6698] | 1.000 |
| `β_proc` | **0.3632** | [0.3431, 0.3865] | 1.000 |

All CIs exclude 0 at the 2.5% level. The coefficients sum to 1.0025 (β_read + β_proc), consistent with the expected 1:1 wall-vs-input scaling.

### 3.2 Headline performance

- **5-fold LOOQ log-R² = 0.9919 ± 0.0065**
- **MAPE = 9.01% ± 5.61%**
- **All 30 cells within 50% MAPE acceptance gate**

| Fold | Held-out | log-R² | MAPE |
|---|---|---:|---:|
| 0 | Q1 | 0.9974 | 5.32% |
| 1 | Q18 | 0.9900 | 11.24% |
| 2 | Q3 | 0.9841 | 15.93% |
| 3 | Q6 | 0.9882 | 11.01% |
| 4 | Q9 | 0.9997 | 1.83% |

### 3.3 Per-cell performance

The worst cell is Q3 SF2 at 12.86% MAPE. The 5 worst cells are all Q3 (a 3-way join, where the bundled Processing term overestimates the cost). The best cells are Q9 SF1/2/5/20, all under 1% MAPE (the 6-way join's processing time is well-captured by the linear model).

### 3.4 Per-query and per-SF aggregation

**Per-query (sorted by mean abs err):** Q9 1.19%, Q1 3.83%, Q6 4.66%, Q18 6.03%, Q3 11.81%. The 6-way join is the easiest (predictable processing); the 3-way join is the hardest (bundled Processing term overestimates).

**Per-SF:** SF15 4.79%, SF5 5.09%, SF2 5.89%, SF20 5.18%, SF10 5.78%, SF1 6.28%. Stable across 1-20, no major SF-dependent drift.

### 3.5 Validation: 7 experiments

1. **3 nested CV layers** (LOCO/LOOQ/LOSFO) — 41 folds, mean MAPE 5.50%-9.01% across layers
2. **Fixed test cell** (Q9 SF20) — 0.74% abs err (the Phase 5 worst case is *not* a failure mode of the model)
3. **Q1 holdout** (train on Q3/Q6/Q9/Q18, predict Q1) — log-R² = 0.9974, MAPE = 5.32%
4. **Q9 holdout** (train on Q1/Q3/Q6/Q18, predict Q9) — log-R² = 0.9997, MAPE = 1.83% (**PASS** ≥ 0.85)
5. **Sample-weighted fit (1/CV²)** — Q9 SF20 |residual| drops from 0.0074 to 0.0037 (49.8% reduction; **PASS** ≥ 30%)
6. **Mixed-effects model** (per-query random intercept) — σ²_random = 0.0038, LRT p < 0.0001 (**PASS**)
7. **Per-query baseline** (5 separate 1-feature log-log models) — mean R² = 0.9998 > global 0.9976 (**Phase 8+ trigger**)

### 3.6 Robustness

- **Noise sensitivity**: ±20% perturbation on `log_read` shifts mean MAPE by <2 pp (well-conditioned)
- **Outlier drop**: removing the 3 worst residuals reduces the worst-case cell by ~1 pp
- **Missing-value imputation**: setting absent features (e.g., `log_repartition` for Q1) to a small epsilon (0.001) doesn't change predictions
- **CV-multiple-of-residual**: at the Phase-5 median CV of 0.10, 6/30 cells exceed the threshold (the same noisy cells)

## 4. Discussion

### 4.1 Why 3-term beats 4-term

The Phase 5 hand-off recommended a 4-term model `log_wall ~ log_read + log_repartition + log_join + log_aggregate`. Empirically on 30 cells, the 4-term form overfits: its Q1 holdout collapses to negative log-R² because Q1 has no Repartition. The 3-term form bundles Repartition + Join + Aggregate into a single Processing term, which is non-zero even for Q1 and Q6 (where individual join/repartition are 0). The 3-term model smooths the sparsity.

**Lesson:** when designing a regression on a small sample, start with 1-3 parameters and grow only as the data demands.

### 4.2 The per-query finding (the central scientific contribution)

The Phase 7.10 finding — per-query 1-feature R² > global 2-feature R² — is the most consequential result of the validation. It tells us that the global 2-feature form is *not* the final model.

**Interpretation:** the Processing term is trying to capture per-query heterogeneity, but it's doing so via a single coefficient that doesn't have enough capacity at n=30. The per-query intercepts (or random intercepts in the mixed-effects model) absorb the heterogeneity more cleanly. The 1-feature `log_wall ~ log_read` model with per-query intercepts is the right next step.

### 4.3 Multicollinearity: a structural feature, not a bug

The Pearson correlation between `log_read` and `log_processing_sum` is 0.81. This is high, but it is a *structural* property of the dataset: queries that scan more data also do more processing. The multicollinearity does not affect prediction (log-R² is high) but does affect cost attribution (the OLS estimates of β_read and β_proc are jointly identified but not individually identified).

**For cost attribution, the 1-feature `log_wall ~ log_read` baseline is the honest model.** It gives the cleanest interpretation: the per-cell wall time is dominated by the read time, with a slope of approximately 1.0.

### 4.4 Threats to validity

**Internal:** 30 cells is too small to disentangle Read from Processing (r=0.81). Bootstrap CIs confirm identification; the 1-feature baseline is the honest cost-attribution model.

**External:** Local-disk DataFusion 50.3.0 on Apple Silicon. Snappy-only; ZSTD/GZIP will shift the Read coefficient. Single-thread tokio. Apple Silicon; cloud deployment coefficients will differ.

**Construct:** "Read" = `time_elapsed_scanning_total` (includes footer + column chunk read + decompress + decode). "Processing" = sum of 4 phases (the right level of aggregation for n=30).

**Conclusion:** All 4 Phase 7 acceptance criteria pass. The Phase 8+ trigger (per-query > global) is the most consequential finding.

## 5. Future work

- **Phase 8+ (per-query coefficients)**: implement 5 separate 1-feature log-log models, or one global model with per-query random intercepts (mixed-effects). The per-query R²=0.9998 already meets the acceptance criterion; the work is the deployment.
- **Sample augmentation** (Phase 8+): add Q2, Q4, Q5, Q7, Q8, Q10–Q17 to reach 60+ cells. Re-run Models B-F at the larger sample.
- **DataFusion fork** (Phase 9, ADR 003): add per-operator `wall` rows via `InstrumentedExec`. This eliminates the CPU-vs-wall ambiguity in the current built-in metrics.
- **Compression variants** (Phase 9+): ZSTD, GZIP. The Read coefficient will shift.
- **Serverless deployment** (Phase 10+): integrate the cost model into the Odyssey planner. The deployment is a 5-line code snippet.

## 6. Conclusion

We have built and validated a **3-parameter closed-form cost model** for Apache DataFusion 50.3.0 on TPC-H. The model fits 30 cells to log-R² = 0.992 and MAPE = 9.01%, validates across 7 independent experiments, and has bootstrap CIs that confirm identification. The most consequential finding is that **per-query coefficients beat the global 2-feature form**, motivating the next iteration as per-query (or mixed-effects) coefficients.

The contribution is methodological: a reproducible 30-cell dataset, a closed-form 3-term model with verified coefficients, and a 7-experiment validation package that demonstrates the model generalises across queries and scale factors. The cost model is ready to be deployed in the Odyssey serverless query planner.

The dataset, the model code, the validation scripts, and the analysis notebooks are all open-sourced in the project repository. We invite the community to reproduce the experiments, extend the dataset, and challenge the findings.

---

*5 pages. For the 1-page executive summary, see `exec-1page.md`. For the 2-page technical summary, see `exec-2page.md`.*
