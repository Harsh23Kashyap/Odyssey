# Phase 6 — Reproducibility Guide

A single-source guide to re-running every Phase-6 analysis from scratch.

## TL;DR

```bash
cd /Users/harshkashyap/Projects/Research/University\ of\ Edinburgh/Level2
python3.11 research/models/regression/code/build_dataset.py     # builds the 30-cell modelling CSV
python3.11 research/models/regression/code/01_baseline_3term.py # Model A baseline
python3.11 research/models/regression/code/02_fourterm_repartition.py
python3.11 research/models/regression/code/03_sixterm_eda_driven.py
python3.11 research/models/regression/code/04_lasso_on_sixterm.py
python3.11 research/models/regression/code/05_ridge_on_sixterm.py
python3.11 research/models/regression/code/06_model_selection.py   # picks Model A
python3.11 research/models/regression/code/07_sensitivity.py
python3.11 research/models/regression/code/08_error_analysis.py
python3.11 research/models/regression/code/09_ablation.py
python3.11 research/models/regression/code/10_cost_equation.py
```

Each script reads from `data/modeling_dataset.csv` and writes to
`tables/`, `figures/`, `reports/`. Re-running them is idempotent.

## Reproducibility contract

| Aspect | Setting | Rationale |
|---|---|---|
| Random seed | `42` (set in `train.py` and the bootstrap loop in `10_cost_equation.py`) | Allows exact bit-reproducibility |
| Python | 3.11 | The shell tool is `python3.11` |
| scikit-learn | ≥ 1.3 (we tested 1.8.0) | LinearRegression is unchanged in 1.x |
| numpy | ≥ 1.24 (we tested 1.26.4) | `np.log1p` and `np.expm1` are stable across versions |
| pandas | ≥ 2.0 (we tested 2.2.3) | `pd.read_csv` + `merge` semantics unchanged in 2.x |
| scipy | optional (we tested 1.17.1) | Not currently used; reserved for Phase 7 mixed-effects |
| DataFusion | 50.3.0 (pinned, see `benchmark-config.yaml`) | Phase 4 measurement setup |
| Rust toolchain | 1.96.0 | Phase 3 harness build |
| Hardware | Apple Silicon, 12 cores, 24 GB | Recorded in `MASTER-STUDY-GUIDE §17` |

## Inputs

- `research/experiments/tpch/results/clean/master-benchmark-dataset.csv` (30 rows × 15 cols) — from Phase 4.
- `research/experiments/tpch/results/clean/per-operator-medians.csv` (1268 rows) — from Phase 4.
- 360 per-run `Q*_sf*_run_*/operator_timings.csv` files under `research/experiments/tpch/results/` — for per-cell phase medians (the script walks these once and caches the result at `data/.per_cell_phase_cache.csv`).

## Outputs

| Path | Contents |
|---|---|
| `data/modeling_dataset.csv` | 30 rows × 19 cols, the canonical modelling frame |
| `data/feature_dictionary.md` | per-column definitions, units, transforms, sources |
| `tables/*.csv` | model comparison + per-model CV + per-cell residuals + coefficients + sensitivity + ablation |
| `figures/*.png` | 6 figures (pred-vs-actual per model + sensitivity tornado) |
| `reports/*.md` | one report per objective (model selection, cost equation, error analysis, etc.) |
| `tables/10_coefficients.json` | the primary model's coefficients + 95 % bootstrap CIs |
| `code/model_coefficients.json` (after `train.py`) | the trained-model serialization |
| `predictions_holdout.csv` (after `train.py`) | per-cell predictions on the Q1 holdout |

## End-to-end re-train + re-infer

```bash
# Train on Q1 holdout (24 train / 6 test).
python3.11 research/models/regression/code/train.py --output-dir run_demo

# Predict on a new cell (input must have the 7 feature columns).
python3.11 research/models/regression/code/infer.py \
    --model run_demo/model_coefficients.json \
    --input <new-cell-csv>
```

## What can go wrong (and what to do)

| Symptom | Likely cause | Fix |
|---|---|---|
| `KeyError: 'log_X'` in `build_dataset.py` | the per-cell phase-cache is stale | delete `data/.per_cell_phase_cache.csv` and re-run |
| `KeyError: ('log_X', 'log_Y', ...)` in any analysis script | an old version of `validation_protocol.py` is using a tuple where a list is required | upgrade `DEFAULT_X_COLS` to a list (already done) |
| `ValueError: Input X contains NaN` | per-cell phase medians are 0 for scan-only queries | the script's NaN-filling (`.fillna(0.0)`) should handle this; if it doesn't, the dataset was built without the per-cell phase walk |
| Wall-clock variability > 0.30 CV | the dataset is high-noise (Q9 SF20) | expected; documented in `08_error_analysis.md` |

## Number-to-number reproducibility

The cost equation's coefficients and the LOOQ CV mean ± std are deterministic given the seed. To verify:

```python
import json
print(json.dumps(json.loads(open("tables/10_coefficients.json").read()), indent=2))
# Should print: log-R² ~ 0.989, β_read ~ 0.99, β_proc ~ -0.005
```

## Phase-7 handoff contract

Phase 7 (validation) will:

1. **Holdout evaluation on Q1 + Q9** (12 cells) — already done in `01_baseline_3term.py` (Q1 holdout) and `08_error_analysis.md` (Q9 case study).
2. **Re-evaluate Models C, D, E, F at a larger sample size** — augment the dataset with additional queries or SFs; the regularised variants should then outperform the 3-term baseline.
3. **Sample-weighting** = 1 / CV² to downweight Q9 SF20 and Q18 SF15 (the two highest-CV cells).
4. **Mixed-effects model** with `query_id` as a group random effect.
5. **Compare Phase 6 cost model vs Level-1 ridge baseline** (in `Level1/docs/output/reports/`).

See `reports/12_phase7_validation_roadmap.md` for the full checklist.
