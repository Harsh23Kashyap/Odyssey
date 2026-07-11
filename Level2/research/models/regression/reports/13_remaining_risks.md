# Phase 6 — Remaining risks

_Carried into Phase 7 (validation) and beyond._

## R1 — Multicollinearity between log_read and log_processing_sum

**Where it bites:** the 3-term Model A's β_proc is essentially zero (negative due to multicollinearity with β_read). For *prediction* this is fine; for *cost attribution* it's misleading. Phase 7 should report VIF or a 1-feature `log_wall ~ log_read` baseline alongside Model A.

**Status:** documented in `10_cost_equation.md` "Multicollinearity caveat" section. **Not blocking** — Phase 6's primary metric is prediction accuracy, not causal identification.

## R2 — Q9 SF20 worst case still at 41.9 % MAPE

**Where it bites:** the cell is within Phase-5's < 50 % hard constraint but is the highest absolute error in the matrix. Q9 SF20 is the limiting case for "is the regression good enough?"

**Status:** documented in `08_error_analysis.md`. Phase 7's sample-weighted fit is the recommended fix. **Not blocking** — Model A passes the < 50 % gate.

## R3 — Snappy-only compression

**Where it bites:** the cost model is fit on Snappy-compressed data. ZSTD / GZIP variants would change read and processing times. Phase 9 work.

**Status:** documented in `MASTER-STUDY-GUIDE §18.2` as a Phase-9 follow-up. **Not blocking** Phase 6.

## R4 — Built-in CPU metrics over-count by 30–80 % on join cells

**Where it bites:** the per-phase medians reported in `modeling_dataset.csv` exceed the actual wall time by that margin on join-heavy cells. We are training on actual `wall_time_ns` from manifests, so the over-count doesn't directly poison the cost model — but the `log_processing_sum` coefficient absorbs the over-count signal, which is why multicollinearity is so strong.

**Status:** documented as Phase 5 R8 + Phase 6 R-multicollinearity. **Long-term fix** is the DataFusion fork with per-operator `wall` rows (ADR 003). Phase 9 work.

## R5 — Q1 SF1 has n_timed = 9 (not 10)

**Where it bites:** minor — every other cell has 10 timed runs; Q1 SF1 has 9 (a partial earlier pass + 2 warmups + 10 timed second pass). The in-sample residual at Q1 SF1 is included in the model fit. Q1 holdout uses the 5 other Q1 SFs.

**Status:** documented in Phase 5 `data-quality.md` PASS verdict. **Not blocking** — the cell is included in fitting; Q1 holdout removes all 6 Q1 cells.

## R6 — Phase 4 sed-bug self-correction in `retag_warmups.py` is fragile

**Where it bites:** the 61 mis-tagged warmup directories were retagged by a one-off Python script. If a future re-run of `run_benchmark_matrix.sh` is done, the bug is fixed in the bash, but the *cache* (`data/.per_cell_phase_cache.csv`) and the *retag script* are not version-controlled. A future CI run would regenerate the cache from scratch and the script would be deleted.

**Status:** documented in `MASTER-STUDY-GUIDE §6A.6.3` (Phase-4 self-correction). **Mitigation:** keep `retag_warmups.py` in `research/automation/benchmarking/`.

## R7 — Built-in metrics lack per-operator wall rows

**Where it bites:** the 3-term Model A predicts log_wall, but cannot separate the 2 features of the Processing bucket (join, aggregate, repartition, light-proc) into per-operator cost terms. Phase 7 may want this for cost attribution; the only way to do it on 30 cells is a 4-term model, which overfits.

**Status:** documented as Phase 5 R8 / Phase 6 R-multicollinearity. **Long-term fix** is the DataFusion fork with per-operator `wall` rows.

## R8 — Phase-5 / Phase-6 dataset architecture mismatch

**Where it bites:** Phase-5's recommendation document described the design matrix as having 13 features. Phase-6's actual modelling dataset is 13 columns, but **the per-phase columns (`log_repartition`, `log_join`, `log_aggregate`, `log_light_proc_phase_ns`) come from per-run CSV walks**, not from `per-operator-medians.csv`. The hand-off document was correct in *target* but wrong in *source*. The Phase-6 `build_dataset.py` does the right thing, but the next agent who reads the hand-off might re-introduce the bug.

**Status:** documented in `01_baseline_3term.md` and `REPRODUCIBILITY.md`. **Mitigation:** `build_dataset.py` is the single source of the modelling dataset; everyone must run it before fitting.

## R9 — Plan-ahead risk: Phase 7 will need new TPC-H runs

**Where it bites:** Phase 7's recommended augmentation requires running Q2, Q4, Q5, Q7, Q8, Q10–Q17 at multiple SFs — which means re-running `run_benchmark_matrix.sh` with new query arguments. The current `run_benchmark_matrix.sh` is hard-coded to the 5 representative queries.

**Status:** the matrix script is parameterised; the `QUERY_PROFILES` dict is in `tpch_queries.rs` (or `p5eda.QUERY_PROFILE` Python). Adding new queries requires updating both. Phase 7 work; **not blocking Phase 6**.
