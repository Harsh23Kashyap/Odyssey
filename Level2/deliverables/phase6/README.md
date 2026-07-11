# Phase 6 — Cost Model Development (Mentor deliverables)

**Status:** Complete (2026-07-06)
**Primary model:** A_3term_mentor (3-term mentor baseline).
**Headline:** LOOQ log-R² = 0.989 ± 0.011, MAPE = 9.9 ± 6.1 %. All 30 cells within Phase-5's < 50 % MAPE hard constraint.

## Files in this folder

| File | Purpose |
|---|---|
| `README.md` | this file |
| `baseline-cost-model.md` | 3-term mentor baseline: spec + CV + Q1 holdout + coefficients |
| `model-comparison.md` | 5 candidate models ranked; selection rationale |
| `cost-equation.md` | the cost equation with bootstrap CIs + multicollinearity caveat |
| `coefficient-interpretation.md` | what each coefficient means in plain language |
| `02-fourterm-repartition.md` | Model C (4-term) — failed Q1 / Q6 holdouts on 30 cells |
| `03-sixterm-eda-driven.md` | Model D (6-term) — overfits (LOOQ log-R² = -2.3) |
| `04-lasso-on-sixterm.md` | Model E (Lasso) — unstable |
| `05-ridge-on-sixterm.md` | Model G (Ridge) — overfits |
| `sensitivity-analysis.md` | per-input ±20 % perturbation, tornado chart |
| `error-analysis.md` | worst / best / per-query / Q9 SF20 case study |
| `ablation-study.md` | variant search + LOFO |
| `coefficients.json` | the primary model's coefficients + CIs (machine-readable) |
| `model-comparison.csv` | all 5 candidates side-by-side |
| `baseline-residuals.csv` | per-cell residuals from Model A |
| `figures/pred-vs-actual.png` | predicted vs actual scatter (in-sample, Model A) |
| `figures/sensitivity-tornado.png` | per-feature sensitivity chart |
| `lessons-learned.md` | 8 lessons from Phase 6 implementation |
| `remaining-risks.md` | 9 risks carried into Phase 7 |
| `phase7-validation-roadmap.md` | Phase 7 deliverables checklist |
| `REPRODUCIBILITY.md` | how to re-run every script |

## How to use this folder

- **Quick read:** `README.md` → `cost-equation.md` → `model-comparison.md`.
- **Methodology:** `baseline-cost-model.md` + `02-fourterm-repartition.md` (why we picked the 3-term).
- **Caveats:** `lessons-learned.md` (Phase-6 lessons) + `remaining-risks.md` (carry-forwards to Phase 7).
- **Next phase:** `phase7-validation-roadmap.md` (Phase 7 deliverables).
- **Reproducibility:** `REPRODUCIBILITY.md` (run-all script + number-to-number contract).

## Where the modelling dataset lives

- Source: `Level2/research/experiments/tpch/results/clean/master-benchmark-dataset.csv` (30 rows × 15 cols, from Phase 4).
- Built: `Level2/research/models/regression/code/build_dataset.py` (per-cell phase medians from per-run CSVs + log1p transforms + one-hot).
- Output: `Level2/research/models/regression/data/modeling_dataset.csv` (30 rows × 19 cols, the canonical Phase 6 input).

## Code

`Level2/research/models/regression/code/`:

- `build_dataset.py` — builds the 30-cell modelling dataset
- `01_baseline_3term.py` — Model A (3-term mentor)
- `02_fourterm_repartition.py` — Model C (4-term Repartition)
- `03_sixterm_eda_driven.py` — Model D (6-term EDA-driven)
- `04_lasso_on_sixterm.py` — Model E (Lasso)
- `05_ridge_on_sixterm.py` — Model G (Ridge)
- `06_model_selection.py` — picks the primary
- `07_sensitivity.py` — per-input ±20 % perturbation
- `08_error_analysis.py` — worst / best / per-query / Q9 SF20 case study
- `09_ablation.py` — variant search + LOFO
- `10_cost_equation.py` — the cost equation with bootstrap CIs
- `train.py` — training pipeline CLI
- `infer.py` — inference pipeline CLI
- `validation_protocol.py` — shared CV / metrics / holdout helpers
