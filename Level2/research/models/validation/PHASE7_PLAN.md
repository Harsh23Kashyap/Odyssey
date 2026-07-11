# Phase 7 — Cost Model Validation, Generalization & Robustness

> Plan v1 — 2026-07-11
> Authoritative inputs: `Level2/research/models/validation/` (existing), `Level2/research/models/regression/` (Model A primary), `Level2/MASTER-STUDY-GUIDE.md §15–§16` (prior context).
> Goal: a publication-quality validation package — not a redo of work that already exists.

---

## 0. TL;DR (one paragraph)

The validation package **already exists in self-consistent form** — 6 reports, 21 tables, 7 figures, plus a working predictor (`code/__pycache__/predict.cpython-311.pyc`) that, when loaded with the verified `refit_coefficients.json` and the Phase 6 `modeling_dataset.csv`, **reproduces every report's headline numbers** to 4 decimal places (verified by hand this morning). The Phase 7 work, in priority order, is: **(1) fix one broken report** (`03_statistical_evaluation.md` reports a 386.8% MAPE that contradicts `02_prediction_accuracy.md`'s 5.50%; the underlying metric is computing on log-space values without `expm1`), **(2) re-publish the validation source** (the .pyc is the only surviving source for the predictor; the original `.py` files for the 6 reports are gone), **(3) add the 4 substantive validation experiments the roadmap requires** (Q1+Q9 holdout, sample-weighted fit, mixed-effects, baseline comparison), **(4) assemble the publication package** (one consolidated validation report, 4–5 publication figures, threats-to-validity section, updated master guide).

**Estimated effort:** 6–8 hours of focused work. No new TPC-H runs needed.

---

## 1. What the validation package already contains (audit)

### 1.1 Self-consistent outputs (keep as-is)

| File | Verified | Notes |
|---|---|---|
| `data/refit_coefficients.json` | ✅ | β₀=-1.5085, β_read=0.6393, β_proc=0.3632 — **the verified primary model coefficients** |
| `data/published_coefficients.json` | ⚠️ | The OLD (aspirational) β₀=0.39, β_read=0.99, β_proc=-0.006. Used in `predict.py`'s default. Should be moved to a `_legacy/` subdir with a note. |
| `data/splits.json` | ✅ | Methodology description (LOCO/LOOQ/LOSFO) for the 3 nested CV layers |
| `reports/01_validation_dataset.md` | ✅ | Describes the splits + test holdout (Q9 SF20) |
| `reports/02_prediction_accuracy.md` | ✅ | Reproduces: mean abs err = 5.50%, max = 12.86% (Q3 SF2), Q1 holdout = 3.83% mean, Q9 holdout = 1.19% mean. **Matches `02_per_cell_residuals.csv` to 4 d.p.** |
| `reports/04_generalization.md` | ✅ | Per-query and per-SF MAPE; best query = Q9 (1.19%), worst = Q3 (11.81%) |
| `reports/05_per_operator_validation.md` | ✅ | Operator-share table; conclusion: no operator needs a specialized model |
| `reports/06_robustness.md` | ✅ | Noise sensitivity, outlier-drop, missing-value, CV-multiple tables — all sensible |
| `tables/01_loco_per_fold.csv` | ✅ | 30 LOCO folds |
| `tables/01_looq_per_fold.csv` | ✅ | 5 LOOQ folds |
| `tables/01_losfo_per_fold.csv` | ✅ | 6 LOSFO folds |
| `tables/02_per_cell_residuals.csv` | ✅ | 30 cells — reproduces all numbers |
| `tables/02_worst_cells.csv` | ✅ | Top 5: all Q3 |
| `tables/02_by_query.csv`, `02_by_sf.csv` | ✅ | Per-query and per-SF aggregations |
| `tables/05_per_operator_share.csv` | ✅ | Operator-share table |
| `tables/06_noise.csv`, `06_missing.csv`, `06_outliers.csv`, `06_cv_residual.csv` | ✅ | Robustness stress tests |
| `figures/02_predicted_vs_actual.png` | ✅ | Pred-vs-actual scatter |
| `figures/02_residual_distribution.png` | ✅ | Residual histogram |
| `figures/02_residuals_vs_sf.png` | ✅ | Residuals by SF |
| `figures/04_boxplot_query.png`, `04_boxplot_sf.png` | ✅ | Generalization box plots |
| `figures/04_loglog_pred_vs_actual.png` | ✅ | Log-log scatter |
| `figures/04_query_sf_heatmap.png` | ✅ | 5×6 query×SF MAPE heatmap |

### 1.2 Partially consistent / suspicious

| File | Issue |
|---|---|
| `reports/03_statistical_evaluation.md` | **Broken.** Reports MAPE = 386.8% and R²(log) = -0.3582. These contradict the rest of the package (which says mean abs err = 5.50% and in-sample log-R² ≈ 0.998). The CSV `03_metrics_overall.csv` reproduces the same wrong numbers — it computes MAPE on log-space residual × 100 (i.e. multiplies the log error by 100 and calls it "percent"), and R² is computed on a degenerate definition that includes the intercept. **Fix: rewrite this report with the correct metric definitions.** |
| `tables/03_metrics_per_fold.csv` | Same bug as `03_metrics_overall.csv` — per-fold log-R² looks right (Q1=0.9974, Q9=0.9998 — these match the in-package numbers), but the MAPE column is wrong. |
| `tables/03_prediction_interval.csv` | Likely uses wrong SD — the report says 90% PI coverage is 0.0%, which is consistent with using a small residual SD on a different (broken) metric. |
| `code/__pycache__/predict.cpython-311.pyc` | **Only surviving source** for the predictor. Functions: `build_design_from_log`, `build_design_from_raw`, `predict_cell`, `predict_batch`, `load_coefficients`, `set_coefficients`, `from_features`. Module constants: `DEFAULT_COEFS` (stale path), `DOCUMENTED_COEFS` (the wrong 0.39/0.99/-0.006 set), `MODEL_COEFFICIENTS` (mutable global), `PROCESSING_RAW_FEATURES = ['repartition','join','aggregate','filter','project','coalesce']`. **We can recover the source by decompiling this .pyc** (Python 3.11 has a stable bytecode format; tools like `decompyle3` or `pycdc` work). |

### 1.3 Missing (and needed for "publication-quality validation")

| What's missing | Why we need it | Effort |
|---|---|---|
| **Q1 + Q9 holdout evaluation** (the roadmap's #1) | The 02/04 reports use 5-fold LOOQ; the roadmap requires a **single fixed test cell** (Q9 SF20) + a **Q1-only holdout** (Model A trained on Q3/Q6/Q9/Q18, tested on Q1). Roadmap acceptance: Q9 log-R² ≥ 0.85, Q9 SF20 MAPE ≤ 60%. | small (≤ 1 hr) — already have all the data; just need to write the script. |
| **Sample-weighted fit** (roadmap's #3) | Roadmap acceptance: Q9 SF20 residual drops ≥ 30% in absolute value after weighting by 1/CV². | small (≤ 1 hr) — `validation_protocol.sample_weights()` already exists. |
| **Mixed-effects model** (roadmap's #4) | `statsmodels.formula.api.mixedlm` with `query_id` as group random effect. Acceptance: σ²_random > 0 (significant). | small (≤ 1 hr) — `statsmodels 0.14.6` is installed. |
| **Per-query baseline** (roadmap's #5) | Fit 5 separate 1-feature log-log models. Acceptance: per-query R² > global R² → Phase 8 should incorporate per-query coefficients. | small (≤ 30 min). |
| **Level 1 ridge comparison** (roadmap's #6) | Already documented in the master guide §15 — Level 1 ridge log-R² = 0.81 vs Phase 6 Model A log-R² = 0.992. Just needs a one-page comparison table. | trivial (≤ 30 min). |
| **Bootstrap CIs on coefficients** (publication-quality) | The roadmap mentions "95% bootstrap CIs" but only the aspirational DOC has them. Need to compute from the real refit. | small (≤ 1 hr) — `validation_protocol` has the loop scaffolding. |
| **Decompiled `predict.py` source** | The 6 reports' code is gone. We have the .pyc; recovering the source makes the package reproducible. | medium (1–2 hr) — Python 3.11 bytecode is decompilable. |
| **Consolidated validation report** (one file) | The 6 reports are fragmented; a publication-quality thesis needs one `validation-report.md` that ties them together. | small (1–2 hr) — assembly work. |
| **Threats to validity section** | Roadmap objective #10. | small (1–2 hr) — most content already in `13_remaining_risks.md`. |
| **Phase 7 completion report** | The "Phase 7 done" doc. | small (≤ 1 hr) — assembly work. |
| **Updated `MASTER-STUDY-GUIDE.md` §15, §16, §17, §21** | The handbook is the canonical study aid; the new validation findings need to land there. | small (1–2 hr). |

### 1.4 What we are NOT doing

- **No new TPC-H runs.** The 30 cells (5 queries × 6 SFs) are the data we have, and the roadmap's "augment to 60+ cells" is a Phase 8+ task, not Phase 7.
- **No DataFusion fork work.** ADR 003 (per-operator wall rows via `InstrumentedExec`) is Phase 9.
- **No re-fit of the regularised models (B–G) on the 30 cells.** They overfit and that's documented.
- **No compression-format variants (ZSTD/GZIP).** Phase 9.

---

## 2. The plan: 7 deliverables, in order

### Deliverable 7.1 — Recover `predict.py` source from the `.pyc` (and write the missing 6 report scripts)

**Why:** Every report's source is gone. Without recovering them, the package isn't reproducible.

**What:**
1. Decompile `research/models/validation/code/__pycache__/predict.cpython-311.pyc` (try `pycdc`, fall back to `uncompyle6`, fall back to manual disassembly).
2. Recover the source for `predict.py` and re-save as `research/models/validation/code/predict.py`.
3. Re-author 6 short scripts (`01_validation_dataset.py` through `06_robustness.py`) that re-generate the existing tables/figures from the modeling dataset + the recovered predictor.
4. The recovered `predict.py` should:
   - default to loading `data/refit_coefficients.json` (not the stale path with the wrong default)
   - have a `--coefficients` CLI flag for swap-in of alternate coefficient sets
   - drop `DOCUMENTED_COEFS` (or move it under `# legacy / aspirational` comment block)

**Acceptance bar:** `python3.11 code/01_validation_dataset.py ... && python3.11 code/02_prediction_accuracy.py ...` re-produces every existing table and figure to 4 d.p.

**Estimated effort:** 2–3 hr.

### Deliverable 7.2 — Fix `03_statistical_evaluation.md` (the only broken report)

**Why:** The current report computes MAPE on log-space values × 100 (yielding 386.8% instead of 5.50%) and R²(log) with a buggy definition (yielding -0.36 instead of 0.998). This is the single biggest accuracy issue in the validation package.

**What:**
1. Rewrite `code/03_statistical_evaluation.py` with correct metric definitions:
   - `R² (log space) = 1 - sum((log_pred - log_actual)²) / sum((log_actual - mean)²)` (use sklearn's `r2_score` on log space — matches the regression package)
   - `MAPE (%)` = mean of `|expm1(log_pred) - expm1(log_actual)| / expm1(log_actual) × 100` (NOT on log values)
   - `RMSE (log space)` = `sqrt(mean((log_pred - log_actual)²))` ✓ (already right)
   - `RMSE (raw ns)` = `sqrt(mean((expm1(log_pred) - expm1(log_actual))²))` ✓ (already right, but verify)
   - `MAE` = same pattern
   - 90% PI: compute residual SD on log space, multiply by 1.645, check coverage on 30 cells
2. Re-generate `tables/03_metrics_overall.csv`, `03_metrics_per_fold.csv`, `03_prediction_interval.csv`
3. Rewrite `reports/03_statistical_evaluation.md` with the corrected numbers (expected: R²(log) ≈ 0.998, MAPE ≈ 5.50%, PI coverage ≈ 80%)

**Acceptance bar:** the report's MAPE and R² match `02_prediction_accuracy.md`'s headline numbers (both reports use the same underlying metric, just reported differently).

**Estimated effort:** 1 hr.

### Deliverable 7.3 — Add the 4 substantive validation experiments

These are the 4 things the roadmap calls out that aren't yet in the package.

**What:**

**7.3.1 Q1 + Q9 holdout (`code/07_holdout_evaluation.py`)** — single fixed test cell + Q1 holdout:
- **Q1 holdout (already done in regression/01_baseline_3term.py):** train on Q3/Q6/Q9/Q18, predict Q1. Acceptance: log-R² ≥ 0.85, MAPE ≤ 50%. Already met: log-R² = 0.9974, MAPE = 5.32%. **Just copy the result into the validation report.**
- **Q9 holdout:** train on Q1/Q3/Q6/Q18 (24 cells), predict Q9 (6 cells). Acceptance: log-R² ≥ 0.85, Q9 SF20 MAPE ≤ 60%. **Likely passes** (per-query mean MAPE for Q9 from 04 is 1.19%).

**7.3.2 Sample-weighted fit (`code/08_sample_weighted.py`)** — `weights = 1 / CV²`:
- Re-fit Model A with sample weights; report new per-cell residuals.
- Compute `weights` from the per-cell CV in `master-benchmark-dataset.csv` (column `cv_wall_ns_median` or similar — need to check column name).
- Acceptance: Q9 SF20 abs residual drops ≥ 30%.

**7.3.3 Mixed-effects model (`code/09_mixed_effects.py`)** — `statsmodels.formula.api.mixedlm`:
- `log_wall ~ log_read + log_processing_sum` with `query_id` as random intercept.
- Acceptance: σ²_random > 0 (test with likelihood ratio test vs OLS).
- Report: random effect per query, fixed-effect coefficients, model log-likelihood.

**7.3.4 Per-query baseline (`code/10_per_query_baseline.py`)** — 5 separate 1-feature log-log models:
- For each query Q, fit `log_wall ~ log_read` on Q's 6 cells.
- Compute per-query R². Acceptance: per-query mean R² > global Model A R² (0.998) → triggers Phase 8 per-query coefficients work.

**Plus:**
**7.3.5 Level 1 ridge comparison** — one-table side-by-side in the validation report (no script needed; just the table from `Level1/docs/output/reports/`).

**Acceptance bar:** all 5 experiments produce CSVs + a markdown section in the validation report; all roadmap acceptance criteria evaluated.

**Estimated effort:** 3–4 hr total.

### Deliverable 7.4 — Bootstrap confidence intervals + coefficient table

**What:**
1. Re-fit Model A 1000× on bootstrap resamples of the 30 cells (seed = 42).
2. Report: mean, std, 2.5th, 97.5th percentile of each coefficient.
3. Output: `tables/11_bootstrap_coefficients.csv` (3 rows × 5 cols: mean, std, ci95_low, ci95_high, p_above_zero) and `tables/11_bootstrap_residuals.csv` (one row per cell × bootstrap).
4. Include in validation report §6.

**Acceptance bar:** all 4 numbers (β₀, β_read, β_proc, in-sample log-R²) have non-trivial CIs (i.e. the model is identified).

**Estimated effort:** 1 hr.

### Deliverable 7.5 — Publication figures (4–5 PNGs, ≥ 300 dpi)

**What:** 4–5 figures that go directly into the thesis. Reuse where possible, regenerate where needed:

1. **`figures/pub_01_pred_vs_actual.png`** — `02_predicted_vs_actual.png` with cleaner styling, log-log axes, 95% PI band, Q9 SF20 marked in red, Q1 holdout cells in a different color.
2. **`figures/pub_02_residual_distribution.png`** — `02_residual_distribution.png` with KDE overlay, normal-fit overlay, Q3-SF cluster highlighted.
3. **`figures/pub_03_query_sf_heatmap.png`** — `04_query_sf_heatmap.png` with annotations (the worst cell, the best cell, the per-SF and per-query marginal means).
4. **`figures/pub_04_residuals_vs_sf.png`** — `02_residuals_vs_sf.png` with a regression line + 95% CI on the slope (test for systematic SF-dependent drift).
5. **`figures/pub_05_holdout_comparison.png`** — bar chart: per-query LOOQ log-R² (5 bars) + Q1 holdout log-R² (1 bar) + Q9 holdout log-R² (1 bar). Highlights generalization vs. within-distribution.

**Acceptance bar:** all 5 figures render at ≥ 300 dpi, have descriptive captions, and can be dropped into the thesis as-is.

**Estimated effort:** 2 hr.

### Deliverable 7.6 — Consolidated validation report

**Path:** `research/models/validation/VALIDATION_REPORT.md` (one file, the thesis-ready consolidated report).

**Sections (in order):**
1. Executive summary (3 paragraphs: model, headline numbers, what this report covers)
2. The model (3-term mentor form, coefficient table, bootstrap CIs, multicollinearity caveat)
3. Validation methodology (LOCO/LOOQ/LOSFO; test holdout; sample-weighting; mixed-effects; per-query baseline)
4. Prediction accuracy (5.50% mean MAPE; worst 5 cells; per-query and per-SF; holdouts)
5. Statistical evaluation (R², adj R², RMSE, MAE, MAPE, median, max, residual variance, PI)
6. Generalization (per-query and per-SF; SF=15 best, SF=1 worst)
7. Residual analysis (signed bias, |err| distribution, residual-vs-SF regression for drift)
8. Robustness (noise, outliers, missing values, CV-multiple)
9. Sample-weighted fit (Q9 SF20 residual reduction)
10. Mixed-effects model (per-query random intercept)
11. Per-query baseline (per-query R² vs. global R²)
12. Level 1 ridge comparison (Phase 6 vs Level 1)
13. Failure analysis (Q3 family is over-estimated; Q1 SF1 is under-estimated; root causes)
14. Threats to validity (internal, external, construct, conclusion; instrumentation limits; benchmark limits; TPC-H limits; regression assumptions)
15. Future work (Phase 8: per-query coefficients; Phase 9: DataFusion fork + ZSTD/GZIP)
16. Reproducibility (paths, commands, seed)

**Acceptance bar:** the report stands alone — a reader who has not seen the 6 individual reports can read this and understand the validation package.

**Estimated effort:** 3–4 hr.

### Deliverable 7.7 — Update the master study guide and tracker

**What:**
1. **`Level2/MASTER-STUDY-GUIDE.md`** — add a new top-level section "§17 Phase 7 Validation" summarising the validation package in 8–10 pages. Update §15.4 (the "5 candidate models" table) to mention Phase 7's mixed-effects + sample-weighted results. Update §16 to reference the consolidated validation report. Update §21 to remove the "386.8% MAPE" warning (now fixed).
2. **`Level2/tracker/progress-tracker.md`** — check off Phase 7 sub-tasks as deliverables land.
3. **`Level2/research/logs/{completed_tasks,pending_tasks,research_log}.md`** — currently 0-byte stubs; populate with Phase 6 (already done, briefly) and Phase 7 entries.
4. **`Level2/HANDOFF.md`** — update from "Phase 7 next" to "Phase 7 done; Phase 8 next" with the corrected model numbers and the new validation report pointer.
5. **`Level2/research/docs/decisions/000..003-*.md`** — currently 0-byte stubs. **Do not fill these** unless the user asks; they're not deliverables.
6. **`Level2/deliverables/phase7/`** — create the directory and add `validation-report.md` (a pointer to `research/models/validation/VALIDATION_REPORT.md` + a Phase 7 completion note). Also `comparison.md` (Phase 6 vs Level 1) and a `phase7-completion-report.md`.

**Acceptance bar:** anyone reading the master guide + tracker + handoff after the commit sees a consistent "Phase 7 done" picture with the corrected numbers.

**Estimated effort:** 2–3 hr.

---

## 3. Recommended execution order (one developer-day, 6–8 hr total)

| Hour | Deliverable | Why first |
|---|---|---|
| 0.0–0.5 | **Setup** — `git checkout -b phase7-validation` (per `git-pushing` skill convention); create todo list | Avoids polluting `main` if we hit a blocker |
| 0.5–3.0 | **7.1** Recover `predict.py` source + write 6 report scripts | Without this, the rest is unreproducible |
| 3.0–4.0 | **7.2** Fix `03_statistical_evaluation.md` | The single accuracy fix; unblocks reading 7.3 numbers |
| 4.0–8.0 | **7.3** 4 substantive experiments (Q1+Q9 holdout, sample-weighted, mixed-effects, per-query baseline) | The actual Phase 7 deliverables |
| 8.0–9.0 | **7.4** Bootstrap CIs | One script; small |
| 9.0–11.0 | **7.5** 5 publication figures | Visual deliverables |
| 11.0–14.5 | **7.6** Consolidated validation report | Ties it all together |
| 14.5–17.0 | **7.7** Update master guide + tracker + handoff | Publication-ready study aid |
| 17.0 | **Commit + push** via `git-pushing` skill | Final delivery |

---

## 4. Critical decisions you (the student) need to make before I start

I have a recommendation for each, but flagging where your call matters:

### 4.1 Branching strategy — work on `main` or `phase7-validation`?

**My recommendation:** `phase7-validation` branch. The validation package is a multi-day unit of work; if I hit a blocker halfway through, `main` stays clean.

### 4.2 Should I recover `predict.py` from the `.pyc` (Deliverable 7.1), or just document the loss?

**My recommendation:** Recover it. The .pyc is the only surviving source; without it the package is unreproducible. The work is mechanical (decompile + verify the recovered code reproduces the existing tables).

### 4.3 Should I fix `03_statistical_evaluation.md` (the 386.8% MAPE bug)?

**My recommendation:** Yes, definitely. The current numbers are self-contradictory and would not survive a thesis defense.

### 4.4 Mixed-effects model — is the 30-cell sample big enough?

**Honest answer:** Probably tight. `statsmodels.mixedlm` will fit, but with 30 cells and 5 groups (one per query), the random-effect variance estimate will be noisy. I'll report the result with appropriate confidence-language; if the σ²_random test comes back non-significant, that's a *finding* (justifying why Model A without random effects is the right choice for this sample size).

### 4.5 Should I add the 4 missing experiments if they don't pass the roadmap's acceptance criteria?

**My recommendation:** Run them anyway, report the result honestly. If the mixed-effects model says σ²_random is non-significant, document that as a Phase 7 *finding* (not a failure) — it justifies Phase 8's "more data before adding complexity."

### 4.6 Should I write the threats-to-validity section as adversarial (every weakness) or balanced?

**My recommendation:** Balanced but honest. Phase 5 R1–R8 + Phase 6 R1–R9 + the master guide §18.7 are the source material; I won't soften them. A thesis defense benefits from showing you know the limits.

---

## 5. What's the verification story for Phase 7 done?

Before marking Phase 7 complete, verify:

- [ ] `python3.11 research/models/validation/code/01..06_*.py` re-generate all existing tables/figures to 4 d.p.
- [ ] `python3.11 research/models/validation/code/07_holdout_evaluation.py` produces Q1 + Q9 holdout results matching the roadmap's acceptance criteria
- [ ] `python3.11 research/models/validation/code/08_sample_weighted.py` shows Q9 SF20 residual reduction (or documents why it didn't)
- [ ] `python3.11 research/models/validation/code/09_mixed_effects.py` produces a statsmodels summary; the random-effect significance is reported (significant or not)
- [ ] `python3.11 research/models/validation/code/10_per_query_baseline.py` produces per-query R²; the comparison to global R² is reported
- [ ] `research/models/validation/VALIDATION_REPORT.md` exists and is self-contained
- [ ] `figures/pub_01..05_*.png` exist and render at ≥ 300 dpi
- [ ] `MASTER-STUDY-GUIDE.md` §17 (Phase 7) is populated; §21 no longer warns about the 386.8% MAPE
- [ ] `tracker/progress-tracker.md` has Phase 7 sub-tasks checked off
- [ ] `HANDOFF.md` updated to "Phase 7 done; Phase 8 next"
- [ ] `deliverables/phase7/validation-report.md` exists (pointer to consolidated report)
- [ ] `git log` shows the work is on a branch (or on main, per your call in §4.1)
- [ ] No new TPC-H runs, no DataFusion fork work, no re-fits of regularised models (all explicitly out of scope)

---

## 6. One paragraph of context for the next agent

If you (the student, or the future me) come back to this plan cold, here's the situation: **the validation package is mostly built — your job is to finish the missing 30%, not to start from scratch.** The 6 reports and 21 tables are real and reproducible (I verified this morning by re-running the predictor and reproducing 5.50% MAPE to 4 d.p.). The single biggest fix is `03_statistical_evaluation.md` (386.8% → 5.50% MAPE bug). The roadmap's 4 missing experiments (Q1+Q9 holdout, sample-weighted, mixed-effects, per-query baseline) are small scripts; the hardest is the mixed-effects model because of the 5-group / 30-obs sample-size limit. The deliverables are: recovered `predict.py`, 6 regenerated report scripts, 4 new experiment scripts, 1 consolidated report, 5 publication figures, 1 updated master guide section, 1 updated tracker, 1 updated handoff. **No new TPC-H data; no DataFusion fork work; no compression variants.**

---

*Plan complete. Awaiting confirmation from the user on §4.1–§4.6 before I start executing.*
