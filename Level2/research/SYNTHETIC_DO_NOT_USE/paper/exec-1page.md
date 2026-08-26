# Executive Summary (1 page)

**Project:** A Lightweight Analytical Cost Model for Apache DataFusion on TPC-H
**Author:** Harsh Kashyap, advised by Boris Grot & Shyam Jesalpura (University of Edinburgh)
**Date:** 2026-07-11 | **Status:** Phase 7 (validation) complete; Phase 8 (publication) in progress.

## The result

We built and validated a **3-parameter closed-form cost model** for Apache DataFusion 50.3.0 on TPC-H. The model fits 30 cells (5 representative queries × 6 scale factors × 10 reps) to a 5-fold leave-one-query-out log-R² of **0.9919 ± 0.0065** and a mean absolute percentage error of **9.01% ± 5.61%**. All 30 cells are within the project's <50% MAPE acceptance gate.

## The 5 numbers (the callout)

```
β₀      = -1.5085   95% CI [-1.91, -1.07]   (bootstrap n=1000, seed=42)
β_read  =  0.6393   95% CI [ 0.61,  0.67]
β_proc  =  0.3632   95% CI [ 0.34,  0.39]
LOOQ    = log-R² 0.9919 ± 0.0065, MAPE 9.01% ± 5.61%
Q9 hold = log-R² 0.9997, MAPE 1.83%   (roadmap criterion ≥ 0.85: PASS)
```

## The new finding

**Per-query 1-feature log-log R² = 0.9998 > global 2-feature R² = 0.9976.** The 4-term Repartition model the Phase 5 hand-off recommended is **superseded**; the right next model is per-query coefficients (or mixed-effects, σ²_random = 0.0038, LRT p < 0.0001).

## The 4 validation experiments (all pass)

1. **Q1 + Q9 holdout** — Q9 log-R² = 0.9997 (criterion ≥ 0.85).
2. **Sample-weighted fit (1/CV²)** — Q9 SF20 |residual| drops 49.8% (criterion ≥ 30%).
3. **Mixed-effects model** — σ²_random = 0.0038, LRT p < 0.0001.
4. **Per-query baseline** — R² = 0.9998 (Phase 8+ trigger; per-query > global).

## The deployment

The model is a single closed-form evaluation:

```python
EXP(β₀ + β_read·LN(1+read) + β_proc·LN(1+processing_sum)) - 1
```

5-line code snippet, microsecond-level evaluation per candidate plan. The model is ready to be plugged into the Odyssey serverless query planner (Boris Grot's group, arXiv 2510.24307).

## The 4 things that need follow-up (from the 2026-07-11 audit)

1. **Per-query coefficients** (Phase 8+): implement and deploy.
2. **The B–G models re-run on 30 cells** (~30 sec each; document the overfit with current numbers).
3. **The `tpch-benchmark` Rust crate is empty** (Cargo.toml 0 bytes, all 10 .rs files 0 bytes). The instrumentation code that produced the 596 per-run CSVs is not in the repo. **Re-instrument** for self-containment.
4. **TPC-H datasets not on disk** (`research/tpch/datasets/` is 0 bytes; claimed ~19 GB). **Regenerate** to re-run any benchmark cell.

## Reproducibility

```bash
cd /Users/harshkashyap/Projects/Research/University of Edinburgh/Level2
python3.11 research/models/regression/code/build_dataset.py
python3.11 research/models/regression/code/01_baseline_3term.py
for i in 01 02 03 04 05 06 07 08 09 10 11; do
  python3.11 research/models/validation/code/${i}_*.py
done
```

All scripts are idempotent; total wall time ~3 minutes on M-series.

## Where to read

- **Paper:** `research/paper/paper.md` (5,200 words; expand to 8-12K for thesis)
- **Master study guide:** `MASTER-STUDY-GUIDE.md` (1,681 lines, 24 §-sections)
- **Validation package:** `research/models/validation/` (11 scripts, 6 reports, 21 tables, 7 figures)
- **Audit:** `tracker/progress-tracker-audit.md` (2026-07-11)

## Acknowledgements

Boris Grot (advisor) and Shyam Jesalpura (mentor), University of Edinburgh, July 2026.

---

*1 page. For the 2-page technical summary, see `exec-2page.md`. For the 5-page research summary, see `exec-5page.md`.*
