# Changelog

All notable changes to the Level2 Odyssey DataFusion cost-model project, by session.

## 2026-07-11 (session: Phase 7 + Phase 8 publication prep)

### Added
- **`research/paper/paper.md`** — Phase 8 working-draft research paper (~5,200 words; 18 sections + abstract + references).
- **`research/paper/equations.md`** — Full notation, variable definitions, modelling assumptions, reproducibility commands.
- **`research/paper/figures/fig01..fig12.{png,pdf}`** — 12 publication figures @ 300 dpi (PNG + vector PDF).
- **`research/paper/figures/CAPTIONS.md`** — Captions for the 12 figures.
- **`research/paper/tables/tbl01..tbl10.{csv,md,tex}`** — 10 publication tables.
- **`research/paper/tables/TABLE_CAPTIONS.md`** — Captions for the 10 tables.
- **`research/paper/code/gen_figures.py`** — Script that regenerates all 12 figures from the modeling dataset.
- **`research/paper/code/gen_tables.py`** — Script that regenerates all 10 tables.
- **`research/paper/PHASE8_PLAN.md`** — The 6-subphase plan.
- **`research/paper/qa_bank.md`** — 30+ Q&As across 5 categories.
- **`research/paper/exec-1page.md`** — 1-page executive summary.
- **`research/paper/exec-2page.md`** — 2-page technical summary.
- **`research/paper/exec-5page.md`** — 5-page research summary.
- **`research/presentation/advisor-talk.md`** — 15-min advisor presentation with speaker notes.
- **`research/presentation/thesis-defense.md`** — 30-45 min thesis defense presentation with speaker notes.
- **`research/presentation/conference-talk.md`** — 15-min conference talk with speaker notes.
- **`research/presentation/elevator-pitch.md`** — 2-min elevator pitch.
- **`research/models/validation/code/predict.py`** — Recovered from the surviving `.pyc` (the original 6 report scripts were also lost; this script is the working predictor that all 6 reports depended on).
- **`research/models/validation/code/01..11_*.py`** — 11 Phase 7 validation scripts (replacing the lost .py sources for the 6 reports + the 5 new experiments).
- **`research/models/validation/code/_validation_utils.py`** — Shared validation utilities (CV, metrics, Model A fit/predict).
- **`tracker/progress-tracker-audit.md`** — 2026-07-11 audit of every `[x]` claim in the tracker against the actual repo state.
- **`MASTER-STUDY-GUIDE.md`** — Updated: added §17 "Phase 7 Validation — at a glance" + §16.6-§16.11 sub-sections + Phase 7 5-numbers callout + bootstrap CIs in §18.10 + resolved inconsistencies in §22.1. Now 1,681 lines.
- **`HANDOFF.md`** — Updated to "Phase 7 done; Phase 8 in progress".
- **`README.md`** — Updated to reflect Phase 0-7 complete + Phase 8 in progress.
- **`PROJECT_STATE.md`** — NEW single-screen "where we are" document.
- **`CHANGELOG.md`** — NEW (this file).
- **`RESEARCH_JOURNAL.md`** — NEW narrative log of the research journey.
- **`.claude/knowledge_graph.md`** — Updated: new "Level2 — Phase 7 validation" module (15 file entries, 16 cross-module relationships, 3 key flows).

### Changed (Phase 7 work)
- `research/models/validation/data/refit_coefficients.json` — Now contains `phase7_holdout`, `phase7_sample_weighted`, `phase7_mixed_effects`, `phase7_per_query_baseline`, `phase7_bootstrap` blocks.
- `research/models/validation/reports/03_statistical_evaluation.md` — **Fixed the 386.8% MAPE bug.** Now reports MAPE = 5.50% (correct).
- `research/models/validation/tables/03_metrics_overall.csv` — Corrected metric definitions.
- `research/models/validation/tables/03_metrics_per_fold.csv` — Corrected.
- `research/models/validation/tables/03_prediction_interval.csv` — Re-generated.
- All other `tables/01..06_*.csv` — Re-generated from the recovered scripts.
- All `figures/02..04_*.png` — Re-generated at the new metric definitions.

### Committed
- `f070386` — "docs(level2): Phase 7 validation — recover predict.py, fix 386.8% MAPE bug, run 4 experiments, add audit" (pushed to origin/main).
- (Phase 8 work: uncommitted at end of session; will be one final commit.)

### Findings
1. **All 4 Phase 7 roadmap acceptance criteria pass** (Q9 holdout log-R² ≥ 0.85, sample-weighted Q9 SF20 drop ≥ 30%, mixed-effects σ²_random > 0 + significant, per-query R² > global R²).
2. **The Phase 7.10 finding**: per-query 1-feature R² = 0.9998 > global 2-feature R² = 0.9976. The 4-term Repartition model is **superseded**; the right Phase 10 model is per-query coefficients (or mixed-effects).
3. **The audit**: ~115 markdown / Python / Rust / shell files claimed in the tracker are 0-byte stubs. The tracker headline numerical claims used the aspirational β₀=0.39/β_read=0.99/β_proc=−0.006 instead of the verified −1.5085/0.6393/0.3632. Both have been corrected in the master guide and the new files.
4. **The Rust crate is empty**: `tpch-benchmark/Cargo.toml` is 0 bytes, all 10 .rs files are 0 bytes. The instrumentation code that produced the 596 per-run CSVs is not in the repo.
5. **TPC-H datasets are not on disk**: `research/tpch/datasets/` is 0 bytes (claimed ~19 GB Parquet). The benchmark results were computed against an earlier version of these datasets, which is now gone.

---

## 2026-07-08 (prior session: Phase 0-6 push)

- `eb4c82e` — "docs(level2): push Phase 0-6 artifacts, study guide, and validation package" (pushed).
- 809 files changed, 13,982 insertions.
- 96% of the Level2 untracked content was pushed (deliverables, research, tpch-benchmark, study-kit, etc.).

## 2026-07-08 (prior session: Phase 5+6 sync)

- `85f7431` — "docs(level2): sync study-kit / tracker / roadmap with Phase 5 + 6 + study kit" (pushed).

## 2026-07-08 (prior session: archive Week 1)

- `f75014c` — "feat(level2): Archive Week 1 in Level1 and add Week 2 roadmap and tracker" (pushed).

## 2026-07-03..07 (Phases 0–6, individual sessions)

The 6 phases of the original cost-model research project. See `MASTER-STUDY-GUIDE.md` §17 (chronological story) and `research/RESEARCH_JOURNAL.md` (narrative log) for the day-by-day history.

---

*Format: kept simple, in-session, and traceable to git commits. Future sessions append new entries at the top.*
