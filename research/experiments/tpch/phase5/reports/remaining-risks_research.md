# Phase 5 — Remaining Risks

> Risks carried forward into Phase 6 and beyond. None are blocking Phase 6.

---

## R1 — RepartitionExec partition counts assumed constant

**Where it bites:** Phase 6 assumes 12 partitions per cell (the default for a 12-core machine), so a Repartition term can be a single coefficient. If Phase 7 changes the partition count (e.g. for ODYSSEY calibration), the coefficient rescales non-linearly.

**Mitigation:** Add `n_partitions` as an explicit feature in Phase 7+. Phase 5 already documents this (see `phase6_recommendations.md` §6).

---

## R2 — Built-in metrics over-count by 30–80% on join cells

**Where it bites:** Phase 5.4 shows per-phase percent of wall exceeds 100% on Q3/Q9/Q18 and reaches 130% on Q9 cells. A regression trained on `sum_of_phases = wall` is fed inconsistent labels. We avoid this by training on **actual `wall_time_ns` from manifests** instead.

**Status:** Documented in Phase 4 ADR 003; the fork-based fix (per-operator `wall` rows) is deferred to Phase 7+ as `InstrumentedExec`.

---

## R3 — One cell has 9 instead of 10 timed runs (Q1 SF1)

**Where it bites:** Q1 SF1 is the only cell with `n_timed = 9` (the matrix executor was interrupted mid-pass and resumed; one warmup was tagged as timed). This is small enough to ignore for regression but documented in `data_quality.md`.

**Mitigation:** Document the sample-size in every per-cell fit; do not exclude the cell.

---

## R4 — The Phase 4 retag script and the sed regex fix are not yet committed

**Where it bites:** The Phase 4 matrix executor's sed bug means a future re-run of `run_benchmark_matrix.sh` would re-introduce the bug. Our fix lives in the file but the retag script `retag_warmups.py` is a separate artifact.

**Mitigation:** Phase 5.1 includes a check that detects misnamed warmups; consider adding it as a smoke-test in Phase 7's CI.

---

## R5 — Q9 SF20's CV (0.216) is the worst-case bound on cell-level noise

**Where it bites:** The 95th percentile cell CV is ~0.07. Q9 SF20's 0.216 means in the worst case our regression predictions on Q9 SF20 will have MAPE ≥ 22% even with the correct feature set. Phase 6 must report this honestly.

**Mitigation:** Phase 6 holdout results must include Q9 SF20 as an explicit case; if MAPE > 50%, document whether sample-weighting (1 / CV²) helps.

---

## R6 — Some run manifests are missing `load_avg_1m`

**Where it bites:** 239 of 360 manifests pre-date the addition of `load_avg_1m` (Phase 4.3 ran mid-matrix). This is metadata; it doesn't affect any timing.

**Mitigation:** A re-run of `detect_hardware()` re-derives it. Phase 6's regression doesn't use it; document as schema evolution.

---

## R7 — Single-threaded tokio may be too aggressive a noise reduction

**Where it bites:** Multi-threaded tokio would expose more scheduler-contention noise; we controlled for it. But Odyssey production runs use multi-thread AWS Lambda — our dataset's low CVs (~0.02–0.07) may not transfer to production.

**Mitigation:** Phase 9 (Optimization Experiments) can run a parallel-iteration on a multi-threaded variant to confirm transfer.

---

## R8 — Phase 6 inherits Q1 SF1's reduced sample size

Q1 SF1 has only 9 timed runs and 3 warmup-tagged (mixed history). Phase 6 cross-validation folds should treat Q1 as special — either include it in folds (1 fewer sample) or exclude it (loses the lowest-SF cell of the cheapest query).

**Mitigation:** Default = include; document in Phase 6 deliverables if R² changes > 0.005.

---

## R9 — Compression variants not yet benchmarked

Phase 5 is Snappy-only. ZSTD/GZIP variants are planned for Phase 9. Until then, the cost model assumes Snappy.

**Status:** Documented Phase 9 follow-up.
