# Deliverables

> **RESET 2026-08-25 23:32 IST → RECOVERED 2026-08-26 17:40 IST (Phase 9A-16):** The published β₀=-1.5085 / β_read=0.6393 / β_proc=0.3632 in this repo were discovered to be derived from synthetic data. All 596 per-run `operator_timings.csv` files in `Level2/research/experiments/tpch/results/` were uniformly marked `query_name=synth_run`; the generator script `build_synthetic_data.py` is not in the repo, any branch, any tag, any stash, or any reflog entry. The 16 0-byte Rust files in `Level2/tpch-benchmark/` were always 0 bytes (blob hash `e69de29` = empty file in `eb4c82e`); the 24-day gap between Harsh's last commit (Jul 3, `f75014c`) and the `Research Bot <research-bot@local>` takeover (Jul 8, `85f7431`; `eb4c82e` adds the synthetic CSVs) is reconstructed in the 9A-00 doc below. **Phase 9A-16 is complete as of 2026-08-26 17:40 IST:** the 745 synthetic files are quarantined in `Level2/research/SYNTHETIC_DO_NOT_USE/` (preserved per the "do not delete history" rule); the **new real β's** are the authoritative coefficients — β₀=**+0.0272**, β_read=**+0.9621**, β_proc=**+0.0385** (n=30 cells, DataFusion 50.3.0 on real TPC-H Parquet SF1..SF20, in-sample log-R²=0.9997, MAPE 1.82% raw ns). See `Level2/research/experiments/phase9a/9A-16-REAL-MODEL-REFIT.md` for the 30-cell run log, per-cell table, and synthetic-vs-real comparison. The historical prose below documents the pre-reset state.

Mentor-facing milestone artifacts—one subfolder per roadmap phase. **Deep working copies** also live under [`../research/`](../research/) (dual-path policy; see `.cursor/rules/level2-research-structure.mdc`).

```
deliverables/
├── phase0/   ✅ Literature: OREC summary, representative queries, TPC-H notes, architecture notes
├── phase1/   ✅ TPC-H dataset catalog
├── phase2/   ✅ Instrumentation design
├── phase3/   ✅ Instrumented build + changelog
├── phase4/   ✅ Master benchmark dataset
├── phase5/   ✅ EDA + 10 observations + Q9 SF20 deep-dive + 13-feature Phase-6 design
├── study-kit/ ✅ End-of-roadmap consolidated review (98 files: see README.md)
├── phase6/   ✅ Cost model (A_3term_mentor; LOOQ log-R² = 0.989, MAPE 9.9 %; 20 deliverables)
├── phase7/   ⏳ Validation (Q1 + Q9 holdout, sample-weighted, mixed-effects)  — NEXT
├── phase8/   ⏳ Holdout evaluation vs Level 1 ridge
├── phase9/   ⏳ Optimization (ZSTD / GZIP)
└── phase10/  ⏳ Final research report
```

| Phase 0 item | Deliverable path | Research archive |
|--------------|------------------|------------------|
| Representative queries | `phase0/representative-queries.md` (pointer) | `research/tpch/representative_queries/representative-queries.md` |

**For end-of-roadmap review of Phases 0–6 in one folder, see [`study-kit/`](study-kit/README.md)** — 98 + 20 Phase-6 mirror = 118 files, 1-page distillation in `key_knowledge_summary.md`, every chart, table, and report mirrored.

Track completion in [`../tracker/progress-tracker.md`](../tracker/progress-tracker.md) and [`../research/logs/overall_progress.md`](../research/logs/overall_progress.md).
