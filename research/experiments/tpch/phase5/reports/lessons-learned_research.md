# Phase 5 — Lessons Learned

> These are the lessons from conducting a 4-script, 12-subphase EDA over the Phase 4 dataset.

---

## 1. **The dataset-quality check is a Phase 4 bug detector.** Phase 5.1's data-quality script found a `sed` regex bug in `run_benchmark_matrix.sh` that silently failed warmup-dataset renaming for the entire matrix (61 directories incorrectly tagged). One script produced 0-rename runs on 30 cells — easy to miss without a downstream consumer like 5.1. Always have a validator downstream of any batch process.

## 2. **Use IQR-based outlier detection for small N.** `z-score` is unreliable with N=10 samples (it both detects and is dominated by the same outliers). The `median ± 3 × IQR` rule produces stable, robust classifications. z-score would have flagged ~5× as many "outliers" — none of them real.

## 3. **Power-law fits dominate linear fits for TPC-H.** Q6's b = 1.00 confirms it's linear; Q9's b = 1.17 confirms it's super-linear. A linear-fit R² on log-R² is meaningless. **Always fit on log-log when dealing with physical cost models.**

## 4. **The mentor 3-term form (Runtime ≈ Read + Processing + Write) under-fits Q3/Q9/Q18.** Phase 5.6 shows the cross-cell Pearson r for `processing` is split: join (r=0.95) and repartition (r=0.80) carry most of the explanatory power. Phase 6 will need ≥ 4 coefficients to hit R² ≥ 0.81 on the join-heavy cells.

## 5. **Q9 SF20 outlier = RepartitionExec scheduling variance.** Phase 5.5 diff'd the two outliers against the cell median and found RepartitionExec had +870% / +172% drift respectively. AggregateExec, Decode, and CoalesceBatches follow but with smaller drifts. The hypothesis from Phase 4 (repartition scheduling) is the dominant cause — not page-cache eviction, not GC.

## 6. **Operator-row CSV is slow at scale.** Walking 360 CSVs and partitioning-max every phase takes ~2 seconds. Phase 7+ should consider a Parquet mirror (per the Phase 9 plan); 360 × ~150 KB = 55 MB raw vs ~1 MB Parquet.

## 7. **The "matrix stability" check is itself a debugging surface.** The Phase 5.5 run-time spacing analysis (`run_timing_offsets.csv`) revealed no anomalous gaps between runs. We had *not* been running with file-cache invalidation between runs (a CI-environment best practice), but the OS page cache is consistent enough that within-cell CV stays below 0.10 for 27 of 30 cells.

## 8. **Phase 5.9 is a forced documentation step.** Writing the 10 research observations forced me to articulate *why* each correlation matters, not just report numbers. This is the value of the Phase 5 template: without it, "r=0.80" would be a number; with it, "r=0.80 → Repartition is the leading non-Read feature for join-heavy queries."

## 9. **Per-op-medians table is across-SF by design.** The Phase 4 aggregator wrote one row per (query, operator, phase, metric) summed across all SFs. This is great for global correlations but **unusable for per-cell phase breakdowns.** Phase 5.4 had to walk the per-run CSVs to recover per-cell phase medians. Future phases should consider a per-cell × per-phase aggregation tier as well.

## 10. **Document your bugs.** Phase 5.1 saved our bacon by surfacing the warmup-renaming bug. The lessons-learned.md file should always include "what surprised us" — that's where future-AI reads first.

---

## Codebase references

- EDA scripts: `Level2/research/analysis/edna/code/01_data_quality.py` through `10_phase6_recommendations.py`.
- Generated artifacts: `Level2/research/analysis/edna/{figures,tables,reports}/`.
- Deliverable copies: `Level2/research/experiments/tpch/phase5/{figures,tables,reports}/`.
- Mentor-facing copies: `Level2/deliverables/phase5/`.
