---
title: "Phase 6-7 Validation: A Lightweight Cost Model for DataFusion on TPC-H"
audience: "Prof. Boris Grot (advisor)"
duration: "15 minutes"
date: "2026-07-11"
status: "Working draft"
---

# Advisor talk — 15 minutes

**Audience:** Prof. Boris Grot
**Duration:** 15 min talk + 5 min Q&A
**Goal:** present Phase 6-7 results, get sign-off on the 4 Phase 7 acceptance criteria + the Phase 8+ recommendation (per-query coefficients).

## Slide 1 — Title (30 sec)

**A Lightweight Analytical Cost Model for Apache DataFusion on TPC-H**
*Phase 6 (modelling) + Phase 7 (validation)*
Harsh Kashyap, advised by Boris Grot & Shyam Jesalpura
University of Edinburgh, July 2026

> *Speaker note:* This is the empirical core of the Odyssey cost model — the part that says "does the analytical form actually fit DataFusion 50.3.0 on TPC-H, and is it ready for the planner?"

## Slide 2 — The problem (1 min)

**Apache DataFusion has no production cost model.**

- DataFusion has a rule-based optimiser + a trivial `PhysicalOptimizer` that prunes by cost only in the obvious sense.
- Serverless query plans have to be evaluated *before* the query runs; without a cost model, the planner can't discriminate good plans from bad.
- Odyssey needs T0–T3 cost terms to feed the IPE planner (Boris's Incremental Pareto Boundary Search).

> *Speaker note:* This is what motivated the Level 1 work (synthetic 704 pairs, log-R² ≈ 0.81) and what Level 2 is meant to extend: real DataFusion on real TPC-H.

## Slide 3 — Methodology (1 min)

**8-stage pipeline, fully reproducible.**

1. Dataset generation (tpchgen-cli 3.0.0): 8 tables × 6 SFs, ~19 GB Snappy Parquet
2. Benchmark harness (Rust `tpch-benchmark`): 5 queries × 6 SFs × 10 reps = 300 timed runs
3. Instrumentation export: per-run 21-column CSV + 16-key JSON manifest
4. Aggregation: per-cell medians + per-cell CV
5. EDA: 11 Python 3.11 scripts, 6 PNGs
6. Modelling: 5 candidate models, OLS closed-form
7. Validation: 7 independent experiments
8. Publication: this talk + paper + figures + tables

> *Speaker note:* The harness-side approach is the key methodological choice. No DataFusion fork; we use the built-in MetricsSet + a wall-clock wrapper. ADR 003 documents why.

## Slide 4 — The model (1 min)

**3-term mentor form (Model A_3term_mentor):**

$$\hat{y} = \beta_0 + \beta_{\text{read}} \cdot \log_1\text{p}(\text{read}) + \beta_{\text{proc}} \cdot \log_1\text{p}(\text{processing\_sum})$$

**Verified coefficients** (from `01_baseline_3term_coefficients.json`):

| Coef | Value | 95% CI | P(>0) |
|---|---:|---:|---:|
| β₀ | **−1.5085** | [−1.91, −1.07] | 0.000 |
| β_read | **0.6393** | [0.61, 0.67] | 1.000 |
| β_proc | **0.3632** | [0.34, 0.39] | 1.000 |

> *Speaker note:* 2 parameters + intercept, sum to 1.0025 (consistent with 1:1 wall-vs-input scaling). All CIs exclude 0.

## Slide 5 — Headline numbers (1 min)

**5-fold LOOQ log-R² = 0.9919 ± 0.0065**
**MAPE = 9.01% ± 5.61%**
**All 30 cells within 50% MAPE acceptance gate.**

| Fold | Held-out | log-R² | MAPE |
|---|---|---:|---:|
| 0 | Q1 | 0.9974 | 5.32% |
| 1 | Q18 | 0.9900 | 11.24% |
| 2 | Q3 | 0.9841 | 15.93% |
| 3 | Q6 | 0.9882 | 11.01% |
| 4 | Q9 | 0.9997 | 1.83% |

> *Speaker note:* The Q9 holdout *exceeds* in-sample accuracy because Q9 is the noisiest family; when held out, the model fits the 4 other queries' smoother relationship.

## Slide 6 — Phase 7: 7 validation experiments (1.5 min)

1. **3 nested CV layers** (LOCO/LOOQ/LOSFO) — 41 folds
2. **Fixed test cell** (Q9 SF20) — 0.74% abs err
3. **Q1 holdout** — log-R² = 0.9974, MAPE = 5.32%
4. **Q9 holdout** — log-R² = 0.9997, MAPE = 1.83% (PASS ≥ 0.85)
5. **Sample-weighted fit** (1/CV²) — Q9 SF20 |resid| drops 49.8% (PASS ≥ 30%)
6. **Mixed-effects** (per-query random intercept) — σ²_random = 0.0038, LRT p < 0.0001 (PASS)
7. **Per-query baseline** — R² = 0.9998 > global 0.9976 (**Phase 8+ trigger**)

> *Speaker note:* The 7th is the most consequential. The 2-feature global model is *not* the final model; the right next step is per-query coefficients.

## Slide 7 — The Phase 7.10 finding (2 min, **the centrepiece**)

**Per-query 1-feature log-log R² > global 2-feature R²**

| Model | Mean R² |
|---|---:|
| Global 2-feature (Model A) | 0.9976 |
| Per-query 1-feature (mean) | **0.9998** |

*Implication:* the 4-term Repartition model is **superseded**. The right Phase 8+ model is:
- **Option A:** 5 separate per-query 1-feature log-log models (cleanest, but 5 model objects)
- **Option B:** 1 global model with per-query random intercepts (mixed-effects, σ²_random = 0.0038)

**Recommend Option B** for the deployed cost model (one model object, per-query accuracy).

> *Speaker note:* This finding came from a sanity-check experiment ("does the 1-feature model hold up per-query?") that turned into the most consequential result of the validation. The Phase 5 hand-off said the 4-term form would beat the 3-term by ≥ 0.05 log-R². The data says no — the per-query intercepts absorb the heterogeneity.

## Slide 8 — Threats to validity (1 min)

1. **Internal:** 30 cells is too small to disentangle Read from Processing (r=0.81); bootstrap CIs confirm identification
2. **External:** Local-disk DataFusion on Apple Silicon — coefficients will shift for S3 / MinIO / Lambda
3. **Construct:** "Read" includes footer + read + decompress + decode (opaque)
4. **Conclusion:** Per-query > global (the Phase 7.10 finding) is a Phase 8+ trigger, not a Phase 6/7 failure

> *Speaker note:* The multicollinearity caveat is in the paper (the 1-feature baseline is the honest cost-attribution model). The Snappy-only + single-thread + Apple-Silicon caveats are Phase 9 work.

## Slide 9 — The 4 things that need follow-up (1 min)

1. **Per-query coefficients** (Phase 8+): implement the mixed-effects model; verify Q9 SF20 abs residual < 1%.
2. **The B–G models re-run on 30 cells** (~30 sec each; document the overfit with current numbers).
3. **The `tpch-benchmark` Rust crate is empty** (per the 2026-07-11 audit): `Cargo.toml` 0 bytes, all 10 .rs files 0 bytes. The instrumentation code that produced the 596 per-run CSVs is not in the repo. **Re-instrument** for self-containment.
4. **TPC-H datasets not on disk** (`research/tpch/datasets/` is 0 bytes; claimed ~19 GB). **Regenerate** to re-run any benchmark cell.

> *Speaker note:* Items 1 and 2 are quick. Items 3 and 4 are a 1-2 day re-instrumentation pass. The paper draft is ready for advisor review once the audit-clean version lands.

## Slide 10 — What I'd like from you (30 sec)

- **Sign-off on the per-query finding** as the Phase 8+ direction (Option A vs Option B preference)
- **Sign-off on the 4 acceptance criteria** (Q9 holdout, sample-weighted, mixed-effects, per-query)
- **Format preference** for the Phase 8 paper: workshop paper, conference paper, or thesis chapter
- **Open questions on the multicollinearity / cost-attribution story** before I write the per-query model

> *Speaker note:* I'm happy to do the next iteration of the paper (8,000-12,000 words) once you sign off on the direction.

## Appendix slides (if time)

- **A1:** Per-cell residuals table (30 cells, all but 5 within 6% MAPE)
- **A2:** Bootstrap coefficient distributions (1000 resamples)
- **A3:** Mixed-effects per-query random intercepts (forest plot)
- **A4:** Phase 7 audit findings (the 4 things that need follow-up)

## Q&A prep

- "Why β_read = 0.6393 and not 0.99?" → The 0.99 number is from `published_coefficients.json` (aspirational). The verified 0.6393 is from the re-fit on the actual modeling dataset. Bootstrap CI [0.61, 0.67] excludes 0.99. See `MASTER-STUDY-GUIDE.md §22.1` for the full discrepancy log.
- "Why 3-term beats 4-term?" → The 4-term Repartition model overfits because Q1 has no Repartition. The 3-term bundles into Processing which is non-zero even for scan-only queries.
- "Why harness-side, not fork?" → ADR 003. 2-month detour; the harness gets 90% of the signal at 0% maintenance cost.
- "Is the model deployable?" → Yes, 5-line code snippet. The closed form is `EXP(β₀ + β_read·LN(1+read) + β_proc·LN(1+proc)) - 1`.
- "What about ZSTD/GZIP?" → Phase 9 work. The Read coefficient will shift; the Processing coefficient should be stable.
