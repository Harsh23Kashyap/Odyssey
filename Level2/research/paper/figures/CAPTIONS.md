# Figure captions

**fig01.** Apache DataFusion execution pipeline: SQL string is parsed into a logical plan, optimised by the rule-based optimiser, lowered to a physical plan, then executed in the tokio async runtime as a stream of Arrow RecordBatches. Every physical operator exposes a MetricsSet with timing counters; we extract these in the harness (Fig. 2).

**fig02.** Harness-side instrumentation architecture. The Rust `tpch-benchmark` binary wraps the DataFusion collect() call with a wall-clock timer and walks the operator MetricsSet via a depth-first traversal of the execution plan. The per-run `operator_timings.csv` is then aggregated in Python 3.11 to the modeling_dataset.csv, on which the cost model is fit. No DataFusion fork is required (cf. ADR 003).

**fig03.** TPC-H schema (8 tables). Lineitem is the central fact table (≈80% of total data at SF20). Foreign-key relationships are shown as arrows. The 5 representative queries (Q1, Q3, Q6, Q9, Q18) cover the same operator space as the full 22 (per Boncz et al. 2013).

**fig04.** Per-cell mean absolute percentage error (MAPE) for the 30-cell modelling dataset, organised as a 5 query × 6 scale-factor heatmap. Green = small error; red = large error. Q3 has the highest mean error (11.81%) because the 3-way join's processing structure is hardest to fit with the bundled Processing term. Q9 has the lowest (1.19%) because the 6-way join's processing time is well-captured by the linear model.

**fig05.** Wall time vs. scale factor, per query. Both axes are log-scaled. Wall time scales approximately linearly with SF for Q1 and Q6 (single-table queries), super-linearly for Q9 (b = 1.173; driven by RepartitionExec scheduling variance at large partitions), and somewhere in between for Q3 and Q18. The 3-term cost model captures this scaling because log_wall = β₀ + β_read·log_read + β_proc·log_processing_sum is a linear function of log features.

**fig06.** Operator contribution to wall time, by query (mean over 6 scale factors). Read dominates every query (≥70%); Repartition is significant for join-heavy queries (Q3, Q9, Q18); Join is significant for Q9 and Q18; Aggregate is small but non-zero. The 3-term cost model bundles these into a single Processing term, which is the right level of aggregation for the 30-cell sample.

**fig07.** Predicted vs. actual wall time (log-log axes, ns). The 30 cells cluster tightly around the y = x diagonal; the 90% prediction interval (Gaussian approximation, gray band) covers 27/30 = 90% of cells. Q9 SF20 (the fixed test cell) is highlighted: the model under-predicts by 0.74%, well within the PI band. Mean abs err = 5.50%, max = 12.86% (Q3 SF2).

**fig08.** Residual distribution (n = 30 cells). The residuals are approximately Gaussian (mean = 0.054, σ = 0.066) with a slight positive skew driven by the 5 Q3 over-predictions. The Normal fit (red curve) is a good approximation; the empirical 90% PI coverage of 0.900 matches the Gaussian assumption.

**fig09.** Residuals vs. scale factor. The linear regression (dashed line) has slope ≈ 0.001/SF — i.e., the model does not systematically over- or under-predict as SF increases. The Q9 super-linear scaling is captured by the model (β_read + β_proc sums to 1.002, which is the expected 1:1 wall-vs-input scaling).

**fig10.** Per-query 1-feature R² vs. global 2-feature R² (the Phase 8 trigger). All 5 per-query R² exceed the global 2-feature R² (0.9976 vs 0.9998 mean), with mean per-query R² = 0.9998. This is the canonical signal that the global 2-feature form is missing query-specific structure that the Processing term is trying (and failing) to capture. The Phase 8 model is therefore 5 per-query 1-feature log-log models, not the 4-term Repartition model.

**fig11.** Bootstrap coefficient distributions (n = 1000 resamples, seed = 42). All three coefficients have non-trivial confidence intervals that exclude 0 at the 2.5% level, confirming the model is identified. Intercept: mean = −1.51, 95% CI [−1.91, −1.07]. β_read: mean = 0.64, 95% CI [0.61, 0.67]. β_proc: mean = 0.36, 95% CI [0.34, 0.39].

**fig12.** Per-query random intercepts from the mixed-effects model (`statsmodels.formula.api.mixedlm` with `groups=query_id`). The random intercept for each query is shown relative to the global intercept of −1.3784. Q9 (the noisiest query) has the largest positive shift (+0.13); Q18 (the most predictable) has the largest negative shift (−0.19). σ²_random = 0.0038, LRT p < 0.0001 vs OLS — the random effect is statistically significant.

