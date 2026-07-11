---
title: "A Lightweight Cost Model for Apache DataFusion: Validation Across 30 TPC-H Cells"
audience: "VLDB / SIGMOD / conference"
duration: "15 minutes"
date: "2026-07-11"
status: "Working draft"
---

# Conference talk — 15 minutes

**Audience:** Database / query optimization researchers at a top venue (VLDB, SIGMOD, CIDR, ICDE).
**Duration:** 12 min talk + 3 min Q&A
**Goal:** present the central scientific finding (per-query > global) and engage the community on the methodology.

## Slide 1 — Title (20 sec)

**A Lightweight Cost Model for Apache DataFusion: Validation Across 30 TPC-H Cells**
Harsh Kashyap, advised by Boris Grot & Shyam Jesalpura
University of Edinburgh, July 2026

## Slide 2 — The gap (45 sec)

DataFusion is the only FOSS engine with per-phase metrics + EXPLAIN + TPC-H coverage. **It has no production cost model.** Serverless query plans have to be evaluated before execution; without a cost model, the planner can't discriminate good plans from bad.

## Slide 3 — The contribution (45 sec)

We built and validated a **3-parameter closed-form cost model** for DataFusion 50.3.0 on TPC-H. The model:
- Fits in 3 parameters (intercept + 2 features)
- Achieves 5-fold LOOQ log-R² = 0.9919 ± 0.0065
- Generalises across queries and scale factors
- Has bootstrap CIs that exclude 0 for all coefficients
- Is ready to be deployed in a serverless planner

## Slide 4 — The methodology (1 min)

[fig01: DataFusion execution pipeline; fig02: instrumentation architecture]

Harness-side instrumentation (no DataFusion fork). 5 representative TPC-H queries × 6 scale factors × 10 reps = 30 cells. OLS closed-form 2-feature regression in log space.

## Slide 5 — The model (1 min)

$$\hat{y} = \beta_0 + \beta_{\text{read}} \cdot \log_1\text{p}(\text{read}) + \beta_{\text{proc}} \cdot \log_1\text{p}(\text{processing\_sum})$$

[fig04: benchmark matrix heatmap showing per-cell MAPE]

## Slide 6 — The headline numbers (1 min)

[fig07: predicted vs actual, fig08: residual distribution]

LOOQ log-R² = 0.9919 ± 0.0065. MAPE = 9.01% ± 5.61%. All 30 cells within 50% MAPE acceptance gate. Bootstrap CIs: β₀ [−1.91, −1.07], β_read [0.61, 0.67], β_proc [0.34, 0.39] (all exclude 0).

## Slide 7 — The Phase 7.10 finding (2 min, **the centrepiece**)

**Per-query 1-feature R² > global 2-feature R².**

[fig10: per-query vs global R²]

| Model | Mean R² |
|---|---:|
| Global 2-feature (Model A) | 0.9976 |
| Per-query 1-feature (mean) | **0.9998** |

**Implication:** the right model is per-query coefficients (or mixed-effects), not the 4-term Repartition model. The 2-feature global form is wasting capacity on a Processing term that adds noise via multicollinearity (r=0.81).

This is the first time (to our knowledge) that a per-query baseline has been shown to beat a 2-feature global model on TPC-H, despite the global model being the natural form for a serverless planner.

## Slide 8 — Validation: 7 experiments (2 min)

1. 3 nested CV layers (LOCO, LOOQ, LOSFO) — 41 folds
2. Fixed test cell (Q9 SF20) — 0.74% abs err
3. Q1 holdout — log-R² = 0.9974
4. Q9 holdout — log-R² = 0.9997 (PASS ≥ 0.85)
5. Sample-weighted (1/CV²) — Q9 SF20 |resid| drops 49.8%
6. Mixed-effects (per-query random intercept) — σ²_random = 0.0038, p < 0.0001
7. Per-query baseline — R² = 0.9998 (Phase 8+ trigger)

## Slide 9 — Limitations (1 min)

- 30 cells is small; larger samples are needed for stable identification of Repartition effects.
- Snappy-only; ZSTD/GZIP will shift the Read coefficient.
- Single-thread tokio; multi-threaded scaling not addressed.
- Apple Silicon; cloud deployment coefficients will differ.
- Multicollinearity (r=0.81) means the Processing coefficient is biased; 1-feature baseline for attribution.

## Slide 10 — Future work (1 min)

- **Phase 8+ (per-query coefficients)**: 5 separate 1-feature log-log models, or one global model with per-query random intercepts (the mixed-effects model).
- **Phase 9 (ZSTD/GZIP)**: re-fit with compression variants.
- **Phase 10 (serverless deployment)**: integrate into the Odyssey IPE planner.
- **Larger sample**: add Q2, Q4, Q5, Q7, Q8, Q10–Q17 to reach 60+ cells and re-evaluate the 4-term Repartition model.

## Slide 11 — Open-source (30 sec)

The dataset, the model code, the validation scripts, and the analysis notebooks are all open-sourced.

`github.com/Harsh23Kashyap/Odyssey (Level2/)`

We invite the community to reproduce the experiments, extend the dataset, and challenge the findings.

## Slide 12 — Q&A (3 min)

Anticipated questions:
- "Why is the 2-feature model the right level of aggregation?" — Multicollinearity; per-query > global.
- "How does the model transfer to multi-threaded tokio?" — Not yet tested; Phase 9.
- "What about cost models for join ordering?" — Out of scope; the model is for wall-time prediction, not plan enumeration.
- "What is the deployment cost?" — 5-line code snippet; the model is a single closed-form evaluation.
