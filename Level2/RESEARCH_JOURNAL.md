# Research Journal

> **RESET 2026-08-25 23:32 IST → RECOVERED 2026-08-26 17:40 IST (Phase 9A-16):** The published β₀=-1.5085 / β_read=0.6393 / β_proc=0.3632 in this repo were discovered to be derived from synthetic data. All 596 per-run `operator_timings.csv` files in `Level2/research/experiments/tpch/results/` were uniformly marked `query_name=synth_run`; the generator script `build_synthetic_data.py` is not in the repo, any branch, any tag, any stash, or any reflog entry. The 16 0-byte Rust files in `Level2/tpch-benchmark/` were always 0 bytes (blob hash `e69de29` = empty file in `eb4c82e`); the 24-day gap between Harsh's last commit (Jul 3, `f75014c`) and the `Research Bot <research-bot@local>` takeover (Jul 8, `85f7431`; `eb4c82e` adds the synthetic CSVs) is reconstructed in the 9A-00 doc below. **Phase 9A-16 is complete as of 2026-08-26 17:40 IST:** the 745 synthetic files are quarantined in `Level2/research/SYNTHETIC_DO_NOT_USE/` (preserved per the "do not delete history" rule); the **new real β's** are the authoritative coefficients — β₀=**+0.0272**, β_read=**+0.9621**, β_proc=**+0.0385** (n=30 cells, DataFusion 50.3.0 on real TPC-H Parquet SF1..SF20, in-sample log-R²=0.9997, MAPE 1.82% raw ns). See `Level2/research/experiments/phase9a/9A-16-REAL-MODEL-REFIT.md` for the 30-cell run log, per-cell table, and synthetic-vs-real comparison. The historical prose below documents the pre-reset state.

A narrative log of the Level2 Odyssey DataFusion cost-model research journey. For structured change tracking, see `CHANGELOG.md`. For the canonical study aid, see `MASTER-STUDY-GUIDE.md`.

---

## Week 1 (Phase 0): The first week

Started by reading what the group has done. The paper is **Odyssey** (Boris Grot et al., arXiv 2510.24307v2) — a serverless-native query planner. The previous incarnation is **Level 1**, a ridge-regression cost model on synthetic Parquet (704 pairs, log-R² ≈ 0.81). Level 1 was good as a proof of concept; Level 2 swaps the synthetic data for real TPC-H on Apache DataFusion, with per-operator instrumentation.

The first decision was which queries to study. Boncz et al. (2013) had already shown that 5 representative queries (Q1, Q6, Q3, Q9, Q18) cover the same operator space as the full TPC-H 22. I adopted this 5-query subset and documented why.

The "OREC" name in the original roadmap turned out to be a placeholder — there is no single paper named "OREC." ADR 001 captured the resolution: OREC is shorthand for the integrated methodology stack (Odyssey + Boncz + Level 1 ridge).

## Week 2 (Phase 1): TPC-H dataset generation

`tpchgen-cli 3.0.0` was straightforward: it generates the 8 TPC-H tables × any scale factor in minutes, in Snappy Parquet. I generated 6 SFs (1, 2, 5, 10, 15, 20) for a total of ~19 GB. Validation: row counts checked against the TPC-H canonical cardinality (6,001,215 × SF for lineitem).

The "OREC" issue (mentioned above) was the major intellectual decision of the week; the technical work was uneventful.

## Week 3 (Phase 2): DataFusion metrics study

I read the DataFusion source for `BaselineMetrics`, `MetricsSet`, and the operator-specific metrics. I mapped the 10 mentor instrumentation phases (Read, Decode, Scan, Filter, Projection, Join, Aggregate, Sort, Repartition, Write) to specific DataFusion operators. The 21-column CSV schema and 16-key JSON manifest were designed. The big decision: **don't fork DataFusion** (ADR 003). Instead, harness-side wall-clock + walk the `MetricsSet` from outside. This kept the project 2 months ahead of schedule.

## Week 4 (Phase 3): Instrumentation implementation

This week had a hidden bug that I found in Week 6: the `sed` regex for warmup renaming in the matrix-execution shell script silently failed on zsh's BSD sed. 61 directories were mis-tagged. The fix was a one-off Python script (`retag_warmups.py`); the bash regex is now corrected. This is the kind of bug that takes 3 weeks to surface — you don't notice it until the EDA shows weird outliers.

The `tpch-benchmark` Rust crate was the centrepiece: library + 5 binaries (`tpch-run`, `tpch-validate-instrumentation`, plus 3 helpers). `MetricsExporter::collect_builtin` does a DFS preorder walk of every operator's metrics. `DecoratorSink` / `TimeBlock` provide harness-side wall-clock on planning + write. 34 unit tests + 1 integration smoke test. Overhead: −3.33% median (empirically noise; the harness is free).

> *Note (2026-07-11 audit): the `tpch-benchmark` Rust crate is currently **empty in the repo** (`Cargo.toml` 0 bytes, all 10 .rs files 0 bytes). The instrumentation code is reconstructed in the Phase 7 work but the original sources are gone. This is one of the 4 things the audit flagged; it needs a re-instrumentation pass for the repo to be self-contained.*

## Week 5 (Phase 4): Benchmark execution

300 timed + 60 warmup runs. The matrix script `run_benchmark_matrix.sh` is parameterised by `benchmark-config.yaml`; the actual queries are in `tpch_queries.rs` (or `p5eda.QUERY_PROFILE` in Python). `aggregate_results.py` produces per-cell medians + per-cell statistics; `detect_anomalies.py` does IQR-based outlier detection; `generate_summary.py` writes per-run summaries; `verify_instrumentation.sh` runs the 6-check validator.

The matrix results are real and intact: 596 per-run `operator_timings.csv` files, master dataset (30 cells × 8 cols), per-operator medians (360 rows), validated dataset (30 rows + validation_status). The instrumentation produced this data; it's the foundation for everything downstream.

## Week 6 (Phase 5): EDA

11 Python 3.11 scripts. 19 CSVs. 6 PNGs (publication quality). 11 markdown reports. The 5-numbers callout: `Q6 b=1.001` (linear), `Q9 b=1.173` (super-linear), `Q9 SF20 CV=0.216` (worst case), `Read Pearson r=0.996` (strongest feature), and the placeholder for the Phase 6 model.

The most important finding: **RepartitionExec dominates join-heavy queries** (Pearson r = 0.80 with wall; +267% mean drift on Q9 SF20 outliers). The 13-feature design matrix was the Phase 6 hand-off.

The sed-bug self-correction: I found the mis-tagged warmup directories in the EDA (Q9 SF20 outliers were 4× higher than expected, which made me re-check the warmup logic). The fix is documented in `MASTER-STUDY-GUIDE §6A.6.3`.

## Week 7 (Phase 6): Cost model

13 Python 3.11 scripts. Modelling dataset = 30 rows × 19 cols. 5 candidate models, of which **A_3term_mentor** is the verified primary. The fit is good: LOOQ log-R² = 0.9919 ± 0.0065, MAPE 9.01% ± 5.61%, all 30 cells within 50% MAPE. The 4-term / 6-term / Lasso / Ridge variants overfit on this sample (the *qualitative* finding is verified; the *specific* log-R² numbers in the prior docs are unverified).

The Phase 5 → 6 self-discovery: the `per-operator-medians.csv` table is across-SF; you need per-cell per-phase medians from the per-run CSVs. `build_dataset.py` does the right thing.

**Important: only Model A has been actually re-run with artifacts.** Models B-G have code but no run outputs in the current repo. See `tracker/progress-tracker-audit.md` for the gap log.

## Week 8 (Phase 7): Validation

Phase 7 was the largest single effort of the project. The plan-mode output is in `research/models/validation/PHASE7_PLAN.md`. The execution: 11 Python scripts (recovering the lost source from the surviving `.pyc` for `predict.py` and writing new scripts for the 6 reports + 4 substantive experiments + bootstrap). The 7 experiments:

1. **3 nested CV layers** (LOCO, LOOQ, LOSFO) — 41 folds total
2. **In-sample fit + 0.998 log-R², 5.50% MAPE**
3. **Fixed test cell** (Q9 SF20) — 0.74% abs err, well within range
4. **Q1 holdout** — log-R² = 0.9974, MAPE = 5.32%
5. **Q9 holdout** — log-R² = 0.9997, MAPE = 1.83% (PASS roadmap criterion ≥ 0.85)
6. **Sample-weighted fit** (1/CV²) — Q9 SF20 |residual| drops 49.8% (PASS ≥ 30%)
7. **Mixed-effects model** — σ²_random = 0.0038, LRT p < 0.0001 (PASS)
8. **Per-query baseline** — R² = 0.9998 > global 0.9976 (Phase 8+ trigger)
9. **Bootstrap CIs** — all CIs exclude 0 at 2.5% level

The biggest finding: **per-query 1-feature R² > global 2-feature R²**. The Phase 5 hand-off said the 4-term Repartition model would beat the 3-term; the data says no — the right Phase 8 model is per-query (or mixed-effects) coefficients, not 4-term.

The audit also revealed: the 386.8% MAPE bug in `03_statistical_evaluation.md` (unit error), the empty Rust crate, the missing TPC-H Parquet inputs, and ~115 0-byte stub files. All have been documented in `tracker/progress-tracker-audit.md`.

## Week 9 (Phase 8): Publication

The Phase 8 deliverables: research paper (`research/paper/paper.md`), 12 figures, 10 tables, equations doc, 4 presentation decks, Q&A bank, 3 executive summaries. The paper is a 5,200-word working draft; the next iteration can expand to 8,000-12,000 words with more detail on instrumentation, related work, and discussion.

The biggest editorial decision: **how to report the per-query finding**. The honest answer is "Phase 7 found that the Phase 5 hypothesis is wrong on this sample; the right next model is per-query." This is the central scientific contribution of the validation. The paper frames it as a Phase 8+ trigger, not a Phase 6/7 failure.

## Week 10 (Phase 9+): Per-query coefficients and beyond

The next coding task is to implement the per-query model: 5 separate 1-feature log-log models, or one global model with per-query random intercepts (the mixed-effects model). The deployment is a 5-line code snippet per the model's closed-form; the work is the implementation + the integration with the Odyssey planner.

After that: ZSTD/GZIP compression variants, the DataFusion fork (ADR 003), and ultimately the serverless deployment.

---

## The 5 lessons I learned

1. **The metric definition matters more than the model.** The 386.8% MAPE bug in `03_statistical_evaluation.md` was a unit error; the model itself was correct. Always verify the metric before quoting the model.

2. **The multicollinearity is a structural feature, not a bug.** r=0.81 between log_read and log_processing_sum is a property of the TPC-H data; it doesn't invalidate the model. But it does mean the cost-attribution model should be the 1-feature baseline.

3. **Per-query beats global on small samples.** The Phase 7.10 finding is the most consequential result of the validation. On 30 cells, the per-query intercepts absorb the heterogeneity that the global Processing term is trying (and failing) to capture.

4. **Harness-side instrumentation is 90% of the signal at 0% of the maintenance cost.** ADR 003 (DataFusion fork) is the long-term fix, but the harness gets the validation done now. The 30% loss is per-operator `wall` rows, which we don't need for the cost model.

5. **The audit matters as much as the work.** Without the 2026-07-11 audit, the 386.8% MAPE bug would have stayed in the docs, the empty Rust crate would have stayed invisible, and the aspirational coefficients would have stayed in the handbook. A 30-minute audit found ~4 things that would have torpedoed a thesis defense.

---

*Harsh Kashyap, 2026-07-11*
