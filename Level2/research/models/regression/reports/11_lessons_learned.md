# Phase 6 — Lessons learned

_Drafted 2026-07-06 alongside the model-selection narrative._

## 1. Per-cell phase medians ≠ across-SF medians

The Phase-5 hand-off document said "use `per-operator-medians.csv` to build the design matrix". That table is across-SF for the same query (one row per `query_id × operator_id × phase × metric_source × metric_name`), so the median of `phase = read` for Q1 is **constant across all SFs**. The first 3-term fit on that data collapsed to a 2-parameter model (`log_read` and `log_processing_sum`, where `log_processing_sum` is also constant within query). The fix is to **walk the 360 per-run CSVs** to compute true per-cell per-phase medians, then cache. Phase 5's data-quality check did not catch this — Phase 6 did.

**Lesson:** always check that a "per-cell" table actually varies per cell before fitting on it.

## 2. The 30-cell sample is at the edge of statistical power

The Phase-5 design matrix has 13 features (5 query_id dummies + log_scale_factor + 7 per-phase log + n_joins + log_output_rows). On 30 cells with ~24 train cells after a Q1 holdout, the parameter-to-observation ratio is ≈ 1:2. This is too high for reliable OLS — Lasso and Ridge selected very small α, and the 6-term OLS overfits (log-R² = -2 on LOOQ). The 3-term Model A wins not because the 3-term is intrinsically better, but because the simpler model has fewer parameters to over-fit on a small sample.

**Lesson:** when designing a regression on a small sample, start with 1–3 parameters and grow only as the data demands. Phase 7 should add cells before re-introducing the 4-term / 6-term forms.

## 3. Multicollinearity hides the real cost attribution

`log_read` and `log_processing_sum` are correlated at r = 0.81. Read absorbs most of the variance in log_wall (Pearson r = 0.996), so the 3-term OLS allocates β_read ≈ 0.99 and β_proc ≈ -0.006 — i.e. the Processing coefficient is essentially zero because the 3-term model already explains log_wall with read alone. The model **predicts** well (log-R² = 0.989) but **attributes cost** poorly: the in-sample negative β_proc is a multicollinearity artifact, not a real causal statement.

**Lesson:** always report the multicollinearity diagnostic (VIF or simply `np.corrcoef`) alongside the coefficients; the cost equation is honest about the unstable β_proc and recommends a 1-feature log_read baseline for cost attribution.

## 4. Q1 and Q6 holdouts reveal a structural problem with the dataset

When a model trained on Q3/Q9/Q18 predicts Q1 or Q6, it has to extrapolate to a query family that has `log_repartition` = 0 and `log_join` = 0. The 4-term / 6-term / Ridge models all fail this extrapolation badly (log-R² = -10 to -74 on the Q1 holdout). The 3-term Model A succeeds because it bundles join + aggregate + repartition into a single Processing term, smoothing the sparsity. The 30-cell dataset's lack of "in-between" query families is the real problem.

**Lesson:** when designing a benchmark matrix for cost-model training, include queries that vary in `n_joins` and `n_partitions` gradually, not just at the extremes.

## 5. Python 3.14's broken pip was a non-trivial obstacle

The shell tool calls `python3.11` (3.11 has working pip). The system's `python3` is 3.14 with a broken `libexpat` symbol; `pip install matplotlib` fails with `Symbol not found: _XML_SetAllocTrackerActivationThreshold`. The Phase-5 scripts ran in 3.14; Phase 6 needed matplotlib (for the per-model `pred_vs_actual.png` figures) and statsmodels (for VIF, used in 4.4.2). Both required 3.11.

**Lesson:** when the shell tool's `python3` is broken, set up Python 3.11 (`brew install python@3.11`, `python3.11 -m pip install matplotlib statsmodels`) and **always** invoke `python3.11` explicitly in `code/*.py` and in the REPRODUCIBILITY guide. Don't rely on `python3` being 3.11.

## 6. The `validation_protocol.py` defaults are subtle

`DEFAULT_X_COLS` was originally a `tuple` of strings. Pandas treats a *tuple* as a *single key* in column selection (`df[(c1, c2, c3)]` looks for a column named `(c1, c2, c3)`). The fix is a `list` (`df[[c1, c2, c3]]` is a multi-column select). Cost me 30 minutes during 6.2.D. The same kind of bug almost bit me in 6.1.1 (left-merge on the wrong index) and 6.1.2 (KeyError on `light_proc_phase_ns` because I tried to log1p a column I hadn't created yet).

**Lesson:** for a small Phase 7 (or any one-shot modeling script), keep the `validation_protocol.py` minimal. The current 165-line module is fine but every helper should accept the same `(df, X_cols, y_col)` signature so the per-model scripts are short.

## 7. The mentor's intuition (Repartition matters) is correct, just unmeasurable on this sample

Phase 5 said the 4-term form would beat the 3-term by ≥ 0.05 log-R². Empirically it does not. The Phase-5 hand-off was right that Repartition is the leading non-Read feature — its Pearson r is 0.80 with wall — but the 30-cell sample can't reliably estimate the Repartition-vs-Processing tradeoff when one query family has zero Repartition. Phase 7 (more cells) will fix this. **The Phase-5 analysis is correct in direction; the Phase-6 sample is too small to confirm it.**

**Lesson:** when a model fails to confirm a hypothesis, ask "is the model broken, or is the data too small?" Phase 6's multicollinearity analysis + Q1/Q6 holdout make the answer clear.

## 8. What to do next time

For the next modeling phase (Phase 7 / Phase 8):

1. **Sample size first.** Augment to 60+ cells before re-running Lasso / Ridge / 4-term.
2. **Mixed-effects model with `query_id` as a random effect.** This is the right tool for the small-sample, high-multicollinearity regime.
3. **Sample-weighted OLS** as a stop-gap to downweight Q9 SF20 and Q18 SF15.
4. **Document multicollinearity in every model report** — don't just report the coefficient; report its bootstrap CI and the cross-correlation matrix.
5. **Keep `validation_protocol.py` minimal** — every helper takes `(df, X_cols, y_col)` and returns a `dict` of metrics.
6. **Pin the data set's phase architecture** — per-cell phase medians require per-run CSV walks, not aggregated tables. Build that into `build_dataset.py` once and cache.
