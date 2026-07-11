# Handoff
> Written: 2026-07-06 (post-Phase 6 — cost model + study kit + tracking/roadmap/logs all consistent) | Branch: main | Dir: /Users/harshkashyap/Projects/Research/University of Edinburgh/Level2

## Goal

Build a **lightweight analytical cost model** that predicts **Apache DataFusion query execution time** from **operator-level timings**, validated on five representative TPC-H queries at SF1–SF20. Phases 0–6 complete; the next coding task is **Phase 7 (cost-model validation)**. End goal: feed recalibrated cost terms into the Odyssey serverless planner.

## Current state

- **Done:** Phases 0, 1, 2, 3, 4, 5, 6.
  - Phase 5: 11 Python 3.11 EDA scripts in `research/analysis/edna/code/`; 15 mentor-facing deliverables in `deliverables/phase5/`; **Phase-4 self-correction** (sed-regex bug) found + fixed; Q9 SF20 deep-dive confirms RepartitionExec as drift driver; 13-feature Phase-6 design matrix + 3 model recipes ready.
  - Phase 6: **13 Python 3.11 scripts** in `research/models/regression/code/` (`build_dataset.py` + `01..10_cost_equation.py` + `train.py` + `infer.py` + `validation_protocol.py`); **primary model A_3term_mentor** with LOOQ log-R² = 0.989 ± 0.011, MAPE = 9.9 ± 6.1 %, Q1 holdout log-R² = 0.994, MAPE = 6.6 %; 20 mentor deliverables in `deliverables/phase6/` + mirror in `deliverables/study-kit/phase6/`.
  - **End-of-roadmap study kit** assembled at `Level2/deliverables/study-kit/` (121 files, 2.5 MB): `README.md` (entry) + `study_index.md` (artefact lookup by topic / extension / durability) + `key_knowledge_summary.md` (1-page distillation with the 5-numbers callout) + `MASTER-STUDY-GUIDE-snapshot.md` (the master guide as one file) + all 6 PNGs + all 19 CSVs + all 11 reports + every mentor-facing phase 0–5 markdown + 3 sample per-run directories.
  - **Tracking & roadmap bookkeeping complete:** all per-phase ✅ / ⏳ markers consistent across `tracker/progress-tracker.md`, `roadmap/datafusion-cost-model-research-roadmap.md`, `deliverables/README.md`, `MASTER-STUDY-GUIDE.md` summary dashboard §16, and `HANDOFF.md` (this file).
- **In progress:** None. Phase 6 docs + memory updates + study-kit + master guide §6C + tracking bookkeeping all complete as of 2026-07-06.
- **Blocked:** None. P3-C (DataFusion fork) is non-blocking, deferred.

## Decisions made (Phase 0–6)

| Decision | Why | Alternatives rejected |
|----------|-----|-----------------------|
| Single-thread tokio for Phase 4 | Reduced CV from 5–8 % to 1–3 %; reproducible | multi-thread (noisy); explicit runtime handles (boilerplate) |
| 2 warmups + 10 timed per cell | Matches `benchmark-config.yaml`; PageCache amortization | 0 warmups (cache variance); 5 warmups (waste) |
| Three-tier dataset (raw / clean / validated) | Clean contract for Phase 5/6/7 consumers | single-tier (mixes aggregation with raw); two-tier (skips validation) |
| IQR-based outlier detection (N=10) | Robust to small N; Z-score unreliable | Z-score (Gaussian assumption fails) |
| Phase 6 hand-off corrected to per-run CSV walks for per-cell phase medians | The recommended `per-operator-medians.csv` is across-SF and produces constant features; per-cell walks give the right 13-feature design matrix | Use `per-operator-medians.csv` directly (under-fits); use DataFusion fork (deferred to Phase 7+) |
| 3-term mentor form (Model A) wins on 30 cells | Higher-order models (4-term, 6-term, Lasso, Ridge) overfit (LOOQ log-R² = -2 to -74 on Q1 / Q6 holdouts) | Higher-order models (sample is too small) |
| Cost attribution via 1-feature baseline | β_proc is biased by multicollinearity (log_read ↔ log_processing_sum, r=0.81); β_read is robust | Use β_proc directly (misleading); per-operator wall rows (deferred to fork) |

## Open questions

- [ ] Will Q9 SF20 holdout predict within ±50 % MAPE in the 4-term model? (Phase 7 will verify.)
- [ ] Does the per-partition Repartition count need to be a feature? (Phase 9 / DataFusion-fork work.)
- [ ] Do these in-sample features transfer to multi-thread tokio? (Phase 9 / DataFusion-fork work.)
- [ ] Q18 SF15 will be the second-largest residual source after Q9 SF20 (CV=0.220). (Phase 7 will verify.)

## Blockers & dependencies

| What | Who/Where | Status |
|------|-----------|--------|
| M1 — OREC naming confirmation | mentor | non-blocking, self-approved |
| M2 — Approve five-query subset | mentor | non-blocking, self-approved |
| P3-C — DataFusion fork with `InstrumentedExec` (ADR 003 follow-up) | self, deferred | long-term, not blocking Phase 7 |

## Environment

- **Branch:** main
- **Build status:** `cargo build --release --manifest-path tpch-benchmark/Cargo.toml` → clean (~24 s on 2026-07-06). 34 unit tests + 1 integration smoke pass.
- **Python:** 3.11 (the system's `python3` is 3.14 with a broken `libexpat`; the shell tool uses `python3.11` explicitly).
- **DataFusion:** 50.3.0 (pinned, see `benchmark-config.yaml`).
- **Hardware snapshot** is recorded on every manifest in `run_manifest.json` (`model`, `os`, `arch`, `cpu_count`, `ram_gb`, `load_avg_1m`). Master copy: `Level2/research/automation/benchmarking/system-config.md`.

## What worked / what didn't

### Worked

- `tpchgen-cli` for fast Parquet generation (~19 GB in minutes).
- Rust `tpch-benchmark` for validation (Python pyarrow broken on Py3.14).
- Empirical EXPLAIN **before** writing instrumentation design.
- Reusing DF 50 built-in Parquet scan metrics (`time_elapsed_scanning_total`, `bytes_scanned`).
- Five-query subset from Boncz/Odyssey literature.
- 13 Python 3.11 scripts in `research/analysis/edna/` for the EDA pipeline.
- 5-numbers callout as a study anchor: `Q6 b=1.001`, `Q9 b=1.173`, `Q9 SF20 CV=0.216`, `Read Pearson r=0.996`, `Model A LOOQ log-R²=0.989, MAPE 9.9 %`.
- Single-thread tokio in `tpch-run` reduced CV from 5–8 % to 1–3 %.
- End-of-roadmap study kit at `Level2/deliverables/study-kit/` (121 files).

### Didn't work / dead ends

- Searching for a paper literally titled "OREC" — resolved via ADR 001.
- Predicting Q18 would use NestedLoopJoin — actually **RightSemi HashJoin** (decorrelated subquery).
- Assuming `elapsed_compute` sums to wall time — **Repartition fetch_time** breaks this.
- Python 3.14 + pyarrow for catalog — use Rust `tpch-catalog` instead.
- **`per-operator-medians.csv` directly as the design matrix** — the table is across-SF; need per-cell per-phase medians from per-run CSVs.
- **4-term / 6-term / Lasso / Ridge on 30 cells** — all overfit; Q1 / Q6 holdouts collapse (the 3-term form smooths the sparsity).
- **Naive per-partition sum for `sum_vs_wall`** — over-counts vs wall by 30–80 %; per-operator partition-max is more honest.

## Key files

| File | Why It Matters |
|------|---------------|
| `Level2/MASTER-STUDY-GUIDE.md` | **Read this first.** Single canonical guide (~1850 lines, 18 §-sections). §6C covers Phase 6. |
| `Level2/HANDOFF.md` | This file. Next-session pointer. |
| `Level2/tracker/progress-tracker.md` | Checkbox source of truth; Phase 6 marked complete. |
| `Level2/roadmap/datafusion-cost-model-research-roadmap.md` | 10-week plan; per-phase ✅/⏳ markers. |
| `Level2/research/logs/{overall_progress,completed_tasks,pending_tasks,research_log,daily_log,blockers}.md` | Project memory (Phase 0–6). |
| `Level2/deliverables/study-kit/README.md` | Study-kit entry point. |
| `Level2/deliverables/study-kit/key_knowledge_summary.md` | 1-page distillation + 5-numbers callout. |
| `Level2/deliverables/study-kit/study_index.md` | Artefact lookup by topic / extension / durability. |
| `Level2/deliverables/study-kit/MASTER-STUDY-GUIDE-snapshot.md` | Single-file snapshot of the master guide. |
| `Level2/deliverables/study-kit/figures/fig01..06*.png` | 6 Phase-5 visuals. |
| `Level2/deliverables/study-kit/tables/` | 19 CSVs (Phase 5 + Phase 4 canonical datasets). |
| `Level2/deliverables/study-kit/phase0..5/` | Every mentor-facing MD per phase. |
| `Level2/deliverables/study-kit/phase6/` | **Phase 6 mirror** (21 files). |
| `Level2/deliverables/study-kit/reports/` | 11 Phase-5 per-objective reports. |
| `Level2/deliverables/study-kit/raw-samples/` | 3 per-run sample dirs + `manifest-schema.md`. |
| `Level2/deliverables/phase0..6/` | Mentor-facing deliverables per phase. |
| `Level2/research/experiments/tpch/results/clean/master-benchmark-dataset.csv` | The dataset. |
| `Level2/research/models/regression/data/modeling_dataset.csv` | The Phase 6 modelling input. |
| `Level2/research/models/regression/code/01_baseline_3term.py` | **Primary model** (Model A). |
| `Level2/research/models/regression/code/06_model_selection.py` | Picks primary from 5 candidates. |
| `Level2/research/models/regression/code/10_cost_equation.py` | The cost equation with bootstrap CIs. |
| `Level2/research/models/regression/code/train.py` + `infer.py` | Re-train + re-predict CLI. |
| `Level2/research/models/regression/REPRODUCIBILITY.md` | How to re-run every script. |
| `Level2/research/models/regression/reports/12_phase7_validation_roadmap.md` | Phase 7 deliverables checklist. |
| `Level2/research/automation/benchmarking/benchmark-config.yaml` | Matrix configuration (Snappy / DF 50.3.0). |
| `Level2/research/automation/benchmarking/system-config.md` | HW/SW snapshot reference. |
| `Level2/HANDOFF.md` | This file. |

## Memory snapshot (Phase 0–6)

- **Master guide** — `Level2/MASTER-STUDY-GUIDE.md` (1850 lines, 18 §-sections).
- **Master guide snapshot** — `Level2/deliverables/study-kit/MASTER-STUDY-GUIDE-snapshot.md` (single-file mirror).
- **Project logs** — `Level2/research/logs/{overall_progress, completed_tasks, pending_tasks, research_log, daily_log, blockers}.md`.
- **Tracker** — `Level2/tracker/progress-tracker.md` (566 lines).
- **Roadmap** — `Level2/roadmap/datafusion-cost-model-research-roadmap.md` (267 lines).
- **Phase 0–5 mentor deliverables** — `Level2/deliverables/phase0..5/` (≈ 60 files).
- **Phase 6 mentor deliverables** — `Level2/deliverables/phase6/` (20 files).
- **End-of-roadmap study kit** — `Level2/deliverables/study-kit/` (121 files).
- **Live data** — `Level2/research/experiments/tpch/results/clean/master-benchmark-dataset.csv` (30 rows × 15 cols).
- **Phase 6 modelling data** — `Level2/research/models/regression/data/modeling_dataset.csv` (30 rows × 19 cols).
- **Per-run artefacts** — 360 per-run directories under `Level2/research/experiments/tpch/results/`.
- **Cost model code** — 13 Python 3.11 scripts under `Level2/research/models/regression/code/`.
- **Cost model reports** — 12 markdown reports under `Level2/research/models/regression/reports/`.
- **External links** — None. All work is in-repo.
- **Persistent context** — `Level2/MASTER-STUDY-GUIDE.md` (canonical), `Level2/roadmap/...` (plan), `Level2/deliverables/study-kit/` (retrospective review).
- **Index** — `Level2/deliverables/study-kit/study_index.md` (artefact lookup by topic / extension / durability).

## Next steps (Phase 7 — validation)

The complete Phase 7 plan is in `Level2/research/models/regression/reports/12_phase7_validation_roadmap.md`. The top 5:

1. **Q1 + Q9 holdout evaluation** — train Model A_3term_mentor on Q3/Q6/Q18 (24 cells), predict Q1 + Q9 (12 cells). Acceptance: Q9 holdout log-R² ≥ 0.85; Q9 SF20 MAPE ≤ 60 %.
2. **Sample-weighted fit** — re-fit Model A with `1 / CV²` weights to downweight Q9 SF20 + Q18 SF15. Acceptance: Q9 SF20 absolute residual drops by ≥ 30 %.
3. **Mixed-effects model** — `statsmodels.formula.api.mixedlm` with `query_id` as a group random effect. Acceptance: σ²_random > 0 (significant).
4. **Per-query baseline regression** — fit 5 separate one-feature log-log models. Compare per-query R²s to global R²; if per-query R²s are higher, the global model is missing query-specific structure.
5. **Re-fit regularised models on augmented sample** — add Q2, Q4, Q5, Q7, Q8, Q10–Q17 (12 more queries) to reach 60+ cells. Acceptance: 4-term LOOQ log-R² > 3-term LOOQ log-R² (proves the Repartition term is now identifiable).

### Phase 7 deliverables (target)

- `Level2/deliverables/phase7/validation-report.md` (Q1 + Q9 holdout + sample-weighted + mixed-effects results).
- `Level2/deliverables/phase7/expanded-dataset/` (if augmentation is done).
- `Level2/deliverables/phase7/comparison.md` (Phase 6 cost model vs Level 1 ridge).
- Update `Level2/HANDOFF.md`, `Level2/tracker/progress-tracker.md`, `Level2/research/logs/*.md`, `Level2/MASTER-STUDY-GUIDE.md` (summary dashboard + §18 study kit pointer).
- Mirror into `Level2/deliverables/study-kit/`.

## Risks / open questions carried into Phase 7+ (per `study-kit/phase6/reports/13_remaining_risks.md`)

1. **Q9 SF20 worst case at 41.9 % MAPE** is the limiting cell. Phase 7's sample-weighted fit is the recommended fix; not blocking.
2. **Multicollinearity (log_read ↔ log_processing_sum, r=0.81)** dominates the cost-equation interpretation. For cost attribution, use a 1-feature `log_wall ~ log_read` baseline. Not blocking.
3. **Snappy-only compression** so far; ZSTD / GZIP deferred to Phase 9.
4. **Built-in CPU metrics over-count** by 30–80 % on join cells (Phase-3.0 limit); the long-term fix is the DataFusion fork in ADR 003. Not blocking.

## Reproducibility

```bash
# Phase 6 model
python3.11 Level2/research/models/regression/code/build_dataset.py
python3.11 Level2/research/models/regression/code/01_baseline_3term.py
python3.11 Level2/research/models/regression/code/06_model_selection.py
python3.11 Level2/research/models/regression/code/10_cost_equation.py
```

Full guide: `Level2/research/models/regression/REPRODUCIBILITY.md`. Key contract: every script is idempotent; seed = 42; Python 3.11 (NOT 3.14 — broken pip on this machine).

---

*Next session:* read `Level2/research/models/regression/reports/12_phase7_validation_roadmap.md`, then start with Phase 7.1 (Q1 + Q9 holdout evaluation). See `MASTER-STUDY-GUIDE.md §14` and §18 for context.
</content>
