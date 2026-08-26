---
title: "A Lightweight Analytical Cost Model for Apache DataFusion on TPC-H: Phase 6-7 Validation"
audience: "Thesis defense committee"
duration: "30-45 minutes"
date: "2026-07-11"
status: "Working draft"
---

# Thesis defense — 30-45 minutes

**Audience:** Thesis committee (Boris Grot + Shyam Jesalpura + external examiner)
**Duration:** 35 min talk + 20 min Q&A
**Goal:** present the full research arc, defend the methodology, demonstrate reproducibility, and respond to committee questions.

## Part 1 — Motivation & background (8 min)

### Slide 1.1 — Title (30 sec)

**A Lightweight Analytical Cost Model for Apache DataFusion on TPC-H**
*Phase 6 (modelling) + Phase 7 (validation)*
Harsh Kashyap, advised by Boris Grot & Shyam Jesalpura
University of Edinburgh, July 2026

### Slide 1.2 — The cost-model problem (1 min)

Modern analytical databases rely on cost-based query optimizers. The optimizer's cost model is a *prediction* of how long a candidate plan will take. Three constraints: fast (planner invokes thousands of times), accurate (discriminate good from bad plans), maintainable (engine evolves).

DataFusion has no production cost model as of 50.3.0.

### Slide 1.3 — Odyssey (1 min)

The Odyssey project (Grot et al., 2025) introduces a serverless-native query planner with IPE (Incremental Pareto Boundary Search). It needs cost terms T0–T3 to evaluate plans before execution. **This thesis is the empirical core of the cost-model work for Odyssey.**

### Slide 1.4 — Level 1 baseline (1 min)

Level 1 was a 704-pair ridge regression on synthetic Parquet, log-R² ≈ 0.81. Proof of concept. Level 2 swaps synthetic for real DataFusion + TPC-H.

### Slide 1.5 — Research questions (1 min)

1. Can a 3-term analytical form fit real DataFusion 50.3.0 timings on TPC-H?
2. How does the model generalise across queries and scale factors?
3. What are the limitations of the simple form?
4. What is the right next model?

### Slide 1.6 — Contributions (1.5 min)

- **30-cell reproducible dataset** (5 queries × 6 SFs × 10 reps)
- **Verified 3-term model** with bootstrap CIs
- **7-experiment validation package**
- **The Phase 7.10 finding:** per-query coefficients beat the global 2-feature form

## Part 2 — Methodology (10 min)

### Slide 2.1 — Pipeline overview (1 min)

8 stages, each idempotent: dataset gen → benchmark harness → instrumentation export → aggregation → EDA → modelling → validation → publication.

### Slide 2.2 — TPC-H subset (1 min)

5 representative queries (Q1, Q6, Q3, Q9, Q18) per Boncz 2013. Cover the same operator space as the full 22.

### Slide 2.3 — DataFusion 50.3.0 (1 min)

Logical plan → optimised plan → physical plan → RecordBatch stream. MetricsSet on every operator.

### Slide 2.4 — Instrumentation strategy (1.5 min)

Harness-side wall-clock + MetricsSet walk. No DataFusion fork (ADR 003). 21-column CSV per run.

### Slide 2.5 — Per-cell per-phase medians (1 min)

The Phase 5 → 6 self-discovery: the `per-operator-medians.csv` table is across-SF; need per-cell per-phase medians from per-run CSVs. `build_dataset.py` does the right thing.

### Slide 2.6 — The 3-term model (1.5 min)

$\hat{y} = \beta_0 + \beta_{\text{read}} \cdot \log_1\text{p}(\text{read}) + \beta_{\text{proc}} \cdot \log_1\text{p}(\text{processing\_sum})$

Why log1p: handles zero features (Q1 has no Join). OLS closed-form.

### Slide 2.7 — Multicollinearity caveat (1 min)

r = 0.81 between log_read and log_processing_sum. Joint identification, not individual. 1-feature baseline for cost attribution.

### Slide 2.8 — Validation methodology (1 min)

7 independent experiments: 3 nested CV layers, fixed test cell, Q1+Q9 holdouts, sample-weighted, mixed-effects, per-query baseline, bootstrap CIs.

## Part 3 — Results (10 min)

### Slide 3.1 — The verified coefficients (1 min)

β₀ = −1.5085, β_read = 0.6393, β_proc = 0.3632. All CIs exclude 0 at 2.5% level.

### Slide 3.2 — Headline numbers (1 min)

LOOQ log-R² = 0.9919 ± 0.0065, MAPE = 9.01% ± 5.61%, all 30 cells within 50%.

### Slide 3.3 — Per-cell performance (1 min)

[fig04: heatmap, fig05: wall vs SF, fig06: operator contribution]

### Slide 3.4 — Predicted vs actual (1 min)

[fig07: scatter with PI band]

### Slide 3.5 — Q1 + Q9 holdouts (1 min)

Q1: log-R² = 0.9974, MAPE = 5.32%. Q9: log-R² = 0.9997, MAPE = 1.83%. Both exceed roadmap criteria.

### Slide 3.6 — Sample-weighted fit (1 min)

Q9 SF20 |resid| drops 49.8% (1/CV² weighting). 49.8% > 30% roadmap criterion.

### Slide 3.7 — Mixed-effects model (1 min)

σ²_random = 0.0038, LRT p < 0.0001 vs OLS. Per-query random intercepts: Q9 +0.13, Q18 −0.19.

### Slide 3.8 — Per-query finding (2 min, **the centrepiece**)

Per-query 1-feature R² = 0.9998 > global 2-feature R² = 0.9976. The 4-term Repartition model is superseded; the right Phase 8+ model is per-query coefficients (or mixed-effects).

### Slide 3.9 — Bootstrap CIs (1 min)

[fig11: 1000 resamples, all CIs exclude 0]

## Part 4 — Discussion & limitations (5 min)

### Slide 4.1 — Why 3-term beats 4-term (1 min)

4-term overfits because Q1 has no Repartition. 3-term smooths the sparsity.

### Slide 4.2 — Threats to validity (1 min)

Internal (30 cells), External (Snappy + Apple Silicon), Construct (opaque "Read"), Conclusion (per-query > global).

### Slide 4.3 — The 4 things that need follow-up (1 min)

Per-query coefficients, B–G re-run, Rust crate reconstruction, TPC-H dataset regeneration.

### Slide 4.4 — The central lesson (1 min)

The cost model is **predictive** (log-R² = 0.992), not **attributive** (multicollinearity). For prediction, the 3-term form is the right level of aggregation. For attribution, use the 1-feature baseline.

### Slide 4.5 — What this enables (1 min)

The Odyssey planner can now use T0 (read time) and T1 (processing time) as cost terms. The deployment is a 5-line code snippet.

## Part 5 — Conclusion (2 min)

### Slide 5.1 — Summary (1 min)

We have built, validated, and stress-tested a 3-parameter cost model for Apache DataFusion 50.3.0 on TPC-H. The model is ready to be deployed in the Odyssey planner. The next iteration is per-query coefficients.

### Slide 5.2 — Future work (1 min)

Phase 8+ (per-query), Phase 9 (ZSTD/GZIP, fork), Phase 10 (serverless deployment).

## Q&A — 20 minutes

Anticipated committee questions (see `qa_bank.md` for full bank):

1. **"Why is β_read = 0.6393 (and not 0.99, which the prior docs claimed)?"** — 0.99 is the aspirational number from `published_coefficients.json`; 0.6393 is the verified re-fit. The CI excludes 0.99. See `MASTER-STUDY-GUIDE.md §22.1`.
2. **"Why does the 3-term beat the 4-term?"** — Multicollinearity + small sample. 3-term is the right level of aggregation for n=30.
3. **"Is the multicollinearity a problem?"** — For prediction, no. For attribution, yes. The 1-feature baseline is the honest cost-attribution model.
4. **"Why TPC-H and not a custom benchmark?"** — TPC-H is the academic standard; you get to compare to every other cost-model paper.
5. **"Is the model deployable?"** — Yes, 5-line code snippet. Closed form.
6. **"What is the contribution beyond Level 1?"** — Real DataFusion + 7-experiment validation + the per-query finding. Level 1 was 0.81 log-R² on synthetic; Level 2 is 0.99 on real.
7. **"What are the limitations?"** — 30 cells, Snappy-only, single-thread, Apple Silicon. Multicollinearity. Per-operator wall not separated from CPU time.
8. **"What is the next step?"** — Per-query coefficients (Phase 8+), then ZSTD/GZIP variants (Phase 9), then serverless deployment (Phase 10).
