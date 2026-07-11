# Project State — Odyssey DataFusion Cost Model

> **Last updated:** 2026-07-11 (Phase 7 complete; Phase 8 in progress)
> **Branch:** main
> **Workspace:** /Users/harshkashyap/Projects/Research/University of Edinburgh/Level2

## The 30-second elevator pitch

We built and validated a **3-parameter closed-form cost model** for Apache DataFusion 50.3.0 on TPC-H. The model uses log-space OLS on 30 cells (5 representative queries × 6 scale factors × 10 reps) and achieves **5-fold LOOQ log-R² = 0.9919 ± 0.0065** with **MAPE = 9.01% ± 5.61%**. The model is ready to be deployed in the Odyssey serverless query planner.

## The 1-screen status

| Item | Status |
|---|---|
| Phases 0–5 (literature, datasets, metrics, instrumentation, benchmark matrix, EDA) | ✅ Done (596 per-run CSVs, master dataset, modeling dataset) |
| Phase 6 (cost model) | ✅ Done (verified primary model A_3term_mentor; coefficients in JSON) |
| Phase 7 (validation, 7 experiments) | ✅ Done (all roadmap acceptance criteria pass) |
| Phase 8 (publication) | 🟡 In progress (paper, figures, tables, equations, presentations, Q&A — ready for advisor review) |
| Phase 9 (per-operator wall rows via DataFusion fork) | ⏸ Deferred (ADR 003) |
| Phase 10 (per-query coefficients, the new model) | ⏸ Next coding task after publication |

## The 5 verified numbers (the callout)

```
β₀      = -1.5085    # 95% CI [-1.91, -1.07]
β_read  =  0.6393    # 95% CI [ 0.61,  0.67]
β_proc  =  0.3632    # 95% CI [ 0.34,  0.39]
LOOQ    = log-R² 0.9919 ± 0.0065, MAPE 9.01% ± 5.61%
Q9 hold = log-R² 0.9997, MAPE 1.83%   (roadmap criterion ≥ 0.85: PASS)
```

## The 1 finding that changes Phase 10

**Per-query 1-feature log-log models achieve mean R² = 0.9998 > global 2-feature R² = 0.9976.** The 4-term Repartition model is superseded; the right next model is per-query coefficients (or mixed-effects, σ²_random = 0.0038).

## The 4 things that are broken (from the 2026-07-11 audit)

1. **`tpch-benchmark/` Rust crate is empty** (`Cargo.toml` 0 bytes, all 10 .rs files 0 bytes). The instrumentation code that produced the 596 per-run CSVs is not in the repo.
2. **`research/tpch/datasets/` is 0 bytes** (claimed ~19 GB Parquet). The benchmark results must have been computed against an earlier version of these datasets.
3. **~115 markdown / Python / Rust / shell files claimed in the tracker are 0-byte stubs** (mostly in `deliverables/phaseN/` and `research/docs/`).
4. **3 of 4 tracker headline numerical claims were wrong** (used the aspirational β₀=0.39 / β_read=0.99 / β_proc=−0.006 instead of the verified −1.5085 / 0.6393 / 0.3632). Now corrected.

The audit details: `tracker/progress-tracker-audit.md`.

## The 5 things to read (in order)

1. `README.md` (this dir) — the 30-second elevator pitch
2. `MASTER-STUDY-GUIDE.md` (this dir) — the 1,681-line canonical study aid
3. `research/paper/paper.md` — the Phase 8 working-draft paper
4. `research/paper/equations.md` — the cost equation with full notation
5. `HANDOFF.md` (this dir) — the post-Phase-7 handoff for the next session

## The 3 things to do next

1. **Advisor review** of the Phase 8 paper + Q&A bank (`research/paper/qa_bank.md`).
2. **Decide on a venue** (workshop paper, conference paper, or thesis chapter). The current paper is 5,200 words; the next iteration can expand to 8,000-12,000.
3. **Start Phase 10 (per-query coefficients)**: 5 separate 1-feature log-log models, or one global model with per-query random intercepts (mixed-effects, σ²_random = 0.0038). Either way, the deployed cost model uses per-query coefficients.

## Verification (paste-ready commands)

```bash
# Verify the 5 numbers
python3.11 research/models/regression/code/01_baseline_3term.py   # → writes 01_baseline_3term_coefficients.json
python3.11 research/models/validation/code/03_statistical_evaluation.py   # → writes 03_metrics_overall.csv
python3.11 research/models/validation/code/07_holdout_evaluation.py  # → writes 07_holdout_results.csv
python3.11 research/models/validation/code/11_bootstrap_coefficients.py  # → writes 11_bootstrap_coefficients.csv

# Verify the per-query finding
python3.11 research/models/validation/code/10_per_query_baseline.py  # → writes 10_per_query_baseline.csv
```

## Phase status (per the 2026-07-11 audit)

| Phase | Tracker | Repo | Audit verdict |
|---|---|---|---|
| 0 Literature | `[x]` | 4 files, all 0 bytes | Content in MASTER-STUDY-GUIDE §3-5 |
| 1 Datasets | `[x]` | `research/tpch/datasets/` 0 bytes | **BROKEN** (data not on disk) |
| 2 Metrics | `[x]` | 6 files, all 0 bytes | Content in MASTER-STUDY-GUIDE §3-4 |
| 3 Instrumentation | `[x]` | `tpch-benchmark/` empty (Cargo.toml 0 bytes) | **BROKEN** (crate doesn't compile) |
| 4 Benchmarks | `[x]` | 596 per-run CSVs + master dataset ✓ | OK |
| 5 EDA | `[x]` | 5 reports in `research/analysis/edna/phase5/reports/` | OK (reports) |
| 6 Cost model | `[x]` | 13 scripts + JSON + 4 reports | OK |
| 7 Validation | `[x]` (claimed) | 11 scripts + 6 reports + 21 tables + 7 figures | OK (just completed) |
| 8 Publication | (in progress) | paper + 12 figures + 10 tables + equations | OK (in progress) |
