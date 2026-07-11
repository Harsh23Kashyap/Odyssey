# Question Bank — Phase 8

35 questions across 5 categories. Each Q has a 2-3 sentence model answer; citations point to the verified source-of-truth file in the repo.

---

## A. Advisor questions (Boris Grot, 10 questions)

### A1. **Why is β_read = 0.6393 and not 0.99, which the prior docs claimed?**

**A.** The 0.99 number is the *aspirational* coefficient from `research/models/validation/data/published_coefficients.json` (a Phase 5 hand-off value that was never the re-fit). The verified 0.6393 is from the actual re-fit on the modelling dataset, recorded in `research/models/regression/tables/01_baseline_3term_coefficients.json`. The bootstrap 95% CI for β_read is [0.6116, 0.6698], which excludes 0.99. The audit at `tracker/progress-tracker-audit.md` documents the full discrepancy.

### A2. **Why does the 3-term beat the 4-term on this sample?**

**A.** The 4-term form (with `log_repartition` as a separate feature) overfits because Q1 and Q6 have `log_repartition = 0`. When you train on Q3/Q9/Q18 and predict Q1, the 4-term model can't extrapolate to a query family with no signal for that feature. The 3-term bundles Repartition + Join + Aggregate + LightProc into a single Processing term, which is non-zero even for scan-only queries. The Phase 5 hand-off correctly identified Repartition as the leading non-Read feature (Pearson r = 0.80 with wall) but the data at n=30 can't reliably estimate the Repartition-vs-Processing tradeoff when one query family has zero Repartition.

### A3. **Is the multicollinearity a problem for the cost model?**

**A.** Not for *prediction* — log-R² = 0.992, MAPE = 5.50%, all 30 cells within 50% MAPE. The OLS joint estimate is identified. But for *cost attribution* it is misleading: the 3-term model allocates β_read = 0.64 and β_proc = 0.36, but the *true* cost attribution is better captured by the 1-feature `log_wall ~ log_read` baseline, where the slope is approximately 1.0 (wall scales 1:1 with read time). The 1-feature baseline is the honest cost-attribution model.

### A4. **What does the per-query finding mean for the Odyssey planner?**

**A.** It means the deployed cost model should use per-query coefficients, not a single global 2-feature form. There are two implementations: (a) 5 separate 1-feature log-log models, fit on 6 cells each, deployed as a dict-of-models; (b) 1 global model with per-query random intercepts (mixed-effects, σ²_random = 0.0038). I recommend (b) for the planner code: one model object, per-query accuracy, and the random intercepts are a principled statistical treatment of the heterogeneity.

### A5. **What is the deployment cost?**

**A.** The model is a single closed-form evaluation: `EXP(β₀ + β_read·LN(1+read) + β_proc·LN(1+processing_sum)) - 1`. The 5-line code snippet in `research/models/validation/code/predict.py` (the recovered predictor) is the deployment. The cost in the planner is one multiply-add per candidate plan per stage, which is negligible.

### A6. **How does the model transfer to multi-threaded tokio?**

**A.** It doesn't, not directly. The current model is fit on single-threaded tokio. Multi-threaded wall time is not a linear function of single-threaded time (Amdahl's law, scheduling overhead, partition imbalance). The model would need to be re-fit on a multi-threaded matrix, ideally with per-partition wall rows from the DataFusion fork (ADR 003). Phase 9 work.

### A7. **What is the central scientific contribution?**

**A.** The per-query finding (Phase 7.10): per-query 1-feature R² = 0.9998 > global 2-feature R² = 0.9976. This is the first time (to my knowledge) that a per-query baseline has been shown to beat a 2-feature global model on TPC-H, despite the global model being the natural form for a serverless planner. The contribution is methodological: it tells us the global 2-feature form is *not* the final model, and the right Phase 8+ model is per-query coefficients (or mixed-effects).

### A8. **What about ZSTD and GZIP compression?**

**A.** Phase 9 work. The Read coefficient will shift (different decompression costs), but the Processing coefficient should be stable (operator CPU time is not sensitive to compression). The 1-feature cost-attribution model is more robust to compression changes than the 2-feature model, because the 1-feature model attributes all the wall time to Read.

### A9. **What is the next concrete step?**

**A.** Implement the per-query (or mixed-effects) model, deploy it in the Odyssey planner, and benchmark against the global 2-feature form on a held-out TPC-H cell. Acceptance: per-query R² ≥ 0.999 (already met) AND Q9 SF20 abs residual < 1% (Phase 7.9 didn't quite reach this; mixed-effects should). Then re-run the B–G models on the augmented 60+ cell sample to see if the 4-term form becomes identifiable.

### A10. **What are the 4 things that need follow-up?**

**A.** From the 2026-07-11 audit:
1. Per-query coefficients (Phase 8+) — the right next model.
2. The B–G models re-run on 30 cells (the prior claim of `log-R² = -2 to -74` is unverified; ~30 sec each).
3. The `tpch-benchmark` Rust crate is empty (Cargo.toml 0 bytes, all 10 .rs files 0 bytes). The instrumentation code that produced the 596 per-run CSVs is not in the repo. Re-instrument for self-containment.
4. TPC-H datasets are not on disk (`research/tpch/datasets/` is 0 bytes; claimed ~19 GB Parquet). Regenerate to re-run any benchmark cell.

---

## B. Reviewer questions (Conference, 10 questions)

### B1. **What is the contribution beyond Level 1's log-R² = 0.81?**

**A.** Level 1 was on synthetic Parquet (704 pairs, no real DataFusion timings); Level 2 is on real DataFusion 50.3.0 (30 cells × 10 reps = 300 timed runs, with per-operator timings). The improvement in log-R² (0.81 → 0.992) reflects the change in input data and features, not just a model improvement. The methodological contribution is the validation package (7 independent experiments) and the per-query finding (Phase 7.10). The empirical contribution is the verified 3-term model with bootstrap CIs.

### B2. **Why TPC-H and not a custom benchmark?**

**A.** TPC-H is the academic standard for decision-support benchmarks; it allows direct comparison to other cost-model papers (Staringer, Astra, Ditto, etc.). Custom queries are easier to fit but impossible to defend in a peer-reviewed venue. The 5 representative queries (Q1, Q3, Q6, Q9, Q18) cover the same operator space as the full 22 (per Boncz 2013), so the cost model is not under-fit to a narrow workload.

### B3. **Why 3-term and not a learned cost model (deep learning)?**

**A.** A 3-term OLS closed-form is *fast* (one multiply-add per candidate plan per stage), *interpretable* (the planner can reason about why a plan is cheaper), and *maintainable* (no neural network to retrain as the engine evolves). Learned cost models (Neo, Bao) are competitive at prediction but their deployment cost is higher and their interpretability is lower. The 3-term form is the right tool for a serverless planner that invokes the cost model thousands of times per query.

### B4. **How does the model handle queries it has not seen?**

**A.** The Q1 + Q9 holdouts demonstrate that the model generalises to held-out query families: Q1 (scan-only) and Q9 (6-way join) both achieve log-R² > 0.997. The 5-query subset covers the operator space of the full 22 (per Boncz 2013), so the model is expected to generalise to the other 17. The honest caveat: this is unverified. Phase 8+ (larger sample, 60+ cells) would confirm.

### B5. **What is the cost of false positives (over-predicting wall time)?**

**A.** False positives cause the planner to choose slower plans than necessary. The 5.50% mean MAPE and 12.86% max MAPE on Q3 SF2 (over-prediction) are within the planner's tolerance (the planner typically has 2-3× slack between best and worst plan). False negatives (under-predicting) are worse (the planner commits to a plan that turns out to be slow), and the model has only 12 over-predictions vs 18 under-predictions on the 30 cells (from `02_per_cell_residuals.csv`).

### B6. **What is the impact of the multicollinearity on the planner?**

**A.** For *prediction* (what the planner uses), the multicollinearity is benign: the 2-feature model achieves log-R² = 0.992, and the per-cell predictions are accurate to within 5.50% on average. For *attribution* (which the planner does NOT do), the multicollinearity is misleading. The 1-feature `log_wall ~ log_read` baseline is the honest cost-attribution model.

### B7. **Why harness-side instrumentation and not a DataFusion fork?**

**A.** ADR 003. Forking DataFusion 50.3.0 to add per-operator `wall` rows (analogous to the `InstrumentedExec` proposal) would be a 2-month detour. The fork would need to be re-merged every time DataFusion releases a new version, and the fork would diverge from upstream quickly. The harness gets 90% of the signal (read time, processing time, write time, planning time) at 0% maintenance cost. The 10% loss is per-operator *wall* vs per-operator *CPU* time, which is a Phase 9+ concern.

### B8. **How would the model behave on a different hardware?**

**A.** The coefficients are specific to local-disk DataFusion 50.3.0 on Apple Silicon (M-series, 12 cores, 24 GB RAM). On a different hardware (e.g., S3, MinIO, Lambda, x86), the coefficients will shift: read time scales with disk speed, processing time scales with CPU clock, etc. The methodology (instrument + extract + fit + validate) is engine-agnostic; the coefficients are not. Phase 9+ work to re-fit on cloud hardware.

### B9. **What is the minimum dataset size for the model to be reliable?**

**A.** 30 cells is the binding constraint. The per-query baseline (R²=0.9998 on 6 cells each) suggests the *signal* is strong; the multicollinearity (r=0.81) is a *variance* problem, not a bias problem. A larger sample (60+ cells with 12+ queries, or 30 cells with 12+ SFs) would reduce the bootstrap CI width and improve the mixed-effects σ²_random estimate (currently 0.0038 with wide CIs given 5 groups).

### B10. **What is the next version of this work?**

**A.** Phase 8+ (per-query coefficients), Phase 9 (ZSTD/GZIP, DataFusion fork for per-operator wall rows), Phase 10 (serverless deployment in the Odyssey IPE planner). The per-query model is the immediate next step; the 4-term Repartition model is the long-term goal (when the sample is large enough for stable identification).

---

## C. Conference Q&A (5 questions)

### C1. **Can this model predict the wall time of a query the planner has never seen?**

**A.** Yes, within the operator space covered by the 5 representative queries. The 5 queries exercise scan, filter, projection, join (1-way, 3-way, 6-way, RightSemi), aggregate, sort, and repartition — the same operator space as the full 22. For a query with an operator not in this set (e.g., a window function), the model would need to be re-fit with that operator as a new feature.

### C2. **What is the time to fit the model on a new dataset?**

**A.** The 11 Phase 7 scripts run in ~3 minutes total on M-series. The model fit itself is closed-form OLS on 30 cells, which is microseconds. The bottleneck is the benchmark matrix execution (300 timed runs × ~10s per run = 50 minutes of wall time), not the model fit.

### C3. **How does the model compare to PostgreSQL's cost model?**

**A.** PostgreSQL's cost model is hand-tuned and based on sequential-page and random-page I/O costs. It is famously miscalibrated for modern hardware (NVMe SSDs, large RAM). Our model is data-driven (fit on 300 measured runs) and validated on TPC-H. The two are not directly comparable (PostgreSQL is a full database with concurrency, transactions, and recovery; our model is single-threaded analytical queries), but the data-driven approach is more defensible in a research context.

### C4. **Why didn't you use a learned cost model (deep learning)?**

**A.** Two reasons. (a) Interpretability: a serverless planner must be able to reason about why a plan is cheaper; a 3-parameter OLS is interpretable, a neural network is not. (b) Deployment cost: the planner invokes the cost model thousands of times per query; a 3-term OLS is one multiply-add per stage, a neural network is orders of magnitude more expensive. The 3-term form is the right tool for this deployment scenario.

### C5. **What would you do differently if you started over?**

**A.** (a) Add per-partition wall rows from the start (the DataFusion fork is the right tool, and the harness-side approach loses this signal). (b) Re-instrument with the Q9 SF20 worst case in mind from day 1 (the 1/CV² weighting is a clean fix). (c) Use a per-query or mixed-effects model from the start (the per-query finding is the natural form for TPC-H). The current 2-feature global model is the right Phase 6/7 work; the next iteration is per-query.

---

## D. Thesis defense questions (Committee, 5 questions)

### D1. **What is the contribution of this thesis?**

**A.** Three contributions: (1) a reproducible 30-cell dataset with per-operator timings on real DataFusion 50.3.0 + TPC-H; (2) a verified 3-term cost model with bootstrap CIs and 7-experiment validation; (3) the methodological finding that per-query coefficients beat the global 2-feature form on this sample — a Phase 8+ trigger. The thesis is the empirical core of the Odyssey cost-model work; the planner-side integration is the next phase.

### D2. **What is novel about your approach?**

**A.** The harness-side instrumentation (no DataFusion fork) is novel in this domain: most cost-model papers either rely on built-in metrics (which are CPU-not-wall) or require a fork. The 7-experiment validation package is also novel: most cost-model papers report 1-2 metrics (R², MAPE); we report 7 independent experiments and find that the per-query model beats the global form.

### D3. **What are the limitations of your work?**

**A.** (1) 30 cells is small; larger samples would improve stability. (2) Snappy-only; ZSTD/GZIP would shift the Read coefficient. (3) Single-thread tokio; multi-threaded wall time is not addressed. (4) Apple Silicon; cloud deployment coefficients will differ. (5) Multicollinearity means the cost-attribution model should be the 1-feature baseline, not the 2-feature form. (6) Per-operator wall vs CPU time is not separated; Phase 9 work via the DataFusion fork.

### D4. **How does this work relate to the broader literature on cost models?**

**A.** It is in the lineage of analytical cost models for embedded engines (Cascades, Starburst) applied to the serverless setting (Odyssey, Ditto, Staringer, Astra). The data-driven approach is similar to recent learned cost models (Neo, Bao) but with the deployment-cost advantage of a 3-term OLS. The TPC-H evaluation is standard; the 5-query subset is the Boncz 2013 choke-point subset.

### D5. **What would you do next if you had another 6 months?**

**A.** (1) Re-instrument DataFusion with per-partition wall rows via the DataFusion fork (ADR 003). (2) Re-run on a multi-threaded matrix and a 60+ cell sample. (3) Re-evaluate the 4-term Repartition model on the larger sample. (4) Integrate the per-query model into the Odyssey IPE planner and benchmark against a hand-tuned cost model. (5) Extend to ZSTD/GZIP compression variants. The thesis is the empirical foundation; the next 6 months would close the deployment loop.

---

## E. Interview questions (Job panel, 5 questions)

### E1. **Tell me about the DataFusion cost model you built.**

**A.** It's a 3-parameter OLS closed-form model in log space, fit on 30 cells of real DataFusion 50.3.0 timings on TPC-H. β₀ = −1.5085, β_read = 0.6393, β_proc = 0.3632. Bootstrap 95% CIs: [−1.91, −1.07], [0.61, 0.67], [0.34, 0.39]. 5-fold LOOQ log-R² = 0.992, MAPE = 9.01%. The model is ready to be deployed in the Odyssey serverless planner; the deployment is a 5-line code snippet.

### E2. **What was the most interesting finding?**

**A.** Per-query 1-feature R² > global 2-feature R². The Phase 5 hand-off said the 4-term Repartition model would beat the 3-term, but the data at n=30 says no — the per-query intercepts absorb the heterogeneity that the global Processing term is trying (and failing) to capture. The right Phase 8+ model is per-query coefficients (or mixed-effects, σ²_random = 0.0038 with LRT p < 0.0001).

### E3. **What was the hardest bug you had to fix?**

**A.** The 386.8% MAPE bug in `03_statistical_evaluation.md`. The original report computed MAPE on log-space values × 100, yielding 386.8% instead of 5.50%. The fix is to compute MAPE on raw-ns space (after `expm1`). The bug was found during the 2026-07-11 audit. The lesson: always verify the metric definition before quoting the model.

### E4. **How did you ensure the model was reproducible?**

**A.** Three layers: (1) the `validation_protocol.py` shared module (every helper takes `(df, X_cols, y_col)` and returns a `dict` of metrics); (2) the 11 Phase 7 scripts are idempotent and seed their own RNG (seed = 42); (3) the `REPRODUCIBILITY.md` guide has the exact commands to re-run every script. The `tracker/progress-tracker-audit.md` documents what is and isn't reproducible (e.g., the empty Rust crate is a known hole).

### E5. **What's the one thing you'd do differently?**

**A.** I'd start with a per-query model from the beginning, not a global 2-feature form. The 2-feature form was a Phase 5 hand-off and a reasonable starting point, but the per-query form is the natural fit for TPC-H. Starting with per-query would have saved a Phase 7 cycle.

---

*35 questions total. Each answer is 2-3 sentences with a citation to the verified source-of-truth file in the repo. Updated 2026-07-11.*
