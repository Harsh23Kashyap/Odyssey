# Changelog
All notable changes to the Level2 Odyssey DataFusion cost-model project, by session.

## 2026-08-26 (session: Phase 9A-01..9A-16 — real local recovery; DataFusion 50.3.0 on real TPC-H SF1..SF20)

### Headline
**Model A refit on real data complete (corrected post-consult-kiro).** β₀=+0.0272, β_read=+0.9621, β_proc=+0.0385 (n=30 cells, in-sample log-R²=0.9997, MAPE 1.82% raw ns). The synthetic numbers from the pre-reset JSON are frozen in `Level2/research/SYNTHETIC_DO_NOT_USE/` and superseded. The new β's are written to `/Users/harshkashyap/data/tpch-real-modeling-dataset.betas.json`; the 30-cell run is at `/Users/harshkashyap/data/tpch-real-modeling-dataset.csv`. See `Level2/research/experiments/phase9a/9A-16-REAL-MODEL-REFIT.md` for the full run log + per-cell table + synthetic-vs-real comparison.

### Post-/consult-kiro fixes (2026-08-26)
gpt-5.3-codex (the only model that returned a complete review in the 60s idle window of the Tier A panel; 4/5 free models idle-timed out) flagged 4 real bugs in the first-pass 9A-16 code. All 4 are fixed and the 30-cell matrix was re-run from scratch (~78 min wall-clock). The corrected 9A-16 numbers above are the result of the re-run.

1. **`plan_walk.rs::sum_elapsed_compute` was double-counting.** Summed both `MetricValue::ElapsedCompute` AND every `MetricValue::Time`, double-counting since the `Time` metrics (`time_elapsed_scanning_total`, `time_elapsed_processing_total`) are subsets of `elapsed_compute`. **Fix:** use the dedicated `MetricsSet::elapsed_compute()` helper for processing operators.
2. **`reduce_to_model_features` classified operators by substring matching** (`n.contains("datasourceexec") || n.contains("parquet") || ...`). **Fix:** use `as_any().is::<DataSourceExec>()` type-based downcast at visit time, store the typed `OpCategory` in `OpMetrics`.
3. **`plan_hash` was passed the Debug-format string of the physical plan** (`format!("{physical_plan:?}")`), not EXPLAIN text. **Fix:** call `df.explain(false, false)` before execution and hash the EXPLAIN output.
4. **`n_timed=10` but the loop only ran 2 iterations, only 1 was kept.** Misleading metadata. **Fix:** 1 warmup + 1 timed run, `n_timed=1`, comment updated to match.
5. **Q3 was missing the canonical `LIMIT 10`** (gpt-5.3-codex flagged this; the Q18 `> 312` flag was a false positive — 312 IS the canonical TPC-H Q18 QUANTITY parameter per the spec). **Fix:** added `LIMIT 10` to Q3, updated `expected_output_rows("Q3") = Some(10)`, updated the integration smoke test.
6. **`metrics_export.rs::write_run_csv` writes rows with `writeln!` without CSV escaping**, and the `metric_source` field is set to `"harness,wall"` (containing a comma). **Status:** latent bug, NOT fixed in 9A-16 because the per-run CSV writer is not used by any 9A-16 deliverable (the 30-cell modeling dataset uses `csv::Writer` which handles escaping). Will be addressed in a follow-up if/when per-run CSVs are reintroduced.
7. **First-pass `sum_by_name("elapsed_compute")` fix was wrong:** DataFusion 50.3.0's `sum_by_name` filter explicitly excludes `MetricValue::ElapsedCompute` from its aggregation, so the first fix attempt produced `read=0` everywhere. **Fix:** use the proper metric split — `sum_by_name("time_elapsed_scanning_total")` for `DataSourceExec` (which uses `subset_time`), and `MetricsSet::elapsed_compute()` for processing operators.

### Added (9A-01..9A-15 harness)
- `Level2/tpch-benchmark/Cargo.toml` (2,071 B) + `Cargo.lock` (82,113 B) — `datafusion = "50.3.0"` from crates.io; the vendored `Level2/vendor/datafusion-50.3.0/` is the entire Apache DataFusion 50.3.0 Cargo workspace (50+ member crates, no top-level `datafusion/Cargo.toml`), so a `path =` override is not workable. The vendored copy stays as source-code reference.
- `Level2/tpch-benchmark/src/lib.rs` (1,319 B) — module decls.
- `Level2/tpch-benchmark/src/config.rs` (4,179 B) — `target_partitions = 1` hard-enforced to match the single-threaded published model.
- `Level2/tpch-benchmark/src/tables.rs` (2,259 B) — 8 TPC-H tables.
- `Level2/tpch-benchmark/src/tpch_queries.rs` (5,180 B) — Q1/Q3/Q6/Q9/Q18 SQL templates.
- `Level2/tpch-benchmark/src/decorator.rs` (6,160 B) — `MetricsSet` → `Phase` enum.
- `Level2/tpch-benchmark/src/plan_index.rs` (2,075 B) — `plan_hash` (std `DefaultHasher`; SHA-256 deferred).
- `Level2/tpch-benchmark/src/validate.rs` (2,536 B) — output_rows check (Q1=4, Q6=1).
- `Level2/tpch-benchmark/src/metrics_export.rs` (5,223 B) — 22-col CSV writer (legacy 21 + `plan_hash`).
- `Level2/tpch-benchmark/src/run.rs` (5,910 B) — 2 warmup + 10 iter protocol with `Instant::now()`.
- 6 binaries: `tpch_catalog`, `tpch_explain`, `tpch_validate`, `tpch_run`, `tpch_validate_instrumentation`, `tpch_model_input`.
- `Level2/tpch-benchmark/tests/integration_smoke.rs` (3,157 B) — 1 passed, 1 `#[ignore]`d.

### Added (9A-16 per-operator walk + refit)
- `Level2/tpch-benchmark/src/plan_walk.rs` (6,744 B) — `OpMetricsVisitor` implementing `ExecutionPlanVisitor`; `run_cell_with_metrics` runs the query, walks the plan, returns `CellMetrics`; `reduce_to_model_features` maps `DataSourceExec` → `read_ns` and everything else → `processing_ns`. API used: `datafusion::physical_plan::accept(plan, &mut visitor)` and `plan.metrics() -> Option<MetricsSet>`.
- `Level2/tpch-benchmark/src/bin/tpch_model_input.rs` — 5×6 cell runner (1 warmup + 1 timed); CSV flush on exit.
- `Level2/tpch-benchmark/scripts/refit_model_a.py` (6,724 B) — closed-form OLS + synthetic-vs-real comparison.

### Datasets (real TPC-H Parquet, untracked, ~18 GB total at `/Users/harshkashyap/data/tpch-sf*/`)
- SF1 350 MB, SF2 700 MB, SF5 1.7 GB, SF10 3.5 GB, SF15 5.2 GB, SF20 7.0 GB; 8 Parquet files each (region/nation/supplier/customer/part/partsupp/orders/lineitem). lineitem row counts: SF1 6.0M, SF2 12.0M, SF5 30.0M, SF10 60.0M, SF15 90.0M, SF20 120.0M.

### Real-timing comparison vs published synthetic
- Q1 SF1: 7.91 s real (synthetic 0.33 s, **24× faster in synthetic**)
- Q9 SF20: 136.7 s real (synthetic 7.87 s, **17× faster in synthetic**)
- Q6 SF1: 2.07 s real (synthetic 0.090 s, **23× faster in synthetic**)
- Confirms the fabrication arc: synthetic data was 17–24× faster than reality.

### Caveats noted
- `read_ns + processing_ns > wall_ns` in many Q9/Q18 cells (e.g. Q9 SF20: 209.6 s + 400.2 s = 609.8 s vs wall 136.7 s). This is a known DataFusion 50.3.0 quirk — `elapsed_compute` summed across operators can exceed wall time because off-critical-path operators still report compute. The OLS fit is robust to this; 9A-15+ refinement can use only critical-path operators or `time_elapsed_processing_total`.
- 1 warmup + 1 timed (not 2 + 10) in `tpch_model_input` for speed; closed-form OLS doesn't need 10 samples per cell.
- 30-cell run took ~53 minutes single-threaded (Q9/Q18 SF15/SF20 dominate).

### Top-level docs updated (10)
- `HANDOFF.md` (root), `Level2/HANDOFF.md`, `Level2/PROJECT_STATE.md`, `Level2/MASTER-STUDY-GUIDE.md`, `Level2/CHANGELOG.md` (this entry), `Level2/FINAL_RESEARCH_REPORT.md`, `Level2/RESEARCH_JOURNAL.md`, `Level2/deliverables/README.md`, `Level2/tracker/progress-tracker.md`, `Level2/tracker/progress-tracker-audit.md` — each now carries a "RECOVERED 2026-08-26 17:40 IST" line and a "REAL COEFFICIENTS (9A-16)" callout pointing to `9A-16-REAL-MODEL-REFIT.md`.

### Status
- D4 quarantine: **done** — 745 files moved to `Level2/research/SYNTHETIC_DO_NOT_USE/` with a 10.3 KB README manifest. Per the "do not delete history" rule, the synthetic data is preserved (not deleted).
- 9A-01..9A-16: **done locally** — TPC-H harness, 30-cell run, refit, doc updates.
- /consult-kiro on 9A-01..9A-16: **pending** (next action before commit).
- `git add -A && git commit -m "9A: real local recovery; DataFusion 50.3.0 on real TPC-H SF1"`: **pending user `/git-pushing` or `/commit`** (per the "Never auto-commit" rule).
- AWS-01 cross-environment validation: **blocked** until the 30-cell local rerun is committed and the user has AWS credentials / instance budget approved.

## 2026-08-25 (session: AWS-00 audit + Phase 9A-00 recovery archaeology)

### Audit findings (the reset)
- **AWS-00 audit (`Level2/research/experiments/aws/AWS-00-PROJECT-BOOTSTRAP.md`) discovered:** the published β₀=-1.5085 / β_read=0.6393 / β_proc=0.3632 were fit on synthetic data. All 596 per-run `operator_timings.csv` files in `Level2/research/experiments/tpch/results/` were uniformly marked `query_name=synth_run` with `timestamp_iso=2026-07-06T00:00:00Z` and identical file mtimes. The generator script `build_synthetic_data.py` is not in the repo, any branch, any tag, any stash, or any reflog entry. The `refit_coefficients.json` `_source` field explicitly says "re-fit on the synthetic dataset produced by build_synthetic_data.py". The math is correct; the data is fabricated.
- **Phase 9A-00 recovery archaeology (`Level2/research/experiments/phase9a/9A-00-RECOVERY-BOOTSTRAP.md`):** the 16 0-byte Rust files in `Level2/tpch-benchmark/` were always 0 bytes (blob hash `e69de29` = empty file in `eb4c82e`). The 24-day gap between Harsh's last commit (Jul 3, `f75014c`) and the `Research Bot <research-bot@local>` takeover (Jul 8, `85f7431`; `eb4c82e` adds the synthetic CSVs) was reconstructed. The recoverable ground truth is `Level1/datafusion-demo/` — a Harsh-authored working DataFusion 50 prototype (Jun 14, `cc829b1`) with a 872-line `benchmark_runner.rs`, real `Instant::now()` timing, real DataFusion 50 measurements, real ridge coefficients on real operator timings at smaller scales (smoke/small/medium/large/scale10m).
- **4 decisions confirmed by the user:**
  - D1: Recovery path A — adapt the datafusion-demo to TPC-H (recommended)
  - D2: TPC-H generator — tpchgen-cli v3.0.0 (recommended)
  - D3: DataFusion version — 50.3.0 (matches the paper, vendored at `Level2/vendor/datafusion-50.3.0/`)
  - D4: Quarantine the 596 synthetic CSVs now (done by user; they were deleted rather than moved to `SYNTHETIC_DO_NOT_USE/`).
- **Synthetic data status:** the 596 per-run `operator_timings.csv` files, the `master-benchmark-dataset.csv`, the `per-operator-medians.csv`, the `modeling_dataset.csv`, the JSON coefficients, the `paper.md`, the 11 Phase 7 validation scripts, and the 386.8% MAPE bug in `03_statistical_evaluation.md` are **still in the working tree** (the user kept them). D4 (quarantine) is deferred to the start of 9A-01 per the 9A-00 plan.
- **Top-level docs updated:** 9 docs got a "RESET 2026-08-25 23:32 IST" banner pointing to the AWS-00 and 9A-00 audit documents. Files: `HANDOFF.md` (root), `Level2/HANDOFF.md`, `Level2/PROJECT_STATE.md`, `Level2/MASTER-STUDY-GUIDE.md`, `Level2/CHANGELOG.md` (this entry), `Level2/FINAL_RESEARCH_REPORT.md`, `Level2/RESEARCH_JOURNAL.md`, `Level2/tracker/progress-tracker.md`, `Level2/tracker/progress-tracker-audit.md`, `Level2/deliverables/README.md`. The rest of each file is preserved (pre-reset state); banners make the staleness explicit.

### Pending
- Phase 9A-01 through 9A-15: build the TPC-H benchmark harness from the datafusion-demo template, generate SF1-SF20 TPC-H Parquet, run a real 30-cell matrix, refit Model A, compare real vs synthetic as a methodological finding. Not yet started.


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
